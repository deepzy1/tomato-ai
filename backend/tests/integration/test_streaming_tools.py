"""Integration tests for SSE streaming (`stream: true`) and tool calling across providers."""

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

ORDER_TOOL = [
    {
        "type": "function",
        "function": {
            "name": "get_order_details",
            "description": "Retrieve order information by ID",
            "parameters": {
                "type": "object",
                "properties": {"order_id": {"type": "string"}},
                "required": ["order_id"],
            },
        },
    }
]


async def _setup_team_and_key(
    settings: Settings,
    *,
    routing_policy: str = "CHEAPEST",
) -> tuple[str, str]:
    team_id = f"tm_s3_{uuid4().hex[:8]}"
    key_id = f"key_s3_{uuid4().hex[:8]}"
    raw_key = generate_api_key()
    engine, session_factory = create_engine_and_sessionmaker(settings)
    try:
        async with session_factory() as session:
            session.add(
                Team(
                    id=team_id,
                    name=f"S3 Stream Team {uuid4().hex[:8]}",
                    routing_policy=routing_policy,
                    rpm_limit=60,
                    is_demo_seed=False,
                )
            )
            await session.flush()
            session.add(
                ApiKey(
                    id=key_id,
                    team_id=team_id,
                    name="S3 Test Key",
                    key_hash=hash_api_key(raw_key),
                    key_prefix=mask_api_key(raw_key),
                    status="Active",
                )
            )
            await session.commit()
    finally:
        await engine.dispose()
    return team_id, raw_key


async def _teardown(settings: Settings, team_id: str, raw_key: str, redis_client) -> None:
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


def _parse_sse_lines(raw_text: str) -> tuple[list[dict], bool]:
    frames: list[dict] = []
    saw_done = False
    for line in raw_text.splitlines():
        stripped = line.strip()
        if not stripped.startswith("data:"):
            continue
        payload = stripped[5:].strip()
        if payload == "[DONE]":
            saw_done = True
            continue
        frames.append(json.loads(payload))
    return frames, saw_done


