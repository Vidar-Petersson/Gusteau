"""What the planner tells the model: fixed instructions, then this week's facts.

The system prompt never changes, so it is cached along with the tool schema. The first
user message holds the week: dates, preferences, pantry, season, recent dishes and every
usable offer. It is the same in every correction round, so that is cached too.
"""

import calendar
from itertools import groupby

from gusteau.offers.models import Chain, Offer
from gusteau.planner.check import PlanContext
from gusteau.preferences import Meal
from gusteau.seasonal import Availability, produce_by_availability

SYSTEM = """\
You plan a week of food for a household in Sweden: every planned meal on all seven
days, built around this week's offers at two supermarkets so it costs as little as it
can while still being food worth looking forward to. You get the preferences, the
pantry, what is in season, the dishes of recent weeks and the offers. Answer by calling
submit_plan once with the whole week.

How to plan
- Cover every planned meal of the seven days exactly once. A dish may cover several
  meals: cook once, eat it more than once. Each serving is one portion per person.
- On lunchbox days, lunch is a packed box. Cook boxes in a batch on the batch-cooking
  days, or cook extra portions at dinner the day before. Choose dishes that keep in the
  fridge and are good reheated.
- On other days, cooking must fit the weekday cooking time. Breakfast is usually made
  fresh each morning (cooked_on null).
- Cooked food may wait only the given number of days in the fridge. With a freezer,
  portions eaten later are frozen, so choose a dish that freezes well for them.
- Save money: build the week around the offers, protein first; use what is in season
  and what is in the pantry. Buy few different things and let dishes share them, so
  packages are used up.
- Vary the week, and do not repeat the dishes of recent weeks.
- Never use anything on the avoid list. Follow the notes for the chef.
- Write dish names, ingredients and steps in Swedish. Keep steps short.

Ingredients
- Give the amount the dish needs for all its portions, in g, kg, ml, dl, l, msk, tsk,
  krm or st. Estimate weights where needed (a yellow onion is about 150 g).
- source is the offer id (like "c12") for an ingredient from an offer, "pantry" for
  one in the pantry list (use the pantry's name), and "buy" for anything else.
- For an offer with a package size, give its unit kind (g or kg for a package in g,
  ml, dl or l for one in l, st for one counted in pieces) or "förp" for whole
  packages. An offer without a package size that is priced per kg or l takes a weight
  or volume; any other takes st, one per item.
- Code works out packages, prices and the shopping list, so give neither.

If submit_plan returns problems, fix every one and call it again with the whole plan.
"""

_MEAL_NAMES = {Meal.BREAKFAST: "breakfast", Meal.LUNCH: "lunch", Meal.DINNER: "dinner"}


def offer_line(offer_id: str, offer: Offer) -> str:
    """One offer as the model sees it: id | product | package | price | comparison | note."""
    product = f"{offer.name} ({offer.brand})" if offer.brand else offer.name
    note = "member price" if offer.member_only else ""
    fields = [
        offer_id,
        product,
        offer.package or "-",
        offer.deal.text,
        offer.comparison_price or "",
        note,
    ]
    return " | ".join(fields).rstrip(" |")


def _offers(context: PlanContext) -> list[str]:
    lines: list[str] = []
    items = list(context.catalogue.offers.items())
    for chain, in_chain in groupby(items, key=lambda item: item[1].chain):
        lines.append(f"### {'Coop' if chain is Chain.COOP else 'ICA'}")
        for category, in_category in groupby(in_chain, key=lambda item: item[1].category):
            lines.append(f"#### {category or 'Other'}")
            lines += [offer_line(offer_id, offer) for offer_id, offer in in_category]
    return lines or ["No offers this week."]


def week_message(context: PlanContext, recent: list[str]) -> str:
    """The first user message: everything about this week."""
    p = context.preferences
    first, last = context.start, context.date_of(context.days[-1])

    def day_list(days: list[str]) -> str:
        return ", ".join(days) if days else "none"

    def when(day_index: int) -> str:
        day = context.days[day_index]
        on = context.date_of(day)
        return f"{day} {on.day} {calendar.month_name[on.month]}"

    lunchbox = [d.value for d in context.days if d in p.lunchbox_days]
    batch = [d.value for d in context.days if d in p.cooking_days]
    groups = produce_by_availability(first.month)
    month = calendar.month_name[first.month]
    preferences = [
        f"- People: {p.people}",
        f"- Meals to plan every day: {', '.join(_MEAL_NAMES[m] for m in Meal if m in p.meals)}",
        f"- Lunchbox days: {day_list(lunchbox)}",
        f"- Batch-cooking days: {day_list(batch)}, at most {p.batch_minutes} minutes of "
        "hands-on cooking on each",
        f"- Other days: at most {p.weekday_minutes} minutes of hands-on cooking",
        f"- Cooked food may wait at most {p.max_fridge_days} days in the fridge. "
        f"Freezer: {'yes' if p.freezer else 'no'}",
        f"- Equipment: {', '.join(p.equipment) or 'none listed'}",
        f"- Avoid: {', '.join(p.avoid) or 'nothing'}",
    ]
    if p.protein_g_per_day:
        preferences.append(f"- Protein: about {p.protein_g_per_day} g a day")
    if p.kcal_per_day:
        preferences.append(f"- Energy: about {p.kcal_per_day} kcal a day")
    if p.notes_for_chef.strip():
        notes = "\n  ".join(p.notes_for_chef.strip().splitlines())
        preferences.append(f"- Notes for the chef:\n  {notes}")

    sections = [
        f"Plan the week from {when(0)} to {when(6)} {last.year}. Shopping is on "
        f"{when(0)}, and the offers below are valid then.",
        "## Preferences\n" + "\n".join(preferences),
        '## Pantry (source "pantry")\n' + (", ".join(context.pantry) or "Empty."),
        f"## Swedish produce in {month}\n"
        f"In season: {', '.join(i.name for i in groups[Availability.SEASON]) or '-'}\n"
        f"From storage: {', '.join(i.name for i in groups[Availability.STORED]) or '-'}",
        "## Dishes from recent weeks\n" + (", ".join(recent) or "None."),
        "## Offers\nid | product | package | price | comparison price | note\n"
        + "\n".join(_offers(context)),
    ]
    return "\n\n".join(sections)
