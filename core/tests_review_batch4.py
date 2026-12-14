"""Review fixes, Batch 4: screens people can follow (docs/review-fixes-dec-2026.md).

- Each role lands on its own first page after signing in.
- A centre rep sees the halls still missing first.
- Sending and taking a seat ask "are you sure?" first.
- One word for saying no: "I can't".
- No computer commands on coordinator pages.
- Every setting has a plain help line; the go-live ones are marked.
- The message log is in the admin menu and explains failed / nobody to send to.
- The Today page stacks on a phone; wide plan pages say a laptop works best.
- The nurturing page starts with what to do.
"""

from django.urls import reverse

from core import forms, models
from core.tests_access import AccessFixture

Role = models.Login.Role


class FirstPageTests(AccessFixture):
    def lands_on(self, role, **extra):
        login = self.make_login(f"{role.title()} Person", role, **extra)
        self.sign_in(login)
        return self.client.get(reverse("home"))["Location"]

    def test_each_role_has_its_own_first_page(self):
        self.assertEqual(self.lands_on(Role.STAFFING), reverse("staffing"))
        self.assertEqual(self.lands_on(Role.PT_SCHEDULING), reverse("staffing"))
        self.assertEqual(self.lands_on(Role.NURTURING), reverse("ishangas"))
        self.assertEqual(self.lands_on(Role.ADMIN), reverse("dashboard"))
        self.assertEqual(self.lands_on(Role.CENTRE_REP), reverse("dashboard"))

    def test_a_teacher_lands_on_their_calendar(self):
        user = self.make_login("Tara Teacher", Role.ADMIN).user  # a user to hang the teacher login on
        models.Login.objects.filter(user=user).update(role=Role.TEACHER, person=self.teacher.person)
        self.client.force_login(user)
        self.assertEqual(self.client.get(reverse("home"))["Location"], reverse("my_calendar"))

    def test_signing_in_goes_to_the_first_page(self):
        from django.conf import settings

        self.assertEqual(settings.LOGIN_REDIRECT_URL, "home")

    def test_the_403_page_offers_a_way_back(self):
        self.sign_in(self.make_login("Ravi Rep", Role.CENTRE_REP))
        page = self.client.get(reverse("settings_page")).content.decode()
        self.assertIn("Take me to my page", page)


class CentreRepTests(AccessFixture):
    def test_the_rep_sees_the_halls_first(self):
        rep = self.make_login("Ravi Rep", Role.CENTRE_REP)
        models.CentreCoordinator.objects.create(person=rep.person, centre=self.noida)
        self.sign_in(rep)
        page = self.client.get(reverse("dashboard")).content.decode()
        self.assertIn("Halls for your centre", page)
        self.assertLess(page.index("Halls for your centre"), page.index("<table") if "<table" in page else len(page))

    def test_a_coordinator_does_not_get_the_rep_header(self):
        self.sign_in(self.make_login("Sita Staffing", Role.ADMIN))
        self.assertNotIn("Halls for your centre", self.client.get(reverse("dashboard")).content.decode())


class ConfirmAndWordsTests(AccessFixture):
    def test_every_page_has_the_are_you_sure_script(self):
        self.sign_in(self.make_login("Asha Admin", Role.ADMIN))
        self.assertIn("data-confirm", self.client.get(reverse("dashboard")).content.decode())

    def test_every_send_button_asks_first(self):
        from pathlib import Path

        from django.conf import settings

        folder = Path(settings.BASE_DIR) / "templates"
        for name in ["pt_plan.html", "pt_month.html", "plan_quarter.html", "plan_send.html", "_send_invite.html"]:
            with self.subTest(name):
                self.assertIn("data-confirm=", (folder / name).read_text(encoding="utf-8"))

    def test_the_teacher_says_i_cant(self):
        user = self.make_login("Tara Teacher", Role.ADMIN).user
        models.Login.objects.filter(user=user).update(role=Role.TEACHER, person=self.teacher.person)
        self.client.force_login(user)
        page = self.client.get(reverse("my_calendar")).content.decode()
        self.assertIn("I can", page)
        self.assertNotIn(">Pull out<", page)
        mine = self.client.get(reverse("my_programs")).content.decode()
        self.assertNotIn("Withdraw<", mine)


class PlainPagesTests(AccessFixture):
    def test_no_computer_commands_on_the_today_page(self):
        self.sign_in(self.make_login("Sita Staffing", Role.STAFFING))
        page = self.client.get(reverse("staffing")).content.decode()
        self.assertNotIn("manage.py", page)

    def test_every_setting_has_a_help_line(self):
        form = forms.SettingsForm()
        bare = [name for name, field in form.fields.items() if not field.help_text and name != "in_person_period"]
        self.assertEqual(bare, [])
        marked = [name for name, field in form.fields.items() if "Check before go-live" in str(field.help_text)]
        self.assertIn("program_reminders_on", marked)
        self.assertIn("brief_auto_on", marked)

    def test_the_message_log_is_in_the_admin_menu_and_explains_itself(self):
        self.sign_in(self.make_login("Asha Admin", Role.ADMIN))
        page = self.client.get(reverse("notification_log")).content.decode()
        self.assertIn(f'href="{reverse("notification_log")}" class="active"', page)
        self.assertIn("Nobody to send to</strong> means", page)

    def test_wide_plan_pages_say_a_laptop_works_best(self):
        self.sign_in(self.make_login("Asha Admin", Role.ADMIN))
        page = self.client.get(reverse("plan_centres")).content.decode()
        self.assertIn("laptop-note", page)


class NurturingTests(AccessFixture):
    def test_the_page_starts_with_the_to_do_list(self):
        self.sign_in(self.make_login("Nina Nurture", Role.NURTURING))
        page = self.client.get(reverse("ishangas")).content.decode()
        self.assertIn("To do", page)
        self.assertLess(page.index("To do"), page.index("The numbers"))

    def test_staffing_reads_without_the_to_do_list(self):
        self.sign_in(self.make_login("Sita Staffing", Role.STAFFING))
        page = self.client.get(reverse("ishangas")).content.decode()
        self.assertNotIn("<h2>To do</h2>", page)
