"""What every message says — the one place its words live.

Each message the system sends has a template per channel: one for **email**, which can
be longer and plainer, and one for **chat** (Telegram today, WhatsApp later), which can be
short and carry emojis. The admin can rewrite either on the Message templates screen.
Until they do, the built-in wording below is used.

A template is plain text with fill-in words in curly brackets — ``{name}``,
``{program}``, ``{dates}``. The system fills them in. The admin writes the greeting,
the tone and the closing; the facts come from the program. Two rules keep templates
simple to write:

- A **line whose fill-in words all come out empty is left out**. "Public page: {link}"
  disappears when there is no link yet, rather than ending in a dangling colon.
- **Unknown words are refused** when a template is saved, with the list of the ones that
  message knows, so a typo is caught by the admin and not by fifty teachers.

``{role_word}`` is "Ishanga" or "teacher", chosen by the person's own trainings — never
written by hand, so no template can call a Hatha Yoga teacher an Ishanga.
"""

import re

from django.utils import timezone

EMAIL = "email"
CHAT = "chat"
CHANNELS = [(EMAIL, "Email"), (CHAT, "Telegram (and WhatsApp, later)")]

# The closing line every built-in message ends with. It is a fill-in word so that a
# region's messages are signed in its own name: "Isha Delhi/UP program scheduling".
SIGNATURE = "{team}"

# Fill-in words every message knows, whatever it is about.
COMMON_WORDS = {
    "team": "The sign-off: 'Isha Delhi/UP program scheduling', in the program's region",
}

# Fill-in words every program message knows.
PROGRAM_WORDS = {
    "program": "The program's name — IEW, Monthly Satsang",
    "centre": "The centre, or 'region-wide'",
    "venue": "The hall, or 'hall to be confirmed'",
    "venue_address": "The hall's address",
    "map_link": "The hall's Google Maps link",
    "language": "The program's language",
    "dates": "Its dates, e.g. 12 Apr to 13 Apr 2026",
    "start_date": "Its first day, e.g. Sun 12 Apr 2026",
    "end_date": "Its last day",
    "details": "The usual block of facts: program, dates, centre, venue, language",
    "region": "The program's region — Delhi/UP",
}

PERSON_WORDS = {
    "name": "The person's name",
    "role_word": "Ishanga or teacher — decided by their trainings",
}

