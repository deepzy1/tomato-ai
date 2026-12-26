"""Unit tests for policy router, EWMA latency, chaos parsing, circuit breaker, and adapter tools/SSE."""

import json
import time
from typing import Any

import httpx
import pytest
import respx

from app.gateway.circuit_breaker import (
    CB_STATE_CLOSED,
    CB_STATE_HALF_OPEN,
    CB_STATE_OPEN,
    CircuitBreaker,
)
from app.gateway.router import (
    LATENCY_KEY_PREFIX,
    parse_chaos_header,
    record_provider_latency,
    resolve_route_candidates,
)
from app.providers.base import NormalizedChatRequest, NormalizedMessage
from app.providers.gemini_adapter import GeminiAdapter
from app.providers.openai_adapter import OpenAIAdapter
from app.providers.registry import ProviderRegistry


class FakeRedis:
    """Minimal async in-memory Redis mock supporting mget/get/set/incr/expire/delete/pipeline."""

    def __init__(self) -> None:
        self._store: dict[str, str] = {}

    async def get(self, key: str) -> str | None:
        return self._store.get(key)

    async def mget(self, *keys: str) -> list[str | None]:
        flat: list[str] = []
        for k in keys:
            if isinstance(k, (list, tuple)):
                flat.extend(k)
            else:
                flat.append(k)
        return [self._store.get(k) for k in flat]

    async def set(self, key: str, value: str, nx: bool = False, ex: int | None = None) -> bool:
        if nx and key in self._store:
            return False
        self._store[key] = str(value)
        return True

    async def incr(self, key: str) -> int:
        val = int(self._store.get(key, "0")) + 1
        self._store[key] = str(val)
        return val

    async def expire(self, key: str, seconds: int) -> bool:
        return key in self._store

    async def delete(self, *keys: str) -> int:
        removed = 0
        for k in keys:
            if k in self._store:
                del self._store[k]
                removed += 1
        return removed

    def pipeline(self) -> "FakePipeline":
        return FakePipeline(self)


class FakePipeline:
    def __init__(self, redis: FakeRedis) -> None:
        self._redis = redis
        self._ops: list[tuple[str, tuple[Any, ...]]] = []

    def set(self, key: str, value: str, **kwargs: Any) -> "FakePipeline":
        self._ops.append(("set", (key, value)))
        return self

    def delete(self, *keys: str) -> "FakePipeline":
        self._ops.append(("delete", keys))
        return self

    async def execute(self) -> list[Any]:
        results = []
        for op, args in self._ops:
            if op == "set":
                results.append(await self._redis.set(args[0], args[1]))
            elif op == "delete":
                results.append(await self._redis.delete(*args))
        return results


def _build_registry() -> ProviderRegistry:
    client = httpx.AsyncClient()
    return ProviderRegistry(
        {
            "openai": OpenAIAdapter(http_client=client, api_key="sk-test"),
            "gemini": GeminiAdapter(http_client=client, api_key="AIza-test"),
        }
    )


def test_parse_chaos_header() -> None:
    assert parse_chaos_header(None) is None
    assert parse_chaos_header("") is None
    assert parse_chaos_header("fail-provider=openai") == "openai"
    assert parse_chaos_header(" fail-provider = GEMINI ") == "gemini"
    assert parse_chaos_header("latency=100, fail-provider=openai") == "openai"
    assert parse_chaos_header("other=value") is None


