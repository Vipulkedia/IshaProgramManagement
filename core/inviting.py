"""Choosing a teacher for a slot, and asking them.

The region's single biggest manual cost: working out who *could* teach a program, then
chasing them one at a time. This module automates the working-out and the chasing, and
stops short of the deciding — a person always presses the button that sends an
invitation, and a person always approves the next name when one falls through.

The hard rules are few (see :func:`blocks`): active, in the program's region, the
required training (the progression cascades; formats, add-ons and Hatha Yoga
certification are checked exactly), the program's language, not newly trained for a
Monitoring seat, and not already on another program those days. Everything
else is *sorting*, not filtering. Days marked away and geography in particular never
hide anybody — a day away asks the coordinator for a reason instead, and teachers in
this region travel.

Placing somebody is always a **draft** (decided 28 Nov 2026): nobody hears anything
until a coordinator presses **Send invite** — for one draft, for the ones they tick, or
for a whole program. Several people can be drafted while the coordinator decides, and
only the ones they are sure of sent.
"""

import logging
from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from . import briefing, monitoring, notify, progress, support
from .models import (
    Assignment,
    BlackoutDate,
    Invitation,
    ProgramOptOut,
    Setting,
    ShortlistEntry,
    StaffingEvent,
    Teacher,
    TeacherSlot,
)

logger = logging.getLogger(__name__)

SHORTLIST_SIZE = 8


def date_range(teacher, program):
    """The days this program takes out of this teacher's life.

    A Satsang Ishanga on a program with a setup day — the Monthly Satsang — also gives
    the afternoon before, so that day counts for clashes and for days away.
    """
    start = program.start_date
    if program.program_type.setup_day_before and teacher.holds_rung("SATSANG"):
        start -= timedelta(days=1)
    return start, program.end_date


def setup_day(teacher, program):
    """The setup day before, if this teacher does one on this program, else None."""
    start, _ = date_range(teacher, program)
    return start if start != program.start_date else None


def family(program):
    """This program and the reviews that come with it (an IE 4D and its SCK Review):
    being on one never clashes with the other."""
    same = Q(teacher_slot__program_id=program.pk) | Q(teacher_slot__program__part_of_id=program.pk)
    if program.part_of_id:
        same |= Q(teacher_slot__program_id=program.part_of_id) | Q(
            teacher_slot__program__part_of_id=program.part_of_id
        )
    return same


def training_for_new_seat(program, role):
    """The training a seat added by hand needs: the same as a seat of that role already
    on the program. Failing that, a Conducting seat takes the program's highest
    requirement and any other seat its lowest, so an SPS Ishanga can support."""
    slots = program.teacher_slots.filter(support_job__isnull=True)
    like = slots.filter(role=role).exclude(required_training=None).first()
    if like is None:
        ranked = slots.exclude(required_training=None).order_by("required_training__rank")
        like = ranked.last() if role == TeacherSlot.Role.CONDUCTING else ranked.first()
    return like.required_training if like else None


def in_person_between(start, end):
    """Seats that put somebody somewhere in person between these days: any program
    seat, and a seat on an in-person support job (practice correction support on a
    program's last day) by the job's own dates."""
    from .models.catalog import IN_PERSON_JOBS

    return Q(
        teacher_slot__support_job__isnull=True,
        teacher_slot__program__start_date__lte=end,
        teacher_slot__program__end_date__gte=start,
    ) | Q(
        teacher_slot__support_job__kind__in=IN_PERSON_JOBS,
        teacher_slot__support_job__start_date__lte=end,
        teacher_slot__support_job__end_date__gte=start,
    )


def clashes(teacher, program, start=None, end=None):
    """Whether the teacher is already committed in person on overlapping days.

    ``start`` and ``end`` default to the program's days (with a setup day); an
    in-person support job passes its own."""
    if start is None:
        start, end = date_range(teacher, program)
    return Assignment.objects.filter(
        in_person_between(start, end), teacher=teacher, withdrawn_at__isnull=True,
    ).exclude(family(program)).exclude(
        teacher_slot__program__status="cancelled"
    ).exists()


