"""Batch 6 of the October 2026 review: the admin's settings screen and message templates."""

from datetime import timedelta
from unittest import mock

from django.contrib.auth.models import User
from django.core import mail
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from core import briefing, inviting, models, notify, wording
from core.tests_notifications import FAKE_TELEGRAM, ChannelFixture
from core.testing import regional_login


class FillTests(ChannelFixture):
    def test_a_line_with_nothing_to_fill_is_left_out(self):
        text = "Hello {name}\nPublic page: {link}\nBye"
        self.assertEqual(wording.fill(text, {"name": "Anita", "link": ""}), "Hello Anita\nBye")

    def test_a_line_with_some_words_filled_stays(self):
        self.assertEqual(wording.fill("{a} and {b}", {"a": "x", "b": ""}), "x and")

    def test_unknown_words_are_named(self):
        self.assertEqual(wording.unknown_words("invitation", "Hi {name} {nmae}"), ["nmae"])


class BuiltInWordingTests(ChannelFixture):
    def test_the_invitation_calls_an_ishanga_an_ishanga(self):
        invitation = inviting.send_invitation(self.slot, self.teacher)
        row = models.Notification.objects.get(invitation=invitation)
        self.assertIn("Namaskaram Anita Sharma", row.body)
        self.assertIn("conducting Ishanga", row.body)
        self.assertIn("Please reply by", row.body)
        self.assertIn("🙏", row.chat_body)

    def test_weblisting_with_no_link_leaves_the_line_out(self):
        models.Assignment.objects.create(teacher_slot=self.slot, teacher=self.teacher)
        # Added yesterday: a program added already weblisted is not announced.
        self.program.created_at = timezone.now() - timedelta(days=1)
        self.program.weblisted_at = timezone.now()
        self.program.save()
        notify.queue_weblisted()
        row = models.Notification.objects.get(kind=models.Notification.Kind.WEBLISTED)
        self.assertNotIn("Public page", row.body)


class CustomWordingTests(ChannelFixture):
    def test_the_admins_own_wording_is_used(self):
        models.MessageTemplate.objects.create(
            kind="invitation", channel="email", subject="Please teach {program}",
            body="Dear {name}, will you be the {role} {role_word}? Reply by {deadline}.",
        )
        models.MessageTemplate.objects.create(
            kind="invitation", channel="chat", subject="", body="🌸 {name}, {program} on {dates}?",
        )
        invitation = inviting.send_invitation(self.slot, self.teacher)
        row = models.Notification.objects.get(invitation=invitation)
        self.assertEqual(row.subject, "Please teach IEW - Hindi")
        self.assertTrue(row.body.startswith("Dear Anita Sharma, will you be the conducting Ishanga?"))
        self.assertTrue(row.chat_body.startswith("🌸 Anita Sharma, IEW - Hindi on"))

    @override_settings(**FAKE_TELEGRAM)
    def test_telegram_gets_the_chat_version_and_email_the_email_version(self):
        self.link_telegram(self.teacher.person, "9001")
        inviting.send_invitation(self.slot, self.teacher)
        with mock.patch("core.channels.telegram.call", return_value={"message_id": 1}) as api:
            notify.send_due()
        self.assertIn("🙏", api.call_args.kwargs["text"])
        self.assertNotIn("🙏", mail.outbox[-1].body)

    def test_a_switched_off_template_falls_back_to_the_built_in(self):
        models.MessageTemplate.objects.create(
            kind="invitation", channel="email", body="Custom {name}", is_active=False
        )
        invitation = inviting.send_invitation(self.slot, self.teacher)
        row = models.Notification.objects.get(invitation=invitation)
        self.assertIn("You are invited", row.body)

    def test_the_brief_uses_its_template_around_the_roster(self):
        models.Assignment.objects.create(teacher_slot=self.slot, teacher=self.teacher)
        models.MessageTemplate.objects.create(
            kind="brief", channel="email", subject="",
            body="Jai {name}!\n\n{roster}\n\n{own_line}\n\nPranam",
        )
        recipients, _ = briefing.sync_recipients(self.program)
        card = briefing.card_for(recipients[0])
        self.assertTrue(card.body.startswith("Jai Anita Sharma!"))
        self.assertIn("WHO IS ON THIS PROGRAM", card.body)
        self.assertTrue(card.body.endswith("Pranam"))


