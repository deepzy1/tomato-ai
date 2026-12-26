"""INR token pricing catalog and cost calculation utilities."""

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import logging

logger = logging.getLogger(__name__)

DEFAULT_USD_TO_INR_RATE = Decimal("85.0")
_ONE_THOUSAND = Decimal("1000")
_MICRO_INR = Decimal("0.000001")


class UnknownModelPricingError(ValueError):
    """Raised in strict mode when no catalog or provider-reported pricing exists."""


@dataclass(frozen=True)
class ModelPricing:
    """Per-model INR pricing (per 1K tokens) and catalog metadata."""

    model: str
    provider: str
    input_inr_per_1k: Decimal
    output_inr_per_1k: Decimal
    quality_tier: str
    baseline_latency_ms: int


MODEL_PRICING_CATALOG: dict[str, ModelPricing] = {
    "gemini-2.0-flash": ModelPricing(
        model="gemini-2.0-flash",
        provider="gemini",
        input_inr_per_1k=Decimal("0.0085"),
        output_inr_per_1k=Decimal("0.0340"),
        quality_tier="standard",
        baseline_latency_ms=650,
    ),
    "gemini-3.5-flash-lite": ModelPricing(
        model="gemini-3.5-flash-lite",
        provider="gemini",
        input_inr_per_1k=Decimal("0.0085"),
        output_inr_per_1k=Decimal("0.0340"),
        quality_tier="standard",
        baseline_latency_ms=650,
    ),
    "gemini-3-flash-preview": ModelPricing(
        model="gemini-3-flash-preview",
        provider="gemini",
        input_inr_per_1k=Decimal("0.0425"),
        output_inr_per_1k=Decimal("0.1700"),
        quality_tier="flagship",
        baseline_latency_ms=900,
    ),
    "gpt-4o-mini": ModelPricing(
        model="gpt-4o-mini",
        provider="openai",
        input_inr_per_1k=Decimal("0.0128"),
        output_inr_per_1k=Decimal("0.0510"),
        quality_tier="standard",
        baseline_latency_ms=780,
    ),
    "gemini-1.5-pro": ModelPricing(
        model="gemini-1.5-pro",
        provider="gemini",
        input_inr_per_1k=Decimal("0.1060"),
        output_inr_per_1k=Decimal("0.4250"),
        quality_tier="flagship",
        baseline_latency_ms=1100,
    ),
    "gpt-4o": ModelPricing(
        model="gpt-4o",
        provider="openai",
        input_inr_per_1k=Decimal("0.2125"),
        output_inr_per_1k=Decimal("0.8500"),
        quality_tier="flagship",
        baseline_latency_ms=1250,
    ),
    "openrouter/free": ModelPricing(
        model="openrouter/free",
        provider="openrouter",
        input_inr_per_1k=Decimal("0.0000"),
        output_inr_per_1k=Decimal("0.0000"),
        quality_tier="standard",
        baseline_latency_ms=900,
    ),
}