def held_elsewhere(teacher, program):
    """Whether they are drafted for, or being asked about, another program those days.

    Not a block — they have not said yes, and might say no — but a coordinator should
    know before placing them twice on one day.
    """
    start, end = date_range(teacher, program)
    return Invitation.objects.filter(
        teacher=teacher,
        status__in=[Invitation.Status.DRAFT, Invitation.Status.PENDING],
        teacher_slot__support_job__isnull=True,
        teacher_slot__program__start_date__lte=end,
        teacher_slot__program__end_date__gte=start,
    ).exclude(family(program)).exists()


def is_blacked_out(teacher, program):
    """Whether the teacher has marked any of these days away.

    A soft rule: they sort lower, and a coordinator may still place them, with a reason.
    """
    start, end = date_range(teacher, program)
    return BlackoutDate.objects.filter(
        teacher=teacher,
        start_date__lte=end,
        end_date__gte=start,
    ).exists()


def opt_out_for(teacher, program):
    """The teacher's "I can't do this one" for this program, or None.

    Saying it about an IE 4D covers the review that comes with it.
    """
    ids = [program.pk] + ([program.part_of_id] if program.part_of_id else [])
    return ProgramOptOut.objects.filter(teacher=teacher, program_id__in=ids).first()


def is_away_for(teacher, slot):
    """Days away, for one seat. A long support job — a 40-day group — ignores them."""
    if not slot.support_job_id:
        return is_blacked_out(teacher, slot.program)
    if not support.is_short(slot):
        return False
    return BlackoutDate.objects.filter(
        teacher=teacher, start_date__lte=slot.ends, end_date__gte=slot.starts
    ).exists()


HOME, EXTRA_CENTRE, ELSEWHERE = 0, 1, 2


def locality(teacher, program):
    """Home centre first, then the extra centres they said they would go to."""
    if not program.centre_id:
        return ELSEWHERE
    if teacher.home_centre_id == program.centre_id:
        return HOME
    if teacher.additional_centres.filter(pk=program.centre_id).exists():
        return EXTRA_CENTRE
    return ELSEWHERE


def this_year(teacher, day):
    """How many programs they are on, or being asked about, in the year ``day`` falls in.

    The target year — April to March unless their region counts by calendar year.
    """
    first, last = progress.year_around(day, teacher.serving_region_id)
    on = Assignment.objects.filter(
        teacher=teacher,
        withdrawn_at__isnull=True,
        teacher_slot__program__start_date__gte=first,
        teacher_slot__program__start_date__lte=last,
        teacher_slot__program__part_of__isnull=True,
    ).exclude(teacher_slot__program__status="cancelled").count()
    asked = Invitation.objects.filter(
        teacher=teacher,
        status__in=[Invitation.Status.DRAFT, Invitation.Status.PENDING],
        teacher_slot__program__start_date__gte=first,
        teacher_slot__program__start_date__lte=last,
    ).count()
    return on + asked


def assess(teacher, program, slot=None):
    """Everything the ranking cares about, worked out once per candidate.

    For a seat on an online support job the job's own dates count, nothing clashes, and
    where somebody lives does not matter.
    """
    opt_out = opt_out_for(teacher, program)
    if slot is not None and slot.support_job_id:
        return {
            "teacher": teacher,
            "clashes": False,
            "blacked_out": is_away_for(teacher, slot),
            "held_elsewhere": False,
            "opted_out": opt_out,
            "locality": ELSEWHERE,
            "is_local": False,
            "is_extra_centre": False,
            "this_year": this_year(teacher, slot.starts),
            "shortfall": progress.shortfall_for(teacher, program, slot),
            "invited_before": Invitation.objects.filter(
                teacher=teacher, teacher_slot__support_job=slot.support_job_id
            ).exists(),
        }
    where = locality(teacher, program)
    return {
        "teacher": teacher,
        "clashes": clashes(teacher, program),
        "blacked_out": is_blacked_out(teacher, program),
        "held_elsewhere": held_elsewhere(teacher, program),
        "opted_out": opt_out,
        "locality": where,
        "is_local": where == HOME,
        "is_extra_centre": where == EXTRA_CENTRE,
        "this_year": this_year(teacher, program.start_date),
        "shortfall": progress.shortfall_for(teacher, program),
        "invited_before": Invitation.objects.filter(
            teacher=teacher, teacher_slot__program=program, teacher_slot__support_job__isnull=True
        ).exists(),
    }


def in_pool(teacher, slot):
    """Whether the teacher is in the group the seat is meant for (14 Dec 2026)."""
    pool = slot.meant_for
    return pool == "anyone" or teacher.commitment == pool


