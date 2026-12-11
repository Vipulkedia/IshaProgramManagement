"""Yearly targets and progress, and the Ishanga nurturing coordinator's screens.

Stage C of the part-time Ishanga integration (docs/part-time-ishanga/12-integration-plan.md).
Most tests pin "today" to 15 June 2026 so they mean the same thing in any month.
"""

from datetime import date, timedelta

from django.contrib.auth.models import User
from django.urls import reverse
from django.utils import timezone

from core import inviting, models, progress
from core.testing import regional_login
from core.tests_placing import PlacingFixture

TODAY = date(2026, 6, 15)


class ProgressFixture(PlacingFixture):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.online = models.Centre.objects.create(name="Online")
        # These tests were written for a yearly target of 6 (the starting value is now 12).
        models.Setting.put("in-person-target", "6")

    def satsang_on(self, centre, day):
        program = models.Program.objects.create(
            program_type=self.satsang, centre=centre, language=self.hindi,
            region=self.region, start_date=day, end_date=day,
        )
        program.create_slots_from_template()
        return program

    def on(self, teacher, day, centre=None, role="conducting"):
        program = self.satsang_on(centre or self.noida, day)
        slot = program.teacher_slots.filter(role=role).first() or program.teacher_slots.create(
            role=role, is_required=False
        )
        return models.Assignment.objects.create(teacher_slot=slot, teacher=teacher)

    def year(self, teacher):
        return progress.for_teacher(teacher, TODAY)


class CountingTests(ProgressFixture):
    def test_done_and_coming_both_count(self):
        self.on(self.priya, TODAY - timedelta(days=40))
        self.on(self.priya, TODAY + timedelta(days=20))
        year = self.year(self.priya)
        self.assertEqual((year.done, year.coming, year.target), (1, 1, 6))
        self.assertTrue(year.behind)
        self.assertEqual(year.shortfall, 4)

    def test_a_request_waiting_for_an_answer_counts_as_coming(self):
        program = self.satsang_on(self.noida, TODAY + timedelta(days=20))
        inviting.send_invitation(program.teacher_slots.get(role="conducting"), self.priya)
        self.assertEqual(self.year(self.priya).coming, 1)

    def test_a_draft_does_not_count(self):
        program = self.satsang_on(self.noida, TODAY + timedelta(days=60))
        inviting.place(program.teacher_slots.get(role="conducting"), self.priya, ask_now=False)
        self.assertEqual(self.year(self.priya).coming, 0)

    def test_did_not_attend_withdrawn_and_cancelled_do_not_count(self):
        self.on(self.priya, TODAY - timedelta(days=10)).__class__.objects.filter(
            teacher=self.priya
        ).update(did_not_attend=True)
        gone = self.on(self.priya, TODAY - timedelta(days=20))
        gone.withdraw(reason="x", by="teacher")
        cancelled = self.on(self.priya, TODAY - timedelta(days=30))
        models.Program.objects.filter(pk=cancelled.teacher_slot.program_id).update(status="cancelled")
        self.assertEqual(self.year(self.priya).done, 0)

    def test_the_target_year_runs_april_to_march(self):
        self.on(self.priya, date(2026, 3, 20))
        self.on(self.priya, date(2026, 4, 2))
        year = self.year(self.priya)
        self.assertEqual(year.period, (date(2026, 4, 1), date(2027, 3, 31)))
        self.assertEqual(year.done, 1, "20 March is last financial year")

    def test_a_region_may_count_by_calendar_year_or_half_a_financial_year(self):
        models.Setting.put("in-person-period", "year", region=self.region)
        self.assertEqual(self.year(self.priya).period, (date(2026, 1, 1), date(2026, 12, 31)))
        self.assertEqual(self.year(self.priya).months[0].first, date(2026, 1, 1))
        models.Setting.put("in-person-period", "fy-half", region=self.region)
        self.assertEqual(self.year(self.priya).period, (date(2026, 4, 1), date(2026, 9, 30)))

    def test_last_year_does_not_count_this_year(self):
        self.on(self.priya, date(2025, 12, 20))
        year = self.year(self.priya)
        self.assertEqual(year.done, 0)
        self.assertEqual(year.last_volunteered, date(2025, 12, 20))

    def test_meeting_the_target_is_not_behind(self):
        for weeks in range(1, 7):
            self.on(self.priya, TODAY - timedelta(weeks=weeks))
        self.assertFalse(self.year(self.priya).behind)

    def test_a_region_sets_its_own_target_and_period(self):
        models.Setting.put("in-person-target", "3", region=self.region)
        models.Setting.put("in-person-period", "half", region=self.region)
        self.on(self.priya, date(2026, 2, 1))
        self.on(self.priya, date(2026, 7, 5))
        year = self.year(self.priya)
        self.assertEqual(year.target, 3)
        self.assertEqual(year.period, (date(2026, 1, 1), date(2026, 6, 30)))
        self.assertEqual(year.done + year.coming, 1, "July is the next half-year")

    def test_observing_counts_unless_the_region_says_not(self):
        self.on(self.priya, TODAY - timedelta(days=5), role="observing")
        self.assertEqual(self.year(self.priya).done, 1)
        models.Setting.put("count-observing", "no", region=self.region)
        self.assertEqual(self.year(self.priya).done, 0)


