"""OpenAI chat completions provider adapter using httpx.AsyncClient."""

from collections.abc import AsyncIterator
import json
import time
from typing import Any
from uuid import uuid4

import httpx

from app.providers.base import (
    BaseLLMProvider,
    NormalizedChatRequest,
    NormalizedChatResponse,
    NormalizedChoice,
    NormalizedChoiceMessage,
    NormalizedStreamChoice,
    NormalizedStreamChunk,
    NormalizedStreamDelta,
    NormalizedUsage,
    ProviderCallError,
    filter_normalized_stream_chunk,
)


def _extract_error_detail(response: httpx.Response) -> str:
    """Extract a concise upstream error message from an OpenAI error response."""
    try:
        payload = response.json()
        err = payload.get("error")
        if isinstance(err, dict) and err.get("message"):
            return str(err["message"])
        return str(payload)
    except Exception:
        return response.text or f"HTTP {response.status_code}"


class OpenAIAdapter(BaseLLMProvider):
    """Async adapter for OpenAI /v1/chat/completions (non-streaming and SSE streaming)."""

    name = "openai"

    def __init__(
        self,
        http_client: httpx.AsyncClient,
        api_key: str | None,
        base_url: str = "https://api.openai.com/v1",
        connect_timeout_sec: float = 3.0,
        name: str = "openai",
    ) -> None:
        self.name = name
        self._http_client = http_client
        self._api_key = (api_key or "").strip()
        self._base_url = base_url.rstrip("/")
        self._connect_timeout_sec = connect_timeout_sec

    @property
    def is_configured(self) -> bool:
        """Return True when a non-empty API key is configured for this adapter."""
        return bool(self._api_key)

    def _display_label(self) -> str:
        if self.name == "openrouter":
            return "OpenRouter"
        if self.name == "openai":
            return "OpenAI"
        return self.name

    def _missing_key_detail(self) -> str:
        if self.name == "openrouter":
            return "OPENROUTER_API_KEY is not configured"
        if self.name == "openai":
            return "OPENAI_API_KEY is not configured"
        return f"{self.name.upper()}_API_KEY is not configured"

    def build_payload(
        self,
        request: NormalizedChatRequest,
        *,
        stream: bool = False,
    ) -> dict[str, Any]:
        """Build an OpenAI /chat/completions request payload."""
        messages: list[dict[str, Any]] = []
        for msg in request.messages:
            item: dict[str, Any] = {
                "role": msg.role,
                "content": "" if (msg.content is None and msg.tool_calls is None) else msg.content,
            }
            if msg.name is not None:
                item["name"] = msg.name
            if msg.tool_calls is not None:
                item["tool_calls"] = msg.tool_calls
            if msg.tool_call_id is not None:
                item["tool_call_id"] = msg.tool_call_id
            messages.append(item)

        payload: dict[str, Any] = {
            "model": request.model,
            "messages": messages,
            "stream": stream,
        }
        if stream:
            opts = dict(request.stream_options or {})
            opts["include_usage"] = True
            payload["stream_options"] = opts
        if request.temperature is not None:
            payload["temperature"] = request.temperature
        if request.max_tokens is not None:
            payload["max_tokens"] = request.max_tokens
        if request.top_p is not None:
            payload["top_p"] = request.top_p
        if request.stop is not None:
            payload["stop"] = request.stop
        if request.tools is not None:
            payload["tools"] = request.tools
        if request.tool_choice is not None:
            payload["tool_choice"] = request.tool_choice
        if request.response_format is not None:
            payload["response_format"] = request.response_format
        if request.user is not None:
            payload["user"] = request.user
        return payload

    def _build_timeout(self, read_timeout_sec: float) -> httpx.Timeout:
        return httpx.Timeout(read_timeout_sec, connect=self._connect_timeout_sec)

    async def chat_completion(
        self,
        request: NormalizedChatRequest,
        timeout_sec: float = 20.0,
    ) -> NormalizedChatResponse:
        """Call OpenAI /v1/chat/completions and normalize into NormalizedChatResponse."""
        if not self._api_key:
            raise ProviderCallError(
                status_code=503,
                detail=self._missing_key_detail(),
                provider=self.name,
                retryable=False,
            )

        url = f"{self._base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        payload = self.build_payload(request, stream=False)

        try:
            response = await self._http_client.post(
                url,
                headers=headers,
                json=payload,
                timeout=self._build_timeout(timeout_sec),
            )
        except httpx.TimeoutException as exc:
            raise ProviderCallError(
                status_code=504,
                detail=f"{self._display_label()} request timed out: {exc}",
                provider=self.name,
                retryable=True,
            ) from exc
        except httpx.RequestError as exc:
            raise ProviderCallError(
                status_code=502,
                detail=f"{self._display_label()} network error: {exc}",
                provider=self.name,
                retryable=True,
            ) from exc

        if response.status_code >= 400:
            retryable = response.status_code == 429 or response.status_code >= 500
            raise ProviderCallError(
                status_code=response.status_code,
                detail=_extract_error_detail(response),
                provider=self.name,
                retryable=retryable,
            )

        try:
            data = response.json()
        except ValueError as exc:
            raise ProviderCallError(
                status_code=502,
                detail=f"{self._display_label()} returned invalid JSON",
                provider=self.name,
                retryable=True,
            ) from exc

        return self.parse_response(data, fallback_model=request.model)

    async def chat_completion_stream(
        self,
        request: NormalizedChatRequest,
        timeout_sec: float = 30.0,
    ) -> AsyncIterator[NormalizedStreamChunk]:
        """Stream OpenAI /v1/chat/completions SSE frames as NormalizedStreamChunks."""
        if not self._api_key:
            raise ProviderCallError(
                status_code=503,
                detail=self._missing_key_detail(),
                provider=self.name,
                retryable=False,
            )

        url = f"{self._base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        payload = self.build_payload(request, stream=True)

        try:
            async with self._http_client.stream(
                "POST",
                url,
                headers=headers,
                json=payload,
                timeout=self._build_timeout(timeout_sec),
            ) as response:
                if response.status_code >= 400:
                    await response.aread()
                    retryable = response.status_code == 429 or response.status_code >= 500
                    raise ProviderCallError(
                        status_code=response.status_code,
                        detail=_extract_error_detail(response),
                        provider=self.name,
                        retryable=retryable,
                    )

                pending_roles: dict[int, str] = {}
                sent_roles: set[int] = set()
                async for line in response.aiter_lines():
                    stripped = line.strip()
                    if not stripped or not stripped.startswith("data:"):
                        continue
                    data_str = stripped[5:].strip()
                    if not data_str:
                        continue
                    if data_str == "[DONE]":
                        break

                    try:
                        chunk_data = json.loads(data_str)
                    except ValueError:
                        continue

                    parsed = self.parse_stream_chunk(
                        chunk_data,
                        fallback_model=request.model,
                        pending_roles=pending_roles,
                        sent_roles=sent_roles,
                    )
                    if parsed is not None:
                        yield parsed
        except ProviderCallError:
            raise
        except httpx.TimeoutException as exc:
            raise ProviderCallError(
                status_code=504,
                detail=f"{self._display_label()} stream timed out: {exc}",
                provider=self.name,
                retryable=True,
            ) from exc
        except httpx.RequestError as exc:
            raise ProviderCallError(
                status_code=502,
                detail=f"{self._display_label()} stream network error: {exc}",
                provider=self.name,
                retryable=True,
            ) from exc

    def parse_response(
        self,
        data: dict[str, Any],
        fallback_model: str,
    ) -> NormalizedChatResponse:
        """Normalize raw OpenAI JSON into NormalizedChatResponse."""
        raw_choices = data.get("choices") or []
        choices: list[NormalizedChoice] = []
        for idx, item in enumerate(raw_choices):
            msg = item.get("message") or {}
            tool_calls = msg.get("tool_calls")
            choices.append(
                NormalizedChoice(
                    index=int(item.get("index", idx)),
                    message=NormalizedChoiceMessage(
                        role=str(msg.get("role", "assistant")),
                        content=msg.get("content"),
                        tool_calls=tool_calls if isinstance(tool_calls, list) else None,
                    ),
                    finish_reason=item.get("finish_reason", "stop"),
                )
            )

        raw_usage = data.get("usage") or {}
        prompt_tokens = int(raw_usage.get("prompt_tokens", 0))
        completion_tokens = int(raw_usage.get("completion_tokens", 0))
        total_tokens = int(raw_usage.get("total_tokens", prompt_tokens + completion_tokens))

        return NormalizedChatResponse(
            id=str(data.get("id") or f"chatcmpl_{uuid4().hex[:24]}"),
            object="chat.completion",
            created=int(data.get("created") or time.time()),
            model=str(data.get("model") or fallback_model),
            choices=choices,
            usage=NormalizedUsage(
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                total_tokens=total_tokens,
            ),
        )

    def parse_stream_chunk(
        self,
        data: dict[str, Any],
        fallback_model: str,
        *,
        pending_roles: dict[int, str] | None = None,
        sent_roles: set[int] | None = None,
    ) -> NormalizedStreamChunk | None:
        """Normalize a single OpenAI SSE JSON chunk, suppressing reasoning-only deltas."""
        raw_choices = data.get("choices") or []
        choices: list[NormalizedStreamChoice] = []
        for idx, item in enumerate(raw_choices):
            if not isinstance(item, dict):
                continue
            delta = item.get("delta") or {}
            if not isinstance(delta, dict):
                delta = {}
            raw_role = delta.get("role")
            raw_content = delta.get("content")
            raw_tool_calls = delta.get("tool_calls")
            choices.append(
                NormalizedStreamChoice(
                    index=int(item.get("index", idx)),
                    delta=NormalizedStreamDelta(
                        role=str(raw_role) if raw_role is not None else None,
                        content=raw_content if isinstance(raw_content, str) else None,
                        tool_calls=raw_tool_calls if isinstance(raw_tool_calls, list) else None,
                    ),
                    finish_reason=item.get("finish_reason"),
                )
            )

        usage_obj: NormalizedUsage | None = None
        raw_usage = data.get("usage")
        if isinstance(raw_usage, dict):
            p_tok = int(raw_usage.get("prompt_tokens", 0))
            c_tok = int(raw_usage.get("completion_tokens", 0))
            t_tok = int(raw_usage.get("total_tokens", p_tok + c_tok))
            usage_obj = NormalizedUsage(
                prompt_tokens=p_tok,
                completion_tokens=c_tok,
                total_tokens=t_tok,
            )

        chunk = NormalizedStreamChunk(
            id=str(data.get("id") or f"chatcmpl_{uuid4().hex[:24]}"),
            object="chat.completion.chunk",
            created=int(data.get("created") or time.time()),
            model=str(data.get("model") or fallback_model),
            choices=choices,
            usage=usage_obj,
        )
        return filter_normalized_stream_chunk(
            chunk,
            pending_roles=pending_roles,
            sent_roles=sent_roles,
        )
