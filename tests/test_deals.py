from decimal import Decimal

import pytest

from gusteau.offers.deals import parse_deal_text
from gusteau.offers.models import DealKind


@pytest.mark.parametrize(
    ("text", "kind", "amount", "quantity", "unit"),
    [
        ("25 kr", DealKind.FIXED, "25", 1, "st"),
        ("25:-", DealKind.FIXED, "25", 1, "st"),
        ("19:90", DealKind.FIXED, "19.90", 1, "st"),
        ("19,90 kr/st", DealKind.FIXED, "19.90", 1, "st"),
        ("2 för 40 kr", DealKind.FIXED, "40", 2, "st"),
        ("3 för 25:-", DealKind.FIXED, "25", 3, "st"),
        ("89:90 kr/kg", DealKind.PER_UNIT, "89.90", 1, "kg"),
        ("89,90/kg", DealKind.PER_UNIT, "89.90", 1, "kg"),
        ("12:90 kr/hg", DealKind.PER_UNIT, "129.0", 1, "kg"),
        ("15 kr/liter", DealKind.PER_UNIT, "15", 1, "l"),
        ("25 % rabatt", DealKind.PERCENT, "25", 1, None),
        ("Spara 30%", DealKind.PERCENT, "30", 1, None),
    ],
)
def test_parse_known_formats(
    text: str, kind: DealKind, amount: str, quantity: int, unit: str | None
) -> None:
    deal = parse_deal_text(text)
    assert deal.kind is kind
    assert deal.amount == Decimal(amount)
    assert deal.quantity == quantity
    assert deal.unit == unit


def test_unknown_format_keeps_text() -> None:
    deal = parse_deal_text("Halva  priset")
    assert deal.kind is DealKind.UNKNOWN
    assert deal.amount is None
    assert deal.text == "Halva priset"


@pytest.mark.parametrize("text", ["Köp 3 betala för 2", "köp 3 st betala för 2 st"])
def test_buy_x_pay_y(text: str) -> None:
    deal = parse_deal_text(text)
    assert deal.kind is DealKind.BUY_X_PAY_Y
    assert deal.quantity == 3
    assert deal.pay_quantity == 2
    assert deal.amount is None
    assert deal.price_per_item is None


@pytest.mark.parametrize(
    ("text", "amount", "quantity"),
    [("26,90 kr +pant", "26.90", 1), ("2 för 40 kr +pant", "40", 2), ("95:- + Pant", "95", 1)],
)
def test_deposit_is_flagged_and_left_out_of_the_price(
    text: str, amount: str, quantity: int
) -> None:
    deal = parse_deal_text(text)
    assert deal.kind is DealKind.FIXED
    assert deal.amount == Decimal(amount)
    assert deal.quantity == quantity
    assert deal.deposit
    assert deal.text == text


def test_no_deposit_by_default() -> None:
    assert not parse_deal_text("26,90 kr").deposit


def test_price_per_item() -> None:
    assert parse_deal_text("3 för 25 kr").price_per_item == Decimal("8.33")
    assert parse_deal_text("89:90 kr/kg").price_per_item is None
