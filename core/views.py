"""Coordinator-facing screens.

The dashboard is the one that matters: it answers "what is due, what is late, and whose
is it" — the question the region's Process and Timelines tab was built to answer by hand.

Milestones are only shown for programs that have not yet happened. A venue confirmation
that fell due for a program which ran three months ago is history, not work.
"""

import hmac
import json
import logging
import re
from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Prefetch, Q
from django.http import Http404, HttpResponse, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from . import (
    access,
    briefing,
    channels,
    dates,
    downloads,
    editing,
    feedback,
    history,
    inviting,
    lifecycle,
    linked,
    models,
    monitoring,
    reports,
    notify,
    progress,
    scheduling,
    support,
    teacher_calendar,
    yearview,
    telegram_bot,
    wording,
)
from . import views_plan
from .access import ADD, ADMIN, EDIT, LOCAL, NURTURE, STAFF, VIEW
from .forms import AddProgramsForm, LocalDetailsForm, MessageTemplateForm, SettingsForm

logger = logging.getLogger(__name__)

SOON_DAYS = 7
HORIZON_DAYS = 28

# The board is for triage, not for reading end to end. Showing every outstanding
# milestone makes the page unusable; the most urgent handful per stage is what
# anyone acts on today, and the rest are still counted in the totals.
ROWS_PER_STAGE = 20

# A teacher's page is about what they have coming up. History is kept for context —
# "have they taught this before?" — but it is not the reason anyone opens the page.
PAST_PROGRAMS_SHOWN = 15


def live_programs(user):
    """Programs still ahead of us that this person may see — the actionable ones."""
    return access.programs_for(user).exclude(
        status__in=[models.Program.Status.COMPLETED, models.Program.Status.CANCELLED]
    ).filter(start_date__gte=timezone.localdate())


def pending_stages(user):
    return (
        models.ProgramStageStatus.objects.filter(
            status=models.ProgramStageStatus.Status.PENDING,
            program__in=live_programs(user),
            due_date__isnull=False,
        )
        .select_related(
            "program",
            "program__program_type",
            "program__program_type__category",
            "program__centre",
            "process_stage",
        )
        .order_by("due_date", "program__start_date")
    )


def owners_by_key():
    """(category id, stage id) -> owner names, so the board can say whose job it is."""
    mapping = {}
    for owner in models.StageOwner.objects.select_related("person"):
        mapping.setdefault(
            (owner.program_category_id, owner.process_stage_id, owner.region_id), []
        ).append(owner.person.full_name)
    return mapping


def decorate(rows, owner_map, today):
    """Attach display facts a template should not have to work out for itself."""
    for row in rows:
        days = (row.due_date - today).days
        row.days_remaining = days
        key = (row.program.program_type.category_id, row.process_stage_id)
        # Owners for every region, then the program's own region's.
        row.owner_names = owner_map.get(key + (None,), []) + owner_map.get(
            key + (row.program.region_id,), []
        )
        if days < 0:
            row.urgency, row.urgency_label = "danger", f"{abs(days)} days late"
        elif days == 0:
            row.urgency, row.urgency_label = "danger", "due today"
        elif days <= SOON_DAYS:
            row.urgency, row.urgency_label = "warn", f"in {days} days"
        else:
            row.urgency, row.urgency_label = "quiet", f"in {days} days"
    return rows


def visible_centres(user):
    """The centres worth offering in a filter: the ones this person can see programs at.

    Online belongs to no region, so it is offered to every region.
    """
    centres = models.Centre.objects.filter(is_active=True).select_related("region").order_by("name")
    login = access.login_for(user)
    if login is None:
        return centres.none()
    regions = login.region_ids()
    if regions is not None:
        centres = centres.filter(Q(region_id__in=regions) | Q(region__isnull=True))
    ids = login.centre_ids()
    return centres if ids is None else centres.filter(pk__in=ids)


def chosen_region(request):
    """The region picked in a page's filter, if it is one this person works in."""
    regions = access.regions_for(request.user)
    wanted = request.GET.get("region", "")
    if wanted.isdigit():
        return regions.filter(pk=int(wanted)).first(), regions
    return None, regions


# The first page after signing in, by role (14 Dec 2026 review): each person lands on
# their main job. Admins, program coordinators and custom logins get What's due.
FIRST_PAGE = {
    "teacher": "my_calendar",
    "staffing": "staffing",
    "hy_staffing": "staffing",
    "pt_scheduling": "staffing",
    "nurturing": "ishangas",
}


@login_required
def home(request):
    """Where signing in, the logo and "take me to my page" go: each role's own first page."""
    login = access.login_for(request.user)
    return redirect(FIRST_PAGE.get(login.role if login else "", "dashboard"))


@access.requires(VIEW)
def dashboard(request):
    today = timezone.localdate()
    owner_map = owners_by_key()
    everything = pending_stages(request.user)

    overdue = decorate(list(everything.filter(due_date__lt=today)), owner_map, today)
    soon = decorate(
        list(
            everything.filter(
                due_date__gte=today, due_date__lte=today + timedelta(days=SOON_DAYS)
            )
        ),
        owner_map,
        today,
    )
    later_count = everything.filter(
        due_date__gt=today + timedelta(days=SOON_DAYS),
        due_date__lte=today + timedelta(days=HORIZON_DAYS),
    ).count()

    by_stage = {}
    for row in overdue + soon:
        by_stage.setdefault(row.process_stage.name, []).append(row)
    grouped = [
        {"stage": name, "rows": rows[:ROWS_PER_STAGE], "total": len(rows)}
        for name, rows in sorted(by_stage.items(), key=lambda item: -len(item[1]))
    ]

    # A centre representative's top job: programs at their centre with no hall yet.
    no_venue = []
    if access.can(request.user, LOCAL):
        no_venue = [
            program
            for program in live_programs(request.user)
            .filter(venue__isnull=True, centre__isnull=False)
            .select_related("program_type", "centre", "centre__region")
            .order_by("start_date")[:60]
            if not lifecycle.ticks(program)["venue"]
        ]

    # Last day gone, never weblisted. The system will not call these Completed on a
    # guess, so somebody has to look: close them, or cancel them if they never ran.
    past_due = (
        access.programs_for(request.user)
        .exclude(status__in=lifecycle.SETTLED)
        .filter(end_date__lt=today, weblisted_at__isnull=True)
        .select_related("program_type", "centre")
        .order_by("-end_date")
    )

    understaffed = [
        program
        for program in live_programs(request.user)
        .filter(start_date__lte=today + timedelta(days=HORIZON_DAYS))
        .select_related("program_type", "centre")
        .prefetch_related("teacher_slots__assignments")
        .order_by("start_date")
        if not program.is_fully_staffed
    ]

    return render(
        request,
        "dashboard.html",
        {
            "nav": "dashboard",
            "today": today,
            "overdue": overdue,
            "soon": soon,
            "later_count": later_count,
            "grouped": grouped,
            "no_venue": no_venue[:12],
            "is_rep": getattr(access.login_for(request.user), "role", "") == "centre_rep",
            "no_venue_more": len(no_venue) > 12,
            "past_due": past_due[:12],
            "past_due_total": past_due.count(),
            "understaffed": understaffed[:12],
            "understaffed_total": len(understaffed),
            "upcoming_count": live_programs(request.user).count(),
            "soon_days": SOON_DAYS,
            "horizon_days": HORIZON_DAYS,
        },
    )


@access.requires(VIEW)
def program_list(request):
    programs = access.programs_for(request.user).select_related(
        "program_type", "program_type__category", "centre", "venue", "language"
    ).prefetch_related("teacher_slots__assignments")

    status = request.GET.get("status", "")
    category = request.GET.get("category", "")
    centre = request.GET.get("centre", "")
    window = request.GET.get("when", "upcoming")
    search = request.GET.get("q", "").strip()
    region, regions = chosen_region(request)

    if region:
        programs = programs.filter(region=region)
    if status:
        programs = programs.filter(status=status)
    if category:
        programs = programs.filter(program_type__category_id=category)
    if centre:
        programs = programs.filter(centre_id=centre)
    if search:
        programs = programs.filter(
            Q(program_type__name__icontains=search)
            | Q(centre__name__icontains=search)
            | Q(venue__name__icontains=search)
        )

    today = timezone.localdate()
    if window == "upcoming":
        programs = programs.filter(start_date__gte=today).order_by("start_date")
    elif window == "past":
        programs = programs.filter(start_date__lt=today).order_by("-start_date")
    else:
        programs = programs.order_by("-start_date")

    if request.GET.get("download") == "xlsx":
        return downloads.programs(programs)
    page = Paginator(programs, 50).get_page(request.GET.get("page"))

    return render(
        request,
        "program_list.html",
        {
            "nav": "programs",
            "can_add": access.can(request.user, ADD),
            "page": page,
            "total": page.paginator.count,
            "statuses": models.Program.Status.choices,
            "categories": models.ProgramCategory.objects.order_by("name"),
            "centres": visible_centres(request.user),
            "regions": regions if regions.count() > 1 else [],
            "selected": {
                "status": status,
                "category": category,
                "centre": centre,
                "region": str(region.pk) if region else "",
                "when": window,
                "q": search,
            },
        },
    )


@access.requires(VIEW)
def program_detail(request, pk):
    program = get_object_or_404(
        models.Program.objects.select_related(
            "program_type", "program_type__category", "centre", "venue", "language"
        ),
        pk=pk,
    )
    access.check_program(request.user, VIEW, program)
    today = timezone.localdate()
    owner_map = owners_by_key()

    stages = list(
        program.stage_statuses.select_related("process_stage").order_by(
            "process_stage__sort_order"
        )
    )
    for stage in stages:
        key = (program.program_type.category_id, stage.process_stage_id)
        stage.owner_names = owner_map.get(key + (None,), []) + owner_map.get(
            key + (program.region_id,), []
        )
        if stage.due_date and stage.status == models.ProgramStageStatus.Status.PENDING:
            days = (stage.due_date - today).days
            stage.days_remaining = days
            stage.urgency = "danger" if days < 0 else "warn" if days <= SOON_DAYS else "quiet"
        else:
            stage.days_remaining = None
            stage.urgency = "quiet"

    slots = list(
        program.teacher_slots.select_related("required_training")
        .prefetch_related(
            Prefetch(
                "assignments",
                queryset=models.Assignment.objects.filter(
                    withdrawn_at__isnull=True
                ).select_related("teacher__person"),
                to_attr="live_assignments",
            ),
            Prefetch(
                "invitations",
                queryset=models.Invitation.objects.filter(
                    status__in=[models.Invitation.Status.DRAFT, models.Invitation.Status.PENDING]
                ).select_related("teacher__person"),
                to_attr="open_invitations",
            ),
        )
        .order_by("sort_order", "pk")
    )
    job_slots = [slot for slot in slots if slot.support_job_id]
    slots = [slot for slot in slots if not slot.support_job_id]
    can_staff = access.can(request.user, STAFF, program)
    jobs = []
    if can_staff:
        for job in program.support_jobs.all():
            job.seat_rows = [slot for slot in job_slots if slot.support_job_id == job.pk]
            job.opt_in = any(slot.opt_in for slot in job.seat_rows)
            job.member = support.group_member(job)
            job.is_over = job.end_date < today
            jobs.append(job)
    if not can_staff:
        # A centre representative, or anybody else who does not staff, sees who is
        # confirmed and nothing else: never a draft, a request still waiting, or a
        # decline. Extra seats nobody is in are not their concern either.
        for slot in slots:
            slot.open_invitations = []
        slots = [slot for slot in slots if slot.is_required or slot.live_assignments]
    drafts = sum(1 for slot in slots + job_slots for inv in slot.open_invitations if inv.is_draft)
    unreachable = notify.unreachable(
        inv.teacher.person for slot in slots + job_slots for inv in slot.open_invitations if inv.is_draft
    ) if drafts else []

    brief = list(
        program.brief_recipients.select_related("person").order_by("sort_order", "pk")
    )

    return render(
        request,
        "program_detail.html",
        {
            "nav": "programs",
            "program": program,
            "ticks": lifecycle.ticks(program),
            "needs_closing": lifecycle.needs_closing(program, today),
            "can_cancel": access.can(request.user, EDIT, program)
            and program.status not in lifecycle.SETTLED,
            "can_restore": access.can(request.user, EDIT, program) and lifecycle.can_restore(program),
            "can_local": access.can(request.user, LOCAL, program)
            and program.status not in lifecycle.SETTLED,
            "awaiting_reconfirm": [s for s in slots for a in s.live_assignments if a.awaiting_reconfirm],
            "can_staff": can_staff,
            "can_edit": access.can(request.user, EDIT, program),
            "can_mark_all": access.can(request.user, EDIT, program) and lifecycle.can_mark_all_done(program),
            "stages": stages,
            "slots": slots,
            "drafts": drafts,
            "unreachable": unreachable,
            "jobs": jobs,
            "can_add_jobs": can_staff and not jobs and support.can_have_jobs(program)
            and program.status != models.Program.Status.CANCELLED,
            "seat_roles": SEAT_ROLES,
            "seats_can_change": seats_can_change(program),
            "is_past": program.end_date < today,
            "can_mark_attendance": can_staff or access.can(request.user, NURTURE),
            "events": (
                program.staffing_events.select_related("teacher__person", "by")[:50]
                if can_staff or access.can(request.user, EDIT, program)
                else []
            ),
            "sessions": program.sessions.select_related("attendance").order_by("session_date"),
            "registration": getattr(program, "registration", None),
            "brief": brief,
            "brief_confirmed": sum(
                1
                for row in brief
                if row.standing == models.BriefRecipient.Standing.CONFIRMED
            ),
            "brief_circulated": any(row.circulated_at for row in brief),
            "brief_expected": len(
                [
                    row
                    for row in briefing.roster(program)
                    if row["person"] and not row["duplicate"] and row["person"].is_active
                ]
            ),
        },
    )


