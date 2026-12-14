"""The teacher's calendar page (13 Dec 2026): what each teacher sees, and saying no.

Fixture (from :class:`ChannelFixture`): an IEW at Dwarka in 40 days, one Conducting
seat needing IE Completion, and two part-time Hindi teachers living at Dwarka.
"""

from datetime import timedelta

from django.contrib.auth.models import User
from django.urls import reverse
from django.utils import timezone

from core import inviting, models, teacher_calendar
from core.tests_notifications import ChannelFixture


class CalendarFixture(ChannelFixture):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.kanpur = models.Centre.objects.create(region=cls.region, name="Kanpur")
        cls.far = cls.program_at(cls.kanpur, 45)
        cls.ie4d = models.Training.objects.get(code="IE_4D")
        cls.too_high = cls.program_at(cls.centre, 50, training=cls.ie4d)

    @classmethod
    def program_at(cls, centre, in_days, training=None):
        start = timezone.localdate() + timedelta(days=in_days)
        program = models.Program.objects.create(
            program_type=cls.program_type, centre=centre, language=cls.hindi, start_date=start, end_date=start
        )
        models.TeacherSlot.objects.create(
            program=program, role=models.TeacherSlot.Role.CONDUCTING, required_training=training or cls.ie
        )
        return program

    def sign_in(self, teacher):
        user = User.objects.create_user(teacher.person.full_name.split()[0].lower(), "", "pw")
        models.Login.objects.create(user=user, person=teacher.person, role=models.Login.Role.TEACHER)
        self.client.force_login(user)

    def shown(self, teacher):
        return {row.program: row.state for row in teacher_calendar.programs_for(teacher)}


class WhoSeesWhatTests(CalendarFixture):
    def test_a_part_timer_sees_their_own_area_and_what_they_are_trained_for(self):
        self.assertEqual(set(self.shown(self.teacher)), {self.program})

    def test_a_centre_nearby_is_in_their_area(self):
        self.centre.nearby.add(self.kanpur)
        self.assertEqual(set(self.shown(self.teacher)), {self.program, self.far})

    def test_a_full_timer_sees_the_whole_region(self):
        self.teacher.commitment = models.Teacher.Commitment.FULL_TIME
        self.teacher.home_centre = None
        self.teacher.serving_region = self.region
        self.teacher.save()
        self.assertEqual(set(self.shown(self.teacher)), {self.program, self.far})

    def test_a_full_timer_does_not_see_the_part_time_plans_programs(self):
        from core.autoplan import rules

        satsang = models.ProgramType.objects.create(category=self.category, name=rules.get(f"pt-type-{rules.SATSANG}"))
        models.Program.objects.filter(pk=self.far.pk).update(program_type=satsang)
        self.teacher.commitment = models.Teacher.Commitment.FULL_TIME
        self.teacher.serving_region = self.region
        self.teacher.save()
        self.assertEqual(set(self.shown(self.teacher)), {self.program})
        inviting.send_invitation(self.far.teacher_slots.get(), self.teacher)
        self.assertIn(self.far, self.shown(self.teacher), "unless they are asked or on it")

    def test_a_program_they_are_on_is_shown_wherever_it_is(self):
        slot = self.far.teacher_slots.get()
        invitation = inviting.send_invitation(slot, self.teacher)
        self.assertEqual(self.shown(self.teacher)[self.far], teacher_calendar.ASKED)
        invitation.accept()
        self.assertEqual(self.shown(self.teacher)[self.far], teacher_calendar.ON)

    def test_a_program_somebody_else_has_is_shown_as_staffed(self):
        inviting.send_invitation(self.slot, self.other).accept()
        self.assertEqual(self.shown(self.teacher)[self.program], teacher_calendar.FULL)

    def test_a_draft_is_not_shown_to_them_as_asked(self):
        inviting.place(self.slot, self.teacher)
        self.assertEqual(self.shown(self.teacher)[self.program], teacher_calendar.OPEN)

    def test_without_a_home_centre_a_part_timer_is_told(self):
        self.teacher.home_centre = None
        self.teacher.save()
        self.sign_in(self.teacher)
        response = self.client.get(reverse("my_calendar"))
        self.assertContains(response, "home centre is not set")


