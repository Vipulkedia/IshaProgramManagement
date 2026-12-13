"""Placing Ishangas: draft, send, accept — and what happens when somebody can't come.

Stage B of the part-time Ishanga integration (docs/part-time-ishanga/12-integration-plan.md).
The rules under test, in the region's words:

- The team places Ishangas. Far enough ahead, a placement is a **draft** the Ishanga
  cannot see until somebody presses Send; inside two weeks, or once the program has
  been sent, placing somebody asks them at once.
- A newly trained Ishanga may not conduct or monitor. Somebody with no training date is
  not treated as newly trained.
- A day marked away is soft: it can be overridden, with a reason.
- A Satsang Ishanga on a Monthly Satsang also gives the setup day before.
- Declining needs a reason. Pulling out within a week is an emergency. Staffing — not
  the centre representative — is told.
- A centre representative sees confirmed people only.
"""

from datetime import timedelta

from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from core import inviting, lifecycle, models, monitoring, notify
from core.testing import regional_login


@override_settings(
    TELEGRAM_BOT_TOKEN="",
    TELEGRAM_BOT_USERNAME="",
    TELEGRAM_WEBHOOK_SECRET="",
    SITE_BASE_URL="https://programs.example.org",
)
class PlacingFixture(TestCase):
    """A Monthly Satsang at Noida, 40 days out, and four Hindi-speaking Ishangas."""

    @classmethod
    def setUpTestData(cls):
        call_command("seed_reference", verbosity=0)
        cls.region = models.Region.objects.get(name="Delhi/UP")
        cls.noida = models.Centre.objects.create(region=cls.region, name="Noida")
        cls.gurugram = models.Centre.objects.create(region=cls.region, name="Gurugram")
        cls.dwarka = models.Centre.objects.create(region=cls.region, name="Dwarka")
        cls.hindi = models.Language.objects.get(name="Hindi")
        cls.sps = models.Training.objects.get(code="SPS")
        cls.satsang_rung = models.Training.objects.get(code="SATSANG")
        cls.satsang = models.ProgramType.objects.create(
            category=models.ProgramCategory.objects.get(code="SADHANA_SUPPORT"),
            name="Monthly Satsang",
            setup_day_before=True,
            default_language=cls.hindi,
            monitor_new_satsang=True,
        )
        models.SlotTemplate.objects.create(
            program_type=cls.satsang, role="conducting", required_training=cls.satsang_rung, sort_order=0
        )
        models.SlotTemplate.objects.create(
            program_type=cls.satsang, role="supporting", required_training=cls.sps, sort_order=1
        )
        cls.priya = cls.ishanga("Priya Sharma", cls.satsang_rung, cls.noida)
        cls.vikram = cls.ishanga("Vikram Singh", cls.satsang_rung, cls.gurugram)
        cls.rahul = cls.ishanga("Rahul Verma", cls.sps, cls.noida)
        cls.neha = cls.ishanga(
            "Neha Agarwal", cls.satsang_rung, cls.noida,
            trained_on=timezone.localdate() - timedelta(days=60),
        )

        staffer = models.Person.objects.create(full_name="Sita Staff", email="sita@example.org")
        cls.staff_user = User.objects.create_user("sita", staffer.email, "pw")
        cls.staffer = regional_login(
            user=cls.staff_user, person=staffer, role=models.Login.Role.STAFFING
        )
        rep = models.Person.objects.create(full_name="Ravi Rep", email="ravi@example.org")
        models.CentreCoordinator.objects.create(person=rep, centre=cls.noida)
        cls.rep_user = User.objects.create_user("ravi", rep.email, "pw")
        models.Login.objects.create(user=cls.rep_user, person=rep, role=models.Login.Role.CENTRE_REP)

    @classmethod
    def ishanga(cls, name, rung, home, trained_on=None):
        """An Ishanga holding ``rung``. With no training date they are long-standing, so
        marked experienced, as the Dec 2026 load does for everybody already on the roster;
        with a date they are newly trained (which only a Satsang rung makes them)."""
        person = models.Person.objects.create(
            full_name=name, email=f"{name.split()[0].lower()}@example.org"
        )
        teacher = models.Teacher.objects.create(
            person=person, home_centre=home, serving_region=cls.region,
            experienced_override=trained_on is None,
        )
        teacher.languages.add(cls.hindi)
        models.TeacherTraining.objects.create(teacher=teacher, training=rung, trained_on=trained_on)
        return teacher

    def satsang_at(self, centre, days_away):
        start = timezone.localdate() + timedelta(days=days_away)
        program = models.Program.objects.create(
            program_type=self.satsang, centre=centre, language=self.hindi,
            start_date=start, end_date=start,
        )
        program.create_slots_from_template()
        return program

    def seat(self, program, role):
        return program.teacher_slots.get(role=role)

    def invitations_sent(self):
        return models.Notification.objects.filter(kind=models.Notification.Kind.INVITATION)


