"""Review fixes, Batch 3: messages reach people and say the right thing (docs/review-fixes-dec-2026.md).

- People with no email are named on Send pages and in an admin email within the hour.
- The email limit counts the last 24 hours; held emails are tried hourly, not at night.
- Briefs stop after six failed tries and the admins are told.
- Only one sending run at a time.
- New dates get fresh nudges; stale messages of more kinds are called off.
- No "gentle reminder" for feedback nobody asked for.
- An inactive teacher gets no teacher messages.
- The pull-out email says who could take the seat.
- The part-time checks only run where part-time planning is on.
"""

from datetime import datetime, timedelta
from unittest import mock

from django.contrib.auth.models import User
from django.urls import reverse
from django.utils import timezone

from core import briefing, feedback, inviting, models, notify
from core.autoplan import alerts
from core.channels import email as email_channel
from core.testing import regional_login
from core.tests_briefing import BriefFixture
from core.tests_feedback import FeedbackFixture
from core.tests_sending import SendingFixture

Kind = models.Notification.Kind
Status = models.Notification.Status


def local(*args):
    return timezone.make_aware(datetime(*args))


def make_admin(name="ana"):
    person = models.Person.objects.create(full_name=f"Admin {name.title()}", email=f"{name}@example.org")
    user = User.objects.create_user(name, person.email, "pw")
    models.Login.objects.create(user=user, person=person, role=models.Login.Role.ADMIN)
    return person


class EmailLimitTests(SendingFixture):
    def test_the_limit_counts_the_last_24_hours(self):
        tally = models.DailyTally.objects.create
        tally(what="emails@15", day=local(2027, 3, 9).date(), count=5)  # yesterday 3 pm: counts
        tally(what="emails@09", day=local(2027, 3, 9).date(), count=7)  # yesterday 9 am: too old
        tally(what="emails@08", day=local(2027, 3, 10).date(), count=2)  # today 8 am: counts
        self.assertEqual(email_channel.sent_last_day(local(2027, 3, 10, 10, 30)), 7)

    def test_each_email_is_counted_by_the_hour(self):
        from django.core import mail

        notify.send_one(self.row())
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(email_channel.sent_last_day(), 1)

    def test_held_emails_are_tried_next_hour_but_not_at_night(self):
        self.assertEqual(timezone.localtime(notify.next_hour_for_email(local(2027, 3, 10, 14, 20))).hour, 15)
        late = timezone.localtime(notify.next_hour_for_email(local(2027, 3, 10, 21, 30)))
        self.assertEqual((late.day, late.hour), (11, 6))
        early = timezone.localtime(notify.next_hour_for_email(local(2027, 3, 10, 2, 0)))
        self.assertEqual((early.day, early.hour), (10, 6))


class FailureEmailTests(SendingFixture):
    def setUp(self):
        self.admin = make_admin()

    def test_a_teacher_with_no_email_is_named_with_their_phone(self):
        nobody = models.Person.objects.create(full_name="Nina Nomail", whatsapp_number="+919800000000")
        row = self.row(kind=Kind.INVITATION, person=nobody)
        notify.send_one(row)
        row.refresh_from_db()
        self.assertEqual(row.status, Status.SKIPPED)
        self.assertEqual(notify.queue_failure_alert(), 1)
        alert = models.Notification.objects.get(kind=Kind.SEND_FAILURES)
        self.assertIn("Nina Nomail (+919800000000)", alert.body)
        self.assertIn("call", alert.subject)

    def test_the_next_hour_tells_only_what_is_new(self):
        nobody = models.Person.objects.create(full_name="Nina Nomail")
        notify.send_one(self.row(kind=Kind.INVITATION, person=nobody))
        now = timezone.now()
        notify.queue_failure_alert(now)
        self.assertEqual(notify.queue_failure_alert(now + timedelta(hours=1)), 0, "nothing new")
        other = models.Person.objects.create(full_name="Omar Nomail")
        later = self.row(kind=Kind.INVITATION, person=other)
        with mock.patch("django.utils.timezone.now", return_value=now + timedelta(hours=1, minutes=5)):
            notify.send_one(later)
        self.assertEqual(notify.queue_failure_alert(now + timedelta(hours=1, minutes=10)), 1)
        newest = models.Notification.objects.filter(kind=Kind.SEND_FAILURES).order_by("-pk").first()
        self.assertIn("Omar", newest.body)
        self.assertNotIn("Nina", newest.body)


class OneRunAtATimeTests(SendingFixture):
    def test_a_second_run_waits_its_turn(self):
        claim = notify.take_run_lock()
        self.assertIsNotNone(claim)
        self.assertIsNone(notify.take_run_lock())
        notify.release_run_lock(claim)
        self.assertIsNotNone(notify.take_run_lock())

    def test_a_run_that_died_is_taken_over_after_half_an_hour(self):
        notify.take_run_lock()
        self.assertIsNotNone(notify.take_run_lock(timezone.now() + timedelta(minutes=31)))

    def test_the_command_stops_when_another_run_is_going(self):
        from django.core.management import call_command

        row = self.row()
        notify.take_run_lock()
        out = mock.Mock()
        call_command("send_due_notifications", stdout=out)
        row.refresh_from_db()
        self.assertEqual(row.status, Status.SCHEDULED)


