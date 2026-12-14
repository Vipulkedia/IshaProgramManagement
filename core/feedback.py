"""Feedback after a program: the questions, who owes it, the reminders, and the flags.

Stage D of the part-time Ishanga integration (docs/part-time-ishanga/12-integration-plan.md
and 07-feedback.md). The rules, as the region settled them:

- After a program ends, every **Conducting** and **Supporting** part-time Ishanga on it
  is asked to share feedback. Observing and Monitoring never are, nor seats on an online
  support job.
- Each program type says which form: the **Satsang** form (their Google Form, without the
  sadhana question), a **short note** ("Share your experience"), or **none**.
- They are asked the day after, and reminded on days 3 and 7 (``feedback-reminder-days``).
  On day 8 (``feedback-escalate-days``) the region's nurturing coordinators are told who
  has not shared. They can edit their answers later, from the same link.
- Some answers raise a **flag** by themselves: setup not done on time, an AV problem, a
  question they could not handle, corrections not given. A nurturing coordinator can
  also flag one for leadership. **Marking it reviewed** — with what was done — clears
  them all; **reopening** brings them back.

Only programs that end from now on get feedback rows: the sweep never reaches back past
the escalation day, so years of past programs from the workbook ask nobody anything.
"""

import re
from dataclasses import dataclass, field
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from . import access, notify, wording
from .models import Assignment, Feedback, Notification, ProgramType, Setting

FORM = ProgramType.FeedbackForm
OWED_ROLES = {"conducting", "supporting"}


# ---------------------------------------------------------------------- the questions


@dataclass(frozen=True)
class Question:
    key: str
    text: str
    kind: str = "text"  # text | yesno | number | choice
    required: bool = True
    choices: tuple = field(default=())

    @property
    def options(self):
        if self.kind == "yesno":
            return (("yes", "Yes"), ("no", "No"))
        return self.choices


SECTIONS = {
    "common": "The satsang",
    "conducting": "Conducting",
    "support": "Supporting",
    "practice": "Practice support",
    "note": "Your experience",
}

ORIENT = Question("orient", "How did the Volunteer Orientation go?")

SATSANG = {
    "common": [
        Question("setup", "How was the satsang set up and aesthetics?"),
        Question("setupOnTime", "Did the set up finish on time? (30 minutes before the satsang)", "yesno"),
        Question("volSetup", "Number of volunteers during set up", "number"),
        Question("volSatsang", "Number of volunteers during the satsang", "number"),
        Question("av", "Were there any issues with AV? If yes, please mention them."),
        Question(
            "vol",
            "How was your experience with the volunteers? Any new volunteers who can be more "
            "involved? Which area?",
            required=False,
        ),
        Question("acc", "Number of accompanying Ishangas (if none, 0)", "number"),
        Question(
            "shared",
            "Have you shared your feedback with fellow Ishangas?",
            "choice",
            choices=(("yes", "Yes"), ("no", "No"), ("alone", "Did not have an Ishanga with me")),
        ),
        Question("exp", "Please share your experience of facilitating the satsang."),
        Question(
            "learn",
            "Is there any learning you may have acquired while organising this satsang?",
            required=False,
        ),
    ],
    "conducting": [
        Question(
            "qa",
            "How did the Q & A session go in your experience? Were you at ease within "
            "yourself or struggling?",
            required=False,
        ),
        Question(
            "unsure",
            "Were there any questions you were unsure of or unable to handle? If yes, please "
            "share the question.",
        ),
        Question(
            "corr",
            "How effectively were you able to cover the common corrections for the participants?",
            required=False,
        ),
        ORIENT,
    ],
    "support": [
        ORIENT,
        Question("scorr", "Were the relevant common corrections covered?"),
        Question("sfb", "Do you have any feedback for the Q & A session, notes flow, AV handling, etc.?"),
        Question("ps", "Did you also give practice support?", "yesno"),
    ],
    # Only asked when ``ps`` is yes.
    "practice": [
        Question("indiv", "Were you able to effectively give the individual corrections that you noted?"),
        Question("psfb", "Do you have any specific feedback regarding the satsang?", required=False),
    ],
}

