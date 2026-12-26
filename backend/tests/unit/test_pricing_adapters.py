"""Unit tests for INR pricing, provider adapters, and model registry."""

from decimal import Decimal

import httpx
import pytest
import respx

from app.core.pricing import calculate_cost_inr, get_model_pricing
from app.providers.base import (
    NormalizedChatRequest,
    NormalizedMessage,
    ProviderCallError,
)
from app.providers.gemini_adapter import GeminiAdapter
from app.providers.openai_adapter import OpenAIAdapter
from app.providers.registry import ProviderRegistry


def test_pricing_calculation_exact_catalog_rates() -> None:
    # gemini-2.0-flash: 0.0085 input, 0.0340 output per 1K
    cost = calculate_cost_inr("gemini-2.0-flash", prompt_tokens=1000, completion_tokens=500)
    assert cost == Decimal("0.025500")

    # gpt-4o-mini: 0.0128 input, 0.0510 output per 1K
    cost_mini = calculate_cost_inr("gpt-4o-mini", prompt_tokens=1000, completion_tokens=1000)
    assert cost_mini == Decimal("0.063800")

    # gpt-4o: 0.2125 input, 0.8500 output per 1K
    cost_4o = calculate_cost_inr("gpt-4o", prompt_tokens=2000, completion_tokens=1000)
    assert cost_4o == Decimal("1.275000")

    # gemini-1.5-pro: 0.1060 input, 0.4250 output per 1K
    cost_pro = calculate_cost_inr("gemini-1.5-pro", prompt_tokens=1000, completion_tokens=0)
    assert cost_pro == Decimal("0.106000")


def test_pricing_custom_exchange_rate_and_unknown_model() -> None:
    cost = calculate_cost_inr(
        "gemini-2.0-flash",
        prompt_tokens=1000,
        completion_tokens=0,
        usd_to_inr_rate=170.0,
    )
    assert cost == Decimal("0.017000")
    assert get_model_pricing("unknown-model-xyz") is None
    assert calculate_cost_inr("unknown-model-xyz", 100, 100) == Decimal("0.000000")


@respx.mock
async def test_openai_adapter_normalizes_request_and_response() -> None:
    route = respx.post("https://api.openai.com/v1/chat/completions").mock(
        return_value=httpx.Response(
            200,
            json={
                "id": "chatcmpl_test_123",
                "object": "chat.completion",
                "created": 1734880000,
                "model": "gpt-4o-mini",
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": "Hello from OpenAI!"},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {
                    "prompt_tokens": 12,
                    "completion_tokens": 5,
                    "total_tokens": 17,
                },
            },
        )
    )

    async with httpx.AsyncClient() as client:
        adapter = OpenAIAdapter(http_client=client, api_key="sk-test-openai")
        resp = await adapter.chat_completion(
            NormalizedChatRequest(
                model="gpt-4o-mini",
                messages=[NormalizedMessage(role="user", content="Hi")],
                temperature=0.2,
                max_tokens=64,
            )
        )

    assert route.called
    sent_headers = route.calls[0].request.headers
    assert sent_headers["authorization"] == "Bearer sk-test-openai"
    assert resp.id == "chatcmpl_test_123"
    assert resp.model == "gpt-4o-mini"
    assert resp.choices[0].message.content == "Hello from OpenAI!"
    assert resp.usage.prompt_tokens == 12
    assert resp.usage.completion_tokens == 5
    assert resp.usage.total_tokens == 17


