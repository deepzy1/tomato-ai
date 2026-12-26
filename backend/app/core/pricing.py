"""INR token pricing catalog and cost calculation utilities."""

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP

DEFAULT_USD_TO_INR_RATE = Decimal("85.0")
_ONE_THOUSAND = Decimal("1000")
_MICRO_INR = Decimal("0.000001")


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


def get_model_pricing(model: str) -> ModelPricing | None:
    """Resolve pricing metadata for an exact model or known model-family prefix."""
    normalized = model.strip().lower()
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
    if normalized.startswith("openrouter/") or normalized.endswith(":free"):
        return MODEL_PRICING_CATALOG["openrouter/free"]
    return None


def calculate_cost_inr(
    model: str,
    prompt_tokens: int,
    completion_tokens: int,
    usd_to_inr_rate: float | Decimal = DEFAULT_USD_TO_INR_RATE,
) -> Decimal:
    """Compute INR cost from actual prompt/completion tokens rounded to 6 decimals."""
    pricing = get_model_pricing(model)
    if pricing is None:
        return Decimal("0.000000")

    prompt_count = max(0, prompt_tokens)
    completion_count = max(0, completion_tokens)
    rate_scale = Decimal(str(usd_to_inr_rate)) / DEFAULT_USD_TO_INR_RATE

    input_cost = (Decimal(prompt_count) / _ONE_THOUSAND) * pricing.input_inr_per_1k
    output_cost = (Decimal(completion_count) / _ONE_THOUSAND) * pricing.output_inr_per_1k
    total_cost = (input_cost + output_cost) * rate_scale
    return total_cost.quantize(_MICRO_INR, rounding=ROUND_HALF_UP)
