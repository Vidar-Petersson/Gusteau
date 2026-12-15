"""Tools the model may call, described by Pydantic models.

A tool's arguments are a Pydantic model, which gives three things at once: the JSON
schema the model sees, validation of what it sends back, and a typed object for the
code that runs the tool.
"""

from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ValidationError

from gusteau.llm.types import ToolCall


class ToolArgumentsError(ValueError):
    """The model called a tool with arguments that do not fit its schema.

    The message is written for the model, which gets it back as an error result.
    """


@dataclass(frozen=True, slots=True)
class Tool[A: BaseModel]:
    name: str
    description: str
    """When to call the tool and what it returns. Models rely heavily on this."""
    arguments: type[A]
    """Use ``extra="forbid"`` so unknown arguments are errors (and the schema says so)."""

    def schema(self) -> dict[str, Any]:
        """JSON schema of the arguments. Backends adapt it to their API."""
        return self.arguments.model_json_schema()

    def parse(self, call: ToolCall) -> A:
        """The call's arguments, validated. Raises ToolArgumentsError."""
        try:
            return self.arguments.model_validate(call.arguments)
        except ValidationError as error:
            problems = "; ".join(
                f"{'.'.join(str(part) for part in issue['loc']) or 'arguments'}: {issue['msg']}"
                for issue in error.errors()
            )
            raise ToolArgumentsError(f"invalid arguments for {self.name}: {problems}") from error
