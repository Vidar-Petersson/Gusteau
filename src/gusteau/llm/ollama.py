"""A local model in Ollama, through Ollama's HTTP API.

We post to ``/api/chat`` with httpx instead of using the ``ollama`` package. That package
rebuilds tool schemas with its own models and silently drops nested objects, unions and
references, which the planner's tools need. The HTTP API itself takes any JSON schema.

As elsewhere, translation lives in plain functions that tests can call without Ollama.
"""

import json
from collections.abc import Sequence
from typing import Any, cast

import httpx
from pydantic import BaseModel, ValidationError

from gusteau.llm.model import LLMError
from gusteau.llm.tools import Tool
from gusteau.llm.types import (
    AssistantMessage,
    Message,
    Reply,
    StopReason,
    ToolCall,
    Usage,
    UserMessage,
)

DEFAULT_MODEL = "qwen3.5:4b"
DEFAULT_HOST = "http://localhost:11434"
DEFAULT_CONTEXT_TOKENS = 32_768
"""Ollama's own default is a few thousand tokens and it drops older text without
warning, which a week of offers would overflow."""
TIMEOUT_SECONDS = 1_800.0
"""On a laptop without a graphics card, a long answer can take many minutes."""


def tool_spec(tool: Tool[Any]) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": tool.name,
            "description": tool.description,
            "parameters": tool.schema(),
        },
    }


def to_ollama_messages(system: str, messages: Sequence[Message]) -> list[dict[str, Any]]:
    """Our conversation in Ollama's format, with the system prompt first.

    Ollama matches tool results to calls by tool name. Every turn is rebuilt from text and
    tool calls; Ollama does not need its earlier thinking back.
    """
    converted: list[dict[str, Any]] = [{"role": "system", "content": system}] if system else []
    for message in messages:
        match message:
            case UserMessage():
                converted.extend(
                    {
                        "role": "tool",
                        "tool_name": result.name,
                        "content": f"Error: {result.content}"
                        if result.is_error
                        else result.content,
                    }
                    for result in message.tool_results
                )
                if message.text:
                    converted.append({"role": "user", "content": message.text})
            case AssistantMessage():
                turn: dict[str, Any] = {"role": "assistant", "content": message.text}
                if message.tool_calls:
                    turn["tool_calls"] = [
                        {"function": {"name": call.name, "arguments": call.arguments}}
                        for call in message.tool_calls
                    ]
                converted.append(turn)
    return converted


class _Function(BaseModel):
    name: str
    arguments: dict[str, Any] | str
    """An object, though some models send a JSON string."""


class _ToolCall(BaseModel):
    id: str | None = None
    function: _Function


class _Message(BaseModel):
    content: str = ""
    thinking: str | None = None
    tool_calls: list[_ToolCall] = []


class _ChatResponse(BaseModel):
    model: str
    message: _Message
    done_reason: str | None = None
    prompt_eval_count: int = 0
    eval_count: int = 0


def _arguments(function: _Function) -> dict[str, Any]:
    if isinstance(function.arguments, dict):
        return function.arguments
    try:
        parsed: object = json.loads(function.arguments)
    except json.JSONDecodeError:
        parsed = None
    if isinstance(parsed, dict):
        return cast(dict[str, Any], parsed)
    # Unreadable arguments go to the tool as they are, so validation reports them to the model.
    return {"unparsed": function.arguments}


def from_ollama_response(data: object) -> Reply:
    """Ollama's answer in our types. Raises LLMError if it is not one."""
    try:
        response = _ChatResponse.model_validate(data)
    except ValidationError as error:
        raise LLMError(f"Ollama sent an answer Gusteau does not understand: {error}") from error
    calls = tuple(
        ToolCall(
            id=call.id or f"call_{n}", name=call.function.name, arguments=_arguments(call.function)
        )
        for n, call in enumerate(response.message.tool_calls, start=1)
    )
    if calls:
        stop = StopReason.TOOL_USE
    elif response.done_reason == "stop":
        stop = StopReason.END
    elif response.done_reason == "length":
        stop = StopReason.MAX_TOKENS
    else:
        stop = StopReason.OTHER
    return Reply(
        message=AssistantMessage(
            text=response.message.content,
            tool_calls=calls,
            source=f"ollama:{response.model}",
            raw=response.message.model_dump(),
        ),
        stop=stop,
        usage=Usage(input_tokens=response.prompt_eval_count, output_tokens=response.eval_count),
    )


class OllamaModel:
    """A ``ChatModel`` backed by a model running in Ollama."""

    backend = "ollama"

    def __init__(
        self,
        model: str = DEFAULT_MODEL,
        *,
        host: str = DEFAULT_HOST,
        context_tokens: int = DEFAULT_CONTEXT_TOKENS,
        client: httpx.Client | None = None,
    ) -> None:
        self.model = model
        self.host = host.rstrip("/")
        self.context_tokens = context_tokens
        self.client = client or httpx.Client(timeout=TIMEOUT_SECONDS)

    def complete(
        self,
        *,
        system: str,
        messages: Sequence[Message],
        tools: Sequence[Tool[Any]] = (),
        max_tokens: int = 16_000,
    ) -> Reply:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": to_ollama_messages(system, messages),
            "stream": False,
            "options": {"num_ctx": self.context_tokens, "num_predict": max_tokens},
        }
        if tools:
            payload["tools"] = [tool_spec(tool) for tool in tools]
        try:
            response = self.client.post(f"{self.host}/api/chat", json=payload)
        except httpx.ConnectError as error:
            raise LLMError(
                f"Ollama is not running at {self.host}. Start it, or check GUSTEAU_OLLAMA_HOST."
            ) from error
        except httpx.TimeoutException as error:
            raise LLMError(
                f"Ollama took more than {TIMEOUT_SECONDS / 60:.0f} minutes to answer. "
                "Try a smaller model."
            ) from error
        except httpx.HTTPError as error:
            raise LLMError(f"Could not talk to Ollama at {self.host}: {error}") from error
        if not response.is_success:
            raise LLMError(self._explain(response))
        try:
            data = response.json()
        except ValueError as error:  # bad JSON, or bytes that are not text
            raise LLMError(f"Ollama sent an answer that is not valid JSON: {error}") from error
        return from_ollama_response(data)

    def _explain(self, response: httpx.Response) -> str:
        try:
            detail = str(response.json().get("error", response.text))
        except ValueError:
            detail = response.text
        if response.status_code == 404:
            return f"Ollama does not have the model {self.model!r}. Run `ollama pull {self.model}`."
        if "does not support tools" in detail:
            return f"{self.model} cannot call tools. Choose a model with tool support."
        return f"Ollama answered with an error ({response.status_code}): {detail}"
