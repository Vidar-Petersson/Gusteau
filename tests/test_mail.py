"""Composing and sending the plan by email, with SMTP replaced: no network."""

import smtplib
from datetime import datetime
from email import message_from_bytes, policy
from email.message import EmailMessage
from pathlib import Path
from typing import Any, ClassVar, Self

import pytest
from planning import START, catalogue, valid_plan
from typer.testing import CliRunner

from gusteau import db
from gusteau.cli import app
from gusteau.config import Settings
from gusteau.mail import FakeSender, MailError, SmtpSender, make_sender, plan_message
from gusteau.mail.compose import plan_html
from gusteau.planner import SavedPlan, save_plan
from gusteau.planner.agent import used_offers
from gusteau.planner.render import render_plan
from gusteau.preferences import Preferences

runner = CliRunner()


def a_plan(summary: str = "En enkel vecka.") -> SavedPlan:
    cat = catalogue()
    plan = valid_plan(cat).model_copy(update={"summary": summary})
    return SavedPlan(
        start=START,
        source="fake:scripted",
        plan=plan,
        offers=used_offers(plan, cat),
        preferences=Preferences(),
    )


def parts(message: EmailMessage) -> tuple[str, str]:
    """The plain-text and HTML bodies."""
    text = message.get_body(("plain",))
    html = message.get_body(("html",))
    assert isinstance(text, EmailMessage) and isinstance(html, EmailMessage)
    return text.get_content(), html.get_content()


# --- composing -------------------------------------------------------------------------


def test_the_message_has_the_plan_as_text_and_html() -> None:
    message = plan_message(a_plan(), sender="gusteau@example.com", to="me@example.com")
    assert message["Subject"] == "Veckomeny 20 december till 26 december 2026"
    assert message["From"] == "Gusteau <gusteau@example.com>"
    assert message["To"] == "me@example.com"
    assert message["Message-ID"].endswith("@example.com>")
    assert message.get_content_type() == "multipart/alternative"
    text, html = parts(message)
    assert text == render_plan(a_plan())
    assert "Kycklingfilé, ca 900 g: 1 förp (89,90 kr/kg) = ca 80,91 kr" in html
    assert "Summa Coop: 135,91 kr" in html


def test_the_message_survives_sending_as_bytes() -> None:
    sent = bytes(plan_message(a_plan(), sender="g@example.com", to="me@example.com"))
    received = message_from_bytes(sent, policy=policy.default)
    assert isinstance(received, EmailMessage)
    text, html = parts(received)
    assert "Kycklinggryta" in text
    assert "Inköpslista" in html  # å, ä and ö arrive intact


def test_the_html_escapes_what_the_model_wrote() -> None:
    html = plan_html(a_plan(summary="<script>alert(1)</script> & mer"))
    assert "<script>" not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt; &amp; mer" in html


# --- sending ---------------------------------------------------------------------------


class FakeSmtp:
    """Stands in for smtplib.SMTP_SSL and remembers what it was asked to do."""

    instances: ClassVar[list[FakeSmtp]] = []
    refuse_login: ClassVar[bool] = False

    def __init__(self, host: str, port: int, **kwargs: Any) -> None:
        self.host, self.port = host, port
        self.logins: list[tuple[str, str]] = []
        self.sent: list[EmailMessage] = []
        FakeSmtp.instances.append(self)

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        pass

    def login(self, user: str, password: str) -> None:
        if FakeSmtp.refuse_login:
            raise smtplib.SMTPAuthenticationError(535, b"Username and Password not accepted")
        self.logins.append((user, password))

    def send_message(self, message: EmailMessage) -> None:
        self.sent.append(message)


@pytest.fixture
def fake_smtp(monkeypatch: pytest.MonkeyPatch) -> type[FakeSmtp]:
    FakeSmtp.instances = []
    FakeSmtp.refuse_login = False
    monkeypatch.setattr("gusteau.mail.sender.smtplib.SMTP_SSL", FakeSmtp)
    return FakeSmtp


def test_smtp_logs_in_and_sends(fake_smtp: type[FakeSmtp]) -> None:
    message = plan_message(a_plan(), sender="g@example.com", to="me@example.com")
    SmtpSender("smtp.example.com", 465, "g@example.com", "app password").send(message)
    [smtp] = fake_smtp.instances
    assert (smtp.host, smtp.port) == ("smtp.example.com", 465)
    assert smtp.logins == [("g@example.com", "app password")]
    assert smtp.sent == [message]


