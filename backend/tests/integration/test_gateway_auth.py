"""Integration tests for Bearer API-key authentication, Redis auth cache, and /v1/chat/completions."""

from datetime import datetime, timedelta, timezone
import json
from uuid import uuid4

import httpx
import pytest
import respx

from app.core.config import Settings
from app.core.security import generate_api_key, hash_api_key, mask_api_key
from app.db.models import ApiKey, Team
from app.db.session import create_engine_and_sessionmaker
from app.gateway.auth import AUTH_CACHE_KEY_PREFIX, authenticate_api_key
from app.main import create_app
from app.observability.stream_publisher import TRACE_STREAM_KEY
from app.providers.gemini_adapter import GeminiAdapter
from app.providers.openai_adapter import OpenAIAdapter
from app.providers.registry import ProviderRegistry


async def _create_test_team_and_key(
    settings: Settings,
    *,
    team_status: str = "Active",
    key_status: str = "Active",
    routing_policy: str = "CHEAPEST",
    expires_at: datetime | None = None,
) -> tuple[str, str, str]:
    """Insert a temporary Team + ApiKey into PostgreSQL and return (team_id, key_id, raw_key)."""
    team_id = f"tm_test_{uuid4().hex[:8]}"
    key_id = f"key_test_{uuid4().hex[:8]}"
    raw_key = generate_api_key()
    key_hash = hash_api_key(raw_key)

    engine, session_factory = create_engine_and_sessionmaker(settings)
    try:
        async with session_factory() as session:
            session.add(
                Team(
                    id=team_id,
                    name=f"Test Team {uuid4().hex[:8]}",
                    routing_policy=routing_policy,
                    rpm_limit=60,
                    status=team_status,
                    is_demo_seed=False,
                )
            )
            await session.flush()
            session.add(
                ApiKey(
                    id=key_id,
                    team_id=team_id,
                    name="Integration Test Key",
                    key_hash=key_hash,
                    key_prefix=mask_api_key(raw_key),
                    status=key_status,
                    expires_at=expires_at,
                )
            )
            await session.commit()
    finally:
        await engine.dispose()

    return team_id, key_id, raw_key


async def _cleanup_test_team_and_cache(
    settings: Settings,
    team_id: str,
    raw_key: str,
    redis_client,
) -> None:
    """Remove temporary test rows and Redis auth cache key."""
    await redis_client.delete(f"{AUTH_CACHE_KEY_PREFIX}{hash_api_key(raw_key)}")
    engine, session_factory = create_engine_and_sessionmaker(settings)
    try:
        async with session_factory() as session:
            team = await session.get(Team, team_id)
            if team is not None:
                await session.delete(team)
                await session.commit()
    finally:
        await engine.dispose()


async def test_auth_failures_missing_invalid_revoked_expired_suspended(
    client: httpx.AsyncClient,
    settings: Settings,
) -> None:
    # 1. Missing Authorization header -> 401
    resp_missing = await client.post(
        "/v1/chat/completions",
        json={"model": "gpt-4o-mini", "messages": [{"role": "user", "content": "Hi"}]},
    )
    assert resp_missing.status_code == 401
    assert resp_missing.json()["error"]["code"] == "invalid_api_key"

    # 2. Malformed header -> 401
    resp_malformed = await client.post(
        "/v1/chat/completions",
        headers={"Authorization": "Basic abc123"},
        json={"model": "gpt-4o-mini", "messages": [{"role": "user", "content": "Hi"}]},
    )
    assert resp_malformed.status_code == 401
    assert resp_malformed.json()["error"]["code"] == "invalid_api_key"

    # 3. Unknown Bearer token -> 401
    resp_unknown = await client.post(
        "/v1/chat/completions",
        headers={"Authorization": f"Bearer {generate_api_key()}"},
        json={"model": "gpt-4o-mini", "messages": [{"role": "user", "content": "Hi"}]},
    )
    assert resp_unknown.status_code == 401
    assert resp_unknown.json()["error"]["code"] == "invalid_api_key"

    # 4. Revoked API key -> 401
    rev_team_id, _, rev_raw_key = await _create_test_team_and_key(
        settings, key_status="Revoked"
    )
    # 5. Expired API key -> 401
    exp_team_id, _, exp_raw_key = await _create_test_team_and_key(
        settings, expires_at=datetime.now(timezone.utc) - timedelta(hours=1)
    )
    # 6. Suspended team -> 403
    sus_team_id, _, sus_raw_key = await _create_test_team_and_key(
        settings, team_status="Suspended"
    )

    app = client._transport.app  # type: ignore[attr-defined]
    try:
        resp_revoked = await client.post(
            "/v1/chat/completions",
            headers={"Authorization": f"Bearer {rev_raw_key}"},
            json={"model": "gpt-4o-mini", "messages": [{"role": "user", "content": "Hi"}]},
        )
        assert resp_revoked.status_code == 401
        assert resp_revoked.json()["error"]["code"] == "invalid_api_key"

        resp_expired = await client.post(
            "/v1/chat/completions",
            headers={"Authorization": f"Bearer {exp_raw_key}"},
            json={"model": "gpt-4o-mini", "messages": [{"role": "user", "content": "Hi"}]},
        )
        assert resp_expired.status_code == 401
        assert resp_expired.json()["error"]["code"] == "invalid_api_key"

        resp_suspended = await client.post(
            "/v1/chat/completions",
            headers={"Authorization": f"Bearer {sus_raw_key}"},
            json={"model": "gpt-4o-mini", "messages": [{"role": "user", "content": "Hi"}]},
        )
        assert resp_suspended.status_code == 403
        assert resp_suspended.json()["error"]["code"] == "team_suspended"
    finally:
        await _cleanup_test_team_and_cache(settings, rev_team_id, rev_raw_key, app.state.redis)
        await _cleanup_test_team_and_cache(settings, exp_team_id, exp_raw_key, app.state.redis)
        await _cleanup_test_team_and_cache(settings, sus_team_id, sus_raw_key, app.state.redis)