async def test_router_policy_ordering_cheapest_best_quality_and_fastest() -> None:
    redis = FakeRedis()
    registry = _build_registry()

    cheapest = await resolve_route_candidates(
        requested_model="auto",
        routing_policy="CHEAPEST",
        registry=registry,
        redis_client=redis,
    )
    assert [(c.provider_name, c.model_name) for c in cheapest] == [
        ("gemini", "gemini-2.0-flash"),
        ("openai", "gpt-4o-mini"),
    ]

    best = await resolve_route_candidates(
        requested_model="auto",
        routing_policy="BEST_QUALITY",
        registry=registry,
        redis_client=redis,
    )
    assert [(c.provider_name, c.model_name) for c in best] == [
        ("openai", "gpt-4o"),
        ("gemini", "gemini-1.5-pro"),
    ]

    # Record lower EWMA latency for OpenAI than Gemini -> FASTEST prefers OpenAI
    await redis.set(f"{LATENCY_KEY_PREFIX}openai", "250.0")
    await redis.set(f"{LATENCY_KEY_PREFIX}gemini", "900.0")
    fastest_openai = await resolve_route_candidates(
        requested_model="auto",
        routing_policy="FASTEST",
        registry=registry,
        redis_client=redis,
    )
    assert [(c.provider_name, c.model_name) for c in fastest_openai] == [
        ("openai", "gpt-4o-mini"),
        ("gemini", "gemini-2.0-flash"),
    ]

    # Update EWMA for Gemini with fast samples -> Gemini becomes faster
    await redis.set(f"{LATENCY_KEY_PREFIX}gemini", "120.0")
    ewma = await record_provider_latency(redis, "gemini", 100.0, alpha=0.5)
    assert ewma == 110.0
    fastest_gemini = await resolve_route_candidates(
        requested_model="auto",
        routing_policy="FASTEST",
        registry=registry,
        redis_client=redis,
    )
    assert fastest_gemini[0].provider_name == "gemini"


async def test_router_explicit_model_and_unknown_model_fallback() -> None:
    redis = FakeRedis()
    registry = _build_registry()

    explicit_openai = await resolve_route_candidates(
        requested_model="gpt-4o-mini",
        routing_policy="BEST_QUALITY",
        registry=registry,
        redis_client=redis,
    )
    assert [(c.provider_name, c.model_name) for c in explicit_openai] == [
        ("openai", "gpt-4o-mini"),
        ("gemini", "gemini-2.0-flash"),
    ]

    explicit_gemini = await resolve_route_candidates(
        requested_model="gemini-3.5-flash-lite",
        routing_policy="CHEAPEST",
        registry=registry,
        redis_client=redis,
    )
    assert [(c.provider_name, c.model_name) for c in explicit_gemini] == [
        ("gemini", "gemini-3.5-flash-lite"),
        ("openai", "gpt-4o-mini"),
    ]

    # Unrecognized model routes according to team policy
    unknown = await resolve_route_candidates(
        requested_model="custom-alias-v9",
        routing_policy="BEST_QUALITY",
        registry=registry,
        redis_client=redis,
    )
    assert unknown[0].provider_name == "openai"
    assert unknown[0].model_name == "gpt-4o"


async def test_router_excludes_unconfigured_providers_and_preserves_explicit_provider() -> None:
    redis = FakeRedis()
    client = httpx.AsyncClient()

    # 1. Only Gemini is configured; OpenAI & OpenRouter have no keys
    gemini_only_registry = ProviderRegistry(
        {
            "openai": OpenAIAdapter(http_client=client, api_key=None),
            "gemini": GeminiAdapter(http_client=client, api_key="AIza-test"),
            "openrouter": OpenAIAdapter(
                http_client=client,
                api_key="",
                base_url="https://openrouter.ai/api/v1",
                name="openrouter",
            ),
        }
    )
    for policy in ("CHEAPEST", "FASTEST", "BEST_QUALITY"):
        auto_candidates = await resolve_route_candidates(
            requested_model="auto",
            routing_policy=policy,
            registry=gemini_only_registry,
            redis_client=redis,
        )
        assert [c.provider_name for c in auto_candidates] == ["gemini"]

    explicit_gemini = await resolve_route_candidates(
        requested_model="gemini-3.5-flash-lite",
        routing_policy="CHEAPEST",
        registry=gemini_only_registry,
        redis_client=redis,
    )
    assert [(c.provider_name, c.model_name) for c in explicit_gemini] == [
        ("gemini", "gemini-3.5-flash-lite")
    ]

    # 2. No providers configured -> auto returns [], explicit returns only the requested provider
    empty_registry = ProviderRegistry(
        {
            "openai": OpenAIAdapter(http_client=client, api_key=None),
            "gemini": GeminiAdapter(http_client=client, api_key=None),
            "openrouter": OpenAIAdapter(
                http_client=client,
                api_key=None,
                base_url="https://openrouter.ai/api/v1",
                name="openrouter",
            ),
        }
    )
    assert (
        await resolve_route_candidates(
            requested_model="auto",
            routing_policy="CHEAPEST",
            registry=empty_registry,
            redis_client=redis,
        )
        == []
    )
    explicit_unconfigured_gemini = await resolve_route_candidates(
        requested_model="gemini-3.5-flash-lite",
        routing_policy="CHEAPEST",
        registry=empty_registry,
        redis_client=redis,
    )
    assert [(c.provider_name, c.model_name) for c in explicit_unconfigured_gemini] == [
        ("gemini", "gemini-3.5-flash-lite")
    ]