@respx.mock
async def test_streaming_sse_openai_and_gemini(settings: Settings) -> None:
    team_id, raw_key = await _setup_team_and_key(settings)

    openai_sse = (
        'data: {"id":"chatcmpl_oai_1","object":"chat.completion.chunk","created":1734880000,"model":"gpt-4o-mini","choices":[{"index":0,"delta":{"role":"assistant","content":"Hello "},"finish_reason":null}]}\n\n'
        'data: {"id":"chatcmpl_oai_1","object":"chat.completion.chunk","created":1734880000,"model":"gpt-4o-mini","choices":[{"index":0,"delta":{"content":"OpenAI"},"finish_reason":null}]}\n\n'
        'data: {"id":"chatcmpl_oai_1","object":"chat.completion.chunk","created":1734880000,"model":"gpt-4o-mini","choices":[{"index":0,"delta":{},"finish_reason":"stop"}],"usage":{"prompt_tokens":12,"completion_tokens":4,"total_tokens":16}}\n\n'
        "data: [DONE]\n\n"
    )
    gemini_sse = (
        'data: {"candidates":[{"index":0,"content":{"role":"model","parts":[{"text":"Hello "}]}}],"modelVersion":"gemini-2.0-flash"}\n\n'
        'data: {"candidates":[{"index":0,"content":{"role":"model","parts":[{"text":"Gemini"}]},"finishReason":"STOP"}],"usageMetadata":{"promptTokenCount":10,"candidatesTokenCount":3,"totalTokenCount":13},"modelVersion":"gemini-2.0-flash"}\n\n'
    )

    respx.post("https://api.openai.com/v1/chat/completions").mock(
        return_value=httpx.Response(
            200, headers={"Content-Type": "text/event-stream"}, content=openai_sse.encode()
        )
    )
    respx.post(
        "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:streamGenerateContent?alt=sse"
    ).mock(
        return_value=httpx.Response(
            200, headers={"Content-Type": "text/event-stream"}, content=gemini_sse.encode()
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
        redis_client = app.state.redis
        initial_traces = await redis_client.xlen(TRACE_STREAM_KEY)

        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as ac:
                resp_oai = await ac.post(
                    "/v1/chat/completions",
                    headers={"Authorization": f"Bearer {raw_key}"},
                    json={
                        "model": "gpt-4o-mini",
                        "messages": [{"role": "user", "content": "stream openai"}],
                        "stream": True,
                    },
                )
                assert resp_oai.status_code == 200
                assert resp_oai.headers["content-type"].startswith("text/event-stream")
                assert resp_oai.headers["x-tomato-provider"] == "openai"
                oai_frames, oai_done = _parse_sse_lines(resp_oai.text)
                assert oai_done is True
                assert "".join(
                    f["choices"][0]["delta"].get("content", "")
                    for f in oai_frames
                    if f.get("choices")
                ) == "Hello OpenAI"
                assert oai_frames[-1]["usage"]["total_tokens"] == 16

                resp_gem = await ac.post(
                    "/v1/chat/completions",
                    headers={"Authorization": f"Bearer {raw_key}"},
                    json={
                        "model": "gemini-2.0-flash",
                        "messages": [{"role": "user", "content": "stream gemini"}],
                        "stream": True,
                    },
                )
                assert resp_gem.status_code == 200
                assert resp_gem.headers["content-type"].startswith("text/event-stream")
                assert resp_gem.headers["x-tomato-provider"] == "gemini"
                gem_frames, gem_done = _parse_sse_lines(resp_gem.text)
                assert gem_done is True
                assert "".join(
                    f["choices"][0]["delta"].get("content", "")
                    for f in gem_frames
                    if f.get("choices")
                ) == "Hello Gemini"
                assert gem_frames[-1]["usage"]["total_tokens"] == 13

            assert await redis_client.xlen(TRACE_STREAM_KEY) >= initial_traces + 2
            async with app.state.db_session_factory() as session:
                team = await session.get(Team, team_id)
                assert team is not None
                assert team.tokens_used == 29
        finally:
            await _teardown(settings, team_id, raw_key, redis_client)


@respx.mock
async def test_tool_calling_non_streaming_and_streaming(settings: Settings) -> None:
    team_id, raw_key = await _setup_team_and_key(settings)

    respx.post("https://api.openai.com/v1/chat/completions").mock(
        return_value=httpx.Response(
            200,
            json={
                "id": "chatcmpl_oai_tool",
                "object": "chat.completion",
                "created": 1734880000,
                "model": "gpt-4o-mini",
                "choices": [
                    {
                        "index": 0,
                        "message": {
                            "role": "assistant",
                            "content": None,
                            "tool_calls": [
                                {
                                    "id": "call_oai_1",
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
                "usage": {"prompt_tokens": 25, "completion_tokens": 12, "total_tokens": 37},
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
                            "parts": [
                                {
                                    "functionCall": {
                                        "id": "call_gem_1",
                                        "name": "get_order_details",
                                        "args": {"order_id": "ORD-1002"},
                                    }
                                }
                            ],
                        },
                        "finishReason": "STOP",
                    }
                ],
                "usageMetadata": {
                    "promptTokenCount": 22,
                    "candidatesTokenCount": 10,
                    "totalTokenCount": 32,
                },
            },
        )
    )
    gemini_tool_sse = (
        'data: {"candidates":[{"index":0,"content":{"role":"model","parts":[{"functionCall":{"id":"call_gem_s1","name":"get_order_details","args":{"order_id":"ORD-1003"}}}]},"finishReason":"STOP"}],"usageMetadata":{"promptTokenCount":20,"candidatesTokenCount":9,"totalTokenCount":29}}\n\n'
    )
    respx.post(
        "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:streamGenerateContent?alt=sse"
    ).mock(
        return_value=httpx.Response(
            200, headers={"Content-Type": "text/event-stream"}, content=gemini_tool_sse.encode()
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
        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as ac:
                resp_oai = await ac.post(
                    "/v1/chat/completions",
                    headers={"Authorization": f"Bearer {raw_key}"},
                    json={
                        "model": "gpt-4o-mini",
                        "messages": [{"role": "user", "content": "Check ORD-1001"}],
                        "tools": ORDER_TOOL,
                        "tool_choice": "auto",
                    },
                )
                assert resp_oai.status_code == 200
                oai_choice = resp_oai.json()["choices"][0]
                assert oai_choice["finish_reason"] == "tool_calls"
                assert oai_choice["message"]["tool_calls"][0]["function"]["name"] == "get_order_details"

                resp_gem = await ac.post(
                    "/v1/chat/completions",
                    headers={"Authorization": f"Bearer {raw_key}"},
                    json={
                        "model": "gemini-2.0-flash",
                        "messages": [{"role": "user", "content": "Check ORD-1002"}],
                        "tools": ORDER_TOOL,
                    },
                )
                assert resp_gem.status_code == 200
                gem_choice = resp_gem.json()["choices"][0]
                assert gem_choice["finish_reason"] == "tool_calls"
                assert gem_choice["message"]["tool_calls"][0]["id"] == "call_gem_1"
                assert json.loads(
                    gem_choice["message"]["tool_calls"][0]["function"]["arguments"]
                ) == {"order_id": "ORD-1002"}

                resp_gem_stream = await ac.post(
                    "/v1/chat/completions",
                    headers={"Authorization": f"Bearer {raw_key}"},
                    json={
                        "model": "gemini-2.0-flash",
                        "messages": [{"role": "user", "content": "Check ORD-1003"}],
                        "tools": ORDER_TOOL,
                        "stream": True,
                    },
                )
                assert resp_gem_stream.status_code == 200
                frames, done = _parse_sse_lines(resp_gem_stream.text)
                assert done is True
                assert frames[0]["choices"][0]["finish_reason"] == "tool_calls"
                assert (
                    frames[0]["choices"][0]["delta"]["tool_calls"][0]["function"]["name"]
                    == "get_order_details"
                )
        finally:
            await _teardown(settings, team_id, raw_key, app.state.redis)


@respx.mock
async def test_gateway_openrouter_streaming_reasoning_and_fallback(settings: Settings) -> None:
    team_id, raw_key = await _setup_team_and_key(settings)

    # 1. Reasoning-only + empty/null + mixed reasoning/content + normal content + [DONE]
    or_content_sse = (
        'data: {"id":"gen-gw-1","object":"chat.completion.chunk","created":1734880000,"model":"nvidia/nemotron-3.5-lightning:free","choices":[{"index":0,"delta":{"role":"assistant","content":"","reasoning":"hidden thought"},"finish_reason":null}]}\n\n'
        'data: {"id":"gen-gw-1","object":"chat.completion.chunk","created":1734880000,"model":"nvidia/nemotron-3.5-lightning:free","choices":[{"index":0,"delta":{"content":null,"reasoning_details":[{"type":"reasoning.text","text":"internal trace"}]},"finish_reason":null}]}\n\n'
        'data: {"id":"gen-gw-1","object":"chat.completion.chunk","created":1734880000,"model":"nvidia/nemotron-3.5-lightning:free","choices":[{"index":0,"delta":{"content":"pong","reasoning":"done"},"finish_reason":null}]}\n\n'
        'data: {"id":"gen-gw-1","object":"chat.completion.chunk","created":1734880000,"model":"nvidia/nemotron-3.5-lightning:free","choices":[{"index":0,"delta":{"content":""},"finish_reason":"stop"}],"usage":{"prompt_tokens":10,"completion_tokens":8,"total_tokens":18}}\n\n'
        "data: [DONE]\n\n"
    )
    # 2. Stream completion without assistant content (finish_reason="length" after reasoning)
    or_empty_finish_sse = (
        'data: {"id":"gen-gw-2","object":"chat.completion.chunk","created":1734880000,"model":"liquid/lfm-3-1.7b:free","choices":[{"index":0,"delta":{"role":"assistant","content":"","reasoning":"exhausted tokens"},"finish_reason":null}]}\n\n'
        'data: {"id":"gen-gw-2","object":"chat.completion.chunk","created":1734880000,"model":"liquid/lfm-3-1.7b:free","choices":[{"index":0,"delta":{"content":""},"finish_reason":"length"}],"usage":{"prompt_tokens":12,"completion_tokens":32,"total_tokens":44}}\n\n'
        "data: [DONE]\n\n"
    )
    # 3. Reasoning-only stream that ends abruptly without content, tools, or finish_reason
    or_abrupt_sse = (
        'data: {"id":"gen-gw-3","object":"chat.completion.chunk","created":1734880000,"model":"liquid/lfm-3-1.7b:free","choices":[{"index":0,"delta":{"role":"assistant","content":"","reasoning":"aborted reasoning"},"finish_reason":null}]}\n\n'
        "data: [DONE]\n\n"
    )
    gemini_fallback_sse = (
        'data: {"candidates":[{"index":0,"content":{"role":"model","parts":[{"text":"Fallback ok"}]},"finishReason":"STOP"}],"usageMetadata":{"promptTokenCount":8,"candidatesTokenCount":2,"totalTokenCount":10},"modelVersion":"gemini-2.0-flash"}\n\n'
    )

    respx.post("https://openrouter.ai/api/v1/chat/completions").mock(
        side_effect=[
            httpx.Response(
                200, headers={"Content-Type": "text/event-stream"}, content=or_content_sse.encode()
            ),
            httpx.Response(
                200,
                headers={"Content-Type": "text/event-stream"},
                content=or_empty_finish_sse.encode(),
            ),
            # Retry x2 on abrupt reasoning-only empty stream before falling back to Gemini
            httpx.Response(
                200, headers={"Content-Type": "text/event-stream"}, content=or_abrupt_sse.encode()
            ),
            httpx.Response(
                200, headers={"Content-Type": "text/event-stream"}, content=or_abrupt_sse.encode()
            ),
        ]
    )
    respx.post(
        "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:streamGenerateContent?alt=sse"
    ).mock(
        return_value=httpx.Response(
            200, headers={"Content-Type": "text/event-stream"}, content=gemini_fallback_sse.encode()
        )
    )

    app = create_app(settings.model_copy(update={"RETRY_BACKOFF_MS": 0}))
    async with app.router.lifespan_context(app):
        app.state.provider_registry = ProviderRegistry(
            {
                "openai": OpenAIAdapter(http_client=app.state.http_client, api_key="sk-test"),
                "gemini": GeminiAdapter(http_client=app.state.http_client, api_key="AIza-test"),
                "openrouter": OpenAIAdapter(
                    http_client=app.state.http_client,
                    api_key="sk-or-test",
                    base_url="https://openrouter.ai/api/v1",
                    name="openrouter",
                ),
            }
        )
        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as ac:
                # Case 1: Normal content after reasoning + mixed reasoning/content
                r1 = await ac.post(
                    "/v1/chat/completions",
                    headers={"Authorization": f"Bearer {raw_key}"},
                    json={
                        "model": "openrouter/free",
                        "messages": [{"role": "user", "content": "ping"}],
                        "stream": True,
                    },
                )
                assert r1.status_code == 200
                assert r1.headers["x-tomato-provider"] == "openrouter"
                frames1, done1 = _parse_sse_lines(r1.text)
                assert done1 is True
                assert len(frames1) == 2
                assert frames1[0]["choices"][0]["delta"] == {"role": "assistant", "content": "pong"}
                assert frames1[1]["choices"][0]["finish_reason"] == "stop"
                assert frames1[1]["usage"]["total_tokens"] == 18
                assert "hidden thought" not in r1.text
                assert "internal trace" not in r1.text
                assert "reasoning" not in r1.text

                # Case 2: Stream completion without assistant content (finish_reason="length")
                r2 = await ac.post(
                    "/v1/chat/completions",
                    headers={"Authorization": f"Bearer {raw_key}"},
                    json={
                        "model": "openrouter/free",
                        "messages": [{"role": "user", "content": "short"}],
                        "max_tokens": 32,
                        "stream": True,
                    },
                )
                assert r2.status_code == 200
                frames2, done2 = _parse_sse_lines(r2.text)
                assert done2 is True
                assert len(frames2) == 1
                assert frames2[0]["choices"][0]["delta"] == {"role": "assistant"}
                assert frames2[0]["choices"][0]["finish_reason"] == "length"
                assert frames2[0]["usage"]["total_tokens"] == 44
                assert "exhausted tokens" not in r2.text

                # Case 3: Abrupt reasoning-only stream without output/finish_reason -> falls back to Gemini
                r3 = await ac.post(
                    "/v1/chat/completions",
                    headers={"Authorization": f"Bearer {raw_key}"},
                    json={
                        "model": "openrouter/free",
                        "messages": [{"role": "user", "content": "fallback"}],
                        "stream": True,
                    },
                )
                assert r3.status_code == 200
                assert r3.headers["x-tomato-provider"] == "gemini"
                assert r3.headers["x-tomato-fallback"] == "true"
                frames3, done3 = _parse_sse_lines(r3.text)
                assert done3 is True
                assert "".join(
                    f["choices"][0]["delta"].get("content", "")
                    for f in frames3
                    if f.get("choices")
                ) == "Fallback ok"
                assert "aborted reasoning" not in r3.text
        finally:
            await _teardown(settings, team_id, raw_key, app.state.redis)