class DraftAndSendTests(PlacingFixture):
    def test_far_ahead_placing_is_a_draft_nobody_hears_about(self):
        program = self.satsang_at(self.noida, 40)
        invitation = inviting.place(self.seat(program, "conducting"), self.priya)
        self.assertTrue(invitation.is_draft)
        self.assertIsNone(invitation.sent_at)
        self.assertFalse(self.invitations_sent().exists())
        self.assertEqual(list(inviting.open_invitations_for(self.priya)), [], "the Ishanga sees nothing")

    def test_sending_the_program_asks_everyone_drafted(self):
        program = self.satsang_at(self.noida, 40)
        inviting.place(self.seat(program, "conducting"), self.priya)
        inviting.place(self.seat(program, "supporting"), self.rahul)
        sent = inviting.send_drafts([program])
        self.assertEqual(len(sent), 2)
        self.assertEqual(self.invitations_sent().count(), 2)
        self.assertTrue(all(inv.deadline_at for inv in sent))

    def test_placing_is_always_a_draft_even_a_few_days_out(self):
        program = self.satsang_at(self.noida, 3)
        invitation = inviting.place(self.seat(program, "conducting"), self.priya)
        self.assertTrue(invitation.is_draft)
        self.assertFalse(self.invitations_sent().exists())

    def test_placing_after_others_were_sent_is_still_a_draft(self):
        program = self.satsang_at(self.noida, 40)
        inviting.place(self.seat(program, "conducting"), self.priya)
        inviting.send_drafts([program])
        invitation = inviting.place(self.seat(program, "supporting"), self.rahul)
        self.assertTrue(invitation.is_draft)

    def test_send_only_the_drafts_you_are_sure_of(self):
        first = self.satsang_at(self.noida, 40)
        second = self.satsang_at(self.gurugram, 47)
        a = inviting.place(self.seat(first, "conducting"), self.priya)
        b = inviting.place(self.seat(second, "conducting"), self.vikram)
        c = inviting.place(self.seat(second, "supporting"), self.rahul)
        sent, problems = inviting.send_chosen([a, c])
        self.assertEqual((len(sent), problems), (2, []))
        for invitation in (a, b, c):
            invitation.refresh_from_db()
        self.assertEqual([a.status, b.status, c.status], ["pending", "draft", "pending"])
        self.assertEqual({n.person for n in self.invitations_sent()}, {self.priya.person, self.rahul.person})

    def test_a_draft_that_cannot_go_is_reported_not_sent(self):
        program = self.satsang_at(self.noida, 40)
        draft = inviting.place(self.seat(program, "conducting"), self.priya)
        models.Program.objects.filter(pk=program.pk).update(status="cancelled")
        draft.refresh_from_db()
        sent, problems = inviting.send_chosen([draft])
        self.assertEqual(sent, [])
        self.assertIn("cancelled", problems[0])

    def test_placing_somebody_else_replaces_the_draft(self):
        program = self.satsang_at(self.noida, 40)
        seat = self.seat(program, "conducting")
        inviting.place(seat, self.priya)
        inviting.place(seat, self.vikram)
        self.assertEqual(
            list(seat.invitations.values_list("teacher", flat=True)), [self.vikram.pk]
        )

    def test_a_draft_does_not_tick_teachers_invited(self):
        program = self.satsang_at(self.noida, 40)
        inviting.place(self.seat(program, "conducting"), self.priya)
        inviting.place(self.seat(program, "supporting"), self.rahul)
        self.assertFalse(lifecycle.facts(program)[lifecycle.INVITED])
        inviting.send_drafts([program])
        self.assertTrue(lifecycle.facts(program)[lifecycle.INVITED])

    def test_every_step_is_in_the_history(self):
        program = self.satsang_at(self.noida, 40)
        invitation = inviting.place(self.seat(program, "conducting"), self.priya)
        inviting.send_drafts([program])
        invitation.refresh_from_db()
        inviting.record_response(invitation, True, models.Invitation.Channel.WEB)
        kinds = list(program.staffing_events.order_by("at", "pk").values_list("kind", flat=True))
        self.assertEqual(kinds, ["drafted", "sent", "accepted"])


