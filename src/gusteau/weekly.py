"""The weekly run: fetch Coop's offers, plan the week, mail it (decision record 0007).

It runs unattended, started by the operating system's scheduler, so it must never fail
silently: a failed attempt is tried once more after a wait, and if that fails too, the
error itself is mailed.

A plan already saved for the week is mailed as it is rather than planned again, so a
retry after a failed mail does not pay for a second plan, and a plan made by hand that
week is the one that arrives.
"""

import sqlite3
import time
import traceback
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from email.message import EmailMessage
from email.utils import formatdate

import httpx

from gusteau.config import PlanStyle, Settings
from gusteau.llm import ChatModel, LLMError, LoggedModel
from gusteau.mail import MailError, Sender, plan_message
from gusteau.offers import Chain, OfferSourceError
from gusteau.offers.http import make_client
from gusteau.offers.repository import current_offers, save_offers
from gusteau.offers.service import fetch_coop, now
from gusteau.pantry import list_pantry
from gusteau.planner import Catalogue, PlanContext, SavedPlan, load_plan, recent_dishes, save_plan
from gusteau.planner.agent import PlanError, default_start, used_offers
from gusteau.planner.styles import make_plan_in_style
from gusteau.preferences import Preferences, Weekday, load_preferences

type Report = Callable[[str], None]

RETRY_AFTER_SECONDS = 3600
EXPECTED_ERRORS = (OfferSourceError, httpx.HTTPError, LLMError, PlanError, MailError)
"""Failures that are worth another try: a service down, a model that did not finish."""


class NoOffersError(PlanError):
    """There is nothing to plan from."""


def week_start(today: date, preferences: Preferences) -> date:
    """Today if it is a batch-cooking (and shopping) day, else the next one."""
    if list(Weekday)[today.weekday()] in preferences.cooking_days:
        return today
    return default_start(today, preferences)


def plan_week(
    conn: sqlite3.Connection,
    make_model: Callable[[], ChatModel],
    start: date,
    report: Report,
    style: PlanStyle | None = None,
) -> tuple[int, SavedPlan]:
    """Plan the week from ``start`` with the saved offers, preferences and pantry; save it.

    The model is made only once there is something to plan from. Without a ``style``, it is
    asked in the way that suits it.
    """
    preferences = load_preferences(conn)
    catalogue = Catalogue.build(current_offers(conn, on=start), start, preferences)
    if not catalogue:
        raise NoOffersError(
            f"no usable offers for {start}. Fetch them first: `gusteau offers fetch` "
            "(and, if you like, `gusteau offers import ica FILE`)."
        )
    context = PlanContext(start, preferences, catalogue, tuple(list_pantry(conn)))
    report(f"Planning {start} to {start + timedelta(days=6)} from {len(catalogue)} offers.")
    result = make_plan_in_style(
        style,
        LoggedModel(make_model(), conn, purpose="plan"),
        context,
        recent=recent_dishes(conn, start),
        report=report,
    )
    saved = SavedPlan(
        start=start,
        source=result.source,
        plan=result.plan,
        offers=used_offers(result.plan, catalogue),
        preferences=preferences,
    )
    return save_plan(conn, saved, now()), saved


def plan_for(conn: sqlite3.Connection, start: date) -> tuple[int, SavedPlan] | None:
    """The latest plan saved for the week from ``start``, if any."""
    row = conn.execute(
        "SELECT id FROM plan WHERE start = ? ORDER BY id DESC LIMIT 1", (start.isoformat(),)
    ).fetchone()
    return load_plan(conn, row["id"]) if row else None


