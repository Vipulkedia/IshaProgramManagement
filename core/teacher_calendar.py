"""A teacher's calendar: the next three months as they would plan them (13 Dec 2026).

Every teacher, part time and full time, sees on one page:

- **days of note** — India's holidays, Isha's lunar days (Ekadashi, Amavasya, Purnima,
  Shivaratri) and IYC's events, from :class:`~core.models.CalendarDay`;
- **the programs they could take** — in their region, with a seat their trainings and
  languages fit. A part-time teacher sees their own area only: their home centre and
  the centres near it (their own list if they have one, else their centre's), and the
  Online centre. A full-time teacher sees the whole region, but not the part-time
  plan's three programs (Monthly Satsang, Practice Correction, Ekadashi Sadhana),
  which only part-timers are planned for (user, 14 Dec 2026). Hatha Yoga programs
  show only to Hatha Yoga teachers — and to every one of them in the region,
  wherever they live, because Hatha Yoga teachers travel (user, 14 Dec 2026).
  Programs they are already on, or have been asked about, always show;
- **their days away**, each stretch with its reason.

What they can do here is say no, never yes: "I can't do this one" on a program, and
days away. Choosing who does what stays with the planners — the part-time plan, and
the coordinators' suggested drafts. Being on a program is shown in colour, and pulling
out of one goes through the usual pull-out, with staffing told and the seat reopened.

A review that comes with a program (an IE 4D's SCK Review) is not shown on its own:
it follows the program's Conducting teacher.
"""

import calendar
from dataclasses import dataclass, field
from datetime import date, timedelta

from django.utils import timezone

from . import dates
from .models.access import HY_CATEGORY
from .models import (
    Assignment,
    CalendarDay,
    Invitation,
    Program,
    ProgramOptOut,
    Teacher,
    TeacherSlot,
    Training,
)

MONTHS = 4  # this month and the next three: "the next three months", whole

# What a program is to this teacher, most telling first.
ON, ASKED, OPTED_OUT, OPEN, FULL = "on", "asked", "opted_out", "open", "full"