class WhoMayTakeASeatTests(PlacingFixture):
    def test_a_newly_trained_satsang_ishanga_may_conduct_but_not_monitor(self):
        program = self.satsang_at(self.noida, 40)
        self.assertTrue(self.neha.is_newly_trained())
        self.assertIn(self.neha, self.seat(program, "conducting").eligible_teachers())
        self.assertTrue(inviting.place(self.seat(program, "conducting"), self.neha).is_draft)
        other = self.satsang_at(self.gurugram, 70)
        watch = other.teacher_slots.create(role="monitoring", required_training=self.satsang_rung, is_required=False)
        self.assertNotIn(self.neha, watch.eligible_teachers())
        with self.assertRaisesMessage(ValueError, "newly trained"):
            inviting.place(watch, self.neha)
        observe = other.teacher_slots.create(role="observing", required_training=self.satsang_rung, is_required=False)
        self.assertTrue(inviting.place(observe, self.neha).is_draft)

    def test_only_satsang_has_a_newly_trained_stage(self):
        recent = timezone.localdate() - timedelta(days=10)
        sps = self.ishanga("Sunil Sps", self.sps, self.noida, trained_on=recent)
        iec = self.ishanga("Ira Iec", models.Training.objects.get(code="IEC"), self.noida, trained_on=recent)
        self.assertFalse(sps.is_newly_trained())
        self.assertFalse(iec.is_newly_trained())

    def test_newly_trained_lasts_until_marked_experienced_however_long(self):
        long_ago = self.ishanga("Lata Long", self.satsang_rung, self.noida,
                                trained_on=timezone.localdate() - timedelta(days=900))
        self.assertTrue(long_ago.is_newly_trained())
        long_ago.experienced_override = True
        self.assertFalse(long_ago.is_newly_trained())

    def test_marked_experienced_clears_newly_trained(self):
        self.neha.experienced_override = True
        self.assertFalse(self.neha.is_newly_trained())

    def test_an_sps_ishanga_never_conducts_a_satsang(self):
        program = self.satsang_at(self.noida, 40)
        with self.assertRaisesMessage(ValueError, "does not hold"):
            inviting.place(self.seat(program, "conducting"), self.rahul)

    def test_somebody_already_on_a_program_that_day_cannot_be_placed(self):
        first = self.satsang_at(self.noida, 40)
        second = self.satsang_at(self.gurugram, 40)
        invitation = inviting.send_invitation(self.seat(first, "conducting"), self.priya)
        invitation.accept()
        with self.assertRaisesMessage(ValueError, "already on another program"):
            inviting.place(self.seat(second, "conducting"), self.priya)

    def test_a_day_away_is_soft_and_needs_a_reason(self):
        program = self.satsang_at(self.noida, 40)
        models.BlackoutDate.objects.create(
            teacher=self.priya, start_date=program.start_date, end_date=program.start_date
        )
        seat = self.seat(program, "conducting")
        self.assertIn(self.priya, [row["teacher"] for row in inviting.rank_candidates(seat)])
        with self.assertRaisesMessage(ValueError, "Give a reason"):
            inviting.place(seat, self.priya)
        invitation = inviting.place(seat, self.priya, override_reason="She said she can come back early")
        self.assertEqual(invitation.override_reason, "She said she can come back early")
        self.assertTrue(program.staffing_events.filter(kind="overridden").exists())

    def test_a_satsang_ishanga_gives_the_setup_day_before(self):
        program = self.satsang_at(self.noida, 40)
        day_before = program.start_date - timedelta(days=1)
        for who in (self.priya, self.rahul):
            models.BlackoutDate.objects.create(teacher=who, start_date=day_before, end_date=day_before)
        self.assertTrue(inviting.is_blacked_out(self.priya, program), "Satsang Ishanga: setup day counts")
        self.assertFalse(inviting.is_blacked_out(self.rahul, program), "SPS Ishanga: no setup")

    def test_the_invitation_says_when_setup_is(self):
        program = self.satsang_at(self.noida, 10)
        invitation = inviting.place(self.seat(program, "conducting"), self.priya, ask_now=True)
        body = models.Notification.objects.filter(invitation=invitation).first().body
        self.assertIn("Setup is on", body)

    def test_home_centre_then_extra_centres_then_the_rest(self):
        program = self.satsang_at(self.dwarka, 40)
        self.vikram.additional_centres.add(self.dwarka)
        order = [row["teacher"] for row in inviting.rank_candidates(self.seat(program, "conducting"))]
        self.assertLess(order.index(self.vikram), order.index(self.priya))

    def test_whoever_has_done_least_this_year_comes_first(self):
        busy = self.satsang_at(self.gurugram, 50)
        inviting.send_invitation(self.seat(busy, "conducting"), self.priya).accept()
        program = self.satsang_at(self.dwarka, 40)
        order = [row["teacher"] for row in inviting.rank_candidates(self.seat(program, "conducting"))]
        self.assertLess(order.index(self.vikram), order.index(self.priya))


