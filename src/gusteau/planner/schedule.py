"""When to cook each dish, worked out from when it is eaten.

Planning in steps (see ``steps``) asks the model only what is eaten when. The cooking days
follow from that and the preferences, so code finds them: a packed lunch is cooked the day
before or earlier, no food waits longer than the fridge allows, and each day's cooking
fits the time there is.
"""

from collections import defaultdict
from dataclasses import dataclass

from gusteau.planner.check import PlanContext
from gusteau.planner.plan import MAX_PORTIONS, Serving
from gusteau.preferences import Meal, Weekday

MIN_MINUTES = 20
"""Hands-on time a dish needs at the least, where the preferences allow that much. More
dishes on a day than fit with this much each is too many."""


@dataclass(frozen=True, slots=True)
class Cooking:
    day: Weekday | None
    """None for a dish made fresh at every meal."""
    minutes: int
    """The most hands-on time it may take."""


def _limit(day: Weekday, context: PlanContext) -> int:
    preferences = context.preferences
    batch = day in preferences.cooking_days
    return preferences.batch_minutes if batch else preferences.weekday_minutes


def _possible_days(eaten: list[Serving], context: PlanContext) -> list[Weekday]:
    """The days a dish eaten at these meals may be cooked on, the best one first."""
    preferences, days = context.preferences, context.days
    first = min(eaten, key=lambda s: (days.index(s.day), list(Meal).index(s.meal)))
    first_day = days.index(first.day)
    same_day = first.meal is Meal.DINNER or (
        first.meal is Meal.LUNCH and first.day not in preferences.lunchbox_days
    )
    last = first_day if same_day else max(first_day - 1, 0)
    earliest = 0
    if not preferences.freezer:
        longest_wait = max(days.index(s.day) for s in eaten) - preferences.max_fridge_days
        earliest = max(0, longest_wait)
    possible = days[earliest : last + 1][::-1]  # the later, the fresher
    if same_day:
        return possible
    return sorted(possible, key=lambda day: day not in preferences.cooking_days)


def cookings(name: str, eaten: list[Serving], context: PlanContext) -> dict[str, list[Serving]]:
    """The meals of a dish by the time it is cooked: "Soppa" first, then "Soppa (2)".

    With a freezer once is enough. Without one, meals far apart need fresh food.
    """
    batches: list[list[Serving]] = []
    for serving in sorted(eaten, key=lambda s: context.days.index(s.day)):
        if batches and _possible_days([*batches[-1], serving], context):
            batches[-1].append(serving)
        else:
            batches.append([serving])
    return {f"{name} ({n})" if n > 1 else name: batch for n, batch in enumerate(batches, start=1)}


def schedule(
    eaten: dict[str, list[Serving]], fresh: set[str], context: PlanContext
) -> tuple[dict[str, Cooking], list[str]]:
    """When to cook every dish and for how long, and what makes that impossible.

    ``eaten`` has the meals of each dish by name, close enough to be cooked at once (see
    ``cookings``), and ``fresh`` the names of those that are made at every meal.
    """
    preferences, days = context.preferences, context.days
    cooked: dict[Weekday, list[str]] = defaultdict(list)
    problems: list[str] = []
    most = MAX_PORTIONS // preferences.people
    for name, servings in eaten.items():
        if len(servings) > most:
            problems.append(f"{name} is eaten {len(servings)} times; the most is {most}.")
    kept = [name for name in eaten if name not in fresh]
    for name in sorted(kept, key=lambda name: min(days.index(s.day) for s in eaten[name])):
        possible = _possible_days(eaten[name], context)
        for day in possible:
            limit = _limit(day, context)
            if limit // (len(cooked[day]) + 1) >= min(MIN_MINUTES, limit):
                cooked[day].append(name)
                break
        else:
            day = possible[0]
            problems.append(
                f"There is no time to cook {name} on {day}, when {' and '.join(cooked[day])} "
                "is cooked. Eat one of the other dishes there instead."
            )
    plan = {
        name: Cooking(day, _limit(day, context) // len(names))
        for day, names in cooked.items()
        for name in names
    }
    plan |= {name: Cooking(None, preferences.weekday_minutes) for name in eaten if name in fresh}
    return plan, problems
