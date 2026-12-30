"""What one eval run produced, kept as one JSON line per run.

A line holds the plan itself and what each round used, not scores. Scores are worked
out when a report is made, so a better metric or a corrected price needs no new, paid
runs. The files live in the data directory, which git ignores.
"""

from collections.abc import Iterator
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict

from gusteau.config import PlanStyle
from gusteau.planner import WeekPlan


class Outcome(StrEnum):
    """How a run ended. A model that could not be reached is not an outcome: the run is
    left out and can be made again."""

    ACCEPTED = "accepted"
    REJECTED = "rejected"
    """No plan passed the checks within the planner's rounds."""
    TRUNCATED = "truncated"
    """The answer did not fit in the planner's output limit."""
    REFUSED = "refused"


class Round(BaseModel):
    """One answer from the model."""

    model_config = ConfigDict(frozen=True)

    step: str = ""
    """What was asked for, if the week was planned in steps."""
    problems: tuple[str, ...]
    """What was wrong with it, as the planner told the model. Empty if it was accepted."""
    fixes: tuple[str, ...] = ()
    """Small slips that code corrected before it looked for problems."""
    submitted: tuple[dict[str, Any], ...] = ()
    """What the model handed in, as it wrote it, if that was sent back. Without it nobody can
    see afterwards what a weak model struggles with."""
    prompt_tokens: int
    output_tokens: int
    seconds: float
    cost_usd: Decimal | None
    """None if the model's price is unknown."""


class Run(BaseModel):
    """One example week planned once by one model."""

    model_config = ConfigDict(frozen=True)

    case: str
    model: str
    """Backend, model and any effort setting, e.g. "claude:claude-haiku-5-5"."""
    repeat: int
    """1 for the first run of this week by this model, then 2, 3..."""
    fingerprint: str
    """Identifies the exact prompt. Runs of an older prompt or week are left out."""
    finished_at: datetime
    outcome: Outcome
    max_tokens: int = 16_000
    """The planner's output limit. The default is what it was before it was saved here."""
    energy_checked: bool = False
    """Whether the planner compared the plan with the energy goal. It did not at first."""
    style: PlanStyle = PlanStyle.WHOLE
    tidied: bool = False
    """Whether code corrected small slips. It did not at first."""
    rounds: tuple[Round, ...]
    plan: WeekPlan | None

    @property
    def key(self) -> str:
        return f"{self.fingerprint}/{self.model}/{self.repeat}"

    @property
    def id(self) -> str:
        """Unlike ``key``, another one if the run is made again, since the plan is another."""
        return f"{self.key}/{self.finished_at:%Y%m%dT%H%M%S}"

    @property
    def seconds(self) -> float:
        return sum(r.seconds for r in self.rounds)

    @property
    def cost_usd(self) -> Decimal | None:
        costs = [r.cost_usd for r in self.rounds if r.cost_usd is not None]
        return sum(costs, Decimal(0)) if len(costs) == len(self.rounds) else None


def append_line(path: Path, item: BaseModel) -> None:
    """Add one result to a JSON Lines file, creating it if needed."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as file:
        file.write(item.model_dump_json() + "\n")


def read_lines[M: BaseModel](path: Path, model: type[M]) -> Iterator[M]:
    """Every result in a JSON Lines file; none if there is no file."""
    if path.exists():
        with path.open(encoding="utf-8") as file:
            for line in file:
                if line.strip():
                    yield model.model_validate_json(line)
