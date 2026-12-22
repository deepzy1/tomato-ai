"""Live provider smoke tests (skipped automatically if API keys are absent)."""

import os

import httpx
import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.core.security import hash_api_key
from app.db.models import ApiKey, Team
from app.db.session import create_engine_and_sessionmaker
from app.gateway.auth import AUTH_CACHE_KEY_PREFIX
from app.main import create_app
from app.providers.base import NormalizedChatRequest, NormalizedMessage
from app.providers.gemini_adapter import GeminiAdapter
from app.providers.openai_adapter import OpenAIAdapter

pytestmark = pytest.mark.live


async def test_live_openai_gpt_4o_mini() -> None:
    settings = get_settings()
    api_key = os.getenv("OPENAI_API_KEY") or settings.OPENAI_API_KEY
    if not api_key:
        pytest.skip("OPENAI_API_KEY is not configured")

    async with httpx.AsyncClient(timeout=20.0) as client:
        adapter = OpenAIAdapter(http_client=client, api_key=api_key)
        resp = await adapter.chat_completion(
            NormalizedChatRequest(
                model="gpt-4o-mini",
                messages=[NormalizedMessage(role="user", content="Reply with one word: pong")],
                max_tokens=16,
                temperature=0.0,
            )
        )

    assert resp.choices
    assert resp.choices[0].message.content
    assert resp.usage.prompt_tokens > 0
    assert resp.usage.completion_tokens > 0


async def test_live_gemini_2_0_flash() -> None:
    settings = get_settings()
    api_key = os.getenv("GEMINI_API_KEY") or settings.GEMINI_API_KEY
    if not api_key:
        pytest.skip("GEMINI_API_KEY is not configured")

    async with httpx.AsyncClient(timeout=20.0) as client:
        adapter = GeminiAdapter(http_client=client, api_key=api_key)
        resp = await adapter.chat_completion(
            NormalizedChatRequest(
                model="gemini-2.0-flash",
                messages=[NormalizedMessage(role="user", content="Reply with one word: pong")],
                max_tokens=16,
                temperature=0.0,
            )
        )

    assert resp.choices
    assert resp.choices[0].message.content
    assert resp.usage.prompt_tokens > 0
    assert resp.usage.completion_tokens > 0


async def test_live_gateway_end_to_end() -> None:
    settings = get_settings()
    openai_key = os.getenv("OPENAI_API_KEY") or settings.OPENAI_API_KEY
    gemini_key = os.getenv("GEMINI_API_KEY") or settings.GEMINI_API_KEY
    if not openai_key or not gemini_key:
        pytest.skip("Both OPENAI_API_KEY and GEMINI_API_KEY are required for live gateway E2E")

    live_settings = settings.model_copy(
        update={
            "OPENAI_API_KEY": openai_key,
            "GEMINI_API_KEY": gemini_key,
            "ENABLE_EVAL_TEST_HOOKS": True,
        }
    )
    app = create_app(live_settings)
    team_id: str | None = None
    raw_key: str | None = None

    async with app.router.lifespan_context(app):
        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://testserver"
            ) as ac:
                team_resp = await ac.post(
                    "/api/eval/team",
                    json={"rpm": 60, "budget_inr": 500, "blocked_topics": ["gambling"]},
                )
                assert team_resp.status_code == 200
                raw_key = team_resp.json()["api_key"]

                async with app.state.db_session_factory() as session:
                    key_row = await session.scalar(
                        select(ApiKey).where(ApiKey.key_hash == hash_api_key(raw_key))
                    )
                    if key_row:
                        team_id = key_row.team_id

                for model, expected_provider in (
                    ("gpt-4o-mini", "openai"),
                    ("gemini-2.0-flash", "gemini"),
                ):
                    chat_resp = await ac.post(
                        "/v1/chat/completions",
                        headers={"Authorization": f"Bearer {raw_key}"},
                        json={
                            "model": model,
                            "messages": [
                                {"role": "user", "content": "Reply with one word: hello"}
                            ],
                            "max_tokens": 16,
                            "temperature": 0.0,
                        },
                    )
                    assert chat_resp.status_code == 200
                    assert chat_resp.headers["x-tomato-provider"] == expected_provider
                    data = chat_resp.json()
                    assert data["choices"][0]["message"]["content"]
                    assert data["usage"]["total_tokens"] > 0
        finally:
            if raw_key:
                await app.state.redis.delete(
                    f"{AUTH_CACHE_KEY_PREFIX}{hash_api_key(raw_key)}"
                )
            if team_id:
                engine, session_factory = create_engine_and_sessionmaker(live_settings)
                try:
                    async with session_factory() as session:
                        team = await session.get(Team, team_id)
                        if team is not None:
                            await session.delete(team)
                            await session.commit()
                finally:
                    await engine.dispose()