def rank_candidates(slot, everyone=False):
    """Eligible teachers, best first, each annotated with why they sit where they do.

    Only the group the seat is meant for (:attr:`TeacherSlot.meant_for`): part-timers for
    a support seat, full-timers for an IE program's first Supporting seat, anyone for a
    Conducting seat. ``everyone`` adds the rest, after them — for the rare time a
    coordinator needs somebody from the other group (user, 14 Dec 2026).

    Order, most to least important: not already on something those days; in the seat's
    group; not away; not
    said "I can't do this one" about this program; not drafted or asked for another
    program those days; not already placed on or asked about this program; furthest
    behind their yearly target; fewest programs this target year (April to March), so work spreads across the roster instead of landing on the same three willing
    people; home centre, then their extra centres, then everyone else; and name.
    """
    program = slot.program
    candidates = [t for t in slot.eligible_teachers() if everyone or in_pool(t, slot)]
    assessed = [assess(teacher, program, slot) for teacher in candidates]
    for row in assessed:
        row["other_pool"] = not in_pool(row["teacher"], slot)
    assessed.sort(
        key=lambda row: (
            row["clashes"],
            row["other_pool"],
            row["blacked_out"],
            row["opted_out"] is not None,
            row["held_elsewhere"],
            row["invited_before"],
            -row["shortfall"],
            row["this_year"],
            row["locality"],
            row["teacher"].person.full_name,
        )
    )
    return assessed


def availability_note(row):
    """One phrase explaining a candidate's standing, for the coordinator's screen."""
    if row["clashes"]:
        return "already on another program those days"
    if row["blacked_out"]:
        return "marked those days away"
    if row["opted_out"] is not None:
        return f"said they can't do this one: “{row['opted_out'].reason}”"
    if row["held_elsewhere"]:
        return "drafted or asked for another program those days"
    if row["invited_before"]:
        return "already placed on or asked about this program"
    return "free"


@transaction.atomic
def build_shortlist(slot, limit=SHORTLIST_SIZE, added_by=None):
    """Store a ranked shortlist for the slot, replacing whatever was there.

    Candidates who cannot do it — booked, away, or who said they can't — are left off
    entirely rather than ranked last. A shortlist is a list of people worth asking.
    """
    slot.shortlist.all().delete()
    entries = []
    for rank, row in enumerate(rank_candidates(slot), start=1):
        if row["clashes"] or row["blacked_out"] or row["opted_out"] is not None:
            continue
        entries.append(
            ShortlistEntry(
                teacher_slot=slot, teacher=row["teacher"], rank=rank, added_by=added_by
            )
        )
        if len(entries) >= limit:
            break
    return ShortlistEntry.objects.bulk_create(entries)


# ------------------------------------------------------------------- the history


def log(program, kind, *, slot=None, teacher=None, note="", by=None):
    """Write one line of the program's staffing history."""
    return StaffingEvent.objects.create(
        program=program,
        teacher_slot=slot,
        teacher=teacher,
        kind=kind,
        note=(note or "")[:300],
        by=by,
    )


# -------------------------------------------------------------- placing and sending


def is_sent(program):
    """Whether anybody has been asked about this program yet.

    Once one request has gone out, the program is live to its teachers, so anyone
    placed on it after that is asked straight away rather than drafted.
    """
    return (
        Invitation.objects.filter(teacher_slot__program=program)
        .exclude(status=Invitation.Status.DRAFT)
        .exists()
        or Assignment.objects.filter(teacher_slot__program=program).exists()
    )


def closed(slot, today=None):
    """Why nobody can be placed on this seat any more, or "".

    A support job runs after its program — the 40-day group starts when an IE ends — so
    a job seat stays open until the job itself is over.
    """
    program = slot.program
    if program.status == "cancelled":
        return "That program is cancelled."
    if slot.support_job_id:
        if slot.ends < (today or timezone.localdate()):
            return "That job is over."
        return ""
    if program.status == "completed":
        return "That program is completed."
    return ""


