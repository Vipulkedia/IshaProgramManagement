"""Bring the database in line with the region's *Final mappings* workbook.

The first import guessed at a lot of things — which category a program belonged to,
which training it needed, which places were centres and which were halls. The region
sent those guesses back corrected in ``Final mappings.xlsx``. This command replaces the
guesses with the answers.

It reads three tabs and applies them in dependency order: trainings, then centres and
venues, then the program catalog, then the programs themselves, then the roster.

Idempotent — safe to run again when the region sends an updated workbook, which they
will: the sheet marks a number of rows **TBR**, still to be reviewed by the regional
coordinator. Those rows land here with ``review_pending`` set and no training
requirement, so nobody is filtered out on a guess.

Decisions that came from the coordinator in conversation rather than from a cell in the
sheet are the tables below, each with the reason it says what it says. Everything else
is read from the workbook.
"""

import re
from datetime import date as date_class
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Q

from core import models

WORKBOOK = "data/archive/Final mappings.xlsx"

DELHI_UP = "Delhi/UP"
IYC = "IYC Coimbatore"

# The sheet's short category labels, spelled out.
CATEGORY_BY_LABEL = {
    "IE": "IE",
    "HY": "HY",
    "Sadhana Support": "SADHANA_SUPPORT",
    "Adv Pgm": "ADV_PGM",
    "Devi": "DEVI",
    "Nurturing": "NURTURING",
    "Outreach": "OUTREACH",
    "Training": "TRAINING",
    "Events": "EVENTS",
}

# The progression, in the region's own order: "it starts from SPS, then Satsang, then IE
# completion, IE 4D and then finally IE 7D". Holding a rung implies every rung below it.
# Only the code, name and order live here — what each one stands for is
# seed_reference's to say, and updating a rung leaves its description alone.
LADDER = [("SPS", "SPS"), ("SATSANG", "Satsang"), ("IEC", "IE Completion"),
          ("IE_4D", "IE 4D"), ("IE_7D", "IE 7D")]

# "IE Ishanga" was our own invention for the third rung before the sheet named it.
# IE Completion is that rung, so holders move across and the invented one is retired.
RETIRED_LADDER_RUNG = "IE"
RETIRED_RUNG_BECOMES = "IEC"

# What the "Training required" column says -> the training code to require.
# "IE 4D/7D" asks for either, and IE 7D already implies IE 4D on the progression, so
# requiring IE 4D admits exactly the people the region means.
# Blank means TBR, and "Not Applicaple"/"None" mean no training is needed; all three
# end up requiring nothing, but only the blank ones are flagged for review.
TRAINING_BY_LABEL = {
    "SPS": "SPS",
    "Satsang": "SATSANG",
    "IE Completion": "IEC",
    "IE 4D": "IE_4D",
    "IE 7D": "IE_7D",
    "IE 4D/7D": "IE_4D",
    "Hatha Yoga TT": "HYT",
    "Guru pooja": "GURU_POOJA",
    "Shoonya Intensive": "SHOONYA",
    "Devi Sevaka": "DEVI_SEVAKA",
    "Devi Devaka": "DEVI_SEVAKA",  # spelling slip in the sheet
    "Not Applicaple": None,
    "None": None,
    "": None,
}

# Answers the coordinator gave after the workbook went out, which override the sheet
# and clear its TBR flag. All three are the completion program: IEC as it stands, IEO
# run online, IEW run over a weekend. Each is conducted by anyone from IE Completion
# up — the progression does the rest.
COORDINATOR_ANSWERS = {
    "IEC": "IEC",
    "IEO": "IEC",
    "IEW": "IEC",
}

# Qualifications the first seed invented that turned out not to exist. IEO and IEW are
# ways of running the completion program, not separate trainings; IE 8D (Student) is
# conducted by IE 7D teachers. Nobody holds any of them, so they simply go.
RETIRED_TRAININGS = ["IEO", "IEW", "IE_8D"]