async def test_redis_auth_cache_hit_and_miss(settings: Settings) -> None:
    team_id, _, raw_key = await _create_test_team_and_key(settings)
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        redis_client = app.state.redis
        cache_key = f"{AUTH_CACHE_KEY_PREFIX}{hash_api_key(raw_key)}"
        await redis_client.delete(cache_key)

        try:
            # First lookup hits Postgres and populates Redis
            ctx_miss = await authenticate_api_key(
                f"Bearer {raw_key}",
                redis_client=redis_client,
                session_factory=app.state.db_session_factory,
            )
            assert ctx_miss.team_id == team_id
            assert ctx_miss.from_cache is False
            ttl = await redis_client.ttl(cache_key)
            assert 0 < ttl <= 60

            # Second lookup reads from Redis without touching Postgres
            class FailingSessionFactory:
                def __call__(self):
                    raise AssertionError("Postgres should not be queried on Redis cache hit")

            ctx_hit = await authenticate_api_key(
                f"Bearer {raw_key}",
                redis_client=redis_client,
                session_factory=FailingSessionFactory(),  # type: ignore[arg-type]
            )
            assert ctx_hit.team_id == team_id
            assert ctx_hit.from_cache is True
        finally:
            await _cleanup_test_team_and_cache(settings, team_id, raw_key, redis_client)


