"""Choosing who does what: the part-time plan's picker (section 4 of the plan).

**Hard rules — never broken.** Active and part time; serving the program's region;
the seat's training; the program's language; not away (for a satsang a Satsang
Ishanga's setup day counts too); not said "I can't do this one" about the program;
not on anything else those days; the centre is their
home centre or one near it. For Ekadashi, a Satsang Ishanga or an
SPS Ishanga ticked "can do Ekadashi". A newly trained Satsang Ishanga conducts a
satsang only once they are ready (see :mod:`.people`); nobody newly trained monitors.

**Monthly caps** (most duties, most conducting, most Ekadashi a month). A nice-to-have
seat never goes over them. A must-have seat (conducting, monitoring — any required seat)
does, but only when nobody within them is free: then it goes to whoever it takes least
far over, the why line says so, and the coordinator sees a note (user, 14 Dec 2026).

**Order of choice — who comes first.** Most important first:

1. Newly trained people who still need practice: their support satsangs, then their
   first conducting.
2. Somebody who asked for their home centre last time and could not have it, at their
   home centre.
3. *(Ekadashi only)* on a weekday, people free on weekdays; at a weekend, everyone else
   — the weekday-free are kept for the days they are most needed.
4. *(Support at a satsang)* SPS Ishangas before Satsang Ishangas.
5. Closest to missing a minimum: conducting every 3 months, supporting every 3 months,
   an Ekadashi a year.
6. Nothing else that month — nobody gets a second duty while somebody free has none.
7. *(Satsang conducting)* home centre fair share: the centre's satsangs in the year,
   shared among the Satsang Ishangas who live there, spread over the year. Somebody
   behind on theirs comes first at home and last elsewhere (user, 12 Dec 2026).
8. *(Conducting)* not at the same centre the month before or after. A wish, not a
   rule: the same person is still placed if nobody else can (user, 12 Dec 2026).
9. Rotation: least recently at this centre.
10. Furthest behind the yearly goal.
11. Fewest duties this year.
12. Name, to break ties.

**Order of seats.** Conducting at every satsang first — the hardest to fill first — then
the monitors newly trained conductors need, then Ekadashi, then Practice Correction.
Then practice correction support at the satsangs, one seat at a time in turn, up to
three each, then any SPS Ishanga still without a duty that month, up to seven each.
No support seat is a must (user, 12 Dec 2026). Last, any other
empty support seat. Every placement is a draft: nobody hears anything until the
month is sent.

**IE work (14 Dec 2026).** After the three programs, the plan fills the IE support jobs
nobody opts in to, starting that month (docs/ie-staffing-plan-dec-2026.md): Step 7
proctoring (callers, and the POCs, who need the IEO POC training) and every IE program's
40-day WhatsApp group. The seats with the fewest people able go first. Who comes first:
people due for IEO work (every 6 months); then, for a group, people in fewer groups at
that time; then whoever did this job least recently — so the few POCs rotate and nobody
gets two IEOs back to back while another is free; then fewest online jobs this year;
then name. Nobody is in more WhatsApp groups at once than ``pt-groups-at-once`` (2). An
online job never clashes with a program and is not a duty for the caps.
"""

from dataclasses import dataclass, field
from datetime import date, timedelta

from django.db import transaction
from django.utils import timezone

from .. import inviting, support
from ..models import Assignment, Invitation, Program, TeacherSlot
from . import people, rules
from .months import add_months, first_of, in_month
from .people import NEEDS_SUPPORT, NEVER, READY, SUPPORT_ROLES, Duty
from .rules import EKADASHI, KIND_NAMES, PC, SATSANG

SATURDAY, SUNDAY = 5, 6


# ----------------------------------------------------------------------- the rules


def basics(profile, program, slot):
    """Region, language and the seat's training: "" when they pass."""
    region = program.region_id
    if profile.region_id and region and profile.region_id != region:
        return "serves another region"
    if program.language_id and program.language_id not in profile.languages:
        return "does not speak the language"
    training = slot.required_training
    if training is not None:
        if training.kind == "ladder":
            if profile.rank < (training.rank or 0):
                return f"does not hold {training.name}"
        elif training.pk not in profile.training_ids:
            return f"does not hold {training.name}"
    return ""


