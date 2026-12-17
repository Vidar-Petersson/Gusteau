"""Amounts of food: units, package sizes and how they are written.

Recipes use kitchen units (grams, decilitres, tablespoons, pieces); stores sell packages
("ca 900 g", "6x33 cl", "12-pack"). Everything is converted to one base unit per kind of
amount (grams, millilitres or pieces), so code can add and compare amounts exactly.
"""

import re
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

from gusteau.offers.deals import parse_number


class Dimension(StrEnum):
    """What kind of amount, named after its base unit."""

    MASS = "g"
    VOLUME = "ml"
    COUNT = "st"


class Unit(StrEnum):
    """Units a recipe may use. Swedish abbreviations, as in Swedish recipes."""

    G = "g"
    KG = "kg"
    ML = "ml"
    DL = "dl"
    L = "l"
    MSK = "msk"
    """Tablespoon, 15 ml."""
    TSK = "tsk"
    """Teaspoon, 5 ml."""
    KRM = "krm"
    """Pinch (kryddmått), 1 ml."""
    ST = "st"
    """Pieces: eggs, onions, tortillas."""
    FORP = "förp"
    """Whole packages of the offer the ingredient comes from."""


_UNIT_SIZES: dict[Unit, tuple[Dimension, Decimal]] = {
    Unit.G: (Dimension.MASS, Decimal(1)),
    Unit.KG: (Dimension.MASS, Decimal(1000)),
    Unit.ML: (Dimension.VOLUME, Decimal(1)),
    Unit.DL: (Dimension.VOLUME, Decimal(100)),
    Unit.L: (Dimension.VOLUME, Decimal(1000)),
    Unit.MSK: (Dimension.VOLUME, Decimal(15)),
    Unit.TSK: (Dimension.VOLUME, Decimal(5)),
    Unit.KRM: (Dimension.VOLUME, Decimal(1)),
    Unit.ST: (Dimension.COUNT, Decimal(1)),
}


@dataclass(frozen=True, slots=True)
class Quantity:
    """An amount in a base unit: grams, millilitres or pieces."""

    amount: Decimal
    dimension: Dimension
    approximate: bool = False
    """True for sizes such as "ca 900 g": the real package may weigh a little more or less."""

    def __str__(self) -> str:
        return format_quantity(self)


def to_quantity(amount: Decimal, unit: Unit) -> Quantity | None:
    """``amount`` of ``unit`` in its base unit, or None for whole packages (``förp``)."""
    if unit is Unit.FORP:
        return None
    dimension, size = _UNIT_SIZES[unit]
    return Quantity(amount * size, dimension)


# Package sizes as the stores write them. The words after the size are ignored.
_PACKAGE_UNITS: dict[str, tuple[Dimension, Decimal]] = {
    "g": (Dimension.MASS, Decimal(1)),
    "gr": (Dimension.MASS, Decimal(1)),
    "gram": (Dimension.MASS, Decimal(1)),
    "hg": (Dimension.MASS, Decimal(100)),
    "kg": (Dimension.MASS, Decimal(1000)),
    "ml": (Dimension.VOLUME, Decimal(1)),
    "cl": (Dimension.VOLUME, Decimal(10)),
    "dl": (Dimension.VOLUME, Decimal(100)),
    "l": (Dimension.VOLUME, Decimal(1000)),
    "lit": (Dimension.VOLUME, Decimal(1000)),
    "liter": (Dimension.VOLUME, Decimal(1000)),
    "st": (Dimension.COUNT, Decimal(1)),
    "p": (Dimension.COUNT, Decimal(1)),
    "pack": (Dimension.COUNT, Decimal(1)),
    "pck": (Dimension.COUNT, Decimal(1)),
}
_NUM = r"\d+(?:[.,]\d+)?"
_PACKAGE = re.compile(
    rf"""^\s*
    (?P<about>ca\.?\s*)?
    (?:(?P<count>\d+)\s*[x\u00d7]\s*)?          # "6x33 cl": six of them
    (?P<amount>{_NUM})
    (?P<upper>\s*-\s*{_NUM})?              # "500-650 g": a range, the low end counts
    \s*-?\s*
    (?P<unit>{"|".join(sorted(_PACKAGE_UNITS, key=len, reverse=True))})
    (?![a-zåäö])""",
    re.IGNORECASE | re.VERBOSE,
)


def parse_package(text: str | None) -> Quantity | None:
    """The size of one package, or None if the text gives none we understand.

    "ca 900 g", "1,5 l", "6x33 cl", "12-pack" and "500-650 g" are understood. A range
    counts as its low end, so the shopping list never buys too little, and is approximate
    like "ca 900 g", so a cost worked out from it is marked as one.
    """
    if not text or not (match := _PACKAGE.match(text)):
        return None
    dimension, size = _PACKAGE_UNITS[match["unit"].lower()]
    count = int(match["count"]) if match["count"] else 1
    amount = parse_number(match["amount"]) * size * count
    if amount <= 0:
        return None
    approximate = bool(match["about"] or match["upper"])
    return Quantity(amount, dimension, approximate)


def format_number(value: Decimal, places: int = 2) -> str:
    """A number the Swedish way: decimal comma, no trailing zeros. 1.50 -> "1,5"."""
    rounded = round(value, places).normalize()
    text = f"{rounded:f}"
    return text.replace(".", ",")


def format_quantity(quantity: Quantity) -> str:
    """A quantity in the unit a person would use: "1,2 kg", "300 g", "2 dl", "3 st"."""
    amount, dimension = quantity.amount, quantity.dimension
    prefix = "ca " if quantity.approximate else ""
    match dimension:
        case Dimension.MASS if amount >= 1000:
            text = f"{format_number(amount / 1000)} kg"
        case Dimension.MASS:
            text = f"{format_number(amount, 0)} g"
        case Dimension.VOLUME if amount >= 1000:
            text = f"{format_number(amount / 1000)} l"
        case Dimension.VOLUME if amount >= 100:
            text = f"{format_number(amount / 100, 1)} dl"
        case Dimension.VOLUME:
            text = f"{format_number(amount, 0)} ml"
        case Dimension.COUNT:
            text = f"{format_number(amount, 1)} st"
    return prefix + text
