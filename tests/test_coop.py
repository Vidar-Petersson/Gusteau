import json
from datetime import date
from decimal import Decimal

import httpx
import pytest

from gusteau.offers import coop
from gusteau.offers.errors import OfferSourceError
from gusteau.offers.http import make_client
from gusteau.offers.models import Chain, DealKind


def test_parse_offers(coop_json_text: str) -> None:
    offers = coop.parse_offers(json.loads(coop_json_text), "123456")
    by_id = {offer.offer_id: offer for offer in offers}

    # c-5 has no price; c-2 appears twice but is kept once.
    assert [o.offer_id for o in offers] == ["c-1", "c-2", "c-3", "c-4", "c-6"]

    salmon = by_id["c-1"]
    assert salmon.chain is Chain.COOP
    assert salmon.store_id == "123456"
    assert salmon.member_only
    assert salmon.package == "ca 500 g"
    assert salmon.comparison_price == "Jfr-pris 159,00/kg"
    # categoryTeam "Färskt Protein" is listed as "färskt protein" under this group.
    assert salmon.category == "Fågel, fisk & kött"
    assert salmon.deal.kind is DealKind.PER_UNIT
    assert salmon.deal.text == "159 kr/kg"
    assert salmon.valid_from == date(2026, 12, 7)
    assert salmon.valid_to == date(2026, 12, 13)

    pasta = by_id["c-2"]
    assert pasta.name == "Pasta"
    assert pasta.category == "Skafferi"
    assert not pasta.member_only
    assert pasta.deal.kind is DealKind.FIXED
    assert pasta.deal.quantity == 2
    assert pasta.deal.price_per_item == Decimal("15.00")
    assert pasta.deal.text == "2 för 30 kr"

    sweets = by_id["c-3"]
    assert sweets.brand is None  # Coop writes "." for no brand
    assert sweets.deal.kind is DealKind.PERCENT
    assert sweets.deal.text == "25 % rabatt"

    yoghurt = by_id["c-4"]
    assert yoghurt.category == "Mejeri & ägg"  # its own group, not "alla"
    assert yoghurt.deal.quantity == 2
    assert yoghurt.deal.text == "2 för 20 kr, 3 för 27 kr"

    brush = by_id["c-6"]
    assert brush.category == "Hemmet"  # in no group: the categoryTeam name is kept
    assert brush.deal.kind is DealKind.BUY_X_PAY_Y
    assert brush.deal.quantity == 3
    assert brush.deal.pay_quantity == 2
    assert brush.deal.text == "Köp 3 betala för 2"


def test_unexpected_shape_is_a_clear_error() -> None:
    with pytest.raises(OfferSourceError, match="'offers'"):
        coop.parse_offers({"something": []}, "123456")


def test_extract_key() -> None:
    page = '<script>window.config = {"dkeKey":"abc123","other":"x"}</script>'
    assert coop.extract_key(page) == "abc123"
    with pytest.raises(OfferSourceError, match="dkeKey"):
        coop.extract_key("<html></html>")


def _transport(api_status: int, coop_json_text: str) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        if str(request.url) == coop.KEY_PAGE_URL:
            return httpx.Response(200, text='{"dkeKey":"public-key"}')
        assert request.url.path == "/dke/offers/sorting-groups/123456"
        assert request.headers["Ocp-Apim-Subscription-Key"] == "public-key"
        return httpx.Response(api_status, text=coop_json_text)

    return httpx.MockTransport(handler)


def test_fetch_json_sends_key_from_page(coop_json_text: str) -> None:
    with make_client(_transport(200, coop_json_text)) as client:
        data = coop.fetch_json(client, "123456")
    assert len(coop.parse_offers(data, "123456")) == 5


def test_fetch_json_rejected_key(coop_json_text: str) -> None:
    with (
        make_client(_transport(401, coop_json_text)) as client,
        pytest.raises(OfferSourceError, match="rejected the key"),
    ):
        coop.fetch_json(client, "123456")


def test_fetch_json_rejects_bad_ledger() -> None:
    with make_client() as client, pytest.raises(OfferSourceError, match="ledger"):
        coop.fetch_json(client, "../etc")
