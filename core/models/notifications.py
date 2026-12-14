"""Outbound messages, the chat accounts they reach, and tunable settings.

Every message is a row here before it is sent, so the table doubles as the queue and
the audit log. Channel is deliberately a plain field and nothing outside
``core/channels/`` knows what a Telegram chat id is: swapping Telegram for WhatsApp
must not touch anything in the workflow logic (ADR-0002).
"""

import secrets
from datetime import timedelta

from django.db import models
from django.utils import timezone


class Notification(models.Model):
    class Kind(models.TextChoices):
        INVITATION = "invitation", "Invitation"
        NUDGE = "nudge", "Invitation nudge"
        PROGRAM_REMINDER = "program_reminder", "Program reminder"
        BRIEF = "brief", "Program brief"
        WEBLISTED = "weblisted", "Weblisted"
        STAGE_DUE = "stage_due", "Stage due"
        PROPOSAL = "proposal", "Next candidate proposed"
        CHAT_LINK = "chat_link", "Chat connection link"
        SIGN_IN = "sign_in", "Sign-in link"
        CANCELLED = "cancelled", "Program cancelled"
        VENUE_REMINDER = "venue_reminder", "Venue still needed"
        DATES_CHANGED = "dates_changed", "Dates changed"
        RECONFIRM = "reconfirm", "Please re-confirm new dates"
        OPEN_CALL = "open_call", "Sadhana Support open call"
        PICKED = "picked", "A teacher picked a date"
        NO_REPLY = "no_reply", "No reply yet"
        BY_HAND = "by_hand", "Message sent by hand"
        PULLED_OUT = "pulled_out", "A teacher pulled out"
        FEEDBACK = "feedback", "Feedback request"
        FEEDBACK_MISSING = "feedback_missing", "Feedback not shared"
        MONTHLY_SCHEDULE = "monthly_schedule", "Monthly schedule for a centre"
        SEND_FAILURES = "send_failures", "Messages that could not be sent"
        PT_REMINDER = "pt_reminder", "Part-time plan: please answer"
        PT_SAID_NO = "pt_said_no", "Part-time plan: somebody said no"
        PT_AT_RISK = "pt_at_risk", "Part-time plan: no answer by the deadline"
        PT_SWAP_ASK = "pt_swap_ask", "Part-time plan: can you swap centres?"
        PT_CENTRE_ANSWER = "pt_centre_answer", "Part-time plan: your centre change"
        PT_COORDINATOR = "pt_coordinator", "Part-time plan: for the coordinator"
        QUARTER_DATES = "quarter_dates", "Quarter plan: please mark your days away"
        QUARTER_PLAN = "quarter_plan", "Quarter plan: your programs"
        QUARTER_NUDGE = "quarter_nudge", "Quarter plan: please answer"
        QUARTER_AT_RISK = "quarter_at_risk", "Quarter plan: no answer yet"
        OPT_IN_TAKEN = "opt_in_taken", "A part-timer took a seat"
        OPT_IN_EMPTY = "opt_in_empty", "Opt-in seats still empty"
        GROUP_EMPTY = "group_empty", "WhatsApp group seats still empty"
        PT_MONTH_OPEN = "pt_month_open", "Part-time month: mark what you can't do"
        PT_MONTH_REMIND = "pt_month_remind", "Part-time month: last days to mark"
        PT_MONTH_DATES = "pt_month_dates", "Part-time month: your dates"

    class Channel(models.TextChoices):
        EMAIL = "email", "Email"
        TELEGRAM = "telegram", "Telegram"
        WHATSAPP = "whatsapp", "WhatsApp"

    class Status(models.TextChoices):
        SCHEDULED = "scheduled", "Scheduled"
        SENDING = "sending", "Sending"
        SENT = "sent", "Sent"
        FAILED = "failed", "Failed"
        CANCELLED = "cancelled", "Cancelled"
        SKIPPED = "skipped", "Skipped — no way to reach them"

    person = models.ForeignKey(
        "core.Person", on_delete=models.CASCADE, related_name="notifications"
    )
    kind = models.CharField(max_length=30, choices=Kind.choices)
    channel = models.CharField(max_length=20, choices=Channel.choices, default=Channel.EMAIL)
    send_by = models.CharField(
        max_length=20,
        choices=Channel.choices,
        blank=True,
        help_text=(
            "Empty: the first way that reaches the person. Set: this way only. "
            "Invitations go out once per channel, so a teacher sees them on Telegram "
            "and in their inbox; staffing alerts go by email, where they can be kept."
        ),
    )
    program = models.ForeignKey(
        "core.Program", null=True, blank=True, on_delete=models.CASCADE, related_name="notifications"
    )
    invitation = models.ForeignKey(
        "core.Invitation", null=True, blank=True, on_delete=models.CASCADE, related_name="notifications"
    )
    subject = models.CharField(max_length=250, blank=True)
    body = models.TextField(blank=True)
    chat_subject = models.CharField(
        max_length=250, blank=True, help_text="The Telegram version's heading, if it has its own."
    )
    chat_body = models.TextField(
        blank=True,
        help_text=(
            "The Telegram version, from the message's chat template. Empty means the "
            "email wording is used on every channel."
        ),
    )
    scheduled_for = models.DateTimeField()
    queued_at = models.DateTimeField(
        default=timezone.now, editable=False, help_text="When the system wrote this message."
    )
    sent_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.SCHEDULED)
    error = models.TextField(blank=True)
    attempts = models.PositiveSmallIntegerField(
        default=0, help_text="How many times sending broke. Tried again until it reaches six."
    )
    retry_at = models.DateTimeField(
        null=True, blank=True, help_text="After a send broke: not to be tried again before this."
    )
    last_tried_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text=(
            "When a run last took this message to send. A message left 'Sending' for half "
            "an hour was interrupted, and is picked up again."
        ),
    )
    dedupe_key = models.CharField(
        max_length=160,
        blank=True,
        help_text=(
            "Identifies what this message is *about* — 'the 7-day reminder to person 12 "
            "for program 340'. The queue is topped up by a cron that reruns constantly; "
            "this is what stops it queueing the same reminder every few minutes."
        ),
    )

    class Meta:
        ordering = ["scheduled_for"]
        indexes = [models.Index(fields=["status", "scheduled_for"])]
        constraints = [
            models.UniqueConstraint(
                fields=["dedupe_key"],
                condition=~models.Q(dedupe_key=""),
                name="unique_notification_purpose",
            )
        ]

    def __str__(self):
        return f"{self.get_kind_display()} to {self.person} ({self.get_status_display()})"

    @property
    def is_due(self):
        return self.status == self.Status.SCHEDULED and self.scheduled_for <= timezone.now()

    def claim(self, now=None):
        """Take this message to send it. False if another run already has it.

        One conditional UPDATE, so the database settles which of two overlapping runs
        gets it — on SQLite and Postgres alike, with no lock held while sending.
        """
        now = now or timezone.now()
        taken = type(self).objects.filter(pk=self.pk, status=self.Status.SCHEDULED).update(
            status=self.Status.SENDING, last_tried_at=now
        )
        if taken:
            self.status, self.last_tried_at = self.Status.SENDING, now
        return bool(taken)

    def mark_sent(self, channel):
        self.status = self.Status.SENT
        self.channel = channel
        self.sent_at = timezone.now()
        self.error = ""
        self.retry_at = None
        self.save(update_fields=["status", "channel", "sent_at", "error", "retry_at"])

    def mark_failed(self, error):
        self.status = self.Status.FAILED
        self.error = str(error)[:2000]
        self.retry_at = None
        self.save(update_fields=["status", "error", "retry_at", "attempts"])

    def try_again_at(self, when, error):
        """Sending broke; put it back in the queue, not to be tried before ``when``."""
        self.status = self.Status.SCHEDULED
        self.retry_at = when
        self.error = str(error)[:2000]
        self.save(update_fields=["status", "retry_at", "error", "attempts"])

    def call_off(self, reason):
        """Out of date by the time it came to be sent — kept in the log, never sent."""
        self.status = self.Status.CANCELLED
        self.error = reason
        self.save(update_fields=["status", "error"])

    def mark_skipped(self, reason):
        """No channel could take it — a teacher with neither email nor chat account.

        Distinct from failure on purpose: failure means something broke and is worth
        investigating, skipped means the person's contact details are incomplete and
        the fix is data entry, not debugging.
        """
        self.status = self.Status.SKIPPED
        self.error = reason
        self.save(update_fields=["status", "error"])


