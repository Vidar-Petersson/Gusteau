from datetime import datetime

import pytest

from gusteau import db
from gusteau.preferences import (
    Meal,
    Preferences,
    PreferencesError,
    Weekday,
    from_yaml,
    load_preferences,
    save_preferences,
    to_yaml,
)


def test_defaults_plan_every_meal_with_school_lunchboxes() -> None:
    prefs = Preferences()
    assert prefs.meals == [Meal.BREAKFAST, Meal.LUNCH, Meal.DINNER]
    assert Weekday.SATURDAY not in prefs.lunchbox_days
    assert len(prefs.lunchbox_days) == 5


def test_yaml_round_trip_keeps_every_field() -> None:
    prefs = Preferences(
        people=2,
        avoid=["lever", "räkor"],
        protein_g_per_day=140,
        notes_for_chef="Gillar starkt.\nInga svampar på vardagar.\n",
    )
    assert from_yaml(to_yaml(prefs)) == prefs


def test_yaml_explains_each_field() -> None:
    text = to_yaml(Preferences())
    assert "# Most days cooked food may wait in the fridge." in text
    assert "lunchbox_days: [monday, tuesday, wednesday, thursday, friday]" in text


def test_missing_keys_use_defaults() -> None:
    assert from_yaml("people: 2\n") == Preferences(people=2)
    assert from_yaml("") == Preferences()


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("peeple: 2", "peeple"),  # typo: unknown keys are errors
        ("people: 0", "people"),
        ("lunchbox_days: [someday]", "lunchbox_days"),
        ("meals: [lunch, lunch]", "same value twice"),
        ("cooking_days: []", "at least one cooking day"),
        ("people: [1", "not valid YAML"),
        ("- just a list", "key: value"),
        ("people: 1\nfreezer: true\npeople: 2", r"`people` appears twice \(lines 1 and 3\)"),
    ],
)
def test_invalid_yaml_is_reported_readably(text: str, message: str) -> None:
    with pytest.raises(PreferencesError, match=message):
        from_yaml(text)


def test_storage_returns_defaults_then_saved_values() -> None:
    conn = db.connect(":memory:")
    assert load_preferences(conn) == Preferences()
    save_preferences(conn, Preferences(people=2), now=datetime(2026, 12, 13))
    save_preferences(conn, Preferences(people=3), now=datetime(2026, 12, 14))
    assert load_preferences(conn).people == 3
