"""The quarter plan: a quarter of full-time teachers' programs at once (14 Dec 2026).

The part-time plan (``core/autoplan``) looks after Monthly Satsang, Practice Correction
and Ekadashi. This one is for the full-time teachers and the region's scarcest seats —
the Conducting seat of every IE program but IEO (the rule ``quarter-plan-types``;
all IE from 14 Dec 2026). Every other seat on those programs is a part-timer's or the
coordinator's own pick (docs/ie-staffing-plan-dec-2026.md). It is *suggested*,
never automatic: the system drafts, the coordinator adjusts, and nobody hears anything
until the coordinator presses Send.

Five steps, a quarter at a time (the financial year's: April–June, July–September,
October–December, January–March), about twelve weeks before it begins:

1. **Ask for days away** — one message to every full-time teacher: please mark the days
   you can't teach on your calendar, days in other regions too.
2. **Suggest a quarter plan** — every empty seat is drafted in one pass that looks at the
   whole quarter: the seats with the fewest people free go first; each goes to whoever
   has the fewest days that quarter so far; nobody gets two programs less than
   ``quarter-rest-days`` apart unless nobody else is free (and the why line says so).
3. **Adjust** — the coordinator moves names about on the Quarter page, seeing each
   teacher's days.
4. **Send** — each teacher gets *one* message listing all their programs, with one link:
   yes to all, or one by one. Each program is still its own invitation underneath, so
   reminders, briefs, Today and pull-outs work as ever.
5. **Answers** — a No opens that seat and staffing is told, as with any decline. The
   requests never run out; nudged on the usual days, and still unanswered after
   ``quarter-answer-days`` the coordinators are told once, for the whole bundle.
"""

import calendar
from datetime import date, timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from . import access, channels, inviting, notify, wording
from .models import (
    Assignment,
    Invitation,
    Notification,
    Program,
    ProgramType,
    QuarterBundle,
    Setting,
    StaffingEvent,
    Teacher,
    TeacherSlot,
)
from .models.places import team_name

# Every IE program but IEO, whose Conducting is not staffed in the region (14 Dec 2026).
DEFAULT_TYPES = "IE 4D, IE 7D, IE 8D (Student), IEC"
DEFAULT_REST_DAYS = 7
DEFAULT_ANSWER_DAYS = 7
LIVE = [Invitation.Status.DRAFT, Invitation.Status.PENDING]


# ------------------------------------------------------------------- quarters