@respx.mock
async def test_openai_adapter_error_mapping_and_missing_key() -> None:
    respx.post("https://api.openai.com/v1/chat/completions").mock(
        return_value=httpx.Response(
            429,
            json={"error": {"message": "Rate limit reached"}},
        )
    )

    async with httpx.AsyncClient() as client:
        adapter = OpenAIAdapter(http_client=client, api_key="sk-test-openai")
        with pytest.raises(ProviderCallError) as exc_info:
            await adapter.chat_completion(
                NormalizedChatRequest(
                    model="gpt-4o-mini",
                    messages=[NormalizedMessage(role="user", content="Hi")],
                )
            )
        assert exc_info.value.status_code == 429
        assert exc_info.value.retryable is True
        assert exc_info.value.provider == "openai"

        no_key_adapter = OpenAIAdapter(http_client=client, api_key=None)
        with pytest.raises(ProviderCallError) as missing_exc:
            await no_key_adapter.chat_completion(
                NormalizedChatRequest(
                    model="gpt-4o-mini",
                    messages=[NormalizedMessage(role="user", content="Hi")],
                )
            )
        assert missing_exc.value.status_code == 503
        assert missing_exc.value.retryable is False


@respx.mock
async def test_gemini_adapter_normalizes_payload_and_usage_metadata() -> None:
    route = respx.post(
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
                            "parts": [{"text": "Hello from Gemini!"}],
                        },
                        "finishReason": "MAX_TOKENS",
                    }
                ],
                "usageMetadata": {
                    "promptTokenCount": 20,
                    "candidatesTokenCount": 8,
                    "totalTokenCount": 28,
                },
                "modelVersion": "gemini-2.0-flash",
            },
        )
    )

    async with httpx.AsyncClient() as client:
        adapter = GeminiAdapter(http_client=client, api_key="AIza-test-gemini")
        resp = await adapter.chat_completion(
            NormalizedChatRequest(
                model="gemini-2.0-flash",
                messages=[
                    NormalizedMessage(role="system", content="Be concise."),
                    NormalizedMessage(role="user", content="Hello"),
                    NormalizedMessage(role="assistant", content="Hi there"),
                    NormalizedMessage(role="user", content="Say hi"),
                ],
                temperature=0.3,
                max_tokens=100,
            )
        )

    assert route.called
    req = route.calls[0].request
    assert req.headers["x-goog-api-key"] == "AIza-test-gemini"
    import json

    sent_body = json.loads(req.content)
    assert sent_body["systemInstruction"] == {"parts": [{"text": "Be concise."}]}
    assert [c["role"] for c in sent_body["contents"]] == ["user", "model", "user"]
    assert sent_body["generationConfig"]["temperature"] == 0.3
    assert sent_body["generationConfig"]["maxOutputTokens"] == 100

    assert resp.id.startswith("chatcmpl_")
    assert resp.object == "chat.completion"
    assert resp.model == "gemini-2.0-flash"
    assert resp.choices[0].message.content == "Hello from Gemini!"
    assert resp.choices[0].finish_reason == "length"
    assert resp.usage.prompt_tokens == 20
    assert resp.usage.completion_tokens == 8
    assert resp.usage.total_tokens == 28


@respx.mock
async def test_gemini_adapter_error_mapping() -> None:
    respx.post(
        "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent"
    ).mock(
        return_value=httpx.Response(
            503,
            json={"error": {"message": "Service temporarily unavailable"}},
        )
    )

    async with httpx.AsyncClient() as client:
        adapter = GeminiAdapter(http_client=client, api_key="AIza-test-gemini")
        with pytest.raises(ProviderCallError) as exc_info:
            await adapter.chat_completion(
                NormalizedChatRequest(
                    model="gemini-2.0-flash",
                    messages=[NormalizedMessage(role="user", content="Hi")],
                )
            )
        assert exc_info.value.status_code == 503
        assert exc_info.value.retryable is True
        assert exc_info.value.provider == "gemini"


