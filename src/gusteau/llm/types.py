"""The conversation, in Gusteau's own terms rather than any vendor's.

Each backend translates these types to and from its API. Planner code only sees these,
so it cannot tell which model it is talking to, and tests can script a conversation
without a network.
"""

from dataclasses import dataclass
from enum import StrEnum
from typing import Any


class StopReason(StrEnum):
    """Why the model stopped writing."""

    END = "end"
    """It finished its answer."""

    TOOL_USE = "tool_use"
    """It called one or more tools and waits for their results."""

    MAX_TOKENS = "max_tokens"
    """It hit the output limit, so the answer is cut off."""

    REFUSAL = "refusal"
    """It declined to answer."""

    OTHER = "other"
    """Anything else the backend reported."""


@dataclass(frozen=True, slots=True)
class ToolCall:
    """The model asks for a tool to be run."""

    id: str
    name: str
    arguments: dict[str, Any]
    """Parsed from JSON but not yet checked: validate with ``Tool.parse``."""


@dataclass(frozen=True, slots=True)
class ToolResult:
    """What running a tool produced, sent back to the model."""

    call_id: str
    name: str
    content: str
    is_error: bool = False
    """True when the call failed; ``content`` then says why, so the model can retry."""


@dataclass(frozen=True, slots=True)
class UserMessage:
    """Our side of the conversation: a prompt, tool results, or both."""

    text: str = ""
    tool_results: tuple[ToolResult, ...] = ()


@dataclass(frozen=True, slots=True)
class AssistantMessage:
    """The model's side of the conversation."""

    text: str = ""
    tool_calls: tuple[ToolCall, ...] = ()
    source: str = ""
    """Which backend and model wrote this turn, e.g. ``claude:claude-haiku-5-5``."""
    raw: object = None
    """The backend's own copy of the turn. Claude needs its thinking blocks sent back
    exactly as they were, so a backend replays ``raw`` for turns it wrote itself and
    rebuilds the turn from ``text`` and ``tool_calls`` for anyone else's."""


type Message = UserMessage | AssistantMessage


@dataclass(frozen=True, slots=True)
class Usage:
    """Tokens one call used. Each kind is billed at its own price."""

    input_tokens: int = 0
    """Input read in full (not from the prompt cache)."""
    output_tokens: int = 0
    """Output, including any thinking."""
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0

    @property
    def prompt_tokens(self) -> int:
        """The whole prompt, however it was billed."""
        return self.input_tokens + self.cache_read_tokens + self.cache_write_tokens


@dataclass(frozen=True, slots=True)
class Reply:
    """One answer from a model."""

    message: AssistantMessage
    stop: StopReason
    usage: Usage
