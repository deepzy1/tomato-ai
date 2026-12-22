"""Google Gemini REST provider adapter using httpx.AsyncClient."""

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

_FINISH_REASON_MAP = {
    "STOP": "stop",
    "MAX_TOKENS": "length",
    "SAFETY": "content_filter",
    "RECITATION": "content_filter",
    "BLOCKLIST": "content_filter",
    "PROHIBITED_CONTENT": "content_filter",
    "SPII": "content_filter",
}


def _extract_text(content: str | list[dict[str, Any]] | None) -> str:
    """Convert string or OpenAI multi-part content blocks into plain text."""
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    parts: list[str] = []
    for block in content:
        if isinstance(block, dict) and block.get("type") == "text" and "text" in block:
            parts.append(str(block["text"]))
    return "\n".join(parts)


def _extract_gemini_error(response: httpx.Response) -> str:
    """Extract a concise upstream error message from a Gemini error response."""
    try:
        payload = response.json()
        err = payload.get("error")
        if isinstance(err, dict) and err.get("message"):
            return str(err["message"])
        return str(payload)
    except Exception:
        return response.text or f"HTTP {response.status_code}"


class GeminiAdapter(BaseLLMProvider):
    """Async adapter for Google Gemini generateContent REST API."""

    name = "gemini"

    def __init__(
        self,
        http_client: httpx.AsyncClient,
        api_key: str | None,
        base_url: str = "https://generativelanguage.googleapis.com/v1beta",
    ) -> None:
        self._http_client = http_client
        self._api_key = (api_key or "").strip()
        self._base_url = base_url.rstrip("/")

    def build_payload(self, request: NormalizedChatRequest) -> dict[str, Any]:
        """Translate OpenAI chat messages and sampling params into Gemini generateContent JSON."""
        system_texts: list[str] = []
        contents: list[dict[str, Any]] = []

        for msg in request.messages:
            text = _extract_text(msg.content)
            role = msg.role.lower()
            if role in ("system", "developer"):
                if text:
                    system_texts.append(text)
            elif role == "assistant":
                contents.append({"role": "model", "parts": [{"text": text}]})
            else:
                contents.append({"role": "user", "parts": [{"text": text}]})

        if not contents:
            contents.append({"role": "user", "parts": [{"text": ""}]})

        payload: dict[str, Any] = {"contents": contents}
        if system_texts:
            payload["systemInstruction"] = {
                "parts": [{"text": "\n\n".join(system_texts)}]
            }

        gen_config: dict[str, Any] = {}
        if request.temperature is not None:
            gen_config["temperature"] = request.temperature
        if request.max_tokens is not None:
            gen_config["maxOutputTokens"] = request.max_tokens
        if request.top_p is not None:
            gen_config["topP"] = request.top_p
        if request.stop is not None:
            gen_config["stopSequences"] = (
                [request.stop] if isinstance(request.stop, str) else list(request.stop)
            )
        if gen_config:
            payload["generationConfig"] = gen_config

        return payload

    async def chat_completion(
        self,
        request: NormalizedChatRequest,
        timeout_sec: float = 15.0,
    ) -> NormalizedChatResponse:
        """Call Gemini generateContent and normalize into OpenAI chat.completion shape."""
        if not self._api_key:
            raise ProviderCallError(
                status_code=503,
                detail="GEMINI_API_KEY is not configured",
                provider=self.name,
                retryable=False,
            )

        url = f"{self._base_url}/models/{request.model}:generateContent"
        headers = {
            "x-goog-api-key": self._api_key,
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
                detail=f"Gemini request timed out: {exc}",
                provider=self.name,
                retryable=True,
            ) from exc
        except httpx.RequestError as exc:
            raise ProviderCallError(
                status_code=502,
                detail=f"Gemini network error: {exc}",
                provider=self.name,
                retryable=True,
            ) from exc

        if response.status_code >= 400:
            retryable = response.status_code == 429 or response.status_code >= 500
            raise ProviderCallError(
                status_code=response.status_code,
                detail=_extract_gemini_error(response),
                provider=self.name,
                retryable=retryable,
            )

        try:
            data = response.json()
        except ValueError as exc:
            raise ProviderCallError(
                status_code=502,
                detail="Gemini returned invalid JSON",
                provider=self.name,
                retryable=True,
            ) from exc

        return self.parse_response(data, requested_model=request.model)

    def parse_response(
        self,
        data: dict[str, Any],
        requested_model: str,
    ) -> NormalizedChatResponse:
        """Normalize raw Gemini generateContent JSON into NormalizedChatResponse."""
        raw_candidates = data.get("candidates") or []
        choices: list[NormalizedChoice] = []

        for idx, candidate in enumerate(raw_candidates):
            content_obj = candidate.get("content") or {}
            parts = content_obj.get("parts") or []
            text_chunks = [str(part["text"]) for part in parts if "text" in part]
            finish_raw = str(candidate.get("finishReason") or "STOP").upper()
            choices.append(
                NormalizedChoice(
                    index=int(candidate.get("index", idx)),
                    message=NormalizedChoiceMessage(
                        role="assistant",
                        content="".join(text_chunks),
                    ),
                    finish_reason=_FINISH_REASON_MAP.get(finish_raw, "stop"),
                )
            )

        if not choices:
            choices.append(
                NormalizedChoice(
                    index=0,
                    message=NormalizedChoiceMessage(role="assistant", content=""),
                    finish_reason="stop",
                )
            )

        usage_meta = data.get("usageMetadata") or {}
        prompt_tokens = int(usage_meta.get("promptTokenCount", 0))
        completion_tokens = int(usage_meta.get("candidatesTokenCount", 0))
        total_tokens = int(
            usage_meta.get("totalTokenCount", prompt_tokens + completion_tokens)
        )

        return NormalizedChatResponse(
            id=f"chatcmpl_{uuid4().hex[:24]}",
            object="chat.completion",
            created=int(time.time()),
            model=str(data.get("modelVersion") or requested_model),
            choices=choices,
            usage=NormalizedUsage(
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                total_tokens=total_tokens,
            ),
        )
