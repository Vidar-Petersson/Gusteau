"""A saved plan for reading: the week at a glance, cooking days, shopping list, recipes.

``plan_view`` works out every text the plan shows, and ``render_plan`` lays it out as
Markdown; the web page lays out the same view as HTML, so the two never disagree.

The plan is written for the person who cooks it, in Swedish like the dishes and the
store's products. Everything here is computed from the saved plan, so an old plan reads
the same however the offers have changed since.
"""

from dataclasses import dataclass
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


@dataclass(frozen=True, slots=True)
class CookingDay:
    when: str
    minutes: int
    dishes: tuple[str, ...]
    """Each dish with its portions and what to freeze."""


@dataclass(frozen=True, slots=True)
class Item:
    """One line of the shopping list."""

    key: str
    """Stable within a plan, for remembering what has been bought: "offer:c3", "other:lök"."""
    text: str


@dataclass(frozen=True, slots=True)
class Section:
    """A store's part of the shopping list, or the part to buy anywhere."""

    name: str
    items: tuple[Item, ...]
    total: str | None


@dataclass(frozen=True, slots=True)
class Recipe:
    name: str
    about: str
    """Portions, time, when it is cooked and eaten."""
    ingredients: tuple[str, ...]
    steps: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class PlanView:
    title: str
    summary: str
    week_header: tuple[str, ...]
    week: tuple[tuple[str, ...], ...]
    """One row per day: the day, then the dish at each meal."""
    cooking: tuple[CookingDay, ...]
    fresh: str | None
    """Dishes made at the meal itself, with their times."""
    shopping: tuple[Section, ...]
    total: str
    total_note: str
    """What the total leaves out, e.g. ", plus 3 varor till ordinarie pris"."""
    recipes: tuple[Recipe, ...]
    source: str


def _week(
    saved: SavedPlan, context: PlanContext
) -> tuple[tuple[str, ...], tuple[tuple[str, ...], ...]]:
    meals = [m for m in Meal if m in saved.preferences.meals]
    eaten = {(s.day, s.meal): d.name for d in saved.plan.dishes for s in d.servings}
    rows: list[tuple[str, ...]] = []
    for day in context.days:
        cells: list[str] = []
        for meal in meals:
            name = eaten.get((day, meal), "-")
            box = meal is Meal.LUNCH and day in saved.preferences.lunchbox_days
            cells.append(f"{name} (låda)" if box and name != "-" else name)
        label = f"{_DAYS[day][:3].capitalize()} {_date(context.date_of(day))}"
        rows.append((label, *cells))
    return ("Dag", *(_MEALS[m].capitalize() for m in meals)), tuple(rows)


def _frozen(dish: Dish, saved: SavedPlan, context: PlanContext) -> list[Weekday]:
    """Days whose portions of ``dish`` wait longer than the fridge allows."""
    if dish.cooked_on is None:
        return []
    cooked = context.days.index(dish.cooked_on)
    limit = saved.preferences.max_fridge_days
    return [s.day for s in dish.servings if context.days.index(s.day) - cooked > limit]


def _cooking(saved: SavedPlan, context: PlanContext) -> tuple[CookingDay, ...]:
    people = saved.preferences.people
    days: list[CookingDay] = []
    for day in context.days:
        dishes = [d for d in saved.plan.dishes if d.cooked_on is day]
        if not dishes:
            continue
        parts: list[str] = []
        for dish in dishes:
            part = f"{dish.name} ({_count(dish.portions, 'portion', 'portioner')})"
            if frozen := _frozen(dish, saved, context):
                frozen_days = ", ".join(_DAYS[d] for d in frozen)
                frozen_portions = _count(len(frozen) * people, "portion", "portioner")
                part += f"; frys {frozen_portions} till {frozen_days}"
            parts.append(part)
        when = f"{_DAYS[day].capitalize()} {_date(context.date_of(day))}"
        days.append(CookingDay(when, sum(d.active_minutes for d in dishes), tuple(parts)))
    return tuple(days)


def _fresh(saved: SavedPlan) -> str | None:
    fresh = [d for d in saved.plan.dishes if d.cooked_on is None]
    return ", ".join(f"{d.name} ({d.active_minutes} min)" for d in fresh) or None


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
    return f"{product}: {amount} ({deal}){cost}{extra}"