class SuggestDraftTests(PlacingFixture):
    def test_fills_every_required_seat_with_a_free_name(self):
        program = self.satsang_at(self.noida, 40)
        made = inviting.suggest_draft([program])
        self.assertEqual(len(made), 2)
        self.assertTrue(all(inv.is_draft for inv in made))
        self.assertFalse(self.invitations_sent().exists())

    def test_never_places_one_person_twice_on_one_day(self):
        first = self.satsang_at(self.noida, 40)
        second = self.satsang_at(self.gurugram, 40)
        made = inviting.suggest_draft([first, second])
        conducting = [inv.teacher for inv in made if inv.teacher_slot.role == "conducting"]
        self.assertEqual(len(conducting), len(set(conducting)))

    def test_drafts_programs_inside_two_weeks_too_but_tells_nobody(self):
        soon = self.satsang_at(self.noida, 10)
        self.assertEqual(len(inviting.suggest_draft([soon])), 2)
        self.assertFalse(self.invitations_sent().exists())


class RepliesAndPullOutsTests(PlacingFixture):
    def asked_and_accepted(self, days_away):
        program = self.satsang_at(self.noida, days_away)
        invitation = inviting.send_invitation(self.seat(program, "conducting"), self.priya)
        inviting.record_response(invitation, True, models.Invitation.Channel.WEB)
        return program, models.Assignment.objects.get(teacher=self.priya, teacher_slot__program=program)

    def test_a_decline_carries_its_reason_to_staffing(self):
        program = self.satsang_at(self.noida, 40)
        invitation = inviting.send_invitation(self.seat(program, "conducting"), self.priya)
        inviting.record_response(invitation, False, models.Invitation.Channel.WEB, reason="Family wedding")
        alert = models.Notification.objects.get(kind=models.Notification.Kind.PROPOSAL)
        self.assertEqual(alert.person, self.staffer.person)
        self.assertIn("Family wedding", alert.body)

    def test_pulling_out_well_ahead_is_not_an_emergency(self):
        program, assignment = self.asked_and_accepted(20)
        self.assertFalse(inviting.pull_out(assignment, "Work trip"))
        assignment.refresh_from_db()
        self.assertIsNotNone(assignment.withdrawn_at)
        self.assertEqual(assignment.withdrawal_reason, "Work trip")
        self.assertIsNone(self.seat(program, "conducting").assigned_teacher)
        told = models.Notification.objects.filter(kind=models.Notification.Kind.PULLED_OUT)
        self.assertEqual({row.person for row in told}, {self.staffer.person})

    def test_pulling_out_within_a_week_is_an_emergency_on_the_today_list(self):
        program, assignment = self.asked_and_accepted(5)
        self.assertTrue(inviting.pull_out(assignment, "Unwell"))
        emergencies = list(inviting.open_emergencies(models.Program.objects.all()))
        self.assertEqual([row.pk for row in emergencies], [assignment.pk])
        body = models.Notification.objects.filter(kind=models.Notification.Kind.PULLED_OUT).first().body
        self.assertIn("emergency", body.lower())

    def test_the_centre_representative_is_not_sent_pull_outs(self):
        _program, assignment = self.asked_and_accepted(5)
        inviting.pull_out(assignment, "Unwell")
        told = set(
            models.Notification.objects.filter(kind=models.Notification.Kind.PULLED_OUT)
            .values_list("person__full_name", flat=True)
        )
        self.assertNotIn("Ravi Rep", told)

    def test_keep_undoes_an_emergency(self):
        program, assignment = self.asked_and_accepted(5)
        inviting.pull_out(assignment, "Unwell")
        inviting.keep(assignment)
        self.assertEqual(self.seat(program, "conducting").assigned_teacher, self.priya)
        self.assertEqual(list(inviting.open_emergencies(models.Program.objects.all())), [])

    def test_a_pull_out_needs_a_reason(self):
        _program, assignment = self.asked_and_accepted(20)
        with self.assertRaises(ValueError):
            inviting.pull_out(assignment, "  ")

    def test_a_coordinator_removing_somebody_gives_a_reason(self):
        program, assignment = self.asked_and_accepted(20)
        with self.assertRaises(ValueError):
            inviting.remove(assignment, "")
        inviting.remove(assignment, "Asked to swap with Vikram")
        event = program.staffing_events.get(kind="removed")
        self.assertEqual(event.note, "Asked to swap with Vikram")

    def test_no_reply_for_five_days_tells_staffing_once(self):
        program = self.satsang_at(self.noida, 40)
        invitation = inviting.send_invitation(self.seat(program, "conducting"), self.priya)
        later = invitation.sent_at + timedelta(days=5, hours=1)
        self.assertEqual(notify.queue_no_reply_alerts(later), 1)
        self.assertEqual(notify.queue_no_reply_alerts(later), 0, "once, not every day")
        alert = models.Notification.objects.get(kind=models.Notification.Kind.NO_REPLY)
        self.assertEqual(alert.person, self.staffer.person)

    def test_the_teacher_pulls_out_from_their_own_page(self):
        _program, assignment = self.asked_and_accepted(20)
        login = models.Login.objects.create(
            user=User.objects.create_user("priya", "priya@example.org", "pw"),
            person=self.priya.person,
            role=models.Login.Role.TEACHER,
        )
        self.client.force_login(login.user)
        url = reverse("pull_out", args=[assignment.pk])
        self.assertEqual(self.client.get(url).status_code, 200)
        self.client.post(url, {"reason": "Exams", "confirm": "on"})
        assignment.refresh_from_db()
        self.assertEqual(assignment.withdrawn_by, models.Assignment.WithdrawnBy.TEACHER)

    def test_nobody_else_can_pull_a_teacher_out(self):
        _program, assignment = self.asked_and_accepted(20)
        other = models.Login.objects.create(
            user=User.objects.create_user("vikram", "vikram@example.org", "pw"),
            person=self.vikram.person,
            role=models.Login.Role.TEACHER,
        )
        self.client.force_login(other.user)
        self.assertEqual(self.client.get(reverse("pull_out", args=[assignment.pk])).status_code, 404)


