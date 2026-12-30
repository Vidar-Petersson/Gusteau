"""Small slips that code corrects before a plan is checked."""

import pytest
from planning import context, dish, item, offer, offer_id, servings, valid_plan

from gusteau.offers.models import Chain
from gusteau.planner import Catalogue, Ingredient, PlanContext, WeekPlan, check_plan
from gusteau.planner.tidy import tidy_plan
from gusteau.preferences import Preferences

BREAKFASTS = servings(*(f"{day} breakfast" for day in ["sunday", "monday", "tuesday"]))


def one_dish(*ingredients: Ingredient, portions: int = 3) -> WeekPlan:
    return WeekPlan(
        summary="", dishes=[dish("Frukost", BREAKFASTS, list(ingredients), portions=portions)]
    )


def tidied(ingredient: Ingredient, ctx: PlanContext | None = None) -> Ingredient:
    plan, _ = tidy_plan(one_dish(ingredient), ctx or context())
    [found] = plan.dishes[0].ingredients
    return found


def test_a_plan_without_slips_is_left_alone() -> None:
    plan = valid_plan()
    assert tidy_plan(plan, context()) == (plan, ())


def test_every_kind_of_slip_at_once_leaves_a_plan_that_passes() -> None:
    plan, ctx = valid_plan(), context()
    eggs = offer_id(ctx.catalogue, "Ägg")
    porridge, *rest, omelette, sandwich = plan.dishes
    slips = plan.model_copy(
        update={
            "dishes": [
                porridge.model_copy(
                    update={"portions": 1, "ingredients": [item("Havregryn", 1, "dl", "pantry")]}
                ),
                *rest,
                omelette.model_copy(
                    update={
                        "ingredients": [
                            item("Ägg", 330, "g", eggs),
                            item("Smör", 20, "g", "pantry"),
                            item("Salt", 1, "krm", "Salt"),
                        ]
                    }
                ),
                sandwich.model_copy(update={"name": "omelett"}),
            ]
        }
    )
    assert len(check_plan(slips, ctx)) == 5
    fixed, fixes = tidy_plan(slips, ctx)
    assert check_plan(fixed, ctx) == []
    assert fixes == (
        "Havregrynsgröt: it makes 7 portions, not 1, with 7 times as much of everything.",
        "Omelett: Ägg is given as 6 st instead of 330 g.",
        "Omelett: Smör is not in the pantry, so it is bought.",
        "Omelett: Salt had no source, so it is taken from the pantry.",
        "Another dish called omelett is now omelett (2).",
    )


@pytest.mark.parametrize(
    ("deal", "package", "name", "amount", "unit", "expected"),
    [
        ("2 för 50 kr", "12-pack", "Ägg", 130, "g", (2.5, "st")),
        ("2 för 50 kr", "12-pack", "Ägg", 400, "g", (7, "st")),
        ("2 för 50 kr", "12-pack", "Ägg", 5, "g", (0.5, "st")),
        ("20 kr/kg", None, "Banan", 3, "st", (360, "g")),
        ("20 kr", "1 kg", "Vetemjöl", 2, "dl", (120, "g")),
        ("20 kr", "1 l", "Mjölk", 309, "g", (300, "ml")),
    ],
)
def test_amounts_are_converted_to_what_the_offer_is_sold_by(
    deal: str, package: str | None, name: str, amount: float, unit: str, expected: tuple[float, str]
) -> None:
    ctx = context_with(name, deal, package)
    found = tidied(item(name, amount, unit, "c1"), ctx)
    assert (found.amount, found.unit) == expected
    assert found.source == "c1"


@pytest.mark.parametrize(
    ("deal", "package", "name", "amount", "unit"),
    [
        ("20 kr", "500 g", "Pasta", 1, "st"),  # a bag, or one piece of pasta?
        ("20 kr", None, "Ost", 300, "g"),  # how much is in one?
        ("20 kr", "1 st", "Ost", 300, "g"),
        ("50 kr", "3-pack", "Bacon", 280, "g"),  # three packets, not three slices
        ("20 kr/kg", None, "Banan", 1, "förp"),
        ("20 kr/kg", None, "Drakfrukt", 2, "st"),  # not in the food table
        ("20 kr/kg", None, "Lammstek", 2, "dl"),
    ],
)
def test_a_guess_is_left_to_the_model(
    deal: str, package: str | None, name: str, amount: float, unit: str
) -> None:
    ctx = context_with(name, deal, package)
    ingredient = item(name, amount, unit, "c1")
    assert tidied(ingredient, ctx) == ingredient
    assert any("so give" in problem for problem in check_plan(one_dish(ingredient), ctx))


def context_with(name: str, deal: str, package: str | None) -> PlanContext:
    base = context()
    offers = [offer(Chain.COOP, name, deal, package)]
    catalogue = Catalogue.build(offers, base.start, base.preferences)
    return PlanContext(base.start, base.preferences, catalogue, base.pantry)


def test_the_name_again_is_no_source_but_an_unknown_offer_is_the_models_mistake() -> None:
    assert tidied(item("Soja", 1, "msk", "soja")).source == "buy"
    assert tidied(item("Soja", 1, "msk", "c99")).source == "c99"


@pytest.mark.parametrize(
    ("people", "portions", "decilitres", "expected"),
    [
        (1, 1, 1, (3, 3)),  # one bowl, 130 kcal: made three times
        (2, 2, 2, (6, 6)),
        (1, 1, 10, (3, 10)),  # 1,300 kcal is no single bowl, so it is enough for all three
        (1, 2, 5, (2, 5)),  # 330 or 220 kcal: nobody can tell
        (1, 4, 1, (4, 1)),  # more portions than meals is fine
        (8, 1, 1, (24, 24)),
    ],
)
def test_too_few_portions(
    people: int, portions: int, decilitres: float, expected: tuple[int, float]
) -> None:
    plan = one_dish(item("Havregryn", decilitres, "dl", "buy"), portions=portions)
    fixed, _ = tidy_plan(plan, context(Preferences(people=people)))
    [porridge] = fixed.dishes
    assert (porridge.portions, porridge.ingredients[0].amount) == expected


def test_portions_are_left_alone_if_the_food_is_unknown_or_the_recipe_too_large() -> None:
    unknown = one_dish(item("Drakfrukt", 1, "st", "buy"), portions=1)
    assert tidy_plan(unknown, context()) == (unknown, ())
    week = servings(*(f"{day} breakfast" for day in ["sunday", "monday", "tuesday"] * 2))
    crowd = WeekPlan(
        summary="",
        dishes=[dish("Frukost", week, [item("Havregryn", 8, "dl", "buy")], portions=8)],
    )
    assert tidy_plan(crowd, context(Preferences(people=8))) == (crowd, ())