@access.requires(STAFF)
@require_POST
def circulate_brief(request, pk):
    """Send the program brief, or bring every copy of it up to date.

    The same button does both, because they are the same act from where a coordinator
    stands: make everyone's copy say what is true now. Nobody who already holds a card
    is written to twice.
    """
    program = get_object_or_404(
        models.Program.objects.select_related(
            "program_type", "program_type__category", "centre", "venue", "language"
        ),
        pk=pk,
    )
    access.check_program(request.user, STAFF, program)
    try:
        summary = briefing.circulate(program)
    except Exception as exc:  # noqa: BLE001 — reported on screen, not a 500
        logger.exception("could not circulate the brief for program %s", pk)
        messages.error(request, f"The brief could not go out: {exc}")
        return redirect("program_detail", pk=pk)

    parts = []
    if summary["sent"]:
        parts.append(f"{summary['sent']} sent")
    if summary["refreshed"]:
        parts.append(f"{summary['refreshed']} brought up to date")
    if summary["unreachable"]:
        parts.append(
            f"{summary['unreachable']} with no email or Telegram on file — see the "
            f"roster below"
        )
    if summary["failed"]:
        parts.append(f"{summary['failed']} failed")
    if not parts:
        parts.append("nothing to do — every copy was already correct")

    (messages.error if summary["failed"] else messages.success)(
        request, f"Program brief for {summary['people']} people: " + ", ".join(parts) + "."
    )
    return redirect("program_detail", pk=pk)


@access.requires(STAFF)
@require_POST
def record_brief_answer(request, pk):
    """A coordinator entering an answer that arrived by phone or in person."""
    recipient = get_object_or_404(
        models.BriefRecipient.objects.select_related(
            "person",
            "program",
            "program__program_type",
            "program__program_type__category",
            "program__centre",
            "program__venue",
            "program__language",
        ),
        pk=pk,
    )
    access.check_program(request.user, STAFF, recipient.program)
    standing = (
        models.BriefRecipient.Standing.CONFIRMED
        if request.POST.get("decision") == "confirm"
        else models.BriefRecipient.Standing.PROBLEM
    )
    _changed, reply = briefing.answer(
        recipient,
        standing,
        models.BriefRecipient.Channel.WEB,
        note=request.POST.get("note", "").strip()[:200],
    )
    messages.success(request, f"{recipient.person.full_name}: {reply}")
    return redirect("program_detail", pk=recipient.program_id)


@access.requires(EDIT)
@require_POST
def toggle_stage(request, pk):
    stage = get_object_or_404(models.ProgramStageStatus.objects.select_related("program"), pk=pk)
    access.check_program(request.user, EDIT, stage.program)
    if stage.program.status in lifecycle.SETTLED:
        messages.error(
            request,
            f"This program is {stage.program.get_status_display().lower()}, so its milestones are closed.",
        )
        return redirect("program_detail", pk=stage.program_id)
    person = access.person_for(request.user)

    program = stage.program
    weblisting = stage.process_stage.code == lifecycle.WEBLISTING

    if stage.status == models.ProgramStageStatus.Status.DONE:
        stage.mark_pending()
        if weblisting and program.weblisted_at:
            # The weblisted date and this milestone are one fact. Undoing one undoes both.
            program.weblisted_at = None
            program.save(update_fields=["weblisted_at"])
        messages.success(request, f"{stage.process_stage.name} put back to still-to-do.")
    else:
        stage.mark_done(person)
        if weblisting and not program.weblisted_at:
            program.weblisted_at = timezone.now()
            program.save(update_fields=["weblisted_at"])
        messages.success(request, f"{stage.process_stage.name} marked done.")
        if weblisting and not program.is_fully_staffed:
            messages.warning(
                request,
                f"Heads up: this program is weblisted with {program.staffing_summary} "
                "teacher slots filled.",
            )

    # Unticking something that is still true — the venue is on the program, say — is
    # ticked straight back by this, which is right: the milestone follows the fact.
    lifecycle.sync(program)
    return redirect("program_detail", pk=stage.program_id)


@login_required
@require_POST
def stages_all_done(request, pk):
    """Mark every milestone of a program done at once (Devi, Events, Nurturing, Outreach,
    Training: user, 14 Dec 2026)."""
    program = get_object_or_404(models.Program.objects.select_related("program_type__category"), pk=pk)
    access.check_program(request.user, EDIT, program)
    if not lifecycle.can_mark_all_done(program):
        messages.error(request, "Nothing to mark here.")
        return redirect("program_detail", pk=pk)
    done = lifecycle.mark_all_done(program, access.person_for(request.user))
    messages.success(request, f"{done} milestone{'s' if done != 1 else ''} marked done.")
    return redirect("program_detail", pk=pk)


def local_initial(program):
    """The form as it stands today, so the representative changes rather than retypes."""
    venue = program.venue
    coordinators = list(program.coordinators.select_related("person").order_by("pk")[:2])
    initial = {
        "language": program.language_id,
        "start_date": program.start_date,
        "end_date": program.end_date,
        "venue": venue.pk if venue else None,
        "venue_address": venue.address if venue else "",
        "venue_maps_url": venue.maps_url if venue else "",
        "venue_capacity": venue.hall_capacity if venue else None,
        "enrolment_meeting_date": program.enrolment_meeting_date,
        "support_email": program.support_email,
    }
    for n, row in enumerate(coordinators, start=1):
        initial[f"coordinator_{n}_name"] = row.person.full_name
        initial[f"coordinator_{n}_phone"] = row.person.whatsapp_number
    for session in program.sessions.all():
        initial[f"start_{session.pk}"] = session.start_time
        initial[f"end_{session.pk}"] = session.end_time
    return initial


@access.requires(LOCAL)
def program_local(request, pk):
    """The centre representative's screen for one program: venue and local details.

    The representative's top job is the venue, so it comes first. Session timings appear
    only where the admin has allowed representatives to change them for this program
    type — most programs run to fixed hours and must not drift centre by centre.
    """
    program = get_object_or_404(
        models.Program.objects.select_related("program_type", "centre", "venue", "language"),
        pk=pk,
    )
    access.check_program(request.user, LOCAL, program)
    if program.status in lifecycle.SETTLED:
        messages.error(request, f"This program is {program.get_status_display().lower()}, so its details are closed.")
        return redirect("program_detail", pk=pk)

    login = access.login_for(request.user)
    timings_allowed = login.is_admin or program.program_type.cr_can_edit_timings
    sessions = program.sessions.order_by("session_date")
    form = LocalDetailsForm(
        request.POST or None,
        program=program,
        sessions=sessions,
        timings_allowed=timings_allowed,
        initial=local_initial(program),
    )

    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        before = notify.when(program)
        moved = (data["start_date"], data["end_date"]) != (program.start_date, program.end_date)
        said = []
        was = history.snapshot(program)
        try:
            with transaction.atomic():
                if program.centre_id:
                    program.venue = editing.venue_for(
                        program,
                        chosen=data["venue"],
                        new_name=data["new_venue_name"],
                        address=data["venue_address"],
                        maps_url=data["venue_maps_url"],
                        capacity=data["venue_capacity"],
                    )
                program.language = data["language"]
                program.start_date = data["start_date"]
                program.end_date = data["end_date"]
                program.enrolment_meeting_date = data["enrolment_meeting_date"]
                program.support_email = data["support_email"]
                program.save()

                editing.set_coordinators(
                    program,
                    [
                        (data["coordinator_1_name"], data["coordinator_1_phone"]),
                        (data["coordinator_2_name"], data["coordinator_2_phone"]),
                    ],
                )
                if moved:
                    said += editing.dates_changed(program, before)
                linked.follow(program)
                for session in program.sessions.all():
                    key = f"start_{session.pk}"
                    if key in data:
                        session.start_time = data[key]
                        session.end_time = data[f"end_{session.pk}"]
                        session.save(update_fields=["start_time", "end_time"])
                lifecycle.sync(program)
                history.record_changes(program, was, request.user)
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            inviting.refresh_brief(program)
            messages.success(request, " ".join(["Saved."] + said))
            return redirect("program_detail", pk=pk)

    return render(
        request,
        "program_local.html",
        {
            "nav": "programs",
            "program": program,
            "form": form,
            "timings_allowed": timings_allowed,
        },
    )


def reconfirm_response(request, token, decision):
    """The two links in a "your program's dates changed" message. No sign-in, by design.

    Same reasoning as the invitation links: answering must not wait on signing in. GET
    asks, POST records — a link preview must not free somebody's place.
    """
    assignment = get_object_or_404(
        models.Assignment.objects.select_related(
            "teacher__person", "teacher_slot__program__program_type", "teacher_slot__program__centre"
        ),
        reconfirm_token=token,
    )
    can_come = decision == "yes"
    if request.method != "POST":
        return render(
            request,
            "reconfirm_response.html",
            {"assignment": assignment, "can_come": can_come, "asking": True},
        )
    applied, reply = editing.record_reconfirm(assignment, can_come)
    return render(
        request,
        "reconfirm_response.html",
        {"assignment": assignment, "can_come": can_come, "asking": False, "reply": reply},
    )


def addable(user):
    """The program types and centres this person may add programs for."""
    login = access.login_for(user)
    types = models.ProgramType.objects.filter(is_active=True).select_related("category")
    type_ids = login.program_type_ids() if login else set()
    if type_ids is not None:
        types = types.filter(pk__in=type_ids)
    return types.order_by("category__name", "name"), visible_centres(user)


@access.requires(ADD)
def add_programs(request):
    """Add one program, or the same program at many centres on many dates.

    Two steps on purpose. The first works out the list — every centre on every date, with
    anything already at that centre on those days called out — and saves nothing. The
    second adds exactly the rows that are still ticked. A pattern that produces forty
    programs deserves forty seconds of looking before it is real.
    """
    types, centres = addable(request.user)
    form = AddProgramsForm(
        request.POST or None,
        program_types=types,
        centres=centres,
        regions=access.regions_for(request.user),
    )
    rows = None

    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        rows = scheduling.preview(
            data["program_type"], data["centres"], data["starts"], data["duration_days"]
        )
        for row in rows:
            row.allowed = access.can(
                request.user,
                ADD,
                models.Program(
                    program_type=data["program_type"], centre=row.centre, region=data["region"]
                ),
            )
        if request.POST.get("step") == "add":
            chosen = set(request.POST.getlist("row"))
            wanted = [row for row in rows if row.key in chosen and row.allowed]
            if not wanted:
                messages.error(request, "Nothing was ticked, so nothing was added.")
            else:
                created = scheduling.create(
                    data["program_type"], wanted, language=data["language"], region=data["region"],
                    wave=data.get("wave"),
                )
                messages.success(
                    request,
                    f"Added {len(created)} program(s) of {data['program_type'].name}. "
                    "Each has its days, teacher slots and milestones, and the centre "
                    "representatives will be asked for a venue.",
                )
                return redirect("program_list")

    return render(
        request,
        "add_programs.html",
        {
            "nav": "programs",
            "form": form,
            "rows": rows,
            "clash_count": sum(1 for row in rows or [] if row.clashes),
        },
    )


@access.requires(EDIT)
@require_POST
def close_program(request, pk):
    """A person saying a past program did run, though it was never weblisted."""
    program = get_object_or_404(models.Program, pk=pk)
    access.check_program(request.user, EDIT, program)
    if not lifecycle.needs_closing(program):
        messages.error(request, "Only a program whose last day has passed can be closed here.")
        return redirect("program_detail", pk=pk)
    models.Program.objects.filter(pk=pk).update(status=models.Program.Status.COMPLETED)
    history.log(program, history.Kind.CLOSED, "It ran, though it was never weblisted.", request.user)
    messages.success(request, f"{program.type_label} marked completed.")
    return redirect("program_detail", pk=pk)


@access.requires(EDIT)
@require_POST
def cancel_program(request, pk):
    """Cancel a program. Its teachers are freed and told at once.

    Programs are always cancelled rather than deleted, so the record of what was planned
    and what happened to it survives.
    """
    program = get_object_or_404(models.Program, pk=pk)
    access.check_program(request.user, EDIT, program)
    if program.status in {models.Program.Status.CANCELLED, models.Program.Status.COMPLETED}:
        messages.error(request, f"This program is already {program.get_status_display().lower()}.")
        return redirect("program_detail", pk=pk)
    freed = lifecycle.cancel(program, user=request.user)
    messages.success(
        request,
        f"{program.type_label} cancelled. {freed['teachers']} teacher(s) freed and "
        f"told; {freed['invitations']} open invitation(s) taken back.",
    )
    return redirect("program_detail", pk=pk)


@access.requires(EDIT)
@require_POST
def restore_program(request, pk):
    """Bring a cancelled program back. Its teachers are asked again, not put straight back."""
    program = get_object_or_404(models.Program, pk=pk)
    access.check_program(request.user, EDIT, program)
    if not lifecycle.can_restore(program):
        messages.error(request, "Only a cancelled program that has not happened yet can be brought back.")
        return redirect("program_detail", pk=pk)
    result = lifecycle.restore(program, user=request.user)
    said = f"{program.type_label} is back on."
    if result["asked"]:
        said += f" Asked {len(result['asked'])} teacher(s) whether they can still come: {', '.join(result['asked'])}."
    if result["not_back"]:
        said += (
            f" Not put back, as they are busy or away those days: {', '.join(result['not_back'])}. "
            "Their seats are open."
        )
    messages.success(request, said)
    return redirect("program_detail", pk=pk)


