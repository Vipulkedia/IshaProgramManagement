"""Sending safely: once only, tried again when a send breaks, nothing stale, someone told.

Session B of docs/go-live-fixes.md. The rules under test:

- A message is claimed before it is sent, so two runs that overlap send it once.
- A send that was interrupted part-way is picked up again after half an hour.
- "No address on file" is Skipped. A send that *broke* (mail server down, quota hit) is
  tried again later, waiting longer each time, and marked Failed after six tries.
- A message that has gone out of date is called off with the reason, not sent.
- Admins get one email a day when anything has failed.
- A teacher who blocked the bot is unlinked, and Telegram's "slow down" is honoured.
"""

import smtplib
from datetime import timedelta
from unittest import mock

from django.contrib.auth.models import User
from django.core import mail
from django.core.management import call_command
from django.test import override_settings
from django.utils import timezone

from core import channels, models, notify
from core.testing import regional_login
from core.tests_notifications import FAKE_TELEGRAM, ChannelFixture

Status = models.Notification.Status
Kind = models.Notification.Kind


class SendingFixture(ChannelFixture):
    def row(self, kind=Kind.WEBLISTED, person=None, late=timedelta(minutes=1), **fields):
        return notify.queue(
            kind,
            person or self.teacher.person,
            subject="Hello",
            body="Body",
            scheduled_for=timezone.now() - late,
            dedupe_key=f"test:{models.Notification.objects.count()}",
            **fields,
        )

    def mail_breaks(self):
        return mock.patch(
            "core.channels.email.send_mail",
            side_effect=smtplib.SMTPServerDisconnected("Connection unexpectedly closed"),
        )


class OnceOnlyTests(SendingFixture):
    def test_two_runs_that_reach_the_same_message_send_it_once(self):
        row = self.row()
        first = models.Notification.objects.get(pk=row.pk)
        second = models.Notification.objects.get(pk=row.pk)  # the other run's copy
        notify.send_one(first)
        self.assertIsNone(notify.send_one(second))
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(models.Notification.objects.get(pk=row.pk).status, Status.SENT)

    def test_an_interrupted_send_is_picked_up_again_after_half_an_hour(self):
        row = self.row()
        models.Notification.objects.filter(pk=row.pk).update(
            status=Status.SENDING, last_tried_at=timezone.now() - timedelta(minutes=31)
        )
        self.assertEqual(notify.send_due()["sent"], 1)

    def test_a_send_in_progress_is_left_alone(self):
        row = self.row()
        models.Notification.objects.filter(pk=row.pk).update(
            status=Status.SENDING, last_tried_at=timezone.now() - timedelta(minutes=2)
        )
        self.assertEqual(notify.send_due()["sent"], 0)
        self.assertEqual(mail.outbox, [])


class TryAgainTests(SendingFixture):
    def test_a_broken_send_is_tried_again_later_not_skipped(self):
        row = self.row()
        with self.mail_breaks():
            tally = notify.send_due()
        self.assertEqual(tally["retrying"], 1)
        row.refresh_from_db()
        self.assertEqual(row.status, Status.SCHEDULED)
        self.assertEqual(row.attempts, 1)
        self.assertGreater(row.retry_at, timezone.now())
        self.assertIn("Connection unexpectedly closed", row.error)

        # Not before its time...
        self.assertEqual(notify.send_due()["sent"], 0)
        # ...and then it goes, with the old error cleared.
        later = row.retry_at + timedelta(seconds=1)
        self.assertEqual(notify.send_due(now=later)["sent"], 1)
        row.refresh_from_db()
        self.assertEqual((row.status, row.error), (Status.SENT, ""))

    def test_each_wait_is_longer_than_the_last(self):
        row = self.row()
        waits = []
        now = timezone.now()
        with self.mail_breaks():
            for _ in range(3):
                notify.send_due(now=now)
                row.refresh_from_db()
                waits.append(row.retry_at - now)
                now = row.retry_at + timedelta(seconds=1)
        self.assertLess(waits[0], waits[1])
        self.assertLess(waits[1], waits[2])

    def test_it_is_marked_failed_after_six_tries(self):
        row = self.row()
        now = timezone.now()
        with self.mail_breaks():
            for _ in range(notify.MAX_TRIES):
                notify.send_due(now=now)
                row.refresh_from_db()
                now = (row.retry_at or now) + timedelta(seconds=1)
        self.assertEqual(row.status, Status.FAILED)
        self.assertEqual(row.attempts, notify.MAX_TRIES)
        self.assertIn("6 tries", row.error)

    def test_nobody_to_send_to_is_still_skipped_straight_away(self):
        nobody = models.Person.objects.create(full_name="No Contact")
        row = self.row(person=nobody)
        notify.send_due()
        row.refresh_from_db()
        self.assertEqual((row.status, row.attempts), (Status.SKIPPED, 0))


