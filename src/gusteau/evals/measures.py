"""What code can say about an accepted plan: its cost, its nutrition and its variety.

Real plans leave out the price of things that are not on offer. For comparing models
that would be misleading, since a plan that ignored every offer would look free, so here
they get a rough price from the food table.
"""

import re
from dataclasses import dataclass
from decimal import Decimal

from gusteau.offers.models import DealKind
from gusteau.planner import (
    BUY,
    OfferLine,
    PlanContext,
    Quantity,
    WeekPlan,
    parse_package,
    shopping_list,
)
from gusteau.planner.agent import used_offers
from gusteau.planner.foods import Food, FoodTable
from gusteau.planner.nutrition import DAYS, amount_of, nutrition, offer_of
from gusteau.planner.quantity import Dimension
from gusteau.preferences import Meal


@dataclass(frozen=True, slots=True)
class Measures:
    """Per person and day where nothing else is said."""

    kronor: Decimal
    """What the week's shopping costs: offers in whole packages, the rest at the table's
    price for the amount used. The pantry is free."""
    kcal: Decimal
    protein: Decimal
    dishes: int
    """Different dishes for lunch and dinner during the week."""
    offers: int
    """Offers the plan uses."""
    recognised: Decimal
    """Share of the ingredients that the food table knows, 0 to 1. The rest count as
    nothing in the three numbers above, so a low share makes them too low."""

    @property
    def kronor_per_1000_kcal(self) -> Decimal:
        """What the food costs for how much of it there is. A plan with small portions is
        cheap per day without being good at finding cheap food."""
        return self.kronor / self.kcal * 1000 if self.kcal else Decimal(0)


def _price(food: Food | None, quantity: Quantity | None) -> Decimal | None:
    grams = food.grams(quantity) if food and quantity else None
    return food.kr_per_kg * grams / 1000 if food and grams is not None else None


def _unpriced_offer(line: OfferLine, foods: FoodTable) -> Decimal | None:
    """About what an offer without a price of its own costs: "25 % rabatt", "3 för 2"."""
    package = parse_package(line.offer.package)
    if line.loose:
        quantity = line.loose
    elif package:
        quantity = Quantity(package.amount * (line.packages or 1), package.dimension)
    else:
        quantity = Quantity(Decimal(line.packages or 1), Dimension.COUNT)
    regular = _price(foods.find(line.offer.name), quantity)
    if regular is None:
        return None
    deal = line.offer.deal
    match deal.kind:
        case DealKind.PERCENT if deal.amount is not None:
            return regular * (100 - deal.amount) / 100
        case DealKind.BUY_X_PAY_Y if deal.pay_quantity and line.packages:
            free = line.packages // deal.quantity * (deal.quantity - deal.pay_quantity)
            return regular * (line.packages - free) / line.packages
        case _:
            return regular


def measure(plan: WeekPlan, context: PlanContext, foods: FoodTable) -> Measures:
    """Work out the measures of a plan that passed every check."""
    offers = used_offers(plan, context.catalogue)
    kronor = sum(
        (
            line.cost if line.cost is not None else _unpriced_offer(line, foods) or Decimal(0)
            for line in shopping_list(plan, offers).offers
        ),
        Decimal(0),
    )
    for ingredient in (i for dish in plan.dishes for i in dish.ingredients):
        if ingredient.source.strip().casefold() == BUY:
            quantity = amount_of(ingredient, None)
            kronor += _price(foods.find(ingredient.name), quantity) or Decimal(0)
    eaten = nutrition(plan, context, foods)
    main_meals = {Meal.LUNCH, Meal.DINNER}
    return Measures(
        kronor=kronor / (context.preferences.people * DAYS),
        kcal=eaten.kcal,
        protein=eaten.protein,
        dishes=len(
            {
                re.sub(r" \(\d+\)$", "", dish.name)  # "Soppa (2)" is the same soup again
                for dish in plan.dishes
                if any(s.meal in main_meals for s in dish.servings)
            }
        ),
        offers=len(offers),
        recognised=eaten.recognised,
    )


def unknown_ingredients(plan: WeekPlan, context: PlanContext, foods: FoodTable) -> list[str]:
    """The ingredients the food table is missing, for filling its gaps."""
    missing: list[str] = []
    for ingredient in (i for dish in plan.dishes for i in dish.ingredients):
        offer = offer_of(ingredient, context)
        food = foods.find(ingredient.name) or (foods.find(offer.name) if offer else None)
        quantity = amount_of(ingredient, offer)
        if food is None:
            missing.append(ingredient.name)
        elif quantity is None or food.grams(quantity) is None:
            missing.append(f"{ingredient.name} ({ingredient.unit})")
    return missing
