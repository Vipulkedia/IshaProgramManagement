"""Scheduled Programs, their days, their teacher slots, and their headcounts."""

from django.core.exceptions import ValidationError
from django.db import models


class Program(models.Model):
    """One scheduled run of a Program Type."""

    class Status(models.TextChoices):
        PLANNED = "planned", "Planned"
        VENUE_CONFIRMED = "venue_confirmed", "Venue confirmed"
        STAFFED = "staffed", "Staffed"
        WEBLISTED = "weblisted", "Weblisted"
        COMPLETED = "completed", "Completed"
        CANCELLED = "cancelled", "Cancelled"

    class AsaanStatus(models.TextChoices):
        SCHEDULED = "scheduled", "Scheduled"
        NOT_SCHEDULED = "not_scheduled", "Not scheduled"
        NA = "na", "Not applicable"

    program_type = models.ForeignKey(
        "core.ProgramType", on_delete=models.PROTECT, related_name="programs"
    )
    region = models.ForeignKey(
        "core.Region",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="programs",
        help_text=(
            "Which region is running this. Filled in from the centre when there is "
            "one; set by hand for programs with no centre — an online run, a "
            "region-wide day, or a mega program at Isha Yoga Center."
        ),
    )
    centre = models.ForeignKey(
        "core.Centre",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="programs",
        help_text="Empty for region-wide or online programs.",
    )
    venue = models.ForeignKey(
        "core.Venue",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="programs",
        help_text="Empty until the centre confirms a hall.",
    )
    language = models.ForeignKey(
        "core.Language", null=True, blank=True, on_delete=models.PROTECT, related_name="programs"
    )
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PLANNED)
    start_date = models.DateField()
    end_date = models.DateField()
    expected_participants = models.PositiveIntegerField(null=True, blank=True)
    event_link = models.URLField(blank=True, help_text="Public isha.co URL, set at weblisting.")
    asaan_status = models.CharField(
        max_length=20, choices=AsaanStatus.choices, default=AsaanStatus.NOT_SCHEDULED
    )
    foundation_event_id = models.CharField(max_length=30, blank=True)
    weblisted_at = models.DateTimeField(null=True, blank=True)
    enrolment_meeting_date = models.DateField(
        null=True,
        blank=True,
        help_text="When the centre meets its volunteers to plan enrolment for this program.",
    )
    support_email = models.EmailField(
        blank=True,
        help_text="The centre's email for participants' questions, printed on the brief.",
    )
    notes = models.TextField(blank=True)
    is_wave = models.BooleanField(
        "Wave",
        default=False,
        help_text=(
            "IE Completion only: a Wave run, shown as IEC-W. The old IEW is the same "
            "format as IEC, so it became this switch (user, 2026-12-12)."
        ),
    )
    part_of = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="linked_reviews",
        help_text=(
            "The program this review belongs to — an SCK Review on day 2 of an IE 4D. "
            "It moves and is cancelled with that program, its Conducting seat follows "
            "that program's Conducting teacher, and it does not count towards targets."
        ),
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["start_date", "centre__name"]

    def __str__(self):
        return f"{self.type_label} @ {self.centre} on {self.start_date}"

    @property
    def type_label(self):
        """The program's name as people say it: the type, or IEC-W for a Wave run."""
        name = self.program_type.name
        return f"{name}-W" if self.is_wave else name

    def clean(self):
        if self.end_date < self.start_date:
            raise ValidationError({"end_date": "End date cannot precede the start date."})
        if self.venue_id and self.centre_id and self.venue.centre_id != self.centre_id:
            raise ValidationError({"venue": "That venue belongs to a different centre."})
        # Online has no region of its own, so it never contradicts the program's.
        if self.centre_id and self.centre.region_id and self.region_id:
            if self.centre.region_id != self.region_id:
                raise ValidationError(
                    {"region": f"{self.centre} belongs to {self.centre.region}, not {self.region}."}
                )

    def save(self, *args, **kwargs):
        if self.region_id is None and self.centre_id and self.centre.region_id:
            self.region_id = self.centre.region_id
        super().save(*args, **kwargs)

    @property
    def duration_days(self):
        return (self.end_date - self.start_date).days + 1

    @property
    def is_hatha_yoga(self):
        """A Hatha Yoga program: only Hatha Yoga teachers see it or take it, whatever its
        seats say, and the HY staffing coordinator staffs it (user, 14 Dec 2026)."""
        from .access import HY_CATEGORY

        return self.program_type.category.code == HY_CATEGORY

    @property
    def filled_slot_count(self):
        """Slots holding a live assignment.

        ``assignments__isnull=False`` is load-bearing: without it the left join makes
        ``withdrawn_at`` null for slots that have no assignment at all, and empty slots
        would count as filled.
        """
        return (
            self.teacher_slots.filter(
                is_required=True,
                support_job__isnull=True,
                assignments__isnull=False,
                assignments__withdrawn_at__isnull=True,
            )
            .distinct()
            .count()
        )

    @property
    def is_fully_staffed(self):
        """Every required seat holds a teacher. Extra seats never count against it."""
        total = self.teacher_slots.filter(is_required=True, support_job__isnull=True).count()
        return total > 0 and self.filled_slot_count == total

    @property
    def staffing_summary(self):
        """The familiar program-level roll-up, alongside the per-slot detail."""
        total = self.teacher_slots.filter(is_required=True, support_job__isnull=True).count()
        return f"{self.filled_slot_count}/{total}"

    def create_slots_from_template(self):
        """Copy the program type's default slots. Coordinators may then adjust them."""
        from .catalog import SlotTemplate

        created = []
        for template in SlotTemplate.objects.filter(program_type=self.program_type):
            created.append(
                TeacherSlot.objects.create(
                    program=self,
                    role=template.role,
                    required_training=template.required_training,
                    sort_order=template.sort_order,
                    is_required=template.is_required,
                    pool=template.pool,
                    opt_in=template.opt_in,
                )
            )
        return created

    def create_sessions(self):
        """One Session per day of the program, with the type's default timings.

        Days that already exist are left as they are — somebody may have set their times
        by hand, or recorded a headcount against them.
        """
        from datetime import timedelta

        from .catalog import SessionTemplate

        created = []
        day, number = self.start_date, 1
        while day <= self.end_date:
            start, end = SessionTemplate.timing_for(self.program_type_id, number)
            session, _ = Session.objects.get_or_create(
                program=self,
                session_date=day,
                defaults={"start_time": start, "end_time": end},
            )
            created.append(session)
            day += timedelta(days=1)
            number += 1
        return created

    def drop_sessions_outside_dates(self):
        """Remove days that no longer fall inside the program, unless they hold a headcount.

        Returns the days kept because they did — somebody must decide about those.
        """
        outside = self.sessions.exclude(
            session_date__gte=self.start_date, session_date__lte=self.end_date
        )
        kept = list(outside.filter(attendance__isnull=False))
        outside.filter(attendance__isnull=True).delete()
        return kept


