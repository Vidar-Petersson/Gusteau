"""About how much energy and protein a plan gives, and whether it is far too little.

A model is told the energy goal but does not add up its own portions, so code does. The
food table is rough, and so is the answer: it is good enough to notice a week with a
third of the food missing, and is never shown as a fact in a plan.
"""

from dataclasses import dataclass
from decimal import Decimal

from gusteau.offers.models import Offer
from gusteau.planner.check import PlanContext
from gusteau.planner.foods import FoodTable, load_foods
from gusteau.planner.plan import BUY, PANTRY, Ingredient, WeekPlan
from gusteau.planner.quantity import Dimension, Quantity, parse_package, to_quantity
from gusteau.preferences import Meal

DAYS = 7
ENERGY_FLOOR = Decimal("0.85")
"""A week with less than this share of the energy goal is sent back. The room below the
goal is there because the table and the weights are estimates."""
MIN_RECOGNISED = Decimal("0.9")
"""With more unknown ingredients than this leaves, the sum says too little to act on."""


@dataclass(frozen=True, slots=True)
class Nutrition:
    kcal: Decimal
    """Per person and day."""
    protein: Decimal
    """Grams per person and day."""
    recognised: Decimal
    """Share of the ingredients that the food table knows, 0 to 1. The rest count as
    nothing in the sums, so a low share makes them too low."""
    kcal_per_portion: tuple[tuple[str, Decimal], ...]
    """Every dish by name, in the plan's order."""


def offer_of(ingredient: Ingredient, context: PlanContext) -> Offer | None:
    source = ingredient.source.strip().casefold()
    return None if source in (BUY, PANTRY) else context.catalogue.offers.get(source)


def amount_of(ingredient: Ingredient, offer: Offer | None) -> Quantity | None:
    """How much of it the dish needs, with ``förp`` turned into what the package holds."""
    amount = Decimal(str(ingredient.amount))
    if quantity := to_quantity(amount, ingredient.unit):
        return quantity
    package = parse_package(offer.package) if offer else None
    if package:
        return Quantity(package.amount * amount, package.dimension)
    return Quantity(amount, Dimension.COUNT) if offer else None


def nutrition(plan: WeekPlan, context: PlanContext, foods: FoodTable) -> Nutrition:
    """Add up a plan that passed every check."""
    people = context.preferences.people
    kcal = protein = Decimal(0)
    known = total = 0
    portions: list[tuple[str, Decimal]] = []
    for dish in plan.dishes:
        dish_kcal = dish_protein = Decimal(0)
        for ingredient in dish.ingredients:
            offer = offer_of(ingredient, context)
            food = foods.find(ingredient.name) or (foods.find(offer.name) if offer else None)
            quantity = amount_of(ingredient, offer)
            grams = food.grams(quantity) if food and quantity else None
            total += 1
            if food is None or grams is None:
                continue
            known += 1
            hundreds = grams * food.edible / 100
            dish_kcal += food.kcal * hundreds
            dish_protein += food.protein * hundreds
        eaten = Decimal(people * len(dish.servings)) / dish.portions
        kcal += dish_kcal * eaten
        protein += dish_protein * eaten
        portions.append((dish.name, dish_kcal / dish.portions))
    person_days = people * DAYS
    return Nutrition(
        kcal=kcal / person_days,
        protein=protein / person_days,
        recognised=Decimal(known) / total if total else Decimal(0),
        kcal_per_portion=tuple(portions),
    )


@dataclass(frozen=True)
class Shortage:
    kcal: Decimal
    """What the week gives, per person and day."""
    message: str
    """What to tell the model."""


def energy_shortage(plan: WeekPlan, context: PlanContext) -> Shortage | None:
    """How far the week is from its energy goal if it has far too little food, else None.

    None too if nobody can say: there is no goal, some meals are eaten outside the plan,
    or the table does not know enough of the ingredients.
    """
    goal = context.preferences.kcal_per_day
    if not goal or set(context.preferences.meals) != set(Meal):
        return None
    found = nutrition(plan, context, load_foods())
    unknown = found.recognised < MIN_RECOGNISED or not found.kcal
    if unknown or found.kcal >= goal * ENERGY_FLOOR:
        return None
    portions = ", ".join(f"{name} {round(kcal, -1):.0f}" for name, kcal in found.kcal_per_portion)
    message = (
        f"The plan follows the rules but has too little food: about {found.kcal:.0f} kcal per "
        f"person and day, and the goal is {goal}. The week needs about "
        f"{goal / found.kcal - 1:.0%} more. Make the portions larger and add filling sides, such "
        f"as potatoes, rice, pasta or bread, mostly where a portion is small. Keep the rest, "
        f"and call submit_plan again with the whole plan. About kcal per portion now: {portions}."
    )
    return Shortage(found.kcal, message)
