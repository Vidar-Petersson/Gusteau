"""A small, provider-neutral interface to chat models that can call tools.

The planner talks to a ``ChatModel`` and never to a vendor SDK, so Claude and a local
model in Ollama can be swapped and compared on the same task. Decision record 0004
explains the design.
"""

from gusteau.llm.calls import LoggedModel, UsageSummary, usage_summary
from gusteau.llm.fake import FakeModel
from gusteau.llm.model import ChatModel, LLMError
from gusteau.llm.pricing import cost_usd, price_is_known
from gusteau.llm.tools import AnswerError, Tool, ToolArgumentsError, parse_answer
from gusteau.llm.types import (
    AssistantMessage,
    Message,
    Reply,
    StopReason,
    ToolCall,
    ToolResult,
    Usage,
    UserMessage,
)

__all__ = [
    "AnswerError",
    "AssistantMessage",
    "ChatModel",
    "FakeModel",
    "LLMError",
    "LoggedModel",
    "Message",
    "Reply",
    "StopReason",
    "Tool",
    "ToolArgumentsError",
    "ToolCall",
    "ToolResult",
    "Usage",
    "UsageSummary",
    "UserMessage",
    "cost_usd",
    "parse_answer",
    "price_is_known",
    "usage_summary",
]
