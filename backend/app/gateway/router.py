"""Policy-based model routing, EWMA latency tracking, chaos parsing, and fallback planning."""

from dataclasses import dataclass
import logging
from typing import Any

from app.core.pricing import MODEL_PRICING_CATALOG, get_model_pricing
from app.providers.base import BaseLLMProvider
from app.providers.registry import ProviderRegistry

logger = logging.getLogger(__name__)

LATENCY_KEY_PREFIX = "gw:latency:"
LATENCY_TTL_SECONDS = 86_400
EWMA_ALPHA = 0.3

_PROVIDER_BASELINE_LATENCY_MS: dict[str, float] = {
    "gemini": 650.0,
    "openai": 780.0,
    "openrouter": 900.0,
}

_PROVIDER_STANDARD_MODEL: dict[str, str] = {
    "gemini": "gemini-2.0-flash",
    "openai": "gpt-4o-mini",
    "openrouter": "openrouter/free",
}

_PROVIDER_FLAGSHIP_MODEL: dict[str, str] = {
    "openai": "gpt-4o",
    "gemini": "gemini-1.5-pro",
}

_EXPLICIT_FALLBACK_MODEL: dict[str, tuple[str, str]] = {
    "gpt-4o-mini": ("gemini", "gemini-2.0-flash"),
    "gpt-4o": ("gemini", "gemini-1.5-pro"),
    "gemini-2.0-flash": ("openai", "gpt-4o-mini"),
    "gemini-3.5-flash-lite": ("openai", "gpt-4o-mini"),
    "gemini-3-flash-preview": ("openai", "gpt-4o"),
    "gemini-1.5-pro": ("openai", "gpt-4o"),
    "openrouter/free": ("gemini", "gemini-2.0-flash"),
}


@dataclass(frozen=True)
class RouteCandidate:
    """Single provider + model candidate in a prioritized routing plan."""

    provider_name: str
    model_name: str
    adapter: BaseLLMProvider


def parse_chaos_header(chaos_header: str | None) -> str | None:
    """Parse `X-Tomato-Chaos: fail-provider=<name>` header and return provider name or None."""
    if not chaos_header or not chaos_header.strip():
        return None

    for part in chaos_header.split(","):
        segment = part.strip()
        if "=" not in segment:
            continue
        key, val = segment.split("=", 1)
        if key.strip().lower() == "fail-provider":
            target = val.strip().lower()
            if target:
                return target
    return None


async def record_provider_latency(
    redis_client: Any,
    provider: str,
    latency_ms: float,
    alpha: float = EWMA_ALPHA,
) -> float:
    """Update rolling EWMA latency (ms) in Redis for `provider`."""
    key = f"{LATENCY_KEY_PREFIX}{provider}"
    measured = max(1.0, float(latency_ms))
    try:
        raw = await redis_client.get(key)
        if raw is not None:
            prev = float(raw)
            ewma = alpha * measured + (1.0 - alpha) * prev
        else:
            baseline = _PROVIDER_BASELINE_LATENCY_MS.get(provider, measured)
            ewma = alpha * measured + (1.0 - alpha) * baseline
        await redis_client.set(key, f"{ewma:.2f}", ex=LATENCY_TTL_SECONDS)
        return ewma
    except Exception as exc:
        logger.warning("Failed to update EWMA latency for %s: %s", provider, exc)
        return measured


async def get_provider_latencies(
    redis_client: Any,
    providers: list[str] | None = None,
) -> dict[str, float]:
    """Read current rolling EWMA latencies from Redis, falling back to baseline defaults."""
    target_providers = providers or ["gemini", "openai", "openrouter"]
    latencies: dict[str, float] = {}
    keys = [f"{LATENCY_KEY_PREFIX}{p}" for p in target_providers]
    try:
        values = await redis_client.mget(keys)
    except Exception as exc:
        logger.warning("Failed to read EWMA latencies from Redis: %s", exc)
        values = [None] * len(target_providers)

    for provider, raw_val in zip(target_providers, values):
        if raw_val is not None:
            try:
                latencies[provider] = float(raw_val)
                continue
            except ValueError:
                pass
        latencies[provider] = _PROVIDER_BASELINE_LATENCY_MS.get(provider, 1000.0)
    return latencies


def _is_explicit_model(requested_model: str) -> tuple[bool, str | None, str]:
    """Check if requested_model maps explicitly to a known provider or prefix."""
    normalized = (requested_model or "auto").strip()
    lowered = normalized.lower()
    if lowered in ("", "auto"):
        return False, None, "auto"

    pricing = get_model_pricing(lowered)
    if pricing is not None and lowered in MODEL_PRICING_CATALOG:
        return True, pricing.provider, lowered
    if lowered.startswith("gpt-"):
        return True, "openai", normalized
    if lowered.startswith("gemini-"):
        return True, "gemini", normalized
    if lowered.startswith("openrouter/") or "/" in lowered:
        return True, "openrouter", normalized
    # Unrecognized model names fall back to policy-based auto routing
    return False, None, normalized


