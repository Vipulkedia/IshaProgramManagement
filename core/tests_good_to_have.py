"""The "good to have" list from the go-live review (docs/go-live-fixes.md, Dec 2026).

History of changes, bringing a cancelled program back, safer delete, invitations that
follow new dates, the brief retried after an outage, duplicate warnings, Excel
downloads, a name that leaked across regions, and one mail connection per sending run.
"""

import io
from datetime import timedelta
from unittest import mock

from django.contrib.auth.models import User
from django.core import mail
from django.core.mail.backends.locmem import EmailBackend as LocmemBackend
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook

from core import briefing, editing, history, inviting, lifecycle, models, notify
from core.tests_briefing import BriefFixture
from core.tests_centre import CentreFixture
from core.tests_lifecycle import LifecycleFixture


class AdminFixture(LifecycleFixture):
    def setUp(self):
        self.person = models.Person.objects.create(full_name="Asha Admin", email="asha@example.org")
        self.user = User.objects.create_superuser("asha", "asha@example.org", "pw")
        models.Login.objects.create(user=self.user, person=self.person, role=models.Login.Role.ADMIN)
        self.client.force_login(self.user)

    def events(self, program, kind):
        return list(program.staffing_events.filter(kind=kind))


# ----------------------------------------------------------------------- history


class HistoryTests(AdminFixture):
    def test_cancelling_is_in_the_history_with_who_did_it(self):
        program = self.make_program(venue=self.hall)
        self.fill(program)
        self.client.post(reverse("cancel_program", args=[program.pk]))
        [event] = self.events(program, "cancelled")
        self.assertEqual(event.by, self.person)
        self.assertIn("2 teacher(s) freed", event.note)

    def test_a_change_says_what_it_was_before_and_after(self):
        program = self.make_program(venue=self.hall)
        before = history.snapshot(program)
        other = models.Venue.objects.create(centre=self.centre, name="Sector 18 Hall")
        program.venue = other
        program.start_date += timedelta(days=7)
        program.end_date += timedelta(days=7)
        program.support_email = "noida@example.org"
        program.save()
        history.record_changes(program, before, self.user)

        [dates] = self.events(program, "dates")
        [venue] = self.events(program, "venue")
        [details] = self.events(program, "details")
        self.assertIn("→", dates.note)
        self.assertEqual(venue.note, "Noida Hall → Sector 18 Hall")
        self.assertEqual(details.note, "Support email: none → noida@example.org")
        self.assertEqual(venue.by, self.person)

    def test_nothing_changed_writes_nothing(self):
        program = self.make_program()
        history.record_changes(program, history.snapshot(program), self.user)
        self.assertFalse(program.staffing_events.exists())

    def test_the_program_page_shows_the_history_to_an_editor(self):
        program = self.make_program()
        lifecycle.cancel(program, user=self.user)
        response = self.client.get(reverse("program_detail", args=[program.pk]))
        self.assertContains(response, "Program cancelled")

    def test_a_back_office_edit_is_recorded(self):
        from core.tests_lifecycle import ScreenTests

        program = self.make_program(venue=self.hall)
        url = reverse("admin:core_program_change", args=[program.pk])
        form = self.client.get(url).context["adminform"].form
        data = ScreenTests.admin_post_data(self, form, program)
        data["expected_participants"] = "80"
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 302)
        [details] = self.events(program, "details")
        self.assertIn("Expected participants: none → 80", details.note)

    def test_a_status_set_by_hand_is_recorded(self):
        from core.tests_lifecycle import ScreenTests

        program = self.make_program(venue=self.hall)
        url = reverse("admin:core_program_change", args=[program.pk])
        form = self.client.get(url).context["adminform"].form
        data = ScreenTests.admin_post_data(self, form, program)
        data["status"] = "staffed"
        self.client.post(url, data)
        [event] = self.events(program, "status")
        self.assertEqual(event.note, "Venue confirmed → Staffed")

    def test_a_settings_change_is_recorded_and_shown(self):
        from core.forms import SettingsForm

        data = {k: v for k, v in SettingsForm.current().items() if v not in (None, False)}
        data["in_person_target"] = 9
        self.client.post(reverse("settings_page"), data)
        change = models.SettingChange.objects.get(key="in-person-target")
        self.assertEqual((change.old_value, change.new_value, change.by), ("12", "9", self.person))
        response = self.client.get(reverse("settings_page"))
        self.assertContains(response, "Recent changes")


