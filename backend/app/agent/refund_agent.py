"""Reference Refund Resolution Agent communicating exclusively via POST /v1/chat/completions."""

from decimal import Decimal
import json
import logging
from typing import Any
from uuid import uuid4

from fastapi import FastAPI
import httpx
from sqlalchemy import select

from app.agent.tools import REFUND_AGENT_TOOLS, execute_refund_tool
from app.core.config import is_production_env
from app.core.security import generate_api_key, hash_api_key, mask_api_key
from app.db.models import ApiKey, Team
from app.prompts.service import get_production_prompt

logger = logging.getLogger(__name__)

_DEFAULT_SYSTEM_PROMPT = (
    "You are a professional refund-resolution assistant for Tomato.\n\n"
    "Always call the provided order tools (get_order_details, check_refund_status, "
    "initiate_refund_request) when an order ID is mentioned.\n\n"
    "Never promise a refund unless the order is eligible according to tool output.\n\n"
    "Explain refund status clearly and politely without exposing internal system IDs."
)

_SEED_CS_TEAM_ID = "tm_cs_01"
_SEED_CS_KEY_TOKEN = "seed-nonsecret-key-1-refund-agent"


async def _resolve_agent_api_key(app: FastAPI) -> str:
    """Resolve or provision an active Customer Support Bearer key for gateway calls."""
    settings = app.state.settings
    if settings.AGENT_API_KEY and settings.AGENT_API_KEY.strip():
        return settings.AGENT_API_KEY.strip()

    cached_key = getattr(app.state, "agent_runtime_api_key", None)
    if cached_key:
        return cached_key

    session_factory = app.state.db_session_factory
    async with session_factory() as session:
        # Use seeded Customer Support key only in non-production environments.
        if not is_production_env(settings):
            seeded_hash = hash_api_key(_SEED_CS_KEY_TOKEN)
            seeded_row = await session.scalar(
                select(ApiKey).where(ApiKey.key_hash == seeded_hash, ApiKey.status == "Active")
            )
            if seeded_row is not None:
                team = await session.get(Team, seeded_row.team_id)
                if team is not None and team.status != "Suspended":
                    app.state.agent_runtime_api_key = _SEED_CS_KEY_TOKEN
                    return _SEED_CS_KEY_TOKEN

        # Ensure a Customer Support team exists (for unseeded test DBs)
        team = await session.get(Team, _SEED_CS_TEAM_ID)
        if team is None:
            team = Team(
                id=_SEED_CS_TEAM_ID,
                name="Customer Support",
                description="Order tracking and refund resolution agent.",
                owner="Priya Nair",
                routing_policy="FASTEST",
                rpm_limit=300,
                monthly_budget_inr=Decimal("20000.0000"),
                token_budget=20_000_000,
                blocked_topics=["gambling"],
                status="Active",
                is_demo_seed=True,
            )
            session.add(team)
            await session.flush()

        raw_key = generate_api_key()
        session.add(
            ApiKey(
                id=f"key_agent_{uuid4().hex[:8]}",
                team_id=team.id,
                name="Refund Agent Runtime Key",
                key_hash=hash_api_key(raw_key),
                key_prefix=mask_api_key(raw_key),
                status="Active",
            )
        )
        await session.commit()
        app.state.agent_runtime_api_key = raw_key
        return raw_key


