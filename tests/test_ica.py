from datetime import date
from decimal import Decimal

import pytest

from gusteau.offers import ica
from gusteau.offers.errors import OfferSourceError
from gusteau.offers.models import Chain, DealKind


def test_parse_offers(ica_page: str) -> None:
    offers = {offer.offer_id: offer for offer in ica.parse_offers(ica_page, "ica-exempel-123")}

    # 1005 has no name and 1006 no end date, so both are skipped.
    assert sorted(offers) == ["1001", "1002", "1003", "1004"]

    chicken = offers["1001"]
    assert chicken.chain is Chain.ICA
    assert chicken.store_id == "ica-exempel-123"
    assert chicken.name == "Kycklingfilé"
    assert chicken.brand == "Kronfågel"
    assert chicken.package == "ca 900 g"
    assert chicken.category == "Kött, fågel & chark"
    assert chicken.member_only
    assert chicken.deal.kind is DealKind.PER_UNIT
    assert chicken.deal.amount == Decimal("89.90")
    assert chicken.valid_from is None  # ICA's data has no start date
    assert chicken.valid_to == date(2026, 12, 13)

    tomatoes = offers["1002"]  # numeric id in the source
    assert tomatoes.deal.quantity == 3
    assert not tomatoes.member_only

    onion = offers["1003"]  # mostly `undefined` fields
    assert onion.brand is None
    assert onion.category is None
    assert onion.comparison_price is None


def test_undefined_inside_strings_is_untouched(ica_page: str) -> None:
    coffee = next(o for o in ica.parse_offers(ica_page, "x-1") if o.offer_id == "1004")
    assert coffee.name == 'Kaffe "undefined" blend'
    assert coffee.deal.kind is DealKind.BUY_X_PAY_Y


def test_missing_offers_key_is_a_clear_error() -> None:
    with pytest.raises(OfferSourceError, match="weeklyOffers"):
        ica.parse_offers("<html>nothing here</html>", "x-1")


def test_offers_url() -> None:
    assert ica.offers_url("ica-exempel-123") == "https://www.ica.se/erbjudanden/ica-exempel-123/"


@pytest.mark.parametrize(
    ("url", "store_id"),
    [
        ("https://www.ica.se/erbjudanden/ica-exempel-123/", "ica-exempel-123"),
        ("https://www.ica.se/erbjudanden/ica-exempel-123", "ica-exempel-123"),
        ("https://www.ica.se/erbjudanden/ica-exempel-123/?filter=frukt", "ica-exempel-123"),
        ("https://www.ica.se/erbjudanden/", None),
        ("https://www.ica.se/recept/ica-exempel-123/", None),
        ("https://evil.example/erbjudanden/ica-exempel-123/", None),
        ("http://www.ica.se/erbjudanden/ica-exempel-123/", None),
    ],
)
def test_store_id_from_url(url: str, store_id: str | None) -> None:
    assert ica.store_id_from_url(url) == store_id
