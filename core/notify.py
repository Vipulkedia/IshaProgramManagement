"""The notification engine: what to say, who to say it to, and when.

Two halves, kept apart on purpose.

**Queueing** works out which messages *ought* to exist and writes them as scheduled
rows. It is a sweep over the whole database, not an event handler, so it is idempotent
and can be rerun as often as anyone likes — every row carries a ``dedupe_key``
describing what it is about ("the 7-day reminder to person 12 about program 340"), and
a unique index makes a second attempt to queue the same thing a no-op. That means the
system recovers by itself: a cron that did not run for two days catches up on the next
tick (up to three days back — see "missed days" below), and a program whose dates move
gets new reminders without anyone cancelling the old ones by hand.

**Sending** takes rows that have come due and hands them to the channel layer, which
decides between Telegram and email. Nothing here knows which it will be. Each row is
claimed before it is sent, so two runs that overlap send it once; a send that breaks is
tried again later, and one that has gone out of date by then is called off instead.

Every offset — reminder days, nudge days, how long an invitation lives — comes from the
``Setting`` table, so the region tunes its own timings in the admin.
"""

import logging
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.db import IntegrityError, transaction
from django.db.models import Case, IntegerField, Q, Value, When
from django.utils import timezone

from . import access, channels, wording
from .channels import Action, DailyLimitReached, DeliveryFailed, Message, Undeliverable
from .models import (
    Assignment,
    ChatAccount,
    DailyTally,
    Invitation,
    Notification,
    Program,
    ProgramStageStatus,
    Setting,
    StageOwner,
)

logger = logging.getLogger(__name__)

def signoff(region=None):
    """The closing line of a message the templates do not cover."""
    from .models.places import team_name

    return "\n\n" + team_name(region)


def region_of(person):
    """The one region somebody works in, if there is exactly one — for a sign-off."""
    teacher = getattr(person, "teacher", None)
    if teacher is not None and teacher.serving_region_id:
        return teacher.serving_region
    login = getattr(person, "login", None)
    if login is not None:
        ids = login.region_ids()
        if ids and len(ids) == 1:
            from .models import Region

            return Region.objects.filter(pk=next(iter(ids))).first()
    return None

# Reminders and alerts are day-grained: "seven days before" means that morning, not
# whatever time of night the sweep happened to run.
SEND_HOUR = 8


def at_local_hour(day, hour=SEND_HOUR, region=None):
    """A date turned into the moment that morning, in the region's own time zone.

    Without a region, or with one whose time zone is not recognised, the server's.
    """
    naive = datetime.combine(day, time(hour=hour))
    zone = timezone.get_current_timezone()
    if region is not None and getattr(region, "timezone", ""):
        try:
            zone = ZoneInfo(region.timezone)
        except (ZoneInfoNotFoundError, ValueError):
            logger.warning("Unknown time zone %r on region %s", region.timezone, region)
    return timezone.make_aware(naive, zone)


def widest(key, default):
    """The largest day count any region uses for a list setting — how far ahead to look."""
    from .models import RegionSetting

    values = list(Setting.get_int_list(key, default))
    for raw in RegionSetting.objects.filter(key=key).values_list("value", flat=True):
        values += [int(part) for part in raw.split(",") if part.strip().isdigit()]
    return max(values) if values else 0


# ------------------------------------------------------------------------ missed days
#
# Reminders fall on particular days: 7 days before a program, 3 days after an invitation
# went. If the scheduler is down on that day, the next run would find the day passed and
# send nothing. So each run looks back over the days it missed, up to three, and sends
# the latest reminder it owes. It knows what it missed from the days it ran (DailyTally).
# The very first run has missed nothing: on day one, nothing old is made up.

CATCH_UP_DAYS = 3


def catch_up_window(today):
    """How many missed days to make up for today: 0 to :data:`CATCH_UP_DAYS`."""
    last = DailyTally.last_day_before(DailyTally.SWEEP, today)
    if last is None:
        return 0
    return max(0, min((today - last).days - 1, CATCH_UP_DAYS))


def counting_down(days_left, marks, window):
    """The reminder day a countdown hits today, or hit in the ``window`` days missed.

    ``days_left`` was one more on each day before today, so the missed days covered
    ``days_left`` to ``days_left + window``. The nearest to today wins. None if none.
    """
    hits = [mark for mark in marks if days_left <= mark <= days_left + window]
    return min(hits) if hits else None


def counting_up(days_since, marks, window):
    """The same for a count that grows: days since an invitation went, since a program ended."""
    hits = [mark for mark in marks if days_since - window <= mark <= days_since]
    return max(hits) if hits else None


# --------------------------------------------------------------------------- wording


def describe(program):
    where = program.centre.name if program.centre else "region-wide"
    return f"{program.type_label} at {where}"


def when(program):
    if program.start_date == program.end_date:
        return program.start_date.strftime("%d %b %Y")
    return (
        f"{program.start_date.strftime('%d %b')} to "
        f"{program.end_date.strftime('%d %b %Y')}"
    )


def program_lines(program):
    """The facts anyone needs to act, in the order they are asked for."""
    lines = [
        f"Program: {program.type_label}",
        f"Dates: {when(program)}",
        f"Centre: {program.centre.name if program.centre else 'region-wide / online'}",
    ]
    if program.venue:
        lines.append(f"Venue: {program.venue.name}")
    if program.language:
        lines.append(f"Language: {program.language.name}")
    return "\n".join(lines)


# ------------------------------------------------------------------------- recipients


def program_audience(program):
    """Everyone with a stake in a specific program running well.

    Assigned teachers, the program's own coordinators, and the centre's representatives.
    Deduplicated, because a centre representative is quite often also the coordinator.
    """
    people = []
    for assignment in Assignment.objects.filter(
        teacher_slot__program=program, teacher_slot__support_job__isnull=True, withdrawn_at__isnull=True
    ).select_related("teacher__person"):
        people.append(assignment.teacher.person)
    for coordinator in program.coordinators.select_related("person"):
        people.append(coordinator.person)
    if program.centre_id:
        for coordinator in program.centre.coordinators.select_related("person"):
            people.append(coordinator.person)

    seen, unique = set(), []
    for person in people:
        if person.pk not in seen and person.is_active:
            seen.add(person.pk)
            unique.append(person)
    return unique


