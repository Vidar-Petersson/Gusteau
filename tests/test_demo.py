import json

from gusteau.llm import FakeModel, UserMessage
from gusteau.llm.demo import run_demo


def test_demo_runs_the_tool_and_returns_the_answer() -> None:
    model = FakeModel(
        [FakeModel.calls(("produce_in_season", {"month": 12})), FakeModel.text("Kale soup.")]
    )
    steps: list[str] = []
    assert run_demo(model, month=12, report=steps.append) == "Kale soup."

    [_, second] = model.requests
    results = second.messages[-1]
    assert isinstance(results, UserMessage)
    [result] = results.tool_results
    assert not result.is_error
    assert "kale" in json.loads(result.content)["in_season"]
    assert any("tool call: produce_in_season" in step for step in steps)


def test_demo_returns_bad_arguments_to_the_model() -> None:
    model = FakeModel(
        [FakeModel.calls(("produce_in_season", {"month": 13})), FakeModel.text("Sorry.")]
    )
    run_demo(model, month=1, report=lambda _: None)
    results = model.requests[1].messages[-1]
    assert isinstance(results, UserMessage)
    [result] = results.tool_results
    assert result.is_error
    assert "month" in result.content


def test_demo_gives_up_after_a_few_turns() -> None:
    model = FakeModel([FakeModel.calls(("produce_in_season", {"month": 5}))] * 4)
    assert run_demo(model, month=5, report=lambda _: None) == "(no answer after 4 turns)"
