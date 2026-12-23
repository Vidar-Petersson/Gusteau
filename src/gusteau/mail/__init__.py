"""Sending the plan by email: compose the message, then hand it to a ``Sender``.

Named ``mail`` rather than ``email`` so it never shadows the standard library's ``email``
package, which it uses.
"""

from gusteau.mail.compose import plan_message
from gusteau.mail.sender import FakeSender, MailError, Sender, SmtpSender, make_sender

__all__ = ["FakeSender", "MailError", "Sender", "SmtpSender", "make_sender", "plan_message"]
