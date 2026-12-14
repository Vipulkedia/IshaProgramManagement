"""Reports, and the monthly schedule sent to each centre's representatives.

Stage F of the part-time Ishanga integration (docs/part-time-ishanga/12-integration-plan.md).

**Reports** look back over a year, a quarter or a month: a summary, then one row per
centre and one per part-time Ishanga. Everything is counted from what is on file — never
stored — and only a person's own regions' programs are counted.

**The monthly schedule** is one message per centre to its representatives: every program
at the centre that month, with the people **confirmed** on it. Never a draft or a request
still waiting — a centre representative only ever sees who is coming.
"""

import csv
import io
from dataclasses import dataclass
from datetime import date, timedelta

from django.utils import timezone

from . import notify, progress, wording
from .models import Assignment, Feedback, Invitation, Notification, Program

# Financial-year quarters: Q1 is April to June.
QUARTERS = {1: (4, 6), 2: (7, 9), 3: (10, 12), 4: (1, 3)}
FY_MONTHS = [4, 5, 6, 7, 8, 9, 10, 11, 12, 1, 2, 3]


# ------------------------------------------------------------------ the period


def month_end(year, month):
    return date(year + (month == 12), month % 12 + 1, 1) - timedelta(days=1)


def in_fy(fy, month):
    """The calendar year a month falls in, within the financial year starting in ``fy``."""
    return fy if month >= 4 else fy + 1


def period(kind, fy, part=None):
    """(first day, last day, label) for a financial year (April to March), one of its
    quarters (1–4, Q1 = April to June), or one of its months (1–12).

    ``fy`` is the year it starts in: 2026 is FY 2026–27.
    """
    label = f"FY {progress.fy_label(fy)}"
    if kind == "quarter" and part in QUARTERS:
        first, last = QUARTERS[part]
        year = in_fy(fy, first)
        return date(year, first, 1), month_end(year, last), f"Q{part} {label}"
    if kind == "month" and part and 1 <= part <= 12:
        year = in_fy(fy, part)
        first = date(year, part, 1)
        return first, month_end(year, part), first.strftime("%B %Y")
    return date(fy, 4, 1), date(fy + 1, 3, 31), label


def quarter_of(day):
    return ((day.month - 4) % 12) // 3 + 1


# ------------------------------------------------------------------- the report


@dataclass
class Report:
    label: str
    first: date
    last: date
    summary: dict
    centres: list
    ishangas: list


def _seat_counts(programs):
    """(required seats, filled) on these programs' own seats."""
    from .models import TeacherSlot

    seats = TeacherSlot.objects.filter(program__in=programs, is_required=True, support_job__isnull=True)
    filled = seats.filter(assignments__withdrawn_at__isnull=True, assignments__isnull=False).distinct()
    return seats.count(), filled.count()


def build(programs, teachers, first, last, label, today=None):
    """The report for these programs (already limited to what the viewer may see)."""
    today = today or timezone.localdate()
    in_period = programs.filter(start_date__gte=first, start_date__lte=last)
    held = in_period.exclude(status=Program.Status.CANCELLED).filter(end_date__lt=today)
    cancelled = in_period.filter(status=Program.Status.CANCELLED)
    seats, filled = _seat_counts(in_period.exclude(status=Program.Status.CANCELLED))

    pulled = Assignment.objects.filter(
        teacher_slot__program__in=programs,
        withdrawn_by=Assignment.WithdrawnBy.TEACHER,
        withdrawn_at__date__gte=first,
        withdrawn_at__date__lte=last,
    )
    declined = Invitation.objects.filter(
        teacher_slot__program__in=programs,
        status=Invitation.Status.DECLINED,
        responded_at__date__gte=first,
        responded_at__date__lte=last,
    )
    asked_feedback = Feedback.objects.filter(
        assignment__teacher_slot__program__in=held
    )
    summary = {
        "Programs held": held.count(),
        "Programs cancelled": cancelled.count(),
        "Programs still ahead": in_period.exclude(status=Program.Status.CANCELLED).filter(end_date__gte=today).count(),
        "Seats filled": f"{filled} of {seats}",
        "Pull-outs": pulled.count(),
        "Of them emergencies": pulled.filter(is_emergency=True).count(),
        "Requests declined": declined.count(),
        "Feedback shared": f"{asked_feedback.filter(submitted_at__isnull=False).count()} of {asked_feedback.count()}",
    }

    centres = []
    for centre_id, name in (
        in_period.exclude(centre__isnull=True).values_list("centre_id", "centre__name").distinct().order_by("centre__name")
    ):
        mine = in_period.filter(centre_id=centre_id)
        live = mine.exclude(status=Program.Status.CANCELLED)
        c_seats, c_filled = _seat_counts(live)
        centres.append(
            {
                "centre": name,
                "programs": mine.count(),
                "held": live.filter(end_date__lt=today).count(),
                "cancelled": mine.filter(status=Program.Status.CANCELLED).count(),
                "seats": f"{c_filled} of {c_seats}",
                "pull_outs": pulled.filter(teacher_slot__program__centre_id=centre_id).count(),
            }
        )

    ishangas = []
    for teacher in progress.tracked(teachers).select_related("person", "home_centre").order_by("person__full_name"):
        in_person = online = 0
        for assignment in progress._live(teacher, teacher.serving_region_id):
            kind, start, end = progress.seat_counts(assignment.teacher_slot)
            if not (first <= start <= last) or end >= today:
                continue
            if kind == progress.IN_PERSON:
                in_person += 1
            elif kind == progress.ONLINE:
                online += 1
        owed = Feedback.objects.filter(
            assignment__teacher=teacher,
            assignment__teacher_slot__program__end_date__gte=first,
            assignment__teacher_slot__program__end_date__lte=last,
        )
        ishangas.append(
            {
                "teacher": teacher,
                "name": teacher.person.full_name,
                "centre": teacher.home_centre.name if teacher.home_centre_id else "",
                "in_person": in_person,
                "online": online,
                "pull_outs": pulled.filter(teacher=teacher).count(),
                "declined": declined.filter(teacher=teacher).count(),
                "feedback": f"{owed.filter(submitted_at__isnull=False).count()} of {owed.count()}",
            }
        )
    return Report(label, first, last, summary, centres, ishangas)


