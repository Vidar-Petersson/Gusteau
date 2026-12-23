"""The weekly plan as an email: HTML to read, with the same plan as Markdown for plain text.

Both parts come from the plan's ``plan_view``, like the web page, so the mail, the page and
`gusteau plan show` always say the same. The HTML uses inline styles and tables only,
because mail programs drop most of what browsers understand.
"""

from email.headerregistry import Address
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from gusteau.planner.render import plan_view, render_plan
from gusteau.planner.store import SavedPlan

_TEMPLATES = Environment(
    loader=FileSystemLoader(Path(__file__).parent / "templates"),
    autoescape=select_autoescape(["html"]),
    trim_blocks=True,
    lstrip_blocks=True,
)


def plan_html(saved: SavedPlan) -> str:
    return _TEMPLATES.get_template("plan.html").render(view=plan_view(saved))


def plan_message(saved: SavedPlan, *, sender: str, to: str | None) -> EmailMessage:
    """The plan as a message from ``sender`` to ``to``.

    Without ``to`` it has no recipient: a draft to save, not a message to send.
    """
    view = plan_view(saved)
    message = EmailMessage()
    message["Subject"] = view.title
    message["From"] = Address("Gusteau", addr_spec=sender)
    if to:
        message["To"] = to
    message["Date"] = formatdate(localtime=True)
    message["Message-ID"] = make_msgid(domain=sender.rpartition("@")[2] or None)
    message.set_content(render_plan(saved))
    message.add_alternative(plan_html(saved), subtype="html")
    return message