MESSAGES = {
    "invitation": {
        "label": "Invitation to teach",
        "audience": "The teacher chosen for a slot",
        "words": {
            **PERSON_WORDS,
            **PROGRAM_WORDS,
            "role": "The slot — conducting, supporting, practice correction",
            "deadline": "When they must reply by",
            "setup": "For a Satsang Ishanga on a Monthly Satsang: 'Setup is on Sat 14 Nov, in the afternoon.' Empty otherwise",
            "job": "For a seat on an online support job: 'This is the 40-day WhatsApp group, from … to …' Empty otherwise",
        },
        EMAIL: (
            "Invitation: {program}, {dates}",
            "Namaskaram {name},\n\n"
            "You are invited to be the {role} {role_word} for {program} at {centre}.\n"
            "{job}\n"
            "{setup}\n\n"
            "{details}\n\n"
            "Please reply by {deadline}.\n\n" + SIGNATURE,
        ),
        CHAT: (
            "",
            "🙏 Namaskaram {name},\n\n"
            "You are invited as {role} {role_word} for {program}\n"
            "📍 {centre} · {venue}\n"
            "📅 {dates}\n"
            "💬 {job}\n"
            "🛠️ {setup}\n\n"
            "Please reply by {deadline}.",
        ),
    },
    "nudge": {
        "label": "Invitation nudge",
        "audience": "A teacher who has not answered yet (day 3 and day 6)",
        "words": {
            **PERSON_WORDS,
            **PROGRAM_WORDS,
            "role": "The slot — conducting, supporting, practice correction",
            "deadline": "When they must reply by",
        },
        EMAIL: (
            "Still open: {program}",
            "A gentle reminder — this invitation is still open.\n\n"
            "Namaskaram {name},\n\n"
            "You are invited to be the {role} {role_word} for {program} at {centre}.\n\n"
            "{details}\n\n"
            "Please reply by {deadline}.\n\n" + SIGNATURE,
        ),
        CHAT: (
            "",
            "🔔 A gentle reminder, {name}\n\n"
            "Your invitation as {role} {role_word} for {program} is still open.\n"
            "📍 {centre} · {venue}\n"
            "📅 {dates}\n\n"
            "Please reply by {deadline}.",
        ),
    },
    "program_reminder": {
        "label": "Reminder before the program",
        "audience": "Teachers, program coordinators and centre coordinators (28, 14, 7, 3, 1 days before)",
        "words": {
            **PERSON_WORDS,
            **PROGRAM_WORDS,
            "starts_in": "'today', 'tomorrow' or 'in 7 days'",
        },
        EMAIL: (
            "{program} starts {starts_in}",
            "{program} at {centre} starts {starts_in}.\n\n{details}\n\n" + SIGNATURE,
        ),
        CHAT: (
            "",
            "⏰ {program} starts {starts_in}\n"
            "📍 {centre} · {venue}\n"
            "🗺️ {map_link}\n"
            "📅 {dates}",
        ),
    },
    "weblisted": {
        "label": "Now weblisted",
        "audience": "Everyone on the program, once it is listed publicly",
        "words": {**PERSON_WORDS, **PROGRAM_WORDS, "link": "The public isha.co page"},
        EMAIL: (
            "{program} is now weblisted",
            "{program} at {centre} is now weblisted.\n\n{details}\nPublic page: {link}\n\n" + SIGNATURE,
        ),
        CHAT: (
            "",
            "🌐 {program} at {centre} is now open for registration.\n"
            "📅 {dates}\n"
            "🔗 {link}",
        ),
    },
    "venue_reminder": {
        "label": "Venue still needed",
        "audience": "A centre representative, one summary of their programs with no hall",
        "words": {
            "name": "The representative's name",
            "count": "How many programs, with the word: '1 program', '3 programs'",
            "programs": "Each program with no venue, soonest first, with its date and how far off it is",
        },
        EMAIL: (
            "Venue needed for {count}",
            "Namaskaram {name},\n\n"
            "Still no venue for {count}. Please add the hall, its address and its map "
            "link for each, so the teachers know where to go.\n\n"
            "{programs}\n\n" + SIGNATURE,
        ),
        CHAT: (
            "",
            "🏛️ Namaskaram {name},\n\n"
            "Still no venue for {count}:\n\n"
            "{programs}\n\n"
            "Please add the hall, its address and its map link.",
        ),
    },
    "proposal": {
        "label": "Decline or no reply — slot open again",
        "audience": "Admins and staffing coordinators, by email",
        "words": {
            **PERSON_WORDS,
            **PROGRAM_WORDS,
            "teacher": "The teacher who declined or did not reply",
            "reason": "'declined', 'did not reply in time'…",
            "role": "The slot — conducting, supporting, practice correction",
            "next_step": "Who is next on the shortlist, or that it is empty",
        },
        EMAIL: (
            "Slot open again: {program}",
            "{teacher} {reason} for the {role} slot on {program} at {centre}.\n\n"
            "{details}\n\n{next_step}\n\n" + SIGNATURE,
        ),
        CHAT: (
            "",
            "⚠️ {teacher} {reason} for the {role} slot on {program} at {centre}.\n"
            "📅 {dates}\n\n{next_step}",
        ),
    },
    "brief": {
        "label": "Program brief",
        "audience": "Everyone on the program — the card each person confirms on",
        "words": {
            **PERSON_WORDS,
            **PROGRAM_WORDS,
            "role_label": "Their line on the card — 'Conducting Ishanga', 'Program coordinator'",
            "headline": "The program and its language",
            "where": "Centre, hall, address, map link and support email, one per line",
            "roster": "Who is on the program and who has confirmed (always filled in)",
            "tally": "How many have confirmed so far",
            "own_line": "What this person still needs to do",
        },
        EMAIL: (
            "Program schedule: {program} at {centre}, {dates}",
            "Namaskaram {name},\n\n"
            "You are the {role_label} for this program.\n\n"
            "{headline}\n{dates}\n\n"
            "{where}\n\n"
            "{roster}\n\n"
            "{tally}\n\n"
            "For set-up time, volunteer details and organising, please contact the "
            "program coordinator.\n\n"
            "{own_line}\n\n"
            "In Love, Light and Laughter,\n" + SIGNATURE,
        ),
        CHAT: (
            "Program schedule: {program} at {centre}, {dates}",
            "Namaskaram {name},\n\n"
            "You are the {role_label} for this program.\n\n"
            "{headline}\n{dates}\n\n"
            "{where}\n\n"
            "{roster}\n\n"
            "{tally}\n\n"
            "For set-up time, volunteer details and organising, please contact the "
            "program coordinator.\n\n"
            "{own_line}\n\n"
            "In Love, Light and Laughter,\n" + SIGNATURE,
        ),
    },
    "cancelled": {
        "label": "Program cancelled",
        "audience": "Teachers who were on a program that is cancelled",
        "words": {**PERSON_WORDS, **PROGRAM_WORDS},
        EMAIL: (
            "Cancelled: {program}, {dates}",
            "Namaskaram {name},\n\n"
            "{program} at {centre} has been cancelled, so you are no longer needed for it "
            "and those dates are free again.\n\n{details}\n\n" + SIGNATURE,
        ),
        CHAT: (
            "",
            "❌ Namaskaram {name},\n\n"
            "{program} at {centre} on {dates} has been cancelled. Those dates are free again.",
        ),
    },
    "back_on": {
        "label": "Program back on — can you still come?",
        "audience": "Teachers who were on a cancelled program, when it is brought back",
        "words": {**PERSON_WORDS, **PROGRAM_WORDS},
        EMAIL: (
            "Back on — can you still come? {program}, {dates}",
            "Namaskaram {name},\n\n"
            "{program} at {centre} was cancelled, but it is going ahead after all, on the "
            "same dates. Your place on it is kept for you. Can you still come?\n\n"
            "{details}\n\n" + SIGNATURE,
        ),
        CHAT: (
            "",
            "🔄 Namaskaram {name},\n\n"
            "{program} at {centre} on {dates} is back on, after it was cancelled.\n"
            "Your place is kept for you. Can you still come?",
        ),
    },
    "invitation_new_dates": {
        "label": "Invitation — the dates have changed",
        "audience": "A teacher who has been asked but not answered yet, when the dates move",
        "words": {
            **PERSON_WORDS,
            **PROGRAM_WORDS,
            "role": "The slot — conducting, supporting, practice correction",
            "deadline": "When they must reply by (worked out again from the new dates)",
            "old_dates": "The dates it had before",
            "setup": "For a Satsang Ishanga on a Monthly Satsang: 'Setup is on Sat 14 Nov, in the afternoon.' Empty otherwise",
        },
        EMAIL: (
            "New dates: {program}, {dates}",
            "Namaskaram {name},\n\n"
            "You were invited to be the {role} {role_word} for {program} at {centre}. "
            "Its dates have changed since. It was {old_dates}; it is now {dates}.\n"
            "{setup}\n\n"
            "{details}\n\n"
            "Can you come on the new dates? Please reply by {deadline}.\n\n" + SIGNATURE,
        ),
        CHAT: (
            "",
            "📅 Namaskaram {name},\n\n"
            "The invitation for {program} has new dates.\n"
            "Was: {old_dates}\nNow: {dates}\n"
            "📍 {centre} · {venue}\n"
            "🛠️ {setup}\n\n"
            "Can you come on the new dates? Please reply by {deadline}.",
        ),
    },
    "reconfirm": {
        "label": "New dates — can you still come?",
        "audience": "Teachers who had said yes, when the dates move",
        "words": {**PERSON_WORDS, **PROGRAM_WORDS, "old_dates": "The dates it had before"},
        EMAIL: (
            "New dates — can you still come? {program}",
            "Namaskaram {name},\n\n"
            "The dates of {program} at {centre} have changed. It was {old_dates}; it is now "
            "{dates}. Can you still come?\n\n{details}\n\n" + SIGNATURE,
        ),
        CHAT: (
            "",
            "📅 Namaskaram {name},\n\n"
            "{program} at {centre} has moved.\n"
            "Was: {old_dates}\nNow: {dates}\n\n"
            "Can you still come?",
        ),
    },
    "dates_changed": {
        "label": "Dates changed — staffing told",
        "audience": "Admins and staffing coordinators, by email",
        "words": {**PERSON_WORDS, **PROGRAM_WORDS, "old_dates": "The dates it had before"},
        EMAIL: (
            "Dates changed: {program}, now {dates}",
            "The dates of {program} at {centre} have changed, from {old_dates} to {dates}. "
            "Its teachers have been asked to confirm they can still come. Anyone who cannot "
            "will free their slot, and you will hear about it.\n\n{details}\n\n" + SIGNATURE,
        ),
        CHAT: (
            "",
            "📅 {program} at {centre} moved from {old_dates} to {dates}. "
            "Its teachers have been asked to re-confirm.",
        ),
    },
    "stage_due": {
        "label": "Milestone due",
        "audience": "The stage owner, before a milestone falls due and weekly while late",
        "words": {
            **PERSON_WORDS,
            **PROGRAM_WORDS,
            "milestone": "The milestone — Venue confirmation, Weblisting…",
            "urgency": "'is due in 7 days', 'is due today', 'is 14 days late'",
            "due_date": "When it is due",
        },
        EMAIL: (
            "{milestone} {urgency}",
            "{milestone} for {program} at {centre} {urgency}.\n\n{details}\nDue: {due_date}\n\n" + SIGNATURE,
        ),
        CHAT: (
            "",
            "📌 {milestone} for {program} at {centre} {urgency}.\n📅 Due {due_date}",
        ),
    },
}

