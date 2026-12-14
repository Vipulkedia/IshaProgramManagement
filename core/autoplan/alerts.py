"""Reminders, the answer-by date, and what the PT scheduling coordinator is told.

The monthly cycle, for a date in April (section 3 of the plan):

- **5 and 4 weeks before** — a reminder to anyone who has not answered.
- **3 weeks before** — the answer-by date. Anyone still silent stays on the plan; the
  program is marked **at risk** and the coordinator is told, with replacements.
- **Any time** — a **No** tells the coordinator at once, with the best three to ask
  instead. A person decides; nobody is asked automatically.

Coordinator messages go to the region's PT scheduling coordinators and to the admins,
their backup, by email — where they can be kept and found again. Part-timers hear by
Telegram and email both, like any invitation.

A planned request is never closed by the clock (``core/notify.py`` leaves planned
requests alone): a late Yes still counts and clears the flag, a late No works like any No.
"""

import logging
from datetime import timedelta

from django.utils import timezone

from .. import access, channels, notify, quarterplan, wording
from ..models import Invitation, Notification, PlanMonth, PlanSeen, Region, StaffingEvent
from . import rules

logger = logging.getLogger(__name__)

TODAY_PATH = "/staffing/"


def confirm_by_day(day, region=None):
    return day - timedelta(weeks=rules.get("pt-confirm-weeks", region))


def confirm_by(day, region=None):
    """The answer-by moment for a date: the end of the day, three weeks before."""
    region_obj = region if isinstance(region, Region) else Region.objects.filter(pk=region).first()
    return notify.at_local_hour(confirm_by_day(day, region_obj), hour=23, region=region_obj) + timedelta(minutes=59)


def today_link():
    return channels.site_url(TODAY_PATH)


def replacement_lines(slot):
    from .picker import replacements

    rows = replacements(slot)
    if not rows:
        return "Nobody else fits the rules that day — a call round may be needed."
    return "\n".join(f"• {teacher.person.full_name}" + (f" — {why}" if why else "") for teacher, why in rows)


def phone_of(person):
    return person.whatsapp_number or person.email or "no number on file"


# ------------------------------------------------------------------ to part-timers


def queue_reminders(now=None):
    """Remind unanswered planned requests on the reminder weeks (5 and 4 before)."""
    now = now or timezone.now()
    today = timezone.localdate(now)
    window = notify.catch_up_window(today)
    queued = 0
    pending = Invitation.objects.filter(
        status=Invitation.Status.PENDING, auto_planned=True, sent_at__isnull=False
    ).select_related(
        "teacher__person",
        "teacher_slot__program__program_type",
        "teacher_slot__program__centre",
        "teacher_slot__program__venue",
        "teacher_slot__program__language",
        "teacher_slot__program__region",
    )
    for invitation in pending:
        program = invitation.teacher_slot.program
        marks = [weeks * 7 for weeks in rules.numbers("pt-reminder-weeks", program.region_id)]
        days_left = (program.start_date - today).days
        mark = notify.counting_down(days_left, marks, window)
        if mark is None:
            continue
        if (program.start_date - timezone.localdate(invitation.sent_at)).days <= mark:
            continue  # sent after that reminder's day: the request itself was the reminder
        if invitation.deadline_at and invitation.deadline_at <= now:
            continue
        if invitation.bundle_id and (today - timezone.localdate(invitation.sent_at)).days < quarterplan.answer_days(
            program.region_id
        ):
            continue  # sent in a quarter's message: its own nudges come first
        rows = notify.queue_everywhere(
            Notification.Kind.PT_REMINDER,
            invitation.teacher.person,
            **notify.worded("pt_reminder", notify.invitation_context(invitation)),
            scheduled_for=now,
            program=program,
            invitation=invitation,
            dedupe_key=f"pt-remind:{invitation.pk}:{mark}",
        )
        queued += bool(rows)
    return queued


def tell_teacher(person, program, answer, dedupe):
    """A part-timer's centre change came to something: tell them, both ways."""
    context = wording.context_for(program, person, answer=answer)
    return notify.queue_everywhere(
        Notification.Kind.PT_CENTRE_ANSWER,
        person,
        **notify.worded("pt_centre_answer", context),
        scheduled_for=timezone.now(),
        program=program,
        dedupe_key=dedupe,
    )


def ask_to_swap(request):
    """The other person in an approved swap: could you go there instead?"""
    other = request.swap_with
    program = other.teacher_slot.program
    person = other.teacher.person
    context = wording.context_for(
        program,
        person,
        asker=request.teacher.person.full_name,
        other_centre=request.invitation.teacher_slot.program.centre.name,
        role=other.teacher_slot.get_role_display().lower(),
    )
    return notify.queue_everywhere(
        Notification.Kind.PT_SWAP_ASK,
        person,
        **notify.worded("pt_swap_ask", context),
        scheduled_for=timezone.now(),
        program=program,
        dedupe_key=f"pt-swap:{request.pk}",
    )


# ------------------------------------------------------------------ to the coordinator


def tell_coordinators(region_id, kind, words, context_for_person, *, dedupe, program=None, invitation=None):
    queued = 0
    for person in access.pt_audience(region_id):
        context = context_for_person(person)
        row = notify.queue(
            kind,
            person,
            **notify.worded(words, context),
            scheduled_for=timezone.now(),
            program=program,
            invitation=invitation,
            dedupe_key=f"{dedupe}:{person.pk}",
            send_by=Notification.Channel.EMAIL,
        )
        queued += bool(row)
    return queued


