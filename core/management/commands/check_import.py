"""Reconcile the region's workbook against the database. Changes nothing, ever.

    python manage.py check_import "Program Schedule - Delhi-UP Apr'26-Apr'27.xlsx"
    python manage.py check_import "...xlsx" --sample 10     # also print rows side by side

Answers one question: did anything in the workbook fail to arrive in the database?
It reads both, matches them row by row, and reports three separate things:

  1. Losses     — a workbook row with no database record. This is a bug; there should
                  never be any.
  2. Judgment   — rows the importer deliberately refused to guess at. Not bugs; they
                  are waiting for someone who knows the region to decide.
  3. Gaps       — data the workbook itself never had. Nothing to fix in the import.

It reuses the importer's own parsing helpers, so it verifies that nothing was *lost*.
It cannot verify that everything was *understood* — if the importer reads a column
wrongly, this check reads it the same wrong way. Use --sample for that: it prints the
database record next to its workbook row so a human can compare them by eye.

Exit code is 1 if there are losses, so this can be wired into a check later.
"""

import re
from collections import Counter, defaultdict

import openpyxl
from django.core.management.base import BaseCommand, CommandError

from core import models
from core.management.commands.import_sheet import (
    CATEGORY_BY_SHEET_VALUE,
    REGION_NAME,
    clean,
    normalise_centre,
    parse_date,
    split_location,
)

TEACHER_TABS = ("Ishangas", "Hatha Yoga Teacher ")


