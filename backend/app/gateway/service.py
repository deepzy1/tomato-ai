"""Core gateway hot-path orchestration service (routing, CB, limits, guardrails, semantic cache)."""

import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass
from decimal import Decimal
import json
import logging
import random
import time
from typing import Any
from uuid import uuid4

import httpx
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.core.errors import GatewayError
from app.core.pricing import calculate_cost_inr
from app.gateway.auth import AuthenticatedTeam, authenticate_api_key
from app.gateway.cache import (
    EmbeddingService,
    RuntimePlatformConfig,
    SemanticCacheService,
    get_runtime_platform_config,
    should_bypass_cache,
)
from app.gateway.circuit_breaker import CircuitBreaker
from app.gateway.guardrails import (
    build_json_repair_messages,
    enforce_blocked_topics,
    extract_json_schema_spec,
    redact_messages,
    redact_text,
    validate_json_response,
)
from app.gateway.rate_limit import (
    enforce_rpm_limit,
    enforce_team_budget,
    record_usage_and_spend,
)
from app.gateway.router import (
    RouteCandidate,
    parse_chaos_header,
    record_provider_latency,
    resolve_route_candidates,
)
from app.gateway.schemas import (
    ChatCompletionChoice,
    ChatCompletionRequest,
    ChatCompletionResponse,
    ChatCompletionResponseMessage,
    ChatMessage,
    UsageInfo,
)
from app.observability.stream_publisher import (
    build_trace_event,
    generate_trace_id,
    publish_trace_event,
)
from app.providers.base import (
    NormalizedChatRequest,
    NormalizedChatResponse,
    NormalizedMessage,
    NormalizedStreamChunk,
    NormalizedUsage,
    ProviderCallError,
    filter_normalized_stream_chunk,
)
from app.providers.registry import ProviderRegistry

logger = logging.getLogger(__name__)


def _summarize_messages(messages: list[ChatMessage]) -> str:
    """Extract a short summary string from the latest user or message content."""
    for msg in reversed(messages):
        if msg.role == "user" and msg.content:
            return _content_to_text(msg.content)
    if messages and messages[-1].content:
        return _content_to_text(messages[-1].content)
    return ""


def _content_to_text(content: str | list[dict[str, Any]] | None) -> str:
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    return " ".join(
        str(block.get("text", ""))
        for block in content
        if isinstance(block, dict) and block.get("type") == "text"
    ).strip()


