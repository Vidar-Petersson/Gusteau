from gusteau import db
from gusteau.pantry import add_to_pantry, clear_pantry, list_pantry, remove_from_pantry


def test_add_list_remove() -> None:
    conn = db.connect(":memory:")
    assert add_to_pantry(conn, ["ris", "  krossade   tomater ", "Ägg", ""]) == [
        "ris",
        "krossade tomater",
        "Ägg",
    ]
    assert add_to_pantry(conn, ["ägg", "RIS"]) == []  # case-insensitive, also for å, ä, ö
    assert list_pantry(conn) == ["krossade tomater", "ris", "Ägg"]
    assert remove_from_pantry(conn, ["ÄGG", "mjöl"]) == ["mjöl"]
    assert list_pantry(conn) == ["krossade tomater", "ris"]
    assert clear_pantry(conn) == 2
    assert list_pantry(conn) == []
