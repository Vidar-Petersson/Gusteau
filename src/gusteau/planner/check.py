"""Rules a plan must follow, checked in code before it is accepted.

The tool schema only makes sure the plan has the right shape. These checks cover what a
schema cannot: every meal of the week is eaten exactly once, there are enough portions,
cooked food is not kept too long, cooking fits the time available, nothing on the avoid
list is used, and every offer and pantry item exists. Each problem is a sentence for the
model, which gets them all back and tries again.
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta

from gusteau.planner.catalogue import Catalogue
from gusteau.planner.costing import unit_problem
from gusteau.planner.plan import BUY, PANTRY, Dish, WeekPlan
from gusteau.preferences import Meal, Preferences, Weekday

MAX_PROBLEMS = 25
"""More than this many at once would bury the important ones."""


def name_key(name: str) -> str:
    """``name`` as it is compared with others: spacing and case do not matter."""
    return " ".join(name.split()).casefold()


@dataclass(frozen=True)
class PlanContext:
    """Everything a plan is checked against."""

    start: date
    """The first day of the plan, and the day the offers must be valid on."""
    preferences: Preferences
    catalogue: Catalogue
    pantry: tuple[str, ...]

    @property
    def days(self) -> list[Weekday]:
        """The seven days of the plan, in order, starting on ``start``."""
        weekdays = list(Weekday)
        return [weekdays[(self.start.weekday() + n) % 7] for n in range(7)]

    def date_of(self, day: Weekday) -> date:
        return self.start + timedelta(days=self.days.index(day))


def check_plan(plan: WeekPlan, context: PlanContext) -> list[str]:
    """Every problem with ``plan``, as sentences for the model. Empty if it is fine."""
    problems = _coverage(plan, context)
    names: set[str] = set()
    for dish in plan.dishes:
        if name_key(dish.name) in names:
            problems.append(f"Two dishes are called {dish.name}; give each its own name.")
        names.add(name_key(dish.name))
        problems += dish_problems(dish, context)
    problems += _cooking_time(plan, context)
    if len(problems) > MAX_PROBLEMS:
        hidden = len(problems) - MAX_PROBLEMS
        problems = [*problems[:MAX_PROBLEMS], f"... and {hidden} more problems."]
    return problems


def _coverage(plan: WeekPlan, context: PlanContext) -> list[str]:
    meals = [meal for meal in Meal if meal in context.preferences.meals]
    eaten: dict[tuple[Weekday, Meal], list[str]] = defaultdict(list)
    problems: list[str] = []
    for dish in plan.dishes:
        for meal in sorted({s.meal for s in dish.servings} - set(meals)):
            problems.append(f"{dish.name} is served at {meal}, but {meal} is not planned.")
        for serving in dish.servings:
            eaten[serving.day, serving.meal].append(dish.name)
    slots = [(day, meal) for day in context.days for meal in meals]
    if missing := [f"{day} {meal}" for day, meal in slots if not eaten[day, meal]]:
        problems.append(f"Nothing is planned for {', '.join(missing)}.")
    for day, meal in slots:
        if len(dishes := eaten[day, meal]) > 1:
            problems.append(f"{day} {meal} is eaten twice ({' and '.join(dishes)}); keep only one.")
    return problems


def dish_problems(dish: Dish, context: PlanContext) -> list[str]:
    """Every problem that shows in the dish itself, whatever else is eaten that week."""
    preferences = context.preferences
    problems: list[str] = []
    if not dish.servings:
        problems.append(f"{dish.name} is not eaten at any meal.")
    if not dish.ingredients:
        problems.append(f"{dish.name} has no ingredients.")
    if not dish.steps:
        problems.append(f"{dish.name} has no recipe steps.")
    needed = preferences.people * len(dish.servings)
    if dish.portions < needed:
        problems.append(
            f"{dish.name} makes {dish.portions} portions, but {len(dish.servings)} meals "
            f"for {preferences.people} people need {needed}."
        )
    if dish.cooked_on is not None:
        days = context.days
        cooked = days.index(dish.cooked_on)
        for serving in dish.servings:
            waited = days.index(serving.day) - cooked
            if waited < 0:
                problems.append(
                    f"{dish.name} is eaten on {serving.day} ({serving.meal}) before it is "
                    f"cooked on {dish.cooked_on}. The week runs {days[0]} to {days[-1]}."
                )
            elif waited > preferences.max_fridge_days and not preferences.freezer:
                problems.append(
                    f"{dish.name} is eaten on {serving.day}, {waited} days after it is "
                    f"cooked; food may wait at most {preferences.max_fridge_days} days "
                    "and there is no freezer."
                )
    pantry = {name_key(item) for item in context.pantry}
    avoid = [name_key(word) for word in preferences.avoid if word.strip()]
    texts = [dish.name]
    for ingredient in dish.ingredients:
        texts.append(ingredient.name)
        source = ingredient.source.strip().casefold()
        if source == PANTRY:
            if name_key(ingredient.name) not in pantry:
                problems.append(
                    f"{dish.name}: {ingredient.name} is not in the pantry list. Use the "
                    "pantry's own name for it, or source 'buy'."
                )
        elif source != BUY:
            offer = context.catalogue.get(source)
            if offer is None:
                problems.append(
                    f"{dish.name}: '{ingredient.source}' ({ingredient.name}) is not an offer "
                    "id in the list. Use 'buy' for things that are not on offer."
                )
            else:
                texts.append(offer.name)
                if problem := unit_problem(source, offer, ingredient):
                    problems.append(f"{dish.name}: {problem}")
    for text in dict.fromkeys(texts):
        for word in avoid:
            if word in name_key(text):
                problems.append(f"{dish.name}: {text} contains '{word}', which is avoided.")
    return problems


def _cooking_time(plan: WeekPlan, context: PlanContext) -> list[str]:
    preferences = context.preferences
    problems: list[str] = []
    by_day: dict[Weekday, list[Dish]] = defaultdict(list)
    for dish in plan.dishes:
        if dish.cooked_on is None:
            if dish.active_minutes > preferences.weekday_minutes:
                problems.append(
                    f"{dish.name} takes {dish.active_minutes} minutes each time it is made; "
                    f"a meal made fresh may take at most {preferences.weekday_minutes}."
                )
        else:
            by_day[dish.cooked_on].append(dish)
    for day in context.days:
        if not (dishes := by_day[day]):
            continue
        minutes = sum(dish.active_minutes for dish in dishes)
        batch = day in preferences.cooking_days
        limit = preferences.batch_minutes if batch else preferences.weekday_minutes
        if minutes > limit:
            kind = "a batch-cooking day" if batch else "a day that is not a batch-cooking day"
            names = ", ".join(dish.name for dish in dishes)
            problems.append(
                f"{day}: {minutes} minutes of cooking ({names}), more than the {limit} "
                f"allowed on {kind}."
            )
    return problems
