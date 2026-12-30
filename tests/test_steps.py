"""Planning a week one question at a time."""

import json
from typing import Any

import pytest
from planning import context, offer_id
from pydantic import BaseModel
from stepwise import MAINS, dishes, menu, recipe, recipes, week

from gusteau.llm import FakeModel, Reply, StopReason, UserMessage
from gusteau.planner import PlanContext, WeekPlan, check_plan
from gusteau.planner.agent import PlanError
from gusteau.planner.steps import (
    MAX_TRIES,
    Attempt,
    Menu,
    MenuDish,
    make_plan_in_steps,
    menu_answer,
    recipe_answer,
    week_answer,
)
from gusteau.preferences import Meal, Preferences, Weekday


def run(
    fake: FakeModel, ctx: PlanContext, attempts: list[Attempt] | None = None
) -> tuple[WeekPlan, list[str]]:
    steps: list[str] = []
    result = make_plan_in_steps(fake, ctx, ["Chili"], steps.append, attempts)
    assert check_plan(result.plan, ctx) == []
    return result.plan, steps


def asked(fake: FakeModel, request: int) -> str:
    last = fake.requests[request].messages[-1]
    assert isinstance(last, UserMessage)
    return last.text


def test_a_week_is_asked_for_in_parts() -> None:
    ctx, attempts = context(), list[Attempt]()
    fake = FakeModel([menu(), week(ctx), *recipes()])
    plan, _ = run(fake, ctx, attempts)
    assert [a.step for a in attempts] == [
        *("dishes", "week", "recipe for Havregrynsgröt", "recipe for Kycklinggryta"),
        *("recipe for Linssoppa", "recipe for Pasta med tomatsås", "recipe for Omelett"),
    ]
    assert not any(a.problems or a.fixes for a in attempts)
    assert "Chili" in asked(fake, 0)
    assert "4 to 5 dishes for lunch and dinner" in asked(fake, 0)
    assert "- Omelett: lunch and dinner; made fresh each time" in asked(fake, 1)
    assert "cooked once, on sunday" in asked(fake, 3)
    assert "for all 4 portions together. It may take at most 120 minutes" in asked(fake, 3)
    assert "made fresh each time, for 1 person" in asked(fake, 6)
    assert len(fake.requests[-1].messages) == 13, "every question follows the answers so far"

    porridge, stew, *_ = plan.dishes
    assert (porridge.portions, porridge.cooked_on) == (7, None)
    assert [i.amount for i in porridge.ingredients] == [7, 14], "one bowl, seven mornings"
    assert (stew.portions, stew.cooked_on) == (4, Weekday.SUNDAY)
    assert plan.summary == "En enkel vecka."


def test_only_the_part_that_is_wrong_is_asked_again() -> None:
    ctx = context()
    gone = [{"ingredient": "Pasta", "source": "buy", "total": 5, "unit": "g"}]
    porridge, stew, *rest = recipes()
    bad = recipe("Kycklinggryta", ingredients=gone)
    fake = FakeModel([menu(), week(ctx), porridge, bad, stew, *rest])
    attempts: list[Attempt] = []
    plan, _ = run(fake, ctx, attempts)
    assert [bool(a.problems) for a in attempts] == [False] * 3 + [True] + [False] * 4
    assert "about 4 kcal per portion, which cannot be right" in asked(fake, 4)
    assert plan.dishes[1].ingredients[0].name == "Kycklingfilé"


def test_the_menu_keeps_to_the_avoid_list() -> None:
    ctx = context(Preferences(avoid=["lins"]))
    fake = FakeModel([menu()] * MAX_TRIES)
    with pytest.raises(PlanError, match="No usable answer for dishes after 3 tries"):
        run(fake, ctx)
    assert "- Linssoppa contains 'lins', which is avoided" in asked(fake, 1)