for _spec in MESSAGES.values():
    for _word, _meaning in COMMON_WORDS.items():
        _spec["words"].setdefault(_word, _meaning)

MESSAGES["no_reply"] = {
    "label": "No reply to a request",
    "audience": "Staffing coordinators, by email, once a request has waited five days",
    "words": {
        **PERSON_WORDS,
        **PROGRAM_WORDS,
        "teacher": "The teacher who has not answered",
        "role": "The seat — conducting, supporting…",
        "days_waiting": "How many days they have had it",
        "deadline": "When the request runs out",
    },
    EMAIL: (
        "No reply yet: {teacher}, {program}",
        "{teacher} has not answered the request to be {role} for {program} at {centre} "
        "after {days_waiting} days. It runs out on {deadline}.\n\n"
        "A phone call may help — or ask somebody else from the program page.\n\n"
        "{details}\n\n" + SIGNATURE,
    ),
    CHAT: (
        "",
        "⏳ {teacher} has not answered for {days_waiting} days\n"
        "{program} · {centre} · {dates}\n"
        "Runs out {deadline}.",
    ),
}

MESSAGES["pulled_out"] = {
    "label": "A teacher pulled out",
    "audience": "Staffing coordinators — on every channel when it is an emergency, by email otherwise",
    "words": {
        **PERSON_WORDS,
        **PROGRAM_WORDS,
        "teacher": "The teacher who pulled out",
        "reason": "Their reason, in their words",
        "role": "The seat — conducting, supporting…",
        "urgency": "'This is an emergency: the program starts in 3 days.' Empty when it is not",
        "ask_instead": "'Who could take it: Asha, Bina, Chitra.' The best few free people",
    },
    EMAIL: (
        "Pulled out: {teacher}, {program} {dates}",
        "{urgency}\n\n"
        "{teacher} can no longer be {role} for {program} at {centre}.\n"
        "Their reason: {reason}\n\n"
        "The seat is open again — open the Staffing page to ask somebody else.\n"
        "{ask_instead}\n\n"
        "{details}\n\n" + SIGNATURE,
    ),
    CHAT: (
        "",
        "🚨 {urgency}\n"
        "{teacher} pulled out of {program} · {centre} · {dates}\n"
        "Reason: {reason}\n"
        "Open Staffing to ask somebody else.\n{ask_instead}",
    ),
}

