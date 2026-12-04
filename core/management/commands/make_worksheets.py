"""Generate fill-in worksheets for everything the workbook import could not decide.

Largely done its job: the region answered these questions in *Final mappings.xlsx*, and
`manage.py apply_final_mappings` is what puts those answers in. Kept for the questions
that workbook does not settle — hired venue details, and any centre or program that
turns up without a home later on.

Writes CSVs to data/migration-worksheets/. Open them in Excel or Google Sheets, fill in the
blanks, save as CSV, then load them back with `manage.py load_worksheets`.

Sheets are numbered in the order they should be done — centres are cleaned up before
venues are added to them. Rows are pre-filled with a best guess wherever one can be
made, so the job is checking and correcting rather than typing from scratch.
"""

import csv
import re
from collections import defaultdict
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db.models import Count

from core import models

OUTPUT_DIR = "data/migration-worksheets"

# Days the whole region marks together — no centre owns them, and nobody is
# scheduled to conduct one.
REGION_WIDE_TYPES = ["Guru Purnima", "Mahashivratri"]

LANGUAGE_HINTS = ["Hindi", "English", "Tamil", "Telugu", "Kannada", "Marathi"]

# Every IE format sits on the progression. IE 8D (Student) is conducted by IE 7D
# teachers; online and weekend are ways of running the completion program.
IE_FORMAT_HINTS = [
    (r"\b8D\b", "IE_7D"),
    (r"\b7D\b", "IE_7D"),
    (r"\b4D\b", "IE_4D"),
    (r"\bIEO\b", "IEC"),
    (r"\bIEW\b", "IEC"),
    (r"\bIEC\b", "IEC"),
]

# Home locations that are outside the Delhi/UP region — they exist only because a
# teacher is based there, and are not places programs run.
OUTSIDE_REGION = {
    "Full Time IYC",
    "France",
    "Mumbai",
    "Bengaluru",
    "HP",
    "Dehradun",
    "Isha Yoga Center",
    "Delhi / IYC",
}


def guess_language(name):
    for language in LANGUAGE_HINTS:
        if re.search(rf"\b{language}\b", name, re.IGNORECASE):
            return language
    return ""


def guess_conducting_training(program_type):
    """A starting point per category — the coordinator corrects what is wrong."""
    name = program_type.name
    category = program_type.category.code

    if category == "HY":
        return "HYT"
    if category == "IE":
        for pattern, code in IE_FORMAT_HINTS:
            if re.search(pattern, name, re.IGNORECASE):
                return code
        return "IEC"
    if re.search(r"guru\s*pooja", name, re.IGNORECASE):
        return "GURU_POOJA"
    if re.search(r"shoonya", name, re.IGNORECASE):
        return "SHOONYA"
    if re.search(r"correction|review|practice", name, re.IGNORECASE):
        return "SPS"
    if re.search(r"satsang", name, re.IGNORECASE):
        return "SATSANG"
    return ""


def similarity_key(name):
    return re.sub(r"^(sy|ss|isha place)\s+", "", name.lower()).strip()


