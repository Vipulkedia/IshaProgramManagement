"""Email — the guaranteed baseline channel.

Every person with an address can be reached this way regardless of what they have or
have not connected, which is why it sits last in the order and why nothing else is
allowed to be the only way to contact somebody.
"""

from django.conf import settings
from django.core.mail import send_mail

from .base import BaseChannel


class EmailChannel(BaseChannel):
    name = "email"

    def address_for(self, person):
        return person.email or ""

    def send(self, message, address):
        send_mail(
            subject=message.subject or "Isha Delhi/UP programs",
            message=message.as_text(),
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[address],
            fail_silently=False,
        )
        # Nothing to hand back: a sent email cannot be pointed at again, let alone edited.
        return ""
