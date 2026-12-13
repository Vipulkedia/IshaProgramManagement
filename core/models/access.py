"""Who may sign in, and what they may see and do once they have.

Five fixed roles, plus custom logins the admin assembles for one person. Every role is
the same four facts underneath — *what* someone may do (view, add, edit, staff,
delete), *which regions*, *which program types*, and *which centres* — so one set of
checks serves them all. The fixed roles are just presets of those facts.

**Admin is the only role that covers every region.** Several people may be admins.
Every other role is held to the regions ticked on it — at least one — and sees nothing
outside them:

- **Admin** does everything, everywhere, and is the only role that reaches the back
  office, the message log, and other people's logins.
- **Staffing coordinator** picks teachers and chases invitations, for the program types
  and centres they are given within their regions (none ticked means all of them).
- **Ishanga nurturing coordinator** looks after part-time Ishangas as people: who is
  behind, who has gone quiet, their feedback. They place nobody.
- **Centre representative** looks after their own centre's programs. Which centre is
  read from their centre representative record, not ticked here, so the two can never
  disagree — and so is their region, the centre's own.
- **Teacher** sees only the programs they are on. Their region is the one they serve.

The old "data steward" and "regional coordinator" are not roles any more: they are an
admin, or a custom login made to fit them.
"""

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

# What a login can be allowed to do. Viewing is implied by everything else.
VIEW = "view"
ADD = "add"
EDIT = "edit"
STAFF = "staff"
DELETE = "delete"
LOCAL = "local"  # a centre representative's own details: venue, coordinators, timings
NURTURE = "nurture"  # Ishangas as people: notes, active or not, marked experienced
ADMIN = "admin"  # settings, logins, the message log, the back office
# The Hatha Yoga category's code. Its programs are staffed apart, by the HY staffing
# coordinator, and only Hatha Yoga teachers see or take them (user, 14 Dec 2026).
HY_CATEGORY = "HY"

PTPLAN = "ptplan"  # the part-time plan: build, send, its rules and its Today rows


