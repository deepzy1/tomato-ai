"""Redis-backed per-key RPM rate limiting and per-team INR/token budget enforcement."""

from decimal import Decimal
import logging
import time
from typing import Any

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.sql import func

from app.core.errors import GatewayError
from app.db.models import ApiKey, Team
from app.gateway.auth import AuthenticatedTeam

logger = logging.getLogger(__name__)

RPM_KEY_TTL_SECONDS = 120
BUDGET_KEY_TTL_SECONDS = 86_400

_RPM_LUA_SCRIPT = """
local count = redis.call('INCR', KEYS[1])
if count == 1 then
    redis.call('EXPIRE', KEYS[1], tonumber(ARGV[1]))
end
return count
"""


async def enforce_rpm_limit(
    redis_client: Any,
    team_ctx: AuthenticatedTeam,
) -> int:
    """Enforce per-key RPM using atomic Redis INCR + EXPIRE. Returns current count."""
    epoch_minute = int(time.time() // 60)
    rpm_key = f"rl:key:{team_ctx.api_key_id}:{epoch_minute}"
    limit = max(1, int(team_ctx.rpm_limit))

    try:
        current_count = int(
            await redis_client.eval(
                _RPM_LUA_SCRIPT,
                1,
                rpm_key,
                RPM_KEY_TTL_SECONDS,
            )
        )
    except Exception as exc:
        logger.warning("Redis RPM check failed (failing open): %s", exc)
        return 0

    if current_count > limit:
        retry_after = max(1, 60 - (int(time.time()) % 60))
        raise GatewayError(
            status_code=429,
            message=f"Rate limit exceeded ({limit} requests per minute)",
            error_type="rate_limit_error",
            code="rate_limit_exceeded",
            headers={"Retry-After": str(retry_after)},
        )

    return current_count


def _budget_inr_key(team_id: str) -> str:
    return f"budget:team:{team_id}:inr"


def _budget_tokens_key(team_id: str) -> str:
    return f"budget:team:{team_id}:tokens"


async def _ensure_budget_keys_seeded(
    redis_client: Any,
    session_factory: async_sessionmaker[AsyncSession],
    team_id: str,
) -> tuple[float, int]:
    """Read team spend/tokens from Redis, seeding missing keys atomically from Postgres."""
    inr_key = _budget_inr_key(team_id)
    tokens_key = _budget_tokens_key(team_id)

    try:
        raw_inr, raw_tokens = await redis_client.mget(inr_key, tokens_key)
    except Exception as exc:
        logger.warning("Redis budget read failed for %s: %s", team_id, exc)
        raw_inr, raw_tokens = None, None

    if raw_inr is not None and raw_tokens is not None:
        return float(raw_inr), int(float(raw_tokens))

    async with session_factory() as session:
        team = await session.get(Team, team_id)

    db_inr = float(team.current_spend_inr) if team is not None else 0.0
    db_tokens = int(team.tokens_used) if team is not None else 0

    try:
        if raw_inr is None:
            await redis_client.set(inr_key, f"{db_inr:.6f}", nx=True, ex=BUDGET_KEY_TTL_SECONDS)
        if raw_tokens is None:
            await redis_client.set(tokens_key, str(db_tokens), nx=True, ex=BUDGET_KEY_TTL_SECONDS)
        final_inr, final_tokens = await redis_client.mget(inr_key, tokens_key)
        return (
            float(final_inr) if final_inr is not None else db_inr,
            int(float(final_tokens)) if final_tokens is not None else db_tokens,
        )
    except Exception as exc:
        logger.warning("Redis budget seed failed for %s: %s", team_id, exc)
        return db_inr, db_tokens


async def enforce_team_budget(
    redis_client: Any,
    session_factory: async_sessionmaker[AsyncSession],
    team_ctx: AuthenticatedTeam,
) -> None:
    """Verify team has remaining monthly INR and token budget, or raise HTTP 429."""
    current_inr, current_tokens = await _ensure_budget_keys_seeded(
        redis_client=redis_client,
        session_factory=session_factory,
        team_id=team_ctx.team_id,
    )

    if team_ctx.monthly_budget_inr <= 0 or current_inr >= team_ctx.monthly_budget_inr:
        raise GatewayError(
            status_code=429,
            message=(
                f"Monthly INR budget exceeded "
                f"(₹{current_inr:.4f} / ₹{team_ctx.monthly_budget_inr:.4f})"
            ),
            error_type="rate_limit_error",
            code="budget_exceeded",
        )

    if team_ctx.token_budget > 0 and current_tokens >= team_ctx.token_budget:
        raise GatewayError(
            status_code=429,
            message=(
                f"Monthly token budget exceeded "
                f"({current_tokens} / {team_ctx.token_budget})"
            ),
            error_type="rate_limit_error",
            code="budget_exceeded",
        )


async def record_usage_and_spend(
    *,
    redis_client: Any,
    session_factory: async_sessionmaker[AsyncSession],
    team_id: str,
    api_key_id: str,
    cost_inr: Decimal,
    total_tokens: int,
    sync_postgres: bool = True,
) -> None:
    """Atomically increment Redis team spend/token counters and reconcile Postgres."""
    inr_key = _budget_inr_key(team_id)
    tokens_key = _budget_tokens_key(team_id)
    cost_float = float(cost_inr)
    tokens_int = max(0, int(total_tokens))

    try:
        # Ensure keys are initialized from DB before incrementing so newly-created
        # or evicted cache keys never undercount prior DB spend.
        await _ensure_budget_keys_seeded(
            redis_client=redis_client,
            session_factory=session_factory,
            team_id=team_id,
        )
        pipe = redis_client.pipeline()
        if cost_float > 0:
            pipe.incrbyfloat(inr_key, cost_float)
        if tokens_int > 0:
            pipe.incrby(tokens_key, tokens_int)
        pipe.expire(inr_key, BUDGET_KEY_TTL_SECONDS)
        pipe.expire(tokens_key, BUDGET_KEY_TTL_SECONDS)
        await pipe.execute()
    except Exception as exc:
        logger.warning("Redis budget increment failed for %s: %s", team_id, exc)

    if sync_postgres:
        try:
            async with session_factory() as session:
                await session.execute(
                    update(Team)
                    .where(Team.id == team_id)
                    .values(
                        current_spend_inr=Team.current_spend_inr + cost_inr,
                        tokens_used=Team.tokens_used + tokens_int,
                    )
                )
                await session.execute(
                    update(ApiKey)
                    .where(ApiKey.id == api_key_id)
                    .values(
                        request_count=ApiKey.request_count + 1,
                        last_used_at=func.now(),
                    )
                )
                await session.commit()
        except Exception as exc:
            logger.warning("Postgres usage reconciliation failed for %s: %s", team_id, exc)
