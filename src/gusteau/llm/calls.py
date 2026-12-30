"""A record of every model call: tokens, time and cost, kept in SQLite.

``LoggedModel`` wraps any ``ChatModel``, so backends stay unaware of the log. The record
answers questions such as "what does a weekly plan cost?" and gives the evals their
numbers for Claude against a local model.
"""

import sqlite3
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel

from gusteau.llm.model import ChatModel, LLMError
from gusteau.llm.pricing import cost_usd
from gusteau.llm.tools import Tool
from gusteau.llm.types import Message, Reply


def _now() -> datetime:
    return datetime.now(UTC)


class LoggedModel:
    """A ``ChatModel`` that records each call of the model it wraps in ``llm_call``."""

    def __init__(
        self,
        inner: ChatModel,
        conn: sqlite3.Connection,
        purpose: str,
        clock: Callable[[], datetime] = _now,
    ) -> None:
        self.inner = inner
        self.conn = conn
        self.purpose = purpose
        """What the calls are for, e.g. "plan" or "demo"."""
        self.clock = clock

    @property
    def backend(self) -> str:
        return self.inner.backend

    @property
    def model(self) -> str:
        return self.inner.model

    def complete(
        self,
        *,
        system: str,
        messages: Sequence[Message],
        tools: Sequence[Tool[Any]] = (),
        max_tokens: int = 16_000,
        answer: type[BaseModel] | None = None,
    ) -> Reply:
        started_at = self.clock()
        start = time.perf_counter()
        try:
            reply = self.inner.complete(
                system=system, messages=messages, tools=tools, max_tokens=max_tokens, answer=answer
            )
        except LLMError as error:
            self._record(started_at, start, reply=None, error=str(error))
            raise
        self._record(started_at, start, reply=reply, error=None)
        return reply

    def _record(
        self, started_at: datetime, start: float, reply: Reply | None, error: str | None
    ) -> None:
        duration_ms = round((time.perf_counter() - start) * 1000)
        usage = reply.usage if reply else None
        cost = cost_usd(self.backend, self.model, usage) if usage else None
        with self.conn:
            self.conn.execute(
                "INSERT INTO llm_call (started_at, backend, model, purpose, stop_reason,"
                " input_tokens, output_tokens, cache_read_tokens, cache_write_tokens,"
                " duration_ms, cost_usd, error)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    started_at.isoformat(timespec="seconds"),
                    self.backend,
                    self.model,
                    self.purpose,
                    reply.stop if reply else None,
                    usage.input_tokens if usage else 0,
                    usage.output_tokens if usage else 0,
                    usage.cache_read_tokens if usage else 0,
                    usage.cache_write_tokens if usage else 0,
                    duration_ms,
                    str(cost) if cost is not None else None,
                    error,
                ),
            )


@dataclass(frozen=True, slots=True)
class UsageSummary:
    """Totals for one backend and model."""

    backend: str
    model: str
    calls: int
    failed: int
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    cache_write_tokens: int
    seconds: float
    cost_usd: Decimal | None
    """None when some call's price was unknown."""


def usage_summary(conn: sqlite3.Connection, since: datetime) -> list[UsageSummary]:
    """Calls since ``since``, totalled per backend and model, most expensive first."""
    rows = conn.execute(
        "SELECT * FROM llm_call WHERE started_at >= ? ORDER BY backend, model",
        (since.isoformat(timespec="seconds"),),
    ).fetchall()
    groups: dict[tuple[str, str], list[sqlite3.Row]] = {}
    for row in rows:
        groups.setdefault((row["backend"], row["model"]), []).append(row)

    summaries: list[UsageSummary] = []
    for (backend, model), calls in groups.items():
        costs = [row["cost_usd"] for row in calls if row["error"] is None]
        summaries.append(
            UsageSummary(
                backend=backend,
                model=model,
                calls=len(calls),
                failed=sum(row["error"] is not None for row in calls),
                input_tokens=sum(row["input_tokens"] for row in calls),
                output_tokens=sum(row["output_tokens"] for row in calls),
                cache_read_tokens=sum(row["cache_read_tokens"] for row in calls),
                cache_write_tokens=sum(row["cache_write_tokens"] for row in calls),
                seconds=sum(row["duration_ms"] for row in calls) / 1000,
                cost_usd=None
                if None in costs
                else sum((Decimal(cost) for cost in costs), Decimal(0)),
            )
        )
    return sorted(summaries, key=lambda s: s.cost_usd or Decimal(0), reverse=True)