@access.requires(STAFF)
def teacher_add(request):
    """Add a new teacher to one of your regions (staffing coordinators, 14 Dec 2026).

    Only into a region the coordinator works in, with a home centre there. Nobody is
    added twice: the same email or phone already on file is named instead. Their login
    is made the first time they ask for a sign-in link, as for every teacher.
    """
    from .forms import AddTeacherForm

    regions = access.regions_for(request.user)
    centres = visible_centres(request.user).filter(region__in=regions)
    form = AddTeacherForm(request.POST or None, regions=regions, centres=centres)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        with transaction.atomic():
            person = models.Person.objects.create(
                full_name=data["full_name"], email=data["email"], whatsapp_number=data["whatsapp_number"]
            )
            teacher = models.Teacher.objects.create(
                person=person,
                commitment=data["commitment"],
                serving_region=data["serving_region"],
                home_centre=data["home_centre"],
                current_city=data["current_city"],
                # Long-standing unless a recent training date says otherwise.
                experienced_override=data["trained_on"] is None,
                notes=f"Added by {access.person_for(request.user) or request.user.get_username()} on {timezone.localdate():%d %b %Y}.",
            )
            teacher.languages.set(data["languages"])
            trainings = list(data["trainings"])
            ladder = [t for t in trainings if t.kind == models.Training.Kind.LADDER]
            latest = max(ladder, key=lambda t: t.rank or 0) if ladder else (trainings[0] if trainings else None)
            for training in trainings:
                models.TeacherTraining.objects.create(
                    teacher=teacher, training=training,
                    trained_on=data["trained_on"] if training == latest else None,
                )
        messages.success(request, f"{person.full_name} added. They can be placed now; they sign in with their email.")
        return redirect("teacher_detail", pk=teacher.pk)
    already = getattr(form, "already", None)
    return render(
        request,
        "teacher_add.html",
        {
            "nav": "teachers",
            "form": form,
            "already": already,
            "already_teacher": getattr(already, "teacher", None) if already else None,
        },
    )


@access.requires(STAFF)
def teacher_list(request):
    teachers = (
        access.teachers_for(request.user)
        .select_related("person", "home_centre", "serving_region")
        .prefetch_related("trainings", "languages")
        .annotate(n_assignments=Count("assignments", distinct=True))
    )

    training = request.GET.get("training", "")
    centre = request.GET.get("centre", "")
    search = request.GET.get("q", "").strip()
    region, regions = chosen_region(request)

    if region:
        teachers = teachers.filter(serving_region=region)
    if training:
        teachers = teachers.filter(trainings__id=training)
    if centre:
        teachers = teachers.filter(home_centre_id=centre)
    if search:
        teachers = teachers.filter(person__full_name__icontains=search)

    if request.GET.get("download") == "xlsx":
        return downloads.teachers(teachers.order_by("person__full_name"))
    page = Paginator(teachers.order_by("person__full_name"), 60).get_page(
        request.GET.get("page")
    )

    return render(
        request,
        "teacher_list.html",
        {
            "nav": "teachers",
            "page": page,
            "total": page.paginator.count,
            "trainings": models.Training.objects.order_by("kind", "rank", "name"),
            "centres": visible_centres(request.user).filter(region__isnull=False),
            "regions": regions if regions.count() > 1 else [],
            "selected": {
                "training": training,
                "centre": centre,
                "region": str(region.pk) if region else "",
                "q": search,
            },
            "missing_email": access.teachers_for(request.user).filter(person__email="").count(),
        },
    )


@access.requires_any(STAFF, NURTURE)
def teacher_detail(request, pk):
    """One teacher: what they are qualified for, and what they are committed to.

    Withdrawn assignments are left out entirely — a slot someone stepped away from is
    not their program any more, and showing it would overstate their load. Past
    programs are kept for context but sit below the upcoming ones and are capped,
    because the question this page exists to answer is "what have they got coming up".
    """
    teacher = get_object_or_404(
        access.teachers_for(request.user)
        .select_related("person", "home_centre", "serving_region")
        .prefetch_related("trainings", "languages"),
        pk=pk,
    )
    today = timezone.localdate()

    # Only the programs this coordinator may see. The roster is shared — staffing needs
    # everyone — but a coordinator for Noida learns nothing about Lucknow's programs here.
    assignments = models.Assignment.objects.filter(
        teacher=teacher,
        withdrawn_at__isnull=True,
        teacher_slot__program__in=access.programs_for(request.user),
    ).select_related(
        "teacher_slot",
        "teacher_slot__program",
        "teacher_slot__program__program_type",
        "teacher_slot__program__program_type__category",
        "teacher_slot__program__centre",
        "teacher_slot__program__venue",
    )

    # Split in Python rather than with two queries: the set is small, and one pass
    # keeps "upcoming" and "past" defined by the same date in the same place.
    upcoming, past = [], []
    for assignment in assignments:
        program = assignment.teacher_slot.program
        bucket = upcoming if program.start_date >= today else past
        bucket.append(assignment)
    upcoming.sort(key=lambda a: a.teacher_slot.program.start_date)
    past.sort(key=lambda a: a.teacher_slot.program.start_date, reverse=True)

    return render(
        request,
        "teacher_detail.html",
        {
            "nav": "teachers",
            "teacher": teacher,
            "today": today,
            "year": (
                progress.for_teacher(teacher, today)
                if progress.tracked(models.Teacher.objects.filter(pk=teacher.pk)).exists()
                else None
            ),
            "notes": teacher.care_notes.select_related("by")[:20],
            "can_nurture": access.can(request.user, NURTURE),
            "can_mark_attendance": access.can(request.user, STAFF) or access.can(request.user, NURTURE),
            "upcoming": upcoming,
            "past": past[:PAST_PROGRAMS_SHOWN],
            "past_total": len(past),
            "blackouts": teacher.blackouts.filter(end_date__gte=today).order_by("start_date"),
            "opt_outs": teacher.opt_outs.filter(program__end_date__gte=today).select_related(
                "program__program_type", "program__centre"
            ),
            "chat": teacher.person.chat_accounts.filter(
                provider=models.ChatAccount.Provider.TELEGRAM
            ).first(),
            "ie_choices": models.Teacher.IePreference.choices,
            "region_centres": models.Centre.objects.filter(region=teacher.serving_region_id, is_active=True).order_by("name"),
            "nearby_default": teacher.home_centre.nearby.order_by("name") if teacher.home_centre_id else [],
        },
    )


# ---------------------------------------------------------------------------- staffing


@access.requires(STAFF)
def staffing(request):
    """Today: what needs a staffing coordinator now, then every seat still empty.

    First the problems, each with its fix beside it — emergency pull-outs, programs
    coming up that are short after sending, and requests nobody has answered — then the
    full list of empty required seats, soonest first. Seats on programs that have
    already started are left out: filling them is a phone call, not a workflow.
    """
    mine = access.programs_for(request.user)
    def draft_in(slot):
        return slot.invitations.filter(status=models.Invitation.Status.DRAFT).select_related("teacher__person").first()

    emergencies = list(inviting.open_emergencies(mine))
    for row in emergencies:
        row.draft = draft_in(row.teacher_slot)
        row.best = [] if row.draft else inviting.best_free(row.teacher_slot)
    short = list(inviting.short_seats(mine)[:40])
    for slot in short:
        slot.draft = draft_in(slot)
        slot.best = [] if slot.draft else inviting.best_free(slot)
    unanswered = inviting.unanswered(mine)

    slots = list(
        inviting.slots_needing_attention()
        .filter(program__in=mine)[:200]
    )
    today = timezone.localdate()
    for slot in slots:
        slot.days_away = (slot.program.start_date - today).days
        slot.pending = slot.invitations.filter(
            status__in=[models.Invitation.Status.DRAFT, models.Invitation.Status.PENDING]
        ).select_related("teacher__person").first()

    pt = None
    if access.can(request.user, access.PTPLAN):
        from .autoplan import today as pt_today

        login = access.login_for(request.user)
        pt = pt_today.sections(mine, login.region_ids())

    soon = models.Assignment.objects.filter(
        teacher_slot__program__in=mine,
        teacher_slot__program__start_date__gte=today,
        teacher_slot__program__start_date__lte=today + timedelta(days=42),
        withdrawn_at__isnull=True,
    ).exclude(teacher_slot__program__status=models.Program.Status.CANCELLED).select_related("teacher__person")
    return render(
        request,
        "staffing.html",
        {
            "nav": "staffing",
            "unreachable": notify.unreachable(a.teacher.person for a in soon),
            "pt": pt,
            "emergencies": emergencies,
            "short": short,
            "unanswered": unanswered,
            "slots": slots,
            "awaiting_reply": models.Invitation.objects.filter(
                status=models.Invitation.Status.PENDING,
                teacher_slot__program__in=access.programs_for(request.user),
            ).count(),
            # An empty board means one of two very different things — everything is
            # staffed, or most programs have no slots to staff. Say which.
            "programs_without_slots": live_programs(request.user)
            .filter(teacher_slots__isnull=True)
            .count(),
        },
    )


POOL_WORDS = {"full_time": ("full-timers", "part-timers"), "part_time": ("part-timers", "full-timers")}


def pool_switch(slot, everyone):
    """What the "show the others too" switch says on a seat's pick list, or None for a
    seat open to anyone. A support seat lists part-timers, an IE program's first
    Supporting seat full-timers; the switch adds the rest (user, 14 Dec 2026)."""
    words = POOL_WORDS.get(slot.meant_for)
    if words is None:
        return None
    return {"meant": words[0], "other": words[1], "everyone": everyone}


@access.requires(STAFF)
def slot_detail(request, pk):
    """One slot, its candidates in order, and the button that invites one of them."""
    slot = get_object_or_404(
        models.TeacherSlot.objects.select_related(
            "program",
            "program__program_type",
            "program__program_type__category",
            "program__centre",
            "program__venue",
            "program__language",
            "required_training",
        ),
        pk=pk,
    )
    access.check_program(request.user, STAFF, slot.program)

    everyone = request.GET.get("everyone") == "1"
    candidates = inviting.rank_candidates(slot, everyone=everyone)
    for row in candidates:
        row["note"] = inviting.availability_note(row)
        row["can_invite"] = not row["clashes"]
        row["needs_reason"] = row["blacked_out"] or row["opted_out"] is not None
        # Red: cannot be placed. Amber: can be, but something is worth knowing first.
        row["tone"] = (
            "danger" if not row["can_invite"] else "ok" if row["note"] == "free" else "warn"
        )
        row["reachable"] = channels.reachable_on(row["teacher"].person)
    last = inviting.last_programs([row["teacher"].pk for row in candidates[:40]])
    for row in candidates[:40]:
        row["last"] = last.get(row["teacher"].pk)

    return render(
        request,
        "slot_detail.html",
        {
            "nav": "staffing",
            "slot": slot,
            "program": slot.program,
            "candidates": candidates[:40],
            "candidate_total": len(candidates),
            "pool": pool_switch(slot, everyone),
            "assigned": slot.assigned_teacher,
            "pending": slot.invitations.filter(
                status=models.Invitation.Status.PENDING
            ).select_related("teacher__person").first(),
            "draft": slot.invitations.filter(
                status=models.Invitation.Status.DRAFT
            ).select_related("teacher__person").first(),
            "history": slot.invitations.exclude(status=models.Invitation.Status.DRAFT)
            .select_related("teacher__person")
            .order_by("-sent_at")[:10],
        },
    )


PICK_SHOWN = 10


def matches(teacher, query):
    """Whether a search box's words all appear in the teacher's name, city or centre."""
    if not query:
        return True
    haystack = " ".join(
        [teacher.person.full_name, teacher.current_city or "", str(teacher.home_centre or "")]
    ).lower()
    return all(word in haystack for word in query.lower().split())


def pick_query(request, **changes):
    """The pop-up's own address with its search, page and origin, changed as asked."""
    query = request.GET.copy()
    query.pop("next", None)
    for key, value in changes.items():
        if value in (None, ""):
            query.pop(key, None)
        else:
            query[key] = value
    return query.urlencode()


@access.requires(STAFF)
def slot_pick(request, pk):
    """The seat pop-up on the planner: who is in the seat, or everyone who could be.

    A fragment, not a page — the planner opens it in a pop-up and its buttons post
    straight back to the planner. Everybody the rules allow on the seat is listed, best
    first, ten to a page, with a search box; people already on another program those
    days come last, greyed, so nobody seems to be missing.
    """
    slot = get_object_or_404(
        models.TeacherSlot.objects.select_related(
            "program", "program__program_type", "program__centre", "program__language",
            "program__part_of__program_type", "required_training", "support_job",
        ),
        pk=pk,
    )
    access.check_program(request.user, STAFF, slot.program)
    back = safe_next(request) or reverse("plan")
    from_program = request.GET.get("from") == "program"
    assignment = slot.assignments.filter(withdrawn_at__isnull=True).select_related("teacher__person").first()
    open_invitation = (
        slot.invitations.filter(status__in=[models.Invitation.Status.DRAFT, models.Invitation.Status.PENDING])
        .select_related("teacher__person")
        .first()
    )
    query = request.GET.get("q", "").strip()[:60]
    everyone = request.GET.get("everyone") == "1"
    page, candidates, total, busy = None, [], 0, 0
    if assignment is None and (open_invitation is None or open_invitation.is_draft):
        ranked = inviting.rank_candidates(slot, everyone=everyone)
        total = len(ranked)
        busy = sum(1 for row in ranked if row["clashes"])
        found = [row for row in ranked if matches(row["teacher"], query)]
        page = Paginator(found, PICK_SHOWN).get_page(request.GET.get("page"))
        candidates = list(page.object_list)
        last = inviting.last_programs([row["teacher"].pk for row in candidates])
        for row in candidates:
            row["note"] = inviting.availability_note(row)
            row["tone"] = "danger" if row["clashes"] else "ok" if row["note"] == "free" else "warn"
            row["needs_reason"] = row["blacked_out"] or row["opted_out"] is not None
            row["last"] = last.get(row["teacher"].pk)
            row["reachable"] = channels.reachable_on(row["teacher"].person)
            row["is_draft_here"] = open_invitation is not None and open_invitation.teacher_id == row["teacher"].pk
    can_remove = (
        assignment is None
        and open_invitation is None
        and not slot.support_job_id
        and seats_can_change(slot.program)
        and not slot.assignments.exists()
    )
    return render(
        request,
        "_slot_pick.html",
        {
            "slot": slot,
            "program": slot.program,
            "assignment": assignment,
            "open_invitation": open_invitation,
            "candidates": candidates,
            "page": page,
            "query": query,
            "total": total,
            "busy": busy,
            "back": back,
            "from_program": from_program,
            "follows": linked.follows_automatically(slot),
            "can_remove": can_remove,
            "pool": pool_switch(slot, everyone),
            "switch_query": pick_query(request, everyone="" if everyone else "1", page=""),
            # From a program's pop-up, come back to it after placing or removing.
            "reopen": reverse("program_pick", args=[slot.program_id]) if from_program else "",
            "prev_query": pick_query(request, page=page.previous_page_number()) if page and page.has_previous() else "",
            "next_query": pick_query(request, page=page.next_page_number()) if page and page.has_next() else "",
        },
    )


