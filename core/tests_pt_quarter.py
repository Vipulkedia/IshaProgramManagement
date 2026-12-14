"""The part-time plan a quarter at a time (14 Dec 2026): the opt-out week on the 1st of
the month before, a reminder on the 5th, the build on the 8th, one message each."""

from datetime import timedelta
from unittest import mock

from django.utils import timezone

from core import models, quarterplan
from core.autoplan import alerts, calendar, quarters, rules
from core.autoplan.months import add_months
from core.tests_autoplan import PlanFixture


class QuarterRhythmTests(PlanFixture):
    def setUp(self):
        super().setUp()
        self.asha = self.ishanga("Asha Gupta", self.satsang_rung, self.gurugram)
        self.first = quarterplan.add_quarters(quarterplan.quarter_of(self.today), 2)  # well ahead
        self.before = add_months(self.first, -1)
        rules.put("pt-planning-on", "1", region=self.region)

    def run_on(self, day):
        with mock.patch.object(calendar, "refresh_if_stale"):
            return alerts.run(day)

    def asked(self, kind):
        return models.Notification.objects.filter(kind=kind, person=self.asha.person).count()

    def test_the_days_fall_in_the_month_before(self):
        open_day, remind_day, build_day = quarters.key_days(self.region, self.first)
        self.assertEqual((open_day.day, remind_day.day, build_day.day), (1, 5, 8))
        self.assertEqual(open_day.month, self.before.month)

    def test_nothing_happens_before_the_opt_out_week(self):
        self.assertEqual(self.run_on(self.before - timedelta(days=1))["quarters opened"], 0)
        self.assertEqual(self.asked("pt_quarter_open"), 0)

    def test_the_opt_out_week_makes_the_programs_and_asks_everyone_once(self):
        self.assertEqual(self.run_on(self.before)["quarters opened"], 1)
        self.assertTrue(models.Program.objects.filter(program_type=self.satsang, start_date__gte=self.first).exists())
        self.assertTrue(self.asked("pt_quarter_open"))
        self.assertFalse(models.Invitation.objects.filter(teacher=self.asha).exists(), "nobody placed yet")
        once = self.asked("pt_quarter_open")
        self.assertEqual(self.run_on(self.before + timedelta(days=1))["quarters opened"], 0)
        self.assertEqual(self.asked("pt_quarter_open"), once)

    def test_a_reminder_on_the_fifth(self):
        self.run_on(self.before)
        self.run_on(self.before.replace(day=4))
        self.assertEqual(self.asked("pt_quarter_remind"), 0)
        self.run_on(self.before.replace(day=5))
        self.assertTrue(self.asked("pt_quarter_remind"))

    def test_built_on_the_eighth_with_the_opt_outs_and_the_coordinator_told(self):
        self.run_on(self.before)
        satsang = (
            models.Program.objects.filter(program_type=self.satsang, centre=self.gurugram, start_date__gte=self.first)
            .order_by("start_date")
            .first()
        )
        models.ProgramOptOut.objects.create(teacher=self.asha, program=satsang, reason="Travelling")
        self.assertEqual(self.run_on(self.before.replace(day=7))["quarters built"], 0)
        self.assertEqual(self.run_on(self.before.replace(day=8))["quarters built"], 1)
        drafts = models.Invitation.objects.filter(teacher=self.asha, status="draft")
        self.assertTrue(drafts.exists())
        self.assertFalse(drafts.filter(teacher_slot__program=satsang).exists())
        self.assertTrue(
            models.Notification.objects.filter(kind="pt_coordinator", dedupe_key__startswith="pt-quarter-ready:").exists()
        )
        self.assertEqual(self.run_on(self.before.replace(day=9))["quarters built"], 0, "once only")
        plan = models.PlanMonth.objects.get(region=self.region, month=self.first)
        self.assertEqual(plan.hand_planned, "", "programs made for the opt-out week are the plan's own")

    def test_opened_late_the_reminder_and_build_move_with_it(self):
        late = self.before.replace(day=10)
        self.run_on(late)
        self.assertEqual(self.asked("pt_quarter_remind"), 0, "not the same day as the opening")
        self.assertEqual(quarters.build_on(self.region, self.first), late + timedelta(days=7))
        self.assertEqual(self.run_on(late + timedelta(days=6))["quarters built"], 0)
        self.assertEqual(self.run_on(late + timedelta(days=7))["quarters built"], 1)

    def sent(self):
        quarters.open_quarter(self.region, self.first, self.before)
        quarters.build_quarter(self.region, self.first, today=self.before.replace(day=8))
        return quarters.send_quarter(self.region, self.first)

    def test_sending_puts_them_straight_on_with_one_notice(self):
        bundles, _, skipped = self.sent()
        mine = [bundle for bundle in bundles if bundle.teacher_id == self.asha.pk]
        self.assertEqual(len(mine), 1)
        self.assertTrue(mine[0].part_time)
        invitations = list(mine[0].invitations.all())
        self.assertGreater(len(invitations), 1, "a date in each month")
        for invitation in invitations:
            self.assertEqual(invitation.status, "accepted", "no reply needed")
            self.assertTrue(invitation.assignments.filter(withdrawn_at__isnull=True).exists())
        self.assertTrue(self.asked("quarter_plan"))
        self.assertEqual(self.asked("invitation"), 0, "one notice, not one request per date")
        self.assertFalse(skipped)

    def test_nobody_is_chased_for_an_answer(self):
        bundles, _, _ = self.sent()
        bundle = next(b for b in bundles if b.teacher_id == self.asha.pk)
        bundle.sent_at = timezone.now() - timedelta(days=8)
        bundle.save(update_fields=["sent_at"])
        self.assertEqual(quarterplan.run(), {"nudges": 0, "at risk": 0})

    def test_a_day_away_marked_after_the_build_leaves_that_date_a_draft(self):
        quarters.open_quarter(self.region, self.first, self.before)
        quarters.build_quarter(self.region, self.first, today=self.before.replace(day=8))
        draft = models.Invitation.objects.filter(teacher=self.asha, status="draft").order_by("teacher_slot__program__start_date").first()
        day = draft.teacher_slot.program.start_date
        models.BlackoutDate.objects.create(teacher=self.asha, start_date=day, end_date=day)
        _, _, skipped = quarters.send_quarter(self.region, self.first)
        self.assertEqual([i.pk for i, _ in skipped], [draft.pk])
        draft.refresh_from_db()
        self.assertEqual(draft.status, "draft")
