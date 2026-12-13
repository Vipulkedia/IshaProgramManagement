"""The days teachers tell us they are away.

Every teacher, full time and part time, is free unless they say otherwise (part-time
teachers marked "days free" until 13 Dec 2026, and switched). They say so on their
calendar page — a from–to stretch, a reason from a short list (Silence, EoE, Training,
Others) and a comment — or with ``/away`` on the bot.

Each stretch is kept as it was given, with its own reason, rather than merged with its
neighbours: "Silence, 3–10 Jan" and "Training, 11–14 Jan" are two different things to
the coordinator reading them.
"""

from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from .models import BlackoutDate

# How far ahead somebody may mark days. Further than this is guessing.
HORIZON_DAYS = 400


def days_in(start, end):
    day = start
    while day <= end:
        yield day
        day += timedelta(days=1)


def upcoming(teacher, today=None):
    """This teacher's stretches away that have not finished yet."""
    today = today or timezone.localdate()
    return BlackoutDate.objects.filter(teacher=teacher, end_date__gte=today).order_by("start_date")


def marked_days(teacher, today=None):
    """{day: stretch} for every day from today on that the teacher is away."""
    today = today or timezone.localdate()
    days = {}
    for row in upcoming(teacher, today):
        for day in days_in(max(row.start_date, today), row.end_date):
            days.setdefault(day, row)
    return days


def check_reason(reason, reason_other):
    """Why this reason cannot be kept, or ""."""
    if reason not in BlackoutDate.Reason.values:
        return "Please choose a reason."
    if reason == BlackoutDate.Reason.OTHER and not (reason_other or "").strip():
        return "Please say what the other reason is."
    return ""


@transaction.atomic
def add_away(teacher, start, end, reason, reason_other="", comment="", today=None):
    """Keep one stretch away, from ``start`` to ``end``. Returns it.

    Days already past are left off: there is nothing to plan there. Raises ValueError
    with words for the teacher when something is missing.
    """
    today = today or timezone.localdate()
    end = end or start
    if start is None or end < start:
        raise ValueError("Please give a start date, and an end date on or after it.")
    if end < today:
        raise ValueError("Those dates are already past.")
    if end > today + timedelta(days=HORIZON_DAYS):
        raise ValueError("That is more than a year ahead. Please mark it nearer the time.")
    problem = check_reason(reason, reason_other)
    if problem:
        raise ValueError(problem)
    return BlackoutDate.objects.create(
        teacher=teacher,
        start_date=max(start, today),
        end_date=end,
        reason=reason,
        reason_other=(reason_other or "").strip()[:100] if reason == BlackoutDate.Reason.OTHER else "",
        note=(comment or "").strip()[:200],
    )


@transaction.atomic
def remove_away(teacher, pk, today=None):
    """Take one stretch back off. A stretch that began in the past keeps its past part."""
    today = today or timezone.localdate()
    row = BlackoutDate.objects.filter(teacher=teacher, pk=pk, end_date__gte=today).first()
    if row is None:
        raise ValueError("Those days are not marked any more.")
    if row.start_date < today:
        row.end_date = today - timedelta(days=1)
        row.save(update_fields=["end_date"])
    else:
        row.delete()
    return row
