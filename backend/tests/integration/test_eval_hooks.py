"""Integration tests for competition evaluation hooks (/api/eval/*)."""

import httpx
import respx
from sqlalchemy import select

from app.core.config import Settings
from app.core.security import API_KEY_PREFIX, hash_api_key
from app.db.models import ApiKey, Team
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
                        team = await session.get(Team, tid)
                        if team is not None:
                            await session.delete(team)
                    await session.commit()
            finally:
                await engine.dispose()
