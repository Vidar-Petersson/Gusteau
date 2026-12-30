"""Which way to plan: the whole week in one answer, or one part at a time."""

from collections.abc import Callable

from gusteau.config import Backend, PlanStyle
from gusteau.llm import ChatModel
from gusteau.planner.agent import PlanResult, make_plan
from gusteau.planner.check import PlanContext
from gusteau.planner.steps import make_plan_in_steps


def style_for(model: ChatModel, wanted: PlanStyle | None) -> PlanStyle:
    """``wanted``, or what suits the model: a local one plans in steps, Claude does not."""
    if wanted:
        return wanted
    return PlanStyle.STEPS if model.backend == Backend.OLLAMA else PlanStyle.WHOLE


def make_plan_in_style(
    style: PlanStyle | None,
    model: ChatModel,
    context: PlanContext,
    recent: list[str],
    report: Callable[[str], None],
) -> PlanResult:
    """A plan that passes every check. Raises PlanError."""
    make = make_plan_in_steps if style_for(model, style) is PlanStyle.STEPS else make_plan
    return make(model, context, recent, report)