def stage_audience(stage_status):
    """Whoever is accountable for this milestone in this category.

    Alerts go to the owner, not to everybody — a board that shouts at all fifteen
    coordinators about all five stages is a board nobody reads.
    """
    owners = StageOwner.objects.filter(
        Q(region__isnull=True) | Q(region_id=stage_status.program.region_id),
        program_category=stage_status.program.program_type.category_id,
        process_stage=stage_status.process_stage_id,
    ).select_related("person")
    return [owner.person for owner in owners if owner.person.is_active]


# ---------------------------------------------------------------------------- queueing


def queue(
    kind,
    person,
    *,
    subject,
    body,
    scheduled_for,
    dedupe_key,
    program=None,
    invitation=None,
    send_by="",
    chat_subject="",
    chat_body="",
):
    """Write one scheduled message, unless an identical one is already on file.

    Returns the row, or ``None`` if it was already queued. The race between checking
    and inserting is settled by the database's unique index rather than by a lock, so
    two crons running at once cannot queue the same thing twice. (Sending is kept to
    once by :meth:`Notification.claim`.)

    ``send_by`` pins the message to one channel. Left empty, it goes the first way that
    reaches the person. ``chat_subject`` and ``chat_body`` are the Telegram wording, used
    whenever it goes by chat; usually both come from :func:`worded`.
    """
    if not person or not person.is_active:
        return None
    try:
        with transaction.atomic():
            return Notification.objects.create(
                person=person,
                kind=kind,
                program=program,
                invitation=invitation,
                subject=subject,
                body=body,
                chat_subject=chat_subject,
                chat_body=chat_body,
                scheduled_for=scheduled_for,
                dedupe_key=dedupe_key,
                send_by=send_by,
            )
    except IntegrityError:
        return None


def worded(kind, context):
    """A message's subject and body for email and for chat, ready to pass to :func:`queue`.

    The words come from the admin's template for this message, or the built-in one —
    see ``core/wording.py``. Nothing in this module writes a sentence of its own.
    """
    versions = wording.compose(kind, context)
    subject, body = versions[wording.EMAIL]
    chat_subject, chat_body = versions[wording.CHAT]
    return {"subject": subject, "body": body, "chat_subject": chat_subject, "chat_body": chat_body}


def queue_everywhere(kind, person, *, dedupe_key, **fields):
    """One copy per channel the person can be reached on. Returns the rows queued.

    For the messages that matter enough to arrive twice: an invitation should be in a
    teacher's Telegram, where they will see it, and in their inbox, where they can find
    it again. Somebody reachable nowhere still gets one row, so the message log shows it
    was tried and why it could not go.
    """
    routes = channels.reachable_on(person) if person else []
    if not routes:
        row = queue(kind, person, dedupe_key=dedupe_key, **fields)
        return [row] if row else []
    rows = []
    for route in routes:
        row = queue(kind, person, dedupe_key=f"{dedupe_key}:{route}", send_by=route, **fields)
        if row:
            rows.append(row)
    return rows


def queue_stage_alerts(today=None):
    """Warn each stage's owner before their milestone falls due, and once it is late.

    Only for programs still ahead of us: a venue confirmation that fell due for a
    program which ran in March is history, not work — the same rule the board uses.
    """
    today = today or timezone.localdate()
    queued = 0

    pending = (
        ProgramStageStatus.objects.filter(
            status=ProgramStageStatus.Status.PENDING,
            due_date__isnull=False,
            program__start_date__gte=today,
        )
        .exclude(
            program__status__in=[Program.Status.COMPLETED, Program.Status.CANCELLED]
        )
        .select_related(
            "program",
            "program__program_type",
            "program__program_type__category",
            "program__centre",
            "program__region",
            "process_stage",
        )
    )

    window = catch_up_window(today)
    for status in pending:
        region = status.program.region
        lead_days = Setting.get_int("stage-alert-lead-days", 7, region=region)
        days_left = (status.due_date - today).days
        moment = at_local_hour(today, region=region)
        if days_left > 0:
            if counting_down(days_left, [lead_days], window) is None:
                continue
            tag, urgency = "lead", f"is due in {days_left} day{'' if days_left == 1 else 's'}"
        elif days_left == 0:
            tag, urgency = "due", "is due today"
        else:
            late = -days_left
            # One chase per week once late, not one a day — a daily alert about the
            # same overdue milestone trains people to ignore the whole channel.
            week = counting_up(late, range(7, late + 1, 7), window)
            if week is not None:
                tag = f"late{week}"
            elif counting_down(days_left, [0], window) is not None:
                tag = "due"  # its due day was missed
            else:
                continue
            urgency = f"is {late} day{'' if late == 1 else 's'} late"

        for person in stage_audience(status):
            words = worded(
                "stage_due",
                wording.context_for(
                    status.program,
                    person,
                    milestone=status.process_stage.name,
                    urgency=urgency,
                    due_date=status.due_date.strftime("%d %b %Y"),
                ),
            )
            row = queue(
                Notification.Kind.STAGE_DUE,
                person,
                **words,
                scheduled_for=moment,
                program=status.program,
                dedupe_key=f"stage:{status.pk}:{person.pk}:{tag}",
            )
            queued += bool(row)
    return queued


def queue_program_reminders(today=None):
    """Remind everyone involved as a program approaches, at the configured offsets.

    The admin can switch these off altogether with the ``program-reminders-on`` setting.
    """
    today = today or timezone.localdate()
    reach = widest("program-reminder-days", [28, 14, 7, 3, 1])
    if not reach:
        return 0
    queued = 0

    horizon = today + timedelta(days=reach)
    programs = (
        Program.objects.filter(start_date__gte=today, start_date__lte=horizon)
        .exclude(status__in=[Program.Status.COMPLETED, Program.Status.CANCELLED])
        .select_related("program_type", "centre", "venue", "language", "region")
    )

    window = catch_up_window(today)
    for program in programs:
        region = program.region
        if not Setting.get_bool("program-reminders-on", True, region=region):
            continue
        offsets = Setting.get_int_list("program-reminder-days", [28, 14, 7, 3, 1], region=region)
        days_away = (program.start_date - today).days
        mark = counting_down(days_away, offsets, window)
        if mark is None:
            continue
        counted = {0: "today", 1: "tomorrow"}.get(days_away, f"in {days_away} days")
        for person in program_audience(program):
            words = worded("program_reminder", wording.context_for(program, person, starts_in=counted))
            row = queue(
                Notification.Kind.PROGRAM_REMINDER,
                person,
                **words,
                scheduled_for=at_local_hour(today, region=region),
                program=program,
                dedupe_key=f"reminder:{program.pk}:{person.pk}:{mark}",
            )
            queued += bool(row)
    return queued


