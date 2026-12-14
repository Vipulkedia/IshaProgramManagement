"""Who takes which seat on IE programs, and opt-in seats (docs/ie-staffing-plan-dec-2026.md).

Full-timers conduct; part-timers take every support seat and job. An IE program's first
Supporting seat is mostly a full-timer's, picked by hand; its extra Supporting seats and
practice correction support are opt-in for part-timers; IEO Supporting seats, Step 7
proctoring and the 40-day groups are filled by the part-time monthly plan.
"""

from datetime import date, timedelta

from django.contrib.auth.models import User
from django.urls import reverse
from django.utils import timezone

from core import inviting, models, optin, quarterplan, support, teacher_calendar
from core.autoplan import picker
from core.management.commands.apply_support_jobs import first_number, kind_of, listed_days
from core.tests_support import SupportFixture

KIND = models.JobKind


class IEFixture(SupportFixture):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        ie = models.ProgramCategory.objects.get(code="IE")
        cls.ie4d_training = models.Training.objects.get(code="IE_4D")
        cls.ie4d = models.ProgramType.objects.create(category=ie, name="IE 4D", default_language=cls.hindi)
        models.SlotTemplate.objects.create(program_type=cls.ie4d, role="conducting", required_training=cls.ie4d_training)
        models.SlotTemplate.objects.create(
            program_type=cls.ie4d, role="supporting", required_training=cls.sps, is_required=False,
            pool="full_time", sort_order=1,
        )
        models.SlotTemplate.objects.create(
            program_type=cls.ie4d, role="supporting", required_training=cls.sps, is_required=False,
            pool="part_time", opt_in=True, sort_order=2,
        )
        models.SupportJobTemplate.objects.create(
            program_type=cls.ie4d, kind=KIND.WHATSAPP_GROUP, anchor="end", offset_days=1, duration_days=40,
            seats=3, role="supporting", required_training=cls.sps,
        )
        models.SupportJobTemplate.objects.create(
            program_type=cls.ie4d, kind=KIND.PRACTICE_CORRECTION, anchor="end", offset_days=0, duration_days=1,
            seats=6, opt_in=True, role="practice_correction", required_training=cls.sps, sort_order=9,
        )
        cls.full_timer = cls.ishanga("Fatima Fulltime", cls.ie4d_training, cls.noida)
        cls.full_timer.commitment = models.Teacher.Commitment.FULL_TIME
        cls.full_timer.save()
        models.TeacherTraining.objects.create(teacher=cls.full_timer, training=cls.sps)

    def ie4d_on(self, start, centre=None):
        from core import scheduling

        row = scheduling.Row(centre=centre or self.noida, start=start, end=start + timedelta(days=3))
        return scheduling.create(self.ie4d, [row], region=self.region)[0]

    def program_seat(self, program, role, **extra):
        return program.teacher_slots.filter(support_job__isnull=True, role=role, **extra).order_by("sort_order").first()


class WhoIsListedTests(IEFixture):
    def test_a_support_seat_lists_part_timers_unless_asked_for_everyone(self):
        program = self.ie4d_on(timezone.localdate() + timedelta(days=40))
        extra = self.program_seat(program, "supporting", opt_in=True)
        names = [row["teacher"] for row in inviting.rank_candidates(extra)]
        self.assertIn(self.rahul, names)
        self.assertNotIn(self.full_timer, names)
        everyone = [row["teacher"] for row in inviting.rank_candidates(extra, everyone=True)]
        self.assertEqual(everyone[-1], self.full_timer, "the other group comes after")

    def test_the_first_ie_supporting_seat_lists_full_timers_first(self):
        program = self.ie4d_on(timezone.localdate() + timedelta(days=40))
        first = self.program_seat(program, "supporting", pool="full_time")
        self.assertEqual([row["teacher"] for row in inviting.rank_candidates(first)], [self.full_timer])
        rows = inviting.rank_candidates(first, everyone=True)
        self.assertEqual(rows[0]["teacher"], self.full_timer)
        self.assertIn(self.rahul, [row["teacher"] for row in rows])

    def test_conducting_is_for_anyone_with_the_training(self):
        program = self.ie4d_on(timezone.localdate() + timedelta(days=40))
        self.assertEqual(self.program_seat(program, "conducting").meant_for, "anyone")

    def test_the_pick_list_has_the_switch(self):
        program = self.ie4d_on(timezone.localdate() + timedelta(days=40))
        extra = self.program_seat(program, "supporting", opt_in=True)
        self.client.force_login(self.staff_user)
        page = self.client.get(reverse("slot_pick", args=[extra.pk]))
        self.assertEqual(page.context["pool"]["meant"], "part-timers")
        self.assertContains(page, "Show full-timers too")
        page = self.client.get(reverse("slot_pick", args=[extra.pk]), {"everyone": "1"})
        self.assertIn(self.full_timer, [row["teacher"] for row in page.context["candidates"]])


