"""Save and load offers in SQLite."""

import sqlite3
from datetime import date, datetime

from gusteau.offers.models import Chain, Offer


def save_offers(
    conn: sqlite3.Connection,
    chain: Chain,
    store_id: str,
    offers: list[Offer],
    fetched_at: datetime,
) -> int:
    """Store one fetch of a store's offers and return its id."""
    with conn:
        cursor = conn.execute(
            "INSERT INTO offer_fetch (chain, store_id, fetched_at) VALUES (?, ?, ?)",
            (chain.value, store_id, fetched_at.isoformat()),
        )
        fetch_id = cursor.lastrowid
        assert fetch_id is not None
        conn.executemany(
            "INSERT OR REPLACE INTO offer (fetch_id, offer_id, valid_to, data) VALUES (?, ?, ?, ?)",
            [
                (fetch_id, offer.offer_id, offer.valid_to.isoformat(), offer.model_dump_json())
                for offer in offers
            ],
        )
    return fetch_id


def current_offers(conn: sqlite3.Connection, on: date, chain: Chain | None = None) -> list[Offer]:
    """Offers from each store's latest fetch that are still valid on ``on``."""
    rows = conn.execute(
        """
        SELECT offer.data
        FROM offer
        JOIN offer_fetch ON offer_fetch.id = offer.fetch_id
        WHERE offer_fetch.id IN (
                SELECT id FROM offer_fetch AS latest
                WHERE latest.fetched_at = (
                    SELECT MAX(fetched_at) FROM offer_fetch AS newer
                    WHERE newer.chain = latest.chain AND newer.store_id = latest.store_id
                )
            )
          AND offer.valid_to >= :on
          AND (:chain IS NULL OR offer_fetch.chain = :chain)
        ORDER BY offer_fetch.chain, json_extract(offer.data, '$.name')
        """,
        {"on": on.isoformat(), "chain": chain.value if chain else None},
    ).fetchall()
    return [Offer.model_validate_json(row["data"]) for row in rows]
