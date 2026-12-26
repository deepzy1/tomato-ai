"""Provider registry and Session 2 model-to-provider resolution."""

from dataclasses import dataclass

from app.providers.base import BaseLLMProvider

_POLICY_DEFAULT_TARGET: dict[str, tuple[str, str]] = {
    "CHEAPEST": ("gemini", "gemini-2.0-flash"),
    "FASTEST": ("gemini", "gemini-2.0-flash"),
    "BEST_QUALITY": ("openai", "gpt-4o"),
}

_EXPLICIT_MODEL_PROVIDERS: dict[str, str] = {
    "gpt-4o-mini": "openai",
    "gpt-4o": "openai",
    "gemini-2.0-flash": "gemini",
    "gemini-3.5-flash-lite": "gemini",
    "gemini-3-flash-preview": "gemini",
    "gemini-1.5-pro": "gemini",
    "openrouter/free": "openrouter",
}


@dataclass(frozen=True)
class ResolvedTarget:
    """Resolved provider adapter and model name for a gateway request."""

    provider_name: str
    model_name: str
    adapter: BaseLLMProvider


class ProviderRegistry:
    """Holds active provider adapters and resolves requested models."""

    def __init__(self, providers: dict[str, BaseLLMProvider]) -> None:
        self._providers = dict(providers)

    @property
    def provider_names(self) -> list[str]:
        """Return registered provider names in stable order."""
        return list(self._providers.keys())

    def get(self, provider_name: str) -> BaseLLMProvider | None:
        """Fetch a registered provider adapter by name."""
        return self._providers.get(provider_name)

    def resolve(self, requested_model: str, routing_policy: str) -> ResolvedTarget:
        """Resolve an explicit model name or `auto` policy default to an adapter + model."""
        normalized_model = (requested_model or "auto").strip()
        lowered = normalized_model.lower()

        if lowered in _EXPLICIT_MODEL_PROVIDERS:
            provider_name = _EXPLICIT_MODEL_PROVIDERS[lowered]
            model_name = lowered
        elif lowered.startswith("gpt-"):
            provider_name = "openai"
            model_name = normalized_model
        elif lowered.startswith("gemini-"):
            provider_name = "gemini"
            model_name = normalized_model
        elif lowered.startswith("openrouter/") or "/" in lowered:
            provider_name = "openrouter"
            model_name = normalized_model
        else:
            policy_key = (routing_policy or "CHEAPEST").strip().upper()
            provider_name, model_name = _POLICY_DEFAULT_TARGET.get(
                policy_key, _POLICY_DEFAULT_TARGET["CHEAPEST"]
            )

        adapter = self._providers.get(provider_name)
        if adapter is None:
            raise KeyError(f"Provider '{provider_name}' is not registered")

        return ResolvedTarget(
            provider_name=provider_name,
            model_name=model_name,
            adapter=adapter,
        )
