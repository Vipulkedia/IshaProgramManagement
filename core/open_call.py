"""The Sadhana Support open call: Ishangas pick their own dates.

Everywhere else a coordinator chooses a teacher and invites them, one at a time. Sadhana
Support is different. There are many of these programs, every one needs an SPS or
Satsang Ishanga, and any of them will do — so the region sends the next three months to
those Ishangas and lets them choose.

The rules, as the region decided them:

- **First to pick gets it.** The pick is the assignment; nobody approves it. That date is
  then taken, and anybody else trying it is told so.
- A program needing more than one teacher stays open until every place is taken.
- The staffing coordinators and admins are emailed who took which date.
- A coordinator can still take somebody off. The place opens again.
- The list goes out when Sadhana Support programs are added, and afresh on the 1st of
  every month.

Who receives it is a setting (``open-call-rungs``): teachers whose *highest* rung is SPS
or Satsang. Ishangas higher up qualify too, by the progression, but are left off so the
IE teachers are not sent every practice session in the region.
"""

import logging
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.db.models import Exists, OuterRef
from django.utils import timezone

from . import access, inviting, notify, wording
from .models import (
    Assignment,
    Invitation,
    Notification,
    Program,
    Setting,
    Teacher,
    TeacherSlot,
    Training,
)

logger = logging.getLogger(__name__)

CATEGORY = "SADHANA_SUPPORT"


def months_ahead():
    return max(1, Setting.get_int("open-call-months", 3))


def audience_ranks():
    """The progression ranks whose holders are sent the call."""
    codes = [
        code.strip()
        for code in (Setting.get("open-call-rungs", "SPS,SATSANG") or "").split(",")
        if code.strip()
    ]
    return set(
        Training.objects.filter(code__in=codes, kind=Training.Kind.LADDER).values_list("rank", flat=True)
    )


def audience():
    """Active teachers whose highest rung is one of the open-call rungs."""
    ranks = audience_ranks()
    return [
        teacher
        for teacher in Teacher.objects.filter(is_active=True, person__is_active=True).select_related("person")
        if teacher.ladder_rank in ranks
    ]


def open_slots():
    """Slots on upcoming Sadhana Support programs with no teacher and nobody asked."""
    today = timezone.localdate()
    until = today + timedelta(days=31 * months_ahead())
    filled = Assignment.objects.filter(teacher_slot=OuterRef("pk"), withdrawn_at__isnull=True)
    asked = Invitation.objects.filter(teacher_slot=OuterRef("pk"), status=Invitation.Status.PENDING)
    return (
        TeacherSlot.objects.filter(
            program__program_type__category__code=CATEGORY,
            program__start_date__gte=today,
            program__start_date__lte=until,
        )
        .exclude(program__status__in=[Program.Status.CANCELLED, Program.Status.COMPLETED])
        .annotate(filled=Exists(filled), asked=Exists(asked))
        .filter(filled=False, asked=False)
        .select_related("program", "program__program_type", "program__centre", "program__language", "required_training")
        .order_by("program__start_date", "program__centre__name", "sort_order")
    )


def is_still_open(slot):
    return not (
        Assignment.objects.filter(teacher_slot=slot, withdrawn_at__isnull=True).exists()
        or Invitation.objects.filter(teacher_slot=slot, status=Invitation.Status.PENDING).exists()
    )


def can_take(teacher, slot):
    """Whether this teacher may take this place: qualified, free, and not away."""
    program = slot.program
    if teacher not in slot.eligible_teachers():
        return False
    return not inviting.clashes(teacher, program) and not inviting.is_blacked_out(teacher, program)


def programs_for(teacher):
    """The programs this teacher could take a place on, soonest first, one row each."""
    seen, programs = set(), []
    for slot in open_slots():
        if slot.program_id in seen or not can_take(teacher, slot):
            continue
        seen.add(slot.program_id)
        programs.append(slot.program)
    return programs


def lines_for(programs):
    return "\n".join(
        f"• {notify.when(p)} — {p.program_type.name}, {p.centre.name if p.centre else 'online'}"
        for p in programs
    )


