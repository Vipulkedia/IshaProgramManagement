"""Making a month's part-time programs, and flagging the dates that clash with festivals.

**Where and when.** The Monthly Satsang falls on the 1st Sunday and Practice Correction
on the 3rd, at the centres the coordinator ticks (by default, wherever they were held
most recently). Ekadashi Sadhana falls on each Ekadashi of Isha's calendar, at South
Delhi's Shrine hall to start with.

**What already exists is left alone.** A kind the region had already scheduled by hand
in a month — any Satsang, or any Practice Correction, there when the month is first
built — gets no more of that kind: a centre with none that month is the region's own
choice. A kind with no dates at all that month is made as usual (the loaded sheet has no
Practice Correction in February 2027 and no Satsang in April 2027). A program the
coordinator cancelled is never made again. Ekadashi is added wherever a day has none.

**Festivals.** A date on, or within a day either side of, a blocking festival is
flagged; for a satsang the setup day before counts too. The coordinator moves the date,
or marks it "keep" — either clears the flag.
"""

from dataclasses import dataclass, field
from datetime import date, timedelta

from django.db import transaction
from django.utils import timezone

from .. import scheduling
from ..models import PlanMonth, PlanSeen, Program
from . import calendar, rules
from .rules import EKADASHI, KIND_NAMES, NTH_SUNDAY, PC, SATSANG, SUNDAY


def first_of(day):
    return day.replace(day=1)


