"""Support jobs on programs: the WhatsApp groups, the webinar, Step 7 proctoring, and
practice correction support on a program's last day.

Stage E of the part-time Ishanga integration (docs/part-time-ishanga/12-integration-plan.md),
widened 14 Dec 2026 (docs/ie-staffing-plan-dec-2026.md). The region was clear these are
**not programs**: they belong to one program. So each is a
:class:`~core.models.SupportJob` on its program, and its seats are ordinary teacher slots
marked with the job. Everything about placing people — drafts, sending, accepting,
pulling out, targets — then works unchanged. What is different about a job seat:

- its dates are the job's, not the program's;
- an online one never clashes with an in-person program, and a long one (a 40-day
  group) ignores days away — a day off does not stop anybody answering a WhatsApp group;
- it never makes the program itself short, and its holder gets no program reminders,
  no brief and no feedback form;
- it is for part-timers, and filled either by the part-time monthly plan or by a
  part-timer taking it from their calendar (``opt_in``).

Each job has a fixed number of seats from its template (data/support-jobs.csv), which a
coordinator can change on any one program. The IE's Conducting teacher is shown as a
member of its groups; nobody asks them.
"""

from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from .models import Invitation, SupportJob, SupportJobTemplate, TeacherSlot

# A job this long or shorter is treated like a day out: days away and free days matter.
SHORT_JOB_DAYS = 2
JOB_SEAT_ORDER = 100
MOST_SEATS = 50


def is_ie(program):
    """An Inner Engineering program: IE 4D, IE 7D, IE 8D, IEC or IEO."""
    category = program.program_type.category
    return category is not None and category.code == "IE"


def is_ieo(program):
    return program.program_type.name.upper().startswith("IEO")


def offsets(template):
    """The listed days of a few-days job, as offsets from the anchor day."""
    return sorted(int(n) for n in template.on_days.replace(" ", "").split(",") if n.lstrip("-").isdigit())


def dates_for(template, program):
    """(first day, last day, the listed days as text or "") for this program."""
    anchor = program.start_date if template.anchor == SupportJobTemplate.Anchor.START else program.end_date
    listed = offsets(template) if template.on_days else []
    if listed:
        days = [anchor + timedelta(days=n) for n in listed]
        return days[0], days[-1], ",".join(d.isoformat() for d in days)
    start = anchor + timedelta(days=template.offset_days)
    return start, start + timedelta(days=max(1, template.duration_days) - 1), ""


def template_for(job):
    return SupportJobTemplate.objects.filter(
        program_type_id=job.program.program_type_id, kind=job.kind
    ).first()


@transaction.atomic
def create_jobs(program):
    """Make the program type's support jobs and their seats. Skips any already there."""
    made = []
    existing = set(program.support_jobs.values_list("kind", flat=True))
    for template in SupportJobTemplate.objects.filter(program_type_id=program.program_type_id).select_related(
        "required_training"
    ):
        if template.kind in existing:
            continue
        start, end, listed = dates_for(template, program)
        job = SupportJob.objects.create(
            program=program, kind=template.kind, start_date=start, end_date=end, on_days=listed
        )
        for number in range(max(1, template.seats)):
            add_seat(job, template, number)
        made.append(job)
    return made


def add_seat(job, template, number=0):
    return TeacherSlot.objects.create(
        program=job.program,
        support_job=job,
        role=template.role if template else "supporting",
        required_training=template.required_training if template else None,
        # An opt-in seat is welcome, never a must (user, 14 Dec 2026).
        is_required=not (template.opt_in if template else False),
        pool="part_time",
        opt_in=template.opt_in if template else False,
        sort_order=JOB_SEAT_ORDER + 10 * (template.sort_order if template else 0) + number,
    )


def is_free(slot):
    return (
        not slot.assignments.filter(withdrawn_at__isnull=True).exists()
        and not slot.invitations.filter(
            status__in=[Invitation.Status.DRAFT, Invitation.Status.PENDING]
        ).exists()
    )


@transaction.atomic
def set_seats(job, want):
    """Give a job this many seats, adding or dropping to match.

    Only empty seats are dropped — nobody who is placed, asked or drafted is ever taken
    off by a number changing. Returns the number of seats it now has.
    """
    template = template_for(job)
    seats = list(job.seats.order_by("sort_order", "pk"))
    if template is None and seats:
        sample = seats[0]
        template = SupportJobTemplate(
            role=sample.role, required_training=sample.required_training, opt_in=sample.opt_in,
            sort_order=max(0, (sample.sort_order - JOB_SEAT_ORDER) // 10),
        )
    used = {s.sort_order for s in seats}
    number = 0
    while len(seats) < want:
        while JOB_SEAT_ORDER + 10 * (template.sort_order if template else 0) + number in used:
            number += 1
        seat = add_seat(job, template, number)
        used.add(seat.sort_order)
        seats.append(seat)
    for slot in reversed(list(seats)):
        if len(seats) <= want:
            break
        if is_free(slot) and not slot.assignments.exists():
            slot.delete()
            seats.remove(slot)
    return job.seats.count()


def follow_dates(program):
    """The program's dates moved: move its jobs with them.

    Returns ``[(job, "old dates")]`` for each job whose dates really changed, so the
    people on it can be asked whether the new dates still work (14 Dec 2026 review).
    """
    moved = []
    for job in program.support_jobs.all():
        template = template_for(job)
        if template is None:
            continue
        before = (job.start_date, job.end_date)
        job.start_date, job.end_date, job.on_days = dates_for(template, program)
        job.save(update_fields=["start_date", "end_date", "on_days"])
        if before != (job.start_date, job.end_date) and before[0] is not None:
            start, end = before
            moved.append((job, f"{start:%d %b %Y}" if start == end else f"{start:%d %b} to {end:%d %b %Y}"))
    return moved


def tell_moved(moved):
    """Ask everybody on a moved job whether the new dates still work, and send any
    unanswered request again. Returns (asked, resent)."""
    from . import inviting, notify

    asked = resent = 0
    now = timezone.now()
    for job, before in moved:
        for slot in job.seats.all():
            live = slot.assignments.filter(withdrawn_at__isnull=True).select_related("teacher__person").first()
            if live is not None:
                live.ask_to_reconfirm()
                notify.queue_reconfirm(live, before)
                asked += 1
            for invitation in slot.invitations.filter(status=Invitation.Status.PENDING).select_related("teacher__person"):
                invitation.sent_at = now
                if invitation.deadline_at is not None:
                    invitation.deadline_at = inviting.deadline_for(invitation, now)
                invitation.save(update_fields=["sent_at", "deadline_at"])
                notify.queue_new_dates_invitation(invitation, before)
                resent += 1
    return asked, resent


def group_member(job):
    """The IE's Conducting teacher, who is in its WhatsApp groups without being asked."""
    if not job.is_group:
        return None
    slot = job.program.teacher_slots.filter(role="conducting", support_job__isnull=True).first()
    return slot.assigned_teacher if slot else None


def is_short(slot):
    """Whether days away and free days matter for this seat."""
    job = slot.support_job
    return job is None or job.duration_days <= SHORT_JOB_DAYS or not job.is_online


def can_have_jobs(program):
    return SupportJobTemplate.objects.filter(program_type_id=program.program_type_id).exists()
