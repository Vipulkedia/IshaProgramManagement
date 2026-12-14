"""Building a month, and sending it — by the coordinator's hand, or by itself.

Since 14 Dec 2026 the plan runs a quarter at a time (:mod:`.quarters`): the months are
built together after the opt-out week, and sent as one message per person.

**Agreed (Q3):** the coordinator looks over each new month and presses **Send**. A
switch lets them make it automatic later. When it is automatic, a program with a
problem — a required seat nobody could fill, or a date near a festival not yet marked
"keep" — is held back for the coordinator, the rest go out, and the coordinator gets a
short summary of both.

**Once sent, the plan stays put.** Building again only fills empty seats; nobody who has
been asked, or said yes, is moved by the plan.
"""

from django.db import transaction
from django.utils import timezone

from .. import inviting
from ..models import Invitation, PlanMonth, PlanSeen, Program
from . import alerts, months, picker, rules
from .months import first_of, in_month


@transaction.atomic
def build(region, month, *, by=None, today=None):
    """Make the month's programs and fill their seats as drafts. Returns (built, filled)."""
    today = today or timezone.localdate()
    month = first_of(month)
    made = months.make_programs(region, month, today)
    filled = picker.fill_month(region, month, today, by=by)
    plan, _ = PlanMonth.objects.get_or_create(region=region, month=month)
    plan.built_at = timezone.now()
    plan.built_by = by
    plan.save(update_fields=["built_at", "built_by"])
    return made, filled


def month_programs(region, month):
    types = rules.types().values()
    return (
        in_month(Program.objects.filter(region=region, program_type__in=types), first_of(month))
        .exclude(status="cancelled")
        .select_related("program_type", "centre", "venue", "region")
        .order_by("start_date", "centre__name")
    )


def drafts(programs):
    return Invitation.objects.filter(
        status=Invitation.Status.DRAFT, teacher_slot__program__in=list(programs)
    ).select_related("teacher__person", "teacher_slot__program")


def empty_required(program):
    return [seat for seat in program.teacher_slots.filter(is_required=True, support_job__isnull=True) if picker.is_empty(seat)]


def problems(program):
    """Why an automatic send would hold this program back: [] when it can go."""
    found = []
    for seat in empty_required(program):
        found.append(f"nobody to be {seat.get_role_display().lower()}")
    if months.festival_flags(program) and not PlanSeen.objects.filter(key=months.festival_key(program)).exists():
        found.append("near a festival")
    return found


@transaction.atomic
def send_month(region, month, *, by=None, hold_problems=False, today=None):
    """Send every draft on the month's programs. Returns (sent, held: {program: reasons})."""
    today = today or timezone.localdate()
    month = first_of(month)
    sent, held = [], {}
    for program in month_programs(region, month).filter(start_date__gte=today):
        if hold_problems:
            reasons = problems(program)
            if reasons:
                held[program] = reasons
                continue
        for invitation in drafts([program]):
            sent.append(inviting.send(invitation, by=by))
    # The IE support jobs the plan fills (Step 7, the 40-day groups) go too.
    seats = [seat for _, seat in picker.ie_seats(region, month, today)]
    for invitation in Invitation.objects.filter(status=Invitation.Status.DRAFT, teacher_slot__in=seats):
        sent.append(inviting.send(invitation, by=by))
    plan, _ = PlanMonth.objects.get_or_create(region=region, month=month)
    plan.sent_at = timezone.now()
    plan.sent_by = by
    plan.held_back = "\n".join(
        f"{p.type_label} at {p.centre.name if p.centre_id else 'online'}, {p.start_date:%a %d %b}: {', '.join(r)}"
        for p, r in held.items()
    )
    plan.save(update_fields=["sent_at", "sent_by", "held_back"])
    return sent, held


# The daily run builds a quarter at a time now: see :mod:`.quarters` (14 Dec 2026).
