"""A program's history: who changed what about it, and when.

Seat changes — placed, asked, accepted, pulled out — have always been written to the
program's history (:class:`~core.models.StaffingEvent`). This module adds the changes to
the program itself: cancelled, brought back, dates moved, venue changed, details edited,
status set by hand. They go into the same history, so the program page tells one story.

The way to use it is to take :func:`snapshot` before a change and call
:func:`record_changes` after it. Only what actually changed is written, in words a
coordinator can read: "Dates: 03 Jan to 05 Jan 2027 → 10 Jan to 12 Jan 2027".

Settings — reminder days, invitation timings, part-time targets — are recorded too, one
:class:`~core.models.SettingChange` per value, by :func:`record_setting`.
"""

from django.utils import timezone

from . import access
from .models import Program, SettingChange, StaffingEvent

Kind = StaffingEvent.Kind


def when(start, end):
    if start == end:
        return start.strftime("%d %b %Y")
    return f"{start:%d %b} to {end:%d %b %Y}"


def day(value):
    return value.strftime("%d %b %Y") if value else "none"


# What a person would call each fact, and how to read it off the program. Dates and the
# venue get history lines of their own; everything else is listed together as "details".
DETAILS = [
    ("centre", "Centre", lambda p: str(p.centre) if p.centre_id else "none"),
    ("language", "Language", lambda p: str(p.language) if p.language_id else "none"),
    ("expected_participants", "Expected participants", lambda p: str(p.expected_participants or "none")),
    ("enrolment_meeting_date", "Enrolment meeting", lambda p: day(p.enrolment_meeting_date)),
    ("support_email", "Support email", lambda p: p.support_email or "none"),
    ("event_link", "Web link", lambda p: p.event_link or "none"),
    ("asaan_status", "Asaan", lambda p: p.get_asaan_status_display()),
    ("weblisted", "Weblisted", lambda p: "yes" if p.weblisted_at else "no"),
    (
        "coordinators",
        "Program coordinators",
        lambda p: ", ".join(
            sorted(row.person.full_name for row in p.coordinators.select_related("person"))
        )
        or "none",
    ),
    (
        "times",
        "Session times",
        lambda p: "; ".join(
            f"{s.start_time:%H:%M}-{s.end_time:%H:%M}" if s.start_time and s.end_time else "-"
            for s in p.sessions.order_by("session_date")
        ),
    ),
]
# Long or private values: say that they changed, not what they say.
WITHOUT_VALUES = {"times", "notes"}


def snapshot(program):
    """The facts about a program that a history line can describe."""
    if program is None or program.pk is None:
        return None
    program = Program.objects.select_related("centre", "venue", "language").get(pk=program.pk)
    facts = {
        "dates": when(program.start_date, program.end_date),
        "venue": program.venue.name if program.venue_id else "none",
        "status": program.get_status_display(),
        "notes": program.notes,
    }
    for key, _label, read in DETAILS:
        facts[key] = read(program)
    return facts


def actor(user):
    """``(person, words)`` for whoever is signed in. ``words`` names a back-office user
    with no person on file, so the line still says who it was."""
    person = access.person_for(user) if user is not None else None
    if person is None and user is not None and getattr(user, "is_authenticated", False):
        return None, user.get_username()
    return person, ""


def log(program, kind, note="", user=None, by=None, teacher=None):
    """Write one line of the program's history."""
    person, name = actor(user) if by is None else (by, "")
    if name:
        note = f"{note} (by {name})" if note else f"by {name}"
    return StaffingEvent.objects.create(
        program=program, kind=kind, note=(note or "")[:300], by=person, teacher=teacher
    )


def record_changes(program, before, user=None, by=None):
    """Write what changed since ``before`` (a :func:`snapshot`). Returns the lines written.

    The status is left out: the system moves it by itself all the time, and a status set
    by hand is recorded by :func:`record_status`.
    """
    if before is None:
        return []
    after = snapshot(program)
    written = []
    if before["dates"] != after["dates"]:
        written.append(log(program, Kind.DATES, f"{before['dates']} → {after['dates']}", user, by))
    if before["venue"] != after["venue"]:
        written.append(log(program, Kind.VENUE, f"{before['venue']} → {after['venue']}", user, by))
    parts = []
    for key, label, _read in DETAILS + [("notes", "Notes", None)]:
        if before[key] == after[key]:
            continue
        parts.append(f"{label} changed" if key in WITHOUT_VALUES else f"{label}: {before[key]} → {after[key]}")
    if parts:
        written.append(log(program, Kind.DETAILS, "; ".join(parts), user, by))
    return written


def record_status(program, before_label, user=None):
    """A person set the status by hand, in the back office."""
    return log(program, Kind.STATUS, f"{before_label} → {program.get_status_display()}", user)


def record_setting(key, old, new, region=None, user=None):
    """One setting changed. Nothing is written when the value is the same."""
    if (old or "") == (new or ""):
        return None
    person, name = actor(user)
    return SettingChange.objects.create(
        key=key,
        region=region,
        old_value=(old or "")[:250],
        new_value=(new or "")[:250],
        by=person,
        by_name=name,
        at=timezone.now(),
    )