class ChatAccount(models.Model):
    """One person's account on one chat provider.

    A chat bot cannot message someone who has never messaged it, so this row exists
    in two states. It is created *unlinked* — a token and no address — and the person
    turns it into a linked account by opening the invitation link and pressing Start.
    Until then there is nothing to send to, which is why ``address`` may be blank.
    """

    class Provider(models.TextChoices):
        TELEGRAM = "telegram", "Telegram"
        WHATSAPP = "whatsapp", "WhatsApp"

    LINK_TOKEN_DAYS = 30

    person = models.ForeignKey(
        "core.Person", on_delete=models.CASCADE, related_name="chat_accounts"
    )
    provider = models.CharField(max_length=20, choices=Provider.choices, default=Provider.TELEGRAM)
    address = models.CharField(
        max_length=64,
        blank=True,
        help_text="The provider's own id for the conversation — a Telegram chat id.",
    )
    handle = models.CharField(
        max_length=100, blank=True, help_text="Display handle, for recognising the row in a list."
    )
    link_token = models.CharField(max_length=64, blank=True, db_index=True)
    link_token_created = models.DateTimeField(null=True, blank=True)
    linked_at = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(
        default=True, help_text="Cleared when the person blocks the bot or asks to stop."
    )

    class Meta:
        ordering = ["person__full_name", "provider"]
        constraints = [
            models.UniqueConstraint(
                fields=["person", "provider"], name="unique_chat_account_per_provider"
            ),
            models.UniqueConstraint(
                fields=["provider", "address"],
                condition=~models.Q(address=""),
                name="unique_chat_address",
            ),
        ]

    def __str__(self):
        state = self.address or "not yet connected"
        return f"{self.person} — {self.get_provider_display()} ({state})"

    @property
    def is_linked(self):
        return bool(self.address) and self.is_active

    @property
    def token_has_expired(self):
        if not self.link_token_created:
            return True
        return timezone.now() - self.link_token_created > timedelta(days=self.LINK_TOKEN_DAYS)

    def new_link_token(self):
        """Issue a fresh single-use token. Re-issuing invalidates the previous link."""
        self.link_token = secrets.token_urlsafe(24)
        self.link_token_created = timezone.now()
        self.save(update_fields=["link_token", "link_token_created"])
        return self.link_token

    def complete_link(self, address, handle=""):
        self.address = str(address)
        self.handle = handle or self.handle
        self.linked_at = timezone.now()
        self.is_active = True
        self.link_token = ""
        self.link_token_created = None
        self.save()

    def unlink(self):
        """Stop sending, but keep the row — re-linking later should recognise them."""
        self.is_active = False
        self.save(update_fields=["is_active"])


