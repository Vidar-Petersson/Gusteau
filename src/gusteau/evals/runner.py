"""Run the planner on the example weeks and keep what came out.

It calls the same ``make_plan`` as the weekly run, so the evals measure the planner
that is really used: same prompt, same checks, same number of rounds. A wrapper around
the model notes each answer, its time and its tokens on the way past.
"""

import json
import re
from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from typing import Any

from gusteau.config import PlanStyle
from gusteau.evals.cases import Case
from gusteau.evals.meter import Meter, SpendingLimitError, price_problem
from gusteau.evals.results import Outcome, Round, Run, append_line, read_lines
from gusteau.llm import (
    ChatModel,
    LLMError,
    Reply,
    StopReason,
    ToolArgumentsError,
    cost_usd,
)
from gusteau.planner import PlanContext, WeekPlan, check_plan
from gusteau.planner.agent import (
    MAX_ROUNDS,
    MAX_TOKENS,
    SUBMIT_PLAN,
    PlanError,
    make_plan,
    read_plan,
)
from gusteau.planner.nutrition import energy_shortage
from gusteau.planner.prompt import SYSTEM, week_message
from gusteau.planner.steps import Attempt, make_plan_in_steps, prompt_text

MAX_FAILURES_IN_A_ROW = 2
"""After this many calls that failed outright, stop: the key, the credit or the network
is the problem, and it will be for the next run too."""

_FIXED_BY_CODE = re.compile(
    "makes .* portions, but|is not in the pantry list|is not an offer id|is sold .*, so give"
    "|^Two dishes are called"
)
"""Problems in saved runs, as they were worded before code corrected them (``tidy``)."""


def prompt_fingerprint(case: Case, style: PlanStyle = PlanStyle.WHOLE) -> str:
    """Identifies everything the model is told about ``case``."""
    if style is PlanStyle.STEPS:
        text = prompt_text(case.context(), list(case.recent))
        return sha256(text.encode()).hexdigest()[:12]
    parts = [
        SYSTEM,
        SUBMIT_PLAN.description,
        json.dumps(SUBMIT_PLAN.schema(), sort_keys=True),
        str(MAX_ROUNDS),
        week_message(case.context(), list(case.recent)),
    ]
    return sha256("\n".join(parts).encode()).hexdigest()[:12]


def is_current(run: Run, case: Case) -> bool:
    """False if the planner has changed in a way that could change how the run ended.

    A higher output limit only matters to an answer that was cut off by the old one, the
    energy check only to a plan that it would have sent back, and the corrections in code
    only to an answer that was sent back for nothing but what they correct.
    """
    if run.fingerprint != prompt_fingerprint(case, run.style):
        return False
    if run.style is PlanStyle.STEPS:
        return True
    if run.outcome is Outcome.TRUNCATED:
        return run.max_tokens >= MAX_TOKENS
    if not run.tidied and any(
        r.problems and all(_FIXED_BY_CODE.search(problem) for problem in r.problems)
        for r in run.rounds
    ):
        return False
    if run.plan is None or run.energy_checked:
        return True
    return energy_shortage(run.plan, case.context()) is None


def _review(reply: Reply, context: PlanContext, last: bool) -> Attempt:
    """What the planner objected to in this answer, and what it corrected first.

    There are no objections if the answer held an accepted plan. A plan that breaks no rule
    and is not the ``last`` answer was sent back for having too little food.
    """
    problems: list[str] = []
    fixes: list[str] = []
    for call in reply.message.tool_calls:
        try:
            plan, fixed = read_plan(call, context)
            fixes += fixed
            found = check_plan(plan, context)
            if not found and not last and (shortage := energy_shortage(plan, context)):
                found = [shortage.message]
        except ToolArgumentsError as error:
            found = [str(error)]
        if not found:
            return Attempt("", (), tuple(fixes))
        problems += found
    found = problems or [f"No plan was submitted ({reply.stop})."]
    return Attempt("", tuple(found), tuple(fixes))


def _submitted(reply: Reply) -> tuple[dict[str, Any], ...]:
    calls = tuple(call.arguments for call in reply.message.tool_calls)
    return calls or (({"text": reply.message.text},) if reply.message.text else ())


def _round(attempt: Attempt, reply: Reply, seconds: float, model: ChatModel) -> Round:
    return Round(
        step=attempt.step,
        problems=attempt.problems,
        fixes=attempt.fixes,
        submitted=_submitted(reply) if attempt.problems else (),
        prompt_tokens=reply.usage.prompt_tokens,
        output_tokens=reply.usage.output_tokens,
        seconds=round(seconds, 1),
        cost_usd=cost_usd(model.backend, model.model, reply.usage),
    )


