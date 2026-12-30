"""Claude, through Anthropic's Python SDK.

The translation between our types and the Messages API is in plain functions, so it can
be tested against hand-built responses without calling the API.
"""

from collections.abc import Sequence
from typing import Any, Literal, cast

import anthropic
from anthropic.types import (
    ContentBlock,
    MessageParam,
    OutputConfigParam,
    TextBlockParam,
    ToolParam,
    ToolResultBlockParam,
    ToolUseBlockParam,
)
from anthropic.types import Message as ClaudeMessage
from pydantic import BaseModel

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

DEFAULT_MODEL = "claude-haiku-5-5"

type Effort = Literal["low", "medium", "high", "xhigh", "max"]

_STOP_REASONS = {
    "end_turn": StopReason.END,
    "tool_use": StopReason.TOOL_USE,
    "max_tokens": StopReason.MAX_TOKENS,
    "refusal": StopReason.REFUSAL,
}


def tool_param(tool: Tool[Any]) -> ToolParam:
    """A tool as Claude sees it.

    ``strict`` makes Claude's arguments always match the schema. Strict schemas cannot
    express limits such as ``ge=1``; the SDK moves those into the description, and
    ``Tool.parse`` still enforces them.
    """
    return {
        "name": tool.name,
        "description": tool.description,
        "input_schema": anthropic.transform_schema(tool.arguments),
        "strict": True,
    }


def output_config(effort: Effort | None, answer: type[BaseModel] | None) -> OutputConfigParam:
    """How hard to think, and the schema to keep to. Empty leaves both to Claude."""
    config: OutputConfigParam = {}
    if effort:
        config["effort"] = effort
    if answer:
        config["format"] = {"type": "json_schema", "schema": anthropic.transform_schema(answer)}
    return config


def _assistant_content(message: AssistantMessage) -> list[TextBlockParam | ToolUseBlockParam]:
    """Rebuild a turn that another backend wrote."""
    content: list[TextBlockParam | ToolUseBlockParam] = []
    if message.text:
        content.append({"type": "text", "text": message.text})
    for call in message.tool_calls:
        content.append(
            {"type": "tool_use", "id": call.id, "name": call.name, "input": call.arguments}
        )
    return content or [{"type": "text", "text": "(no answer)"}]


def _user_content(message: UserMessage) -> list[ToolResultBlockParam | TextBlockParam]:
    # Tool results must come first in the message.
    content: list[ToolResultBlockParam | TextBlockParam] = [
        {
            "type": "tool_result",
            "tool_use_id": result.call_id,
            "content": result.content,
            "is_error": result.is_error,
        }
        for result in message.tool_results
    ]
    if message.text:
        content.append({"type": "text", "text": message.text})
    return content


def to_claude_messages(messages: Sequence[Message]) -> list[MessageParam]:
    """Our conversation in the Messages API's format.

    Turns Claude wrote are sent back exactly as it wrote them, thinking blocks included:
    the API needs those unchanged. (It ignores blocks that a different Claude model
    cannot read.)
    """
    converted: list[MessageParam] = []
    for message in messages:
        match message:
            case UserMessage():
                converted.append({"role": "user", "content": _user_content(message)})
            case AssistantMessage() if message.source.startswith("claude:") and message.raw:
                blocks = cast("tuple[ContentBlock, ...]", message.raw)
                converted.append({"role": "assistant", "content": list(blocks)})
            case AssistantMessage():
                converted.append({"role": "assistant", "content": _assistant_content(message)})
    return converted


