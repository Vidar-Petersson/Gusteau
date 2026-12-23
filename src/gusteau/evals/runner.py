"""Run the planner on the example weeks and keep what came out.

It calls the same ``make_plan`` as the weekly run, so the evals measure the planner
that is really used: same prompt, same checks, same number of rounds. A wrapper around
the model notes each answer, its time and its tokens on the way past.
"""

import json
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from typing import Any

from gusteau.evals.cases import Case
from gusteau.evals.results import Outcome, Round, Run, append_line, read_lines
from gusteau.llm import (
    ChatModel,
    LLMError,
    Message,
    Reply,
    StopReason,
    Tool,
    ToolArgumentsError,
    cost_usd,
    price_is_known,
)
from gusteau.planner import PlanContext, WeekPlan, check_plan
from gusteau.planner.agent import MAX_ROUNDS, MAX_TOKENS, SUBMIT_PLAN, PlanError, make_plan
from gusteau.planner.nutrition import energy_shortage
from gusteau.planner.prompt import SYSTEM, week_message

MAX_FAILURES_IN_A_ROW = 2
"""After this many calls that failed outright, stop: the key, the credit or the network
is the problem, and it will be for the next run too."""


def prompt_fingerprint(case: Case) -> str:
    """Identifies everything the model is told about ``case``."""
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

    A higher output limit only matters to an answer that was cut off by the old one, and
    the energy check only to a plan that it would have sent back.
    """
    if run.fingerprint != prompt_fingerprint(case):
        return False
    if run.outcome is Outcome.TRUNCATED:
        return run.max_tokens >= MAX_TOKENS
    if run.plan is None or run.energy_checked:
        return True
    return energy_shortage(run.plan, case.context()) is None


@dataclass
class _Recorder:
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


def _problems(reply: Reply, context: PlanContext, last: bool) -> tuple[str, ...]:
    """What the planner objected to in this answer; empty if it held an accepted plan.

    A plan that breaks no rule and is not the ``last`` answer was sent back for having too
    little food.
    """
    problems: list[str] = []
    for call in reply.message.tool_calls:
        try:
            plan = SUBMIT_PLAN.parse(call)
            found = check_plan(plan, context)
            if not found and not last and (shortage := energy_shortage(plan, context)):
                found = [shortage.message]
        except ToolArgumentsError as error:
            found = [str(error)]
        if not found:
            return ()
        problems += found
    return tuple(problems) or (f"No plan was submitted ({reply.stop}).",)


def run_case(model: ChatModel, case: Case, repeat: int, label: str) -> Run:
    """Plan one example week once. Raises LLMError if the model could not be reached."""
    context = case.context()
    recorder = _Recorder(model)
    plan: WeekPlan | None = None
    outcome = Outcome.ACCEPTED
    try:
        plan = make_plan(recorder, context, list(case.recent), report=lambda _: None).plan
    except PlanError:
        last = recorder.answers[-1][0].stop
        outcome = {
            StopReason.MAX_TOKENS: Outcome.TRUNCATED,
            StopReason.REFUSAL: Outcome.REFUSED,
        }.get(last, Outcome.REJECTED)
    rounds = tuple(
        Round(
            problems=_problems(reply, context, last=number == len(recorder.answers)),
            prompt_tokens=reply.usage.prompt_tokens,
            output_tokens=reply.usage.output_tokens,
            seconds=round(seconds, 1),
            cost_usd=cost_usd(model.backend, model.model, reply.usage),
        )
        for number, (reply, seconds) in enumerate(recorder.answers, start=1)
    )
    return Run(
        case=case.name,
        model=label,
        repeat=repeat,
        fingerprint=prompt_fingerprint(case),
        finished_at=datetime.now(UTC),
        max_tokens=MAX_TOKENS,
        energy_checked=True,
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
        if f"{prompt_fingerprint(case)}/{label}/{repeat}" not in done
    ]
    report(f"{label}: {len(todo)} plans to make, {len(cases) * repeats - len(todo)} already made.")
    if todo and not price_is_known(model.backend, model.model):
        report(
            f"Stopped: the price of {model.model} is unknown, so the spending limit cannot be "
            "kept. Add the price to src/gusteau/llm/pricing.py."
        )
        return False
    meter = _Recorder(model)  # counts what a run cost even if it fails halfway
    failures, missing = 0, 0
    for number, (case, repeat) in enumerate(todo, start=1):
        if meter.spent >= max_usd:
            report(f"Stopped: ${meter.spent:.2f} spent, and the limit is ${max_usd:.2f}.")
            return False
        try:
            run = run_case(meter, case, repeat, label)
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
