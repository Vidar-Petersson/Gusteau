"""Keeps count of what an eval has cost and stops it at the spending limit."""

import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from pydantic import BaseModel

from gusteau.llm import ChatModel, Message, Reply, Tool, cost_usd, price_is_known


class SpendingLimitError(Exception):
    """The spending limit is reached, so the model was not called.

    Not an ``LLMError``. The planner settles for a plan with too little food when the model
    fails, and an eval must not count a plan that only the limit kept from being improved.
    """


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
    """A ``ChatModel`` that notes every answer of the model it wraps.

    With ``max_usd``, it raises SpendingLimitError instead of calling the model once that
    much is spent. What a call costs is known only afterwards, so the last one may go over.
    """

    inner: ChatModel
    max_usd: Decimal | None = None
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
        answer: type[BaseModel] | None = None,
    ) -> Reply:
        if self.max_usd is not None and (spent := self.spent) >= self.max_usd:
            raise SpendingLimitError(f"${spent:.2f} spent, and the limit is ${self.max_usd:.2f}.")
        started = time.perf_counter()
        reply = self.inner.complete(
            system=system, messages=messages, tools=tools, max_tokens=max_tokens, answer=answer
        )
        self.answers.append((reply, time.perf_counter() - started))
        return reply
