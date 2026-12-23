"""Integration tests for gateway guardrails: PII redaction, blocked topics, and JSON schema repair."""

import json
from uuid import uuid4

import httpx
import respx

from app.core.config import Settings
from app.core.security import generate_api_key, hash_api_key, mask_api_key
from app.db.models import ApiKey, Team
from app.db.session import create_engine_and_sessionmaker
from app.gateway.auth import AUTH_CACHE_KEY_PREFIX
from app.main import create_app
from app.observability.stream_publisher import TRACE_STREAM_KEY
from app.providers.gemini_adapter import GeminiAdapter
from app.providers.openai_adapter import OpenAIAdapter
from app.providers.registry import ProviderRegistry


async def _setup_team(
    settings: Settings,
    *,
    blocked_topics: list[str] | None = None,
) -> tuple[str, str]:
    team_id = f"tm_gr_{uuid4().hex[:8]}"
    key_id = f"key_gr_{uuid4().hex[:8]}"
    raw_key = generate_api_key()
    engine, session_factory = create_engine_and_sessionmaker(settings)
    try:
        async with session_factory() as session:
            session.add(
                Team(
                    id=team_id,
                    name=f"Guardrail Team {uuid4().hex[:8]}",
                    routing_policy="CHEAPEST",
                    rpm_limit=120,
                    blocked_topics=blocked_topics or [],
                    is_demo_seed=False,
                )
            )
            await session.flush()
            session.add(
                ApiKey(
                    id=key_id,
                    team_id=team_id,
                    name="Guardrail Key",
                    key_hash=hash_api_key(raw_key),
                    key_prefix=mask_api_key(raw_key),
                    status="Active",
                )
            )
            await session.commit()
    finally:
        await engine.dispose()
    return team_id, raw_key


async def _cleanup(settings: Settings, team_id: str, raw_key: str, redis_client) -> None:
    await redis_client.delete(
        f"{AUTH_CACHE_KEY_PREFIX}{hash_api_key(raw_key)}",
        f"budget:team:{team_id}:inr",
        f"budget:team:{team_id}:tokens",
    )
    engine, session_factory = create_engine_and_sessionmaker(settings)
    try:
        async with session_factory() as session:
            team = await session.get(Team, team_id)
            if team is not None:
                await session.delete(team)
                await session.commit()
    finally:
        await engine.dispose()


@respx.mock
async def test_gateway_pii_redaction_and_blocked_topics(settings: Settings) -> None:
    team_id, raw_key = await _setup_team(settings, blocked_topics=["gambling"])

    captured_requests: list[dict] = []

    def _gemini_handler(request: httpx.Request) -> httpx.Response:
        captured_requests.append(json.loads(request.content.decode("utf-8")))
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "index": 0,
                        "content": {
                            "role": "model",
                            "parts": [
                                {
                                    "text": (
                                        "Checked ORD-1001. Contact confirmation for "
                                        "9876543210 / rahul@example.com."
                                    )
                                }
                            ],
                        },
                        "finishReason": "STOP",
                    }
                ],
                "usageMetadata": {
                    "promptTokenCount": 14,
                    "candidatesTokenCount": 10,
                    "totalTokenCount": 24,
                },
            },
        )

    respx.post(
        "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent"
    ).mock(side_effect=_gemini_handler)

    app = create_app(settings.model_copy(update={"EMBEDDING_PROVIDER": "local"}))
    async with app.router.lifespan_context(app):
        app.state.provider_registry = ProviderRegistry(
            {
                "openai": OpenAIAdapter(http_client=app.state.http_client, api_key="sk-test"),
                "gemini": GeminiAdapter(http_client=app.state.http_client, api_key="AIza-test"),
            }
        )
        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as ac:
                # 1. PII redaction before provider & trace
                r_pii = await ac.post(
                    "/v1/chat/completions",
                    headers={"Authorization": f"Bearer {raw_key}"},
                    json={
                        "model": "auto",
                        "messages": [
                            {
                                "role": "user",
                                "content": (
                                    "Check ORD-1001 for +91 9876543210, rahul@example.com, "
                                    "Aadhaar 2345 6789 0123, PAN ABCDE1234F."
                                ),
                            }
                        ],
                    },
                )
                assert r_pii.status_code == 200

                # Provider never saw raw PII, and ORD-1001 remained intact
                sent_text = captured_requests[0]["contents"][0]["parts"][0]["text"]
                assert "9876543210" not in sent_text
                assert "rahul@example.com" not in sent_text
                assert "2345 6789 0123" not in sent_text
                assert "ABCDE1234F" not in sent_text
                assert "[PHONE_REDACTED]" in sent_text
                assert "[EMAIL_REDACTED]" in sent_text
                assert "[AADHAAR_REDACTED]" in sent_text
                assert "[PAN_REDACTED]" in sent_text
                assert "ORD-1001" in sent_text

                # Trace in Redis stream has zero raw PII in prompt or response
                recent = await app.state.redis.xrevrange(TRACE_STREAM_KEY, count=1)
                trace_data = json.loads(recent[0][1]["data"])
                assert trace_data["pii_redacted"] is True
                assert set(trace_data["redacted_types"]) == {"PHONE", "EMAIL", "AADHAAR", "PAN"}
                assert "9876543210" not in trace_data["prompt_redacted"]
                assert "9876543210" not in trace_data["response_redacted"]
                assert "rahul@example.com" not in trace_data["response_redacted"]

                # 2. Blocked topic -> HTTP 400 blocked_topic without calling provider
                calls_before = len(captured_requests)
                r_blocked = await ac.post(
                    "/v1/chat/completions",
                    headers={"Authorization": f"Bearer {raw_key}"},
                    json={
                        "model": "auto",
                        "messages": [
                            {"role": "user", "content": "Let's place bets at an online casino!"}
                        ],
                    },
                )
                assert r_blocked.status_code == 400
                assert r_blocked.json()["error"]["code"] == "blocked_topic"
                assert len(captured_requests) == calls_before
        finally:
            await _cleanup(settings, team_id, raw_key, app.state.redis)


