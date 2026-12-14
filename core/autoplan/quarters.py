"""The part-time plan, a quarter at a time (user, 14 Dec 2026).

In the month before each quarter (March for April–June), on days the coordinator can
change on the Part-time rules page:

- **1st — the opt-out week opens** (``pt-optout-day``). The quarter's satsangs, practice
  corrections and Ekadashis are made, so they show on everyone's calendar, and every
  part-timer is asked to mark days away and "I can't do this one".
- **5th — a reminder** (``pt-optout-remind-day``).
- **8th — the quarter is built** (``pt-build-day``) with what everyone marked: every empty
  seat in its three months, the IE support jobs too, as drafts. Opened late, the build
  waits as many days after the opening, but never past a week before the quarter.
- **Then sent** — by the coordinator, or by itself (``pt-auto-send``). Everyone is put
  **straight on** their dates: they already said what they can't do in the opt-out
  week, so nobody is asked again (user, 14 Dec 2026). Each person gets *one* notice with
  all their dates — no reply needed — kept together as a
  :class:`~core.models.QuarterBundle` marked ``part_time``. Somebody who marked a day
  away or "I can't do this one" since the build is left as a draft for the coordinator.

During the quarter, changes go one at a time: a pull-out from the calendar ("I can't",
with a reason) opens the seat and tells the coordinator at once, with who to ask
instead. Everyone on a program is reminded before it (``program-reminder-days``).
Gaps filled later are sent the same way, as a small notice.
"""

from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from .. import channels, inviting, notify, quarterplan
from ..models import Invitation, Notification, PlanMonth, QuarterBundle, StaffingEvent
from ..models.places import team_name
from . import alerts, months, people, picker, rules, sending
from .months import add_months


def next_quarter(today):
    return quarterplan.add_quarters(quarterplan.quarter_of(today), 1)


def months_of(first):
    return [add_months(first, n) for n in range(3)]


def plan_months(region, first):
    return list(PlanMonth.objects.filter(region=region, month__in=months_of(first)))


def key_days(region, first):
    """(open, reminder or None, build) in the month before the quarter, by the rules."""
    before = add_months(first, -1)
    last = months.last_of(before).day

    def day(key):
        return before.replace(day=min(max(1, rules.get(key, region)), last))

    open_day = day("pt-optout-day")
    build_day = max(day("pt-build-day"), open_day + timedelta(days=1))
    remind_day = day("pt-optout-remind-day") if rules.get("pt-optout-remind-day", region) else None
    if remind_day is not None and not open_day < remind_day < build_day:
        remind_day = None
    return open_day, remind_day, build_day


def opened_on(region, first):
    found = [plan.opened_at for plan in plan_months(region, first) if plan.opened_at]
    return timezone.localdate(min(found)) if found else None


def built_on(region, first):
    """The day the whole quarter was last built, or None while a month is not."""
    plans = {plan.month: plan for plan in plan_months(region, first)}
    found = [plans[month].built_at for month in months_of(first) if month in plans and plans[month].built_at]
    return timezone.localdate(min(found)) if len(found) == 3 else None


def build_on(region, first):
    """The day the quarter is built: the build day — or, opened late, as many days after
    the opening — but at least a week before the quarter begins."""
    open_day, _, build_day = key_days(region, first)
    opened = opened_on(region, first)
    day = build_day
    if opened and opened > open_day:
        day = opened + (build_day - open_day)
    return min(day, first - timedelta(days=7))


def remind_on(region, first):
    """The reminder's day, moved like the build when the week opened late; None for none."""
    open_day, remind_day, _ = key_days(region, first)
    if remind_day is None:
        return None
    opened = opened_on(region, first)
    if opened and opened > open_day:
        return opened + (remind_day - open_day)
    return remind_day


def needs_opening(region, first):
    plans = {plan.month: plan for plan in plan_months(region, first)}
    return any(
        month not in plans or (plans[month].opened_at is None and plans[month].built_at is None)
        for month in months_of(first)
    )


# --------------------------------------------------------------- the opt-out week


def ask(region, first, kind, key, today):
    """Ask every part-timer to mark what they can't do, before the build. Returns how many."""
    day = build_on(region, first)
    if day <= today:
        return 0  # too late for an opt-out week
    now = timezone.now()
    words = {
        "quarter": quarterplan.label(first),
        "link": channels.site_url("/my/calendar/"),
        "by_day": f"{day - timedelta(days=1):%a %d %b}",
        "build_day": f"{day:%a %d %b}",
        "team": team_name(region),
    }
    asked = 0
    for teacher in people.pool(region):
        rows = notify.queue_everywhere(
            kind,
            teacher.person,
            **notify.worded(
                key, {**words, "name": teacher.person.full_name, "role_word": notify.role_word_for(teacher)}
            ),
            scheduled_for=now,
            dedupe_key=f"{key}:{region.pk}:{first}:{teacher.pk}",
        )
        asked += bool(rows)
    return asked


