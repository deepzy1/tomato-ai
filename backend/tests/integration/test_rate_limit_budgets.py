"""Integration tests for per-key RPM rate limiting and per-team INR/token budgets."""

import time
from uuid import uuid4

import httpx
import respx
from sqlalchemy import select

from app.core.config import Settings
from app.core.security import hash_api_key
from app.db.models import ApiKey, Team
from app.db.session import create_engine_and_sessionmaker
from app.gateway.auth import AUTH_CACHE_KEY_PREFIX
from app.main import create_app
from app.providers.gemini_adapter import GeminiAdapter
from app.providers.openai_adapter import OpenAIAdapter
from app.providers.registry import ProviderRegistry


async def _cleanup_eval_team(
    settings: Settings,
    raw_keys: list[str],
    redis_client,
) -> None:
    engine, session_factory = create_engine_and_sessionmaker(settings)
    try:
        async with session_factory() as session:
            for rk in raw_keys:
                key_hash = hash_api_key(rk)
                await redis_client.delete(f"{AUTH_CACHE_KEY_PREFIX}{key_hash}")
                key_row = await session.scalar(
                    select(ApiKey).where(ApiKey.key_hash == key_hash)
                )
                if key_row is not None:
                    epoch_min = int(time.time() // 60)
                    await redis_client.delete(
                        f"rl:key:{key_row.id}:{epoch_min}",
                        f"rl:key:{key_row.id}:{epoch_min - 1}",
                        f"budget:team:{key_row.team_id}:inr",
                        f"budget:team:{key_row.team_id}:tokens",
                    )
                    team = await session.get(Team, key_row.team_id)
                    if team is not None:
                        await session.delete(team)
            await session.commit()
    finally:
        await engine.dispose()


@respx.mock
async def test_rpm_rate_limit_returns_429_with_retry_after(settings: Settings) -> None:
    respx.post(
        "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent"
    ).mock(
        return_value=httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "index": 0,
                        "content": {"role": "model", "parts": [{"text": "ok"}]},
                        "finishReason": "STOP",
                    }
                ],
                "usageMetadata": {"promptTokenCount": 5, "candidatesTokenCount": 2, "totalTokenCount": 7},
            },
        )
    )

    enabled_settings = settings.model_copy(update={"ENABLE_EVAL_TEST_HOOKS": True})
    app = create_app(enabled_settings)
    created_keys: list[str] = []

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
                team_resp = await ac.post(
                    "/api/eval/team",
                    json={"rpm": 3, "budget_inr": 100.0},
                )
                assert team_resp.status_code == 200
                raw_key = team_resp.json()["api_key"]
                created_keys.append(raw_key)

                for i in range(3):
                    r = await ac.post(
                        "/v1/chat/completions",
                        headers={"Authorization": f"Bearer {raw_key}"},
                        json={"model": "auto", "messages": [{"role": "user", "content": f"hi {i}"}]},
                    )
                    assert r.status_code == 200

                r_blocked = await ac.post(
                    "/v1/chat/completions",
                    headers={"Authorization": f"Bearer {raw_key}"},
                    json={"model": "auto", "messages": [{"role": "user", "content": "hi 4"}]},
                )
                assert r_blocked.status_code == 429
                assert r_blocked.json()["error"]["code"] == "rate_limit_exceeded"
                assert int(r_blocked.headers["retry-after"]) >= 1
        finally:
            await _cleanup_eval_team(settings, created_keys, app.state.redis)


