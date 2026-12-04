"""The planner's Teacher and Centre views: twelve months, one row per teacher or centre.

The window opens on the financial year, April to March, and the arrows move it three
months at a time.

The Month view answers "who goes on this program?". This one answers the staffing
coordinator's wider questions: who is being leaned on, who has not been asked, who is
away when, and which months still have empty seats.

Each cell is one teacher's month: how many programs they are confirmed on (or have
done), how many they have been asked about and not answered, how many drafts, and
whether they marked days away. A month with three or more is flagged as busy. Seats on
online support jobs count in the month the job starts. Nothing here is stored.
"""

from dataclasses import dataclass, field
from datetime import date, timedelta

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
    year: object = None  # progress.Progress for the main target year (sorting uses it)
    years: list = field(default_factory=list)  # one Progress per target year in the window

    @property
    def total(self):
        return sum(cell.total for cell in self.cells)


@dataclass
class Month:
    first: date
    programs: int = 0
    empty_seats: int = 0


def add_months(first, count):
    """The 1st of the month ``count`` months after (or before) ``first``."""
    index = first.year * 12 + first.month - 1 + count
    return date(index // 12, index % 12 + 1, 1)


def window(first):
    """(months, after) for the twelve months from ``first``. ``first`` may be a
    financial year's starting calendar year, which means its April."""
    if isinstance(first, int):
        first = date(first, 4, 1)
    months = progress.months_of(first)
    return months, add_months(first, 12)


@dataclass
class TargetYear:
    label: str
    ref: date  # the day the year's progress is worked out as of
    is_current: bool


def target_years(months, today):
    """The financial years these twelve months touch: one, or two once the window has
    been slid off April. Each is counted as of today if it is this year, as of its last
    day if it is over, or as of its first day if it is still ahead (so nothing in it
    shows as done)."""
    years = []
    for start in dict.fromkeys(progress.fy_start(m) for m in months):
        first, last = progress.financial_year(date(start, 4, 1))
        ref = today if first <= today <= last else (last if last < today else first)
        years.append(TargetYear(label=progress.fy_label(start), ref=ref, is_current=first <= today <= last))
    return years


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


def build(teachers, programs, first, today, sort="name"):
    """(rows, months) for these teachers over the twelve months from ``first``.

    ``programs`` limits what is counted to what the viewer may see. The target columns
    follow the window: one per financial year it touches (see ``target_years``).
    """
    months, after = window(first)
    first, last = months[0], after - timedelta(days=1)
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
    edges = months + [after]  # each month runs from its edge to the next
    for away in BlackoutDate.objects.filter(teacher_id__in=ids, start_date__lte=last, end_date__gte=first):
        for i, month in enumerate(months):
            if away.start_date < edges[i + 1] and away.end_date >= month:
                cells[away.teacher_id][i].away = True
    for row_cells in cells.values():
        for cell in row_cells:
            cell.items.sort(key=lambda item: item["date"])

    tracked = set(progress.tracked(Teacher.objects.filter(pk__in=ids)).values_list("pk", flat=True))
    years = target_years(months, today)
    main = next((i for i, y in enumerate(years) if y.is_current), len(years) - 1)
    rows = []
    for t in teachers:
        progresses = [progress.for_teacher(t, y.ref) for y in years] if t.pk in tracked else []
        rows.append(
            Row(teacher=t, cells=cells[t.pk], year=progresses[main] if progresses else None, years=progresses)
        )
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
        if slot.program.part_of_id and slot.role == TeacherSlot.Role.CONDUCTING:
            continue  # a review's Conducting seat follows its program's teacher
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
    return rows if limit is None else rows[:limit]


ROLE_ORDER = {role: i for i, role in enumerate(TeacherSlot.Role.values)}
ADD_ROLE = TeacherSlot.Role.SUPPORTING


def _program_row(key, program, job, day, what, where, away, held):
    return {
        "key": key, "program": program, "job": job, "date": day, "what": what,
        "where": where, "away": away, "held": held, "options": [], "roles": set(),
    }


def open_programs_for(teacher, programs, first, after, today):
    """The programs starting in [first, after) this teacher could be put on, one row each.

    Each row offers a choice of seat - Conducting, Supporting... - one per role that has
    an open seat they may take. A program whose seats are all filled, or that has no open
    Supporting seat, also offers "Supporting — add a seat" when they could support it,
    so nobody has to add the seat somewhere else first. Programs with an open seat come
    before those that would need one adding. A support job (a WhatsApp group) is a row of
    its own and never grows a seat this way.
    """
    from . import inviting

    groups = {}
    for seat in open_seats_for(teacher, programs, first, after, limit=None):
        slot = seat["slot"]
        key = ("job", slot.support_job_id) if slot.support_job_id else ("program", slot.program_id)
        row = groups.get(key)
        if row is None:
            row = groups[key] = _program_row(
                f"{key[0]}-{key[1]}", slot.program, slot.support_job, seat["date"],
                seat["what"], seat["where"], seat["away"], seat["held"],
            )
        if slot.role in row["roles"]:
            continue  # one choice per role is enough; the best seat of it came first
        row["roles"].add(slot.role)
        label = slot.get_role_display()
        if seat["extra"]:
            label += " (extra seat)"
        if seat["replaces"]:
            label += " — instead of the draft of " + seat["replaces"]
        row["options"].append({"value": f"slot:{slot.pk}", "label": label, "order": ROLE_ORDER.get(slot.role, 9)})

    # Programs where a Supporting seat could be added for them.
    on_already = set(
        Assignment.objects.filter(teacher=teacher, withdrawn_at__isnull=True).values_list(
            "teacher_slot__program_id", flat=True
        )
    ) | set(
        Invitation.objects.filter(
            teacher=teacher, status__in=[Invitation.Status.DRAFT, Invitation.Status.PENDING]
        ).values_list("teacher_slot__program_id", flat=True)
    )
    candidates = (
        programs.filter(start_date__gte=max(first, today), start_date__lt=after, part_of__isnull=True)
        .exclude(status__in=["cancelled", "completed"])
        .exclude(pk__in=on_already)
        .select_related("program_type", "centre", "language")
    )
    for program in candidates:
        row = groups.get(("program", program.pk))
        if row is not None and ADD_ROLE in row["roles"]:
            continue
        seat = TeacherSlot(
            program=program, role=ADD_ROLE, required_training=inviting.training_for_new_seat(program, ADD_ROLE)
        )
        if inviting.blocks(teacher, seat):
            continue
        if row is None:
            row = groups[("program", program.pk)] = _program_row(
                f"program-{program.pk}", program, None, program.start_date, program.program_type.name,
                program.centre.name if program.centre_id else "Online",
                inviting.is_blacked_out(teacher, program), inviting.held_elsewhere(teacher, program),
            )
        row["options"].append({"value": f"new:{ADD_ROLE}", "label": "Supporting — add a seat", "order": 50})

    rows = list(groups.values())
    for row in rows:
        row["options"].sort(key=lambda o: o["order"])
        row["has_open"] = any(o["value"].startswith("slot:") for o in row["options"])
    rows.sort(key=lambda r: (not r["has_open"], r["date"], r["what"], r["where"]))
    return rows


# ------------------------------------------------------------------- the Centre view

SOON = 28  # days: an uncovered program this close is shown as short, not just open

TAG_STATES = {
    "full": "Every seat filled",
    "waiting": "Waiting for answers",
    "draft": "Drafted, not sent yet",
    "open": "Seats open",
    "short": "Short, and starting within four weeks",
    "done": "Over",
    "none": "No seats set up",
}


@dataclass
class Tag:
    program: object
    filled: int
    needed: int
    state: str

    @property
    def label(self):
        return TAG_STATES[self.state]


@dataclass
class CentreCell:
    month: date
    tags: list = field(default_factory=list)


@dataclass
class CentreRow:
    centre: object  # None for online programs
    cells: list  # one CentreCell per month

    @property
    def name(self):
        return self.centre.name if self.centre else "Online"

    @property
    def total(self):
        return sum(len(cell.tags) for cell in self.cells)


def build_centres(centres, programs, first, today, program_type=None):
    """(rows, months) for the Centre view: each centre's programs, month by month.

    Every centre passed in gets a row, even with nothing on, so a quiet centre shows.
    Online programs get a row of their own when there are any. Each program is a tag
    whose colour says how its required seats stand.
    """
    months, after = window(first)
    where = {(m.year, m.month): i for i, m in enumerate(months)}
    in_window = (
        programs.filter(start_date__gte=months[0], start_date__lt=after)
        .exclude(status="cancelled")
        .select_related("program_type", "centre")
        .order_by("start_date", "program_type__name")
    )
    if program_type is not None:
        in_window = in_window.filter(program_type=program_type)

    live = Assignment.objects.filter(teacher_slot=OuterRef("pk"), withdrawn_at__isnull=True)
    asked = Invitation.objects.filter(teacher_slot=OuterRef("pk"), status=Invitation.Status.PENDING)
    drafted = Invitation.objects.filter(teacher_slot=OuterRef("pk"), status=Invitation.Status.DRAFT)
    counts = {}
    for program_id, filled, waiting, draft in (
        TeacherSlot.objects.filter(program__in=in_window, is_required=True, support_job__isnull=True)
        .annotate(filled=Exists(live), waiting=Exists(asked), draft=Exists(drafted))
        .values_list("program_id", "filled", "waiting", "draft")
    ):
        needed, have, pending, drafts = counts.get(program_id, (0, 0, 0, 0))
        counts[program_id] = (
            needed + 1,
            have + filled,
            pending + (waiting and not filled),
            drafts + (draft and not filled and not waiting),
        )

    soon = today + timedelta(days=SOON)
    def blank():
        return [CentreCell(month=m) for m in months]

    rows = {c.pk: CentreRow(centre=c, cells=blank()) for c in centres}
    online = CentreRow(centre=None, cells=blank())
    totals = [Month(first=m) for m in months]
    for program in in_window:
        needed, have, pending, drafts = counts.get(program.pk, (0, 0, 0, 0))
        if program.end_date < today:
            state = "done"
        elif not needed:
            state = "none"
        elif have >= needed:
            state = "full"
        elif have + pending >= needed:
            state = "waiting"
        elif have + pending + drafts >= needed:
            state = "draft"  # every gap has a name pencilled in; nobody told yet
        elif program.start_date <= soon:
            state = "short"
        else:
            state = "open"
        row = rows.get(program.centre_id) if program.centre_id else online
        if row is None:  # a centre outside the list, e.g. one marked inactive
            continue
        index = where[(program.start_date.year, program.start_date.month)]
        row.cells[index].tags.append(Tag(program=program, filled=have, needed=needed, state=state))
        totals[index].programs += 1
        if state not in {"done", "none"}:
            totals[index].empty_seats += needed - have
    ordered = sorted(rows.values(), key=lambda r: r.name)
    if online.total:
        ordered.append(online)
    return ordered, totals