class SeatsTests(PlacingFixture):
    def test_extra_seats_never_leave_a_program_short(self):
        program = self.satsang_at(self.noida, 40)
        for role, who in (("conducting", self.priya), ("supporting", self.rahul)):
            inviting.send_invitation(self.seat(program, role), who).accept()
        program.teacher_slots.create(role="supporting", required_training=self.sps, is_required=False)
        self.assertTrue(program.is_fully_staffed)
        self.assertEqual(program.staffing_summary, "2/2")

    def test_a_coordinator_adds_and_removes_an_extra_seat(self):
        program = self.satsang_at(self.noida, 40)
        self.client.force_login(self.staff_user)
        self.client.post(reverse("add_seat", args=[program.pk]), {"role": "observing"})
        extra = program.teacher_slots.get(role="observing")
        self.assertFalse(extra.is_required)
        self.client.post(reverse("remove_seat", args=[extra.pk]))
        self.assertFalse(program.teacher_slots.filter(role="observing").exists())

    def test_an_added_supporting_seat_is_nice_to_have(self):
        # Supporting never holds a program back, added by hand or not (user, 2026-12-12).
        program = self.satsang_at(self.noida, 40)
        default = self.seat(program, "supporting")
        self.client.force_login(self.staff_user)
        self.client.post(reverse("add_seat", args=[program.pk]), {"role": "supporting"})
        added = program.teacher_slots.filter(role="supporting").exclude(pk=default.pk).get()
        self.assertFalse(added.is_required)
        self.assertEqual(added.required_training, default.required_training)

    def test_a_default_seat_can_be_removed_when_empty(self):
        program = self.satsang_at(self.noida, 40)
        seat = self.seat(program, "supporting")
        self.client.force_login(self.staff_user)
        self.client.post(reverse("remove_seat", args=[seat.pk]))
        self.assertFalse(models.TeacherSlot.objects.filter(pk=seat.pk).exists())

    def test_a_seat_somebody_was_ever_in_stays(self):
        program = self.satsang_at(self.noida, 40)
        seat = self.seat(program, "supporting")
        inviting.send_invitation(seat, self.rahul).accept()
        seat.assignments.update(withdrawn_at=timezone.now())
        self.client.force_login(self.staff_user)
        self.client.post(reverse("remove_seat", args=[seat.pk]))
        self.assertTrue(models.TeacherSlot.objects.filter(pk=seat.pk).exists())

    def test_seats_change_from_the_planner_and_come_back_to_it(self):
        program = self.satsang_at(self.noida, 40)
        self.client.force_login(self.staff_user)
        here = f"{reverse('plan')}?month={program.start_date:%Y-%m}&type={program.program_type_id}"
        page = self.client.get(here).content.decode()
        self.assertIn(reverse("add_seat", args=[program.pk]), page)
        response = self.client.post(
            reverse("add_seat", args=[program.pk]), {"role": "observing", "next": here}
        )
        self.assertRedirects(response, here, fetch_redirect_response=False)


