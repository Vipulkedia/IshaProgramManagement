"""The days teachers tell us about, kept as ranges and handled as days.

People pick days — a weekend here, a fortnight there, three scattered Sundays — and the
calendar on their page is a grid of days. The database keeps ranges, because a month
away is one row, not thirty. These helpers turn one into the other, so the page can say
"these are your days" and the store can stay tidy however they were picked.

Two kinds, one shape:

- **away** (:class:`~core.models.BlackoutDate`) — days somebody *cannot* teach. How
  full-time teachers tell us, since they are free unless they say otherwise.
- **free** (:class:`~core.models.AvailableDate`) — days somebody *can* teach. How
  part-time teachers tell us, since they are busy unless they say otherwise.
"""

from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from .models import AvailableDate, BlackoutDate, Teacher

AWAY = "away"
FREE = "free"
MODELS = {AWAY: BlackoutDate, FREE: AvailableDate}

# How far ahead somebody may mark days. Further than this is guessing.
HORIZON_DAYS = 400


def kind_for(teacher):
    """Which way round this teacher tells us about their time."""
    return FREE if teacher.commitment == Teacher.Commitment.PART_TIME else AWAY


def days_in(start, end):
    day = start
    while day <= end:
        yield day
        day += timedelta(days=1)


def to_ranges(days):
    """Sorted, merged (start, end) pairs covering exactly ``days``."""
    ranges = []
    for day in sorted(set(days)):
        if ranges and day == ranges[-1][1] + timedelta(days=1):
            ranges[-1] = (ranges[-1][0], day)
        else:
            ranges.append((day, day))
    return ranges


def upcoming(teacher, kind, today=None):
    """This teacher's rows of one kind that have not finished yet."""
    today = today or timezone.localdate()
    return MODELS[kind].objects.filter(teacher=teacher, end_date__gte=today)


def marked_days(teacher, kind, today=None):
    """Every day from today on that the teacher has marked, as a set of dates."""
    today = today or timezone.localdate()
    days = set()
    for row in upcoming(teacher, kind, today):
        days.update(d for d in days_in(max(row.start_date, today), row.end_date))
    return days


@transaction.atomic
def replace(teacher, kind, days, today=None, note=""):
    """Make ``days`` the teacher's marked days from today onwards, whatever they were.

    The calendar on the page sends the whole picture each time, so adding, moving and
    removing days are all the same operation. Days before today are history and left
    exactly as they were; a range that started in the past keeps its past part.
    """
    today = today or timezone.localdate()
    model = MODELS[kind]
    last = today + timedelta(days=HORIZON_DAYS)
    days = {d for d in days if today <= d <= last}

    for row in upcoming(teacher, kind, today):
        if row.start_date < today:
            row.end_date = today - timedelta(days=1)
            row.save(update_fields=["end_date"])
        else:
            row.delete()

    rows = [
        model(teacher=teacher, start_date=start, end_date=end, note=note)
        for start, end in to_ranges(days)
    ]
    model.objects.bulk_create(rows)
    return rows


def replace_window(teacher, kind, days, until, today=None):
    """:func:`replace`, for a calendar showing only today to ``until``.

    Days marked beyond what the calendar showed — a range typed for next summer, an
    ``/away`` sent to the bot — are kept, since the person never saw them to unmark.
    """
    today = today or timezone.localdate()
    beyond = {d for d in marked_days(teacher, kind, today) if d > until}
    shown = {d for d in days if today <= d <= until}
    return replace(teacher, kind, beyond | shown, today=today)


def add_range(teacher, kind, start, end, today=None, note=""):
    """Add a from–to range on top of what is already marked."""
    days = marked_days(teacher, kind, today) | set(days_in(start, end))
    return replace(teacher, kind, days, today=today, note=note)


def remove_range(teacher, kind, start, end, today=None):
    """Take a from–to range off what is marked."""
    days = marked_days(teacher, kind, today) - set(days_in(start, end))
    return replace(teacher, kind, days, today=today)


def covers(teacher, start, end):
    """Whether the teacher's free days cover every day from ``start`` to ``end``."""
    wanted = set(days_in(start, end))
    for row in AvailableDate.objects.filter(
        teacher=teacher, start_date__lte=end, end_date__gte=start
    ):
        wanted -= set(days_in(row.start_date, row.end_date))
        if not wanted:
            return True
    return not wanted


def has_given_free_dates(teacher, today=None):
    today = today or timezone.localdate()
    return AvailableDate.objects.filter(teacher=teacher, end_date__gte=today).exists()