def from_claude_message(response: ClaudeMessage) -> Reply:
    """Claude's answer in our types.

    A model may give up on a strict schema ("schema_enforcement_failed"). Whatever it wrote
    is then incomplete and must not be used, so the turn comes back empty: the caller sees
    no tool call and asks again.
    """
    failed = str(response.stop_reason) == "schema_enforcement_failed"
    content = [] if failed else response.content
    text = "".join(block.text for block in content if block.type == "text")
    calls = tuple(
        ToolCall(id=block.id, name=block.name, arguments=dict(block.input))
        for block in content
        if block.type == "tool_use"
    )
    usage = response.usage
    return Reply(
        message=AssistantMessage(
            text=text,
            tool_calls=calls,
            source=f"claude:{response.model}",
            raw=tuple(content),
        ),
        stop=_STOP_REASONS.get(response.stop_reason or "", StopReason.OTHER),
        usage=Usage(
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
            cache_read_tokens=usage.cache_read_input_tokens or 0,
            cache_write_tokens=usage.cache_creation_input_tokens or 0,
        ),
    )


TIMEOUT_SECONDS = 600.0
"""The SDK's own default, but said out loud: otherwise the SDK refuses a request with room
for more than some 21,000 tokens unless it is streamed, on the assumption that it may take
over ten minutes. In the evals, Haiku and Sonnet wrote 32,000 in less than four."""


class ClaudeModel:
    """A ``ChatModel`` backed by the Claude API."""

    backend = "claude"

    def __init__(
        self,
        model: str = DEFAULT_MODEL,
        *,
        api_key: str | None = None,
        effort: Effort | None = None,
        client: anthropic.Anthropic | None = None,
    ) -> None:
        self.model = model
        self.effort: Effort | None = effort
        """How hard the model thinks. None leaves the model's own default."""
        # Without an api_key the SDK looks for ANTHROPIC_API_KEY or an `ant auth login`.
        self.client = client or anthropic.Anthropic(api_key=api_key)

    def complete(
        self,
        *,
        system: str,
        messages: Sequence[Message],
        tools: Sequence[Tool[Any]] = (),
        max_tokens: int = 16_000,
        answer: type[BaseModel] | None = None,
    ) -> Reply:
        # Two cache points: the system prompt (with the tools before it), which is the
        # same in every call, and automatic caching of the growing conversation.
        system_blocks: list[TextBlockParam] | anthropic.Omit = anthropic.omit
        if system:
            system_blocks = [
                {"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}
            ]
        try:
            response = self.client.messages.create(
                model=self.model,
                max_tokens=max_tokens,
                system=system_blocks,
                messages=to_claude_messages(messages),
                tools=[tool_param(tool) for tool in tools] if tools else anthropic.omit,
                cache_control={"type": "ephemeral"},
                output_config=output_config(self.effort, answer) or anthropic.omit,
                timeout=TIMEOUT_SECONDS,
            )
        except anthropic.APIError as error:
            raise LLMError(_explain(error, self.model)) from error
        except TypeError as error:
            if "authentication method" not in str(error):
                raise
            raise LLMError(
                "No Claude credentials. Set ANTHROPIC_API_KEY in .env (see docs/usage.md)."
            ) from error
        return from_claude_message(response)


def _explain(error: anthropic.APIError, model: str) -> str:
    """A message that says what to do, most specific case first."""
    match error:
        case anthropic.AuthenticationError():
            return "Claude rejected the API key. Check ANTHROPIC_API_KEY in .env."
        case anthropic.PermissionDeniedError():
            return f"This API key may not use Claude: {error.message}"
        case anthropic.NotFoundError():
            return f"Claude does not know the model {model!r}. Check GUSTEAU_CLAUDE_MODEL."
        case anthropic.RateLimitError():
            return "Claude is rate limiting this key, even after retries. Try again later."
        case anthropic.BadRequestError():
            # Also covers an empty credit balance, which the API reports as a bad request.
            return f"Claude rejected the request: {error.message}"
        case anthropic.APIStatusError():
            return f"Claude answered with an error ({error.status_code}): {error.message}"
        case anthropic.APIConnectionError():
            return "Could not reach the Claude API. Check the internet connection."
        case _:
            return f"Claude failed: {error}"
