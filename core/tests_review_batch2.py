"""Review fixes, Batch 2: no double bookings, right people on Send (docs/review-fixes-dec-2026.md).

- Part-time Send: plan-made drafts go straight on; hand-made or overridden drafts are asked.
- Nobody is put on, or can say yes to, a seat on a day they already have a confirmed duty.
- The quarter plan's Send checks each draft again.
- Building again does not re-pick people who said no or pulled out.
- An IE's date change asks the people on its moved support jobs.
- "I can't" that removes a draft tells the coordinators.
- Building again does not bring back a satsang that was moved or deleted.
- Pressing Send twice is harmless.
- A month started but never built, and a short opt-out week, are flagged.
"""

from datetime import date, timedelta
from unittest import mock

from django.utils import timezone

from core import editing, inviting, models, quarterplan, teacher_calendar
from core.autoplan import alerts, calendar, cycle, months, picker, rules, sending
from core.autoplan.months import add_months, first_of
from core.tests_autoplan import PlanFixture, sunday
from core.tests_quarterplan import QuarterFixture
from core.tests_support import SupportFixture

Status = models.Invitation.Status


class PlanSendTests(PlanFixture):
    def setUp(self):
        super().setUp()
        self.asha = self.ishanga("Asha Gupta", self.satsang_rung, self.gurugram)
        self.bina = self.ishanga("Bina Rao", self.satsang_rung, self.dwarka)

    def planned(self, program, teacher, role="conducting"):
        invitation = inviting.place(program.teacher_slots.get(role=role), teacher)
        invitation.auto_planned = True
        invitation.save(update_fields=["auto_planned"])
        return invitation

    def test_plan_made_drafts_go_straight_on_with_the_plan_as_the_answer(self):
        invitation = self.planned(self.satsang_at(self.gurugram), self.asha)
        cycle.send_dates(self.region, self.month)
        invitation.refresh_from_db()
        self.assertEqual(invitation.status, Status.ACCEPTED)
        self.assertEqual(invitation.response_channel, models.Invitation.Channel.PLAN)

    def test_a_hand_made_draft_is_asked_not_put_on(self):
        program = self.satsang_at(self.gurugram)
        hand = inviting.place(program.teacher_slots.get(role="conducting"), self.asha)
        asked = []
        bundles, _, _ = cycle.send_dates(self.region, self.month, asked=asked)
        hand.refresh_from_db()
        self.assertEqual(hand.status, Status.PENDING, "needs a yes")
        self.assertEqual(asked, [hand])
        self.assertEqual(bundles, [])
        self.assertTrue(models.Notification.objects.filter(kind="invitation", person=self.asha.person).exists())

    def test_a_draft_placed_despite_days_away_is_asked_not_skipped(self):
        program = self.satsang_at(self.gurugram)
        day = program.start_date
        models.BlackoutDate.objects.create(teacher=self.asha, start_date=day - timedelta(days=1), end_date=day)
        draft = inviting.place(program.teacher_slots.get(role="conducting"), self.asha, override_reason="She said she can come back early")
        _, _, skipped = cycle.send_dates(self.region, self.month)
        draft.refresh_from_db()
        self.assertEqual(draft.status, Status.PENDING)
        self.assertEqual(skipped, [])

    def test_two_drafts_on_one_day_only_one_goes_on(self):
        day = sunday(self.month, 1)
        one = self.planned(self.satsang_at(self.gurugram, day), self.asha)
        two = self.planned(self.satsang_at(self.dwarka, day), self.asha)
        _, _, skipped = cycle.send_dates(self.region, self.month)
        live = models.Assignment.objects.filter(teacher=self.asha, withdrawn_at__isnull=True)
        self.assertEqual(live.count(), 1)
        self.assertEqual(len(skipped), 1)
        self.assertIn("already on another program", skipped[0][1])
        left = two if live.get().invitation_id == one.pk else one
        left.refresh_from_db()
        self.assertEqual(left.status, Status.DRAFT)

    def test_pressing_send_twice_is_harmless(self):
        self.planned(self.satsang_at(self.gurugram), self.asha)
        first, _, _ = cycle.send_dates(self.region, self.month)
        second, _, _ = cycle.send_dates(self.region, self.month)
        self.assertEqual((len(first), second), (1, []))
        self.assertEqual(models.Assignment.objects.filter(teacher=self.asha).count(), 1)
        self.assertEqual(models.Notification.objects.filter(kind="pt_month_dates").count(), 1)