async def test_circuit_breaker_state_transitions_closed_open_half_open_closed() -> None:
    redis = FakeRedis()
    cb = CircuitBreaker(
        redis_client=redis,
        failure_threshold=5,
        cooldown_seconds=30.0,
    )

    assert await cb.get_state("openai") == CB_STATE_CLOSED
    allowed, state = await cb.allow_request("openai")
    assert (allowed, state) == (True, CB_STATE_CLOSED)

    # 4 failures keep circuit CLOSED
    for _ in range(4):
        assert await cb.record_failure("openai") == CB_STATE_CLOSED
    assert await cb.get_state("openai") == CB_STATE_CLOSED

    # 5th failure opens circuit
    assert await cb.record_failure("openai") == CB_STATE_OPEN
    allowed_open, state_open = await cb.allow_request("openai")
    assert (allowed_open, state_open) == (False, CB_STATE_OPEN)

    # Simulate cooldown expiry -> transitions to HALF-OPEN and allows exactly 1 probe
    await redis.set("cb:openai:opened_at", str(time.time() - 35.0))
    assert await cb.get_state("openai") == CB_STATE_HALF_OPEN

    allowed_probe, state_probe = await cb.allow_request("openai")
    assert (allowed_probe, state_probe) == (True, CB_STATE_HALF_OPEN)

    # Concurrent second request while probe lock is active is rejected
    allowed_second, state_second = await cb.allow_request("openai")
    assert (allowed_second, state_second) == (False, CB_STATE_HALF_OPEN)

    # Probe failure re-opens circuit
    assert await cb.record_failure("openai") == CB_STATE_OPEN
    allowed_after_fail, _ = await cb.allow_request("openai")
    assert allowed_after_fail is False

    # Cooldown elapses again -> probe succeeds -> CLOSED
    await redis.set("cb:openai:opened_at", str(time.time() - 35.0))
    allowed_probe2, _ = await cb.allow_request("openai")
    assert allowed_probe2 is True
    assert await cb.record_success("openai") == CB_STATE_CLOSED
    assert await cb.get_state("openai") == CB_STATE_CLOSED


def test_gemini_adapter_tools_and_thought_filtering() -> None:
    adapter = GeminiAdapter(http_client=httpx.AsyncClient(), api_key="AIza-test")
    req = NormalizedChatRequest(
        model="gemini-3.5-flash-lite",
        messages=[
            NormalizedMessage(role="user", content="Check ORD-1001"),
            NormalizedMessage(
                role="assistant",
                content=None,
                tool_calls=[
                    {
                        "id": "call_123",
                        "type": "function",
                        "function": {
                            "name": "get_order_details",
                            "arguments": '{"order_id": "ORD-1001"}',
                        },
                    }
                ],
            ),
            NormalizedMessage(
                role="tool",
                tool_call_id="call_123",
                content='{"order_id": "ORD-1001", "status": "Delivered"}',
            ),
        ],
        tools=[
            {
                "type": "function",
                "function": {
                    "name": "get_order_details",
                    "description": "Fetch order info",
                    "parameters": {
                        "$schema": "http://json-schema.org/draft-07/schema#",
                        "type": "object",
                        "properties": {"order_id": {"type": "string"}},
                        "required": ["order_id"],
                        "additionalProperties": False,
                    },
                },
            }
        ],
        tool_choice="auto",
    )
    payload = adapter.build_payload(req)
    decl = payload["tools"][0]["functionDeclarations"][0]
    assert "$schema" not in decl["parameters"]
    assert "additionalProperties" not in decl["parameters"]
    assert payload["toolConfig"] == {"functionCallingConfig": {"mode": "AUTO"}}
    assert payload["contents"][1]["parts"][0]["functionCall"] == {
        "name": "get_order_details",
        "args": {"order_id": "ORD-1001"},
    }
    assert payload["contents"][2]["parts"][0]["functionResponse"] == {
        "name": "get_order_details",
        "response": {"order_id": "ORD-1001", "status": "Delivered"},
    }

    parsed = adapter.parse_response(
        {
            "candidates": [
                {
                    "index": 0,
                    "content": {
                        "parts": [
                            {"text": "internal thought", "thought": True},
                            {
                                "functionCall": {
                                    "id": "call_999",
                                    "name": "get_order_details",
                                    "args": {"order_id": "ORD-1001"},
                                }
                            },
                        ]
                    },
                    "finishReason": "STOP",
                }
            ],
            "usageMetadata": {"promptTokenCount": 15, "candidatesTokenCount": 8, "totalTokenCount": 23},
        },
        requested_model="gemini-3.5-flash-lite",
    )
    assert parsed.choices[0].finish_reason == "tool_calls"
    assert parsed.choices[0].message.content is None
    assert parsed.choices[0].message.tool_calls is not None
    assert parsed.choices[0].message.tool_calls[0]["id"] == "call_999"
    assert json.loads(parsed.choices[0].message.tool_calls[0]["function"]["arguments"]) == {
        "order_id": "ORD-1001"
    }


