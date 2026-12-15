"""Personal preferences: what the planner must respect and what it may optimise.

A hybrid of structured fields and free text (decision record 0003). The structured fields
are things code can check and evals can measure, such as how many days cooked food may
wait in the fridge. ``notes_for_chef`` is free text that goes to the LLM as written.

Preferences are one Pydantic model, stored as one JSON document in SQLite. On the
command line they are edited as YAML, with each field's description as a comment, so
the file explains itself. The web page (M5) will edit the same model.
"""

import sqlite3
import textwrap
from collections.abc import Hashable
from datetime import datetime
from enum import StrEnum
from typing import Annotated, Any, Self

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator


class Weekday(StrEnum):
    MONDAY = "monday"
    TUESDAY = "tuesday"
    WEDNESDAY = "wednesday"
    THURSDAY = "thursday"
    FRIDAY = "friday"
    SATURDAY = "saturday"
    SUNDAY = "sunday"


class Meal(StrEnum):
    BREAKFAST = "breakfast"
    LUNCH = "lunch"
    DINNER = "dinner"


type Minutes = Annotated[int, Field(ge=5, le=480)]

_SCHOOL_DAYS = [
    Weekday.MONDAY,
    Weekday.TUESDAY,
    Weekday.WEDNESDAY,
    Weekday.THURSDAY,
    Weekday.FRIDAY,
]


class Preferences(BaseModel):
    # Unknown keys are errors, so a typo in the YAML is reported instead of ignored.
    model_config = ConfigDict(extra="forbid")

    people: int = Field(default=1, ge=1, le=8, description="How many people each meal is for.")
    meals: list[Meal] = Field(
        default_factory=lambda: list(Meal),
        description="Meals to plan every day: breakfast, lunch, dinner.",
    )
    lunchbox_days: list[Weekday] = Field(
        default_factory=lambda: list(_SCHOOL_DAYS),
        description="Days that need a packed lunch (matlåda) instead of lunch at home.",
    )
    cooking_days: list[Weekday] = Field(
        default_factory=lambda: [Weekday.SUNDAY, Weekday.WEDNESDAY],
        description="Days you cook lunchboxes in a batch. Two days a week keeps every "
        "box within a few days of cooking.",
    )
    max_fridge_days: int = Field(
        default=3, ge=1, le=5, description="Most days cooked food may wait in the fridge."
    )
    freezer: bool = Field(default=True, description="Whether you can freeze portions.")
    weekday_minutes: Minutes = Field(
        default=30, description="Most active cooking time on a weekday evening, in minutes."
    )
    batch_minutes: Minutes = Field(
        default=120, description="Most active cooking time on a batch-cooking day, in minutes."
    )
    ica_stammis: bool = Field(
        default=False, description="Whether ICA member (Stammis) prices count."
    )
    coop_member: bool = Field(default=False, description="Whether Coop member prices count.")
    equipment: list[str] = Field(
        default_factory=lambda: ["stove", "oven", "microwave"],
        description="Kitchen equipment you have, e.g. stove, oven, microwave, air fryer.",
    )
    avoid: list[str] = Field(
        default_factory=list[str],
        description="Foods you will not eat or are allergic to.",
    )
    protein_g_per_day: int | None = Field(
        default=None, ge=0, le=400, description="Daily protein goal in grams, or null for none."
    )
    kcal_per_day: int | None = Field(
        default=None, ge=800, le=6000, description="Daily energy goal in kcal, or null for none."
    )
    notes_for_chef: str = Field(
        default="",
        description="Anything else, in your own words. Passed to the planner as written.",
    )

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        for name in ("meals", "lunchbox_days", "cooking_days"):
            values: list[str] = getattr(self, name)
            if len(values) != len(set(values)):
                raise ValueError(f"{name} lists the same value twice")
        if self.lunchbox_days and not self.cooking_days:
            raise ValueError("lunchbox_days needs at least one cooking day")
        return self


