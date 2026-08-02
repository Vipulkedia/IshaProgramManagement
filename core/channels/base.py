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

    def as_text(self):
        """The whole message as plain text, links written out — the email form."""
        parts = [self.body.strip()]
        links = [f"{action.label}: {action.url}" for action in self.actions if action.url]
        if links:
            parts.append("\n".join(links))
        return "\n\n".join(part for part in parts if part)


class BaseChannel:
    name = ""

    def address_for(self, person):
        """Where this channel would send to, or an empty value if it cannot reach them."""
        raise NotImplementedError

    def send(self, message, address):
        """Deliver, or raise. Returning normally means it went."""
        raise NotImplementedError