def blocks(teacher, slot):
    """Why this teacher can never take this seat, or "" if they can.

    The hard rules. Being away that day is not one of them — that is soft, and asks
    for a reason instead (see :func:`place`).
    """
    program = slot.program
    if not teacher.is_active:
        return "is inactive"
    if (
        program.region_id
        and teacher.serving_region_id
        and teacher.serving_region_id != program.region_id
    ):
        return "serves another region"
    if program.language_id and not teacher.speaks(program.language):
        return f"does not teach in {program.language.name}"
    if program.is_hatha_yoga and not teacher.is_hatha_yoga_teacher:
        return "is not a Hatha Yoga teacher"
    if slot.required_training and not teacher.qualifies_for(slot.required_training):
        return f"does not hold {slot.required_training.name}"
    if slot.role in TeacherSlot.NEEDS_EXPERIENCE and teacher.is_newly_trained(on=slot.starts):
        return "is newly trained, so cannot monitor yet"
    return clash_reason(teacher, slot)


def clash_reason(teacher, slot):
    """Why this teacher can't be on this seat because of another confirmed duty, or "".

    Checked again at the moment anybody is put on — a Yes, a Send, a seat taken from
    the calendar — so nobody ends up on two things on one day.
    """
    program = slot.program
    if not slot.support_job_id and clashes(teacher, program):
        return "is already on another program those days"
    if slot.support_job_id and not slot.support_job.is_online and clashes(teacher, program, slot.starts, slot.ends):
        return "is already on another program that day"
    return ""


@transaction.atomic
def place(slot, teacher, *, by=None, override_reason="", ask_now=False):
    """Put a teacher in a seat, as a draft. Nobody is told until somebody sends it.

    ``ask_now=True`` sends it at once — for code that has already decided. A draft
    already in the seat is replaced — moving people around before anything is sent is
    the point of drafts.
    Somebody who marked the day away, or said they can't do this program, can still be
    placed, but only with a reason.
    Returns the invitation; ``invitation.is_draft`` says which it became.
    """
    program = slot.program
    name = teacher.person.full_name
    if closed(slot):
        raise ValueError(closed(slot))
    if slot.assignments.filter(withdrawn_at__isnull=True).exists():
        raise ValueError("That seat already has a teacher.")
    problem = blocks(teacher, slot)
    if problem:
        raise ValueError(f"{name} {problem}.")
    current = slot.invitations.filter(
        status__in=[Invitation.Status.DRAFT, Invitation.Status.PENDING]
    ).first()
    if current is not None and current.status == Invitation.Status.PENDING:
        raise ValueError("Somebody has already been asked for that seat and has not answered yet.")

    away = is_away_for(teacher, slot)
    opt_out = opt_out_for(teacher, program)
    override_reason = (override_reason or "").strip()
    if away and not override_reason:
        raise ValueError(
            f"{name} has marked those days away. Give a reason to place them anyway."
        )
    if opt_out is not None and not override_reason:
        raise ValueError(
            f"{name} said they can't do this program (“{opt_out.reason}”). "
            "Give a reason to place them anyway."
        )
    away = away or opt_out is not None
    if current is not None:
        remove_draft(current, by=by)

    invitation = Invitation.objects.create(
        teacher_slot=slot,
        teacher=teacher,
        status=Invitation.Status.DRAFT,
        placed_by=by,
        override_reason=override_reason if away else "",
    )
    if away:
        log(program, StaffingEvent.Kind.OVERRIDDEN, slot=slot, teacher=teacher, note=override_reason, by=by)
    if ask_now:
        send(invitation, by=by, kind=StaffingEvent.Kind.ASKED)
    else:
        log(program, StaffingEvent.Kind.DRAFTED, slot=slot, teacher=teacher, by=by)
    if slot.role == TeacherSlot.Role.CONDUCTING:
        monitoring.sync(program)
    return invitation


def deadline_for(invitation, now):
    """When a request sent ``now`` must be answered by, under the region's settings.

    A request from the part-time plan is answered by its answer-by date, three weeks
    before (core/autoplan) — unless that is already too close, when the usual rule applies.
    """
    program = invitation.program
    slot = invitation.teacher_slot
    if invitation.auto_planned and not slot.support_job_id:
        from .autoplan.alerts import confirm_by

        answer_by = confirm_by(slot.starts, program.region_id)
        if answer_by > now + timedelta(days=1):
            return answer_by
    deadline = Invitation.compute_deadline(
        slot.starts,
        sent_at=now,
        response_days=Setting.get_int("invitation-response-days", 7, region=program.region_id),
        min_lead_days=(
            0
            if slot.support_job_id
            else Setting.get_int("invitation-min-lead-days", 2, region=program.region_id)
        ),
    )
    if slot.support_job_id:
        # A group can start the day after it is filled; give them at least half a day.
        deadline = max(deadline, now + timedelta(hours=12))
    return deadline


