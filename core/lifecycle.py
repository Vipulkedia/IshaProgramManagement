"""A program's status and milestones, worked out from what is true about it.

The status used to be changed by hand. Now the system moves it, from four facts it can
see for itself:

- **Venue ✓** — a hall is on the program, or none is needed (an online run, a
  region-wide day), or a person has ticked the venue milestone for a hired hall the
  system has no record of.
- **Teachers ✓** — every teacher slot holds somebody who said yes, or a person has
  ticked the teachers-confirmed milestone.
- **Weblisted** — somebody has filled in the weblisted date.
- **Over** — the program's last day has passed.

Venue and teachers can arrive in either order, so they are two separate ticks and the
status shows the furthest step reached: Planned, then Venue confirmed or Staffed, then
Weblisted, then Completed. A program whose last day passes without ever being weblisted
is left alone and flagged on the board as needing closing — the system will not call it
Completed on a guess.

Cancelled and Completed are where a program ends, and the system never moves it out of
either. Cancelling is a person's decision, and it frees the program's teachers at once.

Milestones follow the same facts. The system ticks one the moment its fact becomes true,
and unticks it if the fact stops being true — but only a tick it made itself. A tick a
person made is a person saying so, and stays.

:func:`sync` is safe to call as often as anyone likes; it writes only what has changed.
"""

import logging

from django.db import transaction
from django.utils import timezone

from .models import (
    Assignment,
    Invitation,
    Notification,
    Program,
    ProgramStageStatus,
)

logger = logging.getLogger(__name__)

DATES_FIXED = "dates_fixed"
VENUE = "venue_confirmation"
INVITED = "teachers_invited"
CONFIRMED = "teachers_confirmed"
WEBLISTING = "weblisting"

# Where a program's life has ended. Nothing automatic moves a program out of these.
SETTLED = {Program.Status.CANCELLED, Program.Status.COMPLETED}


# ------------------------------------------------------------------------------ facts


def needs_no_venue(program):
    """Online and region-wide programs have no hall to confirm."""
    return program.centre_id is None or program.centre.region_id is None


def slot_facts(program):
    """(slots, filled, invited-or-filled) for the program's *required* seats.

    Extra seats — another supporter, an observer — are welcome but never hold a program
    back from Staffed. A draft is not an invitation: nobody has been asked yet.
    """
    slots = list(
        program.teacher_slots.filter(is_required=True, support_job__isnull=True).values_list("pk", flat=True)
    )
    if not slots:
        return 0, 0, 0
    filled = set(
        Assignment.objects.filter(
            teacher_slot_id__in=slots, withdrawn_at__isnull=True
        ).values_list("teacher_slot_id", flat=True)
    )
    asked = set(
        Invitation.objects.filter(
            teacher_slot_id__in=slots, status=Invitation.Status.PENDING
        ).values_list("teacher_slot_id", flat=True)
    )
    return len(slots), len(filled), len(filled | asked)


def facts(program):
    """What the system can see for itself, before any milestone ticked by hand.

    The dates are fixed with the centre once there is anything that could only follow
    from that: a hall booked for those days, or the program weblisted. (An online or
    region-wide run has no centre to agree dates with.)
    """
    slots, filled, invited = slot_facts(program)
    venue = bool(program.venue_id) or needs_no_venue(program)
    return {
        DATES_FIXED: venue or program.weblisted_at is not None,
        VENUE: venue,
        INVITED: slots > 0 and invited == slots,
        CONFIRMED: slots > 0 and filled == slots,
        WEBLISTING: program.weblisted_at is not None,
    }


def milestones(program):
    return {
        row.process_stage.code: row
        for row in program.stage_statuses.select_related("process_stage")
    }


def ticks(program, seen=None, stages=None):
    """The two ticks the program page shows: venue and teachers.

    A milestone ticked by hand counts: it is how a person says "the hall is booked"
    for a hired hall the system holds no record of.
    """
    seen = facts(program) if seen is None else seen
    stages = milestones(program) if stages is None else stages

    def done(code):
        row = stages.get(code)
        return bool(row and row.status == ProgramStageStatus.Status.DONE)

    return {
        "venue": seen[VENUE] or done(VENUE),
        "teachers": seen[CONFIRMED] or done(CONFIRMED),
    }


def status_for(program, today=None, seen=None, stages=None):
    """The status these facts add up to. Settled programs keep the one they have."""
    if program.status in SETTLED:
        return program.status
    today = today or timezone.localdate()
    seen = facts(program) if seen is None else seen
    if seen[WEBLISTING]:
        return Program.Status.COMPLETED if program.end_date < today else Program.Status.WEBLISTED
    tick = ticks(program, seen, stages)
    if tick["teachers"]:
        return Program.Status.STAFFED
    if tick["venue"]:
        return Program.Status.VENUE_CONFIRMED
    return Program.Status.PLANNED


def needs_closing(program, today=None):
    """Its last day has passed, but nobody ever weblisted it. A person should look."""
    today = today or timezone.localdate()
    return (
        program.status not in SETTLED
        and program.end_date < today
        and program.weblisted_at is None
    )


# ----------------------------------------------------------------------------- syncing