class YesWithAClashTests(PlanFixture):
    def test_a_yes_on_a_day_already_taken_is_not_confirmed(self):
        asha = self.ishanga("Asha Gupta", self.satsang_rung, self.gurugram)
        day = sunday(self.month, 1)
        mine = self.satsang_at(self.gurugram, day)
        models.Assignment.objects.create(teacher_slot=mine.teacher_slots.get(role="conducting"), teacher=asha)
        other = self.satsang_at(self.dwarka, day)
        invitation = models.Invitation.objects.create(
            teacher_slot=other.teacher_slots.get(role="supporting"), teacher=asha, status=Status.PENDING,
            sent_at=timezone.now(),
        )
        applied, said = inviting.record_response(invitation, True, models.Invitation.Channel.EMAIL)
        self.assertFalse(applied)
        self.assertIn("already on another program", said)
        invitation.refresh_from_db()
        self.assertEqual(invitation.status, Status.PENDING, "left for the coordinator")
        self.assertTrue(models.Notification.objects.filter(kind="proposal").exists(), "staffing told")


class QuarterSendTests(QuarterFixture):
    def test_a_draft_whose_teacher_is_now_away_is_not_sent(self):
        program = self.ie(10)
        draft = inviting.place(program.teacher_slots.get(), self.asha)
        models.BlackoutDate.objects.create(teacher=self.asha, start_date=program.start_date, end_date=program.start_date)
        skipped = []
        self.assertEqual(quarterplan.send(self.region.pk, self.first, skipped=skipped), [])
        self.assertEqual([(i.pk, why) for i, why in skipped], [(draft.pk, "marked the day away")])
        draft.refresh_from_db()
        self.assertEqual(draft.status, Status.DRAFT)

    def test_a_draft_for_a_program_that_has_started_is_not_sent(self):
        program = self.ie(10)
        inviting.place(program.teacher_slots.get(), self.asha)
        skipped = []
        quarterplan.send(self.region.pk, self.first, skipped=skipped, today=program.start_date)
        self.assertEqual(skipped[0][1], "the program has already started")

    def test_pressing_send_twice_sends_once(self):
        program = self.ie(10)
        inviting.place(program.teacher_slots.get(), self.asha)
        self.assertEqual(len(quarterplan.send(self.region.pk, self.first)), 1)
        self.assertEqual(quarterplan.send(self.region.pk, self.first), [])
        self.assertEqual(models.Notification.objects.filter(kind="quarter_plan").count(), 1)


class NoRepickTests(PlanFixture):
    def setUp(self):
        super().setUp()
        self.asha = self.ishanga("Asha Gupta", self.satsang_rung, self.gurugram)
        self.program = self.satsang_at(self.gurugram)
        self.seat = self.conducting(self.program)

    def test_somebody_who_declined_is_not_drafted_again(self):
        models.Invitation.objects.create(teacher_slot=self.seat, teacher=self.asha, status=Status.DECLINED)
        self.build()
        self.assertFalse(self.drafts_for(self.asha).filter(teacher_slot__program=self.program).exists())
        self.assertNotIn(self.asha, [t for t, _ in picker.replacements(self.seat, today=self.today)])

    def test_somebody_who_pulled_out_is_not_drafted_again(self):
        gone = models.Assignment.objects.create(teacher_slot=self.seat, teacher=self.asha)
        gone.withdraw(reason="Ill", by=models.Assignment.WithdrawnBy.TEACHER)
        self.build()
        self.assertFalse(self.drafts_for(self.asha).filter(teacher_slot__program=self.program).exists())


