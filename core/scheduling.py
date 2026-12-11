"""Adding programs — one, or many at once.

The region schedules most of its year in patterns: Monthly Satsang on the third Sunday
at a dozen centres, a Sadhana Support every Saturday. Typing each of those as its own
program is how the old sheet came to have six hundred rows. So the add screen takes a
program type, a set of centres, and a pattern of dates, and turns them into a list the
person checks before anything is saved — with every clash against a program already at
that centre called out.

:func:`start_dates` works out the dates. :func:`preview` pairs them with centres and
looks for clashes. :func:`create` makes the programs, each set up exactly as one added in
the back office would be: days, teacher slots, milestones and status.
"""

import calendar
from dataclasses import dataclass, field
from datetime import date, timedelta

from django.db import transaction

from . import support
from . import linked
from .models import Program, Region, create_stage_statuses

SPECIFIC = "specific"
MONTHLY = "monthly"
WEEKLY = "weekly"

LAST = 5  # "the last Sunday of the month", alongside first to fourth

# A pattern can run for a year at most; anything longer is a typo, not a plan.
MAX_DAYS = 400


def nth_weekday(year, month, weekday, nth):
    """The ``nth`` ``weekday`` of a month (Monday is 0), or None if it has none.

    ``nth`` of 5 means the last one, which every month has.
    """
    days = [
        week[weekday]
        for week in calendar.Calendar().monthdatescalendar(year, month)
        if week[weekday].month == month
    ]
    if nth == LAST:
        return days[-1]
    return days[nth - 1] if nth <= len(days) else None


def months_between(first, last):
    year, month = first.year, first.month
    while (year, month) <= (last.year, last.month):
        yield year, month
        month += 1
        if month > 12:
            year, month = year + 1, 1


def start_dates(mode, *, specific=(), weekday=None, nth=None, first=None, last=None):
    """The start dates a pattern produces, sorted and without repeats."""
    if mode == SPECIFIC:
        return sorted(set(specific))
    if first is None or last is None or last < first:
        return []
    last = min(last, first + timedelta(days=MAX_DAYS))
    found = []
    if mode == WEEKLY:
        day = first + timedelta(days=(weekday - first.weekday()) % 7)
        while day <= last:
            found.append(day)
            day += timedelta(days=7)
    elif mode == MONTHLY:
        for year, month in months_between(first, last):
            day = nth_weekday(year, month, weekday, nth)
            if day and first <= day <= last:
                found.append(day)
    return found


@dataclass
class Row:
    """One program the screen proposes to add."""

    centre: object
    start: date
    end: date
    clashes: list = field(default_factory=list)
    duplicate: bool = False

    @property
    def key(self):
        return f"{self.centre.pk}|{self.start.isoformat()}"


def preview(program_type, centres, starts, duration_days=None):
    """Every (centre, date) pair, each with whatever it would clash with.

    A clash is a program at the same centre whose days overlap, that is not cancelled.
    The same program type on the same first day is a *duplicate* — almost always a
    second click rather than a plan — and is offered unticked.
    """
    days = max(1, duration_days or program_type.typical_duration_days or 1)
    rows = []
    for centre in centres:
        for start in starts:
            end = start + timedelta(days=days - 1)
            overlapping = list(
                Program.objects.filter(
                    centre=centre, start_date__lte=end, end_date__gte=start
                )
                .exclude(status=Program.Status.CANCELLED)
                .select_related("program_type")
            )
            rows.append(
                Row(
                    centre=centre,
                    start=start,
                    end=end,
                    clashes=overlapping,
                    duplicate=any(
                        p.program_type_id == program_type.pk and p.start_date == start
                        for p in overlapping
                    ),
                )
            )
    rows.sort(key=lambda row: (row.start, row.centre.name))
    return rows


def default_region():
    """The region a program at a centre with none (Online) belongs to, if nobody said.

    Online is shared by every region, so the program has to say whose it is, and the
    add-programs screen asks. This is only the fallback for callers that do not: the
    region with the most centres.
    """
    from django.db.models import Count

    return Region.objects.annotate(n=Count("centres")).order_by("-n").first()


@transaction.atomic
def create(program_type, rows, language=None, region=None, wave=False):
    """Add one program per row, set up as fully as one added in the back office.

    ``region`` is whose programs these are. A row at a real centre always takes its
    centre's region; ``region`` decides for Online rows.
    """
    created = []
    fallback_region = region
    for row in rows:
        region = row.centre.region
        if region is None:
            fallback_region = fallback_region or default_region()
            region = fallback_region
        program = Program.objects.create(
            program_type=program_type,
            centre=row.centre,
            region=region,
            language=language or program_type.default_language,
            start_date=row.start,
            end_date=row.end,
            is_wave=bool(wave) and program_type.name == "IEC",
        )
        program.create_slots_from_template()
        support.create_jobs(program)
        program.create_sessions()
        create_stage_statuses(program)
        linked.ensure_review(program)
        created.append(program)
    return created