def queue_said_no(invitation):
    """Somebody said No to a planned date: the coordinator hears at once, with three names."""
    slot = invitation.teacher_slot
    program = slot.program
    lines = replacement_lines(slot)
    from .. import inviting

    urgent = ""
    if inviting.is_emergency(program):
        urgent = f"This is an emergency: the program is {notify.starts_in(program)}."

    def context(person):
        return wording.context_for(
            program,
            person,
            teacher=invitation.teacher.person.full_name,
            role=slot.get_role_display().lower(),
            reason=invitation.reason or "none given",
            urgency=urgent,
            replacements=lines,
            link=today_link(),
        )

    return tell_coordinators(
        program.region_id, Notification.Kind.PT_SAID_NO, "pt_said_no", context,
        dedupe=f"pt-no:{invitation.pk}", program=program, invitation=invitation,
    )


def mark_at_risk(now=None):
    """Planned requests still unanswered at the answer-by date: flag them, tell the coordinator."""
    from ..inviting import log

    now = now or timezone.now()
    flagged = 0
    overdue = Invitation.objects.filter(
        status=Invitation.Status.PENDING,
        auto_planned=True,
        at_risk_at__isnull=True,
        deadline_at__isnull=False,
        deadline_at__lte=now,
    ).select_related("teacher__person", "teacher_slot__program__program_type", "teacher_slot__program__centre")
    for invitation in overdue:
        invitation.at_risk_at = now
        invitation.save(update_fields=["at_risk_at"])
        slot = invitation.teacher_slot
        program = slot.program
        log(program, StaffingEvent.Kind.AT_RISK, slot=slot, teacher=invitation.teacher)
        lines = replacement_lines(slot)

        def context(person, invitation=invitation, program=program, lines=lines):
            return wording.context_for(
                program,
                person,
                teacher=invitation.teacher.person.full_name,
                phone=phone_of(invitation.teacher.person),
                role=invitation.teacher_slot.get_role_display().lower(),
                replacements=lines,
                link=today_link(),
            )

        tell_coordinators(
            program.region_id, Notification.Kind.PT_AT_RISK, "pt_at_risk", context,
            dedupe=f"pt-risk:{invitation.pk}", program=program, invitation=invitation,
        )
        flagged += 1
    return flagged


def note(region_id, headline, text, *, dedupe, link=None, program=None):
    """A short message to the coordinator: a month ready, what went out, a deadline."""

    def context(person):
        return {
            "name": person.full_name,
            "headline": headline,
            "text": text,
            "link": link or today_link(),
            "team": Region.objects.get(pk=region_id).team_name if region_id else "",
        }

    return tell_coordinators(
        region_id, Notification.Kind.PT_COORDINATOR, "pt_coordinator", context, dedupe=dedupe, program=program
    )


def ready_deadlines(today=None):
    """Newly trained Ishangas whose time to press "I'm ready" ran out: tell the
    coordinator once, so they can call first (they are now given conducting)."""
    from . import people

    today = today or timezone.localdate()
    told = 0
    for region in Region.objects.filter(is_active=True):
        if not rules.get("pt-planning-on", region):
            continue  # nothing to warn about where the part-time plan is not running
        profiles = people.profiles(region, today, today, teachers=people.pool(region).filter(experienced_override=False))
        for profile in profiles.values():
            if not profile.ready_by_time:
                continue
            key = f"ready:{profile.teacher.pk}"
            if PlanSeen.objects.filter(key=key).exists():
                continue
            told += note(
                region.pk,
                f"{profile.name} is now treated as ready to conduct",
                f"{profile.name} finished their support satsangs and did not press “I'm ready to conduct” "
                f"within {rules.get('pt-ready-months', region)} months. The plan now gives them conducting first, "
                "with an experienced monitor. You may want to call them first.",
                dedupe=key,
            )
    return told


# ---------------------------------------------------------------------- the daily run


def run(today=None, now=None):
    """Everything the part-time plan does each day. Called from the notification sweep."""
    from . import cycle

    now = now or timezone.now()
    today = today or timezone.localdate(now)
    done = {"months made": 0, "months opened": 0, "months built": 0, "months sent": 0}
    for region in Region.objects.filter(is_active=True):
        if not rules.get("pt-planning-on", region):
            continue
        try:
            for key, n in cycle.run_for_region(region, today).items():
                done[f"months {key}"] += n
        except Exception:  # noqa: BLE001 — one region's trouble must not stop another's
            logger.exception("part-time plan: the daily step broke for %s", region)
            failed = done.setdefault("regions that broke (see the log)", 0)
            done["regions that broke (see the log)"] = failed + 1
    done["reminders"] = queue_reminders(now)
    done["at risk"] = mark_at_risk(now)
    done["ready-to-conduct deadlines"] = ready_deadlines(today)
    return done


def months_waiting(region_ids=None):
    """Built months with drafts nobody has sent yet."""
    rows = PlanMonth.objects.filter(built_at__isnull=False).select_related("region")
    if region_ids is not None:
        rows = rows.filter(region_id__in=region_ids)
    return rows