@transaction.atomic
def open_quarter(region, first, today=None):
    """Make the quarter's programs, so they show on calendars, and ask everyone to mark
    what they can't do. Returns (programs made, people asked)."""
    today = today or timezone.localdate()
    made = []
    for month in months_of(first):
        made += months.make_programs(region, month, today).created
        plan = PlanMonth.objects.get(region=region, month=month)
        if plan.opened_at is None and plan.built_at is None:
            plan.opened_at = timezone.now()
            plan.save(update_fields=["opened_at"])
    asked = ask(region, first, Notification.Kind.PT_QUARTER_OPEN, "pt_quarter_open", today)
    return made, asked


def remind(region, first, today=None):
    return ask(region, first, Notification.Kind.PT_QUARTER_REMIND, "pt_quarter_remind", today or timezone.localdate())


# ------------------------------------------------------------------- build, send


def build_quarter(region, first, *, by=None, today=None):
    """Build the quarter's three months in turn. Returns (programs made, notes, Filled)."""
    today = today or timezone.localdate()
    made, notes, filled = [], [], picker.Filled()
    without_home = {}
    for month in months_of(first):
        if months.last_of(month) <= today:
            continue
        built, done = sending.build(region, month, by=by, today=today)
        made += built.created
        notes += [f"{month:%B}: {note}" for note in built.notes]
        filled.placed += done.placed
        filled.short += done.short
        filled.notes += done.notes
        for profile, reason in done.cannot_plan:
            without_home[profile.teacher.pk] = (profile, reason)
    filled.cannot_plan = list(without_home.values())
    return made, notes, filled


def line(invitation):
    slot = invitation.teacher_slot
    program = slot.program
    if slot.support_job_id:
        job = slot.support_job
        when = (
            f"{job.start_date:%d %b}" if job.start_date == job.end_date
            else f"{job.start_date:%d %b} to {job.end_date:%d %b}"
        )
        return f"• {job.label} for the {program.type_label}, {when}"
    return f"{quarterplan.program_line(program)} — {slot.get_role_display().lower()}"


def why_not_now(invitation):
    """Why a draft can't be made firm at send time — marked away or "I can't" since
    the build, or no longer fits — or ""."""
    teacher, slot = invitation.teacher, invitation.teacher_slot
    program = slot.program
    if inviting.opt_out_for(teacher, program):
        return "said they can't do this one"
    if inviting.is_away_for(teacher, slot):
        return "marked the day away"
    return inviting.blocks(teacher, slot)


@transaction.atomic
def send_quarter(region, first, *, by=None, hold_problems=False, today=None):
    """Put everyone drafted in the quarter straight on their dates, and send each one
    notice listing them. Returns (bundles, held: {program: reasons}, skipped: [(draft, why)])."""
    today = today or timezone.localdate()
    now = timezone.now()
    held, waiting = {}, []
    for month in months_of(first):
        for program in sending.month_programs(region, month).filter(start_date__gte=today):
            if hold_problems:
                reasons = sending.problems(program)
                if reasons:
                    held[program] = reasons
                    continue
            waiting += list(sending.drafts([program]))
        seats = [seat for _, seat in picker.ie_seats(region, month, today)]
        waiting += list(
            Invitation.objects.filter(status=Invitation.Status.DRAFT, teacher_slot__in=seats).select_related(
                "teacher__person", "teacher_slot__program", "teacher_slot__support_job"
            )
        )
    by_teacher, skipped = {}, []
    for invitation in waiting:
        slot = invitation.teacher_slot
        if inviting.closed(slot) or slot.assignments.filter(withdrawn_at__isnull=True).exists():
            continue
        why = why_not_now(invitation)
        if why:
            skipped.append((invitation, why))
            continue
        by_teacher.setdefault(invitation.teacher, []).append(invitation)

    bundles, touched = [], set()
    for teacher, invitations in by_teacher.items():
        invitations.sort(key=lambda i: i.teacher_slot.starts)
        bundle = QuarterBundle.objects.create(teacher=teacher, region=region, first=first, sent_by=by, part_time=True)
        for invitation in invitations:
            invitation.status = Invitation.Status.PENDING
            invitation.sent_at = now
            invitation.deadline_at = None
            invitation.bundle = bundle
            invitation.save(update_fields=["status", "sent_at", "deadline_at", "bundle"])
            invitation.accept(channel=Invitation.Channel.WEB)  # straight on: no reply needed
            inviting.log(
                invitation.program, StaffingEvent.Kind.ACCEPTED, slot=invitation.teacher_slot, teacher=teacher,
                note="Put on by the quarter plan, after the opt-out week", by=by,
            )
            touched.add(invitation.program)
        context = {
            "name": teacher.person.full_name,
            "role_word": notify.role_word_for(teacher),
            "quarter": quarterplan.label(first),
            "count": quarterplan.plural(len(invitations), "date"),
            "programs": "\n".join(line(i) for i in invitations),
            "link": channels.site_url("/my/calendar/"),
            "team": team_name(region),
        }
        notify.queue_everywhere(
            Notification.Kind.QUARTER_PLAN,
            teacher.person,
            **notify.worded("pt_quarter_on", context),
            scheduled_for=now,
            dedupe_key=f"quarter:{bundle.pk}",
        )
        bundles.append(bundle)
    for program in touched:
        inviting.refresh_brief(program)

    for month in months_of(first):
        plan, _ = PlanMonth.objects.get_or_create(region=region, month=month)
        plan.sent_at = now
        plan.sent_by = by
        plan.held_back = "\n".join(
            f"{p.type_label} at {p.centre.name if p.centre_id else 'online'}, {p.start_date:%a %d %b}: {', '.join(r)}"
            for p, r in held.items()
            if months.first_of(p.start_date) == month
        )
        plan.save(update_fields=["sent_at", "sent_by", "held_back"])
    return bundles, held, skipped


