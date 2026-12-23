"""What a model call costs, computed from its token counts.

Prices are US dollars per million tokens, copied from Anthropic's price list on
2026-12-23 (https://platform.claude.com/docs/en/about-claude/pricing). Check that page
when adding a model. A local model costs nothing per call.
"""

from dataclasses import dataclass
from decimal import Decimal

from gusteau.llm.types import Usage

_MILLION = Decimal(1_000_000)


@dataclass(frozen=True, slots=True)
class Price:
    """US dollars per million tokens of each kind."""

    input: Decimal
    output: Decimal
    cache_read: Decimal
    cache_write: Decimal
    """Writes to the default five-minute cache."""

    def cost(self, usage: Usage) -> Decimal:
        total = (
            usage.input_tokens * self.input
            + usage.output_tokens * self.output
            + usage.cache_read_tokens * self.cache_read
            + usage.cache_write_tokens * self.cache_write
        )
        return total / _MILLION


def _price(input: str, cache_write: str, cache_read: str, output: str) -> Price:
    """Arguments in the column order of Anthropic's price table."""
    return Price(
        input=Decimal(input),
        output=Decimal(output),
        cache_read=Decimal(cache_read),
        cache_write=Decimal(cache_write),
    )


@dataclass(frozen=True, slots=True)
class _ModelPrices:
    standard: Price
    long_prompt: Price | None = None
    """Haiku 5.5 charges more for every token of a call whose prompt (cached parts
    included) is over ``_LONG_PROMPT`` tokens."""


_LONG_PROMPT = 100_000

CLAUDE_PRICES: dict[str, _ModelPrices] = {
    "claude-haiku-5-5": _ModelPrices(
        standard=_price("0.10", "0.125", "0.01", "0.50"),
        long_prompt=_price("0.50", "0.625", "0.05", "2.50"),
    ),
    "claude-sonnet-5-5": _ModelPrices(_price("2", "2.50", "0.10", "10")),
    "claude-sonnet-5-6": _ModelPrices(_price("2", "2.50", "0.10", "10")),
    "claude-opus-5-5": _ModelPrices(_price("4", "5", "0.20", "20")),
    "claude-opus-5-6": _ModelPrices(_price("4", "5", "0.20", "20")),
}

FREE_BACKENDS = frozenset({"ollama", "fake"})


def cost_usd(backend: str, model: str, usage: Usage) -> Decimal | None:
    """The call's cost in US dollars, or None if the model's price is unknown."""
    if backend in FREE_BACKENDS:
        return Decimal(0)
    prices = CLAUDE_PRICES.get(model) if backend == "claude" else None
    if prices is None:
        return None
    if prices.long_prompt is not None and usage.prompt_tokens > _LONG_PROMPT:
        return prices.long_prompt.cost(usage)
    return prices.standard.cost(usage)


def price_is_known(backend: str, model: str) -> bool:
    """Whether ``cost_usd`` can tell what a call costs. If not, no spending limit holds."""
    return cost_usd(backend, model, Usage(0, 0)) is not None
