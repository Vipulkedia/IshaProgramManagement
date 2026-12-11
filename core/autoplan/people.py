"""What the plan knows about each part-timer, worked out once per run and kept in memory.

The picker asks the same questions thousands of times — is she free that Sunday, how
many duties has he this month, when was she last at Dwarka — so each person's duties
are read from the database once into a :class:`Profile`, and every placement the run
makes is added to it as it goes. Nothing here writes to the database.

A **duty** is a seat somebody holds or is lined up for: done, said yes, asked, or
drafted. Seats on online support jobs are kept apart: they never clash and are not
duties for the caps, but IEO work is tracked against its own minimum.

**Newly trained Satsang Ishangas** (section 5 of the plan) pass through three stages:

1. ``support`` — support this many Monthly Satsangs first (3).
2. ``waiting`` — done; they may press "I'm ready to conduct". After 2 months the
   system treats them as ready anyway, and the coordinator is told.
3. ``ready`` — they are given conducting first, with an experienced monitor beside them
   (core/monitoring.py) until a nurturing coordinator marks them experienced.
"""

from dataclasses import dataclass, field
from datetime import date, timedelta

from django.db.models import Q
from django.utils import timezone

from .. import progress
from ..models import (
    Assignment,
    BlackoutDate,
    CentreChangeRequest,
    Invitation,
    Teacher,
    TeacherTraining,
    Training,
)
from . import rules
from .months import add_months, first_of
from .rules import EKADASHI, SATSANG

SUPPORT_ROLES = {"supporting", "practice_correction"}
DONE, YES, ASKED, DRAFT = "done", "yes", "asked", "draft"

NEEDS_SUPPORT, WAITING, READY = "support", "waiting", "ready"

NEVER = 999


@dataclass
class Duty:
    program_id: int
    slot_id: int
    day: date  # the program's first day
    first: date  # including a setup day before, if they give one
    last: date
    centre_id: int
    kind: str  # satsang / pc / ekadashi, or "" for any other program
    role: str
    state: str
    is_ieo: bool = False
    online_job: bool = False

    @property
    def month(self):
        return first_of(self.day)


@dataclass
class Profile:
    teacher: Teacher
    name: str
    rank: int  # highest progression rung, 0 for none
    training_ids: set
    languages: set
    region_id: int
    home: int
    reach: set
    weekday_free: bool
    ekadashi_ok: bool
    newly: bool
    away: list
    duties: list = field(default_factory=list)
    stage: str = ""
    supports_done: int = 0
    supports_lined_up: int = 0
    third_support: date = None
    ready_by_time: bool = False
    shortfall: int = 0
    refused_home: bool = False
    placed_now: int = 0
    satsang_trained_on: date = None

    # ------------------------------------------------------------ what they have on

    def seats(self):
        return [d for d in self.duties if not d.online_job]

    def in_month(self, month):
        return [d for d in self.seats() if d.month == month]

    def busy(self, first, last):
        return any(d.first <= last and d.last >= first for d in self.seats())

    def is_away(self, first, last):
        return any(start <= last and end >= first for start, end in self.away)

    def conducting_in(self, month):
        return sum(1 for d in self.in_month(month) if d.role == "conducting")

    def ekadashi_in(self, month):
        return sum(1 for d in self.in_month(month) if d.kind == EKADASHI)

    def conducted_at(self, centre_id, month):
        return any(d.role == "conducting" and d.centre_id == centre_id for d in self.in_month(month))

    def last_at(self, centre_id, before):
        days = [d.day for d in self.seats() if d.centre_id == centre_id and d.day < before]
        return max(days) if days else None

    def months_since_at(self, centre_id, day):
        last = self.last_at(centre_id, day)
        return NEVER if last is None else months_between(last, day)

    def this_year(self, day):
        first, last = progress.year_around(day, self.region_id)
        return sum(1 for d in self.seats() if first <= d.day <= last)

    def latest(self, before, test):
        days = [d.day for d in self.duties if d.day < before and test(d)]
        return max(days) if days else None


def months_between(earlier, later):
    return (later.year - earlier.year) * 12 + later.month - earlier.month


def setup_counts(rank, program_type):
    """A Satsang Ishanga on a type with a setup day gives the day before as well."""
    return bool(program_type.setup_day_before) and rank >= satsang_rank()


_RANKS = {}


def rank_of(code):
    if code not in _RANKS:
        _RANKS[code] = Training.objects.filter(code=code, kind=Training.Kind.LADDER).values_list("rank", flat=True).first() or 0
    return _RANKS[code]


def satsang_rank():
    return rank_of("SATSANG")