class WhatEachPersonSeesTests(PlacingFixture):
    def test_a_centre_representative_sees_confirmed_people_only(self):
        program = self.satsang_at(self.noida, 40)
        inviting.place(self.seat(program, "conducting"), self.priya)
        inviting.send_invitation(self.seat(program, "supporting"), self.rahul)
        self.client.force_login(self.rep_user)
        page = self.client.get(reverse("program_detail", args=[program.pk])).content.decode()
        self.assertNotIn("Priya Sharma", page, "a draft")
        self.assertNotIn("Rahul Verma", page, "a request still waiting")

    def test_the_staffing_coordinator_sees_drafts_and_requests(self):
        program = self.satsang_at(self.noida, 40)
        inviting.place(self.seat(program, "conducting"), self.priya)
        self.client.force_login(self.staff_user)
        page = self.client.get(reverse("program_detail", args=[program.pk])).content.decode()
        self.assertIn("draft: Priya Sharma", page)

    def test_today_shows_emergencies_short_seats_and_silence(self):
        program = self.satsang_at(self.noida, 5)
        invitation = inviting.send_invitation(self.seat(program, "conducting"), self.priya)
        invitation.accept()
        inviting.pull_out(models.Assignment.objects.get(invitation=invitation), "Unwell")
        self.client.force_login(self.staff_user)
        response = self.client.get(reverse("staffing"))
        self.assertEqual(len(response.context["emergencies"]), 1)
        self.assertContains(response, "Unwell")
        self.assertTrue(response.context["short"], "the supporting seat on a sent program")


