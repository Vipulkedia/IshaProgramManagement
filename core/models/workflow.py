"""The invitation cycle: shortlist a teacher, invite one at a time, record the assignment."""

import secrets
from datetime import datetime, time, timedelta

from django.db import models
from django.utils import timezone


class ShortlistEntry(models.Model):
    """A ranked candidate for a slot.

    When an invitation is declined or expires, the system proposes the next entry and
    waits for a coordinator's click — teacher selection is sensitive, so nothing is
    ever invited automatically.
    """

    teacher_slot = models.ForeignKey(
        "core.TeacherSlot", on_delete=models.CASCADE, related_name="shortlist"
    )
    teacher = models.ForeignKey(
        "core.Teacher", on_delete=models.CASCADE, related_name="shortlistings"
    )
    rank = models.PositiveSmallIntegerField(default=1)
    added_by = models.ForeignKey(
        "core.Person", null=True, blank=True, on_delete=models.SET_NULL, related_name="shortlist_additions"
    )
    added_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["teacher_slot", "rank"]
        verbose_name_plural = "shortlist entries"
        constraints = [
            models.UniqueConstraint(
                fields=["teacher_slot", "teacher"], name="unique_shortlist_entry"
            )
        ]

    def __str__(self):
        return f"{self.teacher_slot} — #{self.rank} {self.teacher}"