class RefundAgentService:
    """Executes multi-turn tool-calling conversations strictly via POST /v1/chat/completions."""

    def __init__(self, app: FastAPI) -> None:
        self._app = app

    async def chat(
        self,
        *,
        message: str,
        history: list[dict[str, Any]] | None = None,
        model: str = "auto",
        chaos_header: str | None = None,
    ) -> dict[str, Any]:
        """Run the Refund Resolution Agent loop through the Tomato AI Gateway."""
        session_factory = self._app.state.db_session_factory
        redis_client = self._app.state.redis
        settings = self._app.state.settings

        # 1. Load active production prompt from Prompt Registry
        prompt_version = "v3"
        system_prompt = _DEFAULT_SYSTEM_PROMPT
        temperature = 0.1
        async with session_factory() as session:
            prod_prompt = await get_production_prompt(
                session, redis_client, name="refund_resolution"
            )
            if prod_prompt is not None:
                prompt_version = str(prod_prompt["production_version"])
                system_prompt = str(prod_prompt["system_template"])
                temperature = float(prod_prompt.get("temperature", 0.1))

        system_instruction = (
            f"{system_prompt}\n\n"
            "Tool usage rules: Use get_order_details, check_refund_status, or "
            "initiate_refund_request whenever the customer references an order ID "
            "(such as ORD-1001, ORD-1002, ORD-1003) or asks about an order/refund. "
            "Always base your response strictly on the tool output and mention that "
            "refund actions are simulated against the mock orders database."
        )

        # 2. Build OpenAI-format conversation messages
        messages: list[dict[str, Any]] = [{"role": "system", "content": system_instruction}]
        for turn in history or []:
            role = str(turn.get("role") or "").lower()
            content = turn.get("content")
            if role in ("user", "assistant") and isinstance(content, str) and content.strip():
                messages.append({"role": role, "content": content})
        messages.append({"role": "user", "content": message})

        api_key = await _resolve_agent_api_key(self._app)
        tool_calls_executed: list[dict[str, Any]] = []
        trace_ids: list[str] = []
        total_tokens = 0
        total_latency_ms = 0
        final_provider = "none"
        final_model = model
        final_reply = ""

        # 3. Call POST /v1/chat/completions exclusively (internal ASGI or configured URL)
        gateway_url = (settings.AGENT_GATEWAY_URL or "").strip().rstrip("/")
        client_kwargs: dict[str, Any] = {"timeout": 35.0}
        if gateway_url:
            target_url = f"{gateway_url}/v1/chat/completions"
        else:
            client_kwargs["transport"] = httpx.ASGITransport(app=self._app)
            target_url = "http://gateway.local/v1/chat/completions"

        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        if chaos_header and chaos_header.strip() and chaos_header.strip().lower() != "none":
            headers["X-Tomato-Chaos"] = chaos_header.strip()

        async with httpx.AsyncClient(**client_kwargs) as gw_client:
            for _round in range(4):
                req_payload: dict[str, Any] = {
                    "model": model or "auto",
                    "messages": messages,
                    "temperature": temperature,
                    "max_tokens": 512,
                    "stream": False,
                    "tools": REFUND_AGENT_TOOLS,
                    "tool_choice": "auto",
                }
                resp = await gw_client.post(target_url, headers=headers, json=req_payload)
                if resp.status_code >= 400:
                    detail = resp.text
                    try:
                        detail = resp.json().get("error", {}).get("message", detail)
                    except Exception:
                        pass
                    raise RuntimeError(
                        f"Gateway returned HTTP {resp.status_code}: {detail}"
                    )

                trace_id = resp.headers.get("x-tomato-trace-id")
                if trace_id:
                    trace_ids.append(trace_id)
                final_provider = resp.headers.get("x-tomato-provider", final_provider)
                final_model = resp.headers.get("x-tomato-model", final_model)

                data = resp.json()
                usage = data.get("usage") or {}
                total_tokens += int(usage.get("total_tokens", 0))
                gw_ms_hdr = resp.headers.get("x-tomato-gateway-overhead-ms")
                if gw_ms_hdr and gw_ms_hdr.isdigit():
                    total_latency_ms += int(gw_ms_hdr)

                choices = data.get("choices") or []
                if not choices:
                    break
                assistant_msg = choices[0].get("message") or {}
                tool_calls = assistant_msg.get("tool_calls") or []

                if not tool_calls:
                    final_reply = str(assistant_msg.get("content") or "").strip()
                    break

                messages.append(
                    {
                        "role": "assistant",
                        "content": assistant_msg.get("content"),
                        "tool_calls": tool_calls,
                    }
                )

                async with session_factory() as session:
                    for tc in tool_calls:
                        fn_obj = tc.get("function") or {}
                        fn_name = str(fn_obj.get("name") or "")
                        parsed_args, tool_result = await execute_refund_tool(
                            session,
                            tool_name=fn_name,
                            raw_arguments=fn_obj.get("arguments"),
                        )
                        tool_calls_executed.append(
                            {
                                "id": tc.get("id"),
                                "tool_name": fn_name,
                                "arguments": parsed_args,
                                "result": tool_result,
                            }
                        )
                        messages.append(
                            {
                                "role": "tool",
                                "tool_call_id": str(tc.get("id") or f"call_{uuid4().hex[:8]}"),
                                "name": fn_name,
                                "content": json.dumps(tool_result),
                            }
                        )

        return {
            "reply": final_reply
            or "I checked our order records, but could not generate a complete response. Please provide your order ID (ORD-1001, ORD-1002, or ORD-1003).",
            "tool_calls": tool_calls_executed,
            "trace_id": trace_ids[-1] if trace_ids else None,
            "trace_ids": trace_ids,
            "provider": final_provider,
            "model": final_model,
            "prompt_name": "refund_resolution",
            "prompt_version": prompt_version,
            "tokens_used": total_tokens,
            "gateway_overhead_ms": total_latency_ms,
        }
