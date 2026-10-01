"""Import the region's existing workbook into the database.

Deliberately conservative: it imports what it can establish with confidence and
reports everything else for a human to resolve, rather than guessing. Run with
--dry-run first and read the report.

    python manage.py import_sheet "Program Schedule - Delhi-UP Apr'26-Apr'27.xlsx" --dry-run
"""

import re
from collections import Counter, defaultdict
from datetime import datetime

import openpyxl
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from core import models

REGION_NAME = "Delhi/UP"

CATEGORY_BY_SHEET_VALUE = {
    "ie": "IE",
    "hy": "HY",
    "sadhana support": "SADHANA_SUPPORT",
    "adv pgm": "ADV_PGM",
    "devi": "DEVI",
    "nurturing": "NURTURING",
    "outreach": "OUTREACH",
    "training": "TRAINING",
    "events": "EVENTS",
    # The workbook still files Guru Purnima and Mahashivratri under "Holiday". The
    # region's Final mappings puts both in Events and keeps no Holiday group at all,
    # so the label is translated here rather than reviving the group.
    "holiday": "EVENTS",
}

# Spelling collisions found in the workbook. Only unambiguous ones are merged here;
# genuinely uncertain variants (Lucknow vs SY Lucknow) are reported for a human instead.
CENTRE_ALIASES = {
    "gurgaon": "Gurugram",
    "faridbad": "Faridabad",
    "full time iyc": "Full Time IYC",
    "benguluru": "Bengaluru",
    "sadhguru sannidhi chattarpur": "Sadhguru Sannidhi",
}

# Values in Location/Center that are not centres at all.
NON_CENTRE_VALUES = {"delhi/up region", "national", "online"}

# "Trained For?" text -> training codes. The progression cascades — SPS, Satsang, IE
# Completion, IE 4D, IE 7D — so recording the highest rung is enough. IEO and IEW sit
# outside it until the regional coordinator places them, and add-ons need IE Completion
# first, which is why that rung is named alongside them.
TRAINING_TOKENS = [
    ("7d", ["IE_7D"]),
    ("4d", ["IE_4D"]),
    ("8d", ["IE_7D"]),  # the sheet's IE 8D (Student) is conducted by IE 7D teachers
    ("iec", ["IEC"]),
    ("ieo", ["IEC", "IEO"]),
    ("iew", ["IEC", "IEW"]),
    ("guru pooja", ["IEC", "GURU_POOJA"]),
    ("shoonya", ["IEC", "SHOONYA"]),
    ("devi", ["DEVI_SEVAKA"]),
    ("satsang", ["SATSANG"]),
    ("sps", ["SPS"]),
]


def clean(value):
    if value is None:
        return ""
    return str(value).replace("\n", " ").strip()


def normalise_centre(name):
    name = clean(name)
    if not name:
        return ""
    return CENTRE_ALIASES.get(name.lower(), name)


def split_location(raw):
    """Split the workbook's mixed Location/Center value into (centre, venue).

    ``SS - Aroopa Hall`` is a hall at Sadhguru Sannidhi; ``SY Lucknow (Sannidhi Hall)``
    names both; ``Noida`` is a centre with no hall recorded.
    """
    value = clean(raw)
    if not value:
        return "", ""
    if value.lower() in NON_CENTRE_VALUES:
        return "", ""
    if value.startswith("SS - "):
        return "Sadhguru Sannidhi", value[5:].strip()
    match = re.match(r"^(.*?)\s*\((.+)\)$", value)
    if match:
        return normalise_centre(match.group(1)), match.group(2).strip()
    return normalise_centre(value), ""


def parse_languages(raw):
    text = clean(raw)
    if not text:
        return []
    parts = re.split(r"[/,]", text)
    return [p.strip().title() for p in parts if p.strip()]


def parse_trainings(raw):
    text = clean(raw).lower()
    if not text:
        return []
    codes = []
    for token, mapped in TRAINING_TOKENS:
        if token in text:
            codes.extend(mapped)
    return sorted(set(codes))


def parse_date(value):
    if isinstance(value, datetime):
        return value.date()
    if hasattr(value, "year"):
        return value
    return None


