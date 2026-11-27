"""How each part-time Ishanga is doing against their region's yearly targets.

Everything here is worked out from assignments and invitations as they stand — never
stored — so it cannot drift from what actually happened.

The rules, from the part-time Ishanga design as the region settled them:

- **In person:** each region expects so many programs a period (6 a year by default; a
  region can count by half-year instead). **Progress counts what is done and what is
  coming** — accepted, and asked but not yet answered — in any role. Observing and
  Monitoring count unless the region switches that off.
- **Online:** so many a month (1 by default). A month is **met** by programs done or
  accepted — not by requests still waiting. A run at the Online centre is online; so is
  any program whose type says it counts online.
- **Behind:** done plus coming up is below the target.
- **Quiet:** last volunteered over 90 days ago, or never; nothing coming up; and not
  newly trained (a newly trained Ishanga has not had the chance yet).
- **Did not attend** stops a program counting at all.
- There are **no personal targets**: everybody in a region works to the same one.

Only active, part-time teachers holding a progression rung are tracked. Full-time
teachers and Hatha Yoga teachers have no targets.
"""

from dataclasses import dataclass, field
from datetime import date, timedelta

from django.db.models import Q
from django.utils import timezone

from .models import Assignment, Invitation, ProgramType, Setting, Teacher, Training

IN_PERSON = ProgramType.CountsTowards.IN_PERSON
ONLINE = ProgramType.CountsTowards.ONLINE
NONE = ProgramType.CountsTowards.NONE

QUIET_DAYS = 90
RECENT_PULL_OUT_DAYS = 120
WATCHING_ROLES = {"observing", "monitoring"}


# ----------------------------------------------------------------------- the rules


def counts_as(program):
    """Which target a program counts towards: in person, online, or none."""
    kind = program.program_type.counts_towards
    if kind == NONE:
        return NONE
    if program.centre_id is None or program.centre.region_id is None:
        return ONLINE
    return kind


def seat_counts(slot):
    """(which target, first day, last day) for one seat.

    A seat on an online support job counts online, on the job's own dates. Any other
    seat counts as its program does.
    """
    if slot.support_job_id:
        return ONLINE, slot.support_job.start_date, slot.support_job.end_date
    program = slot.program
    return counts_as(program), program.start_date, program.end_date


def in_person_target(region):
    return Setting.get_int("in-person-target", 6, region=region)


def online_target(region):
    return Setting.get_int("online-target-per-month", 1, region=region)


def counts_watching(region):
    return Setting.get_bool("count-observing", True, region=region)


def period_around(day, region):
    """The (first, last) day of the target period ``day`` falls in.

    A calendar year, January to December; or a half-year, January to June and July to
    December, for a region that counts that way.
    """
    if (Setting.get("in-person-period", "year", region=region) or "year").startswith("half"):
        if day.month <= 6:
            return date(day.year, 1, 1), date(day.year, 6, 30)
        return date(day.year, 7, 1), date(day.year, 12, 31)
    return date(day.year, 1, 1), date(day.year, 12, 31)


def tracked(queryset=None):
    """The teachers who have targets: active, part time, holding a progression rung."""
    queryset = Teacher.objects.all() if queryset is None else queryset
    return queryset.filter(
        is_active=True,
        commitment=Teacher.Commitment.PART_TIME,
        trainings__kind=Training.Kind.LADDER,
    ).distinct()


# ------------------------------------------------------------------- the counting


def _live(teacher, region):
    """Assignments that count: still on, attended, program not cancelled."""
    rows = (
        Assignment.objects.filter(teacher=teacher, withdrawn_at__isnull=True, did_not_attend=False)
        .exclude(teacher_slot__program__status="cancelled")
        .select_related(
            "teacher_slot",
            "teacher_slot__support_job",
            "teacher_slot__program",
            "teacher_slot__program__program_type",
            "teacher_slot__program__centre",
        )
    )
    if not counts_watching(region):
        rows = rows.exclude(teacher_slot__role__in=WATCHING_ROLES)
    return list(rows)


def _asked(teacher, region):
    """Requests sent and not yet answered — they count as coming up, in person."""
    rows = Invitation.objects.filter(
        teacher=teacher, status=Invitation.Status.PENDING
    ).exclude(teacher_slot__program__status="cancelled").select_related(
        "teacher_slot",
        "teacher_slot__support_job",
        "teacher_slot__program",
        "teacher_slot__program__program_type",
        "teacher_slot__program__centre",
    )
    if not counts_watching(region):
        rows = rows.exclude(teacher_slot__role__in=WATCHING_ROLES)
    return list(rows)


@dataclass
class Month:
    first: date
    count: int
    met: bool
    ahead: bool  # the month has not started yet

    @property
    def label(self):
        return self.first.strftime("%b")


@dataclass
class Progress:
    teacher: Teacher
    period: tuple
    target: int
    done: int
    coming: int
    online_target: int
    months: list = field(default_factory=list)
    last_volunteered: date = None
    newly_trained: bool = False
    pulled_out: list = field(default_factory=list)
    today: date = None

    @property
    def counted(self):
        return self.done + self.coming

    @property
    def shortfall(self):
        """How many more in-person programs this period would meet the target."""
        return max(0, self.target - self.counted)

    @property
    def behind(self):
        return self.counted < self.target

    @property
    def percent(self):
        """For drawing the bar: how far along, capped at 100."""
        if not self.target:
            return 100
        return min(100, round(100 * self.counted / self.target))

    @property
    def done_percent(self):
        if not self.target:
            return 100
        return min(100, round(100 * self.done / self.target))

    @property
    def quiet(self):
        if self.coming or self.newly_trained:
            return False
        if self.last_volunteered is None:
            return True
        return ((self.today or timezone.localdate()) - self.last_volunteered).days > QUIET_DAYS

    @property
    def months_met(self):
        return sum(1 for month in self.months if month.met)