class OnlineTests(ProgressFixture):
    def test_a_program_at_the_online_centre_fills_that_months_box(self):
        self.on(self.priya, date(2026, 5, 10), centre=self.online)
        year = self.year(self.priya)
        self.assertEqual(year.months[0].first, date(2026, 4, 1), "the boxes run April to March")
        self.assertTrue(year.months[1].met)
        self.assertFalse(year.months[2].met)
        self.assertEqual(year.done, 0, "online never counts in person")

    def test_march_belongs_to_the_previous_financial_year(self):
        self.on(self.priya, date(2026, 3, 10), centre=self.online)
        self.assertFalse(any(month.met for month in self.year(self.priya).months))

    def test_a_request_still_waiting_does_not_meet_a_month(self):
        program = self.satsang_on(self.online, date(2026, 7, 10))
        inviting.send_invitation(program.teacher_slots.get(role="conducting"), self.priya)
        self.assertFalse(self.year(self.priya).months[6].met)


class ListsTests(ProgressFixture):
    def test_quiet_means_long_gone_and_nothing_coming(self):
        self.on(self.priya, TODAY - timedelta(days=120))
        self.assertTrue(self.year(self.priya).quiet)
        self.on(self.priya, TODAY + timedelta(days=10))
        self.assertFalse(self.year(self.priya).quiet)

    def test_never_volunteered_is_quiet_but_newly_trained_is_not(self):
        self.assertTrue(self.year(self.vikram).quiet)
        self.neha.refresh_from_db()
        models.TeacherTraining.objects.filter(teacher=self.neha).update(trained_on=TODAY - timedelta(days=30))
        self.assertFalse(self.year(self.neha).quiet)

    def test_a_decline_shows_on_pulled_out_lately(self):
        program = self.satsang_on(self.noida, timezone.localdate() + timedelta(days=30))
        invitation = inviting.send_invitation(program.teacher_slots.get(role="conducting"), self.priya)
        inviting.record_response(invitation, False, models.Invitation.Channel.WEB, reason="Exams")
        rows = progress.lists([progress.for_teacher(self.priya)])
        self.assertEqual(rows["pulled"][0].pulled_out[0]["reason"], "Exams")

    def test_full_time_teachers_have_no_targets(self):
        self.vikram.commitment = models.Teacher.Commitment.FULL_TIME
        self.vikram.save()
        self.assertNotIn(self.vikram, progress.tracked())


class RankingTests(ProgressFixture):
    def test_the_furthest_behind_is_suggested_first(self):
        # Vikram has done five this year; Priya none. Both free, neither local to Dwarka.
        for weeks in range(1, 6):
            self.on(self.vikram, timezone.localdate() - timedelta(weeks=weeks), centre=self.gurugram)
        program = self.satsang_on(self.dwarka, timezone.localdate() + timedelta(days=40))
        order = [r["teacher"] for r in inviting.rank_candidates(program.teacher_slots.get(role="conducting"))]
        self.assertLess(order.index(self.priya), order.index(self.vikram))


