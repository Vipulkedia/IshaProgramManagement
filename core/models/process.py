"""Stage deadlines — the region's real backbone.

Milestones are counted backwards in weeks from a program's start date, and both the
lead time and the accountable owner differ by program category: IE and HY run a
ten-week cycle, Satsang and practice-correction programs a three-to-four week one.
"""

from datetime import timedelta

from django.db import models
from django.utils import timezone


class ProcessStage(models.Model):
    """Dates fixed, venue confirmation, teachers invited, teachers confirmed, weblisting."""

    code = models.SlugField(max_length=40, unique=True)
    name = models.CharField(max_length=100)
    sort_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["sort_order"]

    def __str__(self):
        return self.name


class StageDeadlineRule(models.Model):
    """How many weeks before the program a stage is due, per category."""

    program_category = models.ForeignKey(
        "core.ProgramCategory", on_delete=models.CASCADE, related_name="deadline_rules"
    )
    process_stage = models.ForeignKey(
        ProcessStage, on_delete=models.CASCADE, related_name="deadline_rules"
    )
    weeks_before = models.PositiveSmallIntegerField()

    class Meta:
        ordering = ["program_category", "process_stage"]
        constraints = [
            models.UniqueConstraint(
                fields=["program_category", "process_stage"], name="unique_deadline_rule"
            )
        ]

    def __str__(self):
        return f"{self.program_category} / {self.process_stage}: {self.weeks_before} weeks"


class StageOwner(models.Model):
    """Who is accountable for a stage in a category, in one region or all of them.

    Alerts route here, not to everyone.
    """

    program_category = models.ForeignKey(
        "core.ProgramCategory", on_delete=models.CASCADE, related_name="stage_owners"
    )
    process_stage = models.ForeignKey(
        ProcessStage, on_delete=models.CASCADE, related_name="owners"
    )
    region = models.ForeignKey(
        "core.Region",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="stage_owners",
        help_text="The region whose programs they own this stage for. Empty means every region.",
    )
    person = models.ForeignKey(
        "core.Person", on_delete=models.CASCADE, related_name="owned_stages"
    )

    class Meta:
        ordering = ["program_category", "process_stage"]
        constraints = [
            models.UniqueConstraint(
                fields=["program_category", "process_stage", "region", "person"],
                name="unique_stage_owner",
            )
        ]

    def __str__(self):
        return f"{self.person} owns {self.process_stage} for {self.program_category}"


class ProgramStageStatus(models.Model):
    """Per-program milestone tracking. The dashboard is a query over this table."""

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        DONE = "done", "Done"
        NA = "na", "Not applicable"

    program = models.ForeignKey(
        "core.Program", on_delete=models.CASCADE, related_name="stage_statuses"
    )
    process_stage = models.ForeignKey(
        ProcessStage, on_delete=models.PROTECT, related_name="program_statuses"
    )
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    due_date = models.DateField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    completed_by = models.ForeignKey(
        "core.Person", null=True, blank=True, on_delete=models.SET_NULL, related_name="completed_stages"
    )
    completed_automatically = models.BooleanField(
        default=False,
        help_text=(
            "Ticked by the system because what it stands for became true — a venue was "
            "added, every slot was filled. The system may untick these if that stops "
            "being true. A tick a person made is never undone automatically."
        ),
    )

    class Meta:
        ordering = ["program", "process_stage__sort_order"]
        verbose_name_plural = "program stage statuses"
        constraints = [
            models.UniqueConstraint(
                fields=["program", "process_stage"], name="unique_program_stage"
            )
        ]

    def __str__(self):
        return f"{self.program} — {self.process_stage} ({self.get_status_display()})"

    @property
    def is_overdue(self):
        return (
            self.status == self.Status.PENDING
            and self.due_date is not None
            and self.due_date < timezone.localdate()
        )

    @property
    def owners(self):
        return StageOwner.objects.filter(
            program_category=self.program.program_type.category,
            process_stage=self.process_stage,
        )

    def mark_done(self, person=None):
        """Ticked by a person. It stays ticked until a person unticks it."""
        self.status = self.Status.DONE
        self.completed_at = timezone.now()
        self.completed_by = person
        self.completed_automatically = False
        self.save(
            update_fields=["status", "completed_at", "completed_by", "completed_automatically"]
        )

    def mark_pending(self):
        self.status = self.Status.PENDING
        self.completed_at = None
        self.completed_by = None
        self.completed_automatically = False
        self.save(
            update_fields=["status", "completed_at", "completed_by", "completed_automatically"]
        )


def create_stage_statuses(program):
    """Give a program one row per stage, with due dates from its category's rules.

    Ends by syncing, so a program added with its venue already chosen starts with the
    venue milestone ticked rather than waiting for something else to change.
    """
    from core import lifecycle

    created = []
    rules = StageDeadlineRule.objects.filter(
        program_category=program.program_type.category
    ).select_related("process_stage")
    for rule in rules:
        status, _ = ProgramStageStatus.objects.get_or_create(
            program=program,
            process_stage=rule.process_stage,
            defaults={"due_date": program.start_date - timedelta(weeks=rule.weeks_before)},
        )
        created.append(status)
    lifecycle.sync(program)
    return created


def refresh_stage_due_dates(program):
    """Re-point milestones at a start date that has moved. Returns how many changed.

    Only pending milestones move. A stage already marked done happened on the day it
    happened; rewriting its deadline would misrepresent the record, and the dashboard
    ignores completed stages anyway. Stages whose category has no rule are left alone
    rather than cleared, since someone may have set that date by hand.
    """
    weeks_by_stage = dict(
        StageDeadlineRule.objects.filter(
            program_category=program.program_type.category
        ).values_list("process_stage_id", "weeks_before")
    )
    changed = 0
    for status in program.stage_statuses.filter(status=ProgramStageStatus.Status.PENDING):
        weeks = weeks_by_stage.get(status.process_stage_id)
        if weeks is None:
            continue
        due = program.start_date - timedelta(weeks=weeks)
        if status.due_date != due:
            status.due_date = due
            status.save(update_fields=["due_date"])
            changed += 1
    return changed
