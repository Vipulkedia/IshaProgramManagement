"""Review programs that come with another program — the SCK Review on day 2 of an IE 4D.

A program type may name a **review type** and a day (Program types in the back office).
Every program of that type then gets one review program of its own:

- **added with it**, at the same centre, on that day, with one Conducting seat;
- **moved with it** when its dates change, and **cancelled with it**;
- its Conducting seat **follows** the program's Conducting teacher: when they say yes
  they are on the review too, and when they come off, they come off the review. Nobody
  is asked separately. A coordinator may still place somebody else on the review by
  hand, and then it is left alone;
- it **does not count** towards anybody's yearly target — it is part of the program.

A review type can still be added on its own, like any program. Only one linked through
``Program.part_of`` behaves as above.
"""

from datetime import timedelta

from django.db import transaction

from .models import Assignment, Invitation, Program, TeacherSlot

FOLLOWS = "Follows the Conducting teacher of the program it belongs to."


def review_date(program):
    """The day the program's review falls on, kept inside the program's own days."""
    day = max(1, program.program_type.review_day or 1)
    return min(program.start_date + timedelta(days=day - 1), program.end_date)


def family_ids(program):
    """This program, the one it is part of, and its reviews — they never clash."""
    ids = {program.pk}
    if program.part_of_id:
        ids.add(program.part_of_id)
    ids |= set(Program.objects.filter(part_of_id__in=ids).values_list("pk", flat=True))
    return ids


def conducting_slot(program):
    return (
        program.teacher_slots.filter(role=TeacherSlot.Role.CONDUCTING, support_job__isnull=True)
        .order_by("sort_order", "pk")
        .first()
    )


def unlinked_match(program, review_type, day):
    """A review of this type already at this centre on that day, belonging to nobody.

    The schedule sheets list the SCK Review as a row of its own, so an imported IE 4D
    usually finds its review already there.
    """
    return (
        Program.objects.filter(
            program_type=review_type, centre=program.centre, start_date=day, part_of__isnull=True
        )
        .exclude(status=Program.Status.CANCELLED)
        .exclude(pk=program.pk)
        .order_by("pk")
        .first()
    )


@transaction.atomic
def ensure_review(program, create=True):
    """Give this program its review: link one already there, or add one.

    Returns ``(review, made)``; ``(None, False)`` when the type has no review, the
    program is cancelled, or ``create`` is off and nothing was there to link.
    """
    from .models import create_stage_statuses
    from . import support

    review_type = program.program_type.review_type
    if review_type is None or program.status == Program.Status.CANCELLED or program.part_of_id:
        return None, False
    existing = program.linked_reviews.exclude(status=Program.Status.CANCELLED).first()
    if existing is not None:
        return existing, False
    day = review_date(program)
    match = unlinked_match(program, review_type, day)
    if match is not None:
        match.part_of = program
        match.save(update_fields=["part_of"])
        mirror_teacher(program)
        return match, False
    if not create:
        return None, False

    review = Program.objects.create(
        program_type=review_type,
        region=program.region,
        centre=program.centre,
        venue=program.venue,
        language=program.language,
        start_date=day,
        end_date=day,
        asaan_status=Program.AsaanStatus.NA,
        part_of=program,
    )
    # One Conducting seat and nothing else, whatever the review type's own template says.
    training = review_type.slot_templates.filter(role=TeacherSlot.Role.CONDUCTING).values_list(
        "required_training", flat=True
    ).first()
    TeacherSlot.objects.create(
        program=review, role=TeacherSlot.Role.CONDUCTING, required_training_id=training, is_required=True
    )
    support.create_jobs(review)
    review.create_sessions()
    create_stage_statuses(review)
    mirror_teacher(program)
    return review, True


def follow(program):
    """The program changed its dates, centre or venue: bring its reviews along.

    The review's teacher is not asked again on their own — they answer for the program,
    and the review follows whatever they say.
    """
    from .models import refresh_stage_due_dates

    for review in program.linked_reviews.exclude(status__in=[Program.Status.CANCELLED, Program.Status.COMPLETED]):
        day = review_date(program)
        changed = []
        if (review.start_date, review.end_date) != (day, day):
            review.start_date = review.end_date = day
            changed += ["start_date", "end_date"]
        for field in ("centre_id", "region_id", "language_id"):
            if getattr(review, field) != getattr(program, field):
                setattr(review, field, getattr(program, field))
                changed.append(field[:-3])
        if program.venue_id and review.venue_id is None:
            review.venue_id = program.venue_id
            changed.append("venue")
        elif review.venue_id and review.centre_id and review.venue.centre_id != review.centre_id:
            review.venue_id = None
            changed.append("venue")
        if not changed:
            continue
        review.save(update_fields=changed)
        if "start_date" in changed:
            review.create_sessions()
            review.drop_sessions_outside_dates()
            refresh_stage_due_dates(review)
        from . import lifecycle

        lifecycle.sync(review)


def mirror_teacher(program):
    """Put the program's Conducting teacher on each of its reviews, or take them off.

    Only touches a review seat that is empty or was filled this way (no invitation behind
    it). Somebody a coordinator placed on the review by hand stays.
    """
    from django.utils import timezone

    reviews = list(
        program.linked_reviews.exclude(status__in=[Program.Status.CANCELLED, Program.Status.COMPLETED]).filter(
            end_date__gte=timezone.localdate()  # what already happened is a record; leave it
        )
    )
    if not reviews:
        return
    slot = conducting_slot(program)
    live = slot.assignments.filter(withdrawn_at__isnull=True).first() if slot else None
    wanted = live.teacher if live else None
    for review in reviews:
        seat = conducting_slot(review)
        if seat is None:
            continue
        current = seat.assignments.filter(withdrawn_at__isnull=True).first()
        if current is not None:
            if current.invitation_id is not None or (wanted and current.teacher_id == wanted.pk):
                continue
            current.withdraw(reason=FOLLOWS, by=Assignment.WithdrawnBy.SYSTEM)
        if wanted is None:
            continue
        if seat.invitations.filter(status=Invitation.Status.PENDING).exists():
            continue  # somebody is being asked by hand; leave it to them
        seat.invitations.filter(status=Invitation.Status.DRAFT).delete()
        Assignment.objects.create(teacher_slot=seat, teacher=wanted)


def follows_automatically(slot):
    """Whether this seat is filled for the coordinator: a review's Conducting seat."""
    return (
        slot.role == TeacherSlot.Role.CONDUCTING
        and slot.support_job_id is None
        and slot.program.part_of_id is not None
    )


def cancel_reviews(program):
    """The program was cancelled: cancel its reviews and free whoever was on them."""
    from . import lifecycle

    for review in program.linked_reviews.exclude(status__in=lifecycle.SETTLED):
        lifecycle.cancel(review)


def link_all(programs, create_from=None):
    """Link (and, from ``create_from`` on, add) reviews for many programs at once.

    Returns ``(linked, made)``. Used by the importer and the one-off backfill: programs
    already over get linked to a review that is there, but never get a new one.
    """
    linked = made = 0
    for program in programs:
        if program.program_type.review_type_id is None:
            continue
        create = create_from is not None and program.start_date >= create_from
        before = program.linked_reviews.exists()
        review, was_made = ensure_review(program, create=create)
        if was_made:
            made += 1
        elif review is not None and not before:
            linked += 1
    return linked, made
