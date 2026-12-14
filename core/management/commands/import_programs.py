"""Replace a year's programs with the ones in the region's schedule workbook.

The region keeps each financial year's schedule in its own workbook, on the ``Master``
tab. When they send an updated copy, the sheet is the truth for its dates: this command
deletes the programs that start between ``--from`` and ``--to`` and are of a kind the
sheet lists — with their days, seats, placements, milestones, headcounts and messages —
and loads the sheet's rows for those dates from scratch. Programs outside the dates, or
of a kind the sheet does not list, are left alone.

Only the ``Master`` tab is read. Teachers, trainings and the catalog come from their own
sources (``Final mappings.xlsx`` and the *Data to fill* workbook), so this never changes
a program type's seats or a teacher's trainings. The one exception: a name on the
schedule that matches nobody on the roster is added as a teacher, with nothing but the
name, so their programs count for them from the start.

The sheet is written by hand, so it needs tidying on the way in. Every rule for that is a
named table below, each with the reason it says what it says. Add to the tables rather
than inventing new logic.

The two sheets loaded so far, and the dates each one owns (April 2027 belongs to the
newer, 2027-28 plan; its Hatha Yoga rows are placeholders, and the user had its IE rows
with no centre deleted on 2026-12-04, so both are left out):

    python manage.py import_programs "data/program-schedules/Program Schedule - Delhi-UP Apr'26-Apr'27.xlsx" \\
        --from 2026-01-01 --to 2027-03-31
    python manage.py import_programs "data/program-schedules/Program Schedule - Delhi-UP Apr'27-Apr'28.xlsx" \\
        --from 2027-04-01 --to 2028-03-31 --skip-category HY --skip-no-location

Add ``--dry-run`` first to see the report without changing anything.

Back up ``db.sqlite3`` first: the delete cannot be undone except from a backup.
"""

import re
from collections import Counter, defaultdict
from datetime import date, datetime

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Q
from django.db.models.signals import post_delete, post_save
from django.utils import timezone

from core import lifecycle, models, signals, support

SHEET = "Master"
DELHI_UP = "Delhi/UP"
IYC = "IYC Coimbatore"
IYC_CENTRE = "Isha Yoga Center"
ONLINE = "Online"

# The Master tab's headings -> what they hold. Columns are found by heading, not by
# position: the 2027-28 sheet added a Language column and pushed the rest along. Where a
# heading appears twice (the 2027-28 sheet has two "ID" columns) the first one counts.
HEADINGS = {
    "id": "id", "program type": "category", "program": "program", "language": "language",
    "start date": "start", "end date": "end", "location/center": "location",
    "venue": "venue_status", "ishanga/sewaka": "staffing", "asaan status": "asaan",
    "final program status": "final_status", "weblisted": "weblisted",
    "event link": "link", "c ishanga/hyt": "conducting", "s ishanga/hyt": "supporting",
    "reg capacity(auto)": "capacity", "registrations(auto)": "registered",
    "attendees(auto)": "attended",
}
REQUIRED_HEADINGS = {"category", "program", "start"}

# The sheet's category labels. Only Holiday matters here: the catalog decides every
# program type's category, so the label is used only to spot holidays and to file a
# program type the catalog has never seen.
CATEGORY_BY_LABEL = {
    "IE": "IE", "HY": "HY", "Sadhana Support": "SADHANA_SUPPORT", "Adv Pgm": "ADV_PGM",
    "Devi": "DEVI", "Nurturing": "NURTURING", "Outreach": "OUTREACH",
    "Training": "TRAINING", "Events": "EVENTS",
}

# The sheet still lists public holidays. The catalog keeps no Holiday group: the two
# festivals the region actually marks move into Events under their catalog names, and the
# rest are calendar decoration, so they are skipped.
HOLIDAY_LABEL = "Holiday"
HOLIDAYS_KEPT = {
    "Gurupurnima": "Guru Purnima Celebration", "Guru Purnima": "Guru Purnima Celebration",
    "Maha Shivratri": "Mahashivratri celebration", "Maha Shivaratri": "Mahashivratri celebration",
}