@access.requires(STAFF)
@require_POST
def invite(request, pk):
    slot = get_object_or_404(models.TeacherSlot.objects.select_related("program"), pk=pk)
    access.check_program(request.user, STAFF, slot.program)
    teacher = get_object_or_404(access.teachers_for(request.user), pk=request.POST.get("teacher"))
    try:
        invitation = inviting.place(
            slot,
            teacher,
            by=access.person_for(request.user),
            override_reason=request.POST.get("reason", ""),
        )
    except ValueError as exc:
        messages.error(request, str(exc))
    else:
        if invitation.is_draft:
            messages.success(
                request,
                f"{teacher.person.full_name} placed as a draft. They will not hear about it "
                "until you press Send invite.",
            )
        else:
            routes = channels.reachable_on(teacher.person)
            where = " and ".join(routes) if routes else "nowhere — no email or Telegram on file"
            messages.success(
                request,
                f"{teacher.person.full_name} asked, by {where}. "
                f"They have until {timezone.localtime(invitation.deadline_at):%d %b, %I:%M %p}.",
            )
    return redirect(safe_next(request) or reverse("slot_detail", args=[slot.pk]))


@access.requires(STAFF)
@require_POST
def withdraw_invitation(request, pk):
    invitation = get_object_or_404(models.Invitation, pk=pk)
    access.check_program(request.user, STAFF, invitation.program)
    was_draft = invitation.is_draft
    slot_id = invitation.teacher_slot_id
    try:
        inviting.withdraw_invitation(invitation, by=access.person_for(request.user))
    except ValueError as exc:
        messages.error(request, str(exc))
    else:
        name = invitation.teacher.person.full_name
        messages.success(
            request, f"{name} taken off the draft." if was_draft else f"Invitation to {name} withdrawn."
        )
    return redirect(safe_next(request) or reverse("slot_detail", args=[slot_id]))


@access.requires(STAFF)
@require_POST
def record_reply(request, pk):
    """A coordinator entering an answer that arrived by phone or in person."""
    invitation = get_object_or_404(models.Invitation, pk=pk)
    access.check_program(request.user, STAFF, invitation.program)
    accepted = request.POST.get("decision") == "accept"
    reason = request.POST.get("reason", "").strip()
    if not accepted and not reason:
        messages.error(request, "Write down why they declined — staffing will want to know.")
        return redirect("slot_detail", pk=invitation.teacher_slot_id)
    applied, reply = inviting.record_response(
        invitation, accepted=accepted, channel=models.Invitation.Channel.WEB, reason=reason
    )
    (messages.success if applied else messages.error)(request, reply)
    return redirect("slot_detail", pk=invitation.teacher_slot_id)


@access.requires(STAFF)
@require_POST
def build_shortlist(request, pk):
    slot = get_object_or_404(models.TeacherSlot.objects.select_related("program"), pk=pk)
    access.check_program(request.user, STAFF, slot.program)
    person = access.person_for(request.user)
    entries = inviting.build_shortlist(slot, added_by=person)
    messages.success(
        request,
        f"Shortlist rebuilt — {len(entries)} candidates, best first."
        if entries
        else "No candidate passes the training and language requirements for this slot.",
    )
    return redirect("slot_detail", pk=slot.pk)


# ------------------------------------------------------------------- a teacher's own


@login_required
def my_programs(request):
    """A teacher's own page: what they are on, what they have been asked, who else is on it.

    Built for one person looking at their own week, so everything is about them: the
    programs ahead, with every other teacher and coordinator and how to reach them;
    invitations still waiting on their answer; and what they have already taught.
    """
    login = access.login_for(request.user)
    teacher = login.teacher if login else None
    if teacher is None:
        return redirect("dashboard")
    today = timezone.localdate()

    assignments = (
        models.Assignment.objects.filter(teacher=teacher, withdrawn_at__isnull=True)
        .select_related(
            "teacher_slot",
            "teacher_slot__support_job",
            "teacher_slot__program",
            "teacher_slot__program__program_type",
            "teacher_slot__program__centre",
            "teacher_slot__program__venue",
            "teacher_slot__program__language",
        )
        .order_by("teacher_slot__program__start_date")
    )
    upcoming, past = [], []
    for assignment in assignments:
        program = assignment.teacher_slot.program
        if program.status == models.Program.Status.CANCELLED:
            continue
        if assignment.teacher_slot.support_job_id:
            # An online support job: its own dates, and nobody else's roster to show.
            if assignment.teacher_slot.ends >= today:
                assignment.others = []
                upcoming.append(assignment)
            else:
                past.append(assignment)
            continue
        if program.end_date >= today:
            assignment.others = [
                row
                for row in briefing.roster(program)
                if not row["duplicate"]
                and not (row["person"] and row["person"].pk == teacher.pk)
            ]
            upcoming.append(assignment)
        else:
            past.append(assignment)
    past.reverse()

    return render(
        request,
        "my_programs.html",
        {
            "nav": "mine",
            "teacher": teacher,
            "upcoming": upcoming,
            "past": past[:PAST_PROGRAMS_SHOWN],
            "past_total": len(past),
            "invitations": inviting.open_invitations_for(teacher),
            "feedback_owed": feedback.missing()
            .filter(assignment__teacher=teacher)
            .select_related("assignment__teacher_slot__program__program_type", "assignment__teacher_slot__program__centre"),
            "year": (
                progress.for_teacher(teacher, today)
                if progress.tracked(models.Teacher.objects.filter(pk=teacher.pk)).exists()
                else None
            ),
            **views_plan.my_plan_context(teacher, today),
        },
    )


def parse_day(text):
    from datetime import date

    try:
        return date.fromisoformat((text or "").strip())
    except ValueError:
        return None


def my_dates(request):
    """The old "My dates" page: days away now live on the calendar."""
    return redirect("my_calendar")


@login_required
def my_calendar(request):
    """A teacher's own calendar: the next three months, and where they can't be.

    Every teacher sees the days of note (India's holidays, Isha's lunar days, IYC's
    events), the programs they could take — their own area for part time, the whole
    region for full time — with the ones they are on in colour, and their days away.
    They say no here, never yes: "I can't do this one" on a program, and days away with
    a reason. The planners do the choosing. See :mod:`core.teacher_calendar`.
    """
    login = access.login_for(request.user)
    teacher = login.teacher if login else None
    if teacher is None:
        return redirect("dashboard")
    today = timezone.localdate()
    month = request.POST.get("month") or request.GET.get("month") or ""

    if request.method == "POST":
        action = request.POST.get("action")
        try:
            if action == "add_away":
                start = parse_day(request.POST.get("start"))
                dates.add_away(
                    teacher,
                    start,
                    parse_day(request.POST.get("end")) or start,
                    request.POST.get("reason", ""),
                    request.POST.get("reason_other", ""),
                    request.POST.get("comment", ""),
                    today=today,
                )
                messages.success(request, "Saved. You won't be planned on those days.")
            elif action == "remove_away":
                dates.remove_away(teacher, int(request.POST.get("away") or 0), today=today)
                messages.success(request, "Taken off. You can be planned on those days again.")
            elif action == "opt_out":
                teacher_calendar.opt_out(teacher, int(request.POST.get("program") or 0), request.POST.get("reason", ""), today)
                messages.success(request, "Saved. You won't be planned for that program.")
            elif action == "undo_opt_out":
                teacher_calendar.undo_opt_out(teacher, int(request.POST.get("program") or 0))
                messages.success(request, "Done. You can be planned for that program again.")
            elif action == "take":
                from . import optin

                assignment = optin.take(teacher, int(request.POST.get("seat") or 0), today)
                messages.success(request, f"It's yours: {optin.seat_name(assignment.teacher_slot)}. The coordinators have been told.")
        except ValueError as exc:
            messages.error(request, str(exc))
        back = reverse("my_calendar")
        return redirect(f"{back}?month={month}" if month else back)

    page = teacher_calendar.build(teacher, today)
    months = page["months"]
    shown = next((m for m in months if m["key"] == month), months[0])
    return render(
        request,
        "my_calendar.html",
        {
            "nav": "calendar",
            "teacher": teacher,
            "today": today,
            "months": months,
            "shown": shown,
            "away": page["away"],
            "no_area": page["no_area"],
            "full_time": teacher.commitment != models.Teacher.Commitment.PART_TIME,
            "reasons": models.BlackoutDate.Reason.choices,
            "last_day": page["last"],
        },
    )


@access.requires(STAFF)
@require_POST
def remove_assignment(request, pk):
    """A coordinator takes a teacher off a seat, with a reason. The place opens again."""
    assignment = get_object_or_404(
        models.Assignment.objects.select_related("teacher__person", "teacher_slot__program"),
        pk=pk,
        withdrawn_at__isnull=True,
    )
    program = assignment.teacher_slot.program
    access.check_program(request.user, STAFF, program)
    try:
        inviting.remove(assignment, request.POST.get("reason", ""), by=access.person_for(request.user))
    except ValueError as exc:
        messages.error(request, str(exc))
    else:
        messages.success(
            request, f"{assignment.teacher.person.full_name} taken off. The place is open again."
        )
    return redirect("program_detail", pk=program.pk)


@access.requires(STAFF)
@require_POST
def keep_assignment(request, pk):
    """They can come after all: undo an emergency pull-out."""
    assignment = get_object_or_404(
        models.Assignment.objects.select_related("teacher__person", "teacher_slot__program"), pk=pk
    )
    access.check_program(request.user, STAFF, assignment.teacher_slot.program)
    try:
        inviting.keep(assignment, by=access.person_for(request.user))
    except ValueError as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, f"{assignment.teacher.person.full_name} is back on the program.")
    return redirect(safe_next(request) or reverse("staffing"))


# Seats a coordinator may add to any program, from the planner or the program's page.
# A program type's default seats are only a starting point: a big Inner Engineering may
# want a third supporter, a small one may do with one.
SEAT_ROLES = [
    (models.TeacherSlot.Role.CONDUCTING, "Conducting"),
    (models.TeacherSlot.Role.SUPPORTING, "Supporting"),
    (models.TeacherSlot.Role.OBSERVING, "Observing — a newly trained Ishanga, to learn"),
    (models.TeacherSlot.Role.MONITORING, "Monitoring — watching over a newly trained one"),
]
# Only Conducting counts towards "Staffed". Supporting is nice to have on every program,
# Monthly Satsang included, and a program goes ahead without it (user, 2026-12-12).
# Observing and Monitoring added by hand are welcome too but never leave a program short.
COUNTED_ROLES = {models.TeacherSlot.Role.CONDUCTING}


def seats_can_change(program):
    """A program's seats may change until its last day, unless it was cancelled."""
    return (
        program.status != models.Program.Status.CANCELLED
        and program.end_date >= timezone.localdate()
    )


def new_seat(program, role):
    """Add one seat of this role to a program, needing the training such a seat needs."""
    slots = program.teacher_slots.filter(support_job__isnull=True)
    return models.TeacherSlot.objects.create(
        program=program,
        role=role,
        required_training=inviting.training_for_new_seat(program, role),
        sort_order=(max([s.sort_order for s in slots] or [0]) + 1),
        is_required=role in COUNTED_ROLES,
        # A Supporting seat added to an IE program is an extra one: part-timers take it
        # from their calendar (IEO's are the part-time plan's) (user, 14 Dec 2026).
        opt_in=role == models.TeacherSlot.Role.SUPPORTING and support.is_ie(program) and not support.is_ieo(program),
    )


@access.requires(STAFF)
@require_POST
def add_seat(request, pk):
    """Add a seat to one program."""
    program = get_object_or_404(models.Program, pk=pk)
    access.check_program(request.user, STAFF, program)
    back = safe_next(request) or reverse("program_detail", args=[pk])
    role = request.POST.get("role", "")
    if role not in dict(SEAT_ROLES):
        messages.error(request, "Pick which kind of seat to add.")
        return redirect(back)
    if not seats_can_change(program):
        messages.error(request, "This program is over or cancelled, so its seats stay as they are.")
        return redirect(back)
    if support.is_ieo(program):
        messages.error(request, "An IEO has no seats of its own: it is conducted by IYC. Add seats to its support jobs instead.")
        return redirect(back)
    new_seat(program, role)
    messages.success(request, f"Added a {dict(models.TeacherSlot.Role.choices)[role].lower()} seat.")
    return redirect(back)


@access.requires(STAFF)
@require_POST
def remove_seat(request, pk):
    """Take away an empty seat — a default one too, when a program needs fewer people.

    A seat somebody was ever placed in stays, even if they have since left it: taking
    the seat away would take that record with it.
    """
    slot = get_object_or_404(models.TeacherSlot.objects.select_related("program"), pk=pk)
    access.check_program(request.user, STAFF, slot.program)
    back = safe_next(request) or reverse("program_detail", args=[slot.program_id])
    asked = slot.invitations.filter(
        status__in=[models.Invitation.Status.DRAFT, models.Invitation.Status.PENDING]
    ).exists()
    if not seats_can_change(slot.program):
        messages.error(request, "This program is over or cancelled, so its seats stay as they are.")
    elif slot.assignments.filter(withdrawn_at__isnull=True).exists() or asked:
        messages.error(request, "Somebody is in that seat or being asked for it. Take them off first.")
    elif slot.assignments.exists():
        messages.error(request, "Somebody was placed in that seat before, so it stays as a record.")
    else:
        role = slot.get_role_display().lower()
        slot.delete()
        messages.success(request, f"Removed a {role} seat.")
    return redirect(back)