def why_not_job(profile, program, slot):
    """Why this person cannot take a seat on a planned support job, or ""."""
    problem = basics(profile, program, slot)
    if problem:
        return problem
    if program.pk in profile.opted_out:
        return "said they can't do this one"
    job = slot.support_job
    if profile.on_job(slot):
        return "already on this job"
    if support.is_short(slot) and profile.is_away(job.start_date, job.end_date):
        return "marked the day away"
    if not job.is_online and profile.busy(job.start_date, job.end_date):
        return "already on something that day"
    if job.is_group and profile.groups_between(job.start_date, job.end_date) >= rules.get("pt-groups-at-once", program.region_id):
        return "in their most WhatsApp groups at once"
    return ""


def last_did(profile, job):
    """When they last did (or are lined up for) this kind of job before this one."""
    return profile.latest(job.start_date, lambda d: d.job_kind == job.kind and d.program_id != job.program_id)


def job_key(profile, program, slot):
    job = slot.support_job
    last = last_did(profile, job)
    return (
        urgency(profile, "", slot, job.start_date, program),
        profile.groups_between(job.start_date, job.end_date) if job.is_group else 0,
        last.toordinal() if last else 0,  # least recently first: they take turns
        profile.jobs_this_year(job.start_date),
        profile.this_year(job.start_date),
        profile.name,
    )


OVER = "over their monthly limit: nobody else free"


def beyond(profile, program, slot, kind):
    """How far past their monthly caps this seat would take them: 0 when within."""
    month = first_of(program.start_date)
    region = program.region_id
    over = max(0, len(profile.in_month(month)) + 1 - rules.get("pt-max-duties-month", region))
    if slot.role == "conducting":
        over += max(0, profile.conducting_in(month) + 1 - rules.get("pt-max-conducting-month", region))
    if kind == EKADASHI:
        over += max(0, profile.ekadashi_in(month) + 1 - rules.get("pt-max-ekadashi-month", region))
    return over


def can_stretch(slot):
    """A must-have seat may go over the monthly caps when nobody else is free."""
    return slot.is_required and not slot.support_job_id


def why_not(profile, program, slot, kind, ekadashi_reach=None, caps=True):
    """Why this person cannot take this seat, or "" if they can. Hard rules, then the
    monthly caps (left out with ``caps=False``)."""
    if slot.support_job_id:
        return why_not_job(profile, program, slot)
    region = program.region_id
    problem = basics(profile, program, slot)
    if problem:
        return problem
    if slot.role in TeacherSlot.NEEDS_EXPERIENCE and profile.newly:
        return "newly trained, so cannot monitor"
    if kind == SATSANG and slot.role == "conducting" and profile.newly and profile.stage != READY:
        return "newly trained, still doing their support satsangs"
    if kind == EKADASHI and not profile.ekadashi_ok:
        return "not chosen for Ekadashi"
    if kind == EKADASHI:
        if program.centre_id not in profile.reach and profile.home not in (ekadashi_reach or set()):
            return "too far"
    elif program.centre_id not in profile.reach:
        return "too far" if profile.home else "has no home centre"
    if program.pk in profile.opted_out or program.part_of_id in profile.opted_out:
        return "said they can't do this one"
    first = program.start_date
    if people.setup_counts(profile.rank, program.program_type):
        first -= timedelta(days=1)
    if profile.is_away(first, program.end_date):
        return "marked the day away"
    if profile.busy(first, program.end_date):
        return "already on something that day"
    if not caps:
        return ""
    month = first_of(program.start_date)
    caps_region = region
    if len(profile.in_month(month)) >= rules.get("pt-max-duties-month", caps_region):
        return "has their most duties this month"
    if slot.role == "conducting":
        if profile.conducting_in(month) >= rules.get("pt-max-conducting-month", caps_region):
            return "has their most conducting this month"
    if kind == EKADASHI and profile.ekadashi_in(month) >= rules.get("pt-max-ekadashi-month", caps_region):
        return "has their most Ekadashi this month"
    return ""


