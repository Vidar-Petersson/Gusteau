"""Calls to real models. Skipped unless GUSTEAU_LIVE_TESTS=1, and never run in CI.

Run with your own key or a running Ollama:  GUSTEAU_LIVE_TESTS=1 uv run pytest -m live
"""

import pytest

from gusteau.config import Backend, Settings
from gusteau.llm.demo import run_demo
from gusteau.llm.factory import make_model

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
