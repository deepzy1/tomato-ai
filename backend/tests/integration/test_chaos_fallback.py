"""Integration tests for X-Tomato-Chaos fallback, retries, and Redis circuit breakers."""

import json
from uuid import uuid4

import httpx
import respx

from app.core.config import Settings
from app.core.security import generate_api_key, hash_api_key, mask_api_key
from app.db.models import ApiKey, Team
from app.db.session import create_engine_and_sessionmaker
from app.gateway.auth import AUTH_CACHE_KEY_PREFIX
from app.gateway.circuit_breaker import CB_STATE_CLOSED, CB_STATE_OPEN, CircuitBreaker
from app.main import create_app
from app.observability.stream_publisher import TRACE_STREAM_KEY
from app.providers.gemini_adapter import GeminiAdapter
from app.providers.openai_adapter import OpenAIAdapter
from app.providers.registry import ProviderRegistry


async def _setup_team(settings: Settings, routing_policy: str = "CHEAPEST") -> tuple[str, str]:
    team_id = f"tm_chaos_{uuid4().hex[:8]}"
    key_id = f"key_chaos_{uuid4().hex[:8]}"
    raw_key = generate_api_key()
    engine, session_factory = create_engine_and_sessionmaker(settings)
    try:
        async with session_factory() as session:
            session.add(
                Team(
                    id=team_id,
                    name=f"Chaos Team {uuid4().hex[:8]}",
                    routing_policy=routing_policy,
                    rpm_limit=120,
                    is_demo_seed=False,
                )
            )
            await session.flush()
            session.add(
                ApiKey(
                    id=key_id,
                    team_id=team_id,
                    name="Chaos Key",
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
        "cb:openai:state",
        "cb:openai:failures",
        "cb:openai:opened_at",
        "cb:openai:probe_lock",
        "cb:gemini:state",
        "cb:gemini:failures",
        "cb:gemini:opened_at",
        "cb:gemini:probe_lock",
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
async def test_chaos_fail_openai_and_gemini_non_streaming_and_streaming(
    settings: Settings,
) -> None:
    team_best, key_best = await _setup_team(settings, routing_policy="BEST_QUALITY")
    team_cheap, key_cheap = await _setup_team(settings, routing_policy="CHEAPEST")

    respx.post("https://api.openai.com/v1/chat/completions").mock(
        side_effect=[
            httpx.Response(
                200,
                json={
                    "id": "chatcmpl_oai_fb",
                    "object": "chat.completion",
                    "created": 1734880000,
                    "model": "gpt-4o-mini",
                    "choices": [
                        {
                            "index": 0,
                            "message": {"role": "assistant", "content": "OpenAI fallback ok"},
                            "finish_reason": "stop",
                        }
                    ],
                    "usage": {"prompt_tokens": 5, "completion_tokens": 3, "total_tokens": 8},
                },
            ),
            httpx.Response(
                200,
                headers={"Content-Type": "text/event-stream"},
                content=(
                    b'data: {"id":"chatcmpl_oai_s","object":"chat.completion.chunk","created":1734880000,"model":"gpt-4o-mini","choices":[{"index":0,"delta":{"role":"assistant","content":"OAI stream fb"},"finish_reason":"stop"}],"usage":{"prompt_tokens":5,"completion_tokens":3,"total_tokens":8}}\n\n'
                    b"data: [DONE]\n\n"
                ),
            ),
        ]
    )
    respx.post(
        "https://generativelanguage.googleapis.com/v1beta/models/gemini-1.5-pro:generateContent"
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
                "usageMetadata": {"promptTokenCount": 6, "candidatesTokenCount": 4, "totalTokenCount": 10},
            },
        )
    )
    respx.post(
        "https://generativelanguage.googleapis.com/v1beta/models/gemini-1.5-pro:streamGenerateContent?alt=sse"
    ).mock(
        return_value=httpx.Response(
            200,
            headers={"Content-Type": "text/event-stream"},
            content=b'data: {"candidates":[{"index":0,"content":{"role":"model","parts":[{"text":"Gemini stream fb"}]},"finishReason":"STOP"}],"usageMetadata":{"promptTokenCount":6,"candidatesTokenCount":4,"totalTokenCount":10}}\n\n',
        )
    )

    app = create_app(settings.model_copy(update={"RETRY_BACKOFF_MS": 0}))
    async with app.router.lifespan_context(app):
        app.state.provider_registry = ProviderRegistry(
            {
                "openai": OpenAIAdapter(http_client=app.state.http_client, api_key="sk-test"),
                "gemini": GeminiAdapter(http_client=app.state.http_client, api_key="AIza-test"),
            }
        )
        cb = CircuitBreaker(app.state.redis)
        await cb.reset("openai")
        await cb.reset("gemini")

        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as ac:
                # 1. BEST_QUALITY prefers OpenAI -> Chaos fail-provider=openai -> Gemini fallback (non-stream)
                r1 = await ac.post(
                    "/v1/chat/completions",
                    headers={
                        "Authorization": f"Bearer {key_best}",
                        "X-Tomato-Chaos": "fail-provider=openai",
                    },
                    json={"model": "auto", "messages": [{"role": "user", "content": "hi"}]},
                )
                assert r1.status_code == 200
                assert r1.headers["x-tomato-fallback"] == "true"
                assert r1.headers["x-tomato-provider"] == "gemini"
                assert r1.json()["choices"][0]["message"]["content"] == "Gemini fallback ok"

                # 2. BEST_QUALITY -> Chaos fail-provider=openai -> Gemini fallback (streaming)
                r2 = await ac.post(
                    "/v1/chat/completions",
                    headers={
                        "Authorization": f"Bearer {key_best}",
                        "X-Tomato-Chaos": "fail-provider=openai",
                    },
                    json={
                        "model": "auto",
                        "messages": [{"role": "user", "content": "hi stream"}],
                        "stream": True,
                    },
                )
                assert r2.status_code == 200
                assert r2.headers["x-tomato-fallback"] == "true"
                assert r2.headers["x-tomato-provider"] == "gemini"
                assert "Gemini stream fb" in r2.text
                assert "data: [DONE]" in r2.text

                # 3. CHEAPEST prefers Gemini -> Chaos fail-provider=gemini -> OpenAI fallback (non-stream)
                r3 = await ac.post(
                    "/v1/chat/completions",
                    headers={
                        "Authorization": f"Bearer {key_cheap}",
                        "X-Tomato-Chaos": "fail-provider=gemini",
                    },
                    json={"model": "auto", "messages": [{"role": "user", "content": "hi"}]},
                )
                assert r3.status_code == 200
                assert r3.headers["x-tomato-fallback"] == "true"
                assert r3.headers["x-tomato-provider"] == "openai"
                assert r3.json()["choices"][0]["message"]["content"] == "OpenAI fallback ok"

                # 4. CHEAPEST -> Chaos fail-provider=gemini -> OpenAI fallback (streaming)
                r4 = await ac.post(
                    "/v1/chat/completions",
                    headers={
                        "Authorization": f"Bearer {key_cheap}",
                        "X-Tomato-Chaos": "fail-provider=gemini",
                    },
                    json={
                        "model": "auto",
                        "messages": [{"role": "user", "content": "hi stream"}],
                        "stream": True,
                    },
                )
                assert r4.status_code == 200
                assert r4.headers["x-tomato-fallback"] == "true"
                assert r4.headers["x-tomato-provider"] == "openai"
                assert "OAI stream fb" in r4.text
                assert "data: [DONE]" in r4.text

            # Verify Chaos Isolation: global circuit breakers remain CLOSED
            assert await cb.get_state("openai") == CB_STATE_CLOSED
            assert await cb.get_state("gemini") == CB_STATE_CLOSED
        finally:
            await _cleanup(settings, team_best, key_best, app.state.redis)
            await _cleanup(settings, team_cheap, key_cheap, app.state.redis)


