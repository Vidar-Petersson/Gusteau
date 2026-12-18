"""The pantry: add and remove items.

Each change is an ordinary form post that redirects back to the page. With JavaScript on,
htmx sends the same post and swaps in only the pantry section, so the page does not jump.
"""

from typing import Annotated

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from gusteau.pantry import add_to_pantry, clear_pantry, list_pantry, remove_from_pantry
from gusteau.web.pages import database, is_htmx, render

router = APIRouter(prefix="/pantry")


def _after_change(request: Request, message: str) -> Response:
    if not is_htmx(request):
        return RedirectResponse("/pantry", status_code=303)
    with database(request) as conn:
        items = list_pantry(conn)
    return render(request, "_pantry.html", {"items": items, "message": message})


@router.get("", response_class=HTMLResponse)
def show(request: Request) -> HTMLResponse:
    with database(request) as conn:
        items = list_pantry(conn)
    return render(request, "pantry.html", {"items": items, "message": ""})


@router.post("")
def add(request: Request, names: Annotated[str, Form()] = "") -> Response:
    with database(request) as conn:
        added = add_to_pantry(conn, names.split(","))
    return _after_change(request, f"Added {', '.join(added)}." if added else "Nothing new to add.")


@router.post("/remove")
def remove(request: Request, name: Annotated[str, Form()]) -> Response:
    with database(request) as conn:
        remove_from_pantry(conn, [name])
    return _after_change(request, f"Removed {name}.")


@router.post("/clear")
def clear(request: Request) -> Response:
    with database(request) as conn:
        removed = clear_pantry(conn)
    return _after_change(request, f"Removed {removed} items.")
