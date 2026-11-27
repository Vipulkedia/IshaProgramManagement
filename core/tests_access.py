"""Who may sign in, what each login sees, and signing in by link.

The rule that matters most here is the one nobody notices until it breaks: a centre
representative must only ever see their own centre's programs, and a teacher only their
own. Those are tested from the outside, through the pages, because that is where a
mistake would leak.
"""

import re
from datetime import timedelta

from django.contrib.auth.models import User
from django.core import mail
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from core import access, models, telegram_bot
from core.admin import LoginForm
from core.testing import regional_login


@override_settings(
    TELEGRAM_BOT_TOKEN="",
    TELEGRAM_BOT_USERNAME="",
    TELEGRAM_WEBHOOK_SECRET="",
    SITE_BASE_URL="https://programs.example.org",
)
class AccessFixture(TestCase):
    """Two centres, a Satsang and an IE program at each, and one teacher on one of them."""

    @classmethod
    def setUpTestData(cls):
        call_command("seed_reference", verbosity=0)
        cls.region = models.Region.objects.get(name="Delhi/UP")
        cls.noida = models.Centre.objects.create(region=cls.region, name="Noida")
        cls.lucknow = models.Centre.objects.create(region=cls.region, name="Lucknow")
        cls.hindi = models.Language.objects.get(name="Hindi")
        cls.iec = models.Training.objects.get(code="IEC")
        cls.ie = models.ProgramType.objects.create(
            category=models.ProgramCategory.objects.get(code="IE"), name="IEW"
        )
        cls.satsang = models.ProgramType.objects.create(
            category=models.ProgramCategory.objects.get(code="SADHANA_SUPPORT"),
            name="Monthly Satsang",
        )
        soon = timezone.localdate() + timedelta(days=30)
        cls.noida_ie = cls.make_program(cls.ie, cls.noida, soon)
        cls.noida_satsang = cls.make_program(cls.satsang, cls.noida, soon)
        cls.lucknow_ie = cls.make_program(cls.ie, cls.lucknow, soon)
        cls.lucknow_satsang = cls.make_program(cls.satsang, cls.lucknow, soon)

        person = models.Person.objects.create(
            full_name="Anita Sharma", email="anita@example.org", whatsapp_number="+911"
        )
        cls.teacher = models.Teacher.objects.create(person=person)
        models.TeacherTraining.objects.create(teacher=cls.teacher, training=cls.iec)
        cls.teacher.languages.add(cls.hindi)
        slot = cls.noida_ie.teacher_slots.create(
            role=models.TeacherSlot.Role.CONDUCTING, required_training=cls.iec
        )
        models.Assignment.objects.create(teacher_slot=slot, teacher=cls.teacher)

        partner = models.Person.objects.create(
            full_name="Bhavesh Rao", whatsapp_number="+912"
        )
        cls.partner = models.Teacher.objects.create(person=partner)
        partner_slot = cls.noida_ie.teacher_slots.create(
            role=models.TeacherSlot.Role.SUPPORTING, sort_order=1
        )
        models.Assignment.objects.create(teacher_slot=partner_slot, teacher=cls.partner)

    @classmethod
    def make_program(cls, program_type, centre, start):
        return models.Program.objects.create(
            program_type=program_type,
            centre=centre,
            language=cls.hindi,
            start_date=start,
            end_date=start,
        )

    def make_login(self, name, role, **extra):
        person = models.Person.objects.create(
            full_name=name, email=f"{name.split()[0].lower()}@example.org"
        )
        user = User.objects.create_user(name.split()[0].lower(), person.email, "pw")
        return regional_login(user=user, person=person, role=role, **extra)

    def sign_in(self, login):
        self.client.force_login(login.user)

    def visible(self, login):
        return set(access.programs_for(login.user))


