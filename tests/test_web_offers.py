"""The offers page: the ICA bookmarklet, a saved ICA page and fetching Coop's offers."""

import json
import shutil
import subprocess
from collections.abc import Generator
from pathlib import Path
from typing import cast

import httpx
import pytest
from fastapi.testclient import TestClient

from gusteau import db
from gusteau.config import Settings
from gusteau.offers import Chain, coop, ica
from gusteau.web import create_app
from gusteau.web.bookmarklet import bookmarklet, bookmarklet_token

STORE = "ica-exempel-123"
PAGE = f"https://www.ica.se/erbjudanden/{STORE}/"
FROM_ICA = {"Sec-Fetch-Site": "cross-site", "Origin": "https://www.ica.se"}
# What browsers actually send when an HTTPS page posts to plain HTTP: the origin is hidden.
FROM_ICA_TO_HTTP = {"Sec-Fetch-Site": "cross-site", "Origin": "null"}
SAME_SITE = {"Sec-Fetch-Site": "same-origin"}


def make_client(settings: Settings, transport: httpx.BaseTransport | None = None) -> TestClient:
    app = create_app(settings, allowed_hosts=["testserver"], http_transport=transport)
    return TestClient(app, follow_redirects=False)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(data_dir=tmp_path / "data", ica_store_id=STORE, coop_ledger="123456")


@pytest.fixture
def client(settings: Settings) -> Generator[TestClient]:
    with make_client(settings) as client:
        yield client


def saved(settings: Settings, chain: Chain) -> list[tuple[str, int]]:
    """(store id, number of offers) for each fetch of ``chain``."""
    conn = db.connect(settings.db_path)
    try:
        rows = conn.execute(
            "SELECT store_id, COUNT(offer.offer_id) AS n FROM offer_fetch "
            "JOIN offer ON offer.fetch_id = offer_fetch.id WHERE chain = ? GROUP BY fetch_id",
            (chain.value,),
        ).fetchall()
    finally:
        conn.close()
    return [(row["store_id"], row["n"]) for row in rows]


def sent_by_bookmarklet(ica_page: str) -> str:
    """The offers as the bookmarklet sends them: the weeklyOffers list, as JSON."""
    return json.dumps({"weeklyOffers": ica.extract_weekly_offers(ica_page)}, ensure_ascii=False)


def form(settings: Settings, offers: str, page: str = PAGE) -> dict[str, str]:
    """The bookmarklet's form, with this installation's token."""
    return {"offers": offers, "page": page, "token": bookmarklet_token(settings.data_dir)}


# --- the page ---------------------------------------------------------------------------


def test_the_page_offers_the_bookmarklet_and_the_store_page(
    client: TestClient, settings: Settings
) -> None:
    page = client.get("/offers").text
    assert 'href="javascript:(() =&gt; {' in page
    assert bookmarklet_token(settings.data_dir) in page
    assert "http://testserver/offers/ica" in page
    assert f'href="{PAGE}"' in page
    assert "Fetch this week's Coop offers" in page


def test_the_bookmarklet_is_one_line_posting_to_gusteau() -> None:
    code = bookmarklet("http://127.0.0.1:8000/", "secret-123")
    assert code.startswith("javascript:(() => {")
    assert "\n" not in code
    assert 'form.action = "http://127.0.0.1:8000/offers/ica";' in code
    assert '["token", "secret-123"]' in code


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js to check the syntax")
def test_the_bookmarklet_is_valid_javascript(tmp_path: Path) -> None:
    script = tmp_path / "bookmarklet.js"
    script.write_text(
        bookmarklet("http://127.0.0.1:8000", "t").removeprefix("javascript:"), "utf-8"
    )
    subprocess.run(["node", "--check", str(script)], check=True)


# --- ICA, from the bookmarklet -------------------------------------------------------


def test_the_bookmarklet_imports_the_offers(
    client: TestClient, settings: Settings, ica_page: str
) -> None:
    data = form(settings, sent_by_bookmarklet(ica_page))
    response = client.post("/offers/ica", data=data, headers=FROM_ICA)
    assert response.status_code == 200
    assert "Saved 4 ICA offers (2 member prices), valid until 2026-12-13" in response.text
    assert saved(settings, Chain.ICA) == [(STORE, 4)]
    assert (settings.raw_dir / f"ica-{STORE}.html").exists()  # kept, as for every import


def test_a_large_week_fits(client: TestClient, settings: Settings, ica_page: str) -> None:
    first = cast(dict[str, object], ica.extract_weekly_offers(ica_page)[0])
    offers = [{**first, "id": str(n)} for n in range(4000)]
    text = json.dumps({"weeklyOffers": offers})
    assert len(text) > 1024 * 1024  # more than Starlette's default limit for a form field
    response = client.post("/offers/ica", data=form(settings, text), headers=FROM_ICA)
    assert response.status_code == 200
    assert saved(settings, Chain.ICA) == [(STORE, 4000)]


def test_only_ica_may_post_offers_from_another_site(
    client: TestClient, settings: Settings, ica_page: str
) -> None:
    data = form(settings, sent_by_bookmarklet(ica_page))
    headers = {"Sec-Fetch-Site": "cross-site", "Origin": "https://evil.example"}
    assert client.post("/offers/ica", data=data, headers=headers).status_code == 403
    assert saved(settings, Chain.ICA) == []


