"""Saved plans: a list, one plan to read, and its shopping list to tick off in the shop.

Planning itself stays on the command line (decision record 0006); this page reads what
`gusteau plan new` saved. The plan is laid out from the same ``plan_view`` as the Markdown,
so the page and `gusteau plan show` always say the same.
"""

from typing import Annotated

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse, Response

from gusteau.planner import load_plan
from gusteau.planner.render import plan_view, render_plan
from gusteau.planner.store import bought_items, list_plans, mark_bought
from gusteau.web.pages import database, is_htmx, render

router = APIRouter(prefix="/plans")


def _plans(request: Request, message: str = "", status: int = 200) -> HTMLResponse:
    with database(request) as conn:
        plans = list_plans(conn)
    return render(request, "plans.html", {"plans": plans, "message": message}, status)


@router.get("", response_class=HTMLResponse)
def index(request: Request) -> HTMLResponse:
    return _plans(request)


@router.get("/latest")
def latest(request: Request) -> Response:
    with database(request) as conn:
        found = load_plan(conn)
    return RedirectResponse(f"/plans/{found[0]}" if found else "/plans", status_code=303)


@router.get("/{plan_id:int}", response_class=HTMLResponse)
def show(request: Request, plan_id: int) -> HTMLResponse:
    with database(request) as conn:
        found = load_plan(conn, plan_id)
        bought = bought_items(conn, plan_id)
    if found is None:
        return _plans(request, f"There is no plan {plan_id}.", 404)
    context = {"plan_id": plan_id, "view": plan_view(found[1]), "bought": bought}
    return render(request, "plan.html", context)


@router.get("/{plan_id:int}.md")
def markdown(request: Request, plan_id: int) -> Response:
    with database(request) as conn:
        found = load_plan(conn, plan_id)
    if found is None:
        return PlainTextResponse(f"There is no plan {plan_id}.", 404)
    return PlainTextResponse(
        render_plan(found[1]),
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'inline; filename="plan-{plan_id}.md"'},
    )


@router.post("/{plan_id:int}/bought")
def tick(
    request: Request,
    plan_id: int,
    item: Annotated[str, Form()],
    bought: Annotated[bool, Form()],
) -> Response:
    """Tick a shopping-list line off, or back on."""
    with database(request) as conn:
        found = load_plan(conn, plan_id)
        if found is None:
            return PlainTextResponse(f"There is no plan {plan_id}.", 404)
        items = {i.key: i for s in plan_view(found[1]).shopping for i in s.items}
        if item not in items:
            return PlainTextResponse(f"Plan {plan_id} has no item {item!r}.", 400)
        mark_bought(conn, plan_id, item, bought)
    if not is_htmx(request):
        return RedirectResponse(f"/plans/{plan_id}#shopping", status_code=303)
    context = {"plan_id": plan_id, "item": items[item], "is_bought": bought}
    return render(request, "_item.html", context)