def queue_job_reminders(today=None):
    """Remind the people on a support job — a WhatsApp group, Step 7 — before it starts
    (``job-reminder-days``, 7 and 1). Program reminders leave job seats out, and since
    14 Dec 2026 part-timers are put straight on their dates, so this is their nudge."""
    from .models import Assignment

    today = today or timezone.localdate()
    reach = widest("job-reminder-days", [7, 1])
    if not reach:
        return 0
    window = catch_up_window(today)
    queued = 0
    seats = (
        Assignment.objects.filter(
            withdrawn_at__isnull=True,
            teacher_slot__support_job__start_date__gte=today,
            teacher_slot__support_job__start_date__lte=today + timedelta(days=reach),
        )
        .exclude(teacher_slot__program__status=Program.Status.CANCELLED)
        .select_related("teacher__person", "teacher_slot__support_job", "teacher_slot__program__region",
                        "teacher_slot__program__program_type", "teacher_slot__program__centre")
    )
    for assignment in seats:
        job = assignment.teacher_slot.support_job
        program = assignment.teacher_slot.program
        region = program.region
        offsets = Setting.get_int_list("job-reminder-days", [7, 1], region=region)
        days_away = (job.start_date - today).days
        mark = counting_down(days_away, offsets, window)
        if mark is None:
            continue
        person = assignment.teacher.person
        counted = {0: "today", 1: "tomorrow"}.get(days_away, f"in {days_away} days")
        context = wording.context_for(
            program, person, seat=job.label, starts_in=counted, group_start=f"{job.start_date:%a %d %b}",
            link=channels.site_url("/my/calendar/"),
        )
        row = queue(
            Notification.Kind.PROGRAM_REMINDER,
            person,
            **worded("job_reminder", context),
            scheduled_for=at_local_hour(today, region=region),
            program=program,
            dedupe_key=f"job-reminder:{assignment.pk}:{mark}",
        )
        queued += bool(row)
    return queued


# A program marked weblisted within this long of being added was added already weblisted.
ADDED_WEBLISTED = timedelta(minutes=1)


def queue_weblisted(today=None):
    """Tell the program's people once it appears publicly on isha.co.

    Only when somebody marked it weblisted after it was added. A program that came in
    already weblisted — every program the schedule import brings, which stamps the
    import's own moment just before it adds each one — is not news to anybody.
    """
    from django.db.models import F

    today = today or timezone.localdate()
    since = timezone.now() - timedelta(days=7)
    queued = 0

    programs = Program.objects.filter(
        weblisted_at__isnull=False,
        weblisted_at__gte=since,
        weblisted_at__gt=F("created_at") + ADDED_WEBLISTED,
        start_date__gte=today,
    ).select_related("program_type", "centre", "venue", "language")

    for program in programs:
        for person in program_audience(program):
            words = worded("weblisted", wording.context_for(program, person, link=program.event_link))
            row = queue(
                Notification.Kind.WEBLISTED,
                person,
                **words,
                scheduled_for=timezone.now(),
                program=program,
                dedupe_key=f"weblisted:{program.pk}:{person.pk}",
            )
            queued += bool(row)
    return queued


def invitation_context(invitation):
    from .inviting import setup_day

    slot = invitation.teacher_slot
    job = slot.support_job if slot.support_job_id else None
    setup = None if job else setup_day(invitation.teacher, invitation.program)
    extra = {}
    if job is not None:
        extra = {
            "job": f"This is the {job.label}, from {wording.day(job.start_date)} to {wording.day(job.end_date)}. It is online.",
            "dates": f"{job.start_date:%d %b} to {job.end_date:%d %b %Y}"
            if job.start_date != job.end_date
            else job.start_date.strftime("%d %b %Y"),
        }
    return wording.context_for(
        invitation.program,
        invitation.teacher.person,
        role_word=role_word_for(invitation.teacher, slot.required_training),
        role=slot.get_role_display().lower(),
        deadline=wording.deadline_words(invitation.deadline_at),
        setup=f"Setup is on {wording.day(setup)}, in the afternoon." if setup else "",
        **extra,
    )


def role_word_for(teacher, required_training=None):
    from .briefing import role_word

    return role_word(teacher=teacher, required_training=required_training)


def invitation_message(invitation, channel=wording.CHAT):
    """The invitation's words, as the bot shows them when somebody asks for their list."""
    return wording.compose("invitation", invitation_context(invitation))[channel][1]


def invitation_actions(invitation):
    """Accept answers inside Telegram. Decline opens a page, because it needs a reason."""
    accept = channels.site_url(f"/reply/{invitation.token}/accept/")
    decline = channels.site_url(f"/reply/{invitation.token}/decline/")
    return [
        Action("Accept", url=accept, callback=f"inv:accept:{invitation.pk}"),
        Action("Can't make it", url=decline),
    ]


def queue_invitation(invitation):
    """Queue the invitation itself, to go out immediately, on Telegram and by email."""
    return queue_everywhere(
        Notification.Kind.INVITATION,
        invitation.teacher.person,
        **worded("invitation", invitation_context(invitation)),
        scheduled_for=timezone.now(),
        program=invitation.program,
        invitation=invitation,
        dedupe_key=f"invitation:{invitation.pk}",
    )


