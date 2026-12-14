"""How a message actually reaches a person.

The one place in the codebase that knows what a Telegram chat id or an SMTP server is.
Everything above this line — the notification engine, the invitation workflow — deals in
a :class:`Message` addressed to a :class:`~core.models.Person` and never names a provider.
That is what makes ADR-0002's "swap the chat provider cheaply" promise true rather than
aspirational: adding WhatsApp means writing one more file in this package and adding its
name to ``ORDER``.

Delivery tries each channel the person can be reached on, in order, and stops at the
first success. A teacher with Telegram connected gets Telegram; the same message falls
back to email by itself if they have not connected, or if Telegram is down.
"""

from django.conf import settings

from core.models import Notification, Setting

from .base import Action, DailyLimitReached, DeliveryFailed, Message, Undeliverable
from .email import EmailChannel
from .telegram import TelegramChannel
from .whatsapp import WhatsAppChannel

CHANNELS = {
    Notification.Channel.EMAIL: EmailChannel(),
    Notification.Channel.TELEGRAM: TelegramChannel(),
    Notification.Channel.WHATSAPP: WhatsAppChannel(),
}

# Chat first, email as the guaranteed baseline. Editable in the admin without a deploy;
# a region that has not rolled out the bot yet can simply put email first.
DEFAULT_ORDER = "telegram,email"

__all__ = [
    "Action",
    "Message",
    "Undeliverable",
    "DeliveryFailed",
    "DailyLimitReached",
    "CHANNELS",
    "channel_order",
    "telegram_on",
    "reachable_on",
    "deliver",
    "deliver_tracked",
    "update_sent",
]


def channel_order():
    raw = Setting.get("channel-order", DEFAULT_ORDER) or DEFAULT_ORDER
    names = [name.strip() for name in raw.split(",") if name.strip()]
    return [name for name in names if name in CHANNELS]


def telegram_on():
    """Whether Telegram is in use: a bot is set up and it is in the channel order.

    On hold since 14 Dec 2026 (channel order "email"): the app and email carry
    everything, and screens hide the Telegram buttons and wording.
    """
    from .telegram import is_configured

    return "telegram" in channel_order() and is_configured()


def reachable_on(person):
    """Which channels could carry a message to this person right now, in order."""
    return [name for name in channel_order() if CHANNELS[name].address_for(person)]


def deliver_tracked(message, person, order=None):
    """Send ``message`` to ``person``, saying where it went and how to find it again.

    Returns ``(channel name, reference)``. The reference is the provider's own id for
    what was sent — Telegram's message id, empty from channels that have no such thing —
    and it is what lets the program brief keep an already-sent card up to date.

    Raises :class:`Undeliverable` if every channel refused, with all the reasons — a
    message nobody could deliver must never look like one nobody tried to. If at least
    one channel had an address and broke while sending, it is :class:`DeliveryFailed`,
    which is worth trying again later. If the only thing in the way was today's email
    limit, it is :class:`DailyLimitReached`, which waits for tomorrow.

    ``message`` may also be a function of the channel's name, for a message whose words
    differ by channel — a short Telegram version beside a fuller email.
    """
    problems = []
    broke = held = False
    for name in order or channel_order():
        channel = CHANNELS[name]
        address = channel.address_for(person)
        if not address:
            problems.append(f"{name}: no address on file")
            continue
        try:
            reference = channel.send(message(name) if callable(message) else message, address)
            return name, str(reference or "")
        except DailyLimitReached as exc:
            held = True
            problems.append(f"{name}: {exc}")
        except Exception as exc:  # noqa: BLE001 — the reason is reported, not swallowed
            broke = True
            problems.append(f"{name}: {exc}")
    reason = "; ".join(problems) or "no channels configured"
    if broke:
        raise DeliveryFailed(reason)
    if held:
        raise DailyLimitReached(reason)
    raise Undeliverable(reason)


def deliver(message, person, order=None):
    """Send ``message`` to ``person``. Returns the channel that took it."""
    name, _reference = deliver_tracked(message, person, order=order)
    return name


def update_sent(channel_name, message, address, reference):
    """Rewrite something already delivered. Returns whether the copy actually changed.

    Quietly does nothing on a channel that cannot rewrite what it has sent, so callers
    can ask unconditionally and let the channel layer keep the difference to itself.
    """
    channel = CHANNELS.get(channel_name)
    if not channel or not channel.can_update_sent_messages:
        return False
    return bool(channel.update(message, address, reference))


def site_url(path=""):
    """Absolute URL for links that leave the app — email bodies, chat buttons."""
    base = (getattr(settings, "SITE_BASE_URL", "") or "").rstrip("/")
    return f"{base}{path}" if base else path
