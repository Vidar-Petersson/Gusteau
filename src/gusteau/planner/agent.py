"""The planning loop: ask for a plan, check it, send the problems back, repeat.

The model has one tool, ``submit_plan``. Newer Claude models cannot be forced to call a
particular tool, so a model that answers in text is reminded to call it. Code first
corrects small slips (see ``tidy``). A plan that still has problems goes back as an error
result listing them all, and the model tries again, for at most ``MAX_ROUNDS`` rounds.

A plan with far too little food for the energy goal goes back too, but that rule is
softer. The numbers behind it are rough, so the model gets ``MAX_ENERGY_REMINDERS``
reminders and then the plan with the most food is accepted anyway: a thin week is better
than no plan.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from gusteau.llm import (
    ChatModel,
    LLMError,
    Message,
    Reply,
    StopReason,
    Tool,
    ToolArgumentsError,
    ToolCall,
    ToolResult,
    UserMessage,
    cost_usd,
)
from gusteau.offers.models import Offer
from gusteau.planner.catalogue import Catalogue
from gusteau.planner.check import PlanContext, check_plan
from gusteau.planner.nutrition import energy_shortage
from gusteau.planner.plan import WeekPlan
from gusteau.planner.prompt import SYSTEM, week_message
from gusteau.planner.tidy import tidy_plan
from gusteau.preferences import Preferences, Weekday

SUBMIT_PLAN = Tool(
    name="submit_plan",
    description=(
        "Hand in the whole week: every dish, when it is cooked, the meals it is eaten at, "
        "its ingredients and steps. Code checks the plan and either accepts it or returns "
        "a list of problems; then fix them all and call submit_plan again with the whole "
        "plan."
    ),
    arguments=WeekPlan,
)

MAX_ROUNDS = 5
MAX_ENERGY_REMINDERS = 2
MAX_TOKENS = 32_000
"""A week with recipes is some 3,000 tokens; the rest is room to think. Haiku often
thinks for more than 10,000, and with 16,000 in all one answer in four was cut off."""

_REMINDER = "Call submit_plan with the whole plan. Do not answer in text."


class PlanError(RuntimeError):
    """The model did not produce an acceptable plan. The message is for people."""


@dataclass(frozen=True)
class PlanResult:
    plan: WeekPlan
    source: str
    """The model that wrote it, e.g. "claude:claude-haiku-5-5"."""
    rounds: int


def describe(model: ChatModel, reply: Reply) -> str:
    """One answer in a line of progress output."""
    cost = cost_usd(model.backend, model.model, reply.usage)
    return (
        f"{model.backend}:{model.model} answered ({reply.stop}), "
        f"{reply.usage.prompt_tokens:,} tokens in, {reply.usage.output_tokens:,} out"
        + (f", ${cost:.4f}" if cost is not None else "")
    )


def default_start(today: date, preferences: Preferences) -> date:
    """The next batch-cooking day after today, or tomorrow if there is none."""
    weekdays = list(Weekday)
    for days in range(1, 8):
        day = today + timedelta(days=days)
        if weekdays[day.weekday()] in preferences.cooking_days:
            return day
    return today + timedelta(days=1)


def used_offers(plan: WeekPlan, catalogue: Catalogue) -> dict[str, Offer]:
    """The offers the plan uses, by id, in catalogue order."""
    used = {i.source.strip().casefold() for dish in plan.dishes for i in dish.ingredients}
    return {offer_id: o for offer_id, o in catalogue.offers.items() if offer_id in used}


def read_plan(call: ToolCall, context: PlanContext) -> tuple[WeekPlan, tuple[str, ...]]:
    """The submitted plan with its small slips corrected, and what was corrected.

    Raises ToolArgumentsError if the arguments are not a plan.
    """
    return tidy_plan(SUBMIT_PLAN.parse(call), context)


def _answer(
    call: ToolCall, context: PlanContext, report: Callable[[str], None]
) -> tuple[WeekPlan | None, ToolResult, str]:
    """The plan if ``call`` holds an acceptable one, the result for the model, and a note."""
    if call.name != SUBMIT_PLAN.name:
        message = f"There is no tool called {call.name}; the only tool is submit_plan."
        return None, ToolResult(call.id, call.name, message, is_error=True), "unknown tool"
    try:
        plan, fixes = read_plan(call, context)
    except ToolArgumentsError as error:
        return None, ToolResult(call.id, call.name, str(error), is_error=True), "invalid"
    for fix in fixes:
        report(f"  Corrected by code: {fix}")
    if problems := check_plan(plan, context):
        message = "The plan has these problems. Fix all of them and call submit_plan again " + (
            "with the whole plan:\n" + "\n".join(f"- {problem}" for problem in problems)
        )
        count = f"{len(problems)} problem{'s' if len(problems) > 1 else ''}"
        return None, ToolResult(call.id, call.name, message, is_error=True), count
    return plan, ToolResult(call.id, call.name, "Accepted."), "accepted"


def _most_food(thin: list[tuple[Decimal, PlanResult]]) -> PlanResult:
    return max(thin, key=lambda found: found[0])[1]


def make_plan(
    model: ChatModel,
    context: PlanContext,
    recent: list[str],
    report: Callable[[str], None],
) -> PlanResult:
    """Ask ``model`` for a week's plan until one passes every check. Raises PlanError."""
    thin: list[tuple[Decimal, PlanResult]] = []
    try:
        return _ask(model, context, recent, report, thin)
    except (PlanError, LLMError) as error:
        if not thin:
            raise
        best = _most_food(thin)
        report(f"Keeping the plan from round {best.rounds}. {error}")
        return best


