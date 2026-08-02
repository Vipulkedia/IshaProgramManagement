"""The bot's side of the conversation — what happens when a teacher writes to it.

Telegram delivers *updates*: someone sent a message, someone pressed a button. Both
arrive in the same shape whether the app fetched them by long-polling or Telegram
pushed them to a webhook, so both routes call :func:`handle_update` and there is only
one copy of the behaviour to reason about or test.

Nobody logs in. Identity comes from the chat itself: a Telegram chat id was tied to a
person once, when they opened their personal link and pressed Start, and every later
message from that chat is that person. An unknown chat is told politely that it is
unknown and nothing else — the bot never reveals whether a name or a program exists to
someone it does not recognise.
"""

import logging

from django.utils import timezone

from . import inviting, notify
from .channels import telegram
from .models import BlackoutDate, ChatAccount, Invitation

logger = logging.getLogger(__name__)

COMMANDS = [
    {"command": "schedule", "description": "What you have coming up"},
    {"command": "invitations", "description": "Invitations awaiting your answer"},
    {"command": "away", "description": "Tell us dates you are unavailable"},
    {"command": "help", "description": "What this bot can do"},
    {"command": "stop", "description": "Stop messages on Telegram"},
]

HELP = (
    "I am the Isha Delhi/UP program scheduling bot.\n\n"
    "/schedule — the programs you are confirmed for\n"
    "/invitations — anything waiting on your answer\n"
    "/away 12 Aug 2026 to 20 Aug 2026 — dates you are not available\n"
    "/stop — stop messages here (email carries on)\n\n"
    "Invitations arrive here with Accept and Decline buttons. "
    "For anything else, please contact your coordinator."
)

UNKNOWN_CHAT = (
    "Namaskaram. This chat is not connected to anyone in the program schedule yet.\n\n"
    "Please use the personal connection link sent to you by email. If you do not have "
    "one, ask your regional coordinator."
)


# ------------------------------------------------------------------------ identifying


def account_for(chat_id):
    return (
        ChatAccount.objects.select_related("person")
        .filter(
            provider=ChatAccount.Provider.TELEGRAM, address=str(chat_id), is_active=True
        )
        .first()
    )


def teacher_for(account):
    return getattr(account.person, "teacher", None) if account else None


# ------------------------------------------------------------------------------ replies


def reply_schedule(teacher):
    assignments = inviting.upcoming_for(teacher)
    if not assignments:
        return "You have no programs coming up. Nothing is pending from your side."

    lines = ["Your upcoming programs:", ""]
    for assignment in assignments:
        program = assignment.teacher_slot.program
        where = program.centre.name if program.centre else "region-wide / online"
        role = assignment.teacher_slot.get_role_display().lower()
        lines.append(
            f"• {notify.when(program)} — {program.program_type.name}\n"
            f"  {where} · {role}"
        )
    return "\n".join(lines)


def reply_invitations(teacher):
    """List open invitations, each as its own message so each can carry its buttons."""
    invitations = list(inviting.open_invitations_for(teacher))
    if not invitations:
        return [("Nothing is waiting on your answer just now.", [])]
    return [
        (notify.invitation_message(invitation), notify.invitation_actions(invitation))
        for invitation in invitations
    ]


AWAY_HELP = (
    "Tell me the dates like this:\n\n"
    "/away 12 Aug 2026 to 20 Aug 2026\n"
    "/away 5 Sep 2026\n\n"
    "Coordinators will see those dates and not invite you then."
)


def parse_away(argument):
    """Read a date or a date range out of what somebody typed.

    Accepts the few shapes people actually write. Anything else is answered with an
    example rather than guessed at — a blackout entered wrong is worse than none, since
    it removes somebody from consideration without them knowing.
    """
    from datetime import datetime

    formats = ["%d %b %Y", "%d %B %Y", "%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d"]

    def one(text):
        text = text.strip().replace(".", "")
        for fmt in formats:
            try:
                return datetime.strptime(text, fmt).date()
            except ValueError:
                continue
        return None

    argument = argument.strip()
    if not argument:
        return None, None
    lowered = argument.lower()
    for separator in [" to ", " - ", " until ", " till "]:
        if separator in lowered:
            index = lowered.index(separator)
            start = one(argument[:index])
            end = one(argument[index + len(separator):])
            return start, end
    start = one(argument)
    return start, start


def handle_away(teacher, argument):
    start, end = parse_away(argument)
    if not start or not end:
        return AWAY_HELP
    if end < start:
        return "The end date is before the start date — please send it the other way round."
    if end < timezone.localdate():
        return "Those dates are in the past, so there is nothing to block out."

    BlackoutDate.objects.create(
        teacher=teacher,
        start_date=start,
        end_date=end,
        note="Told the bot they are unavailable",
    )
    if start == end:
        return f"Noted — you are unavailable on {start.strftime('%d %b %Y')}."
    return (
        f"Noted — you are unavailable from {start.strftime('%d %b %Y')} "
        f"to {end.strftime('%d %b %Y')}."
    )


# ------------------------------------------------------------------------------ linking


