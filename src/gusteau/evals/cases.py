"""The example weeks the planner is tested on.

Each week is a YAML file in ``cases/``: a start date, preferences, a pantry, recent
dishes and the offers. The offers are made up, in the style of the stores' own, because
fetched offers may never be committed. An offer is one line, so a week is easy to read
and edit:

    name | package | price | member
"""

from datetime import date, timedelta
from decimal import Decimal
from functools import cache
from importlib.resources import files
from typing import Annotated

import yaml
from pydantic import BaseModel, BeforeValidator, ConfigDict

from gusteau.offers.deals import parse_deal_text
from gusteau.offers.models import Chain, DealKind, Offer
from gusteau.planner import Catalogue, PlanContext
from gusteau.planner.quantity import Dimension, format_number, parse_package
from gusteau.preferences import Preferences


class CaseError(ValueError):
    """An example week is missing or not written correctly."""


def _comparison_price(offer: Offer) -> str | None:
    """The comparison price a store would print, e.g. "49,80 kr/kg"."""
    package, price = parse_package(offer.package), offer.deal.price_per_item
    if package is None or price is None or offer.deal.kind is not DealKind.FIXED:
        return None
    if package.dimension is Dimension.COUNT:
        return f"{format_number(price / package.amount)} kr/st"
    unit = "kg" if package.dimension is Dimension.MASS else "l"
    return f"{format_number(price / package.amount * Decimal(1000))} kr/{unit}"


def parse_offer(line: str, chain: Chain, category: str, start: date) -> Offer:
    """One offer line, valid for the week that starts on ``start``."""
    fields = [field.strip() for field in line.split("|")]
    if len(fields) not in (3, 4) or fields[3:] not in ([], ["member"]):
        raise CaseError(f"expected 'name | package | price [| member]', not {line!r}")
    name, package, price = fields[:3]
    deal = parse_deal_text(price)
    if deal.kind is DealKind.UNKNOWN:
        raise CaseError(f"cannot read the price in {line!r}")
    offer = Offer(
        chain=chain,
        store_id="example",
        offer_id=f"{chain}-{name}".casefold(),
        name=name,
        package=None if package == "-" else package,
        category=category,
        deal=deal,
        member_only=len(fields) == 4,
        valid_to=start + timedelta(days=6),
    )
    return offer.model_copy(update={"comparison_price": _comparison_price(offer)})


def _one_line(text: object) -> object:
    return " ".join(text.split()) if isinstance(text, str) else text


class Case(BaseModel):
    """One example week."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str
    about: Annotated[str, BeforeValidator(_one_line)]
    """What makes this week worth testing."""
    start: date
    preferences: Preferences
    pantry: tuple[str, ...]
    recent: tuple[str, ...]
    """Dishes from the weeks before."""
    offers: dict[Chain, dict[str, tuple[str, ...]]]
    """Offer lines by store and category."""

    def context(self) -> PlanContext:
        """The week as the planner sees it."""
        offers = [
            parse_offer(line, chain, category, self.start)
            for chain, categories in self.offers.items()
            for category, lines in categories.items()
            for line in lines
        ]
        return PlanContext(
            start=self.start,
            preferences=self.preferences,
            catalogue=Catalogue.build(offers, self.start, self.preferences),
            pantry=self.pantry,
        )


@cache
def load_cases() -> dict[str, Case]:
    """Every example week by name, in alphabetical order."""
    folder = files("gusteau.evals").joinpath("cases")
    cases: dict[str, Case] = {}
    for file in sorted(folder.iterdir(), key=lambda f: f.name):
        if file.name.endswith(".yaml"):
            name = file.name.removesuffix(".yaml")
            data = yaml.safe_load(file.read_text(encoding="utf-8"))
            cases[name] = Case.model_validate({"name": name, **data})
    return cases


def pick_cases(names: list[str]) -> list[Case]:
    """The named weeks, or all of them if no name is given. Raises CaseError."""
    cases = load_cases()
    if unknown := [name for name in names if name not in cases]:
        raise CaseError(f"no example week called {unknown[0]}. Choose from: {', '.join(cases)}")
    return [cases[name] for name in cases if not names or name in names]