def urgency(profile, kind, slot, day, program=None):
    """Days until the minimum this seat serves runs out; NEVER when it serves none."""
    deadline = None
    if program is not None and not kind and people.is_ieo(program):
        deadline = people.ieo_deadline(profile, day)
    elif kind == SATSANG and slot.role == "conducting":
        deadline = people.conduct_deadline(profile, day)
    elif kind == SATSANG and slot.role in SUPPORT_ROLES:
        deadline = people.support_deadline(profile, day)
    elif kind == EKADASHI:
        deadline = people.ekadashi_deadline(profile, day)
    if deadline is None:
        return NEVER * 10
    return max(0, (deadline - day).days)


def practising(profile, kind, slot):
    """This seat is the practice a newly trained Ishanga still needs."""
    if not profile.newly or kind != SATSANG:
        return False
    if slot.role in SUPPORT_ROLES:
        return profile.stage == NEEDS_SUPPORT
    if slot.role == "conducting":
        return profile.stage == READY and profile.latest(
            date.max, lambda d: d.kind == SATSANG and d.role == "conducting"
        ) is None
    return False


def sort_key(profile, program, slot, kind):
    day = program.start_date
    month = first_of(day)
    weekday_key = 0
    if kind == EKADASHI:
        weekend = day.weekday() in (SATURDAY, SUNDAY)
        weekday_key = int(profile.weekday_free) if weekend else int(not profile.weekday_free)
    lower_rung_first = 0  # SPS for satsang support; Satsang Ishangas for Ekadashi
    if kind == SATSANG and slot.role in SUPPORT_ROLES:
        lower_rung_first = 0 if profile.rank <= people.sps_rank() else 1
    elif kind == EKADASHI:
        lower_rung_first = 0 if profile.rank <= people.satsang_rank() else 1
    at_home = program.centre_id == profile.home
    home_key = 0  # behind on their home share: first at home, last elsewhere
    if kind == SATSANG and slot.role == "conducting":
        behind = people.home_behind(profile, day)
        home_key = -behind if at_home else behind
    return (
        0 if practising(profile, kind, slot) else 1,
        0 if (profile.refused_home and at_home) else 1,
        lower_rung_first,
        weekday_key,
        urgency(profile, kind, slot, day, program),
        len(profile.in_month(month)),
        home_key,
        1 if conducted_running(profile, program, slot, kind) else 0,
        -profile.months_since_at(program.centre_id, day),
        -max(0, profile.shortfall - profile.placed_now),
        profile.this_year(day),
        profile.name,
    )


def conducted_running(profile, program, slot, kind):
    """They conduct at this centre the month before or after — best avoided, not barred."""
    if slot.role != "conducting" or kind not in (SATSANG, PC):
        return False
    if not rules.get("pt-no-same-centre-running", program.region_id):
        return False
    month = first_of(program.start_date)
    return profile.conducted_at(program.centre_id, add_months(month, -1)) or profile.conducted_at(
        program.centre_id, add_months(month, 1)
    )


def why_you_job(profile, program, slot):
    job = slot.support_job
    phrases = []
    if urgency(profile, "", slot, job.start_date, program) < NEVER:
        phrases.append("due for IEO work")
    if job.is_group:
        now = profile.groups_between(job.start_date, job.end_date)
        phrases.append("in no other group then" if not now else f"in {now} other group then")
    last = last_did(profile, job)
    phrases.append(f"last did this {last:%b %Y}" if last else "has not done this yet")
    done = profile.jobs_this_year(job.start_date)
    phrases.append(f"{done} online job{'s' if done != 1 else ''} this year")
    return "; ".join(phrases[:3])[:200]