# Rows whose requirement is a mix of trainings across several slots rather than one
# value. The sheet writes Pre-Samyama Meet as "1 IE 4D/7D, 1 Hatha Yoga TT, 4-5 Satsang";
# the lower end of "4-5" is used, because a coordinator removing a spare slot is easier
# than noticing a missing one. Samyama is Sadhguru's, so it carries no teacher slot.
MULTI_SLOT_TEMPLATES = {
    "Pre-Samyama Meet": [
        ("conducting", "IE_4D"),
        ("supporting", "HYT"),
        ("practice_correction", "SATSANG"),
        ("practice_correction", "SATSANG"),
        ("practice_correction", "SATSANG"),
        ("practice_correction", "SATSANG"),
    ],
    "Samyama": [],
}

# The region asked for one spelling of the word. Two entries in the sheet are genuinely
# different things — the day itself, and the celebration — so both survive the fix.
SPELLING = {
    "Guru Pournima Celebration": "Guru Purnima Celebration",
    "Gurupurnima": "Guru Purnima",
    "Pournima Utsav": "Purnima Utsav",
}

# Catalog entries the first import created that the final sheet does not carry.
TYPE_RENAMES = {
    "Bhastrika  Kriya": "Bhastrika Kriya",          # stray double space
    "Yogasanas Guided Session": "Yogasanas Guided",
    "Maha Shivratri": "Mahashivratri",
    "Gurupurnima": "Guru Purnima",
}

# Places the first import read as centres. The final sheet lists 19 centres in Delhi/UP
# plus Online; everything else here was either a hall, a city a teacher lives in, or
# another region altogether.
CENTRE_MERGES = {
    "Sadhguru Sannidhi": "South Delhi",       # a campus of halls inside South Delhi
    "SY Lucknow": "South Lucknow",            # our hall in South Lucknow
    "Isha Place Lucknow": "South Lucknow",    # the same building, older name
    "SY Kashi": "Kashi",                      # our hall in Kashi
    "Sonipat": "North Delhi",                 # ~45 km
    "Pitampura": "North Delhi",               # ~8 km
    "Noida / East Delhi": "Noida",
    "Lucknow": "South Lucknow",               # BEST GUESS - city has four centres
    "Delhi": "South Delhi",                   # BEST GUESS - city has five centres
    "Delhi / IYC": "South Delhi",             # BEST GUESS - as above
}

# What the teacher sheets wrote, tidied for the new "current city" field. Spelling
# variants are folded together so the city matches the centre list.
CITY_RENAMES = {
    "Full Time IYC": "Isha Yoga Center, Coimbatore",
    "Full time IYC": "Isha Yoga Center, Coimbatore",
    "Delhi / IYC": "Delhi",
    "HP": "Himachal Pradesh",
    "Noida / East Delhi": "Noida",
    "Isha Place Lucknow": "Lucknow",
    "SY Lucknow": "Lucknow",
    "SY Kashi": "Kashi",
    "Sadhguru Sannidhi": "South Delhi",
    "Gurgaon": "Gurugram",
    "Faridbad": "Faridabad",
    "Benguluru": "Bengaluru",
}

# Cities with no centre within about 100 km, written as CITY_RENAMES leaves them.
# Teachers based here keep no home centre; they still serve the region and are never
# hidden from a shortlist, because teachers travel.
NO_NEARBY_CENTRE = {
    "Isha Yoga Center, Coimbatore", "France", "Himachal Pradesh",
    "Mumbai", "Bengaluru", "Dehradun",
}

# The same places as they were mistakenly recorded — as centres. Nothing runs there, so
# once the teachers based there are detached, the centre itself goes.
RETIRED_CENTRES = ["Full Time IYC", "France", "HP", "Mumbai", "Bengaluru", "Dehradun"]

# Centres whose every recorded program ran in the one hall we own there, because the
# first import read the hall's name as the centre's. Merging the two would otherwise
# leave those programs with a centre and no hall. Only fills halls that are empty, so a
# program later booked into a hired venue is left alone.
SOLE_HALL = {"Kashi": "SY Kashi"}

