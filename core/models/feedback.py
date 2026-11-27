"""Feedback after a program: what each Conducting and Supporting Ishanga shares.

The questions themselves live in ``core/feedback.py`` — they are the region's Google
Form, copied once, and change rarely. This row holds one person's answers, and what
the nurturing coordinator did about them.
"""

import secrets

from django.db import models
from django.utils import timezone


class Feedback(models.Model):
    """One Ishanga's feedback on one program they were on.

    The row is made when the feedback falls due — the day after the program — so it
    carries the link they are sent before anything is filled in. ``submitted_at`` empty
    means it is still missing.
    """

    assignment = models.OneToOneField(
        "core.Assignment", on_delete=models.CASCADE, related_name="feedback"
    )
    token = models.CharField(
        max_length=64, unique=True, help_text="Signs the link to the form, so no sign-in is needed."
    )
    answers = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    submitted_at = models.DateTimeField(null=True, blank=True)
    edited_at = models.DateTimeField(null=True, blank=True)

    first_seen_at = models.DateTimeField(
        null=True, blank=True, help_text="When a nurturing coordinator first opened it."
    )
    flag_note = models.CharField(max_length=500, blank=True)
    flagged_by = models.ForeignKey(
        "core.Person", null=True, blank=True, on_delete=models.SET_NULL, related_name="feedback_flags"
    )
    flagged_at = models.DateTimeField(null=True, blank=True)
    review_note = models.CharField(
        max_length=500, blank=True, help_text="What was done about it."
    )
    reviewed_by = models.ForeignKey(
        "core.Person", null=True, blank=True, on_delete=models.SET_NULL, related_name="feedback_reviews"
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name_plural = "feedback"

    def __str__(self):
        return f"Feedback from {self.assignment.teacher} on {self.assignment.teacher_slot.program}"

    def save(self, *args, **kwargs):
        if not self.token:
            self.token = secrets.token_urlsafe(32)
        return super().save(*args, **kwargs)

    @property
    def is_shared(self):
        return self.submitted_at is not None

    @property
    def is_reviewed(self):
        return self.reviewed_at is not None

    @property
    def is_flagged(self):
        return bool(self.flagged_at) and not self.is_reviewed
