"""When dishes are cooked, worked out from when they are eaten."""

from random import Random

import pytest
from planning import context, dish, item, servings

from gusteau.planner import Serving, WeekPlan, check_plan
from gusteau.planner.schedule import Cooking, cookings, schedule
from gusteau.preferences import Meal, Preferences, Weekday

SUNDAY, MONDAY, WEDNESDAY = Weekday.SUNDAY, Weekday.MONDAY, Weekday.WEDNESDAY


@pytest.mark.parametrize(
    ("eaten", "day"),
    [
        (["sunday dinner", "monday lunch"], SUNDAY),
        (["monday dinner", "tuesday lunch"], MONDAY),  # dinner is cooked the same evening
        (["tuesday lunch", "wednesday lunch"], SUNDAY),  # boxes: the batch-cooking day before
        (["thursday lunch", "friday lunch"], WEDNESDAY),
        (["wednesday lunch"], SUNDAY),  # not on Wednesday itself: the box leaves in the morning
        (["saturday lunch"], Weekday.SATURDAY),  # no box that day
        (["sunday breakfast"], SUNDAY),  # nothing comes before the first day
    ],
)
def test_food_is_cooked_as_late_as_it_can_be(eaten: list[str], day: Weekday) -> None:
    plan, problems = schedule({"Gryta": servings(*eaten)}, set(), context())
    assert not problems
    assert plan["Gryta"].day is day


def test_a_day_shares_its_time_between_the_dishes() -> None:
    eaten = {
        "Gryta": servings("sunday dinner"),
        "Soppa": servings("monday lunch"),
        "Paj": servings("sunday lunch"),
        "Gröt": servings("sunday breakfast", "monday breakfast"),
    }
    plan, problems = schedule(eaten, {"Gröt"}, context())
    assert not problems
    assert plan["Gryta"] == plan["Soppa"] == plan["Paj"] == Cooking(SUNDAY, 40)
    assert plan["Gröt"] == Cooking(None, 30)


def test_a_box_is_cooked_earlier_if_the_evening_before_is_full() -> None:
    preferences = Preferences(cooking_days=[SUNDAY])
    eaten = {"Gryta": servings("tuesday dinner"), "Soppa": servings("wednesday lunch")}
    plan, problems = schedule(eaten, set(), context(preferences))
    assert not problems
    assert (plan["Gryta"].day, plan["Soppa"].day) == (Weekday.TUESDAY, SUNDAY)


def test_without_a_freezer_a_dish_is_cooked_again_for_meals_far_apart() -> None:
    eaten = servings("friday dinner", "monday lunch", "monday dinner", "tuesday lunch")
    assert list(cookings("Gryta", eaten, context())) == ["Gryta"]
    fresh_food = context(Preferences(freezer=False, max_fridge_days=2))
    assert cookings("Gryta", eaten, fresh_food) == {
        "Gryta": servings("monday lunch", "monday dinner", "tuesday lunch"),
        "Gryta (2)": servings("friday dinner"),
    }


def test_what_cannot_be_cooked_is_a_problem() -> None:
    ctx = context(Preferences(freezer=False, max_fridge_days=1, cooking_days=[SUNDAY]))
    three = {
        "Gryta": servings("friday dinner"),
        "Soppa": servings("saturday lunch"),
        "Paj": servings("saturday dinner"),
    }
    _, [busy] = schedule(three, set(), ctx)
    assert "no time to cook Paj on saturday, when Soppa is cooked" in busy

    many = {"Gröt": servings(*["monday breakfast"] * 6)}
    _, [large] = schedule(many, {"Gröt"}, context(Preferences(people=8)))
    assert large == "Gröt is eaten 6 times; the most is 5."


@pytest.mark.parametrize("seed", range(4))
def test_a_schedule_without_problems_passes_every_check(seed: int) -> None:
    random, passed = Random(seed), 0
    for _ in range(100):
        people = random.randint(1, 5)
        ctx = context(
            Preferences(
                people=people,
                freezer=random.random() < 0.5,
                max_fridge_days=random.randint(2, 5),
                weekday_minutes=random.choice([15, 30, 45]),
                cooking_days=random.sample(list(Weekday), 2),
            )
        )
        names = [f"Rätt {n}" for n in range(random.randint(4, 8))]
        eaten: dict[str, list[Serving]] = {}
        name = names[0]
        for day in ctx.days:
            for meal in Meal:
                name = name if random.random() < 0.4 else random.choice(names)
                eaten.setdefault(name, []).append(Serving(day=day, meal=meal))
        fresh = set(random.sample(names, 3))
        eaten = {
            batch: at
            for name, meals in eaten.items()
            for batch, at in (
                {name: meals} if name in fresh else cookings(name, meals, ctx)
            ).items()
        }
        plan, problems = schedule(eaten, fresh, ctx)
        if problems:
            continue
        passed += 1
        dishes = [
            dish(
                name,
                at,
                [item("Potatis", 1, "kg", "buy")],
                cooked_on=plan[name].day,
                minutes=plan[name].minutes,
                portions=people * len(at),
            )
            for name, at in eaten.items()
        ]
        assert check_plan(WeekPlan(summary="", dishes=dishes), ctx) == []
    assert passed > 5
