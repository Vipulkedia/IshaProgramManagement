"""Review fixes, Batch 1: nothing stops, nothing leaks (docs/review-fixes-dec-2026.md).

- One broken sweep does not stop the other sweeps or the sending; the admins are told.
- A message that went out is saved as sent even if the database is busy for a moment.
- The health monitor is only pinged by a run that worked.
- On the laptop, every email goes to one inbox, never to the real person.
- Telegram is on hold when the channel order leaves it out.
- A part-time coordinator can only ask teachers from their own region.
"""

from unittest import mock

from django.contrib.auth.models import User
from django.core import mail
from django.core.mail import EmailMessage
from django.core.management import call_command
from django.db import DatabaseError
from django.test import override_settings
from django.urls import reverse

from core import channels, models, notify
from core.mail import LaptopRedirectBackend
from core.testing import regional_login
from core.tests_notifications import FAKE_TELEGRAM
from core.tests_sending import SendingFixture

Status = models.Notification.Status
Kind = models.Notification.Kind
PING = "core.management.commands.send_due_notifications.requests.get"


def boom(*args, **kwargs):
    raise RuntimeError("a bug in one sweep")


class AdminFixture(SendingFixture):
    def setUp(self):
        self.admin = models.Person.objects.create(full_name="Admin Ana", email="ana@example.org")
        user = User.objects.create_user("ana", self.admin.email, "pw")
        models.Login.objects.create(user=user, person=self.admin, role=models.Login.Role.ADMIN)


class BrokenSweepTests(AdminFixture):
    def test_one_broken_sweep_does_not_stop_the_others(self):
        with mock.patch.object(notify, "queue_venue_reminders", boom):
            done, broken = notify.run_sweeps()
        self.assertEqual([label for label, _ in broken], ["venue reminders"])
        self.assertIn("program reminders", done)
        self.assertIn("statuses brought up to date", done)

    def test_the_admins_are_told_once_a_day(self):
        with mock.patch.object(notify, "queue_venue_reminders", boom):
            notify.run_sweeps()
            notify.run_sweeps()
        alerts = models.Notification.objects.filter(kind=Kind.SEND_FAILURES)
        self.assertEqual(alerts.count(), 1)
        self.assertEqual(alerts.get().person, self.admin)
        self.assertIn("venue reminders", alerts.get().body)

    def test_a_day_with_a_broken_sweep_is_not_counted_as_a_day_that_ran(self):
        with mock.patch.object(notify, "queue_venue_reminders", boom):
            notify.run_sweeps()
        self.assertFalse(models.DailyTally.objects.filter(what=models.DailyTally.SWEEP).exists())
        notify.run_sweeps()
        self.assertTrue(models.DailyTally.objects.filter(what=models.DailyTally.SWEEP).exists())

    def test_a_queue_only_run_is_not_counted_as_a_day_that_ran(self):
        notify.run_sweeps(queue_only=True)
        self.assertFalse(models.DailyTally.objects.filter(what=models.DailyTally.SWEEP).exists())

    def test_the_command_still_sends_when_a_sweep_breaks(self):
        row = self.row()
        with mock.patch.object(notify, "queue_venue_reminders", boom):
            call_command("send_due_notifications", verbosity=0, stdout=mock.Mock())
        row.refresh_from_db()
        self.assertEqual(row.status, Status.SENT)

    def test_a_broken_brief_run_does_not_stop_sending(self):
        row = self.row()
        with mock.patch("core.briefing.circulate_due", boom):
            call_command("send_due_notifications", verbosity=0, stdout=mock.Mock())
        row.refresh_from_db()
        self.assertEqual(row.status, Status.SENT)


class SavingASendTests(SendingFixture):
    def test_a_busy_database_after_a_real_send_is_tried_again(self):
        row = self.row()
        real = models.Notification.mark_sent
        calls = []

        def flaky(notification, channel):
            calls.append(channel)
            if len(calls) == 1:
                raise DatabaseError("database is locked")
            return real(notification, channel)

        with mock.patch.object(models.Notification, "mark_sent", flaky), mock.patch("core.notify.time_module.sleep"):
            self.assertEqual(notify.send_due()["sent"], 1)
        row.refresh_from_db()
        self.assertEqual(row.status, Status.SENT)
        self.assertEqual(len(mail.outbox), 1)

    def test_a_save_that_keeps_failing_does_not_stop_the_run(self):
        self.row()
        second = self.row()
        with mock.patch.object(models.Notification, "mark_sent", side_effect=DatabaseError("locked")), mock.patch(
            "core.notify.time_module.sleep"
        ):
            tally = notify.send_due()
        self.assertEqual(tally["sent"], 2, "both went out; the run carried on")
        self.assertEqual(len(mail.outbox), 2)
        second.refresh_from_db()
        self.assertEqual(second.status, Status.SENDING, "picked up again later, as before")

    def test_a_bug_checking_a_row_marks_it_failed_and_carries_on(self):
        first = self.row()
        self.row()
        real = notify.out_of_date

        def broken_once(notification, now):
            if notification.pk == first.pk:
                raise RuntimeError("bug")
            return real(notification, now)

        with mock.patch.object(notify, "out_of_date", broken_once):
            tally = notify.send_due()
        first.refresh_from_db()
        self.assertEqual(first.status, Status.FAILED)
        self.assertEqual(tally["sent"], 1)


