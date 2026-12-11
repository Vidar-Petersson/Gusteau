"""Coop: weekly offers from Coop's offers API (the one coop.se itself uses).

``GET https://external.api.coop.se/dke/offers/sorting-groups/{ledger}`` returns a store's
offers as one list, ``offers``, plus the categories coop.se sorts them into,
``sortingGroups``. Each group lists the names of the ``categoryTeam`` values it holds, in
lower case, under ``teamCategories``. It needs an ``Ocp-Apim-Subscription-Key`` header. That
key is not a secret: coop.se puts it in plain text in its own pages (``"dkeKey"``). Coop
can rotate it, so we read it fresh from there on every run instead of storing it. It is
never committed.

``ledger`` is the store's ledger account number, the number in the link to the store's
digital flyer, ``https://dr.coop.se/butik/{ledger}``.
"""

import hashlib
import re
from datetime import date
from decimal import Decimal

import httpx
from pydantic import BaseModel, ValidationError

from gusteau.offers.errors import OfferSourceError
from gusteau.offers.models import Chain, Deal, DealKind, Offer

KEY_PAGE_URL = "https://www.coop.se/butiker-erbjudanden/"
API_URL = "https://external.api.coop.se/dke/offers/sorting-groups/{ledger}"
API_PARAMS = {"api-version": "v3", "clustered": "true"}

_KEY = re.compile(r'"dkeKey"\s*:\s*"(?P<key>[^"]+)"')
_LEDGER = re.compile(r"^\d+$")


# --- The shape of Coop's data ----------------------------------------------------------


class _Content(BaseModel):
    title: str = ""
    brand: str | None = None
    amountInformation: str | None = None
    comparativePriceText: str | None = None


class _PriceInformation(BaseModel):
    discountValue: Decimal | None = None
    quantity: int | None = None
    unit: str | None = None
    isMemberPrice: bool = False
    isPercentageDiscount: bool = False
    buyAmount: int | None = None
    payAmount: int | None = None
    steps: list[_PriceInformation] | None = None


class _CategoryTeam(BaseModel):
    name: str | None = None


class _RawOffer(BaseModel):
    id: str | int | None = None
    content: _Content = _Content()
    priceInformation: _PriceInformation = _PriceInformation()
    campaignStartDate: str | None = None
    campaignEndDate: str | None = None
    categoryTeam: _CategoryTeam | None = None


class _SortingGroup(BaseModel):
    id: str | None = None
    name: str | None = None
    teamCategories: list[str] = []


class _SortingGroupsResponse(BaseModel):
    offers: list[object]
    sortingGroups: list[_SortingGroup] = []


# --- Parsing ---------------------------------------------------------------------------


def _kronor(value: Decimal) -> str:
    """Decimal('19.9') -> '19,90'; Decimal('20') -> '20'."""
    if value == value.to_integral_value():
        return str(int(value))
    return f"{value:.2f}".replace(".", ",")


def _deal(price: _PriceInformation) -> Deal:
    """Translate Coop's structured price into a Deal, with display text like ICA's."""
    if price.steps:
        # A stepped deal gets cheaper the more you buy. Use the first step for
        # calculation and describe every step in the text.
        steps = [_deal(step) for step in price.steps]
        first = steps[0]
        return first.model_copy(update={"text": ", ".join(step.text for step in steps)})

    if price.buyAmount and price.payAmount:
        return Deal(
            kind=DealKind.BUY_X_PAY_Y,
            quantity=price.buyAmount,
            pay_quantity=price.payAmount,
            unit="st",
            text=f"Köp {price.buyAmount} betala för {price.payAmount}",
        )
    value = price.discountValue
    if value is None:
        return Deal(kind=DealKind.UNKNOWN, text="")
    if price.isPercentageDiscount:
        return Deal(kind=DealKind.PERCENT, amount=value, text=f"{_kronor(value)} % rabatt")
    quantity = price.quantity or 1
    if quantity > 1:
        return Deal(
            kind=DealKind.FIXED,
            amount=value,
            quantity=quantity,
            unit="st",
            text=f"{quantity} för {_kronor(value)} kr",
        )
    unit = (price.unit or "st").lower()
    if unit in {"kg", "l"}:
        return Deal(
            kind=DealKind.PER_UNIT, amount=value, unit=unit, text=f"{_kronor(value)} kr/{unit}"
        )
    return Deal(kind=DealKind.FIXED, amount=value, unit="st", text=f"{_kronor(value)} kr")


