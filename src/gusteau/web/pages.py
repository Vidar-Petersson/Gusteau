"""What every page needs: the database, templates and htmx detection."""

import sqlite3
from collections.abc import Generator, Mapping
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from fastapi import Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from gusteau import db
from gusteau.config import Settings

templates = Jinja2Templates(directory=Path(__file__).parent / "templates")


def settings(request: Request) -> Settings:
    found: Settings = request.app.state.settings
    return found


@contextmanager
def database(request: Request) -> Generator[sqlite3.Connection]:
    """A connection for one request.

    Opened and closed inside the endpoint, so in one thread: SQLite connections refuse to
    be used from another thread, and FastAPI may run a dependency's setup and clean-up in
    different ones.
    """
    conn = db.connect(settings(request).db_path)
    try:
        yield conn
    finally:
        conn.close()


def is_htmx(request: Request) -> bool:
    """Whether htmx sent the request, so only part of the page is wanted back."""
    return request.headers.get("hx-request") == "true"


def render(
    request: Request, name: str, context: Mapping[str, Any] | None = None, status: int = 200
) -> HTMLResponse:
    return templates.TemplateResponse(request, name, dict(context or {}), status_code=status)
