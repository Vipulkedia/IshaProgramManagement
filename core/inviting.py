"""Choosing a teacher for a slot, and asking them.

The region's single biggest manual cost: working out who *could* teach a program, then
chasing them one at a time. This module automates the working-out and the chasing, and
stops short of the deciding — a person always presses the button that sends an
invitation, and a person always approves the next name when one falls through.

Two hard gates, both already in the model layer: the required training (the progression
cascades; formats, add-ons and Hatha Yoga certification are checked exactly) and the
program's language. Everything else here is *sorting*, not filtering. Geography in
particular never hides anybody — teachers in this region travel, and a hard distance
filter would quietly rule out the person who would have said yes.
"""

import logging
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from . import briefing, dates, notify
from .models import Assignment, BlackoutDate, Invitation, Setting, ShortlistEntry, Teacher

logger = logging.getLogger(__name__)

SHORTLIST_SIZE = 8


def clashes(teacher, program):
    """Whether the teacher is already committed to an overlapping program."""
    return Assignment.objects.filter(
        teacher=teacher,
        withdrawn_at__isnull=True,
        teacher_slot__program__start_date__lte=program.end_date,
        teacher_slot__program__end_date__gte=program.start_date,
    ).exclude(teacher_slot__program_id=program.pk).exists()


def is_blacked_out(teacher, program):
    """Whether the teacher has declared these dates unavailable."""
    return BlackoutDate.objects.filter(
        teacher=teacher,
        start_date__lte=program.end_date,
        end_date__gte=program.start_date,
    ).exists()


# How well a part-time teacher's own dates fit. Full-time teachers are free unless they
# say otherwise, so for them only a blackout counts and this is always FITS.
FITS = 0
NO_DATES_GIVEN = 1
NOT_ON_FREE_DATES = 2


def date_fit(teacher, program):
    """Whether a part-time teacher has said they are free on these days.

    A part-time teacher who has marked no days at all is still offered, lower down and
    tagged — missing data must never quietly hide somebody.
    """
    if teacher.commitment != Teacher.Commitment.PART_TIME:
        return FITS
    if not dates.has_given_free_dates(teacher):
        return NO_DATES_GIVEN
    if dates.covers(teacher, program.start_date, program.end_date):
        return FITS
    return NOT_ON_FREE_DATES


def assess(teacher, program):
    """Everything the ranking cares about, worked out once per candidate."""
    return {
        "teacher": teacher,
        "clashes": clashes(teacher, program),
        "blacked_out": is_blacked_out(teacher, program),
        "date_fit": date_fit(teacher, program),
        "is_local": bool(
            program.centre_id and teacher.home_centre_id == program.centre_id
        ),
        "load": Assignment.objects.filter(
            teacher=teacher,
            withdrawn_at__isnull=True,
            teacher_slot__program__start_date__gte=timezone.localdate(),
        ).count(),
        "invited_before": Invitation.objects.filter(
            teacher=teacher, teacher_slot__program=program
        ).exists(),
    }


def rank_candidates(slot):
    """Eligible teachers, best first, each annotated with why they sit where they do.

    Order of tie-breaks, most to least important: not already booked, not blacked out,
    not already asked about this program, free by their own dates (part-time teachers
    who gave none come next, then those whose free days miss this program), based at the
    host centre, then the lightest upcoming load. Load last is deliberate — it spreads
    work across the roster instead of sending every program to the same three willing
    people.
    """
    program = slot.program
    candidates = slot.eligible_teachers()
    assessed = [assess(teacher, program) for teacher in candidates]
    assessed.sort(
        key=lambda row: (
            row["clashes"],
            row["blacked_out"],
            row["invited_before"],
            row["date_fit"],
            not row["is_local"],
            row["load"],
            row["teacher"].person.full_name,
        )
    )
    return assessed


def availability_note(row):
    """One phrase explaining a candidate's standing, for the coordinator's screen."""
    if row["clashes"]:
        return "already teaching those dates"
    if row["blacked_out"]:
        return "has declared these dates unavailable"
    if row["invited_before"]:
        return "already asked about this program"
    if row["date_fit"] == NO_DATES_GIVEN:
        return "no dates given"
    if row["date_fit"] == NOT_ON_FREE_DATES:
        return "not on the days they said they are free"
    return "free"


@transaction.atomic
def build_shortlist(slot, limit=SHORTLIST_SIZE, added_by=None):
    """Store a ranked shortlist for the slot, replacing whatever was there.

    Candidates who cannot do it — booked or blacked out — are left off entirely rather
    than ranked last. A shortlist is a list of people worth asking.
    """
    slot.shortlist.all().delete()
    entries = []
    for rank, row in enumerate(rank_candidates(slot), start=1):
        if row["clashes"] or row["blacked_out"]:
            continue
        entries.append(
            ShortlistEntry(
                teacher_slot=slot, teacher=row["teacher"], rank=rank, added_by=added_by
            )
        )
        if len(entries) >= limit:
            break
    return ShortlistEntry.objects.bulk_create(entries)