CENTRE_COLUMNS = [
    ("centre", "Centre"), ("programs", "Programs"), ("held", "Held"), ("cancelled", "Cancelled"),
    ("seats", "Seats filled"), ("pull_outs", "Pull-outs"),
]
ISHANGA_COLUMNS = [
    ("name", "Ishanga"), ("centre", "Home centre"), ("in_person", "In person, done"),
    ("online", "Online, done"), ("pull_outs", "Pull-outs"), ("declined", "Declined"), ("feedback", "Feedback shared"),
]


FORMULA_STARTS = ("=", "+", "-", "@", "\t", "\r")


def safe_cell(value):
    """Text that Excel would run as a formula (it starts with = + - @) gets a leading
    apostrophe, so a name typed as "=HYPERLINK(...)" is shown, never run."""
    if isinstance(value, str) and value.startswith(FORMULA_STARTS):
        return "'" + value
    return value


def as_csv(rows, columns):
    """The rows as CSV, starting with a byte-order mark: without it, Excel reads the file
    in the computer's own code page and Hindi names come out as question marks."""
    out = io.StringIO()
    out.write("﻿")
    writer = csv.writer(out)
    writer.writerow([label for _, label in columns])
    for row in rows:
        writer.writerow([safe_cell(row[key]) for key, _ in columns])
    return out.getvalue()


# -------------------------------------------------------- the monthly schedule


def confirmed_on(program):
    """'Conducting: Priya Sharma' lines for the people confirmed on a program's own seats."""
    rows = (
        Assignment.objects.filter(
            teacher_slot__program=program, teacher_slot__support_job__isnull=True, withdrawn_at__isnull=True
        )
        .select_related("teacher__person", "teacher_slot")
        .order_by("teacher_slot__sort_order", "teacher_slot__pk")
    )
    return [f"{a.teacher_slot.get_role_display()}: {a.teacher.person.full_name}" for a in rows]


def schedule_for(centre, first, last, programs):
    """The centre's programs this month, each with who is confirmed."""
    rows = []
    for program in (
        programs.filter(centre=centre, start_date__gte=first, start_date__lte=last)
        .exclude(status=Program.Status.CANCELLED)
        .select_related("program_type", "venue")
        .order_by("start_date")
    ):
        rows.append({"program": program, "people": confirmed_on(program)})
    return rows


def schedule_text(rows):
    lines = []
    for row in rows:
        program = row["program"]
        where = f" · {program.venue.name}" if program.venue_id else ""
        lines.append(f"• {wording.day(program.start_date)} — {program.type_label}{where}")
        for person in row["people"] or ["Nobody confirmed yet"]:
            lines.append(f"    {person}")
    return "\n".join(lines)


def representatives(centre):
    return [
        row.person
        for row in centre.coordinators.filter(kind="representative").select_related("person")
        if row.person.is_active
    ]


def send_schedule(centre, first, last, programs):
    """Queue the month's schedule to each of the centre's representatives. Returns how many."""
    rows = schedule_for(centre, first, last, programs)
    if not rows:
        return 0
    from .models.places import team_name

    stamp = timezone.now().strftime("%Y%m%d%H%M%S")
    sent = 0
    for person in representatives(centre):
        context = {
            "name": person.full_name,
            "team": team_name(centre.region),
            "region": centre.region.name if centre.region_id else "",
            "centre": centre.name,
            "month": first.strftime("%B %Y"),
            "schedule": schedule_text(rows),
            "count": str(len(rows)),
        }
        sent += bool(
            notify.queue_everywhere(
                Notification.Kind.MONTHLY_SCHEDULE,
                person,
                **notify.worded("monthly_schedule", context),
                scheduled_for=timezone.now(),
                dedupe_key=f"schedule:{centre.pk}:{first:%Y-%m}:{person.pk}:{stamp}",
            )
        )
    return sent