def why_you(profile, program, slot, kind):
    """A short line for the coordinator: why the plan chose this person."""
    if slot.support_job_id:
        return why_you_job(profile, program, slot)
    day = program.start_date
    phrases = []
    if not kind and people.is_ieo(program) and urgency(profile, kind, slot, day, program) < NEVER:
        phrases.append("due for IEO work")
    if practising(profile, kind, slot):
        if slot.role in SUPPORT_ROLES:
            phrases.append(
                f"newly trained: support satsang {profile.supports_done + profile.supports_lined_up + 1} "
                f"of {rules.get('pt-new-support-first', profile.region_id)}"
            )
        else:
            phrases.append("newly trained, ready for a first conducting")
    if profile.refused_home and program.centre_id == profile.home:
        phrases.append("asked for their home centre last time")
    if kind == EKADASHI and profile.weekday_free and day.weekday() < SATURDAY:
        phrases.append("free on weekdays")
    left = urgency(profile, kind, slot, day)
    if left < NEVER:
        if kind == EKADASHI:
            phrases.append("no Ekadashi yet this year")
        else:
            what = "conduct" if slot.role == "conducting" else "support"
            last = profile.latest(
                day,
                (lambda d: d.kind == SATSANG and d.role == "conducting")
                if slot.role == "conducting"
                else (lambda d: d.kind == SATSANG and d.role in SUPPORT_ROLES),
            )
            phrases.append(f"due to {what}: last {last:%b %Y}" if last else f"has not had a satsang to {what} yet")
    if not profile.in_month(first_of(day)):
        phrases.append("nothing else this month")
    if kind == SATSANG and slot.role == "conducting" and program.centre_id == profile.home:
        if people.home_behind(profile, day) > 0:
            phrases.append(
                f"home centre: {people.home_conducted(profile, day)} of about "
                f"{round(profile.home_share)} this year"
            )
    since = profile.months_since_at(program.centre_id, day)
    centre = program.centre.name if program.centre_id else "this centre"
    if since >= NEVER:
        phrases.append(f"never at {centre} yet")
    elif since >= 2:
        last = profile.last_at(program.centre_id, day)
        phrases.append(f"not at {centre} since {last:%b}")
    behind = max(0, profile.shortfall - profile.placed_now)
    if behind:
        phrases.append(f"{behind} behind the yearly goal")
    return "; ".join(phrases[:3])[:200]


# ------------------------------------------------------------------------ the run


@dataclass
class Filled:
    placed: list = field(default_factory=list)
    short: list = field(default_factory=list)  # (program, slot, reason)
    notes: list = field(default_factory=list)
    cannot_plan: list = field(default_factory=list)  # (profile, reason)


def plan_programs(region, month, today=None):
    today = today or timezone.localdate()
    types = rules.types()
    found = list(
        in_month(Program.objects.filter(region=region, program_type__in=types.values()), first_of(month))
        .filter(start_date__gt=today, part_of__isnull=True)
        .exclude(status__in=["cancelled", "completed"])
        .select_related("program_type", "centre", "language", "region")
        .order_by("start_date", "centre__name")
    )
    return [program for program in found if not waits_for_hall(program)]


def waits_for_hall(program):
    """A Practice Correction whose centre has not confirmed a hall: not staffed yet."""
    from .. import lifecycle

    pc = rules.types().get(PC)
    if pc is None or program.program_type_id != pc.pk or not rules.get("pt-pc-needs-hall", program.region_id):
        return False
    return not lifecycle.ticks(program)["venue"]


def ie_seats(region, month, today=None):
    """The month's IE seats the plan fills (14 Dec 2026): the seats on IE programs'
    support jobs that nobody opts in to, by the job's first day. [(program, seat)]."""
    today = today or timezone.localdate()
    first = first_of(month)
    after = add_months(first, 1)
    found = (
        TeacherSlot.objects.filter(
            program__region=region, program__program_type__category__code="IE", opt_in=False,
            support_job__start_date__gte=first, support_job__start_date__lt=after,
            support_job__start_date__gt=today,
        )
        .exclude(program__status__in=["cancelled", "completed"])
        .select_related("program__program_type__category", "program__centre", "program__language", "program__region",
                        "support_job", "required_training")
        .order_by("program__start_date", "sort_order", "pk")
    )
    return [(seat.program, seat) for seat in found]