NOTE = {"note": [Question("note", "Share your experience")]}


def form_of(assignment):
    return assignment.teacher_slot.program.program_type.feedback_form


def sections_for(assignment):
    """[(key, title, [questions])] this person answers, in order."""
    if form_of(assignment) == FORM.NOTE:
        keys = ["note"]
        source = NOTE
    else:
        source = SATSANG
        role = assignment.teacher_slot.role
        keys = ["common", "conducting"] if role == "conducting" else ["common", "support", "practice"]
    return [(key, SECTIONS[key], source[key]) for key in keys]


def all_questions(assignment):
    return [q for _, _, questions in sections_for(assignment) for q in questions]


def prefill(assignment):
    """Answers we already know: how many other Ishangas were on the program."""
    if form_of(assignment) != FORM.SATSANG:
        return {}
    others = (
        Assignment.objects.filter(
            teacher_slot__program=assignment.teacher_slot.program,
            teacher_slot__support_job__isnull=True,
            withdrawn_at__isnull=True,
        )
        .exclude(pk=assignment.pk)
        .count()
    )
    return {"acc": str(others)}


def clean(assignment, data):
    """The answers from a submitted form, and the problems with them.

    ``data`` is anything with ``.get`` — the POST. Returns ``(answers, errors)`` where
    errors maps a question key to a sentence.
    """
    answers, errors = {}, {}
    practice = data.get("ps") == "yes"
    for section, _, questions in sections_for(assignment):
        if section == "practice" and not practice:
            continue
        for q in questions:
            value = (data.get(q.key) or "").strip()
            if q.kind == "number" and value:
                if not value.isdigit() or int(value) > 10000:
                    errors[q.key] = "A whole number, please."
                    continue
            if q.options and value and value not in dict(q.options):
                errors[q.key] = "Pick one of the answers."
                continue
            if q.required and not value:
                errors[q.key] = "Please answer this one."
                continue
            if value:
                answers[q.key] = value[:3000]
    return answers, errors


@transaction.atomic
def record(feedback, answers):
    """Save what they shared. A second save is an edit, and is marked as one."""
    now = timezone.now()
    feedback.answers = answers
    if feedback.submitted_at is None:
        feedback.submitted_at = now
    else:
        feedback.edited_at = now
    feedback.save(update_fields=["answers", "submitted_at", "edited_at"])
    return feedback


# -------------------------------------------------------------------------- the flags

NO_ISSUE = re.compile(
    r"^\s*(no|none|nil|na|n/a|n\.a|nothing|-+|no issues?|no issue at all|all good|nope)\s*\.?\s*$",
    re.IGNORECASE,
)

FLAG_LABELS = {
    "setupOnTime": "Setup not finished on time",
    "av": "AV issue",
    "unsure": "A question needing follow-up",
    "indiv": "Corrections not given",
}


def is_no_issue(text):
    return bool(NO_ISSUE.match(text or ""))


def flags(answers):
    """{question key: label} for every answer that raises a flag by itself."""
    raised = {}
    if answers.get("setupOnTime") == "no":
        raised["setupOnTime"] = FLAG_LABELS["setupOnTime"]
    if answers.get("av") and not is_no_issue(answers["av"]):
        raised["av"] = FLAG_LABELS["av"]
    if answers.get("unsure") and not is_no_issue(answers["unsure"]):
        raised["unsure"] = FLAG_LABELS["unsure"]
    if answers.get("ps") == "yes" and re.match(r"^\s*not?\b", answers.get("indiv", ""), re.IGNORECASE):
        raised["indiv"] = FLAG_LABELS["indiv"]
    return raised


def open_flags(feedback):
    """The flags still standing: the automatic ones and a manual flag, until reviewed."""
    if feedback.is_reviewed or not feedback.is_shared:
        return []
    labels = list(flags(feedback.answers).values())
    if feedback.flagged_at:
        labels.append(f"Flagged for leadership: {feedback.flag_note}" if feedback.flag_note else "Flagged for leadership")
    return labels


