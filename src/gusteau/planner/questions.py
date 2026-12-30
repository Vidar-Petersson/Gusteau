"""What the model is told when it plans a week in steps (see ``steps``).

The first question comes after the same description of the week as in ``prompt``. The
schemas that hold the answers are not shown to the model, so each question says what its
fields mean.
"""

from collections.abc import Sequence
from decimal import Decimal

from gusteau.planner.check import PlanContext
from gusteau.planner.plan import Serving
from gusteau.planner.prompt import offer_line
from gusteau.planner.schedule import Cooking

SYSTEM = """\
You plan a week of food for a household in Sweden, built around this week's offers at two
supermarkets, so it costs as little as it can while still being food worth looking forward
to. First you get the preferences, the pantry, what is in season, the dishes of recent
weeks and the offers. Then you are asked for one part of the plan at a time: the dishes,
what is eaten at each meal, and one recipe per dish.

- Answer each question with JSON only, on one line, with the fields it asks for.
- Write dish names, ingredients and steps in Swedish.
- Build on the offers, protein first. Use what is in season and in the pantry. Buy few
  different things and let dishes share them.
- Never use anything on the avoid list. Follow the notes for the chef.
- Code works out cooking days, packages, prices and the shopping list. Do not give them.
"""


def dishes_question(breakfasts: tuple[int, int], mains: tuple[int, int]) -> str:
    """Step 1. Both have the least and the most dishes, 0 for none."""
    fields = [
        "- approach: one or two sentences, in Swedish, about the offers to build the week on."
    ]
    if breakfasts[1]:
        fields.append(f"- breakfasts: {_count(breakfasts)}, such as porridge or a sandwich.")
    if mains[1]:
        fields.append(
            f"""\
- mains: {_count(mains)} for lunch and dinner. Each is filling and savoury and has a source
  of protein, such as meat, fish, eggs or beans. Vary it: at most half of the mains may
  have the same one. A main is cooked once and eaten two to four times, so it must keep and
  taste good reheated."""
        )
    return f"""\
## Step 1: choose the dishes
Choose well-known everyday dishes that people in Sweden cook at home, and give them their
usual names. Make them different from each other and from the dishes of recent weeks.

Fields:
{"\n".join(fields)}

And for each dish:
- dish: its name.
- fresh: true if it is made again at every meal, like porridge or a sandwich; false if it is
  cooked once and then kept.
- offers: the offers it is built on, by id and name. Empty if there are none."""


def _count(wanted: tuple[int, int]) -> str:
    least, most = wanted
    return f"{least} dishes" if least == most else f"{least} to {most} dishes"


def week_question(
    context: PlanContext,
    breakfasts: Sequence[tuple[str, bool]],
    mains: Sequence[tuple[str, bool]],
    fields: Sequence[str],
) -> str:
    """Step 2. ``breakfasts`` and ``mains`` have names, and whether the dish is made fresh."""
    preferences = context.preferences
    dishes = [
        *((name, fresh, "breakfast") for name, fresh in breakfasts),
        *((name, fresh, "lunch and dinner") for name, fresh in mains),
    ]
    lines = "\n".join(
        f"- {name}: {meals}; {'made fresh each time' if fresh else 'cooked once'}"
        for name, fresh, meals in dishes
    )
    keeps = (
        "The rest is frozen."
        if preferences.freezer
        else "There is no freezer, so the last meal of a dish may be at most "
        f"{preferences.max_fridge_days} days after it is cooked. A packed lunch is cooked the "
        "day before."
    )
    return f"""\
## Step 2: what is eaten at each meal
These are the dishes:
{lines}

Say what is eaten at each meal of the week. Use every dish. Eat a dish that is cooked once
two to four times, on days close together, and preferably not twice on the same day.
{keeps}

Fields:
- {", ".join(fields)}: the dish that is eaten then.
- summary: one or two sentences in Swedish about what the food is like this week."""


def recipe_question(
    context: PlanContext,
    name: str,
    eaten: Sequence[Serving],
    cooking: Cooking,
    portions: int,
    kcal: Decimal | None,
    offers: Sequence[str],
) -> str:
    """Step 3, once per dish. ``portions`` is what the recipe should make."""
    meals = ", ".join(f"{s.day} {s.meal}" for s in eaten)
    people = "1 person" if portions == 1 else f"{portions} people"
    in_all = "1 portion" if portions == 1 else f"all {portions} portions together"
    made = (
        f"It is cooked once, on {cooking.day}, and eaten {meals}. Write the recipe for {in_all}."
        if cooking.day
        else f"It is made fresh each time, for {people}. Write the recipe for one time."
    )
    size = f" A portion should give about {round(kcal, -1):.0f} kcal." if kcal else ""
    found = [(offer_id, context.catalogue.get(offer_id)) for offer_id in offers]
    built_on = "".join(f"\n{offer_line(i, offer)}" for i, offer in found if offer)
    return f"""\
## Step 3: the recipe for {name}
{made} It may take at most {cooking.minutes} minutes of hands-on work.{size}\
{f"{chr(10)}You chose these offers for it:{built_on}" if built_on else ""}

Fields:
- for_portions: how many portions the amounts below are for.
- ingredients: everything the recipe needs but water, also the fat to fry in, and for each
  - ingredient: only its name, without a comment.
  - source: the offer it comes from, by id and name; "pantry" if it is in the pantry list;
    "buy" for anything else.
  - total: the amount for all the portions together.
  - unit: g, kg, ml, dl, l, msk, tsk, krm, st (pieces) or förp (whole packages of the offer).
    Use g for meat, fish, vegetables, pasta and rice, but st for an offer priced per st.
- minutes: the hands-on work.
- steps: short steps, without amounts."""