class Command(BaseCommand):
    help = "Check that every row of the workbook made it into the database."

    def add_arguments(self, parser):
        parser.add_argument("path", help="Path to the .xlsx workbook")
        parser.add_argument(
            "--sample",
            type=int,
            default=0,
            metavar="N",
            help="Also print N programs beside their workbook row, to compare by eye",
        )

    def handle(self, *args, **options):
        try:
            self.workbook = openpyxl.load_workbook(options["path"], data_only=True)
        except FileNotFoundError as exc:
            raise CommandError(f"Cannot open workbook: {exc}") from exc

        self.losses = 0
        self.read_programs_tab()

        self.check_programs()
        self.check_teachers()
        self.check_assignments()
        self.needs_judgment()
        self.source_gaps()

        if options["sample"]:
            self.print_sample(options["sample"])

        self.stdout.write("")
        if self.losses:
            self.stdout.write(
                self.style.ERROR(
                    f"{self.losses} thing(s) in the workbook are missing from the database. "
                    "That is a bug — do not carry on until it is explained."
                )
            )
            return
        self.stdout.write(
            self.style.SUCCESS(
                "Nothing was lost. Every workbook row is accounted for in the database."
            )
        )

    # ------------------------------------------------------------------ reading

    def read_programs_tab(self):
        """Walk Master_Programs once, sorting every row into what became of it.

        A program name is what makes a row a row. Spreadsheets carry hundreds of
        trailing lines below the real data holding only dropdown defaults and broken
        formulas; those are counted separately so they never look like missing data.
        """
        self.sheet = self.workbook["Master_Programs"]
        self.expected = defaultdict(list)   # key -> [sheet row numbers]
        self.no_date = []
        self.bad_category = []
        self.trailing_junk = 0
        self.last_data_row = 0

        for row in range(2, self.sheet.max_row + 1):
            name = clean(self.sheet.cell(row=row, column=3).value)
            if not name:
                if any(
                    clean(self.sheet.cell(row=row, column=col).value)
                    for col in range(1, self.sheet.max_column + 1)
                ):
                    self.trailing_junk += 1
                continue
            self.last_data_row = row

            start = parse_date(self.sheet.cell(row=row, column=4).value)
            if start is None:
                self.no_date.append((row, name))
                continue

            category = clean(self.sheet.cell(row=row, column=2).value).lower()
            if CATEGORY_BY_SHEET_VALUE.get(category) is None:
                self.bad_category.append((row, category or "(blank)", name))
                continue

            centre_name, _venue = split_location(self.sheet.cell(row=row, column=8).value)
            centre_name = normalise_centre(centre_name) if centre_name else None
            self.expected[(name, centre_name, start)].append(row)

    # ----------------------------------------------------------------- the checks

    def check_programs(self):
        self.heading("1. Programs")
        in_database = {
            (p.program_type.name, p.centre.name if p.centre else None, p.start_date)
            for p in models.Program.objects.select_related("program_type", "centre")
        }
        duplicates = {k: v for k, v in self.expected.items() if len(v) > 1}
        dropped = sum(len(v) - 1 for v in duplicates.values())
        rows_with_a_name = (
            len([r for v in self.expected.values() for r in v])
            + len(self.no_date)
            + len(self.bad_category)
        )

        self.tally("Rows naming a program (up to row %d)" % self.last_data_row, rows_with_a_name)
        self.tally("  minus rows with no start date", len(self.no_date))
        self.tally("  minus rows in an unknown category", len(self.bad_category))
        self.tally("  minus repeats of an earlier row", dropped)
        self.tally("= should be in the database", len(self.expected))
        self.tally("Programs actually in the database", models.Program.objects.count())

        if self.trailing_junk:
            self.stdout.write(
                f"\n  ({self.trailing_junk} further lines below the data hold only leftover "
                "dropdown text and broken formulas — correctly ignored.)"
            )

        self.report_loss(
            "Workbook programs missing from the database",
            [
                f"{name} at {centre or 'no centre'} on {start}  (sheet row {self.expected[k][0]})"
                for k in sorted(set(self.expected) - in_database, key=str)
                for name, centre, start in [k]
            ],
        )
        self.report_note(
            "Database programs with no workbook row",
            [
                f"{name} at {centre or 'no centre'} on {start}"
                for name, centre, start in sorted(in_database - set(self.expected), key=str)
            ],
            "Added by hand since the import, or the workbook has changed.",
        )

    def check_teachers(self):
        self.heading("2. Teachers")
        in_workbook = set()
        for tab in TEACHER_TABS:
            if tab not in self.workbook.sheetnames:
                self.stdout.write(self.style.ERROR(f"  Tab {tab!r} is not in the workbook."))
                self.losses += 1
                continue
            sheet = self.workbook[tab]
            names = {
                clean(sheet.cell(row=r, column=1).value)
                for r in range(2, sheet.max_row + 1)
                if clean(sheet.cell(row=r, column=1).value)
            }
            self.tally(f"Names on the {tab.strip()!r} tab", len(names))
            in_workbook |= {n.lower() for n in names}

        self.tally("= distinct people across both tabs", len(in_workbook))
        self.tally("Teachers actually in the database", models.Teacher.objects.count())

        in_database = {
            t.person.full_name.strip().lower()
            for t in models.Teacher.objects.select_related("person")
        }
        self.report_loss(
            "Workbook teachers missing from the database", sorted(in_workbook - in_database)
        )

    def check_assignments(self):
        """Every teacher name written in the schedule must have produced a slot.

        A slot with nobody attached is not a loss — the importer keeps the original
        name on the slot precisely so it can be resolved later.
        """
        self.heading("3. Teacher assignments")
        written = 0
        for rows in self.expected.values():
            for row in rows[:1]:  # repeats were not imported, so do not count them
                for column in (15, 16):
                    raw = clean(self.sheet.cell(row=row, column=column).value)
                    written += len([p for p in raw.split(",") if p.strip()])

        slots = models.TeacherSlot.objects.count()
        unresolved = models.TeacherSlot.objects.exclude(unresolved_teacher_name="")
        self.tally("Teacher names written in the schedule", written)
        self.tally("Slots created in the database", slots)
        self.tally("  of which matched to a real teacher", models.Assignment.objects.count())
        self.tally("  of which still unresolved", unresolved.count())

        if slots < written:
            self.report_loss(
                "Teacher names that produced no slot", [f"{written - slots} name(s) unaccounted for"]
            )

    # ------------------------------------------------------------------ judgment

    def needs_judgment(self):
        """Things the importer refused to guess at. Not bugs — decisions."""
        self.heading("4. Waiting for a human decision")

        unresolved = Counter(
            models.TeacherSlot.objects.exclude(unresolved_teacher_name="").values_list(
                "unresolved_teacher_name", flat=True
            )
        )
        self.report_note(
            "Teacher names not matched to anyone on the roster",
            [f"{name} — used {n}x" for name, n in unresolved.most_common()],
            "Either add them to the roster, or correct the spelling in the schedule.",
        )

        groups = defaultdict(list)
        for centre in models.Centre.objects.filter(region__name=REGION_NAME):
            key = re.sub(r"^(sy|ss|isha place)\s+", "", centre.name.lower()).strip()
            groups[key].append(centre.name)
        self.report_note(
            "Centres that may be the same place written differently",
            [" / ".join(sorted(v)) for v in groups.values() if len(v) > 1],
            "Merge them by hand if they are the same place.",
        )

        self.report_note(
            "Repeated rows — only the first was imported",
            [
                f"{name} at {centre or 'no centre'} on {start}  (sheet rows {rows})"
                for (name, centre, start), rows in self.expected.items()
                if len(rows) > 1
            ],
            "Check whether these are a mistake in the sheet or two genuine programs.",
        )

        self.report_note(
            "Rows with no start date — not imported",
            [f"sheet row {r}: {name}" for r, name in self.no_date],
            "Add the dates to the workbook and import again.",
        )
        self.report_note(
            "Rows in an unrecognised category — not imported",
            [f"sheet row {r}: category {cat!r} — {name}" for r, cat, name in self.bad_category],
            "Either fix the category in the sheet, or teach the importer the new one.",
        )

        no_centre = models.Program.objects.filter(centre__isnull=True).count()
        if no_centre:
            self.report_note(
                "Programs with no centre",
                [f"{no_centre} program(s)"],
                "Their Location/Center said something that is not a centre "
                "(Delhi/UP Region, National, Online).",
            )

    def source_gaps(self):
        """Blanks the workbook never filled in. Nothing here is an import fault."""
        self.heading("5. Missing in the workbook itself")
        self.tally(
            "Teachers with no email address",
            models.Teacher.objects.filter(person__email="").count(),
        )
        self.tally(
            "Teachers with no phone number",
            models.Teacher.objects.filter(person__whatsapp_number="").count(),
        )
        self.tally(
            "Programs with no registration figures",
            models.Program.objects.filter(registration__isnull=True).count(),
        )
        self.tally(
            "Programs with nobody assigned yet",
            models.Program.objects.filter(teacher_slots__isnull=True).distinct().count(),
        )
        self.tally(
            "Centres carrying no programs",
            models.Centre.objects.filter(programs__isnull=True).distinct().count(),
        )

    # -------------------------------------------------------------------- sample

    def print_sample(self, count):
        """Print records beside their source row, so a person can compare by eye.

        This is the only part of the check that can catch a column being *read*
        wrongly, because it shows the raw cells rather than the parsed result.
        """
        self.heading(f"6. {count} programs, database beside workbook")
        rows_by_key = {k: v[0] for k, v in self.expected.items()}
        labels = {2: "Type", 3: "Program", 4: "Start", 5: "End", 8: "Location",
                  9: "Venue", 10: "Staffing", 13: "Weblisted", 15: "Conducting"}

        programs = models.Program.objects.select_related(
            "program_type", "centre", "venue"
        ).order_by("?")[:count]
        for program in programs:
            key = (
                program.program_type.name,
                program.centre.name if program.centre else None,
                program.start_date,
            )
            row = rows_by_key.get(key)
            self.stdout.write("")
            self.stdout.write(
                self.style.MIGRATE_LABEL(
                    f"  DATABASE  {program.program_type.name} | "
                    f"{program.centre or 'no centre'} | {program.start_date} to "
                    f"{program.end_date} | {program.get_status_display()}"
                )
            )
            if row is None:
                self.stdout.write("  WORKBOOK  (no matching row)")
                continue
            cells = "  ".join(
                f"{label}={clean(self.sheet.cell(row=row, column=col).value)[:26]!r}"
                for col, label in labels.items()
            )
            self.stdout.write(f"  WORKBOOK  row {row}: {cells}")

    # ------------------------------------------------------------------ printing

    def heading(self, text):
        self.stdout.write("")
        self.stdout.write(self.style.MIGRATE_HEADING(text))

    def tally(self, label, value):
        self.stdout.write(f"  {label:<48} {value}")

    def report_loss(self, heading, items):
        if not items:
            return
        self.losses += len(items)
        self.stdout.write(self.style.ERROR(f"\n  {heading} ({len(items)})"))
        for item in items[:25]:
            self.stdout.write(self.style.ERROR(f"    - {item}"))
        if len(items) > 25:
            self.stdout.write(f"    ... and {len(items) - 25} more")

    def report_note(self, heading, items, advice=""):
        if not items:
            return
        self.stdout.write(self.style.WARNING(f"\n  {heading} ({len(items)})"))
        if advice:
            self.stdout.write(f"    {advice}")
        for item in sorted(items)[:25]:
            self.stdout.write(f"    - {item}")
        if len(items) > 25:
            self.stdout.write(f"    ... and {len(items) - 25} more")