def needs_review(feedback):
    return feedback.is_shared and not feedback.is_reviewed and (
        bool(open_flags(feedback)) or feedback.first_seen_at is None
    )


# ----------------------------------------------------------------- who owes feedback


def owed():
    """Seats whose holder is asked for feedback once the program is over."""
    from .progress import tracked

    return (
        Assignment.objects.filter(
            withdrawn_at__isnull=True,
            did_not_attend=False,
            teacher_slot__role__in=OWED_ROLES,
            teacher_slot__support_job__isnull=True,
            teacher__in=tracked(),
        )
        .exclude(teacher_slot__program__status="cancelled")
        .exclude(teacher_slot__program__program_type__feedback_form=FORM.NONE)
    )


def reminder_days(region=None):
    return Setting.get_int_list("feedback-reminder-days", [1, 3, 7], region=region)


def escalate_day(region=None):
    return Setting.get_int("feedback-escalate-days", 8, region=region)


def open_requests(today=None):
    """Make the feedback rows for programs that have just ended. Returns how many.

    Looks back only as far as the latest escalation day any region uses, so it never
    reaches into old programs.
    """
    today = today or timezone.localdate()
    reach = max(notify.widest("feedback-escalate-days", 8), notify.widest("feedback-reminder-days", 7))
    due = owed().filter(
        teacher_slot__program__end_date__lt=today,
        teacher_slot__program__end_date__gte=today - timedelta(days=reach),
        feedback__isnull=True,
    )
    made = 0
    for assignment in due:
        Feedback.objects.get_or_create(assignment=assignment)
        made += 1
    return made


def missing():
    """Feedback rows not yet shared, still owed."""
    return Feedback.objects.filter(
        submitted_at__isnull=True,
        assignment__withdrawn_at__isnull=True,
        assignment__did_not_attend=False,
    ).exclude(assignment__teacher_slot__program__status="cancelled")


def request_context(feedback, reminder=False):
    assignment = feedback.assignment
    program = assignment.teacher_slot.program
    return wording.context_for(
        program,
        assignment.teacher.person,
        role=assignment.teacher_slot.get_role_display().lower(),
        reminder="A gentle reminder — we have not had yours yet." if reminder else "",
    )


def queue_request(feedback, *, scheduled_for, key, reminder):
    program = feedback.assignment.teacher_slot.program
    return notify.queue_everywhere(
        Notification.Kind.FEEDBACK,
        feedback.assignment.teacher.person,
        **notify.worded("feedback", request_context(feedback, reminder)),
        scheduled_for=scheduled_for,
        program=program,
        dedupe_key=key,
    )


def queue_reminders(today=None):
    """The sweep: ask on day 1, remind on 3 and 7, tell the nurturing coordinators on 8."""
    today = today or timezone.localdate()
    open_requests(today)
    queued = 0
    rows = missing().select_related(
        "assignment__teacher__person",
        "assignment__teacher_slot__program__program_type",
        "assignment__teacher_slot__program__centre",
        "assignment__teacher_slot__program__region",
    )
    late = {}
    window = notify.catch_up_window(today)
    asked = already_asked(today)
    for feedback in rows:
        program = feedback.assignment.teacher_slot.program
        days = (today - program.end_date).days
        days_list = reminder_days(program.region_id)
        mark = notify.counting_up(days, days_list, window)
        if mark is not None:
            # Never "a gentle reminder" to somebody who was never asked — the first day
            # the app runs, say: they get the first request instead.
            sent = queue_request(
                feedback,
                scheduled_for=notify.at_local_hour(today, region=program.region),
                key=f"feedback:{feedback.pk}:{mark}",
                reminder=mark != min(days_list) and feedback.pk in asked,
            )
            queued += bool(sent)
        # Nurturing hears only about people who were asked, and had a day to answer.
        if days >= escalate_day(program.region_id) and feedback.pk in asked:
            late.setdefault(program, []).append(feedback.assignment.teacher.person.full_name)

    for program, names in late.items():
        for person in access.nurturing_audience(program.region_id):
            row = notify.queue(
                Notification.Kind.FEEDBACK_MISSING,
                person,
                **notify.worded(
                    "feedback_missing",
                    wording.context_for(program, person, missing=", ".join(sorted(names)), count=str(len(names))),
                ),
                scheduled_for=notify.at_local_hour(today, region=program.region),
                program=program,
                dedupe_key=f"feedback-missing:{program.pk}:{person.pk}",
                send_by=Notification.Channel.EMAIL,
            )
            queued += bool(row)
    return queued