async def test_provider_registry_resolution() -> None:
    async with httpx.AsyncClient() as client:
        registry = ProviderRegistry(
            {
                "openai": OpenAIAdapter(http_client=client, api_key="k1"),
                "gemini": GeminiAdapter(http_client=client, api_key="k2"),
            }
        )
        assert registry.provider_names == ["openai", "gemini"]

        t1 = registry.resolve("gpt-4o-mini", "CHEAPEST")
        assert (t1.provider_name, t1.model_name) == ("openai", "gpt-4o-mini")

        t2 = registry.resolve("gemini-1.5-pro", "BEST_QUALITY")
        assert (t2.provider_name, t2.model_name) == ("gemini", "gemini-1.5-pro")

        t3 = registry.resolve("auto", "CHEAPEST")
        assert (t3.provider_name, t3.model_name) == ("gemini", "gemini-2.0-flash")

        t4 = registry.resolve("auto", "BEST_QUALITY")
        assert (t4.provider_name, t4.model_name) == ("openai", "gpt-4o")

        three_provider_registry = ProviderRegistry(
            {
                "openai": OpenAIAdapter(http_client=client, api_key="k1"),
                "gemini": GeminiAdapter(http_client=client, api_key="k2"),
                "openrouter": OpenAIAdapter(
                    http_client=client,
                    api_key="k3",
                    base_url="https://openrouter.ai/api/v1",
                    name="openrouter",
                ),
            }
        )
        assert three_provider_registry.provider_names == ["openai", "gemini", "openrouter"]
        t5 = three_provider_registry.resolve("openrouter/free", "CHEAPEST")
        assert (t5.provider_name, t5.model_name) == ("openrouter", "openrouter/free")
        assert t5.adapter.name == "openrouter"


@respx.mock
async def test_openrouter_adapter_endpoint_auth_and_error_mapping() -> None:
    route = respx.post("https://openrouter.ai/api/v1/chat/completions").mock(
        side_effect=[
            httpx.Response(
                200,
                json={
                    "id": "gen-or-123",
                    "object": "chat.completion",
                    "created": 1734880000,
                    "model": "openrouter/free",
                    "choices": [
                        {
                            "index": 0,
                            "message": {"role": "assistant", "content": "Hello from OpenRouter!"},
                            "finish_reason": "stop",
                        }
                    ],
                    "usage": {"prompt_tokens": 9, "completion_tokens": 4, "total_tokens": 13},
                },
            ),
            httpx.Response(429, json={"error": {"message": "Free tier rate limit"}}),
        ]
    )

    async with httpx.AsyncClient() as client:
        adapter = OpenAIAdapter(
            http_client=client,
            api_key="sk-or-test-key",
            base_url="https://openrouter.ai/api/v1",
            name="openrouter",
        )
        assert adapter.name == "openrouter"

        resp = await adapter.chat_completion(
            NormalizedChatRequest(
                model="openrouter/free",
                messages=[NormalizedMessage(role="user", content="Hi")],
            )
        )
        assert route.call_count == 1
        assert route.calls[0].request.headers["authorization"] == "Bearer sk-or-test-key"
        assert resp.model == "openrouter/free"
        assert resp.choices[0].message.content == "Hello from OpenRouter!"
        assert calculate_cost_inr("openrouter/free", 1000, 500) == Decimal("0.000000")
        assert get_model_pricing("openrouter/free") is not None
        assert get_model_pricing("openrouter/free").provider == "openrouter"

        with pytest.raises(ProviderCallError) as exc_info:
            await adapter.chat_completion(
                NormalizedChatRequest(
                    model="openrouter/free",
                    messages=[NormalizedMessage(role="user", content="Hi")],
                )
            )
        assert exc_info.value.status_code == 429
        assert exc_info.value.retryable is True
        assert exc_info.value.provider == "openrouter"

        missing_adapter = OpenAIAdapter(
            http_client=client,
            api_key=None,
            base_url="https://openrouter.ai/api/v1",
            name="openrouter",
        )
        with pytest.raises(ProviderCallError) as missing_exc:
            await missing_adapter.chat_completion(
                NormalizedChatRequest(
                    model="openrouter/free",
                    messages=[NormalizedMessage(role="user", content="Hi")],
                )
            )
        assert missing_exc.value.status_code == 503
        assert missing_exc.value.provider == "openrouter"
        assert "OPENROUTER_API_KEY" in missing_exc.value.detail
