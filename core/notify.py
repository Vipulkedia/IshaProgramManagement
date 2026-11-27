"""The notification engine: what to say, who to say it to, and when.

Two halves, kept apart on purpose.

**Queueing** works out which messages *ought* to exist and writes them as scheduled
rows. It is a sweep over the whole database, not an event handler, so it is idempotent
and can be rerun as often as anyone likes — every row carries a ``dedupe_key``
describing what it is about ("the 7-day reminder to person 12 about program 340"), and
a unique index makes a second attempt to queue the same thing a no-op. That means the
system recovers by itself: a cron that did not run for two days catches up on the next
tick, and a program whose dates move gets new reminders without anyone cancelling the
old ones by hand.

**Sending** takes rows that have come due and hands them to the channel layer, which
decides between Telegram and email. Nothing here knows which it will be.

Every offset — reminder days, nudge days, how long an invitation lives — comes from the
``Setting`` table, so the region tunes its own timings in the admin.
"""

import logging
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from . import access, channels, wording
from .channels import Action, Message, Undeliverable
from .models import (
    Assignment,
    ChatAccount,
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


# --------------------------------------------------------------------------- wording


def describe(program):
    where = program.centre.name if program.centre else "region-wide"
    return f"{program.program_type.name} at {where}"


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
        f"Program: {program.program_type.name}",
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
    two crons running at once cannot double-send.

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

    for status in pending:
        region = status.program.region
        lead_days = Setting.get_int("stage-alert-lead-days", 7, region=region)
        days_left = (status.due_date - today).days
        if days_left == lead_days:
            moment, tag, urgency = (
                at_local_hour(today, region=region),
                "lead",
                f"is due in {days_left} days",
            )
        elif days_left == 0:
            moment, tag, urgency = at_local_hour(today, region=region), "due", "is due today"
        elif days_left < 0:
            # One chase per week once late, not one a day — a daily alert about the
            # same overdue milestone trains people to ignore the whole channel.
            if abs(days_left) % 7 != 0:
                continue
            moment, tag, urgency = (
                at_local_hour(today, region=region),
                f"late{abs(days_left)}",
                f"is {abs(days_left)} days late",
            )
        else:
            continue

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

    for program in programs:
        region = program.region
        if not Setting.get_bool("program-reminders-on", True, region=region):
            continue
        offsets = Setting.get_int_list("program-reminder-days", [28, 14, 7, 3, 1], region=region)
        days_away = (program.start_date - today).days
        if days_away not in offsets:
            continue
        counted = "tomorrow" if days_away == 1 else f"in {days_away} days"
        for person in program_audience(program):
            words = worded("program_reminder", wording.context_for(program, person, starts_in=counted))
            row = queue(
                Notification.Kind.PROGRAM_REMINDER,
                person,
                **words,
                scheduled_for=at_local_hour(today, region=region),
                program=program,
                dedupe_key=f"reminder:{program.pk}:{person.pk}:{days_away}",
            )
            queued += bool(row)
    return queued


def queue_weblisted(today=None):
    """Tell the program's people once it appears publicly on isha.co."""
    today = today or timezone.localdate()
    since = timezone.now() - timedelta(days=7)
    queued = 0

    programs = Program.objects.filter(
        weblisted_at__isnull=False, weblisted_at__gte=since, start_date__gte=today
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

    pending = Invitation.objects.filter(
        status=Invitation.Status.PENDING, sent_at__isnull=False
    ).select_related(
        "teacher__person",
        "teacher_slot",
        "teacher_slot__program",
        "teacher_slot__program__program_type",
        "teacher_slot__program__centre",
        "teacher_slot__program__venue",
        "teacher_slot__program__language",
    )

    for invitation in pending:
        days_since = (now - invitation.sent_at).days
        region = invitation.teacher_slot.program.region_id
        if days_since not in Setting.get_int_list("invitation-nudge-days", [3, 6], region=region):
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
            dedupe_key=f"nudge:{invitation.pk}:{days_since}",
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

    overdue = Invitation.objects.filter(
        status=Invitation.Status.PENDING, deadline_at__isnull=False, deadline_at__lte=now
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
    pending = Invitation.objects.filter(
        status=Invitation.Status.PENDING, sent_at__isnull=False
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


def queue_venue_reminders(today=None):
    """Remind each centre representative of upcoming programs that still have no venue.

    A program with no venue is the representative's top job, so the first reminder goes
    the day the program is added, then at the gap from :func:`venue_reminder_interval`.
    By Telegram and email both.
    """
    from . import lifecycle

    today = today or timezone.localdate()
    queued = 0
    programs = (
        Program.objects.filter(start_date__gte=today, venue__isnull=True, centre__isnull=False)
        .exclude(status__in=[Program.Status.COMPLETED, Program.Status.CANCELLED])
        .select_related("program_type", "centre", "language", "region")
    )
    for program in programs:
        if lifecycle.ticks(program)["venue"]:
            continue
        gap = venue_reminder_interval(program, today)
        days_left = (program.start_date - today).days
        for person in centre_representatives(program):
            last = (
                Notification.objects.filter(
                    kind=Notification.Kind.VENUE_REMINDER, program=program, person=person
                )
                .order_by("-scheduled_for")
                .values_list("scheduled_for", flat=True)
                .first()
            )
            if last and (today - timezone.localtime(last).date()).days < gap:
                continue
            rows = queue_everywhere(
                Notification.Kind.VENUE_REMINDER,
                person,
                **worded("venue_reminder", wording.context_for(program, person, days_left=days_left)),
                scheduled_for=at_local_hour(today, region=program.region),
                program=program,
                dedupe_key=f"venue:{program.pk}:{person.pk}:{today.isoformat()}",
            )
            queued += bool(rows)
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
        "only for the next few days. If you did not ask for it, you can ignore this."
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

    return {
        "statuses brought up to date": lifecycle.sync_all(today),
        "venue reminders": queue_venue_reminders(today),
        "stage alerts": queue_stage_alerts(today),
        "program reminders": queue_program_reminders(today),
        "weblisted": queue_weblisted(today),
        "invitation nudges": queue_invitation_nudges(),
        "invitations expired": expire_invitations(),
        "no-reply alerts": queue_no_reply_alerts(),
        "feedback requests and reminders": feedback.queue_reminders(today),
    }


# ----------------------------------------------------------------------------- sending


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
    }:
        if notification.invitation.is_open:
            actions = invitation_actions(notification.invitation)
    elif notification.kind == Notification.Kind.FEEDBACK and notification.program_id:
        from .models import Feedback

        feedback = Feedback.objects.filter(
            assignment__teacher__person=notification.person,
            assignment__teacher_slot__program_id=notification.program_id,
        ).first()
        if feedback is not None:
            label = "Change my feedback" if feedback.is_shared else "Share feedback"
            actions = [Action(label, url=channels.site_url(f"/feedback/{feedback.token}/"))]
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
    return Message(subject=notification.subject, body=notification.body, actions=actions)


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
            return Message(subject=base.subject, body=base.body, actions=email_actions)
        if not notification.chat_body:
            return base
        return Message(subject=notification.chat_subject, body=notification.chat_body, actions=base.actions)

    return message_for


def send_one(notification):
    """Deliver a single queued row and record what happened to it."""
    message = render_for(notification)
    try:
        used = channels.deliver(
            message,
            notification.person,
            order=[notification.send_by] if notification.send_by else None,
        )
    except Undeliverable as exc:
        notification.mark_skipped(str(exc))
        return None
    except Exception as exc:  # noqa: BLE001 — recorded on the row, not raised at cron
        logger.exception("notification %s failed", notification.pk)
        notification.mark_failed(exc)
        return None
    notification.mark_sent(used)
    return used


def send_due(limit=200, now=None):
    """Send everything that has come due. Returns a count per outcome."""
    now = now or timezone.now()
    due = Notification.objects.filter(
        status=Notification.Status.SCHEDULED, scheduled_for__lte=now
    ).select_related("person", "program", "invitation")[:limit]

    tally = {"sent": 0, "skipped": 0, "failed": 0, "by_channel": {}}
    for notification in due:
        used = send_one(notification)
        if used:
            tally["sent"] += 1
            tally["by_channel"][used] = tally["by_channel"].get(used, 0) + 1
        elif notification.status == Notification.Status.SKIPPED:
            tally["skipped"] += 1
        else:
            tally["failed"] += 1
    return tally