class OptInTests(IEFixture):
    def pc_seat(self, program):
        return program.support_jobs.get(kind=KIND.PRACTICE_CORRECTION).seats.order_by("pk").first()

    def test_a_part_timer_takes_a_seat_at_once_and_staffing_is_told(self):
        program = self.ie4d_on(timezone.localdate() + timedelta(days=40))
        seat = self.pc_seat(program)
        assignment = optin.take(self.rahul, seat.pk)
        self.assertEqual(assignment.teacher, self.rahul)
        self.assertEqual(assignment.invitation.response_channel, models.Invitation.Channel.PORTAL)
        self.assertTrue(models.Notification.objects.filter(kind=models.Notification.Kind.OPT_IN_TAKEN).exists())
        with self.assertRaisesMessage(ValueError, "Somebody has just taken that seat."):
            optin.take(self.priya, seat.pk)
        with self.assertRaisesMessage(ValueError, "You already have a seat on this."):
            optin.take(self.rahul, self.pc_seat(program).__class__.objects.filter(
                support_job=seat.support_job).exclude(pk=seat.pk).first().pk)

    def test_full_timers_cannot_opt_in(self):
        program = self.ie4d_on(timezone.localdate() + timedelta(days=40))
        with self.assertRaisesMessage(ValueError, "part-time"):
            optin.take(self.full_timer, self.pc_seat(program).pk)

    def test_a_planned_seat_cannot_be_taken(self):
        program = self.ie4d_on(timezone.localdate() + timedelta(days=40))
        group = program.support_jobs.get(kind=KIND.WHATSAPP_GROUP).seats.first()
        with self.assertRaisesMessage(ValueError, "not one you can take"):
            optin.take(self.rahul, group.pk)

    def test_practice_correction_support_is_in_person_so_it_clashes(self):
        start = timezone.localdate() + timedelta(days=40)
        program = self.ie4d_on(start)
        last_day = program.end_date
        satsang = self.satsang_on(self.gurugram, last_day)
        models.Assignment.objects.create(teacher_slot=satsang.teacher_slots.get(role="supporting"), teacher=self.rahul)
        with self.assertRaisesMessage(ValueError, "already on another program"):
            optin.take(self.rahul, self.pc_seat(program).pk)

    def test_two_whatsapp_groups_at_once_at_most(self):
        start = timezone.localdate() + timedelta(days=40)
        for n in range(2):
            program = self.ie4d_on(start + timedelta(days=n))
            seat = program.support_jobs.get(kind=KIND.WHATSAPP_GROUP).seats.first()
            models.Assignment.objects.create(teacher_slot=seat, teacher=self.rahul)
        ieo = self.ieo_on(start + timedelta(days=12))
        pre = ieo.support_jobs.get(kind=KIND.PRE_STEP7_GROUP)
        pre.seats.update(opt_in=True)
        self.assertEqual(optin.groups_at_once(self.rahul, pre.start_date, pre.end_date), 2)
        with self.assertRaisesMessage(ValueError, "already in 2 WhatsApp groups"):
            optin.take(self.rahul, pre.seats.first().pk)

    def test_still_empty_alerts_are_off_unless_a_region_turns_them_on(self):
        program = self.ie4d_on(timezone.localdate() + timedelta(days=10))
        self.assertEqual(optin.queue_empty_alerts(), 0, "opt-in seats are never a must")
        models.Setting.put("pt-opt-in-alert-days", "14")
        self.assertEqual(optin.queue_empty_alerts(), 2, "the extra Supporting seat, and the practice correction job")
        optin.queue_empty_alerts()
        self.assertEqual(models.Notification.objects.filter(kind=models.Notification.Kind.OPT_IN_EMPTY).count(), 2)


class CalendarTests(IEFixture):
    def rows(self, teacher):
        return teacher_calendar.programs_for(teacher, timezone.localdate())

    def test_a_full_timer_sees_an_ie_program_for_its_conducting_seat_only(self):
        program = self.ie4d_on(timezone.localdate() + timedelta(days=20))
        row = next(r for r in self.rows(self.full_timer) if r.program == program)
        self.assertEqual(row.state, teacher_calendar.OPEN)
        models.Assignment.objects.create(teacher_slot=self.program_seat(program, "conducting"), teacher=self.priya)
        row = next(r for r in self.rows(self.full_timer) if r.program == program)
        self.assertEqual(row.state, teacher_calendar.FULL, "the empty Supporting seat is not theirs to see")
        self.assertFalse([r for r in self.rows(self.full_timer) if r.job])

    def test_a_part_timer_sees_the_opt_in_seats_with_a_take_button(self):
        program = self.ie4d_on(timezone.localdate() + timedelta(days=20))
        rows = [r for r in self.rows(self.rahul) if r.program == program]
        main = next(r for r in rows if r.job is None)
        self.assertEqual(main.take, self.program_seat(program, "supporting", opt_in=True))
        job = next(r for r in rows if r.job)
        self.assertEqual(job.job.kind, KIND.PRACTICE_CORRECTION)
        self.assertEqual(job.days, [program.end_date])
        self.client.force_login(User.objects.create_user("rahul", "rahul@example.org", "pw"))
        login = models.Login.objects.create(user=User.objects.get(username="rahul"), person=self.rahul.person, role=models.Login.Role.TEACHER)
        self.assertTrue(login)
        self.client.post(reverse("my_calendar"), {"action": "take", "seat": job.take.pk})
        self.assertTrue(job.take.assignments.filter(teacher=self.rahul).exists())