def queue_invitation_nudges(now=None):
    """Nudge unanswered invitations on the configured days, never past the deadline."""
    now = now or timezone.now()
    queued = 0

    # A quarter plan's requests are nudged together, once per bundle (core/quarterplan.py).
    pending = Invitation.objects.filter(
        status=Invitation.Status.PENDING, sent_at__isnull=False, auto_planned=False, bundle__isnull=True
    ).select_related(
        "teacher__person",
        "teacher_slot",
        "teacher_slot__program",
        "teacher_slot__program__program_type",
        "teacher_slot__program__centre",
        "teacher_slot__program__venue",
        "teacher_slot__program__language",
    )

    window = catch_up_window(timezone.localdate(now))
    for invitation in pending:
        days_since = (now - invitation.sent_at).days
        region = invitation.teacher_slot.program.region_id
        nudge_days = Setting.get_int_list("invitation-nudge-days", [3, 6], region=region)
        mark = counting_up(days_since, nudge_days, window)
        if mark is None:
            continue
        if invitation.deadline_at and invitation.deadline_at <= now:
            continue
        rows = queue_everywhere(
            Notification.Kind.NUDGE,
            invitation.teacher.person,
            **worded("nudge", invitation_context(invitation)),
            scheduled_for=now,
            program=invitation.program,
            invitation=invitation,
            dedupe_key=f"nudge:{invitation.pk}:{mark}",
        )
        queued += bool(rows)
    return queued


def expire_invitations(now=None):
    """Close invitations past their deadline and offer the next candidate to a human.

    The next name is proposed, never invited. Teacher selection is the one thing the
    region was clear should stay in human hands, so the system's job ends at putting
    the suggestion in front of somebody.
    """
    now = now or timezone.now()
    expired = 0

    # Planned part-time requests are not closed by the clock: see core/autoplan/alerts.py.
    overdue = Invitation.objects.filter(
        status=Invitation.Status.PENDING, deadline_at__isnull=False, deadline_at__lte=now, auto_planned=False
    ).select_related(
        "teacher__person",
        "teacher_slot",
        "teacher_slot__program",
        "teacher_slot__program__program_type",
        "teacher_slot__program__centre",
    )

    for invitation in overdue:
        invitation.expire()
        expired += 1
        queue_proposal(invitation, reason="did not reply in time")
    return expired


def queue_proposal(invitation, reason):
    """Tell whoever does the staffing that a slot is open again, with the next name ready."""
    candidate = invitation.next_shortlist_candidate()
    if candidate:
        next_step = (
            f"Next on the shortlist: {candidate.teacher.person.full_name}. "
            "Open the program to send the invitation."
        )
    else:
        next_step = "The shortlist is empty — open the program to pick someone."
    return queue_slot_open(
        invitation.teacher_slot,
        invitation.teacher,
        reason,
        next_step,
        dedupe=f"proposal:{invitation.pk}",
        invitation=invitation,
    )


def queue_slot_open(slot, teacher, reason, next_step, *, dedupe, invitation=None):
    """The staffing side's email when a slot opens again, however it opened."""
    program = slot.program
    queued = 0
    for person in access.staffing_audience(program):
        row = queue(
            Notification.Kind.PROPOSAL,
            person,
            **worded(
                "proposal",
                wording.context_for(
                    program,
                    person,
                    teacher=teacher.person.full_name,
                    reason=reason,
                    role=slot.get_role_display().lower(),
                    next_step=next_step,
                ),
            ),
            scheduled_for=timezone.now(),
            program=program,
            invitation=invitation,
            dedupe_key=f"{dedupe}:{person.pk}",
            # Somebody has to act on this, so it goes where it can be kept and found
            # again, rather than scrolling away in a chat.
            send_by=Notification.Channel.EMAIL,
        )
        queued += bool(row)
    return queued


def queue_pulled_out(assignment):
    """Tell staffing that a teacher has pulled out, and why.

    An emergency — a week out or closer — goes on every channel they can be reached on,
    because somebody has to act today. An earlier pull-out goes by email.
    """
    program = assignment.teacher_slot.program
    slot = assignment.teacher_slot
    queued = 0
    for person in access.staffing_audience(program):
        context = wording.context_for(
            program,
            person,
            teacher=assignment.teacher.person.full_name,
            reason=assignment.withdrawal_reason,
            role=slot.get_role_display().lower(),
            urgency=(
                f"This is an emergency: the program starts {starts_in(program)}."
                if assignment.is_emergency
                else ""
            ),
        )
        fields = dict(
            **worded("pulled_out", context),
            scheduled_for=timezone.now(),
            program=program,
        )
        key = f"pulled:{assignment.pk}:{person.pk}"
        if assignment.is_emergency:
            queued += bool(
                queue_everywhere(Notification.Kind.PULLED_OUT, person, dedupe_key=key, **fields)
            )
        else:
            queued += bool(
                queue(
                    Notification.Kind.PULLED_OUT,
                    person,
                    dedupe_key=key,
                    send_by=Notification.Channel.EMAIL,
                    **fields,
                )
            )
    return queued


def starts_in(program, today=None):
    days = (program.start_date - (today or timezone.localdate())).days
    return "today" if days <= 0 else "tomorrow" if days == 1 else f"in {days} days"


def queue_no_reply_alerts(now=None):
    """Tell staffing, once, about each request with no answer for five days.

    The teacher has already been nudged; this is for a person to pick up the phone, or
    ask somebody else.
    """
    now = now or timezone.now()
    queued = 0
    # A quarter plan's silent bundles are reported once each, by core/quarterplan.py.
    pending = Invitation.objects.filter(
        status=Invitation.Status.PENDING, sent_at__isnull=False, auto_planned=False, bundle__isnull=True
    ).select_related(
        "teacher__person",
        "teacher_slot",
        "teacher_slot__program",
        "teacher_slot__program__program_type",
        "teacher_slot__program__centre",
        "teacher_slot__program__region",
    )
    for invitation in pending:
        program = invitation.teacher_slot.program
        wait = Setting.get_int("no-reply-alert-days", 5, region=program.region_id)
        days = (now - invitation.sent_at).days
        if days < wait:
            continue
        for person in access.staffing_audience(program):
            context = wording.context_for(
                program,
                person,
                teacher=invitation.teacher.person.full_name,
                role=invitation.teacher_slot.get_role_display().lower(),
                days_waiting=str(days),
                deadline=wording.deadline_words(invitation.deadline_at),
            )
            row = queue(
                Notification.Kind.NO_REPLY,
                person,
                **worded("no_reply", context),
                scheduled_for=now,
                program=program,
                invitation=invitation,
                dedupe_key=f"noreply:{invitation.pk}:{person.pk}",
                send_by=Notification.Channel.EMAIL,
            )
            queued += bool(row)
    return queued


