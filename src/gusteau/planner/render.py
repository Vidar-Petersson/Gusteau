"""A saved plan as Markdown: the week at a glance, cooking days, shopping list, recipes.

The plan is written for the person who cooks it, in Swedish like the dishes and the
store's products. Everything here is computed from the saved plan, so an old plan reads
the same however the offers have changed since.
"""

from datetime import date
from decimal import Decimal

from gusteau.offers.models import Chain
from gusteau.planner.catalogue import Catalogue
from gusteau.planner.check import PlanContext
from gusteau.planner.costing import OfferLine, ShoppingList, shopping_list
from gusteau.planner.plan import BUY, PANTRY, Dish
from gusteau.planner.quantity import format_number, parse_package
from gusteau.planner.store import SavedPlan
from gusteau.preferences import Meal, Weekday

_DAYS = {
    Weekday.MONDAY: "måndag",
    Weekday.TUESDAY: "tisdag",
    Weekday.WEDNESDAY: "onsdag",
    Weekday.THURSDAY: "torsdag",
    Weekday.FRIDAY: "fredag",
    Weekday.SATURDAY: "lördag",
    Weekday.SUNDAY: "söndag",
}
_MEALS = {Meal.BREAKFAST: "frukost", Meal.LUNCH: "lunch", Meal.DINNER: "middag"}
_MONTHS = [
    "januari",
    "februari",
    "mars",
    "april",
    "maj",
    "juni",
    "juli",
    "augusti",
    "september",
    "oktober",
    "november",
    "december",
]
_CHAINS = {Chain.COOP: "Coop", Chain.ICA: "ICA"}


def kronor(amount: Decimal) -> str:
    """ "25 kr", "80,91 kr", "1 234,50 kr"."""
    whole = amount == amount.to_integral_value()
    text = f"{amount:,.0f}" if whole else f"{amount:,.2f}"
    return text.replace(",", " ").replace(".", ",") + " kr"