def sps_rank():
    return rank_of("SPS")


def forget_ranks():
    _RANKS.clear()


def is_ieo(program):
    return program.program_type.name.upper().startswith("IEO")


# ------------------------------------------------------------------ reading them in


def pool(region):
    """The part-timers the plan places in a region: active, part time, holding a rung."""
    return (
        progress.tracked(Teacher.objects.all())
        .filter(Q(serving_region=region) | Q(serving_region__isnull=True))
        .select_related("person", "home_centre")
        .prefetch_related("additional_centres", "languages", "training_records__training")
    )


def _duty(slot, teacher_rank, state, kinds):
    program = slot.program
    if slot.support_job_id:
        job = slot.support_job
        return Duty(
            program_id=program.pk, slot_id=slot.pk, day=job.start_date, first=job.start_date,
            last=job.end_date, centre_id=program.centre_id, kind="", role=slot.role, state=state,
            is_ieo=is_ieo(program), online_job=True,
        )
    first = program.start_date
    if setup_counts(teacher_rank, program.program_type):
        first -= timedelta(days=1)
    return Duty(
        program_id=program.pk, slot_id=slot.pk, day=program.start_date, first=first,
        last=program.end_date, centre_id=program.centre_id,
        kind=kinds.get(program.program_type_id, ""), role=slot.role, state=state,
        is_ieo=is_ieo(program),
    )


def profiles(region, around, today=None, teachers=None):
    """{teacher id: Profile} for the region's part-timers, with their duties from a year
    before ``around`` to four months after."""
    today = today or timezone.localdate()
    kinds = {t.pk: kind for kind, t in rules.types().items()}
    first = add_months(first_of(around), -13)
    last = add_months(first_of(around), 5)
    people = list(teachers if teachers is not None else pool(region))
    ids = [t.pk for t in people]
    nearby = {}
    found = {}
    for teacher in people:
        rank = 0
        training_ids, satsang_on = set(), None
        for record in teacher.training_records.all():
            training = record.training
            if training.kind == Training.Kind.LADDER:
                rank = max(rank, training.rank or 0)
                if training.code == "SATSANG":
                    satsang_on = record.trained_on
            else:
                training_ids.add(training.pk)
        home = teacher.home_centre_id
        reach = set(c.pk for c in teacher.additional_centres.all())
        if home:
            if not reach:
                if home not in nearby:
                    nearby[home] = set(teacher.home_centre.nearby.values_list("pk", flat=True))
                reach = set(nearby[home])
            reach.add(home)
        profile = Profile(
            teacher=teacher,
            name=teacher.person.full_name,
            rank=rank,
            training_ids=training_ids,
            languages={language.pk for language in teacher.languages.all()},
            region_id=teacher.serving_region_id,
            home=home,
            reach=reach,
            weekday_free=teacher.free_on_weekdays,
            ekadashi_ok=rank >= satsang_rank() or teacher.can_do_ekadashi,
            newly=(not teacher.experienced_override) and rank == satsang_rank(),
            away=[],
        )
        profile.satsang_trained_on = satsang_on
        found[teacher.pk] = profile

    for row in BlackoutDate.objects.filter(teacher_id__in=ids, end_date__gte=first, start_date__lte=last):
        found[row.teacher_id].away.append((row.start_date, row.end_date))

    seat_window = Q(teacher_slot__program__start_date__gte=first, teacher_slot__program__start_date__lte=last) | Q(
        teacher_slot__support_job__start_date__gte=first, teacher_slot__support_job__start_date__lte=last
    )
    related = (
        "teacher_slot__program__program_type",
        "teacher_slot__support_job",
    )
    for assignment in (
        Assignment.objects.filter(teacher_id__in=ids, withdrawn_at__isnull=True)
        .filter(seat_window)
        .exclude(teacher_slot__program__status="cancelled")
        .select_related(*related)
    ):
        profile = found[assignment.teacher_id]
        slot = assignment.teacher_slot
        ended = slot.ends < today
        if ended and assignment.did_not_attend:
            continue
        profile.duties.append(_duty(slot, profile.rank, DONE if ended else YES, kinds))
    for invitation in (
        Invitation.objects.filter(
            teacher_id__in=ids, status__in=[Invitation.Status.DRAFT, Invitation.Status.PENDING]
        )
        .filter(seat_window)
        .exclude(teacher_slot__program__status="cancelled")
        .select_related(*related)
    ):
        profile = found[invitation.teacher_id]
        state = DRAFT if invitation.status == Invitation.Status.DRAFT else ASKED
        profile.duties.append(_duty(invitation.teacher_slot, profile.rank, state, kinds))

    since = timezone.now() - timedelta(days=100)
    refused = set(
        CentreChangeRequest.objects.filter(
            teacher_id__in=ids,
            status__in=[CentreChangeRequest.Status.REFUSED, CentreChangeRequest.Status.OTHER_SAID_NO,
                        CentreChangeRequest.Status.TURNED_DOWN],
            created_at__gte=since,
        ).values_list("teacher_id", flat=True)
    )
    for profile in found.values():
        profile.refused_home = profile.teacher.pk in refused
        work_out_stage(profile, today)
    return found


