"""Integration tests for competition evaluation hooks (/api/eval/*)."""

import httpx
import respx
from sqlalchemy import delete, select

from app.core.config import Settings
from app.core.security import API_KEY_PREFIX, hash_api_key
from app.db.models import ApiKey, Team, Trace
from app.db.session import create_engine_and_sessionmaker
from app.gateway.auth import AUTH_CACHE_KEY_PREFIX
from app.main import create_app
from app.providers.gemini_adapter import GeminiAdapter
from app.providers.openai_adapter import OpenAIAdapter
from app.providers.registry import ProviderRegistry


async def test_eval_hooks_return_404_when_disabled(settings: Settings) -> None:
    disabled_settings = settings.model_copy(update={"ENABLE_EVAL_TEST_HOOKS": False})
    app = create_app(disabled_settings)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as ac:
            resp_providers = await ac.get("/api/eval/providers")
            resp_team = await ac.post("/api/eval/team", json={"rpm": 30})

    assert resp_providers.status_code == 404
    assert resp_team.status_code == 404


@respx.mock
async def test_eval_hooks_create_team_list_providers_and_complete_chat(
    settings: Settings,
) -> None:
    enabled_settings = settings.model_copy(update={"ENABLE_EVAL_TEST_HOOKS": True})
    respx.post(
        "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent"
    ).mock(
        return_value=httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "index": 0,
                        "content": {
                            "role": "model",
                            "parts": [{"text": "Eval hook call ok"}],
                        },
                        "finishReason": "STOP",
                    }
                ],
                "usageMetadata": {
                    "promptTokenCount": 7,
                    "candidatesTokenCount": 4,
                    "totalTokenCount": 11,
                },
            },
        )
    )

    app = create_app(enabled_settings)
    created_team_ids: list[str] = []
    created_raw_keys: list[str] = []

    async with app.router.lifespan_context(app):
        app.state.provider_registry = ProviderRegistry(
            {
                "openai": OpenAIAdapter(
                    http_client=app.state.http_client,
                    api_key="test-openai-key",
                ),
                "gemini": GeminiAdapter(
                    http_client=app.state.http_client,
                    api_key="test-gemini-key",
                ),
            }
        )

        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://testserver"
            ) as ac:
                resp_providers = await ac.get("/api/eval/providers")
                assert resp_providers.status_code == 200
                assert resp_providers.json() == {"providers": ["openai", "gemini"]}

                resp_team = await ac.post(
                    "/api/eval/team",
                    json={
                        "rpm": 45,
                        "budget_inr": 500,
                        "blocked_topics": ["gambling"],
                    },
                )
                assert resp_team.status_code == 200
                raw_key = resp_team.json()["api_key"]
                assert raw_key.startswith(API_KEY_PREFIX)
                created_raw_keys.append(raw_key)

                # Verify defaults with empty POST body also work
                resp_team_default = await ac.post("/api/eval/team")
                assert resp_team_default.status_code == 200
                default_key = resp_team_default.json()["api_key"]
                assert default_key.startswith(API_KEY_PREFIX)
                created_raw_keys.append(default_key)

                # Verify persistence in DB (hashed, not plaintext)
                async with app.state.db_session_factory() as session:
                    key_row = await session.scalar(
                        select(ApiKey).where(ApiKey.key_hash == hash_api_key(raw_key))
                    )
                    assert key_row is not None
                    created_team_ids.append(key_row.team_id)
                    team_row = await session.get(Team, key_row.team_id)
                    assert team_row is not None
                    assert team_row.rpm_limit == 45
                    assert float(team_row.monthly_budget_inr) == 500.0
                    assert team_row.blocked_topics == ["gambling"]

                    default_key_row = await session.scalar(
                        select(ApiKey).where(ApiKey.key_hash == hash_api_key(default_key))
                    )
                    assert default_key_row is not None
                    created_team_ids.append(default_key_row.team_id)

                # Use returned api_key against POST /v1/chat/completions with model="auto"
                resp_chat = await ac.post(
                    "/v1/chat/completions",
                    headers={"Authorization": f"Bearer {raw_key}"},
                    json={
                        "model": "auto",
                        "messages": [{"role": "user", "content": "Hello eval"}],
                    },
                )
                assert resp_chat.status_code == 200
                assert resp_chat.headers["x-tomato-provider"] == "gemini"
                assert resp_chat.headers["x-tomato-model"] == "gemini-2.0-flash"
                assert (
                    resp_chat.json()["choices"][0]["message"]["content"] == "Eval hook call ok"
                )
        finally:
            for rk in created_raw_keys:
                await app.state.redis.delete(f"{AUTH_CACHE_KEY_PREFIX}{hash_api_key(rk)}")
            engine, session_factory = create_engine_and_sessionmaker(settings)
            try:
                async with session_factory() as session:
                    for tid in created_team_ids:
                        await session.execute(delete(Trace).where(Trace.team_id == tid))
                        team = await session.get(Team, tid)
                        if team is not None:
                            await session.delete(team)
                    await session.commit()
            finally:
                await engine.dispose()