class OutOfDateTests(SendingFixture):
    def test_a_reminder_more_than_a_day_late_is_called_off(self):
        row = self.row(Kind.PROGRAM_REMINDER, program=self.program, late=timedelta(hours=30))
        notify.send_due()
        row.refresh_from_db()
        self.assertEqual(row.status, Status.CANCELLED)
        self.assertIn("late", row.error)
        self.assertEqual(mail.outbox, [])

    def test_a_reminder_a_little_late_still_goes(self):
        row = self.row(Kind.PROGRAM_REMINDER, program=self.program, late=timedelta(hours=3))
        notify.send_due()
        row.refresh_from_db()
        self.assertEqual(row.status, Status.SENT)

    def test_a_reminder_for_a_program_already_started_is_called_off(self):
        self.program.start_date = timezone.localdate() - timedelta(days=1)
        self.program.save()
        row = self.row(Kind.PROGRAM_REMINDER, program=self.program)
        notify.send_due()
        row.refresh_from_db()
        self.assertEqual(row.status, Status.CANCELLED)

    def test_a_nudge_for_a_closed_invitation_is_called_off(self):
        invitation = models.Invitation.objects.create(
            teacher_slot=self.slot,
            teacher=self.teacher,
            status=models.Invitation.Status.DECLINED,
        )
        row = self.row(Kind.NUDGE, program=self.program, invitation=invitation)
        notify.send_due()
        row.refresh_from_db()
        self.assertEqual(row.status, Status.CANCELLED)
        self.assertIn("closed", row.error)


class FailureAlertTests(SendingFixture):
    def setUp(self):
        self.admin = models.Person.objects.create(full_name="Admin Ana", email="ana@example.org")
        user = User.objects.create_user("ana", self.admin.email, "pw")
        models.Login.objects.create(user=user, person=self.admin, role=models.Login.Role.ADMIN)

    def failed_row(self):
        row = self.row()
        models.Notification.objects.filter(pk=row.pk).update(
            status=Status.FAILED, error="Gave up", last_tried_at=timezone.now()
        )
        return row

    def test_admins_are_told_once_a_day_when_anything_failed(self):
        self.failed_row()
        self.assertEqual(notify.queue_failure_alert(), 1)
        alert = models.Notification.objects.get(kind=Kind.SEND_FAILURES)
        self.assertEqual((alert.person, alert.send_by), (self.admin, "email"))
        self.assertIn("1 message", alert.body)
        self.failed_row()
        self.assertEqual(notify.queue_failure_alert(), 0, "once a day is enough")

    def test_nothing_failed_means_no_alert(self):
        self.row()
        self.assertEqual(notify.queue_failure_alert(), 0)

    def test_staffing_coordinators_are_not_sent_it(self):
        sita = models.Person.objects.create(full_name="Sita", email="sita@example.org")
        user = User.objects.create_user("sita", sita.email, "pw")
        regional_login(user=user, person=sita, role=models.Login.Role.STAFFING)
        self.failed_row()
        notify.queue_failure_alert()
        alerts = models.Notification.objects.filter(kind=Kind.SEND_FAILURES)
        self.assertEqual([a.person for a in alerts], [self.admin])

    @override_settings(HEALTHCHECK_URL="https://hc.example.org/ping/abc")
    def test_each_run_pings_the_still_alive_address(self):
        with mock.patch("core.management.commands.send_due_notifications.requests.get") as get:
            call_command("send_due_notifications", verbosity=0)
        get.assert_called_once()
        self.assertEqual(get.call_args.args[0], "https://hc.example.org/ping/abc")

    def test_no_ping_when_no_address_is_set(self):
        with mock.patch("core.management.commands.send_due_notifications.requests.get") as get:
            call_command("send_due_notifications", verbosity=0)
        get.assert_not_called()


@override_settings(**FAKE_TELEGRAM)
class TelegramMannersTests(SendingFixture):
    def telegram_says(self, code, description, retry_after=None):
        payload = {"ok": False, "error_code": code, "description": description}
        if retry_after:
            payload["parameters"] = {"retry_after": retry_after}
        response = mock.Mock(status_code=code)
        response.json.return_value = payload
        return response

    def test_a_teacher_who_blocked_the_bot_is_unlinked_and_gets_email(self):
        account = self.link_telegram(self.teacher.person, "9001")
        blocked = self.telegram_says(403, "Forbidden: bot was blocked by the user")
        with mock.patch("core.channels.telegram.requests.post", return_value=blocked):
            used = channels.deliver(channels.Message(subject="Hi", body="B"), self.teacher.person)
        self.assertEqual(used, "email")
        account.refresh_from_db()
        self.assertFalse(account.is_active)

    def test_slow_down_is_honoured_once(self):
        self.link_telegram(self.teacher.person, "9001")
        ok = mock.Mock(status_code=200)
        ok.json.return_value = {"ok": True, "result": {"message_id": 7}}
        replies = [self.telegram_says(429, "Too Many Requests: retry after 2", retry_after=2), ok]
        with mock.patch("core.channels.telegram.requests.post", side_effect=replies), \
                mock.patch("core.channels.telegram.time.sleep") as sleep:
            used = channels.deliver(channels.Message(subject="Hi", body="B"), self.teacher.person)
        self.assertEqual(used, "telegram")
        sleep.assert_called_once_with(2)


class SettingsTests(SendingFixture):
    def test_email_gives_up_rather_than_waiting_forever(self):
        from django.conf import settings

        self.assertTrue(0 < settings.EMAIL_TIMEOUT <= 60)
