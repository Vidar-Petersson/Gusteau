from typing import Any, cast

import anthropic
import httpx2
import pytest
from anthropic.types import Message as ClaudeMessage

from gusteau.llm import (
    AssistantMessage,
    LLMError,
    StopReason,
    ToolCall,
    ToolResult,
    Usage,
    UserMessage,
)
from gusteau.llm.claude import ClaudeModel, from_claude_message, to_claude_messages, tool_param
from gusteau.llm.demo import SEASON_TOOL


def claude_response(content: list[dict[str, Any]], stop_reason: str = "tool_use") -> ClaudeMessage:
    return ClaudeMessage.model_validate(
        {
            "id": "msg_01",
            "type": "message",
            "role": "assistant",
            "model": "claude-haiku-5-5",
            "content": content,
            "stop_reason": stop_reason,
            "stop_sequence": None,
            "usage": {
                "input_tokens": 50,
                "output_tokens": 20,
                "cache_read_input_tokens": 1_000,
                "cache_creation_input_tokens": 200,
            },
        }
    )


TOOL_TURN = claude_response(
    [
        {"type": "thinking", "thinking": "", "signature": "sig-abc"},
        {"type": "text", "text": "Let me check."},
        {"type": "tool_use", "id": "toolu_01", "name": "produce_in_season", "input": {"month": 12}},
    ]
)


def test_reply_from_claude() -> None:
    reply = from_claude_message(TOOL_TURN)
    assert reply.stop is StopReason.TOOL_USE
    assert reply.message.text == "Let me check."
    assert reply.message.tool_calls == (ToolCall("toolu_01", "produce_in_season", {"month": 12}),)
    assert reply.message.source == "claude:claude-haiku-5-5"
    assert reply.usage == Usage(
        input_tokens=50, output_tokens=20, cache_read_tokens=1_000, cache_write_tokens=200
    )


@pytest.mark.parametrize(
    ("claude", "ours"),
    [
        ("end_turn", StopReason.END),
        ("refusal", StopReason.REFUSAL),
        ("pause_turn", StopReason.OTHER),
    ],
)
def test_stop_reasons(claude: str, ours: StopReason) -> None:
    response = claude_response([{"type": "text", "text": "x"}], stop_reason=claude)
    assert from_claude_message(response).stop is ours


def test_an_answer_that_failed_its_schema_is_thrown_away() -> None:
    cut_short: dict[str, Any] = {
        "type": "tool_use",
        "id": "toolu_01",
        "name": "produce_in_season",
        "input": {},
    }
    response = claude_response([cut_short])
    response.stop_reason = cast(Any, "schema_enforcement_failed")
    reply = from_claude_message(response)
    assert reply.stop is StopReason.OTHER
    assert reply.message.tool_calls == ()
    assert reply.usage.output_tokens == 20  # still billed
    # The turn is replayed as a plain "no answer", never as a tool call without a result.
    assert to_claude_messages([reply.message]) == [
        {"role": "assistant", "content": [{"type": "text", "text": "(no answer)"}]}
    ]


def test_claude_turns_are_replayed_unchanged_with_their_thinking() -> None:
    turn = from_claude_message(TOOL_TURN).message
    [_, assistant] = to_claude_messages([UserMessage("Dinner?"), turn])
    assert assistant["role"] == "assistant"
    assert list(assistant["content"]) == TOOL_TURN.content  # thinking block included


def test_other_backends_turns_are_rebuilt() -> None:
    turn = AssistantMessage(
        text="Checking.",
        tool_calls=(ToolCall("call_1", "produce_in_season", {"month": 7}),),
        source="ollama:qwen3:8b",
        raw={"role": "assistant"},
    )
    [assistant] = to_claude_messages([turn])
    assert assistant["content"] == [
        {"type": "text", "text": "Checking."},
        {"type": "tool_use", "id": "call_1", "name": "produce_in_season", "input": {"month": 7}},
    ]


def test_tool_results_come_before_text() -> None:
    message = UserMessage(
        text="Keep it short.",
        tool_results=(ToolResult("toolu_01", "produce_in_season", "bad month", is_error=True),),
    )
    [user] = to_claude_messages([message])
    assert user["content"] == [
        {
            "type": "tool_result",
            "tool_use_id": "toolu_01",
            "content": "bad month",
            "is_error": True,
        },
        {"type": "text", "text": "Keep it short."},
    ]


def test_tools_are_strict_and_limits_move_to_the_description() -> None:
    param = tool_param(SEASON_TOOL)
    assert param.get("strict") is True
    schema = cast(dict[str, Any], param["input_schema"])
    assert schema["additionalProperties"] is False
    month = schema["properties"]["month"]
    assert "maximum" not in month
    assert "maximum: 12" in month["description"]


class StubMessages:
    def __init__(self, result: ClaudeMessage | Exception) -> None:
        self.result = result
        self.kwargs: dict[str, Any] = {}

    def create(self, **kwargs: Any) -> ClaudeMessage:
        self.kwargs = kwargs
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


class StubClient:
    def __init__(self, result: ClaudeMessage | Exception) -> None:
        self.messages = StubMessages(result)


def stub_model(result: ClaudeMessage | Exception, **options: Any) -> tuple[ClaudeModel, StubClient]:
    stub = StubClient(result)
    return ClaudeModel(client=cast(anthropic.Anthropic, stub), **options), stub


def test_requests_cache_the_system_prompt_and_the_conversation() -> None:
    model, stub = stub_model(TOOL_TURN)
    model.complete(system="Be brief.", messages=[UserMessage("Dinner?")], tools=[SEASON_TOOL])
    sent = stub.messages.kwargs
    assert sent["model"] == "claude-haiku-5-5"
    assert sent["system"] == [
        {"type": "text", "text": "Be brief.", "cache_control": {"type": "ephemeral"}}
    ]
    assert sent["cache_control"] == {"type": "ephemeral"}
    assert sent["output_config"] is anthropic.omit
    assert sent["timeout"], "without one the SDK refuses a large max_tokens"
    assert [tool["name"] for tool in sent["tools"]] == ["produce_in_season"]


def test_effort_is_sent_when_set() -> None:
    model, stub = stub_model(TOOL_TURN, effort="low")
    model.complete(system="", messages=[UserMessage("Hi")])
    sent = stub.messages.kwargs
    assert sent["output_config"] == {"effort": "low"}
    assert sent["system"] is anthropic.omit  # no empty system prompt or tool list
    assert sent["tools"] is anthropic.omit


def test_an_answer_can_be_held_to_a_schema() -> None:
    model, stub = stub_model(TOOL_TURN, effort="low")
    model.complete(system="", messages=[UserMessage("Hi")], answer=SEASON_TOOL.arguments)
    config = stub.messages.kwargs["output_config"]
    assert config["effort"] == "low"
    assert config["format"]["type"] == "json_schema"
    assert config["format"]["schema"]["additionalProperties"] is False


def test_api_errors_say_what_to_check() -> None:
    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    error = anthropic.AuthenticationError(
        "invalid x-api-key", response=httpx2.Response(401, request=request), body=None
    )
    model, _ = stub_model(error)
    with pytest.raises(LLMError, match="Check ANTHROPIC_API_KEY"):
        model.complete(system="", messages=[UserMessage("Hi")])


def test_missing_credentials_are_explained() -> None:
    model, _ = stub_model(TypeError("Could not resolve authentication method. Expected ..."))
    with pytest.raises(LLMError, match="No Claude credentials"):
        model.complete(system="", messages=[UserMessage("Hi")])
