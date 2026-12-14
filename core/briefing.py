"""The program brief: one card, many copies, all of them current.

This replaces the region's schedule email — the one that goes to the conducting and
supporting Ishangas, the practice correction Ishangas, the program coordinators and the
centre's coordinator, and asks everyone to *reply all* so that each of them can watch
the others confirm.

Reply-all is doing two jobs. Circulating the facts is the easy one. The one worth
preserving is the second: everybody sees everybody else's answer, so a coordinator does
not have to chase eight people privately and then tell each of them what the other seven
said. Copying that literally into chat would mean a group per program and eight
notifications for every reply, which the region would mute inside a week.

So the brief is a card rather than a thread. Every person gets their own copy, the copies
all show the same roster, and the moment anybody presses Confirm every other copy is
rewritten in place — the tick appears in eight chats at once and nobody's phone makes a
sound. What reply-all achieved by repetition, this achieves by keeping one thing true.

The card is also the answer to "where is it and who else is on it": the venue with a map
link, and every person's name, role and phone number, so nobody has to go looking for the
other Ishanga's number the night before.

Three entry points matter. :func:`circulate` sends the cards. :func:`answer` records what
somebody said. :func:`refresh` brings every copy back into agreement, and is what makes
the other two worth having.
"""

import hashlib
import logging
from datetime import timedelta

from django.db import transaction
from django.db.models import Exists, OuterRef, Q
from django.utils import timezone

from . import channels, notify, wording
from .channels import Action, Message, Undeliverable
from .models import (
    Assignment,
    BriefRecipient,
    CentreCoordinator,
    Notification,
    Program,
    Setting,
    TeacherSlot,
    Training,
)

logger = logging.getLogger(__name__)

CONFIRMED = "✓"
AWAITING = "–"
PROBLEM = "!"

MARKS = {
    BriefRecipient.Standing.CONFIRMED: CONFIRMED,
    BriefRecipient.Standing.AWAITING: AWAITING,
    BriefRecipient.Standing.PROBLEM: PROBLEM,
}

# Teachers first, then the coordinators, in the order the region's own email lists them.
# Wide gaps so a slot can be inserted without renumbering anybody.
TEACHER_BAND = 100
PROGRAM_COORDINATOR_BAND = 500
CENTRE_COORDINATOR_BAND = 700

def signoff(region=None):
    from .models.places import team_name

    return "In Love, Light and Laughter,\n" + team_name(region)


# --------------------------------------------------------------------------- wording


def role_word(teacher=None, required_training=None):
    """"Ishanga" or "teacher", decided by what the person has trained in.

    The roster holds Hatha Yoga teachers and Ishangas in one table and calls them all
    teachers, which is the only word that covers both. But the region's own word for
    somebody who has done the Ishanga progression is Ishanga, and a schedule mail that
    calls them a teacher reads as though an outsider wrote it.

    It is the training that makes an Ishanga, not the program: somebody who has done the
    progression is an Ishanga on a Surya Kriya as much as on an IE 7 Day. So the word
    is picked per person, per line of the card — the same brief can carry a Conducting
    Ishanga and a supporting Hatha Yoga teacher, which is what those two people are.

    An empty slot has nobody to ask, so it borrows the word from the training the slot
    calls for: a slot wanting a progression rung will be filled by an Ishanga.
    """
    if teacher is not None:
        return "Ishanga" if teacher.is_ishanga else "teacher"
    if required_training is not None and required_training.kind == Training.Kind.LADDER:
        return "Ishanga"
    return "teacher"


def slot_label(slot, word):
    return f"{slot.get_role_display()} {word}"


def day(date):
    """"Sun 2 Aug 2026" — with the weekday, which is how people place a date."""
    return f"{date.strftime('%a')} {date.day} {date.strftime('%b %Y')}"


def dates(program):
    if program.start_date == program.end_date:
        return day(program.start_date)
    return f"{day(program.start_date)} to {day(program.end_date)}"


def contact(person):
    number = (person.whatsapp_number or "").strip()
    return f"{person.full_name} · {number}" if number else person.full_name


def headline(program):
    title = program.type_label
    if program.language_id:
        title = f"{title} — {program.language.name}"
    return title


def subject_for(program):
    where = program.centre.name if program.centre else "region-wide / online"
    return f"Program schedule: {program.type_label} at {where}, {dates(program)}"


