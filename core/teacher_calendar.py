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

Which seats count is the seat's own "meant for" (``TeacherSlot.meant_for``, 14 Dec
2026): a full-timer sees a program for its Conducting seat only; a part-timer for the
seats meant for anyone or for part-timers — never an IE program's first Supporting seat,
which is the coordinator's pick for a full-timer.

What they can do here is mostly say no: "I can't do this one" on a program, and days
away. Choosing who does what stays with the planners — the part-time plan, and the
coordinators' suggested drafts. The one yes is an **opt-in seat** (core/optin.py): a
part-timer sees the empty ones they could take — practice correction support on a last
day, an IE program's extra Supporting seat, an IEO's Pre-Step 7 jobs — and "I'll take
this" makes it theirs at once. Support jobs show as rows of their own, on their own days. Being on a program is shown in colour, and pulling
out of one goes through the usual pull-out, with staffing told and the seat reopened.

A review that comes with a program (an IE 4D's SCK Review) is not shown on its own:
it follows the program's Conducting teacher.
"""

import calendar
from dataclasses import dataclass, field
from datetime import date, timedelta

from django.utils import timezone

from . import dates, optin, support
from .models.access import HY_CATEGORY
from .models import (
    Assignment,
    CalendarDay,
    Invitation,
    Program,
    ProgramOptOut,
    SupportJob,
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
    part_time: bool = True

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
            part_time=teacher.commitment == Teacher.Commitment.PART_TIME,
        )

    def seat(self, slot):
        # Full-timers see Conducting; part-timers the seats meant for them or anyone.
        pool = slot.meant_for
        if pool != "anyone" and not (self.part_time and pool == "part_time"):
            return False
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
    """One program — or one support job on it — on the teacher's calendar, as it stands
    for them."""

    program: Program
    state: str
    role: str = ""  # their seat's role, when they are on it or asked
    assignment: Assignment = None
    invitation: Invitation = None
    opt_out: ProgramOptOut = None
    job: SupportJob = None
    take: TeacherSlot = None  # an empty opt-in seat they could take, when OPEN

    @property
    def label(self):
        return self.job.label if self.job else self.program.type_label

    @property
    def start(self):
        return self.job.start_date if self.job else self.program.start_date

    @property
    def end(self):
        return self.job.end_date if self.job else self.program.end_date

    @property
    def place(self):
        if self.job and self.job.is_online:
            return "Online"
        return self.program.centre.name if self.program.centre_id else "Online"

    @property
    def days(self):
        """The days it shows on. A long online job (a 40-day group) shows on its first
        day only; the list gives its dates."""
        if self.job:
            if self.job.on_days or not self.job.is_online or self.job.duration_days <= support.SHORT_JOB_DAYS:
                return self.job.days
            return [self.job.start_date]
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
            theirs = [s for s in slots if fit.seat(s)]
            # Drafts are the planners' and unseen by teachers: only a holder fills a seat.
            unfilled = [s for s in theirs if not any(a.withdrawn_at is None for a in s.assignments.all())]
            take = next((s for s in unfilled if s.opt_in and optin.is_empty(s)), None) if fit.part_time else None
            rows.append(Row(program, OPEN if unfilled else FULL, take=take))
    rows.extend(job_rows(teacher, fit, region, centres, first, last, today))
    rows.sort(key=lambda row: (row.start, row.label, row.program.pk))
    return rows


def job_rows(teacher, fit, region, centres, first, last, today):
    """The support jobs on the teacher's calendar: the ones they are on or asked about,
    and — for a part-timer — the opt-in ones with an empty seat they could take."""
    span = dict(start_date__lte=last, end_date__gte=first)
    rows, seen = [], set()
    for model, states in ((Assignment, ON), (Invitation, ASKED)):
        held = model.objects.filter(
            teacher=teacher,
            teacher_slot__support_job__start_date__lte=last,
            teacher_slot__support_job__end_date__gte=first,
        ).select_related("teacher_slot__support_job__program__program_type__category", "teacher_slot__support_job__program__centre")
        held = held.filter(withdrawn_at__isnull=True) if model is Assignment else held.filter(status=Invitation.Status.PENDING)
        for item in held:
            job = item.teacher_slot.support_job
            if job.pk in seen or job.program.status == Program.Status.CANCELLED:
                continue
            seen.add(job.pk)
            extra = {"assignment": item} if model is Assignment else {"invitation": item}
            rows.append(Row(job.program, states, role=item.teacher_slot.get_role_display(), job=job, **extra))
    if not fit.part_time or region is None:
        return rows
    jobs = (
        SupportJob.objects.filter(program__region_id=region, seats__opt_in=True, **span)
        .exclude(program__status=Program.Status.CANCELLED)
        .exclude(pk__in=seen)
        .select_related("program__program_type__category", "program__centre", "program__language")
        .distinct()
    )
    opted = set(ProgramOptOut.objects.filter(teacher=teacher).values_list("program_id", flat=True))
    for job in jobs:
        if job.start_date < today or job.program_id in opted:
            continue
        program = job.program
        if not job.is_online and centres is not None and program.centre_id not in centres:
            continue  # in person, outside their area
        if program.language_id and program.language_id not in fit.languages:
            continue
        seat = next((s for s in job.seats.filter(opt_in=True).order_by("sort_order", "pk") if fit.seat(s) and optin.is_empty(s)), None)
        if seat is not None:
            rows.append(Row(program, OPEN, job=job, take=seat))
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
            groups.setdefault((order.index(row.state), row.label), []).append(row)
        chips = []
        for (rank, label), rows in sorted(groups.items()):
            if len(rows) == 1 and rows[0].place != "Online":
                label = f"{label} · {rows[0].place}"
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
            if row.start <= add_months(start, 1) - timedelta(days=1)
            and row.end >= start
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
        if row.program.pk == program_id and row.job is None:
            return row
    return None


def opt_out(teacher, program_id, reason, today=None):
    """"I can't do this one." Kept with the reason, for the planners and coordinators.

    A draft with their name on it is taken off: nobody told them about it, and it would
    only be sent to be declined. The coordinators are told the seat is empty again, so
    it is filled before the month is sent (14 Dec 2026 review). Being on the program, or
    asked, is not this — those are a pull-out and an answer.
    """
    from . import inviting, notify
    from .models import StaffingEvent

    reason = (reason or "").strip()
    row = row_for(teacher, program_id, today)
    if row is None:
        raise ValueError("That program is not on your calendar.")
    if row.state == ON:
        raise ValueError("You are on this program. Press “I can't” on it to come off it.")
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
        slot, key = draft.teacher_slot, f"optout-draft:{draft.pk}"
        inviting.remove_draft(draft)
        notify.queue_slot_open(
            slot,
            teacher,
            f"said they can't do this one: “{reason[:200]}”",
            "Their draft was taken off before anything was sent, so the seat is empty again. "
            "Press Fill gaps on the part-time plan, or open the program to pick someone.",
            dedupe=key,
        )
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