class Invitation(models.Model):
    """A request to one teacher to fill one slot. At most one is open per slot.

    It starts as a **draft** when a coordinator places somebody on a program that has
    not been sent yet and is more than two weeks away: the teacher sees nothing until
    the coordinator presses Send. Otherwise it is sent the moment they are placed.
    """

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        PENDING = "pending", "Pending"
        ACCEPTED = "accepted", "Accepted"
        DECLINED = "declined", "Declined"
        EXPIRED = "expired", "Expired"
        WITHDRAWN = "withdrawn", "Withdrawn"

    class Channel(models.TextChoices):
        EMAIL = "email", "Email"
        TELEGRAM = "telegram", "Telegram"
        WHATSAPP = "whatsapp", "WhatsApp"
        WEB = "web", "Entered by a coordinator"
        PORTAL = "portal", "On their own page"
        PLAN = "plan", "Put on by the part-time plan (no reply needed)"

    teacher_slot = models.ForeignKey(
        "core.TeacherSlot", on_delete=models.CASCADE, related_name="invitations"
    )
    teacher = models.ForeignKey(
        "core.Teacher", on_delete=models.PROTECT, related_name="invitations"
    )
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    sent_at = models.DateTimeField(null=True, blank=True)
    deadline_at = models.DateTimeField(null=True, blank=True)
    responded_at = models.DateTimeField(null=True, blank=True)
    response_channel = models.CharField(max_length=20, choices=Channel.choices, blank=True)
    token = models.CharField(
        max_length=64, blank=True, help_text="Signs the accept/decline link so teachers need no login."
    )
    reason = models.CharField(
        max_length=300, blank=True, help_text="Why they declined, in their words."
    )
    override_reason = models.CharField(
        max_length=300,
        blank=True,
        help_text="Why the coordinator placed them although they had marked the day away.",
    )
    placed_by = models.ForeignKey(
        "core.Person",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="placements",
    )
    created_at = models.DateTimeField(default=timezone.now)

    # The part-time plan (core/autoplan). A planned request lives for months: it is
    # answered by the confirm-by date (three weeks before), is reminded on its own
    # weeks, and is never closed by the clock — a silent person stays on and the
    # program is flagged "at risk" for the coordinator instead.
    auto_planned = models.BooleanField(
        default=False, help_text="Made by the part-time plan rather than by hand."
    )
    why = models.CharField(
        max_length=200,
        blank=True,
        help_text="Why the plan chose them, for the coordinator: 'furthest behind, not at Dwarka since August'.",
    )
    at_risk_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text="Still unanswered at the confirm-by date. A Yes clears it; a No works like any No.",
    )
    # The quarter plan (core/quarterplan.py): every request in one teacher's quarter is
    # sent as one message, and answered on one page. Each is still its own invitation.
    bundle = models.ForeignKey(
        "core.QuarterBundle",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="invitations",
        help_text="Sent with the rest of this teacher's quarter, in one message.",
    )

    class Meta:
        ordering = ["-sent_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["teacher_slot"],
                condition=models.Q(status__in=["draft", "pending"]),
                name="one_open_invitation_per_slot",
            )
        ]

    def __str__(self):
        return f"{self.teacher} for {self.teacher_slot} ({self.get_status_display()})"

    def save(self, *args, **kwargs):
        if not self.token:
            self.token = secrets.token_urlsafe(32)
        return super().save(*args, **kwargs)

    @staticmethod
    def compute_deadline(program_start_date, sent_at=None, response_days=7, min_lead_days=2):
        """Seven days to respond, but never later than two days before the program starts.

        A last-minute ask — inside those two days, as an emergency replacement is — would
        otherwise be expired the moment it went out. So it always gets at least twelve
        hours, but never past the end of the program's first day.
        """
        sent_at = sent_at or timezone.now()
        cutoff = datetime.combine(program_start_date - timedelta(days=min_lead_days), time.min)
        first_day_ends = datetime.combine(program_start_date, time.max)
        if timezone.is_aware(sent_at):
            cutoff = timezone.make_aware(cutoff)
            first_day_ends = timezone.make_aware(first_day_ends)
        deadline = min(sent_at + timedelta(days=response_days), cutoff)
        floor = min(sent_at + timedelta(hours=12), first_day_ends)
        return max(deadline, floor)

    @property
    def program(self):
        return self.teacher_slot.program

    @property
    def is_open(self):
        """Whether a reply would still be acted on.

        Checked before every accept and decline, because a teacher can hold a stale
        email or an old Telegram message for weeks. Answering a closed invitation
        must tell them so, never quietly create a second assignment.
        """
        return self.status == self.Status.PENDING

    def accept(self, channel=Channel.EMAIL):
        """Record acceptance and create the Assignment."""
        self.status = self.Status.ACCEPTED
        self.responded_at = timezone.now()
        self.response_channel = channel
        self.save(update_fields=["status", "responded_at", "response_channel"])
        return Assignment.objects.create(
            teacher_slot=self.teacher_slot, teacher=self.teacher, invitation=self
        )

    @property
    def is_draft(self):
        return self.status == self.Status.DRAFT

    def decline(self, channel=Channel.EMAIL, reason=""):
        self.status = self.Status.DECLINED
        self.responded_at = timezone.now()
        self.response_channel = channel
        self.reason = (reason or "").strip()[:300]
        self.save(update_fields=["status", "responded_at", "response_channel", "reason"])

    def expire(self):
        self.status = self.Status.EXPIRED
        self.responded_at = None
        self.save(update_fields=["status", "responded_at"])

    def withdraw(self):
        self.status = self.Status.WITHDRAWN
        self.save(update_fields=["status"])

    def next_shortlist_candidate(self):
        """The next candidate to propose — proposed to a human, never auto-invited."""
        invited = self.teacher_slot.invitations.values_list("teacher_id", flat=True)
        return (
            self.teacher_slot.shortlist.exclude(teacher_id__in=invited)
            .order_by("rank")
            .first()
        )