def handle_start(chat_id, argument, handle=""):
    """``/start`` with a token connects the chat; without one it can only ask for it."""
    existing = account_for(chat_id)
    if existing and not argument:
        return (
            f"Namaskaram {existing.person.full_name}. You are already connected.\n\n{HELP}"
        )
    if not argument:
        return UNKNOWN_CHAT

    account = ChatAccount.objects.filter(
        provider=ChatAccount.Provider.TELEGRAM, link_token=argument
    ).select_related("person").first()
    if not account:
        return (
            "That connection link is not valid. It may already have been used — if you "
            "are not connected yet, ask your coordinator for a fresh one."
        )
    if account.token_has_expired:
        return (
            "That connection link has expired. Please ask your coordinator to send a "
            "fresh one."
        )

    # The same person reconnecting from a new phone gets a new chat id. Clear the old
    # address off any other row for this chat so the unique index does not refuse them.
    ChatAccount.objects.filter(
        provider=ChatAccount.Provider.TELEGRAM, address=str(chat_id)
    ).exclude(pk=account.pk).update(address="", is_active=False)

    account.complete_link(chat_id, handle=handle)
    return (
        f"Namaskaram {account.person.full_name}. You are connected.\n\n"
        "Invitations and program reminders will now come here as well as by email.\n\n"
        f"{HELP}"
    )


# ------------------------------------------------------------------------- the dispatch


def handle_message(message):
    """One incoming text message. Returns a list of (text, actions) to send back."""
    chat_id = message.get("chat", {}).get("id")
    text = (message.get("text") or "").strip()
    if chat_id is None or not text:
        return []

    sender = message.get("from", {}) or {}
    handle = sender.get("username") or sender.get("first_name") or ""

    command, _, argument = text.partition(" ")
    command = command.lower().split("@")[0]

    if command == "/start":
        return [(handle_start(chat_id, argument.strip(), handle=handle), [])]

    account = account_for(chat_id)
    if not account:
        return [(UNKNOWN_CHAT, [])]

    if command in {"/help", "/start_help"}:
        return [(HELP, [])]

    if command == "/stop":
        account.unlink()
        return [
            (
                "Done — no more messages here. You will still receive email. "
                "Ask your coordinator for a link if you want to reconnect.",
                [],
            )
        ]

    teacher = teacher_for(account)
    if command in {"/schedule", "/invitations", "/away"} and not teacher:
        return [
            (
                "You are connected, but you are not on the teacher roster, so there is "
                "no schedule to show. You will still receive program updates here.",
                [],
            )
        ]

    if command == "/schedule":
        return [(reply_schedule(teacher), [])]
    if command == "/invitations":
        return reply_invitations(teacher)
    if command == "/away":
        return [(handle_away(teacher, argument), [])]

    return [
        (
            f"Namaskaram {account.person.full_name}. I did not understand that.\n\n{HELP}",
            [],
        )
    ]


def handle_callback(callback):
    """A button press. Returns ``(alert_text, replacement_text)``.

    The originating message is rewritten with the outcome and its buttons removed, so
    the chat history reads as a record of what was decided rather than as a live
    control that can be pressed twice.
    """
    data = callback.get("data") or ""
    chat_id = (callback.get("message") or {}).get("chat", {}).get("id")
    account = account_for(chat_id) if chat_id is not None else None
    if not account:
        return "Not connected", UNKNOWN_CHAT

    parts = data.split(":")
    if len(parts) != 3 or parts[0] != "inv":
        return "", "Sorry, I could not read that button."

    _, decision, raw_id = parts
    invitation = (
        Invitation.objects.filter(pk=raw_id)
        .select_related(
            "teacher__person",
            "teacher_slot",
            "teacher_slot__program",
            "teacher_slot__program__program_type",
            "teacher_slot__program__centre",
        )
        .first()
    )
    if not invitation:
        return "", "That invitation no longer exists."

    # The button is bound to the invitation, not to the person, so a forwarded message
    # must not let somebody else answer for a teacher.
    if invitation.teacher.person_id != account.person_id:
        return "Not yours", "That invitation was addressed to somebody else."

    applied, reply = inviting.record_response(
        invitation,
        accepted=(decision == "accept"),
        channel=Invitation.Channel.TELEGRAM,
    )
    alert = "Accepted" if applied and decision == "accept" else "Noted" if applied else ""
    return alert, reply


def handle_update(update):
    """One Telegram update, from either the poller or the webhook. Sends the replies.

    Failures are logged and swallowed: an exception escaping here would make the poller
    re-fetch the same update for ever, and would make the webhook return an error that
    Telegram retries. One bad message must not stop the bot.
    """
    try:
        if "message" in update:
            chat_id = update["message"].get("chat", {}).get("id")
            for text, actions in handle_message(update["message"]):
                telegram.send_message(chat_id, text, actions=actions)
            return True

        if "callback_query" in update:
            callback = update["callback_query"]
            alert, reply = handle_callback(callback)
            telegram.answer_callback_query(callback.get("id"), alert)
            message = callback.get("message") or {}
            chat_id = message.get("chat", {}).get("id")
            message_id = message.get("message_id")
            if chat_id is not None and message_id is not None:
                original = message.get("text") or ""
                telegram.edit_message_text(
                    chat_id, message_id, f"{original}\n\n— {reply}"
                )
            elif chat_id is not None:
                telegram.send_message(chat_id, reply)
            return True
    except Exception:  # noqa: BLE001 — one bad update must not stop the bot
        logger.exception("failed handling Telegram update %s", update.get("update_id"))
    return False