def where_lines(program):
    """Centre, hall, street address, and something tappable.

    The map link is last and on its own line because it is the part people actually use.
    A written address in this region is frequently ambiguous — two Osho Drives, a road
    that locals call something else — and an Ishanga driving in from another city at
    5 a.m. needs a link, not a puzzle.
    """
    lines = [program.centre.name if program.centre else "Region-wide / online"]
    venue = program.venue
    if venue:
        lines.append(venue.name)
        address = (venue.address or "").strip()
        if address:
            lines.extend(part.strip() for part in address.splitlines() if part.strip())
        if venue.maps_url:
            lines.append(f"Map: {venue.maps_url}")
        else:
            lines.append("Map: not on file — please ask the program coordinator.")
    else:
        lines.append("Hall not confirmed yet.")
    if program.support_email:
        lines.append(f"Questions: {program.support_email}")
    return lines


# ---------------------------------------------------------------------------- the roster


def slot_rows(program):
    """Every teacher position on the program, filled or not, in the region's order.

    Unfilled positions stay on the card. A brief that silently omits the slot nobody has
    accepted yet reads as a complete program, and the one thing everyone on the thread
    needs to know is which seat is still empty.
    """
    slots = (
        TeacherSlot.objects.filter(program=program, support_job__isnull=True)
        .select_related("required_training")
        .order_by("sort_order", "pk")
    )
    live = {
        assignment.teacher_slot_id: assignment.teacher
        for assignment in Assignment.objects.filter(
            teacher_slot__program=program, withdrawn_at__isnull=True
        )
        .select_related("teacher__person")
        .prefetch_related("teacher__trainings")
    }

    rows = []
    for index, slot in enumerate(slots):
        teacher = live.get(slot.pk)
        if teacher is None and not slot.is_required:
            # An extra seat nobody is in is not news: the program is not short of it.
            continue
        word = role_word(teacher=teacher, required_training=slot.required_training)
        rows.append(
            {
                "label": slot_label(slot, word),
                "person": teacher.person if teacher else None,
                "fallback": slot.unresolved_teacher_name,
                "sort_order": TEACHER_BAND + index,
            }
        )
    return rows


def coordinator_rows(program):
    """The program's own coordinators, then the centre's."""
    rows = []
    for index, coordinator in enumerate(
        program.coordinators.select_related("person").order_by("pk")
    ):
        rows.append(
            {
                "label": "Program coordinator",
                "person": coordinator.person,
                "fallback": "",
                "sort_order": PROGRAM_COORDINATOR_BAND + index,
            }
        )
    if program.centre_id:
        # Representative before logistics — the order the region reads them in. Sorted
        # here rather than in the query, because the stored codes happen to sort the
        # wrong way round and a database ordering would silently be alphabetical.
        centre_roles = sorted(
            CentreCoordinator.objects.filter(centre_id=program.centre_id).select_related(
                "person"
            ),
            key=lambda role: (role.kind != CentreCoordinator.Kind.REPRESENTATIVE, role.pk),
        )
        for index, role in enumerate(centre_roles):
            label = (
                "Centre coordinator"
                if role.kind == CentreCoordinator.Kind.REPRESENTATIVE
                else "Centre logistics"
            )
            rows.append(
                {
                    "label": label,
                    "person": role.person,
                    "fallback": "",
                    "sort_order": CENTRE_COORDINATOR_BAND + index,
                }
            )
    return rows


def roster(program):
    """Every line of the card, teachers then coordinators.

    A person holding two roles — a centre coordinator who is also the supporting Ishanga,
    which happens constantly — appears once, under the first role that named them, and is
    written to only once. The email thread had the same person on the To: line twice and
    nobody minded; a card with two Confirm buttons for one person is a bug.
    """
    rows = slot_rows(program) + coordinator_rows(program)
    seen = set()
    for row in rows:
        person = row["person"]
        row["duplicate"] = bool(person and person.pk in seen)
        if person:
            seen.add(person.pk)
    return rows


# ----------------------------------------------------------------------- the recipients