def _day(text: str | None) -> date | None:
    if not text:
        return None
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def _tidy(text: str | None) -> str | None:
    """Strip whitespace and Coop's trailing full stop ("500 g."); empty becomes None."""
    cleaned = (text or "").strip().removesuffix(".").strip()
    return cleaned or None


def _brand(text: str | None) -> str | None:
    # Coop writes "." as the brand of unbranded goods such as loose sweets.
    cleaned = _tidy(text)
    return cleaned if cleaned and any(ch.isalnum() for ch in cleaned) else None


def _offer_id(raw: _RawOffer) -> str:
    if raw.id is not None:
        return str(raw.id)
    key = f"{raw.content.title}|{raw.priceInformation.discountValue}|{raw.campaignEndDate}"
    return hashlib.sha1(key.encode()).hexdigest()[:12]


def _read_response(data: object) -> _SortingGroupsResponse:
    try:
        return _SortingGroupsResponse.model_validate(data)
    except ValidationError as error:
        raise OfferSourceError(
            "Coop: the answer has no 'offers' list. The API has probably changed; "
            "inspect the raw download in data/raw."
        ) from error


def _group_names(groups: list[_SortingGroup]) -> dict[str, str]:
    """Map each ``categoryTeam`` name (lower case) to the coop.se group it is shown under."""
    names: dict[str, str] = {}
    for group in groups:
        # "alla" is the group holding every offer; it says nothing about the category.
        if group.id == "alla" or not group.name:
            continue
        for team in group.teamCategories:
            names.setdefault(team.casefold(), group.name)
    return names


def parse_offers(data: object, ledger: str) -> list[Offer]:
    """Parse Coop's sorting-groups answer. Skips offers that lack a name, price or end date."""
    response = _read_response(data)
    group_names = _group_names(response.sortingGroups)
    offers: dict[str, Offer] = {}
    for item in response.offers:
        try:
            raw = _RawOffer.model_validate(item)
        except ValidationError:
            continue
        offer_id = _offer_id(raw)
        name = raw.content.title.strip()
        valid_to = _day(raw.campaignEndDate)
        deal = _deal(raw.priceInformation)
        if not name or valid_to is None or deal.kind is DealKind.UNKNOWN:
            continue
        team = raw.categoryTeam.name if raw.categoryTeam else None
        category = group_names.get(team.casefold(), team) if team else None
        if offer_id in offers:  # keep the first if an offer is listed twice
            continue
        offers[offer_id] = Offer(
            chain=Chain.COOP,
            store_id=ledger,
            offer_id=offer_id,
            name=name,
            brand=_brand(raw.content.brand),
            package=_tidy(raw.content.amountInformation),
            category=category,
            deal=deal,
            comparison_price=_tidy(raw.content.comparativePriceText),
            member_only=raw.priceInformation.isMemberPrice,
            valid_from=_day(raw.campaignStartDate),
            valid_to=valid_to,
        )
    return list(offers.values())


# --- Fetching --------------------------------------------------------------------------


def extract_key(page: str) -> str:
    """Find the public ``dkeKey`` in a coop.se page."""
    if match := _KEY.search(page):
        return match["key"]
    raise OfferSourceError(
        f'Coop: found no "dkeKey" in {KEY_PAGE_URL}. Open the page in a browser, look for '
        "'dkeKey' in the page source and check whether it has been renamed."
    )


def fetch_key(client: httpx.Client) -> str:
    response = client.get(KEY_PAGE_URL)
    if response.status_code != 200:
        raise OfferSourceError(f"Coop: {KEY_PAGE_URL} answered HTTP {response.status_code}.")
    return extract_key(response.text)


def fetch_json(client: httpx.Client, ledger: str) -> object:
    """Download a store's offers, reading the current API key first."""
    if not _LEDGER.match(ledger):
        raise OfferSourceError(
            f"Coop: {ledger!r} does not look like a ledger number such as '123456'."
        )
    url = API_URL.format(ledger=ledger)
    key = fetch_key(client)
    response = client.get(url, params=API_PARAMS, headers={"Ocp-Apim-Subscription-Key": key})
    if response.status_code == 401:
        raise OfferSourceError(
            "Coop: the API rejected the key read from coop.se. The key may have moved to "
            "another field; look for 'dkeKey' in the page source."
        )
    if response.status_code != 200:
        raise OfferSourceError(f"Coop: the offers API answered HTTP {response.status_code}.")
    return response.json()
