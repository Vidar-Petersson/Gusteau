"""Which Swedish produce is in season, month by month.

There is no open, machine-readable Swedish seasonal dataset, so Gusteau ships its own
small table, ``produce.json``, in this package. For each item it lists the months it is
harvested fresh in (southern) Sweden and the months Swedish produce is still sold from
storage; every other month it is imported. Seasonal produce tends to be cheaper and
better, so the planner uses this alongside the week's offers.

The table was drafted with an LLM and spot-checked by hand (see ``_about`` in the file).
Correct it freely: the tests check its structure, not its horticulture.
"""

import json
from enum import StrEnum
from functools import cache
from importlib.resources import files
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

type Month = Annotated[int, Field(ge=1, le=12)]


def _check_month(month: int) -> None:
    if not 1 <= month <= 12:
        raise ValueError(f"month must be 1-12, not {month}")


class Availability(StrEnum):
    SEASON = "season"
    """Harvested fresh in Sweden this month."""

    STORED = "stored"
    """Swedish produce sold from storage."""

    IMPORTED = "imported"
    """Not available from Swedish growers this month."""


class Category(StrEnum):
    VEGETABLE = "vegetable"
    FRUIT = "fruit"
    BERRY = "berry"
    MUSHROOM = "mushroom"
    HERB = "herb"


class Produce(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str
    """Swedish name, as it appears in the stores' offers."""
    name_en: str
    category: Category
    season: list[Month]
    stored: list[Month] = []

    @model_validator(mode="after")
    def _months_do_not_overlap(self) -> Self:
        if overlap := set(self.season) & set(self.stored):
            raise ValueError(f"{self.name}: months both in season and stored: {sorted(overlap)}")
        return self

    def availability(self, month: int) -> Availability:
        """How this item is available in ``month`` (1-12)."""
        _check_month(month)
        if month in self.season:
            return Availability.SEASON
        if month in self.stored:
            return Availability.STORED
        return Availability.IMPORTED


class _Table(BaseModel):
    produce: list[Produce]


@cache
def load_produce() -> tuple[Produce, ...]:
    """The whole table, read once from the package."""
    text = files("gusteau.seasonal").joinpath("produce.json").read_text(encoding="utf-8")
    return tuple(_Table.model_validate(json.loads(text)).produce)


def produce_by_availability(month: int) -> dict[Availability, list[Produce]]:
    """All produce grouped by how it is available in ``month`` (1-12)."""
    _check_month(month)
    groups: dict[Availability, list[Produce]] = {kind: [] for kind in Availability}
    for item in load_produce():
        groups[item.availability(month)].append(item)
    return groups