class ScreenTests(ProgressFixture):
    def nurturer(self):
        person = models.Person.objects.create(full_name="Nita Nurture", email="nita@example.org")
        user = User.objects.create_user("nita", person.email, "pw")
        regional_login(user=user, person=person, role=models.Login.Role.NURTURING)
        return user

    def test_the_nurturing_coordinator_lands_on_behind_with_every_list_a_tab_away(self):
        self.client.force_login(self.nurturer())
        response = self.client.get(reverse("ishangas"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["which"], "behind")
        self.assertEqual(
            [tab[0] for tab in response.context["tabs"]],
            ["behind", "quiet", "new", "pulled", "no_dates", "all"],
        )
        self.assertTrue(response.context["can_nurture"])
        quiet = self.client.get(reverse("ishangas"), {"view": "quiet"})
        self.assertIn(self.vikram, [row.teacher for row in quiet.context["rows"]])

    def test_the_old_nurture_address_still_lands_on_the_right_list(self):
        self.client.force_login(self.nurturer())
        response = self.client.get(reverse("nurture_home"), {"list": "quiet"})
        self.assertRedirects(response, f"{reverse('ishangas')}?view=quiet")

    def test_a_staffing_coordinator_lands_on_everyone_and_cannot_add_notes(self):
        self.client.force_login(self.staff_user)
        response = self.client.get(reverse("ishangas"))
        self.assertEqual(response.context["which"], "all")
        self.assertEqual(len(response.context["rows"]), 4)
        self.assertFalse(response.context["can_nurture"])
        self.assertNotContains(response, "Add a note")

    def test_another_regions_ishangas_are_not_listed(self):
        karnataka = models.Region.objects.get(name="Karnataka")
        person = models.Person.objects.create(full_name="Kar Nurture", email="kar@example.org")
        user = User.objects.create_user("kar", person.email, "pw")
        regional_login(region=karnataka, user=user, person=person, role=models.Login.Role.NURTURING)
        self.client.force_login(user)
        self.assertEqual(self.client.get(reverse("ishangas")).context["rows"], [])

    def test_a_message_by_hand_is_previewed_then_sent_with_each_name(self):
        self.client.force_login(self.nurturer())
        ticked = {"teacher": [self.priya.pk, self.rahul.pk]}
        preview = self.client.post(reverse("hand_message"), ticked)
        self.assertIn("Priya Sharma", preview.context["preview_body"])
        self.assertIn("Isha Delhi/UP program scheduling", preview.context["preview_body"])
        self.client.post(reverse("hand_message"), {**ticked, "step": "send"})
        sent = models.Notification.objects.filter(kind=models.Notification.Kind.BY_HAND)
        self.assertEqual({row.person for row in sent}, {self.priya.person, self.rahul.person})

    def test_making_somebody_inactive_needs_a_note_and_keeps_it(self):
        self.client.force_login(self.nurturer())
        url = reverse("set_active", args=[self.vikram.pk])
        self.client.post(url, {"active": "no"})
        self.vikram.refresh_from_db()
        self.assertTrue(self.vikram.is_active, "no note, no change")
        self.client.post(url, {"active": "no", "note": "Moved abroad"})
        self.vikram.refresh_from_db()
        self.assertFalse(self.vikram.is_active)
        self.assertIn("Moved abroad", self.vikram.care_notes.get().text)

    def test_marking_experienced_ends_newly_trained(self):
        self.client.force_login(self.nurturer())
        self.client.post(reverse("toggle_experienced", args=[self.neha.pk]))
        self.neha.refresh_from_db()
        self.assertFalse(self.neha.is_newly_trained())

    def test_a_staffing_coordinator_cannot_edit_ishanga_records(self):
        self.client.force_login(self.staff_user)
        self.assertEqual(
            self.client.post(reverse("add_note", args=[self.priya.pk]), {"text": "x"}).status_code, 403
        )

    def test_did_not_attend_only_after_the_program_and_it_stops_counting(self):
        coming = self.on(self.priya, timezone.localdate() + timedelta(days=5))
        past = self.on(self.priya, timezone.localdate() - timedelta(days=5))
        self.client.force_login(self.staff_user)
        self.client.post(reverse("toggle_attendance", args=[coming.pk]))
        coming.refresh_from_db()
        self.assertFalse(coming.did_not_attend)
        before = progress.for_teacher(self.priya).done
        self.client.post(reverse("toggle_attendance", args=[past.pk]))
        past.refresh_from_db()
        self.assertTrue(past.did_not_attend)
        self.assertEqual(progress.for_teacher(self.priya).done, before - 1)

    def test_an_ishanga_sees_their_year_and_edits_their_details(self):
        login = models.Login.objects.create(
            user=User.objects.create_user("priya", "priya@example.org", "pw"),
            person=self.priya.person,
            role=models.Login.Role.TEACHER,
        )
        self.client.force_login(login.user)
        self.assertIsNotNone(self.client.get(reverse("my_programs")).context["year"])
        karnataka_centre = models.Centre.objects.create(
            region=models.Region.objects.get(name="Karnataka"), name="Bangalore"
        )
        self.client.post(
            reverse("my_profile"),
            {"phone": "+91 98765 43210", "centre": [self.gurugram.pk, karnataka_centre.pk]},
        )
        self.priya.refresh_from_db()
        self.assertEqual(self.priya.person.whatsapp_number, "+91 98765 43210")
        self.assertEqual(list(self.priya.additional_centres.all()), [self.gurugram], "own region only")

    def test_the_teacher_page_shows_the_year_and_notes(self):
        self.client.force_login(self.nurturer())
        response = self.client.get(reverse("teacher_detail", args=[self.priya.pk]))
        self.assertIsNotNone(response.context["year"])
        self.assertTrue(response.context["can_nurture"])
