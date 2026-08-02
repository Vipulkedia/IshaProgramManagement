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
    pass


class NotConfigured(TelegramError):
    """No bot token. Every call raises this rather than failing obscurely at the API."""


def bot_token():
    return getattr(settings, "TELEGRAM_BOT_TOKEN", "") or ""


def bot_username():
    return (getattr(settings, "TELEGRAM_BOT_USERNAME", "") or "").lstrip("@")


def is_configured():
    return bool(bot_token())


def call(method, timeout=TIMEOUT_SECONDS, **params):
    """One Bot API call. Raises :class:`TelegramError` on anything but success."""
    if not is_configured():
        raise NotConfigured(
            "TELEGRAM_BOT_TOKEN is not set — create a bot with @BotFather and put its "
            "token in .env"
        )
    url = f"{API_ROOT}/bot{bot_token()}/{method}"
    try:
        response = requests.post(url, json=params, timeout=timeout)
    except requests.RequestException as exc:
        raise TelegramError(f"could not reach Telegram: {exc}") from exc

    try:
        payload = response.json()
    except ValueError as exc:
        raise TelegramError(f"Telegram returned non-JSON ({response.status_code})") from exc

    if not payload.get("ok"):
        raise TelegramError(
            f"{method} failed: {payload.get('description', 'unknown error')} "
            f"({payload.get('error_code', response.status_code)})"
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


def edit_message_text(chat_id, message_id, text):
    """Replace a message's text and strip its buttons — used after a button is pressed.

    Leaving a live Accept button under a message the person has already answered invites
    a second press and a confusing "that invitation is closed" reply.
    """
    return call(
        "editMessageText",
        chat_id=chat_id,
        message_id=message_id,
        text=text[:MAX_TEXT],
        disable_web_page_preview=True,
    )


def answer_callback_query(callback_query_id, text=""):
    """Dismiss the button's spinner. Telegram sulks if this never arrives."""
    return call(
        "answerCallbackQuery", callback_query_id=callback_query_id, text=text[:200]
    )


def get_updates(offset=None, timeout=25):
    """Long-poll for incoming updates. Only used by the polling runner."""
    params = {"timeout": timeout, "allowed_updates": ["message", "callback_query"]}
    if offset is not None:
        params["offset"] = offset
    # The HTTP timeout must outlast the long-poll timeout or every poll looks like a
    # network failure.
    return call("getUpdates", timeout=timeout + 10, **params)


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

    def address_for(self, person):
        if not is_configured():
            return ""
        account = person.chat_accounts.filter(
            provider=ChatAccount.Provider.TELEGRAM, is_active=True
        ).exclude(address="").first()
        return account.address if account else ""

    def send(self, message, address):
        text = message.body.strip()
        if message.subject:
            text = f"{message.subject}\n\n{text}" if text else message.subject
        # Actions with neither a callback nor a URL cannot become buttons; spelling them
        # out in the text is better than dropping them silently.
        buttons = [a for a in message.actions if a.callback or a.url]
        send_message(address, text, actions=buttons)
