"""Tests for the rules the scheduling system depends on being right.

These cover the domain decisions that are expensive to get wrong: who is eligible to
teach what, how invitation deadlines are computed, and how milestone due dates fall out
of a program's category.

Reaching people — channels, the message queue, the invitation cycle end to end, and the
Telegram bot — is covered in `tests_notifications.py`.
"""

from datetime import date, datetime, timedelta

from django.contrib.auth.models import User
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from core import inviting, models


class TrainingEligibilityTests(TestCase):
    """The progression cascades; formats, add-ons and HY certification do not."""

    @classmethod
    def setUpTestData(cls):
        call_command("seed_reference", verbosity=0)
        cls.sps = models.Training.objects.get(code="SPS")
        cls.satsang = models.Training.objects.get(code="SATSANG")
        cls.iec = models.Training.objects.get(code="IEC")
        cls.ie_4d = models.Training.objects.get(code="IE_4D")
        cls.ie_7d = models.Training.objects.get(code="IE_7D")
        cls.devi = models.Training.objects.get(code="DEVI_SEVAKA")
        cls.guru_pooja = models.Training.objects.get(code="GURU_POOJA")
        cls.hyt = models.Training.objects.get(code="HYT")

    def make_teacher(self, name, training_codes):
        person = models.Person.objects.create(full_name=name)
        teacher = models.Teacher.objects.create(person=person)
        for code in training_codes:
            models.TeacherTraining.objects.create(
                teacher=teacher, training=models.Training.objects.get(code=code)
            )
        return teacher

    def test_progression_cascades_downward(self):
        """The region's rule: an IE 7D teacher may conduct anything from SPS upwards."""
        teacher = self.make_teacher("IE 7D Ishanga", ["IE_7D"])
        self.assertTrue(teacher.qualifies_for(self.ie_7d))
        self.assertTrue(teacher.qualifies_for(self.ie_4d))
        self.assertTrue(teacher.qualifies_for(self.iec))
        self.assertTrue(teacher.qualifies_for(self.satsang))
        self.assertTrue(teacher.qualifies_for(self.sps))

    def test_progression_does_not_cascade_upward(self):
        """And the other half: a Satsang teacher stops at Satsang."""
        teacher = self.make_teacher("Satsang only", ["SATSANG"])
        self.assertTrue(teacher.qualifies_for(self.satsang))
        self.assertTrue(teacher.qualifies_for(self.sps))
        self.assertFalse(teacher.qualifies_for(self.iec))
        self.assertFalse(teacher.qualifies_for(self.ie_7d))

    def test_completion_does_not_imply_the_longer_formats(self):
        completion_only = self.make_teacher("Completion only", ["IEC"])
        self.assertTrue(completion_only.qualifies_for(self.iec))
        self.assertFalse(completion_only.qualifies_for(self.ie_4d))
        self.assertFalse(completion_only.qualifies_for(self.ie_7d))

    def test_every_ie_format_sits_on_the_progression(self):
        """IEO, IEW and IEC are one program run three ways, so IE Completion covers all.

        There is no separate IEO or IEW qualification to hold, which is why the top of
        the progression admits somebody to every IE format there is.
        """
        self.assertFalse(models.Training.objects.filter(code__in=["IEO", "IEW", "IE_8D"]).exists())
        senior = self.make_teacher("IE 7D Ishanga", ["IE_7D"])
        self.assertTrue(senior.qualifies_for(self.iec))

    def test_standalone_qualifications_are_checked_exactly(self):
        """Devi Sevaka is on no progression — the top rung does not confer it."""
        senior = self.make_teacher("IE 7D, no Devi", ["IE_7D"])
        self.assertFalse(senior.qualifies_for(self.devi))
        self.assertTrue(self.make_teacher("Devi Sevaka", ["DEVI_SEVAKA"]).qualifies_for(self.devi))

    def test_addons_never_cascade(self):
        ishanga = self.make_teacher("No add-ons", ["IEC"])
        with_addon = self.make_teacher("With Guru Pooja", ["IEC", "GURU_POOJA"])
        self.assertFalse(ishanga.qualifies_for(self.guru_pooja))
        self.assertTrue(with_addon.qualifies_for(self.guru_pooja))

    def test_hy_certification_is_separate_from_the_progression(self):
        ishanga = self.make_teacher("Ishanga", ["IEC"])
        hy_teacher = self.make_teacher("HY teacher", ["HYT"])
        self.assertFalse(ishanga.qualifies_for(self.hyt))
        self.assertFalse(hy_teacher.qualifies_for(self.satsang))

    def test_a_person_can_hold_both_hy_and_a_progression_rung(self):
        both = self.make_teacher("Both", ["IEC", "HYT"])
        self.assertTrue(both.qualifies_for(self.hyt))
        self.assertTrue(both.qualifies_for(self.satsang))
        self.assertTrue(both.is_ishanga)
        self.assertTrue(both.is_hatha_yoga_teacher)