def queue_chat_link(person, provider=ChatAccount.Provider.TELEGRAM):
    """Send someone the one-tap link that connects their chat account.

    Deliberately excluded from the chat channels themselves — this is the message that
    exists *because* we cannot reach them on chat yet.
    """
    from .channels import telegram

    account, _ = ChatAccount.objects.get_or_create(person=person, provider=provider)
    if account.is_linked:
        return None
    token = account.new_link_token()
    url = telegram.link_url(token)
    if not url:
        return None

    body = (
        f"Namaskaram {person.full_name},\n\n"
        "Program invitations, reminders and your schedule can now come to you on "
        "Telegram. Open the link below and press Start — that is the whole setup.\n\n"
        f"{url}\n\n"
        "Afterwards, send /schedule to the bot any time to see what you have coming up. "
        "You will keep receiving email either way."
    ) + signoff(region_of(person))

    return queue(
        Notification.Kind.CHAT_LINK,
        person,
        subject="Connect Telegram for your program schedule",
        body=body,
        scheduled_for=timezone.now(),
        dedupe_key=f"chatlink:{provider}:{person.pk}:{token[:24]}",
    )


def queue_cancellation(program, person):
    """Tell a teacher a program they were on has been cancelled, and they are free."""
    return queue(
        Notification.Kind.CANCELLED,
        person,
        **worded("cancelled", wording.context_for(program, person)),
        scheduled_for=timezone.now(),
        program=program,
        dedupe_key=f"cancelled:{program.pk}:{person.pk}:{timezone.now():%Y%m%d%H%M%S%f}",
    )


# ------------------------------------------------------------- centres and changed dates


def centre_representatives(program):
    """The people who look after the program's centre, and so its venue."""
    if not program.centre_id:
        return []
    people, seen = [], set()
    for row in program.centre.coordinators.filter(
        kind="representative"
    ).select_related("person"):
        if row.person.is_active and row.person_id not in seen:
            seen.add(row.person_id)
            people.append(row.person)
    return people


def venue_reminder_interval(program, today):
    """How many days to wait between reminders for this program, today.

    Weekly as a rule. More often once the venue milestone is close or late — the admin
    sets both gaps, and how close "close" is.
    """
    region = program.region_id
    every = max(1, Setting.get_int("venue-reminder-every-days", 7, region=region))
    urgent_every = max(1, Setting.get_int("venue-reminder-urgent-every-days", 2, region=region))
    urgent_within = Setting.get_int("venue-reminder-urgent-within-days", 14, region=region)

    stage = program.stage_statuses.filter(process_stage__code="venue_confirmation").first()
    due = stage.due_date if stage and stage.due_date else program.start_date - timedelta(weeks=4)
    return urgent_every if (due - today).days <= urgent_within else every


def venue_reminder_within(region=None):
    """How many days ahead a missing venue is worth a reminder."""
    return Setting.get_int("venue-reminder-within-days", 60, region=region)


def venue_lines(programs, today):
    """One line per program, soonest first: '• IEW at Noida — Sat 14 Nov 2026, in 30 days'."""
    lines = []
    for program in programs:
        days_left = (program.start_date - today).days
        counted = {0: "today", 1: "tomorrow"}.get(days_left, f"in {days_left} days")
        lines.append(f"• {describe(program)} — {wording.day(program.start_date)}, {counted}")
    return "\n".join(lines)


def queue_venue_reminders(today=None):
    """Remind each centre representative, in one summary, of programs still with no venue.

    Only programs starting in the next ``venue-reminder-within-days`` (60): further out,
    the hall is not yet urgent, and the whole schedule at once would bury the near ones.

    One message per person lists them all, soonest first. It goes as soon as there is
    something new in it — a program just added, or just come within range — and
    otherwise at the gap from :func:`venue_reminder_interval`: weekly, or more often
    while any of them is close to its venue milestone. By Telegram and email both.
    """
    from . import lifecycle
    from .models.places import team_name

    today = today or timezone.localdate()
    reach = widest("venue-reminder-within-days", 60)
    programs = (
        Program.objects.filter(
            start_date__gte=today,
            start_date__lte=today + timedelta(days=reach),
            venue__isnull=True,
            centre__isnull=False,
        )
        .exclude(status__in=[Program.Status.COMPLETED, Program.Status.CANCELLED])
        .select_related("program_type", "centre", "language", "region")
        .order_by("start_date", "pk")
    )
    owed, people = {}, {}
    for program in programs:
        within = venue_reminder_within(program.region_id)
        if (program.start_date - today).days > within or lifecycle.ticks(program)["venue"]:
            continue
        in_range_from = program.start_date - timedelta(days=within)
        for person in centre_representatives(program):
            people[person.pk] = person
            owed.setdefault(person.pk, []).append((program, in_range_from))

    queued = 0
    for person_pk, rows in owed.items():
        person = people[person_pk]
        last = (
            Notification.objects.filter(kind=Notification.Kind.VENUE_REMINDER, person=person)
            .order_by("-scheduled_for")
            .only("scheduled_for", "queued_at")
            .first()
        )
        if last is not None:
            last_day = timezone.localdate(last.scheduled_for)
            gap = min(venue_reminder_interval(program, today) for program, _ in rows)
            news = any(
                program.created_at > last.queued_at or in_range_from > last_day
                for program, in_range_from in rows
            )
            if (today - last_day).days < gap and not news:
                continue
        listed = [program for program, _ in rows]
        soonest = listed[0]
        context = {
            **wording.person_context(person),
            "team": team_name(soonest.region if soonest.region_id else None),
            "count": f"{len(listed)} program{'' if len(listed) == 1 else 's'}",
            "programs": venue_lines(listed, today),
        }
        sent = queue_everywhere(
            Notification.Kind.VENUE_REMINDER,
            person,
            **worded("venue_reminder", context),
            scheduled_for=at_local_hour(today, region=soonest.region),
            dedupe_key=f"venue:{person.pk}:{today.isoformat()}",
        )
        queued += bool(sent)
    return queued


