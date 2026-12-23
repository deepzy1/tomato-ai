"""Integration tests for team-isolated pgvector semantic cache, TTL, safety bypasses, and metrics."""

from datetime import datetime, timedelta, timezone
import json
from uuid import uuid4

import httpx
import respx
from sqlalchemy import update

from app.core.config import Settings
from app.core.security import generate_api_key, hash_api_key, mask_api_key
from app.db.models import ApiKey, SemanticCache, Team
from app.db.session import create_engine_and_sessionmaker
from app.gateway.auth import AUTH_CACHE_KEY_PREFIX
from app.gateway.cache import CACHE_HITS_KEY, CACHE_MISSES_KEY
from app.main import create_app
from app.providers.gemini_adapter import GeminiAdapter
from app.providers.openai_adapter import OpenAIAdapter
from app.providers.registry import ProviderRegistry


async def _create_team(settings: Settings, routing_policy: str = "CHEAPEST") -> tuple[str, str]:
    team_id = f"tm_sc_{uuid4().hex[:8]}"
    key_id = f"key_sc_{uuid4().hex[:8]}"
    raw_key = generate_api_key()
    engine, session_factory = create_engine_and_sessionmaker(settings)
    try:
        async with session_factory() as session:
            session.add(
                Team(
                    id=team_id,
                    name=f"Cache Team {uuid4().hex[:8]}",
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
                    name="Cache Test Key",
                    key_hash=hash_api_key(raw_key),
                    key_prefix=mask_api_key(raw_key),
                    status="Active",
                )
            )
            await session.commit()
    finally:
        await engine.dispose()
    return team_id, raw_key


async def _cleanup(settings: Settings, teams_and_keys: list[tuple[str, str]], redis_client) -> None:
    engine, session_factory = create_engine_and_sessionmaker(settings)
    try:
        async with session_factory() as session:
            for team_id, raw_key in teams_and_keys:
                await redis_client.delete(
                    f"{AUTH_CACHE_KEY_PREFIX}{hash_api_key(raw_key)}",
                    f"budget:team:{team_id}:inr",
                    f"budget:team:{team_id}:tokens",
                    f"cache:metrics:team:{team_id}:hits",
                    f"cache:metrics:team:{team_id}:misses",
                )
                team = await session.get(Team, team_id)
                if team is not None:
                    await session.delete(team)
            await session.commit()
    finally:
        await engine.dispose()


