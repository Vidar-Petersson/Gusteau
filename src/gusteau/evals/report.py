"""The comparison of models as Markdown tables, ready for the README.

Every average is over weeks first and then over runs, so a week that was planned more
often does not count for more. The margin after ± shows how much an average would move
if the same weeks were run again; a difference between two models that is smaller than
their margins may be chance.
"""

from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from decimal import Decimal
from math import sqrt

from gusteau.evals.cases import Case
from gusteau.evals.foods import FoodTable
from gusteau.evals.judge import Review
from gusteau.evals.measures import Measures, measure
from gusteau.evals.results import Outcome, Run

_Z = 1.96
"""Standard errors in a 95 % interval."""


@dataclass(frozen=True, slots=True)
class Estimate:
    mean: float
    margin: float | None
    """Half of an approximate 95 % interval, or None when no week was run twice."""

    def text(self, places: int = 0) -> str:
        margin = "" if self.margin is None else f" ± {self.margin:.{places}f}"
        return f"{self.mean:.{places}f}{margin}"


def estimate(by_week: Iterable[Sequence[float]]) -> Estimate | None:
    """The mean over weeks, with the noise measured between runs of the same week."""
    weeks = [week for week in by_week if week]
    if not weeks:
        return None
    means = [sum(week) / len(week) for week in weeks]
    mean = sum(means) / len(means)
    freedom = sum(len(week) - 1 for week in weeks)
    if not freedom:
        return Estimate(mean, None)
    squares = sum((x - m) ** 2 for week, m in zip(weeks, means, strict=True) for x in week)
    error = sqrt(squares / freedom * sum(1 / len(week) for week in weeks)) / len(weeks)
    return Estimate(mean, _Z * error)


def share_interval(hits: int, total: int) -> tuple[float, float]:
    """The 95 % Wilson interval of a share, which also works near 0 and 100 %."""
    if not total:
        return 0.0, 1.0
    p, z2 = hits / total, _Z * _Z
    middle = (p + z2 / (2 * total)) / (1 + z2 / total)
    half = _Z / (1 + z2 / total) * sqrt(p * (1 - p) / total + z2 / (4 * total * total))
    return max(0.0, middle - half), min(1.0, middle + half)


def _share(hits: int, total: int) -> str:
    low, high = share_interval(hits, total)
    return f"{hits}/{total} ({low:.0%} to {high:.0%})"


def _table(head: list[str], rows: list[list[str]]) -> str:
    lines = [head, ["---"] * len(head), *rows]
    return "\n".join("| " + " | ".join(line) + " |" for line in lines)


@dataclass(frozen=True)
class _Measured:
    run: Run
    measures: Measures


def _by_week(items: list[_Measured], value: Callable[[Measures], Decimal | int]) -> str:
    weeks: dict[str, list[float]] = defaultdict(list)
    for item in items:
        weeks[item.run.case].append(float(value(item.measures)))
    found = estimate(weeks.values())
    return found.text() if found else "-"


def _run_average(runs: list[Run], value: Callable[[Run], float], places: int) -> str:
    weeks: dict[str, list[float]] = defaultdict(list)
    for run in runs:
        weeks[run.case].append(value(run))
    found = estimate(weeks.values())
    return found.text(places) if found else "-"


def _reliability(models: dict[str, list[Run]]) -> str:
    rows: list[list[str]] = []
    for model, runs in models.items():
        accepted = sum(run.outcome is Outcome.ACCEPTED for run in runs)
        first = sum(run.outcome is Outcome.ACCEPTED and len(run.rounds) == 1 for run in runs)
        costs = [run.cost_usd for run in runs]
        cost = (
            "unknown"
            if None in costs
            else "$" + _run_average(runs, lambda run: float(run.cost_usd or 0), 4)
        )
        rows.append(
            [
                f"`{model}`",
                str(len({run.case for run in runs})),
                _share(accepted, len(runs)),
                _share(first, len(runs)),
                _run_average(runs, lambda run: len(run.rounds[0].problems), 1),
                _run_average(runs, lambda run: run.seconds, 0),
                cost,
            ]
        )
    head = ["Model", "Weeks", "Accepted", "Accepted at once", "Rule breaks in first answer"]
    return _table([*head, "Seconds", "API cost per plan"], rows)