@transaction.atomic
def sync_recipients(program):
    """Bring the recipient rows into line with who is actually on the program.

    Returns ``(current, departed)``. Somebody who has come off the program keeps their
    row until the caller has had a chance to tell them — a live Confirm button under a
    program they are no longer on is worse than no message at all.
    """
    existing = {row.person_id: row for row in program.brief_recipients.all()}
    current, wanted = [], set()

    for row in roster(program):
        person = row["person"]
        if not person or row["duplicate"] or not person.is_active:
            continue
        wanted.add(person.pk)
        recipient = existing.get(person.pk)
        if recipient is None:
            recipient = BriefRecipient.objects.create(
                program=program,
                person=person,
                role_label=row["label"],
                sort_order=row["sort_order"],
            )
        elif (recipient.role_label, recipient.sort_order) != (row["label"], row["sort_order"]):
            recipient.role_label = row["label"]
            recipient.sort_order = row["sort_order"]
            recipient.save(update_fields=["role_label", "sort_order"])
        current.append(recipient)

    departed = [row for person_id, row in existing.items() if person_id not in wanted]
    current.sort(key=lambda r: (r.sort_order, r.pk))
    return current, departed


def standings(program):
    """Person id -> their standing, for drawing the roster."""
    return {
        row.person_id: row for row in program.brief_recipients.select_related("person")
    }


# ------------------------------------------------------------------------------ the card


def roster_block(program, marks_by_person):
    lines, teachers, coordinators = [], [], []
    for row in roster(program):
        person = row["person"]
        if row["duplicate"]:
            continue
        if person:
            recipient = marks_by_person.get(person.pk)
            mark = MARKS[recipient.standing] if recipient else AWAITING
            detail = contact(person)
            if recipient and recipient.note:
                detail = f"{detail}\n    {recipient.note}"
        elif row["fallback"]:
            mark, detail = AWAITING, f"{row['fallback']} (not yet on the roster)"
        else:
            mark, detail = AWAITING, "not yet allocated"
        block = teachers if row["sort_order"] < PROGRAM_COORDINATOR_BAND else coordinators
        block.append(f" {mark} {row['label']}\n   {detail}")

    if teachers:
        lines.append("WHO IS ON THIS PROGRAM\n")
        lines.extend(teachers)
    if coordinators:
        lines.append("\nCOORDINATORS\n")
        lines.extend(coordinators)
    return "\n".join(lines)


def tally(marks_by_person):
    people = list(marks_by_person.values())
    confirmed = sum(1 for row in people if row.standing == BriefRecipient.Standing.CONFIRMED)
    return confirmed, len(people)


def last_change(marks_by_person):
    """When the roster last actually moved — not when this copy was drawn.

    The difference is load-bearing. A render clock would make every copy's fingerprint
    change every time anybody breathed, the comparison in :func:`refresh` would never
    skip anything, and ten chats would be rewritten to say the same thing at a new time.
    """
    stamps = [row.responded_at for row in marks_by_person.values() if row.responded_at]
    return max(stamps) if stamps else None


def own_standing_line(recipient):
    if recipient.standing == BriefRecipient.Standing.CONFIRMED:
        return "You have confirmed. If anything changes, press the button below."
    if recipient.standing == BriefRecipient.Standing.PROBLEM:
        return (
            "You have said there is a problem. The coordinators can see it. "
            "Press Confirm if it is resolved."
        )
    return "Please confirm below, so everyone above can see you are coming."


def template_channel(channel_name):
    """Which of a message's two templates a delivery channel uses."""
    return wording.EMAIL if channel_name in ("", None, "email") else wording.CHAT


def card_for(recipient, marks_by_person=None, channel="email"):
    """The whole message one person sees, and the buttons under it.

    The words around the roster come from the brief's template for that channel, which
    the admin can rewrite. The roster, the tally and the person's own line are always
    worked out here and filled in, so no template can leave somebody off the card.
    """
    program = recipient.program
    marks = marks_by_person if marks_by_person is not None else standings(program)
    confirmed, total = tally(marks)
    moved = last_change(marks)

    tally_lines = [
        f"{confirmed} of {total} confirmed.  "
        f"{CONFIRMED} confirmed, {AWAITING} yet to confirm, {PROBLEM} see the note."
    ]
    if moved:
        tally_lines.append(f"Last answer {timezone.localtime(moved):%d %b, %I:%M %p}.")

    context = wording.context_for(
        program,
        recipient.person,
        role_label=recipient.role_label,
        headline=headline(program),
        dates=dates(program),
        where="\n".join(where_lines(program)),
        roster=roster_block(program, marks),
        tally="\n".join(tally_lines),
        own_line=own_standing_line(recipient),
    )
    subject, body = wording.compose("brief", context)[template_channel(channel)]
    return Message(
        subject=subject or subject_for(program), body=body, actions=actions_for(recipient)
    )


