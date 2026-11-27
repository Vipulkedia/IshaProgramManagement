"""Online support jobs on IE programs: WhatsApp groups, the Pre-Step 7 webinar, Step 7 proctoring.

Stage E of the part-time Ishanga integration (docs/part-time-ishanga/12-integration-plan.md).
They are jobs that belong to an IE program, not programs. Their seats are ordinary
seats — placed, sent and accepted as any other — but on the job's own dates, online,
never clashing, and never making the program short.
"""

from datetime import date, timedelta

from django.urls import reverse
from django.utils import timezone

from core import editing, inviting, lifecycle, models, notify, progress, scheduling, support
from core.tests_progress import ProgressFixture

KIND = models.JobKind


class SupportFixture(ProgressFixture):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        ie = models.ProgramCategory.objects.get(code="IE")
        cls.ieo = models.ProgramType.objects.create(category=ie, name="IEO", default_language=cls.hindi)
        models.SlotTemplate.objects.create(program_type=cls.ieo, role="conducting", required_training=cls.satsang_rung)
        rows = [
            (KIND.WHATSAPP_GROUP, "end", 1, 40, 30, "supporting", cls.sps),
            (KIND.PRE_STEP7_GROUP, "start", -7, 7, 30, "supporting", cls.sps),
            (KIND.PRE_STEP7_WEBINAR, "start", -1, 1, 0, "conducting", cls.satsang_rung),
            (KIND.STEP7_PROCTORING, "start", 0, 1, 0, "supporting", cls.sps),
        ]
        for order, (kind, anchor, offset, days, per, role, training) in enumerate(rows):
            models.SupportJobTemplate.objects.create(
                program_type=cls.ieo, kind=kind, anchor=anchor, offset_days=offset, duration_days=days,
                participants_per_ishanga=per, seats=1, role=role, required_training=training, sort_order=order,
            )

    def ieo_on(self, start):
        row = scheduling.Row(centre=self.online, start=start, end=start + timedelta(days=1))
        return scheduling.create(self.ieo, [row], region=self.region)[0]

    def job(self, program, kind):
        return program.support_jobs.get(kind=kind)

    def seat(self, program, kind):
        return self.job(program, kind).seats.first()


class MakingJobsTests(SupportFixture):
    def test_adding_an_ieo_makes_its_four_jobs_on_the_right_days(self):
        program = self.ieo_on(date(2027, 3, 13))
        jobs = {job.kind: (job.start_date, job.end_date) for job in program.support_jobs.all()}
        self.assertEqual(jobs[KIND.WHATSAPP_GROUP], (date(2027, 3, 15), date(2027, 4, 23)))
        self.assertEqual(jobs[KIND.PRE_STEP7_GROUP], (date(2027, 3, 6), date(2027, 3, 12)))
        self.assertEqual(jobs[KIND.PRE_STEP7_WEBINAR], (date(2027, 3, 12), date(2027, 3, 12)))
        self.assertEqual(jobs[KIND.STEP7_PROCTORING], (date(2027, 3, 13), date(2027, 3, 13)))

    def test_job_seats_never_make_the_program_short(self):
        program = self.ieo_on(timezone.localdate() + timedelta(days=30))
        conducting = program.teacher_slots.get(support_job__isnull=True)
        models.Assignment.objects.create(teacher_slot=conducting, teacher=self.priya)
        self.assertTrue(program.is_fully_staffed)
        self.assertEqual(program.staffing_summary, "1/1")
        self.assertEqual(lifecycle.slot_facts(program), (1, 1, 1))

    def test_one_ishanga_per_thirty_participants_and_placed_seats_are_never_dropped(self):
        program = self.ieo_on(timezone.localdate() + timedelta(days=30))
        group = self.job(program, KIND.WHATSAPP_GROUP)
        self.assertEqual(support.resize(group, 75), 3)
        inviting.place(group.seats.order_by("pk").last(), self.rahul, ask_now=False)
        self.assertEqual(support.resize(group, 10), 1)
        self.assertTrue(group.seats.get().invitations.exists(), "the drafted seat is the one kept")

    def test_dates_moving_moves_the_jobs(self):
        program = self.ieo_on(date(2027, 3, 13))
        before = (program.start_date, program.end_date)
        program.start_date, program.end_date = date(2027, 3, 20), date(2027, 3, 21)
        program.save()
        editing.dates_changed(program, before)
        self.assertEqual(self.job(program, KIND.STEP7_PROCTORING).start_date, date(2027, 3, 20))

    def test_an_older_program_gets_its_jobs_from_a_button(self):
        program = models.Program.objects.create(
            program_type=self.ieo, centre=self.online, region=self.region, language=self.hindi,
            start_date=timezone.localdate() + timedelta(days=20), end_date=timezone.localdate() + timedelta(days=21),
        )
        self.client.force_login(self.staff_user)
        self.assertTrue(self.client.get(reverse("program_detail", args=[program.pk])).context["can_add_jobs"])
        self.client.post(reverse("add_jobs", args=[program.pk]))
        self.assertEqual(program.support_jobs.count(), 4)


