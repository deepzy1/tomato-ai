"""Common provider interface, normalized DTOs, and provider error types."""

from abc import ABC, abstractmethod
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


class BaseLLMProvider(ABC):
    """Abstract base interface implemented by every LLM provider adapter."""

    name: str

    @abstractmethod
    async def chat_completion(
        self,
        request: NormalizedChatRequest,
        timeout_sec: float = 15.0,
    ) -> NormalizedChatResponse:
        """Execute a non-streaming chat completion request."""