@access.requires(STAFF)
@require_POST
def send_program(request, pk):
    """Send one program's drafts: each becomes a request, and each Ishanga is told."""
    program = get_object_or_404(models.Program, pk=pk)
    access.check_program(request.user, STAFF, program)
    sent = inviting.send_drafts([program], by=access.person_for(request.user))
    messages.success(
        request,
        f"Sent {len(sent)} request(s) for {program.type_label}, {program.start_date:%d %b}."
        if sent
        else "There were no drafts to send.",
    )
    return redirect(safe_next(request) or reverse("program_detail", args=[pk]))


# ------------------------------------------------------------------- the month planner


def safe_next(request):
    """A ``next`` address on this site to go back to, or ""."""
    target = request.POST.get("next") or request.GET.get("next") or ""
    if target and url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()}):
        return target
    return ""


def month_from(text, today):
    """'2027-03' to the 1st of that month; this month when missing or unreadable."""
    from datetime import date

    try:
        year, month = (int(part) for part in (text or "").split("-"))
        return date(year, month, 1)
    except (TypeError, ValueError):
        return today.replace(day=1)


MONTH_SPANS = (1, 2, 3)


def months_shown(request):
    """How many months the Program view shows at once: 1, 2 or 3."""
    source = request.POST if request.method == "POST" else request.GET
    wanted = source.get("months", "")
    return int(wanted) if wanted.isdigit() and int(wanted) in MONTH_SPANS else 1


def plan_scope(request):
    """The months and program type the planner is looking at, and its programs."""
    today = timezone.localdate()
    source = request.POST if request.method == "POST" else request.GET
    first = month_from(source.get("month"), today)
    after = yearview.add_months(first, months_shown(request))
    in_month = (
        access.programs_for(request.user)
        .filter(start_date__gte=first, start_date__lt=after)
        .exclude(status=models.Program.Status.CANCELLED)
    )
    types = list(
        models.ProgramType.objects.filter(programs__in=in_month)
        .distinct()
        .order_by("category__name", "name")
    )
    chosen = None
    wanted = source.get("type", "")
    if wanted.isdigit():
        chosen = next((t for t in types if t.pk == int(wanted)), None)
    if chosen is None and types:
        satsang = [t for t in types if t.name == "Monthly Satsang"]
        chosen = satsang[0] if satsang else types[0]
    programs = in_month.filter(program_type=chosen) if chosen else in_month.none()
    return first, types, chosen, programs.select_related("program_type", "centre", "language", "part_of__program_type")


SEAT_STATES = {
    "confirmed": "Confirmed",
    "waiting": "Waiting for an answer",
    "draft": "Draft — not sent",
    "short": "Required, nobody asked",
    "empty": "Required, not filled yet",
    "extra": "Extra seat, open",
}


def seat_states(program, sent, slots=None):
    """Each seat on one program, with who is in it and what state it is in.

    The program's own seats unless ``slots`` says otherwise — a support job passes its own.
    """
    seats = []
    if slots is None:
        slots = program.teacher_slots.filter(support_job__isnull=True)
    for slot in slots.order_by("sort_order", "pk").prefetch_related(
        Prefetch(
            "assignments",
            queryset=models.Assignment.objects.filter(withdrawn_at__isnull=True).select_related(
                "teacher__person"
            ),
            to_attr="live",
        ),
        Prefetch(
            "invitations",
            queryset=models.Invitation.objects.filter(
                status__in=[models.Invitation.Status.DRAFT, models.Invitation.Status.PENDING]
            ).select_related("teacher__person"),
            to_attr="open",
        ),
    ):
        who, state = None, None
        if slot.live:
            who, state = slot.live[0].teacher, "confirmed"
        elif slot.open:
            who = slot.open[0].teacher
            state = "draft" if slot.open[0].is_draft else "waiting"
        elif not slot.is_required or slot.opt_in:
            state = "extra"  # opt-in seats are never a must (user, 14 Dec 2026)
        else:
            state = "short" if sent else "empty"
        seats.append({"slot": slot, "who": who, "state": state, "label": SEAT_STATES[state]})
    return seats


def program_state(program, seats, sent, today):
    """One word for where a program's staffing stands — the planner's left column."""
    if program.end_date < today:
        return "done", "Done"
    states = {seat["state"] for seat in seats}
    if not seats:
        return "open", "No seats"
    if "short" in states:
        return "short", "Short"
    if states <= {"empty", "extra"}:
        return "unscheduled", "Not scheduled"
    if "draft" in states:
        return "draft", "Draft"
    if "waiting" in states:
        return "waiting", "Waiting"
    if "empty" in states:
        return "draft", "Part drafted"
    return "confirmed", "Confirmed"


@access.requires(STAFF)
def plan(request):
    """One month, one program type: every program as a row of seats.

    Grey dashed is empty, indigo dashed a draft nobody has seen, amber a request waiting
    for an answer, green confirmed, red a required seat still empty after sending. Tap a
    seat to see who could take it.
    """
    today = timezone.localdate()
    first, types, chosen, programs = plan_scope(request)
    span = months_shown(request)
    rows = []
    draft_total = 0
    for program in programs.order_by("start_date", "centre__name"):
        sent = inviting.is_sent(program)
        seats = seat_states(program, sent)
        state, label = program_state(program, seats, sent, today)
        drafts = sum(1 for seat in seats if seat["state"] == "draft")
        draft_total += drafts
        rows.append(
            {"program": program, "seats": seats, "state": state, "label": label,
             "drafts": drafts, "sent": sent, "editable": seats_can_change(program)}
        )
    last_month = yearview.add_months(first, span - 1)
    return render(
        request,
        "plan.html",
        {
            "nav": "plan",
            "month": first,
            "last_month": last_month,
            "span": span,
            "spans": MONTH_SPANS,
            "previous": yearview.add_months(first, -span),
            "following": yearview.add_months(first, span),
            "types": types,
            "chosen": chosen,
            "rows": rows,
            "draft_total": draft_total,
            "seat_states": SEAT_STATES,
            "seat_roles": SEAT_ROLES,
        },
    )


YEAR_WHO = {"ishangas": "Part-time Ishangas", "full_time": "Full-time teachers", "all": "Everyone"}
YEAR_SORTS = {"name": "Name", "behind": "Most behind target", "least": "Least used", "most": "Most used"}
YEAR_TRAININGS = {"": "Any training", "SATSANG": "Satsang Ishangas", "SPS": "SPS Ishangas"}


def year_window(request, today):
    """The first month of the twelve the Teacher and Centre views show, and the bits
    the page needs to move it: three months back or forward, or jump to a financial year.

    A financial year picked from the list wins; otherwise ``start`` (from the arrows);
    otherwise this financial year.
    """
    from datetime import date

    this_fy = progress.fy_start(today)
    fy = request.GET.get("fy", "")
    if fy.isdigit():
        first = date(int(fy), 4, 1)
    elif request.GET.get("start"):
        first = month_from(request.GET["start"], today)
    else:
        first = date(this_fy, 4, 1)
    months, after = yearview.window(first)

    def moved(count):
        query = request.GET.copy()
        query.pop("fy", None)
        query["start"] = yearview.add_months(first, count).strftime("%Y-%m")
        return query.urlencode()

    return first, {
        "start": first,
        "window_label": f"{first:%b %Y} – {months[-1]:%b %Y}",
        "earlier": moved(-3),
        "later": moved(3),
        "fy": first.year if first.month == 4 else None,
        "fys": [(y, progress.fy_label(y)) for y in range(this_fy - 2, this_fy + 2)],
        "this_fy_label": progress.fy_label(this_fy),
        "current_month": today.replace(day=1),
    }


@access.requires(STAFF)
def plan_year(request):
    """The Teacher view: twelve months, one row per teacher, one column per month.

    For the staffing coordinator's wider view: who is leaned on, who is not asked, who
    is away when, and which months still have empty seats. Tap a cell to see the
    programs in it. The arrows move the months three at a time.
    """
    today = timezone.localdate()
    first, nav = year_window(request, today)
    who = request.GET.get("who", "ishangas")
    who = who if who in YEAR_WHO else "ishangas"
    sort = request.GET.get("sort", "name")
    sort = sort if sort in YEAR_SORTS else "name"
    training = request.GET.get("training", "")
    training = training if training in YEAR_TRAININGS else ""
    centre = request.GET.get("centre", "")

    teachers = yearview.filter_teachers(access.teachers_for(request.user), who, centre, training)
    rows, months = yearview.build(teachers, access.programs_for(request.user), first, today, sort)
    return render(
        request,
        "plan_year.html",
        {
            "nav": "plan",
            **nav,
            "rows": rows,
            "months": months,
            "target_years": yearview.target_years([m.first for m in months], today),
            "who": who,
            "who_label": YEAR_WHO[who],
            "sort": sort,
            "training": training,
            "selected_centre": centre,
            "whos": YEAR_WHO,
            "sorts": YEAR_SORTS,
            "trainings": YEAR_TRAININGS,
            "centres": visible_centres(request.user).filter(region__isnull=False),
            "busy": yearview.BUSY,
            "draft_count": models.Invitation.objects.filter(
                status=models.Invitation.Status.DRAFT,
                teacher_slot__program__in=access.programs_for(request.user).filter(start_date__gte=today),
            ).count(),
        },
    )


@access.requires(STAFF)
def plan_centres(request):
    """The Centre view: twelve months, one row per centre, each program a tag.

    What runs where and when, and how each program's seats stand. Every centre the
    coordinator looks after has a row, so a centre with nothing on stands out.
    """
    today = timezone.localdate()
    first, nav = year_window(request, today)
    programs = access.programs_for(request.user)
    centres = visible_centres(request.user)
    regions = models.Region.objects.filter(
        pk__in=centres.exclude(region__isnull=True).values("region")
    ).order_by("name")
    wanted_region = request.GET.get("region", "")
    region = regions.filter(pk=int(wanted_region)).first() if wanted_region.isdigit() else None
    if region is not None:
        # Online belongs to no region, so it stays, showing this region's online programs.
        centres = centres.filter(Q(region=region) | Q(region__isnull=True))
        programs = programs.filter(region=region)
    types = models.ProgramType.objects.filter(programs__in=programs).distinct().order_by("name")
    wanted = request.GET.get("type", "")
    chosen = types.filter(pk=int(wanted)).first() if wanted.isdigit() else None
    rows, months = yearview.build_centres(centres, programs, first, today, program_type=chosen)
    return render(
        request,
        "plan_centres.html",
        {
            "nav": "plan",
            **nav,
            "rows": rows,
            "months": months,
            "types": types,
            "chosen": chosen,
            "tag_states": yearview.TAG_STATES,
            "can_add": access.can(request.user, ADD),
            "regions": regions if regions.count() > 1 else [],
            "region": region,
        },
    )


@access.requires(STAFF)
def program_pick(request, pk):
    """The Centre view pop-up for one program: its seats, each one tappable to fill.

    A fragment loaded into the planner's pop-up. Tapping a seat swaps in the usual seat
    pop-up, so placing someone works exactly as it does on the Program view.
    """
    program = get_object_or_404(
        access.programs_for(request.user).select_related(
            "program_type", "centre", "language", "part_of__program_type"
        ),
        pk=pk,
    )
    today = timezone.localdate()
    sent = inviting.is_sent(program)
    seats = seat_states(program, sent)
    state, label = program_state(program, seats, sent, today)
    is_over = program.end_date < today
    return render(
        request,
        "_program_pick.html",
        {
            "program": program,
            "seats": seats,
            "state": state,
            "label": label,
            "is_over": is_over,
            "can_staff": not is_over and access.can(request.user, STAFF, program),
            "editable": seats_can_change(program) and access.can(request.user, STAFF, program),
            "seat_roles": SEAT_ROLES,
            "drafts": sum(1 for seat in seats if seat["state"] == "draft"),
            "back": safe_next(request) or reverse("plan_centres"),
        },
    )


@access.requires(ADD)
def centre_add(request, pk):
    """The Centre view pop-up that adds one program at one centre.

    The same two steps as the Add programs page, made small: pick the program and the
    day, see what else is on at that centre then, and only then add it. The first step
    is a GET loaded into the pop-up; the second a POST that reloads the Centre view.
    """
    types, centres = addable(request.user)
    centre = get_object_or_404(centres, pk=pk)
    today = timezone.localdate()
    source = request.POST if request.method == "POST" else request.GET
    first = month_from(source.get("month"), today)
    back = safe_next(request) or f"{reverse('plan_centres')}?start={first:%Y-%m}"
    checking = request.method == "POST" or "program_type" in source
    data = {
        "program_type": source.get("program_type", ""),
        "region": source.get("region", ""),
        "language": source.get("language", ""),
        "duration_days": source.get("duration_days", ""),
        "centres": [str(centre.pk)],
        "mode": scheduling.SPECIFIC,
        "specific_dates": source.get("date", ""),
    }
    form = AddProgramsForm(
        data if checking else None,
        program_types=types,
        centres=centres.filter(pk=centre.pk),
        regions=access.regions_for(request.user),
    )
    row, allowed = None, False
    if checking and form.is_valid():
        picked = form.cleaned_data
        if any(day < today for day in picked["starts"]):
            form.add_error("specific_dates", "That day has already passed.")
        else:
            row = scheduling.preview(
                picked["program_type"], [centre], picked["starts"][:1], picked["duration_days"]
            )[0]
            allowed = access.can(
                request.user,
                ADD,
                models.Program(
                    program_type=picked["program_type"], centre=centre, region=picked["region"]
                ),
            )

    if request.method == "POST":
        if row is None or not allowed or row.duplicate:
            messages.error(
                request,
                "Nothing was added: "
                + ("it is already there." if row is not None and row.duplicate
                   else "your login cannot add that program here." if row is not None
                   else "something in the form was not right. Please try again."),
            )
        else:
            picked = form.cleaned_data
            program = scheduling.create(
                picked["program_type"], [row], language=picked["language"], region=picked["region"],
                wave=picked.get("wave"),
            )[0]
            messages.success(
                request,
                f"Added {program.type_label} at {centre.name} on {program.start_date:%a %d %b}. "
                "Its seats are ready to fill, and the centre representatives will be asked for a venue.",
            )
        return redirect(back)

    month_end = reports.month_end(first.year, first.month)
    return render(
        request,
        "_centre_add.html",
        {
            "centre": centre,
            "month": first,
            "form": form,
            "date": data["specific_dates"],
            "earliest": max(first, today),
            "latest": month_end,
            "ask_region": centre.region_id is None and not form.fields["region"].widget.is_hidden,
            "row": row,
            "allowed": allowed,
            "back": back,
        },
    )


