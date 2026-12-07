"""Turn a store's free-text price ("2 för 40 kr", "89:90/kg") into a structured Deal.

ICA describes each offer's price as display text. Parsing it here, with plain regular
expressions and tests, means prices are computed by code rather than guessed by the LLM.
Anything we cannot parse becomes ``DealKind.UNKNOWN`` with the original text intact,
so nothing is lost.
"""

import re
from decimal import Decimal

from gusteau.offers.models import Deal, DealKind

# Swedish prices are written "29,90", "29:90", "29.90", "29:-" or just "29".
_NUMBER = r"(?P<{name}>\d+(?:[.,:]\d{{1,2}})?)(?::-)?"
_UNIT = r"(?:\s*kr)?\s*/\s*(?P<unit>kg|hg|l|liter|st)\b"

_MULTI = re.compile(
    r"^\s*(?P<qty>\d+)\s*för\s*" + _NUMBER.format(name="amount") + r"(?:\s*kr)?\s*$",
    re.IGNORECASE,
)
_PER_UNIT = re.compile(r"^\s*" + _NUMBER.format(name="amount") + _UNIT + r"\s*$", re.IGNORECASE)
_FIXED = re.compile(r"^\s*" + _NUMBER.format(name="amount") + r"(?:\s*kr)?\s*$", re.IGNORECASE)
_PERCENT = re.compile(r"(?P<amount>\d+(?:[.,]\d+)?)\s*%", re.IGNORECASE)


def parse_number(text: str) -> Decimal:
    """Parse "29,90", "29:90", "29.90" or "29" into a Decimal."""
    return Decimal(text.replace(",", ".").replace(":", "."))


def parse_deal_text(text: str) -> Deal:
    """Interpret a price text. Never raises: unknown formats become ``DealKind.UNKNOWN``."""
    cleaned = " ".join(text.split())

    if match := _MULTI.match(cleaned):
        return Deal(
            kind=DealKind.FIXED,
            amount=parse_number(match["amount"]),
            quantity=int(match["qty"]),
            unit="st",
            text=cleaned,
        )
    if match := _PER_UNIT.match(cleaned):
        amount = parse_number(match["amount"])
        unit = match["unit"].lower()
        if unit == "liter":
            unit = "l"
        if unit == "hg":  # normalise to kg so prices are comparable
            amount, unit = amount * 10, "kg"
        kind = DealKind.FIXED if unit == "st" else DealKind.PER_UNIT
        return Deal(kind=kind, amount=amount, unit=unit, text=cleaned)
    if match := _FIXED.match(cleaned):
        return Deal(
            kind=DealKind.FIXED, amount=parse_number(match["amount"]), unit="st", text=cleaned
        )
    if match := _PERCENT.search(cleaned):
        return Deal(kind=DealKind.PERCENT, amount=parse_number(match["amount"]), text=cleaned)
    return Deal(kind=DealKind.UNKNOWN, text=cleaned)
