"""Allowed AI execution choices and auditable provider pricing.

The Web client receives this catalog from the application instead of carrying its own
model or price list. Prices are a versioned snapshot: provider artifacts retain the
rates used for their calculation, so a later catalog update cannot rewrite historical
costs.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal, TypedDict, cast

AIModel = Literal[
    "gpt-6-luna",
    "gpt-6.2-sol",
    "gpt-6.2-astra",
    "gpt-5.6-luna",
    "gpt-5.6-terra",
    "gpt-5.6-sol",
    "claude-opus-5-5",
    "claude-sonnet-5-5",
    "claude-sonnet-5",
]
AIProviderName = Literal["openai", "anthropic"]
ReasoningEffort = Literal["low", "medium", "high"]

DEFAULT_AI_MODEL: AIModel = "gpt-5.6-terra"
DEFAULT_REASONING_EFFORT: ReasoningEffort = "medium"
OPENAI_PRICING_VERSION = "openai-2026-12-07"
OPENAI_PRICING_SOURCE = "https://developers.openai.com/api/docs/models/compare"
ANTHROPIC_PRICING_VERSION = "anthropic-2026-11-03"
ANTHROPIC_PRICING_SOURCE = "https://platform.claude.com/docs/en/about-claude/pricing"


@dataclass(frozen=True)
class AIModelDefinition:
    id: AIModel
    label: str
    input_per_million_usd: Decimal
    cached_input_per_million_usd: Decimal
    output_per_million_usd: Decimal
    #: The cache-write input rate; None for a model that charges no cache write.
    #: GPT-5.6 and later charge 1.25x the uncached input rate for a 30-minute write
    #: (OpenAI Prompt Caching).
    cache_write_per_million_usd: Decimal | None
    long_context_threshold_tokens: int = 272_000
    long_context_input_multiplier: Decimal = Decimal("2")
    long_context_output_multiplier: Decimal = Decimal("1.5")
    recommended: bool = False
    provider: AIProviderName = "openai"
    pricing_version: str = OPENAI_PRICING_VERSION
    pricing_source: str = OPENAI_PRICING_SOURCE


AI_MODELS: tuple[AIModelDefinition, ...] = (
    AIModelDefinition(
        "gpt-6-luna",
        "GPT-6 Luna",
        Decimal("0.10"),
        Decimal("0.01"),
        Decimal("0.50"),
        Decimal("0.125"),
    ),
    AIModelDefinition(
        "gpt-6.2-sol",
        "GPT-6.2 Sol",
        Decimal("2.00"),
        Decimal("0.10"),
        Decimal("10.00"),
        Decimal("2.50"),
    ),
    AIModelDefinition(
        "gpt-6.2-astra",
        "GPT-6.2 Astra",
        Decimal("8.00"),
        Decimal("0.40"),
        Decimal("40.00"),
        Decimal("10.00"),
    ),
    AIModelDefinition(
        "gpt-5.6-luna",
        "GPT-5.6 Luna",
        Decimal("0.20"),
        Decimal("0.02"),
        Decimal("1.20"),
        Decimal("0.25"),
    ),
    AIModelDefinition(
        "gpt-5.6-terra",
        "GPT-5.6 Terra",
        Decimal("2.00"),
        Decimal("0.20"),
        Decimal("12.00"),
        Decimal("2.50"),
        recommended=True,
    ),
    AIModelDefinition(
        "gpt-5.6-sol",
        "GPT-5.6 Sol",
        Decimal("5.00"),
        Decimal("0.50"),
        Decimal("30.00"),
        Decimal("6.25"),
    ),
    # Claude: cache reads at 0.1x (unless noted) and 5-minute cache writes at 1.25x the input rate.
    # The whole 1M-token context is billed at the standard rate, so no long-context
    # premium applies.
    AIModelDefinition(
        "claude-opus-5-5",
        "Claude Opus 5.5",
        Decimal("4.00"),
        Decimal("0.20"),
        Decimal("20.00"),
        Decimal("5.00"),
        long_context_threshold_tokens=1_000_000,
        long_context_input_multiplier=Decimal("1"),
        long_context_output_multiplier=Decimal("1"),
        provider="anthropic",
        pricing_version=ANTHROPIC_PRICING_VERSION,
        pricing_source=ANTHROPIC_PRICING_SOURCE,
    ),
    # Sonnet 5.5 reads its cache at $0.10, below the 0.1x of the other Claude models.
    AIModelDefinition(
        "claude-sonnet-5-5",
        "Claude Sonnet 5.5",
        Decimal("2.00"),
        Decimal("0.10"),
        Decimal("10.00"),
        Decimal("2.50"),
        long_context_threshold_tokens=1_000_000,
        long_context_input_multiplier=Decimal("1"),
        long_context_output_multiplier=Decimal("1"),
        provider="anthropic",
        pricing_version=ANTHROPIC_PRICING_VERSION,
        pricing_source=ANTHROPIC_PRICING_SOURCE,
    ),
    AIModelDefinition(
        "claude-sonnet-5",
        "Claude Sonnet 5",
        Decimal("2.00"),
        Decimal("0.20"),
        Decimal("10.00"),
        Decimal("2.50"),
        long_context_threshold_tokens=1_000_000,
        long_context_input_multiplier=Decimal("1"),
        long_context_output_multiplier=Decimal("1"),
        provider="anthropic",
        pricing_version=ANTHROPIC_PRICING_VERSION,
        pricing_source=ANTHROPIC_PRICING_SOURCE,
    ),
)
AI_MODEL_IDS: tuple[AIModel, ...] = tuple(item.id for item in AI_MODELS)
REASONING_EFFORTS: tuple[ReasoningEffort, ...] = ("low", "medium", "high")
_MODELS_BY_ID = {item.id: item for item in AI_MODELS}


class ExecutionCost(TypedDict):
    input_usd: str
    output_usd: str
    total_usd: str


def normalize_ai_model(value: str | None) -> AIModel:
    """Reject anything that is not a catalog model id.

    There is no alias: a family name like `gpt-5.6` names no price tier, and
    resolving one silently picked a tier nobody asked for.
    """
    if value not in _MODELS_BY_ID:
        raise ValueError(f"unsupported AI model: {value}")
    return cast(AIModel, value)


def normalize_reasoning_effort(value: str | None) -> ReasoningEffort:
    normalized = value or DEFAULT_REASONING_EFFORT
    if normalized not in REASONING_EFFORTS:
        raise ValueError(f"unsupported reasoning effort: {value}")
    return cast(ReasoningEffort, normalized)


def model_definition(model: str) -> AIModelDefinition:
    return _MODELS_BY_ID[normalize_ai_model(model)]


def provider_for_model(model: str | None) -> AIProviderName:
    """The provider that serves a catalog model; the model alone decides it."""
    return _MODELS_BY_ID[normalize_ai_model(model)].provider


def usd(value: Decimal) -> str:
    return format(value.quantize(Decimal("0.00000001"), rounding=ROUND_HALF_UP), "f")


def execution_cost(
    model: str,
    *,
    input_tokens: int,
    cached_input_tokens: int,
    cache_write_tokens: int | None,
    output_tokens: int,
) -> ExecutionCost | None:
    """What one call cost, or None when the usage cannot price it.

    Every input token is billed once, at one of three rates: ordinary input is
    `input_tokens - cached_input_tokens - cache_write_tokens`, and the other two are
    billed at the cached and cache-write rates. A model with a cache-write rate needs
    `cache_write_tokens` to be priced: when the provider did not report it, the cost
    is unknown, never computed as if no token had been written.
    """
    definition = model_definition(model)
    if definition.cache_write_per_million_usd is not None and cache_write_tokens is None:
        return None
    written = cache_write_tokens or 0
    ordinary = input_tokens - cached_input_tokens - written
    if min(input_tokens, cached_input_tokens, written, output_tokens, ordinary) < 0:
        raise ValueError("token counts are inconsistent")
    divisor = Decimal(1_000_000)
    long_context = input_tokens > definition.long_context_threshold_tokens
    input_multiplier = definition.long_context_input_multiplier if long_context else Decimal(1)
    output_multiplier = definition.long_context_output_multiplier if long_context else Decimal(1)
    input_cost = (
        (
            Decimal(ordinary) * definition.input_per_million_usd
            + Decimal(cached_input_tokens) * definition.cached_input_per_million_usd
            + Decimal(written) * (definition.cache_write_per_million_usd or Decimal(0))
        )
        * input_multiplier
        / divisor
    )
    output_cost = (
        Decimal(output_tokens) * definition.output_per_million_usd * output_multiplier / divisor
    )
    return {
        "input_usd": usd(input_cost),
        "output_usd": usd(output_cost),
        "total_usd": usd(input_cost + output_cost),
    }
