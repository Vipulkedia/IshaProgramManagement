"""The program's status and milestones, worked out from the facts.

The rules from the October 2026 review (docs/workflow.md, section 2): the system moves
the status itself; venue and teachers are two ticks that can come in either order; a
program becomes Completed only if it was weblisted; and cancelling frees everyone.
"""

from datetime import timedelta

from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from core import inviting, lifecycle, models, notify


@override_settings(TELEGRAM_BOT_TOKEN="", SITE_BASE_URL="https://programs.example.org")
class LifecycleFixture(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_reference", verbosity=0)
        cls.region = models.Region.objects.get(name="Delhi/UP")
        cls.centre = models.Centre.objects.create(region=cls.region, name="Noida")
        cls.hall = models.Venue.objects.create(centre=cls.centre, name="Noida Hall")
        cls.hindi = models.Language.objects.get(name="Hindi")
        cls.iec = models.Training.objects.get(code="IEC")
        cls.program_type = models.ProgramType.objects.create(
            category=models.ProgramCategory.objects.get(code="IE"), name="IEW"
        )
        models.SlotTemplate.objects.create(
            program_type=cls.program_type,
            role=models.SlotTemplate.Role.CONDUCTING,
            required_training=cls.iec,
        )
        models.SlotTemplate.objects.create(
            program_type=cls.program_type,
            role=models.SlotTemplate.Role.SUPPORTING,
            sort_order=1,
        )
        cls.anita = cls.make_teacher("Anita", "anita@example.org")
        cls.bhavesh = cls.make_teacher("Bhavesh", "bhavesh@example.org")

    @classmethod
    def make_teacher(cls, name, email):
        person = models.Person.objects.create(full_name=name, email=email)
        teacher = models.Teacher.objects.create(person=person)
        models.TeacherTraining.objects.create(teacher=teacher, training=cls.iec)
        teacher.languages.add(cls.hindi)
        return teacher

    def make_program(self, venue=None, days_away=60, centre="default"):
        start = timezone.localdate() + timedelta(days=days_away)
        program = models.Program.objects.create(
            program_type=self.program_type,
            centre=self.centre if centre == "default" else centre,
            venue=venue,
            language=self.hindi,
            start_date=start,
            end_date=start + timedelta(days=1),
        )
        program.create_slots_from_template()
        program.create_sessions()
        models.create_stage_statuses(program)
        program.refresh_from_db()
        return program

    def stage(self, program, code):
        return program.stage_statuses.get(process_stage__code=code)

    def fill(self, program):
        for slot, teacher in zip(program.teacher_slots.order_by("sort_order"), [self.anita, self.bhavesh]):
            models.Assignment.objects.create(teacher_slot=slot, teacher=teacher)
        program.refresh_from_db()


class StatusTests(LifecycleFixture):
    def test_a_program_added_without_a_venue_is_planned(self):
        program = self.make_program()
        self.assertEqual(program.status, models.Program.Status.PLANNED)

    def test_a_program_added_with_a_venue_is_venue_confirmed_and_ticked(self):
        program = self.make_program(venue=self.hall)
        self.assertEqual(program.status, models.Program.Status.VENUE_CONFIRMED)
        venue = self.stage(program, "venue_confirmation")
        self.assertEqual(venue.status, "done")
        self.assertTrue(venue.completed_automatically)

    def test_adding_the_venue_later_moves_the_status(self):
        program = self.make_program()
        program.venue = self.hall
        program.save()
        lifecycle.sync(program)
        program.refresh_from_db()
        self.assertEqual(program.status, models.Program.Status.VENUE_CONFIRMED)

    def test_an_online_program_needs_no_venue(self):
        online = models.Centre.objects.create(name="Online", region=None)
        program = self.make_program(centre=online)
        self.assertTrue(lifecycle.ticks(program)["venue"])

    def test_a_venue_milestone_ticked_by_hand_counts_for_a_hired_hall(self):
        """Hired halls often have no record; the person's tick is the fact."""
        program = self.make_program()
        self.stage(program, "venue_confirmation").mark_done()
        lifecycle.sync(program)
        program.refresh_from_db()
        self.assertEqual(program.status, models.Program.Status.VENUE_CONFIRMED)

    def test_filling_every_slot_makes_it_staffed_without_a_venue(self):
        """Teachers before venue is allowed: the two ticks are independent."""
        program = self.make_program()
        self.fill(program)
        self.assertEqual(program.status, models.Program.Status.STAFFED)
        ticks = lifecycle.ticks(program)
        self.assertTrue(ticks["teachers"])
        self.assertFalse(ticks["venue"])
        self.assertEqual(self.stage(program, "teachers_confirmed").status, "done")
        self.assertEqual(self.stage(program, "teachers_invited").status, "done")

    def test_one_slot_short_is_not_staffed(self):
        program = self.make_program(venue=self.hall)
        slot = program.teacher_slots.first()
        models.Assignment.objects.create(teacher_slot=slot, teacher=self.anita)
        program.refresh_from_db()
        self.assertEqual(program.status, models.Program.Status.VENUE_CONFIRMED)

    def test_a_program_with_no_slots_is_never_staffed(self):
        program = self.make_program()
        program.teacher_slots.all().delete()
        program.refresh_from_db()
        self.assertFalse(lifecycle.ticks(program)["teachers"])

    def test_inviting_every_slot_ticks_teachers_invited(self):
        program = self.make_program()
        slots = list(program.teacher_slots.order_by("sort_order"))
        inviting.send_invitation(slots[0], self.anita)
        self.assertEqual(self.stage(program, "teachers_invited").status, "pending")
        inviting.send_invitation(slots[1], self.bhavesh)
        self.assertEqual(self.stage(program, "teachers_invited").status, "done")
        self.assertEqual(self.stage(program, "teachers_confirmed").status, "pending")

    def test_a_decline_unticks_what_the_system_ticked(self):
        program = self.make_program()
        slots = list(program.teacher_slots.order_by("sort_order"))
        inviting.send_invitation(slots[0], self.anita)
        second = inviting.send_invitation(slots[1], self.bhavesh)
        inviting.record_response(second, accepted=False, channel="email")
        self.assertEqual(self.stage(program, "teachers_invited").status, "pending")

    def test_a_teacher_dropping_out_takes_the_program_back_from_staffed(self):
        program = self.make_program(venue=self.hall)
        self.fill(program)
        assignment = models.Assignment.objects.filter(teacher=self.bhavesh).get()
        assignment.withdrawn_at = timezone.now()
        assignment.save()
        program.refresh_from_db()
        self.assertEqual(program.status, models.Program.Status.VENUE_CONFIRMED)
        self.assertEqual(self.stage(program, "teachers_confirmed").status, "pending")

    def test_a_tick_a_person_made_is_never_undone_by_the_system(self):
        program = self.make_program()
        self.stage(program, "teachers_confirmed").mark_done()
        lifecycle.sync(program)
        self.assertEqual(self.stage(program, "teachers_confirmed").status, "done")

    def test_a_weblisted_date_makes_it_weblisted(self):
        program = self.make_program(venue=self.hall)
        program.weblisted_at = timezone.now()
        program.save()
        lifecycle.sync(program)
        program.refresh_from_db()
        self.assertEqual(program.status, models.Program.Status.WEBLISTED)
        self.assertEqual(self.stage(program, "weblisting").status, "done")

    def test_weblisted_and_over_becomes_completed_on_the_next_sweep(self):
        program = self.make_program(venue=self.hall)
        program.weblisted_at = timezone.now()
        program.save()
        lifecycle.sync(program)
        later = program.end_date + timedelta(days=1)
        lifecycle.sync_all(today=later)
        program.refresh_from_db()
        self.assertEqual(program.status, models.Program.Status.COMPLETED)

    def test_over_but_never_weblisted_is_not_completed(self):
        program = self.make_program(venue=self.hall)
        later = program.end_date + timedelta(days=1)
        lifecycle.sync_all(today=later)
        program.refresh_from_db()
        self.assertEqual(program.status, models.Program.Status.VENUE_CONFIRMED)
        self.assertTrue(lifecycle.needs_closing(program, today=later))

    def test_the_regular_sweep_brings_statuses_up_to_date(self):
        self.assertIn("statuses brought up to date", notify.queue_all())

    def test_a_completed_program_is_never_moved_again(self):
        program = self.make_program()
        models.Program.objects.filter(pk=program.pk).update(status="completed")
        program.refresh_from_db()
        self.assertEqual(lifecycle.sync(program), [])
        program.refresh_from_db()
        self.assertEqual(program.status, "completed")


class CancelTests(LifecycleFixture):
    def test_cancelling_frees_the_teachers_at_once(self):
        program = self.make_program(venue=self.hall)
        self.fill(program)
        result = lifecycle.cancel(program)
        program.refresh_from_db()
        self.assertEqual(program.status, models.Program.Status.CANCELLED)
        self.assertEqual(result["teachers"], 2)
        self.assertFalse(
            models.Assignment.objects.filter(
                teacher_slot__program=program, withdrawn_at__isnull=True
            ).exists()
        )

    def test_freed_teachers_show_as_free_for_other_programs(self):
        program = self.make_program(venue=self.hall)
        self.fill(program)
        clash = self.make_program(days_away=60)
        self.assertTrue(inviting.clashes(self.anita, clash))
        lifecycle.cancel(program)
        self.assertFalse(inviting.clashes(self.anita, clash))

    def test_cancelling_takes_back_open_invitations_and_calls_off_messages(self):
        program = self.make_program()
        invitation = inviting.send_invitation(program.teacher_slots.first(), self.anita)
        lifecycle.cancel(program)
        invitation.refresh_from_db()
        self.assertEqual(invitation.status, models.Invitation.Status.WITHDRAWN)
        self.assertFalse(
            models.Notification.objects.filter(
                program=program, kind=models.Notification.Kind.INVITATION,
                status=models.Notification.Status.SCHEDULED,
            ).exists()
        )

    def test_each_freed_teacher_is_told(self):
        program = self.make_program(venue=self.hall)
        self.fill(program)
        lifecycle.cancel(program)
        told = models.Notification.objects.filter(kind=models.Notification.Kind.CANCELLED)
        self.assertEqual(told.count(), 2)

    def test_a_cancelled_program_is_never_moved_by_the_system(self):
        program = self.make_program(venue=self.hall)
        lifecycle.cancel(program)
        models.Assignment.objects.create(
            teacher_slot=program.teacher_slots.first(), teacher=self.anita
        )
        program.refresh_from_db()
        self.assertEqual(program.status, models.Program.Status.CANCELLED)


class ScreenTests(LifecycleFixture):
    def setUp(self):
        self.user = User.objects.create_superuser("admin", "a@example.org", "pw")
        self.client.force_login(self.user)

    def test_the_program_page_shows_both_ticks(self):
        program = self.make_program(venue=self.hall)
        response = self.client.get(reverse("program_detail", args=[program.pk]))
        self.assertEqual(response.context["ticks"], {"venue": True, "teachers": False})

    def test_the_cancel_button_cancels_and_frees(self):
        program = self.make_program(venue=self.hall)
        self.fill(program)
        self.client.post(reverse("cancel_program", args=[program.pk]))
        program.refresh_from_db()
        self.assertEqual(program.status, models.Program.Status.CANCELLED)
        self.assertEqual(program.filled_slot_count, 0)

    def test_ticking_weblisting_fills_the_weblisted_date_and_warns_about_empty_slots(self):
        program = self.make_program(venue=self.hall)
        stage = self.stage(program, "weblisting")
        response = self.client.post(reverse("toggle_stage", args=[stage.pk]), follow=True)
        program.refresh_from_db()
        self.assertIsNotNone(program.weblisted_at)
        self.assertEqual(program.status, models.Program.Status.WEBLISTED)
        self.assertContains(response, "weblisted with 0/2")

    def test_unticking_weblisting_clears_the_date(self):
        program = self.make_program(venue=self.hall)
        stage = self.stage(program, "weblisting")
        self.client.post(reverse("toggle_stage", args=[stage.pk]))
        self.client.post(reverse("toggle_stage", args=[stage.pk]))
        program.refresh_from_db()
        self.assertIsNone(program.weblisted_at)
        self.assertEqual(program.status, models.Program.Status.VENUE_CONFIRMED)

    def test_a_past_unweblisted_program_is_on_the_board_until_closed(self):
        program = self.make_program(venue=self.hall)
        models.Program.objects.filter(pk=program.pk).update(
            start_date=timezone.localdate() - timedelta(days=5),
            end_date=timezone.localdate() - timedelta(days=4),
        )
        response = self.client.get(reverse("dashboard"))
        self.assertIn(program, list(response.context["past_due"]))

        self.client.post(reverse("close_program", args=[program.pk]))
        program.refresh_from_db()
        self.assertEqual(program.status, models.Program.Status.COMPLETED)
        response = self.client.get(reverse("dashboard"))
        self.assertNotIn(program, list(response.context["past_due"]))

    def test_cancelling_in_the_back_office_frees_the_teachers_too(self):
        program = self.make_program(venue=self.hall)
        self.fill(program)
        url = reverse("admin:core_program_change", args=[program.pk])
        form = self.client.get(url).context["adminform"].form
        data = self.admin_post_data(form, program)
        data["status"] = "cancelled"
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 302, "the form saved")
        program.refresh_from_db()
        self.assertEqual(program.status, "cancelled")
        self.assertEqual(program.filled_slot_count, 0)

    def test_programs_cannot_be_deleted_in_bulk(self):
        from django.contrib import admin
        from django.test import RequestFactory

        request = RequestFactory().get("/")
        request.user = self.user
        actions = admin.site._registry[models.Program].get_actions(request)
        self.assertNotIn("delete_selected", actions)

    def admin_post_data(self, form, program):
        """The change form as the browser would post it, inlines unchanged."""
        data = {}
        for name, field in form.fields.items():
            value = form.initial.get(name, field.initial)
            if value is None:
                continue
            if hasattr(value, "pk"):
                value = value.pk
            data[name] = value
        data["start_date"] = program.start_date.isoformat()
        data["end_date"] = program.end_date.isoformat()
        response = self.client.get(reverse("admin:core_program_change", args=[program.pk]))
        for formset in response.context["inline_admin_formsets"]:
            management = formset.formset.management_form
            prefix = formset.formset.prefix
            for key in ["TOTAL_FORMS", "INITIAL_FORMS", "MIN_NUM_FORMS", "MAX_NUM_FORMS"]:
                data[f"{prefix}-{key}"] = management[key].value()
            for index, inline in enumerate(formset.formset.forms):
                data[f"{prefix}-{index}-id"] = inline.instance.pk
                for name, field in inline.fields.items():
                    value = inline.initial.get(name)
                    if value is None:
                        continue
                    if hasattr(value, "pk"):
                        value = value.pk
                    data[f"{prefix}-{index}-{name}"] = value
        return data


class SeedTests(TestCase):
    def test_re_seeding_never_undoes_what_an_admin_tuned(self):
        call_command("seed_reference", verbosity=0)
        models.Setting.objects.filter(key="invitation-response-days").update(value="10")
        rule = models.StageDeadlineRule.objects.filter(process_stage__code="weblisting").first()
        rule.weeks_before = 11
        rule.save()

        call_command("seed_reference", verbosity=0)
        self.assertEqual(models.Setting.get("invitation-response-days"), "10")
        rule.refresh_from_db()
        self.assertEqual(rule.weeks_before, 11)

    def test_the_milestones_carry_their_new_names(self):
        call_command("seed_reference", verbosity=0)
        codes = list(models.ProcessStage.objects.values_list("code", flat=True))
        self.assertEqual(
            codes,
            ["dates_fixed", "venue_confirmation", "teachers_invited", "teachers_confirmed", "weblisting"],
        )