class SlotEligibilityTests(TestCase):
    """Language is a hard gate; geography is not."""

    @classmethod
    def setUpTestData(cls):
        call_command("seed_reference", verbosity=0)
        cls.region = models.Region.objects.get(name="Delhi/UP")
        cls.near = models.Centre.objects.create(region=cls.region, name="Gurugram")
        cls.far = models.Centre.objects.create(region=cls.region, name="Kanpur")
        cls.hindi = models.Language.objects.get(name="Hindi")
        cls.english = models.Language.objects.get(name="English")
        cls.satsang = models.Training.objects.get(code="SATSANG")

        category = models.ProgramCategory.objects.get(code="SADHANA_SUPPORT")
        cls.program_type = models.ProgramType.objects.create(
            category=category, name="Monthly Satsang"
        )
        cls.program = models.Program.objects.create(
            program_type=cls.program_type,
            centre=cls.near,
            language=cls.hindi,
            start_date=date(2026, 9, 1),
            end_date=date(2026, 9, 1),
        )
        cls.slot = models.TeacherSlot.objects.create(
            program=cls.program,
            role=models.TeacherSlot.Role.CONDUCTING,
            required_training=cls.satsang,
        )

    def make_teacher(self, name, codes, languages, centre):
        person = models.Person.objects.create(full_name=name)
        teacher = models.Teacher.objects.create(person=person, home_centre=centre)
        for code in codes:
            models.TeacherTraining.objects.create(
                teacher=teacher, training=models.Training.objects.get(code=code)
            )
        teacher.languages.set(languages)
        return teacher

    def test_wrong_language_is_excluded(self):
        self.make_teacher("English only", ["SATSANG"], [self.english], self.near)
        self.assertEqual(list(self.slot.eligible_teachers()), [])

    def test_under_qualified_is_excluded(self):
        self.make_teacher("SPS only", ["SPS"], [self.hindi], self.near)
        self.assertEqual(list(self.slot.eligible_teachers()), [])

    def test_distant_teacher_is_still_eligible(self):
        far_teacher = self.make_teacher("Far", ["SATSANG"], [self.hindi], self.far)
        self.assertIn(far_teacher, self.slot.eligible_teachers())

    def test_higher_rung_is_eligible_for_a_lower_slot(self):
        senior = self.make_teacher("IE Ishanga", ["IEC"], [self.hindi], self.far)
        self.assertIn(senior, self.slot.eligible_teachers())

    def test_inactive_teacher_is_excluded(self):
        teacher = self.make_teacher("Inactive", ["SATSANG"], [self.hindi], self.near)
        teacher.is_active = False
        teacher.save(update_fields=["is_active"])
        self.assertNotIn(teacher, self.slot.eligible_teachers())


class InvitationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_reference", verbosity=0)
        region = models.Region.objects.get(name="Delhi/UP")
        centre = models.Centre.objects.create(region=region, name="Noida")
        category = models.ProgramCategory.objects.get(code="IE")
        program_type = models.ProgramType.objects.create(category=category, name="IEW - Hindi")
        cls.program = models.Program.objects.create(
            program_type=program_type,
            centre=centre,
            start_date=date(2026, 12, 1),
            end_date=date(2026, 12, 2),
        )
        cls.slot = models.TeacherSlot.objects.create(
            program=cls.program, role=models.TeacherSlot.Role.CONDUCTING
        )
        cls.teacher_a = cls.make_teacher("Teacher A")
        cls.teacher_b = cls.make_teacher("Teacher B")

    @staticmethod
    def make_teacher(name):
        person = models.Person.objects.create(full_name=name)
        return models.Teacher.objects.create(person=person)

    def test_deadline_is_seven_days_when_the_program_is_far_off(self):
        sent = timezone.make_aware(datetime(2026, 10, 1, 9, 0))
        deadline = models.Invitation.compute_deadline(date(2026, 12, 1), sent_at=sent)
        self.assertEqual(deadline, sent + timedelta(days=7))

    def test_deadline_never_falls_inside_the_two_day_lead(self):
        sent = timezone.make_aware(datetime(2026, 11, 27, 9, 0))
        deadline = models.Invitation.compute_deadline(date(2026, 12, 1), sent_at=sent)
        self.assertEqual(deadline.date(), date(2026, 11, 29))
        self.assertLess(deadline, sent + timedelta(days=7))

    def test_a_last_minute_ask_still_gets_twelve_hours(self):
        # The day before: the two-day cutoff has already gone by. Without a floor the
        # invitation would expire the moment it was sent.
        sent = timezone.make_aware(datetime(2026, 11, 30, 9, 0))
        deadline = models.Invitation.compute_deadline(date(2026, 12, 1), sent_at=sent)
        self.assertEqual(deadline, sent + timedelta(hours=12))

    def test_a_same_day_ask_runs_to_the_end_of_the_first_day_at_most(self):
        sent = timezone.make_aware(datetime(2026, 12, 1, 18, 0))
        deadline = models.Invitation.compute_deadline(date(2026, 12, 1), sent_at=sent)
        self.assertGreater(deadline, sent)
        self.assertEqual(timezone.localtime(deadline).date(), date(2026, 12, 1))

    def test_an_invitation_for_tomorrow_is_open_when_sent(self):
        program = self.slot.program
        program.start_date = program.end_date = timezone.localdate() + timedelta(days=1)
        program.save()
        invitation = models.Invitation.objects.create(
            teacher_slot=self.slot, teacher=self.teacher_a, status=models.Invitation.Status.DRAFT
        )
        inviting.send(invitation)
        invitation.refresh_from_db()
        self.assertTrue(invitation.is_open)
        self.assertGreater(invitation.deadline_at, timezone.now())

    def test_only_one_invitation_may_be_pending_per_slot(self):
        models.Invitation.objects.create(teacher_slot=self.slot, teacher=self.teacher_a)
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                models.Invitation.objects.create(teacher_slot=self.slot, teacher=self.teacher_b)

    def test_declining_frees_the_slot_for_the_next_candidate(self):
        first = models.Invitation.objects.create(teacher_slot=self.slot, teacher=self.teacher_a)
        first.decline()
        second = models.Invitation.objects.create(teacher_slot=self.slot, teacher=self.teacher_b)
        self.assertEqual(second.status, models.Invitation.Status.PENDING)

    def test_accepting_creates_the_assignment(self):
        invitation = models.Invitation.objects.create(
            teacher_slot=self.slot, teacher=self.teacher_a
        )
        assignment = invitation.accept()
        self.assertEqual(self.slot.assigned_teacher, self.teacher_a)
        self.assertEqual(assignment.invitation, invitation)
        self.assertTrue(self.program.is_fully_staffed)

    def test_next_candidate_skips_teachers_already_invited(self):
        models.ShortlistEntry.objects.create(
            teacher_slot=self.slot, teacher=self.teacher_a, rank=1
        )
        models.ShortlistEntry.objects.create(
            teacher_slot=self.slot, teacher=self.teacher_b, rank=2
        )
        invitation = models.Invitation.objects.create(
            teacher_slot=self.slot, teacher=self.teacher_a
        )
        invitation.decline()
        self.assertEqual(invitation.next_shortlist_candidate().teacher, self.teacher_b)