# Explicit paid OpenRouter model catalog (INR per 1K tokens at DEFAULT_USD_TO_INR_RATE=85.0).
OPENROUTER_PAID_PRICING_CATALOG: dict[str, ModelPricing] = {
    "openai/gpt-4o": ModelPricing(
        model="openai/gpt-4o",
        provider="openrouter",
        input_inr_per_1k=Decimal("0.2125"),
        output_inr_per_1k=Decimal("0.8500"),
        quality_tier="flagship",
        baseline_latency_ms=1250,
    ),
    "openai/gpt-4o-mini": ModelPricing(
        model="openai/gpt-4o-mini",
        provider="openrouter",
        input_inr_per_1k=Decimal("0.0128"),
        output_inr_per_1k=Decimal("0.0510"),
        quality_tier="standard",
        baseline_latency_ms=780,
    ),
    "openai/gpt-4.1": ModelPricing(
        model="openai/gpt-4.1",
        provider="openrouter",
        input_inr_per_1k=Decimal("0.1700"),
        output_inr_per_1k=Decimal("0.6800"),
        quality_tier="flagship",
        baseline_latency_ms=1100,
    ),
    "openai/gpt-4.1-mini": ModelPricing(
        model="openai/gpt-4.1-mini",
        provider="openrouter",
        input_inr_per_1k=Decimal("0.0340"),
        output_inr_per_1k=Decimal("0.1360"),
        quality_tier="standard",
        baseline_latency_ms=800,
    ),
    "anthropic/claude-3.5-sonnet": ModelPricing(
        model="anthropic/claude-3.5-sonnet",
        provider="openrouter",
        input_inr_per_1k=Decimal("0.2550"),
        output_inr_per_1k=Decimal("1.2750"),
        quality_tier="flagship",
        baseline_latency_ms=1200,
    ),
    "anthropic/claude-3.7-sonnet": ModelPricing(
        model="anthropic/claude-3.7-sonnet",
        provider="openrouter",
        input_inr_per_1k=Decimal("0.2550"),
        output_inr_per_1k=Decimal("1.2750"),
        quality_tier="flagship",
        baseline_latency_ms=1250,
    ),
    "anthropic/claude-sonnet-4": ModelPricing(
        model="anthropic/claude-sonnet-4",
        provider="openrouter",
        input_inr_per_1k=Decimal("0.2550"),
        output_inr_per_1k=Decimal("1.2750"),
        quality_tier="flagship",
        baseline_latency_ms=1200,
    ),
    "anthropic/claude-3.5-haiku": ModelPricing(
        model="anthropic/claude-3.5-haiku",
        provider="openrouter",
        input_inr_per_1k=Decimal("0.0680"),
        output_inr_per_1k=Decimal("0.3400"),
        quality_tier="standard",
        baseline_latency_ms=800,
    ),
    "google/gemini-2.0-flash": ModelPricing(
        model="google/gemini-2.0-flash",
        provider="openrouter",
        input_inr_per_1k=Decimal("0.0085"),
        output_inr_per_1k=Decimal("0.0340"),
        quality_tier="standard",
        baseline_latency_ms=700,
    ),
    "google/gemini-2.5-flash": ModelPricing(
        model="google/gemini-2.5-flash",
        provider="openrouter",
        input_inr_per_1k=Decimal("0.0255"),
        output_inr_per_1k=Decimal("0.2125"),
        quality_tier="standard",
        baseline_latency_ms=850,
    ),
    "google/gemini-2.5-pro": ModelPricing(
        model="google/gemini-2.5-pro",
        provider="openrouter",
        input_inr_per_1k=Decimal("0.1063"),
        output_inr_per_1k=Decimal("0.8500"),
        quality_tier="flagship",
        baseline_latency_ms=1200,
    ),
    "meta-llama/llama-3.3-70b-instruct": ModelPricing(
        model="meta-llama/llama-3.3-70b-instruct",
        provider="openrouter",
        input_inr_per_1k=Decimal("0.0102"),
        output_inr_per_1k=Decimal("0.0255"),
        quality_tier="standard",
        baseline_latency_ms=900,
    ),
    "deepseek/deepseek-chat": ModelPricing(
        model="deepseek/deepseek-chat",
        provider="openrouter",
        input_inr_per_1k=Decimal("0.0230"),
        output_inr_per_1k=Decimal("0.0935"),
        quality_tier="standard",
        baseline_latency_ms=1000,
    ),
    "deepseek/deepseek-r1": ModelPricing(
        model="deepseek/deepseek-r1",
        provider="openrouter",
        input_inr_per_1k=Decimal("0.0468"),
        output_inr_per_1k=Decimal("0.1862"),
        quality_tier="flagship",
        baseline_latency_ms=1400,
    ),
    "qwen/qwen-2.5-72b-instruct": ModelPricing(
        model="qwen/qwen-2.5-72b-instruct",
        provider="openrouter",
        input_inr_per_1k=Decimal("0.0102"),
        output_inr_per_1k=Decimal("0.0255"),
        quality_tier="standard",
        baseline_latency_ms=900,
    ),
}

# Conservative flagship-tier fallback rate so unknown paid models never silently bypass budgets.
UNKNOWN_PAID_MODEL_FALLBACK_PRICING = ModelPricing(
    model="__unknown_paid_fallback__",
    provider="unknown",
    input_inr_per_1k=Decimal("0.2125"),
    output_inr_per_1k=Decimal("0.8500"),
    quality_tier="flagship",
    baseline_latency_ms=1250,
)


def is_free_openrouter_model(model: str) -> bool:
    """Return True only for 'openrouter/free' or valid OpenRouter ':free' model variants."""
    normalized = (model or "").strip().lower()
    if normalized == "openrouter/free":
        return True
    if not normalized.endswith(":free"):
        return False

    inner = normalized[len("openrouter/") :] if normalized.startswith("openrouter/") else normalized
    base = inner[: -len(":free")]
    if "/" not in base:
        return False
    vendor, _, slug = base.partition("/")
    return bool(vendor.strip()) and bool(slug.strip())


def _resolve_direct_family_pricing(normalized: str) -> ModelPricing | None:
    """Resolve unprefixed OpenAI/Gemini model families."""
    if normalized in MODEL_PRICING_CATALOG:
        return MODEL_PRICING_CATALOG[normalized]
    if normalized.startswith("gpt-4o-mini"):
        return MODEL_PRICING_CATALOG["gpt-4o-mini"]
    if normalized.startswith("gpt-4o"):
        return MODEL_PRICING_CATALOG["gpt-4o"]
    if normalized.startswith("gemini-1.5-pro"):
        return MODEL_PRICING_CATALOG["gemini-1.5-pro"]
    if normalized.startswith("gemini-"):
        return MODEL_PRICING_CATALOG["gemini-2.0-flash"]
    if normalized.startswith("gpt-"):
        return MODEL_PRICING_CATALOG["gpt-4o-mini"]
    return None


