from datetime import date

import pytest
from planning import START, catalogue, context, dish, item, offer_id, servings, valid_plan

from gusteau.planner import PlanContext, WeekPlan, check_plan
from gusteau.planner.check import MAX_PROBLEMS
from gusteau.preferences import Meal, Preferences, Weekday


def problems_with(plan: WeekPlan, preferences: Preferences | None = None) -> list[str]:
    return check_plan(plan, context(preferences))


def replace_dish(plan: WeekPlan, name: str, **changes: object) -> WeekPlan:
    dishes = [d.model_copy(update=changes) if d.name == name else d for d in plan.dishes]
    return plan.model_copy(update={"dishes": dishes})


def test_a_good_plan_has_no_problems() -> None:
    assert problems_with(valid_plan()) == []


def test_the_week_starts_on_the_first_day() -> None:
    ctx = PlanContext(date(2026, 12, 23), Preferences(), catalogue(), ())
    assert ctx.days[0] is Weekday.WEDNESDAY
    assert ctx.days[-1] is Weekday.TUESDAY
    assert ctx.date_of(Weekday.MONDAY) == date(2026, 12, 28)


def test_every_meal_must_be_eaten() -> None:
    plan = valid_plan()
    plan = plan.model_copy(update={"dishes": [d for d in plan.dishes if d.name != "Omelett"]})
    assert problems_with(plan) == ["Nothing is planned for friday dinner, saturday dinner."]


def test_a_meal_may_not_be_eaten_twice() -> None:
    plan = replace_dish(
        valid_plan(),
        "Omelett",
        servings=servings("friday dinner", "saturday dinner", "sunday dinner"),
    )
    problems = problems_with(plan)
    assert "sunday dinner is eaten twice (Kycklinggryta and Omelett); keep only one." in problems


def test_only_planned_meals_may_be_served() -> None:
    plan = valid_plan()
    plan = plan.model_copy(
        update={"dishes": [d for d in plan.dishes if d.name != "Havregrynsgröt"]}
    )
    preferences = Preferences(meals=[Meal.LUNCH, Meal.DINNER])
    assert problems_with(plan, preferences) == []
    with_breakfast = valid_plan()
    assert problems_with(with_breakfast, preferences) == [
        "Havregrynsgröt is served at breakfast, but breakfast is not planned."
    ]


def test_there_must_be_a_portion_per_person_and_meal() -> None:
    preferences = Preferences(people=2)
    problems = problems_with(valid_plan(), preferences)
    assert "Linssoppa makes 2 portions, but 2 meals for 2 people need 4." in problems


def test_food_is_not_eaten_before_it_is_cooked() -> None:
    plan = replace_dish(valid_plan(), "Linssoppa", cooked_on=Weekday.TUESDAY)
    assert problems_with(plan) == [
        "Linssoppa is eaten on monday (dinner) before it is cooked on tuesday. "
        "The week runs sunday to saturday."
    ]


def test_cooked_food_waits_too_long_only_without_a_freezer() -> None:
    plan = replace_dish(
        valid_plan(),
        "Kycklinggryta",
        servings=servings("sunday dinner", "monday lunch", "tuesday lunch", "thursday dinner"),
    )
    plan = replace_dish(
        plan,
        "Pasta med tomatsås",
        servings=servings("wednesday dinner", "thursday lunch", "friday lunch", "wednesday lunch"),
    )
    assert problems_with(plan) == []
    assert problems_with(plan, Preferences(freezer=False)) == [
        "Kycklinggryta is eaten on thursday, 4 days after it is cooked; food may wait at "
        "most 3 days and there is no freezer."
    ]


def test_batch_cooking_fits_the_time_for_a_batch_day() -> None:
    plan = replace_dish(valid_plan(), "Kycklinggryta", active_minutes=130)
    assert problems_with(plan) == [
        "sunday: 130 minutes of cooking (Kycklinggryta), more than the 120 allowed on a "
        "batch-cooking day."
    ]


def test_cooking_on_other_days_fits_a_weekday_evening() -> None:
    plan = replace_dish(valid_plan(), "Linssoppa", active_minutes=45)
    assert problems_with(plan) == [
        "monday: 45 minutes of cooking (Linssoppa), more than the 30 allowed on a day that "
        "is not a batch-cooking day."
    ]


def test_a_dish_made_fresh_each_time_fits_a_weekday_evening() -> None:
    plan = replace_dish(valid_plan(), "Omelett", active_minutes=35)
    assert problems_with(plan) == [
        "Omelett takes 35 minutes each time it is made; a meal made fresh may take at most 30."
    ]


def test_avoided_foods_are_found_in_names_and_offers() -> None:
    problems = problems_with(valid_plan(), Preferences(avoid=["ÄGG", "kyckling"]))
    assert problems == [
        "Kycklinggryta: Kycklinggryta contains 'kyckling', which is avoided.",
        "Kycklinggryta: Kycklingfilé contains 'kyckling', which is avoided.",
        "Omelett: Ägg contains 'ägg', which is avoided.",
        "Ägg och smörgås: Ägg och smörgås contains 'ägg', which is avoided.",
        "Ägg och smörgås: Ägg contains 'ägg', which is avoided.",
    ]


def test_ingredients_come_from_real_offers_and_the_pantry() -> None:
    cat = catalogue()
    chicken = offer_id(cat, "Kycklingfilé")
    plan = replace_dish(
        valid_plan(cat),
        "Omelett",
        ingredients=[
            item("Ägg", 6, "st", "C99"),
            item("Smör", 1, "msk", "pantry"),
            item("Salt", 1, "krm", " Pantry "),
            item("Kyckling", 2, "st", chicken),
        ],
    )
    assert problems_with(plan) == [
        "Omelett: 'C99' (Ägg) is not an offer id in the list. Use 'buy' for things that are "
        "not on offer.",
        "Omelett: Smör is not in the pantry list. Use the pantry's own name for it, or "
        "source 'buy'.",
        f"Omelett: {chicken} (Kycklingfilé) is sold in packages of ca 900 g, so give "
        "Kyckling in g or kg, or förp for whole packages, not st.",
    ]


def test_every_dish_has_a_name_of_its_own_and_a_recipe() -> None:
    plan = valid_plan()
    empty = dish("Omelett", [], [], portions=1).model_copy(update={"steps": []})
    plan = plan.model_copy(update={"dishes": [*plan.dishes, empty]})
    problems = problems_with(plan)
    assert problems == [
        "Two dishes are called Omelett; give each its own name.",
        "Omelett is not eaten at any meal.",
        "Omelett has no ingredients.",
        "Omelett has no recipe steps.",
    ]


def test_problems_are_capped() -> None:
    plan = WeekPlan(
        summary="",
        dishes=[
            dish(f"Rätt {n}", servings("sunday dinner"), [item("X", 1, "st", "c99")])
            for n in range(40)
        ],
    )
    problems = problems_with(plan)
    assert len(problems) == MAX_PROBLEMS + 1
    assert problems[-1].startswith("... and ")


@pytest.mark.parametrize("start", [START, date(2026, 12, 21)])
def test_context_days_cover_a_week(start: date) -> None:
    days = PlanContext(start, Preferences(), catalogue(), ()).days
    assert sorted(days) == sorted(Weekday)
