import json
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from pydantic import BaseModel, ConfigDict

from gusteau.llm import (
    AnswerError,
    AssistantMessage,
    LLMError,
    StopReason,
    Tool,
    ToolArgumentsError,
    ToolCall,
    ToolResult,
    Usage,
    UserMessage,
    parse_answer,
)
from gusteau.llm.demo import SEASON_TOOL
from gusteau.llm.ollama import OllamaModel, from_ollama_response, to_ollama_messages, tool_spec


def ollama_response(message: dict[str, Any], done_reason: str = "stop") -> dict[str, Any]:
    return {
        "model": "qwen3.5:4b",
        "created_at": "2026-12-15T20:00:00Z",
        "message": {"role": "assistant", **message},
        "done": True,
        "done_reason": done_reason,
        "total_duration": 1_500_000_000,
        "prompt_eval_count": 300,
        "eval_count": 40,
    }


def test_reply_with_tool_calls() -> None:
    data = ollama_response(
        {
            "content": "",
            "thinking": "I should check the season.",
            "tool_calls": [
                {"function": {"name": "produce_in_season", "arguments": {"month": 12}}},
                {"function": {"name": "produce_in_season", "arguments": '{"month": 1}'}},
            ],
        }
    )
    reply = from_ollama_response(data)
    assert reply.stop is StopReason.TOOL_USE
    assert reply.message.tool_calls == (
        ToolCall("call_1", "produce_in_season", {"month": 12}),
        ToolCall("call_2", "produce_in_season", {"month": 1}),
    )
    assert reply.message.source == "ollama:qwen3.5:4b"
    assert reply.usage == Usage(input_tokens=300, output_tokens=40)


@pytest.mark.parametrize(
    ("done_reason", "stop"),
    [("stop", StopReason.END), ("length", StopReason.MAX_TOKENS), ("unload", StopReason.OTHER)],
)
def test_stop_reasons(done_reason: str, stop: StopReason) -> None:
    reply = from_ollama_response(ollama_response({"content": "Soup."}, done_reason))
    assert (reply.stop, reply.message.text) == (stop, "Soup.")


@pytest.mark.parametrize(
    ("sent", "arguments"),
    [
        ({"month": 12}, {"month": 12}),
        ('{"month": 12}', {"month": 12}),
        ({}, {}),
        (None, {}),
        ("", {}),
        ("  ", {}),
        ("null", {}),
        ("{oops", {"unparsed": "{oops"}),
        ("[12]", {"unparsed": "[12]"}),
        ('"12"', {"unparsed": '"12"'}),
        ([12], {"unparsed": [12]}),
        (12, {"unparsed": 12}),
        (1.5, {"unparsed": 1.5}),
        (True, {"unparsed": True}),
    ],
)
def test_any_json_value_is_accepted_as_arguments(sent: object, arguments: object) -> None:
    function = {"name": "produce_in_season", "arguments": sent}
    data = ollama_response({"content": "", "tool_calls": [{"function": function}]})
    [call] = from_ollama_response(data).message.tool_calls
    assert call.arguments == arguments


def test_missing_arguments_mean_none() -> None:
    data = ollama_response({"content": "", "tool_calls": [{"function": {"name": "x"}}]})
    [call] = from_ollama_response(data).message.tool_calls
    assert call.arguments == {}


def test_arguments_that_are_not_an_object_are_reported_to_the_model() -> None:
    function = {"name": "produce_in_season", "arguments": [12]}
    data = ollama_response({"content": "", "tool_calls": [{"function": function}]})
    [call] = from_ollama_response(data).message.tool_calls
    with pytest.raises(ToolArgumentsError, match="unparsed: Extra inputs are not permitted"):
        SEASON_TOOL.parse(call)


def test_an_unexpected_answer_is_an_llm_error() -> None:
    with pytest.raises(LLMError, match="does not understand"):
        from_ollama_response({"error": "something"})


def test_messages_in_ollamas_format() -> None:
    messages = [
        UserMessage("Dinner?"),
        AssistantMessage(
            text="",
            tool_calls=(ToolCall("toolu_01", "produce_in_season", {"month": 12}),),
            source="claude:claude-haiku-5-5",
            raw=("Claude's own blocks are not sent to Ollama",),
        ),
        UserMessage(
            tool_results=(
                ToolResult("toolu_01", "produce_in_season", '{"in_season": ["kale"]}'),
                ToolResult("toolu_02", "produce_in_season", "month: too big", is_error=True),
            )
        ),
    ]
    assert to_ollama_messages("Be brief.", messages) == [
        {"role": "system", "content": "Be brief."},
        {"role": "user", "content": "Dinner?"},
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [{"function": {"name": "produce_in_season", "arguments": {"month": 12}}}],
        },
        {"role": "tool", "tool_name": "produce_in_season", "content": '{"in_season": ["kale"]}'},
        {"role": "tool", "tool_name": "produce_in_season", "content": "Error: month: too big"},
    ]


