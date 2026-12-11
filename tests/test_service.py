import json
from pathlib import Path

import httpx
import pytest

from gusteau.offers import coop
from gusteau.offers.errors import OfferSourceError
from gusteau.offers.http import make_client
from gusteau.offers.models import Chain
from gusteau.offers.service import fetch_store, raw_path


def _coop_transport(answer: object) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        if str(request.url) == coop.KEY_PAGE_URL:
            return httpx.Response(200, text='{"dkeKey":"public-key"}')
        return httpx.Response(200, json=answer)

    return httpx.MockTransport(handler)


def test_fetch_store_keeps_raw_download(tmp_path: Path, coop_json_text: str) -> None:
    with make_client(_coop_transport(json.loads(coop_json_text))) as client:
        offers = fetch_store(client, Chain.COOP, "123456", tmp_path)
    assert len(offers) == 5
    assert raw_path(tmp_path, Chain.COOP, "123456").exists()


def test_fetch_store_with_no_offers_is_an_error(tmp_path: Path) -> None:
    # The shape a changed API might have: valid JSON, but nothing we recognise as offers.
    answer = {"sortingGroups": [], "offers": [{"unexpected": True}]}
    with (
        make_client(_coop_transport(answer)) as client,
        pytest.raises(OfferSourceError, match="no offers"),
    ):
        fetch_store(client, Chain.COOP, "123456", tmp_path)
    assert raw_path(tmp_path, Chain.COOP, "123456").exists()  # kept for debugging
