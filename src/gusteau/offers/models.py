"""The common offer format that every store adapter produces.

Each chain describes its offers differently (ICA sends a text such as "2 för 40 kr",
Coop sends structured numbers). Adapters translate both into these models so that the
rest of Gusteau, and the planner in particular, never needs to know where an offer came
from.
"""

from datetime import date
from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel, ConfigDict


class Chain(StrEnum):
    ICA = "ica"
    COOP = "coop"


class DealKind(StrEnum):
    FIXED = "fixed"
    """A price for one or more items: "25 kr", "2 för 40 kr"."""

    PER_UNIT = "per_unit"
    """A price per kilogram or litre: "89,90 kr/kg"."""

    PERCENT = "percent"
    """A percentage off the regular price: "25 % rabatt"."""

    BUY_X_PAY_Y = "buy_x_pay_y"
    """Buy ``quantity`` items and pay for ``pay_quantity`` of them: "Köp 3 betala för 2"."""

    UNKNOWN = "unknown"
    """A deal we could not interpret. The original text is kept for the LLM to read."""


class Deal(BaseModel):
    """How an offer is priced, in a form that code can calculate with."""

    model_config = ConfigDict(frozen=True)

    kind: DealKind
    amount: Decimal | None = None
    """Kronor for FIXED (the total for ``quantity`` items) and PER_UNIT; percent for PERCENT."""
    quantity: int = 1
    """How many items ``amount`` buys, for multi-buy deals such as "3 för 50 kr".

    For BUY_X_PAY_Y, how many items you take."""
    pay_quantity: int | None = None
    """For BUY_X_PAY_Y, how many of the ``quantity`` items you pay for."""
    deposit: bool = False
    """True if a deposit ("pant") is charged on top of ``amount``."""
    unit: str | None = None
    """"kg", "l" or "st"."""
    text: str
    """The deal as the store wrote it, kept for display and debugging."""

    @property
    def price_per_item(self) -> Decimal | None:
        """The price of one item in a FIXED deal, e.g. 20 kr for "2 för 40 kr"."""
        if self.kind is not DealKind.FIXED or self.amount is None:
            return None
        return (self.amount / self.quantity).quantize(Decimal("0.01"))


class Offer(BaseModel):
    """One weekly offer at one store."""

    model_config = ConfigDict(frozen=True)

    chain: Chain
    store_id: str
    offer_id: str
    name: str
    brand: str | None = None
    package: str | None = None
    """Package size as written by the store, e.g. "500 g" or "ca 1 kg"."""
    category: str | None = None
    deal: Deal
    comparison_price: str | None = None
    """Comparison price as written by the store, e.g. "79,80 kr/kg"."""
    member_only: bool = False
    """True if the price requires ICA Stammis or Coop membership."""
    valid_from: date | None = None
    valid_to: date
