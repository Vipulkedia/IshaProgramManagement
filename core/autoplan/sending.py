"""Building a month, and sending it — by the coordinator's hand, or by itself.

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


def due_months(region, today=None):
    """Months in the horizon not yet built — what the daily run builds."""
    today = today or timezone.localdate()
    built = set(
        PlanMonth.objects.filter(region=region, built_at__isnull=False).values_list("month", flat=True)
    )
    return [month for month in months.horizon(today, region) if month not in built]


def run_for_region(region, today=None):
    """The daily run for one region with planning switched on. Returns (built, sent)."""
    from . import calendar

    today = today or timezone.localdate()
    calendar.refresh_if_stale(today)
    built = sent = 0
    for month in due_months(region, today):
        made, filled = build(region, month, today=today)
        built += 1
        label = f"{month:%B %Y}"
        if rules.get("pt-auto-send", region):
            went, held = send_month(region, month, hold_problems=True, today=today)
            sent += 1
            text = f"{len(went)} request(s) went out for {label}."
            if held:
                text += "\n\nHeld back for you:\n" + "\n".join(
                    f"• {p.type_label}, {p.centre.name if p.centre_id else 'online'}, {p.start_date:%a %d %b}: {', '.join(r)}"
                    for p, r in held.items()
                )
            alerts.note(region.pk, f"{label}: the plan went out", text, dedupe=f"pt-sent:{region.pk}:{month}")
        else:
            text = (
                f"{len(made.created)} program(s) made, {len(filled.placed)} people drafted, "
                f"{len(filled.short)} required seat(s) nobody could fill. Nobody has been told yet."
            )
            if filled.notes:
                text += "\n\n" + "\n".join(f"• {note}" for note in filled.notes)
            alerts.note(
                region.pk,
                f"{label} is ready to send",
                text,
                dedupe=f"pt-ready:{region.pk}:{month}",
                link=alerts.channels.site_url(f"/pt/{month:%Y-%m}/?region={region.pk}"),
            )
    return built, sent