def resend_with_new_dates(program, before):
    """The program's dates moved: send every unanswered request again, with the new
    dates and a deadline worked out afresh. Returns how many went.

    Support-job seats are handled with their job's own dates by ``support.tell_moved``,
    only when the job really moved. Drafts have not been sent, and get their deadline
    when they are.
    """
    now = timezone.now()
    sent = 0
    for invitation in Invitation.objects.filter(
        teacher_slot__program=program,
        teacher_slot__support_job__isnull=True,
        status=Invitation.Status.PENDING,
    ).select_related("teacher__person", "teacher_slot__program"):
        invitation.sent_at = now
        invitation.deadline_at = deadline_for(invitation, now)
        invitation.save(update_fields=["sent_at", "deadline_at"])
        notify.queue_new_dates_invitation(invitation, before)
        log(
            program,
            StaffingEvent.Kind.ASKED,
            slot=invitation.teacher_slot,
            teacher=invitation.teacher,
            note=f"Sent again with the new dates; reply by {wording_deadline(invitation)}.",
        )
        sent += 1
    return sent


def wording_deadline(invitation):
    from .wording import deadline_words

    return deadline_words(invitation.deadline_at)


def send(invitation, *, by=None, kind=None):
    """Turn a draft into a request: give it a deadline and send the message."""
    if invitation.status != Invitation.Status.DRAFT:
        raise ValueError("Only a draft can be sent.")
    program = invitation.program
    slot = invitation.teacher_slot
    now = timezone.now()
    invitation.status = Invitation.Status.PENDING
    invitation.sent_at = now
    invitation.deadline_at = deadline_for(invitation, now)
    invitation.save(update_fields=["status", "sent_at", "deadline_at"])
    notify.queue_invitation(invitation)
    log(
        program,
        kind or StaffingEvent.Kind.SENT,
        slot=invitation.teacher_slot,
        teacher=invitation.teacher,
        by=by,
    )
    return invitation


def send_invitation(slot, teacher, by=None):
    """Ask one teacher for one seat now, with no draft.

    For callers that have already chosen from the ranked list. Refuses if the seat is
    taken or somebody is already being asked; the database enforces both, but failing
    here gives a coordinator a sentence they can act on instead of an integrity error.
    """
    if closed(slot):
        raise ValueError(closed(slot))
    if slot.assignments.filter(withdrawn_at__isnull=True).exists():
        raise ValueError("That slot already has a teacher.")
    if slot.invitations.filter(status=Invitation.Status.PENDING).exists():
        raise ValueError("An invitation for that slot is still awaiting a reply.")
    draft = slot.invitations.filter(status=Invitation.Status.DRAFT).first()
    if draft is not None:
        if draft.teacher_id == teacher.pk:
            return send(draft, by=by)
        remove_draft(draft, by=by)
    invitation = Invitation.objects.create(
        teacher_slot=slot, teacher=teacher, status=Invitation.Status.DRAFT, placed_by=by
    )
    return send(invitation, by=by, kind=StaffingEvent.Kind.ASKED)


def remove_draft(invitation, *, by=None):
    """Take a draft off. Nobody was told about it, so nobody needs to be told now."""
    if invitation.status != Invitation.Status.DRAFT:
        raise ValueError("Only a draft can be taken off like that.")
    log(
        invitation.program,
        StaffingEvent.Kind.DRAFT_REMOVED,
        slot=invitation.teacher_slot,
        teacher=invitation.teacher,
        by=by,
    )
    program = invitation.program
    invitation.delete()
    monitoring.sync(program)


def drafts_on(programs):
    return Invitation.objects.filter(
        status=Invitation.Status.DRAFT, teacher_slot__program__in=programs
    ).select_related(
        "teacher__person",
        "teacher_slot",
        "teacher_slot__program",
        "teacher_slot__program__program_type",
        "teacher_slot__program__centre",
    ).order_by("teacher_slot__program__start_date", "teacher_slot__sort_order")


@transaction.atomic
def send_drafts(programs, *, by=None):
    """Send every draft on these programs. Returns the requests that went out."""
    return [send(invitation, by=by) for invitation in drafts_on(programs)]


