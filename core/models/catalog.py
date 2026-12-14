"""The program catalog: categories, types, and their default teacher slots."""

from django.db import models


class ProgramCategory(models.Model):
    """IE, HY, Sadhana Support, Adv Pgm, Devi, Nurturing, Outreach, Training, Events."""

    code = models.SlugField(max_length=40, unique=True)
    name = models.CharField(max_length=100)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "program categories"

    def __str__(self):
        return self.name


class ProgramType(models.Model):
    """A named offering in the catalog — IEW - Hindi, Surya Kriya, Monthly Satsang, ..."""

    category = models.ForeignKey(
        ProgramCategory, on_delete=models.PROTECT, related_name="program_types"
    )
    name = models.CharField(max_length=150, unique=True)
    typical_duration_days = models.PositiveSmallIntegerField(default=1)
    default_language = models.ForeignKey(
        "core.Language",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="default_for_types",
        help_text="Pre-selected when scheduling. Leave empty if this type runs in several languages.",
    )
    required_facilities = models.ManyToManyField(
        "core.Facility", blank=True, related_name="required_by"
    )
    mapping_note = models.CharField(
        max_length=200,
        blank=True,
        help_text=(
            "What the region's mapping sheet says about who may conduct this, kept "
            "word for word. Only for the cases the slot template cannot express on "
            "its own — 'Conducted by Sadhguru', or a mix of trainings across slots."
        ),
    )
    review_pending = models.BooleanField(
        default=False,
        verbose_name="To be reviewed (TBR)",
        help_text=(
            "The regional coordinator has still to confirm which training this "
            "program needs. Until they do, the slots carry no requirement, so every "
            "teacher shows as eligible."
        ),
    )
    cr_can_edit_timings = models.BooleanField(
        default=False,
        verbose_name="Centre representative may change session timings",
        help_text=(
            "Tick for programs whose times genuinely vary by centre — most Hatha Yoga. "
            "Otherwise the timings below are used as they are, and only an admin changes them."
        ),
    )
    class CountsTowards(models.TextChoices):
        IN_PERSON = "in_person", "In-person target"
        ONLINE = "online", "Online target"
        NONE = "none", "Neither"

    counts_towards = models.CharField(
        max_length=20,
        choices=CountsTowards.choices,
        default=CountsTowards.IN_PERSON,
        help_text=(
            "Which of a part-time Ishanga's yearly targets a program of this type counts "
            "towards. A run at the Online centre always counts as online."
        ),
    )
    class FeedbackForm(models.TextChoices):
        SATSANG = "satsang", "The Satsang form"
        NOTE = "note", "One box: share your experience"
        NONE = "none", "No feedback"

    feedback_form = models.CharField(
        max_length=20,
        choices=FeedbackForm.choices,
        default=FeedbackForm.NONE,
        help_text=(
            "What the Conducting and Supporting Ishangas are asked to fill in after a "
            "program of this type."
        ),
    )
    setup_day_before = models.BooleanField(
        default=False,
        help_text=(
            "Satsang Ishangas on this program also do the setup the day before (Monthly "
            "Satsang). That day counts when checking clashes and days away, and their "
            "invitation says so."
        ),
    )
    review_type = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="reviewed_by",
        verbose_name="Comes with a review program",
        help_text=(
            "A short review program added automatically with every program of this type "
            "— the Shaktichalana Kriya Review on day 2 of an IE 4D. It moves and is "
            "cancelled with its program, and its Conducting seat goes to the program's "
            "Conducting teacher once they say yes."
        ),
    )
    review_day = models.PositiveSmallIntegerField(
        default=2,
        help_text="Which day of the program the review falls on. Day 1 is the first day.",
    )
    monitor_new_satsang = models.BooleanField(
        "Monitor a newly trained Satsang Ishanga",
        default=False,
        help_text=(
            "When a newly trained Satsang Ishanga conducts this program, a required "
            "Monitoring seat is added for an experienced Ishanga with Satsang or higher. "
            "Ticked for Monthly Satsang only (user, 2026-12-12). The setting "
            "'monitor-new-satsang' turns the rule off everywhere."
        ),
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["category__name", "name"]

    def __str__(self):
        return self.name


class SessionTemplate(models.Model):
    """Default start and end time for one day of this program type.

    Copied onto each day of a new Program. Day 1 is the first day; a program running
    longer than the days set here uses the last one for the rest, so a five-day program
    with the same hours every day needs only one row.
    """

    program_type = models.ForeignKey(
        ProgramType, on_delete=models.CASCADE, related_name="session_templates"
    )
    day_number = models.PositiveSmallIntegerField(default=1)
    start_time = models.TimeField()
    end_time = models.TimeField()

    class Meta:
        ordering = ["program_type", "day_number"]
        verbose_name = "default session timing"
        constraints = [
            models.UniqueConstraint(
                fields=["program_type", "day_number"], name="one_timing_per_day"
            )
        ]

    def __str__(self):
        return f"{self.program_type} day {self.day_number}: {self.start_time:%H:%M}–{self.end_time:%H:%M}"

    @classmethod
    def timing_for(cls, program_type, day_number):
        """The (start, end) for a day, or (None, None) if the type has no timings."""
        row = (
            cls.objects.filter(program_type=program_type, day_number__lte=day_number)
            .order_by("-day_number")
            .first()
        )
        return (row.start_time, row.end_time) if row else (None, None)


class JobKind(models.TextChoices):
    """The support jobs that belong to a program. Not programs of their own."""

    WHATSAPP_GROUP = "whatsapp_group", "40-day WhatsApp group"
    PRE_STEP7_GROUP = "pre_step7_group", "Pre-Step 7 WhatsApp group"
    PRE_STEP7_WEBINAR = "pre_step7_webinar", "Pre-Step 7 webinar"
    STEP7_PROCTORING = "step7_proctoring", "Step 7 proctoring callers"
    # Only part-timers trained as IEO POC (the training IEO_POC) (sheet, 14 Dec 2026).
    STEP7_POC = "step7_poc", "Step 7 proctoring POC"
    # On the last day of an IE 4D, IE 7D, Shoonya Intensive or Guru Pooja (14 Dec 2026).
    PRACTICE_CORRECTION = "practice_correction", "Practice correction support"


# Support jobs done in person, at the program's own place. Every other job is online.
IN_PERSON_JOBS = {JobKind.PRACTICE_CORRECTION}

# The WhatsApp groups: one person may be in a few at once (rule ``pt-groups-at-once``).
GROUP_JOBS = {JobKind.WHATSAPP_GROUP, JobKind.PRE_STEP7_GROUP}


class Pool(models.TextChoices):
    """Who a seat is meant for: which teachers its pick list shows first (14 Dec 2026).

    Full-timers conduct; part-timers do every support job. The one exception is an IE
    program's first Supporting seat, which is mostly a full-timer's. A coordinator can
    always show everybody and place somebody else. Left empty, the seat's role decides:
    Conducting is for anyone with the training, every other seat for part-timers.
    """

    ANYONE = "anyone", "Anyone with the training"
    FULL_TIME = "full_time", "Full-timers"
    PART_TIME = "part_time", "Part-timers"


def pool_for(pool, role):
    """The pool a seat is meant for: its own, or the one its role gives."""
    if pool:
        return pool
    return Pool.ANYONE if role == "conducting" else Pool.PART_TIME


class SupportJobTemplate(models.Model):
    """Which support jobs a program type gets, when, and how many Ishangas each needs.

    Copied onto each new program of the type. Dates are counted from the program's first
    or last day: the 40-day WhatsApp group starts the day after an IE ends (from "end",
    +1 day, 40 days). A job done on a few days only lists them in ``on_days``: the
    Pre-Step 7 group's Ishanga is needed 9, 4 and 1 days before an IEO (from "start",
    "-9,-4,-1"). Numbers from data/support-jobs.csv (14 Dec 2026).
    """

    class Anchor(models.TextChoices):
        START = "start", "The program's first day"
        END = "end", "The program's last day"

    program_type = models.ForeignKey(
        ProgramType, on_delete=models.CASCADE, related_name="job_templates"
    )
    kind = models.CharField(max_length=30, choices=JobKind.choices)
    anchor = models.CharField(max_length=10, choices=Anchor.choices, default=Anchor.END)
    offset_days = models.SmallIntegerField(
        default=1, help_text="Days after the anchor day it starts (negative for before)."
    )
    duration_days = models.PositiveSmallIntegerField(default=1)
    on_days = models.CharField(
        max_length=60,
        blank=True,
        help_text=(
            "Only for a job done on a few days, not every day: those days, counted from "
            "the anchor day, comma-separated (\"-9,-4,-1\"). Then it runs from the first "
            "to the last of them, and the starting day and length above are not used."
        ),
    )
    seats = models.PositiveSmallIntegerField(
        default=1, help_text="How many seats a new program gets. Change it on any one program."
    )
    opt_in = models.BooleanField(
        default=False,
        help_text=(
            "Part-timers see its empty seats on their calendar and take one themselves, "
            "first come first served. Unticked: the part-time monthly plan fills it."
        ),
    )
    role = models.CharField(max_length=20, default="supporting")
    required_training = models.ForeignKey(
        "core.Training", null=True, blank=True, on_delete=models.PROTECT, related_name="job_templates"
    )
    counts_towards = models.CharField(
        max_length=20,
        choices=ProgramType.CountsTowards.choices,
        blank=True,
        help_text=(
            "Which yearly target a seat on this job counts towards. Empty: as before — "
            "online, or as its program for in-person practice correction support. Step 7 "
            "proctoring and the Pre-Step 7 webinar count towards the yearly goal of 12 "
            "(decided 11 Dec 2026); the WhatsApp groups do not."
        ),
    )
    sort_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["program_type", "sort_order"]
        constraints = [
            models.UniqueConstraint(fields=["program_type", "kind"], name="one_job_template_per_kind")
        ]

    def __str__(self):
        return f"{self.program_type} — {self.get_kind_display()}"


class SlotTemplate(models.Model):
    """The default teacher slots copied onto each new Program of this type.

    Kept in step with :class:`~core.models.TeacherSlot.Role` by hand rather than shared,
    because the two modules would otherwise import each other. Adding a role means
    adding it in both places.
    """

    class Role(models.TextChoices):
        CONDUCTING = "conducting", "Conducting"
        SUPPORTING = "supporting", "Supporting"
        PRACTICE_CORRECTION = "practice_correction", "Practice correction"
        OBSERVING = "observing", "Observing"
        MONITORING = "monitoring", "Monitoring"

    program_type = models.ForeignKey(
        ProgramType, on_delete=models.CASCADE, related_name="slot_templates"
    )
    is_required = models.BooleanField(
        default=True, help_text="Untick for a seat that is welcome but never leaves a program short."
    )
    role = models.CharField(max_length=20, choices=Role.choices)
    required_training = models.ForeignKey(
        "core.Training", null=True, blank=True, on_delete=models.PROTECT, related_name="slot_templates"
    )
    pool = models.CharField(
        max_length=20, choices=Pool.choices, blank=True,
        help_text="Who the seat is meant for. Empty: Conducting for anyone, other seats for part-timers.",
    )
    opt_in = models.BooleanField(
        default=False, help_text="Part-timers take it themselves from their calendar, first come first served."
    )
    sort_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["program_type", "sort_order"]

    def __str__(self):
        return f"{self.program_type} — {self.get_role_display()}"