def _estimate_prompt_tokens(messages: list[ChatMessage]) -> int:
    total_chars = sum(len(_content_to_text(m.content)) for m in messages)
    return max(1, total_chars // 4)


@dataclass(frozen=True)
class GatewayResult:
    """Result returned by GatewayService for non-streaming HTTP serialization."""

    response: ChatCompletionResponse
    trace_id: str
    provider: str
    model: str
    cost_inr: Decimal
    latency_ms: int
    gateway_overhead_ms: int
    headers: dict[str, str]


@dataclass(frozen=True)
class GatewayStreamResult:
    """Result returned by GatewayService for SSE StreamingResponse serialization."""

    stream: AsyncIterator[str]
    trace_id: str
    provider: str
    model: str
    headers: dict[str, str]


class GatewayService:
    """Orchestrates auth, limits, guardrails, semantic cache, routing, CB, and trace emission."""

    def __init__(
        self,
        *,
        settings: Settings,
        redis_client: Any,
        session_factory: async_sessionmaker[AsyncSession],
        provider_registry: ProviderRegistry,
        circuit_breaker: CircuitBreaker | None = None,
        semantic_cache: SemanticCacheService | None = None,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._settings = settings
        self._redis = redis_client
        self._session_factory = session_factory
        self._registry = provider_registry
        self._cb = circuit_breaker or CircuitBreaker(
            redis_client=redis_client,
            failure_threshold=settings.CB_FAILURE_THRESHOLD,
            cooldown_seconds=settings.CB_COOLDOWN_SECONDS,
            failure_window_seconds=settings.CB_FAILURE_WINDOW_SECONDS,
        )
        if semantic_cache is not None:
            self._semantic_cache = semantic_cache
        else:
            embedder = EmbeddingService(
                provider=settings.EMBEDDING_PROVIDER,
                http_client=http_client,
                openai_api_key=settings.OPENAI_API_KEY,
                gemini_api_key=settings.GEMINI_API_KEY,
                timeout_sec=settings.EMBEDDING_TIMEOUT_SEC,
            )
            self._semantic_cache = SemanticCacheService(
                session_factory=session_factory,
                redis_client=redis_client,
                embedder=embedder,
            )

    def _jittered_backoff_sec(self) -> float:
        base_ms = max(0, self._settings.RETRY_BACKOFF_MS)
        if base_ms == 0:
            return 0.0
        return (base_ms / 1000.0) * random.uniform(0.8, 1.2)

    def _build_normalized_request(
        self,
        payload: ChatCompletionRequest,
        model_name: str,
    ) -> NormalizedChatRequest:
        return NormalizedChatRequest(
            model=model_name,
            messages=[
                NormalizedMessage(
                    role=msg.role,
                    content=msg.content,
                    name=msg.name,
                    tool_calls=msg.tool_calls,
                    tool_call_id=msg.tool_call_id,
                )
                for msg in payload.messages
            ],
            temperature=payload.temperature,
            max_tokens=payload.max_tokens,
            top_p=payload.top_p,
            stop=payload.stop,
            stream=payload.stream,
            stream_options=payload.stream_options,
            tools=payload.tools,
            tool_choice=payload.tool_choice,
            response_format=payload.response_format,
            user=payload.user,
        )

    async def handle_chat_completion(
        self,
        authorization: str | None,
        payload: ChatCompletionRequest,
        chaos_header: str | None = None,
        cache_header: str | None = None,
    ) -> GatewayResult | GatewayStreamResult:
        """Process a POST /v1/chat/completions request (streaming or non-streaming)."""
        req_start = time.perf_counter()
        trace_id = generate_trace_id()
        timeline: list[dict[str, Any]] = []
        raw_prompt_summary = _summarize_messages(payload.messages)

        # 1. Authentication (SHA-256 + Redis cache -> Postgres fallback)
        auth_start = time.perf_counter()
        team_ctx: AuthenticatedTeam = await authenticate_api_key(
            authorization=authorization,
            redis_client=self._redis,
            session_factory=self._session_factory,
        )
        timeline.append(
            {
                "stage": "auth",
                "duration_ms": int((time.perf_counter() - auth_start) * 1000),
                "cache_hit": team_ctx.from_cache,
            }
        )

        # 2. Per-key RPM Rate Limit
        rl_start = time.perf_counter()
        try:
            rpm_count = await enforce_rpm_limit(self._redis, team_ctx)
        except GatewayError as exc:
            timeline.append(
                {
                    "stage": "rate_limit",
                    "duration_ms": int((time.perf_counter() - rl_start) * 1000),
                    "blocked": True,
                }
            )
            await self._emit_error_trace(
                trace_id=trace_id,
                team_ctx=team_ctx,
                requested_model=payload.model,
                resolved_model=payload.model,
                provider="none",
                status_code=exc.status_code,
                error_code=exc.code,
                prompt_summary=raw_prompt_summary,
                response_summary=exc.message,
                latency_ms=int((time.perf_counter() - req_start) * 1000),
                timeline=timeline,
            )
            raise
        timeline.append(
            {
                "stage": "rate_limit",
                "duration_ms": int((time.perf_counter() - rl_start) * 1000),
                "count": rpm_count,
                "limit": team_ctx.rpm_limit,
            }
        )

        # 3. Per-team INR & Token Budget Check
        budget_start = time.perf_counter()
        try:
            await enforce_team_budget(self._redis, self._session_factory, team_ctx)
        except GatewayError as exc:
            timeline.append(
                {
                    "stage": "budget_check",
                    "duration_ms": int((time.perf_counter() - budget_start) * 1000),
                    "blocked": True,
                }
            )
            await self._emit_error_trace(
                trace_id=trace_id,
                team_ctx=team_ctx,
                requested_model=payload.model,
                resolved_model=payload.model,
                provider="none",
                status_code=exc.status_code,
                error_code=exc.code,
                prompt_summary=raw_prompt_summary,
                response_summary=exc.message,
                latency_ms=int((time.perf_counter() - req_start) * 1000),
                timeline=timeline,
            )
            raise
        timeline.append(
            {
                "stage": "budget_check",
                "duration_ms": int((time.perf_counter() - budget_start) * 1000),
            }
        )

        # 4. Runtime Guardrail & Cache Config + PII Redaction + Blocked Topics
        guardrail_start = time.perf_counter()
        runtime_cfg: RuntimePlatformConfig = await get_runtime_platform_config(
            settings=self._settings,
            redis_client=self._redis,
            session_factory=self._session_factory,
        )
        redacted_messages, pii_redacted, redacted_types = redact_messages(
            payload.messages,
            pii_rules=runtime_cfg.pii_rules,
        )
        safe_payload = payload.model_copy(update={"messages": redacted_messages})
        prompt_summary = _summarize_messages(redacted_messages)

        try:
            enforce_blocked_topics(redacted_messages, team_ctx.blocked_topics)
        except GatewayError as exc:
            timeline.append(
                {
                    "stage": "guardrails",
                    "duration_ms": int((time.perf_counter() - guardrail_start) * 1000),
                    "pii_redacted": pii_redacted,
                    "redacted_types": redacted_types,
                    "blocked": True,
                    "error_code": exc.code,
                }
            )
            await self._emit_error_trace(
                trace_id=trace_id,
                team_ctx=team_ctx,
                requested_model=safe_payload.model,
                resolved_model=safe_payload.model,
                provider="none",
                status_code=exc.status_code,
                error_code=exc.code,
                prompt_summary=prompt_summary,
                response_summary=exc.message,
                latency_ms=int((time.perf_counter() - req_start) * 1000),
                timeline=timeline,
                pii_redacted=pii_redacted,
                redacted_types=redacted_types,
            )
            raise

        timeline.append(
            {
                "stage": "guardrails",
                "duration_ms": int((time.perf_counter() - guardrail_start) * 1000),
                "pii_redacted": pii_redacted,
                "redacted_types": redacted_types,
                "blocked": False,
            }
        )

        # 5. Semantic Cache Lookup (team-isolated pgvector, safety bypasses)
        chaos_provider = parse_chaos_header(chaos_header)
        bypass_cache, bypass_reason = should_bypass_cache(
            safe_payload,
            cache_header=cache_header,
            cache_enabled=runtime_cfg.cache_enabled,
        )
        if chaos_provider is not None and not bypass_cache:
            bypass_cache = True
            bypass_reason = "chaos_active"

        cache_start = time.perf_counter()
        if not bypass_cache:
            cache_hit_res = await self._semantic_cache.lookup(
                team_id=team_ctx.team_id,
                messages=redacted_messages,
                requested_model=safe_payload.model,
                routing_policy=team_ctx.routing_policy,
                threshold=runtime_cfg.cache_threshold,
            )
            timeline.append(
                {
                    "stage": "semantic_cache",
                    "duration_ms": int((time.perf_counter() - cache_start) * 1000),
                    "hit": cache_hit_res.hit,
                    "similarity": round(cache_hit_res.similarity, 4),
                }
            )
            if cache_hit_res.hit and cache_hit_res.response_json is not None:
                return await self._serve_cache_hit(
                    req_start=req_start,
                    trace_id=trace_id,
                    team_ctx=team_ctx,
                    payload=safe_payload,
                    prompt_summary=prompt_summary,
                    cached_payload=cache_hit_res.response_json,
                    cached_model=cache_hit_res.model or safe_payload.model,
                    pii_redacted=pii_redacted,
                    redacted_types=redacted_types,
                    runtime_cfg=runtime_cfg,
                    timeline=timeline,
                )
        else:
            timeline.append(
                {
                    "stage": "semantic_cache",
                    "duration_ms": int((time.perf_counter() - cache_start) * 1000),
                    "bypassed": True,
                    "reason": bypass_reason,
                }
            )

        # 6. Route Resolution
        route_start = time.perf_counter()
        candidates = await resolve_route_candidates(
            requested_model=safe_payload.model,
            routing_policy=team_ctx.routing_policy,
            registry=self._registry,
            redis_client=self._redis,
        )
        timeline.append(
            {
                "stage": "route_resolve",
                "duration_ms": int((time.perf_counter() - route_start) * 1000),
                "candidates": [
                    f"{c.provider_name}/{c.model_name}" for c in candidates
                ],
                "chaos_target": chaos_provider,
            }
        )

        if not candidates:
            missing_env_vars = [
                f"{pname.upper()}_API_KEY"
                for pname in self._registry.provider_names
                if (ad := self._registry.get(pname)) is not None and not ad.is_configured
            ]
            no_cred_msg = (
                f"No LLM provider credentials are configured (missing: {', '.join(missing_env_vars)}). Configure at least one provider API key."
                if missing_env_vars
                else "No registered LLM providers available"
            )
            await self._emit_error_trace(
                trace_id=trace_id,
                team_ctx=team_ctx,
                requested_model=safe_payload.model,
                resolved_model=safe_payload.model,
                provider="none",
                status_code=503,
                error_code="provider_unavailable",
                prompt_summary=prompt_summary,
                response_summary=no_cred_msg,
                latency_ms=int((time.perf_counter() - req_start) * 1000),
                timeline=timeline,
                pii_redacted=pii_redacted,
                redacted_types=redacted_types,
            )
            raise GatewayError(
                status_code=503,
                message=no_cred_msg,
                error_type="upstream_error",
                code="provider_unavailable",
            )

        if safe_payload.stream:
            return await self._execute_streaming_with_fallback(
                req_start=req_start,
                trace_id=trace_id,
                team_ctx=team_ctx,
                payload=safe_payload,
                prompt_summary=prompt_summary,
                candidates=candidates,
                chaos_provider=chaos_provider,
                bypass_cache=bypass_cache,
                runtime_cfg=runtime_cfg,
                pii_redacted=pii_redacted,
                redacted_types=redacted_types,
                timeline=timeline,
            )

        return await self._execute_non_streaming_with_fallback(
            req_start=req_start,
            trace_id=trace_id,
            team_ctx=team_ctx,
            payload=safe_payload,
            prompt_summary=prompt_summary,
            candidates=candidates,
            chaos_provider=chaos_provider,
            bypass_cache=bypass_cache,
            runtime_cfg=runtime_cfg,
            pii_redacted=pii_redacted,
            redacted_types=redacted_types,
            timeline=timeline,
        )

    async def _serve_cache_hit(
        self,
        *,
        req_start: float,
        trace_id: str,
        team_ctx: AuthenticatedTeam,
        payload: ChatCompletionRequest,
        prompt_summary: str,
        cached_payload: dict[str, Any],
        cached_model: str,
        pii_redacted: bool,
        redacted_types: list[str],
        runtime_cfg: RuntimePlatformConfig,
        timeline: list[dict[str, Any]],
    ) -> GatewayResult | GatewayStreamResult:
        """Serve a semantic cache hit as JSON or simulated OpenAI SSE stream."""
        response_model = ChatCompletionResponse.model_validate(cached_payload)
        resolved_model = response_model.model or cached_model

        total_ms = int((time.perf_counter() - req_start) * 1000)
        raw_response_text = self._extract_response_summary(response_model)
        safe_resp = redact_text(raw_response_text, runtime_cfg.pii_rules)
        merged_types = list(redacted_types)
        for label in safe_resp.redacted_types:
            if label not in merged_types:
                merged_types.append(label)
        any_redacted = pii_redacted or safe_resp.pii_redacted

        sync_pg = not self._settings.ASYNC_USAGE_WORKER_ENABLED
        await record_usage_and_spend(
            redis_client=self._redis,
            session_factory=self._session_factory,
            team_id=team_ctx.team_id,
            api_key_id=team_ctx.api_key_id,
            cost_inr=Decimal("0.000000"),
            total_tokens=0,
            sync_postgres=sync_pg,
        )

        trace_event = build_trace_event(
            trace_id=trace_id,
            team_id=team_ctx.team_id,
            api_key_id=team_ctx.api_key_id,
            requested_model=payload.model,
            resolved_model=resolved_model,
            provider="cache",
            routing_policy=team_ctx.routing_policy,
            input_tokens=0,
            output_tokens=0,
            cost_inr=0.0,
            latency_ms=total_ms,
            gateway_overhead_ms=total_ms,
            status_code=200,
            cache_hit=True,
            fallback_used=False,
            prompt_summary=prompt_summary,
            response_summary=safe_resp.text,
            pii_redacted=any_redacted,
            redacted_types=merged_types,
            usage_reconciled=sync_pg,
            timeline_json=timeline,
        )
        await publish_trace_event(self._redis, trace_event)

        if payload.stream:
            headers = {
                "X-Tomato-Trace-Id": trace_id,
                "X-Tomato-Provider": "cache",
                "X-Tomato-Model": resolved_model,
                "X-Tomato-Cache": "HIT",
                "X-Tomato-Fallback": "false",
                "X-Tomato-Gateway-Overhead-Ms": str(total_ms),
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no",
            }
            return GatewayStreamResult(
                stream=self._simulate_cached_sse(response_model, resolved_model),
                trace_id=trace_id,
                provider="cache",
                model=resolved_model,
                headers=headers,
            )

        headers = {
            "X-Tomato-Trace-Id": trace_id,
            "X-Tomato-Provider": "cache",
            "X-Tomato-Model": resolved_model,
            "X-Tomato-Cache": "HIT",
            "X-Tomato-Fallback": "false",
            "X-Tomato-Gateway-Overhead-Ms": str(total_ms),
        }
        return GatewayResult(
            response=response_model,
            trace_id=trace_id,
            provider="cache",
            model=resolved_model,
            cost_inr=Decimal("0.000000"),
            latency_ms=total_ms,
            gateway_overhead_ms=total_ms,
            headers=headers,
        )

    @staticmethod
    async def _simulate_cached_sse(
        response_model: ChatCompletionResponse,
        resolved_model: str,
    ) -> AsyncIterator[str]:
        chunk_id = f"chatcmpl_{uuid4().hex[:24]}"
        created_ts = int(time.time())
        content = (
            response_model.choices[0].message.content
            if response_model.choices
            else ""
        )
        first_frame = {
            "id": chunk_id,
            "object": "chat.completion.chunk",
            "created": created_ts,
            "model": resolved_model,
            "choices": [
                {
                    "index": 0,
                    "delta": {"role": "assistant", "content": content or ""},
                    "finish_reason": None,
                }
            ],
        }
        final_frame = {
            "id": chunk_id,
            "object": "chat.completion.chunk",
            "created": created_ts,
            "model": resolved_model,
            "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
            "usage": response_model.usage.model_dump(),
        }
        yield f"data: {json.dumps(first_frame)}\n\n"
        yield f"data: {json.dumps(final_frame)}\n\n"
        yield "data: [DONE]\n\n"

    async def _execute_non_streaming_with_fallback(
        self,
        *,
        req_start: float,
        trace_id: str,
        team_ctx: AuthenticatedTeam,
        payload: ChatCompletionRequest,
        prompt_summary: str,
        candidates: list[RouteCandidate],
        chaos_provider: str | None,
        bypass_cache: bool,
        runtime_cfg: RuntimePlatformConfig,
        pii_redacted: bool,
        redacted_types: list[str],
        timeline: list[dict[str, Any]],
    ) -> GatewayResult:
        fallback_used = False
        fallback_reason: str | None = None
        last_error: ProviderCallError | None = None

        for idx, candidate in enumerate(candidates):
            if chaos_provider == candidate.provider_name:
                if idx == 0:
                    fallback_used = True
                    fallback_reason = f"chaos_header:fail-provider={candidate.provider_name}"
                last_error = ProviderCallError(
                    status_code=503,
                    detail=f"Simulated chaos failure for provider '{candidate.provider_name}'",
                    provider=candidate.provider_name,
                    retryable=True,
                )
                timeline.append(
                    {
                        "stage": "chaos_skip",
                        "provider": candidate.provider_name,
                        "model": candidate.model_name,
                    }
                )
                continue

            allowed, cb_state = await self._cb.allow_request(candidate.provider_name)
            if not allowed:
                if idx == 0:
                    fallback_used = True
                    fallback_reason = f"circuit_open:{candidate.provider_name}"
                last_error = ProviderCallError(
                    status_code=503,
                    detail=f"Circuit breaker {cb_state} for provider '{candidate.provider_name}'",
                    provider=candidate.provider_name,
                    retryable=True,
                )
                timeline.append(
                    {
                        "stage": "circuit_breaker_skip",
                        "provider": candidate.provider_name,
                        "state": cb_state,
                    }
                )
                continue

            if idx > 0 and not fallback_used:
                fallback_used = True

            normalized_req = self._build_normalized_request(payload, candidate.model_name)
            provider_resp, upstream_ms, attempt_err = await self._call_with_single_retry(
                candidate=candidate,
                normalized_req=normalized_req,
                timeline=timeline,
            )

            if provider_resp is not None:
                await self._cb.record_success(candidate.provider_name)
                await record_provider_latency(
                    self._redis, candidate.provider_name, float(upstream_ms)
                )

                total_prompt_tokens = provider_resp.usage.prompt_tokens
                total_completion_tokens = provider_resp.usage.completion_tokens
                total_tokens = provider_resp.usage.total_tokens

                # Optional JSON Schema validation + at most 1 repair retry
                fmt_type, _ = extract_json_schema_spec(payload.response_format)
                if fmt_type is not None and not payload.tools:
                    raw_content = (
                        provider_resp.choices[0].message.content
                        if provider_resp.choices
                        else None
                    )
                    is_valid, val_err = validate_json_response(
                        raw_content, payload.response_format
                    )
                    if not is_valid:
                        timeline.append(
                            {
                                "stage": "json_schema_validate",
                                "valid": False,
                                "error": val_err,
                            }
                        )
                        if runtime_cfg.json_repair_retries >= 1:
                            repair_messages = build_json_repair_messages(
                                payload.messages,
                                raw_content,
                                val_err or "Invalid JSON",
                                payload.response_format,
                            )
                            repair_req = self._build_normalized_request(
                                payload.model_copy(update={"messages": repair_messages}),
                                candidate.model_name,
                            )
                            repair_start = time.perf_counter()
                            try:
                                repair_resp = await candidate.adapter.chat_completion(
                                    repair_req,
                                    timeout_sec=self._settings.PROVIDER_READ_TIMEOUT_SEC,
                                )
                                repair_ms = int((time.perf_counter() - repair_start) * 1000)
                                upstream_ms += repair_ms
                                total_prompt_tokens += repair_resp.usage.prompt_tokens
                                total_completion_tokens += repair_resp.usage.completion_tokens
                                total_tokens += repair_resp.usage.total_tokens

                                repaired_content = (
                                    repair_resp.choices[0].message.content
                                    if repair_resp.choices
                                    else None
                                )
                                is_valid_repaired, repaired_err = validate_json_response(
                                    repaired_content, payload.response_format
                                )
                                timeline.append(
                                    {
                                        "stage": "json_schema_repair",
                                        "duration_ms": repair_ms,
                                        "valid": is_valid_repaired,
                                        "error": repaired_err,
                                    }
                                )
                                if is_valid_repaired:
                                    provider_resp = repair_resp
                                    is_valid = True
                                else:
                                    val_err = repaired_err
                            except ProviderCallError as repair_call_err:
                                repair_ms = int((time.perf_counter() - repair_start) * 1000)
                                upstream_ms += repair_ms
                                val_err = f"Repair call failed: {repair_call_err.detail}"
                                timeline.append(
                                    {
                                        "stage": "json_schema_repair",
                                        "duration_ms": repair_ms,
                                        "valid": False,
                                        "error": val_err,
                                    }
                                )

                        if not is_valid:
                            resolved_model = provider_resp.model or candidate.model_name
                            cost_inr = calculate_cost_inr(
                                model=resolved_model,
                                prompt_tokens=total_prompt_tokens,
                                completion_tokens=total_completion_tokens,
                                usd_to_inr_rate=self._settings.USD_TO_INR_RATE,
                            )
                            sync_pg = not self._settings.ASYNC_USAGE_WORKER_ENABLED
                            await record_usage_and_spend(
                                redis_client=self._redis,
                                session_factory=self._session_factory,
                                team_id=team_ctx.team_id,
                                api_key_id=team_ctx.api_key_id,
                                cost_inr=cost_inr,
                                total_tokens=total_tokens,
                                sync_postgres=sync_pg,
                            )
                            total_ms = int((time.perf_counter() - req_start) * 1000)
                            await self._emit_error_trace(
                                trace_id=trace_id,
                                team_ctx=team_ctx,
                                requested_model=payload.model,
                                resolved_model=resolved_model,
                                provider=candidate.provider_name,
                                status_code=502,
                                error_code="json_schema_validation_failed",
                                prompt_summary=prompt_summary,
                                response_summary=val_err or "JSON schema validation failed",
                                latency_ms=total_ms,
                                timeline=timeline,
                                fallback_used=fallback_used,
                                fallback_reason=fallback_reason,
                                pii_redacted=pii_redacted,
                                redacted_types=redacted_types,
                                input_tokens=total_prompt_tokens,
                                output_tokens=total_completion_tokens,
                                cost_inr=float(cost_inr),
                                usage_reconciled=sync_pg,
                            )
                            raise GatewayError(
                                status_code=502,
                                message=f"JSON schema validation failed: {val_err}",
                                error_type="upstream_error",
                                code="json_schema_validation_failed",
                            )
                    else:
                        timeline.append({"stage": "json_schema_validate", "valid": True})

                resolved_model = provider_resp.model or candidate.model_name
                cost_inr = calculate_cost_inr(
                    model=resolved_model,
                    prompt_tokens=total_prompt_tokens,
                    completion_tokens=total_completion_tokens,
                    usd_to_inr_rate=self._settings.USD_TO_INR_RATE,
                )

                sync_pg = not self._settings.ASYNC_USAGE_WORKER_ENABLED
                await record_usage_and_spend(
                    redis_client=self._redis,
                    session_factory=self._session_factory,
                    team_id=team_ctx.team_id,
                    api_key_id=team_ctx.api_key_id,
                    cost_inr=cost_inr,
                    total_tokens=total_tokens,
                    sync_postgres=sync_pg,
                )

                response_model = ChatCompletionResponse(
                    id=provider_resp.id,
                    object="chat.completion",
                    created=provider_resp.created,
                    model=resolved_model,
                    choices=[
                        ChatCompletionChoice(
                            index=choice.index,
                            message=ChatCompletionResponseMessage(
                                role=choice.message.role,
                                content=choice.message.content,
                                tool_calls=choice.message.tool_calls,
                            ),
                            finish_reason=choice.finish_reason,
                        )
                        for choice in provider_resp.choices
                    ],
                    usage=UsageInfo(
                        prompt_tokens=total_prompt_tokens,
                        completion_tokens=total_completion_tokens,
                        total_tokens=total_tokens,
                    ),
                )

                # Store in semantic cache if cacheable and not a fallback/tool-call response
                has_tool_calls = any(c.message.tool_calls for c in response_model.choices)
                if not bypass_cache and not fallback_used and not has_tool_calls:
                    await self._semantic_cache.store(
                        team_id=team_ctx.team_id,
                        messages=payload.messages,
                        requested_model=payload.model,
                        routing_policy=team_ctx.routing_policy,
                        response_json=response_model.model_dump(),
                        resolved_model=resolved_model,
                        provider=candidate.provider_name,
                        ttl_minutes=runtime_cfg.cache_ttl_minutes,
                    )

                total_ms = int((time.perf_counter() - req_start) * 1000)
                gateway_overhead_ms = max(0, total_ms - upstream_ms)
                raw_response_text = self._extract_response_summary(response_model)
                safe_resp = redact_text(raw_response_text, runtime_cfg.pii_rules)
                merged_types = list(redacted_types)
                for label in safe_resp.redacted_types:
                    if label not in merged_types:
                        merged_types.append(label)
                any_redacted = pii_redacted or safe_resp.pii_redacted

                trace_event = build_trace_event(
                    trace_id=trace_id,
                    team_id=team_ctx.team_id,
                    api_key_id=team_ctx.api_key_id,
                    requested_model=payload.model,
                    resolved_model=resolved_model,
                    provider=candidate.provider_name,
                    routing_policy=team_ctx.routing_policy,
                    input_tokens=total_prompt_tokens,
                    output_tokens=total_completion_tokens,
                    cost_inr=float(cost_inr),
                    latency_ms=total_ms,
                    gateway_overhead_ms=gateway_overhead_ms,
                    status_code=200,
                    fallback_used=fallback_used,
                    fallback_reason=fallback_reason,
                    prompt_summary=prompt_summary,
                    response_summary=safe_resp.text,
                    pii_redacted=any_redacted,
                    redacted_types=merged_types,
                    usage_reconciled=sync_pg,
                    timeline_json=timeline,
                )
                await publish_trace_event(self._redis, trace_event)

                headers = {
                    "X-Tomato-Trace-Id": trace_id,
                    "X-Tomato-Provider": candidate.provider_name,
                    "X-Tomato-Model": resolved_model,
                    "X-Tomato-Cache": "BYPASS" if bypass_cache else "MISS",
                    "X-Tomato-Fallback": "true" if fallback_used else "false",
                    "X-Tomato-Gateway-Overhead-Ms": str(gateway_overhead_ms),
                }

                return GatewayResult(
                    response=response_model,
                    trace_id=trace_id,
                    provider=candidate.provider_name,
                    model=resolved_model,
                    cost_inr=cost_inr,
                    latency_ms=total_ms,
                    gateway_overhead_ms=gateway_overhead_ms,
                    headers=headers,
                )

            # Candidate failed
            if attempt_err is not None:
                if not (
                    attempt_err.status_code == 503
                    and not attempt_err.retryable
                    and "is not configured" in attempt_err.detail
                ):
                    await self._cb.record_failure(candidate.provider_name)
                last_error = attempt_err
                if idx == 0:
                    fallback_used = True
                    fallback_reason = (
                        f"upstream_error:{candidate.provider_name}:{attempt_err.status_code}"
                    )

        # All candidates failed or skipped
        total_ms = int((time.perf_counter() - req_start) * 1000)
        err_detail = last_error.detail if last_error else "All providers unavailable"
        failed_provider = last_error.provider if last_error else "none"
        await self._emit_error_trace(
            trace_id=trace_id,
            team_ctx=team_ctx,
            requested_model=payload.model,
            resolved_model=candidates[0].model_name,
            provider=failed_provider,
            status_code=503,
            error_code="provider_unavailable",
            fallback_used=fallback_used,
            fallback_reason=fallback_reason,
            prompt_summary=prompt_summary,
            response_summary=err_detail,
            latency_ms=total_ms,
            timeline=timeline,
            pii_redacted=pii_redacted,
            redacted_types=redacted_types,
        )
        raise GatewayError(
            status_code=503,
            message=f"All upstream providers failed: {err_detail}",
            error_type="upstream_error",
            code="provider_unavailable",
        )

    async def _call_with_single_retry(
        self,
        *,
        candidate: RouteCandidate,
        normalized_req: NormalizedChatRequest,
        timeline: list[dict[str, Any]],
    ) -> tuple[NormalizedChatResponse | None, int, ProviderCallError | None]:
        total_upstream_ms = 0
        last_err: ProviderCallError | None = None

        for attempt in range(2):
            call_start = time.perf_counter()
            try:
                resp = await candidate.adapter.chat_completion(
                    normalized_req,
                    timeout_sec=self._settings.PROVIDER_READ_TIMEOUT_SEC,
                )
                call_ms = int((time.perf_counter() - call_start) * 1000)
                total_upstream_ms += call_ms
                timeline.append(
                    {
                        "stage": "provider_call",
                        "provider": candidate.provider_name,
                        "model": candidate.model_name,
                        "attempt": attempt + 1,
                        "duration_ms": call_ms,
                    }
                )
                return resp, total_upstream_ms, None
            except ProviderCallError as exc:
                call_ms = int((time.perf_counter() - call_start) * 1000)
                total_upstream_ms += call_ms
                last_err = exc
                timeline.append(
                    {
                        "stage": "provider_call",
                        "provider": candidate.provider_name,
                        "model": candidate.model_name,
                        "attempt": attempt + 1,
                        "duration_ms": call_ms,
                        "error": exc.detail,
                        "status_code": exc.status_code,
                    }
                )
                if attempt == 0 and exc.retryable:
                    backoff = self._jittered_backoff_sec()
                    if backoff > 0:
                        await asyncio.sleep(backoff)
                    continue
                break

        return None, total_upstream_ms, last_err

    async def _execute_streaming_with_fallback(
        self,
        *,
        req_start: float,
        trace_id: str,
        team_ctx: AuthenticatedTeam,
        payload: ChatCompletionRequest,
        prompt_summary: str,
        candidates: list[RouteCandidate],
        chaos_provider: str | None,
        bypass_cache: bool,
        runtime_cfg: RuntimePlatformConfig,
        pii_redacted: bool,
        redacted_types: list[str],
        timeline: list[dict[str, Any]],
    ) -> GatewayStreamResult:
        fallback_used = False
        fallback_reason: str | None = None
        last_error: ProviderCallError | None = None

        for idx, candidate in enumerate(candidates):
            if chaos_provider == candidate.provider_name:
                if idx == 0:
                    fallback_used = True
                    fallback_reason = f"chaos_header:fail-provider={candidate.provider_name}"
                last_error = ProviderCallError(
                    status_code=503,
                    detail=f"Simulated chaos failure for provider '{candidate.provider_name}'",
                    provider=candidate.provider_name,
                    retryable=True,
                )
                timeline.append(
                    {
                        "stage": "chaos_skip",
                        "provider": candidate.provider_name,
                        "model": candidate.model_name,
                    }
                )
                continue

            allowed, cb_state = await self._cb.allow_request(candidate.provider_name)
            if not allowed:
                if idx == 0:
                    fallback_used = True
                    fallback_reason = f"circuit_open:{candidate.provider_name}"
                last_error = ProviderCallError(
                    status_code=503,
                    detail=f"Circuit breaker {cb_state} for provider '{candidate.provider_name}'",
                    provider=candidate.provider_name,
                    retryable=True,
                )
                timeline.append(
                    {
                        "stage": "circuit_breaker_skip",
                        "provider": candidate.provider_name,
                        "state": cb_state,
                    }
                )
                continue

            if idx > 0 and not fallback_used:
                fallback_used = True

            normalized_req = self._build_normalized_request(payload, candidate.model_name)
            stream_iter, first_chunk, first_chunk_ms, pending_roles, sent_roles, attempt_err = (
                await self._open_stream_first_chunk(
                    candidate=candidate,
                    normalized_req=normalized_req,
                    timeline=timeline,
                )
            )

            if stream_iter is not None and first_chunk is not None:
                resolved_model = first_chunk.model or candidate.model_name
                gateway_overhead_ms = max(
                    0, int((time.perf_counter() - req_start) * 1000) - first_chunk_ms
                )
                headers = {
                    "X-Tomato-Trace-Id": trace_id,
                    "X-Tomato-Provider": candidate.provider_name,
                    "X-Tomato-Model": resolved_model,
                    "X-Tomato-Cache": "BYPASS" if bypass_cache else "MISS",
                    "X-Tomato-Fallback": "true" if fallback_used else "false",
                    "X-Tomato-Gateway-Overhead-Ms": str(gateway_overhead_ms),
                    "Cache-Control": "no-cache",
                    "X-Accel-Buffering": "no",
                }

                sse_gen = self._stream_and_finalize(
                    req_start=req_start,
                    stream_start=time.perf_counter() - (first_chunk_ms / 1000.0),
                    gateway_overhead_ms=gateway_overhead_ms,
                    trace_id=trace_id,
                    team_ctx=team_ctx,
                    payload=payload,
                    prompt_summary=prompt_summary,
                    candidate=candidate,
                    resolved_model=resolved_model,
                    first_chunk=first_chunk,
                    stream_iter=stream_iter,
                    pending_roles=pending_roles,
                    sent_roles=sent_roles,
                    fallback_used=fallback_used,
                    fallback_reason=fallback_reason,
                    bypass_cache=bypass_cache,
                    runtime_cfg=runtime_cfg,
                    pii_redacted=pii_redacted,
                    redacted_types=redacted_types,
                    timeline=timeline,
                )

                return GatewayStreamResult(
                    stream=sse_gen,
                    trace_id=trace_id,
                    provider=candidate.provider_name,
                    model=resolved_model,
                    headers=headers,
                )

            if attempt_err is not None:
                if not (
                    attempt_err.status_code == 503
                    and not attempt_err.retryable
                    and "is not configured" in attempt_err.detail
                ):
                    await self._cb.record_failure(candidate.provider_name)
                last_error = attempt_err
                if idx == 0:
                    fallback_used = True
                    fallback_reason = (
                        f"upstream_error:{candidate.provider_name}:{attempt_err.status_code}"
                    )

        total_ms = int((time.perf_counter() - req_start) * 1000)
        err_detail = last_error.detail if last_error else "All providers unavailable"
        failed_provider = last_error.provider if last_error else "none"
        await self._emit_error_trace(
            trace_id=trace_id,
            team_ctx=team_ctx,
            requested_model=payload.model,
            resolved_model=candidates[0].model_name,
            provider=failed_provider,
            status_code=503,
            error_code="provider_unavailable",
            fallback_used=fallback_used,
            fallback_reason=fallback_reason,
            prompt_summary=prompt_summary,
            response_summary=err_detail,
            latency_ms=total_ms,
            timeline=timeline,
            pii_redacted=pii_redacted,
            redacted_types=redacted_types,
        )
        raise GatewayError(
            status_code=503,
            message=f"All upstream providers failed: {err_detail}",
            error_type="upstream_error",
            code="provider_unavailable",
        )

    async def _open_stream_first_chunk(
        self,
        *,
        candidate: RouteCandidate,
        normalized_req: NormalizedChatRequest,
        timeline: list[dict[str, Any]],
    ) -> tuple[
        AsyncIterator[NormalizedStreamChunk] | None,
        NormalizedStreamChunk | None,
        int,
        dict[int, str],
        set[int],
        ProviderCallError | None,
    ]:
        """Buffer the first meaningful SSE chunk before committing HTTP 200 so pre-first-byte errors fall back."""
        last_err: ProviderCallError | None = None

        for attempt in range(2):
            call_start = time.perf_counter()
            pending_roles: dict[int, str] = {}
            sent_roles: set[int] = set()
            stream_iter = candidate.adapter.chat_completion_stream(
                normalized_req,
                timeout_sec=self._settings.PROVIDER_STREAM_TIMEOUT_SEC,
            )
            try:
                first_chunk: NormalizedStreamChunk | None = None
                while first_chunk is None:
                    raw_first = await anext(stream_iter)
                    first_chunk = filter_normalized_stream_chunk(
                        raw_first,
                        pending_roles=pending_roles,
                        sent_roles=sent_roles,
                    )
                first_ms = int((time.perf_counter() - call_start) * 1000)
                timeline.append(
                    {
                        "stage": "provider_stream_open",
                        "provider": candidate.provider_name,
                        "model": candidate.model_name,
                        "attempt": attempt + 1,
                        "duration_ms": first_ms,
                    }
                )
                return stream_iter, first_chunk, first_ms, pending_roles, sent_roles, None
            except StopAsyncIteration:
                await self._close_async_iter(stream_iter)
                call_ms = int((time.perf_counter() - call_start) * 1000)
                last_err = ProviderCallError(
                    status_code=502,
                    detail=f"Provider '{candidate.provider_name}' returned an empty stream",
                    provider=candidate.provider_name,
                    retryable=True,
                )
                timeline.append(
                    {
                        "stage": "provider_stream_open",
                        "provider": candidate.provider_name,
                        "attempt": attempt + 1,
                        "duration_ms": call_ms,
                        "error": last_err.detail,
                    }
                )
            except ProviderCallError as exc:
                await self._close_async_iter(stream_iter)
                call_ms = int((time.perf_counter() - call_start) * 1000)
                last_err = exc
                timeline.append(
                    {
                        "stage": "provider_stream_open",
                        "provider": candidate.provider_name,
                        "attempt": attempt + 1,
                        "duration_ms": call_ms,
                        "error": exc.detail,
                        "status_code": exc.status_code,
                    }
                )
                if attempt == 0 and exc.retryable:
                    backoff = self._jittered_backoff_sec()
                    if backoff > 0:
                        await asyncio.sleep(backoff)
                    continue
                break

            if attempt == 0 and last_err and last_err.retryable:
                backoff = self._jittered_backoff_sec()
                if backoff > 0:
                    await asyncio.sleep(backoff)
                continue
            break

        return None, None, 0, {}, set(), last_err

    @staticmethod
    async def _close_async_iter(stream_iter: AsyncIterator[NormalizedStreamChunk]) -> None:
        aclose = getattr(stream_iter, "aclose", None)
        if callable(aclose):
            try:
                await aclose()
            except Exception:
                pass

    async def _stream_and_finalize(
        self,
        *,
        req_start: float,
        stream_start: float,
        gateway_overhead_ms: int,
        trace_id: str,
        team_ctx: AuthenticatedTeam,
        payload: ChatCompletionRequest,
        prompt_summary: str,
        candidate: RouteCandidate,
        resolved_model: str,
        first_chunk: NormalizedStreamChunk,
        stream_iter: AsyncIterator[NormalizedStreamChunk],
        pending_roles: dict[int, str] | None = None,
        sent_roles: set[int] | None = None,
        fallback_used: bool,
        fallback_reason: str | None,
        bypass_cache: bool,
        runtime_cfg: RuntimePlatformConfig,
        pii_redacted: bool,
        redacted_types: list[str],
        timeline: list[dict[str, Any]],
    ) -> AsyncIterator[str]:
        pending_roles = pending_roles if pending_roles is not None else {}
        sent_roles = sent_roles if sent_roles is not None else set()
        collected_text: list[str] = []
        collected_tool_names: list[str] = []
        latest_usage: NormalizedUsage | None = first_chunk.usage
        stream_failed = False
        stream_error_detail: str | None = None

        def _capture_chunk(chunk: NormalizedStreamChunk) -> None:
            nonlocal latest_usage, resolved_model
            if chunk.model:
                resolved_model = chunk.model
            if chunk.usage is not None:
                latest_usage = chunk.usage
            for choice in chunk.choices:
                if choice.delta.content:
                    collected_text.append(choice.delta.content)
                if choice.delta.tool_calls:
                    for tc in choice.delta.tool_calls:
                        fn_name = (tc.get("function") or {}).get("name")
                        if fn_name:
                            collected_tool_names.append(str(fn_name))

        try:
            _capture_chunk(first_chunk)
            yield f"data: {json.dumps(first_chunk.to_openai_dict())}\n\n"

            async for raw_chunk in stream_iter:
                chunk = filter_normalized_stream_chunk(
                    raw_chunk,
                    pending_roles=pending_roles,
                    sent_roles=sent_roles,
                )
                if chunk is None:
                    continue
                _capture_chunk(chunk)
                yield f"data: {json.dumps(chunk.to_openai_dict())}\n\n"

            yield "data: [DONE]\n\n"
        except ProviderCallError as exc:
            stream_failed = True
            stream_error_detail = exc.detail
            logger.warning(
                "Mid-stream provider failure on %s: %s", candidate.provider_name, exc.detail
            )
            await self._cb.record_failure(candidate.provider_name)
        except Exception as exc:
            stream_failed = True
            stream_error_detail = str(exc)
            logger.warning(
                "Unexpected mid-stream error on %s: %s", candidate.provider_name, exc
            )
        finally:
            await self._close_async_iter(stream_iter)

            total_ms = int((time.perf_counter() - req_start) * 1000)
            upstream_ms = max(1, int((time.perf_counter() - stream_start) * 1000))
            response_text = "".join(collected_text)
            if not response_text and collected_tool_names:
                response_text = f"[tool_calls: {', '.join(collected_tool_names)}]"

            if latest_usage is not None and latest_usage.total_tokens > 0:
                prompt_tokens = latest_usage.prompt_tokens
                completion_tokens = latest_usage.completion_tokens
                total_tokens = latest_usage.total_tokens
            else:
                prompt_tokens = _estimate_prompt_tokens(payload.messages)
                completion_tokens = max(1, len(response_text) // 4) if response_text else 0
                total_tokens = prompt_tokens + completion_tokens

            cost_inr = calculate_cost_inr(
                model=resolved_model,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                usd_to_inr_rate=self._settings.USD_TO_INR_RATE,
            )

            if not stream_failed:
                await self._cb.record_success(candidate.provider_name)
                await record_provider_latency(
                    self._redis, candidate.provider_name, float(upstream_ms)
                )

                if not bypass_cache and not fallback_used and not collected_tool_names and response_text:
                    cached_completion = ChatCompletionResponse(
                        id=f"chatcmpl_{uuid4().hex[:24]}",
                        object="chat.completion",
                        created=int(time.time()),
                        model=resolved_model,
                        choices=[
                            ChatCompletionChoice(
                                index=0,
                                message=ChatCompletionResponseMessage(
                                    role="assistant",
                                    content=response_text,
                                ),
                                finish_reason="stop",
                            )
                        ],
                        usage=UsageInfo(
                            prompt_tokens=prompt_tokens,
                            completion_tokens=completion_tokens,
                            total_tokens=total_tokens,
                        ),
                    )
                    await self._semantic_cache.store(
                        team_id=team_ctx.team_id,
                        messages=payload.messages,
                        requested_model=payload.model,
                        routing_policy=team_ctx.routing_policy,
                        response_json=cached_completion.model_dump(),
                        resolved_model=resolved_model,
                        provider=candidate.provider_name,
                        ttl_minutes=runtime_cfg.cache_ttl_minutes,
                    )

            sync_pg = not self._settings.ASYNC_USAGE_WORKER_ENABLED
            await record_usage_and_spend(
                redis_client=self._redis,
                session_factory=self._session_factory,
                team_id=team_ctx.team_id,
                api_key_id=team_ctx.api_key_id,
                cost_inr=cost_inr,
                total_tokens=total_tokens,
                sync_postgres=sync_pg,
            )

            raw_summary = stream_error_detail if stream_failed else response_text
            safe_resp = redact_text(raw_summary or "", runtime_cfg.pii_rules)
            merged_types = list(redacted_types)
            for label in safe_resp.redacted_types:
                if label not in merged_types:
                    merged_types.append(label)
            any_redacted = pii_redacted or safe_resp.pii_redacted

            trace_event = build_trace_event(
                trace_id=trace_id,
                team_id=team_ctx.team_id,
                api_key_id=team_ctx.api_key_id,
                requested_model=payload.model,
                resolved_model=resolved_model,
                provider=candidate.provider_name,
                routing_policy=team_ctx.routing_policy,
                input_tokens=prompt_tokens,
                output_tokens=completion_tokens,
                cost_inr=float(cost_inr),
                latency_ms=total_ms,
                gateway_overhead_ms=gateway_overhead_ms,
                status_code=502 if stream_failed else 200,
                error_code="stream_interrupted" if stream_failed else None,
                fallback_used=fallback_used,
                fallback_reason=fallback_reason,
                prompt_summary=prompt_summary,
                response_summary=safe_resp.text,
                pii_redacted=any_redacted,
                redacted_types=merged_types,
                usage_reconciled=sync_pg,
                timeline_json=timeline,
            )
            await publish_trace_event(self._redis, trace_event)

    @staticmethod
    def _extract_response_summary(response_model: ChatCompletionResponse) -> str:
        if not response_model.choices:
            return ""
        msg = response_model.choices[0].message
        if msg.content:
            return msg.content
        if msg.tool_calls:
            names = [
                str((tc.get("function") or {}).get("name", "unknown"))
                for tc in msg.tool_calls
            ]
            return f"[tool_calls: {', '.join(names)}]"
        return ""

    async def _emit_error_trace(
        self,
        *,
        trace_id: str,
        team_ctx: AuthenticatedTeam,
        requested_model: str,
        resolved_model: str,
        provider: str,
        status_code: int,
        error_code: str,
        prompt_summary: str,
        response_summary: str,
        latency_ms: int,
        timeline: list[dict[str, Any]],
        fallback_used: bool = False,
        fallback_reason: str | None = None,
        pii_redacted: bool = False,
        redacted_types: list[str] | None = None,
        input_tokens: int = 0,
        output_tokens: int = 0,
        cost_inr: float = 0.0,
        usage_reconciled: bool = True,
    ) -> None:
        event = build_trace_event(
            trace_id=trace_id,
            team_id=team_ctx.team_id,
            api_key_id=team_ctx.api_key_id,
            requested_model=requested_model,
            resolved_model=resolved_model,
            provider=provider,
            routing_policy=team_ctx.routing_policy,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost_inr=cost_inr,
            latency_ms=latency_ms,
            gateway_overhead_ms=latency_ms,
            status_code=status_code,
            error_code=error_code,
            fallback_used=fallback_used,
            fallback_reason=fallback_reason,
            prompt_summary=prompt_summary,
            response_summary=response_summary,
            pii_redacted=pii_redacted,
            redacted_types=redacted_types,
            usage_reconciled=usage_reconciled,
            timeline_json=timeline,
        )
        await publish_trace_event(self._redis, event)
