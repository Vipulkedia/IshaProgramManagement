"""What a part-timer can do with a planned date: Yes, No, or ask for a centre change.

Yes and No go through the same funnel as any invitation (``inviting.record_response``),
so a Telegram button, an email link and the person's own page all do the same thing.

**A centre change** (section 6 of the plan) is for one date only and never changes the
person's home centre. The page discourages it gently but allows it. The system tries,
in order:

1. **A free seat.** If they only *support*, and the centre they asked for has a support
   seat free that day (or room for one more), they are moved there at once.
2. **A swap.** Somebody in the same seat at that centre that day, who could go to the
   first person's centre instead — it is near them and within their caps. The
   coordinator approves with one click, then the other person is asked, Yes or No.
   Nobody who already said Yes is ever moved without being asked.
3. **Neither:** the system says no at once, with the reason — a quick, honest answer —
   and remembers, so next month's plan puts their home centre first. The coordinator
   sees refused requests as a list, not an alert.

Inside the answer-by date (3 weeks before) only the coordinator changes people.

**"I'm ready to conduct."** A newly trained Satsang Ishanga who has done their support
satsangs presses it, and the plan gives them conducting first from then on.
"""

from django.db import transaction
from django.utils import timezone

from .. import inviting
from ..models import (
    Assignment,
    CentreChangeRequest,
    Invitation,
    Program,
    StaffingEvent,
    TeacherSlot,
)
from . import alerts, people, picker, rules
from .months import first_of
from .people import SUPPORT_ROLES
from .rules import EKADASHI

Status = CentreChangeRequest.Status


def live_assignment(invitation):
    return Assignment.objects.filter(
        invitation=invitation, teacher_slot=invitation.teacher_slot, withdrawn_at__isnull=True
    ).first()


def holds(invitation):
    """Whether this request still stands for its seat: asked, or said yes and still on."""
    if invitation.status == Invitation.Status.PENDING:
        return True
    return invitation.status == Invitation.Status.ACCEPTED and live_assignment(invitation) is not None


def too_late(invitation, today=None):
    """Why changes are now the coordinator's alone, or ""."""
    today = today or timezone.localdate()
    program = invitation.teacher_slot.program
    if program.status in {"cancelled", "completed"} or program.start_date <= today:
        return "This date has passed or is no longer on."
    if today > alerts.confirm_by_day(program.start_date, program.region_id):
        return "It is less than three weeks away now, so only the coordinator can change it. Please call them."
    return ""


def centre_options(invitation):
    """The other programs of the same kind that day, in the same region: [(program)]."""
    program = invitation.teacher_slot.program
    return list(
        Program.objects.filter(
            program_type=program.program_type,
            region=program.region_id,
            start_date=program.start_date,
        )
        .exclude(pk=program.pk)
        .exclude(status__in=["cancelled", "completed"])
        .exclude(centre__isnull=True)
        .select_related("centre")
        .order_by("centre__name")
    )


def _profile_without(teacher, program, slot_ids):
    """Someone's profile as if they were not in these seats — to test a move or swap."""
    found = people.profiles(program.region, program.start_date, teachers=people.pool(program.region).filter(pk=teacher.pk))
    profile = found.get(teacher.pk)
    if profile is not None:
        profile.duties = [d for d in profile.duties if d.slot_id not in slot_ids]
    return profile


def _fits(teacher, program, slot, freed_slot_ids):
    profile = _profile_without(teacher, program, freed_slot_ids)
    if profile is None:
        return "is not on the part-time roster"
    kind = rules.kind_of(program)
    reach = rules.ekadashi_reach(program.centre) if kind == EKADASHI and program.centre_id else None
    return picker.why_not(profile, program, slot, kind, reach)


def _release(invitation, reason):
    """Take somebody off their current seat for a move or swap. Nobody else is told."""
    slot = invitation.teacher_slot
    assignment = live_assignment(invitation)
    if assignment is not None:
        assignment.withdraw(reason=reason, by=Assignment.WithdrawnBy.SYSTEM)
    elif invitation.status in {Invitation.Status.PENDING, Invitation.Status.DRAFT}:
        invitation.withdraw()
    inviting.log(slot.program, StaffingEvent.Kind.MOVED, slot=slot, teacher=invitation.teacher, note=reason)


