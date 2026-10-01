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
import re

from django.utils import timezone

from . import briefing, editing, inviting, notify, open_call, signin
from .channels import Action, telegram
from .models import Assignment, BlackoutDate, BriefRecipient, ChatAccount, Invitation

logger = logging.getLogger(__name__)

COMMANDS = [
    {"command": "schedule", "description": "What you have coming up"},
    {"command": "invitations", "description": "Invitations awaiting your answer"},
    {"command": "away", "description": "Tell us dates you are unavailable"},
    {"command": "signin", "description": "A link to sign in to the website"},
    {"command": "connect", "description": "Connect using the code you were sent"},
    {"command": "help", "description": "What this bot can do"},
    {"command": "stop", "description": "Stop messages on Telegram"},
]

# A connection token is 24 random bytes in URL-safe base64, so it has no spaces and a
# predictable length. Used to recognise a code somebody has pasted in on its own.
TOKEN_PATTERN = re.compile(r"^[A-Za-z0-9_-]{20,64}$")

HELP = (
    "I am the Isha Delhi/UP program scheduling bot.\n\n"
    "/schedule — the programs you are confirmed for\n"
    "/invitations — anything waiting on your answer\n"
    "/away 12 Aug 2026 to 20 Aug 2026 — dates you are not available\n"
    "/signin — a link to open your page on the website\n"
    "/stop — stop messages here (email carries on)\n\n"
    "Invitations arrive here with Accept and Decline buttons. "
    "For anything else, please contact your coordinator."
)

