"""The monitor for a newly trained Satsang Ishanga (user, 2026-12-12).

The one rule: when a newly trained Satsang Ishanga conducts a Monthly Satsang, an
experienced Ishanga with Satsang or higher is there as Monitoring, until a coordinator
presses Mark experienced. Every other program treats them like anybody else.

The program type says whether it is covered (``ProgramType.monitor_new_satsang``,
ticked for Monthly Satsang), and the setting ``monitor-new-satsang`` turns the rule off
everywhere.

The seat this adds is the program's one *required* Monitoring seat: a Monitoring seat a
coordinator adds by hand is never required, so the two cannot be confused. It is added
as soon as a newly trained Ishanga is drafted, asked or placed to conduct, and taken
away again — if still empty — once nobody newly trained is conducting.
"""

from .models import Invitation, Setting, TeacherSlot, Training

SETTING = "monitor-new-satsang"


def rule_on(program):
    return program.program_type.monitor_new_satsang and Setting.get_bool(
        SETTING, True, region=program.region_id
    )


def conductors(program):
    """Everybody conducting this program or lined up to: placed, asked, or drafted."""
    seats = program.teacher_slots.filter(role=TeacherSlot.Role.CONDUCTING, support_job__isnull=True)
    people = []
    for seat in seats:
        live = seat.assignments.filter(withdrawn_at__isnull=True).select_related("teacher").first()
        if live:
            people.append(live.teacher)
            continue
        offer = (
            seat.invitations.filter(status__in=[Invitation.Status.DRAFT, Invitation.Status.PENDING])
            .select_related("teacher")
            .first()
        )
        if offer:
            people.append(offer.teacher)
    return people


def needs_monitor(program):
    return rule_on(program) and any(t.is_newly_trained() for t in conductors(program))


def _is_free(seat):
    return not seat.assignments.filter(withdrawn_at__isnull=True).exists() and not seat.invitations.filter(
        status__in=[Invitation.Status.DRAFT, Invitation.Status.PENDING]
    ).exists()


def sync(program):
    """Add the required Monitoring seat if it is needed, or drop it if empty and not.

    Returns "added", "removed" or "".
    """
    if program.status in {"cancelled", "completed"}:
        return ""
    ours = program.teacher_slots.filter(
        role=TeacherSlot.Role.MONITORING, is_required=True, support_job__isnull=True
    )
    if needs_monitor(program):
        if ours.exists():
            return ""
        last = program.teacher_slots.order_by("-sort_order").values_list("sort_order", flat=True).first()
        TeacherSlot.objects.create(
            program=program,
            role=TeacherSlot.Role.MONITORING,
            required_training=Training.objects.filter(code="SATSANG").first(),
            is_required=True,
            sort_order=(last or 0) + 1,
        )
        return "added"
    removed = ""
    for seat in ours:
        if _is_free(seat):
            seat.delete()
            removed = "removed"
    return removed


def sync_for_teacher(teacher, today=None):
    """After somebody is marked experienced (or unmarked): every program ahead they conduct."""
    from django.utils import timezone

    today = today or timezone.localdate()
    from .models import Program

    programs = Program.objects.filter(
        start_date__gte=today,
        program_type__monitor_new_satsang=True,
        teacher_slots__role=TeacherSlot.Role.CONDUCTING,
    ).filter(
        _held_by(teacher)
    ).distinct()
    return [p for p in programs if sync(p)]


def _held_by(teacher):
    from django.db.models import Q

    return Q(teacher_slots__assignments__teacher=teacher, teacher_slots__assignments__withdrawn_at__isnull=True) | Q(
        teacher_slots__invitations__teacher=teacher,
        teacher_slots__invitations__status__in=[Invitation.Status.DRAFT, Invitation.Status.PENDING],
    )