@respx.mock
async def test_openai_adapter_stream_and_tools_payload() -> None:
    sse_body = (
        'data: {"id":"chatcmpl_1","object":"chat.completion.chunk","created":1734880000,"model":"gpt-4o-mini","choices":[{"index":0,"delta":{"role":"assistant","content":"Hello"},"finish_reason":null}]}\n\n'
        'data: {"id":"chatcmpl_1","object":"chat.completion.chunk","created":1734880000,"model":"gpt-4o-mini","choices":[{"index":0,"delta":{},"finish_reason":"stop"}],"usage":{"prompt_tokens":10,"completion_tokens":2,"total_tokens":12}}\n\n'
        "data: [DONE]\n\n"
    )
    route = respx.post("https://api.openai.com/v1/chat/completions").mock(
        return_value=httpx.Response(
            200,
            headers={"Content-Type": "text/event-stream"},
            content=sse_body.encode(),
        )
    )

    async with httpx.AsyncClient() as client:
        adapter = OpenAIAdapter(http_client=client, api_key="sk-test")
        chunks = [
            chunk
            async for chunk in adapter.chat_completion_stream(
                NormalizedChatRequest(
                    model="gpt-4o-mini",
                    messages=[NormalizedMessage(role="user", content="Hi")],
                    stream=True,
                )
            )
        ]

    assert route.called
    sent_payload = json.loads(route.calls[0].request.content)
    assert sent_payload["stream"] is True
    assert sent_payload["stream_options"] == {"include_usage": True}
    assert len(chunks) == 2
    assert chunks[0].choices[0].delta.content == "Hello"
    assert chunks[1].choices[0].finish_reason == "stop"
    assert chunks[1].usage is not None
    assert chunks[1].usage.total_tokens == 12


async def test_router_three_providers_openrouter_explicit_and_auto_fallback() -> None:
    redis = FakeRedis()
    client = httpx.AsyncClient()
    registry = ProviderRegistry(
        {
            "openai": OpenAIAdapter(http_client=client, api_key="sk-test"),
            "gemini": GeminiAdapter(http_client=client, api_key="AIza-test"),
            "openrouter": OpenAIAdapter(
                http_client=client,
                api_key="sk-or-test",
                base_url="https://openrouter.ai/api/v1",
                name="openrouter",
            ),
        }
    )

    assert parse_chaos_header("fail-provider=openrouter") == "openrouter"

    explicit_or = await resolve_route_candidates(
        requested_model="openrouter/free",
        routing_policy="CHEAPEST",
        registry=registry,
        redis_client=redis,
    )
    assert [(c.provider_name, c.model_name) for c in explicit_or] == [
        ("openrouter", "openrouter/free"),
        ("gemini", "gemini-2.0-flash"),
        ("openai", "gpt-4o-mini"),
    ]

    cheapest = await resolve_route_candidates(
        requested_model="auto",
        routing_policy="CHEAPEST",
        registry=registry,
        redis_client=redis,
    )
    assert [(c.provider_name, c.model_name) for c in cheapest] == [
        ("gemini", "gemini-2.0-flash"),
        ("openai", "gpt-4o-mini"),
        ("openrouter", "openrouter/free"),
    ]

    await redis.set(f"{LATENCY_KEY_PREFIX}openrouter", "150.0")
    await redis.set(f"{LATENCY_KEY_PREFIX}gemini", "650.0")
    await redis.set(f"{LATENCY_KEY_PREFIX}openai", "780.0")
    fastest_or = await resolve_route_candidates(
        requested_model="auto",
        routing_policy="FASTEST",
        registry=registry,
        redis_client=redis,
    )
    assert fastest_or[0].provider_name == "openrouter"
    assert fastest_or[0].model_name == "openrouter/free"


