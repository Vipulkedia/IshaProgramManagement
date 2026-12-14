"""The part-time plan, a month at a time (user, 14 Dec 2026).

People don't know three months ahead whether they are free, and a centre knows whether
it has a hall for Practice Correction only a month or so ahead — so each month is
built the month before. For May (all days are settings on the Part-time rules page):

- **15 March — the dates appear** (``pt-make-day``). May's satsangs, practice
  corrections and Ekadashis are made, so they show on everyone's calendar. A new
  Practice Correction has no hall: the centre representatives are asked for one by the
  usual "venue still needed" reminders.
- **1 April — the opt-out week opens** (``pt-optout-day``). Every part-timer is asked to
  mark days away and "I can't do this one" by the 7th. An optional reminder
  (``pt-optout-remind-day``).
- **8 April — May is built** (``pt-build-day``) with what everyone marked. A Practice
  Correction still without a hall is cancelled (``pt-pc-needs-hall``); it can be
  brought back from its program page. Opened late, the build waits as many days after
  the opening, but never past a week before the month.
- **Then sent** — by the coordinator, or by itself (``pt-auto-send``). Everyone is put
  **straight on** their dates, no reply needed, and gets *one* notice listing them,
  kept together as a :class:`~core.models.QuarterBundle` marked ``part_time`` (its
  ``first`` is the month). Somebody who marked a day away or "I can't" since the build
  is left as a draft for the coordinator.

Plans change: the person presses "I can't" on their calendar, with a reason; the seat
opens and the coordinator is told at once, with who to ask instead. Everyone is
reminded before each date.
"""

from datetime import datetime, timedelta

from django.db import transaction
from django.utils import timezone

from .. import channels, inviting, lifecycle, notify, quarterplan
from ..models import Invitation, Notification, PlanMonth, Program, QuarterBundle, StaffingEvent
from ..models.places import team_name
from . import alerts, months, people, picker, rules, sending
from .months import add_months, first_of


def stamp(today):
    """The moment a step happened, on the day the run is for: today, now."""
    now = timezone.localtime()
    if today == now.date():
        return timezone.now()
    return timezone.make_aware(datetime.combine(today, now.time().replace(microsecond=0)))


def plan_of(region, month):
    return PlanMonth.objects.filter(region=region, month=month).first()


def key_days(region, month):
    """(dates appear, opt-out opens, reminder or None, build) for a month, by the rules."""
    two_before, before = add_months(month, -2), add_months(month, -1)

    def day(key, in_month):
        last = months.last_of(in_month).day
        return in_month.replace(day=min(max(1, rules.get(key, region)), last))

    make_day = day("pt-make-day", two_before)
    open_day = day("pt-optout-day", before)
    build_day = max(day("pt-build-day", before), open_day + timedelta(days=1))
    remind_day = day("pt-optout-remind-day", before) if rules.get("pt-optout-remind-day", region) else None
    if remind_day is not None and not open_day < remind_day < build_day:
        remind_day = None
    return make_day, open_day, remind_day, build_day


def opened_on(region, month):
    plan = plan_of(region, month)
    return timezone.localdate(plan.opened_at) if plan and plan.opened_at else None


def built_on(region, month):
    plan = plan_of(region, month)
    return timezone.localdate(plan.built_at) if plan and plan.built_at else None


def shifted(region, month, day):
    """A day of the opt-out week, moved by as much as the week opened late."""
    _, open_day, _, _ = key_days(region, month)
    opened = opened_on(region, month)
    if opened and opened > open_day:
        return opened + (day - open_day)
    return day


def build_on(region, month):
    """The build day — moved when the week opened late — but at least a week before."""
    _, _, _, build_day = key_days(region, month)
    return min(shifted(region, month, build_day), month - timedelta(days=7))


def remind_on(region, month):
    _, _, remind_day, _ = key_days(region, month)
    return shifted(region, month, remind_day) if remind_day else None


# ------------------------------------------------------------------- the steps


def make(region, month, today=None):
    """Make the month's programs, so they show on calendars. Returns the programs made."""
    return months.make_programs(region, month, today or timezone.localdate()).created