def quarter_of(day):
    """The first day of the quarter ``day`` falls in."""
    return date(day.year, (day.month - 1) // 3 * 3 + 1, 1)


def add_quarters(first, n):
    month = first.month - 1 + 3 * n
    return date(first.year + month // 12, month % 12 + 1, 1)


def last_day(first):
    after = add_quarters(first, 1)
    return after - timedelta(days=1)


def label(first):
    """"April–June 2027"."""
    end = add_quarters(first, 1) - timedelta(days=1)
    return f"{calendar.month_name[first.month]}–{calendar.month_name[end.month]} {end.year}"


def quarters_ahead(today, n=5):
    first = quarter_of(today)
    return [add_quarters(first, i) for i in range(n)]


def parse(text):
    try:
        year, month = (int(part) for part in (text or "").split("-")[:2])
        return quarter_of(date(year, month, 1))
    except (TypeError, ValueError):
        return None


# ------------------------------------------------------------------- the rules


def plan_types(region_id):
    """The program types the quarter plan covers, from the rule (names, comma-separated)."""
    names = [n.strip() for n in str(Setting.get("quarter-plan-types", DEFAULT_TYPES, region=region_id)).split(",")]
    query = Q()
    for name in filter(None, names):
        query |= Q(name__iexact=name)
    return ProgramType.objects.filter(query) if query else ProgramType.objects.none()


def rest_days(region_id):
    return Setting.get_int("quarter-rest-days", DEFAULT_REST_DAYS, region=region_id)


def answer_days(region_id):
    return Setting.get_int("quarter-answer-days", DEFAULT_ANSWER_DAYS, region=region_id)


# ------------------------------------------------------------------- what is in it


def programs(region_id, first, user=None):
    """The quarter's programs of the plan's types in the region, in date order."""
    found = Program.objects.filter(
        region_id=region_id,
        start_date__gte=first,
        start_date__lte=last_day(first),
        program_type__in=plan_types(region_id),
        part_of__isnull=True,
    ).exclude(status=Program.Status.CANCELLED)
    if user is not None:
        found = access.programs_for(user, found)
    return found.select_related("program_type__category", "centre", "language").order_by("start_date", "centre__name")


def seats(program):
    """The seats the plan fills on a program: its required Conducting seats."""
    return list(
        program.teacher_slots.filter(
            support_job__isnull=True, is_required=True, role=TeacherSlot.Role.CONDUCTING
        ).select_related("required_training", "program")
    )


def is_empty(slot):
    return not slot.assignments.filter(withdrawn_at__isnull=True).exists() and not slot.invitations.filter(
        status__in=LIVE
    ).exists()


def full_timers(region_id):
    return (
        Teacher.objects.filter(is_active=True, commitment=Teacher.Commitment.FULL_TIME)
        .filter(Q(serving_region_id=region_id) | Q(serving_region__isnull=True))
        .select_related("person")
        .order_by("person__full_name")
    )


def _commitments(teacher, first, last):
    """(program, state) for every live seat they hold or are drafted or asked for, on a
    program overlapping ``first``–``last`` (online support jobs aside)."""
    found = []
    for a in Assignment.objects.filter(
        teacher=teacher,
        withdrawn_at__isnull=True,
        teacher_slot__support_job__isnull=True,
        teacher_slot__program__start_date__lte=last,
        teacher_slot__program__end_date__gte=first,
    ).exclude(teacher_slot__program__status=Program.Status.CANCELLED).select_related(
        "teacher_slot__program__program_type", "teacher_slot__program__centre"
    ):
        found.append((a.teacher_slot.program, "confirmed"))
    for i in Invitation.objects.filter(
        teacher=teacher,
        status__in=LIVE,
        teacher_slot__support_job__isnull=True,
        teacher_slot__program__start_date__lte=last,
        teacher_slot__program__end_date__gte=first,
    ).exclude(teacher_slot__program__status=Program.Status.CANCELLED).select_related(
        "teacher_slot__program__program_type", "teacher_slot__program__centre"
    ):
        found.append((i.teacher_slot.program, "draft" if i.status == Invitation.Status.DRAFT else "asked"))
    # A review that comes with a program is part of the same days.
    return [(p, s) for p, s in found if not p.part_of_id]


def days_on(teacher, first, last):
    """How many days of programs they have from ``first`` to ``last``, drafts included."""
    return sum(p.duration_days for p, _ in _commitments(teacher, first, last))


def rested(teacher, program, gap):
    """Whether they have nothing else within ``gap`` days either side of this program."""
    if gap <= 0:
        return True
    before = program.start_date - timedelta(days=gap)
    after = program.end_date + timedelta(days=gap)
    return not any(p.pk != program.pk for p, _ in _commitments(teacher, before, after))


# ------------------------------------------------------------------- step 2: suggest


def could_ever(teacher, slot):
    """Whether this seat is their kind of seat at all — trainings, language, region —
    whatever else they have on those days."""
    return inviting.blocks(teacher, slot) in ("", "is already on another program those days")


def free_for(teacher, slot):
    """Whether the plan may draft this teacher here: the hard rules, not away, not said
    "I can't", not drafted or asked for something else those days."""
    program = slot.program
    return not (
        inviting.blocks(teacher, slot)
        or inviting.is_away_for(teacher, slot)
        or inviting.opt_out_for(teacher, program) is not None
        or inviting.held_elsewhere(teacher, program)
    )


@transaction.atomic
def suggest(region_id, first, *, by=None, user=None, today=None):
    """Draft every empty seat in the quarter. Returns (drafts made, [(program, why short)]).

    Looks at the whole quarter rather than one date at a time: the seats with the fewest
    people free are filled first, so the scarce people go where only they can; each seat
    goes to whoever has the fewest days that quarter so far; and nobody is given two
    programs less than the rest days apart while somebody rested is free.
    """
    today = today or timezone.localdate()
    gap = rest_days(region_id)
    last = last_day(first)
    people = list(full_timers(region_id))
    todo = [
        slot
        for program in programs(region_id, first, user)
        if program.start_date > today and program.status != Program.Status.COMPLETED
        for slot in seats(program)
        if is_empty(slot)
    ]
    todo.sort(key=lambda slot: (sum(1 for t in people if free_for(t, slot)), slot.program.start_date))

    made, short = [], []
    for slot in todo:
        program = slot.program
        free = [t for t in people if free_for(t, slot)]
        if not free:
            short.append((program, "nobody free: everyone is away, busy, or said they can't"))
            continue
        rested_free = [t for t in free if rested(t, program, gap)]
        pool = rested_free or free
        load = {t.pk: days_on(t, first, last) for t in pool}
        chosen = min(pool, key=lambda t: (load[t.pk], t.person.full_name))
        invitation = inviting.place(slot, chosen, by=by)
        why = f"fewest days this quarter ({load[chosen.pk]} so far)"
        if not rested_free:
            why += f"; less than {gap} days' rest, as nobody rested was free"
        invitation.why = why[:200]
        invitation.save(update_fields=["why"])
        made.append(invitation)
    return made, short


# ------------------------------------------------------------------- step 3: the page


def movable(slot, today):
    """A seat the coordinator may still drag to somebody: empty, or only drafted."""
    return slot.program.start_date > today and not slot.assignments.filter(withdrawn_at__isnull=True).exists() and not slot.invitations.filter(
        status=Invitation.Status.PENDING
    ).exists()


def move(slot, teacher, *, by=None):
    """Put ``teacher`` in a quarter-plan seat as a draft, in place of any draft there —
    what a drag on the Quarter page does. Raises ValueError with the reason if not."""
    if slot.program.region_id and teacher.serving_region_id and teacher.serving_region_id != slot.program.region_id:
        raise ValueError(f"{teacher.person.full_name} serves another region.")
    if not free_for(teacher, slot):
        problem = inviting.blocks(teacher, slot)
        if problem:
            raise ValueError(f"{teacher.person.full_name} {problem}.")
        raise ValueError(
            f"{teacher.person.full_name} is away, said they can't do this one, or is lined up for something else "
            "those days. Use the seat's pick list to place them anyway, with a reason."
        )
    invitation = inviting.place(slot, teacher, by=by)
    invitation.why = "moved by hand"
    invitation.save(update_fields=["why"])
    return invitation


def page(region_id, first, user=None, today=None):
    """What the Quarter page shows: the programs, and every full-time teacher's quarter.

    For dragging (Adjust): each seat that can still move carries the teachers free for
    it, so the page greys the rest while a seat is being dragged; and each draft chip in
    a teacher's row knows its seat."""
    today = today or timezone.localdate()
    last = last_day(first)
    found = list(programs(region_id, first, user))
    plan_seats = [slot for program in found for slot in seats(program)]
    months = [add_months(first, i) for i in range(3)]
    teachers = list(full_timers(region_id))
    free = {
        slot.pk: [t.pk for t in teachers if free_for(t, slot)]
        for slot in plan_seats
        if movable(slot, today)
    }
    draft_seat = {
        (i.teacher_id, i.teacher_slot.program_id): i.teacher_slot_id
        for i in Invitation.objects.filter(status=Invitation.Status.DRAFT, teacher_slot__in=plan_seats).select_related("teacher_slot")
    }
    rows = []
    for teacher in teachers:
        if plan_seats and not any(could_ever(teacher, slot) for slot in plan_seats):
            continue  # cannot take any of these seats: not their kind of program
        held = _commitments(teacher, first, last)
        by_month = [
            [(p, s, draft_seat.get((teacher.pk, p.pk)) if s == "draft" else None) for p, s in held if p.start_date.month == m.month]
            for m in months
        ]
        away = sum(
            (min(b.end_date, last) - max(b.start_date, first)).days + 1
            for b in teacher.blackouts.filter(start_date__lte=last, end_date__gte=first)
        )
        rows.append(
            {
                "teacher": teacher,
                "months": by_month,
                "days": sum(p.duration_days for p, _ in held),
                "away": away,
            }
        )
    return {
        "programs": found,
        "teachers": rows,
        "free": free,
        "months": months,
        "drafts": Invitation.objects.filter(
            status=Invitation.Status.DRAFT, teacher_slot__in=plan_seats
        ).count(),
        "unreachable": notify.unreachable(
            invitation.teacher.person
            for invitation in Invitation.objects.filter(
                status=Invitation.Status.DRAFT, teacher_slot__in=plan_seats
            ).select_related("teacher__person")
        ),
        "asked_for_dates": Notification.objects.filter(
            kind=Notification.Kind.QUARTER_DATES, dedupe_key__startswith=f"quarter-dates:{region_id}:{first}:"
        ).order_by("queued_at").first(),
    }


def add_months(day, n):
    month = day.month - 1 + n
    return date(day.year + month // 12, month % 12 + 1, 1)


# ------------------------------------------------------------------- step 1: ask


def ask_for_dates(region_id, first, by=None):
    """Ask every full-time teacher to mark their days away for the quarter. Returns how many."""
    from .models import Region

    region = Region.objects.filter(pk=region_id).first()
    asked = 0
    for teacher in full_timers(region_id):
        context = {
            "name": teacher.person.full_name,
            "role_word": notify.role_word_for(teacher),
            "quarter": label(first),
            "link": channels.site_url("/my/calendar/"),
            "team": team_name(region),
        }
        rows = notify.queue_everywhere(
            Notification.Kind.QUARTER_DATES,
            teacher.person,
            **notify.worded("quarter_dates", context),
            scheduled_for=timezone.now(),
            dedupe_key=f"quarter-dates:{region_id}:{first}:{teacher.pk}",
        )
        asked += bool(rows)
    return asked


# ------------------------------------------------------------------- step 4: send


def program_line(program):
    where = program.centre.name if program.centre_id else "Online"
    when = (
        f"{program.start_date:%d %b}"
        if program.start_date == program.end_date
        else f"{program.start_date:%d %b} to {program.end_date:%d %b}"
    )
    return f"• {program.type_label}, {where}, {when}"


def bundle_link(bundle):
    return channels.site_url(f"/quarter/{bundle.token}/")


def plural(n, word="program"):
    return f"{n} {word}{'s' if n != 1 else ''}"


@transaction.atomic
def send(region_id, first, *, by=None, user=None, skipped=None, today=None):
    """Send every draft in the quarter: one message per teacher. Returns the bundles.

    Drafts are made weeks ahead, so each is checked again first (14 Dec 2026 review):
    a program that has started, or a teacher who has since marked the days away, said
    "I can't", or been put on something else those days, is left as a draft. Pass a
    list as ``skipped`` to get those back as (draft, why). A draft placed despite days
    away, with a reason, is only checked against the hard rules.
    """
    from .autoplan.cycle import why_not_now
    from .models import Region

    today = today or timezone.localdate()

    region = Region.objects.filter(pk=region_id).first()
    plan_seats = [slot for program in programs(region_id, first, user) for slot in seats(program)]
    drafts = (
        Invitation.objects.filter(status=Invitation.Status.DRAFT, teacher_slot__in=plan_seats)
        .select_related("teacher__person", "teacher_slot__program__program_type", "teacher_slot__program__centre")
        .order_by("teacher_id", "teacher_slot__program__start_date")
    )
    by_teacher = {}
    for invitation in drafts:
        if inviting.closed(invitation.teacher_slot) or invitation.teacher_slot.assignments.filter(
            withdrawn_at__isnull=True
        ).exists():
            continue
        if invitation.teacher_slot.starts <= today:
            why = "the program has already started"
        elif invitation.override_reason:
            why = inviting.blocks(invitation.teacher, invitation.teacher_slot)
        else:
            why = why_not_now(invitation)
        if why:
            if skipped is not None:
                skipped.append((invitation, why))
            continue
        by_teacher.setdefault(invitation.teacher, []).append(invitation)

    now = timezone.now()
    bundles = []
    for teacher, invitations in by_teacher.items():
        bundle, sent = None, []
        for invitation in invitations:
            # Claimed first, so pressing Send twice at once sends each request once.
            claimed = Invitation.objects.filter(pk=invitation.pk, status=Invitation.Status.DRAFT).update(
                status=Invitation.Status.PENDING, sent_at=now, deadline_at=None  # never runs out; see :func:`run`
            )
            if not claimed:
                continue
            if bundle is None:
                bundle = QuarterBundle.objects.create(teacher=teacher, region=region, first=first, sent_by=by)
            invitation.status = Invitation.Status.PENDING
            invitation.sent_at = now
            invitation.deadline_at = None
            invitation.bundle = bundle
            invitation.save(update_fields=["bundle"])
            inviting.log(invitation.program, StaffingEvent.Kind.SENT, slot=invitation.teacher_slot, teacher=teacher, by=by)
            sent.append(invitation)
        if not sent:
            continue
        context = {
            "name": teacher.person.full_name,
            "role_word": notify.role_word_for(teacher),
            "quarter": label(first),
            "count": plural(len(sent)),
            "programs": "\n".join(program_line(i.program) for i in sent),
            "link": bundle_link(bundle),
            "team": team_name(region),
        }
        notify.queue_everywhere(
            Notification.Kind.QUARTER_PLAN,
            teacher.person,
            **notify.worded("quarter_plan", context),
            scheduled_for=now,
            dedupe_key=f"quarter:{bundle.pk}",
        )
        bundles.append(bundle)
    return bundles


# ------------------------------------------------------------------- step 5: answers


def answer_all(bundle, channel=Invitation.Channel.PORTAL):
    """Yes to every request still open in the bundle. Returns how many were accepted."""
    accepted = 0
    for invitation in bundle.open_invitations.select_related("teacher_slot__program"):
        applied, _ = inviting.record_response(invitation, True, channel)
        accepted += applied
    return accepted


def answer_one(bundle, invitation_id, accepted, reason="", channel=Invitation.Channel.PORTAL):
    """Yes or No to one request in the bundle. A No needs a reason, as everywhere."""
    invitation = bundle.invitations.filter(pk=invitation_id).first()
    if invitation is None:
        raise ValueError("That program is not in your plan.")
    reason = (reason or "").strip()
    if not accepted and not reason:
        raise ValueError("Please say why you can't, in a few words.")
    return inviting.record_response(invitation, accepted, channel, reason=reason)


def run(now=None):
    """The daily round: nudge unanswered bundles, and tell staffing about silent ones.

    Returns ``{"nudges": n, "at risk": n}``.
    """
    now = now or timezone.now()
    window = notify.catch_up_window(timezone.localdate(now))
    nudged = flagged = 0
    for bundle in QuarterBundle.objects.select_related("teacher__person", "region"):
        waiting = list(bundle.open_invitations.select_related("teacher_slot__program"))
        if not waiting:
            continue
        days = (now - bundle.sent_at).days
        context = {
            "name": bundle.teacher.person.full_name,
            "role_word": notify.role_word_for(bundle.teacher),
            "quarter": label(bundle.first),
            "count": plural(len(waiting)),
            "link": bundle_link(bundle),
            "team": team_name(bundle.region),
        }
        marks = Setting.get_int_list("invitation-nudge-days", [3, 6], region=bundle.region_id)
        mark = notify.counting_up(days, marks, window)
        if mark is not None:
            rows = notify.queue_everywhere(
                Notification.Kind.QUARTER_NUDGE,
                bundle.teacher.person,
                **notify.worded("quarter_nudge", context),
                scheduled_for=now,
                dedupe_key=f"quarter-nudge:{bundle.pk}:{mark}",
            )
            nudged += bool(rows)
        if bundle.at_risk_at is None and days >= answer_days(bundle.region_id) and bundle.part_time:
            from .autoplan import alerts  # a part-timer's quarter: the PT coordinators

            alerts.note(
                bundle.region_id,
                f"No answer yet: {bundle.teacher.person.full_name}, {label(bundle.first)}",
                f"{bundle.teacher.person.full_name} has not answered {plural(len(waiting), 'date')} in their "
                f"{label(bundle.first)} plan after {days} days. A phone call may help.",
                dedupe=f"pt-quarter-silent:{bundle.pk}",
                link=channels.site_url(f"/pt/{bundle.first:%Y-%m}/?region={bundle.region_id}"),
            )
            bundle.at_risk_at = now
            bundle.save(update_fields=["at_risk_at"])
            flagged += 1
        elif bundle.at_risk_at is None and days >= answer_days(bundle.region_id):
            program = waiting[0].teacher_slot.program
            for person in access.staffing_audience(program):
                notify.queue(
                    Notification.Kind.QUARTER_AT_RISK,
                    person,
                    **notify.worded(
                        "quarter_at_risk",
                        {
                            **context,
                            "name": person.full_name,
                            "teacher": bundle.teacher.person.full_name,
                            "days_waiting": str(days),
                            "link": channels.site_url(f"/plan/quarter/?q={bundle.first:%Y-%m}"),
                        },
                    ),
                    scheduled_for=now,
                    dedupe_key=f"quarter-at-risk:{bundle.pk}:{person.pk}",
                    send_by=Notification.Channel.EMAIL,
                )
            bundle.at_risk_at = now
            bundle.save(update_fields=["at_risk_at"])
            flagged += 1
    return {"nudges": nudged, "at risk": flagged}


def bundle_for_notification(notification):
    """The bundle a quarter message is about, from its dedupe key, or None."""
    key = notification.dedupe_key or ""
    for prefix in ("quarter:", "quarter-nudge:"):
        if key.startswith(prefix):
            pk = key[len(prefix):].split(":")[0]
            if pk.isdigit():
                return QuarterBundle.objects.filter(pk=int(pk)).first()
    return None
