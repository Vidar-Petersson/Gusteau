"""Fetch or import, parse and store offers for the configured stores.

Coop is downloaded directly. ICA blocks scripts, so its offers page is imported from the
browser instead (decision record 0002). Either way the raw input is saved next to the
database before parsing: if a store changes its format, the parser fails but the raw
file is still there to inspect, and ``gusteau offers parse`` can re-run the parser on it
without touching the network.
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


def keep_and_parse(raw_dir: Path, chain: Chain, store_id: str, text: str) -> list[Offer]:
    """Save the raw input, then parse it.

    No offers at all is treated as an error, not as an empty week: it almost always means
    the store's format has changed, and saving it would hide this week's offers.
    """
    path = raw_path(raw_dir, chain, store_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    offers = parse_raw(chain, text, store_id)
    if not offers:
        raise OfferSourceError(
            f"{chain.value}: the input parsed to no offers. The format has probably "
            f"changed; inspect {path}."
        )
    return offers


def fetch_coop(client: httpx.Client, ledger: str, raw_dir: Path) -> list[Offer]:
    """Download a Coop store's offers, keep the raw download and return the parsed offers."""
    text = json.dumps(coop.fetch_json(client, ledger), ensure_ascii=False)
    return keep_and_parse(raw_dir, Chain.COOP, ledger, text)


def now() -> datetime:
    return datetime.now().astimezone()
