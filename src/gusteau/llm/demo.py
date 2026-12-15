"""A small task that needs one tool call, to check that a model and its setup work.

The model is asked for a dinner made from produce in season, and has to call a tool to
find out what that is. It is the planner's loop in miniature: call the model, run the
tools it asks for, send back the results, and repeat until it answers.
"""

import calendar
import json
from collections.abc import Callable

from pydantic import BaseModel, ConfigDict, Field

from gusteau.llm.model import ChatModel
from gusteau.llm.pricing import cost_usd
from gusteau.llm.tools import Tool, ToolArgumentsError
from gusteau.llm.types import Message, StopReason, ToolCall, ToolResult, UserMessage
from gusteau.seasonal import Availability, produce_by_availability

MAX_TURNS = 4


class SeasonArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")

    month: int = Field(ge=1, le=12, description="Month number, 1 for January to 12.")


SEASON_TOOL = Tool(
    name="produce_in_season",
    description=(
        "Lists the vegetables, fruit, berries and herbs that are in season in Sweden in a "
        "month, and those still sold from Swedish storage. Call it before suggesting "
        "seasonal produce; do not rely on memory."
    ),
    arguments=SeasonArguments,
)

SYSTEM = (
    "You help a student in Sweden plan cheap, simple meals. Answer in English, in at most "
    "three sentences, and name the Swedish produce you use."
)


def _run_tool(call: ToolCall) -> ToolResult:
    try:
        if call.name != SEASON_TOOL.name:
            raise ToolArgumentsError(f"there is no tool called {call.name}")
        month = SEASON_TOOL.parse(call).month
    except ToolArgumentsError as error:
        return ToolResult(call.id, call.name, str(error), is_error=True)
    groups = produce_by_availability(month)
    content = json.dumps(
        {
            "in_season": [item.name_en for item in groups[Availability.SEASON]],
            "from_storage": [item.name_en for item in groups[Availability.STORED]],
        }
    )
    return ToolResult(call.id, call.name, content)


def run_demo(model: ChatModel, month: int, report: Callable[[str], None]) -> str:
    """Ask for a seasonal dinner and return the answer, reporting each step."""
    messages: list[Message] = [
        UserMessage(f"Suggest one vegetarian dinner for {calendar.month_name[month]}.")
    ]
    for _ in range(MAX_TURNS):
        reply = model.complete(
            system=SYSTEM, messages=messages, tools=[SEASON_TOOL], max_tokens=4_000
        )
        cost = cost_usd(model.backend, model.model, reply.usage)
        report(
            f"{model.backend}:{model.model} answered ({reply.stop}): "
            f"{reply.usage.prompt_tokens} tokens in, {reply.usage.output_tokens} out"
            + (f", ${cost:.5f}" if cost is not None else "")
        )
        messages.append(reply.message)
        if reply.stop is not StopReason.TOOL_USE:
            return reply.message.text
        results: list[ToolResult] = []
        for call in reply.message.tool_calls:
            report(f"  tool call: {call.name}({json.dumps(call.arguments)})")
            results.append(_run_tool(call))
        messages.append(UserMessage(tool_results=tuple(results)))
    return f"(no answer after {MAX_TURNS} turns)"