def _food(models: dict[str, list[_Measured]]) -> str:
    rows = [
        [
            f"`{model}`",
            str(len(items)),
            _by_week(items, lambda m: m.kronor),
            _by_week(items, lambda m: m.kcal),
            _by_week(items, lambda m: m.protein),
            _by_week(items, lambda m: m.dishes),
            _by_week(items, lambda m: m.offers),
            _by_week(items, lambda m: m.recognised * 100) + " %",
        ]
        for model, items in models.items()
    ]
    head = ["Model", "Plans", "kr/person/day", "kcal/person/day", "Protein g/person/day"]
    return _table([*head, "Dishes", "Offers used", "Ingredients recognised"], rows)


_QUESTIONS = ("appeal", "recipes", "storage", "wishes")


def _score(review: Review, question: str) -> int:
    scores = review.scores
    return {
        "appeal": scores.appeal,
        "recipes": scores.recipes,
        "storage": scores.storage,
        "wishes": scores.wishes,
    }[question].score


def _judge(judge: str, models: dict[str, list[Run]], reviews: list[Review]) -> str:
    normal = {r.run: r for r in reviews if not r.control}
    rows: list[list[str]] = []
    for model, runs in models.items():
        judged = [run for run in runs if run.key in normal]
        if judged:
            scores = [
                _run_average(judged, lambda run, q=q: _score(normal[run.key], q), 1)
                for q in _QUESTIONS
            ]
            rows.append([f"`{model}`", str(len(judged)), *scores])
    controls = [(normal[r.run], r) for r in reviews if r.control and r.run in normal]
    lower = sum(_score(swapped, "recipes") < _score(r, "recipes") for r, swapped in controls)
    text = _table(["Model", "Plans", *(q.capitalize() for q in _QUESTIONS)], rows)
    note = f"Scores from 1 to 5 by `{judge}`. They have not been compared with a person's."
    if controls:
        note += (
            f" As a test, {len(controls)} plans were also shown with their recipe steps "
            f"swapped between dishes; the recipe score fell for {lower} of them."
        )
    return f"{text}\n\n{note}"


def _weeks(models: dict[str, list[Run]], measured: dict[str, list[_Measured]]) -> str:
    rows: list[list[str]] = []
    for case in sorted({run.case for runs in models.values() for run in runs}):
        for model, all_runs in models.items():
            if not (runs := [run for run in all_runs if run.case == case]):
                continue
            items = [item for item in measured[model] if item.run.case == case]
            accepted = sum(run.outcome is Outcome.ACCEPTED for run in runs)
            rows.append(
                [
                    case,
                    f"`{model}`",
                    f"{accepted}/{len(runs)}",
                    _by_week(items, lambda m: m.kronor),
                    _by_week(items, lambda m: m.kcal),
                    _by_week(items, lambda m: m.protein),
                    _by_week(items, lambda m: m.dishes),
                ]
            )
    head = ["Week", "Model", "Accepted", "kr/person/day", "kcal/person/day"]
    return _table([*head, "Protein g/person/day", "Dishes"], rows)


def make_report(
    runs: list[Run], reviews: list[Review], cases: dict[str, Case], foods: FoodTable
) -> str:
    """Every table, as Markdown. ``runs`` and ``reviews`` must be of the current prompt."""
    models: dict[str, list[Run]] = defaultdict(list)
    for run in sorted(runs, key=lambda run: run.model):
        models[run.model].append(run)
    contexts = {name: case.context() for name, case in cases.items()}
    measured = {
        model: [
            _Measured(run, measure(run.plan, contexts[run.case], foods))
            for run in model_runs
            if run.plan is not None
        ]
        for model, model_runs in models.items()
    }
    parts = ["### Following the rules", _reliability(models)]
    parts += ["### The food (accepted plans only)", _food(measured)]
    if len({frozenset(item.run.case for item in items) for items in measured.values()}) > 1:
        parts.append(
            "The models do not have accepted plans for the same weeks, so these averages are "
            "not comparable. Compare week by week in the last table, or choose common weeks "
            "with `--case`."
        )
    by_judge: dict[str, list[Review]] = defaultdict(list)
    for review in reviews:
        by_judge[review.judge].append(review)
    if by_judge:
        parts.append("### The judge's opinion (accepted plans only)")
        parts += [_judge(judge, models, by_judge[judge]) for judge in sorted(by_judge)]
    parts += ["### Week by week", _weeks(models, measured)]
    return "\n\n".join(parts)