class Assignment(models.Model):
    """A confirmed teacher on a slot. Withdrawal reopens the slot for the shortlist cycle."""

    class WithdrawnBy(models.TextChoices):
        TEACHER = "teacher", "The teacher pulled out"
        COORDINATOR = "coordinator", "A coordinator removed them"
        SYSTEM = "system", "The system (cancelled or dates changed)"

    teacher_slot = models.ForeignKey(
        "core.TeacherSlot", on_delete=models.CASCADE, related_name="assignments"
    )
    teacher = models.ForeignKey(
        "core.Teacher", on_delete=models.PROTECT, related_name="assignments"
    )
    invitation = models.ForeignKey(
        Invitation, null=True, blank=True, on_delete=models.SET_NULL, related_name="assignments"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    withdrawn_at = models.DateTimeField(null=True, blank=True)
    picked_by_teacher = models.BooleanField(
        default=False,
        help_text=(
            "The teacher took this from the Sadhana Support open call themselves. The one "
            "way somebody is assigned without a coordinator choosing them."
        ),
    )

    # When a program's dates move after a teacher has said yes, they are asked again.
    reconfirm_requested_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text="Set when the program's dates changed and this teacher was asked to re-confirm.",
    )
    reconfirm_token = models.CharField(max_length=64, blank=True, db_index=True)

    withdrawal_reason = models.CharField(max_length=300, blank=True)
    withdrawn_by = models.CharField(max_length=20, choices=WithdrawnBy.choices, blank=True)
    did_not_attend = models.BooleanField(
        default=False,
        help_text="Marked after the program by staff. It then stops counting towards their targets.",
    )
    is_emergency = models.BooleanField(
        default=False,
        help_text=(
            "They pulled out within a week of the program. Stays on the staffing "
            "coordinator's Today list until the place is filled or they are kept."
        ),
    )

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["teacher_slot"],
                condition=models.Q(withdrawn_at__isnull=True),
                name="one_active_assignment_per_slot",
            )
        ]

    def __str__(self):
        return f"{self.teacher} — {self.teacher_slot}"

    @property
    def awaiting_reconfirm(self):
        return self.reconfirm_requested_at is not None and self.withdrawn_at is None

    def ask_to_reconfirm(self):
        self.reconfirm_requested_at = timezone.now()
        self.reconfirm_token = secrets.token_urlsafe(32)
        self.save(update_fields=["reconfirm_requested_at", "reconfirm_token"])

    def reconfirm(self):
        """They can still do it, on the new dates."""
        self.reconfirm_requested_at = None
        self.reconfirm_token = ""
        self.save(update_fields=["reconfirm_requested_at", "reconfirm_token"])

    def withdraw(self, reason="", by="", emergency=False):
        """They step away. The slot opens again for the shortlist cycle."""
        self.withdrawn_at = timezone.now()
        self.reconfirm_requested_at = None
        self.reconfirm_token = ""
        self.withdrawal_reason = (reason or "").strip()[:300]
        self.withdrawn_by = by
        self.is_emergency = emergency
        self.save(
            update_fields=[
                "withdrawn_at",
                "reconfirm_requested_at",
                "reconfirm_token",
                "withdrawal_reason",
                "withdrawn_by",
                "is_emergency",
            ]
        )