@dataclass
class Weekly:
    """One weekly run. ``attempt`` does the work once; ``run`` adds the retry and error mail."""

    settings: Settings
    conn: sqlite3.Connection
    make_model: Callable[[], ChatModel]
    """Called when a plan is needed, so a missing API key fails inside the run (and is mailed)."""
    sender: Sender
    today: date
    report: Report
    force: bool = False
    transport: httpx.BaseTransport | None = None
    sleep: Callable[[float], None] = time.sleep

    def _fetch_coop(self) -> None:
        ledger = self.settings.coop_ledger
        if not ledger:
            self.report("No Coop store configured (GUSTEAU_COOP_LEDGER); using saved offers.")
            return
        with make_client(self.transport) as client:
            offers = fetch_coop(client, ledger, self.settings.raw_dir)
        save_offers(self.conn, Chain.COOP, ledger, offers, fetched_at=now())
        self.report(f"Fetched {len(offers)} Coop offers.")

    def attempt(self) -> int:
        """Fetch, plan (unless the week has a plan), mail. Returns the plan's id."""
        preferences = load_preferences(self.conn)
        start = week_start(self.today, preferences)
        found = None if self.force else plan_for(self.conn, start)
        if found is None:
            self._fetch_coop()
            found = plan_week(
                self.conn, self.make_model, start, self.report, self.settings.plan_style
            )
            self.force = False  # a retry mails this plan instead of making another
        else:
            self.report(f"Plan {found[0]} is already made for the week from {start}.")
        plan_id, saved = found
        recipient = self._recipient()
        self.sender.send(plan_message(saved, sender=self._from(), to=recipient))
        self.report(f"Sent plan {plan_id} to {recipient}.")
        return plan_id

    def run(self, attempts: int = 2, retry_after: float = RETRY_AFTER_SECONDS) -> int | None:
        """The run as the scheduler starts it. Returns the plan's id, or None if it failed."""
        for number in range(1, attempts + 1):
            try:
                return self.attempt()
            except NoOffersError as error:  # an hour will not bring offers: say so at once
                self.report(f"Not planned: {error}")
                self._mail_failure(str(error), retried=False)
                return None
            except EXPECTED_ERRORS as error:
                self.report(f"Attempt {number} of {attempts} failed: {error}")
                if number < attempts:
                    self.report(f"Trying again in {retry_after / 60:.0f} minutes.")
                    self.sleep(retry_after)
                else:
                    self._mail_failure(str(error), retried=number > 1)
            except Exception as error:  # a bug: no point in waiting, but say so by mail
                self.report(traceback.format_exc())
                self._mail_failure(f"{type(error).__name__}: {error}", retried=False)
                return None
        return None

    def _recipient(self) -> str:
        if not self.settings.mail_to:
            raise MailError("no recipient: set GUSTEAU_MAIL_TO in .env.")
        return self.settings.mail_to

    def _from(self) -> str:
        return self.settings.mail_from or self.settings.smtp_user or "gusteau@localhost"

    def _mail_failure(self, problem: str, *, retried: bool) -> None:
        try:
            message = failure_message(
                problem, sender=self._from(), to=self._recipient(), retried=retried
            )
            self.sender.send(message)
            self.report("The error was sent by mail.")
        except MailError as error:
            self.report(f"The error could not be mailed either: {error}")


def failure_message(problem: str, *, sender: str, to: str, retried: bool) -> EmailMessage:
    """A short mail saying the week's plan did not come, why, and how to try again."""
    message = EmailMessage()
    message["Subject"] = "Gusteau: veckans plan blev inte av"
    message["From"] = f"Gusteau <{sender}>"
    message["To"] = to
    message["Date"] = formatdate(localtime=True)
    again = ", inte ens efter ett nytt försök" if retried else ""
    message.set_content(
        f"Gusteau kunde inte göra veckans plan{again}.\n\n"
        f"Felet:\n{problem}\n\n"
        "Försök igen för hand när felet är åtgärdat:\n\n"
        "    docker compose run --rm weekly    (med Docker)\n"
        "    uv run gusteau weekly             (utan Docker)\n\n"
        "En plan som redan hunnit sparas mejlas då utan att göras om.\n"
    )
    return message