def test_the_menu_needs_enough_different_dishes() -> None:
    ctx = context(Preferences(people=8))  # one breakfast a week would be too many portions
    mains = dishes("Linssoppa", "Kycklinggryta", "Omelett", "Linssoppa", "linssoppa")
    fake = FakeModel([menu(breakfasts=dishes("Gröt", "gröt"), mains=mains)] * MAX_TRIES)
    with pytest.raises(PlanError):
        run(fake, ctx)
    assert "- There must be at least 2 different breakfasts, not 1." in asked(fake, 1)
    assert "- There must be at least 4 different mains, not 3." in asked(fake, 1)


def test_the_mains_must_not_all_be_chicken() -> None:
    ctx = context()
    chicken, tomatoes = (
        f"{offer_id(ctx.catalogue, name)} {name}" for name in ("Kycklingfilé", "Krossade tomater")
    )
    names = ("Kycklinggryta", "Linssoppa", "Pasta med tomatsås", "Omelett")
    alike = [dish | {"offers": [chicken, tomatoes]} for dish in dishes(*names)]
    varied = [*alike[:2], *dishes(*names[2:])]
    fake = FakeModel([menu(mains=alike), menu(mains=varied), week(ctx), *recipes()])
    run(fake, ctx)
    assert "- 4 of the mains are built on Kycklingfilé. At most 2 may be." in asked(fake, 1)
    assert "are built on Krossade tomater" not in asked(fake, 1)


def test_a_week_of_one_dish_is_asked_again() -> None:
    ctx = context()
    fake = FakeModel([menu(), week(ctx, ["Omelett"] * 14), week(ctx), *recipes()])
    run(fake, ctx)
    assert "Lunch and dinner are only Omelett all week" in asked(fake, 2)


def test_recipes_are_made_the_right_size() -> None:
    ctx = context(Preferences(people=2, kcal_per_day=2400))
    porridge, _, *rest = recipes(times=2)
    fake = FakeModel([menu(), week(ctx), porridge, recipe("Kycklinggryta", times=1.4), *rest])
    plan, _ = run(fake, ctx)
    assert "for all 8 portions" in asked(fake, 3)
    assert "about 870 kcal" in asked(fake, 3), "one dinner and three lunches"
    [chicken, rice] = plan.dishes[1].ingredients
    # The recipe is for 4 and has 840 g of chicken and 420 g of rice, some 590 kcal a portion.
    # 8 portions need twice as much, and 870 kcal is almost half as much again.
    assert (chicken.amount, rice.amount) == (2490, 1240)


def test_one_recipe_is_enough_for_a_dish_that_is_cooked_twice() -> None:
    ctx = context(Preferences(freezer=False, max_fridge_days=2))
    mains = [*MAINS]
    mains[9] = "Paj"  # without a freezer there must be five dishes
    *others, omelette = recipes()
    fake = FakeModel(
        [
            menu(mains=dishes(*dict.fromkeys(mains))),
            week(ctx, mains),
            *(*others, recipe("Linssoppa", portions=1), omelette),
        ]
    )
    plan, _ = run(fake, ctx)
    first, second = (dish for dish in plan.dishes if dish.name.startswith("Pasta"))
    assert (first.cooked_on, first.portions) == (Weekday.WEDNESDAY, 3)
    assert (second.name, second.cooked_on) == ("Pasta med tomatsås (2)", Weekday.SATURDAY)
    assert "for all 3 portions" in asked(fake, 5)
    assert [i.amount for i in first.ingredients] == [300, 600]
    assert [i.amount for i in second.ingredients] == [100, 200]


