"""The FastAPI application and the two guards in front of it.

Gusteau has no login (decision record 0006): it listens on this computer only. Two
cheap checks keep other websites out even so:

- **Host header.** Only requests addressed to an allowed host name are served. This stops
  DNS rebinding, where a hostile site points its own name at 127.0.0.1 and then reads the
  answers from Gusteau as if they were its own.
- **Cross-site forms.** A form on another site can still be submitted to
  http://127.0.0.1:8000 (cross-site request forgery). Browsers say where a request comes
  from in the ``Sec-Fetch-Site`` and ``Origin`` headers, so a change (POST and friends) from
  another site is refused, except on the few paths meant for it.
"""

from collections.abc import Awaitable, Callable, Collection, Iterable, Mapping
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from fastapi import FastAPI, Request, Response
from fastapi.responses import PlainTextResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from gusteau.config import Settings
from gusteau.offers import ica
from gusteau.web.bookmarklet import IMPORT_PATH
from gusteau.web.routes import home, offers, pantry, plans, preferences

LOOPBACK_HOSTS = ("127.0.0.1", "localhost")
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
STATIC_DIR = Path(__file__).parent / "static"


def _from_this_site(request: Request) -> bool:
    """Whether a request was sent by one of Gusteau's own pages (or typed by hand)."""
    site = request.headers.get("sec-fetch-site")
    if site is not None:
        return site in {"same-origin", "none"}
    # Older browsers send no Sec-Fetch-Site, but do send Origin with a cross-site POST.
    origin = request.headers.get("origin")
    return origin is None or urlsplit(origin).netloc == request.headers.get("host")


def create_app(
    settings: Settings | None = None,
    allowed_hosts: Iterable[str] = LOOPBACK_HOSTS,
    cross_site: Mapping[str, Collection[str]] | None = None,
    http_transport: httpx.BaseTransport | None = None,
) -> FastAPI:
    """The web application.

    ``allowed_hosts`` are the host names the page may be reached by. ``cross_site`` maps a
    path to the ``Origin`` values (such as ``https://www.example.com``) that may send
    changes to it from another site. By default that is only the ICA bookmarklet's path,
    which checks its own secret on top.
    ``http_transport`` replaces the network when fetching offers, for tests.
    """
    if cross_site is None:
        # A browser sends `Origin: null` instead of https://www.ica.se when an HTTPS page
        # posts to plain HTTP (the Fetch standard hides the origin on a downgrade), so the
        # origin cannot vouch for the bookmarklet; its secret token does.
        cross_site = {IMPORT_PATH: (ica.ORIGIN, "null")}
    app = FastAPI(title="Gusteau", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.settings = settings or Settings()
    app.state.http_transport = http_transport
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(allowed_hosts))

    @app.middleware("http")
    async def refuse_cross_site_changes(  # pyright: ignore[reportUnusedFunction]
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        if request.method not in SAFE_METHODS and not _from_this_site(request):
            welcome = cross_site.get(request.url.path, ())
            if request.headers.get("origin") not in welcome:
                return PlainTextResponse("Changes from other sites are not accepted.", 403)
        return await call_next(request)

    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    for module in (home, plans, offers, preferences, pantry):
        app.include_router(module.router)
    return app
