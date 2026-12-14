"""Opt-in seats: part-timers take them from their own calendar (14 Dec 2026).

Some seats are neither planned nor picked by a coordinator. A part-timer who wants one
presses "I'll take this" on their calendar and it is theirs at once — first come, first
served — and the staffing coordinators are told (docs/ie-staffing-plan-dec-2026.md):

- practice correction support on the last day of an IE 4D, IE 7D, Shoonya Intensive or
  Guru Pooja;
- an IE program's extra Supporting seats (its first one is the coordinator's pick);
- an IEO's Pre-Step 7 WhatsApp group and Pre-Step 7 webinar.

The seat says so itself (``TeacherSlot.opt_in``). Taking one goes through the same
invitation and assignment as any other seat, so pulling out, reminders, targets and the
history all work unchanged. The hard rules still hold: the seat's training, region and
language; not on another program that day; not away (for a short job); no more WhatsApp
groups at once than the rule ``pt-groups-at-once`` allows.

Opt-in seats are never a must: an empty one never makes a program short or holds it
up (user, 14 Dec 2026). If a region wants it, seats nobody has taken some days before
(``pt-opt-in-alert-days``, 0 = off, the starting value) are flagged to staffing once.
"""

from datetime import timedelta

from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from . import access, channels, inviting, notify, wording
from .models import Assignment, Invitation, Notification, Program, StaffingEvent, Teacher, TeacherSlot
from .models.catalog import GROUP_JOBS

LIVE = [Invitation.Status.DRAFT, Invitation.Status.PENDING]


def is_empty(slot):
    """Nobody on it, asked for it or drafted for it."""
    return not any(a.withdrawn_at is None for a in slot.assignments.all()) and not slot.invitations.filter(
        status__in=LIVE
    ).exists()


def groups_at_once(teacher, start, end, exclude_slot=None):
    """How many WhatsApp groups the teacher is in, or lined up for, on overlapping days."""
    seats = TeacherSlot.objects.filter(
        support_job__kind__in=GROUP_JOBS,
        support_job__start_date__lte=end,
        support_job__end_date__gte=start,
    ).exclude(program__status=Program.Status.CANCELLED)
    if exclude_slot is not None:
        seats = seats.exclude(pk=exclude_slot.pk)
    held = Assignment.objects.filter(teacher=teacher, withdrawn_at__isnull=True, teacher_slot__in=seats)
    asked = Invitation.objects.filter(teacher=teacher, status__in=LIVE, teacher_slot__in=seats)
    return len(set(held.values_list("teacher_slot__support_job_id", flat=True)) | set(
        asked.values_list("teacher_slot__support_job_id", flat=True)
    ))


def group_limit(region_id):
    from .autoplan import rules

    return rules.get("pt-groups-at-once", region_id)


def second_person(phrase):
    """"is already on…" -> "are already on…", for a message to the teacher."""
    for third, second in (("is ", "are "), ("does ", "do "), ("serves ", "serve ")):
        if phrase.startswith(third):
            return second + phrase[len(third):]
    return phrase


def why_not(teacher, slot, today=None):
    """Why this part-timer cannot take this opt-in seat, or "" if they can."""
    today = today or timezone.localdate()
    program = slot.program
    if not slot.opt_in:
        return "That seat is not one you can take yourself."
    if teacher.commitment != Teacher.Commitment.PART_TIME:
        return "These seats are for part-time Ishangas."
    if program.status == Program.Status.CANCELLED:
        return "That program has been cancelled."
    if slot.starts < today:
        return "That has already started."
    if not is_empty(slot):
        return "Somebody has just taken that seat."
    problem = inviting.blocks(teacher, slot)
    if problem:
        return f"You can't take this one: you {second_person(problem)}."
    if inviting.is_away_for(teacher, slot):
        return "You marked those days away. Take the days away off first if you can do it."
    if inviting.opt_out_for(teacher, program) is not None:
        return "You said you can't do this program. Press Undo on it first."
    job = slot.support_job
    if job is not None:
        if job.seats.filter(assignments__teacher=teacher, assignments__withdrawn_at__isnull=True).exists():
            return "You already have a seat on this."
        if job.kind in GROUP_JOBS:
            most = group_limit(program.region_id)
            if groups_at_once(teacher, job.start_date, job.end_date) >= most:
                return f"You are already in {most} WhatsApp group{'s' if most != 1 else ''} at that time."
    elif program.teacher_slots.filter(
        support_job__isnull=True, assignments__teacher=teacher, assignments__withdrawn_at__isnull=True
    ).exists():
        return "You are already on this program."
    return ""


