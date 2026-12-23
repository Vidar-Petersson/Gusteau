"""SQLite connection and schema migrations.

Migrations are a plain list of SQL scripts. SQLite's ``user_version`` pragma records how
many have run, so opening the database brings it up to date. To change the schema, append
a new script; never edit one that has already shipped.
"""

import sqlite3
from contextlib import closing
from pathlib import Path

MIGRATIONS: list[str] = [
    # 1: weekly offers. One row in offer_fetch per store per fetch; the offers themselves
    # are stored as JSON so the Offer model can evolve without a migration per field.
    """
    CREATE TABLE offer_fetch (
        id          INTEGER PRIMARY KEY,
        chain       TEXT NOT NULL,
        store_id    TEXT NOT NULL,
        fetched_at  TEXT NOT NULL
    );
    CREATE TABLE offer (
        fetch_id    INTEGER NOT NULL REFERENCES offer_fetch(id) ON DELETE CASCADE,
        offer_id    TEXT NOT NULL,
        valid_to    TEXT NOT NULL,
        data        TEXT NOT NULL,
        PRIMARY KEY (fetch_id, offer_id)
    );
    CREATE INDEX offer_fetch_store ON offer_fetch (chain, store_id, fetched_at);
    """,
    # 2: preferences (one JSON document, like offers) and the pantry (a list of names).
    """
    CREATE TABLE preferences (
        id          INTEGER PRIMARY KEY CHECK (id = 1),
        data        TEXT NOT NULL,
        updated_at  TEXT NOT NULL
    );
    CREATE TABLE pantry_item (
        key         TEXT PRIMARY KEY,  -- casefolded name, so "Ägg" and "ägg" are one item
        name        TEXT NOT NULL
    );
    """,
    # 3: one row per call to a language model, for cost and speed comparisons.
    """
    CREATE TABLE llm_call (
        id                  INTEGER PRIMARY KEY,
        started_at          TEXT NOT NULL,
        backend             TEXT NOT NULL,  -- "claude", "ollama" or "fake"
        model               TEXT NOT NULL,
        purpose             TEXT NOT NULL,  -- what the call was for, e.g. "plan"
        stop_reason         TEXT,           -- NULL when the call failed
        input_tokens        INTEGER NOT NULL,
        output_tokens       INTEGER NOT NULL,
        cache_read_tokens   INTEGER NOT NULL,
        cache_write_tokens  INTEGER NOT NULL,
        duration_ms         INTEGER NOT NULL,
        cost_usd            TEXT,           -- exact decimal; NULL if the price is unknown
        error               TEXT            -- NULL when the call succeeded
    );
    CREATE INDEX llm_call_started ON llm_call (started_at);
    """,
    # 4: weekly plans. The plan, with the offers it uses and the preferences it was made
    # for, is one JSON document, so it can be shown again after the offers have changed.
    """
    CREATE TABLE plan (
        id          INTEGER PRIMARY KEY,
        created_at  TEXT NOT NULL,
        start       TEXT NOT NULL,  -- first day of the plan, ISO date
        source      TEXT NOT NULL,  -- the model that wrote it, e.g. "claude:claude-haiku-5-5"
        data        TEXT NOT NULL
    );
    CREATE INDEX plan_start ON plan (start);
    """,
    # 5: what has been bought from a plan's shopping list, ticked off on the web page.
    """
    CREATE TABLE plan_bought (
        plan_id     INTEGER NOT NULL REFERENCES plan(id) ON DELETE CASCADE,
        item        TEXT NOT NULL,  -- the shopping-list line's key, e.g. "offer:c3"
        PRIMARY KEY (plan_id, item)
    );
    """,
]


def migrate(conn: sqlite3.Connection) -> None:
    (version,) = conn.execute("PRAGMA user_version").fetchone()
    for number, script in enumerate(MIGRATIONS[version:], start=version + 1):
        with conn:
            conn.executescript(script)
            conn.execute(f"PRAGMA user_version = {number}")


def connect(path: Path | str) -> sqlite3.Connection:
    """Open (and create if needed) the database, with the schema up to date.

    Pass ``":memory:"`` for a throwaway database in tests.
    """
    if path != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    migrate(conn)
    return conn


def backup(source: Path, target: Path) -> None:
    """Copy the database at ``source`` to ``target`` with SQLite's backup API.

    Unlike copying the file, this gives a consistent copy even while the web page or a
    weekly run is writing to it. ``target`` is replaced if it exists.
    """
    if not source.exists():
        raise FileNotFoundError(f"no database at {source}")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.unlink(missing_ok=True)
    with closing(sqlite3.connect(source)) as src, closing(sqlite3.connect(target)) as dst:
        src.backup(dst)
