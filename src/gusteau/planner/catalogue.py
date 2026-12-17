"""The week's offers the planner may use, each with a short id.

The model sees every usable offer on one line and refers to it by id ("c12"), so code
can find the exact offer, package and deal behind each ingredient. Offers that do not
help, such as cleaning products, member prices without membership or offers that have
ended, are left out before the model sees them.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from typing import Self

from gusteau.offers.models import Chain, Offer
from gusteau.preferences import Preferences

_PREFIX = {Chain.COOP: "c", Chain.ICA: "i"}

# Parts of category names for things that are not food. Unknown categories are kept.
_NOT_FOOD = (
    "hemmet",
    "hushåll",
    "hygien",
    "skönhet",
    "djur",
    "blommor",
    "städ",
    "tvätt",
    "tobak",
    "apotek",
    "kläder",
    "leksak",
    "fritid",
)


def is_food(offer: Offer) -> bool:
    category = (offer.category or "").casefold()
    return not any(word in category for word in _NOT_FOOD)


def _usable(offer: Offer, on: date, preferences: Preferences) -> bool:
    if offer.valid_to < on or (offer.valid_from is not None and offer.valid_from > on):
        return False
    if offer.member_only:
        member = {Chain.ICA: preferences.ica_stammis, Chain.COOP: preferences.coop_member}
        if not member[offer.chain]:
            return False
    return is_food(offer)


@dataclass(frozen=True)
class Catalogue:
    """Offers by id, in the order the model sees them: by chain, category and name."""

    offers: dict[str, Offer]

    @classmethod
    def build(cls, offers: Iterable[Offer], on: date, preferences: Preferences) -> Self:
        """The offers usable when shopping on ``on``, given the memberships in preferences."""
        usable = sorted(
            (offer for offer in offers if _usable(offer, on, preferences)),
            key=lambda o: (o.chain, (o.category or "").casefold(), o.name.casefold()),
        )
        counters = dict.fromkeys(Chain, 0)
        by_id: dict[str, Offer] = {}
        for offer in usable:
            counters[offer.chain] += 1
            by_id[f"{_PREFIX[offer.chain]}{counters[offer.chain]}"] = offer
        return cls(by_id)

    def __len__(self) -> int:
        return len(self.offers)

    def get(self, offer_id: str) -> Offer | None:
        return self.offers.get(offer_id.strip().casefold())