# The commonest way to arrive here is pressing the bot's own START button, which sends a
# bare /start carrying nothing. Someone holding a perfectly good link reads "use your
# link", believes they just did, and gives up — so this says what to do differently, and
# offers the code as a route that cannot go wrong.
UNKNOWN_CHAT = (
    "Namaskaram. This chat is not connected to anyone in the program schedule yet.\n\n"
    "If you were sent a connection link, tap the link itself — pressing Start here does "
    "not carry the part that identifies you.\n\n"
    "Or simply paste your connection code into this chat and I will connect you.\n\n"
    "If you have neither, please ask your coordinator."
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


def reply_sign_in(account):
    """A one-tap sign-in button, straight into this chat.

    The chat is already tied to the person, so it is as safe a place to send the link as
    their inbox — and quicker for somebody who has it open.
    """
    login = signin.login_for_person(account.person)
    if login is None:
        return (
            "You do not have a login on the website yet. Please ask your coordinator.",
            [],
        )
    if not signin.may_sign_in_by_chat(login):
        return (
            "For your login, the sign-in link comes by email. Open the website's sign-in "
            "page and choose \"Sign in with a link\".",
            [],
        )
    return (
        "Tap below to sign in. The link works once, for the next few days.",
        [Action("Sign in", url=signin.link_for(login.user))],
    )


def away_help():
    """How to phrase it, shown with dates that are always still ahead.

    Worked out from today rather than written into the text: people copy the example
    verbatim, and a fixed example quietly becomes a date in the past, which the bot
    then rejects. Being told off for following the instructions is the fastest way to
    lose someone.
    """
    from datetime import timedelta

    first = timezone.localdate() + timedelta(days=30)
    second = first + timedelta(days=8)
    return (
        "Tell me the dates like this:\n\n"
        f"/away {first:%d %b %Y} to {second:%d %b %Y}\n"
        f"/away {first:%d %b %Y}\n\n"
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
        return away_help()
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


def token_from(text):
    """The connection token out of whatever somebody actually sent.

    People paste the whole link as often as the code, so both are accepted. Anything
    after ``start=`` is the payload; otherwise the text is the code itself.
    """
    text = (text or "").strip()
    if "start=" in text:
        text = text.split("start=", 1)[1]
    return text.split("&")[0].strip()


def handle_start(chat_id, argument, handle=""):
    """``/start`` with a token connects the chat; without one it can only ask for it."""
    existing = account_for(chat_id)
    argument = token_from(argument)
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

    if command in {"/start", "/connect"}:
        return [(handle_start(chat_id, argument.strip(), handle=handle), [])]

    account = account_for(chat_id)
    if not account:
        # A code — or the whole link — pasted in. Deep links are the intended route, but
        # they travel through a browser and an app hand-off that quietly drops the
        # payload often enough to matter across a whole roster. Anyone who can copy and
        # paste should never be stuck, so an unrecognised chat sending something
        # token-shaped is treated as an attempt to connect. Extract before matching, or
        # a pasted URL is judged on the punctuation in `https://` and rejected.
        candidate = token_from(text)
        if TOKEN_PATTERN.match(candidate):
            return [(handle_start(chat_id, candidate, handle=handle), [])]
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

    if command == "/signin":
        return [reply_sign_in(account)]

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


def handle_brief_button(account, decision, raw_id):
    """Confirm, or say there is a problem, on a program brief.

    Nothing is written back to this one message: recording the answer refreshes every
    copy of the card, this person's included, so the tick lands in their chat and in
    everybody else's at the same moment. Saying so with ``None`` keeps the generic
    handler from overwriting the freshly drawn card with a one-line acknowledgement.
    """
    recipient = (
        BriefRecipient.objects.filter(pk=raw_id)
        .select_related(
            "person",
            "program",
            "program__program_type",
            "program__program_type__category",
            "program__centre",
            "program__venue",
            "program__language",
        )
        .first()
    )
    if not recipient:
        return "", "That program brief no longer exists."
    # Cards get forwarded. The button must not let somebody answer in another's name.
    if recipient.person_id != account.person_id:
        return "Not yours", "That brief was addressed to somebody else."

    standing = (
        BriefRecipient.Standing.CONFIRMED
        if decision == "yes"
        else BriefRecipient.Standing.PROBLEM
    )
    _changed, sentence = briefing.answer(
        recipient, standing, BriefRecipient.Channel.TELEGRAM
    )
    return sentence, None


def handle_open_call_button(account, raw_id):
    """Take a Sadhana Support date from the open call, straight from Telegram.

    The original message is left as it was — its other buttons are still their way to
    the other dates — so the answer comes as a pop-up, which is why it returns ``None``
    for the replacement text.
    """
    from .models import Program

    teacher = teacher_for(account)
    program = Program.objects.select_related("program_type__category", "centre").filter(pk=raw_id).first()
    if teacher is None or program is None:
        return "That program is no longer on the open call.", None
    _taken, sentence = open_call.claim(teacher, program)
    return sentence[:190], None


def handle_reconfirm_button(account, decision, raw_id):
    """Yes or no to a program's new dates."""
    assignment = (
        Assignment.objects.filter(pk=raw_id)
        .select_related("teacher__person", "teacher_slot__program__program_type")
        .first()
    )
    if not assignment:
        return "", "That program no longer exists."
    if assignment.teacher.person_id != account.person_id:
        return "Not yours", "That message was addressed to somebody else."
    applied, reply = editing.record_reconfirm(assignment, can_come=(decision == "yes"))
    return ("Noted" if applied else ""), reply


def handle_callback(callback):
    """A button press. Returns ``(alert_text, replacement_text)``.

    ``replacement_text`` of ``None`` means the button has already dealt with the message
    itself and it must be left alone — the program brief rewrites its own card, and every
    other copy of it, as part of recording the answer.
    """
    data = callback.get("data") or ""
    chat_id = (callback.get("message") or {}).get("chat", {}).get("id")
    account = account_for(chat_id) if chat_id is not None else None
    if not account:
        return "Not connected", UNKNOWN_CHAT

    parts = data.split(":")
    if len(parts) != 3:
        return "", "Sorry, I could not read that button."
    if parts[0] == "brief":
        return handle_brief_button(account, parts[1], parts[2])
    if parts[0] == "rec":
        return handle_reconfirm_button(account, parts[1], parts[2])
    if parts[0] == "oc":
        return handle_open_call_button(account, parts[2])
    if parts[0] != "inv":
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


def describe(update):
    """A one-line note of what arrived, for the log.

    The command word and who sent it, never the rest of what they typed: "did the bot
    hear me?" is the question support has to answer, and it needs no more than this.
    `/away 12 Aug` and an invitation's dates are the person's own business, and a log
    is the wrong place for them.
    """
    if "callback_query" in update:
        chat_id = ((update["callback_query"].get("message") or {}).get("chat") or {}).get("id")
        detail = "button press"
    else:
        chat_id = (update.get("message") or {}).get("chat", {}).get("id")
        text = ((update.get("message") or {}).get("text") or "").strip()
        word = text.split(" ", 1)[0].lower()
        detail = word if word.startswith("/") else "a message"

    account = account_for(chat_id) if chat_id is not None else None
    who = account.person.full_name if account else f"unknown chat {chat_id}"
    return f"{detail} from {who}"


def handle_update(update):
    """One Telegram update, from either the poller or the webhook. Sends the replies.

    Failures are logged and swallowed: an exception escaping here would make the poller
    re-fetch the same update for ever, and would make the webhook return an error that
    Telegram retries. One bad message must not stop the bot.
    """
    try:
        logger.info("Telegram: %s", describe(update))
    except Exception:  # noqa: BLE001 — logging must never be the thing that breaks
        pass

    try:
        if "message" in update:
            chat_id = update["message"].get("chat", {}).get("id")
            for text, actions in handle_message(update["message"]):
                telegram.send_message(chat_id, text, actions=actions)
            return True

        if "callback_query" in update:
            callback = update["callback_query"]
            alert, reply = handle_callback(callback)
            # A sentence with no message rewrite to go with it is the whole answer, so it
            # stays up until tapped rather than flashing past.
            telegram.answer_callback_query(
                callback.get("id"), alert, show_alert=bool(reply is None and len(alert) > 40)
            )
            if reply is None:
                return True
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