def announce(reason="monthly", today=None):
    """Send each Ishanga in the audience the programs they could take. Returns how many.

    Monthly lists are sent once a month whatever happens; a list for newly added programs
    goes whenever programs are added, since that is news.
    """
    today = today or timezone.localdate()
    stamp = today.strftime("%Y-%m") if reason == "monthly" else timezone.now().strftime("%Y%m%d%H%M%S")
    sent = 0
    for teacher in audience():
        programs = programs_for(teacher)
        if not programs:
            continue
        person = teacher.person
        rows = notify.queue_everywhere(
            Notification.Kind.OPEN_CALL,
            person,
            **notify.worded(
                "open_call",
                {
                    **wording.person_context(person, teacher=teacher),
                    "programs": lines_for(programs),
                    "count": str(len(programs)),
                    "months": str(months_ahead()),
                },
            ),
            scheduled_for=timezone.now(),
            dedupe_key=f"opencall:{person.pk}:{reason}:{stamp}",
        )
        sent += bool(rows)
    return sent


def announce_monthly(today=None):
    """The sweep's part: on the 1st of the month, send the fresh list."""
    today = today or timezone.localdate()
    return announce("monthly", today) if today.day == 1 else 0


def claim(teacher, program):
    """The teacher takes a place on ``program``. Returns ``(taken, sentence)``.

    First come, first served, enforced by the database: the slot is locked while it is
    checked and filled, and the one-live-assignment-per-slot rule would refuse a second
    teacher even if two pressed in the same instant.
    """
    if program.program_type.category.code != CATEGORY:
        return False, "That program is not part of the open call."
    if teacher.ladder_rank not in audience_ranks():
        return False, "The open call is for SPS and Satsang Ishangas."
    with transaction.atomic():
        slots = list(
            TeacherSlot.objects.select_for_update()
            .filter(pk__in=open_slots().filter(program=program).values("pk"))
            .order_by("sort_order")
        )
        if any(
            a.teacher_id == teacher.pk
            for a in Assignment.objects.filter(teacher_slot__program=program, withdrawn_at__isnull=True)
        ):
            return False, "You are already on this program."
        # Checked again now the rows are locked: on Postgres a second teacher waits here
        # for the first, and must see the slot the first one just filled as filled.
        slots = [s for s in slots if is_still_open(s)]
        slot = next((s for s in slots if can_take(teacher, s)), None)
        if slot is None:
            if not slots:
                return False, f"Sorry — {program.program_type.name} on {notify.when(program)} has just been taken."
            return False, "You cannot take this one: it clashes with your dates, or needs a different training or language."
        try:
            with transaction.atomic():
                assignment = Assignment.objects.create(
                    teacher_slot=slot, teacher=teacher, picked_by_teacher=True
                )
        except IntegrityError:
            # SQLite has no row locks, so two presses can still meet here. The database
            # keeps one teacher per slot; the second is simply told.
            return False, f"Sorry — {program.program_type.name} on {notify.when(program)} has just been taken."

    tell_staffing(assignment)
    inviting.refresh_brief(program)
    return True, (
        f"It is yours: {program.program_type.name} at "
        f"{program.centre.name if program.centre else 'online'}, {notify.when(program)}. "
        "The coordinators have been told."
    )


def tell_staffing(assignment):
    program = assignment.teacher_slot.program
    for person in access.staffing_audience(program):
        notify.queue(
            Notification.Kind.PICKED,
            person,
            **notify.worded(
                "picked",
                wording.context_for(
                    program,
                    person,
                    teacher=assignment.teacher.person.full_name,
                    role=assignment.teacher_slot.get_role_display().lower(),
                ),
            ),
            scheduled_for=timezone.now(),
            program=program,
            dedupe_key=f"picked:{assignment.pk}:{person.pk}",
            send_by=Notification.Channel.EMAIL,
        )


def board_for(teacher):
    """Every open-call program in the window, for the teacher's page.

    Taken ones stay on the list, marked taken, so a teacher who saw a date in last
    week's message is not left wondering where it went.
    """
    today = timezone.localdate()
    until = today + timedelta(days=31 * months_ahead())
    open_ids = {slot.program_id for slot in open_slots()}
    mine = set(
        Assignment.objects.filter(teacher=teacher, withdrawn_at__isnull=True).values_list(
            "teacher_slot__program_id", flat=True
        )
    )
    rows = []
    for program in (
        Program.objects.filter(
            program_type__category__code=CATEGORY,
            start_date__gte=today,
            start_date__lte=until,
            teacher_slots__isnull=False,
        )
        .exclude(status__in=[Program.Status.CANCELLED, Program.Status.COMPLETED])
        .select_related("program_type", "centre", "language")
        .distinct()
        .order_by("start_date", "centre__name")
    ):
        if program.pk in mine:
            state = "yours"
        elif program.pk not in open_ids:
            state = "taken"
        else:
            open_here = [s for s in open_slots().filter(program=program)]
            state = "open" if any(can_take(teacher, s) for s in open_here) else "not_for_you"
        rows.append({"program": program, "state": state})
    return rows