@respx.mock
async def test_semantic_cache_team_isolation_paraphrase_hit_and_ttl(
    settings: Settings,
) -> None:
    team_a, key_a = await _create_team(settings)
    team_b, key_b = await _create_team(settings)

    gemini_route = respx.post(
        "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent"
    ).mock(
        side_effect=[
            # Call 1 (Team A): MISS -> populates cache
            httpx.Response(
                200,
                json={
                    "candidates": [
                        {
                            "index": 0,
                            "content": {
                                "role": "model",
                                "parts": [{"text": "Refunds take 3-5 business days."}],
                            },
                            "finishReason": "STOP",
                        }
                    ],
                    "usageMetadata": {
                        "promptTokenCount": 12,
                        "candidatesTokenCount": 8,
                        "totalTokenCount": 20,
                    },
                },
            ),
            # Call 2 (Team B identical query): MUST MISS Team A's cache!
            httpx.Response(
                200,
                json={
                    "candidates": [
                        {
                            "index": 0,
                            "content": {
                                "role": "model",
                                "parts": [{"text": "Team B fresh response."}],
                            },
                            "finishReason": "STOP",
                        }
                    ],
                    "usageMetadata": {
                        "promptTokenCount": 12,
                        "candidatesTokenCount": 6,
                        "totalTokenCount": 18,
                    },
                },
            ),
            # Call 3 (Team A after TTL expired): MISS -> refreshes cache
            httpx.Response(
                200,
                json={
                    "candidates": [
                        {
                            "index": 0,
                            "content": {
                                "role": "model",
                                "parts": [{"text": "Refreshed refund policy."}],
                            },
                            "finishReason": "STOP",
                        }
                    ],
                    "usageMetadata": {
                        "promptTokenCount": 12,
                        "candidatesTokenCount": 5,
                        "totalTokenCount": 17,
                    },
                },
            ),
        ]
    )

    test_settings = settings.model_copy(
        update={
            "EMBEDDING_PROVIDER": "local",
            "SEMANTIC_CACHE_ENABLED": True,
            "SEMANTIC_CACHE_THRESHOLD": 0.92,
            "SEMANTIC_CACHE_TTL_MINUTES": 30,
        }
    )
    app = create_app(test_settings)
    async with app.router.lifespan_context(app):
        app.state.provider_registry = ProviderRegistry(
            {
                "openai": OpenAIAdapter(http_client=app.state.http_client, api_key="sk-test"),
                "gemini": GeminiAdapter(http_client=app.state.http_client, api_key="AIza-test"),
            }
        )
        redis_client = app.state.redis
        await redis_client.delete(CACHE_HITS_KEY, CACHE_MISSES_KEY)

        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as ac:
                # 1. Team A initial query -> MISS
                r1 = await ac.post(
                    "/v1/chat/completions",
                    headers={"Authorization": f"Bearer {key_a}"},
                    json={
                        "model": "auto",
                        "messages": [{"role": "user", "content": "What is the refund policy?"}],
                    },
                )
                assert r1.status_code == 200
                assert r1.headers["x-tomato-cache"] == "MISS"
                assert r1.headers["x-tomato-provider"] == "gemini"
                assert r1.json()["choices"][0]["message"]["content"] == "Refunds take 3-5 business days."

                # 2. Team A paraphrase -> HIT (no upstream call)
                r2 = await ac.post(
                    "/v1/chat/completions",
                    headers={"Authorization": f"Bearer {key_a}"},
                    json={
                        "model": "auto",
                        "messages": [{"role": "user", "content": "Can you tell me your refund policy?"}],
                    },
                )
                assert r2.status_code == 200
                assert r2.headers["x-tomato-cache"] == "HIT"
                assert r2.headers["x-tomato-provider"] == "cache"
                assert r2.json()["choices"][0]["message"]["content"] == "Refunds take 3-5 business days."
                assert gemini_route.call_count == 1

                # 3. Team A streaming request on cached query -> simulated SSE HIT
                r2_stream = await ac.post(
                    "/v1/chat/completions",
                    headers={"Authorization": f"Bearer {key_a}"},
                    json={
                        "model": "auto",
                        "messages": [{"role": "user", "content": "What is the refund policy?"}],
                        "stream": True,
                    },
                )
                assert r2_stream.status_code == 200
                assert r2_stream.headers["x-tomato-cache"] == "HIT"
                assert r2_stream.headers["x-tomato-provider"] == "cache"
                assert "Refunds take 3-5 business days." in r2_stream.text
                assert "data: [DONE]" in r2_stream.text
                assert gemini_route.call_count == 1

                # 4. Team B identical query -> MUST MISS (team isolation)
                r3 = await ac.post(
                    "/v1/chat/completions",
                    headers={"Authorization": f"Bearer {key_b}"},
                    json={
                        "model": "auto",
                        "messages": [{"role": "user", "content": "What is the refund policy?"}],
                    },
                )
                assert r3.status_code == 200
                assert r3.headers["x-tomato-cache"] == "MISS"
                assert r3.headers["x-tomato-provider"] == "gemini"
                assert r3.json()["choices"][0]["message"]["content"] == "Team B fresh response."
                assert gemini_route.call_count == 2

                # 5. Expire Team A's cache entry TTL -> next query MUST MISS
                async with app.state.db_session_factory() as session:
                    await session.execute(
                        update(SemanticCache)
                        .where(SemanticCache.team_id == team_a)
                        .values(expires_at=datetime.now(timezone.utc) - timedelta(minutes=5))
                    )
                    await session.commit()

                r4 = await ac.post(
                    "/v1/chat/completions",
                    headers={"Authorization": f"Bearer {key_a}"},
                    json={
                        "model": "auto",
                        "messages": [{"role": "user", "content": "What is the refund policy?"}],
                    },
                )
                assert r4.status_code == 200
                assert r4.headers["x-tomato-cache"] == "MISS"
                assert r4.json()["choices"][0]["message"]["content"] == "Refreshed refund policy."
                assert gemini_route.call_count == 3

            stats_a = await app.state.semantic_cache.get_stats(team_id=team_a)
            assert stats_a["hits"] == 2
            assert stats_a["misses"] == 2
            assert stats_a["hit_rate"] == 0.5
        finally:
            await _cleanup(settings, [(team_a, key_a), (team_b, key_b)], redis_client)


@respx.mock
async def test_semantic_cache_safety_bypasses(settings: Settings) -> None:
    team_id, raw_key = await _create_team(settings)

    respx.post(
        "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent"
    ).mock(
        return_value=httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "index": 0,
                        "content": {"role": "model", "parts": [{"text": "Bypassed response"}]},
                        "finishReason": "STOP",
                    }
                ],
                "usageMetadata": {"promptTokenCount": 5, "candidatesTokenCount": 2, "totalTokenCount": 7},
            },
        )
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
                # 1. Tools present -> BYPASS
                r_tools = await ac.post(
                    "/v1/chat/completions",
                    headers={"Authorization": f"Bearer {raw_key}"},
                    json={
                        "model": "auto",
                        "messages": [{"role": "user", "content": "Check ORD-1001"}],
                        "tools": [
                            {
                                "type": "function",
                                "function": {
                                    "name": "get_order",
                                    "parameters": {"type": "object", "properties": {}},
                                },
                            }
                        ],
                    },
                )
                assert r_tools.status_code == 200
                assert r_tools.headers["x-tomato-cache"] == "BYPASS"

                # 2. High temperature (> 0.7) -> BYPASS
                r_temp = await ac.post(
                    "/v1/chat/completions",
                    headers={"Authorization": f"Bearer {raw_key}"},
                    json={
                        "model": "auto",
                        "messages": [{"role": "user", "content": "Write a poem"}],
                        "temperature": 0.9,
                    },
                )
                assert r_temp.status_code == 200
                assert r_temp.headers["x-tomato-cache"] == "BYPASS"

                # 3. X-Tomato-Cache: bypass header -> BYPASS
                r_hdr = await ac.post(
                    "/v1/chat/completions",
                    headers={
                        "Authorization": f"Bearer {raw_key}",
                        "X-Tomato-Cache": "bypass",
                    },
                    json={
                        "model": "auto",
                        "messages": [{"role": "user", "content": "Hello world"}],
                    },
                )
                assert r_hdr.status_code == 200
                assert r_hdr.headers["x-tomato-cache"] == "BYPASS"
        finally:
            await _cleanup(settings, [(team_id, raw_key)], app.state.redis)