class MadeOnceTests(PlanFixture):
    def test_a_deleted_satsang_is_not_made_again(self):
        target = add_months(first_of(self.today), 3)
        months.make_programs(self.region, target, self.today)
        made = models.Program.objects.filter(program_type=self.satsang, centre=self.dwarka, start_date__gte=target)
        self.assertEqual(made.count(), 1)
        made.delete()
        months.make_programs(self.region, target, self.today)
        self.assertFalse(made.exists())
        self.assertTrue(
            models.Program.objects.filter(program_type=self.satsang, centre=self.gurugram, start_date__gte=target).exists()
        )


class OptOutTellsTests(PlanFixture):
    def test_saying_i_cant_after_the_build_tells_the_coordinators(self):
        asha = self.ishanga("Asha Gupta", self.satsang_rung, self.gurugram)
        program = self.satsang_at(self.gurugram)
        inviting.place(self.conducting(program), asha)
        teacher_calendar.opt_out(asha, program.pk, "Travelling", today=self.today)
        self.assertFalse(self.drafts_for(asha).exists())
        told = models.Notification.objects.filter(kind="proposal", dedupe_key__startswith="optout-draft:")
        self.assertTrue(told.exists())
        self.assertIn("Travelling", told.first().body)


class MovedJobTests(SupportFixture):
    def test_people_on_a_moved_job_are_asked_about_the_new_dates(self):
        program = self.ieo_on(timezone.localdate() + timedelta(days=60))
        seat = self.seat(program, models.JobKind.STEP7_PROCTORING)
        on = models.Assignment.objects.create(teacher_slot=seat, teacher=self.rahul)
        before = f"{program.start_date:%d %b}"
        program.start_date += timedelta(days=7)
        program.end_date += timedelta(days=7)
        program.save()
        said = editing.dates_changed(program, before)
        on.refresh_from_db()
        self.assertTrue(on.awaiting_reconfirm)
        asked = models.Notification.objects.get(kind="reconfirm", person=self.rahul.person)
        self.assertIn(seat.support_job.label, asked.body)
        self.assertTrue(any("support job" in line for line in said))


class CycleFlagTests(PlanFixture):
    def setUp(self):
        super().setUp()
        self.ishanga("Asha Gupta", self.satsang_rung, self.gurugram)
        rules.put("pt-planning-on", "1", region=self.region)

    def run_on(self, day):
        with mock.patch.object(calendar, "refresh_if_stale"):
            return alerts.run(day)

    def notes(self, start):
        return models.Notification.objects.filter(kind="pt_coordinator", dedupe_key__startswith=start)

    def test_a_month_started_but_never_built_is_flagged(self):
        this = first_of(self.today)
        models.PlanMonth.objects.create(region=self.region, month=this, made_at=timezone.now())
        cycle.never_built(self.region, this)
        self.assertTrue(self.notes("pt-never-built:").exists())

    def test_a_built_month_is_not_flagged(self):
        this = first_of(self.today)
        models.PlanMonth.objects.create(region=self.region, month=this, made_at=timezone.now(), built_at=timezone.now())
        cycle.never_built(self.region, this)
        self.assertFalse(self.notes("pt-never-built:").exists())

    def test_a_late_start_warns_of_a_short_opt_out_week(self):
        target = add_months(first_of(self.today), 4)
        self.run_on(target - timedelta(days=5))
        self.assertTrue(self.notes("pt-short-week:").exists())

    def test_an_opt_out_week_on_time_is_not_flagged(self):
        target = add_months(first_of(self.today), 4)
        self.run_on(add_months(target, -1))
        self.assertFalse(self.notes("pt-short-week:").exists())
