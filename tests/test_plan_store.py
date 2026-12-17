from datetime import UTC, date, datetime, timedelta

from planning import START, catalogue, dish, servings, valid_plan

from gusteau import db
from gusteau.planner import SavedPlan, WeekPlan, load_plan, recent_dishes, save_plan
from gusteau.preferences import Preferences

NOW = datetime(2026, 12, 19, 18, 0, tzinfo=UTC)


def saved(start: date = START, *names: str) -> SavedPlan:
    plan = (
        WeekPlan(summary="", dishes=[dish(n, servings("sunday dinner"), []) for n in names])
        if names
        else valid_plan()
    )
    return SavedPlan(
        start=start,
        source="fake:scripted",
        plan=plan,
        offers=dict(list(catalogue().offers.items())[:2]),
        preferences=Preferences(),
    )


def test_a_saved_plan_comes_back_unchanged() -> None:
    conn = db.connect(":memory:")
    plan_id = save_plan(conn, saved(), NOW)
    assert load_plan(conn, plan_id) == (plan_id, saved())


def test_the_latest_plan_is_the_default() -> None:
    conn = db.connect(":memory:")
    save_plan(conn, saved(START, "Gammal"), NOW)
    latest = save_plan(conn, saved(START, "Ny"), NOW)
    loaded = load_plan(conn)
    assert loaded is not None
    assert loaded[0] == latest
    assert loaded[1].plan.dishes[0].name == "Ny"


def test_no_plan_yet() -> None:
    conn = db.connect(":memory:")
    assert load_plan(conn) is None
    assert load_plan(conn, 7) is None


def test_recent_dishes_cover_the_two_weeks_before() -> None:
    conn = db.connect(":memory:")
    save_plan(conn, saved(START - timedelta(days=21), "För länge sedan"), NOW)
    save_plan(conn, saved(START - timedelta(days=14), "Chili", "Pannkakor"), NOW)
    save_plan(conn, saved(START - timedelta(days=7), "Lasagne", "chili"), NOW)
    save_plan(conn, saved(START + timedelta(days=7), "Framtid"), NOW)
    assert recent_dishes(conn, START) == ["Lasagne", "chili", "Pannkakor"]
