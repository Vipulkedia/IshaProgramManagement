"""Pair every program with the review its type comes with (IE 4D → SCK Review).

Links a review already at the centre on the right day; adds one for programs still
ahead that have none. Past programs are linked if their review is there, never given
a new one. Safe to run again: a program already paired is left alone.

    manage.py link_reviews --dry-run
    manage.py link_reviews
"""

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from core import linked
from core.models import Program


class _RollBack(Exception):
    pass


class Command(BaseCommand):
    help = "Link each IE 4D to its SCK Review, and add the missing ones for programs still ahead."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Show what would change; change nothing.")

    def handle(self, *args, **options):
        programs = (
            Program.objects.filter(program_type__review_type__isnull=False, part_of__isnull=True)
            .exclude(status=Program.Status.CANCELLED)
            .select_related("program_type", "centre")
            .order_by("start_date")
        )
        try:
            with transaction.atomic():
                found, made = linked.link_all(programs, create_from=timezone.localdate())
                self.stdout.write(f"{programs.count()} program(s) that come with a review.")
                self.stdout.write(f"{found} linked to a review already there.")
                self.stdout.write(f"{made} review(s) added for programs still ahead.")
                if options["dry_run"]:
                    raise _RollBack()
        except _RollBack:
            self.stdout.write(self.style.WARNING("Dry run — nothing was changed."))
            return
        self.stdout.write(self.style.SUCCESS("Done."))
