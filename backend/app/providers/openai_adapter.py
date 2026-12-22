"""OpenAI chat completions provider adapter using httpx.AsyncClient."""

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
    NormalizedUsage,
    ProviderCallError,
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
    """Async adapter for OpenAI /v1/chat/completions."""

    name = "openai"

    def __init__(
        self,
        http_client: httpx.AsyncClient,
        api_key: str | None,
        base_url: str = "https://api.openai.com/v1",
    ) -> None:
        self._http_client = http_client
        self._api_key = (api_key or "").strip()
        self._base_url = base_url.rstrip("/")

    def build_payload(self, request: NormalizedChatRequest) -> dict[str, Any]:
        """Build an OpenAI /chat/completions request payload."""
        messages: list[dict[str, Any]] = []
        for msg in request.messages:
            item: dict[str, Any] = {
                "role": msg.role,
                "content": "" if msg.content is None else msg.content,
            }
            if msg.name is not None:
                item["name"] = msg.name
            messages.append(item)

        payload: dict[str, Any] = {
            "model": request.model,
            "messages": messages,
            "stream": False,
        }
        if request.temperature is not None:
            payload["temperature"] = request.temperature
        if request.max_tokens is not None:
            payload["max_tokens"] = request.max_tokens
        if request.top_p is not None:
            payload["top_p"] = request.top_p
        if request.stop is not None:
            payload["stop"] = request.stop
        if request.user is not None:
            payload["user"] = request.user
        return payload

    async def chat_completion(
        self,
        request: NormalizedChatRequest,
        timeout_sec: float = 15.0,
    ) -> NormalizedChatResponse:
        """Call OpenAI /v1/chat/completions and normalize into NormalizedChatResponse."""
        if not self._api_key:
            raise ProviderCallError(
                status_code=503,
                detail="OPENAI_API_KEY is not configured",
                provider=self.name,
                retryable=False,
            )

        url = f"{self._base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        payload = self.build_payload(request)

        try:
            response = await self._http_client.post(
                url,
                headers=headers,
                json=payload,
                timeout=timeout_sec,
            )
        except httpx.TimeoutException as exc:
            raise ProviderCallError(
                status_code=504,
                detail=f"OpenAI request timed out: {exc}",
                provider=self.name,
                retryable=True,
            ) from exc
        except httpx.RequestError as exc:
            raise ProviderCallError(
                status_code=502,
                detail=f"OpenAI network error: {exc}",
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
                detail="OpenAI returned invalid JSON",
                provider=self.name,
                retryable=True,
            ) from exc

        return self.parse_response(data, fallback_model=request.model)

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
            choices.append(
                NormalizedChoice(
                    index=int(item.get("index", idx)),
                    message=NormalizedChoiceMessage(
                        role=str(msg.get("role", "assistant")),
                        content=msg.get("content"),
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