@respx.mock
async def test_upstream_retry_circuit_breaker_open_and_all_fail_503(
    settings: Settings,
) -> None:
    team_id, raw_key = await _setup_team(settings, routing_policy="CHEAPEST")

    # Gemini: first attempt 429, retry succeeds; then 5 consecutive 503 failures trip CB;
    # meanwhile OpenAI succeeds as fallback, then OpenAI also fails -> 503.
    gemini_route = respx.post(
        "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent"
    ).mock(
        side_effect=[
            # Req 1: 429 then 200 on single retry (no fallback needed)
            httpx.Response(429, json={"error": {"message": "Rate limited"}}),
            httpx.Response(
                200,
                json={
                    "candidates": [
                        {
                            "index": 0,
                            "content": {"role": "model", "parts": [{"text": "Recovered on retry"}]},
                            "finishReason": "STOP",
                        }
                    ],
                    "usageMetadata": {"promptTokenCount": 4, "candidatesTokenCount": 3, "totalTokenCount": 7},
                },
            ),
            # Req 2..6 (5 requests x 2 attempts = 10 failures) -> trips Gemini CB to OPEN
            *[
                httpx.Response(503, json={"error": {"message": "Gemini outage"}})
                for _ in range(10)
            ],
        ]
    )
    openai_route = respx.post("https://api.openai.com/v1/chat/completions").mock(
        side_effect=[
            *[
                httpx.Response(
                    200,
                    json={
                        "id": f"chatcmpl_fb_{i}",
                        "object": "chat.completion",
                        "created": 1734880000,
                        "model": "gpt-4o-mini",
                        "choices": [
                            {
                                "index": 0,
                                "message": {"role": "assistant", "content": "Fallback ok"},
                                "finish_reason": "stop",
                            }
                        ],
                        "usage": {"prompt_tokens": 5, "completion_tokens": 2, "total_tokens": 7},
                    },
                )
                for i in range(6)
            ],
            # Final request where OpenAI also fails -> 503
            httpx.Response(500, json={"error": {"message": "OpenAI down"}}),
            httpx.Response(500, json={"error": {"message": "OpenAI down"}}),
        ]
    )

    app = create_app(settings.model_copy(update={"RETRY_BACKOFF_MS": 1}))
    async with app.router.lifespan_context(app):
        app.state.provider_registry = ProviderRegistry(
            {
                "openai": OpenAIAdapter(http_client=app.state.http_client, api_key="sk-test"),
                "gemini": GeminiAdapter(http_client=app.state.http_client, api_key="AIza-test"),
            }
        )
        cb = CircuitBreaker(app.state.redis)
        await cb.reset("openai")
        await cb.reset("gemini")

        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as ac:
                # Req 1: succeeds on retry without fallback
                r_retry = await ac.post(
                    "/v1/chat/completions",
                    headers={"Authorization": f"Bearer {raw_key}"},
                    json={"model": "auto", "messages": [{"role": "user", "content": "retry me"}]},
                )
                assert r_retry.status_code == 200
                assert r_retry.headers["x-tomato-provider"] == "gemini"
                assert r_retry.headers["x-tomato-fallback"] == "false"
                assert r_retry.json()["choices"][0]["message"]["content"] == "Recovered on retry"

                # Req 2..6: Gemini fails 5 times -> falls back to OpenAI -> opens Gemini CB
                for _ in range(5):
                    r_fb = await ac.post(
                        "/v1/chat/completions",
                        headers={"Authorization": f"Bearer {raw_key}"},
                        json={"model": "auto", "messages": [{"role": "user", "content": "fail"}]},
                    )
                    assert r_fb.status_code == 200
                    assert r_fb.headers["x-tomato-provider"] == "openai"
                    assert r_fb.headers["x-tomato-fallback"] == "true"

                assert await cb.get_state("gemini") == CB_STATE_OPEN
                gemini_calls_at_open = gemini_route.call_count

                # Req 7: Gemini CB is OPEN -> short-circuits immediately without calling Gemini
                r_short = await ac.post(
                    "/v1/chat/completions",
                    headers={"Authorization": f"Bearer {raw_key}"},
                    json={"model": "auto", "messages": [{"role": "user", "content": "skip gemini"}]},
                )
                assert r_short.status_code == 200
                assert r_short.headers["x-tomato-provider"] == "openai"
                assert r_short.headers["x-tomato-fallback"] == "true"
                assert gemini_route.call_count == gemini_calls_at_open

                # Req 8: Gemini CB OPEN + OpenAI fails -> 503 provider_unavailable
                r_503 = await ac.post(
                    "/v1/chat/completions",
                    headers={"Authorization": f"Bearer {raw_key}"},
                    json={"model": "auto", "messages": [{"role": "user", "content": "both down"}]},
                )
                assert r_503.status_code == 503
                assert r_503.json()["error"]["code"] == "provider_unavailable"
                assert openai_route.call_count == 8

            recent = await app.state.redis.xrevrange(TRACE_STREAM_KEY, count=1)
            trace_data = json.loads(recent[0][1]["data"])
            assert trace_data["status_code"] == 503
            assert trace_data["error_code"] == "provider_unavailable"
        finally:
            await _cleanup(settings, team_id, raw_key, app.state.redis)