def as_int(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return int(value)
    text = clean(value)
    return int(text) if text.isdigit() else None


def extract_phone(text):
    digits = re.sub(r"[^\d]", "", text or "")
    if len(digits) >= 10:
        return "+91" + digits[-10:]
    return ""


class Command(BaseCommand):
    help = "Import centres, venues, teachers, and programs from the region's workbook."

    def add_arguments(self, parser):
        parser.add_argument("path", help="Path to the .xlsx workbook")
        parser.add_argument("--dry-run", action="store_true", help="Roll back at the end")

    def handle(self, *args, **options):
        try:
            workbook = openpyxl.load_workbook(options["path"], data_only=True)
        except FileNotFoundError as exc:
            raise CommandError(f"Cannot open workbook: {exc}") from exc

        self.review = defaultdict(list)
        self.counts = Counter()

        try:
            with transaction.atomic():
                self.region = models.Region.objects.get(name=REGION_NAME)
                self.trainings = {t.code: t for t in models.Training.objects.all()}
                self.languages = {lang.name.lower(): lang for lang in models.Language.objects.all()}
                self.categories = {c.code: c for c in models.ProgramCategory.objects.all()}

                self.import_centres_from_pocs(workbook)
                self.import_teachers(workbook, "Ishangas", is_hy=False)
                self.import_teachers(workbook, "Hatha Yoga Teacher ", is_hy=True)
                self.import_programs(workbook)
                self.flag_similar_centres()

                if options["dry_run"]:
                    self.stdout.write(self.style.WARNING("\nDry run — rolling back."))
                    raise _Rollback()
        except _Rollback:
            pass

        self.print_report()

    # ------------------------------------------------------------------ centres

    def get_centre(self, name, created_from):
        name = normalise_centre(name)
        if not name:
            return None
        centre, created = models.Centre.objects.get_or_create(
            region=self.region, name=name, defaults={"city": name}
        )
        if created:
            self.counts["centres_created"] += 1
            self.review[f"Centres invented from {created_from}"].append(name)
        return centre

    def import_centres_from_pocs(self, workbook):
        if "SectorCenter POCs" not in workbook.sheetnames:
            return
        sheet = workbook["SectorCenter POCs"]
        for row in range(2, sheet.max_row + 1):
            location = clean(sheet.cell(row=row, column=2).value)
            if not location:
                continue
            # This column mixes centres and halls exactly as the schedule does.
            centre_name, _ = split_location(location)
            centre = self.get_centre(centre_name, "the centre contacts tab") if centre_name else None
            if centre is None:
                continue
            logistic = clean(sheet.cell(row=row, column=3).value)
            if logistic:
                self.add_centre_contact(centre, logistic, models.CentreCoordinator.Kind.LOGISTIC)
            for column in (4, 5):
                rep = clean(sheet.cell(row=row, column=column).value)
                if rep:
                    self.add_centre_contact(
                        centre, rep, models.CentreCoordinator.Kind.REPRESENTATIVE
                    )

    def add_centre_contact(self, centre, raw, kind):
        """Contacts are free text — an email, or a name with a phone number inline."""
        emails = re.findall(r"[\w.+-]+@[\w-]+\.[\w.]+", raw)
        phone = extract_phone(raw)
        name = re.sub(r"[\w.+-]+@[\w-]+\.[\w.]+", "", raw)
        name = re.sub(r"[\d+\-/]{6,}", "", name).strip(" /,-")
        if not name and emails:
            name = emails[0].split("@")[0].replace(".", " ").title()
        if not name:
            self.review["Centre contacts too messy to parse"].append(f"{centre}: {raw[:60]}")
            return
        person, created = models.Person.objects.get_or_create(
            full_name=name,
            defaults={"email": emails[0] if emails else "", "whatsapp_number": phone},
        )
        if created:
            self.counts["people_created"] += 1
        models.CentreCoordinator.objects.get_or_create(person=person, centre=centre, kind=kind)
        self.counts["centre_contacts"] += 1

    # ----------------------------------------------------------------- teachers

    def import_teachers(self, workbook, sheet_name, is_hy):
        if sheet_name not in workbook.sheetnames:
            self.review["Missing tabs"].append(sheet_name)
            return
        sheet = workbook[sheet_name]
        for row in range(2, sheet.max_row + 1):
            name = clean(sheet.cell(row=row, column=1).value)
            if not name:
                continue
            home = clean(sheet.cell(row=row, column=2).value)
            language_names = parse_languages(sheet.cell(row=row, column=3).value)
            trained_for = clean(sheet.cell(row=row, column=4).value)
            email = clean(sheet.cell(row=row, column=5).value).split("/")[0].strip()
            phone = extract_phone(clean(sheet.cell(row=row, column=6).value))

            person, created = models.Person.objects.get_or_create(
                full_name=name, defaults={"email": email, "whatsapp_number": phone}
            )
            if created:
                self.counts["people_created"] += 1
            elif email and not person.email:
                person.email = email
                person.save(update_fields=["email"])

            centre = self.get_centre(home, "teacher home locations") if home else None
            teacher, _ = models.Teacher.objects.get_or_create(
                person=person, defaults={"home_centre": centre}
            )
            if centre and teacher.home_centre_id is None:
                teacher.home_centre = centre
                teacher.save(update_fields=["home_centre"])

            for language_name in language_names:
                language = self.languages.get(language_name.lower())
                if language:
                    teacher.languages.add(language)
                else:
                    self.review["Unrecognised languages"].append(f"{name}: {language_name}")

            codes = ["HYT"] if is_hy else parse_trainings(trained_for)
            if is_hy and trained_for:
                codes += parse_trainings(trained_for)
            if not codes:
                self.review["Teachers with no training recorded"].append(name)
            for code in set(codes):
                training = self.trainings.get(code)
                if training:
                    models.TeacherTraining.objects.get_or_create(
                        teacher=teacher, training=training
                    )
            self.counts["teachers_imported"] += 1

    # ----------------------------------------------------------------- programs

    def build_teacher_index(self):
        """Match the schedule's teacher references, which are often first names only."""
        exact, by_first = {}, defaultdict(list)
        for teacher in models.Teacher.objects.select_related("person"):
            full = teacher.person.full_name.strip()
            exact[full.lower()] = teacher
            by_first[full.split()[0].lower()].append(teacher)
        return exact, by_first

    def resolve_teacher(self, raw, exact, by_first):
        """Resolve one name, refusing to guess.

        A bare first name may be matched against the roster when exactly one teacher
        answers to it. A name that already carries a surname must match in full —
        otherwise "Akash Pandey" would silently become "Akash Kumar", who is somebody
        else entirely.
        """
        name = clean(raw)
        if not name:
            return None
        key = name.lower()
        if key in exact:
            return exact[key]
        if len(key.split()) > 1:
            self.review["Full names not in the roster (not assigned)"].append(name)
            return None
        candidates = by_first.get(key, [])
        if len(candidates) == 1:
            self.review["Teachers matched on first name only (verify)"].append(
                f"{name} -> {candidates[0].person.full_name}"
            )
            return candidates[0]
        if len(candidates) > 1:
            self.review["Ambiguous first names (not assigned)"].append(
                f"{name} -> {', '.join(c.person.full_name for c in candidates)}"
            )
        else:
            self.review["Names not in the roster (not assigned)"].append(name)
        return None

    def import_programs(self, workbook):
        sheet = workbook["Master_Programs"]
        exact, by_first = self.build_teacher_index()
        stages = {s.code: s for s in models.ProcessStage.objects.all()}
        today = timezone.localdate()

        for row in range(2, sheet.max_row + 1):
            type_name = clean(sheet.cell(row=row, column=3).value)
            if not type_name:
                continue
            start = parse_date(sheet.cell(row=row, column=4).value)
            end = parse_date(sheet.cell(row=row, column=5).value) or start
            if start is None:
                self.review["Rows skipped — no start date"].append(type_name)
                continue
            if end < start:
                end = start

            category_text = clean(sheet.cell(row=row, column=2).value).lower()
            category_code = CATEGORY_BY_SHEET_VALUE.get(category_text)
            if category_code is None:
                self.review["Rows skipped — unknown category"].append(
                    f"{category_text or '(blank)'} / {type_name}"
                )
                continue
            category = self.categories[category_code]

            program_type, created = models.ProgramType.objects.get_or_create(
                name=type_name, defaults={"category": category}
            )
            if created:
                self.counts["program_types_created"] += 1

            location_raw = sheet.cell(row=row, column=8).value
            centre_name, venue_name = split_location(location_raw)
            centre = self.get_centre(centre_name, "the schedule") if centre_name else None
            if centre is None and clean(location_raw):
                self.review["Programs with no real centre"].append(
                    f"{clean(location_raw)} — {type_name} {start}"
                )
            venue = None
            if venue_name and centre:
                venue, venue_created = models.Venue.objects.get_or_create(
                    centre=centre,
                    name=venue_name,
                    defaults={"ownership": models.Venue.Ownership.PROPERTY},
                )
                if venue_created:
                    self.counts["venues_created"] += 1

            venue_status = clean(sheet.cell(row=row, column=9).value).lower()
            staffing_status = clean(sheet.cell(row=row, column=10).value).lower()
            weblisted = clean(sheet.cell(row=row, column=13).value).lower() == "yes"
            event_link = clean(sheet.cell(row=row, column=14).value)

            status = models.Program.Status.PLANNED
            if weblisted:
                status = models.Program.Status.WEBLISTED
            elif staffing_status == "confirmed & emailed":
                status = models.Program.Status.STAFFED
            elif venue_status == "confirmed":
                status = models.Program.Status.VENUE_CONFIRMED
            if end < today and weblisted:
                status = models.Program.Status.COMPLETED

            program, program_created = models.Program.objects.get_or_create(
                program_type=program_type,
                centre=centre,
                start_date=start,
                defaults={
                    "end_date": end,
                    "venue": venue,
                    "status": status,
                    "event_link": event_link if event_link.startswith("http") else "",
                    "foundation_event_id": clean(sheet.cell(row=row, column=1).value),
                },
            )
            if not program_created:
                self.review["Duplicate rows — same type, centre and date"].append(
                    f"{type_name} at {centre} on {start}"
                )
                continue
            self.counts["programs_imported"] += 1

            program.create_sessions()
            models.create_stage_statuses(program)

            done = {"dates_fixed"}
            if venue_status == "confirmed":
                done.add("venue_confirmation")
            if staffing_status == "confirmed & emailed":
                done |= {"teachers_invited", "teachers_confirmed"}
            if weblisted:
                done.add("weblisting")
            for code in done:
                stage = stages.get(code)
                if stage:
                    models.ProgramStageStatus.objects.filter(
                        program=program, process_stage=stage
                    ).update(status=models.ProgramStageStatus.Status.DONE)

            self.import_slots(program, sheet, row, exact, by_first)
            self.import_counts(program, sheet, row)

    def import_slots(self, program, sheet, row, exact, by_first):
        order = 0
        for column, role in (
            (15, models.TeacherSlot.Role.CONDUCTING),
            (16, models.TeacherSlot.Role.SUPPORTING),
        ):
            raw = clean(sheet.cell(row=row, column=column).value)
            if not raw:
                continue
            # A cell occasionally holds two people, e.g. "Uloopi, Arundhati Rajesh".
            for name in [part.strip() for part in raw.split(",") if part.strip()]:
                slot = models.TeacherSlot.objects.create(
                    program=program, role=role, sort_order=order
                )
                order += 1
                self.counts["slots_created"] += 1
                teacher = self.resolve_teacher(name, exact, by_first)
                if teacher:
                    models.Assignment.objects.create(teacher_slot=slot, teacher=teacher)
                    self.counts["assignments_created"] += 1
                else:
                    # Keep the original name so the slot can be resolved later.
                    slot.unresolved_teacher_name = name
                    slot.save(update_fields=["unresolved_teacher_name"])

    def import_counts(self, program, sheet, row):
        capacity = as_int(sheet.cell(row=row, column=17).value)
        registered = as_int(sheet.cell(row=row, column=18).value)
        attended = as_int(sheet.cell(row=row, column=19).value)
        if capacity is None and registered is None and attended is None:
            return
        models.ProgramRegistration.objects.update_or_create(
            program=program,
            defaults={"capacity": capacity, "registered": registered, "attended": attended},
        )
        self.counts["registration_rows"] += 1
        if capacity and program.expected_participants is None:
            program.expected_participants = capacity
            program.save(update_fields=["expected_participants"])

    # ------------------------------------------------------------------- report

    def flag_similar_centres(self):
        """Surface centres that look like the same place written differently.

        Merging these needs local knowledge — is "Lucknow" the same as "SY Lucknow"? —
        so they are reported rather than merged.
        """
        groups = defaultdict(list)
        for centre in models.Centre.objects.all():
            key = re.sub(r"^(sy|ss|isha place)\s+", "", centre.name.lower()).strip()
            groups[key].append(centre.name)
        for names in groups.values():
            if len(names) > 1:
                self.review["Possible duplicate centres — merge by hand"].append(
                    " / ".join(sorted(names))
                )

    def print_report(self):
        self.stdout.write(self.style.MIGRATE_HEADING("\nImported"))
        for key, value in sorted(self.counts.items()):
            self.stdout.write(f"  {key.replace('_', ' '):<28} {value}")

        self.stdout.write(self.style.MIGRATE_HEADING("\nNeeds human review"))
        if not self.review:
            self.stdout.write("  nothing")
        for heading, items in sorted(self.review.items()):
            unique = sorted(set(items))
            self.stdout.write(self.style.WARNING(f"\n  {heading} ({len(unique)})"))
            for item in unique[:25]:
                self.stdout.write(f"    - {item}")
            if len(unique) > 25:
                self.stdout.write(f"    ... and {len(unique) - 25} more")


class _Rollback(Exception):
    """Raised to abort the transaction on a dry run."""
