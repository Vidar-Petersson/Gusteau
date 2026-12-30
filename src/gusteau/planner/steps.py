"""Planning a week in steps, for models too weak to write it all in one answer.

A small local model that writes a whole week at once gets lost in it: it plans two dishes
for the same meal, and when told so it writes everything again and gets something else
wrong. Here it is asked for one small thing at a time, and only that is asked again:

1. the dishes of the week,
2. what is eaten at each meal,
3. one recipe per dish.

Each answer is JSON that the backend keeps to a schema made for that very question. The
second one has a field for every meal of the week, and only the chosen dishes fit in it, so
no meal can be forgotten, planned twice or given a dish that does not exist. Code works out
the rest: when to cook (``schedule``), how many portions, and how large they are.

The field names of every answer are in alphabetical order. Some versions of Ollama sort
them (issue 18717), and the order matters, since a model that has to give an amount
before the ingredient can only guess.
"""

import json
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import Decimal
from math import ceil, log
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, create_model

from gusteau.llm import (
    AnswerError,
    ChatModel,
    Message,
    StopReason,
    UserMessage,
    parse_answer,
)
from gusteau.planner.agent import MAX_TOKENS, PlanError, PlanResult, describe
from gusteau.planner.check import PlanContext, check_plan, dish_problems, name_key
from gusteau.planner.foods import load_foods
from gusteau.planner.nutrition import ENERGY_FLOOR, MIN_RECOGNISED, nutrition
from gusteau.planner.plan import BUY, MAX_PORTIONS, PANTRY, Dish, Ingredient, Serving, WeekPlan
from gusteau.planner.prompt import week_message
from gusteau.planner.quantity import Unit, to_quantity
from gusteau.planner.questions import SYSTEM, dishes_question, recipe_question, week_question
from gusteau.planner.schedule import MIN_MINUTES, Cooking, cookings, schedule
from gusteau.planner.tidy import PORTION_KCAL, tidy_plan
from gusteau.preferences import Meal

MAX_TRIES = 3
"""Answers to one question before the planner gives up."""

_SHARE = {Meal.BREAKFAST: Decimal("0.25"), Meal.LUNCH: Decimal("0.35"), Meal.DINNER: Decimal("0.4")}
"""How much of the day's energy goal each meal should give."""

_KCAL_SCALE = (Decimal("0.6"), Decimal("1.6"))
"""How much smaller or larger code may make a recipe to reach the energy goal."""
_CLOSE_ENOUGH = Decimal("0.1")
"""The food table is rough, so a portion this close to the goal is left as it is."""

_SEASONING = ("Salt", "Peppar")
_MOST_SEASONING = 5
"""Grams per portion. More than that is a slip, such as msk for krm."""