@respx.mock
async def test_pre_first_byte_streaming_fallback_on_upstream_429(settings: Settings) -> None:
    team_id, raw_key = await _setup_team(settings, routing_policy="CHEAPEST")

    respx.post(
        "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:streamGenerateContent?alt=sse"
    ).mock(
        return_value=httpx.Response(
            429,
            json={"error": {"message": "Gemini quota exceeded"}},
        )
    )
    respx.post("https://api.openai.com/v1/chat/completions").mock(
        return_value=httpx.Response(
            200,
            headers={"Content-Type": "text/event-stream"},
            content=(
                b'data: {"id":"chatcmpl_pre_fb","object":"chat.completion.chunk","created":1734880000,"model":"gpt-4o-mini","choices":[{"index":0,"delta":{"role":"assistant","content":"Seamless stream fallback"},"finish_reason":"stop"}],"usage":{"prompt_tokens":8,"completion_tokens":4,"total_tokens":12}}\n\n'
                b"data: [DONE]\n\n"
            ),
        )
    )

    app = create_app(settings.model_copy(update={"RETRY_BACKOFF_MS": 0}))
    async with app.router.lifespan_context(app):
        app.state.provider_registry = ProviderRegistry(
            {
                "openai": OpenAIAdapter(http_client=app.state.http_client, api_key="sk-test"),
                "gemini": GeminiAdapter(http_client=app.state.http_client, api_key="AIza-test"),
            }
        )
        cb = CircuitBreaker(app.state.redis)
        await cb.reset("openai")
        await cb.reset("gemini")

        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as ac:
                resp = await ac.post(
                    "/v1/chat/completions",
                    headers={"Authorization": f"Bearer {raw_key}"},
                    json={
                        "model": "auto",
                        "messages": [{"role": "user", "content": "stream fallback"}],
                        "stream": True,
                    },
                )
            assert resp.status_code == 200
            assert resp.headers["x-tomato-provider"] == "openai"
            assert resp.headers["x-tomato-fallback"] == "true"
            assert "Seamless stream fallback" in resp.text
            assert "data: [DONE]" in resp.text
        finally:
            await _cleanup(settings, team_id, raw_key, app.state.redis)


