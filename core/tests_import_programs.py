"""Loading the region's schedule workbook over the top of every program."""

import shutil
import tempfile
from datetime import date, timedelta
from io import StringIO
from pathlib import Path

import openpyxl
from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from core import models

HEADER = [
    "ID", "Program Type", "Program", "Start Date", "End Date", "Days to start", "Time to start",
    "Location/Center", "Venue", "Ishanga/Sewaka", "ASAAN Status", "Final Program Status",
    "Weblisted", "Event Link", "C Ishanga/HYT", "S Ishanga/HYT", "Reg Capacity(Auto)",
    "Registrations(Auto)", "Attendees(Auto)",
]


def row(category, program, start, location, *, venue="Awaited", staffing="Not Confirmed",
        final="NOT CONFIRMED", weblisted="No", link=None, conducting=None, supporting=None,
        capacity="#NAME?", end=None, event_id=None):
    return [event_id, category, program, start, end or start, None, None, location, venue,
            staffing, None, final, weblisted, link, conducting, supporting, capacity, None, None]


class ImportProgramsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_reference", verbosity=0)
        cls.delhi_up = models.Region.objects.get(name="Delhi/UP")
        cls.iyc = models.Region.objects.get(name="IYC Coimbatore")
        cls.south_delhi = models.Centre.objects.create(region=cls.delhi_up, name="South Delhi")
        cls.aroopa = models.Venue.objects.create(centre=cls.south_delhi, name="SS Aroopa Hall")
        cls.noida = models.Centre.objects.create(region=cls.delhi_up, name="Noida")
        cls.online = models.Centre.objects.create(region=None, name="Online")
        models.Venue.objects.create(centre=cls.online, name="Online")

        category = lambda code: models.ProgramCategory.objects.get(code=code)  # noqa: E731
        training = lambda code: models.Training.objects.get(code=code)  # noqa: E731
        cls.ie_4d = models.ProgramType.objects.create(name="IE 4D", category=category("IE"))
        models.SlotTemplate.objects.create(
            program_type=cls.ie_4d, role="conducting", required_training=training("IE_4D")
        )
        models.SlotTemplate.objects.create(program_type=cls.ie_4d, role="supporting", sort_order=1)
        models.ProgramType.objects.create(name="IEO", category=category("IE"))
        models.ProgramType.objects.create(name="Monthly Satsang", category=category("SADHANA_SUPPORT"))
        models.ProgramType.objects.create(name="Guru Purnima Celebration", category=category("EVENTS"))

        cls.mahima = models.Teacher.objects.create(
            person=models.Person.objects.create(full_name="Mahima Jain")
        )
        cls.old = models.Program.objects.create(
            program_type=cls.ie_4d, centre=cls.noida, start_date=date(2026, 5, 1),
            end_date=date(2026, 5, 4),
        )

    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)

    def load(self, rows, dry_run=False, first="2026-01-01", last="2028-12-31", extra=(), header=HEADER):
        book = openpyxl.Workbook()
        sheet = book.active
        sheet.title = "Master"
        sheet.append(header)
        for line in rows:
            sheet.append(line)
        path = self.folder / "schedule.xlsx"
        book.save(path)
        out = StringIO()
        args = [str(path), "--from", first, "--to", last, *extra] + (["--dry-run"] if dry_run else [])
        call_command("import_programs", *args, stdout=out)
        return out.getvalue()

    def soon(self, days=30):
        return timezone.localdate() + timedelta(days=days)

    def test_the_old_programs_go_and_the_sheet_comes_in(self):
        start = self.soon()
        self.load([
            row("IE", "IE 4D - Hindi", start, "SS - Aroopa Hall", venue="Confirmed",
                staffing="Confirmed & Emailed", final="WEBLISTED", weblisted="Yes",
                link="https://isha.co/ie4days-chattarpur", conducting="Mahima",
                supporting="Newbie Person", capacity=50, end=start + timedelta(days=3),
                event_id=18624),
        ])
        self.assertFalse(models.Program.objects.filter(pk=self.old.pk).exists())
        program = models.Program.objects.get()
        self.assertEqual(program.program_type, self.ie_4d)
        self.assertEqual(program.language.name, "Hindi")
        self.assertEqual((program.centre, program.venue), (self.south_delhi, self.aroopa))
        self.assertEqual(program.status, models.Program.Status.WEBLISTED)
        self.assertEqual(program.foundation_event_id, "18624")
        self.assertEqual(program.expected_participants, 50)
        self.assertEqual(program.sessions.count(), 4)

        # The type's two default seats, filled in order: nobody gets a stray extra seat.
        seats = list(program.teacher_slots.order_by("sort_order"))
        self.assertEqual([s.role for s in seats], ["conducting", "supporting"])
        self.assertEqual(seats[0].assignments.get().teacher, self.mahima)
        newbie = seats[1].assignments.get().teacher
        self.assertEqual(newbie.person.full_name, "Newbie Person")
        self.assertEqual(newbie.serving_region, self.delhi_up)
        self.assertIn("still to come", newbie.notes)

    def test_holidays_go_except_the_festivals_which_get_a_twin(self):
        self.load([
            row("Holiday", "Diwali", date(2026, 11, 8), "Delhi/UP Region"),
            row("Holiday", "Gurupurnima", date(2026, 7, 29), "Delhi/UP Region", venue="NA"),
        ])
        festivals = models.Program.objects.filter(program_type__name="Guru Purnima Celebration")
        self.assertEqual(
            sorted(festivals.values_list("region__name", flat=True)), ["Delhi/UP", "IYC Coimbatore"]
        )
        # Diwali came to nothing; the old IE program is a kind this sheet does not list.
        self.assertEqual(models.Program.objects.exclude(pk=self.old.pk).count(), 2)
        self.assertTrue(models.Program.objects.filter(pk=self.old.pk).exists())

    def test_monthly_satsangs_through_december_count_as_weblisted(self):
        self.load([row("Sadhana Support", "Monthly Satsang", date(2026, 7, 5), "Noida")])
        satsang = models.Program.objects.get(program_type__name="Monthly Satsang")
        self.assertEqual(satsang.status, models.Program.Status.COMPLETED)
        self.assertEqual(satsang.event_link, "https://isha.co/InPerson-Satsang-DelhiUP")

    def test_a_confirmed_program_that_is_never_weblisted_is_completed_once_run(self):
        self.load([
            row("IE", "IEO - English", date(2026, 4, 11), "Delhi/UP Region", venue="Online",
                staffing="NA", final="CONFIRMED", weblisted="NA"),
            row("HY", "IE 4D - English", date(2026, 4, 16), "Noida"),
        ])
        ieo = models.Program.objects.get(program_type__name="IEO")
        self.assertEqual(ieo.centre, self.online)
        self.assertEqual(ieo.status, models.Program.Status.COMPLETED)
        # Never confirmed and never weblisted: left open for a person to close.
        unclosed = models.Program.objects.get(program_type=self.ie_4d)
        self.assertNotIn(unclosed.status, ["completed", "cancelled"])

    def test_names_on_an_unconfirmed_upcoming_program_are_drafts(self):
        self.load([row("IE", "IE 4D - Hindi", self.soon(), "Noida", conducting="Mahima Jain")])
        seat = models.TeacherSlot.objects.get(role="conducting")
        self.assertFalse(seat.assignments.exists())
        self.assertEqual(seat.invitations.get().status, models.Invitation.Status.DRAFT)

    def test_a_duplicate_line_keeps_the_one_further_along(self):
        start = self.soon()
        self.load([
            row("IE", "IE 4D - Hindi", start, "Noida"),
            row("IE", "IE 4D - Hindi", start, "Noida", venue="Confirmed",
                staffing="Confirmed & Emailed", conducting="Mahima Jain"),
        ])
        program = models.Program.objects.get()
        self.assertTrue(program.teacher_slots.filter(assignments__teacher=self.mahima).exists())

    def test_a_dry_run_changes_nothing(self):
        self.load([row("IE", "IE 4D - Hindi", self.soon(), "Noida", conducting="Someone New")],
                  dry_run=True)
        self.assertEqual(list(models.Program.objects.all()), [self.old])
        self.assertFalse(models.Person.objects.filter(full_name="Someone New").exists())

    def test_only_the_sheets_dates_and_kinds_are_replaced(self):
        satsang_type = models.ProgramType.objects.get(name="Monthly Satsang")
        later_satsang = models.Program.objects.create(
            program_type=satsang_type, centre=self.noida,
            start_date=date(2027, 4, 18), end_date=date(2027, 4, 18),
        )
        later_ie = models.Program.objects.create(
            program_type=self.ie_4d, centre=self.noida,
            start_date=date(2027, 4, 22), end_date=date(2027, 4, 25),
        )
        self.load(
            [row("IE", "IE 4D - Hindi", date(2027, 4, 8), "Noida"),
             row("IE", "IE 4D - Hindi", date(2028, 5, 1), "Noida")],  # after --to
            first="2027-04-01", last="2028-03-31",
        )
        # The earlier year is outside the dates; the satsang is a kind the sheet omits.
        self.assertTrue(models.Program.objects.filter(pk=self.old.pk).exists())
        self.assertTrue(models.Program.objects.filter(pk=later_satsang.pk).exists())
        # The IE inside the dates is the sheet's to replace.
        self.assertFalse(models.Program.objects.filter(pk=later_ie.pk).exists())
        loaded = models.Program.objects.filter(program_type=self.ie_4d, start_date__gte=date(2027, 4, 1))
        self.assertEqual(list(loaded.values_list("start_date", flat=True)), [date(2027, 4, 8)])

    def test_other_regions_programs_are_never_replaced(self):
        punjab = models.Region.objects.create(name="Punjab")
        ludhiana = models.Centre.objects.create(region=punjab, name="Ludhiana")
        theirs = models.Program.objects.create(
            program_type=self.ie_4d, centre=ludhiana,
            start_date=date(2027, 4, 22), end_date=date(2027, 4, 25),
        )
        # Isha Yoga Center's own IE is not this sheet's to replace either; only what the
        # sheet itself puts there (a festival's twin, a training) is.
        iyc_own = models.Program.objects.create(
            program_type=self.ie_4d, region=self.iyc,
            start_date=date(2027, 4, 22), end_date=date(2027, 4, 25),
        )
        rows = [row("IE", "IE 4D - Hindi", date(2027, 4, 8), "Noida"),
                row("Holiday", "Gurupurnima", date(2027, 7, 18), "Delhi/UP Region")]
        self.load(rows, first="2027-04-01", last="2028-03-31")
        self.load(rows, first="2027-04-01", last="2028-03-31")

        self.assertTrue(models.Program.objects.filter(pk=theirs.pk).exists())
        self.assertTrue(models.Program.objects.filter(pk=iyc_own.pk).exists())
        # Loading twice replaces the twin rather than adding a second one.
        twins = models.Program.objects.filter(program_type__name="Guru Purnima Celebration", region=self.iyc)
        self.assertEqual(twins.count(), 1)

    def test_a_category_can_be_left_out(self):
        self.load(
            [row("HY", "", date(2027, 4, 7), "Noida"),
             row("IE", "IE 4D - English", date(2027, 4, 8), "")],
            first="2027-04-01", last="2028-03-31", extra=["--skip-category", "HY"],
        )
        program = models.Program.objects.get(start_date=date(2027, 4, 8))
        self.assertIsNone(program.centre, "a row with no centre yet still comes in")
        self.assertEqual(program.region, self.delhi_up)

    def test_a_language_column_is_read_when_the_sheet_has_one(self):
        header = HEADER[:3] + ["Language"] + HEADER[3:]
        line = row("IE", "IE 4D", date(2027, 4, 8), "Noida")
        line = line[:3] + ["English"] + line[3:]
        self.load([line], first="2027-04-01", last="2028-03-31", header=header)
        program = models.Program.objects.get(start_date=date(2027, 4, 8))
        self.assertEqual(program.language.name, "English")
        self.assertEqual(program.centre, self.noida)

    def test_rows_with_no_location_can_be_left_out_but_not_the_festivals(self):
        self.load(
            [row("IE", "IE 4D - English", date(2027, 4, 8), ""),
             row("IE", "IE 4D - Hindi", date(2027, 4, 8), "Noida"),
             row("Holiday", "Guru Purnima", date(2027, 7, 18), "")],
            first="2027-04-01", last="2028-03-31", extra=["--skip-no-location"],
        )
        ie = models.Program.objects.filter(program_type=self.ie_4d, start_date__gte=date(2027, 4, 1))
        self.assertEqual([p.centre for p in ie], [self.noida])
        self.assertEqual(models.Program.objects.filter(program_type__name="Guru Purnima Celebration").count(), 2)