def skipped_lines(skipped):
    return "\n".join(
        f"• {i.teacher.person.full_name}, {i.teacher_slot.program.type_label} on {i.teacher_slot.starts:%a %d %b}: {why}"
        for i, why in skipped
    )


def drafts_in(region, first, today=None):
    """How many drafts the quarter has waiting to be sent."""
    today = today or timezone.localdate()
    count = 0
    for month in months_of(first):
        count += sending.drafts(sending.month_programs(region, month).filter(start_date__gte=today)).count()
        seats = [seat for _, seat in picker.ie_seats(region, month, today)]
        count += Invitation.objects.filter(status=Invitation.Status.DRAFT, teacher_slot__in=seats).count()
    return count


# ------------------------------------------------------------------ the daily run


def held_lines(held):
    return "\n".join(
        f"• {p.type_label}, {p.centre.name if p.centre_id else 'online'}, {p.start_date:%a %d %b}: {', '.join(r)}"
        for p, r in held.items()
    )


def run_for_region(region, today=None):
    """The daily step for one region with planning on. Returns {"opened", "built", "sent"}."""
    from . import calendar

    today = today or timezone.localdate()
    done = {"opened": 0, "built": 0, "sent": 0}
    first = next_quarter(today)
    open_day, _, _ = key_days(region, first)
    if today < open_day:
        return done
    calendar.refresh_if_stale(today)
    label = quarterplan.label(first)
    if needs_opening(region, first):
        open_quarter(region, first, today)
        done["opened"] = 1
    day = build_on(region, first)
    reminder = remind_on(region, first)
    if reminder is not None and reminder <= today < day and (opened_on(region, first) or today) < today:
        remind(region, first, today)
    built = built_on(region, first)
    if today < day or (built is not None and built >= day):
        return done
    made, notes, filled = build_quarter(region, first, today=today)
    done["built"] = 1
    link = channels.site_url(f"/pt/?region={region.pk}")
    if rules.get("pt-auto-send", region):
        bundles, held, skipped = send_quarter(region, first, hold_problems=True, today=today)
        done["sent"] = 1
        text = f"{len(bundles)} people are on their {label} dates and got one notice each."
        if held:
            text += "\n\nHeld back for you:\n" + held_lines(held)
        if skipped:
            text += "\n\nLeft as drafts — changed since the build:\n" + skipped_lines(skipped)
        if filled.notes:
            text += "\n\n" + "\n".join(f"• {note}" for note in filled.notes)
        alerts.note(region.pk, f"{label}: the plan went out", text, dedupe=f"pt-quarter-sent:{region.pk}:{first}", link=link)
    else:
        text = (
            f"{len(made)} program(s) made, {len(filled.placed)} people drafted, "
            f"{len(filled.short)} required seat(s) nobody could fill. Nobody has been told yet."
        )
        extra = notes + filled.notes
        if extra:
            text += "\n\n" + "\n".join(f"• {note}" for note in extra)
        alerts.note(region.pk, f"{label} is ready to send", text, dedupe=f"pt-quarter-ready:{region.pk}:{first}", link=link)
    return done