@transaction.atomic
def sync(program, today=None):
    """Bring the milestones and the status into line with the facts.

    Returns the list of things that changed, in words, so a screen or a command can say
    what it did. Settled programs are left exactly as they are.
    """
    if program.pk is None:
        return []
    program = Program.objects.select_related("centre").get(pk=program.pk)
    if program.status in SETTLED:
        return []

    seen = facts(program)
    stages = milestones(program)
    # A person ticking the hall as booked is saying the dates are agreed, too.
    seen[DATES_FIXED] = seen[DATES_FIXED] or any(
        (row := stages.get(code)) is not None and row.status == ProgramStageStatus.Status.DONE
        for code in (VENUE, WEBLISTING)
    )
    changed = []
    now = timezone.now()

    for code, true in seen.items():
        row = stages.get(code)
        if row is None:
            continue
        if true and row.status == ProgramStageStatus.Status.PENDING:
            row.status = ProgramStageStatus.Status.DONE
            row.completed_at = now
            row.completed_automatically = True
            row.save(update_fields=["status", "completed_at", "completed_automatically"])
            changed.append(f"{row.process_stage.name} ticked")
        elif (
            not true
            and row.status == ProgramStageStatus.Status.DONE
            and row.completed_automatically
        ):
            row.status = ProgramStageStatus.Status.PENDING
            row.completed_at = None
            row.completed_automatically = False
            row.save(update_fields=["status", "completed_at", "completed_automatically"])
            changed.append(f"{row.process_stage.name} back to still-to-do")

    status = status_for(program, today=today, seen=seen, stages=stages)
    if status != program.status:
        before = program.get_status_display()
        Program.objects.filter(pk=program.pk).update(status=status)
        program.status = status
        changed.append(f"status {before} → {program.get_status_display()}")
    return changed


# Categories whose milestones can all be marked done at once (user, 14 Dec 2026): run by
# IYC or the centre, the region only needs to note that each is in hand.
ALL_DONE_CATEGORIES = "Devi, Events, Nurturing, Outreach, Training"


def can_mark_all_done(program):
    """These categories get a "Mark all done" button while any milestone is still to do."""
    from .models import Setting

    if program.status in SETTLED or program.program_type.category_id is None:
        return False
    names = {
        n.strip().lower()
        for n in str(Setting.get("all-done-categories", ALL_DONE_CATEGORIES, region=program.region_id)).split(",")
    }
    return program.program_type.category.name.lower() in names and program.stage_statuses.filter(
        status=ProgramStageStatus.Status.PENDING
    ).exists()


@transaction.atomic
def mark_all_done(program, person=None):
    """Every milestone still to do marked done, weblisted with it. Returns how many."""
    done = 0
    for row in program.stage_statuses.select_related("process_stage").filter(status=ProgramStageStatus.Status.PENDING):
        row.mark_done(person)
        done += 1
        if row.process_stage.code == WEBLISTING and not program.weblisted_at:
            program.weblisted_at = timezone.now()
            program.save(update_fields=["weblisted_at"])
    sync(program)
    return done


def sync_safely(program):
    """:func:`sync`, for places where the act that triggered it must not fail with it.

    A teacher pressing Accept is recorded whether or not the status could be worked out
    straight afterwards; the nightly sweep will catch it up.
    """
    try:
        return sync(program)
    except Exception:  # noqa: BLE001
        logger.exception("could not bring program %s's status up to date", program.pk)
        return []


def sync_all(today=None, queryset=None):
    """Every program that is not settled. What the regular sweep runs.

    Mostly this is how a weblisted program becomes Completed: nothing happens to it on
    the morning after its last day, except that the day has passed.
    """
    queryset = Program.objects.all() if queryset is None else queryset
    moved = 0
    for program in queryset.exclude(status__in=SETTLED).only("pk"):
        if sync(program, today=today):
            moved += 1
    return moved


# -------------------------------------------------------------------------- cancelling


@transaction.atomic
def cancel(program, user=None, note=""):
    """Cancel a program and free everyone on it.

    The program itself is kept. Cancelling is the record of what happened — deleting is
    only ever for a true mistake, like a duplicate.
    """
    from . import history

    if program.status == Program.Status.CANCELLED:
        return {"teachers": 0, "invitations": 0, "messages": 0}
    Program.objects.filter(pk=program.pk).update(status=Program.Status.CANCELLED)
    program.status = Program.Status.CANCELLED
    freed = free_everyone(program)
    history.log(program, history.Kind.CANCELLED, note or freed_words(freed), user)
    return freed


def freed_words(freed):
    return (
        f"{freed['teachers']} teacher(s) freed and told; "
        f"{freed['invitations']} open invitation(s) taken back."
    )


# What a cancel writes on each place it frees, so bringing the program back can find
# exactly those places again — and not someone who had pulled out before it.
CANCELLED_REASON = "The program was cancelled."


