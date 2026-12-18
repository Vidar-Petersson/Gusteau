"""The overview: what Gusteau has to plan from."""

from collections import Counter
from datetime import date

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from gusteau.offers import Chain
from gusteau.offers.repository import current_offers
from gusteau.pantry import list_pantry
from gusteau.planner import load_plan
from gusteau.web.pages import database, render

router = APIRouter()


@router.get("/", response_class=HTMLResponse)
def overview(request: Request) -> HTMLResponse:
    with database(request) as conn:
        offers = current_offers(conn, on=date.today())
        pantry = list_pantry(conn)
        latest = load_plan(conn)
    counts = Counter(offer.chain for offer in offers)
    return render(
        request,
        "home.html",
        {
            "offers": [(chain, counts[chain]) for chain in Chain],
            "pantry": pantry,
            "latest": latest,
        },
    )