class ReminderSwitchTests(ChannelFixture):
    def test_reminders_can_be_switched_off(self):
        models.Assignment.objects.create(teacher_slot=self.slot, teacher=self.teacher)
        self.program.start_date = timezone.localdate() + timedelta(days=7)
        self.program.end_date = self.program.start_date
        self.program.save()
        models.Setting.put("program-reminders-on", "no")
        self.assertEqual(notify.queue_program_reminders(), 0)
        models.Setting.put("program-reminders-on", "yes")
        self.assertEqual(notify.queue_program_reminders(), 1)


class SettingsScreenTests(ChannelFixture):
    def setUp(self):
        self.admin = User.objects.create_superuser("admin", "a@example.org", "pw")
        self.client.force_login(self.admin)

    def valid(self, **changes):
        data = {
            "program_reminders_on": "on",
            "program_reminder_days": "28, 14, 7, 3, 1",
            "invitation_nudge_days": "3, 6",
            "invitation_response_days": "7",
            "invitation_min_lead_days": "2",
            "stage_alert_lead_days": "7",
            "venue_reminder_within_days": "60",
            "venue_reminder_every_days": "7",
            "venue_reminder_urgent_every_days": "2",
            "venue_reminder_urgent_within_days": "14",
            "brief_lead_days": "7",
            "draft_or_ask_days": "14",
            "no_reply_alert_days": "5",
            "emergency_window_days": "7",
            "in_person_target": "6",
            "in_person_period": "year",
            "online_target_per_month": "1",
            "count_observing": "on",
        }
        data.update(changes)
        return {k: v for k, v in data.items() if v is not None}

    def test_the_screen_shows_what_is_set(self):
        response = self.client.get(reverse("settings_page"))
        self.assertEqual(response.context["form"].initial["invitation_response_days"], "7")

    def test_saving_writes_the_settings(self):
        self.client.post(reverse("settings_page"), self.valid(
            program_reminder_days="21, 7", invitation_response_days="10", program_reminders_on=None,
        ))
        self.assertEqual(models.Setting.get("program-reminder-days"), "21,7")
        self.assertEqual(models.Setting.get("invitation-response-days"), "10")
        self.assertEqual(models.Setting.get("program-reminders-on"), "no")
        self.assertEqual(models.Setting.get("brief-lead-days"), "0", "brief left switched off")

    def test_nudges_after_expiry_are_refused(self):
        response = self.client.post(reverse("settings_page"), self.valid(invitation_nudge_days="3, 9"))
        self.assertContains(response, "Nudges must come before")

    def test_only_admins_reach_it(self):
        person = models.Person.objects.create(full_name="Sita", email="s@example.org")
        user = User.objects.create_user("sita", person.email, "pw")
        regional_login(user=user, person=person, role=models.Login.Role.STAFFING)
        self.client.force_login(user)
        self.assertEqual(self.client.get(reverse("settings_page")).status_code, 403)
        self.assertEqual(self.client.get(reverse("message_templates")).status_code, 403)


class TemplateScreenTests(ChannelFixture):
    def setUp(self):
        self.client.force_login(User.objects.create_superuser("admin", "a@example.org", "pw"))
        self.url = reverse("message_template_edit", args=["invitation", "chat"])

    def test_every_message_is_listed(self):
        response = self.client.get(reverse("message_templates"))
        self.assertEqual(len(response.context["rows"]), len(wording.MESSAGES))

    def test_the_editor_starts_from_the_built_in_wording_and_previews_it(self):
        response = self.client.get(self.url)
        self.assertIn("🙏 Namaskaram {name}", response.context["form"].initial["body"])
        self.assertIn("Anita Sharma", response.context["preview_body"])

    def test_saving_and_going_back(self):
        self.client.post(self.url, {"action": "save", "subject": "", "body": "Hi {name}"})
        self.assertEqual(models.MessageTemplate.objects.get(kind="invitation", channel="chat").body, "Hi {name}")
        self.client.post(self.url, {"action": "reset"})
        self.assertFalse(models.MessageTemplate.objects.exists())

    def test_a_misspelt_word_is_refused(self):
        response = self.client.post(self.url, {"action": "save", "subject": "", "body": "Hi {nmae}"})
        self.assertContains(response, "does not know {nmae}")
        self.assertFalse(models.MessageTemplate.objects.exists())

    def test_previewing_saves_nothing(self):
        response = self.client.post(self.url, {"action": "preview", "subject": "", "body": "Hi {name}"})
        self.assertEqual(response.context["preview_body"], "Hi Anita Sharma")
        self.assertFalse(models.MessageTemplate.objects.exists())