MESSAGES["feedback"] = {
    "label": "Feedback after a program",
    "audience": "Conducting and Supporting Ishangas — the day after the program, then reminders on days 3 and 7",
    "words": {
        **PERSON_WORDS,
        **PROGRAM_WORDS,
        "role": "Their seat — conducting, supporting",
        "reminder": "'A gentle reminder — we have not had yours yet.' Empty the first time",
    },
    EMAIL: (
        "How did {program} go?",
        "Namaskaram {name},\n\n"
        "Thank you for being {role} at {program}, {centre}, on {dates}.\n\n"
        "{reminder}\n\n"
        "Please take two minutes to share how it went — use the link below. You can "
        "change your answers later from the same link.\n\n" + SIGNATURE,
    ),
    CHAT: (
        "",
        "🙏 How did {program} at {centre} go?\n"
        "{reminder}\n"
        "Two minutes — tap below to share.",
    ),
}

MESSAGES["feedback_missing"] = {
    "label": "Feedback not shared",
    "audience": "Ishanga nurturing coordinators, by email, eight days after a program",
    "words": {
        **PERSON_WORDS,
        **PROGRAM_WORDS,
        "missing": "The Ishangas who have not shared, by name",
        "count": "How many",
    },
    EMAIL: (
        "Feedback missing: {program}, {centre}, {dates}",
        "Namaskaram {name},\n\n"
        "{count} Ishanga(s) have not shared feedback on {program} at {centre} ({dates}), "
        "after three reminders: {missing}.\n\n"
        "A call may help. You can also remind them again from the Feedback page.\n\n" + SIGNATURE,
    ),
    CHAT: (
        "",
        "📝 Feedback missing — {program} · {centre} · {dates}\n{missing}",
    ),
}

MESSAGES["monthly_schedule"] = {
    "label": "Monthly schedule for a centre",
    "audience": "A centre's representatives, when staffing presses Send on the Monthly schedule page",
    "words": {
        "name": "The representative's name",
        "centre": "Their centre",
        "region": "The centre's region",
        "month": "The month, e.g. December 2026",
        "count": "How many programs",
        "schedule": "Each program, its date and hall, with the people confirmed on it",
    },
    EMAIL: (
        "{centre}: programs in {month}",
        "Namaskaram {name},\n\n"
        "Here are the {count} program(s) at {centre} in {month}, with the Ishangas and "
        "teachers confirmed so far.\n\n"
        "{schedule}\n\n"
        "If anything changes, the program brief will tell you.\n\n" + SIGNATURE,
    ),
    CHAT: (
        "",
        "📅 {centre} — {month}\n\n{schedule}",
    ),
}

# ------------------------------------------------------------ the part-time plan

MESSAGES["pt_reminder"] = {
    "label": "Part-time plan: please answer",
    "audience": "A part-timer who has not answered a planned date (5 and 4 weeks before)",
    "words": {
        **PERSON_WORDS,
        **PROGRAM_WORDS,
        "role": "The seat — conducting, supporting…",
        "deadline": "The answer-by date, three weeks before",
        "setup": "For a Satsang Ishanga on a Monthly Satsang: when the setup is. Empty otherwise",
    },
    EMAIL: (
        "Please answer: {program}, {dates}",
        "Namaskaram {name},\n\n"
        "You are planned as {role} {role_word} for {program} at {centre}.\n"
        "{setup}\n\n"
        "{details}\n\n"
        "Please answer Yes or No by {deadline}. If another centre suits you better this "
        "once, you can ask for a centre change from the same link.\n\n" + SIGNATURE,
    ),
    CHAT: (
        "",
        "🔔 Namaskaram {name}, please answer for this date\n\n"
        "{role} {role_word} · {program}\n"
        "📍 {centre} · {venue}\n"
        "📅 {dates}\n"
        "🛠️ {setup}\n\n"
        "Please answer by {deadline}.",
    ),
}

MESSAGES["pt_swap_ask"] = {
    "label": "Part-time plan: can you swap centres?",
    "audience": "A part-timer asked to swap centres with somebody, once the coordinator has approved it",
    "words": {
        **PERSON_WORDS,
        **PROGRAM_WORDS,
        "asker": "The person who asked for the change",
        "other_centre": "The centre you would go to instead",
        "role": "The seat — conducting, supporting…",
    },
    EMAIL: (
        "Could you do {other_centre} instead of {centre} on {start_date}?",
        "Namaskaram {name},\n\n"
        "{asker} has asked to be at {centre} on {start_date}. Would you swap with them? "
        "You would be {role} at {other_centre} instead of {centre}: the same day and the "
        "same duty.\n\n"
        "Please answer Yes or No from the link below. If you say No, nothing changes for "
        "you.\n\n" + SIGNATURE,
    ),
    CHAT: (
        "",
        "🔄 Namaskaram {name}, could you swap centres?\n\n"
        "{asker} would like {centre} on {start_date}.\n"
        "You would be {role} at {other_centre} instead — same day, same duty.\n"
        "If you say No, nothing changes for you.",
    ),
}

