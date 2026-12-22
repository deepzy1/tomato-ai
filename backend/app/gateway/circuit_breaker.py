"""Redis-backed Circuit Breaker state machine per LLM provider."""

import logging
import time
from typing import Any

logger = logging.getLogger(__name__)

CB_STATE_CLOSED = "CLOSED"
CB_STATE_OPEN = "OPEN"
CB_STATE_HALF_OPEN = "HALF-OPEN"


class CircuitBreaker:
    """Per-provider Redis-backed circuit breaker (CLOSED -> OPEN -> HALF-OPEN -> CLOSED)."""

    def __init__(
        self,
        redis_client: Any,
        *,
        failure_threshold: int = 5,
        cooldown_seconds: float = 30.0,
        failure_window_seconds: int = 60,
        probe_lock_ttl_seconds: int = 15,
    ) -> None:
        self._redis = redis_client
        self._failure_threshold = max(1, failure_threshold)
        self._cooldown_seconds = max(1.0, float(cooldown_seconds))
        self._failure_window_seconds = max(1, failure_window_seconds)
        self._probe_lock_ttl_seconds = max(1, probe_lock_ttl_seconds)

    @staticmethod
    def _state_key(provider: str) -> str:
        return f"cb:{provider}:state"

    @staticmethod
    def _failures_key(provider: str) -> str:
        return f"cb:{provider}:failures"

    @staticmethod
    def _opened_at_key(provider: str) -> str:
        return f"cb:{provider}:opened_at"

    @staticmethod
    def _probe_lock_key(provider: str) -> str:
        return f"cb:{provider}:probe_lock"

    async def get_state(self, provider: str) -> str:
        """Return effective circuit state (`CLOSED`, `OPEN`, or `HALF-OPEN`)."""
        try:
            raw_state, raw_opened_at = await self._redis.mget(
                self._state_key(provider),
                self._opened_at_key(provider),
            )
        except Exception as exc:
            logger.warning("Redis circuit breaker get_state failed for %s: %s", provider, exc)
            return CB_STATE_CLOSED

        state = raw_state or CB_STATE_CLOSED
        if state == CB_STATE_OPEN:
            opened_at = float(raw_opened_at) if raw_opened_at else 0.0
            if (time.time() - opened_at) >= self._cooldown_seconds:
                return CB_STATE_HALF_OPEN
        return state

    async def allow_request(self, provider: str) -> tuple[bool, str]:
        """Check if a request may call `provider`. Returns (allowed, effective_state)."""
        try:
            raw_state, raw_opened_at = await self._redis.mget(
                self._state_key(provider),
                self._opened_at_key(provider),
            )
        except Exception as exc:
            logger.warning("Redis circuit breaker read failed for %s: %s", provider, exc)
            return True, CB_STATE_CLOSED

        state = raw_state or CB_STATE_CLOSED
        if state == CB_STATE_CLOSED:
            return True, CB_STATE_CLOSED

        if state == CB_STATE_OPEN:
            opened_at = float(raw_opened_at) if raw_opened_at else 0.0
            if (time.time() - opened_at) < self._cooldown_seconds:
                return False, CB_STATE_OPEN
            # Cooldown elapsed -> attempt single probe transition to HALF-OPEN
            return await self._try_acquire_probe(provider)

        if state == CB_STATE_HALF_OPEN:
            return await self._try_acquire_probe(provider)

        return True, CB_STATE_CLOSED

    async def _try_acquire_probe(self, provider: str) -> tuple[bool, str]:
        """Acquire exclusive probe lock in HALF-OPEN state."""
        try:
            acquired = await self._redis.set(
                self._probe_lock_key(provider),
                "1",
                nx=True,
                ex=self._probe_lock_ttl_seconds,
            )
            if acquired:
                await self._redis.set(self._state_key(provider), CB_STATE_HALF_OPEN)
                return True, CB_STATE_HALF_OPEN
            return False, CB_STATE_HALF_OPEN
        except Exception as exc:
            logger.warning("Redis circuit breaker probe lock failed for %s: %s", provider, exc)
            return True, CB_STATE_HALF_OPEN

    async def record_success(self, provider: str) -> str:
        """Reset circuit state to CLOSED and clear failure counters."""
        try:
            pipe = self._redis.pipeline()
            pipe.set(self._state_key(provider), CB_STATE_CLOSED)
            pipe.delete(
                self._failures_key(provider),
                self._opened_at_key(provider),
                self._probe_lock_key(provider),
            )
            await pipe.execute()
        except Exception as exc:
            logger.warning("Redis circuit breaker record_success failed for %s: %s", provider, exc)
        return CB_STATE_CLOSED

    async def record_failure(self, provider: str) -> str:
        """Record an upstream provider failure and transition state if threshold reached."""
        now = time.time()
        try:
            current_state = await self._redis.get(self._state_key(provider)) or CB_STATE_CLOSED
            if current_state in (CB_STATE_HALF_OPEN, CB_STATE_OPEN):
                pipe = self._redis.pipeline()
                pipe.set(self._state_key(provider), CB_STATE_OPEN)
                pipe.set(self._opened_at_key(provider), str(now))
                pipe.delete(self._probe_lock_key(provider))
                await pipe.execute()
                return CB_STATE_OPEN

            failures = int(await self._redis.incr(self._failures_key(provider)))
            if failures == 1:
                await self._redis.expire(
                    self._failures_key(provider),
                    self._failure_window_seconds,
                )

            if failures >= self._failure_threshold:
                pipe = self._redis.pipeline()
                pipe.set(self._state_key(provider), CB_STATE_OPEN)
                pipe.set(self._opened_at_key(provider), str(now))
                pipe.delete(self._probe_lock_key(provider))
                await pipe.execute()
                return CB_STATE_OPEN

            return CB_STATE_CLOSED
        except Exception as exc:
            logger.warning("Redis circuit breaker record_failure failed for %s: %s", provider, exc)
            return CB_STATE_CLOSED

    async def get_status(self, provider: str) -> dict[str, Any]:
        """Return detailed circuit breaker status for diagnostics and admin APIs."""
        try:
            raw_state, raw_failures, raw_opened_at = await self._redis.mget(
                self._state_key(provider),
                self._failures_key(provider),
                self._opened_at_key(provider),
            )
            effective_state = await self.get_state(provider)
            return {
                "provider": provider,
                "state": effective_state,
                "raw_state": raw_state or CB_STATE_CLOSED,
                "failures": int(raw_failures) if raw_failures else 0,
                "opened_at": float(raw_opened_at) if raw_opened_at else None,
            }
        except Exception as exc:
            logger.warning("Redis circuit breaker get_status failed for %s: %s", provider, exc)
            return {
                "provider": provider,
                "state": CB_STATE_CLOSED,
                "raw_state": CB_STATE_CLOSED,
                "failures": 0,
                "opened_at": None,
            }

    async def reset(self, provider: str) -> None:
        """Force-reset a provider circuit breaker back to CLOSED."""
        await self.record_success(provider)
