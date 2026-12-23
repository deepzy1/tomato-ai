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


class BaseLLMProvider(ABC):
    """Abstract base interface implemented by every LLM provider adapter."""

    name: str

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