MESSAGES["pt_centre_answer"] = {
    "label": "Part-time plan: your centre change",
    "audience": "A part-timer who asked for a centre change, when there is news",
    "words": {
        **PERSON_WORDS,
        **PROGRAM_WORDS,
        "answer": "What happened: moved, swapped, or why not",
    },
    EMAIL: (
        "Your centre change: {program}, {start_date}",
        "Namaskaram {name},\n\n{answer}\n\n{details}\n\n" + SIGNATURE,
    ),
    CHAT: ("", "📍 Namaskaram {name}\n\n{answer}"),
}

MESSAGES["pt_said_no"] = {
    "label": "Part-time plan: somebody said no",
    "audience": "The PT scheduling coordinator and the admins, by email, at once",
    "words": {
        **PROGRAM_WORDS,
        "name": "The coordinator's name",
        "teacher": "Who said no",
        "role": "The seat — conducting, supporting…",
        "reason": "Their reason, in their words",
        "urgency": "'This is an emergency: the program is in 5 days.' Empty otherwise",
        "replacements": "The best three to ask instead, each with why",
        "link": "The Today page",
    },
    EMAIL: (
        "Said no: {teacher}, {program} {centre} {start_date}",
        "{urgency}\n\n"
        "{teacher} said no to being {role} at {program}, {centre}, on {start_date}.\n"
        "Their reason: {reason}\n\n"
        "Best to ask instead:\n{replacements}\n\n"
        "Pick one on the Today page: {link}\n\n" + SIGNATURE,
    ),
    CHAT: (
        "",
        "⚠️ {urgency}\n"
        "{teacher} said no — {role}, {program} · {centre} · {start_date}\n"
        "Reason: {reason}\n\n"
        "Best to ask instead:\n{replacements}",
    ),
}

MESSAGES["pt_at_risk"] = {
    "label": "Part-time plan: no answer by the deadline",
    "audience": "The PT scheduling coordinator and the admins, by email, on the answer-by date",
    "words": {
        **PROGRAM_WORDS,
        "name": "The coordinator's name",
        "teacher": "Who has not answered",
        "phone": "Their phone number, if we have it",
        "role": "The seat — conducting, supporting…",
        "replacements": "The best three to ask instead, each with why",
        "link": "The Today page",
    },
    EMAIL: (
        "At risk: {program} {centre} {start_date} — no answer from {teacher}",
        "{teacher} has not answered for {role} at {program}, {centre}, on {start_date}, "
        "and the answer-by date has passed. They stay on the plan, and the program is "
        "marked at risk.\n\n"
        "A call often settles it: {phone}\n\n"
        "Or ask somebody else:\n{replacements}\n\n"
        "Today page: {link}\n\n" + SIGNATURE,
    ),
    CHAT: (
        "",
        "⏳ At risk — {program} · {centre} · {start_date}\n"
        "{teacher} has not answered ({role}). Call: {phone}\n\n"
        "Or ask:\n{replacements}",
    ),
}

MESSAGES["pt_coordinator"] = {
    "label": "Part-time plan: for the coordinator",
    "audience": "The PT scheduling coordinator and the admins: a month ready to send, what went out, a ready-to-conduct deadline",
    "words": {
        "name": "The coordinator's name",
        "headline": "One line saying what it is about",
        "text": "The details",
        "link": "Where to act",
    },
    EMAIL: ("{headline}", "Namaskaram {name},\n\n{text}\n\n{link}\n\n" + SIGNATURE),
    CHAT: ("", "📋 {headline}\n\n{text}"),
}

for _spec in (
    MESSAGES["no_reply"],
    MESSAGES["pulled_out"],
    MESSAGES["feedback"],
    MESSAGES["feedback_missing"],
    MESSAGES["monthly_schedule"],
    MESSAGES["pt_reminder"],
    MESSAGES["pt_swap_ask"],
    MESSAGES["pt_centre_answer"],
    MESSAGES["pt_said_no"],
    MESSAGES["pt_at_risk"],
    MESSAGES["pt_coordinator"],
):
    for _word, _meaning in COMMON_WORDS.items():
        _spec["words"].setdefault(_word, _meaning)

# The quarter plan for full-time teachers (core/quarterplan.py, 14 Dec 2026).
QUARTER_WORDS = {
    "quarter": "The quarter, e.g. April–June 2027",
    "link": "The link to open",
}

MESSAGES["quarter_dates"] = {
    "label": "Quarter plan: please mark your days away",
    "audience": "Full-time teachers, before their quarter is planned",
    "words": {**PERSON_WORDS, **QUARTER_WORDS},
    EMAIL: (
        "Your days away for {quarter}",
        "Namaskaram {name},\n\n"
        "We are about to plan {quarter}. Please mark the days you cannot teach — "
        "including days you are in another region — on your calendar:\n{link}\n\n"
        "You can also say \"I can't do this one\" on any program there.\n\n" + SIGNATURE,
    ),
    CHAT: (
        "",
        "🗓️ Namaskaram {name}, we are planning {quarter}.\n"
        "Please mark the days you can't teach (days in other regions too) on your calendar.",
    ),
}

