"""Keep a program's status current whenever its staffing changes, however it changed.

Teachers are assigned and withdrawn from several places — an Accept button in Telegram,
a link in an email, a coordinator typing in a phone answer, an admin editing a row in the
back office. Hanging the status update on the rows themselves means none of those places
can forget to do it.

Changes to the program itself (its venue, its weblisted date) are synced by whoever
saves it, because a person setting the status by hand in the back office must be able
to — and a signal on the program would overrule them the instant they pressed Save.
"""

from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from .models import Assignment, Invitation, TeacherSlot


def _sync(program_id):
    from . import lifecycle
    from .models import Program

    program = Program.objects.filter(pk=program_id).first()
    if program is not None:
        lifecycle.sync_safely(program)


def _mirror(program_id):
    """The Conducting teacher changed: their program's reviews follow (see core.linked)."""
    import logging

    from . import linked
    from .models import Program

    program = Program.objects.filter(pk=program_id).first()
    if program is None or not program.linked_reviews.exists():
        return
    try:
        linked.mirror_teacher(program)
    except Exception:  # noqa: BLE001 — the answer that triggered it must still be recorded
        logging.getLogger(__name__).exception("could not update the reviews of program %s", program_id)


@receiver(post_save, sender=Assignment)
@receiver(post_delete, sender=Assignment)
@receiver(post_save, sender=Invitation)
@receiver(post_delete, sender=Invitation)
def staffing_changed(sender, instance, raw=False, **kwargs):
    if raw:
        return
    slot = TeacherSlot.objects.filter(pk=instance.teacher_slot_id).only("program_id", "role").first()
    if slot is not None:
        _sync(slot.program_id)
        if sender is Assignment and slot.role == TeacherSlot.Role.CONDUCTING:
            _mirror(slot.program_id)


@receiver(post_save, sender=TeacherSlot)
@receiver(post_delete, sender=TeacherSlot)
def slots_changed(sender, instance, raw=False, **kwargs):
    if raw:
        return
    _sync(instance.program_id)
