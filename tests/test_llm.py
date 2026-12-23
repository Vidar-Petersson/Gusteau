from datetime import UTC, datetime
from decimal import Decimal

import pytest
from pydantic import BaseModel, ConfigDict, Field

from gusteau import db
from gusteau.llm import (
    FakeModel,
    LLMError,
    LoggedModel,
    StopReason,
    Tool,
    ToolArgumentsError,
    ToolCall,
    Usage,
    UserMessage,
    cost_usd,
    usage_summary,
)


class SeasonArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    month: int = Field(ge=1, le=12, description="Month 1-12.")


SEASON = Tool("get_season", "Produce in season in a month.", SeasonArgs)


def test_tool_schema_forbids_unknown_arguments() -> None:
    schema = SEASON.schema()
    assert schema["additionalProperties"] is False
    assert schema["required"] == ["month"]


def test_tool_parses_valid_arguments() -> None:
    assert SEASON.parse(ToolCall("1", "get_season", {"month": 7})) == SeasonArgs(month=7)


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        ({"month": 13}, "month: Input should be less than or equal to 12"),
        ({}, "month: Field required"),
        ({"month": 1, "year": 2026}, "year: Extra inputs are not permitted"),
    ],
)
def test_tool_explains_invalid_arguments(arguments: dict[str, object], message: str) -> None:
    with pytest.raises(ToolArgumentsError, match=f"invalid arguments for get_season: {message}"):
        SEASON.parse(ToolCall("1", "get_season", arguments))


def test_haiku_cost_is_computed_per_token_kind() -> None:
    usage = Usage(
        input_tokens=10_000, output_tokens=2_000, cache_read_tokens=50_000, cache_write_tokens=8_000
    )
    # 10k x 0.10 + 2k x 0.50 + 50k x 0.01 + 8k x 0.125, per million tokens
    assert cost_usd("claude", "claude-haiku-5-5", usage) == Decimal("0.0035")


def test_haiku_long_prompts_cost_more() -> None:
    usage = Usage(input_tokens=1_000, cache_read_tokens=100_000, output_tokens=1_000)
    # Over 100k prompt tokens: 1k x 0.50 + 100k x 0.05 + 1k x 2.50, per million tokens
    assert cost_usd("claude", "claude-haiku-5-5", usage) == Decimal("0.008")


def test_sonnet_cost_is_computed_per_token_kind() -> None:
    usage = Usage(
        input_tokens=10_000, output_tokens=2_000, cache_read_tokens=50_000, cache_write_tokens=8_000
    )
    # 10k x 2 + 2k x 10 + 50k x 0.10 + 8k x 2.50, per million tokens
    assert cost_usd("claude", "claude-sonnet-5-6", usage) == Decimal("0.065")


def test_local_models_are_free_and_unknown_models_have_no_price() -> None:
    usage = Usage(input_tokens=1_000, output_tokens=1_000)
    assert cost_usd("ollama", "qwen3:8b", usage) == 0
    assert cost_usd("claude", "claude-future-9", usage) is None


def test_fake_model_replays_replies_and_records_requests() -> None:
    model = FakeModel([FakeModel.calls(("get_season", {"month": 7})), FakeModel.text("Dill.")])
    first = model.complete(system="Be brief.", messages=[UserMessage("Herbs?")], tools=[SEASON])
    assert first.stop is StopReason.TOOL_USE
    assert first.message.tool_calls[0].arguments == {"month": 7}
    assert model.complete(system="", messages=[]).message.text == "Dill."
    assert model.requests[0].tool_names == ("get_season",)
    with pytest.raises(LLMError):
        model.complete(system="", messages=[])


def test_logged_model_records_calls_and_failures() -> None:
    conn = db.connect(":memory:")
    usage = Usage(input_tokens=1_000, output_tokens=500)
    inner = FakeModel([FakeModel.text("Hi", usage)], backend="claude", model="claude-haiku-5-5")
    model = LoggedModel(
        inner, conn, purpose="test", clock=lambda: datetime(2026, 12, 1, tzinfo=UTC)
    )

    assert model.complete(system="", messages=[]).message.text == "Hi"
    with pytest.raises(LLMError):
        model.complete(system="", messages=[])

    rows = conn.execute("SELECT * FROM llm_call ORDER BY id").fetchall()
    assert [(row["stop_reason"], row["error"] is None) for row in rows] == [
        ("end", True),
        (None, False),
    ]
    assert rows[0]["cost_usd"] == "0.00035"
    assert rows[0]["purpose"] == "test"

    [summary] = usage_summary(conn, since=datetime(2026, 11, 1, tzinfo=UTC))
    assert (summary.calls, summary.failed, summary.input_tokens) == (2, 1, 1_000)
    assert summary.cost_usd == Decimal("0.00035")
    assert usage_summary(conn, since=datetime(2026, 12, 2, tzinfo=UTC)) == []