MESSAGES["quarter_plan"] = {
    "label": "Quarter plan: your programs",
    "audience": "A full-time teacher, with every program planned for them in the quarter",
    "words": {
        **PERSON_WORDS,
        **QUARTER_WORDS,
        "count": "How many programs, e.g. 2 programs",
        "programs": "The programs, one a line: IE 4D, Noida, 8–11 Apr",
    },
    EMAIL: (
        "Your {quarter} plan: {count}",
        "Namaskaram {name},\n\n"
        "Here is your plan for {quarter}:\n{programs}\n\n"
        "Please say yes to all of them, or go through them one by one:\n{link}\n\n" + SIGNATURE,
    ),
    CHAT: (
        "",
        "🙏 Namaskaram {name}, your {quarter} plan: {count}\n\n{programs}\n\n"
        "Say yes to all, or go through them one by one.",
    ),
}

MESSAGES["quarter_nudge"] = {
    "label": "Quarter plan: please answer",
    "audience": "A full-time teacher who has not answered their quarter plan",
    "words": {**PERSON_WORDS, **QUARTER_WORDS, "count": "How many are still waiting, e.g. 2 programs"},
    EMAIL: (
        "Please answer: your {quarter} plan",
        "Namaskaram {name},\n\n"
        "{count} in your {quarter} plan still need your answer:\n{link}\n\n" + SIGNATURE,
    ),
    CHAT: ("", "🔔 Namaskaram {name}, {count} in your {quarter} plan still need your answer."),
}

MESSAGES["quarter_at_risk"] = {
    "label": "Quarter plan: no answer yet",
    "audience": "Staffing coordinators, by email, once a quarter plan has waited a week",
    "words": {
        "name": "The coordinator's name",
        **QUARTER_WORDS,
        "teacher": "The teacher who has not answered",
        "count": "How many programs are waiting",
        "days_waiting": "How many days it has been",
    },
    EMAIL: (
        "No answer yet: {teacher}, {quarter} plan",
        "{teacher} has not answered {count} in their {quarter} plan after {days_waiting} days. "
        "A phone call may help, or plan somebody else from the quarter plan:\n{link}\n\n" + SIGNATURE,
    ),
    CHAT: ("", "⏳ {teacher} has not answered {count} in their {quarter} plan for {days_waiting} days."),
}

# The part-time month: the opt-out week before it is built (14 Dec 2026).
MONTH_WORDS = {
    "month": "The month, e.g. May 2027",
    "link": "Their calendar",
}

MESSAGES["pt_month_open"] = {
    "label": "Part-time month: mark what you can't do",
    "audience": "Every part-timer, when the opt-out week opens the month before",
    "words": {
        **PERSON_WORDS,
        **MONTH_WORDS,
        "by_day": "The last day to mark, e.g. Wed 07 Apr",
        "build_day": "The day the month is planned, e.g. Thu 08 Apr",
    },
    EMAIL: (
        "{month}: please mark what you can't do by {by_day}",
        "Namaskaram {name},\n\n{month}'s dates are on your calendar. We plan {month} on {build_day}. "
        "If you are away, or can't do a date, please mark it by {by_day}:\n{link}\n\n"
        "Nothing to mark? Then nothing to do. On {build_day} you get one message with your dates.\n\n" + SIGNATURE,
    ),
    CHAT: (
        "",
        "🗓️ Namaskaram {name}, {month}'s dates are on your calendar.\n"
        "Away, or can't do a date? Please mark it by {by_day}.",
    ),
}

MESSAGES["pt_month_remind"] = {
    "label": "Part-time month: last days to mark",
    "audience": "Every part-timer, a few days before their month is planned (if switched on)",
    "words": {**MESSAGES["pt_month_open"]["words"]},
    EMAIL: (
        "Reminder: mark what you can't do in {month} by {by_day}",
        "Namaskaram {name},\n\nWe plan {month} on {build_day}. If you are away, or can't do a date, "
        "please mark it on your calendar by {by_day}:\n{link}\n\n" + SIGNATURE,
    ),
    CHAT: ("", "🔔 Namaskaram {name}, last days: mark what you can't do in {month} by {by_day}."),
}

MESSAGES["job_reminder"] = {
    "label": "Reminder before a support job",
    "audience": "The people on a support job — a WhatsApp group, Step 7 — 7 days and 1 day before it starts",
    "words": {
        **PERSON_WORDS,
        **PROGRAM_WORDS,
        "seat": "The job, e.g. '40-day WhatsApp group'",
        "starts_in": "'today', 'tomorrow' or 'in 7 days'",
        "group_start": "The day it starts",
        "link": "Their calendar",
    },
    EMAIL: (
        "{seat} for {program} starts {starts_in}",
        "Namaskaram {name},\n\nYour {seat} for {program} ({centre}, {dates}) starts {starts_in}, on {group_start}.\n\n"
        "Can't do it after all? Press \"I can't\" on your calendar, with a few words why:\n{link}\n\n" + SIGNATURE,
    ),
    CHAT: ("", "⏰ Your {seat} for {program} starts {starts_in} ({group_start})."),
}

