"""What is already at home: a plain list of names, no quantities (decision record 0003).

The planner treats pantry items as available and leaves them off the shopping list.
Names are matched without regard to case, so "Ägg" and "ägg" are the same item.
"""

import sqlite3


def _clean(name: str) -> str:
    return " ".join(name.split())


def list_pantry(conn: sqlite3.Connection) -> list[str]:
    rows = conn.execute("SELECT name FROM pantry_item ORDER BY key").fetchall()
    return [row["name"] for row in rows]


def add_to_pantry(conn: sqlite3.Connection, names: list[str]) -> list[str]:
    """Add items; returns the ones that were not there already."""
    added: list[str] = []
    with conn:
        for name in filter(None, map(_clean, names)):
            cursor = conn.execute(
                "INSERT OR IGNORE INTO pantry_item (key, name) VALUES (?, ?)",
                (name.casefold(), name),
            )
            if cursor.rowcount:
                added.append(name)
    return added


def remove_from_pantry(conn: sqlite3.Connection, names: list[str]) -> list[str]:
    """Remove items; returns the ones that were not in the pantry."""
    missing: list[str] = []
    with conn:
        for name in filter(None, map(_clean, names)):
            cursor = conn.execute("DELETE FROM pantry_item WHERE key = ?", (name.casefold(),))
            if not cursor.rowcount:
                missing.append(name)
    return missing


def clear_pantry(conn: sqlite3.Connection) -> int:
    with conn:
        return conn.execute("DELETE FROM pantry_item").rowcount