def ask(region, month, kind, key, today):
    """Ask every part-timer to mark what they can't do, before the build. Returns how many."""
    day = build_on(region, month)
    if day <= today:
        return 0  # too late for an opt-out week
    now = timezone.now()
    words = {
        "month": f"{month:%B %Y}",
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
            dedupe_key=f"{key}:{region.pk}:{month}:{teacher.pk}",
        )
        asked += bool(rows)
    return asked


@transaction.atomic
def open_month(region, month, today=None):
    """The opt-out week: make sure the dates exist, and ask everyone to mark what they
    can't do. Returns (programs made, people asked)."""
    today = today or timezone.localdate()
    made = make(region, month, today)
    plan = PlanMonth.objects.get(region=region, month=month)
    if plan.opened_at is None:
        plan.opened_at = stamp(today)
        plan.save(update_fields=["opened_at"])
    asked = ask(region, month, Notification.Kind.PT_MONTH_OPEN, "pt_month_open", today)
    return made, asked


def remind(region, month, today=None):
    return ask(region, month, Notification.Kind.PT_MONTH_REMIND, "pt_month_remind", today or timezone.localdate())


def no_hall(region, month, today=None):
    """The month's Practice Corrections still waiting for a hall."""
    today = today or timezone.localdate()
    found = sending.month_programs(region, month).filter(start_date__gt=today)
    return [program for program in found if picker.waits_for_hall(program)]


def drop_no_hall(region, month, today=None, user=None):
    """Cancel the Practice Corrections with no hall by the build day. Returns them."""
    dropped = no_hall(region, month, today)
    for program in dropped:
        lifecycle.cancel(program, user=user, note="No hall confirmed by the build day (part-time plan).")
    return dropped


def why_not_now(invitation):
    """Why a draft can't be made firm at send time — marked away or "I can't" since
    the build, or no longer fits — or ""."""
    teacher, slot = invitation.teacher, invitation.teacher_slot
    if inviting.opt_out_for(teacher, slot.program):
        return "said they can't do this one"
    if inviting.is_away_for(teacher, slot):
        return "marked the day away"
    return inviting.blocks(teacher, slot)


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


def waiting_drafts(region, month, today, hold_problems=False):
    """The month's drafts, and the programs held back: (drafts, held)."""
    held, waiting = {}, []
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
    return waiting, held