@override_settings(HEALTHCHECK_URL="https://hc.example.org/ping/abc")
class HealthMonitorTests(AdminFixture):
    def run_command(self):
        with mock.patch(PING) as get:
            call_command("send_due_notifications", verbosity=0, stdout=mock.Mock())
        return get

    def test_a_run_that_worked_pings(self):
        self.assertTrue(self.run_command().called)

    def test_a_run_with_a_broken_sweep_does_not_ping(self):
        with mock.patch.object(notify, "queue_venue_reminders", boom):
            self.assertFalse(self.run_command().called)

    def test_a_run_where_every_message_failed_does_not_ping(self):
        self.row()
        with self.mail_breaks():
            self.assertFalse(self.run_command().called)


class LaptopEmailTests(SendingFixture):
    def send(self, **settings):
        sent = []
        with override_settings(**settings), mock.patch(
            "django.core.mail.backends.smtp.EmailBackend.send_messages",
            side_effect=lambda messages: sent.extend(messages) or len(messages),
        ):
            message = EmailMessage("Your invitation", "Body", "from@example.org", ["teacher@example.org"], cc=["x@example.org"])
            LaptopRedirectBackend().send_messages([message])
        return sent

    def test_every_email_goes_to_the_one_laptop_inbox(self):
        sent = self.send(LAPTOP_EMAIL_TO="praful@example.org")
        self.assertEqual(sent[0].to, ["praful@example.org"])
        self.assertEqual(sent[0].cc, [])
        self.assertIn("teacher@example.org", sent[0].subject)
        self.assertIn("Your invitation", sent[0].subject)

    def test_with_no_address_set_it_goes_to_the_mail_accounts_own_inbox(self):
        sent = self.send(LAPTOP_EMAIL_TO="", EMAIL_HOST_USER="account@example.org")
        self.assertEqual(sent[0].to, ["account@example.org"])

    def test_with_nowhere_safe_to_send_nothing_is_sent(self):
        self.assertEqual(self.send(LAPTOP_EMAIL_TO="", EMAIL_HOST_USER=""), [])


@override_settings(**FAKE_TELEGRAM)
class TelegramOnHoldTests(SendingFixture):
    def setUp(self):
        models.Setting.put("channel-order", "email")
        user = User.objects.create_user("coord", "coord@example.org", "pw")
        regional_login(user=user, role=models.Login.Role.STAFFING)
        self.client.force_login(user)

    def test_telegram_is_off_when_the_channel_order_leaves_it_out(self):
        self.assertFalse(channels.telegram_on())
        models.Setting.put("channel-order", "telegram,email")
        self.assertTrue(channels.telegram_on())

    def test_a_connected_teacher_still_gets_email(self):
        self.link_telegram(self.teacher.person)
        self.assertEqual(channels.deliver(channels.Message(subject="Hi", body="B"), self.teacher.person), "email")

    def test_the_teacher_page_says_on_hold_and_has_no_connect_button(self):
        page = self.client.get(reverse("teacher_detail", args=[self.teacher.pk])).content.decode()
        self.assertIn("On hold", page)
        self.assertNotIn("Send a connection link", page)

    def test_connecting_is_refused(self):
        self.client.post(reverse("connect_telegram", args=[self.teacher.pk]))
        self.assertFalse(models.Notification.objects.filter(kind=Kind.CHAT_LINK).exists())


class PtAskRegionTests(SendingFixture):
    def setUp(self):
        user = User.objects.create_user("ptc", "ptc@example.org", "pw")
        regional_login(user=user, role=models.Login.Role.PT_SCHEDULING)
        self.client.force_login(user)
        far = models.Region.objects.create(name="Far Away")
        self.stranger = self.make_teacher("Stranger", email="s@example.org")
        self.stranger.serving_region = far
        self.stranger.save()

    def test_a_teacher_from_another_region_cannot_be_asked(self):
        response = self.client.post(
            reverse("pt_ask"), {"slot": self.slot.pk, "teacher": self.stranger.pk}
        )
        self.assertEqual(response.status_code, 404)
        self.assertFalse(models.Invitation.objects.filter(teacher=self.stranger).exists())

    def test_go_back_never_leaves_the_site(self):
        response = self.client.post(
            reverse("pt_seen"), {"next": "https://evil.example.com/"}
        )
        self.assertNotIn("evil.example.com", response.get("Location", ""))