@transaction.atomic
def take(teacher, slot_id, today=None):
    """Give the part-timer this opt-in seat, at once. Returns the assignment."""
    slot = (
        TeacherSlot.objects.select_for_update()
        .select_related("program__program_type__category", "program__centre", "support_job", "required_training")
        .filter(pk=slot_id)
        .first()
    )
    if slot is None:
        raise ValueError("That seat is no longer there.")
    problem = why_not(teacher, slot, today)
    if problem:
        raise ValueError(problem)
    invitation = Invitation.objects.create(
        teacher_slot=slot, teacher=teacher, status=Invitation.Status.PENDING, sent_at=timezone.now()
    )
    assignment = invitation.accept(channel=Invitation.Channel.PORTAL)
    inviting.log(slot.program, StaffingEvent.Kind.ACCEPTED, slot=slot, teacher=teacher, note="took it from their calendar")
    inviting.refresh_brief(slot.program)
    tell_staffing(slot, teacher)
    return assignment


def program_link(program):
    return channels.site_url(reverse("program_detail", args=[program.pk]))


def seat_name(slot):
    if slot.support_job_id:
        return slot.support_job.label
    return f"{slot.program.type_label} {slot.get_role_display().lower()}"


def tell_staffing(slot, teacher):
    program = slot.program
    link = program_link(program)
    for person in access.staffing_audience(program):
        notify.queue(
            Notification.Kind.OPT_IN_TAKEN,
            person,
            **notify.worded(
                "opt_in_taken",
                wording.context_for(program, person, teacher=teacher.person.full_name, seat=seat_name(slot), link=link),
            ),
            scheduled_for=timezone.now(),
            program=program,
            dedupe_key=f"opt-in-taken:{slot.pk}:{teacher.pk}:{person.pk}",
            send_by=Notification.Channel.EMAIL,
        )


# ------------------------------------------------------------- still empty


def queue_group_alerts(today=None):
    """A 40-day WhatsApp group (a planned one, not opt-in) still with an empty seat a
    week before it starts (``pt-group-alert-days``): staffing is emailed once per group,
    so somebody is placed (user, 14 Dec 2026). Empty: nobody on it or asked."""
    from .autoplan import rules
    from .models import SupportJob

    today = today or timezone.localdate()
    jobs = (
        SupportJob.objects.filter(kind__in=GROUP_JOBS, start_date__gte=today, start_date__lte=today + timedelta(days=60))
        .exclude(program__status=Program.Status.CANCELLED)
        .select_related("program__program_type", "program__centre", "program__region")
    )
    flagged = 0
    for job in jobs:
        days = rules.get("pt-group-alert-days", job.program.region_id)
        if days <= 0 or (job.start_date - today).days > days:
            continue
        empty = [seat for seat in job.seats.filter(opt_in=False) if is_empty(seat)]
        if not empty:
            continue
        program = job.program
        rows = 0
        for person in access.staffing_audience(program):
            rows += bool(
                notify.queue(
                    Notification.Kind.GROUP_EMPTY,
                    person,
                    **notify.worded(
                        "group_empty",
                        wording.context_for(
                            program, person, seat=job.label, count=str(len(empty)),
                            group_start=f"{job.start_date:%a %d %b %Y}", link=program_link(program),
                        ),
                    ),
                    scheduled_for=timezone.now(),
                    program=program,
                    dedupe_key=f"group-empty:{job.pk}:{person.pk}",
                    send_by=Notification.Channel.EMAIL,
                )
            )
        flagged += bool(rows)
    return flagged


def queue_empty_alerts(today=None):
    """Opt-in seats still empty close to their day: staffing is told once per job or
    program, so somebody can be asked. Returns how many were flagged."""
    from .autoplan import rules

    today = today or timezone.localdate()
    seats = (
        TeacherSlot.objects.filter(opt_in=True)
        .exclude(program__status=Program.Status.CANCELLED)
        .select_related("program__program_type", "program__centre", "support_job")
        .prefetch_related("assignments")
    )
    # The rule is at most 90 days; a Pre-Step 7 group starts 9 days before its IEO.
    seats = seats.filter(program__end_date__gte=today, program__start_date__lte=today + timedelta(days=100))
    groups = {}
    for slot in seats:
        if slot.starts < today or not is_empty(slot):
            continue
        days = rules.get("pt-opt-in-alert-days", slot.program.region_id)
        if days <= 0 or (slot.starts - today).days > days:
            continue
        key = ("job", slot.support_job_id) if slot.support_job_id else ("program", slot.program_id, slot.role)
        groups.setdefault(key, []).append(slot)
    flagged = 0
    for key, empty in groups.items():
        slot = empty[0]
        program = slot.program
        link = program_link(program)
        rows = 0
        for person in access.staffing_audience(program):
            rows += bool(
                notify.queue(
                    Notification.Kind.OPT_IN_EMPTY,
                    person,
                    **notify.worded(
                        "opt_in_empty",
                        wording.context_for(program, person, seat=seat_name(slot), count=str(len(empty)), link=link),
                    ),
                    scheduled_for=timezone.now(),
                    program=program,
                    dedupe_key=f"opt-in-empty:{':'.join(str(k) for k in key)}:{person.pk}",
                    send_by=Notification.Channel.EMAIL,
                )
            )
        flagged += bool(rows)
    return flagged
