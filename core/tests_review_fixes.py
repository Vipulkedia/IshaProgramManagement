"""The holes an independent review found in the October 2026 work, each pinned shut.

Kept together so the reason for each rule is in one place: every test here is a
scenario that once went wrong.
"""

from datetime import date, timedelta

from django.contrib.auth.models import User
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from core import dates, inviting, models, notify, open_call, telegram_bot, views
from core.tests_notifications import FAKE_TELEGRAM, ChannelFixture
from core.tests_open_call import OpenCallFixture
from core.testing import regional_login


class ChatSignInTests(ChannelFixture):
    """A Telegram chat can be tied to a person by a coordinator passing on a link, so it
    must never be enough to sign in as anyone above a teacher."""

    def make_admin_who_teaches(self):
        user = User.objects.create_user("boss", self.teacher.person.email, "pw")
        return models.Login.objects.create(user=user, person=self.teacher.person, role=models.Login.Role.ADMIN)

    def test_the_bot_will_not_sign_in_an_admin(self):
        self.make_admin_who_teaches()
        account = self.link_telegram(self.teacher.person, "700")
        text, actions = telegram_bot.handle_message({"chat": {"id": 700}, "text": "/signin"})[0]
        self.assertEqual(actions, [])
        self.assertIn("comes by email", text)
        self.assertTrue(account.is_linked)

    @override_settings(**FAKE_TELEGRAM)
    def test_an_admins_emailed_link_never_goes_by_telegram(self):
        self.make_admin_who_teaches()
        self.link_telegram(self.teacher.person, "701")
        self.client.post(reverse("request_sign_in"), {"email": self.teacher.person.email})
        row = models.Notification.objects.get(kind=models.Notification.Kind.SIGN_IN)
        self.assertEqual(row.send_by, "email")

    @override_settings(**FAKE_TELEGRAM)
    def test_the_connect_link_is_not_shown_when_it_can_be_emailed(self):
        staffer = models.Person.objects.create(full_name="Sita", email="sita@example.org")
        user = User.objects.create_user("sita", staffer.email, "pw")
        regional_login(user=user, person=staffer, role=models.Login.Role.STAFFING)
        self.client.force_login(user)
        response = self.client.post(reverse("connect_telegram", args=[self.teacher.pk]), follow=True)
        self.assertNotContains(response, "start=")
        self.assertContains(response, "emailed to them")


class CalendarWindowTests(ChannelFixture):
    def test_saving_the_calendar_keeps_days_beyond_it(self):
        today = timezone.localdate()
        far = views.calendar_end(today) + timedelta(days=30)
        dates.add_range(self.teacher, dates.AWAY, far, far + timedelta(days=4))
        soon = today + timedelta(days=3)
        dates.replace_window(self.teacher, dates.AWAY, {soon}, views.calendar_end(today))
        self.assertEqual(dates.marked_days(self.teacher, dates.AWAY), {soon} | set(dates.days_in(far, far + timedelta(days=4))))

    def test_the_calendar_ends_on_the_last_day_of_its_sixth_month(self):
        self.assertEqual(views.calendar_end(date(2026, 10, 1)), date(2027, 3, 31))
        self.assertEqual(views.calendar_end(date(2026, 7, 15)), date(2026, 12, 31))


class CoordinatorMatchingTests(ChannelFixture):
    def test_a_namesake_is_never_merged(self):
        from core import editing

        other = models.Person.objects.create(full_name="Anita Verma")
        person = editing.person_for_coordinator("Anita Verma", "9123456789")
        self.assertNotEqual(person, other)
        other.refresh_from_db()
        self.assertEqual(other.whatsapp_number, "", "the namesake's record is untouched")

    def test_a_third_coordinator_survives_the_form(self):
        from core import editing

        people = [models.Person.objects.create(full_name=f"C{n}", whatsapp_number=f"+9190000000{n}") for n in range(3)]
        for person in people:
            models.ProgramCoordinator.objects.create(program=self.program, person=person)
        editing.set_coordinators(self.program, [("C0", "+919000000000"), ("New", "9888877777")])
        names = set(self.program.coordinators.values_list("person__full_name", flat=True))
        self.assertEqual(names, {"C0", "New", "C2"})


class SettledProgramTests(ChannelFixture):
    def test_no_invitation_on_a_cancelled_program(self):
        models.Program.objects.filter(pk=self.program.pk).update(status="cancelled")
        self.slot.refresh_from_db()
        with self.assertRaisesMessage(ValueError, "cancelled"):
            inviting.send_invitation(self.slot, self.teacher)

    def test_milestones_of_a_completed_program_are_closed(self):
        models.create_stage_statuses(self.program)
        models.Program.objects.filter(pk=self.program.pk).update(status="completed")
        stage = self.program.stage_statuses.first()
        self.client.force_login(User.objects.create_superuser("admin", "a@example.org", "pw"))
        self.client.post(reverse("toggle_stage", args=[stage.pk]))
        before = stage.status
        stage.refresh_from_db()
        self.assertEqual(stage.status, before)


class ScopedTeacherPageTests(ChannelFixture):
    def test_a_coordinator_sees_only_programs_in_their_reach(self):
        elsewhere = models.Centre.objects.create(region=self.region, name="Lucknow")
        theirs = models.Program.objects.create(
            program_type=self.program_type, centre=elsewhere,
            start_date=self.program.start_date + timedelta(days=5),
            end_date=self.program.start_date + timedelta(days=5),
        )
        models.Assignment.objects.create(
            teacher_slot=theirs.teacher_slots.create(role="conducting"), teacher=self.teacher
        )
        models.Assignment.objects.create(teacher_slot=self.slot, teacher=self.teacher)
        staffer = models.Person.objects.create(full_name="Sita", email="sita@example.org")
        user = User.objects.create_user("sita", staffer.email, "pw")
        login = regional_login(user=user, person=staffer, role=models.Login.Role.STAFFING)
        login.centres.add(self.centre)
        self.client.force_login(user)
        response = self.client.get(reverse("teacher_detail", args=[self.teacher.pk]))
        shown = [a.teacher_slot.program for a in response.context["upcoming"]]
        self.assertEqual(shown, [self.program])


class OpenCallLinkTests(OpenCallFixture):
    def test_the_email_points_at_the_page_and_only_chat_signs_in(self):
        self.add(10)
        open_call.announce("monthly")
        row = models.Notification.objects.filter(kind=models.Notification.Kind.OPEN_CALL).first()
        message_for = notify.render_for(row)
        email_urls = [a.url for a in message_for("email").actions]
        chat_urls = [a.url for a in message_for("telegram").actions if a.url]
        self.assertTrue(all("/sign-in/" not in url for url in email_urls))
        self.assertTrue(any(url.endswith("/my/open-call/") for url in email_urls))
        self.assertTrue(any("/sign-in/" in url for url in chat_urls))

    def test_a_slot_filled_while_waiting_is_not_offered(self):
        program = self.add()
        slot = program.teacher_slots.first()
        models.Assignment.objects.create(teacher_slot=slot, teacher=self.asha)
        self.assertFalse(open_call.is_still_open(slot))
        taken, sentence = open_call.claim(self.bina, program)
        self.assertFalse(taken)
        self.assertIn("just been taken", sentence)