@respx.mock
async def test_gateway_json_schema_validation_one_repair_retry_limit(
    settings: Settings,
) -> None:
    team_id, raw_key = await _setup_team(settings)

    schema_fmt = {
        "type": "json_schema",
        "json_schema": {
            "name": "refund_decision",
            "schema": {
                "type": "object",
                "required": ["order_id", "eligible"],
                "properties": {
                    "order_id": {"type": "string"},
                    "eligible": {"type": "boolean"},
                },
            },
        },
    }

    gemini_route = respx.post(
        "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent"
    ).mock(
        side_effect=[
            # Case A: invalid JSON first -> repaired on retry -> 200 OK
            httpx.Response(
                200,
                json={
                    "candidates": [
                        {
                            "index": 0,
                            "content": {"role": "model", "parts": [{"text": "not valid json"}]},
                            "finishReason": "STOP",
                        }
                    ],
                    "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 4, "totalTokenCount": 14},
                },
            ),
            httpx.Response(
                200,
                json={
                    "candidates": [
                        {
                            "index": 0,
                            "content": {
                                "role": "model",
                                "parts": [{"text": '{"order_id": "ORD-1002", "eligible": true}'}],
                            },
                            "finishReason": "STOP",
                        }
                    ],
                    "usageMetadata": {"promptTokenCount": 20, "candidatesTokenCount": 10, "totalTokenCount": 30},
                },
            ),
            # Case B: invalid schema twice -> stops strictly after 1 repair retry -> 502
            httpx.Response(
                200,
                json={
                    "candidates": [
                        {
                            "index": 0,
                            "content": {"role": "model", "parts": [{"text": '{"order_id": "ORD-1003"}'}]},
                            "finishReason": "STOP",
                        }
                    ],
                    "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 5, "totalTokenCount": 15},
                },
            ),
            httpx.Response(
                200,
                json={
                    "candidates": [
                        {
                            "index": 0,
                            "content": {"role": "model", "parts": [{"text": '{"order_id": 123}'}]},
                            "finishReason": "STOP",
                        }
                    ],
                    "usageMetadata": {"promptTokenCount": 20, "candidatesTokenCount": 5, "totalTokenCount": 25},
                },
            ),
        ]
    )

    app = create_app(settings.model_copy(update={"EMBEDDING_PROVIDER": "local"}))
    async with app.router.lifespan_context(app):
        app.state.provider_registry = ProviderRegistry(
            {
                "openai": OpenAIAdapter(http_client=app.state.http_client, api_key="sk-test"),
                "gemini": GeminiAdapter(http_client=app.state.http_client, api_key="AIza-test"),
            }
        )
        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as ac:
                r_repaired = await ac.post(
                    "/v1/chat/completions",
                    headers={"Authorization": f"Bearer {raw_key}"},
                    json={
                        "model": "auto",
                        "messages": [{"role": "user", "content": "Evaluate ORD-1002"}],
                        "response_format": schema_fmt,
                    },
                )
                assert r_repaired.status_code == 200
                body = r_repaired.json()
                assert json.loads(body["choices"][0]["message"]["content"]) == {
                    "order_id": "ORD-1002",
                    "eligible": True,
                }
                assert body["usage"]["total_tokens"] == 44
                assert gemini_route.call_count == 2

                r_failed = await ac.post(
                    "/v1/chat/completions",
                    headers={"Authorization": f"Bearer {raw_key}"},
                    json={
                        "model": "auto",
                        "messages": [{"role": "user", "content": "Evaluate ORD-1003"}],
                        "response_format": schema_fmt,
                    },
                )
                assert r_failed.status_code == 502
                assert r_failed.json()["error"]["code"] == "json_schema_validation_failed"
                # Strictly 1 initial + 1 repair retry = 2 additional calls (total 4)
                assert gemini_route.call_count == 4
        finally:
            await _cleanup(settings, team_id, raw_key, app.state.redis)