class _Answer(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class MenuDish(_Answer):
    dish: str = Field(min_length=3, max_length=60)
    fresh: bool
    offers: list[str] = Field(max_length=4)


class RecipeIngredient(_Answer):
    ingredient: str = Field(min_length=2, max_length=50)
    source: str
    total: float = Field(gt=0, le=20_000, allow_inf_nan=False)
    unit: Unit


class Recipe(_Answer):
    for_portions: int = Field(ge=1, le=MAX_PORTIONS)
    ingredients: list[RecipeIngredient]
    minutes: int
    steps: list[str]


def _offer_labels(context: PlanContext) -> list[str]:
    """The offers without anything on the avoid list, such as "c12 Kycklingfilé".

    A weak model that writes only "c12" often means another offer. With the name after it,
    it sees what it is choosing.
    """
    avoid = [name_key(word) for word in context.preferences.avoid if word.strip()]
    return [
        f"{offer_id} {offer.name}"
        for offer_id, offer in context.catalogue.offers.items()
        if not any(word in name_key(offer.name) for word in avoid)
    ]


def _source(label: str) -> str:
    """The id in "c12 Kycklingfilé"; "buy" and "pantry" are as they are."""
    return label.split(" ")[0]


@dataclass(frozen=True)
class Menu:
    """The dishes of the week. Each one is for breakfast, or for both lunch and dinner."""

    breakfasts: list[MenuDish]
    mains: list[MenuDish]

    @property
    def dishes(self) -> list[MenuDish]:
        return [*self.breakfasts, *self.mains]

    def suited(self, meal: Meal) -> list[MenuDish]:
        return self.breakfasts if meal is Meal.BREAKFAST else self.mains


def breakfast_dishes(context: PlanContext) -> tuple[int, int]:
    """The least and the most dishes for the week's breakfasts."""
    if Meal.BREAKFAST not in context.preferences.meals:
        return 0, 0
    return ceil(7 * context.preferences.people / MAX_PORTIONS), 2  # one is too few for many


def main_dishes(context: PlanContext) -> tuple[int, int]:
    """The least and the most dishes for the week's lunches and dinners.

    Without a freezer the meals of a dish are close together, so it takes more dishes.
    """
    meals = 7 * sum(meal is not Meal.BREAKFAST for meal in context.preferences.meals)
    if context.preferences.freezer:
        return ceil(meals / 4), max(ceil(meals / 4), meals * 2 // 5)
    return ceil(meals / 3), max(ceil(meals / 3), meals // 2)


# The three functions below narrow an answer down to what is possible this week. The types
# are made at run time, which a type checker cannot follow, hence Any.


def _list_of(item: Any) -> Any:
    return list[item]


def menu_answer(context: PlanContext) -> type[BaseModel]:
    """A list of breakfasts and one of main dishes, or only the one that is needed."""
    offers: Any = Literal[tuple(_offer_labels(context)) or ("",)]
    dish: Any = create_model(
        "MenuDish", __base__=MenuDish, offers=(_list_of(offers), Field(max_length=4))
    )
    fields: dict[str, Any] = {"approach": (str, Field(max_length=300))}
    wanted = {"breakfasts": breakfast_dishes(context), "mains": main_dishes(context)}
    for name, (least, most) in wanted.items():
        if most:
            fields[name] = (_list_of(dish), Field(min_length=least, max_length=most))
    return create_model("Menu", __base__=_Answer, **fields)


def _meal_field(number: int, serving: Serving) -> str:
    """Named so that alphabetical order is the order of the week."""
    return f"{number:02}_{serving.day}_{serving.meal}"


def week_answer(context: PlanContext, menu: Menu) -> type[BaseModel]:
    """One field per meal, which only has room for a dish that suits it."""
    fields: dict[str, Any] = {}
    for number, serving in enumerate(_slots(context), start=1):
        suited: Any = Literal[tuple(dish.dish for dish in menu.suited(serving.meal))]
        fields[f"meal_{number}"] = (suited, Field(alias=_meal_field(number, serving)))
    fields["summary"] = (str, Field(max_length=300))
    return create_model("Week", __base__=_Answer, **fields)


def recipe_answer(context: PlanContext, most_minutes: int) -> type[Recipe]:
    source: Any = Literal[(BUY, PANTRY, *_offer_labels(context))]
    ingredient: Any = create_model(
        "RecipeIngredient", __base__=RecipeIngredient, source=(source, ...)
    )
    return create_model(
        "Recipe",
        __base__=Recipe,
        ingredients=(_list_of(ingredient), Field(min_length=1, max_length=15)),
        minutes=(int, Field(ge=0, le=most_minutes)),
        steps=(list[Annotated[str, Field(max_length=200)]], Field(min_length=1, max_length=8)),
    )


def _menu_question(context: PlanContext) -> str:
    return dishes_question(breakfast_dishes(context), main_dishes(context))


def _week_question(context: PlanContext, menu: Menu) -> str:
    fields = [_meal_field(number, slot) for number, slot in enumerate(_slots(context), start=1)]
    breakfasts = [(dish.dish, dish.fresh) for dish in menu.breakfasts]
    return week_question(context, breakfasts, [(d.dish, d.fresh) for d in menu.mains], fields)


def prompt_text(context: PlanContext, recent: list[str]) -> str:
    """Everything the model is told about the week, with a made-up dish where its own go.

    It identifies the prompt in the evals: any change to a question or a schema shows here.
    """
    dish = MenuDish(dish="Exempelrätt", fresh=False, offers=[])
    menu = Menu([dish], [dish])
    eaten = [_slots(context)[0]]
    cooking = Cooking(context.days[0], MIN_MINUTES)
    answers = menu_answer(context), week_answer(context, menu), recipe_answer(context, 30)
    return "\n".join(
        [
            SYSTEM,
            week_message(context, recent),
            _menu_question(context),
            _week_question(context, menu),
            recipe_question(context, dish.dish, eaten, cooking, 1, Decimal(600), []),
            *(json.dumps(answer.model_json_schema()) for answer in answers),
            str(MAX_TRIES),
        ]
    )


def _slots(context: PlanContext) -> list[Serving]:
    meals = [meal for meal in Meal if meal in context.preferences.meals]
    return [Serving(day=day, meal=meal) for day in context.days for meal in meals]


@dataclass(frozen=True)
class Attempt:
    """What code thought of one answer, for the evals."""

    step: str
    """What was asked for, such as "week" or "recipe for Ärtsoppa"."""
    problems: tuple[str, ...]
    """What it was sent back for. Empty if it was accepted."""
    fixes: tuple[str, ...] = ()
    """Small slips that code corrected."""


@dataclass(frozen=True)
class Checked[R]:
    """What code made of an answer."""

    value: R | None
    """None if it cannot be used. With problems, it is used only if no answer is without."""
    problems: tuple[str, ...] = ()
    """What to tell the model."""
    fixes: tuple[str, ...] = ()
    """Small slips that code corrected."""
    off: float = 0
    """How wrong it is. Of answers that all have problems, the least wrong one is used."""


@dataclass
class _Conversation:
    """Questions in a row, so that each builds on what the model has already chosen."""

    model: ChatModel
    report: Callable[[str], None]
    attempts: list[Attempt]
    messages: list[Message] = field(default_factory=list[Message])

    def ask[A: BaseModel, R](
        self, step: str, question: str, answer: type[A], check: Callable[[A], Checked[R]]
    ) -> R:
        """The answer to ``question`` once it passes ``check``. Raises PlanError."""
        text = question
        problems: tuple[str, ...] = ()
        best: Checked[R] | None = None
        for _ in range(MAX_TRIES):
            checked = self._try(step, text, answer, check)
            problems = checked.problems
            if checked.value is not None:
                if not problems:
                    return checked.value
                best = min(best or checked, checked, key=lambda c: c.off)
            text = "That answer has problems. Fix them and answer again with all fields:\n"
            text += "\n".join(f"- {problem}" for problem in problems)
        if best and best.value is not None:
            self.report("  Keeping the best one that can be used.")
            return best.value
        raise PlanError(
            f"No usable answer for {step} after {MAX_TRIES} tries. The last one had these "
            "problems:\n" + "\n".join(problems)
        )

    def _try[A: BaseModel, R](
        self, step: str, text: str, answer: type[A], check: Callable[[A], Checked[R]]
    ) -> Checked[R]:
        self.messages.append(UserMessage(text))
        reply = self.model.complete(
            system=SYSTEM, messages=self.messages, max_tokens=MAX_TOKENS, answer=answer
        )
        self.messages.append(reply.message)
        self.report(f"{step}: {describe(self.model, reply)}")
        checked: Checked[R]
        if reply.stop is StopReason.MAX_TOKENS:
            checked = Checked(None, ("The answer was cut off because it was too long.",))
        else:
            try:
                checked = check(parse_answer(answer, reply.message.text))
            except AnswerError as error:
                checked = Checked(None, (str(error),))
        self.attempts.append(Attempt(step, checked.problems, checked.fixes))
        for fix in checked.fixes:
            self.report(f"  Corrected by code: {fix}")
        for problem in checked.problems:
            self.report(f"  Problem: {problem}")
        if reply.stop is StopReason.REFUSAL:
            raise PlanError("The model declined to make a plan.")
        return checked


def _check_menu(answer: BaseModel, context: PlanContext) -> Checked[Menu]:
    seen: set[str] = set()

    def different(name: str) -> list[MenuDish]:
        found: list[MenuDish] = []
        for dish in getattr(answer, name, []):
            if name_key(dish.dish) not in seen:
                seen.add(name_key(dish.dish))
                found.append(dish)
        return found

    menu = Menu(different("breakfasts"), different("mains"))
    avoid = [name_key(word) for word in context.preferences.avoid if word.strip()]
    problems = [
        f"{dish.dish} contains '{word}', which is avoided. Choose another dish."
        for dish in menu.dishes
        for word in avoid
        if word in name_key(dish.dish)
    ]
    wanted = [
        ("breakfasts", menu.breakfasts, breakfast_dishes(context)),
        ("mains", menu.mains, main_dishes(context)),
    ]
    problems += [
        f"There must be at least {least} different {name}, not {len(dishes)}."
        for name, dishes, (least, _) in wanted
        if len(dishes) < least
    ]
    if problems:
        return Checked(None, tuple(problems))
    alike = _too_alike(menu.mains, context)
    return Checked(menu, tuple(alike), off=len(alike))


def _too_alike(mains: list[MenuDish], context: PlanContext) -> list[str]:
    """What to say if more than half of the main dishes share a source of protein."""
    most = max(1, len(mains) // 2)
    used = Counter(_source(label) for dish in mains for label in set(dish.offers))
    names = {i: context.catalogue.offers[i].name for i, times in used.items() if times > most}
    foods = {i: load_foods().find(name) for i, name in names.items()}
    return [
        f"{used[i]} of the mains are built on {names[i]}. At most {most} may be. Choose other "
        "dishes instead of the rest."
        for i, food in foods.items()
        if food and food.is_protein_source
    ]


@dataclass(frozen=True)
class _Week:
    cookings: dict[str, dict[str, list[Serving]]]
    """The meals of every dish that is eaten, by the time it is cooked (see ``cookings``)."""
    cooking: dict[str, Cooking]
    summary: str


def _check_week(week: BaseModel, menu: Menu, context: PlanContext) -> Checked[_Week]:
    chosen: dict[str, Any] = week.model_dump()
    eaten: dict[str, list[Serving]] = {}
    for number, serving in enumerate(_slots(context), start=1):
        eaten.setdefault(chosen[f"meal_{number}"], []).append(serving)
    least, _ = main_dishes(context)
    main = [dish.dish for dish in menu.mains if dish.dish in eaten]
    fresh = {dish.dish for dish in menu.dishes if dish.fresh}
    batches = {
        name: {name: at} if name in fresh else cookings(name, at, context)
        for name, at in eaten.items()
    }
    every = {name: at for times in batches.values() for name, at in times.items()}
    cooking, problems = schedule(every, fresh, context)
    if len(main) < least:
        problems.append(
            f"Lunch and dinner are only {' and '.join(main)} all week. Use more of the dishes."
        )
    value = None if problems else _Week(batches, cooking, chosen["summary"])
    return Checked(value, tuple(problems))


def _portion_goal(eaten: list[Serving], context: PlanContext) -> Decimal | None:
    """The energy a portion should give, or None without a goal."""
    goal = context.preferences.kcal_per_day
    share = sum((_SHARE[s.meal] for s in eaten), Decimal(0)) / len(eaten)
    return goal * share if goal else None


def _kitchen_amount(amount: Decimal, unit: Unit) -> float:
    """Rounded to what a person would measure up: 137 g is 140 g, and 1.7 st is 1.5 st."""
    match unit:
        case Unit.G | Unit.ML:
            step = Decimal(10 if amount >= 100 else 5 if amount >= 20 else 1)
        case Unit.KG | Unit.L:
            step = Decimal("0.05")
        case _:
            step = Decimal("0.5")
    return float(max(step, (amount / step).quantize(Decimal(1)) * step))


def _times(dish: Dish, factor: Decimal) -> Dish:
    ingredients = [
        i.model_copy(update={"amount": _kitchen_amount(Decimal(str(i.amount)) * factor, i.unit)})
        for i in dish.ingredients
    ]
    return dish.model_copy(update={"ingredients": ingredients})


def _check_recipe(
    recipe: Recipe, name: str, eaten: list[Serving], cooking: Cooking, context: PlanContext
) -> Checked[Dish]:
    """The recipe as a dish of the plan, with the amounts for everyone at every meal."""
    dish = Dish(
        name=name,
        portions=recipe.for_portions,
        cooked_on=cooking.day,
        active_minutes=recipe.minutes,
        servings=[],
        ingredients=[
            Ingredient(name=i.ingredient, amount=i.total, unit=i.unit, source=_source(i.source))
            for i in recipe.ingredients
        ],
        steps=recipe.steps,
    )
    tidied, fixes = tidy_plan(WeekPlan(summary="", dishes=[dish]), context)
    needed = context.preferences.people * len(eaten)
    factor = Decimal(needed) / recipe.for_portions
    found = nutrition(tidied, context, load_foods())
    [(_, kcal)] = found.kcal_per_portion
    problem, off = "", 0.0
    if found.recognised >= MIN_RECOGNISED:
        goal = _portion_goal(eaten, context)
        scale, problem, off = _size(kcal, goal, recipe.for_portions)
        factor *= scale
    dish, too_salt = _season(tidied.dishes[0])
    fixes += too_salt
    dish = dish.model_copy(update={"portions": needed, "servings": eaten})
    if factor != 1:
        dish = _times(dish, factor)
    if problems := dish_problems(dish, context):
        return Checked(None, tuple(problems), fixes)
    return Checked(dish, (problem,) if problem else (), fixes, off)


def _season(dish: Dish) -> tuple[Dish, tuple[str, ...]]:
    """The dish without the tablespoon of salt per portion that a weak model may ask for."""
    ingredients: list[Ingredient] = []
    fixes: list[str] = []
    for ingredient in dish.ingredients:
        food = load_foods().find(ingredient.name)
        quantity = to_quantity(Decimal(str(ingredient.amount)), ingredient.unit)
        if (
            food
            and food.name in _SEASONING
            and ingredient.source in (BUY, PANTRY)
            and quantity
            and (food.grams(quantity) or 0) > _MOST_SEASONING * dish.portions
        ):
            fixes.append(
                f"{dish.name}: {ingredient.amount:g} {ingredient.unit} of {ingredient.name} is too "
                f"much for {dish.portions} portions, so it is {dish.portions} krm."
            )
            changes = {"amount": float(dish.portions), "unit": Unit.KRM}
            ingredients.append(ingredient.model_copy(update=changes))
        else:
            ingredients.append(ingredient)
    return dish.model_copy(update={"ingredients": ingredients}), tuple(fixes)


def _check_every_time(checks: list[Checked[Dish]]) -> Checked[list[Dish]]:
    """The same recipe, checked once for each time it is cooked."""
    dishes = [checked.value for checked in checks if checked.value]
    problems = next((checked.problems for checked in checks if checked.problems), ())
    return Checked(
        dishes if len(dishes) == len(checks) else None,
        problems,
        checks[0].fixes,
        max(checked.off for checked in checks),
    )


def _size(kcal: Decimal, goal: Decimal | None, portions: int) -> tuple[Decimal, str, float]:
    """How much larger to make a recipe, what is wrong with its size, and how wrong it is."""
    low, high = PORTION_KCAL
    kcal = max(kcal, Decimal(1))
    scale = Decimal(1)
    if goal and abs(goal / kcal - 1) > _CLOSE_ENOUGH:
        smallest, largest = _KCAL_SCALE
        scale = min(max(goal / kcal, smallest), largest)
    reached = kcal * scale
    if not low <= reached <= high:
        problem = (
            f"The amounts give about {kcal:.0f} kcal per portion, which cannot be right. "
            f"Give the amounts for all {portions} portions together."
        )
    elif goal and reached < goal * ENERGY_FLOOR:
        problem = (
            f"A portion gives only about {kcal:.0f} kcal and should give about {goal:.0f}. Use "
            "more of what is filling, or add something that is."
        )
    else:
        return scale, "", 0
    return scale, problem, abs(log(reached / (goal or min(max(kcal, low), high))))


def make_plan_in_steps(
    model: ChatModel,
    context: PlanContext,
    recent: list[str],
    report: Callable[[str], None],
    attempts: list[Attempt] | None = None,
) -> PlanResult:
    """Ask ``model`` for a week's plan, one part at a time. Raises PlanError.

    ``attempts`` is filled in with one entry per answer.
    """
    attempts = [] if attempts is None else attempts
    conversation = _Conversation(model, report, attempts)
    menu = conversation.ask(
        "dishes",
        f"{week_message(context, recent)}\n\n{_menu_question(context)}",
        menu_answer(context),
        lambda answer: _check_menu(answer, context),
    )
    week = conversation.ask(
        "week",
        _week_question(context, menu),
        week_answer(context, menu),
        lambda answer: _check_week(answer, menu, context),
    )
    offers = {dish.dish: [_source(label) for label in dish.offers] for dish in menu.dishes}
    recipes: list[Dish] = []
    for name, batches in week.cookings.items():
        eaten, cooking = batches[name], week.cooking[name]
        minutes = min(week.cooking[batch].minutes for batch in batches)
        people = context.preferences.people
        portions = people * len(eaten) if cooking.day else people
        goal = _portion_goal(eaten, context)

        def check(
            recipe: Recipe, batches: dict[str, list[Serving]] = batches
        ) -> Checked[list[Dish]]:
            return _check_every_time(
                [
                    _check_recipe(recipe, batch, at, week.cooking[batch], context)
                    for batch, at in batches.items()
                ]
            )

        recipes += conversation.ask(
            f"recipe for {name}",
            recipe_question(
                context, name, eaten, Cooking(cooking.day, minutes), portions, goal, offers[name]
            ),
            recipe_answer(context, minutes),
            check,
        )
    plan = WeekPlan(summary=week.summary, dishes=recipes)
    if problems := check_plan(plan, context):  # every rule is seen to above, so this is a bug
        raise PlanError("The parts do not make a plan:\n" + "\n".join(problems))
    return PlanResult(plan, f"{model.backend}:{model.model}", len(attempts))