MESSAGES["pt_month_dates"] = {
    "label": "Part-time month: your dates",
    "audience": "A part-timer, put straight on their dates after the opt-out week (no reply needed)",
    "words": {
        **PERSON_WORDS,
        **MONTH_WORDS,
        "count": "How many dates, e.g. 2 dates",
        "programs": "The dates, one a line: Monthly Satsang, Noida, 02 May — conducting",
    },
    EMAIL: (
        "Your {month} dates: {count}",
        "Namaskaram {name},\n\nHere are your dates for {month}. You are on for these — no need to reply:\n"
        "{programs}\n\n"
        "If something changes, open your calendar and press \"I can't\" on that date, with a few words why. "
        "The coordinator will find someone else:\n{link}\n\n"
        "You will get a reminder before each date.\n\n" + SIGNATURE,
    ),
    CHAT: (
        "",
        "🙏 Namaskaram {name}, your {month} dates — you are on for these, no need to reply:\n\n{programs}\n\n"
        "Something changes? Press \"I can't\" on that date in your calendar.",
    ),
}

# Opt-in seats: part-timers take them from their calendar (14 Dec 2026).
MESSAGES["opt_in_taken"] = {
    "label": "A part-timer took a seat",
    "audience": "Staffing coordinators, by email, when a part-timer takes an opt-in seat",
    "words": {
        **PERSON_WORDS,
        **PROGRAM_WORDS,
        "teacher": "The part-timer who took it",
        "seat": "The seat, e.g. 'IE 4D practice correction support'",
        "link": "The program's page",
    },
    EMAIL: (
        "{teacher} took a seat: {seat}, {start_date}",
        "Namaskaram {name},\n\n{teacher} took a seat from their calendar: {seat}.\n\n{details}\n\n"
        "Nothing to do unless it needs changing:\n{link}\n\n" + SIGNATURE,
    ),
    CHAT: ("", "✅ {teacher} took {seat} ({start_date}, {centre})."),
}

MESSAGES["opt_in_empty"] = {
    "label": "Opt-in seats still empty",
    "audience": "Staffing coordinators, by email, once, when opt-in seats are still empty two weeks ahead",
    "words": {
        **PERSON_WORDS,
        **PROGRAM_WORDS,
        "seat": "The job or seat, e.g. 'IE 4D practice correction support'",
        "count": "How many of its seats are empty",
        "link": "The program's page",
    },
    EMAIL: (
        "Still empty: {seat}, {start_date}",
        "Namaskaram {name},\n\n{count} of the seats for {seat} are still empty. Part-timers can take "
        "them from their calendar, but nobody has yet. You may want to ask somebody:\n{link}\n\n"
        "{details}\n\n" + SIGNATURE,
    ),
    CHAT: ("", "⏳ {count} still empty: {seat} ({start_date}, {centre})."),
}

MESSAGES["group_empty"] = {
    "label": "WhatsApp group seats still empty",
    "audience": "Staffing coordinators, by email, once, when a 40-day WhatsApp group has empty seats a week before it starts",
    "words": {
        **PERSON_WORDS,
        **PROGRAM_WORDS,
        "seat": "The group, e.g. '40-day WhatsApp group'",
        "count": "How many of its seats are empty",
        "group_start": "The day the group starts",
        "link": "The program's page",
    },
    EMAIL: (
        "Still empty: {count} seat(s) in the {seat} for {program}, from {group_start}",
        "Namaskaram {name},\n\nThe {seat} for {program} ({centre}, {dates}) starts on {group_start}, "
        "and {count} of its seats still have nobody. Please place somebody:\n{link}\n\n" + SIGNATURE,
    ),
    CHAT: ("", "⏳ {count} empty in the {seat} for {program} ({centre}), from {group_start}."),
}

for _kind in ("quarter_dates", "quarter_plan", "quarter_nudge", "quarter_at_risk", "opt_in_taken", "opt_in_empty", "group_empty",
              "pt_month_open", "pt_month_remind", "pt_month_dates", "job_reminder"):
    for _word, _meaning in COMMON_WORDS.items():
        MESSAGES[_kind]["words"].setdefault(_word, _meaning)

KIND_CHOICES = [(kind, spec["label"]) for kind, spec in MESSAGES.items()]

WORD = re.compile(r"\{(\w+)\}")


def words_in(text):
    return set(WORD.findall(text or ""))


def unknown_words(kind, *texts):
    """Fill-in words a template uses that this message does not know."""
    known = set(MESSAGES[kind]["words"])
    used = set()
    for text in texts:
        used |= words_in(text)
    return sorted(used - known)


def fill(text, context):
    """Put the facts into a template. Lines whose fill-ins all came out empty are dropped."""
    lines = []
    for line in (text or "").split("\n"):
        names = words_in(line)
        values = {name: str(context.get(name) or "") for name in names}
        if names and not any(values.values()):
            continue
        lines.append(WORD.sub(lambda m: values.get(m.group(1), ""), line))
    filled = "\n".join(lines)
    return re.sub(r"\n{3,}", "\n\n", filled).strip()


def template_for(kind, channel):
    """The admin's own (subject, body) for this message, or the built-in one."""
    from .models import MessageTemplate

    custom = MessageTemplate.objects.filter(kind=kind, channel=channel, is_active=True).first()
    if custom is not None:
        return custom.subject, custom.body
    return MESSAGES[kind][channel]


def compose(kind, context):
    """Every version of one message: ``{"email": (subject, body), "chat": (subject, body)}``.

    A chat version with no subject of its own goes out as its body alone — Telegram
    shows the subject as the message's first line, and a short chat message reads
    better starting straight in.
    """
    from .models.places import team_name

    context = dict(context)
    if not context.get("team"):
        context["team"] = team_name(None)
    result = {}
    for channel in (EMAIL, CHAT):
        subject, body = template_for(kind, channel)
        result[channel] = (fill(subject, context), fill(body, context))
    return result


