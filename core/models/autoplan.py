"""Auto-scheduling part-time Ishangas: what the planner keeps besides programs and seats.

The plan itself lives in ordinary programs, seats and draft invitations, so the rest of
the app — the program page, Today, the brief, reminders — sees it with no special
cases. These few tables hold only what has nowhere else to go:

- :class:`CalendarDay` — Ekadashi dates and festivals, copied from two public calendars.
- :class:`PlanMonth` — which months of which region have been built, and sent.
- :class:`CentreChangeRequest` — "put me elsewhere this once", and what came of it.
- :class:`PlanSeen` — the coordinator's "seen" and "keep" marks that clear a Today row.

See docs/part-time-ishanga/13-auto-scheduling-plan.md.
"""

import secrets

from django.db import models
from django.utils import timezone


class CalendarDay(models.Model):
    """One entry from a public calendar: an Ekadashi, or a festival that may clash.

    Copied in by :func:`core.autoplan.calendar.refresh` and replaced wholesale on each
    refresh, so it never drifts from the source. ``end`` is the last day, inclusive.
    """

    class Source(models.TextChoices):
        ISHA = "isha", "Isha calendar"
        INDIA = "india", "Holidays in India (Google)"
        IYC = "iyc", "IYC events"

    source = models.CharField(max_length=10, choices=Source.choices)
    uid = models.CharField(max_length=200)
    name = models.CharField(max_length=250)
    start = models.DateField()
    end = models.DateField()
    is_ekadashi = models.BooleanField(default=False)

    class Meta:
        ordering = ["start", "name"]
        constraints = [
            models.UniqueConstraint(fields=["source", "uid", "start"], name="one_calendar_entry")
        ]
        indexes = [models.Index(fields=["start", "end"])]

    def __str__(self):
        return f"{self.name} ({self.start})"


class PlanMonth(models.Model):
    """One month of one region's part-time plan: when it was built, and when sent.

    Building makes the month's programs and drafts the people. Nobody hears anything
    until it is sent. Once sent, the plan stays put: building again only fills gaps.
    """

    region = models.ForeignKey("core.Region", on_delete=models.CASCADE, related_name="plan_months")
    month = models.DateField(help_text="The first day of the month.")
    built_at = models.DateTimeField(null=True, blank=True)
    built_by = models.ForeignKey(
        "core.Person", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    sent_at = models.DateTimeField(null=True, blank=True)
    sent_by = models.ForeignKey(
        "core.Person", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    held_back = models.TextField(
        blank=True,
        help_text="When sent automatically: the programs kept back for the coordinator, and why.",
    )
    made_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text="When the plan first made the month's programs, so they show on calendars (14 Dec 2026).",
    )
    opened_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text="When part-timers were asked to mark what they can't do this month: the opt-out week.",
    )
    made_keys = models.TextField(
        blank=True,
        help_text=(
            "Every program the plan made for this month, one per line (kind:centre, or "
            "kind:centre:date for Ekadashi). Building again never makes one of these a "
            "second time, so a satsang a coordinator moved or deleted stays that way."
        ),
    )
    hand_planned = models.CharField(
        max_length=40,
        blank=True,
        help_text=(
            "The kinds (satsang, pc) the month already had when it was first built — the "
            "region's own schedule. None of those are added: a centre without one that "
            "month is the region's choice. Other kinds, and Ekadashi, are still made."
        ),
    )

    class Meta:
        ordering = ["region__name", "month"]
        constraints = [
            models.UniqueConstraint(fields=["region", "month"], name="one_plan_per_region_month")
        ]

    def __str__(self):
        return f"{self.region} — {self.month:%B %Y}"


class CentreChangeRequest(models.Model):
    """A part-timer asks to be at another centre on one date. One-off: their home stays.

    The system tries a free seat, then a swap the coordinator approves and the other
    person agrees to; failing both, it says no at once and remembers, so next month's
    plan puts their home centre first.
    """

    class Status(models.TextChoices):
        MOVED = "moved", "Moved to a free seat"
        SWAP_PROPOSED = "swap_proposed", "Swap found — waiting for the coordinator"
        SWAP_ASKED = "swap_asked", "Swap approved — waiting for the other person"
        SWAPPED = "swapped", "Swapped"
        TURNED_DOWN = "turned_down", "Swap turned down by the coordinator"
        OTHER_SAID_NO = "other_said_no", "The other person said no"
        REFUSED = "refused", "No free seat or swap — said no at once"
        WITHDRAWN = "withdrawn", "No longer needed"

    OPEN = {Status.SWAP_PROPOSED, Status.SWAP_ASKED}

    teacher = models.ForeignKey("core.Teacher", on_delete=models.CASCADE, related_name="centre_requests")
    invitation = models.ForeignKey(
        "core.Invitation",
        on_delete=models.CASCADE,
        related_name="centre_requests",
        help_text="The seat they were given — asked, or already said yes to.",
    )
    wanted_centre = models.ForeignKey("core.Centre", on_delete=models.CASCADE, related_name="+")
    note = models.CharField(max_length=300, blank=True, help_text="Their reason, in their words.")
    status = models.CharField(max_length=20, choices=Status.choices)
    answer = models.CharField(max_length=300, blank=True, help_text="What the system told them.")
    swap_with = models.ForeignKey(
        "core.Invitation",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        help_text="For a swap: the other person's seat at the centre they asked for.",
    )
    token = models.CharField(max_length=64, blank=True, db_index=True, help_text="Signs the other person's Yes / No link.")
    created_at = models.DateTimeField(default=timezone.now)
    decided_at = models.DateTimeField(null=True, blank=True)
    decided_by = models.ForeignKey(
        "core.Person", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    class Meta:
        ordering = ["-created_at", "-pk"]

    def __str__(self):
        return f"{self.teacher} wants {self.wanted_centre} ({self.get_status_display()})"

    def save(self, *args, **kwargs):
        if not self.token:
            self.token = secrets.token_urlsafe(24)
        return super().save(*args, **kwargs)

    @property
    def program(self):
        return self.invitation.teacher_slot.program


class PlanSeen(models.Model):
    """A coordinator's mark that clears one Today row: "seen", or "keep this date".

    ``key`` says what it is about — ``festival:412`` for a program kept on its date,
    ``ready:88`` for a ready-to-conduct deadline, ``refused:15`` for a refused centre
    change, ``minimum:88:conduct:2027-03-01`` for a minimum at risk.
    """

    key = models.CharField(max_length=80, unique=True)
    by = models.ForeignKey("core.Person", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-at"]

    def __str__(self):
        return self.key
