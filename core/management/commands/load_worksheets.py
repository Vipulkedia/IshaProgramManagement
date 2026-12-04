"""Load the filled-in worksheets back into the database.

    python manage.py load_worksheets --dry-run     # check first, changes nothing
    python manage.py load_worksheets

Validates every value before writing. Anything it cannot understand is reported with its
row number and skipped, so a typo in one row never spoils the rest.
"""

import csv
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction

from core import models

OUTPUT_DIR = "data/migration-worksheets"


class _Rollback(Exception):
    """Raised to abort the transaction on a dry run."""


def read_rows(path):
    if not path.exists():
        return None
    with path.open(newline="", encoding="utf-8-sig") as handle:
        return list(csv.DictReader(handle))


def column(row, prefix):
    """Find a column by its opening words — headings carry help text after them."""
    for key, value in row.items():
        if key and key.lower().startswith(prefix.lower()):
            return (value or "").strip()
    return ""


class Command(BaseCommand):
    help = "Load the filled migration worksheets (venues, teacher requirements, languages)."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Report, then roll back")
        parser.add_argument("--dir", default=OUTPUT_DIR, help="Folder holding the CSVs")

    def handle(self, *args, **options):
        folder = Path(settings.BASE_DIR) / options["dir"]
        self.problems = []
        self.changes = []

        try:
            with transaction.atomic():
                self.load_centres(folder / "1-centres.csv")
                self.load_teachers(folder / "2-teachers-to-resolve.csv")
                self.load_programs(folder / "3-programs-to-check.csv")
                self.load_venues(folder / "4-venues.csv")
                self.load_requirements(folder / "5-teacher-requirements.csv")
                self.load_languages(folder / "6-languages.csv")
                if options["dry_run"]:
                    raise _Rollback()
        except _Rollback:
            self.stdout.write(self.style.WARNING("Dry run — nothing was saved.\n"))

        self.stdout.write(self.style.MIGRATE_HEADING("Changes"))
        for line in self.changes or ["  nothing to do"]:
            self.stdout.write(f"  {line}")

        if self.problems:
            self.stdout.write(self.style.MIGRATE_HEADING("\nSkipped — needs fixing"))
            for line in self.problems:
                self.stdout.write(self.style.WARNING(f"  {line}"))
        else:
            self.stdout.write(self.style.SUCCESS("\nNo problems found."))

    # ----------------------------------------------------------------- centres

    def load_centres(self, path):
        rows = read_rows(path)
        if rows is None:
            self.problems.append(f"{path.name}: not found, skipped")
            return
        merged = deactivated = 0

        for number, row in enumerate(rows, start=2):
            name = column(row, "Centre")
            action = column(row, "Action").lower()
            if not name or action in {"", "keep"}:
                continue
            centre = models.Centre.objects.filter(name__iexact=name).first()
            if centre is None:
                self.problems.append(f"1-centres.csv row {number}: no centre called '{name}'")
                continue

            if action == "inactive":
                centre.is_active = False
                centre.save(update_fields=["is_active"])
                deactivated += 1
                continue

            if action != "merge":
                self.problems.append(
                    f"1-centres.csv row {number}: '{action}' should be keep, merge or inactive"
                )
                continue

            target_name = column(row, "If merge")
            target = models.Centre.objects.filter(name__iexact=target_name).first()
            if target is None:
                self.problems.append(
                    f"1-centres.csv row {number}: merging '{name}' but no centre called "
                    f"'{target_name}' to merge into"
                )
                continue
            if target.pk == centre.pk:
                self.problems.append(f"1-centres.csv row {number}: cannot merge '{name}' into itself")
                continue

            self.merge_centre(centre, target)
            merged += 1

        if merged:
            self.changes.append(f"Centres: {merged} merged away")
        if deactivated:
            self.changes.append(f"Centres: {deactivated} marked inactive")

    @staticmethod
    def merge_centre(source, target):
        """Move everything attached to ``source`` onto ``target``, then delete it."""
        models.Program.objects.filter(centre=source).update(centre=target)
        models.Teacher.objects.filter(home_centre=source).update(home_centre=target)
        models.CentreCoordinator.objects.filter(centre=source).update(centre=target)
        models.Volunteer.objects.filter(centre=source).update(centre=target)
        for venue in models.Venue.objects.filter(centre=source):
            if models.Venue.objects.filter(centre=target, name=venue.name).exists():
                venue.delete()
            else:
                venue.centre = target
                venue.save(update_fields=["centre"])
        source.delete()

    # ---------------------------------------------------------------- teachers

    def load_teachers(self, path):
        rows = read_rows(path)
        if rows is None:
            self.problems.append(f"{path.name}: not found, skipped")
            return
        added = linked = ignored = 0

        for number, row in enumerate(rows, start=2):
            raw_name = column(row, "Name in the old workbook")
            action = column(row, "Action").lower().replace(" ", "-")
            if not raw_name or action in {"", "ignore"}:
                ignored += bool(raw_name and action == "ignore")
                continue

            slots = models.TeacherSlot.objects.filter(unresolved_teacher_name=raw_name)
            if not slots.exists():
                self.problems.append(
                    f"2-teachers-to-resolve.csv row {number}: nothing is waiting on '{raw_name}'"
                )
                continue

            if action == "same-as":
                roster_name = column(row, "If same-as")
                teacher = models.Teacher.objects.filter(
                    person__full_name__iexact=roster_name
                ).first()
                if teacher is None:
                    self.problems.append(
                        f"2-teachers-to-resolve.csv row {number}: no teacher called '{roster_name}'"
                    )
                    continue
                linked += self.assign(slots, teacher)
            elif action == "add":
                teacher, error = self.create_teacher(row, raw_name, number)
                if error:
                    self.problems.append(error)
                    continue
                added += 1
                linked += self.assign(slots, teacher)
            else:
                self.problems.append(
                    f"2-teachers-to-resolve.csv row {number}: '{action}' should be add, "
                    f"same-as or ignore"
                )

        if added:
            self.changes.append(f"Teachers: {added} added to the roster")
        if linked:
            self.changes.append(f"Teachers: {linked} program slots assigned")
        if ignored:
            self.changes.append(f"Teachers: {ignored} names left unassigned on purpose")

    @staticmethod
    def assign(slots, teacher):
        count = 0
        for slot in slots:
            if not slot.assignments.filter(withdrawn_at__isnull=True).exists():
                models.Assignment.objects.create(teacher_slot=slot, teacher=teacher)
            slot.unresolved_teacher_name = ""
            slot.save(update_fields=["unresolved_teacher_name"])
            count += 1
        return count

    def create_teacher(self, row, name, number):
        prefix = "2-teachers-to-resolve.csv row"
        centre_name = column(row, "If add: home centre")
        centre = None
        if centre_name:
            centre = models.Centre.objects.filter(name__iexact=centre_name).first()
            if centre is None:
                return None, f"{prefix} {number}: no centre called '{centre_name}'"

        trainings = []
        for code in (column(row, "If add: trainings") or "").split(";"):
            code = code.strip().upper()
            if not code:
                continue
            training = models.Training.objects.filter(code__iexact=code).first()
            if training is None:
                return None, f"{prefix} {number}: '{code}' is not a training code"
            trainings.append(training)
        if not trainings:
            return None, f"{prefix} {number}: adding '{name}' needs at least one training"

        languages = []
        for language_name in (column(row, "If add: languages") or "").split(";"):
            language_name = language_name.strip()
            if not language_name:
                continue
            language = models.Language.objects.filter(name__iexact=language_name).first()
            if language is None:
                return None, f"{prefix} {number}: no language called '{language_name}'"
            languages.append(language)

        person, _ = models.Person.objects.get_or_create(
            full_name=name,
            defaults={
                "email": column(row, "If add: email"),
                "whatsapp_number": column(row, "If add: phone"),
            },
        )
        teacher, _ = models.Teacher.objects.get_or_create(
            person=person, defaults={"home_centre": centre}
        )
        for training in trainings:
            models.TeacherTraining.objects.get_or_create(teacher=teacher, training=training)
        if languages:
            teacher.languages.set(languages)
        return teacher, None

    # ---------------------------------------------------------------- programs

    def load_programs(self, path):
        rows = read_rows(path)
        if rows is None:
            self.problems.append(f"{path.name}: not found, skipped")
            return
        assigned = deleted = 0

        for number, row in enumerate(rows, start=2):
            type_name = column(row, "Program")
            starts = column(row, "Starts")
            action = column(row, "Action").lower().replace(" ", "-")
            if not type_name or action in {"", "keep"}:
                continue

            programs = models.Program.objects.filter(
                program_type__name__iexact=type_name, start_date=starts, centre__isnull=True
            )
            if not programs.exists():
                self.problems.append(
                    f"3-programs-to-check.csv row {number}: no centre-less "
                    f"'{type_name}' starting {starts}"
                )
                continue

            if action == "delete":
                deleted += programs.count()
                programs.delete()
            elif action == "set-centre":
                centre_name = column(row, "If set-centre")
                centre = models.Centre.objects.filter(name__iexact=centre_name).first()
                if centre is None:
                    self.problems.append(
                        f"3-programs-to-check.csv row {number}: no centre called '{centre_name}'"
                    )
                    continue
                assigned += programs.update(centre=centre)
            else:
                self.problems.append(
                    f"3-programs-to-check.csv row {number}: '{action}' should be keep, "
                    f"set-centre or delete"
                )

        if assigned:
            self.changes.append(f"Programs: {assigned} given a centre")
        if deleted:
            self.changes.append(f"Programs: {deleted} deleted")

    # ------------------------------------------------------------------ venues

    def load_venues(self, path):
        rows = read_rows(path)
        if rows is None:
            self.problems.append(f"{path.name}: not found, skipped")
            return
        facilities = {f.name.lower(): f for f in models.Facility.objects.all()}
        created = updated = 0

        for number, row in enumerate(rows, start=2):
            centre_name = column(row, "Centre")
            venue_name = column(row, "Venue name")
            if not venue_name:
                continue
            centre = models.Centre.objects.filter(name__iexact=centre_name).first()
            if centre is None:
                self.problems.append(
                    f"1-venues.csv row {number}: no centre called '{centre_name}'"
                )
                continue

            ownership_raw = column(row, "Ours or hired").lower()
            if ownership_raw in {"ours", "own", "property"}:
                ownership = models.Venue.Ownership.PROPERTY
            elif ownership_raw in {"hired", "hire", "rented"}:
                ownership = models.Venue.Ownership.HIRED
            elif ownership_raw:
                self.problems.append(
                    f"1-venues.csv row {number}: '{ownership_raw}' should be 'ours' or 'hired'"
                )
                continue
            else:
                ownership = models.Venue.Ownership.HIRED

            capacity_raw = column(row, "Hall capacity").replace(",", "")
            capacity = int(capacity_raw) if capacity_raw.isdigit() else None
            if capacity_raw and capacity is None:
                self.problems.append(
                    f"1-venues.csv row {number}: capacity '{capacity_raw}' is not a number"
                )

            venue, was_created = models.Venue.objects.get_or_create(
                centre=centre, name=venue_name
            )
            venue.ownership = ownership
            venue.is_paid = column(row, "Do we pay").lower() in {"yes", "y", "true", "paid"}
            if capacity is not None:
                venue.hall_capacity = capacity
            venue.notes = column(row, "Notes")
            venue.save()

            wanted = []
            for name in (column(row, "Facilities") or "").split(";"):
                name = name.strip()
                if not name:
                    continue
                facility = facilities.get(name.lower())
                if facility is None:
                    self.problems.append(
                        f"1-venues.csv row {number}: no facility called '{name}'"
                    )
                else:
                    wanted.append(facility)
            if wanted:
                venue.facilities.set(wanted)

            created += was_created
            updated += not was_created

        if created or updated:
            self.changes.append(f"Venues: {created} added, {updated} updated")

    # ------------------------------------------------------ teacher requirements

    def load_requirements(self, path):
        rows = read_rows(path)
        if rows is None:
            self.problems.append(f"{path.name}: not found, skipped")
            return
        trainings = {t.code.upper(): t for t in models.Training.objects.all()}
        touched = 0

        for number, row in enumerate(rows, start=2):
            type_name = column(row, "Program type")
            if not type_name:
                continue
            program_type = models.ProgramType.objects.filter(name__iexact=type_name).first()
            if program_type is None:
                self.problems.append(
                    f"2-teacher-requirements.csv row {number}: no program type '{type_name}'"
                )
                continue

            wanted = []
            for prefix, role in (
                ("Conducting", models.SlotTemplate.Role.CONDUCTING),
                ("Supporting", models.SlotTemplate.Role.SUPPORTING),
                ("2nd supporting", models.SlotTemplate.Role.SUPPORTING),
            ):
                code = column(row, prefix).upper()
                if not code:
                    continue
                training = trainings.get(code)
                if training is None:
                    self.problems.append(
                        f"2-teacher-requirements.csv row {number}: '{code}' is not a training code"
                    )
                    continue
                wanted.append((role, training))

            if not wanted:
                continue
            program_type.slot_templates.all().delete()
            for order, (role, training) in enumerate(wanted):
                models.SlotTemplate.objects.create(
                    program_type=program_type,
                    role=role,
                    required_training=training,
                    sort_order=order,
                )
            touched += 1

        if touched:
            self.changes.append(f"Teacher requirements set on {touched} program types")

    # --------------------------------------------------------------- languages

    def load_languages(self, path):
        rows = read_rows(path)
        if rows is None:
            self.problems.append(f"{path.name}: not found, skipped")
            return
        languages = {lang.name.lower(): lang for lang in models.Language.objects.all()}
        set_on_types = backfilled = 0

        for number, row in enumerate(rows, start=2):
            type_name = column(row, "Program type")
            language_name = column(row, "Language")
            if not type_name or not language_name:
                continue
            program_type = models.ProgramType.objects.filter(name__iexact=type_name).first()
            if program_type is None:
                self.problems.append(
                    f"3-languages.csv row {number}: no program type '{type_name}'"
                )
                continue
            language = languages.get(language_name.lower())
            if language is None:
                self.problems.append(
                    f"3-languages.csv row {number}: no language called '{language_name}' "
                    f"(add it in the admin first)"
                )
                continue
            program_type.default_language = language
            program_type.save(update_fields=["default_language"])
            set_on_types += 1
            backfilled += models.Program.objects.filter(
                program_type=program_type, language__isnull=True
            ).update(language=language)

        if set_on_types:
            self.changes.append(
                f"Default language set on {set_on_types} program types "
                f"({backfilled} existing programs backfilled)"
            )