class Session(models.Model):
    """A single day of a Program. Times are local to the venue's centre."""

    program = models.ForeignKey(Program, on_delete=models.CASCADE, related_name="sessions")
    session_date = models.DateField()
    start_time = models.TimeField(null=True, blank=True)
    end_time = models.TimeField(null=True, blank=True)

    class Meta:
        ordering = ["session_date"]
        constraints = [
            models.UniqueConstraint(
                fields=["program", "session_date"], name="unique_session_per_day"
            )
        ]

    def __str__(self):
        return f"{self.program} — day {self.session_date}"


class SupportJob(models.Model):
    """A job that belongs to one program: a WhatsApp group, a webinar, proctoring, or
    practice correction support on its last day.

    Not a program of its own. Its seats are ordinary teacher slots on the program, marked
    with this job, so placing, sending, accepting, pulling out and the yearly targets all
    work as they do for any seat. An online one never clashes with in-person programs, and
    no job ever makes the program itself short.
    """

    program = models.ForeignKey(Program, on_delete=models.CASCADE, related_name="support_jobs")
    kind = models.CharField(max_length=30)
    start_date = models.DateField()
    end_date = models.DateField()
    on_days = models.CharField(
        max_length=200, blank=True,
        help_text="For a job done on a few days only: those dates (ISO, comma-separated).",
    )

    class Meta:
        ordering = ["start_date", "pk"]
        constraints = [
            models.UniqueConstraint(fields=["program", "kind"], name="one_job_of_a_kind_per_program")
        ]

    def __str__(self):
        return f"{self.label} — {self.program}"

    @property
    def label(self):
        from .catalog import JobKind

        if self.kind == JobKind.PRACTICE_CORRECTION:
            return f"{self.program.type_label} practice correction support"
        return dict(JobKind.choices).get(self.kind, self.kind)

    @property
    def is_group(self):
        from .catalog import GROUP_JOBS

        return self.kind in GROUP_JOBS

    @property
    def is_online(self):
        from .catalog import IN_PERSON_JOBS

        return self.kind not in IN_PERSON_JOBS

    @property
    def days(self):
        """The days somebody is needed: the listed ones, else every day it runs."""
        from datetime import date as _date, timedelta

        if self.on_days:
            return [_date.fromisoformat(d) for d in self.on_days.split(",") if d]
        return [self.start_date + timedelta(days=n) for n in range(self.duration_days)]

    @property
    def duration_days(self):
        return (self.end_date - self.start_date).days + 1