def send_chosen(invitations, *, by=None):
    """Send the drafts a coordinator ticked. Returns (sent, problems).

    Each is sent on its own, so one that cannot go — the program was cancelled, the seat
    has since been filled — does not hold back the rest.
    """
    sent, problems = [], []
    for invitation in invitations:
        name = invitation.teacher.person.full_name
        if not invitation.is_draft:
            problems.append(f"{name}: already {invitation.get_status_display().lower()}.")
            continue
        reason = closed(invitation.teacher_slot)
        if reason or invitation.teacher_slot.assignments.filter(withdrawn_at__isnull=True).exists():
            problems.append(f"{name}: {reason or 'that seat has been filled.'}")
            continue
        with transaction.atomic():
            sent.append(send(invitation, by=by))
    return sent, problems


@transaction.atomic
def suggest_draft(programs, *, by=None, today=None):
    """Fill every empty required seat on these programs with the best free name, as drafts.

    Only programs still ahead. Nobody is placed twice on one day: each draft made here
    counts as "held" for the next program. Nobody is told. Returns the drafts.
    """
    today = today or timezone.localdate()
    made = []
    for program in sorted(programs, key=lambda p: (p.start_date, p.pk)):
        if program.status in {"cancelled", "completed"} or program.start_date < today:
            continue
        if program.part_of_id:  # its seat follows the program it belongs to
            continue
        for slot in program.teacher_slots.filter(is_required=True, support_job__isnull=True).order_by(
            "sort_order", "pk"
        ):
            if slot.assignments.filter(withdrawn_at__isnull=True).exists():
                continue
            if slot.invitations.filter(
                status__in=[Invitation.Status.DRAFT, Invitation.Status.PENDING]
            ).exists():
                continue
            for row in rank_candidates(slot):
                if (
                    row["clashes"]
                    or row["blacked_out"]
                    or row["opted_out"] is not None
                    or row["held_elsewhere"]
                    or row["invited_before"]
                ):
                    continue
                made.append(place(slot, row["teacher"], by=by, ask_now=False))
                break
    return made


def withdraw_invitation(invitation, by=None):
    """Take back a pending invitation — a coordinator changed their mind."""
    if invitation.is_draft:
        remove_draft(invitation, by=by)
        return invitation
    if not invitation.is_open:
        raise ValueError("That invitation has already been answered or closed.")
    invitation.withdraw()
    log(
        invitation.program,
        StaffingEvent.Kind.WITHDRAWN,
        slot=invitation.teacher_slot,
        teacher=invitation.teacher,
        by=by,
    )
    monitoring.sync(invitation.program)
    return invitation


def record_response(invitation, accepted, channel, reason=""):
    """Apply a teacher's answer, whichever channel it arrived on.

    The single funnel for the accept link in an email, the button in Telegram, and a
    coordinator entering an answer received by phone. Returns ``(applied, message)`` so
    every caller can say the same thing back. A decline carries the teacher's reason,
    which the staffing coordinators are sent.
    """
    if not invitation.is_open:
        if invitation.is_draft:
            return False, "This request has not been sent yet."
        return False, f"This invitation is already {invitation.get_status_display().lower()}."

    program = invitation.program
    # A planned request is never closed by the clock: a late Yes clears "at risk", a
    # late No works like any No (core/autoplan/alerts.py).
    if not invitation.auto_planned and invitation.deadline_at and invitation.deadline_at <= timezone.now():
        invitation.expire()
        log(program, StaffingEvent.Kind.EXPIRED, slot=invitation.teacher_slot, teacher=invitation.teacher)
        notify.queue_proposal(invitation, reason="replied after the deadline")
        return False, "This invitation has expired. The coordinators have been told."

    if accepted:
        clash = clash_reason(invitation.teacher, invitation.teacher_slot)
        if clash:
            # Left open: the coordinator sorts it out with them. Nobody is on two
            # things on one day.
            notify.queue_proposal(
                invitation, reason=f"said yes, but {clash}"
            )
            return False, (
                "You are already on another program on those days, so we could not confirm "
                "this one. Your coordinator has been told and will be in touch."
            )
        invitation.accept(channel=channel)
        log(program, StaffingEvent.Kind.ACCEPTED, slot=invitation.teacher_slot, teacher=invitation.teacher)
        refresh_brief(program)
        return True, (
            f"Thank you. You are confirmed for {program.type_label} "
            f"({notify.when(program)})."
        )

    invitation.decline(channel=channel, reason=reason)
    log(
        program,
        StaffingEvent.Kind.DECLINED,
        slot=invitation.teacher_slot,
        teacher=invitation.teacher,
        note=invitation.reason,
    )
    said = f"declined: “{invitation.reason}”" if invitation.reason else "declined"
    if invitation.auto_planned:
        from .autoplan import alerts

        alerts.queue_said_no(invitation)
    else:
        notify.queue_proposal(invitation, reason=said)
    monitoring.sync(program)
    refresh_brief(program)
    return True, "Thank you for letting us know. We will ask someone else."


