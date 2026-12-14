"""The program brief, and each person's place on it.

The region's schedule email goes to everyone with a part to play — the conducting and
supporting Ishangas, the practice correction Ishangas, the program coordinators, the
centre's coordinator — and asks them all to *reply all*. The confirmations matter, but
the mutual awareness matters more: an Ishanga learning from the thread that the second
Ishanga has not answered yet is the whole point of the exercise.

Chat cannot do reply-all, and should not try — nine people answering nine people is nine
notifications each, and the region would mute it within a week. What chat can do that
email cannot is *change a message after it has been sent*. So the brief is not a thread
but a card: one copy in each person's chat, every copy showing the same roster, all of
them edited in place the moment anybody answers. Nobody's phone buzzes for somebody
else's confirmation; the picture is simply correct whenever they look at it.

One row here is one person's place on one program's brief — the label they appear under,
where their copy of the card lives so it can be kept current, and what they have said.
"""

import secrets

from django.db import models
from django.utils import timezone


class BriefRecipient(models.Model):
    """One person on one program's brief: their line, their copy, their answer."""

    class Standing(models.TextChoices):
        AWAITING = "awaiting", "Yet to confirm"
        CONFIRMED = "confirmed", "Confirmed"
        PROBLEM = "problem", "Has raised a problem"

    class Channel(models.TextChoices):
        EMAIL = "email", "Email"
        TELEGRAM = "telegram", "Telegram"
        WHATSAPP = "whatsapp", "WhatsApp"
        WEB = "web", "Entered by a coordinator"

    program = models.ForeignKey(
        "core.Program", on_delete=models.CASCADE, related_name="brief_recipients"
    )
    person = models.ForeignKey(
        "core.Person", on_delete=models.CASCADE, related_name="brief_lines"
    )
    role_label = models.CharField(
        max_length=60,
        help_text="How this person appears on the card — 'Conducting Ishanga', 'Program coordinator'.",
    )
    sort_order = models.PositiveSmallIntegerField(
        default=0, help_text="The order the region reads the roster in, teachers before coordinators."
    )

    standing = models.CharField(
        max_length=20, choices=Standing.choices, default=Standing.AWAITING
    )
    responded_at = models.DateTimeField(null=True, blank=True)
    response_channel = models.CharField(max_length=20, choices=Channel.choices, blank=True)
    note = models.CharField(
        max_length=200, blank=True, help_text="What they said when they raised a problem."
    )

    # Where this person's copy of the card is, so it can be kept current. Blank when the
    # brief reached them by email, which has no such thing as an editable message.
    copy_channel = models.CharField(max_length=20, choices=Channel.choices, blank=True)
    copy_address = models.CharField(max_length=64, blank=True)
    copy_reference = models.CharField(
        max_length=64,
        blank=True,
        help_text="The provider's id for the sent message — a Telegram message_id.",
    )
    copy_fingerprint = models.CharField(
        max_length=64,
        blank=True,
        help_text=(
            "Digest of the text this copy is currently showing. Rewriting a message with "
            "the text it already has is an error at Telegram, not a no-op, so the refresh "
            "compares before it edits."
        ),
    )
    circulated_at = models.DateTimeField(null=True, blank=True)
    tries = models.PositiveSmallIntegerField(
        default=0,
        help_text="How many times sending the brief to this person broke. After six the regular run stops and the admins are told.",
    )
    tried_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text=(
            "When the brief was last sent to this person, whether or not it arrived. Set "
            "but with no circulated date means it failed, and the regular run tries again. "
            "Empty means nobody has tried: somebody added after the brief went out waits "
            "for a coordinator to circulate again."
        ),
    )

    token = models.CharField(
        max_length=64,
        blank=True,
        db_index=True,
        help_text="Signs the confirm link, so people answering by email need no login.",
    )

    class Meta:
        ordering = ["program", "sort_order", "pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["program", "person"], name="one_brief_line_per_person"
            )
        ]

    def __str__(self):
        return f"{self.person} — {self.role_label} on {self.program} ({self.get_standing_display()})"

    def save(self, *args, **kwargs):
        if not self.token:
            self.token = secrets.token_urlsafe(32)
        return super().save(*args, **kwargs)

    @property
    def is_answered(self):
        return self.standing != self.Standing.AWAITING

    @property
    def has_live_copy(self):
        """Whether there is a sent message that can still be brought up to date."""
        return bool(self.copy_channel and self.copy_address and self.copy_reference)

    def answer(self, standing, channel, note=""):
        """Record what this person said. Returns whether anything actually changed.

        Answers may be revised — somebody who confirmed in May and is hospitalised in
        July needs a way to say so, and the card carries the buttons for as long as the
        program is ahead of us. Re-pressing the same button is a true no-op, down to the
        timestamp: the roster shows when it last moved, and a second press moving that
        clock would rewrite the card in ten chats to report that nothing had happened.
        """
        if self.standing == standing and self.note == (note or ""):
            return False
        self.standing = standing
        self.note = note or ""
        self.responded_at = timezone.now()
        self.response_channel = channel
        self.save(update_fields=["standing", "note", "responded_at", "response_channel"])
        return True

    def record_copy(self, channel, address, reference, fingerprint):
        self.copy_channel = channel
        self.copy_address = str(address)
        self.copy_reference = str(reference or "")
        self.copy_fingerprint = fingerprint
        self.circulated_at = timezone.now()
        self.save(
            update_fields=[
                "copy_channel",
                "copy_address",
                "copy_reference",
                "copy_fingerprint",
                "circulated_at",
            ]
        )

    def forget_copy(self, why=""):
        """Stop trying to keep a copy current — it was deleted, or the person left.

        The row stays: their standing is still part of the roster everyone else reads.
        """
        self.copy_reference = ""
        self.copy_fingerprint = ""
        self.save(update_fields=["copy_reference", "copy_fingerprint"])
