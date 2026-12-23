"""Offers: fetch Coop's, import ICA's from the bookmarklet or a saved page.

Both ways into ICA end in ``_import_ica``, which reuses the command line's parser and
storage. Whatever the store sends is kept as a raw file first, as for every fetch.
"""

from collections import Counter
from dataclasses import dataclass
from datetime import date
from typing import Any

import httpx
from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile

from gusteau.config import Settings
from gusteau.offers import Chain, Offer, OfferSourceError, ica
from gusteau.offers.http import make_client
from gusteau.offers.repository import current_offers, save_offers
from gusteau.offers.service import fetch_coop, keep_and_parse, now
from gusteau.web.bookmarklet import IMPORT_PATH, bookmarklet, bookmarklet_token, is_valid_token
from gusteau.web.pages import database, render, settings

router = APIRouter(prefix="/offers")

MAX_IMPORT_BYTES = 20 * 1024 * 1024
"""A week of ICA offers is well under a megabyte; a whole saved page can be a few."""


@dataclass(frozen=True)
class Outcome:
    message: str
    ok: bool


def _saved(chain: Chain, offers: list[Offer]) -> Outcome:
    member = sum(offer.member_only for offer in offers)
    last = max(offer.valid_to for offer in offers)
    return Outcome(
        f"Saved {len(offers)} {chain.value.upper()} offers ({member} member prices), "
        f"valid until {last:%Y-%m-%d} at the latest.",
        ok=True,
    )


def _page(
    request: Request, outcome: Outcome | None = None, status: int | None = None
) -> HTMLResponse:
    config = settings(request)
    with database(request) as conn:
        offers = current_offers(conn, on=date.today())
    counts = Counter(offer.chain for offer in offers)
    context: dict[str, Any] = {
        "counts": [(chain, counts[chain]) for chain in Chain],
        "coop_configured": config.coop_ledger is not None,
        "ica_page": ica.offers_url(config.ica_store_id) if config.ica_store_id else None,
        "bookmarklet": bookmarklet(str(request.base_url), bookmarklet_token(config.data_dir)),
        "outcome": outcome,
    }
    if status is None:
        status = 200 if outcome is None or outcome.ok else 422
    return render(request, "offers.html", context, status)


@router.get("", response_class=HTMLResponse)
def show(request: Request) -> HTMLResponse:
    return _page(request)


def _ica_store(config: Settings, page_url: str | None) -> str:
    from_page = ica.store_id_from_url(page_url) if page_url else None
    configured = config.ica_store_id
    if from_page and configured and from_page != configured:
        raise OfferSourceError(
            "this is another ICA store's page than the one in GUSTEAU_ICA_STORE_ID "
            f"({ica.offers_url(configured)})."
        )
    store = from_page or configured
    if not store:
        raise OfferSourceError("no ICA store configured. Set GUSTEAU_ICA_STORE_ID first.")
    return store


def _import_ica(request: Request, text: str, page_url: str | None) -> Outcome:
    config = settings(request)
    try:
        store = _ica_store(config, page_url)
        offers = keep_and_parse(config.raw_dir, Chain.ICA, store, text)
    except OfferSourceError as error:
        return Outcome(f"Nothing imported: {error}", ok=False)
    with database(request) as conn:
        save_offers(conn, Chain.ICA, store, offers, fetched_at=now())
    return _saved(Chain.ICA, offers)


@router.post(IMPORT_PATH.removeprefix("/offers"), response_class=HTMLResponse)
async def import_from_bookmarklet(request: Request) -> HTMLResponse:
    """The bookmarklet's form: the offers as JSON and the address of the page they came from.

    The only path that accepts a post from another site. The browser hides which site that
    is, so the bookmarklet's secret token shows that the post is the user's own.
    """
    form = await request.form(max_part_size=MAX_IMPORT_BYTES)
    offers, page, token = form.get("offers"), form.get("page"), form.get("token")
    data_dir = settings(request).data_dir
    if not isinstance(token, str) or not is_valid_token(data_dir, token):
        message = (
            "Nothing imported: this bookmark is not Gusteau's current one. Drag "
            "Send to Gusteau to your bookmarks bar again from this page."
        )
        return await run_in_threadpool(_page, request, Outcome(message, ok=False), 403)
    if not isinstance(offers, str) or not isinstance(page, str):
        outcome = Outcome("Nothing imported: the bookmarklet sent no offers.", ok=False)
    else:
        outcome = await run_in_threadpool(_import_ica, request, offers, page)
    return await run_in_threadpool(_page, request, outcome)


@router.post("/ica/upload", response_class=HTMLResponse)
async def import_saved_page(request: Request) -> HTMLResponse:
    """An ICA offers page saved from the browser, as `gusteau offers import ica` takes it."""
    form = await request.form(max_part_size=MAX_IMPORT_BYTES)
    upload = form.get("page")
    if not isinstance(upload, UploadFile) or not upload.filename:
        outcome = Outcome("Nothing imported: choose a saved page first.", ok=False)
    else:
        try:
            text = (await upload.read(MAX_IMPORT_BYTES + 1)).decode("utf-8")
        except UnicodeDecodeError:
            outcome = Outcome("Nothing imported: the file is not a UTF-8 web page.", ok=False)
        else:
            outcome = await run_in_threadpool(_import_ica, request, text, None)
    return await run_in_threadpool(_page, request, outcome)


@router.post("/coop", response_class=HTMLResponse)
def fetch_coop_offers(request: Request) -> HTMLResponse:
    config = settings(request)
    if not config.coop_ledger:
        return _page(request, Outcome("No Coop store configured. Set GUSTEAU_COOP_LEDGER.", False))
    transport: httpx.BaseTransport | None = request.app.state.http_transport
    try:
        with make_client(transport) as client:
            offers = fetch_coop(client, config.coop_ledger, config.raw_dir)
    except (OfferSourceError, httpx.HTTPError) as error:
        return _page(request, Outcome(f"Fetching Coop's offers failed: {error}", ok=False))
    with database(request) as conn:
        save_offers(conn, Chain.COOP, config.coop_ledger, offers, fetched_at=now())
    return _page(request, _saved(Chain.COOP, offers))