class PlacingOnJobsTests(SupportFixture):
    def test_a_job_never_clashes_with_an_in_person_program(self):
        start = timezone.localdate() + timedelta(days=40)
        program = self.ieo_on(start)
        satsang = self.satsang_on(self.noida, start)
        models.Assignment.objects.create(teacher_slot=satsang.teacher_slots.get(role="supporting"), teacher=self.rahul)
        proctoring = self.seat(program, KIND.STEP7_PROCTORING)
        inviting.place(proctoring, self.rahul, ask_now=True).accept()
        other = self.satsang_on(self.gurugram, start + timedelta(days=1))
        self.assertEqual(inviting.blocks(self.rahul, other.teacher_slots.get(role="supporting")), "")

    def test_a_group_after_a_completed_program_can_still_be_filled_and_sent(self):
        program = self.ieo_on(timezone.localdate() - timedelta(days=2))
        program.status = models.Program.Status.COMPLETED
        program.save()
        invitation = inviting.place(self.seat(program, KIND.WHATSAPP_GROUP), self.rahul)
        self.assertTrue(invitation.is_draft)
        sent, problems = inviting.send_chosen([invitation])
        self.assertEqual(problems, [])
        invitation.refresh_from_db()
        self.assertGreater(invitation.deadline_at, timezone.now() + timedelta(hours=11))
        self.assertIn("40-day WhatsApp group", invitation.notifications.first().body)

    def test_a_day_away_matters_for_proctoring_but_not_a_forty_day_group(self):
        start = timezone.localdate() + timedelta(days=40)
        program = self.ieo_on(start)
        models.BlackoutDate.objects.create(teacher=self.rahul, start_date=start, end_date=start + timedelta(days=5))
        with self.assertRaisesMessage(ValueError, "marked those days away"):
            inviting.place(self.seat(program, KIND.STEP7_PROCTORING), self.rahul)
        inviting.place(self.seat(program, KIND.WHATSAPP_GROUP), self.rahul)

    def test_a_satsang_ishanga_can_proctor(self):
        program = self.ieo_on(timezone.localdate() + timedelta(days=40))
        names = [t.pk for t in self.seat(program, KIND.STEP7_PROCTORING).eligible_teachers()]
        self.assertIn(self.priya.pk, names)


class CountingTests(SupportFixture):
    def test_a_job_counts_online_in_the_month_it_starts(self):
        program = self.ieo_on(date(2026, 4, 25))
        group = self.seat(program, KIND.WHATSAPP_GROUP)  # 27 Apr to 5 Jun
        models.Assignment.objects.create(teacher_slot=group, teacher=self.rahul)
        year = progress.for_teacher(self.rahul, date(2026, 6, 15))
        self.assertTrue(year.months[0].met, "April, the month it starts")
        self.assertFalse(year.months[1].met)
        self.assertEqual(year.done, 0)

    def test_the_group_holder_gets_no_program_reminders_or_feedback_form(self):
        from core import feedback

        program = self.ieo_on(timezone.localdate() - timedelta(days=3))
        self.ieo.feedback_form = models.ProgramType.FeedbackForm.NOTE
        self.ieo.save()
        group = self.seat(program, KIND.WHATSAPP_GROUP)
        models.Assignment.objects.create(teacher_slot=group, teacher=self.rahul)
        self.assertNotIn(self.rahul.person, notify.program_audience(program))
        self.assertFalse(feedback.owed().filter(teacher=self.rahul).exists())

    def test_the_conducting_teacher_is_shown_in_the_group(self):
        program = self.ieo_on(timezone.localdate() + timedelta(days=30))
        models.Assignment.objects.create(
            teacher_slot=program.teacher_slots.get(support_job__isnull=True), teacher=self.priya
        )
        self.assertEqual(support.group_member(self.job(program, KIND.WHATSAPP_GROUP)), self.priya)
        self.assertIsNone(support.group_member(self.job(program, KIND.STEP7_PROCTORING)))


class ScreenTests(SupportFixture):
    def test_the_planner_lists_the_month_s_groups(self):
        start = timezone.localdate().replace(day=1) + timedelta(days=40)
        program = self.ieo_on(start)
        group = self.job(program, KIND.WHATSAPP_GROUP)
        self.client.force_login(self.staff_user)
        page = self.client.get(reverse("plan_jobs"), {"month": f"{group.start_date:%Y-%m}", "kind": "groups"})
        self.assertIn(group, [row["job"] for row in page.context["rows"]])
        step7 = self.client.get(reverse("plan_jobs"), {"month": f"{start:%Y-%m}", "kind": "step7"})
        self.assertEqual(
            {row["job"].kind for row in step7.context["rows"]}, {KIND.PRE_STEP7_WEBINAR, KIND.STEP7_PROCTORING}
        )

    def test_the_program_page_shows_jobs_to_staff_only(self):
        program = self.ieo_on(timezone.localdate() + timedelta(days=30))
        self.client.force_login(self.staff_user)
        page = self.client.get(reverse("program_detail", args=[program.pk]))
        self.assertEqual(len(page.context["jobs"]), 4)
        self.assertEqual(len(page.context["slots"]), 1, "the program's own seat only")

    def test_participants_resize_the_group(self):
        program = self.ieo_on(timezone.localdate() + timedelta(days=30))
        group = self.job(program, KIND.WHATSAPP_GROUP)
        self.client.force_login(self.staff_user)
        self.client.post(reverse("job_participants", args=[group.pk]), {"participants": "61"})
        self.assertEqual(group.seats.count(), 3)
