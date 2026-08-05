"""The program catalog: categories, types, and their default teacher slots."""

from django.db import models


class ProgramCategory(models.Model):
    """IE, HY, Sadhana Support, Adv Pgm, Devi, Nurturing, Outreach, Training, Events, Holiday."""

    code = models.SlugField(max_length=40, unique=True)
    name = models.CharField(max_length=100)
    uses_ishanga_wording = models.BooleanField(
        default=False,
        verbose_name="Address teachers as Ishangas",
        help_text=(
            "On for anything in an IE or Shoonya lineage. It changes only what messages "
            "say — 'Conducting Ishanga' rather than 'Conducting teacher'. The roster holds "
            "Hatha Yoga teachers too, so the stored word stays 'teacher' either way."
        ),
    )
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
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["category__name", "name"]

    def __str__(self):
        return self.name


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

    program_type = models.ForeignKey(
        ProgramType, on_delete=models.CASCADE, related_name="slot_templates"
    )
    role = models.CharField(max_length=20, choices=Role.choices)
    required_training = models.ForeignKey(
        "core.Training", null=True, blank=True, on_delete=models.PROTECT, related_name="slot_templates"
    )
    sort_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["program_type", "sort_order"]

    def __str__(self):
        return f"{self.program_type} — {self.get_role_display()}"
