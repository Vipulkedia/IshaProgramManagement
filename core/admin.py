"""Admin screens.

The back office: reference data, the roster, the program schedule, and who may sign in.
Day-to-day work happens on the coordinator pages; only admins reach this.
"""

from types import SimpleNamespace

from django import forms
from django.contrib import admin, messages
from django.contrib.auth import get_user_model
from django.shortcuts import redirect
from django.utils import timezone

from . import editing, history, lifecycle, linked, models, notify
from .forms import BackOfficeSignInForm


# --------------------------------------------------------------------------- logins


class LoginForm(forms.ModelForm):
    """Make a login for somebody in one step, without visiting Django's user screens.

    The username defaults to the person's email, and the password may be left empty:
    anybody with an email or Telegram on file can sign in with a one-tap link instead,
    which is how most volunteers will.
    """

    username = forms.CharField(
        required=False,
        help_text="Leave empty to use their email address.",
    )
    password = forms.CharField(
        required=False,
        widget=forms.PasswordInput(render_value=False),
        help_text=(
            "Optional. Without one they sign in with a link sent to their email or "
            "Telegram. Filling this in on an existing login replaces their password."
        ),
    )

    class Meta:
        model = models.Login
        fields = [
            "person",
            "role",
            "can_add",
            "can_edit",
            "can_delete",
            "regions",
            "program_types",
            "centres",
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            self.fields["username"].initial = self.instance.user.get_username()

    def clean(self):
        cleaned = super().clean()
        User = get_user_model()
        person = cleaned.get("person")
        username = (cleaned.get("username") or "").strip()
        if not username and person is not None:
            username = (person.email or "").strip().lower()
        if not username:
            raise forms.ValidationError(
                "Give a username — this person has no email address to use instead."
            )
        clash = User.objects.filter(username__iexact=username)
        if self.instance.pk:
            clash = clash.exclude(pk=self.instance.user_id)
        if clash.exists():
            raise forms.ValidationError(f"The username {username} is already taken.")
        cleaned["username"] = username

        # Every role but Admin is regional. Staffing, nurturing and custom logins have
        # their regions ticked here; any centres ticked must sit inside them.
        role = cleaned.get("role")
        regions = cleaned.get("regions")
        if role in models.Login.TICKED_REGIONS:
            if not regions:
                self.add_error("regions", "Tick at least one region. Only admins cover every region.")
            else:
                outside = [
                    centre.name
                    for centre in cleaned.get("centres") or []
                    if centre.region_id and centre.region_id not in {r.pk for r in regions}
                ]
                if outside:
                    self.add_error(
                        "centres",
                        "These centres are outside the ticked regions: " + ", ".join(outside) + ".",
                    )
        return cleaned

    def save(self, commit=True):
        User = get_user_model()
        login = super().save(commit=False)
        person = self.cleaned_data.get("person")
        if login.pk:
            user = login.user
            user.username = self.cleaned_data["username"]
        else:
            user = User(username=self.cleaned_data["username"])
        if person is not None and person.email:
            user.email = person.email
        if self.cleaned_data.get("password"):
            user.set_password(self.cleaned_data["password"])
        elif not user.pk:
            user.set_unusable_password()
        user.save()
        login.user = user
        if commit:
            login.save()
            self.save_m2m()
        return login


@admin.register(models.Login)
class LoginAdmin(admin.ModelAdmin):
    form = LoginForm
    list_display = ["__str__", "username", "role", "scope", "active"]
    list_filter = ["role", "regions"]
    search_fields = ["person__full_name", "user__username", "user__email"]
    autocomplete_fields = ["person"]
    filter_horizontal = ["regions", "program_types", "centres"]
    list_select_related = ["person", "user"]
    fieldsets = [
        (None, {"fields": ["person", "role", "username", "password"]}),
        (
            "Custom logins — what they may do",
            {
                "fields": ["can_add", "can_edit", "can_delete"],
                "description": "Every login may view. These matter only for the Custom role.",
            },
        ),
        (
            "Which regions",
            {
                "fields": ["regions"],
                "description": (
                    "Staffing coordinators, nurturing coordinators and custom logins: tick "
                    "at least one. Admins always cover every region. A centre "
                    "representative's region is their centre's; a teacher's is the region "
                    "they serve."
                ),
            },
        ),
        (
            "Staffing coordinators and custom logins — which programs",
            {
                "fields": ["program_types", "centres"],
                "description": "Leave both empty for every program in their regions.",
            },
        ),
    ]

    def save_model(self, request, obj, form, change):
        # The form has already built the user; it only needs the login written.
        obj.save()

    @admin.display(description="Username")
    def username(self, obj):
        return obj.user.get_username()

    @admin.display(description="Active", boolean=True)
    def active(self, obj):
        return obj.user.is_active

    @admin.display(description="Sees")
    def scope(self, obj):
        if obj.role == obj.Role.ADMIN:
            return "Everything, every region"
        if obj.role == obj.Role.TEACHER:
            return "Their own programs"
        if obj.role == obj.Role.CENTRE_REP:
            centres = obj.person.centre_roles.values_list("centre__name", flat=True) if obj.person_id else []
            return ", ".join(sorted(set(centres))) or "No centre recorded"
        regions = ", ".join(obj.regions.values_list("name", flat=True)) or "no region yet"
        if obj.role == obj.Role.NURTURING:
            return regions
        types = ", ".join(obj.program_types.values_list("name", flat=True)) or "every type"
        centres = ", ".join(obj.centres.values_list("name", flat=True)) or "every centre"
        return f"{regions} · {types} · {centres}"


# --------------------------------------------------------------------------- people


class TeacherTrainingInline(admin.TabularInline):
    model = models.TeacherTraining
    extra = 1
    autocomplete_fields = ["training"]


class BlackoutDateInline(admin.TabularInline):
    model = models.BlackoutDate
    extra = 0
    verbose_name = "day away"
    verbose_name_plural = "days away (cannot teach)"


class MarkInactiveNotDelete:
    """People and teachers carry history (programs taught, feedback, messages). A whole
    page must not vanish with one tick-box slip, so there is no "delete selected"; mark
    them inactive instead. One can still be deleted from their own page."""

    actions = ["mark_inactive"]

    def get_actions(self, request):
        actions = super().get_actions(request)
        actions.pop("delete_selected", None)
        return actions

    @admin.action(description="Mark the ticked ones inactive")
    def mark_inactive(self, request, queryset):
        done = queryset.update(is_active=False)
        self.message_user(request, f"{done} marked inactive. They stay on record and can be made active again.")


@admin.register(models.Person)
class PersonAdmin(MarkInactiveNotDelete, admin.ModelAdmin):
    list_display = ["full_name", "email", "whatsapp_number", "roles", "is_active"]
    list_filter = ["is_active"]
    search_fields = ["full_name", "email", "whatsapp_number"]

    @admin.display(description="Roles")
    def roles(self, obj):
        found = []
        login = getattr(obj, "login", None)
        if login is not None:
            found.append(f"Login: {login.get_role_display()}")
        if hasattr(obj, "teacher"):
            found.append("Teacher")
        if obj.centre_roles.exists():
            found.append("Centre coordinator")
        if obj.volunteer_roles.exists():
            found.append("Volunteer")
        if obj.program_coordinator_roles.exists():
            found.append("Program coordinator")
        return ", ".join(found) or "—"

    def save_model(self, request, obj, form, change):
        """Warn — never block — when the email or phone is already somebody else's.

        Two rows for one human splits their history and sends them everything twice. It is
        not refused, because two people can share an email (a couple, a centre inbox).
        """
        super().save_model(request, obj, form, change)
        for twin, what in people_sharing(obj):
            self.message_user(
                request,
                f"Heads up: {twin.full_name} (#{twin.pk}) has the same {what}. "
                "If they are the same person, keep one and move the roles across.",
                level=messages.WARNING,
            )


def people_sharing(person):
    """Other people on file with this person's email or phone, and which of the two."""
    found = []
    others = models.Person.objects.exclude(pk=person.pk)
    if person.email:
        found += [(p, "email") for p in others.filter(email__iexact=person.email.strip())]
    phone = editing.normalise_phone(person.whatsapp_number)
    if phone:
        seen = {p.pk for p, _ in found}
        for other in others.exclude(whatsapp_number="").exclude(pk__in=seen):
            if editing.normalise_phone(other.whatsapp_number) == phone:
                found.append((other, "phone number"))
    return found


@admin.register(models.Training)
class TrainingAdmin(admin.ModelAdmin):
    list_display = [
        "name",
        "code",
        "description",
        "kind",
        "rank",
        "prerequisite",
        "holder_count",
        "is_active",
    ]
    list_filter = ["kind", "is_active"]
    search_fields = ["name", "code", "description"]

    @admin.display(description="Teachers")
    def holder_count(self, obj):
        return obj.holders.count()


@admin.register(models.Teacher)
class TeacherAdmin(MarkInactiveNotDelete, admin.ModelAdmin):
    list_display = [
        "person",
        "commitment",
        "current_city",
        "base",
        "qualifications",
        "language_list",
        "is_active",
    ]
    list_filter = [
        "is_active",
        "commitment",
        "serving_region",
        "home_centre",
        "trainings",
        "languages",
    ]
    search_fields = ["person__full_name", "person__email", "current_city"]
    autocomplete_fields = ["person", "home_centre"]
    filter_horizontal = ["languages", "additional_centres"]
    inlines = [TeacherTrainingInline, BlackoutDateInline]
    list_select_related = ["person", "home_centre", "serving_region"]

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if obj.serving_region_id is None:
            # access.teachers_for shows a teacher with no region to every region.
            self.message_user(
                request,
                f"Heads up: {obj.person} has no serving region, so every region can see them. "
                "Pick the region they serve.",
                level=messages.WARNING,
            )

    @admin.display(description="Based at")
    def base(self, obj):
        return obj.base

    @admin.display(description="Trainings")
    def qualifications(self, obj):
        return ", ".join(t.name for t in obj.trainings.all()) or "—"

    @admin.display(description="Languages")
    def language_list(self, obj):
        return ", ".join(lang.name for lang in obj.languages.all()) or "—"


@admin.register(models.Language)
class LanguageAdmin(admin.ModelAdmin):
    list_display = ["name", "teacher_count"]
    search_fields = ["name"]

    @admin.display(description="Teachers")
    def teacher_count(self, obj):
        return obj.teachers.count()


@admin.register(models.CentreCoordinator)
class CentreCoordinatorAdmin(admin.ModelAdmin):
    list_display = ["person", "centre", "kind"]
    list_filter = ["kind", "centre"]
    autocomplete_fields = ["person", "centre"]


@admin.register(models.Volunteer)
class VolunteerAdmin(admin.ModelAdmin):
    list_display = ["person", "centre"]
    list_filter = ["centre"]
    autocomplete_fields = ["person", "centre"]


# --------------------------------------------------------------------------- places


@admin.register(models.Region)
class RegionAdmin(admin.ModelAdmin):
    list_display = ["name", "kind", "timezone", "centre_count", "is_active"]
    list_filter = ["kind", "is_active"]
    list_editable = ["timezone", "is_active"]
    search_fields = ["name"]

    @admin.display(description="Centres")
    def centre_count(self, obj):
        return obj.centres.count()


@admin.register(models.Centre)
class CentreAdmin(admin.ModelAdmin):
    list_display = ["name", "region", "city", "venue_count", "is_active"]
    list_filter = ["region", "is_active"]
    search_fields = ["name", "city"]

    @admin.display(description="Venues")
    def venue_count(self, obj):
        return obj.venues.count()


@admin.register(models.Facility)
class FacilityAdmin(admin.ModelAdmin):
    list_display = ["name", "description"]
    search_fields = ["name"]


@admin.register(models.Venue)
class VenueAdmin(admin.ModelAdmin):
    list_display = [
        "name",
        "centre",
        "ownership",
        "is_paid",
        "hall_capacity",
        "has_map",
        "facility_list",
        "is_active",
    ]
    list_filter = ["ownership", "is_paid", "centre", "is_active", "facilities"]
    search_fields = ["name", "address"]
    autocomplete_fields = ["centre"]
    filter_horizontal = ["facilities"]
    list_select_related = ["centre"]

    @admin.display(description="Facilities")
    def facility_list(self, obj):
        return ", ".join(f.name for f in obj.facilities.all()) or "—"

    # Every program brief carries this link, and a hall without one sends people looking
    # for an address instead of tapping it. Worth being able to see at a glance which
    # venues still need doing.
    @admin.display(description="Map", boolean=True)
    def has_map(self, obj):
        return bool(obj.maps_url)


# -------------------------------------------------------------------------- catalog


class SessionTemplateInline(admin.TabularInline):
    model = models.SessionTemplate
    extra = 1
    verbose_name_plural = (
        "default session timings — copied onto each day of a new program; "
        "the last day listed carries on for longer programs"
    )


class SlotTemplateInline(admin.TabularInline):
    model = models.SlotTemplate
    extra = 1
    autocomplete_fields = ["required_training"]


class SupportJobTemplateInline(admin.TabularInline):
    """The online support jobs an IE type gets — WhatsApp groups, webinar, Step 7 proctoring."""

    model = models.SupportJobTemplate
    extra = 0
    autocomplete_fields = ["required_training"]
    verbose_name = "support job"
    verbose_name_plural = "support jobs (IE programs)"


@admin.register(models.ProgramCategory)
class ProgramCategoryAdmin(admin.ModelAdmin):
    list_display = ["name", "code", "program_type_count", "is_active"]
    list_filter = ["is_active"]
    search_fields = ["name", "code"]

    @admin.display(description="Program types")
    def program_type_count(self, obj):
        return obj.program_types.count()


@admin.register(models.ProgramType)
class ProgramTypeAdmin(admin.ModelAdmin):
    list_display = [
        "name",
        "category",
        "typical_duration_days",
        "slot_summary",
        "cr_can_edit_timings",
        "feedback_form",
        "review_pending",
        "is_active",
    ]
    list_filter = ["review_pending", "cr_can_edit_timings", "feedback_form", "category", "is_active"]
    search_fields = ["name", "mapping_note"]
    filter_horizontal = ["required_facilities"]
    inlines = [SlotTemplateInline, SupportJobTemplateInline, SessionTemplateInline]
    list_select_related = ["category"]

    @admin.display(description="Default slots")
    def slot_summary(self, obj):
        slots = obj.slot_templates.all()
        if not slots:
            return "—"
        return ", ".join(
            s.get_role_display()
            + (f" ({s.required_training.name})" if s.required_training else "")
            for s in slots
        )


# ------------------------------------------------------------------------- programs


class SessionInline(admin.TabularInline):
    model = models.Session
    extra = 0


class TeacherSlotInline(admin.TabularInline):
    model = models.TeacherSlot
    extra = 0
    autocomplete_fields = ["required_training"]


class ProgramCoordinatorInline(admin.TabularInline):
    model = models.ProgramCoordinator
    extra = 0
    autocomplete_fields = ["person"]


class ProgramStageStatusInline(admin.TabularInline):
    model = models.ProgramStageStatus
    extra = 0
    readonly_fields = ["completed_at", "completed_by", "completed_automatically"]


class ProgramRegistrationInline(admin.StackedInline):
    model = models.ProgramRegistration
    extra = 0


@admin.register(models.Program)
class ProgramAdmin(admin.ModelAdmin):
    list_display = [
        "program_type",
        "start_date",
        "end_date",
        "region",
        "centre",
        "venue",
        "language",
        "status",
        "staffing",
    ]
    list_filter = [
        "status",
        "region",
        "program_type__category",
        "centre",
        "language",
        "asaan_status",
        "start_date",
    ]
    search_fields = ["program_type__name", "centre__name", "venue__name", "notes"]
    date_hierarchy = "start_date"
    autocomplete_fields = ["program_type", "region", "centre", "venue"]
    inlines = [
        TeacherSlotInline,
        SessionInline,
        ProgramCoordinatorInline,
        ProgramStageStatusInline,
        ProgramRegistrationInline,
    ]
    list_select_related = ["program_type", "region", "centre", "venue", "language"]

    @admin.display(description="Teachers")
    def staffing(self, obj):
        return obj.staffing_summary

    def save_model(self, request, obj, form, change):
        """Give a hand-entered program everything the importer gives an imported one.

        A Program is not self-sufficient: its days, its teacher slots and its milestones
        are built by three separate calls. ``import_sheet`` makes them; the admin did
        not, so a program added here had no milestones — and since the board is a query
        over milestones, it never appeared on it. That is invisible until someone
        notices a program nobody was reminded about.

        On a later edit the start date may have moved. Missing days are added, and
        milestones still outstanding are re-pointed at the new date. Nothing is deleted:
        a session may already carry an attendance headcount, and a milestone already
        marked done is a record of what happened.
        """
        status_by_hand = change and "status" in form.changed_data
        if status_by_hand and obj.status == models.Program.Status.WEBLISTED and not obj.weblisted_at:
            # Weblisted means "the weblisted date is filled in". Setting the status
            # without one would be undone the next time anything changed.
            obj.weblisted_at = timezone.now()
        # Read from the database, before this save: what the history line compares with.
        request._program_before = history.snapshot(obj) if change else None
        super().save_model(request, obj, form, change)

        if not change:
            slots = obj.create_slots_from_template()
            sessions = obj.create_sessions()
            stages = models.create_stage_statuses(obj)
            review, _ = linked.ensure_review(obj)
            if review is not None:
                self.message_user(
                    request,
                    f"Its {review.program_type.name} on {review.start_date:%a %d %b} is set up too.",
                )
            self.message_user(
                request,
                f"Set up {len(sessions)} day(s), {len(slots)} teacher slot(s) and "
                f"{len(stages)} milestone(s) for this program."
                + ("" if stages else " This category has no deadline rules, so it will "
                                     "not appear on the What's due board."),
            )
            return


        was = form.initial.get("status")
        if status_by_hand and obj.status == models.Program.Status.CANCELLED:
            freed = lifecycle.free_everyone(obj)
            history.log(obj, history.Kind.CANCELLED, lifecycle.freed_words(freed), request.user)
            self.message_user(
                request,
                f"Cancelled. {freed['teachers']} teacher(s) freed and told, "
                f"{freed['invitations']} open invitation(s) taken back.",
            )
        elif status_by_hand and was == models.Program.Status.CANCELLED:
            # Bringing it back here works as the Bring it back button does: the teachers
            # the cancel freed are asked again. The status they chose is then kept.
            chosen = obj.status
            models.Program.objects.filter(pk=obj.pk).update(status=was)
            obj.status = was
            result = lifecycle.restore(obj, user=request.user)
            models.Program.objects.filter(pk=obj.pk).update(status=chosen)
            obj.status = chosen
            self.message_user(
                request,
                f"Brought back. {len(result['asked'])} teacher(s) asked whether they can still "
                f"come; {len(result['not_back'])} not put back, as they are busy or away.",
            )
        elif status_by_hand:
            history.record_status(obj, models.Program.Status(was).label if was else "—", request.user)

    def save_related(self, request, form, formsets, change):
        """Sync once everything is saved — the slots in the inline below included.

        Skipped when somebody has just set the status by hand: they are correcting what
        the system worked out, and it must not overrule them on the same click. It will
        catch up the next time a fact about the program changes.
        """
        super().save_related(request, form, formsets, change)
        program = form.instance
        # After the inlines, not before: moving the dates removes days, and the sessions
        # inline would otherwise write a removed day straight back.
        if change and ("start_date" in form.changed_data or "end_date" in form.changed_data):
            before = notify.when(
                SimpleNamespace(
                    start_date=form.initial["start_date"], end_date=form.initial["end_date"]
                )
            )
            for line in editing.dates_changed(program, before):
                self.message_user(request, f"Dates changed: {line}")
        if change:
            linked.follow(program)
            history.record_changes(program, getattr(request, "_program_before", None), request.user)
        if not (change and "status" in form.changed_data):
            lifecycle.sync(program)
            program.refresh_from_db(fields=["status"])
        if program.weblisted_at and not program.is_fully_staffed:
            self.message_user(
                request,
                f"Heads up: this program is weblisted with {program.staffing_summary} "
                "teacher slots filled.",
                level=messages.WARNING,
            )

    def get_actions(self, request):
        # Programs are cancelled, not deleted. One can still be deleted on its own page
        # — a duplicate, say — but never a whole page of them with one tick-box slip.
        actions = super().get_actions(request)
        actions.pop("delete_selected", None)
        return actions

    def has_delete_permission(self, request, obj=None):
        """A program anyone has been placed on, asked for, or given feedback about is a
        record of what happened. Cancel it instead; only a true mistake is deleted."""
        if obj is not None and in_use(obj):
            return False
        return super().has_delete_permission(request, obj)

    def delete_view(self, request, object_id, extra_context=None):
        program = self.get_object(request, object_id)
        if program is not None and in_use(program):
            self.message_user(
                request,
                f"This program cannot be deleted: {in_use(program)}. Cancel it instead — "
                "cancelling keeps the record and frees everyone on it.",
                level=messages.ERROR,
            )
            return redirect("admin:core_program_change", program.pk)
        return super().delete_view(request, object_id, extra_context)

    def save_form(self, request, form, change):
        """Warn — never block — when the same program is already on file."""
        obj = super().save_form(request, form, change)
        twins = duplicates_of(obj)
        if twins:
            self.message_user(
                request,
                "Heads up: there is already "
                + ("a program" if len(twins) == 1 else f"{len(twins)} programs")
                + f" of this type at {obj.centre or 'no centre'} starting {obj.start_date:%d %b %Y} "
                f"(#{', #'.join(str(p.pk) for p in twins)}). If this is a duplicate, cancel or delete one.",
                level=messages.WARNING,
            )
        return obj


def in_use(program):
    """Why a program must be kept, in words — or an empty string if it may go."""
    family = [program, *program.linked_reviews.all()]
    if models.Assignment.objects.filter(teacher_slot__program__in=family).exists():
        return "teachers have been placed on it"
    if models.Invitation.objects.filter(teacher_slot__program__in=family).exclude(
        status=models.Invitation.Status.DRAFT
    ).exists():
        return "teachers have been asked about it"
    if models.Feedback.objects.filter(assignment__teacher_slot__program__in=family).exists():
        return "it has feedback"
    if models.SessionAttendance.objects.filter(session__program__in=family).exists():
        return "it has a headcount"
    if models.BriefRecipient.objects.filter(program__in=family, circulated_at__isnull=False).exists():
        return "its brief has gone out"
    return ""


def duplicates_of(program):
    """Other live programs of the same type, at the same centre, starting the same day."""
    if not program.program_type_id or not program.start_date:
        return []
    twins = models.Program.objects.filter(
        program_type_id=program.program_type_id,
        centre_id=program.centre_id,
        start_date=program.start_date,
    ).exclude(status=models.Program.Status.CANCELLED)
    if program.pk:
        twins = twins.exclude(pk=program.pk)
    return list(twins)


@admin.register(models.Session)
class SessionAdmin(admin.ModelAdmin):
    list_display = ["program", "session_date", "start_time", "end_time", "headcount"]
    date_hierarchy = "session_date"
    list_select_related = ["program", "program__program_type"]

    @admin.display(description="Attended")
    def headcount(self, obj):
        attendance = getattr(obj, "attendance", None)
        return attendance.attendee_count if attendance else "—"


@admin.register(models.SessionAttendance)
class SessionAttendanceAdmin(admin.ModelAdmin):
    list_display = ["session", "attendee_count", "marked_by", "marked_at"]
    autocomplete_fields = ["marked_by"]


# ------------------------------------------------------------------------- workflow


@admin.register(models.ShortlistEntry)
class ShortlistEntryAdmin(admin.ModelAdmin):
    list_display = ["teacher_slot", "rank", "teacher", "added_at"]
    autocomplete_fields = ["teacher", "added_by"]


@admin.register(models.Invitation)
class InvitationAdmin(admin.ModelAdmin):
    list_display = ["teacher", "teacher_slot", "status", "sent_at", "deadline_at", "responded_at"]
    list_filter = ["status", "response_channel"]
    autocomplete_fields = ["teacher"]
    readonly_fields = ["token"]


@admin.register(models.Assignment)
class AssignmentAdmin(admin.ModelAdmin):
    list_display = ["teacher", "teacher_slot", "created_at", "withdrawn_at"]
    autocomplete_fields = ["teacher"]


# -------------------------------------------------------------------------- process


@admin.register(models.HandMessage)
class HandMessageAdmin(admin.ModelAdmin):
    """Messages coordinators send by hand to Ishangas they pick on the Ishangas page."""

    list_display = ["name", "subject", "is_active"]


@admin.register(models.Feedback)
class FeedbackAdmin(admin.ModelAdmin):
    """Read here; reviewed on the Feedback page. Kept read-only so the reading room stays the one place."""

    list_display = ["assignment", "submitted_at", "reviewed_at"]
    list_filter = ["reviewed_at"]
    readonly_fields = [f.name for f in models.Feedback._meta.fields]

    def has_add_permission(self, request):
        return False


@admin.register(models.TeacherNote)
class TeacherNoteAdmin(admin.ModelAdmin):
    list_display = ["at", "teacher", "text", "by"]
    search_fields = ["teacher__person__full_name", "text"]
    list_select_related = ["teacher__person", "by"]


@admin.register(models.StaffingEvent)
class StaffingEventAdmin(admin.ModelAdmin):
    """The staffing history, read-only: it is a record, not something to edit."""

    list_display = ["at", "program", "kind", "teacher", "note", "by"]
    list_filter = ["kind"]
    search_fields = ["teacher__person__full_name", "note"]
    list_select_related = ["program", "program__program_type", "teacher__person", "by"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(models.ProcessStage)
class ProcessStageAdmin(admin.ModelAdmin):
    list_display = ["name", "code", "sort_order"]
    search_fields = ["name", "code"]


@admin.register(models.StageDeadlineRule)
class StageDeadlineRuleAdmin(admin.ModelAdmin):
    list_display = ["program_category", "process_stage", "weeks_before"]
    list_filter = ["program_category", "process_stage"]


@admin.register(models.StageOwner)
class StageOwnerAdmin(admin.ModelAdmin):
    list_display = ["program_category", "process_stage", "region", "person"]
    list_filter = ["region", "program_category", "process_stage"]
    autocomplete_fields = ["person"]


@admin.register(models.ProgramStageStatus)
class ProgramStageStatusAdmin(admin.ModelAdmin):
    list_display = ["program", "process_stage", "status", "due_date", "overdue"]
    list_filter = ["status", "process_stage", "program__program_type__category"]
    date_hierarchy = "due_date"
    list_select_related = ["program", "process_stage", "program__program_type"]

    @admin.display(description="Overdue", boolean=True)
    def overdue(self, obj):
        return obj.is_overdue


# -------------------------------------------------------------------- notifications


@admin.register(models.Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ["person", "kind", "channel", "scheduled_for", "status", "sent_at"]
    list_filter = ["kind", "channel", "status"]
    search_fields = ["person__full_name", "subject"]
    date_hierarchy = "scheduled_for"
    list_select_related = ["person"]
    # The log must read as a record of what happened. Editing a sent message here would
    # make it a record of what somebody wishes had happened.
    readonly_fields = ["sent_at", "dedupe_key", "error"]
    actions = ["requeue"]

    @admin.action(description="Try these again")
    def requeue(self, request, queryset):
        """Put failed messages back in the queue — after fixing an address, say."""
        updated = queryset.exclude(status=models.Notification.Status.SENT).update(
            status=models.Notification.Status.SCHEDULED, error=""
        )
        self.message_user(request, f"{updated} message(s) queued to try again.")


@admin.register(models.ChatAccount)
class ChatAccountAdmin(admin.ModelAdmin):
    list_display = ["person", "provider", "connected", "handle", "linked_at", "is_active"]
    list_filter = ["provider", "is_active"]
    search_fields = ["person__full_name", "handle", "address"]
    autocomplete_fields = ["person"]
    list_select_related = ["person"]
    # Typing a chat id by hand cannot work — the number is only knowable once the
    # person has messaged the bot — so these are shown but never edited here.
    readonly_fields = ["address", "link_token", "link_token_created", "linked_at"]

    @admin.display(description="Connected", boolean=True)
    def connected(self, obj):
        return obj.is_linked


@admin.register(models.BriefRecipient)
class BriefRecipientAdmin(admin.ModelAdmin):
    list_display = ["person", "program", "role_label", "standing", "responded_at", "circulated_at"]
    list_filter = ["standing", "response_channel", "copy_channel"]
    search_fields = ["person__full_name", "role_label", "program__program_type__name"]
    autocomplete_fields = ["person"]
    list_select_related = ["person", "program", "program__program_type"]
    # Where somebody's card is and what it currently says is bookkeeping the code owns.
    # Typing a Telegram message id by hand could only ever break the link between a row
    # and the message it is meant to keep current.
    readonly_fields = [
        "token",
        "copy_channel",
        "copy_address",
        "copy_reference",
        "copy_fingerprint",
        "circulated_at",
    ]


@admin.register(models.Setting)
class SettingAdmin(admin.ModelAdmin):
    list_display = ["key", "value", "description"]
    search_fields = ["key", "description"]

    def save_model(self, request, obj, form, change):
        old = form.initial.get("value", "") if change else ""
        super().save_model(request, obj, form, change)
        history.record_setting(obj.key, old, obj.value, user=request.user)


@admin.register(models.RegionSetting)
class RegionSettingAdmin(admin.ModelAdmin):
    """One region's own values. Easier to change on the Settings screen, by region."""

    list_display = ["region", "key", "value"]
    list_filter = ["region"]
    search_fields = ["key"]

    def save_model(self, request, obj, form, change):
        old = form.initial.get("value", "") if change else ""
        super().save_model(request, obj, form, change)
        history.record_setting(obj.key, old, obj.value, region=obj.region, user=request.user)


@admin.register(models.SettingChange)
class SettingChangeAdmin(admin.ModelAdmin):
    """Read-only: a record of what changed is not something to edit."""

    list_display = ["at", "key", "region", "old_value", "new_value", "who"]
    list_filter = ["region", "key"]
    date_hierarchy = "at"

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


# site_header is not rendered — templates/admin/base_site.html draws the logo lockup
# instead — but it is still used as the fallback page title, so keep it accurate.
admin.site.site_header = "Isha Program Management"
admin.site.site_title = "Program Management"
admin.site.index_title = "All regions"
# Wrong passwords here count with those on the sign-in page (lockout.py).
admin.site.login_form = BackOfficeSignInForm
