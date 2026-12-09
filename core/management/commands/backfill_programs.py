"""Give imported programs the pieces the old workbook never held.

The workbook recorded *what* was scheduled, not how it should be staffed. So the 592
imported programs arrived with no teacher slots except where a name happened to be
written in, no language, and — for any category whose rules were added later — no
milestones. The invitation workflow cannot do anything for a program with no slots, so
this is the step that switches it on for the existing schedule.

It only ever fills blanks. A program that already has slots, a language or milestones is
left exactly as it is, so this is safe to run again after every round of catalog tidying.

    python manage.py backfill_programs --dry-run
    python manage.py backfill_programs
    python manage.py backfill_programs --include-past   # also programs already run
"""

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from core import models


class Command(BaseCommand):
    help = "Fill in teacher slots, languages and milestones that the import could not supply."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Report only, change nothing.")
        parser.add_argument(
            "--include-past",
            action="store_true",
            help="Also touch programs that have already run. Rarely wanted.",
        )

    def handle(self, *args, **options):
        programs = models.Program.objects.select_related(
            "program_type", "program_type__category"
        ).exclude(status=models.Program.Status.CANCELLED)
        if not options["include_past"]:
            programs = programs.filter(start_date__gte=timezone.localdate())

        slots_made = languages_set = milestones_made = 0
        no_template = {}

        with transaction.atomic():
            for program in programs:
                if not program.teacher_slots.exists():
                    if options["dry_run"]:
                        made = program.program_type.slot_templates.count()
                    else:
                        made = len(program.create_slots_from_template())
                    slots_made += made
                    if not made:
                        no_template[program.program_type.name] = (
                            no_template.get(program.program_type.name, 0) + 1
                        )

                if program.language_id is None and program.program_type.default_language_id:
                    languages_set += 1
                    if not options["dry_run"]:
                        program.language_id = program.program_type.default_language_id
                        program.save(update_fields=["language"])

                if not program.stage_statuses.exists():
                    if options["dry_run"]:
                        milestones_made += models.StageDeadlineRule.objects.filter(
                            program_category=program.program_type.category_id
                        ).count()
                    else:
                        milestones_made += len(models.create_stage_statuses(program))

            if options["dry_run"]:
                transaction.set_rollback(True)

        verb = "Would create" if options["dry_run"] else "Created"
        self.stdout.write(f"{verb} {slots_made} teacher slot(s).")
        self.stdout.write(
            f"{'Would set' if options['dry_run'] else 'Set'} the language on "
            f"{languages_set} program(s) from their type's default."
        )
        self.stdout.write(f"{verb} {milestones_made} milestone(s).")

        if no_template:
            self.stdout.write(
                self.style.WARNING(
                    "\nThese program types have no slot templates, so their programs still "
                    "have no slots and cannot be staffed. Set the templates under "
                    "Program types in the admin, then run this again:"
                )
            )
            for name, count in sorted(no_template.items(), key=lambda item: -item[1]):
                self.stdout.write(f"  {name} — {count} program(s)")

        if options["dry_run"]:
            self.stdout.write("\nNothing was changed (--dry-run).")
