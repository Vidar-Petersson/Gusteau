"""Who sends the mail: SMTP for real, a fake that keeps the messages for tests.

The rest of Gusteau only sees ``Sender``, so another way of sending (an API, a local mail
server) would be one new class, nothing else.
"""

import smtplib
import ssl
from email.message import EmailMessage
from typing import Protocol

from gusteau.config import Settings

TIMEOUT_SECONDS = 30


class MailError(Exception):
    """Mail could not be sent. The message is for people."""


class Sender(Protocol):
    def send(self, message: EmailMessage) -> None: ...


class SmtpSender:
    """Sends through an SMTP server over TLS, logging in with a user name and password."""

    def __init__(self, host: str, port: int, user: str, password: str) -> None:
        self.host, self.port, self.user, self._password = host, port, user, password

    def send(self, message: EmailMessage) -> None:
        try:
            with smtplib.SMTP_SSL(
                self.host, self.port, timeout=TIMEOUT_SECONDS, context=ssl.create_default_context()
            ) as smtp:
                smtp.login(self.user, self._password)
                smtp.send_message(message)
        except smtplib.SMTPAuthenticationError as error:
            raise MailError(
                f"{self.host} refused the login for {self.user}. For Gmail, use an app "
                "password, not the account's own password."
            ) from error
        except (smtplib.SMTPException, OSError) as error:
            raise MailError(f"sending through {self.host}:{self.port} failed: {error}") from error


class FakeSender:
    """Keeps every message instead of sending it."""

    def __init__(self) -> None:
        self.sent: list[EmailMessage] = []

    def send(self, message: EmailMessage) -> None:
        self.sent.append(message)


def make_sender(settings: Settings) -> SmtpSender:
    """The configured SMTP sender, or MailError naming what is missing."""
    missing = [
        name
        for name, value in [
            ("GUSTEAU_SMTP_USER", settings.smtp_user),
            ("GUSTEAU_SMTP_PASSWORD", settings.smtp_password),
        ]
        if not value
    ]
    if missing or settings.smtp_user is None or settings.smtp_password is None:
        raise MailError(f"email is not set up: set {' and '.join(missing)} in .env.")
    return SmtpSender(
        settings.smtp_host,
        settings.smtp_port,
        settings.smtp_user,
        settings.smtp_password.get_secret_value(),
    )