def is_empty(slot):
    return not slot.assignments.filter(withdrawn_at__isnull=True).exists() and not slot.invitations.filter(
        status__in=[Invitation.Status.DRAFT, Invitation.Status.PENDING]
    ).exists()


def held(slot):
    return not is_empty(slot)


class Run:
    """One fill of one month: profiles in memory, placements written as drafts."""

    def __init__(self, region, month, today=None, by=None, programs=None):
        self.region = region
        self.month = first_of(month)
        self.today = today or timezone.localdate()
        self.by = by
        self.kinds = {t.pk: kind for kind, t in rules.types().items()}
        self.profiles = people.profiles(region, self.month, self.today)
        people.set_home_shares(region, self.month, self.profiles)
        self.reach_cache = {}
        self.refused_cache = {}
        self.result = Filled()
        if programs is None:
            programs = plan_programs(region, self.month, self.today)
        self.programs = programs
        if programs:
            sample = programs[0]
            for profile in self.profiles.values():
                profile.shortfall = self._shortfall(profile, sample)

    def _shortfall(self, profile, program):
        from .. import progress

        return progress.shortfall_for(profile.teacher, program)

    def kind(self, program):
        return self.kinds.get(program.program_type_id, "")

    def ekadashi_reach(self, program):
        if program.centre_id not in self.reach_cache:
            self.reach_cache[program.centre_id] = rules.ekadashi_reach(program.centre) if program.centre_id else set()
        return self.reach_cache[program.centre_id]

    def refused(self, program, slot):
        """Who already said no to this — declined, let the request run out, or pulled out
        or was taken off. Building again never picks them for it (14 Dec 2026 review).
        A program for its own seats; one job seat for a support job."""
        key = ("slot", slot.pk) if slot.support_job_id else ("program", program.pk)
        if key not in self.refused_cache:
            if slot.support_job_id:
                where = {"teacher_slot": slot}
            else:
                where = {"teacher_slot__program": program, "teacher_slot__support_job__isnull": True}
            ids = set(
                Invitation.objects.filter(
                    status__in=[Invitation.Status.DECLINED, Invitation.Status.EXPIRED], **where
                ).values_list("teacher_id", flat=True)
            )
            ids |= set(Assignment.objects.filter(withdrawn_at__isnull=False, **where).values_list("teacher_id", flat=True))
            self.refused_cache[key] = ids
        return self.refused_cache[key]

    def candidates(self, program, slot, only=None, stretch=False):
        """Everyone who may take this seat, best first. ``stretch``: the monthly caps are
        set aside, and whoever it takes least far over comes first."""
        kind = self.kind(program)
        reach = self.ekadashi_reach(program) if kind == EKADASHI else None
        refused = self.refused(program, slot)
        rows = []
        for profile in self.profiles.values():
            if only is not None and not only(profile):
                continue
            if profile.teacher.pk in refused:
                continue
            if why_not(profile, program, slot, kind, reach, caps=not stretch):
                continue
            rows.append(profile)
        if slot.support_job_id:
            rows.sort(key=lambda p: job_key(p, program, slot))
        elif stretch:
            rows.sort(key=lambda p: (beyond(p, program, slot, kind), sort_key(p, program, slot, kind)))
        else:
            rows.sort(key=lambda p: sort_key(p, program, slot, kind))
        return rows

    def place(self, program, slot, only=None, stretch=False):
        """Draft the best person for this seat. Returns the invitation, or None."""
        kind = self.kind(program)
        for profile in self.candidates(program, slot, only, stretch):
            why = why_you(profile, program, slot, kind)
            over = stretch and beyond(profile, program, slot, kind)
            if over:
                why = f"{OVER}; {why}"[:200]
            try:
                invitation = inviting.place(slot, profile.teacher, by=self.by)
            except ValueError:
                continue
            if over:  # only once the placement has worked
                where = program.centre.name if program.centre_id else "online"
                self.result.notes.append(
                    f"{profile.name} goes over their monthly limit for the {program.type_label} at {where} on "
                    f"{program.start_date:%a %d %b}: nobody else was free."
                )
            invitation.auto_planned = True
            invitation.why = why
            invitation.save(update_fields=["auto_planned", "why"])
            if slot.support_job_id:
                profile.duties.append(people.job_duty(slot, people.DRAFT))
            else:
                first = program.start_date
                if people.setup_counts(profile.rank, program.program_type):
                    first -= timedelta(days=1)
                profile.duties.append(
                    Duty(
                        program_id=program.pk, slot_id=slot.pk, day=program.start_date, first=first,
                        last=program.end_date, centre_id=program.centre_id, kind=kind, role=slot.role,
                        state=people.DRAFT, is_ieo=people.is_ieo(program),
                    )
                )
            profile.placed_now += 1
            if kind == SATSANG and slot.role in SUPPORT_ROLES and profile.stage == NEEDS_SUPPORT:
                profile.supports_lined_up += 1
            self.result.placed.append(invitation)
            return invitation
        return None

    # -------------------------------------------------------------- seat by seat

    def empty_seats(self, program, role=None, required=None):
        seats = program.teacher_slots.filter(support_job__isnull=True).order_by("sort_order", "pk")
        if role is not None:
            seats = seats.filter(role__in=role if isinstance(role, (set, list, tuple)) else [role])
        if required is not None:
            seats = seats.filter(is_required=required)
        return [seat for seat in seats if is_empty(seat)]

    def place_must(self, program, seat):
        """A must-have seat: within the caps if anyone can, over them if nobody can."""
        if self.place(program, seat) is None and self.place(program, seat, stretch=True) is None:
            self.result.short.append((program, seat, self.short_reason(program, seat)))

    def fill_required(self, programs, role):
        """Fill one required role across programs, the fewest candidates first."""
        todo = []
        for program in programs:
            for seat in self.empty_seats(program, role=role, required=True):
                todo.append((program, seat))
        todo.sort(key=lambda pair: (len(self.candidates(*pair)), pair[0].start_date, pair[0].centre.name if pair[0].centre_id else ""))
        for program, seat in todo:
            self.place_must(program, seat)

    def short_reason(self, program, slot):
        kind = self.kind(program)
        reach = self.ekadashi_reach(program) if kind == EKADASHI else None
        reasons = {}
        for profile in self.profiles.values():
            reason = why_not(profile, program, slot, kind, reach)
            if reason:
                reasons[reason] = reasons.get(reason, 0) + 1
        if not reasons:
            return "nobody qualifies"
        common = sorted(reasons.items(), key=lambda item: -item[1])[:2]
        return "nobody free: " + ", ".join(f"{n} {why}" for why, n in common)

    def support_count(self, program):
        return sum(
            1
            for seat in program.teacher_slots.filter(support_job__isnull=True, role__in=SUPPORT_ROLES)
            if held(seat)
        )

    def support_seat(self, program):
        """An empty support seat on this satsang, adding a nice-to-have one if needed."""
        empty = self.empty_seats(program, role=SUPPORT_ROLES, required=False) or self.empty_seats(
            program, role=SUPPORT_ROLES
        )
        if empty:
            return empty[0], False
        last = program.teacher_slots.order_by("-sort_order").values_list("sort_order", flat=True).first()
        seat = TeacherSlot.objects.create(
            program=program,
            role=TeacherSlot.Role.SUPPORTING,
            required_training=inviting.training_for_new_seat(program, TeacherSlot.Role.SUPPORTING),
            is_required=False,
            sort_order=(last or 0) + 1,
        )
        return seat, True

    def support_round(self, programs, up_to, only=None):
        """Bring every satsang up to ``up_to`` support seats, one seat at a time, in turn."""
        while True:
            placed_any = False
            for program in sorted(programs, key=lambda p: (self.support_count(p), p.start_date)):
                if self.support_count(program) >= up_to:
                    continue
                seat, added = self.support_seat(program)
                if self.place(program, seat, only=only) is None:
                    if added:
                        seat.delete()
                    continue
                placed_any = True
            if not placed_any:
                return

    def fill(self):
        by_kind = {}
        for program in self.programs:
            by_kind.setdefault(self.kind(program), []).append(program)
        satsangs = by_kind.get(SATSANG, [])
        self.fill_required(satsangs, "conducting")
        self.fill_required(satsangs, "monitoring")
        self.fill_required(by_kind.get(EKADASHI, []), "conducting")
        self.fill_required(by_kind.get(PC, []), "conducting")
        for program in self.programs:  # any other required seat a type carries
            for seat in self.empty_seats(program, required=True):
                if seat.role in {"conducting", "monitoring"}:
                    continue
                self.place_must(program, seat)
        region = self.region
        ideal = rules.get("pt-support-ideal", region)
        most = max(ideal, rules.get("pt-support-max", region))
        self.support_round(satsangs, ideal)
        month = self.month
        self.support_round(satsangs, most, only=lambda p: not p.in_month(month))
        for program in self.programs:  # other nice-to-have seats, within caps
            if self.kind(program) == SATSANG:
                continue
            for seat in self.empty_seats(program, required=False):
                self.place(program, seat)
        self.fill_ie()
        for profile in self.profiles.values():
            if not profile.home and not profile.reach:
                self.result.cannot_plan.append((profile, "no home centre"))
        return self.result

    def fill_ie(self):
        """The IE support jobs for part-timers, the fewest people able first."""
        todo = [(program, seat) for program, seat in ie_seats(self.region, self.month, self.today) if is_empty(seat)]
        todo.sort(key=lambda pair: (len(self.candidates(*pair)), pair[1].starts))
        for program, seat in todo:
            if self.place(program, seat) is None:
                self.result.short.append((program, seat, self.short_reason(program, seat)))