# ------------------------------------------------------------------- pulling out


def is_emergency(program, today=None, start=None):
    """Whether pulling out of this program now is an emergency — a week out or closer."""
    today = today or timezone.localdate()
    window = Setting.get_int("emergency-window-days", 7, region=program.region_id)
    return ((start or program.start_date) - today).days <= window


@transaction.atomic
def pull_out(assignment, reason, *, today=None):
    """The teacher can no longer come. The seat opens and staffing is told at once.

    Within the emergency window it is flagged as an emergency, which keeps it at the
    top of the staffing coordinator's Today list until the seat is filled again.
    """
    reason = (reason or "").strip()
    if not reason:
        raise ValueError("Please say why, so the team can plan around it.")
    if assignment.withdrawn_at is not None:
        raise ValueError("You are no longer on this program.")
    program = assignment.teacher_slot.program
    if assignment.teacher_slot.ends < (today or timezone.localdate()):
        raise ValueError("This program has already happened.")
    emergency = is_emergency(program, today, start=assignment.teacher_slot.starts)
    assignment.withdraw(reason=reason, by=Assignment.WithdrawnBy.TEACHER, emergency=emergency)
    log(
        program,
        StaffingEvent.Kind.EMERGENCY if emergency else StaffingEvent.Kind.PULLED_OUT,
        slot=assignment.teacher_slot,
        teacher=assignment.teacher,
        note=reason,
        by=assignment.teacher.person,
    )
    monitoring.sync(program)
    refresh_brief(program)
    notify.queue_pulled_out(assignment)
    return emergency


@transaction.atomic
def remove(assignment, reason, *, by=None):
    """A coordinator takes a teacher off a seat, with a reason. The seat opens again."""
    reason = (reason or "").strip()
    if not reason:
        raise ValueError("Give a reason for taking them off.")
    if assignment.withdrawn_at is not None:
        raise ValueError("They are already off this program.")
    program = assignment.teacher_slot.program
    assignment.withdraw(reason=reason, by=Assignment.WithdrawnBy.COORDINATOR)
    log(
        program,
        StaffingEvent.Kind.REMOVED,
        slot=assignment.teacher_slot,
        teacher=assignment.teacher,
        note=reason,
        by=by,
    )
    monitoring.sync(program)
    refresh_brief(program)
    return assignment


@transaction.atomic
def keep(assignment, *, by=None):
    """They can come after all: undo an emergency pull-out, if the seat is still free."""
    if not assignment.is_emergency or assignment.withdrawn_at is None:
        raise ValueError("Only an emergency pull-out can be undone.")
    slot = assignment.teacher_slot
    if slot.assignments.filter(withdrawn_at__isnull=True).exists():
        raise ValueError("Somebody else has already taken that seat.")
    if slot.invitations.filter(status=Invitation.Status.PENDING).exists():
        raise ValueError("Somebody else has already been asked for that seat.")
    slot.invitations.filter(status=Invitation.Status.DRAFT).delete()
    assignment.withdrawn_at = None
    assignment.is_emergency = False
    assignment.withdrawn_by = ""
    assignment.save(update_fields=["withdrawn_at", "is_emergency", "withdrawn_by"])
    log(slot.program, StaffingEvent.Kind.KEPT, slot=slot, teacher=assignment.teacher, by=by)
    refresh_brief(slot.program)
    return assignment


# ------------------------------------------------------------------- the Today list