def _quiet(_: str) -> None:
    """No progress is shown for a week in one answer, which has little to show."""


def run_case(
    model: ChatModel,
    case: Case,
    repeat: int,
    label: str,
    style: PlanStyle = PlanStyle.WHOLE,
    report: Callable[[str], None] = _quiet,
) -> Run:
    """Plan one example week once. ``report`` gets a line per answer if it is done in steps.

    Raises LLMError if the model could not be reached, and passes on a SpendingLimitError.
    """
    context, recent = case.context(), list(case.recent)
    recorder = Meter(model)
    attempts: list[Attempt] = []
    plan: WeekPlan | None = None
    outcome = Outcome.ACCEPTED
    try:
        if style is PlanStyle.STEPS:
            plan = make_plan_in_steps(recorder, context, recent, report, attempts).plan
        else:
            plan = make_plan(recorder, context, recent, _quiet).plan
    except PlanError:
        last = recorder.answers[-1][0].stop
        outcome = {
            StopReason.MAX_TOKENS: Outcome.TRUNCATED,
            StopReason.REFUSAL: Outcome.REFUSED,
        }.get(last, Outcome.REJECTED)
    if style is PlanStyle.WHOLE:
        last_answer = len(recorder.answers)
        attempts = [
            _review(reply, context, last=number == last_answer)
            for number, (reply, _) in enumerate(recorder.answers, start=1)
        ]
    rounds = tuple(
        _round(attempt, reply, seconds, model)
        for attempt, (reply, seconds) in zip(attempts, recorder.answers, strict=True)
    )
    return Run(
        case=case.name,
        model=label,
        repeat=repeat,
        fingerprint=prompt_fingerprint(case, style),
        style=style,
        finished_at=datetime.now(UTC),
        max_tokens=MAX_TOKENS,
        energy_checked=True,
        tidied=True,
        outcome=outcome,
        rounds=rounds,
        plan=plan,
    )


def _summary(run: Run) -> str:
    rounds = f"{len(run.rounds)} round{'s' if len(run.rounds) > 1 else ''}"
    cost = "price unknown" if run.cost_usd is None else f"${run.cost_usd:.4f}"
    return f"{run.outcome} in {rounds}, {run.seconds:.0f} s, {cost}"


def run_cases(
    model: ChatModel,
    label: str,
    cases: list[Case],
    repeats: int,
    path: Path,
    max_usd: Decimal,
    report: Callable[[str], None],
    style: PlanStyle = PlanStyle.WHOLE,
) -> bool:
    """Plan every week ``repeats`` times, saving each run in ``path`` as it finishes.

    Runs already in the file are not made again, so an interrupted eval carries on where
    it stopped. Every week is planned once before any is planned twice, so what is there
    after an interruption still covers all weeks. True if no run is missing at the end.
    """
    names = {case.name: case for case in cases}
    done = {
        run.key
        for run in read_lines(path, Run)
        if run.case in names and is_current(run, names[run.case])
    }
    todo = [
        (case, repeat)
        for repeat in range(1, repeats + 1)
        for case in cases
        if f"{prompt_fingerprint(case, style)}/{label}/{repeat}" not in done
    ]
    report(f"{label}: {len(todo)} plans to make, {len(cases) * repeats - len(todo)} already made.")
    if todo and (problem := price_problem(model)):
        report(problem)
        return False
    meter = Meter(model, max_usd)  # counts what a run cost even if it fails halfway
    failures, missing = 0, 0
    for number, (case, repeat) in enumerate(todo, start=1):
        try:
            run = run_case(meter, case, repeat, label, style, report)
        except SpendingLimitError as error:
            report(f"Stopped: {error}")
            return False
        except LLMError as error:
            report(f"[{number}/{len(todo)}] {case.name} #{repeat}: not counted. {error}")
            failures, missing = failures + 1, missing + 1
            if failures == MAX_FAILURES_IN_A_ROW:
                report("Stopped: the model cannot be reached. Run the command again to go on.")
                return False
            continue
        failures = 0
        append_line(path, run)
        report(f"[{number}/{len(todo)}] {case.name} #{repeat}: {_summary(run)}")
    report(
        f"Done, ${meter.spent:.4f} spent." + (f" {missing} runs are missing." if missing else "")
    )
    return missing == 0
