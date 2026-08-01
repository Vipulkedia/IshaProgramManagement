"""Outbound messages and tunable settings.

Every message is a row here before it is sent, so the table doubles as the queue and
the audit log. Channel is deliberately a plain field: swapping WhatsApp for Telegram
must not touch anything outside the sending layer.
"""

from django.db import models


class Notification(models.Model):
    class Kind(models.TextChoices):
        INVITATION = "invitation", "Invitation"
        NUDGE = "nudge", "Invitation nudge"
        PROGRAM_REMINDER = "program_reminder", "Program reminder"
        WEBLISTED = "weblisted", "Weblisted"
        STAGE_DUE = "stage_due", "Stage due"
        PROPOSAL = "proposal", "Next candidate proposed"

    class Channel(models.TextChoices):
        EMAIL = "email", "Email"
        WHATSAPP = "whatsapp", "WhatsApp"

    class Status(models.TextChoices):
        SCHEDULED = "scheduled", "Scheduled"
        SENT = "sent", "Sent"
        FAILED = "failed", "Failed"
        CANCELLED = "cancelled", "Cancelled"

    person = models.ForeignKey(
        "core.Person", on_delete=models.CASCADE, related_name="notifications"
    )
    kind = models.CharField(max_length=30, choices=Kind.choices)
    channel = models.CharField(max_length=20, choices=Channel.choices, default=Channel.EMAIL)
    program = models.ForeignKey(
        "core.Program", null=True, blank=True, on_delete=models.CASCADE, related_name="notifications"
    )
    invitation = models.ForeignKey(
        "core.Invitation", null=True, blank=True, on_delete=models.CASCADE, related_name="notifications"
    )
    subject = models.CharField(max_length=250, blank=True)
    body = models.TextField(blank=True)
    scheduled_for = models.DateTimeField()
    sent_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.SCHEDULED)
    error = models.TextField(blank=True)

    class Meta:
        ordering = ["scheduled_for"]
        indexes = [models.Index(fields=["status", "scheduled_for"])]

    def __str__(self):
        return f"{self.get_kind_display()} to {self.person} ({self.get_status_display()})"


class Setting(models.Model):
    """Tunable values — reminder offsets, nudge days — so changes need no developer."""

    key = models.SlugField(max_length=60, unique=True)
    value = models.CharField(max_length=250)
    description = models.CharField(max_length=250, blank=True)

    class Meta:
        ordering = ["key"]

    def __str__(self):
        return f"{self.key} = {self.value}"

    @classmethod
    def get(cls, key, default=None):
        row = cls.objects.filter(key=key).first()
        return row.value if row else default

    @classmethod
    def get_int_list(cls, key, default=None):
        raw = cls.get(key)
        if not raw:
            return default or []
        return [int(part.strip()) for part in raw.split(",") if part.strip()]