class WhoSeesWhatTests(AccessFixture):
    def test_an_admin_sees_every_program(self):
        admin = self.make_login("Asha Admin", models.Login.Role.ADMIN)
        self.assertEqual(len(self.visible(admin)), 4)

    def test_a_centre_representative_sees_only_their_own_centre(self):
        rep = self.make_login("Ravi Rep", models.Login.Role.CENTRE_REP)
        models.CentreCoordinator.objects.create(person=rep.person, centre=self.noida)
        self.assertEqual(self.visible(rep), {self.noida_ie, self.noida_satsang})

    def test_a_centre_representative_cannot_open_another_centres_program(self):
        rep = self.make_login("Ravi Rep", models.Login.Role.CENTRE_REP)
        models.CentreCoordinator.objects.create(person=rep.person, centre=self.noida)
        self.sign_in(rep)
        response = self.client.get(reverse("program_detail", args=[self.lucknow_ie.pk]))
        self.assertEqual(response.status_code, 404, "as if it did not exist")
        response = self.client.get(reverse("program_detail", args=[self.noida_ie.pk]))
        self.assertEqual(response.status_code, 200)

    def test_a_centre_representative_has_no_staffing_screen(self):
        rep = self.make_login("Ravi Rep", models.Login.Role.CENTRE_REP)
        models.CentreCoordinator.objects.create(person=rep.person, centre=self.noida)
        self.sign_in(rep)
        self.assertEqual(self.client.get(reverse("staffing")).status_code, 403)
        self.assertEqual(self.client.get(reverse("teacher_list")).status_code, 403)

    def test_a_staffing_coordinator_is_held_to_the_types_they_are_given(self):
        staffer = self.make_login("Sita Staff", models.Login.Role.STAFFING)
        staffer.program_types.add(self.satsang)
        self.assertEqual(self.visible(staffer), {self.noida_satsang, self.lucknow_satsang})

    def test_a_staffing_coordinator_with_no_types_or_centres_ticked_sees_their_whole_region(self):
        staffer = self.make_login("Sita Staff", models.Login.Role.STAFFING)
        self.assertEqual(len(self.visible(staffer)), 4)

    def test_a_staffing_coordinator_cannot_invite_outside_their_programs(self):
        staffer = self.make_login("Sita Staff", models.Login.Role.STAFFING)
        staffer.program_types.add(self.satsang)
        slot = self.lucknow_ie.teacher_slots.create(role=models.TeacherSlot.Role.CONDUCTING)
        self.sign_in(staffer)
        response = self.client.post(
            reverse("invite", args=[slot.pk]), {"teacher": self.teacher.pk}
        )
        self.assertEqual(response.status_code, 404)
        self.assertFalse(models.Invitation.objects.exists())

    def test_a_staffing_coordinator_cannot_mark_milestones(self):
        staffer = self.make_login("Sita Staff", models.Login.Role.STAFFING)
        stage = models.create_stage_statuses(self.noida_ie)[0]
        self.sign_in(staffer)
        response = self.client.post(reverse("toggle_stage", args=[stage.pk]))
        self.assertEqual(response.status_code, 403)

    def test_a_custom_login_does_exactly_what_was_ticked(self):
        """The region's own example: a Sadhana Support scheduler, and nothing else."""
        scheduler = self.make_login(
            "Uma Scheduler", models.Login.Role.CUSTOM, can_add=True, can_edit=True
        )
        scheduler.program_types.add(self.satsang)
        user = scheduler.user
        self.assertTrue(access.can(user, access.STAFF, self.noida_satsang))
        self.assertFalse(access.can(user, access.STAFF, self.noida_ie))
        self.assertFalse(access.can(user, access.DELETE, self.noida_satsang))
        new_ie = models.Program(program_type=self.ie, centre=self.noida)
        self.assertFalse(access.can(user, access.ADD, new_ie), "cannot add other types")

    def test_a_view_only_custom_login_cannot_staff(self):
        viewer = self.make_login("Vik Viewer", models.Login.Role.CUSTOM)
        self.assertTrue(access.can(viewer.user, access.VIEW, self.noida_ie))
        self.assertFalse(access.can(viewer.user, access.STAFF, self.noida_ie))

    def test_only_an_admin_reads_the_message_log(self):
        staffer = self.make_login("Sita Staff", models.Login.Role.STAFFING)
        self.sign_in(staffer)
        self.assertEqual(self.client.get(reverse("notification_log")).status_code, 403)

    def test_a_signed_in_user_with_no_role_sees_nothing(self):
        user = User.objects.create_user("nobody", "n@example.org", "pw")
        self.client.force_login(user)
        self.assertEqual(self.client.get(reverse("dashboard")).status_code, 403)
        self.assertEqual(set(access.programs_for(user)), set())

    def test_a_superuser_with_no_login_row_is_still_an_admin(self):
        """Somebody who just ran createsuperuser must not be locked out."""
        user = User.objects.create_superuser("root", "r@example.org", "pw")
        self.assertEqual(len(set(access.programs_for(user))), 4)

    def test_only_admins_reach_the_back_office(self):
        staffer = self.make_login("Sita Staff", models.Login.Role.STAFFING)
        staffer.user.refresh_from_db()
        self.assertFalse(staffer.user.is_staff)
        staffer.role = models.Login.Role.ADMIN
        staffer.save()
        staffer.user.refresh_from_db()
        self.assertTrue(staffer.user.is_staff and staffer.user.is_superuser)


class TeacherPageTests(AccessFixture):
    def setUp(self):
        user = User.objects.create_user("anita", "anita@example.org", "pw")
        self.login = models.Login.objects.create(
            user=user, person=self.teacher.person, role=models.Login.Role.TEACHER
        )
        self.client.force_login(user)

    def test_a_teacher_lands_on_their_own_page(self):
        response = self.client.get(reverse("dashboard"))
        self.assertRedirects(response, reverse("my_programs"))

    def test_a_teacher_sees_their_program_and_who_else_is_on_it(self):
        response = self.client.get(reverse("my_programs"))
        self.assertContains(response, "IEW")
        self.assertContains(response, "Bhavesh Rao")
        self.assertContains(response, "+912")

    def test_a_teacher_sees_only_their_own_programs(self):
        self.assertEqual(set(access.programs_for(self.login.user)), {self.noida_ie})

    def test_a_teacher_cannot_open_the_coordinator_pages(self):
        for name, args in [
            ("program_list", []),
            ("staffing", []),
            ("program_detail", [self.noida_ie.pk]),
        ]:
            response = self.client.get(reverse(name, args=args))
            self.assertRedirects(response, reverse("my_programs"), msg_prefix=name)

    def test_a_cancelled_program_drops_off_the_teachers_page(self):
        self.noida_ie.status = models.Program.Status.CANCELLED
        self.noida_ie.save()
        response = self.client.get(reverse("my_programs"))
        self.assertEqual(response.context["upcoming"], [])