@respx.mock
async def test_openrouter_adapter_stream_and_tools_payload() -> None:
    sse_body = (
        'data: {"id":"gen-or-s1","object":"chat.completion.chunk","created":1734880000,"model":"openrouter/free","choices":[{"index":0,"delta":{"role":"assistant","tool_calls":[{"index":0,"id":"call_or_1","type":"function","function":{"name":"get_order_details","arguments":"{\\"order_id\\": \\"ORD-1001\\"}"}}]},"finish_reason":null}]}\n\n'
        'data: {"id":"gen-or-s1","object":"chat.completion.chunk","created":1734880000,"model":"openrouter/free","choices":[{"index":0,"delta":{},"finish_reason":"tool_calls"}],"usage":{"prompt_tokens":14,"completion_tokens":6,"total_tokens":20}}\n\n'
        "data: [DONE]\n\n"
    )
    route = respx.post("https://openrouter.ai/api/v1/chat/completions").mock(
        return_value=httpx.Response(
            200,
            headers={"Content-Type": "text/event-stream"},
            content=sse_body.encode(),
        )
    )

    async with httpx.AsyncClient() as client:
        adapter = OpenAIAdapter(
            http_client=client,
            api_key="sk-or-test",
            base_url="https://openrouter.ai/api/v1",
            name="openrouter",
        )
        chunks = [
            chunk
            async for chunk in adapter.chat_completion_stream(
                NormalizedChatRequest(
                    model="openrouter/free",
                    messages=[NormalizedMessage(role="user", content="Check ORD-1001")],
                    tools=[
                        {
                            "type": "function",
                            "function": {
                                "name": "get_order_details",
                                "description": "Get order info",
                                "parameters": {"type": "object", "properties": {"order_id": {"type": "string"}}},
                            },
                        }
                    ],
                    tool_choice="auto",
                    stream=True,
                )
            )
        ]

    assert route.called
    sent_payload = json.loads(route.calls[0].request.content)
    assert sent_payload["model"] == "openrouter/free"
    assert sent_payload["tools"][0]["function"]["name"] == "get_order_details"
    assert sent_payload["stream"] is True
    assert len(chunks) == 2
    assert chunks[0].choices[0].delta.tool_calls is not None
    assert chunks[1].choices[0].finish_reason == "tool_calls"
    assert chunks[1].usage is not None
    assert chunks[1].usage.total_tokens == 20