class StageDeadlineTests(TestCase):
    """Due dates come from the program's category, so IE and Satsang differ."""

    @classmethod
    def setUpTestData(cls):
        call_command("seed_reference", verbosity=0)
        cls.region = models.Region.objects.get(name="Delhi/UP")
        cls.centre = models.Centre.objects.create(region=cls.region, name="Dwarka")

    def make_program(self, category_code, start):
        category = models.ProgramCategory.objects.get(code=category_code)
        program_type = models.ProgramType.objects.create(
            category=category, name=f"Type for {category_code}"
        )
        return models.Program.objects.create(
            program_type=program_type,
            centre=self.centre,
            start_date=start,
            end_date=start,
        )

    def test_ie_venue_confirmation_is_due_ten_weeks_ahead(self):
        program = self.make_program("IE", date(2026, 12, 1))
        models.create_stage_statuses(program)
        status = program.stage_statuses.get(process_stage__code="venue_confirmation")
        self.assertEqual(status.due_date, date(2026, 12, 1) - timedelta(weeks=10))

    def test_sadhana_support_runs_a_compressed_cycle(self):
        """Short programs want the venue four weeks ahead and the teachers three."""
        program = self.make_program("SADHANA_SUPPORT", date(2026, 12, 1))
        models.create_stage_statuses(program)
        due = {
            row.process_stage.code: row.due_date
            for row in program.stage_statuses.select_related("process_stage")
        }
        start = date(2026, 12, 1)
        self.assertEqual(due["venue_confirmation"], start - timedelta(weeks=4))
        self.assertEqual(due["teachers_invited"], start - timedelta(weeks=3))
        self.assertEqual(due["teachers_confirmed"], start - timedelta(weeks=3))

    def test_a_past_due_pending_stage_is_overdue(self):
        program = self.make_program("IE", timezone.localdate() + timedelta(days=7))
        models.create_stage_statuses(program)
        status = program.stage_statuses.get(process_stage__code="venue_confirmation")
        self.assertTrue(status.is_overdue)

    def test_completing_a_stage_clears_the_overdue_flag(self):
        program = self.make_program("IE", timezone.localdate() + timedelta(days=7))
        models.create_stage_statuses(program)
        status = program.stage_statuses.get(process_stage__code="venue_confirmation")
        status.mark_done()
        self.assertFalse(status.is_overdue)

    def test_a_category_with_no_rules_carries_no_deadlines(self):
        """Calendar markers get no milestones, so nothing chases a date nobody owns."""
        category = models.ProgramCategory.objects.get(code="EVENTS")
        category.deadline_rules.all().delete()
        program = self.make_program("EVENTS", date(2026, 12, 25))
        models.create_stage_statuses(program)
        self.assertEqual(program.stage_statuses.count(), 0)


class VenueSuitabilityTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_reference", verbosity=0)
        region = models.Region.objects.get(name="Delhi/UP")
        cls.centre = models.Centre.objects.create(region=region, name="Faridabad")
        cls.hall = models.Facility.objects.get(name="Hall")
        cls.kitchen = models.Facility.objects.get(name="Kitchen area")
        category = models.ProgramCategory.objects.get(code="IE")
        cls.program_type = models.ProgramType.objects.create(category=category, name="IE 4D")
        cls.program_type.required_facilities.set([cls.hall, cls.kitchen])

    def test_venue_missing_a_required_facility_does_not_suit(self):
        venue = models.Venue.objects.create(centre=self.centre, name="Small hall")
        venue.facilities.set([self.hall])
        self.assertFalse(venue.suits(self.program_type))

    def test_venue_with_every_required_facility_suits(self):
        venue = models.Venue.objects.create(centre=self.centre, name="Full hall")
        venue.facilities.set([self.hall, self.kitchen])
        self.assertTrue(venue.suits(self.program_type))

    def test_capacity_is_respected_when_a_headcount_is_given(self):
        venue = models.Venue.objects.create(
            centre=self.centre, name="Capped hall", hall_capacity=40
        )
        venue.facilities.set([self.hall, self.kitchen])
        self.assertTrue(venue.suits(self.program_type, 30))
        self.assertFalse(venue.suits(self.program_type, 100))


class ProgramTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_reference", verbosity=0)
        region = models.Region.objects.get(name="Delhi/UP")
        cls.centre = models.Centre.objects.create(region=region, name="Agra")
        category = models.ProgramCategory.objects.get(code="HY")
        cls.program_type = models.ProgramType.objects.create(
            category=category, name="Surya Kriya"
        )

    def test_sessions_are_created_one_per_day(self):
        program = models.Program.objects.create(
            program_type=self.program_type,
            centre=self.centre,
            start_date=date(2026, 4, 2),
            end_date=date(2026, 4, 5),
        )
        program.create_sessions()
        self.assertEqual(program.sessions.count(), 4)
        self.assertEqual(program.duration_days, 4)

    def test_slots_are_copied_from_the_program_type_template(self):
        satsang = models.Training.objects.get(code="SATSANG")
        models.SlotTemplate.objects.create(
            program_type=self.program_type,
            role=models.SlotTemplate.Role.CONDUCTING,
            required_training=satsang,
            sort_order=0,
        )
        models.SlotTemplate.objects.create(
            program_type=self.program_type,
            role=models.SlotTemplate.Role.SUPPORTING,
            sort_order=1,
        )
        program = models.Program.objects.create(
            program_type=self.program_type,
            centre=self.centre,
            start_date=date(2026, 4, 2),
            end_date=date(2026, 4, 2),
        )
        program.create_slots_from_template()
        self.assertEqual(program.teacher_slots.count(), 2)
        conducting = program.teacher_slots.get(role=models.TeacherSlot.Role.CONDUCTING)
        self.assertEqual(conducting.required_training, satsang)

    def test_staffing_summary_counts_filled_slots(self):
        program = models.Program.objects.create(
            program_type=self.program_type,
            centre=self.centre,
            start_date=date(2026, 4, 2),
            end_date=date(2026, 4, 2),
        )
        slot_one = models.TeacherSlot.objects.create(
            program=program, role=models.TeacherSlot.Role.CONDUCTING
        )
        models.TeacherSlot.objects.create(
            program=program, role=models.TeacherSlot.Role.SUPPORTING
        )
        person = models.Person.objects.create(full_name="Someone")
        teacher = models.Teacher.objects.create(person=person)
        models.Assignment.objects.create(teacher_slot=slot_one, teacher=teacher)
        self.assertEqual(program.staffing_summary, "1/2")
        self.assertFalse(program.is_fully_staffed)


