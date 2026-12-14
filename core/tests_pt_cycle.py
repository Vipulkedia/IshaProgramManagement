"""The part-time plan a month at a time (14 Dec 2026): dates two months ahead on the
15th, the opt-out week on the 1st of the month before, the build on the 8th, everyone
put straight on their dates with one notice; Practice Correction only with a hall."""

from datetime import timedelta
from unittest import mock

from django.utils import timezone

from core import models, quarterplan
from core.autoplan import alerts, calendar, cycle, rules
from core.autoplan.months import add_months, first_of
from core.tests_autoplan import PlanFixture, sunday


class MonthlyCycleTests(PlanFixture):
    def setUp(self):
        super().setUp()
        self.asha = self.ishanga("Asha Gupta", self.satsang_rung, self.gurugram)
        self.target = add_months(first_of(self.today), 4)  # well ahead
        self.before = add_months(self.target, -1)
        self.two_before = add_months(self.target, -2)
        rules.put("pt-planning-on", "1", region=self.region)

    def run_on(self, day):
        with mock.patch.object(calendar, "refresh_if_stale"):
            return alerts.run(day)

    def asked(self, kind):
        return models.Notification.objects.filter(kind=kind, person=self.asha.person).count()

    def satsangs(self):
        return models.Program.objects.filter(program_type=self.satsang, start_date__gte=self.target)

    def test_the_days(self):
        make_day, open_day, remind_day, build_day = cycle.key_days(self.region, self.target)
        self.assertEqual((make_day, open_day, build_day),
                         (self.two_before.replace(day=15), self.before, self.before.replace(day=8)))
        self.assertIsNone(remind_day, "no reminder unless switched on")

    def test_the_dates_appear_two_months_ahead_and_nobody_is_asked_yet(self):
        self.run_on(self.two_before.replace(day=14))
        self.assertFalse(self.satsangs().exists())
        self.assertEqual(self.run_on(self.two_before.replace(day=15))["months made"], 1)
        self.assertTrue(self.satsangs().exists())
        about_target = models.Notification.objects.filter(
            kind="pt_month_open", person=self.asha.person, dedupe_key__contains=f":{self.target}:")
        self.assertFalse(about_target.exists(), "asked about it only the month before")

    def test_the_opt_out_week_asks_everyone_once(self):
        self.assertEqual(self.run_on(self.before)["months opened"], 1)
        self.assertTrue(self.asked("pt_month_open"))
        once = self.asked("pt_month_open")
        self.run_on(self.before + timedelta(days=1))
        self.assertEqual(self.asked("pt_month_open"), once)
        self.assertFalse(models.Invitation.objects.filter(teacher=self.asha).exists(), "nobody placed yet")

    def test_built_on_the_eighth_with_the_opt_outs(self):
        self.run_on(self.before)
        mine = self.satsangs().get(centre=self.gurugram)
        models.ProgramOptOut.objects.create(teacher=self.asha, program=mine, reason="Travelling")
        self.assertEqual(self.run_on(self.before.replace(day=7))["months built"], 0)
        self.assertEqual(self.run_on(self.before.replace(day=8))["months built"], 1)
        drafts = models.Invitation.objects.filter(teacher=self.asha, status="draft")
        self.assertTrue(drafts.exists())
        self.assertFalse(drafts.filter(teacher_slot__program=mine).exists())
        self.assertTrue(models.Notification.objects.filter(kind="pt_coordinator", dedupe_key__startswith="pt-ready:").exists())
        self.assertEqual(self.run_on(self.before.replace(day=9))["months built"], 0, "once only")
        plan = models.PlanMonth.objects.get(region=self.region, month=self.target)
        self.assertEqual(plan.hand_planned, "", "the dates the plan made are its own")

    def test_opened_late_the_build_waits_a_week(self):
        late = self.before.replace(day=10)
        self.run_on(late)
        self.assertEqual(cycle.build_on(self.region, self.target), late + timedelta(days=7))
        self.assertEqual(self.run_on(late + timedelta(days=6))["months built"], 0)
        self.assertEqual(self.run_on(late + timedelta(days=7))["months built"], 1)

    def built(self):
        cycle.open_month(self.region, self.target, self.before)
        from core.autoplan import sending

        sending.build(self.region, self.target, today=self.before.replace(day=8))

    def test_sending_puts_them_straight_on_with_one_notice(self):
        self.built()
        bundles, _, skipped = cycle.send_dates(self.region, self.target)
        mine = [bundle for bundle in bundles if bundle.teacher_id == self.asha.pk]
        self.assertEqual(len(mine), 1)
        self.assertEqual((mine[0].first, mine[0].part_time), (self.target, True))
        for invitation in mine[0].invitations.all():
            self.assertEqual(invitation.status, "accepted", "no reply needed")
            self.assertTrue(invitation.assignments.filter(withdrawn_at__isnull=True).exists())
        self.assertTrue(self.asked("pt_month_dates"))
        self.assertEqual(self.asked("invitation"), 0)
        self.assertFalse(skipped)
        self.assertEqual(quarterplan.run(), {"nudges": 0, "at risk": 0}, "nobody chased")

    def test_a_day_away_marked_after_the_build_leaves_that_date_a_draft(self):
        self.built()
        draft = models.Invitation.objects.filter(teacher=self.asha, status="draft").order_by("teacher_slot__program__start_date").first()
        day = draft.teacher_slot.program.start_date
        models.BlackoutDate.objects.create(teacher=self.asha, start_date=day, end_date=day)
        _, _, skipped = cycle.send_dates(self.region, self.target)
        self.assertEqual([i.pk for i, _ in skipped], [draft.pk])
        draft.refresh_from_db()
        self.assertEqual(draft.status, "draft")


class HallTests(PlanFixture):
    def setUp(self):
        super().setUp()
        self.asha = self.ishanga("Asha Gupta", self.satsang_rung, self.gurugram)
        self.target = add_months(first_of(self.today), 4)
        self.before = add_months(self.target, -1)
        rules.put("pt-planning-on", "1", region=self.region)
        rules.put("pt-pc-needs-hall", "1", region=self.region)

    def run_on(self, day):
        with mock.patch.object(calendar, "refresh_if_stale"):
            return alerts.run(day)

    def pc_program(self):
        return models.Program.objects.get(program_type=self.pc, start_date=sunday(self.target, 3))

    def test_a_new_practice_correction_does_not_copy_last_times_hall(self):
        hall = models.Venue.objects.create(centre=self.gurugram, name="Old hall")
        earlier = sunday(add_months(self.target, -2), 3)
        models.Program.objects.create(program_type=self.pc, centre=self.gurugram, venue=hall, start_date=earlier, end_date=earlier)
        cycle.make(self.region, self.target, self.before)
        self.assertIsNone(self.pc_program().venue_id)

    def test_no_hall_by_the_build_day_and_it_is_cancelled_unstaffed(self):
        self.run_on(self.before)
        self.run_on(self.before.replace(day=8))
        pc = self.pc_program()
        self.assertEqual(pc.status, "cancelled")
        self.assertFalse(models.Invitation.objects.filter(teacher_slot__program=pc).exists())

    def test_a_hall_confirmed_and_it_is_staffed(self):
        self.run_on(self.before)
        pc = self.pc_program()
        pc.venue = models.Venue.objects.create(centre=self.gurugram, name="Gurugram hall")
        pc.save(update_fields=["venue"])
        self.run_on(self.before.replace(day=8))
        pc.refresh_from_db()
        self.assertNotEqual(pc.status, "cancelled")
        self.assertTrue(models.Invitation.objects.filter(teacher_slot__program=pc).exists())
