import json
import sqlite3
from collections.abc import Callable, Iterator
from datetime import UTC, date, datetime
from email.message import EmailMessage
from pathlib import Path

import httpx
import pytest
from planning import OFFERS, START, valid_plan
from typer.testing import CliRunner

from gusteau import db
from gusteau.cli import app
from gusteau.config import Settings
from gusteau.llm import ChatModel, FakeModel, LLMError
from gusteau.mail import FakeSender, MailError
from gusteau.offers import Chain, coop
from gusteau.offers.repository import save_offers
from gusteau.pantry import add_to_pantry
from gusteau.preferences import Preferences, Weekday
from gusteau.weekly import Weekly, week_start

NOW = datetime(2026, 12, 19, 12, tzinfo=UTC)
SUBJECT = "Veckomeny 20 december till 26 december 2026"


def a_model() -> FakeModel:
    return FakeModel([FakeModel.calls(("submit_plan", valid_plan().model_dump(mode="json")))])


def failing_model() -> ChatModel:
    raise LLMError("the API is busy")


class Models:
    """A ``make_model`` that hands out the given models (or failures) in turn."""

    def __init__(self, *makers: Callable[[], ChatModel]) -> None:
        self.makers = list(makers)
        self.calls = 0

    def __call__(self) -> ChatModel:
        self.calls += 1
        return self.makers.pop(0)()


class FlakySender(FakeSender):
    """Refuses the first message, then sends."""

    def send(self, message: EmailMessage) -> None:
        if not getattr(self, "refused", False):
            self.refused = True
            raise MailError("the mail server is down")
        super().send(message)


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    conn = db.connect(tmp_path / "gusteau.db")
    for chain in Chain:
        save_offers(conn, chain, "test", [o for o in OFFERS if o.chain is chain], NOW)
    add_to_pantry(conn, ["Havregryn", "Salt"])
    yield conn
    conn.close()


def settings(tmp_path: Path, **changes: object) -> Settings:
    values: dict[str, object] = {
        "data_dir": tmp_path / "data",
        "coop_ledger": None,
        "smtp_user": "gusteau@example.com",
        "mail_to": "me@example.com",
    } | changes
    return Settings.model_validate(values)


def weekly(
    tmp_path: Path,
    conn: sqlite3.Connection,
    make_model: Callable[[], ChatModel],
    sender: FakeSender | None = None,
    **changes: object,
) -> tuple[Weekly, list[str], list[float]]:
    lines: list[str] = []
    sleeps: list[float] = []
    run = Weekly(
        settings(tmp_path, **changes),
        conn,
        make_model=make_model,
        sender=sender or FakeSender(),
        today=START,
        report=lines.append,
        sleep=sleeps.append,
    )
    return run, lines, sleeps


def sent(run: Weekly) -> list[EmailMessage]:
    assert isinstance(run.sender, FakeSender)
    return run.sender.sent


def test_the_week_starts_on_the_cooking_day() -> None:
    preferences = Preferences(cooking_days=[Weekday.SUNDAY, Weekday.WEDNESDAY])
    assert week_start(date(2026, 12, 20), preferences) == date(2026, 12, 20)  # a Sunday
    assert week_start(date(2026, 12, 21), preferences) == date(2026, 12, 23)


def test_the_week_is_planned_and_mailed(tmp_path: Path, conn: sqlite3.Connection) -> None:
    run, lines, sleeps = weekly(tmp_path, conn, Models(a_model))
    assert run.run() == 1
    [message] = sent(run)
    assert message["Subject"] == SUBJECT
    assert message["To"] == "me@example.com"
    assert "No Coop store configured (GUSTEAU_COOP_LEDGER); using saved offers." in lines
    assert lines[-1] == "Sent plan 1 to me@example.com."
    assert sleeps == []