@respx.mock
async def test_inr_budget_exhaustion_returns_429_and_reconciles_db(settings: Settings) -> None:
    # gemini-2.0-flash: 2000 input (0.0170 INR) + 1000 output (0.0340 INR) = 0.0510 INR
    respx.post(
        "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent"
    ).mock(
        return_value=httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "index": 0,
                        "content": {"role": "model", "parts": [{"text": "Expensive reply"}]},
                        "finishReason": "STOP",
                    }
                ],
                "usageMetadata": {
                    "promptTokenCount": 2000,
                    "candidatesTokenCount": 1000,
                    "totalTokenCount": 3000,
                },
            },
        )
    )

    enabled_settings = settings.model_copy(update={"ENABLE_EVAL_TEST_HOOKS": True})
    app = create_app(enabled_settings)
    created_keys: list[str] = []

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
                # Budget = 0.05 INR; first call costs 0.051 INR -> exceeds budget for call #2
                team_resp = await ac.post(
                    "/api/eval/team",
                    json={"rpm": 60, "budget_inr": 0.05},
                )
                assert team_resp.status_code == 200
                raw_key = team_resp.json()["api_key"]
                created_keys.append(raw_key)

                r1 = await ac.post(
                    "/v1/chat/completions",
                    headers={"Authorization": f"Bearer {raw_key}"},
                    json={"model": "auto", "messages": [{"role": "user", "content": "first"}]},
                )
                assert r1.status_code == 200

                # Verify Postgres team ledger matches exact provider token count & INR cost
                async with app.state.db_session_factory() as session:
                    key_row = await session.scalar(
                        select(ApiKey).where(ApiKey.key_hash == hash_api_key(raw_key))
                    )
                    assert key_row is not None
                    team_row = await session.get(Team, key_row.team_id)
                    assert team_row is not None
                    assert team_row.tokens_used == 3000
                    assert float(team_row.current_spend_inr) == 0.051

                # Second request blocked with 429 budget_exceeded
                r2 = await ac.post(
                    "/v1/chat/completions",
                    headers={"Authorization": f"Bearer {raw_key}"},
                    json={"model": "auto", "messages": [{"role": "user", "content": "second"}]},
                )
                assert r2.status_code == 429
                assert r2.json()["error"]["code"] == "budget_exceeded"
        finally:
            await _cleanup_eval_team(settings, created_keys, app.state.redis)


@respx.mock
async def test_token_budget_exhaustion_returns_429(settings: Settings) -> None:
    respx.post(
        "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent"
    ).mock(
        return_value=httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "index": 0,
                        "content": {"role": "model", "parts": [{"text": "ok"}]},
                        "finishReason": "STOP",
                    }
                ],
                "usageMetadata": {
                    "promptTokenCount": 600,
                    "candidatesTokenCount": 500,
                    "totalTokenCount": 1100,
                },
            },
        )
    )

    enabled_settings = settings.model_copy(update={"ENABLE_EVAL_TEST_HOOKS": True})
    app = create_app(enabled_settings)
    created_keys: list[str] = []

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
                team_resp = await ac.post(
                    "/api/eval/team",
                    json={"rpm": 60, "budget_inr": 500.0},
                )
                raw_key = team_resp.json()["api_key"]
                created_keys.append(raw_key)

                # Lower token_budget to 1000 directly in DB for test
                async with app.state.db_session_factory() as session:
                    key_row = await session.scalar(
                        select(ApiKey).where(ApiKey.key_hash == hash_api_key(raw_key))
                    )
                    assert key_row is not None
                    team_row = await session.get(Team, key_row.team_id)
                    assert team_row is not None
                    team_row.token_budget = 1000
                    await session.commit()

                r1 = await ac.post(
                    "/v1/chat/completions",
                    headers={"Authorization": f"Bearer {raw_key}"},
                    json={"model": "auto", "messages": [{"role": "user", "content": "one"}]},
                )
                assert r1.status_code == 200

                r2 = await ac.post(
                    "/v1/chat/completions",
                    headers={"Authorization": f"Bearer {raw_key}"},
                    json={"model": "auto", "messages": [{"role": "user", "content": "two"}]},
                )
                assert r2.status_code == 429
                assert r2.json()["error"]["code"] == "budget_exceeded"
        finally:
            await _cleanup_eval_team(settings, created_keys, app.state.redis)