def test_a_tablespoon_of_salt_per_portion_becomes_a_pinch() -> None:
    ctx, attempts = context(), list[Attempt]()
    seasoned = [
        {"ingredient": "Potatis", "source": "buy", "total": 1500, "unit": "g"},
        {"ingredient": "Salt", "source": "pantry", "total": 4, "unit": "msk"},
        {"ingredient": "Svartpeppar", "source": "buy", "total": 2, "unit": "tsk"},
    ]
    porridge, _, *rest = recipes()
    stew = recipe("Kycklinggryta", ingredients=seasoned)
    fake = FakeModel([menu(), week(ctx), porridge, stew, *rest])
    plan, _ = run(fake, ctx, attempts)
    _, salt, pepper = plan.dishes[1].ingredients
    assert (salt.amount, salt.unit) == (4, "krm")
    assert (pepper.amount, pepper.unit) == (2, "tsk")
    assert attempts[3].fixes == (
        "Kycklinggryta: 4 msk of Salt is too much for 4 portions, so it is 4 krm.",
    )


def test_a_thin_recipe_is_sent_back_and_the_best_one_kept() -> None:
    ctx = context(Preferences(kcal_per_day=2400))
    _, *rest = recipes(times=2)
    bowls = [recipe("Havregrynsgröt", times=times) for times in (0.2, 1, 0.5)]
    fake = FakeModel([menu(), week(ctx), *bowls, *rest])
    plan, steps = run(fake, ctx)
    assert "cannot be right" in asked(fake, 3), "under 100 kcal"
    assert "should give about 600. Use more of what is filling" in asked(fake, 4)
    assert "  Keeping the best one that can be used." in steps
    oats = plan.dishes[0].ingredients[0]
    assert oats.amount == 11, "the second one, 1 dl, for 7 mornings and 1.6 times as large"


def test_an_answer_that_was_cut_off_counts_as_a_try() -> None:
    ctx = context()
    cut = Reply(FakeModel.text('{"approach": "Bi').message, StopReason.MAX_TOKENS, menu().usage)
    fake = FakeModel([cut, FakeModel.text("Visst!"), menu(), week(ctx), *recipes()])
    run(fake, ctx)
    assert "cut off" in asked(fake, 1)
    assert "invalid answer" in asked(fake, 2)

    no = Reply(FakeModel.text("Nej.").message, StopReason.REFUSAL, menu().usage)
    with pytest.raises(PlanError, match="declined"):
        run(FakeModel([no]), ctx)


def test_answers_only_have_room_for_what_is_possible() -> None:
    ctx = context(Preferences(avoid=["kyckling"], meals=[Meal.LUNCH, Meal.DINNER]))
    chicken = next(i for i, o in ctx.catalogue.offers.items() if "Kyckling" in o.name)
    paj, soppa = (MenuDish(dish=name, fresh=False, offers=[]) for name in ("Paj", "Soppa"))
    recipe_schema = json.dumps(recipe_answer(ctx, 25).model_json_schema())
    assert chicken not in recipe_schema
    assert offer_id(ctx.catalogue, "Pasta") in recipe_schema
    assert '"maximum": 25' in recipe_schema
    assert list(menu_answer(ctx).model_json_schema()["properties"]) == ["approach", "mains"]
    fields = week_answer(ctx, Menu([], [paj, soppa])).model_json_schema()["properties"]
    assert len(fields) == 7 * 2 + 1
    assert fields["01_sunday_lunch"]["enum"] == ["Paj", "Soppa"]
    assert fields["14_saturday_dinner"]["enum"] == ["Paj", "Soppa"]


def test_fields_are_in_alphabetical_order() -> None:
    """Ollama may sort them, and a model must not have to give an amount before the food."""

    def check(schema: dict[str, Any]) -> None:
        for part in [schema, *schema.get("$defs", {}).values()]:
            names = list(part.get("properties", {}))
            assert names == sorted(names)

    ctx = context()
    dish = MenuDish(dish="Paj", fresh=False, offers=[])
    answers: list[type[BaseModel]] = [menu_answer(ctx), recipe_answer(ctx, 30)]
    for answer in [*answers, week_answer(ctx, Menu([dish], [dish]))]:
        check(answer.model_json_schema())
