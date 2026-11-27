"""The planner's Year view: a financial year, April to March, one row per teacher.

The Month view answers "who goes on this program?". This one answers the staffing
coordinator's wider questions: who is being leaned on, who has not been asked, who is
away when, and which months still have empty seats.

Each cell is one teacher's month: how many programs they are confirmed on (or have
done), how many they have been asked about and not answered, how many drafts, and
whether they marked days away. A month with three or more is flagged as busy. Seats on
online support jobs count in the month the job starts. Nothing here is stored.
"""

from dataclasses import dataclass, field
from datetime import date

from django.db.models import Exists, OuterRef, Q

from . import progress
from .models import Assignment, BlackoutDate, Invitation, Teacher, TeacherSlot

BUSY = 3  # programs in one month that make it worth a second look


@dataclass
class Cell:
    month: date
    confirmed: int = 0
    asked: int = 0
    drafts: int = 0
    away: bool = False
    items: list = field(default_factory=list)

    @property
    def total(self):
        return self.confirmed + self.asked

    @property
    def busy(self):
        return self.total >= BUSY

    @property
    def is_empty(self):
        return not (self.confirmed or self.asked or self.drafts or self.away)


@dataclass
class Row:
    teacher: Teacher
    cells: list
    year: object = None  # progress.Progress for teachers with targets

    @property
    def total(self):
        return sum(cell.total for cell in self.cells)


@dataclass
class Month:
    first: date
    programs: int = 0
    empty_seats: int = 0


def bounds(fy):
    return date(fy, 4, 1), date(fy + 1, 3, 31)


def filter_teachers(teachers, who="ishangas", centre="", training=""):
    """The rows to show. ``who``: ishangas (part-time, with targets), full_time, or all."""
    teachers = teachers.filter(is_active=True)
    if who == "ishangas":
        teachers = progress.tracked(teachers)
    elif who == "full_time":
        teachers = teachers.filter(commitment=Teacher.Commitment.FULL_TIME)
    if centre.isdigit():
        teachers = teachers.filter(home_centre_id=int(centre))
    teachers = list(teachers.select_related("person", "home_centre").distinct())
    if training == "SATSANG":
        teachers = [t for t in teachers if t.holds_rung("SATSANG")]
    elif training == "SPS":
        teachers = [t for t in teachers if t.holds_rung("SPS") and not t.holds_rung("SATSANG")]
    return teachers


def build(teachers, programs, fy, today, sort="name"):
    """(rows, months) for these teachers over the financial year starting in ``fy``.

    ``programs`` limits what is counted to what the viewer may see.
    """
    first, last = bounds(fy)
    months = progress.months_of(first)
    where = {(m.year, m.month): i for i, m in enumerate(months)}
    ids = [t.pk for t in teachers]
    in_year = Q(teacher_slot__support_job__isnull=True, teacher_slot__program__start_date__range=(first, last)) | Q(
        teacher_slot__support_job__start_date__range=(first, last)
    )
    cells = {t.pk: [Cell(month=m) for m in months] for t in teachers}

    def place(teacher_id, slot, state, ref=None):
        program = slot.program
        start = slot.support_job.start_date if slot.support_job_id else program.start_date
        index = where.get((start.year, start.month))
        if index is None:
            return
        cell = cells[teacher_id][index]
        if state == "draft":
            cell.drafts += 1
        elif state == "asked":
            cell.asked += 1
        elif state != "missed":
            cell.confirmed += 1
        cell.items.append(
            {
                "date": start,
                "program": program,
                "what": slot.support_job.label if slot.support_job_id else program.program_type.name,
                "where": "Online" if slot.support_job_id else (program.centre.name if program.centre_id else "Online"),
                "role": slot.get_role_display().lower(),
                "state": state,
                "invitation": ref,
            }
        )

    related = (
        "teacher_slot__support_job",
        "teacher_slot__program__program_type",
        "teacher_slot__program__centre",
    )
    for a in (
        Assignment.objects.filter(in_year, teacher_id__in=ids, withdrawn_at__isnull=True, teacher_slot__program__in=programs)
        .exclude(teacher_slot__program__status="cancelled")
        .select_related("teacher_slot", *related)
    ):
        ends = a.teacher_slot.support_job.end_date if a.teacher_slot.support_job_id else a.teacher_slot.program.end_date
        state = "missed" if a.did_not_attend else "done" if ends < today else "confirmed"
        place(a.teacher_id, a.teacher_slot, state)
    for i in (
        Invitation.objects.filter(
            in_year,
            teacher_id__in=ids,
            status__in=[Invitation.Status.DRAFT, Invitation.Status.PENDING],
            teacher_slot__program__in=programs,
        )
        .exclude(teacher_slot__program__status="cancelled")
        .select_related("teacher_slot", *related)
    ):
        place(i.teacher_id, i.teacher_slot, "draft" if i.is_draft else "asked", ref=i)
    edges = months + [date(fy + 1, 4, 1)]  # each month runs from its edge to the next
    for away in BlackoutDate.objects.filter(teacher_id__in=ids, start_date__lte=last, end_date__gte=first):
        for i, month in enumerate(months):
            if away.start_date < edges[i + 1] and away.end_date >= month:
                cells[away.teacher_id][i].away = True
    for row_cells in cells.values():
        for cell in row_cells:
            cell.items.sort(key=lambda item: item["date"])

    on_day = min(max(today, first), last)
    tracked = set(progress.tracked(Teacher.objects.filter(pk__in=ids)).values_list("pk", flat=True))
    rows = [
        Row(
            teacher=t,
            cells=cells[t.pk],
            year=progress.for_teacher(t, on_day) if t.pk in tracked else None,
        )
        for t in teachers
    ]
    if sort == "behind":
        rows.sort(key=lambda r: (r.year is None, -(r.year.shortfall if r.year else 0), r.teacher.person.full_name))
    elif sort == "least":
        rows.sort(key=lambda r: (r.total, r.teacher.person.full_name))
    elif sort == "most":
        rows.sort(key=lambda r: (-r.total, r.teacher.person.full_name))
    else:
        rows.sort(key=lambda r: r.teacher.person.full_name)

    totals = [Month(first=m) for m in months]
    live = Assignment.objects.filter(teacher_slot=OuterRef("pk"), withdrawn_at__isnull=True)
    in_range = programs.filter(start_date__range=(first, last)).exclude(status="cancelled")
    for start in in_range.values_list("start_date", flat=True):
        totals[where[(start.year, start.month)]].programs += 1
    empty = (
        TeacherSlot.objects.filter(
            program__in=in_range.filter(end_date__gte=today), is_required=True, support_job__isnull=True
        )
        .annotate(filled=Exists(live))
        .filter(filled=False)
        .values_list("program__start_date", flat=True)
    )
    for start in empty:
        totals[where[(start.year, start.month)]].empty_seats += 1
    return rows, totals


