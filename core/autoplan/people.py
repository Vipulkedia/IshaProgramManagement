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
    ProgramOptOut,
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
    job_kind: str = ""  # the support job's kind, for a seat on one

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
    opted_out: set = field(default_factory=set)  # programs they said they can't do
    stage: str = ""
    supports_done: int = 0
    supports_lined_up: int = 0
    third_support: date = None
    ready_by_time: bool = False
    shortfall: int = 0
    refused_home: bool = False
    placed_now: int = 0
    satsang_trained_on: date = None
    home_share: float = 0  # fair share of satsangs at the home centre this year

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

    # ------------------------------------------------------- support jobs (14 Dec 2026)

    def groups_between(self, first, last):
        """WhatsApp groups they are in, or lined up for, on overlapping days."""
        from ..models.catalog import GROUP_JOBS

        return len({d.program_id for d in self.duties if d.job_kind in GROUP_JOBS and d.first <= last and d.last >= first})

    def on_job(self, slot):
        return any(d.slot_id == slot.pk or (d.job_kind and d.job_kind == slot.support_job.kind and d.program_id == slot.program_id) for d in self.duties)

    def jobs_this_year(self, day):
        first, last = progress.year_around(day, self.region_id)
        return sum(1 for d in self.duties if d.online_job and first <= d.day <= last)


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
        return job_duty(slot, state)
    first = program.start_date
    if setup_counts(teacher_rank, program.program_type):
        first -= timedelta(days=1)
    return Duty(
        program_id=program.pk, slot_id=slot.pk, day=program.start_date, first=first,
        last=program.end_date, centre_id=program.centre_id,
        kind=kinds.get(program.program_type_id, ""), role=slot.role, state=state,
        is_ieo=is_ieo(program),
    )


def job_duty(slot, state):
    """A seat on a support job, as a duty. An online one never clashes and is not a duty
    for the caps; practice correction support, in person, is like any other seat."""
    job, program = slot.support_job, slot.program
    return Duty(
        program_id=program.pk, slot_id=slot.pk, day=job.start_date, first=job.start_date,
        last=job.end_date, centre_id=program.centre_id, kind="", role=slot.role, state=state,
        is_ieo=is_ieo(program), online_job=job.is_online, job_kind=job.kind,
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

    for teacher_id, program_id in ProgramOptOut.objects.filter(
        teacher_id__in=ids, program__start_date__gte=first, program__start_date__lte=last
    ).values_list("teacher_id", "program_id"):
        found[teacher_id].opted_out.add(program_id)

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


# ------------------------------------------------------- home centre: a fair share


def can_conduct(profile):
    """A Satsang Ishanga or higher who is past any practice period."""
    return profile.rank >= satsang_rank() and profile.stage not in {NEEDS_SUPPORT, WAITING}


def satsangs_a_year(region, around):
    """{centre id: Monthly Satsangs at it in the year around ``around``}.

    Months already built count what is there (a cancelled date does not count). A month
    not built yet counts one for each centre ticked for satsangs on the rules page.
    """
    from ..models import Program

    satsang = rules.program_type(SATSANG)
    if satsang is None:
        return {}
    first, last = progress.year_around(around, region)
    counts, built = {}, set()
    rows = Program.objects.filter(
        program_type=satsang, region=region, start_date__gte=first, start_date__lte=last, part_of__isnull=True
    ).values_list("start_date", "centre_id", "status")
    for day, centre, status in rows:
        built.add(first_of(day))
        if centre and status != "cancelled":
            counts[centre] = counts.get(centre, 0) + 1
    ticked = [centre.pk for centre in rules.centres_for(SATSANG, region)]
    month = first_of(first)
    while month <= last:
        if month not in built:
            for centre in ticked:
                counts[centre] = counts.get(centre, 0) + 1
        month = add_months(month, 1)
    return counts


def set_home_shares(region, around, found):
    """Each Satsang Ishanga's fair share of satsangs at their home centre this year
    (user, 12 Dec 2026): the centre's satsangs shared among the Satsang Ishangas who live
    there. 12 satsangs and 4 Ishangas make 3 each. A wish, not a rule: see the picker."""
    if not rules.get("pt-home-fair-share", region):
        return
    satsangs = satsangs_a_year(region, around)
    living = {}
    for profile in found.values():
        if profile.home and can_conduct(profile):
            living[profile.home] = living.get(profile.home, 0) + 1
    most = rules.get("pt-home-share-most", region) / 100  # half, so a lone Ishanga still rotates
    for profile in found.values():
        if profile.home and can_conduct(profile):
            held = satsangs.get(profile.home, 0)
            profile.home_share = min(held / living[profile.home], held * most)


def home_conducted(profile, day):
    """Satsangs they conduct at their home centre in the year around ``day``: done, said
    yes, asked or drafted, earlier or later in the year."""
    first, last = progress.year_around(day, profile.region_id)
    return sum(
        1
        for d in profile.seats()
        if d.kind == SATSANG and d.role == "conducting" and d.centre_id == profile.home and first <= d.day <= last
    )


def home_behind(profile, day):
    """How far short of their fair share of home satsangs they are, by ``day``'s month.

    The share is spread over the year, so 3 a year means 1 due by the 4th month, 2 by
    the 8th, 3 by the 12th. 0 when they are on track or have no share.
    """
    if not profile.home_share:
        return 0
    first, _ = progress.year_around(day, profile.region_id)
    due_by_now = profile.home_share * (months_between(first, day) + 1) / 12
    return max(0, due_by_now - home_conducted(profile, day))