def get_model_pricing(model: str) -> ModelPricing | None:
    """Resolve pricing metadata for an exact model or known model-family prefix."""
    normalized = (model or "").strip().lower()
    if not normalized:
        return None

    if normalized in MODEL_PRICING_CATALOG:
        return MODEL_PRICING_CATALOG[normalized]

    if is_free_openrouter_model(normalized):
        return MODEL_PRICING_CATALOG["openrouter/free"]

    if "/" not in normalized:
        return _resolve_direct_family_pricing(normalized)

    # Handle OpenRouter models ('openrouter/<vendor>/<model>' or '<vendor>/<model>').
    inner = normalized[len("openrouter/") :] if normalized.startswith("openrouter/") else normalized
    if inner in OPENROUTER_PAID_PRICING_CATALOG:
        return OPENROUTER_PAID_PRICING_CATALOG[inner]

    # Map known OpenAI/Google vendor-prefixed OpenRouter IDs (e.g. openai/gpt-4o-2024-11-20)
    # to their base rates while preserving provider='openrouter'.
    vendor, _, slug = inner.partition("/")
    if vendor in ("openai", "google") and slug:
        base_pricing = _resolve_direct_family_pricing(slug)
        if base_pricing is not None:
            return ModelPricing(
                model=normalized,
                provider="openrouter",
                input_inr_per_1k=base_pricing.input_inr_per_1k,
                output_inr_per_1k=base_pricing.output_inr_per_1k,
                quality_tier=base_pricing.quality_tier,
                baseline_latency_ms=base_pricing.baseline_latency_ms,
            )

    return None


def _parse_positive_decimal(value: float | Decimal | None) -> Decimal | None:
    """Parse a finite strictly positive Decimal cost; reject zero, negative, or non-finite values."""
    if value is None:
        return None
    try:
        dec = value if isinstance(value, Decimal) else Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return None
    if not dec.is_finite() or dec <= Decimal("0"):
        return None
    return dec


def calculate_cost_inr(
    model: str,
    prompt_tokens: int,
    completion_tokens: int,
    usd_to_inr_rate: float | Decimal = DEFAULT_USD_TO_INR_RATE,
    provider_cost_usd: float | Decimal | None = None,
    provider_cost_inr: float | Decimal | None = None,
    strict_unknown: bool = False,
) -> Decimal:
    """Compute INR cost from explicit pricing, trustworthy provider cost, or safe fallback.

    - Genuinely free models ('openrouter/free' and valid '*:free' IDs) always return ₹0.000000.
    - Paid models prefer trustworthy (> 0, finite) provider-reported cost when supplied,
      otherwise use explicit catalog pricing.
    - Unknown paid models fail safely: raise UnknownModelPricingError when strict_unknown=True,
      or apply conservative flagship-tier fallback pricing when strict_unknown=False so team
      budgets are never silently bypassed at ₹0.
    """
    pricing = get_model_pricing(model)
    if (
        pricing is not None
        and pricing.input_inr_per_1k == Decimal("0")
        and pricing.output_inr_per_1k == Decimal("0")
    ):
        return Decimal("0.000000")

    fx_rate = Decimal(str(usd_to_inr_rate))
    reported_inr = _parse_positive_decimal(provider_cost_inr)
    if reported_inr is not None:
        return reported_inr.quantize(_MICRO_INR, rounding=ROUND_HALF_UP)

    reported_usd = _parse_positive_decimal(provider_cost_usd)
    if reported_usd is not None:
        return (reported_usd * fx_rate).quantize(_MICRO_INR, rounding=ROUND_HALF_UP)

    if pricing is None:
        if strict_unknown:
            raise UnknownModelPricingError(
                f"No catalog or provider-reported pricing available for model '{model}'."
            )
        logger.warning(
            "Unknown paid model '%s'; applying conservative fallback pricing to protect budgets.",
            model,
        )
        effective_pricing = UNKNOWN_PAID_MODEL_FALLBACK_PRICING
    else:
        effective_pricing = pricing

    prompt_count = max(0, prompt_tokens)
    completion_count = max(0, completion_tokens)
    rate_scale = fx_rate / DEFAULT_USD_TO_INR_RATE

    input_cost = (Decimal(prompt_count) / _ONE_THOUSAND) * effective_pricing.input_inr_per_1k
    output_cost = (Decimal(completion_count) / _ONE_THOUSAND) * effective_pricing.output_inr_per_1k
    total_cost = (input_cost + output_cost) * rate_scale
    return total_cost.quantize(_MICRO_INR, rounding=ROUND_HALF_UP)
