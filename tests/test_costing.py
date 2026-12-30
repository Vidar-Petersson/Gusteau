from decimal import Decimal

import pytest
from planning import START, catalogue, dish, item, offer, offer_id, servings, valid_plan

from gusteau.offers.models import Chain
from gusteau.planner import Catalogue, Dimension, Quantity, WeekPlan, shopping_list
from gusteau.planner.costing import OfferLine, unit_problem
from gusteau.preferences import Preferences


def line_for(name: str, *ingredients: tuple[float, str]) -> OfferLine:
    """The shopping-list line when one dish needs ``ingredients`` of the offer ``name``."""
    cat = catalogue()
    source = offer_id(cat, name)
    plan = WeekPlan(
        summary="",
        dishes=[
            dish(
                "Rätt",
                servings("sunday dinner"),
                [item(name, amount, unit, source) for amount, unit in ingredients],
            )
        ],
    )
    [line] = shopping_list(plan, cat.offers).offers
    return line


def test_price_per_kg_for_a_package_of_about_900_g() -> None:
    line = line_for("Kycklingfilé", (600, "g"))
    assert (line.packages, line.cost, line.approximate) == (1, Decimal("80.91"), True)


def test_a_package_size_range_counts_its_low_end_and_is_approximate() -> None:
    salmon = offer(Chain.COOP, "Laxfilé", "199 kr/kg", "500-650 g", category="Fisk")
    cat = Catalogue.build([salmon], START, Preferences())
    plan = WeekPlan(
        summary="",
        dishes=[dish("Lax", servings("sunday dinner"), [item("lax", 1, "förp", "c1")])],
    )
    [line] = shopping_list(plan, cat.offers).offers
    assert (line.packages, line.cost, line.approximate) == (1, Decimal("99.50"), True)


def test_amounts_in_different_units_add_up() -> None:
    line = line_for("Kycklingfilé", (0.6, "kg"), (1, "förp"))
    assert line.packages == 2


def test_loose_goods_are_weighed() -> None:
    line = line_for("Tomater", (450, "g"))
    assert line.packages is None
    assert line.loose == Quantity(Decimal(450), Dimension.MASS)
    assert line.cost == Decimal("13.46")  # 13.455 rounded half up


def test_price_per_piece() -> None:
    line = line_for("Avokado", (3, "st"))
    assert (line.packages, line.cost) == (3, Decimal(30))


def test_multi_buy_rounds_up_to_the_deal() -> None:
    line = line_for("Krossade tomater", (800, "g"))
    assert (line.packages, line.cost, line.extra) == (3, Decimal(25), 1)


def test_multi_buy_counts_packages_from_pieces() -> None:
    line = line_for("Ägg", (10, "st"))  # one 12-pack, but the deal is 2 for 50 kr
    assert (line.packages, line.cost, line.extra) == (2, Decimal(50), 1)


def test_a_simple_price_is_per_package() -> None:
    line = line_for("Gul lök", (300, "g"))
    assert (line.packages, line.cost, line.extra) == (1, Decimal(10), 0)


@pytest.mark.parametrize("name", ["Lösgodis", "Kaffe"])
def test_deals_without_a_price_are_not_costed(name: str) -> None:
    line = line_for(name, (1, "förp"))
    assert line.cost is None
    assert line.packages == 1


def test_the_week_costs_what_its_offers_cost() -> None:
    cat = catalogue()
    shopping = shopping_list(valid_plan(cat), cat.offers)
    costs = {line.offer.name: line.cost for line in shopping.offers}
    assert costs == {
        "Kycklingfilé": Decimal("80.91"),
        "Krossade tomater": Decimal(25),  # 800 g + 1 can = 3 cans
        "Pasta": Decimal(30),
        "Gul lök": Decimal(10),
        "Ägg": Decimal(50),
    }
    assert shopping.total(Chain.COOP) == Decimal("135.91")
    assert shopping.total(Chain.ICA) == Decimal(60)
    assert shopping.total() == Decimal("195.91")
    assert shopping.unpriced() == 0


def test_offer_lines_follow_the_catalogue_and_name_their_dishes() -> None:
    cat = catalogue()
    shopping = shopping_list(valid_plan(cat), cat.offers)
    assert [line.offer_id for line in shopping.offers] == sorted(
        (line.offer_id for line in shopping.offers), key=list(cat.offers).index
    )
    tomatoes = next(line for line in shopping.offers if line.offer.name == "Krossade tomater")
    assert tomatoes.dishes == ("Kycklinggryta", "Pasta med tomatsås")


def test_other_items_are_listed_by_name_without_price() -> None:
    cat = catalogue()
    plan = WeekPlan(
        summary="",
        dishes=[
            dish("A", servings("sunday dinner"), [item("Gul lök", 2, "st", "buy")]),
            dish(
                "B",
                servings("monday dinner"),
                [
                    item("gul  lök", 1, "st", "buy"),
                    item("Gul lök", 200, "g", "buy"),
                    item("Tacokrydda", 1, "förp", "buy"),
                    item("Salt", 1, "tsk", "pantry"),
                    item("Vatten", 1, "l", "buy"),
                ],
            ),
        ],
    )
    other = shopping_list(plan, cat.offers).other
    assert [(line.name, line.amounts, line.dishes) for line in other] == [
        (
            "Gul lök",
            (Quantity(Decimal(200), Dimension.MASS), Quantity(Decimal(3), Dimension.COUNT)),
            ("A", "B"),
        ),
        ("Tacokrydda", ("1 förp",), ("B",)),
    ]


@pytest.mark.parametrize(
    ("name", "amount", "unit", "advice"),
    [
        ("Kycklingfilé", 2, "st", "in g or kg, or förp for whole packages, not st"),
        ("Tomater", 1, "förp", "in g or kg, not förp"),
        ("Avokado", 200, "g", "in st, not g"),
        ("Krossade tomater", 1, "dl", "in g or kg, or förp for whole packages, not dl"),
    ],
)
def test_units_that_cannot_be_costed_are_explained(
    name: str, amount: float, unit: str, advice: str
) -> None:
    cat = catalogue()
    source = offer_id(cat, name)
    problem = unit_problem(source, cat.offers[source], item(name, amount, unit, source))
    assert problem is not None
    assert problem.startswith(f"{source} ({name}) is sold ")
    assert problem.endswith(advice + ".")


@pytest.mark.parametrize(
    ("name", "unit"),
    [("Kycklingfilé", "kg"), ("Kycklingfilé", "förp"), ("Tomater", "g"), ("Ägg", "st")],
)
def test_units_that_can_be_costed(name: str, unit: str) -> None:
    cat = catalogue()
    source = offer_id(cat, name)
    assert unit_problem(source, cat.offers[source], item(name, 1, unit, source)) is None