# Program names as the sheet writes them -> the catalog's name. Language suffixes
# (" - Hindi") are handled separately: the language belongs to the program, not the type.
NAME_FIXES = {
    "Yogasanas Guided Session": "Yogasanas Guided",
    # Renamed or merged by the region on 2026-12-12 (Data to fill, Default seats tab).
    "Guru Purnima": "Guru Purnima Celebration",
    "Mahashivratri": "Mahashivratri celebration",
    "Sadhguru Darshan": "Sadhguru Darshan streaming",
    "Shivanga Spurthi": "Shivanga Spurthi streaming",
    "SPS Training": "SPS Training orientation",
    "IEW": "IEC",  # IEW is IEC run as a Wave; see WAVE_NAMES
}

# Sheet names that mean an IE Completion run as a Wave (shown as IEC-W).
WAVE_NAMES = {"IEW"}

# Program types that do not happen at regional level, removed on 2026-12-12. A sheet
# naming them is skipped, so a reload does not bring them back.
NOT_REGIONAL = {
    "Ishanga Training", "Satsang Training",
    "Ecstasy of Enlightenment", "Ecstacy of Enlightenment",
}
LANGUAGE_SUFFIX = re.compile(r"^(?P<base>.+?)\s+-\s+(?P<language>English|Hindi)$")

# Program types the catalog did not have when this sheet arrived, added under the
# sheet's category. Ecstasy of Enlightenment is a one-off event; the Ishangas the sheet
# names on it get supporting seats, and it has no default seats of its own.
NEW_TYPES_EXPECTED = set()

# Location/Center values -> (centre, hall). "SS" is Sadhguru Sannidhi, the campus of halls
# inside South Delhi; "SY" halls are our own property in Kashi and South Lucknow. Kashi's
# only recorded hall is SY Kashi, so a bare "Kashi" means that hall too.
LOCATIONS = {
    "SS - Aroopa Hall": ("South Delhi", "SS Aroopa Hall"),
    "SS - Shrine": ("South Delhi", "SS Shrine"),
    "SS - Devi Sannidhanam": ("South Delhi", "SS Devi Sannidhanam"),
    "SS - SatyaSri": ("South Delhi", "SS Satya Sri Hall"),
    "SY Kashi": ("Kashi", "SY Kashi"),
    "Kashi": ("Kashi", "SY Kashi"),
    "SY Lucknow (Sannidhi Hall)": ("South Lucknow", "SY Lucknow (Sannidhi Hall)"),
    "Lucknow": ("South Lucknow", None),   # BEST GUESS - the city has four centres
    ONLINE: (ONLINE, ONLINE),
    IYC_CENTRE: (IYC_CENTRE, None),
}

# Locations that are not a centre. "Delhi/UP Region" is a region-wide entry; "National"
# is run nationally, which for this sheet means at Isha Yoga Center (Samyama only ever
# happens there).
REGION_WIDE_LOCATION = "Delhi/UP Region"
NATIONAL_LOCATION = "National"

# Every IEO is run online, whatever the location cell says.
ONLINE_TYPES = {"IEO"}

# Programs that belong to another region than their location suggests, by type.
# Trainings are run by Isha Yoga Center, even when they are held online; the user
# confirmed this for SPS Training on 2026-12-04. Lap of Master was confirmed as Isha
# Yoga Center's by the coordinator in August.
IYC_TYPES = {"SPS Training orientation", "Lap of Master"}

# Programs that belong to Delhi/UP although the sheet says "National", with a note for
# where they are held. Ecstasy of Enlightenment is in Jaipur, which has no centre of
# ours, so it is a Delhi/UP program with no centre (user, 2026-12-04).
DELHI_UP_DESPITE_NATIONAL = {}

# The mega programs happen at Isha Yoga Center while the centres here hold their own
# gathering on the same day. Both are true, so both are recorded: the region keeps the
# sheet's entry and Isha Yoga Center gets a twin.
FESTIVAL_TWINS = {"Guru Purnima Celebration", "Mahashivratri celebration"}