@access.requires(STAFF)
@require_POST
def plan_suggest(request):
    """Fill the month's empty required seats with the best free names, as drafts."""
    first, _types, chosen, programs = plan_scope(request)
    span = months_shown(request)
    made = inviting.suggest_draft(list(programs), by=access.person_for(request.user))
    messages.success(
        request,
        f"Drafted {len(made)} placement(s). Nobody has been told yet — check them, change "
        "any you like, then Send."
        if made
        else "Nothing to draft: every required seat more than two weeks out is already "
        "filled, drafted or asked, or nobody free was found.",
    )
    return redirect(f"{reverse('plan')}?month={first:%Y-%m}&months={span}&type={chosen.pk if chosen else ''}")


@access.requires(STAFF)
def plan_send(request):
    """Drafts not yet sent, each with a tick box: send the ones you are sure of.

    From the Month view it shows that month's drafts for one program type; otherwise
    every draft still ahead. Nobody is asked until their box is ticked and sent.
    """
    today = timezone.localdate()
    if request.GET.get("month"):
        first, _types, chosen, programs = plan_scope(request)
        span = months_shown(request)
        upto = yearview.add_months(first, span - 1)
        scope = f"{chosen.name if chosen else ''} · {first:%B %Y}" + (f" – {upto:%B %Y}" if span > 1 else "")
        back = f"{reverse('plan')}?month={first:%Y-%m}&months={span}&type={chosen.pk if chosen else ''}"
    else:
        programs = access.programs_for(request.user).filter(start_date__gte=today)
        scope = "Everything still ahead"
        back = safe_next(request) or reverse("plan_year")
    drafts = list(inviting.drafts_on(programs.exclude(status=models.Program.Status.CANCELLED)))
    by_person = {}
    for invitation in drafts:
        by_person.setdefault(invitation.teacher, []).append(invitation)
    return render(
        request,
        "plan_send.html",
        {
            "nav": "plan",
            "scope": scope,
            "back": back,
            "drafts": drafts,
            "unreachable": notify.unreachable(invitation.teacher.person for invitation in drafts),
            "by_person": sorted(by_person.items(), key=lambda item: item[0].person.full_name),
        },
    )


def drafts_from(request, ids):
    """The drafts with these ids that this person may send."""
    return list(
        models.Invitation.objects.filter(
            pk__in=[int(i) for i in ids if str(i).isdigit()],
            status=models.Invitation.Status.DRAFT,
            teacher_slot__program__in=access.programs_for(request.user),
        ).select_related("teacher__person", "teacher_slot__program", "teacher_slot__support_job")
    )


def report_sent(request, sent, problems):
    if sent:
        names = ", ".join(inv.teacher.person.full_name for inv in sent[:5])
        more = f" and {len(sent) - 5} more" if len(sent) > 5 else ""
        messages.success(request, f"Invite sent to {names}{more}. Each is asked on Telegram and by email.")
    for problem in problems:
        messages.error(request, f"Not sent — {problem}")
    if not sent and not problems:
        messages.error(request, "Tick at least one draft first.")


@access.requires(STAFF)
@require_POST
def send_invite(request, pk):
    """Send one draft: the person is asked now, on Telegram and by email."""
    invitation = get_object_or_404(models.Invitation, pk=pk)
    access.check_program(request.user, STAFF, invitation.program)
    sent, problems = inviting.send_chosen(drafts_from(request, [pk]), by=access.person_for(request.user))
    if not sent and not problems:
        problems = ["that is no longer a draft."]
    report_sent(request, sent, problems)
    return redirect(safe_next(request) or reverse("slot_detail", args=[invitation.teacher_slot_id]))


@access.requires(STAFF)
@require_POST
def send_selected(request):
    """Send only the drafts that were ticked."""
    chosen = drafts_from(request, request.POST.getlist("invitation"))
    sent, problems = inviting.send_chosen(chosen, by=access.person_for(request.user))
    report_sent(request, sent, problems)
    return redirect(safe_next(request) or reverse("plan_send"))


YEAR_PICK_SHOWN = 10


@access.requires(STAFF)
def year_pick(request, pk):
    """The Year view pop-up for one teacher and one month.

    What they already have that month — drafts with a Send invite button — and the
    programs that month they could be put on: one row per program, with a choice of
    seat (Conducting, Supporting…) and Place. A program with no open seat for them can
    have a Supporting seat added from the same row. Ten to a page, with a search box.
    """
    from datetime import date

    teacher = get_object_or_404(
        access.teachers_for(request.user).select_related("person", "home_centre"), pk=pk
    )
    today = timezone.localdate()
    first = month_from(request.GET.get("month"), today)
    after = date(first.year + (first.month == 12), first.month % 12 + 1, 1)
    programs = access.programs_for(request.user)
    back = safe_next(request) or reverse("plan_year")
    rows, _ = yearview.build([teacher], programs, first, today)
    cell = next((c for c in rows[0].cells if c.month == first), None)
    is_past = after <= today
    query = request.GET.get("q", "").strip()[:60]
    choices = [] if is_past else yearview.open_programs_for(teacher, programs, first, after, today)
    total = len(choices)
    if query:
        words = query.lower().split()
        choices = [
            row for row in choices
            if all(w in f"{row['what']} {row['where']} {row['date']:%a %d %b}".lower() for w in words)
        ]
    page = Paginator(choices, YEAR_PICK_SHOWN).get_page(request.GET.get("page"))
    return render(
        request,
        "_year_pick.html",
        {
            "teacher": teacher,
            "month": first,
            "items": cell.items if cell else [],
            "away": cell.away if cell else False,
            "page": page,
            "choices": list(page.object_list),
            "total": total,
            "query": query,
            "prev_query": pick_query(request, page=page.previous_page_number()) if page.has_previous() else "",
            "next_query": pick_query(request, page=page.next_page_number()) if page.has_next() else "",
            "is_past": is_past,
            "back": back,
        },
    )


@access.requires(STAFF)
@require_POST
def year_place(request, pk):
    """Place a teacher on one program from the Teacher view, in the seat chosen.

    ``seat`` is ``slot:<id>`` for an open seat, or ``new:supporting`` to add a Supporting
    seat and place them in it — in one step, and the seat is not left behind if placing
    them fails. Either way it is a draft until somebody presses Send.
    """
    program = get_object_or_404(models.Program, pk=pk)
    access.check_program(request.user, STAFF, program)
    back = safe_next(request) or reverse("plan_year")
    teacher = get_object_or_404(access.teachers_for(request.user), pk=request.POST.get("teacher"))
    choice = request.POST.get("seat", "")
    kind, _, value = choice.partition(":")
    try:
        with transaction.atomic():
            if kind == "slot" and value.isdigit():
                slot = get_object_or_404(program.teacher_slots, pk=int(value))
            elif kind == "new" and value in dict(SEAT_ROLES):
                if not seats_can_change(program):
                    raise ValueError("This program is over or cancelled, so its seats stay as they are.")
                slot = new_seat(program, value)
            else:
                raise ValueError("Pick which seat to put them in.")
            invitation = inviting.place(
                slot, teacher, by=access.person_for(request.user), override_reason=request.POST.get("reason", "")
            )
    except ValueError as exc:
        messages.error(request, str(exc))
    else:
        added = " (a new seat)" if kind == "new" else ""
        if invitation.is_draft:
            messages.success(
                request,
                f"{teacher.person.full_name} placed as {slot.get_role_display().lower()}{added} on "
                f"{program.type_label}, {program.start_date:%d %b} — a draft. They will not hear "
                "about it until you press Send invite.",
            )
        else:
            messages.success(request, f"{teacher.person.full_name} asked for {program.type_label}{added}.")
    return redirect(back)


# ------------------------------------------------------------------- a teacher pulling out


@login_required
def pull_out(request, pk):
    """A teacher who can no longer come says so, with a reason.

    Within a week of the program this is an emergency, and staffing hears at once on
    every channel. Either way the seat opens for somebody else.
    """
    login = access.login_for(request.user)
    teacher = login.teacher if login else None
    assignment = get_object_or_404(
        models.Assignment.objects.select_related(
            "teacher_slot__program__program_type", "teacher_slot__program__centre"
        ),
        pk=pk,
        withdrawn_at__isnull=True,
    )
    if teacher is None or assignment.teacher_id != teacher.pk:
        raise Http404("No such program.")
    program = assignment.teacher_slot.program
    emergency = inviting.is_emergency(program)
    error = ""
    if request.method == "POST":
        try:
            if not request.POST.get("confirm"):
                raise ValueError("Please tick the box to say you want to pull out.")
            inviting.pull_out(assignment, request.POST.get("reason", ""))
        except ValueError as exc:
            error = str(exc)
        else:
            messages.success(
                request,
                "Thank you for telling us. The team has been told and will find somebody else.",
            )
            return redirect("my_calendar")
    return render(
        request,
        "pull_out.html",
        {"nav": "mine", "assignment": assignment, "program": program, "emergency": emergency, "error": error},
    )


# ------------------------------------------------------------------- Ishangas as people


def tracked_for(user):
    """The part-time Ishangas with targets that this person may see."""
    return progress.tracked(access.teachers_for(user))


def nurture_home(request):
    """The old Nurture page, now part of Ishangas. Kept so old links still land."""
    return redirect(f"{reverse('ishangas')}?view={request.GET.get('list', 'behind')}")


ISHANGA_VIEWS = {
    "behind": "Behind",
    "quiet": "Quiet 90+ days",
    "new": "Newly trained",
    "pulled": "Pulled out lately",
    "all": "Everyone",
}

ISHANGA_HEADINGS = {
    "behind": "Below this year's target — furthest behind first",
    "quiet": "Nothing in 90 days and nothing coming up",
    "new": "Trained within the last year",
    "pulled": "Pulled out or declined in the last four months",
    "all": "Every part-time Ishanga",
}


@access.requires_any(STAFF, NURTURE)
def ishangas(request):
    """Every part-time Ishanga with their year, and the lists of who to reach out to.

    One page for both coordinators. The nurturing coordinator lands on "Behind" and can
    add a note on any row; the staffing coordinator lands on "Everyone" and reads. Both
    can tick people and send them a message by hand — "Thank you for the year".
    """
    today = timezone.localdate()
    can_nurture = access.can(request.user, NURTURE)
    everyone = tracked_for(request.user)
    teachers = everyone
    centre = request.GET.get("centre", "")
    search = request.GET.get("q", "").strip()
    if centre:
        teachers = teachers.filter(home_centre_id=centre)
    if search:
        teachers = teachers.filter(person__full_name__icontains=search)
    rows = progress.for_teachers(teachers, today)
    lists = progress.lists(rows)
    lists["all"] = rows

    which = request.GET.get("view") or ("behind" if can_nurture else "all")
    if which not in ISHANGA_VIEWS:
        which = "all"

    soon = list(
        live_programs(request.user)
        .filter(start_date__lte=today + timedelta(days=30))
        .prefetch_related("teacher_slots")
    )
    return render(
        request,
        "ishangas.html",
        {
            "nav": "ishangas",
            "numbers": {
                "confirmed": sum(1 for p in soon if p.is_fully_staffed),
                "programs": len(soon),
                "active": everyone.count(),
                "away_soon": len(progress.away_ahead(everyone, today=today)),
            },
            "tabs": [(key, label, len(lists[key])) for key, label in ISHANGA_VIEWS.items()],
            "rows": lists[which],
            "which": which,
            "heading": ISHANGA_HEADINGS[which],
            "centres": visible_centres(request.user).filter(region__isnull=False),
            "selected": {"centre": centre, "q": search},
            "messages_ready": models.HandMessage.objects.filter(is_active=True).exists(),
            "can_nurture": can_nurture,
        },
    )


@access.requires_any(STAFF, NURTURE)
@require_POST
def hand_message(request):
    """Send a hand-picked message to the Ishangas ticked on the Ishangas page.

    Two steps: pick the message and see it filled in for the first person; then send.
    Each copy goes on every channel the person can be reached on.
    """
    chosen = [int(x) for x in request.POST.getlist("teacher") if x.isdigit()]
    teachers = list(
        tracked_for(request.user).filter(pk__in=chosen).select_related("person", "serving_region")
    )
    if not teachers:
        messages.error(request, "Tick at least one Ishanga first.")
        return redirect("ishangas")
    options = models.HandMessage.objects.filter(is_active=True)
    message = options.filter(pk=request.POST.get("message") or 0).first() or options.first()
    if message is None:
        messages.error(request, "No message is set up yet. An admin adds them in the back office.")
        return redirect("ishangas")

    def filled(teacher, text):
        return wording.fill(
            text,
            {
                "name": teacher.person.full_name,
                "team": models.places.team_name(teacher.serving_region),
            },
        )

    if request.POST.get("step") == "send":
        sent = 0
        stamp = timezone.now().strftime("%Y%m%d%H%M")
        for teacher in teachers:
            rows = notify.queue_everywhere(
                models.Notification.Kind.BY_HAND,
                teacher.person,
                subject=filled(teacher, message.subject),
                body=filled(teacher, message.body),
                scheduled_for=timezone.now(),
                dedupe_key=f"hand:{message.pk}:{teacher.pk}:{stamp}",
            )
            sent += bool(rows)
        messages.success(request, f"“{message.name}” is on its way to {sent} Ishanga(s).")
        return redirect("ishangas")

    first = teachers[0]
    return render(
        request,
        "hand_message.html",
        {
            "nav": "ishangas",
            "teachers": teachers,
            "options": options,
            "message": message,
            "preview_subject": filled(first, message.subject),
            "preview_body": filled(first, message.body),
        },
    )


def care_target(request, pk):
    teacher = get_object_or_404(access.teachers_for(request.user), pk=pk)
    return teacher, access.person_for(request.user)


