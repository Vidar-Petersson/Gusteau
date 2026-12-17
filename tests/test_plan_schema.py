"""The submit_plan schema must stay within what strict tool use accepts."""

from typing import Any, cast

import pytest
from pydantic import ValidationError

from gusteau.llm import Tool
from gusteau.llm.claude import tool_param
from gusteau.planner import Ingredient, WeekPlan


def objects(schema: object) -> list[dict[str, Any]]:
    """Every object schema inside ``schema``."""
    found: list[dict[str, Any]] = []
    if isinstance(schema, dict):
        node = cast(dict[str, Any], schema)
        if node.get("type") == "object":
            found.append(node)
        for value in node.values():
            found += objects(value)
    elif isinstance(schema, list):
        for value in cast(list[object], schema):
            found += objects(value)
    return found


def test_every_field_is_required_and_unions_are_few() -> None:
    schema = cast(dict[str, Any], tool_param(Tool("submit_plan", "", WeekPlan))["input_schema"])
    nodes = objects(schema)
    assert len(nodes) == 4  # plan, dish, serving, ingredient
    for node in nodes:
        assert sorted(node["required"]) == sorted(node["properties"])
        assert node["additionalProperties"] is False
    unions = [prop for node in nodes for prop in node["properties"].values() if "anyOf" in prop]
    assert len(unions) == 1  # cooked_on may be null


@pytest.mark.parametrize("amount", ["1e400", "Infinity", "NaN"])
def test_an_amount_must_be_a_finite_number(amount: str) -> None:
    sent = f'{{"name": "lök", "amount": {amount}, "unit": "g", "source": "buy"}}'
    with pytest.raises(ValidationError):
        Ingredient.model_validate_json(sent)
    with pytest.raises(ValidationError):
        Ingredient.model_validate(
            {"name": "lök", "amount": float(amount), "unit": "g", "source": "buy"}
        )
