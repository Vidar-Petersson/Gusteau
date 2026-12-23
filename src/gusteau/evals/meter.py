"""Keeps count of what an eval has cost, so that its spending limit holds."""

import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from gusteau.llm import ChatModel, Message, Reply, Tool, cost_usd, price_is_known


def price_problem(model: ChatModel) -> str | None:
    """Why ``model`` cannot be run with a spending limit, or None if it can."""
    if price_is_known(model.backend, model.model):
        return None
    return (
        f"Stopped: the price of {model.model} is unknown, so the spending limit cannot be "
        "kept. Add the price to src/gusteau/llm/pricing.py."
    )


@dataclass
class Meter:
    """A ``ChatModel`` that notes every answer of the model it wraps."""

    inner: ChatModel
    answers: list[tuple[Reply, float]] = field(default_factory=list[tuple[Reply, float]])

    @property
    def backend(self) -> str:
        return self.inner.backend

    @property
    def model(self) -> str:
        return self.inner.model

    @property
    def spent(self) -> Decimal:
        costs = (cost_usd(self.backend, self.model, reply.usage) for reply, _ in self.answers)
        return sum((cost for cost in costs if cost is not None), Decimal(0))

    def complete(
        self,
        *,
        system: str,
        messages: Sequence[Message],
        tools: Sequence[Tool[Any]] = (),
        max_tokens: int = 16_000,
    ) -> Reply:
        started = time.perf_counter()
        reply = self.inner.complete(
            system=system, messages=messages, tools=tools, max_tokens=max_tokens
        )
        self.answers.append((reply, time.perf_counter() - started))
        return reply
