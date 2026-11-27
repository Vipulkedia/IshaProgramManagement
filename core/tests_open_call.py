"""Batch 7 of the October 2026 review: the Sadhana Support open call."""

from datetime import date, timedelta
from unittest import mock

from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from core import dates, models, notify, open_call, scheduling, signin, telegram_bot
from core.testing import regional_login


@override_settings(TELEGRAM_BOT_TOKEN="", SITE_BASE_URL="https://programs.example.org")
class OpenCallFixture(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_reference", verbosity=0)
        cls.region = models.Region.objects.get(name="Delhi/UP")
        cls.noida = models.Centre.objects.create(region=cls.region, name="Noida")
        cls.hindi = models.Language.objects.get(name="Hindi")
        cls.sps = models.Training.objects.get(code="SPS")
        cls.support = models.ProgramType.objects.create(
            category=models.ProgramCategory.objects.get(code="SADHANA_SUPPORT"), name="Sadhana Support"
        )
        models.SlotTemplate.objects.create(
            program_type=cls.support, role=models.SlotTemplate.Role.CONDUCTING, required_training=cls.sps
        )
        cls.ie = models.ProgramType.objects.create(
            category=models.ProgramCategory.objects.get(code="IE"), name="IEW"
        )
        cls.asha = cls.make_teacher("Asha", "SPS")
        cls.bina = cls.make_teacher("Bina", "SATSANG")
        cls.senior = cls.make_teacher("Senior", "IE_7D")
        staffer = models.Person.objects.create(full_name="Sita", email="sita@example.org")
        regional_login(
            user=User.objects.create_user("sita", staffer.email, "pw"),
            person=staffer,
            role=models.Login.Role.STAFFING,
        )
        cls.staffer = staffer

    @classmethod
    def make_teacher(cls, name, code):
        person = models.Person.objects.create(full_name=name, email=f"{name.lower()}@example.org")
        teacher = models.Teacher.objects.create(person=person)
        models.TeacherTraining.objects.create(teacher=teacher, training=models.Training.objects.get(code=code))
        teacher.languages.add(cls.hindi)
        return teacher

    def add(self, days_away=20, program_type=None):
        start = timezone.localdate() + timedelta(days=days_away)
        rows = scheduling.preview(program_type or self.support, [self.noida], [start])
        program = scheduling.create(program_type or self.support, rows, language=self.hindi)[0]
        return program


class AudienceAndListTests(OpenCallFixture):
    def test_the_call_goes_to_sps_and_satsang_ishangas_only(self):
        self.assertEqual(set(open_call.audience()), {self.asha, self.bina})

    def test_the_audience_is_a_setting(self):
        models.Setting.put("open-call-rungs", "SPS,SATSANG,IE_7D")
        self.assertIn(self.senior, open_call.audience())

    def test_each_ishanga_gets_the_programs_they_could_take(self):
        self.add(20)
        self.add(40)
        self.add(200)  # beyond three months
        self.assertEqual(open_call.announce("monthly"), 2)
        row = models.Notification.objects.filter(
            kind=models.Notification.Kind.OPEN_CALL, person=self.asha.person
        ).get()
        self.assertEqual(row.body.count("• "), 2)

    def test_the_monthly_list_goes_once_a_month(self):
        self.add(20)
        first = date(2026, 11, 1)
        self.assertEqual(open_call.announce_monthly(first), 2)
        self.assertEqual(open_call.announce_monthly(first), 0, "already sent this month")
        self.assertEqual(open_call.announce_monthly(date(2026, 11, 2)), 0, "only on the 1st")

    def test_other_categories_are_not_on_the_call(self):
        self.add(20, program_type=self.ie)
        self.assertEqual(open_call.programs_for(self.asha), [])

    def test_adding_sadhana_support_programs_sends_the_list(self):
        client = self.client
        client.force_login(User.objects.create_superuser("admin", "a@example.org", "pw"))
        when = timezone.localdate() + timedelta(days=30)
        response = client.post(reverse("add_programs"), {
            "program_type": self.support.pk, "centres": [self.noida.pk], "mode": "specific",
            "specific_dates": when.isoformat(), "step": "add",
            "row": [f"{self.noida.pk}|{when.isoformat()}"],
        }, follow=True)
        self.assertContains(response, "open call has gone to 2")


class ClaimTests(OpenCallFixture):
    def test_first_to_pick_gets_it(self):
        program = self.add()
        taken, _ = open_call.claim(self.asha, program)
        self.assertTrue(taken)
        assignment = models.Assignment.objects.get(teacher=self.asha)
        self.assertTrue(assignment.picked_by_teacher)

        taken, sentence = open_call.claim(self.bina, program)
        self.assertFalse(taken)
        self.assertIn("has just been taken", sentence)

    def test_staffing_is_told_by_email(self):
        program = self.add()
        open_call.claim(self.asha, program)
        told = models.Notification.objects.get(kind=models.Notification.Kind.PICKED)
        self.assertEqual((told.person, told.send_by), (self.staffer, "email"))
        self.assertIn("Asha", told.body)

    def test_a_program_needing_two_stays_open_until_both_are_taken(self):
        program = self.add()
        program.teacher_slots.create(role=models.TeacherSlot.Role.SUPPORTING, required_training=self.sps, sort_order=1)
        self.assertTrue(open_call.claim(self.asha, program)[0])
        self.assertIn(program, open_call.programs_for(self.bina))
        self.assertTrue(open_call.claim(self.bina, program)[0])
        program.refresh_from_db()
        self.assertEqual(program.status, models.Program.Status.STAFFED)

    def test_the_same_teacher_cannot_take_two_places_on_one_program(self):
        program = self.add()
        program.teacher_slots.create(role=models.TeacherSlot.Role.SUPPORTING, required_training=self.sps, sort_order=1)
        open_call.claim(self.asha, program)
        taken, sentence = open_call.claim(self.asha, program)
        self.assertFalse(taken)
        self.assertIn("already on this program", sentence)

    def test_someone_away_on_those_days_cannot_take_it(self):
        program = self.add()
        dates.add_range(self.asha, dates.AWAY, program.start_date, program.end_date)
        self.assertFalse(open_call.claim(self.asha, program)[0])

    def test_senior_ishangas_are_not_on_the_call(self):
        program = self.add()
        taken, sentence = open_call.claim(self.senior, program)
        self.assertFalse(taken)
        self.assertIn("SPS and Satsang", sentence)

    def test_a_coordinator_taking_someone_off_opens_the_date_again(self):
        program = self.add()
        open_call.claim(self.asha, program)
        assignment = models.Assignment.objects.get(teacher=self.asha)
        self.client.force_login(User.objects.get(username="sita"))
        self.client.post(reverse("take_off", args=[assignment.pk]))
        assignment.refresh_from_db()
        self.assertIsNotNone(assignment.withdrawn_at)
        self.assertIn(program, open_call.programs_for(self.bina))


class ScreenAndBotTests(OpenCallFixture):
    def sign_in(self, teacher):
        login = signin.login_for_person(teacher.person)
        self.client.force_login(login.user)

    def test_the_page_marks_open_taken_and_yours(self):
        mine, theirs, free = self.add(10), self.add(20), self.add(30)
        open_call.claim(self.asha, mine)
        open_call.claim(self.bina, theirs)
        self.sign_in(self.asha)
        states = {row["program"].pk: row["state"] for row in self.client.get(reverse("my_open_call")).context["rows"]}
        self.assertEqual(states, {mine.pk: "yours", theirs.pk: "taken", free.pk: "open"})

    def test_taking_it_from_the_page(self):
        program = self.add()
        self.sign_in(self.bina)
        response = self.client.post(reverse("my_open_call"), {"program": program.pk}, follow=True)
        self.assertContains(response, "It is yours")

    def test_taking_it_from_telegram(self):
        program = self.add()
        account = models.ChatAccount.objects.create(person=self.asha.person, provider="telegram")
        account.complete_link("888")
        alert, reply = telegram_bot.handle_callback(
            {"data": f"oc:take:{program.pk}", "message": {"chat": {"id": 888}}}
        )
        self.assertIn("It is yours", alert)
        self.assertIsNone(reply, "the message and its other buttons are left alone")

    def test_the_message_carries_a_sign_in_link_and_a_button_per_date(self):
        self.add(10)
        self.add(20)
        actions = notify.open_call_actions(self.asha.person)
        self.assertIn("/sign-in/", actions[0].url)
        self.assertIn("next=/my/open-call/", actions[0].url)
        self.assertEqual(len([a for a in actions if a.callback.startswith("oc:take:")]), 2)

    def test_the_sign_in_link_lands_on_the_open_call(self):
        login = signin.login_for_person(self.asha.person)
        url = signin.link_for(login.user, "/my/open-call/").replace("https://programs.example.org", "")
        response = self.client.post(url)
        self.assertRedirects(response, reverse("my_open_call"), fetch_redirect_response=False)

    def test_the_sign_in_link_will_not_send_anyone_elsewhere(self):
        login = signin.login_for_person(self.asha.person)
        url = signin.link_for(login.user, "https://evil.example.com/").replace("https://programs.example.org", "")
        response = self.client.post(url)
        self.assertRedirects(response, reverse("dashboard"), fetch_redirect_response=False)

    def test_a_long_answer_stays_on_screen_in_telegram(self):
        program = self.add()
        account = models.ChatAccount.objects.create(person=self.asha.person, provider="telegram")
        account.complete_link("889")
        update = {"callback_query": {"id": "cb1", "data": f"oc:take:{program.pk}", "message": {"chat": {"id": 889}, "message_id": 5}}}
        with mock.patch("core.telegram_bot.telegram.answer_callback_query") as answer, \
             mock.patch("core.telegram_bot.telegram.edit_message_text") as edited:
            telegram_bot.handle_update(update)
        self.assertTrue(answer.call_args.kwargs["show_alert"])
        edited.assert_not_called()
