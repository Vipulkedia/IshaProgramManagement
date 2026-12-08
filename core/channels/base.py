"""What every channel must look like from the outside.

A :class:`Message` is deliberately poorer than any one provider allows. It carries plain
text and a short list of actions, because that is the largest set of features *all* of
email, Telegram and WhatsApp can honour. Each channel renders the actions in its own
idiom — email spells the links out, Telegram turns them into buttons — and none of that
choice leaks upwards.
"""

from dataclasses import dataclass, field


class Undeliverable(Exception):
    """No channel could carry the message. Carries every channel's reason."""


class DeliveryFailed(Undeliverable):
    """A channel that could reach the person was tried, and the send broke.

    Not the same as having no address: a mail server that is down, a daily quota used
    up or a network hiccup will very likely work later, so the sender tries again
    rather than writing the message off as unreachable.
    """


class DailyLimitReached(DeliveryFailed):
    """Today's email limit is used up. Not broken: it will go tomorrow.

    The mail account allows only so many emails a day. Past that the provider refuses
    them anyway, so the app stops first and keeps the rest for the next day.
    """


@dataclass(frozen=True)
class Action:
    """Something the recipient can do about the message.

    ``url`` works everywhere and is the fallback. ``callback`` is a chat-only shortcut
    that answers inside the conversation without opening a browser; channels that have
    no such concept ignore it and use the URL.
    """

    label: str
    url: str = ""
    callback: str = ""


@dataclass
class Message:
    subject: str = ""
    body: str = ""
    actions: list = field(default_factory=list)
    #: Sign-in links, invitations and the like: they may use the part of the day's
    #: email limit that is kept back for them.
    urgent: bool = False

    def as_text(self):
        """The whole message as plain text, links written out — the email form."""
        parts = [self.body.strip()]
        links = [f"{action.label}: {action.url}" for action in self.actions if action.url]
        if links:
            parts.append("\n".join(links))
        return "\n\n".join(part for part in parts if part)


class BaseChannel:
    name = ""

    #: Whether a message already delivered can later be rewritten in place. True only of
    #: Telegram among the three: email has no such notion at all, and WhatsApp's Cloud
    #: API offers no edit call. The program brief uses this to decide between keeping one
    #: card current and posting a fresh note when something changes — a real difference
    #: in what a provider can do, declared here rather than guessed at by callers.
    can_update_sent_messages = False

    def address_for(self, person):
        """Where this channel would send to, or an empty value if it cannot reach them."""
        raise NotImplementedError

    def send(self, message, address):
        """Deliver, or raise. Returning normally means it went.

        Returns the provider's own reference for what was sent, where there is one, so
        it can be brought up to date later. Channels with nothing to return give ``""``.
        """
        raise NotImplementedError

    def update(self, message, address, reference):
        """Rewrite something already sent. Only ever called when the flag above is set."""
        raise NotImplementedError