def already_asked(today):
    """The feedback rows somebody was asked about before ``today``."""
    keys = Notification.objects.filter(
        kind=Notification.Kind.FEEDBACK, dedupe_key__startswith="feedback:",
        scheduled_for__lt=notify.at_local_hour(today, hour=0),
    ).values_list("dedupe_key", flat=True)
    return {int(key.split(":")[1]) for key in keys if key.split(":")[1].isdigit()}


def remind_now(program):
    """"Remind those missing", pressed by a coordinator. Returns how many were reminded."""
    stamp = timezone.now().strftime("%Y%m%d%H%M")
    reminded = 0
    for feedback in missing().filter(assignment__teacher_slot__program=program):
        reminded += bool(
            queue_request(
                feedback, scheduled_for=timezone.now(), key=f"feedback:{feedback.pk}:now:{stamp}", reminder=True
            )
        )
    return reminded


# --------------------------------------------------------------- the reading room


@dataclass
class ProgramFeedback:
    program: object
    rows: list
    shared: int
    missing: int
    flags: int
    unread: int
    to_review: bool


def by_program(programs):
    """Past programs that have feedback rows, newest first, with their counts."""
    rows = (
        Feedback.objects.filter(assignment__teacher_slot__program__in=programs)
        .select_related(
            "assignment__teacher__person",
            "assignment__teacher_slot__program__program_type",
            "assignment__teacher_slot__program__centre",
        )
        .order_by("-assignment__teacher_slot__program__end_date")
    )
    grouped = {}
    for feedback in rows:
        grouped.setdefault(feedback.assignment.teacher_slot.program, []).append(feedback)
    result = []
    for program, items in grouped.items():
        live = [f for f in items if f.assignment.withdrawn_at is None]
        result.append(
            ProgramFeedback(
                program=program,
                rows=live,
                shared=sum(1 for f in live if f.is_shared),
                missing=sum(1 for f in live if not f.is_shared and not f.assignment.did_not_attend),
                flags=sum(len(open_flags(f)) for f in live),
                unread=sum(1 for f in live if f.is_shared and f.first_seen_at is None),
                to_review=any(needs_review(f) for f in live),
            )
        )
    return result


@dataclass
class Answer:
    feedback: object
    value: str
    flagged: bool


def board(program):
    """Each question once, with everybody's answer under it, by section.

    [(section title, [(question, [Answer])])] — only questions somebody answered.
    """
    feedbacks = [
        f
        for f in Feedback.objects.filter(
            assignment__teacher_slot__program=program, submitted_at__isnull=False, assignment__withdrawn_at__isnull=True
        ).select_related("assignment__teacher__person", "assignment__teacher_slot")
    ]
    order, seen = [], {}
    for feedback in feedbacks:
        raised = set() if feedback.is_reviewed else set(flags(feedback.answers))
        for section, title, questions in sections_for(feedback.assignment):
            for q in questions:
                if q.key not in feedback.answers:
                    continue
                slot = (title, q.key)
                if slot not in seen:
                    seen[slot] = (q, [])
                    order.append(slot)
                value = feedback.answers[q.key]
                shown = dict(q.options).get(value, value)
                seen[slot][1].append(Answer(feedback, shown, q.key in raised))
    sections = {}
    for title, key in order:
        sections.setdefault(title, []).append(seen[(title, key)])
    return list(sections.items()), feedbacks
