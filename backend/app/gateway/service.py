"""Core gateway hot-path orchestration service (Session 2 scope)."""

from decimal import Decimal
import time
from dataclasses import dataclass
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.core.errors import GatewayError
from app.core.pricing import calculate_cost_inr
from app.gateway.auth import AuthenticatedTeam, authenticate_api_key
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
    NormalizedMessage,
    ProviderCallError,
)
from app.providers.registry import ProviderRegistry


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


@dataclass(frozen=True)
class GatewayResult:
    """Result returned by GatewayService for HTTP serialization."""

    response: ChatCompletionResponse
    trace_id: str
    provider: str
    model: str
    cost_inr: Decimal
    latency_ms: int
    gateway_overhead_ms: int
    headers: dict[str, str]


class GatewayService:
    """Orchestrates authentication, model resolution, provider invocation, and trace emission."""

    def __init__(
        self,
        *,
        settings: Settings,
        redis_client: Any,
        session_factory: async_sessionmaker[AsyncSession],
        provider_registry: ProviderRegistry,
    ) -> None:
        self._settings = settings
        self._redis = redis_client
        self._session_factory = session_factory
        self._registry = provider_registry

    async def handle_chat_completion(
        self,
        authorization: str | None,
        payload: ChatCompletionRequest,
    ) -> GatewayResult:
        """Process a non-streaming POST /v1/chat/completions request."""
        req_start = time.perf_counter()
        trace_id = generate_trace_id()
        timeline: list[dict[str, Any]] = []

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

        if payload.stream:
            await self._emit_error_trace(
                trace_id=trace_id,
                team_ctx=team_ctx,
                requested_model=payload.model,
                resolved_model=payload.model,
                provider="none",
                status_code=400,
                error_code="unsupported_parameter",
                prompt_summary=_summarize_messages(payload.messages),
                response_summary="Streaming is not enabled in Session 2",
                latency_ms=int((time.perf_counter() - req_start) * 1000),
                timeline=timeline,
            )
            raise GatewayError(
                status_code=400,
                message="Streaming (stream=true) is not supported in Session 2",
                error_type="invalid_request_error",
                code="unsupported_parameter",
                param="stream",
            )

        route_start = time.perf_counter()
        try:
            target = self._registry.resolve(payload.model, team_ctx.routing_policy)
        except KeyError as exc:
            await self._emit_error_trace(
                trace_id=trace_id,
                team_ctx=team_ctx,
                requested_model=payload.model,
                resolved_model=payload.model,
                provider="none",
                status_code=503,
                error_code="provider_unavailable",
                prompt_summary=_summarize_messages(payload.messages),
                response_summary=str(exc),
                latency_ms=int((time.perf_counter() - req_start) * 1000),
                timeline=timeline,
            )
            raise GatewayError(
                status_code=503,
                message=str(exc),
                error_type="upstream_error",
                code="provider_unavailable",
            ) from exc

        timeline.append(
            {
                "stage": "route_resolve",
                "duration_ms": int((time.perf_counter() - route_start) * 1000),
                "provider": target.provider_name,
                "model": target.model_name,
            }
        )

        normalized_req = NormalizedChatRequest(
            model=target.model_name,
            messages=[
                NormalizedMessage(
                    role=msg.role,
                    content=msg.content,
                    name=msg.name,
                )
                for msg in payload.messages
            ],
            temperature=payload.temperature,
            max_tokens=payload.max_tokens,
            top_p=payload.top_p,
            stop=payload.stop,
            stream=False,
            user=payload.user,
        )

        upstream_start = time.perf_counter()
        try:
            provider_resp = await target.adapter.chat_completion(normalized_req)
        except ProviderCallError as exc:
            upstream_ms = int((time.perf_counter() - upstream_start) * 1000)
            total_ms = int((time.perf_counter() - req_start) * 1000)
            mapped_status = (
                exc.status_code
                if exc.status_code in (400, 422, 502, 503)
                else 502
            )
            error_code = "provider_unavailable" if mapped_status in (502, 503) else "provider_error"
            timeline.append(
                {
                    "stage": "provider_call",
                    "duration_ms": upstream_ms,
                    "provider": target.provider_name,
                    "error": exc.detail,
                }
            )
            await self._emit_error_trace(
                trace_id=trace_id,
                team_ctx=team_ctx,
                requested_model=payload.model,
                resolved_model=target.model_name,
                provider=target.provider_name,
                status_code=mapped_status,
                error_code=error_code,
                prompt_summary=_summarize_messages(payload.messages),
                response_summary=exc.detail,
                latency_ms=total_ms,
                timeline=timeline,
            )
            raise GatewayError(
                status_code=mapped_status,
                message=f"Upstream provider '{target.provider_name}' error: {exc.detail}",
                error_type="upstream_error",
                code=error_code,
            ) from exc

        upstream_ms = int((time.perf_counter() - upstream_start) * 1000)
        timeline.append(
            {
                "stage": "provider_call",
                "duration_ms": upstream_ms,
                "provider": target.provider_name,
                "model": target.model_name,
            }
        )

        cost_inr = calculate_cost_inr(
            model=target.model_name,
            prompt_tokens=provider_resp.usage.prompt_tokens,
            completion_tokens=provider_resp.usage.completion_tokens,
            usd_to_inr_rate=self._settings.USD_TO_INR_RATE,
        )

        response_model = ChatCompletionResponse(
            id=provider_resp.id,
            object="chat.completion",
            created=provider_resp.created,
            model=provider_resp.model,
            choices=[
                ChatCompletionChoice(
                    index=choice.index,
                    message=ChatCompletionResponseMessage(
                        role=choice.message.role,
                        content=choice.message.content,
                    ),
                    finish_reason=choice.finish_reason,
                )
                for choice in provider_resp.choices
            ],
            usage=UsageInfo(
                prompt_tokens=provider_resp.usage.prompt_tokens,
                completion_tokens=provider_resp.usage.completion_tokens,
                total_tokens=provider_resp.usage.total_tokens,
            ),
        )

        total_ms = int((time.perf_counter() - req_start) * 1000)
        gateway_overhead_ms = max(0, total_ms - upstream_ms)
        response_text = (
            response_model.choices[0].message.content or ""
            if response_model.choices
            else ""
        )

        trace_event = build_trace_event(
            trace_id=trace_id,
            team_id=team_ctx.team_id,
            api_key_id=team_ctx.api_key_id,
            requested_model=payload.model,
            resolved_model=target.model_name,
            provider=target.provider_name,
            routing_policy=team_ctx.routing_policy,
            input_tokens=response_model.usage.prompt_tokens,
            output_tokens=response_model.usage.completion_tokens,
            cost_inr=float(cost_inr),
            latency_ms=total_ms,
            gateway_overhead_ms=gateway_overhead_ms,
            status_code=200,
            prompt_summary=_summarize_messages(payload.messages),
            response_summary=response_text,
            timeline_json=timeline,
        )
        await publish_trace_event(self._redis, trace_event)

        headers = {
            "X-Tomato-Trace-Id": trace_id,
            "X-Tomato-Provider": target.provider_name,
            "X-Tomato-Model": target.model_name,
            "X-Tomato-Cache": "MISS",
            "X-Tomato-Fallback": "false",
            "X-Tomato-Gateway-Overhead-Ms": str(gateway_overhead_ms),
        }

        return GatewayResult(
            response=response_model,
            trace_id=trace_id,
            provider=target.provider_name,
            model=target.model_name,
            cost_inr=cost_inr,
            latency_ms=total_ms,
            gateway_overhead_ms=gateway_overhead_ms,
            headers=headers,
        )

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
    ) -> None:
        event = build_trace_event(
            trace_id=trace_id,
            team_id=team_ctx.team_id,
            api_key_id=team_ctx.api_key_id,
            requested_model=requested_model,
            resolved_model=resolved_model,
            provider=provider,
            routing_policy=team_ctx.routing_policy,
            input_tokens=0,
            output_tokens=0,
            cost_inr=0.0,
            latency_ms=latency_ms,
            gateway_overhead_ms=latency_ms,
            status_code=status_code,
            error_code=error_code,
            prompt_summary=prompt_summary,
            response_summary=response_summary,
            timeline_json=timeline,
        )
        await publish_trace_event(self._redis, event)