def _ask(
    model: ChatModel,
    context: PlanContext,
    recent: list[str],
    report: Callable[[str], None],
    thin: list[tuple[Decimal, PlanResult]],
) -> PlanResult:
    """The rounds of ``make_plan``. Plans that only lack food go in ``thin``, with their kcal."""
    messages: list[Message] = [UserMessage(week_message(context, recent))]
    source = f"{model.backend}:{model.model}"
    last_problems = ""
    for round_ in range(1, MAX_ROUNDS + 1):
        reply = model.complete(
            system=SYSTEM, messages=messages, tools=[SUBMIT_PLAN], max_tokens=MAX_TOKENS
        )
        report(f"Round {round_}: {describe(model, reply)}")
        messages.append(reply.message)
        if reply.stop is StopReason.MAX_TOKENS:
            raise PlanError(
                f"The model ran out of room ({MAX_TOKENS:,} output tokens) before the plan "
                "was complete. Try another model, or fewer meals in the preferences."
            )
        if reply.stop is StopReason.REFUSAL:
            raise PlanError("The model declined to make a plan.")
        if not reply.message.tool_calls:
            report("  It answered in text; reminding it to call submit_plan.")
            messages.append(UserMessage(_REMINDER))
            continue
        results: list[ToolResult] = []
        for call in reply.message.tool_calls:
            plan, result, note = _answer(call, context, report)
            if plan is not None and (shortage := energy_shortage(plan, context)):
                thin.append((shortage.kcal, PlanResult(plan, source, round_)))
                if len(thin) > MAX_ENERGY_REMINDERS:
                    best = _most_food(thin)
                    report(f"  {call.name}: too little food; keeping round {best.rounds}'s plan")
                    return best
                result = ToolResult(call.id, call.name, shortage.message, is_error=True)
                plan, note = None, "too little food"
            report(f"  {call.name}: {note}")
            if plan is not None:
                return PlanResult(plan, source, round_)
            results.append(result)
            last_problems = result.content
        messages.append(UserMessage(tool_results=tuple(results)))
    raise PlanError(
        f"No acceptable plan after {MAX_ROUNDS} rounds."
        + (f" The last answer was rejected with:\n{last_problems}" if last_problems else "")
    )