class MessageTemplate(models.Model):
    """The admin's own wording for one message on one channel.

    Absent means the built-in wording in ``core/wording.py`` is used. Deleting a row is
    how a message goes back to it.
    """

    kind = models.CharField(max_length=30)
    channel = models.CharField(
        max_length=10,
        choices=[("email", "Email"), ("chat", "Telegram (and WhatsApp, later)")],
    )
    subject = models.CharField(max_length=250, blank=True)
    body = models.TextField()
    is_active = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(
        "core.Person", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    class Meta:
        ordering = ["kind", "channel"]
        constraints = [
            models.UniqueConstraint(fields=["kind", "channel"], name="one_template_per_message_channel")
        ]

    def __str__(self):
        return f"{self.kind} ({self.get_channel_display()})"


class Setting(models.Model):
    """Tunable values — reminder offsets, nudge days — so changes need no developer.

    Each value can be set once for everybody and again for one region. A reader that
    knows the region asks with ``region=``; the region's own value wins, and a region
    that has set nothing follows the shared one.
    """

    key = models.SlugField(max_length=60, unique=True)
    value = models.CharField(max_length=250)
    description = models.CharField(max_length=250, blank=True)

    class Meta:
        ordering = ["key"]

    def __str__(self):
        return f"{self.key} = {self.value}"

    @classmethod
    def get(cls, key, default=None, region=None):
        region_id = getattr(region, "pk", region)
        if region_id:
            own = RegionSetting.objects.filter(region_id=region_id, key=key).first()
            if own is not None:
                return own.value
        row = cls.objects.filter(key=key).first()
        return row.value if row else default

    @classmethod
    def get_int(cls, key, default=0, region=None):
        raw = cls.get(key, region=region)
        try:
            return int(str(raw).strip())
        except (TypeError, ValueError):
            return default

    @classmethod
    def get_bool(cls, key, default=False, region=None):
        raw = cls.get(key, region=region)
        if raw is None or str(raw).strip() == "":
            return default
        return str(raw).strip().lower() in {"1", "yes", "true", "on"}

    @classmethod
    def put(cls, key, value, description="", region=None):
        """Write one setting, keeping its description unless a new one is given.

        With ``region``, write that region's own value instead of the shared one.
        """
        region_id = getattr(region, "pk", region)
        if region_id:
            row, _ = RegionSetting.objects.update_or_create(
                region_id=region_id, key=key, defaults={"value": str(value)}
            )
            return row
        row, _ = cls.objects.get_or_create(key=key, defaults={"value": str(value), "description": description})
        row.value = str(value)
        if description:
            row.description = description
        row.save()
        return row

    @classmethod
    def get_int_list(cls, key, default=None, region=None):
        raw = cls.get(key, region=region)
        if not raw:
            return default or []
        return [int(part.strip()) for part in raw.split(",") if part.strip()]


class DailyTally(models.Model):
    """A count kept per day: emails sent, and whether the scheduler ran.

    Emails are counted to stay under the mail account's daily limit. The scheduler's
    runs are counted so that, after it was down, it knows which days it missed and can
    send what they owed.
    """

    EMAILS = "emails"
    SWEEP = "sweep"

    what = models.CharField(max_length=20)
    day = models.DateField()
    count = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["-day", "what"]
        constraints = [models.UniqueConstraint(fields=["what", "day"], name="one_tally_per_day")]

    def __str__(self):
        return f"{self.what} on {self.day}: {self.count}"

    @classmethod
    def add(cls, what, day, n=1):
        row, _ = cls.objects.get_or_create(what=what, day=day)
        cls.objects.filter(pk=row.pk).update(count=models.F("count") + n)

    @classmethod
    def total(cls, what, day):
        return cls.objects.filter(what=what, day=day).values_list("count", flat=True).first() or 0

    @classmethod
    def last_day_before(cls, what, day):
        return (
            cls.objects.filter(what=what, day__lt=day).order_by("-day").values_list("day", flat=True).first()
        )


class HandMessage(models.Model):
    """A message coordinators pick and send to Ishangas they select — "Thank you for the year".

    Unlike the system's own messages, nothing sends these by itself. Written by an admin
    in the back office; ``{name}`` and ``{team}`` are filled in for each person.
    """

    name = models.CharField(max_length=100, help_text="What coordinators see when choosing it.")
    subject = models.CharField(max_length=250)
    body = models.TextField(help_text="Fill-in words: {name}, {team}.")
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class RegionSetting(models.Model):
    """One region's own value for a setting, overriding the shared one."""

    region = models.ForeignKey("core.Region", on_delete=models.CASCADE, related_name="settings")
    key = models.SlugField(max_length=60)
    value = models.CharField(max_length=250)

    class Meta:
        ordering = ["region__name", "key"]
        constraints = [
            models.UniqueConstraint(fields=["region", "key"], name="unique_setting_per_region")
        ]

    def __str__(self):
        return f"{self.region}: {self.key} = {self.value}"


class SettingChange(models.Model):
    """One setting changed: which, for whom, from what to what, by whom.

    Settings decide when reminders go and what each part-time Ishanga's targets are, so
    a change is worth being able to trace. Shown on the Settings page.
    """

    key = models.SlugField(max_length=60)
    region = models.ForeignKey(
        "core.Region",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="setting_changes",
        help_text="Empty for the shared value every region follows.",
    )
    old_value = models.CharField(max_length=250, blank=True)
    new_value = models.CharField(max_length=250, blank=True)
    by = models.ForeignKey(
        "core.Person", null=True, blank=True, on_delete=models.SET_NULL, related_name="setting_changes"
    )
    by_name = models.CharField(
        max_length=150, blank=True, help_text="The login's name, for a back-office user with no person on file."
    )
    at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-at", "-pk"]

    def __str__(self):
        where = self.region or "everyone"
        return f"{self.key} for {where}: {self.old_value or '—'} → {self.new_value or '—'}"

    @property
    def who(self):
        return self.by.full_name if self.by_id else self.by_name
