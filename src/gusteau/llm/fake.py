"""A scripted model for tests: no network, no cost, fully predictable."""

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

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
)


@dataclass(frozen=True, slots=True)
class Request:
    """What the fake model was asked, kept so tests can check it."""

    system: str
    messages: tuple[Message, ...]
    tool_names: tuple[str, ...]
    answer: type[BaseModel] | None = None


@dataclass
class FakeModel:
    """Answers with the replies it was given, in order, and records every request.

    Build replies with ``FakeModel.text`` and ``FakeModel.calls``.
    """

    replies: list[Reply]
    requests: list[Request] = field(default_factory=list[Request])
    backend: str = "fake"
    model: str = "scripted"

    def complete(
        self,
        *,
        system: str,
        messages: Sequence[Message],
        tools: Sequence[Tool[Any]] = (),
        max_tokens: int = 16_000,
        answer: type[BaseModel] | None = None,
    ) -> Reply:
        self.requests.append(Request(system, tuple(messages), tuple(t.name for t in tools), answer))
        if not self.replies:
            raise LLMError("the fake model has no replies left")
        return self.replies.pop(0)

    @staticmethod
    def text(text: str, usage: Usage | None = None) -> Reply:
        """A reply that ends the turn with ``text``."""
        message = AssistantMessage(text=text, source="fake:scripted")
        return Reply(message, StopReason.END, usage or Usage())

    @staticmethod
    def calls(*calls: tuple[str, dict[str, Any]], usage: Usage | None = None) -> Reply:
        """A reply that calls tools, given as ``(name, arguments)`` pairs."""
        tool_calls = tuple(
            ToolCall(id=f"call_{n}", name=name, arguments=arguments)
            for n, (name, arguments) in enumerate(calls, start=1)
        )
        message = AssistantMessage(tool_calls=tool_calls, source="fake:scripted")
        return Reply(message, StopReason.TOOL_USE, usage or Usage())