class PlannerTests(PlacingFixture):
    def test_the_month_shows_each_program_and_its_seats(self):
        program = self.satsang_at(self.noida, 40)
        inviting.place(self.seat(program, "conducting"), self.priya)
        self.client.force_login(self.staff_user)
        month = program.start_date.strftime("%Y-%m")
        response = self.client.get(reverse("plan"), {"month": month, "type": self.satsang.pk})
        row = response.context["rows"][0]
        self.assertEqual([seat["state"] for seat in row["seats"]], ["draft", "empty"])
        self.assertEqual(response.context["draft_total"], 1)

    def test_suggest_then_send_from_the_planner(self):
        program = self.satsang_at(self.noida, 40)
        self.client.force_login(self.staff_user)
        month = program.start_date.strftime("%Y-%m")
        self.client.post(reverse("plan_suggest"), {"month": month, "type": self.satsang.pk})
        self.assertEqual(inviting.drafts_on([program]).count(), 2)
        preview = self.client.get(reverse("plan_send"), {"month": month, "type": self.satsang.pk})
        drafts = preview.context["drafts"]
        self.assertEqual(len(drafts), 2)
        self.client.post(reverse("send_selected"), {"invitation": [drafts[0].pk]})
        self.assertEqual(inviting.drafts_on([program]).count(), 1, "only the ticked one went")
        self.assertEqual(self.invitations_sent().count(), 1)

    def test_send_invite_on_one_draft_returns_where_you_were(self):
        program = self.satsang_at(self.noida, 40)
        draft = inviting.place(self.seat(program, "conducting"), self.priya)
        self.client.force_login(self.staff_user)
        response = self.client.post(reverse("send_invite", args=[draft.pk]), {"next": "/plan/year/"})
        self.assertRedirects(response, "/plan/year/", fetch_redirect_response=False)
        draft.refresh_from_db()
        self.assertEqual(draft.status, "pending")

    def test_a_centre_representative_cannot_send_invites(self):
        program = self.satsang_at(self.noida, 40)
        draft = inviting.place(self.seat(program, "conducting"), self.priya)
        self.client.force_login(self.rep_user)
        self.assertEqual(self.client.post(reverse("send_invite", args=[draft.pk])).status_code, 403)
        self.client.post(reverse("send_selected"), {"invitation": [draft.pk]})
        draft.refresh_from_db()
        self.assertTrue(draft.is_draft)


