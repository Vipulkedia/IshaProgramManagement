"""People, the roles they hold, and the trainings that qualify them to teach."""

from django.core.exceptions import ValidationError
from django.db import models


class Person(models.Model):
    """One row per human. Every role points here, so contact details live in one place."""

    full_name = models.CharField(max_length=200)
    email = models.EmailField(blank=True)
    whatsapp_number = models.CharField(
        max_length=20, blank=True, help_text="E.164 format, e.g. +919876543210"
    )
    home_timezone = models.CharField(max_length=64, default="Asia/Kolkata")
    is_active = models.BooleanField(default=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["full_name"]
        verbose_name_plural = "people"

    def __str__(self):
        return self.full_name


class Language(models.Model):
    name = models.CharField(max_length=50, unique=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Training(models.Model):
    """A qualification a teacher holds.

    Four kinds, differing only in how eligibility is checked:

    - ``ladder``    the progression SPS -> Satsang -> IE. Cascades: holding a rung
                    implies every lower rung, so an Ishanga recorded only as an IE
                    Ishanga is also qualified for Satsang and SPS work.
    - ``ie_format`` which IE programs an IE Ishanga may conduct (IEC, 4D, 7D, ...).
                    "Completion only" is holding just IEC; "all formats" is holding
                    every one. Checked exactly, never cascaded.
    - ``addon``     Guru Pooja, Shoonya Intensive. Open only to IE Ishangas, which is
                    what ``prerequisite`` records. Checked exactly.
    - ``hy``        Hatha Yoga certification. Binary and standalone; a person may hold
                    it alongside any ladder rung.
    """

    class Kind(models.TextChoices):
        LADDER = "ladder", "Progression rung"
        IE_FORMAT = "ie_format", "IE format"
        ADDON = "addon", "Add-on"
        HY = "hy", "Hatha Yoga certification"

    code = models.SlugField(max_length=40, unique=True)
    name = models.CharField(max_length=100)
    kind = models.CharField(max_length=20, choices=Kind.choices)
    rank = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        help_text="Progression rungs only. Higher rank implies every lower rung.",
    )
    prerequisite = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="unlocks",
        help_text="Add-ons point at the rung that must be held first.",
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["kind", "rank", "name"]

    def __str__(self):
        return self.name

    def clean(self):
        if self.kind == self.Kind.LADDER and self.rank is None:
            raise ValidationError({"rank": "Progression rungs need a rank."})
        if self.kind != self.Kind.LADDER and self.rank is not None:
            raise ValidationError({"rank": "Only progression rungs carry a rank."})


class Teacher(models.Model):
    """Anyone who conducts Programs.

    Ishanga and Hatha Yoga Teacher are not columns here — an HYT is a teacher holding
    the HY training, an Ishanga one holding a progression rung. A person can be both.
    """

    person = models.OneToOneField(
        Person, primary_key=True, on_delete=models.CASCADE, related_name="teacher"
    )
    home_centre = models.ForeignKey(
        "core.Centre",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="home_teachers",
    )
    trainings = models.ManyToManyField(
        Training, through="TeacherTraining", related_name="teachers"
    )
    languages = models.ManyToManyField(Language, related_name="teachers")
    is_active = models.BooleanField(default=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["person__full_name"]

    def __str__(self):
        return str(self.person)

    @property
    def ladder_rank(self):
        """Highest progression rung held, or None."""
        return self.trainings.filter(kind=Training.Kind.LADDER).aggregate(
            top=models.Max("rank")
        )["top"]

    @property
    def is_hatha_yoga_teacher(self):
        return self.trainings.filter(kind=Training.Kind.HY).exists()

    @property
    def is_ishanga(self):
        return self.ladder_rank is not None

    def qualifies_for(self, training):
        """Whether this teacher may fill a slot requiring ``training``."""
        if training is None:
            return True
        if training.kind == Training.Kind.LADDER:
            rank = self.ladder_rank
            return rank is not None and rank >= (training.rank or 0)
        return self.trainings.filter(pk=training.pk).exists()

    def speaks(self, language):
        return self.languages.filter(pk=language.pk).exists()


class TeacherTraining(models.Model):
    teacher = models.ForeignKey(Teacher, on_delete=models.CASCADE, related_name="training_records")
    training = models.ForeignKey(Training, on_delete=models.PROTECT, related_name="holders")
    trained_on = models.DateField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["teacher", "training"], name="unique_teacher_training"
            )
        ]

    def __str__(self):
        return f"{self.teacher} — {self.training}"


class BlackoutDate(models.Model):
    """Dates a teacher has declared unavailable, independent of any Google Calendar."""

    teacher = models.ForeignKey(Teacher, on_delete=models.CASCADE, related_name="blackouts")
    start_date = models.DateField()
    end_date = models.DateField()
    note = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["start_date"]

    def __str__(self):
        return f"{self.teacher}: {self.start_date} to {self.end_date}"

    def clean(self):
        if self.end_date < self.start_date:
            raise ValidationError({"end_date": "End date cannot precede the start date."})


class RegionalCoordinator(models.Model):
    person = models.ForeignKey(Person, on_delete=models.CASCADE, related_name="regional_roles")
    region = models.ForeignKey(
        "core.Region", on_delete=models.CASCADE, related_name="coordinators"
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["person", "region"], name="unique_regional_coordinator")
        ]

    def __str__(self):
        return f"{self.person} — {self.region}"


class CentreCoordinator(models.Model):
    class Kind(models.TextChoices):
        REPRESENTATIVE = "representative", "Centre representative"
        LOGISTIC = "logistic", "Logistic contact"

    person = models.ForeignKey(Person, on_delete=models.CASCADE, related_name="centre_roles")
    centre = models.ForeignKey(
        "core.Centre", on_delete=models.CASCADE, related_name="coordinators"
    )
    kind = models.CharField(max_length=20, choices=Kind.choices, default=Kind.REPRESENTATIVE)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["person", "centre", "kind"], name="unique_centre_coordinator"
            )
        ]

    def __str__(self):
        return f"{self.person} — {self.centre} ({self.get_kind_display()})"


class Volunteer(models.Model):
    """Directory only. Who volunteers for which program is deliberately not tracked."""

    person = models.ForeignKey(Person, on_delete=models.CASCADE, related_name="volunteer_roles")
    centre = models.ForeignKey(
        "core.Centre", on_delete=models.CASCADE, related_name="volunteers"
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["person", "centre"], name="unique_volunteer")
        ]

    def __str__(self):
        return f"{self.person} — {self.centre}"


class CalendarConnection(models.Model):
    """Optional Google Calendar link. Absence means 'unknown', never 'unavailable'."""

    class Status(models.TextChoices):
        CONNECTED = "connected", "Connected"
        REVOKED = "revoked", "Revoked"
        ERROR = "error", "Error"

    teacher = models.OneToOneField(
        Teacher, on_delete=models.CASCADE, related_name="calendar_connection"
    )
    google_account_email = models.EmailField()
    refresh_token = models.TextField(blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.CONNECTED)
    connected_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.teacher} — {self.google_account_email}"