def add_months(month, n):
    index = month.year * 12 + month.month - 1 + n
    return date(index // 12, index % 12 + 1, 1)


def last_of(month):
    return add_months(month, 1) - timedelta(days=1)


def horizon(today=None, region=None):
    """The months each part-timer sees: next month to N months ahead."""
    today = today or timezone.localdate()
    ahead = rules.get("pt-months-ahead", region)
    this = first_of(today)
    return [add_months(this, n) for n in range(1, ahead + 1)]


def dates_for(kind, month):
    if kind in NTH_SUNDAY:
        day = scheduling.nth_weekday(month.year, month.month, SUNDAY, NTH_SUNDAY[kind])
        return [day] if day else []
    return calendar.ekadashi_days(month, last_of(month))


def in_month(queryset, month):
    return queryset.filter(start_date__gte=month, start_date__lte=last_of(month))


@dataclass
class Built:
    month: date
    created: list = field(default_factory=list)
    notes: list = field(default_factory=list)


def _copy_from_last(program, hall=True):
    """A new satsang takes the hall and language its centre used last time. A Practice
    Correction takes the language only: its hall is the centre's to confirm (14 Dec 2026)."""
    before = (
        Program.objects.filter(program_type=program.program_type, centre=program.centre, start_date__lt=program.start_date)
        .exclude(pk=program.pk)
        .exclude(venue__isnull=True, language__isnull=True)
        .order_by("-start_date")
        .first()
    )
    changed = []
    if before is not None:
        if hall and before.venue_id and program.venue_id is None:
            program.venue_id = before.venue_id
            changed.append("venue")
        if before.language_id and program.language_id is None:
            program.language_id = before.language_id
            changed.append("language")
    if changed:
        program.save(update_fields=changed)


@transaction.atomic
def make_programs(region, month, today=None):
    """Make whatever of this month's part-time programs is missing. Returns a Built."""
    today = today or timezone.localdate()
    month = first_of(month)
    built = Built(month=month)
    types = rules.types()
    plan, _ = PlanMonth.objects.get_or_create(region=region, month=month)
    if plan.built_at is None and plan.made_at is None:  # the first time: what the region had
        plan.hand_planned = ",".join(
            kind
            for kind in (SATSANG, PC)
            if kind in types and in_month(Program.objects.filter(region=region, program_type=types[kind]), month).exists()
        )
        plan.made_at = timezone.now()
        plan.save(update_fields=["hand_planned", "made_at"])
    by_hand = set(filter(None, plan.hand_planned.split(",")))
    made = set(filter(None, plan.made_keys.splitlines()))
    if not made and plan.made_at and plan.made_at < timezone.now() - timedelta(minutes=1):
        # Made before made_keys existed: count what the month has now as made.
        for kind in (SATSANG, PC, EKADASHI):
            if kind in types:
                for program in in_month(Program.objects.filter(region=region, program_type=types[kind]), month):
                    made.add(made_key(kind, program.centre_id, program.start_date))
    newly = []

    for kind in (SATSANG, PC, EKADASHI):
        program_type = types.get(kind)
        if program_type is None:
            built.notes.append(f"No program type is named “{rules.get(f'pt-type-{kind}')}”, so no {KIND_NAMES[kind]} was made.")
            continue
        if kind in by_hand:
            continue
        centres = rules.centres_for(kind, region)
        if not centres:
            built.notes.append(f"No centre is ticked for {KIND_NAMES[kind]}.")
            continue
        days = [day for day in dates_for(kind, month) if day > today]
        if kind == EKADASHI and not dates_for(kind, month):
            built.notes.append("No Ekadashi days are known for this month — refresh the calendars.")
        existing = in_month(Program.objects.filter(program_type=program_type, region=region), month)
        rows = []
        for centre in centres:
            for day in days:
                taken = existing.filter(centre=centre)
                if kind == EKADASHI:
                    taken = taken.filter(start_date=day)
                if taken.exists() or made_key(kind, centre.pk, day) in made:
                    continue  # there, or made once and since moved or deleted by hand
                rows.append(scheduling.Row(centre=centre, start=day, end=day))
        for program in scheduling.create(program_type, rows, region=region):
            if kind == EKADASHI:
                venue = rules.ekadashi_venue(program.centre)
                if venue is not None:
                    program.venue = venue
                    program.save(update_fields=["venue"])
            _copy_from_last(program, hall=not (kind == PC and rules.get("pt-pc-needs-hall", region)))
            built.created.append(program)
            newly.append(made_key(kind, program.centre_id, program.start_date))
    if newly or (made and not plan.made_keys):
        plan.made_keys = "\n".join(sorted(made | set(newly)))
        plan.save(update_fields=["made_keys"])
    return built


def made_key(kind, centre_id, day):
    """One made program: a satsang or practice correction is one per centre a month."""
    return f"{kind}:{centre_id}:{day.isoformat()}" if kind == EKADASHI else f"{kind}:{centre_id}"


# ------------------------------------------------------------------------ festivals


def festival_key(program):
    """A "keep" mark is for one program on one date: moving it brings the check back."""
    return f"festival:{program.pk}:{program.start_date.isoformat()}"


def festival_flags(program):
    """Why this program's date is near a blocking festival, one phrase each; [] if not."""
    first = program.start_date
    if program.program_type.setup_day_before:
        first -= timedelta(days=1)
    phrases = []
    for entry in calendar.festivals_near(first, program.end_date, program.region_id):
        phrases.append(f"{entry.name} — {describe_gap(entry, program)}")
    return phrases


def describe_gap(entry, program):
    """'the same day', 'the day before', 'the setup day', 'from 11 Oct to 20 Oct'."""
    day = program.start_date
    if entry.start != entry.end:
        span = f"{entry.start:%d %b} to {entry.end:%d %b}"
        return f"{span}, which covers the date" if entry.start <= day <= entry.end else span
    gap = (entry.start - day).days
    if gap == 0:
        return "the same day"
    if gap == -1:
        return "the setup day" if program.program_type.setup_day_before else "the day before"
    if gap == 1:
        return "the day after"
    return f"{entry.start:%a %d %b}"


def flagged(programs):
    """The programs whose date is near a festival and not yet marked "keep"."""
    rows = []
    for program in programs:
        phrases = festival_flags(program)
        if phrases and not PlanSeen.objects.filter(key=festival_key(program)).exists():
            program.flags = phrases
            rows.append(program)
    return rows