def preview(program):
    """The card as it would look, writing nothing and sending nothing.

    "What will they actually get?" is a fair thing to ask before pressing a button that
    writes to fifteen people, and it should not cost a row in the database to find out.
    Rendered for the first person on the roster, since only the greeting and the closing
    line differ between copies.

    Answers already given are shown as they stand. A preview of a brief that is halfway
    round, drawn as though nobody had replied, would be a picture of something that never
    existed — and the whole reason to look is to see where things have got to.
    """
    already = standings(program)
    rows = []
    for row in roster(program):
        person = row["person"]
        if not person or row["duplicate"] or not person.is_active:
            continue
        rows.append(
            already.get(person.pk)
            or BriefRecipient(
                program=program,
                person=person,
                role_label=row["label"],
                sort_order=row["sort_order"],
            )
        )
    if not rows:
        return None
    return card_for(rows[0], {row.person_id: row for row in rows})


def actions_for(recipient):
    """Confirm and its opposite, as a button in chat and a link everywhere else.

    Both stay live for as long as the program is ahead of us. Somebody who confirmed in
    May and is taken ill in July needs a way to say so, and taking the buttons away the
    moment they answer would send them looking for a phone number instead.
    """
    confirm = channels.site_url(f"/brief/{recipient.token}/confirm/")
    problem = channels.site_url(f"/brief/{recipient.token}/problem/")
    return [
        Action("Confirm", url=confirm, callback=f"brief:yes:{recipient.pk}"),
        Action("I have a problem", url=problem, callback=f"brief:no:{recipient.pk}"),
    ]


def fingerprint(message):
    """What this copy is currently showing, small enough to store and compare.

    Telegram treats an edit that changes nothing as an error rather than a no-op, and
    every answer refreshes every copy, so most refreshes must be skipped before they are
    attempted. The button labels are folded in because they are part of what was sent.
    """
    payload = "\n".join(
        [message.subject, message.body, *(action.label for action in message.actions)]
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:32]


# ------------------------------------------------------------------------- circulating


def log_sent(recipient, channel_name, message):
    """Record the circulation in the notification log, where everything else is.

    One row per person per program: re-sending a lost card is the same event, not a new
    one, and the unique index on the purpose key is what keeps it that way. The log keeps
    the card as it was first sent, which is the point of a log — what the card says today
    is on the card.
    """
    row = notify.queue(
        Notification.Kind.BRIEF,
        recipient.person,
        subject=message.subject,
        body=message.body,
        scheduled_for=timezone.now(),
        program=recipient.program,
        dedupe_key=f"brief:{recipient.program_id}:{recipient.person_id}",
    )
    if row:
        row.mark_sent(channel_name)
    return row


def send_card(recipient, marks_by_person=None):
    """Deliver one person's copy and remember where it landed.

    Raises :class:`~core.channels.Undeliverable` if there is no way to reach them, which
    the caller counts rather than treats as a failure of the circulation — somebody with
    neither email nor Telegram is a gap in the roster, not a broken send.
    """
    channel_name, reference = channels.deliver_tracked(
        lambda name: card_for(recipient, marks_by_person, channel=name), recipient.person
    )
    message = card_for(recipient, marks_by_person, channel=channel_name)
    recipient.record_copy(
        channel_name,
        channels.CHANNELS[channel_name].address_for(recipient.person),
        reference,
        fingerprint(message),
    )
    log_sent(recipient, channel_name, message)
    return channel_name


def retire(recipient):
    """Tell somebody they have come off the program, then drop their line.

    Their card is rewritten without buttons rather than left sitting there — an Ishanga
    who withdrew last week must not still be holding a live Confirm.
    """
    if recipient.has_live_copy:
        farewell = Message(
            subject=subject_for(recipient.program),
            body=(
                f"Namaskaram {recipient.person.full_name},\n\n"
                "You are no longer listed on this program, so there is nothing to "
                "confirm here. If that is a surprise, please contact the program "
                f"coordinator.\n\n{signoff(recipient.program.region)}"
            ),
            actions=[],
        )
        try:
            channels.update_sent(
                recipient.copy_channel, farewell, recipient.copy_address, recipient.copy_reference
            )
        except Exception:  # noqa: BLE001 — a stale card must not block the roster
            logger.warning("could not retire brief card for %s", recipient.person_id)
    recipient.delete()