@transaction.atomic
def fill_month(region, month, today=None, by=None):
    """Fill every empty seat of the month's part-time programs, as drafts. Returns Filled.

    Seats that already hold somebody — drafted, asked, or said yes — are left alone, so
    running it again only fills gaps.
    """
    return Run(region, month, today, by).fill()


# --------------------------------------------------------------- after somebody says no


def replacements(slot, limit=3, today=None):
    """The best few people to ask instead, each with a why line: [(teacher, why)].

    Same rules and order as the plan. Anybody who already said no to this seat is left
    out; anybody lined up for something else that day is ruled out by the rules.
    """
    program = slot.program
    if program.region_id is None:
        return []
    run = Run(program.region, program.start_date, today, programs=[program])
    return replacements_with(run, slot, limit)


def replacements_with(run, slot, limit=3):
    """:func:`replacements` from a run already made — one run serves a whole page."""
    program = slot.program
    said_no = set(
        slot.invitations.filter(status__in=[Invitation.Status.DECLINED, Invitation.Status.EXPIRED]).values_list(
            "teacher_id", flat=True
        )
    )
    kind = run.kind(program)
    rows = []
    for profile in run.candidates(program, slot, only=lambda p: p.teacher.pk not in said_no):
        rows.append((profile.teacher, why_you(profile, program, slot, kind)))
        if len(rows) >= limit:
            return rows
    if can_stretch(slot):  # a must-have seat: people over their monthly limit, after
        listed = said_no | {teacher.pk for teacher, _ in rows}
        for profile in run.candidates(program, slot, only=lambda p: p.teacher.pk not in listed, stretch=True):
            rows.append((profile.teacher, f"{OVER}; {why_you(profile, program, slot, kind)}"[:200]))
            if len(rows) >= limit:
                break
    return rows


def kind_label(program):
    kind = rules.kind_of(program)
    return KIND_NAMES.get(kind, program.type_label)
