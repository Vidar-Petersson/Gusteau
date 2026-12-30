"""The shopping list and what it costs, computed from the plan in code.

The model says how much of each offer the recipes need; this module works out how many
packages to buy and what they cost under the offer's deal. Items that are not on offer
are listed without a price, since Gusteau does not know regular prices yet.
"""

import math
from collections import defaultdict
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from gusteau.offers.models import Chain, DealKind, Offer
from gusteau.planner.plan import BUY, Ingredient, WeekPlan
from gusteau.planner.quantity import Dimension, Quantity, Unit, parse_package, to_quantity

_ORE = Decimal("0.01")

_TAP = {"vatten", "kokvatten", "kallt vatten", "varmt vatten", "ljummet vatten", "kokande vatten"}
"""Ingredients that nobody buys, though a model may list them."""


def _price_unit(offer: Offer) -> Quantity | None:
    """For a price per kg, litre or piece: one such unit (1 kg is 1000 g)."""
    if offer.deal.kind is not DealKind.PER_UNIT or not offer.deal.unit:
        return None
    return parse_package(f"1 {offer.deal.unit}")


def _sold_as(offer: Offer) -> str:
    """How the offer is sold, in words, for messages to the model."""
    if package := parse_package(offer.package):
        return f"in packages of {package}"
    if price_unit := _price_unit(offer):
        return f"loose, priced per {offer.deal.unit} ({price_unit.dimension} amounts)"
    return "per item, with no package size given"


def sold_by(offer: Offer) -> tuple[Dimension, bool]:
    """The kind of amount an ingredient from this offer takes, and whether ``förp`` works too."""
    package = parse_package(offer.package)
    if package:
        return package.dimension, True
    price_unit = _price_unit(offer)
    if price_unit:
        return price_unit.dimension, price_unit.dimension is Dimension.COUNT
    return Dimension.COUNT, True


def unit_problem(offer_id: str, offer: Offer, ingredient: Ingredient) -> str | None:
    """Why code cannot cost ``ingredient`` from this offer in its unit, or None if it can."""
    dimension, packages_ok = sold_by(offer)
    if ingredient.unit is Unit.FORP:
        if packages_ok:
            return None
    else:
        quantity = to_quantity(Decimal(1), ingredient.unit)
        if quantity and quantity.dimension is dimension:
            return None
    allowed = {
        Dimension.MASS: "g or kg",
        Dimension.VOLUME: "ml, dl or l",
        Dimension.COUNT: "st",
    }[dimension]
    if packages_ok and dimension is not Dimension.COUNT:
        allowed += ", or förp for whole packages"
    return (
        f"{offer_id} ({offer.name}) is sold {_sold_as(offer)}, so give "
        f"{ingredient.name} in {allowed}, not {ingredient.unit}."
    )


@dataclass(frozen=True, slots=True)
class OfferLine:
    """One offer to buy."""

    offer_id: str
    offer: Offer
    packages: int | None
    """Packages or items to buy, or None when bought loose by weight."""
    loose: Quantity | None
    """The amount to weigh up, for loose goods priced per kg or litre."""
    cost: Decimal | None
    """In kronor, or None if the deal gives no price (a percentage off, 3 for 2)."""
    approximate: bool
    """The cost depends on a package size such as "ca 900 g"."""
    extra: int
    """Items bought beyond the need to get the multi-buy price ("3 för 25 kr")."""
    dishes: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class OtherLine:
    """Something to buy that is not on offer, with the total the recipes need."""

    name: str
    amounts: tuple[Quantity | str, ...]
    """One amount per kind of unit, e.g. 3 st and 200 g of onion."""
    dishes: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ShoppingList:
    offers: tuple[OfferLine, ...]
    other: tuple[OtherLine, ...]

    def for_chain(self, chain: Chain) -> tuple[OfferLine, ...]:
        return tuple(line for line in self.offers if line.offer.chain is chain)

    def total(self, chain: Chain | None = None) -> Decimal:
        """The cost of the priced offers, in kronor."""
        lines = self.offers if chain is None else self.for_chain(chain)
        return sum((line.cost for line in lines if line.cost is not None), Decimal(0))

    def unpriced(self, chain: Chain | None = None) -> int:
        """Offers whose deal gives no price."""
        lines = self.offers if chain is None else self.for_chain(chain)
        return sum(1 for line in lines if line.cost is None)


