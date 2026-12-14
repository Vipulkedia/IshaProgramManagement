"""Changing a program's local details — what a centre representative looks after.

The representative knows things nobody else does: which hall the centre has booked,
who the two local coordinators are, when the volunteers meet. This module takes those
facts and makes everything that hangs off them follow:

- a venue picked or added makes the venue tick and the status move;
- coordinators typed as a name and a number become people on the program's brief;
- new dates move the days, the milestones and — if teachers have already said yes —
  ask each of them whether the new dates still work, and tell the staffing side.

Every entry point returns plain-English lines saying what it did, so the screen can
repeat them back.
"""

import re

from django.core.exceptions import ValidationError
from django.db import transaction

from . import lifecycle, linked, notify
from .models import Assignment, Person, ProgramCoordinator, Venue


def normalise_phone(number):
    """Digits only, with India's +91 assumed for a bare ten-digit mobile number.

    Volunteers write numbers every way there is — with spaces, with dashes, with and
    without the country code — and the same person must be recognised each time.
    """
    digits = re.sub(r"\D", "", number or "")
    if len(digits) == 10:
        digits = "91" + digits
    return f"+{digits}" if digits else ""


def person_for_coordinator(name, phone):
    """The Person behind a coordinator typed in as a name and a number.

    Matched on the number only. Names are spelled several ways, and two different people
    share one often enough — matching on a name would hand one Anita Sharma's program to
    another. A number nobody has yet is somebody new. A teacher cannot be a program
    coordinator — the region's own rule — so a number belonging to one is refused.
    """
    name = (name or "").strip()
    phone = normalise_phone(phone)
    if not name and not phone:
        return None
    person = Person.objects.filter(whatsapp_number=phone).first() if phone else None
    if person is not None and hasattr(person, "teacher"):
        # Not named: the number may belong to a teacher in another region, whom this
        # centre representative has no business learning about.
        raise ValidationError(
            f"The number {phone} belongs to a teacher, and a teacher cannot also be a "
            "program coordinator. Please give another coordinator's number."
        )
    if person is None:
        person = Person.objects.create(full_name=name or phone, whatsapp_number=phone)
    else:
        changed = []
        if phone and not person.whatsapp_number:
            person.whatsapp_number = phone
            changed.append("whatsapp_number")
        if changed:
            person.save(update_fields=changed)
    return person


@transaction.atomic
def set_coordinators(program, entries):
    """Make ``entries`` — (name, phone) pairs — the program's first coordinators.

    The form shows the first two coordinators, so it can replace only those two. Anyone
    beyond them — a third the back office added — is left exactly where they were.
    """
    shown = list(program.coordinators.order_by("pk")[: len(entries)])
    people = []
    for name, phone in entries:
        person = person_for_coordinator(name, phone)
        if person is not None and person not in people:
            people.append(person)
    for row in shown:
        if row.person not in people:
            row.delete()
    for person in people:
        ProgramCoordinator.objects.get_or_create(program=program, person=person)
    return people


def venue_for(program, chosen=None, new_name="", address="", maps_url="", capacity=None):
    """The hall the program runs in, adding it to the centre's halls if it is new.

    Address, map link and capacity are written onto the hall itself, because they belong
    to the hall and the next program there should not have to ask again. Only what was
    filled in is written; a blank field never wipes something already on file.
    """
    venue = chosen
    new_name = (new_name or "").strip()
    if new_name:
        venue, _ = Venue.objects.get_or_create(centre=program.centre, name=new_name)
    if venue is None:
        return None
    changed = []
    for field, value in [
        ("address", (address or "").strip()),
        ("maps_url", (maps_url or "").strip()),
        ("hall_capacity", capacity),
    ]:
        if value not in ("", None) and getattr(venue, field) != value:
            setattr(venue, field, value)
            changed.append(field)
    if changed:
        venue.save(update_fields=changed)
    return venue


@transaction.atomic
def dates_changed(program, before):
    """Everything that follows from a program's dates moving. ``before`` is the old wording.

    Days are added for new dates and removed for dates that no longer belong, unless a
    headcount was recorded against them. Outstanding milestones move. Teachers who have
    already said yes are asked again, and the staffing side is told. Anyone who cannot
    make the new dates frees their slot when they answer. Anyone asked but not yet
    answered is sent the request again, with the new dates and a new deadline.
    """
    from .models import refresh_stage_due_dates

    said = []
    program.create_sessions()
    kept = program.drop_sessions_outside_dates()
    moved = refresh_stage_due_dates(program)
    said.append(f"{moved} outstanding milestone(s) moved with the dates.")
    if kept:
        said.append(
            f"{len(kept)} day(s) outside the new dates were kept, because a headcount "
            "was recorded on them."
        )

    asked = 0
    from .support import follow_dates

    moved_jobs = follow_dates(program)
    linked.follow(program)
    for assignment in Assignment.objects.filter(
        teacher_slot__program=program, teacher_slot__support_job__isnull=True, withdrawn_at__isnull=True
    ).select_related("teacher__person", "teacher_slot__program"):
        assignment.ask_to_reconfirm()
        notify.queue_reconfirm(assignment, before)
        asked += 1
    if asked:
        notify.queue_dates_changed(program, before)
        said.append(
            f"{asked} teacher(s) asked to confirm the new dates; staffing has been told."
        )
    from .inviting import resend_with_new_dates

    resent = resend_with_new_dates(program, before)
    if resent:
        said.append(f"{resent} unanswered invitation(s) sent again with the new dates and a new deadline.")
    if moved_jobs:
        from .support import tell_moved

        job_asked, job_resent = tell_moved(moved_jobs)
        if job_asked or job_resent:
            said.append(
                f"{len(moved_jobs)} support job(s) moved with the dates: {job_asked} person(s) asked to "
                f"confirm, {job_resent} unanswered request(s) sent again."
            )
    lifecycle.sync(program)
    return said


def record_reconfirm(assignment, can_come):
    """A teacher's answer about new dates, from any channel. Returns ``(applied, reply)``."""
    from .inviting import refresh_brief

    if not assignment.awaiting_reconfirm:
        return False, "Thank you — there is nothing waiting on your answer for this program."
    program = assignment.teacher_slot.program
    if can_come:
        assignment.reconfirm()
        refresh_brief(program)
        return True, f"Thank you. You are still on {program.type_label} ({notify.when(program)})."
    assignment.withdraw()
    notify.queue_slot_freed(assignment, "cannot make the new dates")
    refresh_brief(program)
    return True, "Thank you for letting us know. Your place has been freed, and the coordinators have been told."