class TeacherSlot(models.Model):
    """One teacher position on a Program, with its own required training.

    A program routinely carries several practice correction positions — the region's
    own schedule emails name four on a 7-day — so the role is not unique per program
    and slots are told apart by ``sort_order``.
    """

    class Role(models.TextChoices):
        CONDUCTING = "conducting", "Conducting"
        SUPPORTING = "supporting", "Supporting"
        PRACTICE_CORRECTION = "practice_correction", "Practice correction"
        OBSERVING = "observing", "Observing"
        MONITORING = "monitoring", "Monitoring"

    # Roles a newly trained Ishanga may not take: watching over others. They may conduct
    # (user, 2026-12-12); on a Monthly Satsang somebody then monitors them.
    NEEDS_EXPERIENCE = {"monitoring"}

    program = models.ForeignKey(Program, on_delete=models.CASCADE, related_name="teacher_slots")
    support_job = models.ForeignKey(
        SupportJob,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="seats",
        help_text="Set for a seat on one of the program's online support jobs.",
    )
    is_required = models.BooleanField(
        default=True,
        help_text=(
            "Required seats are what 'Staffed' counts. Extra seats — another supporter, "
            "an observer — are welcome but never leave a program short."
        ),
    )
    role = models.CharField(max_length=20, choices=Role.choices)
    required_training = models.ForeignKey(
        "core.Training", null=True, blank=True, on_delete=models.PROTECT, related_name="slots"
    )
    pool = models.CharField(
        max_length=20, blank=True,
        help_text=(
            "Who the seat is meant for: anyone, full_time or part_time. Empty: Conducting "
            "for anyone, every other seat for part-timers."
        ),
    )
    opt_in = models.BooleanField(
        default=False,
        help_text="Part-timers take it themselves from their calendar, first come first served.",
    )
    sort_order = models.PositiveSmallIntegerField(default=0)
    unresolved_teacher_name = models.CharField(
        max_length=200,
        blank=True,
        help_text="Name the old workbook gave for this slot when it matched no one in the roster.",
    )

    class Meta:
        ordering = ["program", "sort_order"]

    def __str__(self):
        return f"{self.program} — {self.get_role_display()}"

    @property
    def starts(self):
        """The seat's first day: the job's, for a seat on a support job, else the program's."""
        return self.support_job.start_date if self.support_job_id else self.program.start_date

    @property
    def ends(self):
        return self.support_job.end_date if self.support_job_id else self.program.end_date

    @property
    def meant_for(self):
        """anyone, full_time or part_time — whose pick list this seat shows first."""
        from .catalog import pool_for

        return pool_for(self.pool, self.role)

    @property
    def assigned_teacher(self):
        assignment = self.assignments.filter(withdrawn_at__isnull=True).first()
        return assignment.teacher if assignment else None

    def eligible_teachers(self):
        """Teachers passing the hard gates: region, training and language — and for a
        Hatha Yoga program, being a Hatha Yoga teacher, whatever the seat says.

        Region is a gate because full-time teachers are posted to one region at a time,
        and a coordinator here should not have to scroll past everybody serving
        elsewhere. A teacher whose serving region is simply unrecorded stays in the
        list — missing data must not quietly hide somebody.

        Distance is *not* a gate — teachers travel, and several Hatha Yoga teachers
        come in from other states — but callers sort home-centre matches first.
        """
        from .people import Teacher

        candidates = Teacher.objects.filter(is_active=True)
        if self.program.region_id:
            candidates = candidates.filter(
                models.Q(serving_region_id=self.program.region_id)
                | models.Q(serving_region__isnull=True)
            )
        if self.program.language_id:
            candidates = candidates.filter(languages=self.program.language_id)
        candidates = candidates.distinct()
        if self.program.is_hatha_yoga:
            candidates = candidates.filter(trainings__kind="hy").distinct()
        if self.required_training is not None:
            candidates = [t for t in candidates if t.qualifies_for(self.required_training)]
        if self.role in self.NEEDS_EXPERIENCE:
            today = self.starts
            candidates = [t for t in candidates if not t.is_newly_trained(on=today)]
        return candidates


class ProgramCoordinator(models.Model):
    """A per-Program appointment, not a standing title."""

    person = models.ForeignKey(
        "core.Person", on_delete=models.CASCADE, related_name="program_coordinator_roles"
    )
    program = models.ForeignKey(Program, on_delete=models.CASCADE, related_name="coordinators")

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["person", "program"], name="unique_program_coordinator"
            )
        ]

    def __str__(self):
        return f"{self.person} — {self.program}"

    def clean(self):
        if hasattr(self.person, "teacher"):
            raise ValidationError(
                {"person": "A teacher cannot also be a program coordinator."}
            )


class SessionAttendance(models.Model):
    """The region's own day-wise headcount. Not a roll call — participant names never arrive."""

    session = models.OneToOneField(
        Session, on_delete=models.CASCADE, related_name="attendance"
    )
    attendee_count = models.PositiveIntegerField()
    marked_by = models.ForeignKey(
        "core.Person", null=True, blank=True, on_delete=models.SET_NULL, related_name="attendance_marks"
    )
    marked_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = "session attendance"

    def __str__(self):
        return f"{self.session}: {self.attendee_count}"


class ProgramRegistration(models.Model):
    """Counts supplied by the Foundation. Never names."""

    program = models.OneToOneField(
        Program, on_delete=models.CASCADE, related_name="registration"
    )
    registered = models.PositiveIntegerField(null=True, blank=True)
    confirmed = models.PositiveIntegerField(null=True, blank=True)
    dropout = models.PositiveIntegerField(null=True, blank=True)
    no_show = models.PositiveIntegerField(null=True, blank=True)
    attended = models.PositiveIntegerField(null=True, blank=True)
    capacity = models.PositiveIntegerField(null=True, blank=True)
    synced_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.program}: {self.confirmed or 0} confirmed"