# Monthly Satsangs up to the end of this month did happen and were weblisted, whatever
# the sheet says; the user confirmed it on 2026-12-04. Every one of them uses the same
# public link.
SATSANG_TYPE = "Monthly Satsang"
SATSANG_WEBLISTED_THROUGH = date(2026, 12, 31)
SATSANG_LINK = "https://isha.co/InPerson-Satsang-DelhiUP"

# Names that mark a full-time teacher (a brahmachari). Every Swami and Maa already on
# the roster is full time, so a new one is too.
FULL_TIME_PREFIXES = ("Swami ", "Maa ")

NEW_TEACHER_NOTE = (
    "Added from the program schedule on {day}. Trainings, phone and email still to come."
)

# Cell values that mean "nothing here".
BLANKS = {"", "na", "n/a", "none", "#name?", "-"}


def text(value):
    if value is None:
        return ""
    return re.sub(r"\s+", " ", str(value)).strip()


def is_blank(value):
    return text(value).lower() in BLANKS


def as_date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    raw = text(value)
    for fmt in ("%b-%d-%a-%Y", "%d-%m-%Y", "%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    return None


def as_int(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return int(value)
    raw = text(value)
    return int(raw) if raw.isdigit() else None


def as_link(value):
    raw = text(value)
    if is_blank(raw) or " " in raw:
        return ""
    if raw.startswith("isha."):
        raw = "https://" + raw
    return raw if raw.startswith("http") else ""


def split_names(value):
    raw = text(value)
    if is_blank(raw):
        return []
    return [part.strip() for part in re.split(r"[,/]", raw) if not is_blank(part)]


class Row:
    """One line of the sheet, read and tidied, before anything touches the database."""

    def __init__(self, number, cells, columns):
        self.number = number

        def get(key):
            index = columns.get(key)
            return cells[index] if index is not None and index < len(cells) else None

        self.category = text(get("category"))
        self.raw_name = text(get("program"))
        self.start = as_date(get("start"))
        self.end = as_date(get("end")) or self.start
        if self.start and self.end < self.start:
            self.end = self.start
        self.location = text(get("location"))
        self.venue_status = text(get("venue_status")).lower()
        self.staffing = text(get("staffing")).lower()
        self.asaan = text(get("asaan")).lower()
        self.final_status = text(get("final_status")).upper()
        self.weblisted = text(get("weblisted")).lower() == "yes"
        self.weblisting_na = text(get("weblisted")).lower() == "na"
        self.link = as_link(get("link"))
        self.event_id = "" if is_blank(get("id")) else text(get("id"))[:30]
        self.conducting = split_names(get("conducting"))
        self.supporting = split_names(get("supporting"))
        self.capacity = as_int(get("capacity"))
        self.registered = as_int(get("registered"))
        self.attended = as_int(get("attended"))

        name = self.raw_name
        # A Language column, where the sheet has one; otherwise a " - Hindi" suffix.
        self.language = text(get("language")).title() or None
        match = LANGUAGE_SUFFIX.match(name)
        if match:
            name, self.language = match.group("base"), match.group("language")
        if self.category == HOLIDAY_LABEL:
            name = HOLIDAYS_KEPT.get(name, name)
        self.is_wave = name in WAVE_NAMES
        self.not_regional = name in NOT_REGIONAL
        self.type_name = NAME_FIXES.get(name, name)

    @property
    def strength(self):
        """How far along a row is, to keep the better of two duplicates."""
        return (self.weblisted, self.staffing == "confirmed & emailed",
                self.venue_status == "confirmed", len(self.conducting) + len(self.supporting))

    def label(self):
        return f"row {self.number}: {self.raw_name or '(no name)'} at {self.location or '(blank)'} on {self.start}"


class Command(BaseCommand):
    help = "Replace the programs in a date range with the ones in the region's schedule workbook."

    def add_arguments(self, parser):
        parser.add_argument("path", help="The schedule workbook (.xlsx)")
        parser.add_argument(
            "--from", dest="first", required=True, type=date.fromisoformat,
            help="First start date this sheet owns (YYYY-MM-DD).",
        )
        parser.add_argument(
            "--to", dest="last", required=True, type=date.fromisoformat,
            help="Last start date this sheet owns (YYYY-MM-DD).",
        )
        parser.add_argument(
            "--skip-category", action="append", default=[], metavar="LABEL",
            help="A Program Type label in the sheet to leave out, e.g. HY. May be repeated.",
        )
        parser.add_argument(
            "--skip-no-location", action="store_true",
            help="Leave out rows with a blank Location/Center (holidays excepted).",
        )
        parser.add_argument("--dry-run", action="store_true", help="Report, then roll everything back.")

    def handle(self, *args, **options):
        import openpyxl

        try:
            book = openpyxl.load_workbook(options["path"], read_only=True, data_only=True)
        except FileNotFoundError as exc:
            raise CommandError(f"Cannot open the workbook: {exc}") from exc
        if SHEET not in book.sheetnames:
            raise CommandError(f"The workbook has no '{SHEET}' tab.")
        lines = book[SHEET].iter_rows(values_only=True)
        columns = {}
        for index, heading in enumerate(next(lines, ())):
            key = HEADINGS.get(text(heading).lower())
            if key and key not in columns:
                columns[key] = index
        missing = REQUIRED_HEADINGS - set(columns)
        if missing:
            raise CommandError(f"The '{SHEET}' tab has no column for: {', '.join(sorted(missing))}.")
        rows = [Row(number, cells, columns) for number, cells in enumerate(lines, start=2)]

        # A sheet owns a stretch of dates — one financial year's schedule — and only the
        # programs in that stretch are replaced, so loading next year never touches this
        # year, and the other way round.
        self.first, self.last = options["first"], options["last"]
        if self.last < self.first:
            raise CommandError("--to comes before --from.")
        self.skipped_labels = set(options["skip_category"])
        self.skip_no_location = options["skip_no_location"]

        self.today = timezone.localdate()
        self.now = timezone.now()
        self.counts = Counter()
        self.notes = defaultdict(list)
        self.loaded = []  # (program, row, weblisted), for settle_statuses

        # The hooks re-work a program's status after every seat and placement. During a
        # bulk load that is thousands of wasted passes over half-built programs, so they
        # are paused and every program is brought up to date once, at the end.
        hooks = [
            (post_save, signals.staffing_changed, models.Assignment),
            (post_delete, signals.staffing_changed, models.Assignment),
            (post_save, signals.staffing_changed, models.Invitation),
            (post_delete, signals.staffing_changed, models.Invitation),
            (post_save, signals.slots_changed, models.TeacherSlot),
            (post_delete, signals.slots_changed, models.TeacherSlot),
        ]
        for signal, receiver, sender in hooks:
            signal.disconnect(receiver, sender=sender)
        try:
            with transaction.atomic():
                self.load_reference()
                chosen = self.choose_rows(rows)
                self.delete_what_the_sheet_covers(chosen)
                for row in chosen:
                    self.import_row(row)
                self.add_festival_twins()
                self.settle_statuses()
                self.link_reviews()
                if options["dry_run"]:
                    raise _RollBack()
        except _RollBack:
            self.report()
            self.stdout.write(self.style.WARNING("\nDry run — nothing was changed."))
            return
        finally:
            for signal, receiver, sender in hooks:
                signal.connect(receiver, sender=sender)

        self.report()
        self.stdout.write(self.style.SUCCESS("\nThe schedule is loaded."))

    # --------------------------------------------------------------- reference data

    def load_reference(self):
        self.delhi_up = models.Region.objects.get(name=DELHI_UP)
        self.iyc = models.Region.objects.get(name=IYC)
        self.centres = {c.name: c for c in models.Centre.objects.all()}
        self.venues = {(v.centre.name, v.name): v for v in models.Venue.objects.select_related("centre")}
        self.types = {t.name: t for t in models.ProgramType.objects.select_related("category")}
        self.languages = {lang.name: lang for lang in models.Language.objects.all()}
        self.stages = {s.code: s for s in models.ProcessStage.objects.all()}
        self.categories = {c.code: c for c in models.ProgramCategory.objects.all()}

        self.exact, self.by_first = {}, defaultdict(list)
        for teacher in models.Teacher.objects.select_related("person"):
            full = teacher.person.full_name.strip()
            self.exact[full.lower()] = teacher
            # Test logins are never anybody's first-name match.
            if teacher.is_active:
                self.by_first[full.split()[0].lower()].append(teacher)

    # --------------------------------------------------------------------- delete

    def delete_what_the_sheet_covers(self, rows):
        """The programs this sheet replaces, and everything hanging off them.

        That is every Delhi/UP program that starts inside the sheet's dates and is of a
        kind the sheet lists. A kind the sheet leaves out stays as it is: the 2027-28
        sheet plans IE and advanced programs only, so the satsangs and practice
        corrections already planned for April 2027 must survive it.

        Another region's programs are never touched, with one exception: the programs
        this sheet itself puts in another region (a training at Isha Yoga Center, a
        festival's twin there) are replaced too, by exact program type, so loading the
        sheet twice does not make two of them. Anything else that region has planned on
        those dates survives.
        """
        codes = set()
        for row in rows:
            known = self.types.get(row.type_name)
            codes.add(known.category.code if known else CATEGORY_BY_LABEL.get(row.category, "EVENTS"))
        elsewhere = defaultdict(set)  # region id -> program type ids this sheet puts there
        for row in rows:
            known = self.types.get(row.type_name)
            if known is None:
                continue  # a new type has no programs yet
            region = self.place_for(row, quiet=True)[0]
            if region != self.delhi_up:
                elsewhere[region.id].add(known.id)
            if known.name in FESTIVAL_TWINS and region == self.delhi_up:
                elsewhere[self.iyc.id].add(known.id)
        scope = Q(region=self.delhi_up, program_type__category__code__in=codes)
        for region_id, type_ids in elsewhere.items():
            scope |= Q(region_id=region_id, program_type_id__in=type_ids)
        doomed = models.Program.objects.filter(
            scope, start_date__gte=self.first, start_date__lte=self.last,
        )
        self.counts["programs deleted"] = doomed.count()
        names = sorted(self.categories[code].name for code in codes if code in self.categories)
        self.notes["Replaced in this date range"].append(
            f"{self.first} to {self.last}: {', '.join(names) or 'nothing'}"
        )
        # Placements protect the teacher, not the program, so a plain delete cascades.
        doomed.delete()

    # ----------------------------------------------------------------------- rows

    def choose_rows(self, rows):
        """Drop blank lines, holidays, rows outside the dates and duplicates, saying why."""
        kept = []
        for row in rows:
            if not row.raw_name and not row.start:
                continue
            if row.category in self.skipped_labels:
                self.counts[f"{row.category} rows left out"] += 1
                continue
            if row.start and not (self.first <= row.start <= self.last):
                self.counts["rows outside the dates left out"] += 1
                continue
            # The festivals carry no location by nature, so they are never "unplaced".
            if self.skip_no_location and not row.location and row.category != HOLIDAY_LABEL:
                self.counts["rows with no location left out"] += 1
                continue
            if not row.raw_name or not row.start:
                self.notes["Rows skipped — no program name or no start date"].append(row.label())
                continue
            if row.category == HOLIDAY_LABEL and row.type_name not in HOLIDAYS_KEPT.values():
                self.counts["holidays skipped"] += 1
                continue
            if row.not_regional:
                self.counts["rows of programs not run regionally left out"] += 1
                continue
            kept.append(row)

        # The same program at the same place on the same day, twice: an old line left
        # behind when the row was copied. Keep the one that got furthest. Rows with no
        # location are left alone — they are different programs still waiting for a centre.
        groups = defaultdict(list)
        for row in kept:
            if row.location:
                groups[(row.type_name, row.is_wave, row.language, row.location, row.start)].append(row)
        dropped = set()
        for group in groups.values():
            if len(group) < 2:
                continue
            best = max(group, key=lambda r: r.strength)
            for row in group:
                if row is not best:
                    dropped.add(row.number)
                    self.notes["Duplicate rows dropped (kept the one further along)"].append(
                        f"{row.label()} — kept row {best.number}"
                    )
        return [row for row in kept if row.number not in dropped]

    def program_type_for(self, row):
        program_type = self.types.get(row.type_name)
        if program_type:
            return program_type
        code = CATEGORY_BY_LABEL.get(row.category, "EVENTS")
        program_type = models.ProgramType.objects.create(
            name=row.type_name,
            category=self.categories[code],
            review_pending=row.type_name not in NEW_TYPES_EXPECTED,
            mapping_note="Added from the program schedule; no default seats yet.",
        )
        self.types[row.type_name] = program_type
        self.notes["Program types added to the catalog"].append(
            f"{row.type_name} ({program_type.category})"
        )
        return program_type

    def place_for(self, row, quiet=False):
        """(region, centre, hall, note) for a row. ``quiet`` adds nothing to the report."""
        if row.type_name in ONLINE_TYPES:
            return self.delhi_up, self.centres[ONLINE], self.venues[(ONLINE, ONLINE)], ""

        location = row.location
        if row.type_name in DELHI_UP_DESPITE_NATIONAL:
            return self.delhi_up, None, None, DELHI_UP_DESPITE_NATIONAL[row.type_name]
        if location == NATIONAL_LOCATION:
            return self.iyc, None, None, ""

        if location in LOCATIONS:
            centre_name, hall_name = LOCATIONS[location]
        elif location in self.centres:
            centre_name, hall_name = location, None
        elif not location or location == REGION_WIDE_LOCATION:
            centre_name, hall_name = None, None
        else:
            if not quiet:
                self.notes["Locations not recognised (program has no centre)"].append(row.label())
            centre_name, hall_name = None, None

        centre = self.centres.get(centre_name) if centre_name else None
        hall = self.venues.get((centre_name, hall_name)) if hall_name else None
        if hall_name and hall is None:
            if not quiet:
                self.notes["Halls not found (program has no hall)"].append(row.label())

        if row.type_name in IYC_TYPES:
            region = self.iyc
            if centre is not None and centre.region_id not in (None, self.iyc.id):
                centre, hall = None, None
        elif centre is not None and centre.region_id:
            region = centre.region
        else:
            region = self.delhi_up
        return region, centre, hall, ""

    # ------------------------------------------------------------------ one program

    def import_row(self, row):
        program_type = self.program_type_for(row)
        region, centre, hall, note = self.place_for(row)

        weblisted = row.weblisted
        link = row.link
        if (program_type.name == SATSANG_TYPE and row.start <= SATSANG_WEBLISTED_THROUGH
                and not weblisted):
            weblisted = True
            link = link or SATSANG_LINK
            self.counts["monthly satsangs marked weblisted"] += 1

        program = models.Program.objects.create(
            program_type=program_type,
            region=region,
            centre=centre,
            venue=hall,
            language=self.languages.get(row.language) if row.language else program_type.default_language,
            start_date=row.start,
            end_date=row.end,
            is_wave=row.is_wave,
            event_link=link,
            foundation_event_id=row.event_id,
            weblisted_at=self.now if weblisted else None,
            asaan_status={
                "scheduled": models.Program.AsaanStatus.SCHEDULED,
                "na": models.Program.AsaanStatus.NA,
            }.get(row.asaan, models.Program.AsaanStatus.NOT_SCHEDULED),
            expected_participants=row.capacity,
            notes=note,
        )
        self.counts["programs loaded"] += 1
        if centre is None and region == self.delhi_up and program_type.name not in FESTIVAL_TWINS \
                and not note:
            self.notes["Programs with no centre yet"].append(row.label())

        program.create_sessions()
        upcoming = row.end >= self.today
        self.fill_seats(program, row, upcoming)
        if upcoming:
            support.create_jobs(program)
        if row.capacity is not None or row.registered is not None or row.attended is not None:
            models.ProgramRegistration.objects.create(
                program=program, capacity=row.capacity,
                registered=row.registered, attended=row.attended,
            )
        models.create_stage_statuses(program)
        self.tick_by_hand(program, row, weblisted)
        self.loaded.append((program, row, weblisted))

    def fill_seats(self, program, row, upcoming):
        """Seats for the names the sheet gives, plus the type's default seats if upcoming.

        A program that has already run keeps only the seats somebody sat in: an empty
        default seat on a past program is noise. An upcoming one gets the full default
        set, and the names fill them in order; a name beyond the defaults gets a seat of
        its own.
        """
        seats = program.create_slots_from_template() if upcoming else []
        order = len(seats)
        if program.program_type.name.upper().startswith("IEO"):
            # Online, conducted by IYC: an IEO has no seats of its own, only support
            # jobs (user, 14 Dec 2026). A name in the sheet is not placed.
            if row.conducting or row.supporting:
                self.counts["IEO names not placed (IEO has no seats of its own)"] += 1
            return
        # Upcoming and not yet confirmed: the names are a plan, not a promise, so they go
        # in as drafts the coordinator can send. Everything else really happened.
        as_draft = upcoming and self.staffing_unconfirmed(row)
        for role, names in ((models.TeacherSlot.Role.CONDUCTING, row.conducting),
                            (models.TeacherSlot.Role.SUPPORTING, row.supporting)):
            for name in names:
                teacher = self.teacher_for(name)
                seat = next((s for s in seats if s.role == role and not getattr(s, "taken", False)), None)
                if seat is None:
                    seat = models.TeacherSlot.objects.create(
                        program=program, role=role, sort_order=order,
                        # Only Conducting counts towards Staffed (user, 2026-12-12).
                        is_required=role == models.TeacherSlot.Role.CONDUCTING,
                    )
                    order += 1
                    seats.append(seat)
                seat.taken = True
                if as_draft:
                    models.Invitation.objects.create(
                        teacher_slot=seat, teacher=teacher, status=models.Invitation.Status.DRAFT
                    )
                    self.counts["placed as drafts"] += 1
                else:
                    models.Assignment.objects.create(teacher_slot=seat, teacher=teacher)
                    self.counts["teachers placed"] += 1
        self.counts["seats made"] += len(seats)

    @staticmethod
    def staffing_unconfirmed(row):
        return row.staffing not in ("confirmed & emailed", "na")

    def teacher_for(self, name):
        """The roster's teacher for a name, or a new teacher with only that name.

        A bare first name matches when exactly one active teacher has it. A name that
        carries a surname must match in full, or "Akash Pandey" would quietly become
        "Akash Kumar", who is somebody else.
        """
        key = name.lower()
        if key in self.exact:
            return self.exact[key]
        if len(key.split()) == 1:
            candidates = self.by_first.get(key, [])
            if len(candidates) == 1:
                self.notes["First names matched to the roster (check these)"].append(
                    f"{name} -> {candidates[0].person.full_name}"
                )
                return candidates[0]
            if len(candidates) > 1:
                self.notes["First names that fit several teachers (added as new — merge by hand)"].append(
                    f"{name}: {', '.join(c.person.full_name for c in candidates)}"
                )
        full_time = name.startswith(FULL_TIME_PREFIXES)
        person = models.Person.objects.create(full_name=name)
        teacher = models.Teacher.objects.create(
            person=person,
            serving_region=self.delhi_up,
            commitment=(models.Teacher.Commitment.FULL_TIME if full_time
                        else models.Teacher.Commitment.PART_TIME),
            notes=NEW_TEACHER_NOTE.format(day=self.today.strftime("%d %b %Y")),
        )
        self.exact[key] = teacher
        self.notes["Teachers added (name only)"].append(name + (" (full time)" if full_time else ""))
        return teacher

    def tick_by_hand(self, program, row, weblisted):
        """The milestones the sheet says are done, that the system cannot see for itself.

        A hired hall has no record here, so "venue confirmed" is the sheet's word for it;
        likewise "Confirmed & Emailed" for teachers the sheet never names, as on most
        Hatha Yoga rows.
        """
        done = set()
        if row.venue_status == "confirmed":
            done.add(lifecycle.VENUE)
        if row.staffing == "confirmed & emailed":
            done |= {lifecycle.INVITED, lifecycle.CONFIRMED}
        if weblisted:
            done.add(lifecycle.WEBLISTING)
        if done:
            models.ProgramStageStatus.objects.filter(
                program=program, process_stage__code__in=done,
                status=models.ProgramStageStatus.Status.PENDING,
            ).update(status=models.ProgramStageStatus.Status.DONE, completed_at=self.now)

    # ---------------------------------------------------------------- after the rows

    def link_reviews(self):
        """Pair each IE 4D with the SCK Review the sheet lists on its second day.

        A future IE 4D the sheet gave no review gets one; a past one is left as it was.
        """
        from core import linked

        found, made = linked.link_all([p for p, _row, _w in self.loaded], create_from=self.today)
        if found:
            self.counts["reviews linked to their program"] += found
        if made:
            self.counts["reviews added (the sheet had none)"] += made

    def add_festival_twins(self):
        # Only this run's festivals: another year's already have their twin.
        for program, _row, _weblisted in list(self.loaded):
            if program.program_type.name not in FESTIVAL_TWINS or program.region_id != self.delhi_up.id:
                continue
            twin = models.Program.objects.create(
                program_type=program.program_type, region=self.iyc,
                start_date=program.start_date, end_date=program.end_date,
                asaan_status=models.Program.AsaanStatus.NA,
                notes="The mega program at Isha Yoga Center. The centres here hold their "
                      "own gathering on the same day.",
            )
            twin.create_sessions()
            models.create_stage_statuses(twin)
            self.counts["festival twins at Isha Yoga Center"] += 1

    def settle_statuses(self):
        """Work out every status from the facts, then close what the sheet says ran.

        A program that has run, was confirmed, and is never weblisted by its nature —
        a Children Rituals, an IEO, a meet — is finished. Anything else that ran but was
        never weblisted is left open, so it shows up as needing closing and a person
        decides whether it happened.
        """
        for program, row, weblisted in self.loaded:
            lifecycle.sync(program)
            program.refresh_from_db(fields=["status"])
            if (row.end < self.today and not weblisted and row.weblisting_na
                    and row.final_status == "CONFIRMED"
                    and program.status not in lifecycle.SETTLED):
                models.Program.objects.filter(pk=program.pk).update(
                    status=models.Program.Status.COMPLETED
                )
                program.status = models.Program.Status.COMPLETED
                self.counts["ran without weblisting, marked completed"] += 1
            if program.status not in lifecycle.SETTLED and row.end < self.today:
                self.counts["past programs left open to close"] += 1
        statuses = Counter(models.Program.objects.filter(
            pk__in=[program.pk for program, _row, _weblisted in self.loaded]
        ).values_list("status", flat=True))
        for status, label in models.Program.Status.choices:
            if statuses.get(status):
                self.counts[f"status: {label}"] = statuses[status]

    # --------------------------------------------------------------------- report

    def report(self):
        self.stdout.write(self.style.MIGRATE_HEADING("\nCounts"))
        for key, value in self.counts.items():
            self.stdout.write(f"  {key:<45} {value}")
        self.stdout.write(self.style.MIGRATE_HEADING("\nFor a person to look at"))
        if not self.notes:
            self.stdout.write("  nothing")
        for heading, items in self.notes.items():
            unique = list(dict.fromkeys(items))
            self.stdout.write(self.style.WARNING(f"\n  {heading} ({len(unique)})"))
            for item in unique:
                self.stdout.write(f"    - {item}")


class _RollBack(Exception):
    """Raised to undo a dry run."""
