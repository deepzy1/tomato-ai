"""Common provider interface, normalized DTOs, and provider error types."""

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ProviderCallError(Exception):
    """Normalized upstream LLM provider error."""

    def __init__(
        self,
        status_code: int,
        detail: str,
        provider: str,
        retryable: bool = False,
    ) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail
        self.provider = provider
        self.retryable = retryable


class NormalizedMessage(BaseModel):
    """Normalized OpenAI-compatible chat message."""

    model_config = ConfigDict(extra="allow")

    role: str
    content: str | list[dict[str, Any]] | None = None
    name: str | None = None
    tool_calls: list[dict[str, Any]] | None = None
    tool_call_id: str | None = None


class NormalizedChatRequest(BaseModel):
    """Normalized chat completion request passed to provider adapters."""

    model_config = ConfigDict(extra="allow")

    model: str
    messages: list[NormalizedMessage]
    temperature: float | None = None
    max_tokens: int | None = None
    top_p: float | None = None
    stop: str | list[str] | None = None
    stream: bool = False
    stream_options: dict[str, Any] | None = None
    tools: list[dict[str, Any]] | None = None
    tool_choice: str | dict[str, Any] | None = None
    response_format: dict[str, Any] | None = None
    user: str | None = None


class NormalizedUsage(BaseModel):
    """Standardized token usage counts."""

    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0


class NormalizedChoiceMessage(BaseModel):
    """Normalized assistant choice message."""

    role: str = "assistant"
    content: str | None = None
    tool_calls: list[dict[str, Any]] | None = None


class NormalizedChoice(BaseModel):
    """Normalized OpenAI-compatible choice item."""

    index: int = 0
    message: NormalizedChoiceMessage
    finish_reason: str | None = "stop"


class NormalizedChatResponse(BaseModel):
    """Normalized OpenAI-compatible chat completion response."""

    id: str
    object: str = "chat.completion"
    created: int
    model: str
    choices: list[NormalizedChoice] = Field(default_factory=list)
    usage: NormalizedUsage = Field(default_factory=NormalizedUsage)


class NormalizedStreamDelta(BaseModel):
    """Incremental assistant delta in an SSE chunk."""

    role: str | None = None
    content: str | None = None
    tool_calls: list[dict[str, Any]] | None = None

    def to_openai_dict(self) -> dict[str, Any]:
        """Serialize only populated delta fields per OpenAI SSE conventions."""
        data: dict[str, Any] = {}
        if self.role is not None:
            data["role"] = self.role
        if self.content is not None:
            data["content"] = self.content
        if self.tool_calls is not None:
            data["tool_calls"] = self.tool_calls
        return data


class NormalizedStreamChoice(BaseModel):
    """Single choice item inside a streaming chunk."""

    index: int = 0
    delta: NormalizedStreamDelta = Field(default_factory=NormalizedStreamDelta)
    finish_reason: str | None = None


class NormalizedStreamChunk(BaseModel):
    """Normalized OpenAI chat.completion.chunk SSE payload."""

    id: str
    object: str = "chat.completion.chunk"
    created: int
    model: str
    choices: list[NormalizedStreamChoice] = Field(default_factory=list)
    usage: NormalizedUsage | None = None

    def to_openai_dict(self) -> dict[str, Any]:
        """Serialize into an OpenAI-compatible chat.completion.chunk dictionary."""
        payload: dict[str, Any] = {
            "id": self.id,
            "object": self.object,
            "created": self.created,
            "model": self.model,
            "choices": [
                {
                    "index": choice.index,
                    "delta": choice.delta.to_openai_dict(),
                    "finish_reason": choice.finish_reason,
                }
                for choice in self.choices
            ],
        }
        if self.usage is not None:
            payload["usage"] = self.usage.model_dump()
        return payload


def filter_normalized_stream_chunk(
    chunk: NormalizedStreamChunk,
    *,
    pending_roles: dict[int, str] | None = None,
    sent_roles: set[int] | None = None,
) -> NormalizedStreamChunk | None:
    """Drop empty or reasoning-only stream choices while preserving role, tools, finish_reason, and usage."""
    kept_choices: list[NormalizedStreamChoice] = []
    for choice in chunk.choices:
        content = (
            choice.delta.content
            if isinstance(choice.delta.content, str) and choice.delta.content != ""
            else None
        )
        tool_calls = (
            choice.delta.tool_calls
            if isinstance(choice.delta.tool_calls, list) and len(choice.delta.tool_calls) > 0
            else None
        )
        has_output = (
            content is not None
            or tool_calls is not None
            or choice.finish_reason is not None
        )
        role = choice.delta.role
        if not has_output:
            if (
                role is not None
                and pending_roles is not None
                and (sent_roles is None or choice.index not in sent_roles)
            ):
                pending_roles.setdefault(choice.index, role)
            continue

        if sent_roles is not None:
            if role is not None:
                sent_roles.add(choice.index)
                if pending_roles is not None:
                    pending_roles.pop(choice.index, None)
            elif pending_roles is not None and choice.index not in sent_roles:
                role = pending_roles.pop(choice.index, None)
                if role is not None:
                    sent_roles.add(choice.index)

        kept_choices.append(
            NormalizedStreamChoice(
                index=choice.index,
                delta=NormalizedStreamDelta(
                    role=role,
                    content=content,
                    tool_calls=tool_calls,
                ),
                finish_reason=choice.finish_reason,
            )
        )

    if not kept_choices and chunk.usage is None:
        return None

    return NormalizedStreamChunk(
        id=chunk.id,
        object=chunk.object,
        created=chunk.created,
        model=chunk.model,
        choices=kept_choices,
        usage=chunk.usage,
    )


class BaseLLMProvider(ABC):
    """Abstract base interface implemented by every LLM provider adapter."""

    name: str

    @property
    def is_configured(self) -> bool:
        """Return True when the adapter has upstream credentials configured."""
        return True

    @abstractmethod
    async def chat_completion(
        self,
        request: NormalizedChatRequest,
        timeout_sec: float = 20.0,
    ) -> NormalizedChatResponse:
        """Execute a non-streaming chat completion request."""

    @abstractmethod
    def chat_completion_stream(
        self,
        request: NormalizedChatRequest,
        timeout_sec: float = 30.0,
    ) -> AsyncIterator[NormalizedStreamChunk]:
        """Execute a streaming chat completion request yielding normalized chunks."""
