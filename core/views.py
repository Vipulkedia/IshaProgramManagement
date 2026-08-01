"""Coordinator-facing screens.

The dashboard is the one that matters: it answers "what is due, what is late, and whose
is it" — the question the region's Process and Timelines tab was built to answer by hand.

Milestones are only shown for programs that have not yet happened. A venue confirmation
that fell due for a program which ran three months ago is history, not work.
"""

from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count, Prefetch, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import models

SOON_DAYS = 7
HORIZON_DAYS = 28

# The board is for triage, not for reading end to end. Showing every outstanding
# milestone makes the page unusable; the most urgent handful per stage is what
# anyone acts on today, and the rest are still counted in the totals.
ROWS_PER_STAGE = 20

# A teacher's page is about what they have coming up. History is kept for context —
# "have they taught this before?" — but it is not the reason anyone opens the page.
PAST_PROGRAMS_SHOWN = 15


def live_programs():
    """Programs still ahead of us — the only ones whose milestones are actionable."""
    return models.Program.objects.exclude(
        status__in=[models.Program.Status.COMPLETED, models.Program.Status.CANCELLED]
    ).filter(start_date__gte=timezone.localdate())


def pending_stages():
    return (
        models.ProgramStageStatus.objects.filter(
            status=models.ProgramStageStatus.Status.PENDING,
            program__in=live_programs(),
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
            (owner.program_category_id, owner.process_stage_id), []
        ).append(owner.person.full_name)
    return mapping


def decorate(rows, owner_map, today):
    """Attach display facts a template should not have to work out for itself."""
    for row in rows:
        days = (row.due_date - today).days
        row.days_remaining = days
        row.owner_names = owner_map.get(
            (row.program.program_type.category_id, row.process_stage_id), []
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


@login_required
def dashboard(request):
    today = timezone.localdate()
    owner_map = owners_by_key()
    everything = pending_stages()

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

    understaffed = [
        program
        for program in live_programs()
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
            "understaffed": understaffed[:12],
            "understaffed_total": len(understaffed),
            "upcoming_count": live_programs().count(),
            "soon_days": SOON_DAYS,
            "horizon_days": HORIZON_DAYS,
        },
    )


@login_required
def program_list(request):
    programs = models.Program.objects.select_related(
        "program_type", "program_type__category", "centre", "venue", "language"
    ).prefetch_related("teacher_slots__assignments")

    status = request.GET.get("status", "")
    category = request.GET.get("category", "")
    centre = request.GET.get("centre", "")
    window = request.GET.get("when", "upcoming")
    search = request.GET.get("q", "").strip()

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

    page = Paginator(programs, 50).get_page(request.GET.get("page"))

    return render(
        request,
        "program_list.html",
        {
            "nav": "programs",
            "page": page,
            "total": page.paginator.count,
            "statuses": models.Program.Status.choices,
            "categories": models.ProgramCategory.objects.order_by("name"),
            "centres": models.Centre.objects.filter(is_active=True).order_by("name"),
            "selected": {
                "status": status,
                "category": category,
                "centre": centre,
                "when": window,
                "q": search,
            },
        },
    )


@login_required
def program_detail(request, pk):
    program = get_object_or_404(
        models.Program.objects.select_related(
            "program_type", "program_type__category", "centre", "venue", "language"
        ),
        pk=pk,
    )
    today = timezone.localdate()
    owner_map = owners_by_key()

    stages = list(
        program.stage_statuses.select_related("process_stage").order_by(
            "process_stage__sort_order"
        )
    )
    for stage in stages:
        stage.owner_names = owner_map.get(
            (program.program_type.category_id, stage.process_stage_id), []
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
            )
        )
        .order_by("sort_order")
    )

    return render(
        request,
        "program_detail.html",
        {
            "nav": "programs",
            "program": program,
            "stages": stages,
            "slots": slots,
            "sessions": program.sessions.select_related("attendance").order_by("session_date"),
            "registration": getattr(program, "registration", None),
        },
    )


@login_required
@require_POST
def toggle_stage(request, pk):
    stage = get_object_or_404(models.ProgramStageStatus, pk=pk)
    person = (
        models.Person.objects.filter(email__iexact=request.user.email).first()
        if request.user.email
        else None
    )

    if stage.status == models.ProgramStageStatus.Status.DONE:
        stage.status = models.ProgramStageStatus.Status.PENDING
        stage.completed_at = None
        stage.completed_by = None
        stage.save(update_fields=["status", "completed_at", "completed_by"])
        messages.success(request, f"{stage.process_stage.name} put back to still-to-do.")
    else:
        stage.mark_done(person)
        messages.success(request, f"{stage.process_stage.name} marked done.")

    return redirect("program_detail", pk=stage.program_id)


@login_required
def teacher_list(request):
    teachers = (
        models.Teacher.objects.select_related("person", "home_centre")
        .prefetch_related("trainings", "languages")
        .annotate(n_assignments=Count("assignments", distinct=True))
    )

    training = request.GET.get("training", "")
    centre = request.GET.get("centre", "")
    search = request.GET.get("q", "").strip()

    if training:
        teachers = teachers.filter(trainings__id=training)
    if centre:
        teachers = teachers.filter(home_centre_id=centre)
    if search:
        teachers = teachers.filter(person__full_name__icontains=search)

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
            "centres": models.Centre.objects.filter(is_active=True).order_by("name"),
            "selected": {"training": training, "centre": centre, "q": search},
            "missing_email": models.Teacher.objects.filter(person__email="").count(),
        },
    )


@login_required
def teacher_detail(request, pk):
    """One teacher: what they are qualified for, and what they are committed to.

    Withdrawn assignments are left out entirely — a slot someone stepped away from is
    not their program any more, and showing it would overstate their load. Past
    programs are kept for context but sit below the upcoming ones and are capped,
    because the question this page exists to answer is "what have they got coming up".
    """
    teacher = get_object_or_404(
        models.Teacher.objects.select_related("person", "home_centre").prefetch_related(
            "trainings", "languages"
        ),
        pk=pk,
    )
    today = timezone.localdate()

    assignments = models.Assignment.objects.filter(
        teacher=teacher, withdrawn_at__isnull=True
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
            "upcoming": upcoming,
            "past": past[:PAST_PROGRAMS_SHOWN],
            "past_total": len(past),
            "blackouts": teacher.blackouts.filter(end_date__gte=today).order_by("start_date"),
        },
    )