@respx.mock
async def test_chat_completions_openai_and_gemini_with_trace_emission(
    settings: Settings,
) -> None:
    team_id, _, raw_key = await _create_test_team_and_key(settings)

    respx.post("https://api.openai.com/v1/chat/completions").mock(
        return_value=httpx.Response(
            200,
            json={
                "id": "chatcmpl_openai_mock",
                "object": "chat.completion",
                "created": 1734880100,
                "model": "gpt-4o-mini",
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": "OpenAI pong"},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {
                    "prompt_tokens": 10,
                    "completion_tokens": 4,
                    "total_tokens": 14,
                },
            },
        )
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
                        "content": {
                            "role": "model",
                            "parts": [{"text": "Gemini pong"}],
                        },
                        "finishReason": "STOP",
                    }
                ],
                "usageMetadata": {
                    "promptTokenCount": 9,
                    "candidatesTokenCount": 3,
                    "totalTokenCount": 12,
                },
                "modelVersion": "gemini-2.0-flash",
            },
        )
    )

    app = create_app(settings)
    async with app.router.lifespan_context(app):
        # Inject adapters configured with test keys using the app's httpx client (intercepted by respx)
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
        redis_client = app.state.redis
        initial_stream_len = await redis_client.xlen(TRACE_STREAM_KEY)

        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://testserver"
            ) as ac:
                resp_openai = await ac.post(
                    "/v1/chat/completions",
                    headers={"Authorization": f"Bearer {raw_key}"},
                    json={
                        "model": "gpt-4o-mini",
                        "messages": [{"role": "user", "content": "ping openai"}],
                    },
                )
                assert resp_openai.status_code == 200
                assert resp_openai.headers["x-tomato-provider"] == "openai"
                assert resp_openai.headers["x-tomato-model"] == "gpt-4o-mini"
                assert resp_openai.headers["x-tomato-trace-id"].startswith("tr_")
                body_openai = resp_openai.json()
                assert body_openai["choices"][0]["message"]["content"] == "OpenAI pong"
                assert body_openai["usage"]["total_tokens"] == 14

                resp_gemini = await ac.post(
                    "/v1/chat/completions",
                    headers={"Authorization": f"Bearer {raw_key}"},
                    json={
                        "model": "gemini-2.0-flash",
                        "messages": [{"role": "user", "content": "ping gemini"}],
                    },
                )
                assert resp_gemini.status_code == 200
                assert resp_gemini.headers["x-tomato-provider"] == "gemini"
                assert resp_gemini.headers["x-tomato-model"] == "gemini-2.0-flash"
                trace_id_gemini = resp_gemini.headers["x-tomato-trace-id"]
                assert trace_id_gemini.startswith("tr_")
                body_gemini = resp_gemini.json()
                assert body_gemini["choices"][0]["message"]["content"] == "Gemini pong"
                assert body_gemini["usage"]["total_tokens"] == 12

            new_stream_len = await redis_client.xlen(TRACE_STREAM_KEY)
            assert new_stream_len >= initial_stream_len + 2

            recent_entries = await redis_client.xrevrange(TRACE_STREAM_KEY, count=2)
            latest_payload = json.loads(recent_entries[0][1]["data"])
            assert latest_payload["id"] == trace_id_gemini
            assert latest_payload["team_id"] == team_id
            assert latest_payload["provider"] == "gemini"
            assert latest_payload["status_code"] == 200
            assert latest_payload["input_tokens"] == 9
            assert latest_payload["output_tokens"] == 3
        finally:
            await _cleanup_test_team_and_cache(settings, team_id, raw_key, redis_client)


@respx.mock
async def test_gateway_error_paths_emit_traces(settings: Settings) -> None:
    team_id, _, raw_key = await _create_test_team_and_key(settings)

    respx.post("https://api.openai.com/v1/chat/completions").mock(
        return_value=httpx.Response(
            500,
            json={"error": {"message": "Upstream internal error"}},
        )
    )
    respx.post(
        "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent"
    ).mock(
        return_value=httpx.Response(
            503,
            json={"error": {"message": "Gemini upstream unavailable"}},
        )
    )

    fast_settings = settings.model_copy(update={"RETRY_BACKOFF_MS": 0})
    app = create_app(fast_settings)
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
        redis_client = app.state.redis
        initial_stream_len = await redis_client.xlen(TRACE_STREAM_KEY)

        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://testserver"
            ) as ac:
                resp_upstream_err = await ac.post(
                    "/v1/chat/completions",
                    headers={"Authorization": f"Bearer {raw_key}"},
                    json={
                        "model": "gpt-4o-mini",
                        "messages": [{"role": "user", "content": "fail upstream"}],
                    },
                )
                assert resp_upstream_err.status_code == 503
                assert resp_upstream_err.json()["error"]["code"] == "provider_unavailable"

            new_stream_len = await redis_client.xlen(TRACE_STREAM_KEY)
            assert new_stream_len >= initial_stream_len + 1
            recent_entries = await redis_client.xrevrange(TRACE_STREAM_KEY, count=1)
            latest_payload = json.loads(recent_entries[0][1]["data"])
            assert latest_payload["team_id"] == team_id
            assert latest_payload["status_code"] == 503
            assert latest_payload["error_code"] == "provider_unavailable"
        finally:
            await redis_client.delete(
                "cb:openai:state",
                "cb:openai:failures",
                "cb:openai:opened_at",
                "cb:openai:probe_lock",
                "cb:gemini:state",
                "cb:gemini:failures",
                "cb:gemini:opened_at",
                "cb:gemini:probe_lock",
                f"budget:team:{team_id}:inr",
                f"budget:team:{team_id}:tokens",
            )
            await _cleanup_test_team_and_cache(settings, team_id, raw_key, redis_client)