def work_out_stage(profile, today):
    """Where a newly trained Satsang Ishanga is: supporting first, waiting, or ready."""
    if not profile.newly:
        profile.stage = ""
        return
    need = rules.get("pt-new-support-first", profile.region_id)
    since = profile.satsang_trained_on
    supports = sorted(
        d.day
        for d in profile.seats()
        if d.kind == SATSANG and d.role in SUPPORT_ROLES and d.state == DONE and (since is None or d.day >= since)
    )
    profile.supports_done = len(supports)
    profile.supports_lined_up = sum(
        1
        for d in profile.seats()
        if d.kind == SATSANG and d.role in SUPPORT_ROLES and d.state in {YES, ASKED, DRAFT}
    )
    if len(supports) < need:
        profile.stage = NEEDS_SUPPORT
        return
    profile.third_support = supports[need - 1] if need else None
    if profile.teacher.ready_to_conduct_at is not None or need == 0:
        profile.stage = READY
        return
    deadline = ready_deadline(profile)
    if deadline is not None and today >= deadline:
        profile.stage = READY
        profile.ready_by_time = True
        return
    profile.stage = WAITING


def ready_deadline(profile):
    """When a newly trained Ishanga who has not pressed the button is treated as ready:
    2 months from the day after their last practice satsang."""
    if profile.third_support is None:
        return None
    return add_months(profile.third_support + timedelta(days=1), rules.get("pt-ready-months", profile.region_id))


# ------------------------------------------------------------------------ minimums


def conduct_deadline(profile, day, start=None):
    """When a Satsang Ishanga's 'conduct every 3 months' runs out, seen from ``day``.

    Never conducted: due now — or, with ``start``, three months from it (the Today list
    counts from when the plan began, so day one does not flag everybody). Not a Satsang
    Ishanga, or still practising: no deadline.
    """
    if profile.rank < satsang_rank() or profile.stage in {NEEDS_SUPPORT, WAITING}:
        return None
    months = rules.get("pt-min-conduct-months", profile.region_id)
    last = profile.latest(day, lambda d: d.kind == SATSANG and d.role == "conducting")
    if last is None:
        return day if start is None else add_months(start, months)
    return add_months(last, months)


def support_deadline(profile, day, start=None):
    """An SPS Ishanga's 'support a satsang every 3 months'. Higher rungs have none."""
    if profile.rank != sps_rank():
        return None
    months = rules.get("pt-min-support-months", profile.region_id)
    last = profile.latest(day, lambda d: d.kind == SATSANG and d.role in SUPPORT_ROLES)
    if last is None:
        return day if start is None else add_months(start, months)
    return add_months(last, months)


def ekadashi_deadline(profile, day):
    """A Satsang Ishanga's 'at least one Ekadashi a year': the year's end, until done.
    Higher rungs (IE Completion and up) have none: they rarely do Ekadashi (user, 12 Dec 2026)."""
    if profile.rank != satsang_rank():
        return None
    wanted = rules.get("pt-min-ekadashi-year", profile.region_id)
    if wanted <= 0:
        return None
    first, last = progress.financial_year(day)
    had = sum(1 for d in profile.seats() if d.kind == EKADASHI and first <= d.day <= last)
    return last if had < wanted else None


def ieo_deadline(profile, today, start=None):
    """When their 'IEO work every 6 months' runs out, or None if something is coming up.
    With no IEO work on record it runs from ``start``, when the plan began."""
    months = rules.get("pt-min-ieo-months", profile.region_id)
    if any(d.is_ieo and d.day >= today for d in profile.duties):
        return None
    last = profile.latest(today + timedelta(days=1), lambda d: d.is_ieo)
    if last is None:
        return today if start is None else add_months(start, months)
    return add_months(last, months)


def home_due(profile, day):
    """Their home centre is due: not there in the last N-1 months, nor this month."""
    if not profile.home:
        return False
    every = rules.get("pt-home-every-months", profile.region_id)
    last = profile.last_at(profile.home, first_of(add_months(first_of(day), 1)))
    return last is None or months_between(last, day) >= every - 1