def circulate(program, missed_only=False):
    """Send the brief to everyone on it, and bring existing copies up to date.

    Safe to run again: people who already hold a card have it refreshed rather than
    receiving a second one. That is what makes it usable after a teacher is swapped or
    a venue is finally confirmed — run it again and every copy tells the new truth.

    ``missed_only`` is the regular run catching up after an outage: it sends only to
    people it already tried and failed to reach, never to somebody added since — that
    stays a coordinator's call — and leaves the roster alone.
    """
    if missed_only:
        now = timezone.now()
        current = [
            row
            for row in program.brief_recipients.select_related("person")
            if row.tried_at and not row.circulated_at and row.person.is_active
            and row.tries < notify.MAX_TRIES
            and row.tried_at <= now - notify.FIRST_WAIT * 3 ** max(row.tries - 1, 0)  # waiting longer each time
        ]
        departed = []
        on_roster = {row["person"].pk for row in roster(program) if row["person"]}
        current = [row for row in current if row.person_id in on_roster]
    else:
        current, departed = sync_recipients(program)
    for recipient in departed:
        retire(recipient)

    everyone = program.brief_recipients.all() if missed_only else current
    marks = {recipient.person_id: recipient for recipient in everyone}
    summary = {"sent": 0, "refreshed": 0, "unreachable": 0, "failed": 0, "people": len(current)}

    for recipient in current:
        # Whether they have already been written to, which is not the same question as
        # whether their copy can be edited. An email carries no message id to point at
        # later, so it never has a live copy — and asking the wrong question here would
        # post a fresh brief to every email recipient on every run.
        if recipient.circulated_at:
            continue
        recipient.tried_at = timezone.now()
        if not missed_only:
            recipient.tries = 0  # circulated again by hand: a fresh start
        recipient.save(update_fields=["tried_at", "tries"])
        try:
            send_card(recipient, marks)
        except Undeliverable as exc:
            summary["unreachable"] += 1
            logger.info("brief: no way to reach %s — %s", recipient.person, exc)
            # No address on file is not an outage: trying again every few minutes would
            # change nothing. A coordinator circulating again picks them up later.
            recipient.tried_at = None
            recipient.save(update_fields=["tried_at"])
        except Exception as exc:  # noqa: BLE001 — one bad address must not stop the rest
            summary["failed"] += 1
            logger.exception("brief: could not send to %s", recipient.person_id)
            recipient.tries += 1
            recipient.save(update_fields=["tries"])
            if recipient.tries >= notify.MAX_TRIES:
                gave_up(recipient, exc)
        else:
            summary["sent"] += 1

    summary["refreshed"] = refresh(program)
    return summary


def gave_up(recipient, error):
    """Six tries failed: stop, and tell the admins so somebody sends it by hand."""
    from .models import Login, Notification

    program = recipient.program
    body = (
        f"The brief for {program.type_label} ({notify.when(program)}) could not be sent to "
        f"{recipient.person.full_name}, even after trying six times over several hours.\n\n"
        f"The last reason: {str(error)[:300]}\n\n"
        "The app has stopped trying. Please check their email address, or send them the "
        "brief by hand. Circulating the brief again from the program page tries once more."
    ) + notify.signoff()
    for login in Login.objects.filter(
        role=Login.Role.ADMIN, person__is_active=True, user__is_active=True
    ).exclude(person__email="").select_related("person"):
        notify.queue(
            Notification.Kind.SEND_FAILURES,
            login.person,
            subject=f"Brief not delivered to {recipient.person.full_name}",
            body=body,
            scheduled_for=timezone.now(),
            program=program,
            dedupe_key=f"brief-gave-up:{recipient.pk}:{login.person_id}",
            send_by=Notification.Channel.EMAIL,
        )