@respx.mock
async def test_openrouter_stream_suppresses_reasoning_only_and_forwards_content() -> None:
    sse_body = (
        'data: {"id":"gen-or-r1","object":"chat.completion.chunk","created":1734880000,"model":"nvidia/nemotron-3.5-lightning:free","choices":[{"index":0,"delta":{"role":"assistant","content":"","reasoning":"Let me think"},"finish_reason":null}]}\n\n'
        'data: {"id":"gen-or-r1","object":"chat.completion.chunk","created":1734880000,"model":"nvidia/nemotron-3.5-lightning:free","choices":[{"index":0,"delta":{"content":null,"reasoning_details":[{"type":"reasoning.text","text":"step two"}]},"finish_reason":null}]}\n\n'
        'data: {"id":"gen-or-r1","object":"chat.completion.chunk","created":1734880000,"model":"nvidia/nemotron-3.5-lightning:free","choices":[{"index":0,"delta":{"content":"","reasoning_content":"secret"},"finish_reason":null}]}\n\n'
        'data: {"id":"gen-or-r1","object":"chat.completion.chunk","created":1734880000,"model":"nvidia/nemotron-3.5-lightning:free","choices":[{"index":0,"delta":{"content":""},"finish_reason":null}]}\n\n'
        'data: {"id":"gen-or-r1","object":"chat.completion.chunk","created":1734880000,"model":"nvidia/nemotron-3.5-lightning:free","choices":[{"index":0,"delta":{"content":"Hello"},"finish_reason":null}]}\n\n'
        'data: {"id":"gen-or-r1","object":"chat.completion.chunk","created":1734880000,"model":"nvidia/nemotron-3.5-lightning:free","choices":[{"index":0,"delta":{"content":" "},"finish_reason":null}]}\n\n'
        'data: {"id":"gen-or-r1","object":"chat.completion.chunk","created":1734880000,"model":"nvidia/nemotron-3.5-lightning:free","choices":[{"index":0,"delta":{"content":"world","reasoning":"done thinking","reasoning_details":[{"type":"reasoning.text","text":"internal"}]},"finish_reason":null}]}\n\n'
        'data: {"id":"gen-or-r1","object":"chat.completion.chunk","created":1734880000,"model":"nvidia/nemotron-3.5-lightning:free","choices":[{"index":0,"delta":{"content":null},"finish_reason":null}]}\n\n'
        'data: {"id":"gen-or-r1","object":"chat.completion.chunk","created":1734880000,"model":"nvidia/nemotron-3.5-lightning:free","choices":[{"index":0,"delta":{"content":""},"finish_reason":"stop"}],"usage":{"prompt_tokens":12,"completion_tokens":18,"total_tokens":30}}\n\n'
        "data: [DONE]\n\n"
    )
    respx.post("https://openrouter.ai/api/v1/chat/completions").mock(
        return_value=httpx.Response(
            200,
            headers={"Content-Type": "text/event-stream"},
            content=sse_body.encode(),
        )
    )

    async with httpx.AsyncClient() as client:
        adapter = OpenAIAdapter(
            http_client=client,
            api_key="sk-or-test",
            base_url="https://openrouter.ai/api/v1",
            name="openrouter",
        )
        chunks = [
            chunk
            async for chunk in adapter.chat_completion_stream(
                NormalizedChatRequest(
                    model="openrouter/free",
                    messages=[NormalizedMessage(role="user", content="Say hello")],
                    stream=True,
                )
            )
        ]

    # Only the 3 content chunks + 1 finish_reason chunk should be emitted
    assert len(chunks) == 4
    assert chunks[0].choices[0].delta.role == "assistant"
    assert chunks[0].choices[0].delta.content == "Hello"
    assert chunks[1].choices[0].delta.role is None
    assert chunks[1].choices[0].delta.content == " "
    assert chunks[2].choices[0].delta.content == "world"
    assert chunks[3].choices[0].finish_reason == "stop"
    assert chunks[3].choices[0].delta.content is None
    assert chunks[3].usage is not None
    assert chunks[3].usage.total_tokens == 30

    serialized = json.dumps([c.to_openai_dict() for c in chunks])
    assert "Let me think" not in serialized
    assert "step two" not in serialized
    assert "secret" not in serialized
    assert "done thinking" not in serialized
    assert "internal" not in serialized
    assert "reasoning" not in serialized