class Login(models.Model):
    class Role(models.TextChoices):
        ADMIN = "admin", "Admin"
        STAFFING = "staffing", "Staffing coordinator"
        HY_STAFFING = "hy_staffing", "HY staffing coordinator"
        CENTRE_REP = "centre_rep", "Centre representative"
        NURTURING = "nurturing", "Ishanga nurturing coordinator"
        PT_SCHEDULING = "pt_scheduling", "PT scheduling coordinator"
        TEACHER = "teacher", "Teacher"
        CUSTOM = "custom", "Custom"

    # The roles whose regions are ticked on the login itself. A centre representative's
    # comes from their centre and a teacher's from the region they serve; an admin has
    # every region.
    TICKED_REGIONS = {"staffing", "hy_staffing", "nurturing", "pt_scheduling", "custom"}

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="login"
    )
    person = models.OneToOneField(
        "core.Person",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="login",
        help_text=(
            "Who this login belongs to. Needed for teachers and centre representatives, "
            "and for anyone whose name should appear on what they mark done."
        ),
    )
    role = models.CharField(max_length=20, choices=Role.choices)

    can_add = models.BooleanField(
        default=False, help_text="Custom logins only: may add programs."
    )
    can_edit = models.BooleanField(
        default=False,
        help_text=(
            "Custom logins only: may change programs and do their staffing — invitations, "
            "the brief, milestones."
        ),
    )
    can_delete = models.BooleanField(
        default=False,
        help_text=(
            "Custom logins only. Programs are cancelled, not deleted; deleting is for "
            "true mistakes such as a duplicate."
        ),
    )
    regions = models.ManyToManyField(
        "core.Region",
        blank=True,
        related_name="logins",
        help_text=(
            "Staffing coordinators, nurturing coordinators and custom logins: tick at "
            "least one. Admins always cover every region."
        ),
    )
    program_types = models.ManyToManyField(
        "core.ProgramType",
        blank=True,
        related_name="logins",
        help_text="Staffing coordinators and custom logins. Leave empty for every type.",
    )
    centres = models.ManyToManyField(
        "core.Centre",
        blank=True,
        related_name="logins",
        help_text=(
            "Staffing coordinators and custom logins. Leave empty for every centre. "
            "A centre representative's centre comes from their centre representative "
            "record instead."
        ),
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["user__username"]

    def __str__(self):
        who = self.person.full_name if self.person_id else self.user.get_username()
        return f"{who} — {self.get_role_display()}"

    def clean(self):
        if self.role == self.Role.TEACHER:
            if not self.person_id or not hasattr(self.person, "teacher"):
                raise ValidationError(
                    {"person": "A teacher login must belong to somebody on the teacher roster."}
                )
        if self.role == self.Role.CENTRE_REP:
            if not self.person_id or not self.person.centre_roles.exists():
                raise ValidationError(
                    {
                        "person": "Record this person as a centre representative first — "
                        "that is where their centre comes from."
                    }
                )

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        # The back office is admin-only. Keep Django's own flags in step with the role
        # so that promoting or demoting somebody here is the whole job.
        is_admin = self.role == self.Role.ADMIN
        user = self.user
        if user.is_staff != is_admin or user.is_superuser != is_admin:
            user.is_staff = is_admin
            user.is_superuser = is_admin
            user.save(update_fields=["is_staff", "is_superuser"])

    # ----------------------------------------------------------------- what they may do

    @property
    def abilities(self):
        if self.role == self.Role.ADMIN:
            return {VIEW, ADD, EDIT, STAFF, DELETE, LOCAL, NURTURE, ADMIN, PTPLAN}
        if self.role == self.Role.PT_SCHEDULING:
            # Creates the part-time programs and staffs them (decided 11 Dec 2026).
            return {VIEW, ADD, EDIT, STAFF, PTPLAN}
        if self.role in {self.Role.STAFFING, self.Role.HY_STAFFING}:
            return {VIEW, STAFF}
        if self.role == self.Role.CENTRE_REP:
            return {VIEW, LOCAL}
        if self.role == self.Role.NURTURING:
            return {VIEW, NURTURE}
        if self.role == self.Role.CUSTOM:
            granted = {VIEW}
            if self.can_add:
                granted.add(ADD)
            if self.can_edit:
                granted |= {EDIT, STAFF, LOCAL}
            if self.can_delete:
                granted.add(DELETE)
            return granted
        return set()

    @property
    def is_admin(self):
        return self.role == self.Role.ADMIN

    @property
    def is_teacher(self):
        return self.role == self.Role.TEACHER

    @property
    def teacher(self):
        return getattr(self.person, "teacher", None) if self.person_id else None

    def region_ids(self):
        """The regions this login is held to, or None for every region (admins only).

        An empty set means none at all: a regional login nobody has given a region
        sees nothing, rather than everything.
        """
        if self.is_admin:
            return None
        if self.role == self.Role.CENTRE_REP:
            if not self.person_id:
                return set()
            return set(
                self.person.centre_roles.filter(centre__region__isnull=False).values_list(
                    "centre__region_id", flat=True
                )
            )
        if self.role == self.Role.TEACHER:
            teacher = self.teacher
            return {teacher.serving_region_id} if teacher and teacher.serving_region_id else set()
        if self.role in self.TICKED_REGIONS and self.pk:
            return set(self.regions.values_list("pk", flat=True))
        return set()

    def centre_ids(self):
        """The centres this login is held to, or None for every centre."""
        if self.role == self.Role.CENTRE_REP:
            return set(self.person.centre_roles.values_list("centre_id", flat=True))
        if self.role in {self.Role.STAFFING, self.Role.HY_STAFFING, self.Role.PT_SCHEDULING, self.Role.CUSTOM} and self.pk:
            ids = set(self.centres.values_list("pk", flat=True))
            return ids or None
        return None

    def program_type_ids(self):
        """The program types this login is held to, or None for every type.

        A PT scheduling coordinator with none ticked is held to the part-time plan's own
        types — Monthly Satsang, Practice Correction, Ekadashi Sadhana.

        Hatha Yoga is staffed apart (user, 14 Dec 2026): an HY staffing coordinator with
        none ticked has every Hatha Yoga type, and a staffing coordinator with none
        ticked has every type *but* Hatha Yoga.
        """
        from .catalog import ProgramType

        if self.role == self.Role.HY_STAFFING:
            ids = set(self.program_types.values_list("pk", flat=True)) if self.pk else set()
            return ids or set(ProgramType.objects.filter(category__code=HY_CATEGORY).values_list("pk", flat=True))
        if self.role == self.Role.STAFFING:
            ids = set(self.program_types.values_list("pk", flat=True)) if self.pk else set()
            return ids or set(ProgramType.objects.exclude(category__code=HY_CATEGORY).values_list("pk", flat=True))
        if self.role == self.Role.CUSTOM and self.pk:
            ids = set(self.program_types.values_list("pk", flat=True))
            return ids or None
        if self.role == self.Role.PT_SCHEDULING:
            ids = set(self.program_types.values_list("pk", flat=True)) if self.pk else set()
            if ids:
                return ids
            from core.autoplan.rules import plan_type_ids

            return plan_type_ids()
        return None