@access.requires(NURTURE)
@require_POST
def add_note(request, pk):
    teacher, by = care_target(request, pk)
    text = request.POST.get("text", "").strip()
    if text:
        models.TeacherNote.objects.create(teacher=teacher, text=text[:2000], by=by)
        messages.success(request, "Note added.")
    else:
        messages.error(request, "Write something in the note first.")
    return redirect(safe_next(request) or reverse("teacher_detail", args=[pk]))


@access.requires(NURTURE)
@require_POST
def set_active(request, pk):
    """Make an Ishanga inactive (or active again). A note saying why is required."""
    teacher, by = care_target(request, pk)
    note = request.POST.get("note", "").strip()
    if not note:
        messages.error(request, "Say why — it is kept with their notes.")
        return redirect("teacher_detail", pk=pk)
    active = request.POST.get("active") == "yes"
    teacher.is_active = active
    teacher.save(update_fields=["is_active"])
    models.TeacherNote.objects.create(
        teacher=teacher, by=by, text=f"{'Made active again' if active else 'Made inactive'}: {note}"
    )
    messages.success(
        request,
        f"{teacher.person.full_name} is {'active' if active else 'inactive'}"
        + ("." if active else " — they will not be suggested for any seat."),
    )
    return redirect("teacher_detail", pk=pk)


@access.requires(NURTURE)
@require_POST
def toggle_experienced(request, pk):
    teacher, by = care_target(request, pk)
    teacher.experienced_override = not teacher.experienced_override
    teacher.save(update_fields=["experienced_override"])
    models.TeacherNote.objects.create(
        teacher=teacher,
        by=by,
        text="Marked experienced — no monitor needed on their Monthly Satsangs, and may monitor others."
        if teacher.experienced_override
        else "No longer marked experienced.",
    )
    monitoring.sync_for_teacher(teacher)
    messages.success(request, "Saved.")
    return redirect("teacher_detail", pk=pk)


@access.requires_any(STAFF, NURTURE)
@require_POST
def toggle_attendance(request, pk):
    """Did not attend, or did after all. Only for a program that has already happened."""
    assignment = get_object_or_404(
        models.Assignment.objects.select_related("teacher_slot__program", "teacher__person"),
        pk=pk,
        withdrawn_at__isnull=True,
    )
    program = assignment.teacher_slot.program
    access.check_program(request.user, VIEW, program)
    if program.end_date >= timezone.localdate():
        messages.error(request, "Attendance can be marked once the program has happened.")
    else:
        assignment.did_not_attend = not assignment.did_not_attend
        assignment.save(update_fields=["did_not_attend"])
        messages.success(
            request,
            f"{assignment.teacher.person.full_name}: "
            + ("marked as did not attend." if assignment.did_not_attend else "marked as attended."),
        )
    return redirect(safe_next(request) or reverse("program_detail", args=[program.pk]))


@login_required
def my_profile(request):
    """An Ishanga's own details: their phone, and the other centres they will travel to."""
    login = access.login_for(request.user)
    teacher = login.teacher if login else None
    if teacher is None:
        return redirect("dashboard")
    centres = models.Centre.objects.filter(
        region=teacher.serving_region_id, is_active=True
    ).exclude(pk=teacher.home_centre_id) if teacher.serving_region_id else models.Centre.objects.none()
    if request.method == "POST":
        phone = request.POST.get("phone", "").strip()
        if phone and not re.fullmatch(r"\+?[0-9 ()-]{7,20}", phone):
            messages.error(request, "That phone number does not look right.")
        else:
            person = teacher.person
            person.whatsapp_number = phone
            person.save(update_fields=["whatsapp_number"])
            picked = [int(x) for x in request.POST.getlist("centre") if x.isdigit()]
            teacher.additional_centres.set(centres.filter(pk__in=picked))
            messages.success(request, "Saved. Thank you.")
            return redirect("my_programs")
    return render(
        request,
        "my_profile.html",
        {
            "nav": "mine",
            "teacher": teacher,
            "centres": centres.order_by("name"),
            "extra": set(teacher.additional_centres.values_list("pk", flat=True)),
        },
    )


# ------------------------------------------------------------------- IE support jobs


@access.requires(STAFF)
@require_POST
def add_jobs(request, pk):
    """Give an IE program its support jobs, for one added before they existed."""
    program = get_object_or_404(models.Program, pk=pk)
    access.check_program(request.user, STAFF, program)
    made = support.create_jobs(program)
    messages.success(
        request,
        f"Added {len(made)} support job(s)." if made else "This program already has its support jobs.",
    )
    return redirect("program_detail", pk=pk)


@access.requires(STAFF)
@require_POST
def job_seats(request, pk):
    """How many seats one support job has on this program."""
    job = get_object_or_404(models.SupportJob.objects.select_related("program"), pk=pk)
    access.check_program(request.user, STAFF, job.program)
    raw = request.POST.get("seats", "").strip()
    if not raw.isdigit() or not 1 <= int(raw) <= support.MOST_SEATS:
        messages.error(request, f"Give the number of seats as a whole number from 1 to {support.MOST_SEATS}.")
    else:
        seats = support.set_seats(job, int(raw))
        note = "" if seats == int(raw) else " (seats somebody holds or was asked for are kept)"
        messages.success(request, f"{job.label}: {seats} seat(s){note}.")
    return redirect("program_detail", pk=job.program_id)


JOB_TABS = {
    "groups": ("WhatsApp groups", ["whatsapp_group", "pre_step7_group"]),
    "step7": ("Step 7", ["pre_step7_webinar", "step7_proctoring", "step7_poc"]),
    "correction": ("Practice correction support", ["practice_correction"]),
}


@access.requires(STAFF)
def plan_jobs(request):
    """The month's online support jobs — WhatsApp groups, or the Step 7 jobs — and their seats."""
    from datetime import date

    today = timezone.localdate()
    first = month_from(request.GET.get("month"), today)
    after = date(first.year + (first.month == 12), first.month % 12 + 1, 1)
    which = request.GET.get("kind", "groups")
    if which not in JOB_TABS:
        which = "groups"
    jobs = (
        models.SupportJob.objects.filter(
            program__in=access.programs_for(request.user),
            kind__in=JOB_TABS[which][1],
            start_date__lt=after,
            end_date__gte=first,
        )
        .exclude(program__status=models.Program.Status.CANCELLED)
        .select_related("program", "program__program_type", "program__centre")
        .order_by("start_date", "pk")
    )
    rows = [
        {"job": job, "seats": seat_states(job.program, True, slots=job.seats.all()), "member": support.group_member(job)}
        for job in jobs
    ]
    return render(
        request,
        "plan_jobs.html",
        {
            "nav": "plan",
            "month": first,
            "previous": (first - timedelta(days=1)).replace(day=1),
            "following": after,
            "tabs": [(key, label) for key, (label, _) in JOB_TABS.items()],
            "which": which,
            "rows": rows,
            "seat_states": SEAT_STATES,
        },
    )


# ------------------------------------------------------------- monthly schedule, reports


@access.requires(STAFF)
def monthly_schedule(request):
    """Each centre's programs this month with who is confirmed, and a Send to its reps."""
    today = timezone.localdate()
    source = request.POST if request.method == "POST" else request.GET
    first = month_from(source.get("month"), today)
    last = reports.month_end(first.year, first.month)
    programs = access.programs_for(request.user)
    centres = visible_centres(request.user).filter(region__isnull=False)

    if request.method == "POST":
        wanted = request.POST.get("centre", "")
        chosen = centres if wanted == "all" else centres.filter(pk=wanted if wanted.isdigit() else 0)
        sent = sum(reports.send_schedule(centre, first, last, programs) for centre in chosen)
        if sent:
            messages.success(request, f"The {first:%B} schedule is on its way to {sent} centre representative(s).")
        else:
            messages.error(request, "Nothing sent — no programs that month, or no centre representative on file.")
        return redirect(f"{reverse('monthly_schedule')}?month={first:%Y-%m}")

    rows = []
    for centre in centres:
        schedule = reports.schedule_for(centre, first, last, programs)
        if schedule:
            rows.append({"centre": centre, "schedule": schedule, "reps": reports.representatives(centre)})
    return render(
        request,
        "monthly_schedule.html",
        {
            "nav": "programs",
            "month": first,
            "previous": (first - timedelta(days=1)).replace(day=1),
            "following": last + timedelta(days=1),
            "rows": rows,
        },
    )


@access.requires_any(STAFF, NURTURE)
def reports_page(request):
    """A year, a quarter or a month: the summary, by centre, by Ishanga. Downloadable."""
    today = timezone.localdate()
    kind = request.GET.get("by", "year")
    this_fy = progress.fy_start(today)
    year = int(request.GET["year"]) if request.GET.get("year", "").isdigit() else this_fy
    part = int(request.GET["part"]) if request.GET.get("part", "").isdigit() else None
    if kind == "quarter" and part is None:
        part = reports.quarter_of(today)
    if kind == "month" and part is None:
        part = today.month
    first, last, label = reports.period(kind, year, part)
    report = reports.build(
        access.programs_for(request.user), access.teachers_for(request.user), first, last, label, today
    )

    download = request.GET.get("download")
    if download in {"centres", "ishangas"}:
        rows, columns = (
            (report.centres, reports.CENTRE_COLUMNS)
            if download == "centres"
            else (report.ishangas, reports.ISHANGA_COLUMNS)
        )
        response = HttpResponse(reports.as_csv(rows, columns), content_type="text/csv")
        response["Content-Disposition"] = f'attachment; filename="{download}-{label.replace(" ", "-")}.csv"'
        return response

    return render(
        request,
        "reports.html",
        {
            "nav": "reports",
            "report": report,
            "by": kind,
            "year": year,
            "part": part,
            "years": [(y, progress.fy_label(y)) for y in range(this_fy - 3, this_fy + 2)],
            "quarters": [(1, "Q1 · Apr–Jun"), (2, "Q2 · Jul–Sep"), (3, "Q3 · Oct–Dec"), (4, "Q4 · Jan–Mar")],
            "months": [(m, today.replace(day=1, month=m).strftime("%B")) for m in reports.FY_MONTHS],
            "centre_columns": reports.CENTRE_COLUMNS,
            "ishanga_columns": reports.ISHANGA_COLUMNS,
        },
    )


# ---------------------------------------------------------------------------- feedback


FEEDBACK_OPEN_DAYS = 60  # a feedback link stops working this long after the program ends


def feedback_form(request, token):
    """The feedback form after a program. No sign-in, by design — like the invitation links.

    The unguessable token is the authorisation, and all it can do is read and change one
    person's answers about one program. They can come back and edit.
    """
    item = get_object_or_404(
        models.Feedback.objects.select_related(
            "assignment__teacher__person",
            "assignment__teacher_slot__program__program_type",
            "assignment__teacher_slot__program__centre",
        ),
        token=token,
    )
    assignment = item.assignment
    program = assignment.teacher_slot.program
    if assignment.withdrawn_at is not None or program.status == models.Program.Status.CANCELLED:
        return render(request, "feedback_form.html", {"item": item, "program": program, "closed": True})
    # The link is a key with no sign-in, so it does not stay open for ever.
    last_day = (program.end_date or program.start_date) + timedelta(days=FEEDBACK_OPEN_DAYS)
    if timezone.localdate() > last_day:
        return render(request, "feedback_form.html", {"item": item, "program": program, "closed": "expired"})

    values = {**feedback.prefill(assignment), **item.answers}
    errors, saved = {}, False
    if request.method == "POST":
        answers, errors = feedback.clean(assignment, request.POST)
        values = {key: request.POST.get(key, "") for key in request.POST}
        if not errors:
            feedback.record(item, answers)
            saved = True
    return render(
        request,
        "feedback_form.html",
        {
            "item": item,
            "program": program,
            "sections": [
                (key, title, [(q, values.get(q.key, ""), errors.get(q.key)) for q in questions])
                for key, title, questions in feedback.sections_for(assignment)
            ],
            "values": values,
            "errors": errors,
            "saved": saved,
        },
    )


FEEDBACK_TABS = [("review", "To review"), ("all", "All"), ("missing", "Missing")]


@access.requires_any(STAFF, NURTURE)
def feedback_room(request):
    """The reading room: past programs on the left, one program's answers on the right.

    Each question appears once with every Ishanga's answer beneath it; answers that raise
    a flag are shown in red. Nurturing coordinators flag, mark reviewed and reopen;
    staffing coordinators read.
    """
    programs = access.programs_for(request.user)
    chosen_type = request.GET.get("type", "")
    if chosen_type.isdigit():
        programs = programs.filter(program_type_id=chosen_type)
    groups = feedback.by_program(programs)
    tabs = [
        ("review", "To review", [g for g in groups if g.to_review]),
        ("all", "All", groups),
        ("missing", "Missing", [g for g in groups if g.missing]),
    ]
    which = request.GET.get("tab", "review")
    if which not in {key for key, _, _ in tabs}:
        which = "review"
    shown = next(rows for key, _, rows in tabs if key == which)

    selected = None
    program_id = request.GET.get("program", "")
    if program_id.isdigit():
        selected = next((g for g in groups if g.program.pk == int(program_id)), None)
        if selected is None:
            # Not in this filter, or not theirs: look it up among what they may see.
            program = get_object_or_404(programs, pk=program_id)
            selected = next(iter(feedback.by_program(programs.filter(pk=program.pk))), None)
    can_review = access.can(request.user, NURTURE)
    board = answers = None
    if selected is not None:
        board, answers = feedback.board(selected.program)
        if can_review:
            models.Feedback.objects.filter(
                pk__in=[f.pk for f in answers], first_seen_at__isnull=True
            ).update(first_seen_at=timezone.now())
        for row in selected.rows:
            row.flag_labels = feedback.open_flags(row)

    types = models.ProgramType.objects.exclude(
        feedback_form=models.ProgramType.FeedbackForm.NONE
    ).order_by("name")
    return render(
        request,
        "feedback_room.html",
        {
            "nav": "feedback",
            "tabs": [(key, label, len(rows)) for key, label, rows in tabs],
            "which": which,
            "groups": shown,
            "selected": selected,
            "board": board,
            "can_review": can_review,
            "types": types,
            "chosen_type": chosen_type,
        },
    )