@respx.mock
async def test_openrouter_stream_completion_without_assistant_content() -> None:
    # 1. Reasoning-only chunks followed by finish_reason="length" + usage + [DONE]
    sse_length = (
        'data: {"id":"gen-or-empty1","object":"chat.completion.chunk","created":1734880000,"model":"liquid/lfm-3-1.7b:free","choices":[{"index":0,"delta":{"role":"assistant","content":"","reasoning":"thinking 1"},"finish_reason":null}]}\n\n'
        'data: {"id":"gen-or-empty1","object":"chat.completion.chunk","created":1734880000,"model":"liquid/lfm-3-1.7b:free","choices":[{"index":0,"delta":{"content":null,"reasoning_details":[{"text":"thinking 2"}]},"finish_reason":null}]}\n\n'
        'data: {"id":"gen-or-empty1","object":"chat.completion.chunk","created":1734880000,"model":"liquid/lfm-3-1.7b:free","choices":[{"index":0,"delta":{"content":""},"finish_reason":"length"}],"usage":{"prompt_tokens":15,"completion_tokens":32,"total_tokens":47}}\n\n'
        "data: [DONE]\n\n"
    )
    # 2. Reasoning-only chunks ending at [DONE] without finish_reason or usage
    sse_no_finish = (
        'data: {"id":"gen-or-empty2","object":"chat.completion.chunk","created":1734880000,"model":"liquid/lfm-3-1.7b:free","choices":[{"index":0,"delta":{"role":"assistant","content":"","reasoning":"only thinking"},"finish_reason":null}]}\n\n'
        "data: [DONE]\n\n"
    )
    respx.post("https://openrouter.ai/api/v1/chat/completions").mock(
        side_effect=[
            httpx.Response(
                200,
                headers={"Content-Type": "text/event-stream"},
                content=sse_length.encode(),
            ),
            httpx.Response(
                200,
                headers={"Content-Type": "text/event-stream"},
                content=sse_no_finish.encode(),
            ),
        ]
    )

    async with httpx.AsyncClient() as client:
        adapter = OpenAIAdapter(
            http_client=client,
            api_key="sk-or-test",
            base_url="https://openrouter.ai/api/v1",
            name="openrouter",
        )
        req = NormalizedChatRequest(
            model="openrouter/free",
            messages=[NormalizedMessage(role="user", content="Hi")],
            max_tokens=32,
            stream=True,
        )
        chunks_len = [c async for c in adapter.chat_completion_stream(req)]
        chunks_abrupt = [c async for c in adapter.chat_completion_stream(req)]

    assert len(chunks_len) == 1
    assert chunks_len[0].choices[0].delta.role == "assistant"
    assert chunks_len[0].choices[0].delta.content is None
    assert chunks_len[0].choices[0].finish_reason == "length"
    assert chunks_len[0].usage is not None
    assert chunks_len[0].usage.total_tokens == 47

    assert chunks_abrupt == []


@respx.mock
async def test_openrouter_stream_tool_calls_after_reasoning() -> None:
    sse_body = (
        'data: {"id":"gen-or-rt1","object":"chat.completion.chunk","created":1734880000,"model":"openrouter/free","choices":[{"index":0,"delta":{"role":"assistant","content":"","reasoning":"Should look up ORD-1001"},"finish_reason":null}]}\n\n'
        'data: {"id":"gen-or-rt1","object":"chat.completion.chunk","created":1734880000,"model":"openrouter/free","choices":[{"index":0,"delta":{"content":null,"reasoning":"calling tool","tool_calls":[{"index":0,"id":"call_or_r1","type":"function","function":{"name":"get_order_details","arguments":"{\\"order_id\\": \\"ORD-1001\\"}"}}]},"finish_reason":null}]}\n\n'
        'data: {"id":"gen-or-rt1","object":"chat.completion.chunk","created":1734880000,"model":"openrouter/free","choices":[{"index":0,"delta":{},"finish_reason":"tool_calls"}],"usage":{"prompt_tokens":18,"completion_tokens":11,"total_tokens":29}}\n\n'
        "data: [DONE]\n\n"
    )
    respx.post("https://openrouter.ai/api/v1/chat/completions").mock(
        return_value=httpx.Response(
            200,
            headers={"Content-Type": "text/event-stream"},
            content=sse_body.encode(),
        )
    )

    async with httpx.AsyncClient() as client:
        adapter = OpenAIAdapter(
            http_client=client,
            api_key="sk-or-test",
            base_url="https://openrouter.ai/api/v1",
            name="openrouter",
        )
        chunks = [
            chunk
            async for chunk in adapter.chat_completion_stream(
                NormalizedChatRequest(
                    model="openrouter/free",
                    messages=[NormalizedMessage(role="user", content="Check ORD-1001")],
                    stream=True,
                )
            )
        ]

    assert len(chunks) == 2
    assert chunks[0].choices[0].delta.role == "assistant"
    assert chunks[0].choices[0].delta.content is None
    assert chunks[0].choices[0].delta.tool_calls is not None
    assert chunks[0].choices[0].delta.tool_calls[0]["function"]["name"] == "get_order_details"
    assert chunks[1].choices[0].finish_reason == "tool_calls"
    assert chunks[1].usage is not None
    assert chunks[1].usage.total_tokens == 29
    serialized = json.dumps([c.to_openai_dict() for c in chunks])
    assert "Should look up" not in serialized
    assert "calling tool" not in serialized