def open_emergencies(programs, today=None):
    """Emergency pull-outs whose seat is still empty, on programs still ahead."""
    from django.db.models import Exists, OuterRef

    today = today or timezone.localdate()
    filled = Assignment.objects.filter(
        teacher_slot=OuterRef("teacher_slot"), withdrawn_at__isnull=True
    )
    return (
        Assignment.objects.filter(
            is_emergency=True,
            withdrawn_at__isnull=False,
            teacher_slot__program__in=programs,
            teacher_slot__program__end_date__gte=today,
        )
        .exclude(teacher_slot__program__status="cancelled")
        .annotate(refilled=Exists(filled))
        .filter(refilled=False)
        .select_related(
            "teacher__person",
            "teacher_slot",
            "teacher_slot__program",
            "teacher_slot__program__program_type",
            "teacher_slot__program__centre",
        )
        .order_by("teacher_slot__program__start_date")
    )


def short_seats(programs, within_days=30, today=None):
    """Required seats with nobody on them and nobody asked, on sent programs coming up.

    A seat holding only a draft is still short — nobody has been asked — and stays on
    the list so its Send invite button is at hand.
    """
    from django.db.models import Exists, OuterRef

    from .models import TeacherSlot as Slot

    today = today or timezone.localdate()
    live = Assignment.objects.filter(teacher_slot=OuterRef("pk"), withdrawn_at__isnull=True)
    asked = Invitation.objects.filter(teacher_slot=OuterRef("pk"), status=Invitation.Status.PENDING)
    sent = Invitation.objects.filter(teacher_slot__program=OuterRef("program")).exclude(
        status=Invitation.Status.DRAFT
    )
    return (
        Slot.objects.filter(
            is_required=True,
            support_job__isnull=True,
            program__in=programs,
            program__start_date__gte=today,
            program__start_date__lte=today + timedelta(days=within_days),
        )
        .exclude(program__status__in=["cancelled", "completed"])
        .annotate(has_teacher=Exists(live), has_ask=Exists(asked), program_sent=Exists(sent))
        .filter(has_teacher=False, has_ask=False, program_sent=True)
        .select_related("program", "program__program_type", "program__centre", "required_training")
        .order_by("program__start_date", "sort_order")
    )


def unanswered(programs, now=None):
    """Requests with no answer for ``no-reply-alert-days`` (5) days or more."""
    now = now or timezone.now()
    rows = (
        Invitation.objects.filter(
            status=Invitation.Status.PENDING,
            sent_at__isnull=False,
            auto_planned=False,  # planned dates have their own answer-by date and "at risk"
            teacher_slot__program__in=programs,
        )
        .select_related(
            "teacher__person",
            "teacher_slot",
            "teacher_slot__program",
            "teacher_slot__program__program_type",
            "teacher_slot__program__centre",
        )
        .order_by("sent_at")
    )
    late = []
    for invitation in rows:
        wait = Setting.get_int(
            "no-reply-alert-days", 5, region=invitation.teacher_slot.program.region_id
        )
        if (now - invitation.sent_at).days >= wait:
            invitation.days_waiting = (now - invitation.sent_at).days
            late.append(invitation)
    return late


def last_programs(teacher_ids, today=None):
    """{teacher id: their most recent program already done} — an assignment, or missing.

    Done means over, attended and not cancelled. Seats on online support jobs are left
    out: the coordinator wants to know where somebody last turned up in person.
    """
    today = today or timezone.localdate()
    rows = (
        Assignment.objects.filter(
            teacher_id__in=list(teacher_ids),
            withdrawn_at__isnull=True,
            did_not_attend=False,
            teacher_slot__support_job__isnull=True,
            teacher_slot__program__end_date__lt=today,
        )
        .exclude(teacher_slot__program__status="cancelled")
        .select_related("teacher_slot", "teacher_slot__program__centre", "teacher_slot__program__program_type")
        .order_by("teacher_id", "-teacher_slot__program__end_date")
    )
    last = {}
    for assignment in rows:
        last.setdefault(assignment.teacher_id, assignment)
    return last


def best_free(slot, limit=3):
    """The top few people who could take this seat now: free, not away, not asked, and
    not somebody who already pulled out of it or was taken off it."""
    left = set(slot.assignments.filter(withdrawn_at__isnull=False).values_list("teacher_id", flat=True))
    picks = []
    for row in rank_candidates(slot):
        if row["clashes"] or row["blacked_out"] or row["opted_out"] is not None or row["invited_before"]:
            continue
        if row["teacher"].pk in left:
            continue
        picks.append(row)
        if len(picks) >= limit:
            break
    return picks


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
            is_required=True,
            support_job__isnull=True,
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