# Full-time teachers move between regions as they are needed, so they have no centre —
# their base is the region they are serving now. The sheet marks them "Full Time IYC".
FULL_TIME_MARKER = "Full Time IYC"

# Programs the coordinator confirmed belong to Isha Yoga Center, not to this region.
# Matched on (program type, start date) because none of them repeat within the year.
IYC_PROGRAMS = [
    ("Lap of Master", "2026-09-23", None),
    ("Samyama", "2026-12-29", None),
    ("Samyama", "2027-01-27", None),
    ("Satsang Training", "2026-11-19", "Isha Yoga Center"),
    ("SPS Training", "2026-10-23", "Online"),
]

# The mega programs happen at Isha Yoga Center and the centres here hold their own
# gathering or streaming on the same day. Both are true, so both are recorded: the
# region keeps its entry and Isha Yoga Center gets a twin.
FESTIVAL_TWINS = [("Guru Purnima", "2026-07-29"), ("Mahashivratri", "2027-03-06")]

# The Final mappings workbook covers Ishangas only. Hatha Yoga teachers are on their own
# tab of the region's schedule workbook, and their city has to be read from there —
# reading it back off their home centre would return the tidied centre name, not the
# city they actually wrote.
HY_WORKBOOK = "data/archive/CLEAN_Program Schedule - Delhi-UP Apr'26-Apr'27.xlsx"
HY_SHEET = "Clean_Hatha Yoga Teacher "

# Region-wide days: every centre marks them, so no single centre owns the entry.
REGION_WIDE = {"Guru Purnima", "Mahashivratri"}

TEST_PREFIX = "[TEST]"