def _offer_line(
    offer_id: str, offer: Offer, needs: list[Ingredient], dishes: tuple[str, ...]
) -> OfferLine:
    deal = offer.deal
    package = parse_package(offer.package)
    price_unit = _price_unit(offer)
    whole = sum((Decimal(str(i.amount)) for i in needs if i.unit is Unit.FORP), Decimal(0))
    amounts = [q for i in needs if (q := to_quantity(Decimal(str(i.amount)), i.unit))]
    measured = sum((q.amount for q in amounts), Decimal(0))

    packages: int | None
    loose: Quantity | None = None
    if package:
        packages = max(1, math.ceil(whole + measured / package.amount))
    elif price_unit and price_unit.dimension is not Dimension.COUNT:
        packages, loose = None, Quantity(measured, price_unit.dimension)
    else:
        packages = max(1, math.ceil(whole + measured))

    cost: Decimal | None = None
    approximate, extra = False, 0
    match deal.kind:
        case DealKind.PER_UNIT if deal.amount is not None and price_unit:
            if price_unit.dimension is Dimension.COUNT and packages is not None:
                cost = deal.amount * packages
            elif loose is not None:
                cost = deal.amount * loose.amount / price_unit.amount
            elif package and packages is not None and package.dimension is price_unit.dimension:
                cost = deal.amount * packages * package.amount / price_unit.amount
                approximate = package.approximate
        case DealKind.FIXED if deal.amount is not None and packages is not None:
            bought = math.ceil(packages / deal.quantity) * deal.quantity
            cost = deal.amount * bought / deal.quantity
            extra, packages = bought - packages, bought
        case _:
            pass
    if cost is not None:
        cost = cost.quantize(_ORE, rounding=ROUND_HALF_UP)
    return OfferLine(offer_id, offer, packages, loose, cost, approximate, extra, dishes)


def _other_line(name: str, needs: list[Ingredient], dishes: tuple[str, ...]) -> OtherLine:
    totals: dict[Dimension, Decimal] = defaultdict(Decimal)
    packages = Decimal(0)
    for ingredient in needs:
        quantity = to_quantity(Decimal(str(ingredient.amount)), ingredient.unit)
        if quantity is None:
            packages += Decimal(str(ingredient.amount))
        else:
            totals[quantity.dimension] += quantity.amount
    amounts: list[Quantity | str] = [Quantity(totals[d], d) for d in sorted(totals)]
    if packages:
        amounts.append(f"{packages.normalize():f} förp")
    return OtherLine(name, tuple(amounts), dishes)


def shopping_list(plan: WeekPlan, offers: dict[str, Offer]) -> ShoppingList:
    """What to buy for ``plan``. ``offers`` holds at least every offer the plan names.

    Pantry items and tap water are left out. Everything else not on offer is grouped by
    name, ignoring case, in the order it first appears.
    """
    by_offer: dict[str, list[Ingredient]] = defaultdict(list)
    by_name: dict[str, list[Ingredient]] = defaultdict(list)
    names: dict[str, str] = {}
    dishes: dict[str, list[str]] = defaultdict(list)
    for dish in plan.dishes:
        for ingredient in dish.ingredients:
            source = ingredient.source.strip().casefold()
            if source == BUY:
                key = " ".join(ingredient.name.split()).casefold()
                if key in _TAP:
                    continue
                names.setdefault(key, " ".join(ingredient.name.split()))
                by_name[key].append(ingredient)
                key = f"buy:{key}"
            elif source in offers:
                by_offer[source].append(ingredient)
                key = source
            else:
                continue  # the pantry
            if dish.name not in dishes[key]:
                dishes[key].append(dish.name)
    offer_lines = [
        _offer_line(offer_id, offers[offer_id], needs, tuple(dishes[offer_id]))
        for offer_id, needs in by_offer.items()
    ]
    order = {offer_id: n for n, offer_id in enumerate(offers)}
    offer_lines.sort(key=lambda line: order[line.offer_id])
    other_lines = [
        _other_line(names[key], needs, tuple(dishes[f"buy:{key}"]))
        for key, needs in by_name.items()
    ]
    return ShoppingList(tuple(offer_lines), tuple(other_lines))