@transaction.atomic
def free_everyone(program):
    """Release a cancelled program's people, whichever way it came to be cancelled.

    Teachers are withdrawn at once, so they show as free for other programs straight
    away; open invitations are taken back; messages still waiting to go out about this
    program are called off; and each teacher who was on it is told.
    """
    from . import notify

    now = timezone.now()
    freed = list(
        Assignment.objects.filter(
            teacher_slot__program=program, withdrawn_at__isnull=True
        ).select_related("teacher__person")
    )
    Assignment.objects.filter(pk__in=[a.pk for a in freed]).update(
        withdrawn_at=now,
        withdrawn_by=Assignment.WithdrawnBy.SYSTEM,
        withdrawal_reason=CANCELLED_REASON,
        reconfirm_requested_at=None,
        reconfirm_token="",
    )

    invitations = Invitation.objects.filter(
        teacher_slot__program=program, status=Invitation.Status.PENDING
    ).update(status=Invitation.Status.WITHDRAWN)

    called_off = Notification.objects.filter(
        program=program, status=Notification.Status.SCHEDULED
    ).update(status=Notification.Status.CANCELLED, error=CANCELLED_REASON)

    told = set()
    for assignment in freed:
        person = assignment.teacher.person
        if person.pk not in told:
            told.add(person.pk)
            notify.queue_cancellation(program, person)

    from . import linked

    linked.cancel_reviews(program)
    return {"teachers": len(told), "invitations": invitations, "messages": called_off}


# ----------------------------------------------------------------------- bringing back


def freed_by_cancel(program):
    """The places the last cancel freed: one per seat, the most recent first."""
    rows = (
        Assignment.objects.filter(
            teacher_slot__program=program,
            withdrawn_at__isnull=False,
            withdrawn_by=Assignment.WithdrawnBy.SYSTEM,
            withdrawal_reason=CANCELLED_REASON,
        )
        .select_related("teacher__person", "teacher_slot")
        .order_by("-withdrawn_at")
    )
    latest = rows.first()
    if latest is None:
        return []
    # One cancel frees everybody in the same moment; an older cancel's places, from a
    # program cancelled and brought back before, are not this one's.
    return [row for row in rows if row.withdrawn_at == latest.withdrawn_at]


def can_restore(program, today=None):
    """A cancelled program can come back until its last day — and not if it was cancelled
    only because the program it is the review of was: that one comes back instead."""
    today = today or timezone.localdate()
    if program.status != Program.Status.CANCELLED or program.end_date < today:
        return False
    return not (program.part_of_id and program.part_of.status == Program.Status.CANCELLED)


@transaction.atomic
def restore(program, user=None, ask=True):
    """Bring a cancelled program back.

    The teachers the cancel freed are asked again rather than put straight back: they
    were told the dates were free, and may have made plans. Each one still free on
    those days gets their seat back with a "this program is back on — can you still
    come?" message; a No frees the seat, exactly as for new dates. Anyone now busy on
    another program, away those days, or no longer active is not put back, and their
    seat is left empty for a coordinator to fill.

    Its reviews come back with it; a review's teacher answers for the program, so is not
    asked separately (``ask=False``). Messages the cancel called off stay called off — the
    regular sweep queues fresh reminders, for the people now on the program.

    Returns ``{"asked": [...], "not_back": [...]}``, each a list of teacher names.
    """
    from . import history, inviting, linked, notify

    if program.status != Program.Status.CANCELLED:
        return {"asked": [], "not_back": []}
    Program.objects.filter(pk=program.pk).update(status=Program.Status.PLANNED)
    program.status = Program.Status.PLANNED

    # The called-off reminders still hold the names a fresh one would be queued under.
    # Renaming them keeps them in the message log and lets the sweep queue new ones.
    for row in Notification.objects.filter(
        program=program, status=Notification.Status.CANCELLED, error=CANCELLED_REASON
    ).exclude(dedupe_key=""):
        row.dedupe_key = f"{row.dedupe_key}:off{row.pk}"[:160]
        row.save(update_fields=["dedupe_key"])

    asked, not_back = [], []
    today = timezone.localdate()
    for old in freed_by_cancel(program) if ask else []:
        teacher = old.teacher
        name = teacher.person.full_name
        slot = old.teacher_slot
        if (
            program.end_date < today
            or not teacher.person.is_active
            or not teacher.is_active
            or inviting.clashes(teacher, program)
            or inviting.is_blacked_out(teacher, program)
            or slot.assignments.filter(withdrawn_at__isnull=True).exists()
        ):
            not_back.append(name)
            continue
        seat = Assignment.objects.create(
            teacher_slot=slot, teacher=teacher, invitation=old.invitation
        )
        seat.ask_to_reconfirm()
        notify.queue_back_on(seat)
        history.log(program, history.Kind.BACK_ON, by=None, teacher=teacher)
        asked.append(name)

    for review in program.linked_reviews.filter(status=Program.Status.CANCELLED):
        restore(review, user=user, ask=False)
    linked.mirror_teacher(program)

    note = f"{len(asked)} teacher(s) asked if they can still come" if ask else "Brought back with its program"
    if not_back:
        note += f"; not put back, as they are busy or away: {', '.join(not_back)}"
    history.log(program, history.Kind.RESTORED, note + ".", user)
    sync(program)
    program.refresh_from_db(fields=["status"])
    return {"asked": asked, "not_back": not_back}