class CentreRepHistoryTests(CentreFixture):
    def test_the_representatives_changes_are_in_the_history(self):
        self.client.force_login(self.rep.user)
        self.post_details(new_venue_name="Community Hall")
        [venue] = self.program.staffing_events.filter(kind="venue")
        self.assertEqual(venue.note, "none → Community Hall")
        self.assertEqual(venue.by, self.rep_person)

    def test_the_error_for_a_teachers_number_does_not_name_them(self):
        """The number might be a teacher's in another region, whom the rep must not learn about."""
        self.client.force_login(self.rep.user)
        self.teacher.person.whatsapp_number = "+919000000001"
        self.teacher.person.save()
        response = self.post_details(coordinator_1_name="Anita", coordinator_1_phone="9000000001")
        self.assertContains(response, "belongs to a teacher")
        self.assertNotContains(response, "Anita Sharma")


# ------------------------------------------------------------------- bringing back


class RestoreTests(AdminFixture):
    def test_the_freed_teachers_are_asked_again_not_put_straight_back(self):
        program = self.make_program(venue=self.hall)
        self.fill(program)
        lifecycle.cancel(program)

        result = lifecycle.restore(program, user=self.user)

        self.assertEqual(sorted(result["asked"]), ["Anita", "Bhavesh"])
        program.refresh_from_db()
        self.assertNotEqual(program.status, models.Program.Status.CANCELLED)
        live = models.Assignment.objects.filter(teacher_slot__program=program, withdrawn_at__isnull=True)
        self.assertEqual(live.count(), 2)
        self.assertTrue(all(a.awaiting_reconfirm for a in live))
        asked = models.Notification.objects.filter(
            kind=models.Notification.Kind.RECONFIRM, program=program
        )
        self.assertEqual({n.person.full_name for n in asked}, {"Anita", "Bhavesh"})
        self.assertIn("going ahead after all", asked.first().body)
        self.assertTrue(self.events(program, "restored"))

    def test_saying_no_frees_the_seat(self):
        program = self.make_program(venue=self.hall)
        self.fill(program)
        lifecycle.cancel(program)
        lifecycle.restore(program)
        seat = models.Assignment.objects.get(
            teacher_slot__program=program, teacher=self.anita, withdrawn_at__isnull=True
        )
        editing.record_reconfirm(seat, can_come=False)
        seat.refresh_from_db()
        self.assertIsNotNone(seat.withdrawn_at)

    def test_a_teacher_now_busy_elsewhere_is_not_put_back(self):
        program = self.make_program(venue=self.hall)
        self.fill(program)
        lifecycle.cancel(program)
        elsewhere = self.make_program(days_away=60)
        models.Assignment.objects.create(teacher_slot=elsewhere.teacher_slots.first(), teacher=self.anita)

        result = lifecycle.restore(program)

        self.assertEqual(result["not_back"], ["Anita"])
        self.assertEqual(result["asked"], ["Bhavesh"])

    def test_someone_who_pulled_out_before_the_cancel_is_not_asked(self):
        program = self.make_program(venue=self.hall)
        self.fill(program)
        gone = models.Assignment.objects.get(teacher_slot__program=program, teacher=self.bhavesh)
        gone.withdraw(reason="unwell", by=models.Assignment.WithdrawnBy.TEACHER)
        lifecycle.cancel(program)
        result = lifecycle.restore(program)
        self.assertEqual(result["asked"], ["Anita"])

    def test_reminders_called_off_by_the_cancel_can_be_queued_again(self):
        program = self.make_program(venue=self.hall)
        row = notify.queue(
            models.Notification.Kind.PROGRAM_REMINDER, self.anita.person, subject="s", body="b",
            scheduled_for=timezone.now() + timedelta(days=3), program=program,
            dedupe_key=f"reminder:{program.pk}:{self.anita.person.pk}:7",
        )
        lifecycle.cancel(program)
        lifecycle.restore(program)
        row.refresh_from_db()
        self.assertEqual(row.status, models.Notification.Status.CANCELLED, "the log keeps it")
        again = notify.queue(
            models.Notification.Kind.PROGRAM_REMINDER, self.anita.person, subject="s", body="b",
            scheduled_for=timezone.now() + timedelta(days=3), program=program,
            dedupe_key=f"reminder:{program.pk}:{self.anita.person.pk}:7",
        )
        self.assertIsNotNone(again)

    def test_the_button_brings_it_back(self):
        program = self.make_program(venue=self.hall)
        self.fill(program)
        lifecycle.cancel(program)
        page = self.client.get(reverse("program_detail", args=[program.pk]))
        self.assertTrue(page.context["can_restore"])
        response = self.client.post(reverse("restore_program", args=[program.pk]), follow=True)
        self.assertContains(response, "is back on")
        program.refresh_from_db()
        self.assertNotEqual(program.status, models.Program.Status.CANCELLED)

    def test_a_past_program_cannot_be_brought_back(self):
        program = self.make_program()
        lifecycle.cancel(program)
        models.Program.objects.filter(pk=program.pk).update(
            start_date=timezone.localdate() - timedelta(days=5),
            end_date=timezone.localdate() - timedelta(days=4),
        )
        program.refresh_from_db()
        self.assertFalse(lifecycle.can_restore(program))
        self.client.post(reverse("restore_program", args=[program.pk]))
        program.refresh_from_db()
        self.assertEqual(program.status, models.Program.Status.CANCELLED)

    def test_setting_the_status_back_in_the_back_office_asks_them_too(self):
        from core.tests_lifecycle import ScreenTests

        program = self.make_program(venue=self.hall)
        self.fill(program)
        lifecycle.cancel(program)
        url = reverse("admin:core_program_change", args=[program.pk])
        form = self.client.get(url).context["adminform"].form
        data = ScreenTests.admin_post_data(self, form, program)
        data["status"] = "planned"
        self.client.post(url, data)
        live = models.Assignment.objects.filter(teacher_slot__program=program, withdrawn_at__isnull=True)
        self.assertEqual(live.count(), 2)
        self.assertTrue(all(a.awaiting_reconfirm for a in live))


