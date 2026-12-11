"""Fetch, parse and store offers for the configured stores.

The raw download is saved next to the database before parsing. If a store changes its
format, the parser fails but the raw file is still there to inspect, and
``gusteau offers parse`` can re-run the parser on it without touching the network.
"""

import json
from datetime import datetime
from pathlib import Path

import httpx

from gusteau.offers import coop, ica
from gusteau.offers.errors import OfferSourceError
from gusteau.offers.models import Chain, Offer


def raw_path(raw_dir: Path, chain: Chain, store_id: str) -> Path:
    suffix = "html" if chain is Chain.ICA else "json"
    return raw_dir / f"{chain.value}-{store_id}.{suffix}"


def parse_raw(chain: Chain, text: str, store_id: str) -> list[Offer]:
    """Parse a saved download: an ICA offers page or a Coop API answer."""
    if chain is Chain.ICA:
        return ica.parse_offers(text, store_id)
    return coop.parse_offers(json.loads(text), store_id)


def fetch_store(client: httpx.Client, chain: Chain, store_id: str, raw_dir: Path) -> list[Offer]:
    """Download one store's offers, keep the raw download and return the parsed offers.

    No offers at all is treated as an error, not as an empty week: it almost always means
    the store's format has changed, and saving it would hide this week's offers.
    """
    if chain is Chain.ICA:
        text = ica.fetch_page(client, store_id)
    else:
        text = json.dumps(coop.fetch_json(client, store_id), ensure_ascii=False)
    path = raw_path(raw_dir, chain, store_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    offers = parse_raw(chain, text, store_id)
    if not offers:
        raise OfferSourceError(
            f"{chain.value}: the download parsed to no offers. The format has probably "
            f"changed; inspect {path}."
        )
    return offers


def now() -> datetime:
    return datetime.now().astimezone()
