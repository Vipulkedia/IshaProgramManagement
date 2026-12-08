"""Email — the guaranteed baseline channel.

Every person with an address can be reached this way regardless of what they have or
have not connected, which is why it sits last in the order and why nothing else is
allowed to be the only way to contact somebody.

The mail account allows only so many emails a day (Gmail: about 500, Google Workspace:
about 2,000). The ``daily-email-cap`` setting is that number, kept a little under the
real one. Once it is reached, email stops until tomorrow; the last tenth of it is kept
for urgent messages, so a sign-in link still goes after a busy morning of reminders.
"""

from django.conf import settings
from django.core.mail import send_mail
from django.utils import timezone

from .base import BaseChannel, DailyLimitReached

DEFAULT_DAILY_CAP = 450


def daily_cap():
    """Today's email limit. 0 means no limit."""
    from core.models import Setting

    return Setting.get_int("daily-email-cap", DEFAULT_DAILY_CAP)


def room_today(urgent=False):
    """Whether one more email may go today. Urgent messages may use the kept-back tenth."""
    from core.models import DailyTally

    cap = daily_cap()
    if cap <= 0:
        return True
    allowed = cap if urgent else cap - cap // 10
    return DailyTally.total(DailyTally.EMAILS, timezone.localdate()) < allowed


class EmailChannel(BaseChannel):
    name = "email"

    def address_for(self, person):
        return person.email or ""

    def send(self, message, address):
        from core.models import DailyTally

        if not room_today(getattr(message, "urgent", False)):
            raise DailyLimitReached(f"today's email limit ({daily_cap()}) is used up")
        send_mail(
            subject=message.subject or "Isha programs",
            message=message.as_text(),
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[address],
            fail_silently=False,
        )
        DailyTally.add(DailyTally.EMAILS, timezone.localdate())
        # Nothing to hand back: a sent email cannot be pointed at again, let alone edited.
        return ""