# ------------------------------------------------------------------------ the facts


def day(date):
    return f"{date.strftime('%a')} {date.day} {date.strftime('%b %Y')}"


def program_context(program):
    """The fill-in words every program message shares."""
    from .notify import program_lines, when

    from .models.places import team_name

    venue = program.venue
    region = program.region if program.region_id else None
    return {
        "team": team_name(region),
        "region": region.name if region else "",
        "program": program.type_label,
        "centre": program.centre.name if program.centre else "region-wide",
        "venue": venue.name if venue else "hall to be confirmed",
        "venue_address": venue.address if venue else "",
        "map_link": venue.maps_url if venue else "",
        "language": program.language.name if program.language_id else "",
        "dates": when(program),
        "start_date": day(program.start_date),
        "end_date": day(program.end_date),
        "details": program_lines(program),
    }


def person_context(person, teacher=None, required_training=None):
    from .briefing import role_word

    teacher = teacher if teacher is not None else getattr(person, "teacher", None)
    return {
        "name": person.full_name,
        "role_word": role_word(teacher=teacher, required_training=required_training),
    }


def context_for(program, person, **extra):
    ctx = program_context(program)
    ctx.update(person_context(person))
    ctx.update(extra)
    return ctx


def deadline_words(moment):
    return timezone.localtime(moment).strftime("%d %b, %I:%M %p") if moment else ""


def sample_context(kind):
    """Made-up facts for the preview on the templates screen."""
    sample = {
        "name": "Anita Sharma",
        "team": "Isha Delhi/UP program scheduling",
        "region": "Delhi/UP",
        "role_word": "Ishanga",
        "program": "IEW",
        "centre": "Noida",
        "venue": "Sector 62 Community Hall",
        "venue_address": "Block C, Sector 62, Noida",
        "map_link": "https://maps.app.goo.gl/example",
        "language": "Hindi",
        "dates": "14 Nov to 15 Nov 2026",
        "start_date": "Sat 14 Nov 2026",
        "end_date": "Sun 15 Nov 2026",
        "details": "Program: IEW\nDates: 14 Nov to 15 Nov 2026\nCentre: Noida\nVenue: Sector 62 Community Hall\nLanguage: Hindi",
        "role": "conducting",
        "setup": "Setup is on Sat 13 Nov 2026, in the afternoon.",
        "days_waiting": "5",
        "deadline": "07 Nov, 06:00 PM",
        "starts_in": "in 7 days",
        "link": "https://isha.co/example",
        "days_left": "30",
        "teacher": "Bhavesh Rao",
        "reason": "declined",
        "next_step": "Next on the shortlist: Kavita Jain. Open the program to send the invitation.",
        "role_label": "Conducting Ishanga",
        "headline": "IEW — Hindi",
        "where": "Noida\nSector 62 Community Hall\nBlock C, Sector 62, Noida\nMap: https://maps.app.goo.gl/example",
        "roster": "WHO IS ON THIS PROGRAM\n\n ✓ Conducting Ishanga\n   Anita Sharma · +91 98765 43210",
        "tally": "1 of 3 confirmed.",
        "own_line": "Please confirm below, so everyone above can see you are coming.",
        "old_dates": "07 Nov to 08 Nov 2026",
        "milestone": "Venue confirmation",
        "programs": "• 14 Nov 2026 — Sadhana Support, Noida\n• 21 Nov 2026 — Sadhana Support, Gurugram",
        "count": "2",
        "quarter": "April–June 2027",
        "months": "3",
        "urgency": "is due in 7 days",
        "due_date": "07 Nov 2026",
        "reminder": "A gentle reminder — we have not had yours yet.",
        "missing": "Bhavesh Rao, Kavita Jain",
        "month": "December 2026",
        "schedule": "• Sun 13 Dec 2026 — Monthly Satsang · Sector 62 Community Hall\n    Conducting: Anita Sharma\n    Supporting: Bhavesh Rao",
        "job": "This is the 40-day WhatsApp group, from Mon 16 Nov 2026 to Fri 25 Dec 2026. It is online.",
        "asker": "Kavita Jain",
        "other_centre": "Gurugram",
        "answer": "There was a free seat at Gurugram, so you have been moved there for this date. Your home centre stays the same.",
        "replacements": "• Kavita Jain — furthest behind; not at Noida since Aug\n• Bhavesh Rao — nothing else this month",
        "phone": "+91 98765 43210",
        "link": "https://programs.example.org/staffing/",
        "headline": "April 2027 is ready to send",
        "text": "The plan for April 2027 has 31 programs and 52 people drafted. 2 programs are short.",
        "seat": "IE 4D practice correction support",
        "group_start": "Mon 16 Nov 2026",
        "by_day": "Wed 07 Apr",
        "build_day": "Thu 08 Apr",
    }
    if kind == "venue_reminder":
        sample["count"] = "2 programs"
        sample["programs"] = (
            "• IEW at Noida — Sat 14 Nov 2026, in 12 days\n"
            "• Monthly Satsang at Noida — Sun 13 Dec 2026, in 41 days"
        )
    return {name: sample.get(name, "") for name in MESSAGES[kind]["words"]}
