"""Telegram — the chat channel, and the only file that speaks the Bot API.

Written directly against Telegram's HTTPS/JSON interface rather than through a bot
framework. The whole surface we need is five calls, all of them a POST with a JSON body;
a framework would add an async event loop that Django's synchronous ORM cannot use
without ceremony, in exchange for nothing we want. Keeping it plain also keeps it
readable to whoever maintains this next.

A bot cannot open a conversation. It may only reply to someone who has messaged it
first, which is why :class:`~core.models.ChatAccount` exists and why ``address_for``
returns nothing until the person has pressed Start.
"""

import json
import logging
import time

import requests
from django.conf import settings

from core.models import ChatAccount

from .base import BaseChannel

logger = logging.getLogger(__name__)

API_ROOT = "https://api.telegram.org"
TIMEOUT_SECONDS = 20

# Telegram rejects anything longer. Splitting mid-message would be worse than a clean
# truncation for the kinds of message this system sends, which are all short by design.
MAX_TEXT = 4000


class TelegramError(RuntimeError):
    """A Bot API call that did not succeed.

    ``code`` is Telegram's error code where it gave one: 403 means the person blocked the
    bot or closed their account, 429 means slow down, for ``retry_after`` seconds.
    """

    def __init__(self, message, code=None, retry_after=None):
        super().__init__(message)
        self.code = code
        self.retry_after = retry_after


# How long a "slow down" is worth waiting for inside one send. Anything longer is left
# to the sender, which tries the whole message again later.
LONGEST_WAIT_SECONDS = 10


class NotConfigured(TelegramError):
    """No bot token. Every call raises this rather than failing obscurely at the API."""


def bot_token():
    return getattr(settings, "TELEGRAM_BOT_TOKEN", "") or ""


def bot_username():
    return (getattr(settings, "TELEGRAM_BOT_USERNAME", "") or "").lstrip("@")


def is_configured():
    return bool(bot_token())


def redact(text):
    """Take the bot token out of anything on its way to a log or a screen.

    The token sits in the URL of every request, and ``requests`` puts the URL into its
    exception messages. Without this, one flaky connection writes the bot's password
    into the server log — where it will sit for months, readable by anyone with log
    access, long after whoever caused it has forgotten.
    """
    token = bot_token()
    return str(text).replace(token, "<token>") if token else str(text)


def call(method, _http_timeout=TIMEOUT_SECONDS, **params):
    """One Bot API call. Raises :class:`TelegramError` on anything but success.

    Every keyword becomes a Bot API parameter, which is why how long to wait for the
    HTTP response is spelled with a leading underscore: ``getUpdates`` takes a parameter
    of its own genuinely called ``timeout``, meaning "hold the connection open this long
    waiting for a message". Two different clocks with one name collide, and did.
    Telegram never names a field with a leading underscore, so this one cannot.
    """
    if not is_configured():
        raise NotConfigured(
            "TELEGRAM_BOT_TOKEN is not set — create a bot with @BotFather and put its "
            "token in .env"
        )
    url = f"{API_ROOT}/bot{bot_token()}/{method}"
    try:
        response = requests.post(url, json=params, timeout=_http_timeout)
    except requests.RequestException as exc:
        raise TelegramError(f"could not reach Telegram: {redact(exc)}") from None

    try:
        payload = response.json()
    except ValueError as exc:
        raise TelegramError(f"Telegram returned non-JSON ({response.status_code})") from exc

    if not payload.get("ok"):
        code = payload.get("error_code", response.status_code)
        raise TelegramError(
            f"{method} failed: {payload.get('description', 'unknown error')} ({code})",
            code=code,
            retry_after=(payload.get("parameters") or {}).get("retry_after"),
        )
    return payload.get("result")


def keyboard_for(actions):
    """Actions as an inline keyboard, one button per row.

    A callback button answers inside the chat and is much the better experience, so it
    wins where an action offers both. One per row because these are decisions — accept,
    decline — and a mis-tap on a crowded row is expensive.
    """
    rows = []
    for action in actions:
        if action.callback:
            rows.append([{"text": action.label, "callback_data": action.callback[:64]}])
        elif action.url:
            rows.append([{"text": action.label, "url": action.url}])
    return {"inline_keyboard": rows} if rows else None


def send_message(chat_id, text, actions=(), reply_markup=None):
    params = {
        "chat_id": chat_id,
        "text": text[:MAX_TEXT],
        "disable_web_page_preview": True,
    }
    markup = reply_markup if reply_markup is not None else keyboard_for(actions)
    if markup:
        params["reply_markup"] = markup
    return call("sendMessage", **params)


class MessageUnchanged(TelegramError):
    """Telegram refuses an edit that would leave the message exactly as it is.

    Its own callers treat that as success — the message already says the right thing —
    so it is raised as its own type rather than lost among real failures.
    """


UNCHANGED_MARKER = "message is not modified"


