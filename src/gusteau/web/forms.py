"""Turning the preferences form into ``Preferences`` and back.

The form is parsed into ``PreferencesForm`` first, which accepts anything a browser can
send: numbers stay text and checkbox groups are plain lists. ``Preferences`` then does all
the checking, so the rules live in one place for the command line and the web page, and a
rejected form can be shown again exactly as it was typed.
"""

from pydantic import BaseModel, ValidationError

from gusteau.preferences import Preferences

GENERAL = "__all__"
"""Key in the errors mapping for problems that are not about one field."""

_OPTIONAL_NUMBERS = ("protein_g_per_day", "kcal_per_day")


class PreferencesForm(BaseModel):
    """The form as the browser sends it. An unticked checkbox is not sent at all."""

    people: str = ""
    meals: list[str] = []
    lunchbox_days: list[str] = []
    cooking_days: list[str] = []
    max_fridge_days: str = ""
    freezer: bool = False
    weekday_minutes: str = ""
    batch_minutes: str = ""
    ica_stammis: bool = False
    coop_member: bool = False
    equipment: str = ""
    avoid: str = ""
    protein_g_per_day: str = ""
    kcal_per_day: str = ""
    notes_for_chef: str = ""

    @classmethod
    def of(cls, preferences: Preferences) -> PreferencesForm:
        """The form filled in with saved preferences."""

        def number(value: int | None) -> str:
            return "" if value is None else str(value)

        return cls(
            people=number(preferences.people),
            meals=list(preferences.meals),
            lunchbox_days=list(preferences.lunchbox_days),
            cooking_days=list(preferences.cooking_days),
            max_fridge_days=number(preferences.max_fridge_days),
            freezer=preferences.freezer,
            weekday_minutes=number(preferences.weekday_minutes),
            batch_minutes=number(preferences.batch_minutes),
            ica_stammis=preferences.ica_stammis,
            coop_member=preferences.coop_member,
            equipment=", ".join(preferences.equipment),
            avoid=", ".join(preferences.avoid),
            protein_g_per_day=number(preferences.protein_g_per_day),
            kcal_per_day=number(preferences.kcal_per_day),
            notes_for_chef=preferences.notes_for_chef,
        )


def _items(text: str) -> list[str]:
    """ "stove, oven ,, air fryer" -> ["stove", "oven", "air fryer"]."""
    return [item for part in text.split(",") if (item := " ".join(part.split()))]


def to_preferences(form: PreferencesForm) -> Preferences | dict[str, str]:
    """Valid preferences, or a message per field (``GENERAL`` for the whole form)."""
    data = form.model_dump()
    data["equipment"] = _items(form.equipment)
    data["avoid"] = _items(form.avoid)
    for name in _OPTIONAL_NUMBERS:
        data[name] = data[name].strip() or None
    data["notes_for_chef"] = form.notes_for_chef.replace("\r\n", "\n").strip()
    try:
        return Preferences.model_validate(data)
    except ValidationError as error:
        errors: dict[str, str] = {}
        for issue in error.errors():
            field = str(issue["loc"][0]) if issue["loc"] else GENERAL
            message = issue["msg"].removeprefix("Value error, ")
            errors.setdefault(field, message)
        return errors
