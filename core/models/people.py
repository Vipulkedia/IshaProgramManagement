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

    - ``ladder``    the progression SPS -> Satsang -> IE Completion -> IE 4D -> IE 7D.
                    Cascades: holding a rung implies every lower rung, so an Ishanga
                    recorded only as IE 7D is also qualified for IE 4D, IE Completion,
                    Satsang and SPS work. The region's own wording (Final mappings,
                    "Note for AI"): "IE 7D teachers are eligible to teach all programs
                    starting SPS to IE 7D, but a Satsang trained teacher can only
                    conduct programs that require Satsang or SPS."

                    Every IE format sits on this progression. There is no separate
                    badge for IEO or IEW: online and weekend are ways of running the
                    completion program, conducted by anyone from IE Completion up, and
                    IE 8D (Student) is conducted by IE 7D teachers.
    - ``addon``     Guru Pooja, Shoonya Intensive. Open only from IE Completion upwards,
                    which is what ``prerequisite`` records. Checked exactly.
    - ``hy``        Hatha Yoga certification. Binary and standalone; a person may hold
                    it alongside any ladder rung.
    - ``standalone``a qualification with no progression of its own — Devi Sevaka.
                    Checked exactly, like ``hy``, but kept apart so Hatha Yoga stays
                    the one thing the HY rules mean.
    """

    class Kind(models.TextChoices):
        LADDER = "ladder", "Progression rung"
        ADDON = "addon", "Add-on"
        HY = "hy", "Hatha Yoga certification"
        STANDALONE = "standalone", "Standalone qualification"

    code = models.SlugField(max_length=40, unique=True)
    name = models.CharField(max_length=100)
    description = models.CharField(
        max_length=250,
        blank=True,
        help_text=(
            "What the short name stands for and what the qualification lets somebody "
            "do. The region works in initials — SPS, IEC, HYT — and a volunteer meeting "
            "them for the first time has nowhere else to look."
        ),
    )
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

    class Commitment(models.TextChoices):
        FULL_TIME = "full_time", "Full time"
        PART_TIME = "part_time", "Part time"

    person = models.OneToOneField(
        Person, primary_key=True, on_delete=models.CASCADE, related_name="teacher"
    )
    commitment = models.CharField(
        max_length=20,
        choices=Commitment.choices,
        default=Commitment.PART_TIME,
        help_text=(
            "Full-time teachers are with the Foundation full time and move between "
            "regions as they are needed, so their base is the region they are serving "
            "now rather than any one centre."
        ),
    )
    current_city = models.CharField(
        max_length=100,
        blank=True,
        help_text="Where the teacher actually lives right now, in their own words.",
    )
    home_centre = models.ForeignKey(
        "core.Centre",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="home_teachers",
        help_text=(
            "The centre nearest their current city, within about 100 km. Left empty "
            "when no centre is that close — teachers travel, so this only decides who "
            "is suggested first, never who is allowed."
        ),
    )
    serving_region = models.ForeignKey(
        "core.Region",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="serving_teachers",
        help_text=(
            "The region this teacher is available to right now. Shortlists for a "
            "program draw from this region, so a full-time teacher posted elsewhere "
            "does not clutter the suggestions."
        ),
    )
    trainings = models.ManyToManyField(
        Training, through="TeacherTraining", related_name="teachers"
    )
    languages = models.ManyToManyField(Language, related_name="teachers")
    additional_centres = models.ManyToManyField(
        "core.Centre",
        blank=True,
        related_name="extra_teachers",
        help_text=(
            "Other centres in their region they are happy to go to. Like the home "
            "centre, this only decides who is suggested first."
        ),
    )
    experienced_override = models.BooleanField(
        "marked experienced",
        default=False,
        help_text=(
            "Ends 'newly trained' for a Satsang Ishanga: no more monitor on their "
            "Monthly Satsangs, and they may monitor others. Set by the Ishanga nurturing "
            "coordinator."
        ),
    )
    # For the part-time plan (docs/part-time-ishanga/13-auto-scheduling-plan.md).
    free_on_weekdays = models.BooleanField(
        default=False,
        help_text=(
            "Free on weekdays — not in a full-time job, or otherwise free. They come first "
            "for an Ekadashi on a weekday, and are kept back on weekends."
        ),
    )
    can_do_ekadashi = models.BooleanField(
        "can do Ekadashi",
        default=False,
        help_text=(
            "For an SPS Ishanga: chosen by the PT scheduling coordinator to lead Ekadashi "
            "Sadhana. Satsang Ishangas and higher can always be given Ekadashi."
        ),
    )

    class IePreference(models.TextChoices):
        ALL_DAYS = "all", "All days"
        WEEKEND = "weekend", "Weekends only"
        SUNDAY = "sunday", "Sunday only (practice correction)"

    ie_preference = models.CharField(
        "IE program preference",
        max_length=10,
        choices=IePreference.choices,
        blank=True,
        help_text="Which days of an IE program they can support. Shown when placing them by hand.",
    )
    ready_to_conduct_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text=(
            "A newly trained Satsang Ishanga pressed 'I'm ready to conduct' after their "
            "support satsangs. From then on the plan gives them conducting first."
        ),
    )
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
    def base(self):
        """What to show as this teacher's base, in one line.

        A centre for anybody attached to one; otherwise the region they are serving,
        which is the only honest answer for a full-time teacher.
        """
        if self.home_centre_id:
            return str(self.home_centre)
        if self.serving_region_id:
            return f"{self.serving_region} (no fixed centre)"
        return "Not applicable"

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

    def is_newly_trained(self, on=None):
        """A Satsang Ishanga not yet marked experienced (user, 2026-12-12).

        Only Satsang has a newly trained stage. SPS, IE Completion, IE 4D, IE 7D, Hatha
        Yoga and the rest never do. There is no waiting time: a newly trained Satsang
        Ishanga may conduct, and when they conduct a Monthly Satsang an experienced
        Ishanga monitors them (see :mod:`core.monitoring`). They may not monitor others.
        It lasts until a coordinator presses Mark experienced, however long that takes.

        ``on`` is accepted for callers that pass a day; the answer does not depend on it.
        """
        if self.experienced_override:
            return False
        satsang = Training.objects.filter(code="SATSANG", kind=Training.Kind.LADDER).first()
        return satsang is not None and self.ladder_rank == satsang.rank

    def holds_rung(self, code):
        """Whether their progression reaches the rung with this code (SPS, SATSANG, …)."""
        rung = Training.objects.filter(code=code, kind=Training.Kind.LADDER).first()
        return rung is not None and self.qualifies_for(rung)


class TeacherNote(models.Model):
    """A coordinator's note about an Ishanga: a call, a conversation, a status change."""

    teacher = models.ForeignKey(Teacher, on_delete=models.CASCADE, related_name="care_notes")
    text = models.TextField()
    by = models.ForeignKey(
        Person, null=True, blank=True, on_delete=models.SET_NULL, related_name="notes_written"
    )
    at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-at", "-pk"]

    def __str__(self):
        return f"Note on {self.teacher} ({self.at:%d %b %Y})"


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
    """Days a teacher has said they *cannot* teach.

    How full-time teachers tell us about their time: they are free unless they say
    otherwise. Anyone can add these, from the portal or with ``/away`` on the bot, and
    coordinators are never offered somebody on a day they have blacked out.
    """

    teacher = models.ForeignKey(Teacher, on_delete=models.CASCADE, related_name="blackouts")
    start_date = models.DateField()
    end_date = models.DateField()
    note = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["start_date"]

    def __str__(self):
        return f"{self.teacher}: {self.start_date} to {self.end_date}"

    @property
    def day_count(self):
        return (self.end_date - self.start_date).days + 1

    def clean(self):
        if self.end_date < self.start_date:
            raise ValidationError({"end_date": "End date cannot precede the start date."})


class AvailableDate(models.Model):
    """Days a part-time teacher has said they *can* teach.

    The other way round from a blackout, because part-time teachers are busy unless they
    say otherwise. A program that falls inside these days is a good fit; one outside them
    is still offered, lower down, since people's plans change faster than their dates.
    """

    teacher = models.ForeignKey(Teacher, on_delete=models.CASCADE, related_name="available_dates")
    start_date = models.DateField()
    end_date = models.DateField()
    note = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["start_date"]

    def __str__(self):
        return f"{self.teacher}: free {self.start_date} to {self.end_date}"

    @property
    def day_count(self):
        return (self.end_date - self.start_date).days + 1

    def clean(self):
        if self.end_date < self.start_date:
            raise ValidationError({"end_date": "End date cannot precede the start date."})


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