def test_another_stores_page_is_refused(
    client: TestClient, settings: Settings, ica_page: str
) -> None:
    data = form(settings, sent_by_bookmarklet(ica_page), PAGE.replace("123", "999"))
    response = client.post("/offers/ica", data=data, headers=FROM_ICA)
    assert response.status_code == 422
    assert "another ICA store" in response.text
    assert saved(settings, Chain.ICA) == []


def test_without_a_configured_store_the_page_address_names_it(
    tmp_path: Path, ica_page: str
) -> None:
    settings = Settings(data_dir=tmp_path / "data", ica_store_id=None)
    with make_client(settings) as client:
        data = form(settings, sent_by_bookmarklet(ica_page))
        assert client.post("/offers/ica", data=data, headers=FROM_ICA).status_code == 200
    assert saved(settings, Chain.ICA) == [(STORE, 4)]


def test_offers_that_cannot_be_read_are_reported(client: TestClient, settings: Settings) -> None:
    data = form(settings, '{"something": "else"}')
    response = client.post("/offers/ica", data=data, headers=FROM_ICA)
    assert response.status_code == 422
    assert "Nothing imported" in response.text
    token_only = {"token": bookmarklet_token(settings.data_dir)}
    assert client.post("/offers/ica", data=token_only, headers=FROM_ICA).status_code == 422


def test_the_hidden_origin_of_an_https_page_is_accepted_with_the_token(
    client: TestClient, settings: Settings, ica_page: str
) -> None:
    data = form(settings, sent_by_bookmarklet(ica_page))
    response = client.post("/offers/ica", data=data, headers=FROM_ICA_TO_HTTP)
    assert response.status_code == 200
    assert saved(settings, Chain.ICA) == [(STORE, 4)]


@pytest.mark.parametrize("token", [None, "", "guessed"])
def test_a_post_without_the_token_is_refused(
    client: TestClient, settings: Settings, ica_page: str, token: str | None
) -> None:
    data = form(settings, sent_by_bookmarklet(ica_page))
    if token is None:
        del data["token"]
    else:
        data["token"] = token
    response = client.post("/offers/ica", data=data, headers=FROM_ICA_TO_HTTP)
    assert response.status_code == 403
    assert "not Gusteau&#39;s current one" in response.text
    assert saved(settings, Chain.ICA) == []


def test_the_token_is_made_once_and_kept(settings: Settings) -> None:
    first = bookmarklet_token(settings.data_dir)
    assert len(first) >= 32
    assert bookmarklet_token(settings.data_dir) == first
    assert first in bookmarklet("http://127.0.0.1:8000", first)


# --- ICA, a saved page ---------------------------------------------------------------


def test_a_saved_page_is_imported(client: TestClient, settings: Settings, ica_page: str) -> None:
    files = {"page": ("erbjudanden.html", ica_page.encode(), "text/html")}
    response = client.post("/offers/ica/upload", files=files, headers=SAME_SITE)
    assert response.status_code == 200
    assert "Saved 4 ICA offers" in response.text
    assert saved(settings, Chain.ICA) == [(STORE, 4)]


@pytest.mark.parametrize(
    ("files", "message"),
    [
        ({"page": ("page.html", "åäö".encode("cp1252"), "text/html")}, "not a UTF-8 web page"),
        ({"page": ("", b"", "application/octet-stream")}, "choose a saved page first"),
    ],
)
def test_a_bad_upload_is_reported(
    client: TestClient, files: dict[str, tuple[str, bytes, str]], message: str
) -> None:
    response = client.post("/offers/ica/upload", files=files, headers=SAME_SITE)
    assert response.status_code == 422
    assert message in response.text


def test_a_saved_page_cannot_be_posted_from_ica(client: TestClient, ica_page: str) -> None:
    files = {"page": ("erbjudanden.html", ica_page.encode(), "text/html")}
    assert client.post("/offers/ica/upload", files=files, headers=FROM_ICA).status_code == 403


# --- Coop ------------------------------------------------------------------------------


def coop_transport(status: int, answer: str) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        if str(request.url) == coop.KEY_PAGE_URL:
            return httpx.Response(200, text='{"dkeKey":"public-key"}')
        return httpx.Response(status, text=answer)

    return httpx.MockTransport(handler)


def test_coop_offers_are_fetched(settings: Settings, coop_json_text: str) -> None:
    with make_client(settings, coop_transport(200, coop_json_text)) as client:
        response = client.post("/offers/coop", headers=SAME_SITE)
    assert response.status_code == 200
    assert "Saved 5 COOP offers" in response.text
    assert saved(settings, Chain.COOP) == [("123456", 5)]


def test_a_failed_coop_fetch_is_reported(settings: Settings) -> None:
    with make_client(settings, coop_transport(500, "")) as client:
        response = client.post("/offers/coop", headers=SAME_SITE)
    assert response.status_code == 422
    assert "Fetching Coop&#39;s offers failed" in response.text
    assert saved(settings, Chain.COOP) == []


def test_coop_needs_a_store(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "data", coop_ledger=None)
    with make_client(settings) as client:
        response = client.post("/offers/coop", headers=SAME_SITE)
        assert "No Coop store configured" in response.text
        assert "Set <code>GUSTEAU_COOP_LEDGER</code>" in client.get("/offers").text