@access.requires(NURTURE)
@require_POST
def feedback_review(request, pk):
    """Flag for leadership, mark reviewed (clearing every flag), or reopen."""
    item = get_object_or_404(
        models.Feedback.objects.select_related("assignment__teacher_slot__program"), pk=pk
    )
    program = item.assignment.teacher_slot.program
    access.check_program(request.user, VIEW, program)
    by = access.person_for(request.user)
    action = request.POST.get("action")
    note = request.POST.get("note", "").strip()[:500]
    now = timezone.now()
    if action == "flag":
        item.flag_note, item.flagged_by, item.flagged_at = note, by, now
        item.reviewed_at = None
        messages.success(request, "Flagged for leadership.")
    elif action == "reviewed":
        if not note:
            messages.error(request, "Say what was done — it is kept with the feedback.")
            return redirect(f"{reverse('feedback_room')}?program={program.pk}")
        item.review_note, item.reviewed_by, item.reviewed_at = note, by, now
        messages.success(request, "Marked reviewed.")
    elif action == "reopen":
        item.reviewed_at = None
        messages.success(request, "Reopened.")
    else:
        raise Http404
    item.save(update_fields=[
        "flag_note", "flagged_by", "flagged_at", "review_note", "reviewed_by", "reviewed_at",
    ])
    return redirect(f"{reverse('feedback_room')}?program={program.pk}")


@access.requires(NURTURE)
@require_POST
def feedback_remind(request, pk):
    program = get_object_or_404(access.programs_for(request.user), pk=pk)
    count = feedback.remind_now(program)
    messages.success(request, f"Reminded {count} Ishanga(s)." if count else "Nobody is missing.")
    return redirect(f"{reverse('feedback_room')}?program={program.pk}")


# ------------------------------------------------------------------- signing in by link


def request_sign_in(request):
    """Email or Telegram a one-tap sign-in link to whoever owns this address.

    The reply is the same whether or not the address is known, so the page cannot be
    used to find out who is on the roster. One link per person every five minutes, and
    ten requests an hour from one place (see ``core/signin.py``); past either, the page
    says the same and nothing more is sent.

    The email goes once the page has answered. Sending takes a mail server a second or
    two; if the reply waited for it, a slow reply would mean "this address is ours".
    """
    if request.method == "POST":
        from . import signin

        row = None
        if not signin.too_many_from(signin.client_ip(request)):
            person = signin.person_for_email(request.POST.get("email"))
            if person is not None:
                row = signin.queue_link(person)
        response = render(request, "sign_in_link.html", {"sent": True})
        if row is not None:
            # Run by Django when the response is closed — after it has gone out.
            response._resource_closers.append(lambda: signin.send_queued(row.pk))
        return response
    return render(request, "sign_in_link.html", {"sent": False})


def sign_in(request, uid, token):
    """Use a sign-in link. GET asks; POST signs in.

    Mail clients and chat apps open links to build previews. If opening the link signed
    somebody in, the preview would spend it before the person ever tapped it.
    """
    from django.contrib.auth import login as sign_user_in

    from . import signin

    user = signin.user_from(uid, token)
    if user is None:
        return render(request, "sign_in_link.html", {"spent": True})
    if request.method != "POST":
        return render(request, "sign_in_link.html", {"confirming": True, "who": user})
    sign_user_in(request, user, backend="django.contrib.auth.backends.ModelBackend")
    landing = request.GET.get("next", "")
    if landing and url_has_allowed_host_and_scheme(landing, allowed_hosts={request.get_host()}):
        return redirect(landing)
    return redirect("home")


# ---------------------------------------------------------- answering without a login


def invitation_response(request, token, decision):
    """The accept and decline links in an invitation email. No sign-in, by design.

    Teachers can sign in now, to see their programs and mark their dates — but answering
    one invitation must never wait on that. The unguessable token in the URL is the
    authorisation, and it can only ever do these two things to one invitation.
    """
    invitation = get_object_or_404(
        models.Invitation.objects.select_related(
            "teacher__person",
            "teacher_slot",
            "teacher_slot__program",
            "teacher_slot__program__program_type",
            "teacher_slot__program__centre",
            "teacher_slot__program__venue",
        ),
        token=token,
    )

    # GET only confirms; the change happens on the POST. Mail clients and chat apps
    # fetch links to build previews, and a preview must not accept a program for
    # somebody who has not decided yet.
    if request.method != "POST":
        return render(
            request,
            "invitation_response.html",
            {"invitation": invitation, "decision": decision, "confirming": True},
        )

    reason = request.POST.get("reason", "").strip()
    if decision != "accept" and not reason and invitation.is_open:
        return render(
            request,
            "invitation_response.html",
            {
                "invitation": invitation,
                "decision": decision,
                "confirming": True,
                "error": "Please say why, in a few words — it helps the team plan.",
            },
        )
    applied, reply = inviting.record_response(
        invitation,
        accepted=(decision == "accept"),
        channel=models.Invitation.Channel.EMAIL,
        reason=reason,
    )
    return render(
        request,
        "invitation_response.html",
        {
            "invitation": invitation,
            "decision": decision,
            "confirming": False,
            "applied": applied,
            "reply": reply,
        },
    )


def brief_response(request, token, decision):
    """The Confirm link in a brief that went out by email. No sign-in, by design.

    Same reasoning as the invitation links above: answering must not wait on signing in.
    The unguessable token is the authorisation, and all it can do is set one person's
    standing on one program.
    """
    recipient = get_object_or_404(
        models.BriefRecipient.objects.select_related(
            "person",
            "program",
            "program__program_type",
            "program__program_type__category",
            "program__centre",
            "program__venue",
            "program__language",
        ),
        token=token,
    )
    confirming = decision == "confirm"

    # GET only asks; the change happens on POST. Mail clients and chat apps fetch links
    # to build previews, and a preview must not confirm a program on somebody's behalf.
    if request.method != "POST":
        return render(
            request,
            "brief_response.html",
            {"recipient": recipient, "confirming": confirming, "asking": True},
        )

    _changed, reply = briefing.answer(
        recipient,
        models.BriefRecipient.Standing.CONFIRMED
        if confirming
        else models.BriefRecipient.Standing.PROBLEM,
        models.BriefRecipient.Channel.EMAIL,
        note=request.POST.get("note", "").strip()[:200],
    )
    return render(
        request,
        "brief_response.html",
        {
            "recipient": recipient,
            "confirming": confirming,
            "asking": False,
            "reply": reply,
            "roster": recipient.program.brief_recipients.select_related("person").order_by(
                "sort_order", "pk"
            ),
        },
    )


# ----------------------------------------------------------------------- notifications


@access.requires(ADMIN)
def notification_log(request):
    """What went out, what is queued, and what could not be delivered."""
    rows = models.Notification.objects.select_related("person", "program__program_type")

    status = request.GET.get("status", "")
    kind = request.GET.get("kind", "")
    if status:
        rows = rows.filter(status=status)
    if kind:
        rows = rows.filter(kind=kind)

    page = Paginator(rows.order_by("-scheduled_for"), 60).get_page(request.GET.get("page"))
    counts = {
        row["status"]: row["n"]
        for row in models.Notification.objects.values("status").annotate(n=Count("pk"))
    }

    return render(
        request,
        "notifications.html",
        {
            "nav": "log",
            "settings_tab": "log",
            "page": page,
            "total": page.paginator.count,
            "counts": counts,
            "statuses": models.Notification.Status.choices,
            "kinds": models.Notification.Kind.choices,
            "selected": {"status": status, "kind": kind},
        },
    )


# ---------------------------------------------------------------------- admin settings


@access.requires(ADMIN)
def settings_page(request):
    """Every reminder and timing the admin controls, on one screen, in plain words.

    The values live in the Setting table, as they always have; this is the friendly
    front to it. What is set per program type — default slots, session timings, whether
    the centre may change them — stays on the program type, and is linked from here.
    """
    region, regions = chosen_region(request)
    form = SettingsForm(request.POST or None, initial=SettingsForm.current(region))
    if request.method == "POST" and form.is_valid():
        changed = form.save(region, user=request.user)
        where = f" for {region.name}" if region else ""
        messages.success(
            request,
            f"Saved{where} — {changed} setting(s) changed." if changed else "Nothing had changed.",
        )
        url = reverse("settings_page")
        return redirect(f"{url}?region={region.pk}" if region else url)
    own = (
        set(models.RegionSetting.objects.filter(region=region).values_list("key", flat=True))
        if region
        else set()
    )
    recent = models.SettingChange.objects.select_related("region", "by")
    recent = recent.filter(region=region) if region else recent.filter(region__isnull=True)
    return render(
        request,
        "settings.html",
        {
            "nav": "settings",
            "settings_tab": "timings",
            "form": form,
            "region": region,
            "regions": regions,
            "own_count": len(own),
            "recent_changes": recent[:20],
        },
    )


@access.requires(ADMIN)
def message_templates(request):
    """Every message the system sends, and whether its wording is the admin's own."""
    custom = {
        (row.kind, row.channel)
        for row in models.MessageTemplate.objects.filter(is_active=True)
    }
    rows = [
        {
            "kind": kind,
            "label": spec["label"],
            "audience": spec["audience"],
            "email_custom": (kind, wording.EMAIL) in custom,
            "chat_custom": (kind, wording.CHAT) in custom,
        }
        for kind, spec in wording.MESSAGES.items()
    ]
    return render(request, "message_templates.html", {"nav": "settings", "settings_tab": "wording", "rows": rows})


@access.requires(ADMIN)
def message_template_edit(request, kind, channel):
    """Rewrite one message on one channel, with a live preview on made-up facts."""
    if kind not in wording.MESSAGES or channel not in dict(wording.CHANNELS):
        raise Http404("No such message.")
    spec = wording.MESSAGES[kind]
    row = models.MessageTemplate.objects.filter(kind=kind, channel=channel).first()
    built_in_subject, built_in_body = spec[channel]

    if request.method == "POST" and request.POST.get("action") == "reset":
        if row is not None:
            row.delete()
        messages.success(request, f"{spec['label']} is back to the built-in wording.")
        return redirect("message_template_edit", kind=kind, channel=channel)

    initial = {
        "subject": row.subject if row else built_in_subject,
        "body": row.body if row else built_in_body,
    }
    form = MessageTemplateForm(request.POST or None, kind=kind, channel=channel, initial=initial)
    if request.method == "POST" and request.POST.get("action") == "save" and form.is_valid():
        models.MessageTemplate.objects.update_or_create(
            kind=kind,
            channel=channel,
            defaults={
                "subject": form.cleaned_data["subject"],
                "body": form.cleaned_data["body"],
                "is_active": True,
                "updated_by": access.person_for(request.user),
            },
        )
        messages.success(request, f"Saved. {spec['label']} now uses your wording.")
        return redirect("message_template_edit", kind=kind, channel=channel)

    shown = form.data if form.is_bound else initial
    sample = wording.sample_context(kind)
    return render(
        request,
        "message_template_edit.html",
        {
            "nav": "settings",
            "settings_tab": "wording",
            "kind": kind,
            "channel": channel,
            "channel_label": dict(wording.CHANNELS)[channel],
            "other_channel": wording.CHAT if channel == wording.EMAIL else wording.EMAIL,
            "spec": spec,
            "form": form,
            "custom": row is not None,
            "words": spec["words"].items(),
            "preview_subject": wording.fill(shown.get("subject", ""), sample),
            "preview_body": wording.fill(shown.get("body", ""), sample),
        },
    )


# --------------------------------------------------------------------------- Telegram


@access.requires(STAFF)
@require_POST
def connect_telegram(request, pk):
    """Issue a personal connection link and email it to the teacher.

    The link is shown on screen only for a teacher with no email address on file, for a
    coordinator to paste into WhatsApp by hand. Anyone holding the link can tie their own
    Telegram to this person, so it is never shown when it could simply be emailed.
    """
    teacher = get_object_or_404(
        access.teachers_for(request.user).select_related("person"), pk=pk
    )
    if not channels.telegram_on():
        messages.error(request, "Telegram is on hold — messages go by email for now.")
        return redirect("teacher_detail", pk=pk)

    notification = notify.queue_chat_link(teacher.person)
    account = teacher.person.chat_accounts.filter(
        provider=models.ChatAccount.Provider.TELEGRAM
    ).first()

    if account and account.is_linked:
        messages.info(request, f"{teacher.person.full_name} is already connected.")
    elif account and account.link_token and teacher.person.email:
        messages.success(request, "A connection link has been emailed to them.")
    elif account and account.link_token:
        link = channels.telegram.link_url(account.link_token)
        messages.success(
            request,
            f"They have no email on file, so here is their connection link to send them "
            f"privately: {link}",
        )
    else:
        messages.error(request, "Could not create a connection link.")
    return redirect("teacher_detail", pk=pk)


@csrf_exempt
def telegram_webhook(request, secret):
    """Where Telegram pushes updates in production.

    CSRF exemption is safe and necessary here — Telegram is not a browser and holds no
    cookie. The secret in the path plus the header Telegram echoes back are what prove
    the request came from Telegram; both are checked before the body is even read. The
    header is required: set_telegram_webhook always asks Telegram to send it.
    """
    expected = getattr(settings, "TELEGRAM_WEBHOOK_SECRET", "")
    if not expected or secret != expected:
        return HttpResponseForbidden("no")
    header = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
    if not hmac.compare_digest(header, expected):
        return HttpResponseForbidden("no")
    if request.method != "POST":
        return HttpResponse(status=405)

    try:
        update = json.loads(request.body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return HttpResponse(status=400)

    # Always 200, whatever happens below: an error status makes Telegram redeliver the
    # same update every few seconds for hours. handle_update already contains its own
    # failures; this is the backstop for anything that gets past it.
    try:
        telegram_bot.handle_update(update)
    except Exception:  # noqa: BLE001
        logger.exception("Telegram webhook could not handle update")
    return HttpResponse("ok")

