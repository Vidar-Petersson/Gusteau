"""ICA: weekly offers from a store's public offers page on ica.se.

The page at ``https://www.ica.se/erbjudanden/{store_id}/`` is rendered on the server and
carries its data in a script, ``window.__INITIAL_DATA__ = {...}``. The offers are the
list under the key ``"weeklyOffers"``. That script is JavaScript, not JSON: it can
contain ``undefined``, which JSON does not have. So we cut out only the offers list,
replace ``undefined`` with ``null`` and parse that.

``store_id`` is the last part of the store's page address, such as
``ica-supermarket-exempelby-1234567``.

ica.se answers scripts with HTTP 403 (bot protection), so Gusteau does not download the
page itself. You open it in your browser and hand the page to Gusteau; see decision
record 0002. This module only parses.
"""

import hashlib
import json
import re
from datetime import date
from urllib.parse import urlsplit

from pydantic import BaseModel, ValidationError

from gusteau.offers.deals import parse_deal_text
from gusteau.offers.errors import OfferSourceError
from gusteau.offers.models import Chain, Offer

ORIGIN = "https://www.ica.se"

_OFFERS_KEY = '"weeklyOffers":'
# `undefined` only where a JSON value would start or end, so text inside strings is safe.
_UNDEFINED = re.compile(r"(?<=[:,\[])\s*undefined(?=\s*[,\]}])")


# --- The shape of ICA's data -------------------------------------------------------
# Only the fields we use are declared; everything else is ignored. Making them optional
# lets one odd offer be skipped instead of failing the whole week.


class _Details(BaseModel):
    name: str = ""
    brand: str | None = None
    packageInformation: str | None = None
    mechanicInfo: str = ""


class _Category(BaseModel):
    articleGroupName: str | None = None


class _RawOffer(BaseModel):
    id: str | int | None = None
    details: _Details = _Details()
    validTo: str | None = None
    comparisonPrice: str | None = None
    category: _Category | None = None
    traits: list[str] | None = None


# --- Parsing --------------------------------------------------------------------------


def extract_weekly_offers(page: str) -> list[object]:
    """Cut the raw ``weeklyOffers`` list out of the page's script."""
    start = page.find(_OFFERS_KEY)
    if start < 0:
        raise OfferSourceError(
            'ICA: found no "weeklyOffers" in the page. The page layout has probably changed; '
            "save the page and inspect window.__INITIAL_DATA__."
        )
    tail = _UNDEFINED.sub("null", page[start + len(_OFFERS_KEY) :])
    try:
        offers, _ = json.JSONDecoder().raw_decode(tail.lstrip())
    except json.JSONDecodeError as error:
        raise OfferSourceError(
            f"ICA: the weeklyOffers list is not valid JSON ({error})."
        ) from error
    if not isinstance(offers, list):
        raise OfferSourceError("ICA: weeklyOffers is not a list.")
    return offers  # pyright: ignore[reportUnknownVariableType]


def _day(text: str | None) -> date | None:
    """'2026-12-13T23:59:59' -> date(2026, 12, 13)."""
    if not text:
        return None
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def _offer_id(raw: _RawOffer) -> str:
    if raw.id is not None:
        return str(raw.id)
    # Fall back to a stable id so the same offer gets the same id on every fetch.
    key = f"{raw.details.name}|{raw.details.mechanicInfo}|{raw.validTo}"
    return hashlib.sha1(key.encode()).hexdigest()[:12]


def parse_offers(page: str, store_id: str) -> list[Offer]:
    """Parse the offers in an ICA offers page. Skips offers that lack a name, price or end date."""
    offers: list[Offer] = []
    for item in extract_weekly_offers(page):
        try:
            raw = _RawOffer.model_validate(item)
        except ValidationError:
            continue
        name = raw.details.name.strip()
        valid_to = _day(raw.validTo)
        if not name or not raw.details.mechanicInfo.strip() or valid_to is None:
            continue
        offers.append(
            Offer(
                chain=Chain.ICA,
                store_id=store_id,
                offer_id=_offer_id(raw),
                name=name,
                brand=(raw.details.brand or "").strip() or None,
                package=(raw.details.packageInformation or "").strip() or None,
                category=raw.category.articleGroupName if raw.category else None,
                deal=parse_deal_text(raw.details.mechanicInfo),
                comparison_price=(raw.comparisonPrice or "").strip() or None,
                member_only="Stammis" in (raw.traits or []),
                # ICA's data has no start date, only ``validTo``.
                valid_from=None,
                valid_to=valid_to,
            )
        )
    return offers


def offers_url(store_id: str) -> str:
    """The store's offers page, to open in a browser."""
    return f"{ORIGIN}/erbjudanden/{store_id}/"


_STORE_PAGE = re.compile(r"/erbjudanden/(?P<store>[^/]+)/?")


def store_id_from_url(url: str) -> str | None:
    """The store id in an offers page address, or None if it is not one."""
    parts = urlsplit(url)
    if f"{parts.scheme}://{parts.netloc}" != ORIGIN:
        return None
    match = _STORE_PAGE.fullmatch(parts.path)
    return match["store"] if match else None