@transaction.atomic
def send_invitation(slot, teacher):
    """Invite one teacher to one slot, and queue the message.

    Refuses if the slot already has a pending invitation or a live assignment. The
    database enforces both, but failing here gives a coordinator a sentence they can
    act on instead of an integrity error.
    """
    if slot.program.status in {"cancelled", "completed"}:
        raise ValueError(f"That program is {slot.program.get_status_display().lower()}.")
    if slot.assignments.filter(withdrawn_at__isnull=True).exists():
        raise ValueError("That slot already has a teacher.")
    if slot.invitations.filter(status=Invitation.Status.PENDING).exists():
        raise ValueError("An invitation for that slot is still awaiting a reply.")

    now = timezone.now()
    invitation = Invitation.objects.create(
        teacher_slot=slot,
        teacher=teacher,
        sent_at=now,
        deadline_at=Invitation.compute_deadline(
            slot.program.start_date,
            sent_at=now,
            response_days=Setting.get_int(
                "invitation-response-days", 7, region=slot.program.region_id
            ),
            min_lead_days=Setting.get_int(
                "invitation-min-lead-days", 2, region=slot.program.region_id
            ),
        ),
    )
    notify.queue_invitation(invitation)
    return invitation


def withdraw_invitation(invitation):
    """Take back a pending invitation — a coordinator changed their mind."""
    if not invitation.is_open:
        raise ValueError("That invitation has already been answered or closed.")
    invitation.withdraw()
    return invitation


def record_response(invitation, accepted, channel):
    """Apply a teacher's answer, whichever channel it arrived on.

    The single funnel for the accept link in an email, the button in Telegram, and a
    coordinator entering an answer received by phone. Returns ``(applied, message)`` so
    every caller can say the same thing back.
    """
    if not invitation.is_open:
        return False, f"This invitation is already {invitation.get_status_display().lower()}."

    if invitation.deadline_at and invitation.deadline_at <= timezone.now():
        invitation.expire()
        notify.queue_proposal(invitation, reason="replied after the deadline")
        return False, "This invitation has expired. The coordinators have been told."

    if accepted:
        invitation.accept(channel=channel)
        program = invitation.program
        refresh_brief(program)
        return True, (
            f"Thank you. You are confirmed for {program.program_type.name} "
            f"({notify.when(program)})."
        )

    invitation.decline(channel=channel)
    notify.queue_proposal(invitation, reason="declined")
    refresh_brief(invitation.program)
    return True, "Thank you for letting us know. We will ask someone else."


def refresh_brief(program):
    """Let anyone holding this program's brief see the roster change.

    A slot filling or emptying is exactly the news the card exists to carry, and everyone
    who already has one should see it without being sent anything. The newly assigned
    teacher does not get their own card here — that needs a coordinator to circulate
    again, which is the one place a human should stay in the loop.

    Never allowed to fail: an accept is recorded whether or not eight chat messages could
    be rewritten afterwards.
    """
    try:
        return briefing.refresh(program)
    except Exception:  # noqa: BLE001 — the answer is what matters, the cards can lag
        logger.exception("could not refresh the brief for program %s", program.pk)
        return 0


def upcoming_for(teacher, limit=10):
    """A teacher's confirmed programs from today onward — what the bot answers with."""
    return (
        Assignment.objects.filter(
            teacher=teacher,
            withdrawn_at__isnull=True,
            teacher_slot__program__start_date__gte=timezone.localdate(),
        )
        .select_related(
            "teacher_slot",
            "teacher_slot__program",
            "teacher_slot__program__program_type",
            "teacher_slot__program__centre",
            "teacher_slot__program__venue",
        )
        .order_by("teacher_slot__program__start_date")[:limit]
    )


def open_invitations_for(teacher):
    """Invitations this teacher still owes an answer to."""
    return (
        Invitation.objects.filter(teacher=teacher, status=Invitation.Status.PENDING)
        .select_related(
            "teacher_slot",
            "teacher_slot__program",
            "teacher_slot__program__program_type",
            "teacher_slot__program__centre",
            "teacher_slot__program__venue",
            "teacher_slot__program__language",
        )
        .order_by("teacher_slot__program__start_date")
    )


def slots_needing_attention(within_days=90):
    """Unfilled slots on programs starting soon — what the staffing screen leads with.

    ``Exists`` rather than ``exclude(assignments__...)`` on purpose: excluding across a
    multi-valued relation reads as if it means "has no live assignment" and does not
    reliably, and the same trap already cost this codebase a bug in ``filled_slot_count``.
    """
    from django.db.models import Exists, OuterRef

    from .models import TeacherSlot

    today = timezone.localdate()
    live = Assignment.objects.filter(
        teacher_slot=OuterRef("pk"), withdrawn_at__isnull=True
    )
    return (
        TeacherSlot.objects.filter(
            program__start_date__gte=today,
            program__start_date__lte=today + timedelta(days=within_days),
        )
        .exclude(
            program__status__in=["completed", "cancelled"]
        )
        .annotate(has_teacher=Exists(live))
        .filter(has_teacher=False)
        .select_related(
            "program", "program__program_type", "program__centre", "required_training"
        )
        .order_by("program__start_date", "sort_order")
    )