def _shopping(shopping: ShoppingList) -> tuple[Section, ...]:
    sections: list[Section] = []
    for chain in sorted(Chain):  # the order the model saw the offers in
        if not (offers := shopping.for_chain(chain)):
            continue
        items = tuple(Item(f"offer:{line.offer_id}", _offer_line(line)) for line in offers)
        unpriced = shopping.unpriced(chain)
        note = f" (+ {unpriced} utan känt pris)" if unpriced else ""
        total = f"Summa {_CHAINS[chain]}: {kronor(shopping.total(chain))}{note}"
        sections.append(Section(_CHAINS[chain], items, total))
    if shopping.other:
        items = tuple(
            Item(
                f"other:{other.name.casefold()}",
                f"{other.name}: " + " + ".join(str(amount) for amount in other.amounts),
            )
            for other in shopping.other
        )
        sections.append(Section("Övrigt (ordinarie pris, valfri butik)", items, None))
    return tuple(sections)


def _total_note(shopping: ShoppingList) -> str:
    note = ""
    if shopping.unpriced():
        note += f", plus {_count(shopping.unpriced(), 'erbjudande', 'erbjudanden')} utan känt pris"
    if shopping.other:
        note += f", plus {_count(len(shopping.other), 'vara', 'varor')} till ordinarie pris"
    return note


def _recipe(dish: Dish, saved: SavedPlan, context: PlanContext) -> Recipe:
    when = f"lagas {_DAYS[dish.cooked_on]}" if dish.cooked_on else "görs färskt"
    meal_order = list(Meal)
    servings = sorted(
        dish.servings, key=lambda s: (context.days.index(s.day), meal_order.index(s.meal))
    )
    meals = ", ".join(f"{_DAYS[s.day][:3]} {_MEALS[s.meal]}" for s in servings)
    about = (
        f"{_count(dish.portions, 'portion', 'portioner')} · {dish.active_minutes} min · {when} · "
        f"äts {meals}"
    )
    ingredients: list[str] = []
    for ingredient in dish.ingredients:
        source = ingredient.source.strip().casefold()
        where = ""
        if source == PANTRY:
            where = " (skafferiet)"
        elif source != BUY and (offer := saved.offers.get(source)):
            where = f" ({_CHAINS[offer.chain]}, erbjudande)"
        ingredients.append(
            f"{_amount(ingredient.amount, ingredient.unit)} {ingredient.name}{where}"
        )
    return Recipe(dish.name, about, tuple(ingredients), tuple(dish.steps))


def plan_view(saved: SavedPlan) -> PlanView:
    """Every text the plan shows, ready to lay out."""
    # Only the dates are needed here; the plan was checked against its offers when made.
    context = PlanContext(saved.start, saved.preferences, Catalogue({}), pantry=())
    first, last = saved.start, context.date_of(context.days[-1])
    shopping = shopping_list(saved.plan, saved.offers)
    header, week = _week(saved, context)
    return PlanView(
        title=f"Veckomeny {_long_date(first)} till {_long_date(last)} {last.year}",
        summary=saved.plan.summary,
        week_header=header,
        week=week,
        cooking=_cooking(saved, context),
        fresh=_fresh(saved),
        shopping=_shopping(shopping),
        total=f"Erbjudanden totalt: {kronor(shopping.total())}",
        total_note=_total_note(shopping),
        recipes=tuple(_recipe(dish, saved, context) for dish in saved.plan.dishes),
        source=saved.source,
    )


def _row(cells: tuple[str, ...]) -> str:
    return "| " + " | ".join(cells) + " |"


def render_plan(saved: SavedPlan) -> str:
    """The whole plan as Markdown."""
    view = plan_view(saved)
    lines = [f"# {view.title}", "", view.summary, ""]
    lines += [_row(view.week_header), "|---" * len(view.week_header) + "|"]
    lines += [_row(row) for row in view.week]
    lines += ["", "## Matlagning", ""]
    lines += [
        f"- **{day.when}** ({day.minutes} min): " + "; ".join(day.dishes) for day in view.cooking
    ]
    if view.fresh:
        lines.append(f"- **Görs färskt vid måltiden:** {view.fresh}")
    lines += ["", "## Inköpslista", ""]
    for section in view.shopping:
        lines.append(f"### {section.name}")
        lines += [f"- [ ] {item.text}" for item in section.items]
        lines += ["", section.total, ""] if section.total else [""]
    lines.append(f"**{view.total}**{view.total_note}.")
    lines += ["", "## Recept"]
    for recipe in view.recipes:
        lines += ["", f"### {recipe.name}", recipe.about, ""]
        lines += [f"- {ingredient}" for ingredient in recipe.ingredients]
        lines.append("")
        lines += [f"{n}. {step}" for n, step in enumerate(recipe.steps, start=1)]
    lines += ["", f"_Planerad av {view.source}._"]
    return "\n".join(lines) + "\n"
