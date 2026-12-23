"""A person's scores for some of the plans, to compare the judge's with.

The person answers the judge's questions about the text the judge reads. They are not
told which model made a plan or what the judge thought of it, since either could sway
them. A grade belongs to a plan and not to a version of the judge's instructions, so the
same grades can test a judge whose instructions have been improved.
"""

from collections import Counter
from hashlib import sha256
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from gusteau.evals.judge import Question
from gusteau.evals.results import Run


class Grade(BaseModel):
    """A person's scores for one plan."""

    model_config = ConfigDict(frozen=True)

    run: str
    """The ``id`` of the run whose plan was scored."""
    scores: dict[Question, Annotated[int, Field(ge=1, le=5)]]


def _shuffled(run: Run) -> str:
    """Sorts runs in an order that looks random but is the same every time."""
    return sha256(run.id.encode()).hexdigest()


def plans_to_grade(runs: list[Run], graded: set[str], count: int) -> list[Run]:
    """The plans left to score for ``count`` in all, spread over weeks and models.

    Each step takes a plan from the week and model with the fewest scored so far.
    """
    plans = sorted((run for run in runs if run.plan is not None), key=_shuffled)
    taken = Counter((run.case, run.model) for run in plans if run.id in graded)
    left = [run for run in plans if run.id not in graded]
    chosen: list[Run] = []
    while left and taken.total() < count:
        run = min(left, key=lambda run: taken[run.case, run.model])
        left.remove(run)
        taken[run.case, run.model] += 1
        chosen.append(run)
    return chosen
