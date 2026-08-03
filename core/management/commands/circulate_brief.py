"""Send the program brief — the card that replaced the schedule email.

    python manage.py circulate_brief --program 340            # one program
    python manage.py circulate_brief --program 340 --preview  # show it, send nothing
    python manage.py circulate_brief --within 7               # everything starting inside a week
    python manage.py circulate_brief --within 7 --refresh-only # no new cards, just bring them current

Safe to run again. People who already hold a card have it rewritten rather than sent a
second one, which is what makes this the command to run after a teacher is swapped or the
venue is finally confirmed.
"""

from datetime import timedelta

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from core import briefing
from core.models import Program


class Command(BaseCommand):
    help = "Circulate the program brief, or bring every copy of it up to date."

    def add_arguments(self, parser):
        parser.add_argument("--program", type=int, help="One program, by its id.")
        parser.add_argument(
            "--within",
            type=int,
            help="Every program starting within this many days from today.",
        )
        parser.add_argument(
            "--preview",
            action="store_true",
            help="Print the card and send nothing. Needs --program.",
        )
        parser.add_argument(
            "--refresh-only",
            action="store_true",
            help="Bring existing cards up to date, but send no new ones.",
        )

    def targets(self, options):
        base = Program.objects.select_related(
            "program_type", "program_type__category", "centre", "venue", "language"
        )
        if options["program"]:
            program = base.filter(pk=options["program"]).first()
            if not program:
                raise CommandError(f"No program with id {options['program']}.")
            return [program]
        if options["within"] is None:
            raise CommandError("Give me either --program or --within.")

        today = timezone.localdate()
        return list(
            base.filter(
                start_date__gte=today,
                start_date__lte=today + timedelta(days=options["within"]),
            )
            .exclude(status__in=[Program.Status.COMPLETED, Program.Status.CANCELLED])
            .order_by("start_date")
        )

    def handle(self, *args, **options):
        programs = self.targets(options)

        if options["preview"]:
            if len(programs) != 1:
                raise CommandError("--preview shows one card, so it needs --program.")
            message = briefing.preview(programs[0])
            if not message:
                raise CommandError(
                    "Nobody is on that program yet — no assigned teachers and no "
                    "coordinators — so there is no card to show."
                )
            self.stdout.write(self.style.MIGRATE_HEADING(message.subject))
            self.stdout.write("")
            self.stdout.write(message.body)
            self.stdout.write("")
            self.stdout.write(
                self.style.WARNING(
                    "Buttons: " + " / ".join(a.label for a in message.actions)
                )
            )
            self.stdout.write("Nothing was sent (--preview).")
            return

        if not programs:
            self.stdout.write("No programs match. Nothing to do.")
            return

        totals = {"sent": 0, "refreshed": 0, "unreachable": 0, "failed": 0}
        for program in programs:
            if options["refresh_only"]:
                changed = briefing.refresh(program)
                totals["refreshed"] += changed
                self.stdout.write(f"  {program}: {changed} card(s) brought up to date")
                continue

            summary = briefing.circulate(program)
            for key in totals:
                totals[key] += summary[key]
            self.stdout.write(
                f"  {program}: {summary['people']} on the brief, {summary['sent']} sent, "
                f"{summary['refreshed']} refreshed"
                + (
                    f", {summary['unreachable']} unreachable"
                    if summary["unreachable"]
                    else ""
                )
                + (f", {summary['failed']} failed" if summary["failed"] else "")
            )

        self.stdout.write(
            self.style.SUCCESS(
                f"{totals['sent']} card(s) sent, {totals['refreshed']} brought up to date."
            )
        )
        if totals["unreachable"]:
            self.stdout.write(
                self.style.WARNING(
                    f"{totals['unreachable']} person/people have neither an email address "
                    "nor a connected Telegram account, so they got nothing. Their line "
                    "still shows on everyone else's card."
                )
            )
        if totals["failed"]:
            self.stdout.write(
                self.style.ERROR(f"{totals['failed']} failed — see the log for why.")
            )