@respx.mock
async def test_openrouter_lifespan_registration_gateway_streaming_tools_and_chaos(
    settings: Settings,
) -> None:
    enabled_settings = settings.model_copy(
        update={
            "ENABLE_EVAL_TEST_HOOKS": True,
            "OPENROUTER_API_KEY": "sk-or-test-lifespan",
            "GEMINI_API_KEY": "AIza-test-lifespan",
            "RETRY_BACKOFF_MS": 0,
        }
    )
    respx.post("https://openrouter.ai/api/v1/chat/completions").mock(
        side_effect=[
            httpx.Response(
                200,
                json={
                    "id": "gen-or-chat-1",
                    "object": "chat.completion",
                    "created": 1734880000,
                    "model": "openrouter/free",
                    "choices": [
                        {
                            "index": 0,
                            "message": {"role": "assistant", "content": "OpenRouter ok"},
                            "finish_reason": "stop",
                        }
                    ],
                    "usage": {"prompt_tokens": 8, "completion_tokens": 3, "total_tokens": 11},
                },
            ),
            httpx.Response(
                200,
                headers={"Content-Type": "text/event-stream"},
                content=(
                    b'data: {"id":"gen-or-s1","object":"chat.completion.chunk","created":1734880000,"model":"openrouter/free","choices":[{"index":0,"delta":{"role":"assistant","content":"OR stream ok"},"finish_reason":"stop"}],"usage":{"prompt_tokens":6,"completion_tokens":3,"total_tokens":9}}\n\n'
                    b"data: [DONE]\n\n"
                ),
            ),
            httpx.Response(
                200,
                json={
                    "id": "gen-or-tool-1",
                    "object": "chat.completion",
                    "created": 1734880000,
                    "model": "openrouter/free",
                    "choices": [
                        {
                            "index": 0,
                            "message": {
                                "role": "assistant",
                                "content": None,
                                "tool_calls": [
                                    {
                                        "id": "call_or_99",
                                        "type": "function",
                                        "function": {
                                            "name": "get_order_details",
                                            "arguments": '{"order_id": "ORD-1001"}',
                                        },
                                    }
                                ],
                            },
                            "finish_reason": "tool_calls",
                        }
                    ],
                    "usage": {"prompt_tokens": 12, "completion_tokens": 7, "total_tokens": 19},
                },
            ),
        ]
    )
    respx.post(
        "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent"
    ).mock(
        return_value=httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "index": 0,
                        "content": {"role": "model", "parts": [{"text": "Gemini fallback ok"}]},
                        "finishReason": "STOP",
                    }
                ],
                "usageMetadata": {"promptTokenCount": 5, "candidatesTokenCount": 3, "totalTokenCount": 8},
            },
        )
    )

    app = create_app(enabled_settings)
    created_team_ids: list[str] = []
    created_raw_keys: list[str] = []

    async with app.router.lifespan_context(app):
        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://testserver"
            ) as ac:
                resp_providers = await ac.get("/api/eval/providers")
                assert resp_providers.status_code == 200
                assert resp_providers.json() == {
                    "providers": ["openai", "gemini", "openrouter"]
                }

                resp_team = await ac.post("/api/eval/team", json={"rpm": 60, "budget_inr": 500})
                assert resp_team.status_code == 200
                raw_key = resp_team.json()["api_key"]
                created_raw_keys.append(raw_key)

                async with app.state.db_session_factory() as session:
                    key_row = await session.scalar(
                        select(ApiKey).where(ApiKey.key_hash == hash_api_key(raw_key))
                    )
                    if key_row:
                        created_team_ids.append(key_row.team_id)

                # 1. Non-streaming openrouter/free
                r1 = await ac.post(
                    "/v1/chat/completions",
                    headers={"Authorization": f"Bearer {raw_key}"},
                    json={
                        "model": "openrouter/free",
                        "messages": [{"role": "user", "content": "Hello OpenRouter"}],
                    },
                )
                assert r1.status_code == 200
                assert r1.headers["x-tomato-provider"] == "openrouter"
                assert r1.headers["x-tomato-model"] == "openrouter/free"
                assert r1.json()["choices"][0]["message"]["content"] == "OpenRouter ok"

                # 2. Streaming openrouter/free
                r2 = await ac.post(
                    "/v1/chat/completions",
                    headers={"Authorization": f"Bearer {raw_key}"},
                    json={
                        "model": "openrouter/free",
                        "messages": [{"role": "user", "content": "Stream OpenRouter"}],
                        "stream": True,
                    },
                )
                assert r2.status_code == 200
                assert r2.headers["x-tomato-provider"] == "openrouter"
                assert "OR stream ok" in r2.text
                assert "data: [DONE]" in r2.text

                # 3. Tool calling openrouter/free
                r3 = await ac.post(
                    "/v1/chat/completions",
                    headers={"Authorization": f"Bearer {raw_key}"},
                    json={
                        "model": "openrouter/free",
                        "messages": [{"role": "user", "content": "Lookup ORD-1001"}],
                        "tools": [
                            {
                                "type": "function",
                                "function": {
                                    "name": "get_order_details",
                                    "description": "Lookup order",
                                    "parameters": {
                                        "type": "object",
                                        "properties": {"order_id": {"type": "string"}},
                                        "required": ["order_id"],
                                    },
                                },
                            }
                        ],
                        "tool_choice": "required",
                    },
                )
                assert r3.status_code == 200
                assert r3.headers["x-tomato-provider"] == "openrouter"
                assert r3.json()["choices"][0]["message"]["tool_calls"][0]["function"]["name"] == "get_order_details"

                # 4. Chaos fail-provider=openrouter falls back to gemini
                r4 = await ac.post(
                    "/v1/chat/completions",
                    headers={
                        "Authorization": f"Bearer {raw_key}",
                        "X-Tomato-Chaos": "fail-provider=openrouter",
                    },
                    json={
                        "model": "openrouter/free",
                        "messages": [{"role": "user", "content": "Chaos test"}],
                    },
                )
                assert r4.status_code == 200
                assert r4.headers["x-tomato-fallback"] == "true"
                assert r4.headers["x-tomato-provider"] == "gemini"
                assert r4.json()["choices"][0]["message"]["content"] == "Gemini fallback ok"
        finally:
            for rk in created_raw_keys:
                await app.state.redis.delete(f"{AUTH_CACHE_KEY_PREFIX}{hash_api_key(rk)}")
            engine, session_factory = create_engine_and_sessionmaker(settings)
            try:
                async with session_factory() as session:
                    for tid in created_team_ids:
                        await session.execute(delete(Trace).where(Trace.team_id == tid))
                        team = await session.get(Team, tid)
                        if team is not None:
                            await session.delete(team)
                    await session.commit()
            finally:
                await engine.dispose()