class PlanTests(IEFixture):
    def test_the_monthly_plan_fills_the_planned_ieo_jobs_only(self):
        start = (timezone.localdate().replace(day=1) + timedelta(days=70)).replace(day=1)
        ieo = self.ieo_on(start)  # on the 1st: its Pre-Step 7 jobs fall the month before
        month = ieo.start_date.replace(day=1)
        seats = [seat for _, seat in picker.ie_seats(self.region, month)]
        kinds = {seat.support_job.kind for seat in seats}
        self.assertEqual(kinds, {KIND.STEP7_PROCTORING, KIND.WHATSAPP_GROUP})
        self.assertFalse(any(seat.support_job_id is None for seat in seats), "IEO has no seats of its own to plan")
        result = picker.fill_month(self.region, month)
        self.assertTrue(result.placed)
        self.assertTrue(all(i.auto_planned and i.teacher_slot.support_job_id for i in result.placed))

    def test_the_few_pocs_take_turns(self):
        first = self.ieo_on(timezone.localdate() + timedelta(days=60))
        second = self.ieo_on(timezone.localdate() + timedelta(days=90))
        proctor = first.support_jobs.get(kind=KIND.STEP7_PROCTORING).seats.first()
        models.Assignment.objects.create(teacher_slot=proctor, teacher=self.rahul)
        seat = second.support_jobs.get(kind=KIND.STEP7_PROCTORING).seats.first()
        run = picker.Run(self.region, seat.starts, programs=[])
        names = [p.teacher for p in run.candidates(second, seat)]
        self.assertEqual(names[-1], self.rahul, "who did the last one goes last")

    def test_a_group_seat_respects_two_at_once(self):
        start = timezone.localdate().replace(day=1) + timedelta(days=70)
        for n in range(2):
            program = self.ie4d_on(start - timedelta(days=10 + n))
            for seat in program.support_jobs.get(kind=KIND.WHATSAPP_GROUP).seats.all()[:1]:
                models.Assignment.objects.create(teacher_slot=seat, teacher=self.rahul)
        program = self.ie4d_on(start - timedelta(days=4))
        group = program.support_jobs.get(kind=KIND.WHATSAPP_GROUP)
        run = picker.Run(self.region, group.start_date, programs=[])
        profile = run.profiles[self.rahul.pk]
        self.assertEqual(picker.why_not_job(profile, program, group.seats.first()), "in their most WhatsApp groups at once")


class QuarterMoveTests(IEFixture):
    def test_dragging_a_seat_drafts_the_teacher(self):
        program = self.ie4d_on(timezone.localdate() + timedelta(days=60))
        seat = self.program_seat(program, "conducting")
        invitation = quarterplan.move(seat, self.full_timer)
        self.assertTrue(invitation.is_draft)
        self.assertEqual(invitation.why, "moved by hand")
        with self.assertRaisesMessage(ValueError, "does not hold IE 4D"):
            quarterplan.move(seat, self.rahul)


class SheetTests(IEFixture):
    def test_the_sheet_s_words_are_read_for_their_numbers(self):
        self.assertEqual(first_number("Default: 12, can be editable"), 12)
        self.assertEqual(kind_of("Shoonya Intensive Practice Correction Support"), KIND.PRACTICE_CORRECTION)
        self.assertEqual(kind_of("Step 7 proctoring POCs"), KIND.STEP7_POC)
        self.assertEqual(kind_of("Step 7 proctoring callers"), KIND.STEP7_PROCTORING)
        self.assertEqual(listed_days("supports a WA group 9 days before, 4 days before and 1 day before"), "-9,-4,-1")

    def test_a_few_days_job_is_needed_on_those_days_only(self):
        template = models.SupportJobTemplate.objects.get(program_type=self.ieo, kind=KIND.PRE_STEP7_GROUP)
        template.on_days = "-9,-4,-1"
        template.save()
        program = self.ieo_on(date(2027, 12, 19))
        job = program.support_jobs.get(kind=KIND.PRE_STEP7_GROUP)
        self.assertEqual(job.days, [date(2027, 12, 10), date(2027, 12, 15), date(2027, 12, 18)])
        self.assertEqual((job.start_date, job.end_date), (date(2027, 12, 10), date(2027, 12, 18)))