class SignInLinkTests(AccessFixture):
    def link_from_last_email(self):
        match = re.search(r"https://programs\.example\.org(/sign-in/[^/\s]+/[^/\s]+/)", mail.outbox[-1].body)
        self.assertIsNotNone(match, mail.outbox[-1].body)
        return match.group(1)

    def test_a_teacher_on_the_roster_gets_a_link_and_a_login(self):
        response = self.client.post(reverse("request_sign_in"), {"email": "ANITA@example.org"})
        self.assertEqual(response.status_code, 200)
        login = models.Login.objects.get(person=self.teacher.person)
        self.assertEqual(login.role, models.Login.Role.TEACHER)
        self.assertEqual(mail.outbox[-1].to, ["anita@example.org"])

    def test_opening_the_link_asks_and_pressing_signs_in(self):
        self.client.post(reverse("request_sign_in"), {"email": "anita@example.org"})
        path = self.link_from_last_email()

        preview = self.client.get(path)
        self.assertContains(preview, "Sign me in")
        self.assertNotIn("_auth_user_id", self.client.session, "a preview must not sign in")

        response = self.client.post(path)
        self.assertRedirects(response, reverse("dashboard"), fetch_redirect_response=False)
        self.assertIn("_auth_user_id", self.client.session)

    def test_a_link_works_only_once(self):
        self.client.post(reverse("request_sign_in"), {"email": "anita@example.org"})
        path = self.link_from_last_email()
        self.client.post(path)
        self.client.logout()
        response = self.client.get(path)
        self.assertContains(response, "already been used")

    def test_an_unknown_address_gets_the_same_reply_and_nothing_is_sent(self):
        response = self.client.post(reverse("request_sign_in"), {"email": "who@example.org"})
        self.assertContains(response, "If that address is on our list")
        self.assertEqual(mail.outbox, [])

    def test_a_coordinator_with_no_login_is_not_given_one(self):
        """Only teachers are made a login on the spot. Everyone else's comes from an admin."""
        models.Person.objects.create(full_name="Volunteer", email="vol@example.org")
        self.client.post(reverse("request_sign_in"), {"email": "vol@example.org"})
        self.assertEqual(mail.outbox, [])
        self.assertFalse(models.Login.objects.exists())

    def test_the_message_log_never_holds_the_link(self):
        self.client.post(reverse("request_sign_in"), {"email": "anita@example.org"})
        row = models.Notification.objects.get(kind=models.Notification.Kind.SIGN_IN)
        self.assertNotIn("/sign-in/", row.body)
        self.assertIn("/sign-in/", mail.outbox[-1].body)

    def test_the_bot_hands_a_connected_teacher_a_sign_in_button(self):
        account = models.ChatAccount.objects.create(
            person=self.teacher.person, provider=models.ChatAccount.Provider.TELEGRAM
        )
        account.complete_link("777")
        replies = telegram_bot.handle_message({"chat": {"id": 777}, "text": "/signin"})
        text, actions = replies[0]
        self.assertEqual(actions[0].label, "Sign in")
        self.assertIn("/sign-in/", actions[0].url)


class LoginFormTests(AccessFixture):
    def test_a_login_is_made_from_a_person_in_one_step(self):
        person = models.Person.objects.create(full_name="Sita Staff", email="Sita@Example.org")
        form = LoginForm(
            data={"person": person.pk, "role": models.Login.Role.STAFFING, "regions": [self.region.pk]}
        )
        self.assertTrue(form.is_valid(), form.errors)
        login = form.save()
        self.assertEqual(login.user.username, "sita@example.org")
        self.assertFalse(login.user.has_usable_password(), "they sign in by link")

    def test_a_centre_representative_needs_a_centre_first(self):
        person = models.Person.objects.create(full_name="Ravi Rep", email="ravi@example.org")
        form = LoginForm(data={"person": person.pk, "role": models.Login.Role.CENTRE_REP})
        self.assertFalse(form.is_valid())
        self.assertIn("centre representative first", str(form.errors))

    def test_a_teacher_login_must_be_for_somebody_on_the_roster(self):
        person = models.Person.objects.create(full_name="Not a teacher", email="x@example.org")
        form = LoginForm(data={"person": person.pk, "role": models.Login.Role.TEACHER})
        self.assertFalse(form.is_valid())