def queue_dates_changed(program, before):
    """Tell whoever does the staffing that a staffed program's dates have moved."""
    queued = 0
    for person in access.staffing_audience(program):
        row = queue(
            Notification.Kind.DATES_CHANGED,
            person,
            **worded("dates_changed", wording.context_for(program, person, old_dates=before)),
            scheduled_for=timezone.now(),
            program=program,
            # Stamped with the moment, not the dates: moving a program there and back is
            # two changes, and staffing should hear about both.
            dedupe_key=f"dates:{program.pk}:{person.pk}:{timezone.now():%Y%m%d%H%M%S%f}",
            send_by=Notification.Channel.EMAIL,
        )
        queued += bool(row)
    return queued


def queue_reconfirm(assignment, before):
    """Ask a teacher who already said yes whether the new dates still work for them."""
    program = assignment.teacher_slot.program
    person = assignment.teacher.person
    return queue_everywhere(
        Notification.Kind.RECONFIRM,
        person,
        **worded("reconfirm", wording.context_for(program, person, old_dates=before)),
        scheduled_for=timezone.now(),
        program=program,
        dedupe_key=f"reconfirm:{assignment.pk}:{assignment.reconfirm_token[:16]}",
    )


def queue_back_on(assignment):
    """A cancelled program is back on: ask a teacher who was on it whether they can come.

    Same Yes / No buttons as for new dates, so the answer takes the same road: Yes keeps
    the seat, No frees it and tells staffing.
    """
    program = assignment.teacher_slot.program
    person = assignment.teacher.person
    return queue_everywhere(
        Notification.Kind.RECONFIRM,
        person,
        **worded("back_on", wording.context_for(program, person)),
        scheduled_for=timezone.now(),
        program=program,
        dedupe_key=f"backon:{assignment.pk}:{assignment.reconfirm_token[:16]}",
    )


def queue_new_dates_invitation(invitation, before):
    """An invitation still waiting for an answer, sent again with the program's new dates
    and a new deadline. The links in the first one keep working and show the new dates."""
    return queue_everywhere(
        Notification.Kind.INVITATION,
        invitation.teacher.person,
        **worded("invitation_new_dates", {**invitation_context(invitation), "old_dates": before}),
        scheduled_for=timezone.now(),
        program=invitation.program,
        invitation=invitation,
        dedupe_key=f"invitation:{invitation.pk}:moved:{timezone.now():%Y%m%d%H%M%S%f}",
    )


def reconfirm_actions(assignment):
    yes = channels.site_url(f"/reconfirm/{assignment.reconfirm_token}/yes/")
    no = channels.site_url(f"/reconfirm/{assignment.reconfirm_token}/no/")
    return [
        Action("Yes, I can still come", url=yes, callback=f"rec:yes:{assignment.pk}"),
        Action("No, I cannot", url=no, callback=f"rec:no:{assignment.pk}"),
    ]


def queue_slot_freed(assignment, reason):
    """Tell whoever does the staffing that a teacher has stepped off a slot."""
    return queue_slot_open(
        assignment.teacher_slot,
        assignment.teacher,
        reason,
        "The slot is open again — open the program to choose someone.",
        dedupe=f"freed:{assignment.pk}",
    )


def queue_sign_in(person, chat_allowed=False):
    """A one-tap sign-in link, to go out at once.

    The link is not in the stored body — :func:`render` adds it as the message is sent —
    so nobody reading the message log can use it. No dedupe key: every request is its
    own message, and an old link is spent the moment a newer one is used.
    """
    body = (
        f"Namaskaram {person.full_name},\n\n"
        "Here is your link to sign in to Isha program scheduling. It works once, and "
        "only for the next 4 hours. If you did not ask for it, you can ignore this."
    ) + signoff(region_of(person))
    return queue(
        Notification.Kind.SIGN_IN,
        person,
        subject="Your sign-in link",
        body=body,
        scheduled_for=timezone.now(),
        dedupe_key="",
        send_by="" if chat_allowed else Notification.Channel.EMAIL,
    )


def queue_all(today=None):
    """Every sweep, in one call. What the cron actually runs.

    Statuses go first: a program that became Completed overnight should not then be
    sent a reminder about itself.
    """
    from . import feedback, lifecycle
    from .autoplan import alerts as autoplan_alerts

    today = today or timezone.localdate()
    done = {
        "statuses brought up to date": lifecycle.sync_all(today),
        "venue reminders": queue_venue_reminders(today),
        "stage alerts": queue_stage_alerts(today),
        "program reminders": queue_program_reminders(today),
        "job reminders": queue_job_reminders(today),
        "weblisted": queue_weblisted(today),
        "invitation nudges": queue_invitation_nudges(),
        "invitations expired": expire_invitations(),
        "no-reply alerts": queue_no_reply_alerts(),
        "feedback requests and reminders": feedback.queue_reminders(today),
    }
    done.update({f"part-time plan: {k}": v for k, v in autoplan_alerts.run(today).items()})
    from . import quarterplan

    done.update({f"quarter plan: {k}": v for k, v in quarterplan.run().items()})
    from . import optin

    done["opt-in seats still empty, staffing told"] = optin.queue_empty_alerts(today)
    done["WhatsApp groups with empty seats, staffing told"] = optin.queue_group_alerts(today)
    # Last, so that a run which broke part-way is not counted as a day that ran.
    DailyTally.add(DailyTally.SWEEP, today)
    return done


# ----------------------------------------------------------------------------- sending

# Messages somebody is waiting on, or that cannot wait a day. They go first, and may use
# the tenth of the day's email limit that is kept back (see core/channels/email.py).
URGENT = {
    Notification.Kind.SIGN_IN,
    Notification.Kind.INVITATION,
    Notification.Kind.RECONFIRM,
    Notification.Kind.CANCELLED,
    Notification.Kind.CHAT_LINK,
}

# Held for the email limit until this hour the next morning: early, but not at midnight.
HELD_UNTIL_HOUR = 6


