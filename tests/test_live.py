"""Calls to real models. Skipped unless GUSTEAU_LIVE_TESTS=1, and never run in CI.

Run with your own key or a running Ollama:  GUSTEAU_LIVE_TESTS=1 uv run pytest -m live
Add -s to see the plans. Planning a week costs about a cent with Claude Haiku 5.5 and
can take many minutes with a local model on a CPU.
"""

import pytest
from planning import context

from gusteau.config import Backend, Settings
from gusteau.llm.demo import run_demo
from gusteau.llm.factory import make_model
from gusteau.planner import SavedPlan, check_plan
from gusteau.planner.agent import make_plan, used_offers
from gusteau.planner.render import render_plan

pytestmark = pytest.mark.live


def test_claude_answers_with_a_tool_call() -> None:
    steps: list[str] = []
    answer = run_demo(make_model(Settings(), Backend.CLAUDE), month=12, report=steps.append)
    print("\n".join(steps), answer, sep="\n")
    assert any("tool call: produce_in_season" in step for step in steps)
    assert answer


def test_ollama_answers_with_a_tool_call() -> None:
    steps: list[str] = []
    answer = run_demo(make_model(Settings(), Backend.OLLAMA), month=12, report=steps.append)
    print("\n".join(steps), answer, sep="\n")
    assert any("tool call: produce_in_season" in step for step in steps)
    assert answer


@pytest.mark.parametrize("backend", [Backend.CLAUDE, Backend.OLLAMA], ids=["claude", "ollama"])
def test_a_week_is_planned_from_the_test_offers(backend: Backend) -> None:
    steps: list[str] = []
    ctx = context()
    result = make_plan(make_model(Settings(), backend), ctx, recent=[], report=steps.append)
    saved = SavedPlan(
        start=ctx.start,
        source=result.source,
        plan=result.plan,
        offers=used_offers(result.plan, ctx.catalogue),
        preferences=ctx.preferences,
    )
    print("\n".join(steps), render_plan(saved), sep="\n")
    assert check_plan(result.plan, ctx) == []
