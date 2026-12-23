"""Non-blocking Redis Streams trace event publisher."""

from datetime import datetime, timezone
import json
import logging
from typing import Any
from uuid import uuid4

from app.gateway.guardrails import redact_text

logger = logging.getLogger(__name__)

TRACE_STREAM_KEY = "tomato:traces"
TRACE_STREAM_MAXLEN = 10_000


def generate_trace_id() -> str:
    """Generate a trace identifier prefixed with `tr_`."""
    return f"tr_{uuid4().hex[:16]}"


def build_trace_event(
    *,
    trace_id: str,
    team_id: str,
    api_key_id: str | None,
    requested_model: str,
    resolved_model: str,
    provider: str,
    routing_policy: str,
    input_tokens: int,
    output_tokens: int,
    cost_inr: float,
    latency_ms: int,
    gateway_overhead_ms: int,
    status_code: int,
    prompt_summary: str,
    response_summary: str,
    error_code: str | None = None,
    cache_hit: bool = False,
    fallback_used: bool = False,
    fallback_reason: str | None = None,
    pii_redacted: bool = False,
    redacted_types: list[str] | None = None,
    usage_reconciled: bool = True,
    timeline_json: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Construct a structured trace payload compatible with the `traces` table."""
    safe_prompt = redact_text(prompt_summary)
    safe_response = redact_text(response_summary)
    merged_types = list(redacted_types or [])
    for label in (*safe_prompt.redacted_types, *safe_response.redacted_types):
        if label not in merged_types:
            merged_types.append(label)
    any_redacted = pii_redacted or safe_prompt.pii_redacted or safe_response.pii_redacted

    return {
        "id": trace_id,
        "team_id": team_id,
        "api_key_id": api_key_id,
        "request_route": "/v1/chat/completions",
        "requested_model": requested_model,
        "resolved_model": resolved_model,
        "provider": provider,
        "routing_policy": routing_policy,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "cost_inr": cost_inr,
        "latency_ms": latency_ms,
        "gateway_overhead_ms": gateway_overhead_ms,
        "cache_hit": cache_hit,
        "fallback_used": fallback_used,
        "fallback_reason": fallback_reason,
        "status_code": status_code,
        "error_code": error_code,
        "pii_redacted": any_redacted,
        "redacted_types": merged_types,
        "prompt_redacted": safe_prompt.text[:500],
        "response_redacted": safe_response.text[:500],
        "timeline_json": timeline_json or [],
        "usage_reconciled": usage_reconciled,
        "is_demo_seed": False,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }


async def publish_trace_event(
    redis_client: Any,
    trace_payload: dict[str, Any],
) -> str | None:
    """Publish a trace event via `XADD tomato:traces` without failing the request."""
    try:
        serialized = json.dumps(trace_payload, default=str)
        stream_id = await redis_client.xadd(
            TRACE_STREAM_KEY,
            {"data": serialized},
            maxlen=TRACE_STREAM_MAXLEN,
            approximate=True,
        )
        return str(stream_id)
    except Exception as exc:
        logger.warning("Failed to publish trace event to Redis stream: %s", exc)
        return None
