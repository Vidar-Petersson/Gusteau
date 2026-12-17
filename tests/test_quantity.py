from decimal import Decimal

import pytest

from gusteau.planner import Dimension, Quantity, Unit, format_quantity, parse_package
from gusteau.planner.quantity import format_number, to_quantity


@pytest.mark.parametrize(
    ("text", "amount", "dimension", "approximate"),
    [
        ("500 g", "500", Dimension.MASS, False),
        ("ca 900 g", "900", Dimension.MASS, True),
        ("Ca. 1,2 kg", "1200", Dimension.MASS, True),
        ("1 kg", "1000", Dimension.MASS, False),
        ("3 hg", "300", Dimension.MASS, False),
        ("500-650 g", "500", Dimension.MASS, False),
        ("1,5 l", "1500", Dimension.VOLUME, False),
        ("33 cl", "330", Dimension.VOLUME, False),
        ("6x33 cl", "1980", Dimension.VOLUME, False),
        ("2 x 400 g", "800", Dimension.MASS, False),
        ("12-pack", "12", Dimension.COUNT, False),
        ("6 st", "6", Dimension.COUNT, False),
        ("400g, flera sorter", "400", Dimension.MASS, False),
    ],
)
def test_package_sizes(text: str, amount: str, dimension: Dimension, approximate: bool) -> None:
    assert parse_package(text) == Quantity(Decimal(amount), dimension, approximate)


@pytest.mark.parametrize("text", [None, "", "Flera sorter", "styck", "0 g", "500 gröna"])
def test_unknown_package_sizes(text: str | None) -> None:
    assert parse_package(text) is None


@pytest.mark.parametrize(
    ("amount", "unit", "base", "dimension"),
    [
        ("2", Unit.DL, "200", Dimension.VOLUME),
        ("1", Unit.MSK, "15", Dimension.VOLUME),
        ("0.5", Unit.KG, "500", Dimension.MASS),
        ("3", Unit.ST, "3", Dimension.COUNT),
    ],
)
def test_recipe_units_become_base_units(
    amount: str, unit: Unit, base: str, dimension: Dimension
) -> None:
    assert to_quantity(Decimal(amount), unit) == Quantity(Decimal(base), dimension)


def test_whole_packages_have_no_base_unit() -> None:
    assert to_quantity(Decimal(2), Unit.FORP) is None


@pytest.mark.parametrize(
    ("quantity", "text"),
    [
        (Quantity(Decimal(1200), Dimension.MASS), "1,2 kg"),
        (Quantity(Decimal("300.0"), Dimension.MASS), "300 g"),
        (Quantity(Decimal(900), Dimension.MASS, approximate=True), "ca 900 g"),
        (Quantity(Decimal(1500), Dimension.VOLUME), "1,5 l"),
        (Quantity(Decimal(250), Dimension.VOLUME), "2,5 dl"),
        (Quantity(Decimal(15), Dimension.VOLUME), "15 ml"),
        (Quantity(Decimal(3), Dimension.COUNT), "3 st"),
    ],
)
def test_quantities_read_the_swedish_way(quantity: Quantity, text: str) -> None:
    assert format_quantity(quantity) == text
    assert str(quantity) == text


def test_numbers_drop_trailing_zeros() -> None:
    assert format_number(Decimal("80.10")) == "80,1"
    assert format_number(Decimal("1000")) == "1000"
