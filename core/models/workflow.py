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
    """A request to one teacher to fill one slot. At most one is pending per slot."""

    class Status(models.TextChoices):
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

    class Meta:
        ordering = ["-sent_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["teacher_slot"],
                condition=models.Q(status="pending"),
                name="one_pending_invitation_per_slot",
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
        """Seven days to respond, but never later than two days before the program starts."""
        sent_at = sent_at or timezone.now()
        cutoff = datetime.combine(program_start_date - timedelta(days=min_lead_days), time.min)
        if timezone.is_aware(sent_at):
            cutoff = timezone.make_aware(cutoff)
        return min(sent_at + timedelta(days=response_days), cutoff)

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

    def decline(self, channel=Channel.EMAIL):
        self.status = self.Status.DECLINED
        self.responded_at = timezone.now()
        self.response_channel = channel
        self.save(update_fields=["status", "responded_at", "response_channel"])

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

    def withdraw(self):
        """They step away. The slot opens again for the shortlist cycle."""
        self.withdrawn_at = timezone.now()
        self.reconfirm_requested_at = None
        self.reconfirm_token = ""
        self.save(update_fields=["withdrawn_at", "reconfirm_requested_at", "reconfirm_token"])