class FreshNudgeTests(SendingFixture):
    def test_new_dates_bring_fresh_nudges(self):
        sent = timezone.now() - timedelta(days=3, hours=1)
        invitation = models.Invitation.objects.create(
            teacher_slot=self.slot, teacher=self.teacher, status=models.Invitation.Status.PENDING,
            sent_at=sent, deadline_at=timezone.now() + timedelta(days=10),
        )
        self.assertEqual(notify.queue_invitation_nudges(), 1)
        invitation.sent_at = timezone.now()
        invitation.save(update_fields=["sent_at"])
        self.assertEqual(notify.queue_invitation_nudges(timezone.now() + timedelta(days=3, hours=1)), 1)


class StaleTests(SendingFixture):
    def test_an_opt_out_ask_may_be_two_days_late_but_not_four(self):
        row = self.row(kind=Kind.PT_MONTH_OPEN)
        self.assertEqual(notify.out_of_date(row, row.scheduled_for + timedelta(days=2)), "")
        self.assertTrue(notify.out_of_date(row, row.scheduled_for + timedelta(days=4)))

    def test_a_no_reply_alert_about_an_answered_request_is_called_off(self):
        invitation = models.Invitation.objects.create(
            teacher_slot=self.slot, teacher=self.teacher, status=models.Invitation.Status.ACCEPTED,
        )
        row = self.row(kind=Kind.NO_REPLY, invitation=invitation)
        self.assertIn("closed", notify.out_of_date(row, timezone.now()))


class InactiveTeacherTests(SendingFixture):
    def test_an_inactive_teacher_gets_no_teacher_messages(self):
        self.teacher.is_active = False
        self.teacher.save()
        self.assertIsNone(self.row(kind=Kind.INVITATION))
        self.assertIsNotNone(self.row(kind=Kind.SEND_FAILURES), "still reachable as anything else")


class PullOutTests(SendingFixture):
    def test_the_pull_out_email_says_who_could_take_it(self):
        make_admin()
        assignment = models.Assignment.objects.create(teacher_slot=self.slot, teacher=self.teacher)
        inviting.pull_out(assignment, "Family wedding")
        email = models.Notification.objects.filter(kind=Kind.PULLED_OUT).first()
        self.assertIn("Who could take it: Bhavesh Rao", email.body)


class FeedbackDayOneTests(FeedbackFixture):
    def test_somebody_never_asked_gets_a_first_request_not_a_reminder(self):
        self.nurturer()
        self.satsang_ended(days_ago=3)  # the app's first day: nobody was asked on day 1
        feedback.queue_reminders(self.today)
        sent = models.Notification.objects.filter(kind=Kind.FEEDBACK)
        self.assertTrue(sent.exists())
        self.assertNotIn("gentle reminder", sent.first().body)

    def test_nurturing_hears_only_about_people_who_were_asked(self):
        self.nurturer()
        self.satsang_ended(days_ago=9)
        feedback.queue_reminders(self.today)
        self.assertFalse(models.Notification.objects.filter(kind=Kind.FEEDBACK_MISSING).exists())


class BriefTriesTests(BriefFixture):
    def test_after_six_failed_tries_the_brief_stops_and_admins_are_told(self):
        make_admin()
        with mock.patch.object(briefing, "send_card", side_effect=RuntimeError("mailbox full")):
            briefing.circulate(self.program)
            recipient = self.program.brief_recipients.first()
            self.program.brief_recipients.update(tries=5, tried_at=timezone.now() - timedelta(days=1))
            briefing.circulate(self.program, missed_only=True)
        recipient.refresh_from_db()
        self.assertEqual(recipient.tries, 6)
        self.assertTrue(models.Notification.objects.filter(kind=Kind.SEND_FAILURES, dedupe_key__startswith="brief-gave-up:").exists())
        with mock.patch.object(briefing, "send_card") as send:
            briefing.circulate(self.program, missed_only=True)
        send.assert_not_called()

    def test_a_failed_brief_waits_before_trying_again(self):
        with mock.patch.object(briefing, "send_card", side_effect=RuntimeError("down")):
            briefing.circulate(self.program)
        with mock.patch.object(briefing, "send_card") as send:
            briefing.circulate(self.program, missed_only=True)  # straight away: too soon
        send.assert_not_called()


class PartTimeChecksTests(SendingFixture):
    def test_nothing_part_time_runs_where_planning_is_off(self):
        with mock.patch("core.autoplan.people.profiles") as profiles:
            alerts.ready_deadlines()
        profiles.assert_not_called()


class SendPageWarningTests(SendingFixture):
    def test_the_send_page_names_people_with_no_email(self):
        nobody = self.make_teacher("Nina Nomail")
        inviting.place(self.slot, nobody)
        user = User.objects.create_user("coord", "coord@example.org", "pw")
        regional_login(user=user, role=models.Login.Role.STAFFING)
        self.client.force_login(user)
        page = self.client.get(reverse("plan_send")).content.decode()
        self.assertIn("no email on file", page)
        self.assertIn("Nina Nomail", page)