def render(notification):
    """A stored row turned into something a channel can deliver.

    Buttons are worked out at send time rather than stored, because an invitation's
    accept link is derived from the invitation and would only go stale in a text field.
    """
    actions = []
    if notification.kind == Notification.Kind.SIGN_IN:
        from . import signin

        login = getattr(notification.person, "login", None)
        if login is not None:
            actions = [Action("Sign in", url=signin.link_for(login.user))]
    elif notification.kind == Notification.Kind.RECONFIRM and notification.program_id:
        assignment = Assignment.objects.filter(
            teacher__person=notification.person,
            teacher_slot__program_id=notification.program_id,
            withdrawn_at__isnull=True,
            reconfirm_requested_at__isnull=False,
        ).first()
        if assignment is not None:
            actions = reconfirm_actions(assignment)
    elif notification.invitation_id and notification.kind in {
        Notification.Kind.INVITATION,
        Notification.Kind.NUDGE,
        Notification.Kind.PT_REMINDER,
    }:
        if notification.invitation.is_open:
            actions = invitation_actions(notification.invitation)
            if notification.invitation.auto_planned:
                actions.append(
                    Action(
                        "Ask for a centre change",
                        url=channels.site_url(f"/reply/{notification.invitation.token}/centre/"),
                    )
                )
    elif notification.kind == Notification.Kind.PT_SWAP_ASK:
        from .models import CentreChangeRequest

        request = CentreChangeRequest.objects.filter(
            swap_with__teacher__person=notification.person,
            status=CentreChangeRequest.Status.SWAP_ASKED,
            swap_with__teacher_slot__program_id=notification.program_id,
        ).first()
        if request is not None:
            actions = [Action("Answer", url=channels.site_url(f"/swap/{request.token}/"))]
    elif notification.kind in {
        Notification.Kind.PT_SAID_NO,
        Notification.Kind.PT_AT_RISK,
        Notification.Kind.PT_COORDINATOR,
    }:
        actions = [Action("Open Today", url=channels.site_url("/staffing/"))]
    elif notification.kind in {Notification.Kind.QUARTER_PLAN, Notification.Kind.QUARTER_NUDGE}:
        from . import quarterplan

        bundle = quarterplan.bundle_for_notification(notification)
        if bundle is not None and bundle.open_invitations.exists():
            actions = [Action("See my programs", url=quarterplan.bundle_link(bundle))]
    elif notification.kind == Notification.Kind.QUARTER_DATES:
        actions = [Action("Open my calendar", url=channels.site_url("/my/calendar/"))]
    elif notification.kind == Notification.Kind.QUARTER_AT_RISK:
        actions = [Action("Open the quarter plan", url=channels.site_url("/plan/quarter/"))]
    elif notification.kind == Notification.Kind.FEEDBACK and notification.program_id:
        from .models import Feedback

        feedback = Feedback.objects.filter(
            assignment__teacher__person=notification.person,
            assignment__teacher_slot__program_id=notification.program_id,
        ).first()
        if feedback is not None:
            label = "Change my feedback" if feedback.is_shared else "Share feedback"
            actions = [Action(label, url=channels.site_url(f"/feedback/{feedback.token}/"))]
    elif notification.kind == Notification.Kind.VENUE_REMINDER and not notification.program_id:
        actions = [Action("Add the venues", url=channels.site_url("/"))]
    elif notification.kind == Notification.Kind.FEEDBACK_MISSING and notification.program_id:
        actions = [
            Action(
                "Open the feedback",
                url=channels.site_url(f"/feedback/?program={notification.program_id}"),
            )
        ]
    elif notification.program_id:
        actions = [
            Action(
                "Open the program",
                url=channels.site_url(f"/programs/{notification.program_id}/"),
            )
        ]
    return Message(
        subject=notification.subject,
        body=notification.body,
        actions=actions,
        urgent=notification.kind in URGENT,
    )


def render_for(notification):
    """A function giving the message for each channel, for the channel layer to call.

    Worked out per channel because the words differ: the chat template is shorter and
    may carry emojis. A row queued before templates existed has no chat wording, and
    goes out in its email wording everywhere, as it always did.
    """
    base = render(notification)
    email_actions = base.actions

    def message_for(channel_name):
        if channel_name == Notification.Channel.EMAIL:
            return Message(subject=base.subject, body=base.body, actions=email_actions, urgent=base.urgent)
        if not notification.chat_body:
            return base
        return Message(
            subject=notification.chat_subject,
            body=notification.chat_body,
            actions=base.actions,
            urgent=base.urgent,
        )

    return message_for


# A send that breaks is tried again: after 5 minutes, then 15, 45, 135 and 405 — about
# ten hours in all, long enough to ride out a mail server outage or a day's quota
# running out overnight. After the sixth try it is marked Failed and the admins are told.
MAX_TRIES = 6
FIRST_WAIT = timedelta(minutes=5)

# A run that took a message and then died never marks it. Half an hour is far longer
# than any one send takes, so a message still "Sending" after that is picked up again.
INTERRUPTED_AFTER = timedelta(minutes=30)

# Messages about a particular day. More than a day late they would say something
# untrue — "starts in 3 days", "is due in 7 days" — so they are called off instead.
DAY_BOUND = {
    Notification.Kind.PROGRAM_REMINDER,
    Notification.Kind.STAGE_DUE,
    Notification.Kind.VENUE_REMINDER,
    Notification.Kind.NUDGE,
    Notification.Kind.SIGN_IN,
    Notification.Kind.OPEN_CALL,
}
LATE_BY = timedelta(hours=24)

# Messages that only make sense before the program begins.
BEFORE_START = {
    Notification.Kind.PROGRAM_REMINDER,
    Notification.Kind.VENUE_REMINDER,
    Notification.Kind.WEBLISTED,
}