def refresh(program):
    """Rewrite every live copy so they all agree. Returns how many actually changed.

    The one operation the whole design rests on. Called after every answer, and after
    anything else that changes the roster, so that what the second Ishanga sees when
    they open their chat is what the first Ishanga saw when they pressed the button.
    """
    recipients = list(program.brief_recipients.select_related("person"))
    marks = {recipient.person_id: recipient for recipient in recipients}
    changed = 0

    for recipient in recipients:
        if not recipient.has_live_copy:
            continue
        message = card_for(recipient, marks, channel=recipient.copy_channel)
        digest = fingerprint(message)
        if digest == recipient.copy_fingerprint:
            continue
        try:
            channels.update_sent(
                recipient.copy_channel,
                message,
                recipient.copy_address,
                recipient.copy_reference,
            )
        except Exception as exc:  # noqa: BLE001 — one dead card must not stop the rest
            logger.warning(
                "brief: could not update %s's card — %s", recipient.person_id, exc
            )
            # The message was deleted, or the person blocked the bot. Stop trying; their
            # standing still counts on everybody else's copy.
            if "not found" in str(exc).lower() or "blocked" in str(exc).lower():
                recipient.forget_copy()
            continue
        recipient.copy_fingerprint = digest
        recipient.save(update_fields=["copy_fingerprint"])
        changed += 1

    return changed


# ----------------------------------------------------------------------------- answering


def answer(recipient, standing, channel, note=""):
    """Record what one person said, then make every other copy show it.

    Returns ``(changed, sentence)`` — the sentence being what to say back, identical
    whether the answer arrived from a Telegram button, an email link, or a coordinator
    typing in what somebody told them on the phone.
    """
    changed = recipient.answer(standing, channel, note=note)
    try:
        refresh(recipient.program)
    except Exception:  # noqa: BLE001 — the answer is recorded; the cards can lag
        logger.exception("brief: refresh failed after %s answered", recipient.person_id)

    if standing == BriefRecipient.Standing.CONFIRMED:
        sentence = (
            f"Thank you. You are confirmed as the {recipient.role_label} for "
            f"{recipient.program.type_label} ({dates(recipient.program)})."
        )
    else:
        sentence = (
            "Noted, and the coordinators can see it. Please contact the program "
            "coordinator directly so it can be sorted out."
        )
    return changed, sentence


def outstanding(program):
    """Who has not answered yet — what a coordinator chases."""
    return [
        recipient
        for recipient in program.brief_recipients.select_related("person")
        if not recipient.is_answered
    ]


# --------------------------------------------------------------------------- the sweep


def circulate_due(today=None):
    """Circulate the brief for programs starting soon, if the region has switched it on.

    Off unless ``brief-lead-days`` is set to something above zero, because this posts to
    real people the moment the cron next runs. Set it to 7 in the admin and the brief
    goes out a week ahead, which is when the region sends it by hand today.

    Programs already circulated are not sent again — their cards are kept current by
    :func:`refresh` instead. But anybody the first round failed to reach (Telegram down,
    the mail server out) is tried again on every run until it arrives.
    """
    from .models import RegionSetting

    leads = [Setting.get_int("brief-lead-days", 0)]
    leads += [
        int(v) for v in RegionSetting.objects.filter(key="brief-lead-days").values_list("value", flat=True)
        if str(v).strip().isdigit()
    ]
    reach = max(leads)
    if reach <= 0:
        return {}

    today = today or timezone.localdate()
    sent = BriefRecipient.objects.filter(program=OuterRef("pk"), circulated_at__isnull=False)
    missed = BriefRecipient.objects.filter(
        program=OuterRef("pk"), circulated_at__isnull=True, tried_at__isnull=False
    )
    programs = (
        Program.objects.filter(
            start_date__gte=today, start_date__lte=today + timedelta(days=reach)
        )
        .exclude(status__in=[Program.Status.COMPLETED, Program.Status.CANCELLED])
        .annotate(already=Exists(sent), missed=Exists(missed))
        .filter(Q(already=False) | Q(missed=True))
        .select_related("program_type", "program_type__category", "centre", "venue", "language")
    )

    done = {}
    for program in programs:
        # Each region sets its own lead; the query above only looked far enough for the
        # widest of them.
        lead = Setting.get_int("brief-lead-days", 0, region=program.region_id)
        if lead <= 0 or (program.start_date - today).days > lead:
            continue
        try:
            done[program.pk] = circulate(program, missed_only=program.already)
        except Exception:  # noqa: BLE001 — one program must not stop the sweep
            logger.exception("brief: could not circulate program %s", program.pk)
    return done
