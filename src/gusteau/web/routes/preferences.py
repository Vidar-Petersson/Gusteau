"""Preferences: one form with every field, saved only when all of it is valid."""

from typing import Annotated

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from gusteau.offers.service import now
from gusteau.preferences import Meal, Preferences, Weekday, load_preferences, save_preferences
from gusteau.web.forms import GENERAL, PreferencesForm, to_preferences
from gusteau.web.pages import database, render

router = APIRouter(prefix="/preferences")

HELP = {name: field.description or "" for name, field in Preferences.model_fields.items()}
"""Help under each field: the model's own descriptions, so they cannot drift apart."""
for _name in ("protein_g_per_day", "kcal_per_day"):
    HELP[_name] = HELP[_name].replace(", or null for none.", ". Leave blank for none.")


def _page(
    request: Request, form: PreferencesForm, errors: dict[str, str], saved: bool, status: int
) -> HTMLResponse:
    return render(
        request,
        "preferences.html",
        {
            "form": form,
            "errors": errors,
            "general_error": errors.get(GENERAL),
            "saved": saved,
            "help": HELP,
            "meals": list(Meal),
            "days": list(Weekday),
        },
        status,
    )


@router.get("", response_class=HTMLResponse)
def show(request: Request, saved: bool = False) -> HTMLResponse:
    with database(request) as conn:
        form = PreferencesForm.of(load_preferences(conn))
    return _page(request, form, {}, saved, 200)


@router.post("", response_class=HTMLResponse)
def save(request: Request, form: Annotated[PreferencesForm, Form()]) -> Response:
    result = to_preferences(form)
    if not isinstance(result, Preferences):
        return _page(request, form, result, False, 422)
    with database(request) as conn:
        save_preferences(conn, result, now=now())
    # Post/Redirect/Get: reloading the page afterwards does not send the form again.
    return RedirectResponse("/preferences?saved=true", status_code=303)