def add_months(day, months):
    month = day.month - 1 + months
    return date(day.year + month // 12, month % 12 + 1, 1)


def window(today):
    """The first and last day shown, and the first of each month shown."""
    firsts = [add_months(today.replace(day=1), n) for n in range(MONTHS)]
    last = add_months(firsts[-1], 1) - timedelta(days=1)
    return today, last, firsts


# ------------------------------------------------------------------- who sees what


def area(teacher):
    """The centres a part-time teacher's programs come from, or None for "the whole
    region" (a full-time teacher). An empty set means none: no home centre."""
    if teacher.commitment != Teacher.Commitment.PART_TIME:
        return None
    reach = set(teacher.additional_centres.values_list("pk", flat=True))
    if teacher.home_centre_id:
        if not reach:
            reach = set(teacher.home_centre.nearby.values_list("pk", flat=True))
        reach.add(teacher.home_centre_id)
    return reach


def region_of(teacher):
    if teacher.serving_region_id:
        return teacher.serving_region_id
    return teacher.home_centre.region_id if teacher.home_centre_id else None


@dataclass
class Fit:
    """What a teacher holds, worked out once, to test every seat against."""

    rank: int
    others: set
    languages: set
    newly: bool
    hatha_yoga: bool = False

    @classmethod
    def of(cls, teacher):
        rank, others, hatha_yoga = 0, set(), False
        for training in teacher.trainings.all():
            if training.kind == Training.Kind.LADDER:
                rank = max(rank, training.rank or 0)
            else:
                others.add(training.pk)
                hatha_yoga = hatha_yoga or training.kind == Training.Kind.HY
        return cls(
            rank=rank,
            others=others,
            languages=set(teacher.languages.values_list("pk", flat=True)),
            newly=teacher.is_newly_trained(),
            hatha_yoga=hatha_yoga,
        )

    def seat(self, slot):
        training = slot.required_training
        if training is not None:
            if training.kind == Training.Kind.LADDER:
                if self.rank < (training.rank or 0):
                    return False
            elif training.pk not in self.others:
                return False
        if slot.role in TeacherSlot.NEEDS_EXPERIENCE and self.newly:
            return False
        return True

    def program(self, program, slots):
        if program.is_hatha_yoga and not self.hatha_yoga:
            return False
        if program.language_id and program.language_id not in self.languages:
            return False
        return any(self.seat(slot) for slot in slots)


# ------------------------------------------------------------------- the programs


@dataclass
class Row:
    """One program on the teacher's calendar, as it stands for them."""

    program: Program
    state: str
    role: str = ""  # their seat's role, when they are on it or asked
    assignment: Assignment = None
    invitation: Invitation = None
    opt_out: ProgramOptOut = None

    @property
    def days(self):
        return list(dates.days_in(self.program.start_date, self.program.end_date))


def programs_for(teacher, today=None):
    """Every program on this teacher's calendar, in date order, as :class:`Row`."""
    today = today or timezone.localdate()
    first, last, _ = window(today)
    span = dict(start_date__lte=last, end_date__gte=first)

    mine = {}
    for assignment in Assignment.objects.filter(
        teacher=teacher,
        withdrawn_at__isnull=True,
        teacher_slot__support_job__isnull=True,
        teacher_slot__program__start_date__lte=last,
        teacher_slot__program__end_date__gte=first,
    ).select_related("teacher_slot"):
        mine.setdefault(assignment.teacher_slot.program_id, assignment)
    asked = {}
    for invitation in Invitation.objects.filter(
        teacher=teacher,
        status=Invitation.Status.PENDING,
        teacher_slot__support_job__isnull=True,
        teacher_slot__program__start_date__lte=last,
        teacher_slot__program__end_date__gte=first,
    ).select_related("teacher_slot"):
        asked.setdefault(invitation.teacher_slot.program_id, invitation)
    opted = {o.program_id: o for o in ProgramOptOut.objects.filter(teacher=teacher, program__end_date__gte=first)}

    region = region_of(teacher)
    centres = area(teacher)
    found = Program.objects.none()
    if region is not None:
        found = Program.objects.filter(region_id=region, **span)
        if centres is not None:
            # Online has no region of its own: every region runs programs there.
            found = found.filter(centre_id__in=centres) | found.filter(centre__region__isnull=True)
        else:
            from .autoplan import rules

            found = found.exclude(program_type_id__in=rules.plan_type_ids())
        if teacher.trainings.filter(kind=Training.Kind.HY).exists():
            found = found | Program.objects.filter(region_id=region, program_type__category__code=HY_CATEGORY, **span)
    found = found | Program.objects.filter(pk__in=set(mine) | set(asked))
    found = (
        found.exclude(status=Program.Status.CANCELLED)
        .filter(part_of__isnull=True)
        .select_related("program_type__category", "centre", "venue", "language")
        .prefetch_related("teacher_slots__required_training", "teacher_slots__assignments")
        .order_by("start_date", "program_type__name", "pk")
        .distinct()
    )

    fit = Fit.of(teacher)
    rows = []
    for program in found:
        slots = [s for s in program.teacher_slots.all() if s.support_job_id is None]
        if program.pk in mine:
            assignment = mine[program.pk]
            rows.append(Row(program, ON, role=assignment.teacher_slot.get_role_display(), assignment=assignment))
        elif program.pk in asked:
            invitation = asked[program.pk]
            rows.append(Row(program, ASKED, role=invitation.teacher_slot.get_role_display(), invitation=invitation))
        elif program.end_date < today:
            continue  # over, and they were not on it
        elif not fit.program(program, slots):
            continue
        elif program.pk in opted:
            rows.append(Row(program, OPTED_OUT, opt_out=opted[program.pk]))
        else:
            required = [s for s in slots if s.is_required]
            filled = all(any(a.withdrawn_at is None for a in s.assignments.all()) for s in required)
            rows.append(Row(program, FULL if required and filled else OPEN))
    return rows


# ------------------------------------------------------------------- the grid


@dataclass
class Day:
    date: date
    past: bool
    today: bool
    notes: list = field(default_factory=list)  # (source, name)
    programs: list = field(default_factory=list)  # Row
    away: object = None  # the stretch, when away

    @property
    def chips(self):
        """The day's programs as short labels, one per program type and state: twelve
        Monthly Satsangs on one Sunday read "Monthly Satsang × 12", not twelve lines."""
        order = [ON, ASKED, OPEN, FULL, OPTED_OUT]
        groups = {}
        for row in self.programs:
            groups.setdefault((order.index(row.state), row.program.type_label), []).append(row)
        chips = []
        for (rank, label), rows in sorted(groups.items()):
            if len(rows) == 1 and rows[0].program.centre_id:
                label = f"{label} · {rows[0].program.centre.name}"
            elif len(rows) > 1:
                label = f"{label} × {len(rows)}"
            chips.append({"state": order[rank], "label": label})
        return chips


def days_of_note(first, last):
    """{day: [(source, name), ...]} from the calendars, every day of each entry."""
    found = {}
    for entry in CalendarDay.objects.filter(start__lte=last, end__gte=first).order_by("start", "name"):
        for day in dates.days_in(max(entry.start, first), min(entry.end, last)):
            found.setdefault(day, []).append((entry.source, entry.name))
    return found


def build(teacher, today=None):
    """Everything the page shows: the months as grids, the programs, the days away."""
    today = today or timezone.localdate()
    first, last, firsts = window(today)
    rows = programs_for(teacher, today)
    notes = days_of_note(first.replace(day=1), last)
    away = dates.marked_days(teacher, today)
    by_day = {}
    for row in rows:
        for day in row.days:
            by_day.setdefault(day, []).append(row)

    months = []
    for start in firsts:
        weeks = []
        for week in calendar.Calendar(firstweekday=0).monthdatescalendar(start.year, start.month):
            weeks.append(
                [
                    Day(
                        date=day,
                        past=day < today,
                        today=day == today,
                        notes=notes.get(day, []),
                        programs=by_day.get(day, []),
                        away=away.get(day),
                    )
                    if day.month == start.month
                    else None
                    for day in week
                ]
            )
        in_month = [
            row
            for row in rows
            if row.program.start_date <= add_months(start, 1) - timedelta(days=1)
            and row.program.end_date >= start
        ]
        months.append(
            {
                "first": start,
                "key": start.strftime("%Y-%m"),
                "label": f"{calendar.month_name[start.month]} {start.year}",
                "weeks": weeks,
                "programs": in_month,
                "notes": sorted(
                    ((day, source, name) for day, items in notes.items() if day.month == start.month and day.year == start.year for source, name in items),
                ),
            }
        )
    return {
        "months": months,
        "rows": rows,
        "away": list(dates.upcoming(teacher, today)),
        "no_area": area(teacher) == set(),
        "first": first,
        "last": last,
    }


# ------------------------------------------------------------------- saying no


def row_for(teacher, program_id, today=None):
    """This program as it stands on the teacher's calendar, or None if it is not there."""
    for row in programs_for(teacher, today):
        if row.program.pk == program_id:
            return row
    return None


def opt_out(teacher, program_id, reason, today=None):
    """"I can't do this one." Kept with the reason, for the planners and coordinators.

    A draft with their name on it is taken off: nobody told them about it, and it would
    only be sent to be declined. Being on the program, or asked, is not this — those
    are a pull-out and an answer.
    """
    from . import inviting
    from .models import StaffingEvent

    reason = (reason or "").strip()
    row = row_for(teacher, program_id, today)
    if row is None:
        raise ValueError("That program is not on your calendar.")
    if row.state == ON:
        raise ValueError("You are on this program. Use Pull out to come off it.")
    if row.state == ASKED:
        raise ValueError("You have been asked about this program. Please answer the request instead.")
    if row.state == OPTED_OUT:
        raise ValueError("You have already said you can't do this one.")
    if not reason:
        raise ValueError("Please say why, in a few words.")
    program = row.program
    for draft in Invitation.objects.filter(
        teacher=teacher, status=Invitation.Status.DRAFT
    ).filter(teacher_slot__program__in=[program.pk, *program.linked_reviews.values_list("pk", flat=True)]):
        inviting.remove_draft(draft)
    made = ProgramOptOut.objects.create(teacher=teacher, program=program, reason=reason[:300])
    inviting.log(program, StaffingEvent.Kind.OPTED_OUT, teacher=teacher, note=reason)
    return made


def undo_opt_out(teacher, program_id):
    """Take back "I can't do this one". They can be planned for it again."""
    from . import inviting
    from .models import StaffingEvent

    made = ProgramOptOut.objects.filter(teacher=teacher, program_id=program_id).select_related("program").first()
    if made is None:
        raise ValueError("You had not said you can't do that one.")
    made.delete()
    inviting.log(made.program, StaffingEvent.Kind.OPT_OUT_UNDONE, teacher=teacher)
    return made
