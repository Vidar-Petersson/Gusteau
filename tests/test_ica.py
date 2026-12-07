from datetime import date
from decimal import Decimal

import httpx
import pytest

from gusteau.offers import ica
from gusteau.offers.errors import OfferSourceError
from gusteau.offers.http import make_client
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
    assert chicken.valid_from == date(2026, 12, 7)
    assert chicken.valid_to == date(2026, 12, 13)

    tomatoes = offers["1002"]  # numeric id in the source
    assert tomatoes.deal.quantity == 3
    assert not tomatoes.member_only
    assert tomatoes.valid_from is None

    onion = offers["1003"]  # mostly `undefined` fields
    assert onion.brand is None
    assert onion.category is None
    assert onion.comparison_price is None


def test_undefined_inside_strings_is_untouched(ica_page: str) -> None:
    coffee = next(o for o in ica.parse_offers(ica_page, "x-1") if o.offer_id == "1004")
    assert coffee.name == 'Kaffe "undefined" blend'
    assert coffee.deal.kind is DealKind.UNKNOWN


def test_missing_offers_key_is_a_clear_error() -> None:
    with pytest.raises(OfferSourceError, match="weeklyOffers"):
        ica.parse_offers("<html>nothing here</html>", "x-1")


def test_fetch_page_rejects_bad_store_id() -> None:
    with make_client() as client, pytest.raises(OfferSourceError, match="store id"):
        ica.fetch_page(client, "https://evil.example/")


def test_search_stores() -> None:
    sitemap = """<urlset>
    <url><loc>https://www.ica.se/butiker/maxi/angsby/maxi-ica-stormarknad-angsby-1111111/</loc></url>
    <url><loc>https://www.ica.se/butiker/supermarket/angsby/ica-supermarket-angsby-2222222/</loc></url>
    <url><loc>https://www.ica.se/butiker/maxi/ekdala/maxi-ica-stormarknad-ekdala-3333333/</loc></url>
    </urlset>"""

    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == ica.SITEMAP_URL
        return httpx.Response(200, text=sitemap)

    with make_client(httpx.MockTransport(handler)) as client:
        matches = ica.search_stores(client, "Maxi Ängsby")
    assert [m.store_id for m in matches] == ["maxi-ica-stormarknad-angsby-1111111"]