class DashboardTests(TestCase):
    """The board must show work that is still actionable, and nothing else."""

    @classmethod
    def setUpTestData(cls):
        call_command("seed_reference", verbosity=0)
        region = models.Region.objects.get(name="Delhi/UP")
        cls.centre = models.Centre.objects.create(region=region, name="Noida")
        category = models.ProgramCategory.objects.get(code="IE")
        cls.program_type = models.ProgramType.objects.create(
            category=category, name="IEW - Hindi"
        )
        cls.user = User.objects.create_superuser("coordinator", "coordinator@example.org", "x")

    def make_program(self, start, status=models.Program.Status.PLANNED):
        program = models.Program.objects.create(
            program_type=self.program_type,
            centre=self.centre,
            start_date=start,
            end_date=start,
            status=status,
        )
        models.create_stage_statuses(program)
        return program

    def test_signed_out_visitors_are_sent_to_sign_in(self):
        response = self.client.get(reverse("dashboard"))
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login/", response.headers["Location"])

    def test_future_program_with_a_passed_milestone_shows_as_overdue(self):
        self.client.force_login(self.user)
        self.make_program(timezone.localdate() + timedelta(days=7))
        response = self.client.get(reverse("dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertGreater(len(response.context["overdue"]), 0)

    def test_milestones_of_past_programs_are_not_shown(self):
        self.client.force_login(self.user)
        self.make_program(timezone.localdate() - timedelta(days=30))
        response = self.client.get(reverse("dashboard"))
        self.assertEqual(len(response.context["overdue"]), 0)
        self.assertEqual(len(response.context["soon"]), 0)

    def test_cancelled_programs_are_not_shown(self):
        self.client.force_login(self.user)
        self.make_program(
            timezone.localdate() + timedelta(days=7), models.Program.Status.CANCELLED
        )
        response = self.client.get(reverse("dashboard"))
        self.assertEqual(len(response.context["overdue"]), 0)

    def test_marking_a_milestone_done_removes_it_from_the_board(self):
        self.client.force_login(self.user)
        program = self.make_program(timezone.localdate() + timedelta(days=7))
        stage = program.stage_statuses.get(process_stage__code="venue_confirmation")

        self.client.post(reverse("toggle_stage", args=[stage.pk]))
        stage.refresh_from_db()
        self.assertEqual(stage.status, models.ProgramStageStatus.Status.DONE)
        self.assertIsNotNone(stage.completed_at)

        response = self.client.get(reverse("dashboard"))
        shown = [row.pk for row in response.context["overdue"] + response.context["soon"]]
        self.assertNotIn(stage.pk, shown)

    def test_marking_done_can_be_undone(self):
        self.client.force_login(self.user)
        program = self.make_program(timezone.localdate() + timedelta(days=7))
        stage = program.stage_statuses.get(process_stage__code="weblisting")
        self.client.post(reverse("toggle_stage", args=[stage.pk]))
        self.client.post(reverse("toggle_stage", args=[stage.pk]))
        stage.refresh_from_db()
        self.assertEqual(stage.status, models.ProgramStageStatus.Status.PENDING)
        self.assertIsNone(stage.completed_at)

    def test_program_list_filters_by_centre_and_search(self):
        self.client.force_login(self.user)
        self.make_program(timezone.localdate() + timedelta(days=20))
        other = models.Centre.objects.create(
            region=models.Region.objects.get(name="Delhi/UP"), name="Agra"
        )
        response = self.client.get(reverse("program_list"), {"centre": other.pk})
        self.assertEqual(response.context["total"], 0)
        response = self.client.get(reverse("program_list"), {"centre": self.centre.pk})
        self.assertEqual(response.context["total"], 1)
        response = self.client.get(reverse("program_list"), {"q": "nothing matches this"})
        self.assertEqual(response.context["total"], 0)

    def test_program_detail_renders(self):
        self.client.force_login(self.user)
        program = self.make_program(timezone.localdate() + timedelta(days=20))
        response = self.client.get(reverse("program_detail", args=[program.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "IEW - Hindi")

    def test_teacher_list_renders(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("teacher_list"))
        self.assertEqual(response.status_code, 200)


class TeacherDetailTests(TestCase):
    """A teacher's page answers "what have they got coming up", and only that."""

    @classmethod
    def setUpTestData(cls):
        call_command("seed_reference", verbosity=0)
        region = models.Region.objects.get(name="Delhi/UP")
        cls.centre = models.Centre.objects.create(region=region, name="Noida")
        cls.program_type = models.ProgramType.objects.create(
            category=models.ProgramCategory.objects.get(code="IE"), name="IEW - Hindi"
        )
        cls.user = User.objects.create_superuser("coordinator", "coordinator@example.org", "x")
        person = models.Person.objects.create(full_name="Asha Verma")
        cls.teacher = models.Teacher.objects.create(person=person, home_centre=cls.centre)

    def assign(self, start, withdrawn=False):
        """Put the teacher on a program starting on ``start``."""
        program = models.Program.objects.create(
            program_type=self.program_type,
            centre=self.centre,
            start_date=start,
            end_date=start,
        )
        slot = models.TeacherSlot.objects.create(
            program=program, role=models.TeacherSlot.Role.CONDUCTING
        )
        models.Assignment.objects.create(
            teacher_slot=slot,
            teacher=self.teacher,
            withdrawn_at=timezone.now() if withdrawn else None,
        )
        return program

    def test_signed_out_visitors_are_sent_to_sign_in(self):
        response = self.client.get(reverse("teacher_detail", args=[self.teacher.pk]))
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login/", response.headers["Location"])

    def test_upcoming_and_past_are_separated(self):
        self.client.force_login(self.user)
        future = self.assign(timezone.localdate() + timedelta(days=30))
        history = self.assign(timezone.localdate() - timedelta(days=30))

        response = self.client.get(reverse("teacher_detail", args=[self.teacher.pk]))
        self.assertEqual(response.status_code, 200)
        upcoming = [a.teacher_slot.program_id for a in response.context["upcoming"]]
        past = [a.teacher_slot.program_id for a in response.context["past"]]
        self.assertEqual(upcoming, [future.pk])
        self.assertEqual(past, [history.pk])

    def test_a_program_starting_today_still_counts_as_upcoming(self):
        self.client.force_login(self.user)
        today = self.assign(timezone.localdate())
        response = self.client.get(reverse("teacher_detail", args=[self.teacher.pk]))
        upcoming = [a.teacher_slot.program_id for a in response.context["upcoming"]]
        self.assertEqual(upcoming, [today.pk])

    def test_withdrawn_assignments_are_not_their_programs_any_more(self):
        self.client.force_login(self.user)
        self.assign(timezone.localdate() + timedelta(days=30), withdrawn=True)
        response = self.client.get(reverse("teacher_detail", args=[self.teacher.pk]))
        self.assertEqual(response.context["upcoming"], [])
        self.assertEqual(response.context["past_total"], 0)

    def test_upcoming_programs_are_listed_soonest_first(self):
        self.client.force_login(self.user)
        later = self.assign(timezone.localdate() + timedelta(days=60))
        sooner = self.assign(timezone.localdate() + timedelta(days=10))
        response = self.client.get(reverse("teacher_detail", args=[self.teacher.pk]))
        order = [a.teacher_slot.program_id for a in response.context["upcoming"]]
        self.assertEqual(order, [sooner.pk, later.pk])

    def test_a_teacher_with_nothing_booked_still_renders(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("teacher_detail", args=[self.teacher.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Asha Verma")
        self.assertContains(response, "Nothing coming up")

    def test_the_roster_links_to_the_page_rather_than_the_admin(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("teacher_list"))
        self.assertContains(
            response, reverse("teacher_detail", args=[self.teacher.pk])
        )


class AdminProgramCreationTests(TestCase):
    """A program added by hand must end up the same shape as an imported one.

    Days, teacher slots and milestones are three separate calls. Miss the milestones
    and the program is invisible on the board, because the board is a query over them.
    """

    @classmethod
    def setUpTestData(cls):
        call_command("seed_reference", verbosity=0)
        region = models.Region.objects.get(name="Delhi/UP")
        cls.centre = models.Centre.objects.create(region=region, name="Noida")
        cls.program_type = models.ProgramType.objects.create(
            category=models.ProgramCategory.objects.get(code="IE"), name="IEW - Hindi"
        )
        models.SlotTemplate.objects.create(
            program_type=cls.program_type,
            role=models.TeacherSlot.Role.CONDUCTING,
            required_training=models.Training.objects.get(code="IEC"),
        )
        cls.user = User.objects.create_superuser("steward", "s@example.org", "x")

    def add_program(self, start, days=2):
        """Create a program the way the back office does — through the admin form."""
        end = start + timedelta(days=days - 1)
        return self.client.post(
            reverse("admin:core_program_add"),
            {
                "program_type": self.program_type.pk,
                "centre": self.centre.pk,
                "start_date": start.isoformat(),
                "end_date": end.isoformat(),
                "status": models.Program.Status.PLANNED,
                "asaan_status": models.Program.AsaanStatus.NOT_SCHEDULED,
                # empty inline management forms
                "teacher_slots-TOTAL_FORMS": "0", "teacher_slots-INITIAL_FORMS": "0",
                "sessions-TOTAL_FORMS": "0", "sessions-INITIAL_FORMS": "0",
                "coordinators-TOTAL_FORMS": "0", "coordinators-INITIAL_FORMS": "0",
                "stage_statuses-TOTAL_FORMS": "0", "stage_statuses-INITIAL_FORMS": "0",
                "registration-TOTAL_FORMS": "0", "registration-INITIAL_FORMS": "0",
            },
        )

    def test_a_program_added_in_the_admin_gets_days_slots_and_milestones(self):
        self.client.force_login(self.user)
        start = timezone.localdate() + timedelta(days=120)
        self.add_program(start, days=3)

        program = models.Program.objects.get(start_date=start)
        self.assertEqual(program.sessions.count(), 3)
        self.assertEqual(program.teacher_slots.count(), 1)
        self.assertGreater(program.stage_statuses.count(), 0)

    def test_a_program_added_in_the_admin_reaches_the_board(self):
        self.client.force_login(self.user)
        start = timezone.localdate() + timedelta(days=1)
        self.add_program(start)

        response = self.client.get(reverse("dashboard"))
        rows = response.context["overdue"] + response.context["soon"]
        self.assertIn(
            models.Program.objects.get(start_date=start).pk,
            [row.program_id for row in rows],
        )

    def test_moving_the_start_date_moves_outstanding_milestones(self):
        self.client.force_login(self.user)
        start = timezone.localdate() + timedelta(days=200)
        self.add_program(start)
        program = models.Program.objects.get(start_date=start)
        stage = program.stage_statuses.get(process_stage__code="venue_confirmation")
        original_due = stage.due_date

        moved_start = start + timedelta(days=14)
        self.client.post(
            reverse("admin:core_program_change", args=[program.pk]),
            {
                "program_type": self.program_type.pk,
                "centre": self.centre.pk,
                "start_date": moved_start.isoformat(),
                "end_date": moved_start.isoformat(),
                "status": models.Program.Status.PLANNED,
                "asaan_status": models.Program.AsaanStatus.NOT_SCHEDULED,
                "teacher_slots-TOTAL_FORMS": "0", "teacher_slots-INITIAL_FORMS": "1",
                "sessions-TOTAL_FORMS": "0", "sessions-INITIAL_FORMS": "1",
                "coordinators-TOTAL_FORMS": "0", "coordinators-INITIAL_FORMS": "0",
                "stage_statuses-TOTAL_FORMS": "0",
                "stage_statuses-INITIAL_FORMS": str(program.stage_statuses.count()),
                "registration-TOTAL_FORMS": "0", "registration-INITIAL_FORMS": "0",
            },
        )
        stage.refresh_from_db()
        self.assertEqual(stage.due_date, original_due + timedelta(days=14))

    def test_a_completed_milestone_keeps_the_date_it_was_done_against(self):
        """Rewriting history would misrepresent when the work actually happened."""
        start = timezone.localdate() + timedelta(days=200)
        program = models.Program.objects.create(
            program_type=self.program_type,
            centre=self.centre,
            start_date=start,
            end_date=start,
        )
        models.create_stage_statuses(program)
        stage = program.stage_statuses.get(process_stage__code="venue_confirmation")
        stage.mark_done()
        settled_due = stage.due_date

        program.start_date = start + timedelta(days=30)
        program.save(update_fields=["start_date"])
        models.refresh_stage_due_dates(program)

        stage.refresh_from_db()
        self.assertEqual(stage.due_date, settled_due)


class ServingRegionTests(TestCase):
    """A teacher posted to another region does not clutter this region's shortlists."""

    @classmethod
    def setUpTestData(cls):
        call_command("seed_reference", verbosity=0)
        cls.here = models.Region.objects.get(name="Delhi/UP")
        cls.elsewhere = models.Region.objects.get(name="IYC Coimbatore")
        cls.centre = models.Centre.objects.create(region=cls.here, name="Noida")
        cls.hindi = models.Language.objects.get(name="Hindi")
        cls.satsang = models.Training.objects.get(code="SATSANG")

        program_type = models.ProgramType.objects.create(
            category=models.ProgramCategory.objects.get(code="SADHANA_SUPPORT"),
            name="Monthly Satsang",
        )
        cls.program = models.Program.objects.create(
            program_type=program_type,
            region=cls.here,
            centre=cls.centre,
            language=cls.hindi,
            start_date=date(2026, 9, 1),
            end_date=date(2026, 9, 1),
        )
        cls.slot = models.TeacherSlot.objects.create(
            program=cls.program,
            role=models.TeacherSlot.Role.CONDUCTING,
            required_training=cls.satsang,
        )

    def make_teacher(self, name, region):
        person = models.Person.objects.create(full_name=name)
        teacher = models.Teacher.objects.create(person=person, serving_region=region)
        models.TeacherTraining.objects.create(teacher=teacher, training=self.satsang)
        teacher.languages.set([self.hindi])
        return teacher

    def test_a_teacher_serving_this_region_is_eligible(self):
        teacher = self.make_teacher("Serving here", self.here)
        self.assertIn(teacher, self.slot.eligible_teachers())

    def test_a_teacher_posted_elsewhere_is_not_suggested(self):
        teacher = self.make_teacher("Posted to IYC", self.elsewhere)
        self.assertNotIn(teacher, self.slot.eligible_teachers())

    def test_an_unrecorded_region_never_hides_anybody(self):
        teacher = self.make_teacher("Region unknown", None)
        self.assertIn(teacher, self.slot.eligible_teachers())

    def test_a_full_time_teacher_with_no_centre_is_still_eligible(self):
        """Their base is the region, not a centre — that must not read as ineligible."""
        teacher = self.make_teacher("Full timer", self.here)
        teacher.commitment = models.Teacher.Commitment.FULL_TIME
        teacher.home_centre = None
        teacher.save(update_fields=["commitment", "home_centre"])
        self.assertIn(teacher, self.slot.eligible_teachers())
        self.assertEqual(teacher.base, "Delhi/UP (no fixed centre)")