@transaction.atomic
def send_dates(region, month, *, by=None, hold_problems=False, today=None, asked=None):
    """Put everyone the plan drafted in the month straight on their dates, and send each
    one notice listing them. Returns (bundles, held: {program: reasons}, skipped: [(draft, why)]).

    Only drafts the plan made go straight on (14 Dec 2026 review). A draft a coordinator
    made by hand, or placed despite days away or "I can't", is sent as a normal request
    that needs a yes; pass a list as ``asked`` to get those back. Nobody is put on a day
    they already have something confirmed. Pressing Send twice at once is harmless: each
    draft is claimed before it is used.
    """
    today = today or timezone.localdate()
    now = timezone.now()
    waiting, held = waiting_drafts(region, month, today, hold_problems)
    by_teacher, skipped = {}, []
    for invitation in waiting:
        slot = invitation.teacher_slot
        if inviting.closed(slot) or slot.assignments.filter(withdrawn_at__isnull=True).exists():
            continue
        if not invitation.auto_planned or invitation.override_reason:
            why = inviting.blocks(invitation.teacher, slot) if invitation.override_reason else why_not_now(invitation)
            if why:
                skipped.append((invitation, why))
                continue
            try:
                inviting.send(invitation, by=by, kind=StaffingEvent.Kind.ASKED)
            except ValueError:
                continue  # already sent by another press
            if asked is not None:
                asked.append(invitation)
            continue
        why = why_not_now(invitation)
        if why:
            skipped.append((invitation, why))
            continue
        by_teacher.setdefault(invitation.teacher, []).append(invitation)

    bundles, touched = [], set()
    for teacher, invitations in by_teacher.items():
        invitations.sort(key=lambda i: i.teacher_slot.starts)
        bundle, placed = None, []
        for invitation in invitations:
            clash = inviting.clash_reason(teacher, invitation.teacher_slot)
            if clash:
                skipped.append((invitation, clash))
                continue
            claimed = Invitation.objects.filter(pk=invitation.pk, status=Invitation.Status.DRAFT).update(
                status=Invitation.Status.PENDING, sent_at=now, deadline_at=None
            )
            if not claimed:
                continue  # another press got there first
            if bundle is None:
                bundle = QuarterBundle.objects.create(
                    teacher=teacher, region=region, first=month, sent_by=by, part_time=True
                )
            invitation.status = Invitation.Status.PENDING
            invitation.sent_at = now
            invitation.deadline_at = None
            invitation.bundle = bundle
            invitation.save(update_fields=["bundle"])
            invitation.accept(channel=Invitation.Channel.PLAN)  # straight on: no reply needed
            inviting.log(
                invitation.program, StaffingEvent.Kind.ACCEPTED, slot=invitation.teacher_slot, teacher=teacher,
                note="Put on by the part-time plan, after the opt-out week", by=by,
            )
            touched.add(invitation.program)
            placed.append(invitation)
        if not placed:
            continue
        context = {
            "name": teacher.person.full_name,
            "role_word": notify.role_word_for(teacher),
            "month": f"{month:%B %Y}",
            "count": quarterplan.plural(len(placed), "date"),
            "programs": "\n".join(line(i) for i in placed),
            "link": channels.site_url("/my/calendar/"),
            "team": team_name(region),
        }
        notify.queue_everywhere(
            Notification.Kind.PT_MONTH_DATES,
            teacher.person,
            **notify.worded("pt_month_dates", context),
            scheduled_for=now,
            dedupe_key=f"pt-dates:{bundle.pk}",
        )
        bundles.append(bundle)
    for program in touched:
        inviting.refresh_brief(program)

    plan, _ = PlanMonth.objects.get_or_create(region=region, month=month)
    plan.sent_at = now
    plan.sent_by = by
    plan.held_back = "\n".join(
        f"{p.type_label} at {p.centre.name if p.centre_id else 'online'}, {p.start_date:%a %d %b}: {', '.join(r)}"
        for p, r in held.items()
    )
    plan.save(update_fields=["sent_at", "sent_by", "held_back"])
    return bundles, held, skipped


def drafts_in(region, month, today=None):
    waiting, _ = waiting_drafts(region, month, today or timezone.localdate())
    return len(waiting)


def steps(region, month, today=None):
    """For the plan page: each step's day, and whether it has happened."""
    make_day, _, _, _ = key_days(region, month)
    _, open_day, _, _ = key_days(region, month)
    plan = plan_of(region, month)
    return {
        "make_day": make_day,
        "made": timezone.localdate(plan.made_at) if plan and plan.made_at else None,
        "open_day": open_day,
        "opened": opened_on(region, month),
        "remind_day": remind_on(region, month),
        "build_day": build_on(region, month),
        "built": built_on(region, month),
        "no_hall": len(no_hall(region, month, today)) if plan and plan.made_at else 0,
    }


# ------------------------------------------------------------------ the daily run


def lines(rows):
    return "\n".join(f"• {row}" for row in rows)


def skipped_lines(skipped):
    return lines(
        f"{i.teacher.person.full_name}, {i.teacher_slot.program.type_label} on {i.teacher_slot.starts:%a %d %b}: {why}"
        for i, why in skipped
    )


