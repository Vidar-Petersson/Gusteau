"""A small table of everyday foods: about what they cost, weigh and contain.

It lets code add up energy and protein, and lets the evals put a price on ingredients
that are not on offer. Nutrition comes from the Swedish Food Agency's food database;
prices and weights are rough estimates. That is good enough to compare two models' plans
and to notice a week with far too little food (see ``nutrition``), and not good enough to
tell anyone what their food costs or contains, so a plan never shows these numbers.
"""

import re
from dataclasses import dataclass
from decimal import Decimal
from functools import cache
from importlib.resources import files
from typing import Self

import yaml
from pydantic import BaseModel, ConfigDict, model_validator

from gusteau.planner.quantity import Dimension, Quantity

_MIN_ENDING = 5
"""Shorter words must match a whole word: "ris" is not in "lakrits", nor "ägg" in "pålägg"."""


class Food(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str
    words: tuple[str, ...]
    """What recipes and stores call it, lower case, singular and plural."""
    source: int | None
    """Its number in the Swedish Food Agency's database; None if the values are our own."""
    kcal: Decimal
    """Per 100 g of the edible part."""
    protein: Decimal
    """Grams per 100 g of the edible part."""
    kr_per_kg: Decimal
    """A rough regular price."""
    g_per_dl: Decimal | None = None
    g_per_st: Decimal | None = None
    edible: Decimal = Decimal(1)
    """The share that is eaten: not the peel of a banana or the bones of a chicken."""

    @model_validator(mode="after")
    def _words_are_lower_case(self) -> Self:
        if bad := [word for word in self.words if word != word.casefold()]:
            raise ValueError(f"{self.name}: write {bad[0]!r} in lower case")
        return self

    @property
    def is_protein_source(self) -> bool:
        """Meat, fish, eggs, cheese or lentils, but not pasta: that is mostly starch."""
        return self.protein >= 10 and self.protein * 4 >= self.kcal * Decimal("0.17")

    def grams(self, quantity: Quantity) -> Decimal | None:
        """The weight of ``quantity`` as bought, or None if the table does not say."""
        match quantity.dimension:
            case Dimension.MASS:
                return quantity.amount
            case Dimension.VOLUME:
                return quantity.amount * self.g_per_dl / 100 if self.g_per_dl else None
            case Dimension.COUNT:
                return quantity.amount * self.g_per_st if self.g_per_st else None

    def amount(self, grams: Decimal, dimension: Dimension) -> Decimal | None:
        """The opposite: how many grams, millilitres or pieces weigh ``grams``."""
        match dimension:
            case Dimension.MASS:
                return grams
            case Dimension.VOLUME:
                return grams * 100 / self.g_per_dl if self.g_per_dl else None
            case Dimension.COUNT:
                return grams / self.g_per_st if self.g_per_st else None


@dataclass(frozen=True)
class FoodTable:
    foods: tuple[Food, ...]

    def find(self, name: str) -> Food | None:
        """The food an ingredient name means, or None.

        The longest known word wins, so "krossade tomater" is not "tomater". A word may
        also end a longer one ("babyspenat" is "spenat"), because the last part of a
        Swedish compound says what the thing is.
        """
        text = " ".join(re.findall(r"[^\W\d_]+", name.casefold()))
        best: tuple[int, Food] | None = None
        for food in self.foods:
            for word in food.words:
                start = r"" if len(word) >= _MIN_ENDING else r"\b"
                if (best is None or len(word) > best[0]) and re.search(
                    rf"{start}{re.escape(word)}\b", text
                ):
                    best = len(word), food
        return best[1] if best else None


@cache
def load_foods() -> FoodTable:
    """The table, read once from the package."""
    text = files("gusteau.planner").joinpath("foods.yaml").read_text(encoding="utf-8")
    return FoodTable(tuple(Food.model_validate(item) for item in yaml.safe_load(text)))
