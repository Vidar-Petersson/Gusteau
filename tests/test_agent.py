from datetime import date
from typing import Any

import pytest
from planning import catalogue, context, offer_id, valid_plan

from gusteau.llm import AssistantMessage, FakeModel, Reply, StopReason, Usage, UserMessage
from gusteau.planner import WeekPlan
from gusteau.planner.agent import (
    MAX_ROUNDS,
    SUBMIT_PLAN,
    PlanError,
    default_start,
    make_plan,
    used_offers,
)
from gusteau.planner.prompt import SYSTEM
from gusteau.preferences import Preferences, Weekday


def args(plan: WeekPlan) -> dict[str, Any]:
    return plan.model_dump(mode="json")


def submit(plan: WeekPlan | dict[str, Any]) -> Reply:
    arguments = args(plan) if isinstance(plan, WeekPlan) else plan
    return FakeModel.calls(("submit_plan", arguments), usage=Usage(1000, 500))


def run(fake: FakeModel, steps: list[str] | None = None) -> WeekPlan:
    report = (steps if steps is not None else []).append
    result = make_plan(fake, context(), recent=["Chili"], report=report)
    assert result.source == "fake:scripted"
    return result.plan


def tool_result_text(fake: FakeModel, request: int) -> str:
    last = fake.requests[request].messages[-1]
    assert isinstance(last, UserMessage)
    [result] = last.tool_results
    assert result.is_error
    return result.content


def test_a_good_plan_is_accepted_at_once() -> None:
    fake = FakeModel([submit(valid_plan())])
    steps: list[str] = []
    assert run(fake, steps) == valid_plan()
    [request] = fake.requests
    assert request.system == SYSTEM
    assert request.tool_names == ("submit_plan",)
    first = request.messages[0]
    assert isinstance(first, UserMessage)
    assert "Chili" in first.text
    assert steps == [
        "Round 1: fake:scripted answered (tool_use), 1,000 tokens in, 500 out, $0.0000",
        "  submit_plan: accepted",
    ]


def test_a_text_answer_gets_a_reminder() -> None:
    fake = FakeModel([FakeModel.text("Här är min plan: ..."), submit(valid_plan())])
    assert run(fake) == valid_plan()
    reminder = fake.requests[1].messages[-1]
    assert isinstance(reminder, UserMessage)
    assert "Call submit_plan" in reminder.text


def test_problems_go_back_to_the_model() -> None:
    plan = valid_plan()
    without_omelette = plan.model_copy(
        update={"dishes": [d for d in plan.dishes if d.name != "Omelett"]}
    )
    fake = FakeModel([submit(without_omelette), submit(plan)])
    steps: list[str] = []
    assert run(fake, steps) == plan
    assert "  submit_plan: 1 problem" in steps
    text = tool_result_text(fake, 1)
    assert text.endswith("- Nothing is planned for friday dinner, saturday dinner.")
    # The model's own turn is replayed before the result.
    assert isinstance(fake.requests[1].messages[-2], AssistantMessage)


def test_arguments_that_break_the_schema_go_back_to_the_model() -> None:
    broken = args(valid_plan())
    broken["dishes"][0]["portions"] = 0
    fake = FakeModel([submit(broken), submit(valid_plan())])
    assert run(fake) == valid_plan()
    assert "invalid arguments for submit_plan: dishes.0.portions" in tool_result_text(fake, 1)


def test_other_tools_do_not_exist() -> None:
    fake = FakeModel([FakeModel.calls(("get_offers", {})), submit(valid_plan())])
    assert run(fake) == valid_plan()
    assert "the only tool is submit_plan" in tool_result_text(fake, 1)


def test_the_planner_gives_up_after_a_few_rounds() -> None:
    plan = valid_plan()
    bad = plan.model_copy(update={"dishes": plan.dishes[:-1]})
    fake = FakeModel([submit(bad) for _ in range(MAX_ROUNDS)])
    with pytest.raises(PlanError, match=f"No acceptable plan after {MAX_ROUNDS} rounds"):
        run(fake)
    assert len(fake.requests) == MAX_ROUNDS


@pytest.mark.parametrize(
    ("stop", "message"),
    [(StopReason.MAX_TOKENS, "ran out of room"), (StopReason.REFUSAL, "declined")],
)
def test_a_reply_that_cannot_hold_a_plan_stops_the_planner(stop: StopReason, message: str) -> None:
    fake = FakeModel([Reply(AssistantMessage(text="..."), stop, Usage())])
    with pytest.raises(PlanError, match=message):
        run(fake)


def test_the_tool_is_described_by_the_plan_model() -> None:
    assert SUBMIT_PLAN.arguments is WeekPlan


@pytest.mark.parametrize(
    ("today", "cooking_days", "start"),
    [
        (date(2026, 12, 17), [Weekday.SUNDAY, Weekday.WEDNESDAY], date(2026, 12, 20)),
        (date(2026, 12, 20), [Weekday.SUNDAY, Weekday.WEDNESDAY], date(2026, 12, 23)),
        (date(2026, 12, 17), [Weekday.THURSDAY], date(2026, 12, 24)),
    ],
)
def test_the_plan_starts_on_the_next_batch_cooking_day(
    today: date, cooking_days: list[Weekday], start: date
) -> None:
    assert default_start(today, Preferences(cooking_days=cooking_days)) == start


def test_without_batch_cooking_the_plan_starts_tomorrow() -> None:
    preferences = Preferences(lunchbox_days=[], cooking_days=[])
    assert default_start(date(2026, 12, 17), preferences) == date(2026, 12, 18)


def test_a_saved_plan_keeps_only_the_offers_it_uses() -> None:
    cat = catalogue()
    used = used_offers(valid_plan(cat), cat)
    names = [o.name for o in used.values()]
    assert names == ["Kycklingfilé", "Krossade tomater", "Pasta", "Gul lök", "Ägg"]
    assert offer_id(cat, "Pasta") in used