class Command(BaseCommand):
    help = "Apply the region's Final mappings workbook to the catalog, places and roster."

    def add_arguments(self, parser):
        parser.add_argument("--file", default=WORKBOOK, help=f"Workbook to read. Default: {WORKBOOK}")
        parser.add_argument("--dry-run", action="store_true", help="Report what would change, then roll back.")
        parser.add_argument(
            "--superseded-ok",
            action="store_true",
            help="Run it anyway. Only on an empty database, or one you mean to rebuild from August.",
        )

    def say(self, message=""):
        self.stdout.write(message)

    def head(self, message):
        self.stdout.write(self.style.MIGRATE_HEADING(f"\n{message}"))

    def handle(self, *args, **options):
        if not options["superseded_ok"]:
            raise CommandError(
                "Retired on 2026-12-12. The region's Data to fill sheet (loaded by "
                "import_filled_sheet) and the program schedules (import_programs) now own the "
                "catalog, seats, trainings and roster. Running this would put August's answers "
                "back. Add --superseded-ok only to rebuild an empty database."
            )
        path = Path(options["file"])
        if not path.exists():
            raise CommandError(f"Cannot find {path.resolve()}")
        try:
            import openpyxl
        except ImportError as exc:  # pragma: no cover - environment problem, not logic
            raise CommandError("openpyxl is needed to read the workbook.") from exc

        book = openpyxl.load_workbook(path, data_only=True)
        self.pending = []

        try:
            with transaction.atomic():
                self.drop_test_data()
                self.build_regions()
                self.rebuild_trainings()
                self.apply_centres(book["Clean mapping_centres"])
                self.apply_venues(book["Clean mapping_centres"])
                self.apply_catalog(book["Clean mapping_programs"])
                self.apply_programs()
                self.apply_roster(book["Ishangas"])
                if options["dry_run"]:
                    raise _RollBack()
        except _RollBack:
            self.say(self.style.WARNING("\nDry run — everything above was rolled back."))
            return

        self.head("Still to be answered")
        for item in self.pending:
            self.say(f"  - {item}")
        self.say(self.style.SUCCESS("\nFinal mappings applied."))

    # ------------------------------------------------------------------ test data

    def drop_test_data(self):
        """Everything marked [TEST], made while getting the Telegram bot working.

        Order matters: assignments and invitations protect the teacher they point at,
        so they go before the people do.
        """
        self.head("Removing the Telegram test records")
        people = models.Person.objects.filter(full_name__startswith=TEST_PREFIX)
        programs = models.Program.objects.filter(program_type__name__startswith=TEST_PREFIX)

        models.Assignment.objects.filter(
            Q(teacher_slot__program__in=programs) | Q(teacher__person__in=people)
        ).delete()
        models.Invitation.objects.filter(
            Q(teacher_slot__program__in=programs) | Q(teacher__person__in=people)
        ).delete()
        models.ShortlistEntry.objects.filter(
            Q(teacher_slot__program__in=programs) | Q(teacher__person__in=people)
        ).delete()

        for label, queryset in (
            ("programs", programs),
            ("program types", models.ProgramType.objects.filter(name__startswith=TEST_PREFIX)),
            ("halls", models.Venue.objects.filter(name__startswith=TEST_PREFIX)),
            ("teachers", models.Teacher.objects.filter(person__in=people)),
            ("people", people),
            ("centres", models.Centre.objects.filter(name__startswith=TEST_PREFIX)),
        ):
            self.say(f"  {label}: {queryset.delete()[0]} rows")

    # -------------------------------------------------------------------- regions

    def build_regions(self):
        self.head("Regions")
        for name in (DELHI_UP, IYC):
            region, created = models.Region.objects.get_or_create(name=name)
            self.say(f"  {region}{' (new)' if created else ''}")

    # ------------------------------------------------------------------ trainings

    def rebuild_trainings(self):
        self.head("Trainings")
        for rank, (code, name) in enumerate(LADDER, start=1):
            models.Training.objects.update_or_create(
                code=code,
                defaults={"name": name, "kind": models.Training.Kind.LADDER,
                          "rank": rank, "is_active": True},
            )
        self.say("  Progression: " + " -> ".join(name for _, name in LADDER))

        completion = models.Training.objects.get(code=RETIRED_RUNG_BECOMES)
        retired = models.Training.objects.filter(code=RETIRED_LADDER_RUNG).first()
        if retired:
            moved = 0
            for record in models.TeacherTraining.objects.filter(training=retired):
                _, created = models.TeacherTraining.objects.get_or_create(
                    teacher=record.teacher, training=completion
                )
                moved += int(created)
                record.delete()
            models.Training.objects.filter(prerequisite=retired).update(prerequisite=completion)
            models.SlotTemplate.objects.filter(required_training=retired).update(required_training=completion)
            models.TeacherSlot.objects.filter(required_training=retired).update(required_training=completion)
            retired.delete()
            self.say(f"  Retired 'IE Ishanga'; {moved} teachers now hold IE Completion instead")

        stale = models.Training.objects.filter(code__in=RETIRED_TRAININGS)
        if stale.exists():
            names = sorted(stale.values_list("name", flat=True))
            models.TeacherTraining.objects.filter(training__in=stale).delete()
            models.SlotTemplate.objects.filter(required_training__in=stale).update(
                required_training=completion
            )
            models.TeacherSlot.objects.filter(required_training__in=stale).update(
                required_training=completion
            )
            stale.delete()
            self.say(f"  Retired: {', '.join(names)} — every IE format is on the progression")

        models.Training.objects.update_or_create(
            code="DEVI_SEVAKA",
            defaults={"name": "Devi Sevaka", "kind": models.Training.Kind.STANDALONE,
                      "rank": None, "is_active": True},
        )
        self.say("  Added Devi Sevaka")

    # -------------------------------------------------------------- centres/venues

    def _sheet_centres(self, sheet):
        """(centre, venue, ownership) rows from the centres tab, blanks skipped."""
        rows = []
        for centre, venue, _note, ownership in sheet.iter_rows(min_row=2, max_col=4, values_only=True):
            if not centre:
                continue
            rows.append((str(centre).strip(),
                         str(venue).strip() if venue else "",
                         str(ownership).strip() if ownership else ""))
        return rows

    def apply_centres(self, sheet):
        self.head("Centres")
        delhi_up = models.Region.objects.get(name=DELHI_UP)
        iyc = models.Region.objects.get(name=IYC)
        wanted = {name for name, _, _ in self._sheet_centres(sheet)}

        for name in sorted(wanted):
            # Online belongs to no region: every region runs programs on it.
            region = None if name == "Online" else delhi_up
            centre, created = models.Centre.objects.get_or_create(
                name=name, defaults={"region": region, "city": name}
            )
            if created:
                self.say(f"  + {name}")
            elif centre.region_id != (region.id if region else None):
                centre.region = region
                centre.save(update_fields=["region"])
                self.say(f"  ~ {name} moved to {region or 'no region'}")

        for old_name, new_name in CENTRE_MERGES.items():
            old = models.Centre.objects.filter(name=old_name).first()
            new = models.Centre.objects.filter(name=new_name).first()
            if not old or not new or old.pk == new.pk:
                continue
            programs = models.Program.objects.filter(centre=old).update(centre=new, region=new.region)
            teachers = models.Teacher.objects.filter(home_centre=old).update(home_centre=new)
            models.Venue.objects.filter(centre=old).update(centre=new)
            # Somebody who looked after both places is one coordinator, not two.
            for role in models.CentreCoordinator.objects.filter(centre=old):
                _, kept = models.CentreCoordinator.objects.get_or_create(
                    person=role.person, centre=new, kind=role.kind
                )
                role.delete()
            for role in models.Volunteer.objects.filter(centre=old):
                models.Volunteer.objects.get_or_create(person=role.person, centre=new)
                role.delete()
            old.delete()
            self.say(f"  {old_name} -> {new_name} ({programs} programs, {teachers} teachers)")

        # Isha Yoga Center is a centre of its own region, not of this one.
        iyc_centre, _ = models.Centre.objects.get_or_create(
            name="Isha Yoga Center", defaults={"city": "Coimbatore"}
        )
        if iyc_centre.region_id != iyc.id:
            iyc_centre.region = iyc
            iyc_centre.save(update_fields=["region"])
        self.say(f"  Isha Yoga Center -> {IYC}")

        for centre in models.Centre.objects.filter(name__in=RETIRED_CENTRES):
            teachers = models.Teacher.objects.filter(home_centre=centre)
            count = teachers.count()
            teachers.update(home_centre=None)
            if models.Program.objects.filter(centre=centre).exists():
                self.say(self.style.WARNING(f"  ! {centre} still holds programs; kept"))
                continue
            centre.delete()
            self.say(f"  - {centre} removed; {count} teachers left with no home centre")

    def apply_venues(self, sheet):
        self.head("Venues")
        ownerships = {"Our property": models.Venue.Ownership.PROPERTY,
                      "Hired": models.Venue.Ownership.HIRED,
                      "n/a": models.Venue.Ownership.NA}

        # Halls the first import filed under the campus rather than the centre, plus
        # SS New Hall, which the coordinator confirms is Satya Sri Hall under an older
        # name. That is why the final list has one and not the other.
        renames = {("South Delhi", "Aroopa Hall"): "SS Aroopa Hall",
                   ("South Delhi", "Devi Sannidhanam"): "SS Devi Sannidhanam",
                   ("South Delhi", "Shrine"): "SS Shrine",
                   ("South Delhi", "New Hall"): "SS Satya Sri Hall",
                   ("South Lucknow", "Sannidhi Hall"): "SY Lucknow (Sannidhi Hall)"}
        for (centre_name, old_name), new_name in renames.items():
            venue = models.Venue.objects.filter(centre__name=centre_name, name=old_name).first()
            if not venue:
                continue
            existing = models.Venue.objects.filter(
                centre__name=centre_name, name=new_name
            ).exclude(pk=venue.pk).first()
            if existing:
                models.Program.objects.filter(venue=venue).update(venue=existing)
                venue.delete()
            else:
                venue.name = new_name
                venue.save(update_fields=["name"])
            self.say(f"  ~ {old_name} -> {new_name}")

        for centre_name, venue_name, ownership in self._sheet_centres(sheet):
            if not venue_name:
                continue
            centre = models.Centre.objects.get(name=centre_name)
            venue, created = models.Venue.objects.get_or_create(
                centre=centre, name=venue_name,
                defaults={"ownership": ownerships.get(ownership, models.Venue.Ownership.HIRED)},
            )
            if not created and venue.ownership != ownerships.get(ownership, venue.ownership):
                venue.ownership = ownerships[ownership]
                venue.save(update_fields=["ownership"])
            if created:
                self.say(f"  + {centre_name}: {venue_name}")

        for centre_name, hall_name in SOLE_HALL.items():
            hall = models.Venue.objects.get(centre__name=centre_name, name=hall_name)
            count = models.Program.objects.filter(
                centre__name=centre_name, venue__isnull=True
            ).update(venue=hall)
            if count:
                self.say(f"  {count} programs at {centre_name} put back in {hall_name}")

        self.pending.append(
            "Hall names for the hired venues. The sheet says venues are booked as needed, "
            "so only our own halls are named — hired ones can be added later."
        )

    # -------------------------------------------------------------------- catalog

    def _clean_name(self, name):
        return SPELLING.get(name, name)

    def apply_catalog(self, sheet):
        self.head("Program catalog")
        rows = []
        for category, name, training, tbr, *_ in sheet.iter_rows(min_row=2, max_col=6, values_only=True):
            if not name:
                continue
            rows.append((str(category).strip(), self._clean_name(str(name).strip()),
                         str(training).strip() if training else "",
                         bool(tbr)))

        self._merge_language_variants()
        for old, new in TYPE_RENAMES.items():
            models.ProgramType.objects.filter(name=old).update(name=self._clean_name(new))

        wanted = set()
        for category_label, name, training_label, tbr in rows:
            wanted.add(name)
            answered = name in COORDINATOR_ANSWERS
            if answered:
                tbr = False
            category = models.ProgramCategory.objects.get(code=CATEGORY_BY_LABEL[category_label])
            program_type, created = models.ProgramType.objects.get_or_create(
                name=name, defaults={"category": category}
            )
            moved = program_type.category_id != category.id
            program_type.category = category
            program_type.review_pending = tbr
            program_type.mapping_note = training_label if name in MULTI_SLOT_TEMPLATES or \
                training_label not in TRAINING_BY_LABEL else ""
            program_type.is_active = True
            program_type.save()
            self._set_slot_template(program_type, name, training_label, tbr)
            if created:
                self.say(f"  + [{category}] {name}")
            elif moved:
                self.say(f"  ~ {name} -> {category}")
            if answered:
                self.say(f"  ~ {name} needs {COORDINATOR_ANSWERS[name]} (answered since the sheet)")
            elif tbr:
                provisional = training_label or "nothing yet"
                self.pending.append(
                    f"Confirm the training '{name}' needs — the sheet marks it TBR "
                    f"and says: {provisional}."
                )

        self._drop_holidays(wanted)

    def _merge_language_variants(self):
        """'IE 4D - Hindi' and 'IE 4D - English' are one program type run in two languages.

        The sheet lists each offering once, and a Program already carries its own
        delivery language, so the split moves off the catalog and onto the programs.
        """
        pattern = re.compile(r"^(?P<base>.+?) - (?P<language>English|Hindi)$")
        for variant in list(models.ProgramType.objects.all()):
            match = pattern.match(variant.name)
            if not match:
                continue
            base_name, language_name = match.group("base"), match.group("language")
            language = models.Language.objects.get(name=language_name)
            base, _ = models.ProgramType.objects.get_or_create(
                name=base_name, defaults={"category": variant.category}
            )
            if base.pk == variant.pk:
                continue
            count = models.Program.objects.filter(program_type=variant).update(
                program_type=base, language=language
            )
            models.SlotTemplate.objects.filter(program_type=variant).delete()
            variant.delete()
            self.say(f"  ~ {variant.name} -> {base_name} ({count} programs marked {language_name})")

    def _set_slot_template(self, program_type, name, training_label, tbr):
        """One conducting slot by default; the sheet's exceptions get their own shape.

        A TBR row still uses whatever training the sheet names — the flag says the
        coordinator has to confirm it, not that it should be ignored. Rows where the
        training cell is empty are the ones that end up requiring nothing.
        """
        models.SlotTemplate.objects.filter(program_type=program_type).delete()
        if name in COORDINATOR_ANSWERS:
            slots = [("conducting", COORDINATOR_ANSWERS[name])]
        elif name in MULTI_SLOT_TEMPLATES:
            slots = MULTI_SLOT_TEMPLATES[name]
        else:
            slots = [("conducting", TRAINING_BY_LABEL.get(training_label))]
        for order, (role, code) in enumerate(slots):
            models.SlotTemplate.objects.create(
                program_type=program_type,
                role=role,
                required_training=models.Training.objects.get(code=code) if code else None,
                sort_order=order,
            )

    def _drop_holidays(self, wanted):
        """The final sheet carries no Holiday group.

        The two festivals the region actually marks — Guru Purnima and Mahashivratri —
        move into Events by name. The rest were calendar decoration and go.
        """
        holiday = models.ProgramCategory.objects.filter(code="HOLIDAY").first()
        if not holiday:
            return
        doomed = models.ProgramType.objects.filter(category=holiday).exclude(name__in=wanted)
        names = sorted(doomed.values_list("name", flat=True))
        programs = models.Program.objects.filter(program_type__in=doomed)
        models.ProgramStageStatus.objects.filter(program__in=programs).delete()
        models.Session.objects.filter(program__in=programs).delete()
        models.TeacherSlot.objects.filter(program__in=programs).delete()
        count = programs.delete()[0]
        doomed.delete()
        if not models.ProgramType.objects.filter(category=holiday).exists():
            models.StageDeadlineRule.objects.filter(program_category=holiday).delete()
            holiday.delete()
        self.say(f"  - Holiday removed: {len(names)} types, {count} rows ({', '.join(names)})")

    # ------------------------------------------------------------------- programs

    def apply_programs(self):
        self.head("Programs")
        delhi_up = models.Region.objects.get(name=DELHI_UP)
        iyc = models.Region.objects.get(name=IYC)

        moved = models.Program.objects.filter(region__isnull=True).update(region=delhi_up)
        self.say(f"  {moved} programs placed in {DELHI_UP}")

        online = models.Centre.objects.get(name="Online")
        online_venue = models.Venue.objects.get(centre=online, name="Online")
        ieo = models.Program.objects.filter(program_type__name="IEO")
        count = ieo.update(centre=online, venue=online_venue)
        self.say(f"  {count} IEO programs moved to the Online centre")

        for type_name, start, centre_name in IYC_PROGRAMS:
            centre = models.Centre.objects.get(name=centre_name) if centre_name else None
            found = models.Program.objects.filter(program_type__name=type_name, start_date=start)
            if not found:
                self.say(self.style.WARNING(f"  ! {type_name} on {start} not found"))
                continue
            found.update(region=iyc, centre=centre, venue=None)
            if centre_name == "Online":
                found.update(venue=online_venue)
            self.say(f"  {type_name} {start} -> {IYC}"
                     f"{f' at {centre_name}' if centre_name else ' (no centre)'}")

        for type_name, date in FESTIVAL_TWINS:
            program_type = models.ProgramType.objects.filter(name=type_name).first()
            if not program_type:
                continue
            day = date_class.fromisoformat(date)
            twin, created = models.Program.objects.get_or_create(
                program_type=program_type, start_date=day, region=iyc,
                defaults={"end_date": day, "status": models.Program.Status.PLANNED,
                          "asaan_status": models.Program.AsaanStatus.NA,
                          "notes": "The mega program at Isha Yoga Center. The centres "
                                   "here hold their own gathering on the same day."},
            )
            if created:
                twin.create_sessions()
                self.say(f"  + {type_name} {date} at {IYC} (alongside the one here)")

        stranded = models.Program.objects.filter(centre__isnull=True, region=delhi_up).exclude(
            program_type__name__in=REGION_WIDE
        )
        for program in stranded:
            self.pending.append(
                f"Which centre runs {program.program_type} on {program.start_date} "
                f"(your sheet leaves its location blank)."
            )
        self.say(f"  {stranded.count()} programs still have no centre")

    # --------------------------------------------------------------------- roster

    def _written_cities(self, sheet):
        """Name -> the city the teacher wrote, from the Ishangas tab and the HY tab."""
        cities = {}
        for name, city, *_ in sheet.iter_rows(min_row=2, max_col=6, values_only=True):
            if name and city:
                cities[str(name).strip().lower()] = str(city).strip()

        hy_path = Path(HY_WORKBOOK)
        if not hy_path.exists():
            self.say(self.style.WARNING(
                f"  ! {HY_WORKBOOK} not found — Hatha Yoga teachers keep the city they have"
            ))
            return cities, 0
        import openpyxl

        hy_sheet = openpyxl.load_workbook(hy_path, data_only=True)[HY_SHEET]
        found = 0
        for name, city, *_ in hy_sheet.iter_rows(min_row=2, max_col=6, values_only=True):
            if name and city:
                cities.setdefault(str(name).strip().lower(), str(city).strip())
                found += 1
        return cities, found

    def apply_roster(self, sheet):
        self.head("Teachers")
        delhi_up = models.Region.objects.get(name=DELHI_UP)
        cities, from_hy_sheet = self._written_cities(sheet)

        centres = {centre.name: centre for centre in models.Centre.objects.all()}
        full_time = unmatched = far = 0
        for teacher in models.Teacher.objects.select_related("person", "home_centre"):
            written = cities.get(teacher.person.full_name.strip().lower())
            if written is None:
                written = teacher.current_city or (
                    teacher.home_centre.name if teacher.home_centre else ""
                )
                unmatched += 1
            city = CITY_RENAMES.get(written, written)
            is_full_time = written.strip().lower() == FULL_TIME_MARKER.lower()

            teacher.commitment = (models.Teacher.Commitment.FULL_TIME if is_full_time
                                  else models.Teacher.Commitment.PART_TIME)
            teacher.current_city = city
            # Every teacher on these sheets is available to this region, wherever they
            # happen to live — several Hatha Yoga teachers travel in from other states.
            teacher.serving_region = delhi_up
            if is_full_time or city in NO_NEARBY_CENTRE:
                teacher.home_centre = None
                far += int(not is_full_time)
            else:
                nearest = CENTRE_MERGES.get(city, city)
                teacher.home_centre = centres.get(nearest, teacher.home_centre)
            teacher.save(update_fields=["commitment", "current_city", "serving_region", "home_centre"])
            full_time += int(is_full_time)

        total = models.Teacher.objects.count()
        self.say(f"  {total} teachers, all serving {DELHI_UP}")
        self.say(f"  {full_time} full time (no fixed centre), {total - full_time} part time")
        self.say(f"  {far} live more than ~100 km from any centre, so hold no home centre")
        self.say(f"  {from_hy_sheet} cities read from the Hatha Yoga tab, "
                 f"{unmatched} found on neither sheet")

        # 'Lucknow' and 'Delhi' each cover several centres, so their home centre is a
        # guess and the coordinator has to settle it.
        vague = sorted(models.Teacher.objects.filter(
            current_city__in=["Lucknow", "Delhi"]
        ).values_list("person__full_name", flat=True))
        if vague:
            self.pending.append(
                "Home centre for the teachers whose city is only 'Lucknow' or 'Delhi' — "
                "both cities have several centres. Guessed as South Lucknow and South "
                "Delhi for now: " + ", ".join(vague) + "."
            )


class _RollBack(Exception):
    """Raised to undo a dry run."""