# ------------------------------------------------------------------- safer delete


class SaferDeleteTests(AdminFixture):
    def test_a_program_with_placements_cannot_be_deleted(self):
        program = self.make_program()
        self.fill(program)
        url = reverse("admin:core_program_delete", args=[program.pk])
        response = self.client.post(url, {"post": "yes"}, follow=True)
        self.assertTrue(models.Program.objects.filter(pk=program.pk).exists())
        self.assertContains(response, "Cancel it instead")

    def test_even_withdrawn_placements_keep_it(self):
        program = self.make_program()
        self.fill(program)
        lifecycle.cancel(program)
        self.client.post(reverse("admin:core_program_delete", args=[program.pk]), {"post": "yes"})
        self.assertTrue(models.Program.objects.filter(pk=program.pk).exists())

    def test_an_untouched_program_can_still_be_deleted(self):
        program = self.make_program()
        self.client.post(reverse("admin:core_program_delete", args=[program.pk]), {"post": "yes"})
        self.assertFalse(models.Program.objects.filter(pk=program.pk).exists())


# -------------------------------------------------------- new dates, open invitations


class NewDatesInvitationTests(LifecycleFixture):
    def test_an_unanswered_invitation_is_sent_again_with_a_new_deadline(self):
        program = self.make_program(days_away=60)
        invitation = inviting.send_invitation(program.teacher_slots.first(), self.anita)
        old_deadline = invitation.deadline_at
        before = notify.when(program)

        program.start_date -= timedelta(days=57)
        program.end_date -= timedelta(days=57)
        program.save()
        said = editing.dates_changed(program, before)

        invitation.refresh_from_db()
        self.assertEqual(invitation.status, models.Invitation.Status.PENDING)
        self.assertLess(invitation.deadline_at, old_deadline)
        again = models.Notification.objects.filter(
            invitation=invitation, dedupe_key__contains=":moved:"
        )
        self.assertTrue(again.exists())
        self.assertIn(before, again.first().body)
        self.assertIn(notify.when(program), again.first().body)
        self.assertTrue(any("sent again" in line for line in said))

    def test_a_draft_is_left_alone(self):
        program = self.make_program(days_away=60)
        draft = models.Invitation.objects.create(
            teacher_slot=program.teacher_slots.first(), teacher=self.anita,
            status=models.Invitation.Status.DRAFT,
        )
        before = notify.when(program)
        program.start_date += timedelta(days=3)
        program.end_date += timedelta(days=3)
        program.save()
        editing.dates_changed(program, before)
        self.assertFalse(models.Notification.objects.filter(invitation=draft).exists())


# ------------------------------------------------------------------ brief retries