class AddTeacherTests(IEFixture):
    def form(self, **changes):
        data = {
            "full_name": "  Meera   Joshi ", "email": "Meera@Example.org", "whatsapp_number": "98100 12345",
            "commitment": "part_time", "serving_region": self.region.pk, "home_centre": self.noida.pk,
            "current_city": "Noida", "languages": [self.hindi.pk], "trainings": [self.sps.pk], "trained_on": "",
        }
        data.update(changes)
        return data

    def test_a_staffing_coordinator_adds_a_teacher_to_their_region(self):
        self.client.force_login(self.staff_user)
        self.assertContains(self.client.get(reverse("teacher_list")), "Add a teacher")
        page = self.client.post(reverse("teacher_add"), self.form())
        teacher = models.Teacher.objects.get(person__full_name="Meera Joshi")
        self.assertRedirects(page, reverse("teacher_detail", args=[teacher.pk]))
        self.assertEqual(teacher.person.email, "meera@example.org")
        self.assertEqual(teacher.person.whatsapp_number, "+919810012345")
        self.assertEqual((teacher.serving_region, teacher.home_centre), (self.region, self.noida))
        self.assertTrue(teacher.experienced_override, "no recent training date: long-standing")
        self.assertEqual(list(teacher.trainings.all()), [self.sps])

    def test_a_recent_training_date_makes_them_newly_trained(self):
        self.client.force_login(self.staff_user)
        day = timezone.localdate() - timedelta(days=20)
        self.client.post(reverse("teacher_add"), self.form(trainings=[self.sps.pk, self.satsang_rung.pk], trained_on=day.isoformat()))
        teacher = models.Teacher.objects.get(person__full_name="Meera Joshi")
        self.assertFalse(teacher.experienced_override)
        self.assertEqual(teacher.training_records.get(training=self.satsang_rung).trained_on, day)
        self.assertIsNone(teacher.training_records.get(training=self.sps).trained_on)

    def test_nobody_is_added_twice(self):
        self.client.force_login(self.staff_user)
        page = self.client.post(reverse("teacher_add"), self.form(email="rahul@example.org"))
        self.assertContains(page, "Rahul Verma is already on file")
        self.assertEqual(page.context["already_teacher"], self.rahul)
        self.assertFalse(models.Person.objects.filter(full_name="Meera Joshi").exists())

    def test_a_part_timer_needs_a_home_centre_and_somebody_needs_a_way_to_reach_them(self):
        self.client.force_login(self.staff_user)
        page = self.client.post(reverse("teacher_add"), self.form(home_centre="", email="", whatsapp_number=""))
        self.assertContains(page, "Give an email or a phone number")
        self.assertFalse(models.Person.objects.filter(full_name="Meera Joshi").exists())

    def test_only_a_region_of_their_own(self):
        other = models.Region.objects.exclude(pk=self.region.pk).first()
        self.client.force_login(self.staff_user)
        self.client.post(reverse("teacher_add"), self.form(serving_region=other.pk))
        self.assertFalse(models.Person.objects.filter(full_name="Meera Joshi").exists())

    def test_a_teacher_cannot_add_teachers(self):
        self.client.force_login(self.rep_user)
        self.assertNotEqual(self.client.get(reverse("teacher_add")).status_code, 200)


class GroupAlertTests(IEFixture):
    def test_an_empty_group_seat_a_week_before_emails_staffing_once(self):
        program = self.ie4d_on(timezone.localdate() + timedelta(days=2))  # group starts in 6 days
        group = program.support_jobs.get(kind=KIND.WHATSAPP_GROUP)
        self.assertLessEqual((group.start_date - timezone.localdate()).days, 7)
        self.assertEqual(optin.queue_group_alerts(), 1)
        optin.queue_group_alerts()
        rows = models.Notification.objects.filter(kind=models.Notification.Kind.GROUP_EMPTY)
        self.assertEqual(rows.count(), 1, "once per group and coordinator")
        self.assertIn("3 seat(s)", rows.first().subject)

    def test_a_full_group_or_one_far_off_is_not_flagged(self):
        far = self.ie4d_on(timezone.localdate() + timedelta(days=30))
        self.assertEqual(optin.queue_group_alerts(), 0)
        near = self.ie4d_on(timezone.localdate() + timedelta(days=2))
        for seat, teacher in zip(near.support_jobs.get(kind=KIND.WHATSAPP_GROUP).seats.all(), [self.rahul, self.priya, self.vikram]):
            models.Assignment.objects.create(teacher_slot=seat, teacher=teacher)
        self.assertEqual(optin.queue_group_alerts(), 0)
