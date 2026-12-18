"""The web page: setup, preferences, pantry and (later) plans, served by FastAPI.

Pages are rendered on the server with Jinja2 and work without JavaScript. htmx swaps in
small parts of a page (the pantry list, for example) when JavaScript is on. The page edits
the same models and the same SQLite database as the command line (decision record 0006).
"""

from gusteau.web.app import LOOPBACK_HOSTS, create_app

__all__ = ["LOOPBACK_HOSTS", "create_app"]