class Command(BaseCommand):
    help = "Write fill-in CSV worksheets for every outstanding migration decision."

    def handle(self, *args, **options):
        out = Path(settings.BASE_DIR) / OUTPUT_DIR
        out.mkdir(exist_ok=True)
        for stale in out.glob("*.csv"):
            stale.unlink()

        self.write_centres(out)
        self.write_teachers_to_resolve(out)
        self.write_programs_to_check(out)
        self.write_venues(out)
        self.write_requirements(out)
        self.write_languages(out)
        self.write_readme(out)

        self.stdout.write(self.style.SUCCESS(f"\nWorksheets written to {OUTPUT_DIR}/"))

    # -------------------------------------------------------------- 1. centres

    def write_centres(self, out):
        groups = defaultdict(list)
        for centre in models.Centre.objects.all():
            groups[similarity_key(centre.name)].append(centre.name)

        centres = models.Centre.objects.annotate(
            n_programs=Count("programs", distinct=True),
            n_teachers=Count("home_teachers", distinct=True),
            n_venues=Count("venues", distinct=True),
        ).order_by("-n_programs", "name")

        path = out / "1-centres.csv"
        suspects = 0
        with path.open("w", newline="", encoding="utf-8-sig") as handle:
            writer = csv.writer(handle)
            writer.writerow(
                [
                    "Centre",
                    "Programs",
                    "Teachers based here",
                    "Venues",
                    "Why it might need attention",
                    "Action (keep / merge / inactive)",
                    "If merge, merge INTO this centre",
                ]
            )
            for centre in centres:
                twins = [n for n in groups[similarity_key(centre.name)] if n != centre.name]
                if twins:
                    note = "possibly the same as " + " or ".join(sorted(twins))
                    suspects += 1
                elif centre.name in OUTSIDE_REGION:
                    note = "outside Delhi/UP — only a teacher's home location"
                elif centre.n_programs == 0 and centre.n_teachers == 0:
                    note = "nothing attached to it"
                else:
                    note = ""
                writer.writerow(
                    [
                        centre.name,
                        centre.n_programs,
                        centre.n_teachers,
                        centre.n_venues,
                        note,
                        "keep",
                        "",
                    ]
                )
        self.stdout.write(
            f"  1-centres.csv               {centres.count()} rows ({suspects} look like duplicates)"
        )

    # ------------------------------------------------------------- 2. teachers

    def write_teachers_to_resolve(self, out):
        by_name = defaultdict(list)
        for slot in models.TeacherSlot.objects.exclude(
            unresolved_teacher_name=""
        ).select_related("program", "program__program_type", "program__centre"):
            by_name[slot.unresolved_teacher_name].append(slot)

        path = out / "2-teachers-to-resolve.csv"
        with path.open("w", newline="", encoding="utf-8-sig") as handle:
            writer = csv.writer(handle)
            writer.writerow(
                [
                    "Name in the old workbook",
                    "Programs affected",
                    "Which programs",
                    "What is wrong",
                    "Action (add / same-as / ignore)",
                    "If same-as, the roster name",
                    "If add: home centre",
                    "If add: languages (Hindi; English)",
                    "If add: trainings (SPS; SATSANG; IEC; IE_4D; IE_7D; GURU_POOJA; SHOONYA; HYT; DEVI_SEVAKA)",
                    "If add: email",
                    "If add: phone",
                ]
            )
            for name, slots in sorted(by_name.items()):
                where = "; ".join(
                    f"{s.program.program_type} {s.program.start_date}" for s in slots[:3]
                )
                if len(slots) > 3:
                    where += f"; and {len(slots) - 3} more"
                writer.writerow(
                    [name, len(slots), where, "not found in the roster", "", "", "", "", "", "", ""]
                )
        self.stdout.write(
            f"  2-teachers-to-resolve.csv   {len(by_name)} rows (programs currently unassigned)"
        )

    # ------------------------------------------------------------- 3. programs

    def write_programs_to_check(self, out):
        programs = models.Program.objects.filter(centre__isnull=True).select_related(
            "program_type", "program_type__category"
        ).order_by("start_date")

        path = out / "3-programs-to-check.csv"
        with path.open("w", newline="", encoding="utf-8-sig") as handle:
            writer = csv.writer(handle)
            writer.writerow(
                [
                    "Program",
                    "Category",
                    "Starts",
                    "Why it needs checking",
                    "Action (keep / set-centre / delete)",
                    "If set-centre, which centre",
                ]
            )
            for program in programs:
                # Region-wide days are marked at every centre, so none of them owns it.
                region_wide = program.program_type.name in REGION_WIDE_TYPES
                reason = (
                    "marked at every centre, so no single centre owns it"
                    if region_wide
                    else "listed as Delhi/UP Region or Online — no single centre"
                )
                writer.writerow(
                    [
                        program.program_type.name,
                        program.program_type.category.name,
                        program.start_date,
                        reason,
                        "keep",
                        "",
                    ]
                )
            writer.writerow(
                [
                    "IE 4D - Hindi",
                    "Inner Engineering",
                    "2027-04-08",
                    "appeared twice in the workbook — the second copy was not imported",
                    "keep",
                    "",
                ]
            )
        self.stdout.write(
            f"  3-programs-to-check.csv     {programs.count() + 1} rows (mostly region-wide days — likely all 'keep')"
        )

    # --------------------------------------------------------------- 4. venues

    def write_venues(self, out):
        facility_names = "; ".join(models.Facility.objects.values_list("name", flat=True))
        path = out / "4-venues.csv"
        with path.open("w", newline="", encoding="utf-8-sig") as handle:
            writer = csv.writer(handle)
            writer.writerow(
                [
                    "Centre",
                    "Venue name",
                    "Ours or hired?",
                    "Do we pay for it?",
                    "Hall capacity",
                    f"Facilities (separate with ;  options: {facility_names})",
                    "Notes",
                ]
            )
            for centre in models.Centre.objects.exclude(name__in=OUTSIDE_REGION).order_by("name"):
                venues = list(centre.venues.order_by("name"))
                if venues:
                    for venue in venues:
                        writer.writerow(
                            [
                                centre.name,
                                venue.name,
                                "ours" if venue.ownership == "property" else "hired",
                                "yes" if venue.is_paid else "no",
                                venue.hall_capacity or "",
                                "; ".join(f.name for f in venue.facilities.all()),
                                "",
                            ]
                        )
                else:
                    writer.writerow([centre.name, "", "", "", "", "", "no venue recorded yet"])
        rows = sum(1 for _ in path.open(encoding="utf-8-sig")) - 1
        self.stdout.write(f"  4-venues.csv                {rows} rows (add a row per hall)")

    # ------------------------------------------------------- 5. teacher slots

    def active_types(self):
        # Region-wide days are calendar markers, not programs — they need no teacher
        # and no language, so asking about them would be noise.
        return (
            models.ProgramType.objects.exclude(name__in=REGION_WIDE_TYPES)
            .annotate(n=Count("programs"))
            .select_related("category")
            .order_by("-n", "name")
        )

    def write_requirements(self, out):
        codes = "; ".join(
            models.Training.objects.filter(is_active=True)
            .order_by("kind", "rank")
            .values_list("code", flat=True)
        )
        path = out / "5-teacher-requirements.csv"
        guessed = 0
        with path.open("w", newline="", encoding="utf-8-sig") as handle:
            writer = csv.writer(handle)
            writer.writerow(
                [
                    "Program type",
                    "Category",
                    "Programs this year",
                    f"Conducting teacher needs (options: {codes})",
                    "Supporting teacher needs (blank if none)",
                    "2nd supporting (blank if none)",
                    "Correct? (yes/no)",
                ]
            )
            for program_type in self.active_types():
                guess = guess_conducting_training(program_type)
                guessed += bool(guess)
                writer.writerow(
                    [program_type.name, program_type.category.name, program_type.n, guess, "", "", ""]
                )
        total = self.active_types().count()
        self.stdout.write(
            f"  5-teacher-requirements.csv  {total} rows ({guessed} pre-filled with a guess)"
        )

    # ------------------------------------------------------------ 6. languages

    def write_languages(self, out):
        path = out / "6-languages.csv"
        guessed = 0
        with path.open("w", newline="", encoding="utf-8-sig") as handle:
            writer = csv.writer(handle)
            writer.writerow(
                ["Program type", "Category", "Programs this year", "Language", "Correct? (yes/no)"]
            )
            for program_type in self.active_types():
                language = guess_language(program_type.name)
                guessed += bool(language)
                writer.writerow(
                    [program_type.name, program_type.category.name, program_type.n, language, ""]
                )
        total = self.active_types().count()
        self.stdout.write(
            f"  6-languages.csv             {total} rows ({guessed} filled in from the name)"
        )

    # ------------------------------------------------------------------ readme

    def write_readme(self, out):
        (out / "README.md").write_text(
            """# Fill-in worksheets

Six files. Open in Excel or Google Sheets, fill the blanks, save as CSV keeping the
file names, then hand them back to be loaded. Nothing is changed until they are loaded,
and the loader checks every value first and reports anything it cannot understand.

Do them in order — sheets 1 to 3 are quick decisions, 4 to 6 are the data entry.
**Sheet 4 (venues) is the big one and is best done with your centre representatives.**

---

## 1-centres.csv — tidy the centre list (10 minutes)

The import created a centre for every distinct place name it saw, so some are the same
centre written two ways, and some are only where a teacher lives.

The *Why it might need attention* column flags what to look at. Set *Action* to:

- `keep` — it is a real, distinct centre (already filled in as the default)
- `merge` — it is the same as another centre; put the surviving centre's name in the
  last column. Everything attached moves across and the duplicate disappears
- `inactive` — real but not a Delhi/UP centre where programs run (a teacher's home town).
  It stays for reference but stops appearing in scheduling lists

## 2-teachers-to-resolve.csv — six names the import would not guess (10 minutes)

These appear in the old schedule but match nobody in the roster, so those programs are
currently **unassigned**. The import deliberately refused to guess: the schedule's
"Akash Pandey" is not the roster's "Akash Kumar".

Set *Action* to:

- `same-as` — it is someone already in the roster; put their full name in the next column
- `add` — a real teacher who is missing from the roster; fill in the remaining columns
  and they will be created and assigned
- `ignore` — leave the program unassigned

## 3-programs-to-check.csv — programs with no centre (5 minutes)

Mostly region-wide days and online programs, which correctly belong to no centre.
Almost certainly all `keep`. Change to `set-centre` if one really does belong somewhere, or
`delete` if it should not be there at all.

## 4-venues.csv — the big one, do it with your centre representatives

One row per centre is there as a prompt. **Add a row for every hall you actually use**,
including hired ones. Copy the centre name exactly as it appears.

- *Ours or hired?* — `ours` for our own property, `hired` for anything booked
- *Do we pay for it?* — `yes` or `no` (a hired hall can still be free)
- *Hall capacity* — maximum participants. Some capacities are in the old workbook's
  `Foundation backend` tab, keyed by IPRS ID
- *Facilities* — separate with a semicolon, e.g. `Hall; Kitchen area`. Use only the
  option names listed in the column heading; say if a facility is missing from the list

## 5-teacher-requirements.csv — already guessed, needs checking

Every program type except the region-wide days, with a guess at what the conducting teacher must be
trained for, sorted by how often it runs this year — so the top rows matter most and the
tail can wait. Mark *Correct?* as `yes`, or overwrite the guess. Fill in supporting
requirements where a program needs more than one teacher.

Training codes: the progression, lowest to highest, is `SPS` (Shambhavi Practice
Support), `SATSANG`, `IEC` (IE Completion), `IE_4D`, `IE_7D`; add-ons are `GURU_POOJA`,
`SHOONYA`; Hatha Yoga certification is `HYT`; Devi work is `DEVI_SEVAKA`.

Remember the progression cascades — asking for `SATSANG` also lets an IE 7D Ishanga
take it.
Enter the **minimum** a teacher must hold, not the ideal.

## 6-languages.csv — mostly filled in already

Where the program name says the language (`IEW - Hindi`), it is filled in. Complete the
blanks, or leave a row blank if that program type runs in more than one language — those
get set per program instead.
""",
            encoding="utf-8",
        )
