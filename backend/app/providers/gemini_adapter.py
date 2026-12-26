"""Google Gemini REST provider adapter using httpx.AsyncClient."""

from collections import OrderedDict
from collections.abc import AsyncIterator
import json
import logging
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
)

logger = logging.getLogger(__name__)

_FINISH_REASON_MAP = {
    "STOP": "stop",
    "MAX_TOKENS": "length",
    "SAFETY": "content_filter",
    "RECITATION": "content_filter",
    "BLOCKLIST": "content_filter",
    "PROHIBITED_CONTENT": "content_filter",
    "SPII": "content_filter",
}

_RETIRED_MODEL_FALLBACKS: dict[str, str] = {
    "gemini-2.0-flash": "gemini-3.5-flash-lite",
    "gemini-2.5-flash": "gemini-3.5-flash-lite",
    "gemini-1.5-pro": "gemini-3-flash-preview",
    "gemini-2.5-pro": "gemini-3-flash-preview",
}

_UNSUPPORTED_SCHEMA_KEYS = {
    "$schema",
    "additionalProperties",
    "title",
    "default",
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


def _is_retired_model_404(status_code: int, detail: str, model: str) -> str | None:
    """Return replacement model if Google API returned a retired-model 404."""
    if status_code != 404:
        return None
    lowered = detail.lower()
    if "no longer available" in lowered or "is not found" in lowered:
        return _RETIRED_MODEL_FALLBACKS.get(model.lower())
    return None


def _sanitize_schema(schema: Any) -> Any:
    """Strip JSON Schema keys unsupported by Gemini functionDeclarations."""
    if isinstance(schema, list):
        return [_sanitize_schema(item) for item in schema]
    if not isinstance(schema, dict):
        return schema
    cleaned: dict[str, Any] = {}
    for k, v in schema.items():
        if k in _UNSUPPORTED_SCHEMA_KEYS:
            continue
        if k == "properties" and isinstance(v, dict):
            cleaned[k] = {prop_name: _sanitize_schema(prop_val) for prop_name, prop_val in v.items()}
        elif k == "items":
            cleaned[k] = _sanitize_schema(v)
        else:
            cleaned[k] = v
    return cleaned


def _parse_json_args(raw_args: Any) -> dict[str, Any]:
    """Parse tool call arguments into a dictionary for Gemini functionCall."""
    if isinstance(raw_args, dict):
        return raw_args
    if isinstance(raw_args, str) and raw_args.strip():
        try:
            parsed = json.loads(raw_args)
            if isinstance(parsed, dict):
                return parsed
            return {"value": parsed}
        except ValueError:
            return {"raw": raw_args}
    return {}


class GeminiAdapter(BaseLLMProvider):
    """Async adapter for Google Gemini generateContent & streamGenerateContent REST APIs."""

    name = "gemini"

    def __init__(
        self,
        http_client: httpx.AsyncClient,
        api_key: str | None,
        base_url: str = "https://generativelanguage.googleapis.com/v1beta",
        connect_timeout_sec: float = 3.0,
    ) -> None:
        self._http_client = http_client
        self._api_key = (api_key or "").strip()
        self._base_url = base_url.rstrip("/")
        self._connect_timeout_sec = connect_timeout_sec
        self._thought_signatures: OrderedDict[str, str] = OrderedDict()

    @property
    def is_configured(self) -> bool:
        """Return True when GEMINI_API_KEY is configured for this adapter."""
        return bool(self._api_key)

    def _remember_thought_signature(self, call_id: str, sig: str | None) -> None:
        if not sig:
            return
        self._thought_signatures[call_id] = sig
        if len(self._thought_signatures) > 512:
            self._thought_signatures.popitem(last=False)

    def _build_timeout(self, read_timeout_sec: float) -> httpx.Timeout:
        return httpx.Timeout(read_timeout_sec, connect=self._connect_timeout_sec)

    def build_payload(self, request: NormalizedChatRequest) -> dict[str, Any]:
        """Translate OpenAI chat messages, tools, and sampling params into Gemini JSON."""
        system_texts: list[str] = []
        contents: list[dict[str, Any]] = []
        call_id_to_name: dict[str, str] = {}

        for msg in request.messages:
            text = _extract_text(msg.content)
            role = msg.role.lower()
            if role in ("system", "developer"):
                if text:
                    system_texts.append(text)
            elif role == "assistant":
                parts: list[dict[str, Any]] = []
                if text:
                    parts.append({"text": text})
                if msg.tool_calls:
                    for tc in msg.tool_calls:
                        fn = tc.get("function") or {}
                        fn_name = str(fn.get("name", ""))
                        call_id = str(tc.get("id") or "")
                        if call_id and fn_name:
                            call_id_to_name[call_id] = fn_name
                        part: dict[str, Any] = {
                            "functionCall": {
                                "name": fn_name,
                                "args": _parse_json_args(fn.get("arguments")),
                            }
                        }
                        if call_id and call_id in self._thought_signatures:
                            part["thoughtSignature"] = self._thought_signatures[call_id]
                        parts.append(part)
                if not parts:
                    parts.append({"text": ""})
                contents.append({"role": "model", "parts": parts})
            elif role == "tool":
                fn_name = msg.name or call_id_to_name.get(msg.tool_call_id or "", "tool_result")
                try:
                    parsed_resp = json.loads(text) if text else {}
                    if not isinstance(parsed_resp, dict):
                        parsed_resp = {"result": parsed_resp}
                except ValueError:
                    parsed_resp = {"result": text}
                contents.append(
                    {
                        "role": "user",
                        "parts": [
                            {
                                "functionResponse": {
                                    "name": fn_name,
                                    "response": parsed_resp,
                                }
                            }
                        ],
                    }
                )
            else:
                contents.append({"role": "user", "parts": [{"text": text}]})

        if not contents:
            contents.append({"role": "user", "parts": [{"text": ""}]})

        payload: dict[str, Any] = {"contents": contents}
        if system_texts:
            payload["systemInstruction"] = {
                "parts": [{"text": "\n\n".join(system_texts)}]
            }

        if request.tools:
            declarations: list[dict[str, Any]] = []
            for tool in request.tools:
                if tool.get("type") == "function" and isinstance(tool.get("function"), dict):
                    fn = tool["function"]
                    decl: dict[str, Any] = {"name": fn.get("name", "")}
                    if fn.get("description"):
                        decl["description"] = fn["description"]
                    if fn.get("parameters"):
                        decl["parameters"] = _sanitize_schema(fn["parameters"])
                    declarations.append(decl)
            if declarations:
                payload["tools"] = [{"functionDeclarations": declarations}]

        if request.tool_choice is not None:
            fn_config: dict[str, Any] | None = None
            if isinstance(request.tool_choice, str):
                choice_mode = request.tool_choice.lower()
                if choice_mode == "auto":
                    fn_config = {"mode": "AUTO"}
                elif choice_mode == "none":
                    fn_config = {"mode": "NONE"}
                elif choice_mode == "required":
                    fn_config = {"mode": "ANY"}
            elif isinstance(request.tool_choice, dict):
                fn_obj = request.tool_choice.get("function") or {}
                fn_name = fn_obj.get("name")
                if fn_name:
                    fn_config = {"mode": "ANY", "allowedFunctionNames": [str(fn_name)]}
            if fn_config is not None:
                payload["toolConfig"] = {"functionCallingConfig": fn_config}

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
        if request.response_format is not None and isinstance(request.response_format, dict):
            fmt_type = str(request.response_format.get("type") or "").strip().lower()
            if fmt_type in ("json_object", "json_schema"):
                gen_config["responseMimeType"] = "application/json"
                if fmt_type == "json_schema":
                    schema_obj = (request.response_format.get("json_schema") or {}).get("schema")
                    if isinstance(schema_obj, dict):
                        gen_config["responseSchema"] = _sanitize_schema(schema_obj)
        if gen_config:
            payload["generationConfig"] = gen_config

        return payload

    async def chat_completion(
        self,
        request: NormalizedChatRequest,
        timeout_sec: float = 20.0,
    ) -> NormalizedChatResponse:
        """Call Gemini generateContent and normalize into OpenAI chat.completion shape."""
        if not self._api_key:
            raise ProviderCallError(
                status_code=503,
                detail="GEMINI_API_KEY is not configured",
                provider=self.name,
                retryable=False,
            )

        headers = {
            "x-goog-api-key": self._api_key,
            "Content-Type": "application/json",
        }
        payload = self.build_payload(request)
        target_model = request.model

        for attempt in range(2):
            url = f"{self._base_url}/models/{target_model}:generateContent"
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
                detail = _extract_gemini_error(response)
                replacement = (
                    _is_retired_model_404(response.status_code, detail, target_model)
                    if attempt == 0
                    else None
                )
                if replacement:
                    logger.warning(
                        "Gemini model %s retired; transparently falling back to %s",
                        target_model,
                        replacement,
                    )
                    target_model = replacement
                    continue
                retryable = response.status_code == 429 or response.status_code >= 500
                raise ProviderCallError(
                    status_code=response.status_code,
                    detail=detail,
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

            return self.parse_response(data, requested_model=target_model)

        raise ProviderCallError(
            status_code=502,
            detail="Gemini call failed unexpectedly",
            provider=self.name,
            retryable=True,
        )

    async def chat_completion_stream(
        self,
        request: NormalizedChatRequest,
        timeout_sec: float = 30.0,
    ) -> AsyncIterator[NormalizedStreamChunk]:
        """Call Gemini streamGenerateContent?alt=sse and yield NormalizedStreamChunks."""
        if not self._api_key:
            raise ProviderCallError(
                status_code=503,
                detail="GEMINI_API_KEY is not configured",
                provider=self.name,
                retryable=False,
            )

        headers = {
            "x-goog-api-key": self._api_key,
            "Content-Type": "application/json",
        }
        payload = self.build_payload(request)
        target_model = request.model

        chunk_id = f"chatcmpl_{uuid4().hex[:24]}"
        created_ts = int(time.time())
        sent_role = False
        saw_tool_calls = False
        tool_call_idx = 0

        for attempt in range(2):
            url = f"{self._base_url}/models/{target_model}:streamGenerateContent?alt=sse"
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
                        detail = _extract_gemini_error(response)
                        replacement = (
                            _is_retired_model_404(response.status_code, detail, target_model)
                            if attempt == 0
                            else None
                        )
                        if replacement:
                            logger.warning(
                                "Gemini stream model %s retired; falling back to %s",
                                target_model,
                                replacement,
                            )
                            target_model = replacement
                            continue
                        retryable = response.status_code == 429 or response.status_code >= 500
                        raise ProviderCallError(
                            status_code=response.status_code,
                            detail=detail,
                            provider=self.name,
                            retryable=retryable,
                        )

                    resolved_model = target_model
                    async for line in response.aiter_lines():
                        stripped = line.strip()
                        if not stripped or not stripped.startswith("data:"):
                            continue
                        data_str = stripped[5:].strip()
                        if not data_str or data_str == "[DONE]":
                            continue
                        try:
                            data = json.loads(data_str)
                        except ValueError:
                            continue

                        if data.get("modelVersion"):
                            resolved_model = str(data["modelVersion"])

                        usage_obj: NormalizedUsage | None = None
                        usage_meta = data.get("usageMetadata")
                        if isinstance(usage_meta, dict):
                            p_tok = int(usage_meta.get("promptTokenCount", 0))
                            c_tok = int(usage_meta.get("candidatesTokenCount", 0))
                            t_tok = int(usage_meta.get("totalTokenCount", p_tok + c_tok))
                            usage_obj = NormalizedUsage(
                                prompt_tokens=p_tok,
                                completion_tokens=c_tok,
                                total_tokens=t_tok,
                            )

                        raw_candidates = data.get("candidates") or []
                        if not raw_candidates:
                            if usage_obj is not None:
                                yield NormalizedStreamChunk(
                                    id=chunk_id,
                                    created=created_ts,
                                    model=resolved_model,
                                    choices=[],
                                    usage=usage_obj,
                                )
                            continue

                        candidate = raw_candidates[0]
                        parts = (candidate.get("content") or {}).get("parts") or []
                        text_pieces: list[str] = []
                        delta_tool_calls: list[dict[str, Any]] = []

                        for part in parts:
                            if not isinstance(part, dict):
                                continue
                            if part.get("thought") is True:
                                continue
                            if "text" in part and part["text"]:
                                text_pieces.append(str(part["text"]))
                            if "functionCall" in part and isinstance(part["functionCall"], dict):
                                fc = part["functionCall"]
                                call_id = str(fc.get("id") or f"call_{uuid4().hex[:16]}")
                                self._remember_thought_signature(
                                    call_id, part.get("thoughtSignature")
                                )
                                delta_tool_calls.append(
                                    {
                                        "index": tool_call_idx,
                                        "id": call_id,
                                        "type": "function",
                                        "function": {
                                            "name": str(fc.get("name", "")),
                                            "arguments": json.dumps(fc.get("args") or {}),
                                        },
                                    }
                                )
                                tool_call_idx += 1
                                saw_tool_calls = True

                        finish_reason: str | None = None
                        if candidate.get("finishReason"):
                            finish_raw = str(candidate["finishReason"]).upper()
                            if saw_tool_calls and finish_raw == "STOP":
                                finish_reason = "tool_calls"
                            else:
                                finish_reason = _FINISH_REASON_MAP.get(finish_raw, "stop")

                        role_val: str | None = None
                        if not sent_role and (text_pieces or delta_tool_calls or finish_reason):
                            role_val = "assistant"
                            sent_role = True

                        content_val = "".join(text_pieces) if text_pieces else None
                        if (
                            role_val is not None
                            or content_val is not None
                            or delta_tool_calls
                            or finish_reason is not None
                        ):
                            yield NormalizedStreamChunk(
                                id=chunk_id,
                                created=created_ts,
                                model=resolved_model,
                                choices=[
                                    NormalizedStreamChoice(
                                        index=int(candidate.get("index", 0)),
                                        delta=NormalizedStreamDelta(
                                            role=role_val,
                                            content=content_val,
                                            tool_calls=delta_tool_calls or None,
                                        ),
                                        finish_reason=finish_reason,
                                    )
                                ],
                                usage=usage_obj if finish_reason is not None else None,
                            )
                        elif usage_obj is not None:
                            yield NormalizedStreamChunk(
                                id=chunk_id,
                                created=created_ts,
                                model=resolved_model,
                                choices=[],
                                usage=usage_obj,
                            )
                    return
            except ProviderCallError:
                raise
            except httpx.TimeoutException as exc:
                raise ProviderCallError(
                    status_code=504,
                    detail=f"Gemini stream timed out: {exc}",
                    provider=self.name,
                    retryable=True,
                ) from exc
            except httpx.RequestError as exc:
                raise ProviderCallError(
                    status_code=502,
                    detail=f"Gemini stream network error: {exc}",
                    provider=self.name,
                    retryable=True,
                ) from exc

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
            text_chunks: list[str] = []
            tool_calls: list[dict[str, Any]] = []

            for part in parts:
                if not isinstance(part, dict):
                    continue
                if part.get("thought") is True:
                    continue
                if "text" in part and part["text"] is not None:
                    text_chunks.append(str(part["text"]))
                if "functionCall" in part and isinstance(part["functionCall"], dict):
                    fc = part["functionCall"]
                    call_id = str(fc.get("id") or f"call_{uuid4().hex[:16]}")
                    self._remember_thought_signature(call_id, part.get("thoughtSignature"))
                    tool_calls.append(
                        {
                            "id": call_id,
                            "type": "function",
                            "function": {
                                "name": str(fc.get("name", "")),
                                "arguments": json.dumps(fc.get("args") or {}),
                            },
                        }
                    )

            finish_raw = str(candidate.get("finishReason") or "STOP").upper()
            if tool_calls and finish_raw == "STOP":
                finish_reason = "tool_calls"
            else:
                finish_reason = _FINISH_REASON_MAP.get(finish_raw, "stop")

            joined_text = "".join(text_chunks)
            content_out: str | None = joined_text if (joined_text or not tool_calls) else None

            choices.append(
                NormalizedChoice(
                    index=int(candidate.get("index", idx)),
                    message=NormalizedChoiceMessage(
                        role="assistant",
                        content=content_out,
                        tool_calls=tool_calls or None,
                    ),
                    finish_reason=finish_reason,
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
