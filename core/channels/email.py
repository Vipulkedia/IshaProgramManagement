"""Email — the guaranteed baseline channel.

Every person with an address can be reached this way regardless of what they have or
have not connected, which is why it sits last in the order and why nothing else is
allowed to be the only way to contact somebody.

The mail account allows only so many emails a day (Gmail: about 500, Google Workspace:
about 2,000). The ``daily-email-cap`` setting is that number, kept a little under the
real one. It is counted over the last 24 hours, as Gmail does. Once it is reached, email
waits until enough of the last day's emails are more than 24 hours old; the last tenth
is kept for urgent messages, so a sign-in link still goes after a busy morning.
"""

import threading
from contextlib import contextmanager
from datetime import timedelta

from django.conf import settings
from django.core.mail import get_connection, send_mail
from django.utils import timezone

from .base import BaseChannel, DailyLimitReached

DEFAULT_DAILY_CAP = 450

_shared = threading.local()


@contextmanager
def one_connection():
    """Send every email inside this block over one connection to the mail server.

    Signing in to the mail server once per email is slow, and some providers treat a
    burst of sign-ins as suspicious. A sending run opens one connection here and the
    emails share it. Outside the block each email opens its own, as before.
    """
    connection = get_connection(fail_silently=False)
    _shared.connection = connection
    try:
        yield connection
    finally:
        _shared.connection = None
        try:
            connection.close()
        except Exception:  # noqa: BLE001 — closing a dead connection must not hide the run's result
            pass


def daily_cap():
    """Today's email limit. 0 means no limit."""
    from core.models import Setting

    return Setting.get_int("daily-email-cap", DEFAULT_DAILY_CAP)


def hour_key(hour):
    return f"emails@{hour:02d}"


def sent_last_day(now=None):
    """Emails sent in the last 24 hours, by the hour — the way Gmail counts its limit.

    Counting from midnight would let a full morning be followed by a full next
    morning inside one 24 hours, and Gmail would refuse the second half.
    """
    from core.models import DailyTally

    now = timezone.localtime(now)
    today, yesterday = now.date(), now.date() - timedelta(days=1)
    total = 0
    for row in DailyTally.objects.filter(day__in=[today, yesterday], what__startswith="emails@"):
        hour = int(row.what.split("@")[1])
        if (row.day == today and hour <= now.hour) or (row.day == yesterday and hour > now.hour):
            total += row.count
    return total


def room_today(urgent=False):
    """Whether one more email may go now. Urgent messages may use the kept-back tenth."""
    cap = daily_cap()
    if cap <= 0:
        return True
    allowed = cap if urgent else cap - cap // 10
    return sent_last_day() < allowed


class EmailChannel(BaseChannel):
    name = "email"

    def address_for(self, person):
        return person.email or ""

    def send(self, message, address):
        from core.models import DailyTally

        if not room_today(getattr(message, "urgent", False)):
            raise DailyLimitReached(f"today's email limit ({daily_cap()}) is used up")
        connection = getattr(_shared, "connection", None)
        try:
            send_mail(
                subject=message.subject or "Isha programs",
                message=message.as_text(),
                from_email=settings.DEFAULT_FROM_EMAIL,
                recipient_list=[address],
                fail_silently=False,
                connection=connection,
            )
        except Exception:
            # A shared connection that broke must not break every email after it: close
            # it, and the next email opens a fresh one.
            if connection is not None:
                try:
                    connection.close()
                except Exception:  # noqa: BLE001
                    pass
            raise
        now = timezone.localtime()
        DailyTally.add(DailyTally.EMAILS, now.date())
        DailyTally.add(hour_key(now.hour), now.date())
        # Nothing to hand back: a sent email cannot be pointed at again, let alone edited.
        return ""
