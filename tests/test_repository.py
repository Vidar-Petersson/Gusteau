from datetime import date, datetime

from gusteau import db
from gusteau.offers.deals import parse_deal_text
from gusteau.offers.models import Chain, Offer
from gusteau.offers.repository import current_offers, save_offers


def _offer(offer_id: str, name: str, valid_to: date, chain: Chain = Chain.ICA) -> Offer:
    return Offer(
        chain=chain,
        store_id="s-1",
        offer_id=offer_id,
        name=name,
        deal=parse_deal_text("10 kr"),
        valid_to=valid_to,
    )


def test_migrations_are_idempotent() -> None:
    conn = db.connect(":memory:")
    db.migrate(conn)  # running again must be a no-op
    (version,) = conn.execute("PRAGMA user_version").fetchone()
    assert version == len(db.MIGRATIONS)


def test_current_offers_uses_latest_fetch_and_drops_expired() -> None:
    conn = db.connect(":memory:")
    week1 = date(2026, 12, 6)
    week2 = date(2026, 12, 13)
    save_offers(conn, Chain.ICA, "s-1", [_offer("old", "Gammalt", week2)], datetime(2026, 12, 1))
    save_offers(
        conn,
        Chain.ICA,
        "s-1",
        [_offer("b", "Bröd", week2), _offer("a", "Äpplen", week2), _offer("x", "Utgått", week1)],
        datetime(2026, 12, 7),
    )
    save_offers(
        conn, Chain.COOP, "s-1", [_offer("c", "Ost", week2, Chain.COOP)], datetime(2026, 12, 7)
    )

    today = date(2026, 12, 8)
    assert [o.name for o in current_offers(conn, on=today)] == ["Ost", "Bröd", "Äpplen"]
    assert [o.name for o in current_offers(conn, on=today, chain=Chain.ICA)] == ["Bröd", "Äpplen"]