def _count(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def _date(on: date) -> str:
    return f"{on.day}/{on.month}"


def _long_date(on: date) -> str:
    return f"{on.day} {_MONTHS[on.month - 1]}"


def _amount(amount: float, unit: str) -> str:
    return f"{format_number(Decimal(str(amount)))} {unit}"


def _week(saved: SavedPlan, context: PlanContext) -> list[str]:
    meals = [m for m in Meal if m in saved.preferences.meals]
    eaten = {(s.day, s.meal): d.name for d in saved.plan.dishes for s in d.servings}
    lines = [
        "| Dag | " + " | ".join(_MEALS[m].capitalize() for m in meals) + " |",
        "|---" * (len(meals) + 1) + "|",
    ]
    for day in context.days:
        cells: list[str] = []
        for meal in meals:
            name = eaten.get((day, meal), "-")
            box = meal is Meal.LUNCH and day in saved.preferences.lunchbox_days
            cells.append(f"{name} (låda)" if box and name != "-" else name)
        label = f"{_DAYS[day][:3].capitalize()} {_date(context.date_of(day))}"
        lines.append(f"| {label} | " + " | ".join(cells) + " |")
    return lines


def _frozen(dish: Dish, saved: SavedPlan, context: PlanContext) -> list[Weekday]:
    """Days whose portions of ``dish`` wait longer than the fridge allows."""
    if dish.cooked_on is None:
        return []
    cooked = context.days.index(dish.cooked_on)
    limit = saved.preferences.max_fridge_days
    return [s.day for s in dish.servings if context.days.index(s.day) - cooked > limit]


def _cooking(saved: SavedPlan, context: PlanContext) -> list[str]:
    people = saved.preferences.people
    lines: list[str] = []
    for day in context.days:
        dishes = [d for d in saved.plan.dishes if d.cooked_on is day]
        if not dishes:
            continue
        minutes = sum(d.active_minutes for d in dishes)
        when = f"{_DAYS[day].capitalize()} {_date(context.date_of(day))}"
        parts: list[str] = []
        for dish in dishes:
            part = f"{dish.name} ({_count(dish.portions, 'portion', 'portioner')})"
            if frozen := _frozen(dish, saved, context):
                days = ", ".join(_DAYS[d] for d in frozen)
                frozen_portions = _count(len(frozen) * people, "portion", "portioner")
                part += f"; frys {frozen_portions} till {days}"
            parts.append(part)
        lines.append(f"- **{when}** ({minutes} min): " + "; ".join(parts))
    fresh = [d for d in saved.plan.dishes if d.cooked_on is None]
    if fresh:
        listed = ", ".join(f"{d.name} ({d.active_minutes} min)" for d in fresh)
        lines.append(f"- **Görs färskt vid måltiden:** {listed}")
    return lines


def _offer_line(line: OfferLine) -> str:
    offer = line.offer
    product = f"{offer.name} ({offer.brand})" if offer.brand else offer.name
    if offer.package:
        product += f", {offer.package}"
    if line.loose is not None:
        amount = f"{line.loose} lösvikt"
    elif parse_package(offer.package):
        amount = f"{line.packages} förp"
    else:
        amount = f"{line.packages} st"
    deal = offer.deal.text + (" (medlemspris)" if offer.member_only else "")
    if line.cost is None:
        cost = ", pris okänt"
    else:
        cost = " = " + ("ca " if line.approximate else "") + kronor(line.cost)
        if offer.deal.deposit:
            cost += " + pant"
    extra = f" ({line.extra} extra för att få priset)" if line.extra else ""
    return f"- [ ] {product}: {amount} ({deal}){cost}{extra}"


def _shopping(shopping: ShoppingList) -> list[str]:
    lines: list[str] = []
    for chain in sorted(Chain):  # the order the model saw the offers in
        if not (offers := shopping.for_chain(chain)):
            continue
        lines.append(f"### {_CHAINS[chain]}")
        lines += [_offer_line(line) for line in offers]
        unpriced = shopping.unpriced(chain)
        note = f" (+ {unpriced} utan känt pris)" if unpriced else ""
        lines += ["", f"Summa {_CHAINS[chain]}: {kronor(shopping.total(chain))}{note}", ""]
    if shopping.other:
        lines.append("### Övrigt (ordinarie pris, valfri butik)")
        for other in shopping.other:
            amounts = " + ".join(str(amount) for amount in other.amounts)
            lines.append(f"- [ ] {other.name}: {amounts}")
        lines.append("")
    total = f"**Erbjudanden totalt: {kronor(shopping.total())}**"
    if shopping.unpriced():
        unpriced = _count(shopping.unpriced(), "erbjudande", "erbjudanden")
        total += f", plus {unpriced} utan känt pris"
    if shopping.other:
        total += f", plus {_count(len(shopping.other), 'vara', 'varor')} till ordinarie pris"
    lines.append(total + ".")
    return lines


def _recipe(dish: Dish, saved: SavedPlan, context: PlanContext) -> list[str]:
    when = f"lagas {_DAYS[dish.cooked_on]}" if dish.cooked_on else "görs färskt"
    meal_order = list(Meal)
    servings = sorted(
        dish.servings, key=lambda s: (context.days.index(s.day), meal_order.index(s.meal))
    )
    meals = ", ".join(f"{_DAYS[s.day][:3]} {_MEALS[s.meal]}" for s in servings)
    lines = [
        f"### {dish.name}",
        f"{_count(dish.portions, 'portion', 'portioner')} · {dish.active_minutes} min · {when} · "
        f"äts {meals}",
        "",
    ]
    for ingredient in dish.ingredients:
        source = ingredient.source.strip().casefold()
        where = ""
        if source == PANTRY:
            where = " (skafferiet)"
        elif source != BUY and (offer := saved.offers.get(source)):
            where = f" ({_CHAINS[offer.chain]}, erbjudande)"
        amount = _amount(ingredient.amount, ingredient.unit)
        lines.append(f"- {amount} {ingredient.name}{where}")
    lines.append("")
    lines += [f"{n}. {step}" for n, step in enumerate(dish.steps, start=1)]
    return lines


def render_plan(saved: SavedPlan) -> str:
    """The whole plan as Markdown."""
    # Only the dates are needed here; the plan was checked against its offers when made.
    context = PlanContext(saved.start, saved.preferences, Catalogue({}), pantry=())
    first, last = saved.start, context.date_of(context.days[-1])
    shopping = shopping_list(saved.plan, saved.offers)
    lines = [
        f"# Veckomeny {_long_date(first)} till {_long_date(last)} {last.year}",
        "",
        saved.plan.summary,
        "",
        *_week(saved, context),
        "",
        "## Matlagning",
        "",
        *_cooking(saved, context),
        "",
        "## Inköpslista",
        "",
        *_shopping(shopping),
        "",
        "## Recept",
    ]
    for dish in saved.plan.dishes:
        lines += ["", *_recipe(dish, saved, context)]
    lines += ["", f"_Planerad av {saved.source}._"]
    return "\n".join(lines) + "\n"