class Ingredient(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    grams: int | None = None


class Meal(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str
    ingredients: list[Ingredient]


def test_tool_schemas_keep_nested_objects() -> None:
    """The reason for posting to the HTTP API instead of using the ollama package."""
    spec = tool_spec(Tool("submit_meal", "Hand in one meal.", Meal))
    parameters = spec["function"]["parameters"]
    ingredient = parameters["$defs"]["Ingredient"]
    assert ingredient["properties"]["grams"]["anyOf"] == [{"type": "integer"}, {"type": "null"}]
    assert parameters["properties"]["ingredients"]["items"] == {"$ref": "#/$defs/Ingredient"}


def mock_model(handler: Callable[[httpx.Request], httpx.Response]) -> OllamaModel:
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return OllamaModel(host="http://ollama.test:11434/", context_tokens=8_192, client=client)


def test_a_long_answer_may_not_push_the_prompt_out_of_the_context() -> None:
    sent: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return httpx.Response(200, json=ollama_response({"content": "Soup."}))

    mock_model(handler).complete(system="", messages=[UserMessage("Hi")], max_tokens=32_000)
    assert sent[0]["options"] == {"num_ctx": 8_192, "num_predict": 4_096}


def test_requests_set_the_context_size_and_tools() -> None:
    sent: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "http://ollama.test:11434/api/chat"
        sent.append(json.loads(request.content))
        return httpx.Response(200, json=ollama_response({"content": "Soup."}))

    reply = mock_model(handler).complete(
        system="", messages=[UserMessage("Hi")], tools=[SEASON_TOOL], max_tokens=500
    )
    assert reply.message.text == "Soup."
    [payload] = sent
    assert payload["stream"] is False
    assert payload["options"] == {"num_ctx": 8_192, "num_predict": 500}
    assert [tool["function"]["name"] for tool in payload["tools"]] == ["produce_in_season"]


class Season(BaseModel):
    model_config = ConfigDict(extra="forbid")

    month: int


def test_an_answer_can_be_held_to_a_schema() -> None:
    sent: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return httpx.Response(200, json=ollama_response({"content": '{"month": 12}'}))

    reply = mock_model(handler).complete(system="", messages=[UserMessage("Hi")], answer=Season)
    assert parse_answer(Season, reply.message.text) == Season(month=12)
    assert sent[0]["format"] == Season.model_json_schema()
    assert sent[0]["think"] is False
    assert sent[0]["options"]["presence_penalty"] == 0
    assert sent[0]["options"]["num_ctx"] == 8192
    with pytest.raises(AnswerError, match="invalid answer: month: Field required"):
        parse_answer(Season, "{}")


def test_an_ollama_that_ignores_the_schema_is_too_old() -> None:
    def answers(done_reason: str) -> OllamaModel:
        data = ollama_response({"content": "It is December."}, done_reason)
        return mock_model(lambda _: httpx.Response(200, json=data))

    with pytest.raises(LLMError, match="Update Ollama"):
        answers("stop").complete(system="", messages=[UserMessage("Hi")], answer=Season)
    cut_off = answers("length").complete(system="", messages=[UserMessage("Hi")], answer=Season)
    assert cut_off.stop is StopReason.MAX_TOKENS


@pytest.mark.parametrize(
    ("response", "message"),
    [
        (httpx.Response(404, json={"error": "model 'qwen3.5:4b' not found"}), "ollama pull"),
        (
            httpx.Response(400, json={"error": "qwen3.5:4b does not support tools"}),
            "cannot call tools",
        ),
        (httpx.Response(500, text="boom"), r"error \(500\): boom"),
    ],
)
def test_ollama_errors_say_what_to_do(response: httpx.Response, message: str) -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return response

    model = mock_model(handler)
    with pytest.raises(LLMError, match=message):
        model.complete(system="", messages=[UserMessage("Hi")])


@pytest.mark.parametrize("body", [b'{"model": "qwen3.5:4b", "mess', b"\xff\xfe\x00"])
def test_invalid_json_in_a_successful_answer_is_an_llm_error(body: bytes) -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=body)

    with pytest.raises(LLMError, match="not valid JSON"):
        mock_model(handler).complete(system="", messages=[UserMessage("Hi")])


def test_an_answer_that_never_comes_is_an_llm_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    with pytest.raises(LLMError, match="more than 12 hours"):
        mock_model(handler).complete(system="", messages=[UserMessage("Hi")])


def test_ollama_not_running() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    with pytest.raises(LLMError, match=r"Ollama is not running at http://ollama\.test:11434\."):
        mock_model(handler).complete(system="", messages=[UserMessage("Hi")])