def open_seats_for(teacher, programs, first, after, limit=40):
    """Seats starting in [first, after) that this teacher could be placed on.

    Open means nobody is in it and nobody has been asked; a seat holding somebody else's
    draft is open too, since placing replaces a draft. The hard rules decide who may
    take it (training, language, region, newly trained, not already on something that
    day); being away is soft and shown, so the coordinator gives a reason.
    """
    from . import inviting
    from .models import Invitation as Inv

    live = Assignment.objects.filter(teacher_slot=OuterRef("pk"), withdrawn_at__isnull=True)
    asked = Inv.objects.filter(teacher_slot=OuterRef("pk"), status=Inv.Status.PENDING)
    open_programs = programs.exclude(status__in=["cancelled", "completed"])
    slots = (
        TeacherSlot.objects.filter(
            Q(support_job__isnull=True, program__start_date__gte=first, program__start_date__lt=after)
            | Q(support_job__start_date__gte=first, support_job__start_date__lt=after),
            program__in=programs.exclude(status="cancelled"),
        )
        .annotate(filled=Exists(live), waiting=Exists(asked))
        .filter(filled=False, waiting=False)
        .select_related("program__program_type", "program__centre", "program__language", "required_training", "support_job")
    )
    on_already = set(
        Assignment.objects.filter(teacher=teacher, withdrawn_at__isnull=True, teacher_slot__support_job__isnull=True)
        .values_list("teacher_slot__program_id", flat=True)
    ) | set(
        Inv.objects.filter(
            teacher=teacher, status__in=[Inv.Status.DRAFT, Inv.Status.PENDING], teacher_slot__support_job__isnull=True
        ).values_list("teacher_slot__program_id", flat=True)
    )
    open_ids = set(open_programs.values_list("pk", flat=True))
    rows = []
    for slot in slots:
        if not slot.support_job_id and (slot.program_id in on_already or slot.program_id not in open_ids):
            continue
        if inviting.closed(slot) or inviting.blocks(teacher, slot):
            continue
        draft = slot.invitations.filter(status=Inv.Status.DRAFT).select_related("teacher__person").first()
        if draft is not None and draft.teacher_id == teacher.pk:
            continue
        rows.append(
            {
                "slot": slot,
                "date": slot.starts,
                "what": slot.support_job.label if slot.support_job_id else slot.program.program_type.name,
                "where": "Online" if slot.support_job_id else (slot.program.centre.name if slot.program.centre_id else "Online"),
                "away": inviting.is_away_for(teacher, slot),
                "held": not slot.support_job_id and inviting.held_elsewhere(teacher, slot.program),
                "replaces": draft.teacher.person.full_name if draft else "",
                "extra": not slot.is_required,
            }
        )
    rows.sort(key=lambda r: (r["date"], r["extra"], r["what"]))
    return rows[:limit]