async def resolve_route_candidates(
    *,
    requested_model: str,
    routing_policy: str,
    registry: ProviderRegistry,
    redis_client: Any,
) -> list[RouteCandidate]:
    """Build ordered list of RouteCandidates (primary first, then cross-provider fallback)."""
    is_explicit, explicit_provider, model_name = _is_explicit_model(requested_model)
    candidates: list[RouteCandidate] = []

    if is_explicit and explicit_provider is not None:
        primary_adapter = registry.get(explicit_provider)
        if primary_adapter is None:
            return candidates

        candidates.append(
            RouteCandidate(
                provider_name=explicit_provider,
                model_name=model_name,
                adapter=primary_adapter,
            )
        )
        # Never silently route an unconfigured explicit provider to an unrelated provider.
        if not primary_adapter.is_configured:
            return candidates

        fb_pair = _EXPLICIT_FALLBACK_MODEL.get(model_name.lower())
        if fb_pair is None:
            fb_provider = "gemini" if explicit_provider == "openai" else "openai"
            fb_model = _PROVIDER_STANDARD_MODEL.get(fb_provider, "gemini-2.0-flash")
        else:
            fb_provider, fb_model = fb_pair

        fb_adapter = registry.get(fb_provider)
        if fb_adapter is not None and fb_provider != explicit_provider and fb_adapter.is_configured:
            candidates.append(
                RouteCandidate(
                    provider_name=fb_provider,
                    model_name=fb_model,
                    adapter=fb_adapter,
                )
            )
        if explicit_provider == "openrouter":
            for extra_provider in ("gemini", "openai"):
                if extra_provider in (explicit_provider, fb_provider):
                    continue
                extra_adapter = registry.get(extra_provider)
                if extra_adapter is not None and extra_adapter.is_configured:
                    candidates.append(
                        RouteCandidate(
                            provider_name=extra_provider,
                            model_name=_PROVIDER_STANDARD_MODEL.get(
                                extra_provider, "gpt-4o-mini"
                            ),
                            adapter=extra_adapter,
                        )
                    )
        return candidates

    policy = (routing_policy or "CHEAPEST").strip().upper()
    configured_providers = [
        p
        for p in registry.provider_names
        if (adapter := registry.get(p)) is not None and adapter.is_configured
    ]
    if not configured_providers:
        return candidates

    if policy == "BEST_QUALITY":
        ordered_pairs = [
            ("openai", _PROVIDER_FLAGSHIP_MODEL["openai"]),
            ("gemini", _PROVIDER_FLAGSHIP_MODEL["gemini"]),
            ("openrouter", _PROVIDER_STANDARD_MODEL["openrouter"]),
        ]
        ordered_pairs = [(p, m) for p, m in ordered_pairs if p in configured_providers]
    elif policy == "FASTEST":
        latencies = await get_provider_latencies(redis_client, configured_providers)
        ordered_providers = sorted(
            configured_providers,
            key=lambda p: (
                latencies.get(p, 1000.0),
                _PROVIDER_BASELINE_LATENCY_MS.get(p, 1000.0),
            ),
        )
        ordered_pairs = [
            (p, _PROVIDER_STANDARD_MODEL.get(p, "gemini-2.0-flash"))
            for p in ordered_providers
        ]
    else:
        # CHEAPEST (default): sort primary paid providers by cost, keeping openrouter as fallback
        standard_candidates = [
            (
                p,
                _PROVIDER_STANDARD_MODEL[p],
                1 if p == "openrouter" else 0,
                float(
                    MODEL_PRICING_CATALOG[_PROVIDER_STANDARD_MODEL[p]].input_inr_per_1k
                    + MODEL_PRICING_CATALOG[_PROVIDER_STANDARD_MODEL[p]].output_inr_per_1k
                ),
            )
            for p in configured_providers
            if p in _PROVIDER_STANDARD_MODEL
        ]
        standard_candidates.sort(key=lambda item: (item[2], item[3]))
        ordered_pairs = [(p, m) for p, m, _, _ in standard_candidates]

    for provider_name, candidate_model in ordered_pairs:
        adapter = registry.get(provider_name)
        if adapter is not None and adapter.is_configured:
            candidates.append(
                RouteCandidate(
                    provider_name=provider_name,
                    model_name=candidate_model,
                    adapter=adapter,
                )
            )

    return candidates
