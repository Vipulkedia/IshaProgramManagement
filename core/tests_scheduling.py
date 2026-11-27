"""Batch 5 of the October 2026 review: adding programs one at a time or in bulk."""

from datetime import date, timedelta

from django.contrib.auth.models import User
from django.urls import reverse
from django.utils import timezone

from core import models, scheduling
from core.forms import parse_dates
from core.tests_notifications import ChannelFixture
from core.testing import regional_login


class DatePatternTests(ChannelFixture):
    def test_the_nth_weekday_of_a_month(self):
        self.assertEqual(scheduling.nth_weekday(2026, 11, 6, 3), date(2026, 11, 15))
        self.assertEqual(scheduling.nth_weekday(2026, 11, 0, scheduling.LAST), date(2026, 11, 30))

    def test_every_third_sunday_from_april_to_september(self):
        starts = scheduling.start_dates(
            scheduling.MONTHLY, weekday=6, nth=3, first=date(2027, 4, 1), last=date(2027, 9, 30)
        )
        self.assertEqual(len(starts), 6)
        self.assertTrue(all(d.weekday() == 6 and 15 <= d.day <= 21 for d in starts))

    def test_every_saturday(self):
        starts = scheduling.start_dates(
            scheduling.WEEKLY, weekday=5, first=date(2026, 11, 1), last=date(2026, 11, 30)
        )
        self.assertEqual(starts, [date(2026, 11, 7), date(2026, 11, 14), date(2026, 11, 21), date(2026, 11, 28)])

    def test_specific_dates_are_sorted_and_not_repeated(self):
        starts = scheduling.start_dates(
            scheduling.SPECIFIC, specific=[date(2026, 12, 2), date(2026, 11, 1), date(2026, 12, 2)]
        )
        self.assertEqual(starts, [date(2026, 11, 1), date(2026, 12, 2)])

    def test_typed_dates_in_the_usual_shapes(self):
        found, bad = parse_dates("2026-11-15, 22 Nov 2026\n29/11/2026; nonsense")
        self.assertEqual(found, [date(2026, 11, 15), date(2026, 11, 22), date(2026, 11, 29)])
        self.assertEqual(bad, ["nonsense"])


class PreviewAndCreateTests(ChannelFixture):
    def setUp(self):
        self.noida = models.Centre.objects.create(region=self.region, name="Noida")

    def test_a_program_already_there_is_called_a_clash(self):
        rows = scheduling.preview(self.program_type, [self.centre, self.noida], [self.program.start_date])
        dwarka = next(r for r in rows if r.centre == self.centre)
        noida = next(r for r in rows if r.centre == self.noida)
        self.assertEqual(dwarka.clashes, [self.program])
        self.assertTrue(dwarka.duplicate, "same type, same first day")
        self.assertEqual(noida.clashes, [])

    def test_a_cancelled_program_is_no_clash(self):
        models.Program.objects.filter(pk=self.program.pk).update(status="cancelled")
        rows = scheduling.preview(self.program_type, [self.centre], [self.program.start_date])
        self.assertEqual(rows[0].clashes, [])

    def test_each_program_is_set_up_in_full(self):
        models.SlotTemplate.objects.create(
            program_type=self.program_type, role=models.SlotTemplate.Role.CONDUCTING
        )
        start = timezone.localdate() + timedelta(days=90)
        rows = scheduling.preview(self.program_type, [self.noida], [start], duration_days=2)
        program = scheduling.create(self.program_type, rows)[0]
        self.assertEqual((program.start_date, program.end_date), (start, start + timedelta(days=1)))
        self.assertEqual(program.sessions.count(), 2)
        self.assertEqual(program.teacher_slots.count(), 1)
        self.assertTrue(program.stage_statuses.exists())
        self.assertEqual(program.region, self.region)
        self.assertEqual(program.status, models.Program.Status.PLANNED)

    def test_an_online_program_still_belongs_to_a_region(self):
        online = models.Centre.objects.create(name="Online", region=None)
        rows = scheduling.preview(self.program_type, [online], [timezone.localdate() + timedelta(days=9)])
        program = scheduling.create(self.program_type, rows)[0]
        self.assertEqual(program.region, self.region)


class AddScreenTests(ChannelFixture):
    def setUp(self):
        self.noida = models.Centre.objects.create(region=self.region, name="Noida")
        self.admin = User.objects.create_superuser("admin", "a@example.org", "pw")
        self.client.force_login(self.admin)
        self.when = timezone.localdate() + timedelta(days=100)

    def post(self, step, **extra):
        data = {
            "program_type": self.program_type.pk,
            "centres": [self.centre.pk, self.noida.pk],
            "mode": scheduling.SPECIFIC,
            "specific_dates": self.when.isoformat(),
            "step": step,
        }
        data.update(extra)
        return self.client.post(reverse("add_programs"), data)

    def test_checking_the_list_adds_nothing(self):
        before = models.Program.objects.count()
        response = self.post("preview")
        self.assertEqual(len(response.context["rows"]), 2)
        self.assertEqual(models.Program.objects.count(), before)

    def test_adding_makes_only_the_ticked_ones(self):
        response = self.post("add", row=[f"{self.noida.pk}|{self.when.isoformat()}"])
        self.assertRedirects(response, reverse("program_list"))
        added = models.Program.objects.filter(start_date=self.when)
        self.assertEqual([p.centre for p in added], [self.noida])

    def test_a_scheduler_held_to_one_type_is_offered_only_that_type(self):
        other_type = models.ProgramType.objects.create(category=self.category, name="Other")
        person = models.Person.objects.create(full_name="Uma", email="uma@example.org")
        user = User.objects.create_user("uma", person.email, "pw")
        login = regional_login(
            user=user, person=person, role=models.Login.Role.CUSTOM, can_add=True
        )
        login.program_types.add(self.program_type)
        login.centres.add(self.noida)
        self.client.force_login(user)

        response = self.client.get(reverse("add_programs"))
        offered = list(response.context["form"].fields["program_type"].queryset)
        self.assertEqual(offered, [self.program_type])
        self.assertNotIn(other_type, offered)
        centres = list(response.context["form"].fields["centres"].queryset)
        self.assertEqual(centres, [self.noida])

    def test_without_add_rights_there_is_no_add_screen(self):
        person = models.Person.objects.create(full_name="Sita", email="sita@example.org")
        user = User.objects.create_user("sita", person.email, "pw")
        regional_login(user=user, person=person, role=models.Login.Role.STAFFING)
        self.client.force_login(user)
        self.assertEqual(self.client.get(reverse("add_programs")).status_code, 403)
        self.assertFalse(self.client.get(reverse("program_list")).context["can_add"])

    def test_a_monthly_pattern_through_the_screen(self):
        response = self.post(
            "preview",
            mode=scheduling.MONTHLY,
            nth=3,
            weekday=6,
            first=self.when.isoformat(),
            last=(self.when + timedelta(days=95)).isoformat(),
            specific_dates="",
        )
        self.assertGreaterEqual(len(response.context["rows"]), 6)

    def test_a_pattern_with_no_dates_says_so(self):
        response = self.post(
            "preview",
            mode=scheduling.MONTHLY,
            nth=1,
            weekday=6,
            first="2030-06-10",  # a Monday, so no first Sunday falls in the window
            last="2030-06-12",
            specific_dates="",
        )
        self.assertContains(response, "gives no dates")
