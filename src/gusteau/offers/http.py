"""Shared HTTP settings for talking to the stores' websites."""

import httpx

USER_AGENT = "Gusteau/0.1 (personal meal planner; fetches weekly offers once a week)"
TIMEOUT = httpx.Timeout(20.0)


def make_client(transport: httpx.BaseTransport | None = None) -> httpx.Client:
    """An HTTP client with an honest User-Agent. Tests pass a mock ``transport``."""
    return httpx.Client(
        headers={"User-Agent": USER_AGENT, "Accept-Language": "sv-SE,sv;q=0.9"},
        timeout=TIMEOUT,
        follow_redirects=True,
        transport=transport,
    )