def _seat_them(slot, teacher, why):
    """Put somebody in a seat and record their Yes — they asked for it, or agreed to it."""
    invitation = inviting.place(slot, teacher)
    now = timezone.now()
    invitation.auto_planned = True
    invitation.why = why[:200]
    invitation.status = Invitation.Status.PENDING
    invitation.sent_at = now
    invitation.deadline_at = inviting.deadline_for(invitation, now)
    invitation.save(update_fields=["auto_planned", "why", "status", "sent_at", "deadline_at"])
    applied, _ = inviting.record_response(invitation, True, Invitation.Channel.PORTAL)
    if not applied:
        raise ValueError("Could not confirm the new seat.")
    return invitation


def _free_support_seat(program):
    for seat in program.teacher_slots.filter(support_job__isnull=True, role__in=SUPPORT_ROLES).order_by("sort_order"):
        if picker.is_empty(seat):
            return seat, False
    held = sum(1 for seat in program.teacher_slots.filter(support_job__isnull=True, role__in=SUPPORT_ROLES) if picker.held(seat))
    if held >= rules.get("pt-support-max", program.region_id):
        return None, False
    last = program.teacher_slots.order_by("-sort_order").values_list("sort_order", flat=True).first()
    seat = TeacherSlot.objects.create(
        program=program,
        role=TeacherSlot.Role.SUPPORTING,
        required_training=inviting.training_for_new_seat(program, TeacherSlot.Role.SUPPORTING),
        is_required=False,
        sort_order=(last or 0) + 1,
    )
    return seat, True


def _holder(slot):
    """The request behind whoever holds this seat: their accepted or pending invitation."""
    live = slot.assignments.filter(withdrawn_at__isnull=True).select_related("invitation").first()
    if live is not None:
        return live.invitation
    return slot.invitations.filter(status=Invitation.Status.PENDING).first()


@transaction.atomic
def request_centre_change(invitation, centre, note="", today=None):
    """Try to move this person to ``centre`` for this date. Returns the request row.

    Raises ValueError with a sentence for the person when it cannot even be asked.
    """
    if not invitation.auto_planned and invitation.teacher.commitment != "part_time":
        raise ValueError("Centre changes are for part-time planned dates.")
    if not holds(invitation):
        raise ValueError("You are no longer on this date.")
    late = too_late(invitation, today)
    if late:
        raise ValueError(late)
    program = invitation.teacher_slot.program
    target = next((p for p in centre_options(invitation) if p.centre_id == getattr(centre, "pk", centre)), None)
    if target is None:
        raise ValueError("There is no program of this kind at that centre on that day.")
    if invitation.centre_requests.filter(status__in=CentreChangeRequest.OPEN).exists():
        raise ValueError("You have already asked for a change on this date. The coordinator is looking at it.")
    teacher = invitation.teacher
    slot = invitation.teacher_slot
    request = CentreChangeRequest(teacher=teacher, invitation=invitation, wanted_centre=target.centre, note=(note or "")[:300])
    here, there = program.centre.name, target.centre.name

    # 1. A free seat, for somebody who only supports.
    if not slot.is_required and slot.role in SUPPORT_ROLES:
        seat, added = _free_support_seat(target)
        if seat is not None:
            problem = _fits(teacher, target, seat, {slot.pk})
            if not problem:
                _release(invitation, f"Moved to {there} at their request.")
                _seat_them(seat, teacher, f"asked to be at {there} this once")
                request.status = Status.MOVED
                request.answer = (
                    f"Done: there was a free seat at {there}, so you are there on "
                    f"{program.start_date:%a %d %b}, and confirmed. Your home centre stays the same."
                )
                request.decided_at = timezone.now()
                request.save()
                return request
            if added:
                seat.delete()

    # 2. A swap with somebody in the same seat there.
    for other_slot in target.teacher_slots.filter(role=slot.role, support_job__isnull=True).order_by("sort_order"):
        other = _holder(other_slot)
        if other is None or other.teacher_id == teacher.pk:
            continue
        if _fits(teacher, target, other_slot, {slot.pk}):
            continue
        if _fits(other.teacher, program, slot, {other_slot.pk}):
            continue
        request.status = Status.SWAP_PROPOSED
        request.swap_with = other
        request.answer = (
            f"We found somebody at {there} who might swap with you. The coordinator will "
            f"look at it, then ask them. Until then you stay on {here}."
        )
        request.save()
        alerts.note(
            program.region_id,
            f"Swap to approve: {teacher.person.full_name} ↔ {other.teacher.person.full_name}",
            f"{teacher.person.full_name} asked to be at {there} instead of {here} on "
            f"{program.start_date:%a %d %b}. {other.teacher.person.full_name} could swap. "
            "Approve or turn it down on the Today page.",
            dedupe=f"pt-swap-found:{request.pk}",
            program=program,
        )
        return request

    # 3. Nothing works: say so at once.
    request.status = Status.REFUSED
    request.answer = (
        f"No free seat or swap is possible at {there} this time. You are still on {here}. "
        "Please answer Yes or No. We will put your home centre first next month."
    )
    request.decided_at = timezone.now()
    request.save()
    return request