def test_coop_offers_are_fetched_first(
    tmp_path: Path, conn: sqlite3.Connection, coop_json_text: str
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if str(request.url) == coop.KEY_PAGE_URL:
            return httpx.Response(200, text='{"dkeKey":"public-key"}')
        return httpx.Response(200, json=json.loads(coop_json_text))

    run, lines, _ = weekly(tmp_path, conn, Models(a_model), coop_ledger="123456")
    run.transport = httpx.MockTransport(handler)
    assert run.run() == 1
    assert "Fetched 5 Coop offers." in lines


def test_a_plan_made_for_the_week_is_mailed_again(tmp_path: Path, conn: sqlite3.Connection) -> None:
    weekly(tmp_path, conn, Models(a_model))[0].run()
    models = Models()
    run, lines, _ = weekly(tmp_path, conn, models)
    assert run.run() == 1
    assert models.calls == 0
    assert "Plan 1 is already made for the week from 2026-12-20." in lines
    assert [m["Subject"] for m in sent(run)] == [SUBJECT]


def test_force_plans_the_week_again(tmp_path: Path, conn: sqlite3.Connection) -> None:
    weekly(tmp_path, conn, Models(a_model))[0].run()
    run, _, _ = weekly(tmp_path, conn, Models(a_model))
    run.force = True
    assert run.run() == 2


def test_a_failed_attempt_is_tried_again(tmp_path: Path, conn: sqlite3.Connection) -> None:
    run, lines, sleeps = weekly(tmp_path, conn, Models(failing_model, a_model))
    assert run.run(retry_after=60) == 1
    assert sleeps == [60]
    assert "Attempt 1 of 2 failed: the API is busy" in lines
    assert [m["Subject"] for m in sent(run)] == [SUBJECT]


def test_a_retry_after_a_failed_mail_does_not_plan_again(
    tmp_path: Path, conn: sqlite3.Connection
) -> None:
    models = Models(a_model)
    run, lines, sleeps = weekly(tmp_path, conn, models, sender=FlakySender())
    run.force = True
    assert run.run() == 1
    assert models.calls == 1
    assert sleeps == [3600]
    assert "Plan 1 is already made for the week from 2026-12-20." in lines
    assert [m["Subject"] for m in sent(run)] == [SUBJECT]


def test_the_error_is_mailed_when_both_attempts_fail(
    tmp_path: Path, conn: sqlite3.Connection
) -> None:
    run, lines, sleeps = weekly(tmp_path, conn, Models(failing_model, failing_model))
    assert run.run() is None
    assert sleeps == [3600]
    [message] = sent(run)
    assert message["Subject"] == "Gusteau: veckans plan blev inte av"
    body = message.get_content()
    assert "the API is busy" in body
    assert "uv run gusteau weekly" in body
    assert "inte ens efter ett nytt försök" in body
    assert lines[-1] == "The error was sent by mail."


def test_no_offers_is_mailed_at_once(tmp_path: Path) -> None:
    empty = db.connect(tmp_path / "empty.db")
    run, _, sleeps = weekly(tmp_path, empty, Models())
    assert run.run() is None
    assert sleeps == []  # waiting will not bring offers
    body = sent(run)[0].get_content()
    assert "no usable offers for 2026-12-20" in body
    assert "inte ens efter ett nytt försök" not in body
    empty.close()


def test_a_bug_is_mailed_at_once(tmp_path: Path, conn: sqlite3.Connection) -> None:
    def broken() -> ChatModel:
        raise ValueError("a bug")

    run, _, sleeps = weekly(tmp_path, conn, Models(broken))
    assert run.run() is None
    assert sleeps == []
    assert "ValueError: a bug" in sent(run)[0].get_content()


def test_an_unmailable_error_is_still_reported(tmp_path: Path, conn: sqlite3.Connection) -> None:
    run, lines, _ = weekly(tmp_path, conn, Models(failing_model), mail_to=None)
    assert run.run(attempts=1) is None
    assert lines[-1].startswith("The error could not be mailed either: no recipient")


# --- The command ------------------------------------------------------------------------

runner = CliRunner()


@pytest.fixture
def configured(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, conn: sqlite3.Connection
) -> FakeSender:
    monkeypatch.chdir(tmp_path)  # no .env
    monkeypatch.setenv("GUSTEAU_DATA_DIR", str(tmp_path))  # the conn fixture's database
    monkeypatch.setenv("GUSTEAU_SMTP_USER", "gusteau@example.com")
    monkeypatch.setenv("GUSTEAU_SMTP_PASSWORD", "app password")
    monkeypatch.setenv("GUSTEAU_MAIL_TO", "me@example.com")
    monkeypatch.delenv("GUSTEAU_COOP_LEDGER", raising=False)

    class Today(date):
        @classmethod
        def today(cls) -> Today:
            return cls(START.year, START.month, START.day)

    sender = FakeSender()
    monkeypatch.setattr("gusteau.cli.date", Today)

    def make_sender(_: Settings) -> FakeSender:
        return sender

    monkeypatch.setattr("gusteau.cli.make_sender", make_sender)
    return sender


def test_weekly_command(configured: FakeSender, monkeypatch: pytest.MonkeyPatch) -> None:
    def make_model(_: Settings) -> ChatModel:
        return a_model()

    monkeypatch.setattr("gusteau.cli.make_model", make_model)
    result = runner.invoke(app, ["weekly"])
    assert result.exit_code == 0, result.output
    assert "Sent plan 1 to me@example.com." in result.stderr
    assert [m["Subject"] for m in configured.sent] == [SUBJECT]


def test_weekly_command_fails_after_the_error_mail(
    configured: FakeSender, monkeypatch: pytest.MonkeyPatch
) -> None:
    def no_key(_: Settings) -> ChatModel:
        raise LLMError("no API key")

    monkeypatch.setattr("gusteau.cli.make_model", no_key)
    result = runner.invoke(app, ["weekly", "--retry-after", "0"])
    assert result.exit_code == 1
    assert "Attempt 2 of 2 failed: no API key" in result.stderr
    assert [m["Subject"] for m in configured.sent] == ["Gusteau: veckans plan blev inte av"]


def test_weekly_command_needs_mail_set_up(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GUSTEAU_DATA_DIR", str(tmp_path))
    for name in ("SMTP_USER", "SMTP_PASSWORD", "MAIL_TO"):
        monkeypatch.delenv(f"GUSTEAU_{name}", raising=False)
    result = runner.invoke(app, ["weekly"])
    assert result.exit_code == 1
    assert "Not run: email is not set up" in result.stderr