class TodayDraftTests(PlacingFixture):
    def test_an_emergency_placed_from_today_stays_there_with_send_invite(self):
        program = self.satsang_at(self.noida, 4)
        invitation = inviting.place(self.seat(program, "conducting"), self.priya, ask_now=True)
        inviting.record_response(invitation, True, models.Invitation.Channel.WEB)
        assignment = models.Assignment.objects.get(teacher=self.priya)
        inviting.pull_out(assignment, "Fever")
        self.client.force_login(self.staff_user)
        self.client.post(
            reverse("invite", args=[self.seat(program, "conducting").pk]),
            {"teacher": self.vikram.pk, "next": reverse("staffing")},
        )
        page = self.client.get(reverse("staffing"))
        row = page.context["emergencies"][0]
        self.assertEqual(row.draft.teacher, self.vikram, "the draft, not a fresh list of names")
        self.assertContains(page, reverse("send_invite", args=[row.draft.pk]))


class MonitorTests(PlacingFixture):
    """A newly trained Satsang Ishanga conducting a Monthly Satsang gets a monitor."""

    def monitors(self, program):
        return program.teacher_slots.filter(role="monitoring", is_required=True)

    def test_a_newly_trained_conductor_brings_a_required_monitor_seat(self):
        program = self.satsang_at(self.noida, 40)
        inviting.place(self.seat(program, "conducting"), self.neha)
        seat = self.monitors(program).get()
        self.assertEqual(seat.required_training, self.satsang_rung)
        self.assertFalse(program.is_fully_staffed)
        self.assertNotIn(self.neha, seat.eligible_teachers())
        self.assertIn(self.vikram, seat.eligible_teachers())

    def test_an_experienced_conductor_needs_no_monitor(self):
        program = self.satsang_at(self.noida, 40)
        inviting.place(self.seat(program, "conducting"), self.priya)
        self.assertFalse(self.monitors(program).exists())

    def test_the_empty_monitor_seat_goes_when_the_draft_does(self):
        program = self.satsang_at(self.noida, 40)
        draft = inviting.place(self.seat(program, "conducting"), self.neha)
        inviting.remove_draft(draft)
        self.assertFalse(self.monitors(program).exists())

    def test_replacing_the_conductor_with_an_experienced_one_drops_it(self):
        program = self.satsang_at(self.noida, 40)
        seat = self.seat(program, "conducting")
        inviting.place(seat, self.neha)
        inviting.place(seat, self.priya)
        self.assertFalse(self.monitors(program).exists())

    def test_marking_experienced_drops_the_empty_monitor_seat(self):
        program = self.satsang_at(self.noida, 40)
        inviting.place(self.seat(program, "conducting"), self.neha)
        self.neha.experienced_override = True
        self.neha.save()
        monitoring.sync_for_teacher(self.neha)
        self.assertFalse(self.monitors(program).exists())

    def test_a_filled_monitor_seat_stays(self):
        program = self.satsang_at(self.noida, 40)
        draft = inviting.place(self.seat(program, "conducting"), self.neha)
        inviting.place(self.monitors(program).get(), self.vikram)
        inviting.remove_draft(draft)
        self.assertTrue(self.monitors(program).exists())

    def test_only_program_types_ticked_for_it(self):
        self.satsang.monitor_new_satsang = False
        self.satsang.save()
        program = self.satsang_at(self.noida, 40)
        inviting.place(self.seat(program, "conducting"), self.neha)
        self.assertFalse(self.monitors(program).exists())

    def test_the_setting_turns_it_off(self):
        models.Setting.put(monitoring.SETTING, "no")
        program = self.satsang_at(self.noida, 40)
        inviting.place(self.seat(program, "conducting"), self.neha)
        self.assertFalse(self.monitors(program).exists())


class WaveTests(PlacingFixture):
    def test_a_wave_run_is_shown_as_iec_w(self):
        iec = models.ProgramType.objects.create(
            category=models.ProgramCategory.objects.get(code="IE"), name="IEC"
        )
        day = timezone.localdate() + timedelta(days=30)
        wave = models.Program.objects.create(program_type=iec, centre=self.noida, start_date=day, end_date=day, is_wave=True)
        plain = models.Program.objects.create(program_type=iec, centre=self.noida, start_date=day, end_date=day)
        self.assertEqual(wave.type_label, "IEC-W")
        self.assertEqual(plain.type_label, "IEC")