@transaction.atomic
def approve_swap(request, by=None):
    if request.status != Status.SWAP_PROPOSED:
        raise ValueError("That swap is no longer waiting for you.")
    if not holds(request.invitation) or request.swap_with is None or not holds(request.swap_with):
        request.status = Status.WITHDRAWN
        request.decided_at, request.decided_by = timezone.now(), by
        request.save()
        raise ValueError("One of them is no longer on that date, so the swap cannot happen.")
    request.status = Status.SWAP_ASKED
    request.decided_at, request.decided_by = timezone.now(), by
    request.save()
    alerts.ask_to_swap(request)
    return request


@transaction.atomic
def turn_down_swap(request, by=None):
    if request.status != Status.SWAP_PROPOSED:
        raise ValueError("That swap is no longer waiting for you.")
    request.status = Status.TURNED_DOWN
    request.decided_at, request.decided_by = timezone.now(), by
    request.answer = (
        f"The coordinator could not make the swap work this time. You are still on "
        f"{request.program.centre.name}. Please answer Yes or No."
    )
    request.save()
    alerts.tell_teacher(request.teacher.person, request.program, request.answer, dedupe=f"pt-swap-down:{request.pk}")
    return request


@transaction.atomic
def answer_swap(request, yes):
    """The other person's answer. Yes swaps them both, confirmed; No changes nothing."""
    if request.status != Status.SWAP_ASKED:
        raise ValueError("This swap is no longer open.")
    first, other = request.invitation, request.swap_with
    program = first.teacher_slot.program
    if not yes:
        request.status = Status.OTHER_SAID_NO
        request.answer = (
            f"The swap to {request.wanted_centre.name} did not work out this time. You are still on "
            f"{program.centre.name}. Please answer Yes or No."
        )
        request.save()
        alerts.tell_teacher(first.teacher.person, program, request.answer, dedupe=f"pt-swap-no:{request.pk}")
        return request
    if not holds(first) or other is None or not holds(other):
        request.status = Status.WITHDRAWN
        request.save()
        raise ValueError("One of you is no longer on that date, so nothing has changed.")
    seat_a, seat_b = first.teacher_slot, other.teacher_slot
    a, b = first.teacher, other.teacher
    _release(first, f"Swapped with {b.person.full_name}, at their request.")
    _release(other, f"Swapped with {a.person.full_name}, who asked for this centre.")
    _seat_them(seat_b, a, f"asked to be at {seat_b.program.centre.name} this once")
    _seat_them(seat_a, b, f"swapped with {a.person.full_name}")
    request.status = Status.SWAPPED
    request.answer = (
        f"Done: {b.person.full_name} agreed to swap. You are at {seat_b.program.centre.name} on "
        f"{program.start_date:%a %d %b}, and confirmed. Your home centre stays the same."
    )
    request.save()
    alerts.tell_teacher(a.person, seat_b.program, request.answer, dedupe=f"pt-swap-yes:{request.pk}")
    return request


# -------------------------------------------------------------- ready to conduct


def stage_of(teacher, today=None):
    """A newly trained Satsang Ishanga's profile — their stage and supports — or None."""
    region = teacher.serving_region
    if region is None:
        return None
    today = today or timezone.localdate()
    profile = people.profiles(region, today, today, teachers=people.pool(region).filter(pk=teacher.pk)).get(teacher.pk)
    if profile is None or not profile.newly:
        return None
    return profile


def press_ready(teacher, today=None):
    profile = stage_of(teacher, today)
    if profile is None or profile.stage != people.WAITING:
        raise ValueError("The 'ready to conduct' button is for after your support satsangs.")
    teacher.ready_to_conduct_at = timezone.now()
    teacher.save(update_fields=["ready_to_conduct_at"])
    return teacher


def month_of(invitation):
    return first_of(invitation.teacher_slot.starts)