def build_and_tell(region, month, today):
    """The build day: drop hall-less Practice Corrections, build, then send or tell."""
    label = f"{month:%B %Y}"
    dropped = drop_no_hall(region, month, today) if rules.get("pt-pc-needs-hall", region) else []
    made, filled = sending.build(region, month, today=today)
    PlanMonth.objects.filter(region=region, month=month).update(built_at=stamp(today))
    extra = [f"No Practice Correction at {p.centre.name} on {p.start_date:%a %d %b}: no hall confirmed." for p in dropped]
    extra += made.notes + filled.notes
    link = channels.site_url(f"/pt/{month:%Y-%m}/?region={region.pk}")
    if rules.get("pt-auto-send", region):
        asked = []
        bundles, held, skipped = send_dates(region, month, hold_problems=True, today=today, asked=asked)
        text = f"{len(bundles)} people are on their {label} dates and got one notice each."
        if asked:
            text += f"\n\n{len(asked)} draft(s) made by hand were sent as requests: they need a yes."
        if held:
            text += "\n\nHeld back for you:\n" + lines(
                f"{p.type_label}, {p.centre.name if p.centre_id else 'online'}, {p.start_date:%a %d %b}: {', '.join(r)}"
                for p, r in held.items()
            )
        if skipped:
            text += "\n\nLeft as drafts — changed since the build:\n" + skipped_lines(skipped)
        if extra:
            text += "\n\n" + lines(extra)
        alerts.note(region.pk, f"{label}: the plan went out", text, dedupe=f"pt-sent:{region.pk}:{month}", link=link)
        return 1
    text = (
        f"{len(made.created)} program(s) made, {len(filled.placed)} people drafted, "
        f"{len(filled.short)} required seat(s) nobody could fill. Nobody has been told yet."
    )
    if extra:
        text += "\n\n" + lines(extra)
    alerts.note(region.pk, f"{label} is ready to send", text, dedupe=f"pt-ready:{region.pk}:{month}", link=link)
    return 0


def run_for_region(region, today=None):
    """The daily step for one region with planning on. Returns {"made", "opened", "built", "sent"}."""
    from . import calendar

    today = today or timezone.localdate()
    done = {"made": 0, "opened": 0, "built": 0, "sent": 0}
    this = first_of(today)
    nxt, after = add_months(this, 1), add_months(this, 2)
    calendar.refresh_if_stale(today)
    for month in (nxt, after):  # the dates appear two months ahead
        make_day = key_days(region, month)[0]
        plan = plan_of(region, month)
        if today >= make_day and not (plan and (plan.made_at or plan.built_at)):
            make(region, month, today)
            done["made"] += 1

    never_built(region, this)
    _, open_day, _, _ = key_days(region, nxt)
    plan = plan_of(region, nxt)
    if today < open_day or (plan and plan.sent_at):
        return done
    if not (plan and (plan.opened_at or plan.built_at)):
        open_month(region, nxt, today)
        done["opened"] = 1
        short_week(region, nxt, today)
    day = build_on(region, nxt)
    reminder = remind_on(region, nxt)
    if reminder is not None and reminder <= today < day and (opened_on(region, nxt) or today) < today:
        remind(region, nxt, today)
    built = built_on(region, nxt)
    if today < day or (built is not None and built >= day):
        return done
    done["built"] = 1
    done["sent"] = build_and_tell(region, nxt, today)
    return done


def never_built(region, month):
    """A month the plan started (dates made or opt-out week opened) but never built —
    the daily run was down past its build day. Tell the coordinator once."""
    plan = plan_of(region, month)
    if not plan or plan.built_at or plan.sent_at or not (plan.made_at or plan.opened_at):
        return 0
    label = f"{month:%B %Y}"
    return alerts.note(
        region.pk,
        f"{label} was never built",
        f"The part-time plan for {label} was started but never built, so nobody has been "
        "put on its dates. Open the part-time plan and press Build, then Send — or fill "
        "the month by hand.",
        dedupe=f"pt-never-built:{region.pk}:{month}",
        link=channels.site_url(f"/pt/{month:%Y-%m}/?region={region.pk}"),
    )


def short_week(region, month, today):
    """The opt-out week opened late — the switch was turned on late, or the run was down.
    Tell the coordinator how many days part-timers really had."""
    days = (build_on(region, month) - today).days
    if days >= 7:
        return 0
    label = f"{month:%B %Y}"
    had = "no time at all" if days <= 0 else f"only {days} day{'s' if days != 1 else ''}"
    return alerts.note(
        region.pk,
        f"{label}: a short opt-out week",
        f"The opt-out week for {label} opened late, so part-timers had {had} to mark what "
        "they can't do before the build. Check the drafts with them before you Send.",
        dedupe=f"pt-short-week:{region.pk}:{month}",
        link=channels.site_url(f"/pt/{month:%Y-%m}/?region={region.pk}"),
    )
