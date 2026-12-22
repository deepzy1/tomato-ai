"""Live provider smoke tests (OpenAI skipped when OPENAI_API_KEY absent; Gemini runs live)."""

import json
import os
import time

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


async def _cleanup_live_team(
    settings,
    raw_key: str | None,
    team_id: str | None,
    redis_client,
) -> None:
    if raw_key:
        await redis_client.delete(f"{AUTH_CACHE_KEY_PREFIX}{hash_api_key(raw_key)}")
    if team_id:
        epoch_min = int(time.time() // 60)
        await redis_client.delete(
            f"budget:team:{team_id}:inr",
            f"budget:team:{team_id}:tokens",
            "cb:openai:state",
            "cb:openai:failures",
            "cb:openai:opened_at",
            "cb:gemini:state",
            "cb:gemini:failures",
            "cb:gemini:opened_at",
        )
        engine, session_factory = create_engine_and_sessionmaker(settings)
        try:
            async with session_factory() as session:
                key_rows = (
                    await session.scalars(select(ApiKey).where(ApiKey.team_id == team_id))
                ).all()
                for kr in key_rows:
                    await redis_client.delete(f"rl:key:{kr.id}:{epoch_min}")
                team = await session.get(Team, team_id)
                if team is not None:
                    await session.delete(team)
                    await session.commit()
        finally:
            await engine.dispose()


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


async def test_live_gemini_non_stream_stream_and_tools() -> None:
    settings = get_settings()
    api_key = os.getenv("GEMINI_API_KEY") or settings.GEMINI_API_KEY
    if not api_key:
        pytest.skip("GEMINI_API_KEY is not configured")

    async with httpx.AsyncClient(timeout=30.0) as client:
        adapter = GeminiAdapter(http_client=client, api_key=api_key)

        # 1. Non-streaming direct Gemini call (using active Gemini 3.5 Flash Lite)
        resp = await adapter.chat_completion(
            NormalizedChatRequest(
                model="gemini-3.5-flash-lite",
                messages=[NormalizedMessage(role="user", content="Reply with one word: pong")],
                max_tokens=32,
                temperature=0.0,
            )
        )
        assert resp.choices
        assert resp.choices[0].message.content
        assert resp.usage.total_tokens > 0

        # 2. Streaming SSE directly through GeminiAdapter
        chunks = [
            c
            async for c in adapter.chat_completion_stream(
                NormalizedChatRequest(
                    model="gemini-3.5-flash-lite",
                    messages=[NormalizedMessage(role="user", content="Count 1, 2, 3")],
                    max_tokens=32,
                    temperature=0.0,
                    stream=True,
                )
            )
        ]
        assert chunks
        text = "".join(c.choices[0].delta.content or "" for c in chunks if c.choices)
        assert text.strip()
        assert any(c.usage is not None and c.usage.total_tokens > 0 for c in chunks)


async def test_live_gateway_gemini_streaming_tools_and_chaos() -> None:
    settings = get_settings()
    gemini_key = os.getenv("GEMINI_API_KEY") or settings.GEMINI_API_KEY
    if not gemini_key:
        pytest.skip("GEMINI_API_KEY is not configured")

    live_settings = settings.model_copy(
        update={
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
                    json={"rpm": 30, "budget_inr": 500, "blocked_topics": ["gambling"]},
                )
                assert team_resp.status_code == 200
                raw_key = team_resp.json()["api_key"]

                async with app.state.db_session_factory() as session:
                    key_row = await session.scalar(
                        select(ApiKey).where(ApiKey.key_hash == hash_api_key(raw_key))
                    )
                    if key_row:
                        team_id = key_row.team_id

                # 1. Gateway model="auto" + stream=true + X-Tomato-Chaos: fail-provider=openai -> Gemini
                stream_resp = await ac.post(
                    "/v1/chat/completions",
                    headers={
                        "Authorization": f"Bearer {raw_key}",
                        "X-Tomato-Chaos": "fail-provider=openai",
                    },
                    json={
                        "model": "auto",
                        "messages": [{"role": "user", "content": "Say hello in 3 words."}],
                        "max_tokens": 32,
                        "temperature": 0.0,
                        "stream": True,
                    },
                )
                assert stream_resp.status_code == 200
                assert stream_resp.headers["x-tomato-provider"] == "gemini"
                assert "data: [DONE]" in stream_resp.text

                # 2. Gateway tool calling against live Gemini
                tool_resp = await ac.post(
                    "/v1/chat/completions",
                    headers={"Authorization": f"Bearer {raw_key}"},
                    json={
                        "model": "gemini-3.5-flash-lite",
                        "messages": [
                            {
                                "role": "user",
                                "content": "Use get_order_details to look up order ORD-1001.",
                            }
                        ],
                        "tools": [
                            {
                                "type": "function",
                                "function": {
                                    "name": "get_order_details",
                                    "description": "Get order status and refund details by order_id",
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
                assert tool_resp.status_code == 200
                assert tool_resp.headers["x-tomato-provider"] == "gemini"
                tool_data = tool_resp.json()
                assert tool_data["choices"][0]["finish_reason"] == "tool_calls"
                tool_calls = tool_data["choices"][0]["message"]["tool_calls"]
                assert tool_calls
                assert tool_calls[0]["function"]["name"] == "get_order_details"
                assert json.loads(tool_calls[0]["function"]["arguments"])["order_id"] == "ORD-1001"
        finally:
            await _cleanup_live_team(live_settings, raw_key, team_id, app.state.redis)


async def test_live_gateway_end_to_end() -> None:
    settings = get_settings()
    openai_key = os.getenv("OPENAI_API_KEY") or settings.OPENAI_API_KEY
    gemini_key = os.getenv("GEMINI_API_KEY") or settings.GEMINI_API_KEY
    if not openai_key or not gemini_key:
        pytest.skip("Both OPENAI_API_KEY and GEMINI_API_KEY are required for live dual-provider E2E")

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
                    ("gemini-3.5-flash-lite", "gemini"),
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
            await _cleanup_live_team(live_settings, raw_key, team_id, app.state.redis)