def test_a_refused_login_explains_app_passwords(fake_smtp: type[FakeSmtp]) -> None:
    fake_smtp.refuse_login = True
    message = plan_message(a_plan(), sender="g@example.com", to="me@example.com")
    with pytest.raises(MailError, match="app password"):
        SmtpSender("smtp.gmail.com", 465, "g@example.com", "wrong").send(message)


def test_a_sender_needs_a_user_and_a_password(tmp_path: Path) -> None:
    with pytest.raises(MailError, match="GUSTEAU_SMTP_USER and GUSTEAU_SMTP_PASSWORD"):
        make_sender(Settings(data_dir=tmp_path, smtp_user=None, smtp_password=None))
    sender = make_sender(
        Settings(data_dir=tmp_path, smtp_user="g@example.com", smtp_password="secret")  # pyright: ignore[reportArgumentType]
    )
    assert (sender.host, sender.port, sender.user) == ("smtp.gmail.com", 465, "g@example.com")


def test_the_fake_sender_keeps_messages() -> None:
    fake = FakeSender()
    message = plan_message(a_plan(), sender="g@example.com", to="me@example.com")
    fake.send(message)
    assert fake.sent == [message]


# --- command line ----------------------------------------------------------------------


@pytest.fixture
def configured(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """A data directory with one saved plan, and mail settings in the environment."""
    monkeypatch.chdir(tmp_path)  # no stray .env
    monkeypatch.setenv("GUSTEAU_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("GUSTEAU_SMTP_USER", "gusteau@example.com")
    monkeypatch.setenv("GUSTEAU_SMTP_PASSWORD", "app password")
    monkeypatch.setenv("GUSTEAU_MAIL_TO", "me@example.com")
    conn = db.connect(tmp_path / "data" / "gusteau.db")
    save_plan(conn, a_plan(), now=datetime(2026, 12, 19))
    conn.close()
    return tmp_path


def test_plan_email_sends_the_latest_plan(configured: Path, fake_smtp: type[FakeSmtp]) -> None:
    result = runner.invoke(app, ["plan", "email"])
    assert result.exit_code == 0, result.output
    assert "Sent plan 1 to me@example.com." in result.stdout
    [smtp] = fake_smtp.instances
    [message] = smtp.sent
    assert message["To"] == "me@example.com"
    assert message["From"] == "Gusteau <gusteau@example.com>"


def test_plan_email_can_go_elsewhere(configured: Path, fake_smtp: type[FakeSmtp]) -> None:
    result = runner.invoke(app, ["plan", "email", "1", "--to", "other@example.com"])
    assert result.exit_code == 0, result.output
    assert fake_smtp.instances[0].sent[0]["To"] == "other@example.com"


def test_plan_email_saves_instead_of_sending(configured: Path, fake_smtp: type[FakeSmtp]) -> None:
    target = configured / "plan.eml"
    result = runner.invoke(app, ["plan", "email", "--save", str(target)])
    assert result.exit_code == 0, result.output
    assert fake_smtp.instances == []
    received = message_from_bytes(target.read_bytes(), policy=policy.default)
    assert received["Subject"] == "Veckomeny 20 december till 26 december 2026"
    assert received["To"] == "me@example.com"


def test_a_saved_draft_without_recipient_has_none(
    configured: Path, fake_smtp: type[FakeSmtp], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("GUSTEAU_MAIL_TO")
    target = configured / "plan.eml"
    result = runner.invoke(app, ["plan", "email", "--save", str(target)])
    assert result.exit_code == 0, result.output
    received = message_from_bytes(target.read_bytes(), policy=policy.default)
    assert "To" not in received


def test_plan_email_reports_failures(
    configured: Path, fake_smtp: type[FakeSmtp], monkeypatch: pytest.MonkeyPatch
) -> None:
    result = runner.invoke(app, ["plan", "email", "7"])
    assert result.exit_code == 1
    assert "No such plan." in result.stderr

    fake_smtp.refuse_login = True
    result = runner.invoke(app, ["plan", "email"])
    assert result.exit_code == 1
    assert "Not sent:" in result.stderr

    monkeypatch.delenv("GUSTEAU_MAIL_TO")
    result = runner.invoke(app, ["plan", "email"])
    assert result.exit_code == 1
    assert "GUSTEAU_MAIL_TO" in result.stderr