class PageTests(CalendarFixture):
    def setUp(self):
        self.sign_in(self.teacher)

    def test_a_teacher_lands_on_their_calendar(self):
        self.assertRedirects(self.client.get(reverse("dashboard")), reverse("my_calendar"))
        self.assertRedirects(self.client.get(reverse("my_dates")), reverse("my_calendar"))

    def test_the_month_shows_days_of_note_and_their_programs(self):
        month = self.program.start_date.strftime("%Y-%m")
        models.CalendarDay.objects.create(
            source=models.CalendarDay.Source.INDIA, uid="x", name="Republic Day",
            start=self.program.start_date, end=self.program.start_date,
        )
        response = self.client.get(reverse("my_calendar"), {"month": month})
        self.assertContains(response, "Republic Day")
        self.assertContains(response, "I can't do this one")
        self.assertContains(response, "state-open")

    def test_saying_i_cant_do_one_and_taking_it_back(self):
        inviting.place(self.slot, self.teacher)
        self.client.post(reverse("my_calendar"), {"action": "opt_out", "program": self.program.pk, "reason": "Exams"})
        made = models.ProgramOptOut.objects.get(teacher=self.teacher)
        self.assertEqual((made.program, made.reason), (self.program, "Exams"))
        self.assertFalse(self.slot.invitations.exists(), "their draft comes off")
        self.assertTrue(self.program.staffing_events.filter(kind=models.StaffingEvent.Kind.OPTED_OUT).exists())
        self.client.post(reverse("my_calendar"), {"action": "undo_opt_out", "program": self.program.pk})
        self.assertFalse(models.ProgramOptOut.objects.exists())

    def test_a_reason_is_needed_and_a_program_they_are_on_is_a_pull_out(self):
        response = self.client.post(
            reverse("my_calendar"), {"action": "opt_out", "program": self.program.pk, "reason": " "}, follow=True
        )
        self.assertContains(response, "Please say why")
        assignment = inviting.send_invitation(self.slot, self.teacher).accept()
        response = self.client.post(
            reverse("my_calendar"),
            {"action": "opt_out", "program": self.program.pk, "reason": "Ill", "month": self.program.start_date.strftime("%Y-%m")},
            follow=True,
        )
        self.assertContains(response, "on it to come off it")
        self.assertFalse(models.ProgramOptOut.objects.exists())
        self.assertContains(response, reverse("pull_out", args=[assignment.pk]))

    def test_marking_days_away_with_a_reason(self):
        start = timezone.localdate() + timedelta(days=5)
        self.client.post(
            reverse("my_calendar"),
            {"action": "add_away", "start": start.isoformat(), "end": (start + timedelta(days=2)).isoformat(),
             "reason": "other", "reason_other": "Wedding", "comment": "Back on Monday"},
        )
        row = self.teacher.blackouts.get()
        self.assertEqual((row.day_count, row.reason_text, row.note), (3, "Wedding", "Back on Monday"))
        response = self.client.post(
            reverse("my_calendar"), {"action": "add_away", "start": start.isoformat(), "reason": "other"}, follow=True
        )
        self.assertContains(response, "what the other reason is")

    def test_pulling_out_needs_the_tick(self):
        assignment = inviting.send_invitation(self.slot, self.teacher).accept()
        url = reverse("pull_out", args=[assignment.pk])
        self.client.post(url, {"reason": "Ill"})
        assignment.refresh_from_db()
        self.assertIsNone(assignment.withdrawn_at)
        self.client.post(url, {"reason": "Ill", "confirm": "on"})
        assignment.refresh_from_db()
        self.assertIsNotNone(assignment.withdrawn_at)

    def test_a_coordinator_has_no_calendar(self):
        user = User.objects.create_superuser("admin", "a@example.org", "pw")
        self.client.force_login(user)
        self.assertRedirects(self.client.get(reverse("my_calendar")), reverse("dashboard"))
