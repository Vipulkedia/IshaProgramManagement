"""Top up the message queue and send whatever has come due.

The whole scheduled side of the system is this one command on a cron every few minutes.
No message queue, no worker, no Redis — the database is the queue. Both halves are safe
to repeat: queueing never writes the same message twice, and every message is claimed
before it is sent, so two runs that overlap send it once.

If ``HEALTHCHECK_URL`` is set, each run ends by calling it — point it at a free "still
alive" monitor (healthchecks.io, for one), which raises the alarm when the calls stop.

    python manage.py send_due_notifications              # queue, then send
    python manage.py send_due_notifications --dry-run    # queue nothing, send nothing
    python manage.py send_due_notifications --queue-only # fill the queue, send later
"""

import logging

import requests
from django.conf import settings
from django.core.management.base import BaseCommand

from core import briefing, notify
from core.models import Notification

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Queue any messages now due and send everything that is due."

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Report what would be queued and sent, and change nothing.",
        )
        parser.add_argument(
            "--queue-only",
            action="store_true",
            help="Work out what is due and queue it, but send nothing yet.",
        )
        parser.add_argument(
            "--limit", type=int, default=200, help="Most messages to send in one run."
        )

    def handle(self, *args, **options):
        if options["dry_run"]:
            return self.dry_run()

        queued = notify.queue_all()
        total = sum(queued.values())
        for label, count in queued.items():
            if count:
                self.stdout.write(f"  {label}: {count}")
        self.stdout.write(f"Queued {total} new message{'' if total == 1 else 's'}.")

        if options["queue_only"]:
            waiting = Notification.objects.filter(
                status=Notification.Status.SCHEDULED
            ).count()
            self.stdout.write(f"{waiting} waiting to go out. Nothing sent (--queue-only).")
            self.still_alive()
            return

        # Briefs are not queued rows — they are live cards that get edited in place —
        # so they are circulated here rather than swept up by send_due below. Does
        # nothing at all unless the region has set brief-lead-days above zero.
        briefs = briefing.circulate_due()
        if briefs:
            people = sum(run["sent"] for run in briefs.values())
            self.stdout.write(
                f"Circulated the brief for {len(briefs)} program"
                f"{'' if len(briefs) == 1 else 's'} — {people} card"
                f"{'' if people == 1 else 's'} sent."
            )

        if notify.queue_failure_alert():
            self.stdout.write(self.style.WARNING("Some messages failed — the admins are being told."))

        tally = notify.send_due(limit=options["limit"])
        routes = ", ".join(f"{n} by {name}" for name, n in tally["by_channel"].items())
        self.stdout.write(
            self.style.SUCCESS(f"Sent {tally['sent']}{' — ' + routes if routes else ''}.")
        )
        if tally["skipped"]:
            self.stdout.write(
                self.style.WARNING(
                    f"{tally['skipped']} had nobody to send to — no email and no chat "
                    "account. See the Messages screen."
                )
            )
        if tally["retrying"]:
            self.stdout.write(
                self.style.WARNING(
                    f"{tally['retrying']} did not go through and will be tried again later."
                )
            )
        if tally["held"]:
            self.stdout.write(
                self.style.WARNING(
                    f"{tally['held']} held until tomorrow morning: today's email limit is used up."
                )
            )
        if tally["out_of_date"]:
            self.stdout.write(
                f"{tally['out_of_date']} had gone out of date and were called off, not sent."
            )
        if tally["failed"]:
            self.stdout.write(
                self.style.ERROR(
                    f"{tally['failed']} failed. The reason is on each row in Messages."
                )
            )
        self.still_alive()

    def still_alive(self):
        """Tell the outside monitor this run happened. Never lets a failure stop the run."""
        url = getattr(settings, "HEALTHCHECK_URL", "")
        if not url:
            return
        try:
            requests.get(url, timeout=10)
        except requests.RequestException as exc:
            logger.warning("Could not reach the still-alive monitor: %s", exc)

    def dry_run(self):
        """Report the state without touching anything.

        Deliberately does not simulate queueing: working out what *would* be queued
        means running the same sweeps, and a sweep that writes nothing cannot report
        honestly on a database it did not change.
        """
        waiting = Notification.objects.filter(status=Notification.Status.SCHEDULED)
        due = [row for row in waiting if row.is_due]
        self.stdout.write(f"{waiting.count()} scheduled, {len(due)} of them due now.")
        for row in due[:20]:
            self.stdout.write(f"  {row.get_kind_display()} -> {row.person} ({row.subject})")
        if len(due) > 20:
            self.stdout.write(f"  ... and {len(due) - 20} more")
        self.stdout.write("Nothing was queued or sent (--dry-run).")