@respx.mock
async def test_unconfigured_provider_errors_and_diagnostics(settings: Settings) -> None:
    team_id, raw_key = await _setup_team(settings, routing_policy="CHEAPEST")

    # Ensure unconfigured adapters never mask missing credentials or real upstream errors
    no_key_settings = settings.model_copy(
        update={
            "OPENAI_API_KEY": None,
            "GEMINI_API_KEY": None,
            "OPENROUTER_API_KEY": None,
            "RETRY_BACKOFF_MS": 0,
        }
    )
    app = create_app(no_key_settings)
    async with app.router.lifespan_context(app):
        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as ac:
                # 1. Safe diagnostics show all 3 providers unconfigured without exposing values
                r_settings = await ac.get("/api/admin/settings")
                assert r_settings.status_code == 200
                diag = r_settings.json()["diagnostics"]
                assert diag["configured_providers"] == []
                assert diag["unconfigured_providers"] == ["openai", "gemini", "openrouter"]

                r_prov = await ac.get("/api/admin/providers")
                assert r_prov.status_code == 200
                assert r_prov.json()["diagnostics"]["configured_providers"] == []

                # 2. Explicit Gemini with missing GEMINI_API_KEY reports GEMINI_API_KEY (never OPENAI_API_KEY)
                r_gem = await ac.post(
                    "/v1/chat/completions",
                    headers={"Authorization": f"Bearer {raw_key}"},
                    json={
                        "model": "gemini-3.5-flash-lite",
                        "messages": [{"role": "user", "content": "hi"}],
                    },
                )
                assert r_gem.status_code == 503
                assert "GEMINI_API_KEY is not configured" in r_gem.json()["error"]["message"]
                assert "OPENAI_API_KEY" not in r_gem.json()["error"]["message"]

                # 3. Auto with no configured credentials lists missing provider env vars (not just OpenRouter)
                r_auto = await ac.post(
                    "/v1/chat/completions",
                    headers={"Authorization": f"Bearer {raw_key}"},
                    json={
                        "model": "auto",
                        "messages": [{"role": "user", "content": "hi"}],
                    },
                )
                assert r_auto.status_code == 503
                msg_auto = r_auto.json()["error"]["message"]
                assert "No LLM provider credentials are configured" in msg_auto
                assert "GEMINI_API_KEY" in msg_auto

                # 4. Configured Gemini returning upstream 429 does NOT get masked by unconfigured OpenAI
                respx.post(
                    "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent"
                ).mock(
                    return_value=httpx.Response(
                        429, json={"error": {"message": "Gemini quota exceeded"}}
                    )
                )
                app.state.provider_registry.get("gemini")._api_key = "AIza-test-only"
                r_gem_err = await ac.post(
                    "/v1/chat/completions",
                    headers={"Authorization": f"Bearer {raw_key}"},
                    json={
                        "model": "gemini-3.5-flash-lite",
                        "messages": [{"role": "user", "content": "hi"}],
                    },
                )
                assert r_gem_err.status_code == 503
                assert "Gemini quota exceeded" in r_gem_err.json()["error"]["message"]
                assert "OPENAI_API_KEY" not in r_gem_err.json()["error"]["message"]
        finally:
            await _cleanup(settings, team_id, raw_key, app.state.redis)