class QuarterBundle(models.Model):
    """One full-time teacher's quarter, sent as one message (14 Dec 2026).

    The quarter plan drafts a quarter's seats at once; Send turns each teacher's drafts
    into requests together and sends them one message — "Your April–June plan: two
    programs" — with one link. On that page they say yes to all, or go through them one
    by one. The requests never run out: still unanswered after a week, the coordinators
    are told once, for the whole bundle.
    """

    teacher = models.ForeignKey("core.Teacher", on_delete=models.CASCADE, related_name="quarter_bundles")
    region = models.ForeignKey("core.Region", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    first = models.DateField(help_text="The first day of the quarter: 1 April, 1 July, 1 October or 1 January.")
    token = models.CharField(max_length=64, unique=True, editable=False)
    sent_at = models.DateTimeField(default=timezone.now)
    sent_by = models.ForeignKey("core.Person", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    at_risk_at = models.DateTimeField(null=True, blank=True, help_text="When the coordinators were told it has gone unanswered.")
    part_time = models.BooleanField(
        default=False,
        help_text="A part-timer's month from the part-time plan (14 Dec 2026): ``first`` is the month. Put straight on, no reply needed.",
    )

    class Meta:
        ordering = ["-sent_at"]

    def __str__(self):
        return f"{self.teacher}: quarter from {self.first:%b %Y}"

    def save(self, *args, **kwargs):
        if not self.token:
            self.token = secrets.token_urlsafe(32)
        super().save(*args, **kwargs)

    @property
    def open_invitations(self):
        return self.invitations.filter(status=Invitation.Status.PENDING)


class ProgramOptOut(models.Model):
    """A teacher saying, ahead of any asking, "I can't do this program" (13 Dec 2026).

    Made from their calendar page, where every teacher sees the programs they could take
    in the next three months. It does not mean they were on it: it tells the planners
    to leave them off. The part-time plan and the suggested drafts never pick them; a
    coordinator placing by hand sees the reason and must give one of their own. Taken
    back by the teacher with Undo. An opt-out from a program covers the review that
    comes with it (an IE 4D's SCK Review).
    """

    teacher = models.ForeignKey("core.Teacher", on_delete=models.CASCADE, related_name="opt_outs")
    program = models.ForeignKey("core.Program", on_delete=models.CASCADE, related_name="opt_outs")
    reason = models.CharField(max_length=300)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["program__start_date"]
        constraints = [
            models.UniqueConstraint(fields=["teacher", "program"], name="one_opt_out_per_program")
        ]

    def __str__(self):
        return f"{self.teacher} can't do {self.program}"


class StaffingEvent(models.Model):
    """One thing that happened to a seat or to the program: placed, accepted, pulled out,
    cancelled, dates moved, venue changed…

    The program page's History. Who did it and why matter as much as what: a removal or
    an override always carries the coordinator's reason, a decline the teacher's, and a
    change to the program says what it was before and after (see ``core/history.py``).
    """

    class Kind(models.TextChoices):
        DRAFTED = "drafted", "Placed as a draft"
        ASKED = "asked", "Asked"
        SENT = "sent", "Draft sent"
        DRAFT_REMOVED = "draft_removed", "Draft taken off"
        ACCEPTED = "accepted", "Accepted"
        DECLINED = "declined", "Declined"
        EXPIRED = "expired", "No reply in time"
        WITHDRAWN = "withdrawn", "Request taken back"
        PULLED_OUT = "pulled_out", "Pulled out"
        EMERGENCY = "emergency", "Pulled out — emergency"
        REMOVED = "removed", "Removed by a coordinator"
        KEPT = "kept", "Kept after all"
        OVERRIDDEN = "overridden", "Placed although away"
        BACK_ON = "back_on", "Asked again — program back on"
        AT_RISK = "at_risk", "No answer by the answer-by date — at risk"
        MOVED = "moved", "Moved to another centre at their request"
        OPTED_OUT = "opted_out", "Said they can't do this one"
        OPT_OUT_UNDONE = "opt_out_undone", "Took back \"can't do this one\""
        # Changes to the program itself, not to one seat. ``teacher`` is empty on these.
        CANCELLED = "cancelled", "Program cancelled"
        RESTORED = "restored", "Program brought back"
        DATES = "dates", "Dates changed"
        VENUE = "venue", "Venue changed"
        DETAILS = "details", "Details changed"
        STATUS = "status", "Status set by hand"
        CLOSED = "closed", "Marked completed"

    program = models.ForeignKey(
        "core.Program", on_delete=models.CASCADE, related_name="staffing_events"
    )
    teacher_slot = models.ForeignKey(
        "core.TeacherSlot", null=True, blank=True, on_delete=models.SET_NULL, related_name="events"
    )
    teacher = models.ForeignKey(
        "core.Teacher", null=True, blank=True, on_delete=models.SET_NULL, related_name="staffing_events"
    )
    kind = models.CharField(max_length=20, choices=Kind.choices)
    note = models.CharField(max_length=300, blank=True)
    by = models.ForeignKey(
        "core.Person", null=True, blank=True, on_delete=models.SET_NULL, related_name="staffing_actions"
    )
    at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-at", "-pk"]

    def __str__(self):
        return f"{self.get_kind_display()}: {self.teacher} on {self.program}"