def for_teacher(teacher, today=None):
    """One Ishanga's year, as the coordinator screens and their own page show it."""
    today = today or timezone.localdate()
    region = teacher.serving_region_id
    first, last = period_around(today, region)
    live = _live(teacher, region)
    asked = _asked(teacher, region)

    done = coming = 0
    by_month = {}
    last_volunteered = None
    for assignment in live:
        kind, start, end = seat_counts(assignment.teacher_slot)
        if end < today and (last_volunteered is None or end > last_volunteered):
            last_volunteered = end
        if kind == IN_PERSON and first <= start <= last:
            if end < today:
                done += 1
            else:
                coming += 1
        elif kind == ONLINE and start.year == today.year:
            by_month[start.month] = by_month.get(start.month, 0) + 1
    for invitation in asked:
        kind, start, _ = seat_counts(invitation.teacher_slot)
        if kind == IN_PERSON and first <= start <= last:
            coming += 1

    monthly = online_target(region)
    months = [
        Month(
            first=date(today.year, m, 1),
            count=by_month.get(m, 0),
            met=by_month.get(m, 0) >= monthly > 0,
            ahead=m > today.month,
        )
        for m in range(1, 13)
    ]

    since = timezone.now() - timedelta(days=RECENT_PULL_OUT_DAYS)
    pulled = [
        {"when": a.withdrawn_at, "program": a.teacher_slot.program, "reason": a.withdrawal_reason,
         "emergency": a.is_emergency, "kind": "pulled out"}
        for a in Assignment.objects.filter(
            teacher=teacher,
            withdrawn_by=Assignment.WithdrawnBy.TEACHER,
            withdrawn_at__gte=since,
        ).select_related("teacher_slot__program__program_type")
    ] + [
        {"when": i.responded_at, "program": i.teacher_slot.program, "reason": i.reason,
         "emergency": False, "kind": "declined"}
        for i in Invitation.objects.filter(
            teacher=teacher, status=Invitation.Status.DECLINED, responded_at__gte=since
        ).select_related("teacher_slot__program__program_type")
    ]
    pulled.sort(key=lambda row: row["when"], reverse=True)

    return Progress(
        teacher=teacher,
        period=(first, last),
        target=in_person_target(region),
        done=done,
        coming=coming,
        online_target=monthly,
        months=months,
        last_volunteered=last_volunteered,
        newly_trained=teacher.is_newly_trained(on=today),
        pulled_out=pulled,
        today=today,
    )


def for_teachers(teachers, today=None):
    """Progress for many at once, tracked teachers only, by name."""
    rows = [for_teacher(t, today) for t in tracked(teachers).select_related("person", "home_centre")]
    rows.sort(key=lambda p: p.teacher.person.full_name)
    return rows


# ------------------------------------------------------------- for the ranking


def shortfall_for(teacher, program, slot=None):
    """How far behind this Ishanga is on the target this program would count towards.

    Used to put the furthest-behind first when choosing who to ask. In person: the
    programs still needed in the period the program falls in. Online: 1 if that month
    is not yet met, else 0. Teachers without targets score 0.
    """
    if teacher.commitment != Teacher.Commitment.PART_TIME:
        return 0
    region = teacher.serving_region_id
    if slot is not None:
        kind, starts, _ = seat_counts(slot)
    else:
        kind, starts = counts_as(program), program.start_date
    if kind == NONE:
        return 0
    if kind == ONLINE:
        month = starts.replace(day=1)
        after = (month + timedelta(days=32)).replace(day=1)
        accepted = 0
        for a in _live(teacher, region):
            seat_kind, seat_start, _ = seat_counts(a.teacher_slot)
            accepted += seat_kind == ONLINE and month <= seat_start < after
        return 1 if accepted < online_target(region) else 0
    first, last = period_around(starts, region)
    counted = 0
    for row in _live(teacher, region) + _asked(teacher, region):
        seat_kind, seat_start, _ = seat_counts(row.teacher_slot)
        counted += seat_kind == IN_PERSON and first <= seat_start <= last
    return max(0, in_person_target(region) - counted)


# ------------------------------------------------------------- the four lists


def marked_dates_ahead(teachers, days=42, today=None):
    """Of these teachers, the ids of those who have marked any day free or away soon."""
    from .models import AvailableDate, BlackoutDate

    today = today or timezone.localdate()
    end = today + timedelta(days=days)
    overlap = Q(start_date__lte=end, end_date__gte=today)
    ids = set(AvailableDate.objects.filter(overlap, teacher__in=teachers).values_list("teacher_id", flat=True))
    ids |= set(BlackoutDate.objects.filter(overlap, teacher__in=teachers).values_list("teacher_id", flat=True))
    return ids


def lists(rows):
    """The nurturing coordinator's four lists, from a set of progress rows."""
    return {
        "behind": sorted((p for p in rows if p.behind), key=lambda p: -p.shortfall),
        "quiet": sorted(
            (p for p in rows if p.quiet),
            key=lambda p: (p.last_volunteered is not None, p.last_volunteered or date.min),
        ),
        "new": [p for p in rows if p.newly_trained],
        "pulled": sorted((p for p in rows if p.pulled_out), key=lambda p: p.pulled_out[0]["when"], reverse=True),
    }