class BriefRetryTests(BriefFixture):
    def setUp(self):
        models.Setting.objects.update_or_create(key="brief-lead-days", defaults={"value": "30"})

    def test_someone_missed_in_an_outage_is_tried_again(self):
        real = briefing.send_card

        def flaky(recipient, marks):
            if recipient.person_id == self.anuj.person_id:
                raise RuntimeError("mail server down")
            return real(recipient, marks)

        with mock.patch("core.briefing.send_card", side_effect=flaky):
            briefing.circulate_due()
        self.assertIsNone(self.line_for(self.anuj.person).circulated_at)
        mail.outbox.clear()
        # The next try waits a few minutes (and longer each time) since the Dec 2026 review.
        models.BriefRecipient.objects.filter(person=self.anuj.person).update(
            tried_at=timezone.now() - timedelta(minutes=10)
        )

        done = briefing.circulate_due()

        self.assertEqual(done[self.program.pk]["sent"], 1)
        self.assertEqual([m.to for m in mail.outbox], [["anuj@example.org"]])
        self.assertIsNotNone(self.line_for(self.anuj.person).circulated_at)

    def test_somebody_added_afterwards_waits_for_a_coordinator(self):
        briefing.circulate_due()
        newcomer = self.teacher("Neha Gupta", "neha@example.org", "9866666666")
        self.assign(self.spare, newcomer)
        mail.outbox.clear()

        self.assertEqual(briefing.circulate_due(), {})
        self.assertEqual(mail.outbox, [])


# ------------------------------------------------------------- duplicate guards


class DuplicateTests(AdminFixture):
    def test_a_person_with_the_same_email_is_warned_about(self):
        models.Person.objects.create(full_name="Anita S", email="ANITA@example.org")
        response = self.client.post(
            reverse("admin:core_person_add"),
            {"full_name": "Anita Sharma", "email": "anita@example.org", "whatsapp_number": "",
             "home_timezone": "Asia/Kolkata", "is_active": "on", "notes": ""},
            follow=True,
        )
        self.assertContains(response, "has the same email")

    def test_the_same_phone_written_differently_is_warned_about(self):
        models.Person.objects.create(full_name="Ravi", whatsapp_number="+91 98111 11111")
        response = self.client.post(
            reverse("admin:core_person_add"),
            {"full_name": "Ravi K", "email": "", "whatsapp_number": "9811111111",
             "home_timezone": "Asia/Kolkata", "is_active": "on", "notes": ""},
            follow=True,
        )
        self.assertContains(response, "has the same phone number")

    def test_a_duplicate_program_is_warned_about(self):
        from core.admin import duplicates_of

        program = self.make_program()
        twin = models.Program(
            program_type=program.program_type, centre=program.centre,
            start_date=program.start_date, end_date=program.end_date,
        )
        self.assertEqual(duplicates_of(twin), [program])
        lifecycle.cancel(program)
        self.assertEqual(duplicates_of(twin), [], "a cancelled one is no twin")


# ----------------------------------------------------------------------- downloads


class DownloadTests(AdminFixture):
    def sheet(self, response):
        self.assertEqual(response.status_code, 200)
        self.assertIn("spreadsheetml", response["Content-Type"])
        book = load_workbook(io.BytesIO(response.content))
        return [list(row) for row in book.active.iter_rows(values_only=True)]

    def test_the_program_schedule_downloads_with_its_teachers(self):
        program = self.make_program(venue=self.hall)
        self.fill(program)
        rows = self.sheet(self.client.get(reverse("program_list"), {"download": "xlsx"}))
        self.assertEqual(rows[0][:3], ["Start", "End", "Program"])
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1][2], "IEW")
        self.assertIn("Anita", rows[1][10])

    def test_the_teacher_list_downloads(self):
        rows = self.sheet(self.client.get(reverse("teacher_list"), {"download": "xlsx"}))
        self.assertEqual(rows[0][:3], ["Name", "Email", "Phone"])
        self.assertEqual([r[0] for r in rows[1:]], ["Anita", "Bhavesh"])

    def test_a_csv_starts_with_a_byte_order_mark_for_excel(self):
        from core import reports

        text = reports.as_csv([{"name": "अनीता"}], [("name", "Ishanga")])
        self.assertTrue(text.startswith("﻿Ishanga"))


# ----------------------------------------------------------- one mail connection


class CountingBackend(LocmemBackend):
    made = 0

    def __init__(self, *args, **kwargs):
        CountingBackend.made += 1
        super().__init__(*args, **kwargs)


@override_settings(EMAIL_BACKEND="core.tests_good_to_have.CountingBackend")
class OneConnectionTests(LifecycleFixture):
    def test_a_sending_run_opens_one_connection_for_all_its_emails(self):
        for teacher in (self.anita, self.bhavesh):
            notify.queue(
                models.Notification.Kind.BY_HAND, teacher.person, subject="Hello", body="Hi",
                scheduled_for=timezone.now(), dedupe_key=f"hello:{teacher.pk}",
                send_by=models.Notification.Channel.EMAIL,
            )
        CountingBackend.made = 0
        tally = notify.send_due()
        self.assertEqual(tally["sent"], 2)
        self.assertEqual(len(mail.outbox), 2)
        self.assertEqual(CountingBackend.made, 1)