class PreferencesError(ValueError):
    """Preferences text that is not valid YAML or breaks a rule. The message is for people."""


# --- YAML -------------------------------------------------------------------------------

_HEADER = """\
# Gusteau preferences. Edit, save and close to apply; delete a line to use its default.
# Lists are written [a, b, c]; null means "not set".
"""


class _Dumper(yaml.SafeDumper):
    """Writes multi-line text as a `|` block, which is far easier to edit by hand."""


def _str(dumper: yaml.SafeDumper, value: str) -> yaml.ScalarNode:
    style = "|" if "\n" in value else None
    return dumper.represent_scalar(  # pyright: ignore[reportUnknownMemberType]
        "tag:yaml.org,2002:str", value, style=style
    )


_Dumper.add_representer(str, _str)


class _Loader(yaml.SafeLoader):
    """Rejects a key that appears twice. Plain YAML keeps the last value without a word,
    so a forgotten line further down would quietly override the one being edited."""

    def construct_mapping(self, node: yaml.MappingNode, deep: bool = False) -> dict[Hashable, Any]:
        first_line: dict[Hashable, int] = {}
        for key_node, _ in node.value:
            key = self.construct_object(key_node, deep=deep)  # pyright: ignore[reportUnknownMemberType]
            if not isinstance(key, Hashable):
                continue  # PyYAML itself reports unhashable keys below.
            line = key_node.start_mark.line + 1
            if key in first_line:
                raise PreferencesError(
                    f"`{key}` appears twice (lines {first_line[key]} and {line}); keep one"
                )
            first_line[key] = line
        return super().construct_mapping(node, deep=deep)


def to_yaml(preferences: Preferences) -> str:
    """Preferences as YAML, with each field's description as a comment above it."""
    values = preferences.model_dump(mode="json")
    parts = [_HEADER]
    for name, field in Preferences.model_fields.items():
        comment = textwrap.fill(field.description or "", width=86)
        parts.append("\n" + textwrap.indent(comment, "# ") + "\n")
        value = values[name]
        parts.append(
            yaml.dump(  # pyright: ignore[reportUnknownMemberType]
                {name: value},
                Dumper=_Dumper,
                allow_unicode=True,
                # Lists on one line ([a, b]); everything else as plain `key: value`.
                default_flow_style=None if isinstance(value, list) else False,
                width=88,
            )
        )
    return "".join(parts)


def from_yaml(text: str) -> Preferences:
    """Parse and validate preferences YAML. Raises PreferencesError with a readable message."""
    try:
        data = yaml.load(text, Loader=_Loader)
    except yaml.YAMLError as error:
        raise PreferencesError(f"not valid YAML: {error}") from error
    if data is None:
        data = {}
    if not isinstance(data, dict):
        raise PreferencesError("expected `key: value` lines at the top level")
    try:
        return Preferences.model_validate(data)
    except ValidationError as error:
        problems = [
            f"{'.'.join(str(part) for part in issue['loc']) or 'preferences'}: {issue['msg']}"
            for issue in error.errors()
        ]
        raise PreferencesError("; ".join(problems)) from error


# --- Storage ----------------------------------------------------------------------------


def load_preferences(conn: sqlite3.Connection) -> Preferences:
    """The saved preferences, or the defaults if none are saved yet."""
    row = conn.execute("SELECT data FROM preferences WHERE id = 1").fetchone()
    return Preferences.model_validate_json(row["data"]) if row else Preferences()


def save_preferences(conn: sqlite3.Connection, preferences: Preferences, now: datetime) -> None:
    with conn:
        conn.execute(
            "INSERT INTO preferences (id, data, updated_at) VALUES (1, :data, :now) "
            "ON CONFLICT (id) DO UPDATE SET data = :data, updated_at = :now",
            {"data": preferences.model_dump_json(), "now": now.isoformat()},
        )