def edit_message_text(chat_id, message_id, text, actions=None):
    """Replace a message's text — used after a button is pressed.

    Buttons are dropped unless ``actions`` says otherwise. That is the right default for
    an invitation: leaving a live Accept button under a message the person has already
    answered invites a second press and a confusing "that invitation is closed" reply.
    The program brief passes its actions back, because its buttons stay usable for as
    long as the program is ahead of us.
    """
    params = {
        "chat_id": chat_id,
        "message_id": message_id,
        "text": text[:MAX_TEXT],
        "disable_web_page_preview": True,
    }
    # An empty keyboard is meaningful — it is how a keyboard is taken away — so the
    # parameter is sent whenever actions were supplied at all, even if none survived.
    if actions is not None:
        params["reply_markup"] = keyboard_for(actions) or {"inline_keyboard": []}
    try:
        return call("editMessageText", **params)
    except TelegramError as exc:
        if UNCHANGED_MARKER in str(exc).lower():
            raise MessageUnchanged(str(exc)) from None
        raise


def answer_callback_query(callback_query_id, text="", show_alert=False):
    """Dismiss the button's spinner. Telegram sulks if this never arrives.

    ``show_alert`` keeps the text on screen until it is tapped away, for an answer that
    is the whole reply rather than a one-word acknowledgement.
    """
    params = {"callback_query_id": callback_query_id, "text": text[:200]}
    if show_alert:
        params["show_alert"] = True
    return call("answerCallbackQuery", **params)


def get_updates(offset=None, wait_seconds=25):
    """Long-poll for incoming updates. Only used by the polling runner.

    ``wait_seconds`` is how long Telegram holds the connection open waiting for
    something to happen — that is the whole point of a long poll, and it is what makes
    the bot feel instant without hammering the API.
    """
    params = {"timeout": wait_seconds, "allowed_updates": ["message", "callback_query"]}
    if offset is not None:
        params["offset"] = offset
    # Our own patience must outlast Telegram's, or every quiet poll looks like a
    # network failure and the runner spends its life retrying.
    return call("getUpdates", _http_timeout=wait_seconds + 10, **params)


def set_webhook(url, secret_token=""):
    params = {"url": url, "allowed_updates": ["message", "callback_query"]}
    if secret_token:
        params["secret_token"] = secret_token
    return call("setWebhook", **params)


def delete_webhook():
    return call("deleteWebhook", drop_pending_updates=False)


def get_me():
    return call("getMe")


def set_my_commands(commands):
    """Publish the command menu so teachers see what the bot can do."""
    return call("setMyCommands", commands=json.loads(json.dumps(commands)))


def link_url(token):
    """The deep link a person opens to connect their account.

    Telegram passes whatever follows ``?start=`` to the bot as the argument of the
    ``/start`` command, which is how a chat id gets tied to the right person.
    """
    username = bot_username()
    if not username:
        return ""
    return f"https://t.me/{username}?start={token}"


class TelegramChannel(BaseChannel):
    name = "telegram"
    can_update_sent_messages = True

    def address_for(self, person):
        if not is_configured():
            return ""
        account = person.chat_accounts.filter(
            provider=ChatAccount.Provider.TELEGRAM, is_active=True
        ).exclude(address="").first()
        return account.address if account else ""

    def render(self, message):
        text = message.body.strip()
        if message.subject:
            text = f"{message.subject}\n\n{text}" if text else message.subject
        # Actions with neither a callback nor a URL cannot become buttons; spelling them
        # out in the text is better than dropping them silently.
        return text, [a for a in message.actions if a.callback or a.url]

    def send(self, message, address):
        text, buttons = self.render(message)
        try:
            sent = send_message(address, text, actions=buttons)
        except TelegramError as exc:
            if exc.code == 429 and exc.retry_after and exc.retry_after <= LONGEST_WAIT_SECONDS:
                time.sleep(exc.retry_after)
                sent = send_message(address, text, actions=buttons)
            else:
                if exc.code == 403 or "chat not found" in str(exc).lower():
                    self.forget(address, exc)
                raise
        return str((sent or {}).get("message_id", ""))

    @staticmethod
    def forget(address, reason):
        """They blocked the bot, or the chat is gone: stop trying them on Telegram.

        The account is unlinked, not deleted, so connecting again later just works. Until
        then everything reaches them by email, and the message log says why.
        """
        for account in ChatAccount.objects.filter(
            provider=ChatAccount.Provider.TELEGRAM, address=str(address), is_active=True
        ):
            logger.info("Telegram: unlinking %s — %s", account.person, reason)
            account.unlink()

    def update(self, message, address, reference):
        """Bring an already-sent message up to date, buttons and all.

        A message that already says exactly this is left alone rather than treated as a
        failure — the brief refreshes every copy whenever anybody answers, and most of
        those copies will already be correct.
        """
        text, buttons = self.render(message)
        try:
            edit_message_text(address, reference, text, actions=buttons)
        except MessageUnchanged:
            return False
        return True
