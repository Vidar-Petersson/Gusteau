"""Saved plans, kept so a plan can be shown again and the next one can vary from it."""

import sqlite3
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from pydantic import BaseModel, ConfigDict

from gusteau.offers.models import Offer
from gusteau.planner.plan import WeekPlan
from gusteau.preferences import Preferences


class SavedPlan(BaseModel):
    """A plan with what is needed to show it again: its offers as they were that week."""

    model_config = ConfigDict(frozen=True)

    start: date
    source: str
    """The model that wrote it, e.g. "claude:claude-haiku-5-5"."""
    plan: WeekPlan
    offers: dict[str, Offer]
    """The offers the plan uses, by the ids the model saw."""
    preferences: Preferences


def save_plan(conn: sqlite3.Connection, saved: SavedPlan, now: datetime) -> int:
    """Store a plan; returns its id."""
    with conn:
        cursor = conn.execute(
            "INSERT INTO plan (created_at, start, source, data) VALUES (?, ?, ?, ?)",
            (now.isoformat(), saved.start.isoformat(), saved.source, saved.model_dump_json()),
        )
    assert cursor.lastrowid is not None
    return cursor.lastrowid


def load_plan(conn: sqlite3.Connection, plan_id: int | None = None) -> tuple[int, SavedPlan] | None:
    """The plan with ``plan_id``, or the latest one if it is None."""
    if plan_id is None:
        row = conn.execute("SELECT id, data FROM plan ORDER BY id DESC LIMIT 1").fetchone()
    else:
        row = conn.execute("SELECT id, data FROM plan WHERE id = ?", (plan_id,)).fetchone()
    if row is None:
        return None
    return row["id"], SavedPlan.model_validate_json(row["data"])


def recent_dishes(conn: sqlite3.Connection, start: date, days: int = 14) -> list[str]:
    """Dishes from plans that start up to ``days`` before ``start`` (or on it), newest first.

    The planner shows these to the model so the next week's menu is not a repeat.
    """
    rows = conn.execute(
        "SELECT data FROM plan WHERE start BETWEEN ? AND ? ORDER BY start DESC, id DESC",
        ((start - timedelta(days=days)).isoformat(), start.isoformat()),
    ).fetchall()
    names: dict[str, str] = {}
    for row in rows:
        for dish in SavedPlan.model_validate_json(row["data"]).plan.dishes:
            names.setdefault(dish.name.casefold(), dish.name)
    return list(names.values())


@dataclass(frozen=True, slots=True)
class PlanListing:
    id: int
    created_at: datetime
    start: date
    source: str
    dishes: tuple[str, ...]


def list_plans(conn: sqlite3.Connection, limit: int = 50) -> list[PlanListing]:
    """The latest saved plans, newest first."""
    rows = conn.execute(
        "SELECT id, created_at, start, source, data FROM plan ORDER BY id DESC LIMIT ?", (limit,)
    ).fetchall()
    return [
        PlanListing(
            id=row["id"],
            created_at=datetime.fromisoformat(row["created_at"]),
            start=date.fromisoformat(row["start"]),
            source=row["source"],
            dishes=tuple(d.name for d in SavedPlan.model_validate_json(row["data"]).plan.dishes),
        )
        for row in rows
    ]


def bought_items(conn: sqlite3.Connection, plan_id: int) -> set[str]:
    """Keys of the shopping-list lines ticked off for a plan."""
    rows = conn.execute("SELECT item FROM plan_bought WHERE plan_id = ?", (plan_id,))
    return {row["item"] for row in rows}


def mark_bought(conn: sqlite3.Connection, plan_id: int, item: str, bought: bool) -> None:
    with conn:
        if bought:
            conn.execute(
                "INSERT OR IGNORE INTO plan_bought (plan_id, item) VALUES (?, ?)", (plan_id, item)
            )
        else:
            conn.execute("DELETE FROM plan_bought WHERE plan_id = ? AND item = ?", (plan_id, item))