def out_of_date(notification, now):
    """Why this message should no longer go, or "" if it still should."""
    kind = notification.kind
    invitation = notification.invitation if notification.invitation_id else None
    if invitation is not None and kind in {
        Notification.Kind.INVITATION,
        Notification.Kind.NUDGE,
        Notification.Kind.PT_REMINDER,
    }:
        if not invitation.is_open or (invitation.deadline_at and invitation.deadline_at <= now):
            return "Not sent: the invitation had already closed."
    program = notification.program if notification.program_id else None
    if program is not None and program.status == Program.Status.CANCELLED \
            and kind != Notification.Kind.CANCELLED:
        return "Not sent: the program was cancelled."
    if program is not None and kind in BEFORE_START \
            and program.start_date < timezone.localdate(now):
        return "Not sent: the program had already started."
    if kind in DAY_BOUND and now - notification.scheduled_for > LATE_BY:
        due = timezone.localtime(notification.scheduled_for).strftime("%d %b")
        return f"Not sent: it was due on {due} and was more than a day late."
    return ""


def attempt(notification, now=None):
    """Try to deliver one row. Returns ``(outcome, channel)``.

    The outcome is one of ``sent``, ``skipped`` (nobody to send to), ``retrying``,
    ``failed``, ``out_of_date``, ``held`` (today's email limit is used up), or
    ``taken`` (another run already has it).
    """
    now = now or timezone.now()
    if not notification.claim(now):
        return "taken", None
    reason = out_of_date(notification, now)
    if reason:
        notification.call_off(reason)
        return "out_of_date", None
    try:
        message = render_for(notification)
        used = channels.deliver(
            message,
            notification.person,
            order=[notification.send_by] if notification.send_by else None,
        )
    except DailyLimitReached:
        # Not a failed try: nothing broke. It waits for tomorrow's allowance.
        tomorrow = timezone.localdate(now) + timedelta(days=1)
        notification.try_again_at(
            at_local_hour(tomorrow, hour=HELD_UNTIL_HOUR),
            "Waiting: today's email limit is used up. It goes tomorrow morning.",
        )
        return "held", None
    except DeliveryFailed as exc:
        notification.attempts += 1
        if notification.attempts >= MAX_TRIES:
            notification.mark_failed(f"Gave up after {MAX_TRIES} tries. Last time: {exc}")
            return "failed", None
        when = now + FIRST_WAIT * 3 ** (notification.attempts - 1)
        notification.try_again_at(
            when,
            f"Try {notification.attempts} of {MAX_TRIES} did not go through: {exc}. "
            f"Trying again at {timezone.localtime(when):%d %b, %I:%M %p}.",
        )
        return "retrying", None
    except Undeliverable as exc:
        notification.mark_skipped(str(exc))
        return "skipped", None
    except Exception as exc:  # noqa: BLE001 — recorded on the row, not raised at cron
        # Not a channel problem — a template or a bug. Trying again would only repeat it.
        logger.exception("notification %s failed", notification.pk)
        notification.mark_failed(exc)
        return "failed", None
    notification.mark_sent(used)
    return "sent", used


def send_one(notification):
    """Deliver a single queued row and record what happened to it.

    Returns the channel it went by, or ``None`` if it did not go now.
    """
    _outcome, used = attempt(notification)
    return used


def pick_up_interrupted(now):
    """Put back in the queue anything a run took and never finished."""
    return Notification.objects.filter(
        status=Notification.Status.SENDING, last_tried_at__lt=now - INTERRUPTED_AFTER
    ).update(status=Notification.Status.SCHEDULED)


def send_due(limit=200, now=None):
    """Send everything that has come due, urgent messages first. Returns a count per outcome."""
    now = now or timezone.now()
    pick_up_interrupted(now)
    due = (
        Notification.objects.filter(status=Notification.Status.SCHEDULED, scheduled_for__lte=now)
        .filter(Q(retry_at__isnull=True) | Q(retry_at__lte=now))
        .annotate(
            urgency=Case(
                When(kind__in=URGENT, then=Value(0)), default=Value(1), output_field=IntegerField()
            )
        )
        .order_by("urgency", "scheduled_for", "pk")
        .select_related("person", "program", "invitation")[:limit]
    )

    tally = {
        "sent": 0, "skipped": 0, "failed": 0, "retrying": 0, "out_of_date": 0, "held": 0,
        "by_channel": {},
    }
    from .channels.email import one_connection

    # One connection to the mail server for the whole run. It is opened only when the
    # first email actually goes, so a run with nothing to email never signs in.
    with one_connection():
        for notification in due:
            outcome, used = attempt(notification, now)
            if outcome == "sent":
                tally["sent"] += 1
                tally["by_channel"][used] = tally["by_channel"].get(used, 0) + 1
            elif outcome in tally:
                tally[outcome] += 1
    return tally


def queue_failure_alert(now=None):
    """Tell the admins, by email and at most once a day, that messages failed.

    Counts what was given up on in the last day. Skipped messages are not counted: those
    are people with no contact details, which the message log already shows.
    """
    from .models import Login

    now = now or timezone.now()
    failed = Notification.objects.filter(
        status=Notification.Status.FAILED, last_tried_at__gte=now - timedelta(days=1)
    ).exclude(kind=Notification.Kind.SEND_FAILURES)
    count = failed.count()
    if not count:
        return 0
    kinds = {}
    for row in failed:
        label = row.get_kind_display()
        kinds[label] = kinds.get(label, 0) + 1
    latest = failed.order_by("-last_tried_at").first()
    lines = "\n".join(f"• {label}: {n}" for label, n in sorted(kinds.items()))
    body = (
        f"{count} message{'' if count == 1 else 's'} could not be sent in the last day, "
        "even after trying again for several hours.\n\n"
        f"{lines}\n\n"
        f"The latest reason: {latest.error[:300]}\n\n"
        "Each one and its reason is in Settings → Message log, under Failed:\n"
        f"{channels.site_url('/notifications/?status=failed')}"
    ) + signoff()
    queued = 0
    admins = Login.objects.filter(
        role=Login.Role.ADMIN, person__is_active=True, user__is_active=True
    ).exclude(person__email="").select_related("person")
    for login in admins:
        row = queue(
            Notification.Kind.SEND_FAILURES,
            login.person,
            subject=f"{count} message{'' if count == 1 else 's'} could not be sent",
            body=body,
            scheduled_for=now,
            dedupe_key=f"send-failures:{timezone.localdate(now)}:{login.person_id}",
            send_by=Notification.Channel.EMAIL,
        )
        queued += bool(row)
    return queued
