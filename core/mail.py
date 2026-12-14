"""Laptop email: real emails, but only ever to one inbox.

On the laptop (``DEBUG=True``) the database holds real people, and a test of a button
must never email a real teacher. With this backend every email goes to one address
instead — ``LAPTOP_EMAIL_TO`` in ``.env``, or the mail account's own inbox when that is
not set. The subject says who it was really for, so it can still be checked.

The server (``DEBUG=False``) never uses this: there, email goes to the people it is for.
"""

from django.conf import settings
from django.core.mail.backends.smtp import EmailBackend


def laptop_inbox():
    return getattr(settings, "LAPTOP_EMAIL_TO", "") or getattr(settings, "EMAIL_HOST_USER", "")


class LaptopRedirectBackend(EmailBackend):
    """SMTP, with every recipient swapped for the one laptop inbox."""

    def send_messages(self, email_messages):
        inbox = laptop_inbox()
        if not inbox:
            return 0  # nowhere safe to send it: send nothing rather than to real people
        for message in email_messages:
            meant_for = ", ".join(message.to + message.cc + message.bcc)
            message.subject = f"[laptop test, for {meant_for}] {message.subject}"
            message.to, message.cc, message.bcc = [inbox], [], []
            message.reply_to = []
        return super().send_messages(email_messages)
