"""The choice between planning a week at once and in steps."""

import pytest
from planning import context, valid_plan
from stepwise import menu, recipes, week

from gusteau.config import PlanStyle
from gusteau.llm import FakeModel
from gusteau.planner.styles import make_plan_in_style, style_for


@pytest.mark.parametrize(
    ("backend", "wanted", "style"),
    [
        ("claude", None, PlanStyle.WHOLE),
        ("ollama", None, PlanStyle.STEPS),
        ("claude", PlanStyle.STEPS, PlanStyle.STEPS),
        ("ollama", PlanStyle.WHOLE, PlanStyle.WHOLE),
    ],
)
def test_a_local_model_plans_in_steps_unless_told_otherwise(
    backend: str, wanted: PlanStyle | None, style: PlanStyle
) -> None:
    assert style_for(FakeModel([], backend=backend), wanted) is style


def test_the_style_decides_how_the_model_is_asked() -> None:
    ctx = context()
    whole = FakeModel.calls(("submit_plan", valid_plan().model_dump(mode="json")))
    for style, replies in {
        PlanStyle.WHOLE: [whole],
        PlanStyle.STEPS: [menu(), week(ctx), *recipes()],
    }.items():
        fake = FakeModel(list(replies))
        result = make_plan_in_style(style, fake, ctx, [], lambda _: None)
        assert result.rounds == len(fake.requests) == len(replies)
