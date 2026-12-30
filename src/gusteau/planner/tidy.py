"""Small slips in a submitted plan that code can correct without asking the model.

A model that has planned a good week may still count its onions in grams where the store
sells them by the piece, or write a recipe for one bowl of porridge that is eaten seven
times. That is bookkeeping, and sending the whole week back for it costs a round in
which the model may break something else.

Two rules keep this safe. Code only changes what ``check_plan`` would have objected to,
so a plan that passes is never touched. And it only changes what has one sensible
answer: the food, the days and anything ambiguous are still the model's to decide.
"""

from decimal import ROUND_HALF_UP, Decimal

from gusteau.offers.models import Offer
from gusteau.planner.check import PlanContext, name_key
from gusteau.planner.costing import sold_by, unit_problem
from gusteau.planner.foods import FoodTable, load_foods
from gusteau.planner.nutrition import MIN_RECOGNISED, nutrition, offer_of
from gusteau.planner.plan import BUY, MAX_PORTIONS, PANTRY, Dish, Ingredient, WeekPlan
from gusteau.planner.quantity import Dimension, Unit, format_number, parse_package, to_quantity

_PORTION_KCAL = (100, 1200)
"""What one portion of anything may reasonably give, from a small breakfast to a feast."""

_WHOLE_PIECE = 30
"""Grams. A lighter piece in the food table is a slice or a clove, not what a pack holds."""

_UNITS = {Dimension.MASS: Unit.G, Dimension.VOLUME: Unit.ML, Dimension.COUNT: Unit.ST}


def tidy_plan(plan: WeekPlan, context: PlanContext) -> tuple[WeekPlan, tuple[str, ...]]:
    """``plan`` with its small slips corrected, and a sentence about each correction."""
    foods = load_foods()
    fixes: list[str] = []
    names: set[str] = set()
    dishes: list[Dish] = []
    for dish in plan.dishes:
        name = _free_name(dish.name, names)
        names.add(name_key(name))
        if name != dish.name:
            fixes.append(f"Another dish called {dish.name} is now {name}.")
        found = [_ingredient(ingredient, context, foods) for ingredient in dish.ingredients]
        fixes += [f"{name}: {fix}" for _, fixed in found for fix in fixed]
        tidied = dish.model_copy(update={"name": name, "ingredients": [i for i, _ in found]})
        tidied, fix = _portions(tidied, context, foods)
        if fix:
            fixes.append(f"{name}: {fix}")
        dishes.append(tidied)
    return (plan.model_copy(update={"dishes": dishes}) if fixes else plan), tuple(fixes)


def _free_name(name: str, taken: set[str]) -> str:
    """``name``, or "name (2)" if another dish has it."""
    free, number = name, 1
    while name_key(free) in taken:
        number += 1
        free = f"{name} ({number})"
    return free


def _ingredient(
    ingredient: Ingredient, context: PlanContext, foods: FoodTable
) -> tuple[Ingredient, list[str]]:
    """The ingredient with a source that exists and a unit the store can be paid for."""
    fixes: list[str] = []
    name, source = ingredient.name, ingredient.source.strip().casefold()
    in_pantry = name_key(name) in {name_key(item) for item in context.pantry}
    if source == PANTRY and not in_pantry:
        ingredient = ingredient.model_copy(update={"source": BUY})
        fixes.append(f"{name} is not in the pantry, so it is bought.")
    elif name_key(source) == name_key(name) and not context.catalogue.get(source):
        # The name again instead of a source. An unknown id such as "c99" is left alone: the
        # model meant an offer, and only the model knows which.
        ingredient = ingredient.model_copy(update={"source": PANTRY if in_pantry else BUY})
        place = "taken from the pantry" if in_pantry else "bought"
        fixes.append(f"{name} had no source, so it is {place}.")
    offer = offer_of(ingredient, context)
    if offer and unit_problem(source, offer, ingredient):
        converted = _in_sold_unit(ingredient, offer, foods)
        if converted:
            fixes.append(
                f"{name} is given as {_amount(converted)} instead of {_amount(ingredient)}."
            )
            ingredient = converted
    return ingredient, fixes


def _amount(ingredient: Ingredient) -> str:
    return f"{format_number(Decimal(str(ingredient.amount)))} {ingredient.unit}"


def _in_sold_unit(ingredient: Ingredient, offer: Offer, foods: FoodTable) -> Ingredient | None:
    """The same amount in the kind of unit the offer is sold by, or None if that is a guess.

    The food table says what a decilitre and a piece weigh. Pieces are only trusted where
    they cannot be whole packages: "1 st" of pasta sold in bags may be a bag, an item
    without a package size may hold anything, and a "3-pack" of bacon is not three slices.
    """
    quantity = to_quantity(Decimal(str(ingredient.amount)), ingredient.unit)
    food = foods.find(ingredient.name) or foods.find(offer.name)
    if quantity is None or food is None:
        return None
    package, dimension = parse_package(offer.package), sold_by(offer)[0]
    if quantity.dimension is Dimension.COUNT and package:
        return None
    if dimension is Dimension.COUNT:
        multipack = package is not None and package.amount > 1
        if not multipack or (food.g_per_st or 0) < _WHOLE_PIECE:
            return None
    grams = food.grams(quantity)
    amount = food.amount(grams, dimension) if grams else None
    if amount is None:
        return None
    if dimension is Dimension.COUNT and amount < 3:
        amount = max(_whole(amount * 2) / 2, Decimal("0.5"))
    else:
        amount = max(_whole(amount), Decimal(1))
    return ingredient.model_copy(update={"amount": float(amount), "unit": _UNITS[dimension]})


def _whole(value: Decimal) -> Decimal:
    return value.quantize(Decimal(1), rounding=ROUND_HALF_UP)


def _portions(dish: Dish, context: PlanContext, foods: FoodTable) -> tuple[Dish, str]:
    """The dish with a portion for everyone at every meal it is eaten at.

    Too few portions mean one of two things: the recipe is for a single occasion and must
    be made larger, or it is large enough and only the number is wrong. The energy in a
    portion shows which, if one reading gives a normal portion and the other does not.
    """
    needed = context.preferences.people * len(dish.servings)
    if not dish.portions < needed <= MAX_PORTIONS:
        return dish, ""
    found = nutrition(WeekPlan(summary="", dishes=[dish]), context, foods)
    if found.recognised < MIN_RECOGNISED:
        return dish, ""
    low, high = _PORTION_KCAL
    times = Decimal(needed) / dish.portions
    [(_, kcal)] = found.kcal_per_portion
    too_small, already_enough = low <= kcal <= high, low <= kcal / times <= high
    if too_small == already_enough:
        return dish, ""
    tidied = dish.model_copy(update={"portions": needed})
    fix = f"it makes {needed} portions, not {dish.portions}"
    if already_enough:
        return tidied, f"{fix}."
    larger = [
        i.model_copy(update={"amount": float(Decimal(str(i.amount)) * times)})
        for i in dish.ingredients
    ]
    fix += f", with {format_number(times)} times as much of everything."
    return tidied.model_copy(update={"ingredients": larger}), fix
