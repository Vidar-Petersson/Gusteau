"""What code can say about an accepted plan: its cost, its nutrition and its variety.

Real plans leave out the price of things that are not on offer. For comparing models
that would be misleading, since a plan that ignored every offer would look free, so here
they get a rough price from the food table.
"""

from dataclasses import dataclass
from decimal import Decimal

from gusteau.evals.foods import Food, FoodTable
from gusteau.offers.models import DealKind, Offer
from gusteau.planner import (
    BUY,
    PANTRY,
    Ingredient,
    OfferLine,
    PlanContext,
    Quantity,
    WeekPlan,
    parse_package,
    shopping_list,
)
from gusteau.planner.agent import used_offers
from gusteau.planner.quantity import Dimension, to_quantity
from gusteau.preferences import Meal

_DAYS = 7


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


def _amount(ingredient: Ingredient, offer: Offer | None) -> Quantity | None:
    """How much of it the dish needs, with ``förp`` turned into what the package holds."""
    amount = Decimal(str(ingredient.amount))
    if quantity := to_quantity(amount, ingredient.unit):
        return quantity
    package = parse_package(offer.package) if offer else None
    if package:
        return Quantity(package.amount * amount, package.dimension)
    return Quantity(amount, Dimension.COUNT) if offer else None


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
    people = context.preferences.people
    offers = used_offers(plan, context.catalogue)
    shopping = shopping_list(plan, offers)
    kronor = sum(
        (
            line.cost if line.cost is not None else _unpriced_offer(line, foods) or Decimal(0)
            for line in shopping.offers
        ),
        Decimal(0),
    )
    kcal = protein = Decimal(0)
    known = total = 0
    for dish in plan.dishes:
        eaten = Decimal(people * len(dish.servings)) / dish.portions
        for ingredient in dish.ingredients:
            source = ingredient.source.strip().casefold()
            offer = None if source in (BUY, PANTRY) else offers.get(source)
            food = foods.find(ingredient.name) or (foods.find(offer.name) if offer else None)
            quantity = _amount(ingredient, offer)
            grams = food.grams(quantity) if food and quantity else None
            total += 1
            if food is None or grams is None:
                continue
            known += 1
            portions = grams * food.edible / 100 * eaten  # of 100 g
            kcal += food.kcal * portions
            protein += food.protein * portions
            if source == BUY:
                kronor += food.kr_per_kg * grams / 1000
    main_meals = {Meal.LUNCH, Meal.DINNER}
    person_days = people * _DAYS
    return Measures(
        kronor=kronor / person_days,
        kcal=kcal / person_days,
        protein=protein / person_days,
        dishes=sum(any(s.meal in main_meals for s in dish.servings) for dish in plan.dishes),
        offers=len(offers),
        recognised=Decimal(known) / total if total else Decimal(0),
    )


def unknown_ingredients(plan: WeekPlan, context: PlanContext, foods: FoodTable) -> list[str]:
    """The ingredients the food table is missing, for filling its gaps."""
    offers = used_offers(plan, context.catalogue)
    missing: list[str] = []
    for ingredient in (i for dish in plan.dishes for i in dish.ingredients):
        offer = offers.get(ingredient.source.strip().casefold())
        food = foods.find(ingredient.name) or (foods.find(offer.name) if offer else None)
        quantity = _amount(ingredient, offer)
        if food is None:
            missing.append(ingredient.name)
        elif quantity is None or food.grams(quantity) is None:
            missing.append(f"{ingredient.name} ({ingredient.unit})")
    return missing
