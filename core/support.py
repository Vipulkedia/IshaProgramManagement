"""Online support jobs on IE programs: the WhatsApp groups, the webinar, Step 7 proctoring.

Stage E of the part-time Ishanga integration (docs/part-time-ishanga/12-integration-plan.md).
The region was clear these are **not programs**: they belong to one IE program. So each
is a :class:`~core.models.SupportJob` on its program, and its seats are ordinary teacher
slots marked with the job. Everything about placing people — drafts, sending, accepting,
pulling out, targets — then works unchanged. What is different about a job seat:

- its dates are the job's, not the program's;
- it counts towards the **online** target;
- it never clashes with an in-person program, and a long job (a 40-day group) ignores
  days away — a day off does not stop anybody answering a WhatsApp group;
- it never makes the program itself short, and its holder gets no program reminders,
  no brief and no feedback form.

A WhatsApp group needs one Ishanga per 30 participants, at least one. The number comes
from the program's confirmed registrations, else its expected participants, and a
coordinator can change it on the program page. The IE's Conducting teacher is shown as a
member of its groups; nobody asks them.
"""

import math
from datetime import timedelta

from django.db import transaction

from .models import Invitation, SupportJob, SupportJobTemplate, TeacherSlot

# A job this long or shorter is treated like a day out: days away and free days matter.
SHORT_JOB_DAYS = 2
JOB_SEAT_ORDER = 100


def dates_for(template, program):
    anchor = program.start_date if template.anchor == SupportJobTemplate.Anchor.START else program.end_date
    start = anchor + timedelta(days=template.offset_days)
    return start, start + timedelta(days=max(1, template.duration_days) - 1)


def participants_of(program):
    registration = getattr(program, "registration", None)
    if registration is not None and registration.confirmed:
        return registration.confirmed
    return program.expected_participants


def seats_needed(template, participants):
    if template.participants_per_ishanga and participants:
        return max(template.seats or 1, math.ceil(participants / template.participants_per_ishanga))
    return max(1, template.seats)


def template_for(job):
    return SupportJobTemplate.objects.filter(
        program_type_id=job.program.program_type_id, kind=job.kind
    ).first()


@transaction.atomic
def create_jobs(program):
    """Make the program type's support jobs and their seats. Skips any already there."""
    made = []
    existing = set(program.support_jobs.values_list("kind", flat=True))
    participants = participants_of(program)
    for template in SupportJobTemplate.objects.filter(program_type_id=program.program_type_id).select_related(
        "required_training"
    ):
        if template.kind in existing:
            continue
        start, end = dates_for(template, program)
        job = SupportJob.objects.create(
            program=program,
            kind=template.kind,
            start_date=start,
            end_date=end,
            participants=participants if template.participants_per_ishanga else None,
        )
        for number in range(seats_needed(template, participants)):
            add_seat(job, template, number)
        made.append(job)
    return made


def add_seat(job, template, number=0):
    return TeacherSlot.objects.create(
        program=job.program,
        support_job=job,
        role=template.role if template else "supporting",
        required_training=template.required_training if template else None,
        is_required=True,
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
def resize(job, participants):
    """Set a group's participant count and add or drop seats to match.

    Only empty seats are dropped — nobody who is placed, asked or drafted is ever taken
    off by a number changing. Returns the number of seats it now has.
    """
    template = template_for(job)
    job.participants = participants
    job.save(update_fields=["participants"])
    want = seats_needed(template, participants) if template else max(1, job.seats.count())
    seats = list(job.seats.order_by("sort_order", "pk"))
    for number in range(len(seats), want):
        add_seat(job, template, number)
    if len(seats) > want:
        for slot in reversed(seats):
            if len(seats) <= want:
                break
            if is_free(slot):
                slot.delete()
                seats.remove(slot)
    return job.seats.count()


def follow_dates(program):
    """The program's dates moved: move its jobs with them."""
    for job in program.support_jobs.all():
        template = template_for(job)
        if template is None:
            continue
        job.start_date, job.end_date = dates_for(template, program)
        job.save(update_fields=["start_date", "end_date"])


def group_member(job):
    """The IE's Conducting teacher, who is in its WhatsApp groups without being asked."""
    if not job.is_group:
        return None
    slot = job.program.teacher_slots.filter(role="conducting", support_job__isnull=True).first()
    return slot.assigned_teacher if slot else None


def is_short(slot):
    """Whether days away and free days matter for this seat."""
    job = slot.support_job
    return job is None or job.duration_days <= SHORT_JOB_DAYS


def can_have_jobs(program):
    return SupportJobTemplate.objects.filter(program_type_id=program.program_type_id).exists()
