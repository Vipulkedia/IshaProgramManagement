"""Many regions: who sees which region, each region's own settings, time and sign-off.

Stage A of the part-time Ishanga integration (docs/part-time-ishanga/12-integration-plan.md).
The rules under test:

- Admin is the only role that covers every region. Every other role is held to its
  regions, and a regional login with none sees nothing.
- A region can set its own value for any setting; one it has not set follows the shared
  value.
- A region's reminders go out at 8 am in its own time zone, and its messages are signed
  in its own name.
"""

from datetime import date, timedelta
from zoneinfo import ZoneInfo

from django.contrib.auth.models import User
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from core import access, models, notify, wording
from core.admin import LoginForm
from core.forms import SettingsForm
from core.testing import regional_login
from core.tests_access import AccessFixture


class TwoRegionFixture(AccessFixture):
    """The Delhi/UP fixture, plus one program in Karnataka."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.karnataka = models.Region.objects.get(name="Karnataka")
        cls.bangalore = models.Centre.objects.create(region=cls.karnataka, name="Bangalore")
        cls.bangalore_satsang = cls.make_program(
            cls.satsang, cls.bangalore, timezone.localdate() + timedelta(days=30)
        )

    def login(self, name, role, *regions, **extra):
        person = models.Person.objects.create(
            full_name=name, email=f"{name.split()[0].lower()}@example.org"
        )
        user = User.objects.create_user(name.split()[0].lower(), person.email, "pw")
        login = models.Login.objects.create(user=user, person=person, role=role, **extra)
        login.regions.set(regions)
        return login


class RegionsLoadedTests(TwoRegionFixture):
    def test_all_23_regions_are_there_with_our_own_names_kept(self):
        names = set(models.Region.objects.values_list("name", flat=True))
        self.assertEqual(len(names), 23)
        self.assertIn("Delhi/UP", names)
        self.assertIn("IYC Coimbatore", names)
        self.assertNotIn("Delhi and UP", names)

    def test_overseas_regions_have_their_own_time_zone(self):
        self.assertEqual(models.Region.objects.get(name="Nepal").timezone, "Asia/Kathmandu")
        self.assertEqual(models.Region.objects.get(name="Europe").kind, models.Region.Kind.OVERSEAS)

    def test_the_programs_languages_are_there(self):
        self.assertTrue(models.Language.objects.filter(name="Tamil").exists())


class WhoSeesWhichRegionTests(TwoRegionFixture):
    def test_an_admin_sees_every_region(self):
        admin = self.login("Asha Admin", models.Login.Role.ADMIN)
        self.assertIn(self.bangalore_satsang, access.programs_for(admin.user))
        self.assertEqual(len(access.programs_for(admin.user)), 5)

    def test_a_staffing_coordinator_sees_only_their_region(self):
        staffer = self.login("Sita Staff", models.Login.Role.STAFFING, self.region)
        seen = set(access.programs_for(staffer.user))
        self.assertEqual(len(seen), 4)
        self.assertNotIn(self.bangalore_satsang, seen)

    def test_a_coordinator_for_two_regions_sees_both(self):
        staffer = self.login("Sita Staff", models.Login.Role.STAFFING, self.region, self.karnataka)
        self.assertEqual(len(access.programs_for(staffer.user)), 5)

    def test_a_regional_login_with_no_region_sees_nothing(self):
        staffer = self.login("Sita Staff", models.Login.Role.STAFFING)
        self.assertEqual(len(access.programs_for(staffer.user)), 0)

    def test_another_regions_program_is_a_404(self):
        staffer = self.login("Sita Staff", models.Login.Role.STAFFING, self.region)
        self.client.force_login(staffer.user)
        response = self.client.get(reverse("program_detail", args=[self.bangalore_satsang.pk]))
        self.assertEqual(response.status_code, 404)

    def test_a_centre_representatives_region_is_their_centres(self):
        rep = self.login("Ravi Rep", models.Login.Role.CENTRE_REP)
        models.CentreCoordinator.objects.create(person=rep.person, centre=self.bangalore)
        self.assertEqual(rep.region_ids(), {self.karnataka.pk})
        self.assertEqual(set(access.programs_for(rep.user)), {self.bangalore_satsang})

    def test_the_nurturing_coordinator_looks_after_people_and_places_nobody(self):
        carer = self.login("Nita Nurture", models.Login.Role.NURTURING, self.karnataka)
        self.assertEqual(carer.abilities, {access.VIEW, access.NURTURE})
        self.assertEqual(set(access.programs_for(carer.user)), {self.bangalore_satsang})

    def test_teachers_are_listed_by_the_region_they_serve(self):
        far = models.Teacher.objects.create(
            person=models.Person.objects.create(full_name="Far Away"), serving_region=self.karnataka
        )
        here = models.Teacher.objects.create(
            person=models.Person.objects.create(full_name="Close By"), serving_region=self.region
        )
        staffer = self.login("Sita Staff", models.Login.Role.STAFFING, self.region)
        seen = set(access.teachers_for(staffer.user))
        self.assertIn(here, seen)
        self.assertIn(self.teacher, seen, "no region recorded: shown to every region")
        self.assertNotIn(far, seen)

    def test_another_regions_teacher_page_is_a_404(self):
        far = models.Teacher.objects.create(
            person=models.Person.objects.create(full_name="Far Away"), serving_region=self.karnataka
        )
        staffer = self.login("Sita Staff", models.Login.Role.STAFFING, self.region)
        self.client.force_login(staffer.user)
        self.assertEqual(self.client.get(reverse("teacher_detail", args=[far.pk])).status_code, 404)

    @override_settings(TELEGRAM_BOT_TOKEN="123456:test-token", TELEGRAM_BOT_USERNAME="test_bot")
    def test_no_telegram_link_for_another_regions_teacher(self):
        # A connection link signs its holder in as the teacher, so a coordinator must
        # never be handed one for somebody outside their region.
        far = models.Teacher.objects.create(
            person=models.Person.objects.create(full_name="Far Away"), serving_region=self.karnataka
        )
        staffer = self.login("Sita Staff", models.Login.Role.STAFFING, self.region)
        self.client.force_login(staffer.user)
        response = self.client.post(reverse("connect_telegram", args=[far.pk]))
        self.assertEqual(response.status_code, 404)
        self.assertFalse(far.person.chat_accounts.exists())

    def test_another_regions_teacher_cannot_be_invited(self):
        far = models.Teacher.objects.create(
            person=models.Person.objects.create(full_name="Far Away"), serving_region=self.karnataka
        )
        slot = models.TeacherSlot.objects.create(program=self.noida_ie, role="conducting")
        staffer = self.login("Sita Staff", models.Login.Role.STAFFING, self.region)
        self.client.force_login(staffer.user)
        response = self.client.post(reverse("invite", args=[slot.pk]), {"teacher": far.pk})
        self.assertEqual(response.status_code, 404)
        self.assertFalse(models.Invitation.objects.filter(teacher=far).exists())

    def test_the_program_list_can_be_narrowed_to_one_region(self):
        staffer = self.login("Sita Staff", models.Login.Role.STAFFING, self.region, self.karnataka)
        self.client.force_login(staffer.user)
        response = self.client.get(reverse("program_list"), {"region": self.karnataka.pk})
        self.assertEqual(response.context["total"], 1)

    def test_the_masthead_names_the_viewers_region(self):
        staffer = self.login("Sita Staff", models.Login.Role.STAFFING, self.karnataka)
        self.client.force_login(staffer.user)
        self.assertEqual(self.client.get(reverse("dashboard")).context["region_name"], "Karnataka")


class LoginFormRegionTests(TwoRegionFixture):
    def form(self, role, **data):
        person = models.Person.objects.create(full_name="Sita Staff", email="sita@example.org")
        return LoginForm(data={"person": person.pk, "role": role, **data})

    def test_a_staffing_login_must_have_a_region(self):
        form = self.form(models.Login.Role.STAFFING)
        self.assertFalse(form.is_valid())
        self.assertIn("at least one region", str(form.errors))

    def test_a_nurturing_login_must_have_a_region(self):
        self.assertFalse(self.form(models.Login.Role.NURTURING).is_valid())
        self.assertTrue(
            self.form(models.Login.Role.NURTURING, regions=[self.region.pk]).is_valid()
        )

    def test_an_admin_needs_no_region(self):
        form = self.form(models.Login.Role.ADMIN)
        self.assertTrue(form.is_valid(), form.errors)

    def test_ticked_centres_must_be_inside_the_ticked_regions(self):
        form = self.form(
            models.Login.Role.STAFFING, regions=[self.region.pk], centres=[self.bangalore.pk]
        )
        self.assertFalse(form.is_valid())
        self.assertIn("Bangalore", str(form.errors))


class RegionSettingTests(TwoRegionFixture):
    def test_a_region_that_set_nothing_follows_the_shared_value(self):
        models.Setting.put("invitation-response-days", "7")
        self.assertEqual(models.Setting.get_int("invitation-response-days", region=self.karnataka), 7)

    def test_a_regions_own_value_wins_for_it_alone(self):
        models.Setting.put("invitation-response-days", "7")
        models.Setting.put("invitation-response-days", "10", region=self.karnataka)
        self.assertEqual(models.Setting.get_int("invitation-response-days", region=self.karnataka), 10)
        self.assertEqual(models.Setting.get_int("invitation-response-days", region=self.region), 7)
        self.assertEqual(models.Setting.get_int("invitation-response-days"), 7)

    def screen_data(self, **changes):
        data = {
            "program_reminders_on": "on",
            "program_reminder_days": "28, 14, 7, 3, 1",
            "invitation_nudge_days": "3, 6",
            "invitation_response_days": "7",
            "invitation_min_lead_days": "2",
            "stage_alert_lead_days": "7",
            "venue_reminder_within_days": "60",
            "venue_reminder_every_days": "7",
            "venue_reminder_urgent_every_days": "2",
            "venue_reminder_urgent_within_days": "14",
            "brief_lead_days": "7",
            "draft_or_ask_days": "14",
            "no_reply_alert_days": "5",
            "emergency_window_days": "7",
            "in_person_target": "6",
            "in_person_period": "year",
            "online_target_per_month": "1",
            "count_observing": "on",
        }
        data.update(changes)
        return data

    def test_saving_for_a_region_stores_only_what_differs(self):
        SettingsForm(data=self.screen_data()).is_valid()
        shared = SettingsForm(data=self.screen_data())
        self.assertTrue(shared.is_valid(), shared.errors)
        shared.save()

        own = SettingsForm(data=self.screen_data(invitation_response_days="10"))
        self.assertTrue(own.is_valid(), own.errors)
        self.assertEqual(own.save(self.karnataka), 1)
        self.assertEqual(
            dict(models.RegionSetting.objects.values_list("key", "value")),
            {"invitation-response-days": "10"},
        )

        back = SettingsForm(data=self.screen_data())
        self.assertTrue(back.is_valid())
        back.save(self.karnataka)
        self.assertFalse(models.RegionSetting.objects.exists(), "back to following the shared value")

    def test_the_screen_saves_for_the_picked_region(self):
        admin = User.objects.create_superuser("admin", "a@example.org", "pw")
        self.client.force_login(admin)
        url = reverse("settings_page") + f"?region={self.karnataka.pk}"
        self.client.post(url, self.screen_data(invitation_response_days="12"))
        self.assertEqual(models.Setting.get("invitation-response-days", region=self.karnataka), "12")
        self.assertNotEqual(models.Setting.get("invitation-response-days"), "12")

    def test_an_invitation_runs_to_its_regions_own_expiry(self):
        models.Setting.put("invitation-response-days", "3", region=self.karnataka)
        slot = self.bangalore_satsang.teacher_slots.create(role=models.TeacherSlot.Role.CONDUCTING)
        from core import inviting

        invitation = inviting.send_invitation(slot, self.teacher)
        self.assertEqual((invitation.deadline_at - invitation.sent_at).days, 3)

    def test_program_reminders_follow_each_regions_days(self):
        today = timezone.localdate()
        models.Setting.put("program-reminder-days", "30")
        models.Setting.put("program-reminder-days", "5", region=self.karnataka)
        models.Program.objects.filter(pk=self.bangalore_satsang.pk).update(
            start_date=today + timedelta(days=5), end_date=today + timedelta(days=5)
        )
        rep = models.Person.objects.create(full_name="Bangalore Rep", email="b@example.org")
        models.CentreCoordinator.objects.create(person=rep, centre=self.bangalore)
        notify.queue_program_reminders(today)
        programs = set(models.Notification.objects.values_list("program_id", flat=True))
        self.assertIn(self.bangalore_satsang.pk, programs, "Karnataka reminds 5 days out")
        self.assertEqual(
            models.Notification.objects.filter(program=self.bangalore_satsang).count(), 1
        )


class TimeAndSignOffTests(TwoRegionFixture):
    def test_reminders_go_at_8am_in_the_regions_own_time_zone(self):
        nepal = models.Region.objects.get(name="Nepal")
        moment = notify.at_local_hour(date(2027, 1, 10), region=nepal)
        local = moment.astimezone(ZoneInfo("Asia/Kathmandu"))
        self.assertEqual((local.hour, local.minute), (8, 0))

    def test_an_unknown_time_zone_falls_back_to_the_servers(self):
        odd = models.Region(name="Odd", timezone="Not/AZone")
        moment = notify.at_local_hour(date(2027, 1, 10), region=odd)
        self.assertEqual(timezone.localtime(moment).hour, 8)

    def test_a_programs_messages_are_signed_in_its_regions_name(self):
        context = wording.context_for(self.bangalore_satsang, self.teacher.person, starts_in="in 7 days")
        body = wording.compose("program_reminder", context)[wording.EMAIL][1]
        self.assertTrue(body.endswith("Isha Karnataka program scheduling"), body)

    def test_delhi_messages_are_signed_as_they_always_were(self):
        context = wording.context_for(self.noida_satsang, self.teacher.person, starts_in="in 7 days")
        body = wording.compose("program_reminder", context)[wording.EMAIL][1]
        self.assertTrue(body.endswith("Isha Delhi/UP program scheduling"), body)

    def test_a_template_may_use_the_sign_off_and_region_words(self):
        self.assertEqual(wording.unknown_words("program_reminder", "{team} {region}"), [])

    def test_a_stage_owner_for_another_region_is_not_told(self):
        stage = models.ProcessStage.objects.get(code="venue_confirmation")
        category = self.satsang.category
        here = models.Person.objects.create(full_name="Delhi Owner", email="d@example.org")
        there = models.Person.objects.create(full_name="Karnataka Owner", email="k@example.org")
        everywhere = models.Person.objects.create(full_name="Every Owner", email="e@example.org")
        models.StageOwner.objects.create(
            program_category=category, process_stage=stage, person=here, region=self.region
        )
        models.StageOwner.objects.create(
            program_category=category, process_stage=stage, person=there, region=self.karnataka
        )
        models.StageOwner.objects.create(program_category=category, process_stage=stage, person=everywhere)
        status = models.ProgramStageStatus.objects.create(
            program=self.bangalore_satsang, process_stage=stage, due_date=timezone.localdate()
        )
        self.assertEqual(set(notify.stage_audience(status)), {there, everywhere})


class AddProgramsRegionTests(TwoRegionFixture):
    def setUp(self):
        self.online = models.Centre.objects.create(name="Online")

    def post(self, user, **data):
        self.client.force_login(user)
        payload = {
            "program_type": self.satsang.pk,
            "mode": "specific",
            "specific_dates": (timezone.localdate() + timedelta(days=40)).isoformat(),
            "step": "add",
            **data,
        }
        first = self.client.post(reverse("add_programs"), payload)
        rows = first.context["rows"] if first.context and "rows" in first.context else []
        payload["row"] = [row.key for row in rows or []]
        return self.client.post(reverse("add_programs"), payload)

    def test_an_online_program_takes_the_region_chosen(self):
        admin = User.objects.create_superuser("admin", "a@example.org", "pw")
        self.post(admin, region=self.karnataka.pk, centres=[self.online.pk])
        program = models.Program.objects.get(centre=self.online)
        self.assertEqual(program.region, self.karnataka)

    def test_a_centre_outside_the_chosen_region_is_refused(self):
        admin = User.objects.create_superuser("admin", "a@example.org", "pw")
        before = models.Program.objects.count()
        self.post(admin, region=self.karnataka.pk, centres=[self.noida.pk])
        self.assertEqual(models.Program.objects.count(), before)

    def test_someone_with_one_region_is_not_asked(self):
        custom = self.login(
            "Uma Scheduler", models.Login.Role.CUSTOM, self.karnataka, can_add=True, can_edit=True
        )
        self.post(custom.user, centres=[self.online.pk])
        self.assertEqual(models.Program.objects.get(centre=self.online).region, self.karnataka)


class RegionalLoginHelperTests(TwoRegionFixture):
    def test_the_test_helper_gives_delhi_by_default(self):
        person = models.Person.objects.create(full_name="Help", email="h@example.org")
        user = User.objects.create_user("help", person.email, "pw")
        login = regional_login(user=user, person=person, role=models.Login.Role.STAFFING)
        self.assertEqual(login.region_ids(), {self.region.pk})
