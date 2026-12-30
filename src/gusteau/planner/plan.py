"""The week's plan as the model submits it, through the ``submit_plan`` tool.

These models are the tool's argument schema, so their field descriptions are written
for the model. Every field is required (some may be null): strict tool schemas allow only
a few optional fields, and a model fills in a required field more reliably.

The plan holds only the model's choices: dishes, when each is cooked and eaten, and how
much of what each needs. Costs, package counts and the shopping list are computed from
it in code (see ``costing``).
"""

from pydantic import BaseModel, ConfigDict, Field

from gusteau.planner.quantity import Unit
from gusteau.preferences import Meal, Weekday

PANTRY = "pantry"
BUY = "buy"
MAX_PORTIONS = 40


class Ingredient(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str = Field(description="What it is, in Swedish, e.g. 'kycklingfilé' or 'gul lök'.")
    amount: float = Field(
        gt=0,
        allow_inf_nan=False,  # JSON such as 1e400 parses as infinity, which costing cannot use
        description="How much the dish needs, for all its portions.",
    )
    unit: Unit = Field(
        description="g, kg, ml, dl, l, msk, tsk, krm, st (pieces) or förp (whole packages "
        "of the offer named in source)."
    )
    source: str = Field(
        description="Where it comes from: the id of an offer in the list, such as 'c12'; "
        "'pantry' if it is in the pantry list (use the pantry's name for it); "
        "or 'buy' for anything else."
    )


class Serving(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    day: Weekday
    meal: Meal


class Dish(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str = Field(description="The dish, in Swedish.")
    portions: int = Field(ge=1, le=MAX_PORTIONS, description="How many portions the recipe makes.")
    cooked_on: Weekday | None = Field(
        description="The day it is cooked; the portions then wait in the fridge (or "
        "freezer) until they are eaten. null if it is made fresh at every meal, like "
        "porridge or a sandwich."
    )
    active_minutes: int = Field(
        ge=0, le=480, description="Hands-on cooking time each time the dish is made."
    )
    servings: list[Serving] = Field(
        description="Every meal this dish is eaten at. Each one uses one portion per person."
    )
    ingredients: list[Ingredient] = Field(description="Everything the recipe needs.")
    steps: list[str] = Field(description="Short recipe steps, in Swedish.")


class WeekPlan(BaseModel):
    """The arguments of ``submit_plan``: the whole week."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    summary: str = Field(description="One or two sentences about the week, in Swedish.")
    dishes: list[Dish]
