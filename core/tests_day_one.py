"""No flood on day one, a daily email limit, a limit on sign-in links, missed days made up.

Session C of docs/go-live-fixes.md. The rules under test:

- A centre representative is reminded only about programs in the next 60 days (a
  setting), in one summary listing all of them rather than one message per program.
- A program that was already weblisted when it was added (by the import) is not
  announced as "now weblisted".
- Email stops at a daily limit. The rest wait until tomorrow, never dropped, and urgent
  messages go first, with the last tenth of the day's emails kept for them.
- One sign-in link per address every 5 minutes, and at most 10 requests an hour from one
  place. The page answers the same either way, and the email goes after it has answered.
- When the scheduler was down for a day or two, the reminders it missed go when it is
  back, up to three days late. The very first run makes up nothing.
"""

from datetime import datetime, time, timedelta
from unittest import mock

from django.contrib.auth.models import AnonymousUser
from django.core import mail
from django.core.cache import cache
from django.test import RequestFactory, override_settings
from django.urls import reverse
from django.utils import timezone

from core import feedback, inviting, models, notify, signin, views
from core.tests_access import AccessFixture
from core.tests_centre import CentreFixture
from core.tests_feedback import FeedbackFixture
from core.tests_notifications import FAKE_TELEGRAM, ChannelFixture
from core.tests_sending import SendingFixture

Status = models.Notification.Status
Kind = models.Notification.Kind
EMAILS = models.DailyTally.EMAILS


# ------------------------------------------------------------------ C1 venue summary


class VenueSummaryTests(CentreFixture):
    def setUp(self):
        super().setUp()
        self.today = timezone.localdate()
        self.move(self.program, 50)  # far from its venue milestone: reminded weekly

    def move(self, program, days):
        program.start_date = self.today + timedelta(days=days)
        program.end_date = program.start_date
        program.save()

    def program_in(self, days):
        return models.Program.objects.create(
            program_type=self.program_type,
            centre=self.centre,
            language=self.hindi,
            start_date=self.today + timedelta(days=days),
            end_date=self.today + timedelta(days=days),
        )

    @staticmethod
    def shown(program):
        from core import wording

        return wording.day(program.start_date)

    def summaries(self):
        return models.Notification.objects.filter(kind=Kind.VENUE_REMINDER).order_by("pk")

    def test_only_programs_in_the_next_60_days(self):
        far = self.program_in(61)
        notify.queue_venue_reminders(self.today)
        body = self.summaries().get().body
        self.assertIn(self.shown(self.program), body)
        self.assertNotIn(self.shown(far), body)

    def test_nothing_at_all_when_every_program_is_further_out(self):
        self.move(self.program, 90)
        self.assertEqual(notify.queue_venue_reminders(self.today), 0)

    def test_the_region_chooses_how_far_ahead(self):
        far = self.program_in(90)
        models.Setting.put("venue-reminder-within-days", "100", region=self.region)
        notify.queue_venue_reminders(self.today)
        self.assertIn(self.shown(far), self.summaries().get().body)

    def test_one_message_lists_every_program_without_a_venue(self):
        soon = self.program_in(20)
        notify.queue_venue_reminders(self.today)
        row = self.summaries().get()
        self.assertEqual(row.person, self.rep_person)
        self.assertIn(self.shown(soon), row.body)
        self.assertIn(self.shown(self.program), row.body)
        self.assertIn("2 programs", row.subject)
        self.assertLess(row.body.index(self.shown(soon)), row.body.index(self.shown(self.program)), "soonest first")

    def test_not_again_the_next_day_but_again_a_week_later(self):
        notify.queue_venue_reminders(self.today)
        notify.queue_venue_reminders(self.today + timedelta(days=3))
        self.assertEqual(self.summaries().count(), 1)
        notify.queue_venue_reminders(self.today + timedelta(days=7))
        self.assertEqual(self.summaries().count(), 2)

    def test_a_program_coming_into_range_brings_the_next_summary_forward(self):
        coming = self.program_in(61)
        notify.queue_venue_reminders(self.today)
        self.assertNotIn(self.shown(coming), self.summaries().last().body)
        notify.queue_venue_reminders(self.today + timedelta(days=1))
        self.assertEqual(self.summaries().count(), 2)
        self.assertIn(self.shown(coming), self.summaries().last().body)

    def test_a_program_added_since_the_last_summary_brings_it_forward(self):
        notify.queue_venue_reminders(self.today)
        added = self.program_in(30)
        models.Program.objects.filter(pk=added.pk).update(
            created_at=timezone.now() + timedelta(days=1)
        )
        notify.queue_venue_reminders(self.today + timedelta(days=1))
        self.assertEqual(self.summaries().count(), 2)

    def test_the_summary_opens_the_board(self):
        notify.queue_venue_reminders(self.today)
        action = notify.render(self.summaries().get()).actions[0]
        self.assertEqual(action.label, "Add the venues")

    def test_the_built_in_wording_knows_every_word_it_uses(self):
        from core import wording

        for channel in (wording.EMAIL, wording.CHAT):
            self.assertEqual(wording.unknown_words("venue_reminder", *wording.MESSAGES["venue_reminder"][channel]), [])


# ---------------------------------------------------------- C2 weblisted by the import


class WeblistedNoticeTests(ChannelFixture):
    def setUp(self):
        models.Assignment.objects.create(teacher_slot=self.slot, teacher=self.teacher)

    def test_a_program_added_already_weblisted_is_not_announced(self):
        created = models.Program.objects.get(pk=self.program.pk).created_at
        models.Program.objects.filter(pk=self.program.pk).update(
            weblisted_at=created - timedelta(seconds=5)
        )
        self.assertEqual(notify.queue_weblisted(), 0)

    def test_a_program_weblisted_after_it_was_added_is_announced(self):
        models.Program.objects.filter(pk=self.program.pk).update(
            created_at=timezone.now() - timedelta(days=1), weblisted_at=timezone.now()
        )
        self.assertEqual(notify.queue_weblisted(), 1)


# ------------------------------------------------------------------ C3 daily email limit


class DailyLimitTests(SendingFixture):
    def setUp(self):
        models.Setting.put("daily-email-cap", "3")

    def tomorrow_morning(self):
        tomorrow = timezone.localdate() + timedelta(days=1)
        return timezone.make_aware(datetime.combine(tomorrow, time(6)))

    def test_past_the_limit_the_rest_wait_and_are_tried_hourly(self):
        # Since the Dec 2026 review the limit counts the last 24 hours, so held emails
        # are tried again next hour (never at night), not only the next morning.
        for _ in range(5):
            self.row()
        now = timezone.now()
        tally = notify.send_due(now=now)
        self.assertEqual(len(mail.outbox), 3)
        self.assertEqual(tally["held"], 2)
        held = models.Notification.objects.filter(status=Status.SCHEDULED)
        self.assertEqual(held.count(), 2)
        for row in held:
            self.assertEqual(row.retry_at, notify.next_hour_for_email(now))
            self.assertEqual(row.attempts, 0, "waiting for the limit is not a failed try")
            self.assertIn("limit", row.error)

    def test_held_messages_go_the_next_day(self):
        for _ in range(5):
            self.row()
        notify.send_due()
        models.DailyTally.objects.all().delete()  # a new day's count
        notify.send_due(now=self.tomorrow_morning() + timedelta(minutes=1))
        self.assertEqual(len(mail.outbox), 5)

    def test_urgent_messages_go_first(self):
        models.Setting.put("daily-email-cap", "1")
        routine = self.row(late=timedelta(hours=2))
        urgent = self.row(kind=Kind.SIGN_IN)
        notify.send_due()
        self.assertEqual(models.Notification.objects.get(pk=urgent.pk).status, Status.SENT)
        self.assertEqual(models.Notification.objects.get(pk=routine.pk).status, Status.SCHEDULED)

    def test_the_last_tenth_is_kept_for_urgent_messages(self):
        models.Setting.put("daily-email-cap", "10")
        from core.channels.email import hour_key

        here = timezone.localtime()
        models.DailyTally.add(hour_key(here.hour), here.date(), 9)
        routine = self.row()
        urgent = self.row(kind=Kind.INVITATION)
        notify.send_due()
        self.assertEqual(models.Notification.objects.get(pk=routine.pk).status, Status.SCHEDULED)
        self.assertEqual(models.Notification.objects.get(pk=urgent.pk).status, Status.SENT)

    def test_every_email_sent_is_counted(self):
        self.row()
        self.row()
        notify.send_due()
        self.assertEqual(models.DailyTally.total(EMAILS, timezone.localdate()), 2)

    def test_no_limit_when_set_to_zero(self):
        models.Setting.put("daily-email-cap", "0")
        for _ in range(5):
            self.row()
        notify.send_due()
        self.assertEqual(len(mail.outbox), 5)

    @override_settings(**FAKE_TELEGRAM)
    def test_telegram_is_not_held(self):
        models.DailyTally.add(EMAILS, timezone.localdate(), 3)
        self.link_telegram(self.teacher.person)
        ok = mock.Mock(status_code=200, **{"json.return_value": {"ok": True, "result": {"message_id": 1}}})
        with mock.patch("core.channels.telegram.requests.post", return_value=ok):
            row = self.row(send_by=models.Notification.Channel.TELEGRAM)
            notify.send_due()
        self.assertEqual(models.Notification.objects.get(pk=row.pk).status, Status.SENT)


# ------------------------------------------------------------------ C4 sign-in limits


@override_settings(SITE_BASE_URL="https://programs.example.org")
class SignInLimitTests(AccessFixture):
    def setUp(self):
        cache.clear()

    def ask(self, email="anita@example.org", ip="10.0.0.1"):
        return self.client.post(reverse("request_sign_in"), {"email": email}, REMOTE_ADDR=ip)

    def test_a_second_request_within_five_minutes_sends_nothing_more(self):
        self.ask()
        response = self.ask()
        self.assertContains(response, "If that address is on our list")
        self.assertEqual(len(mail.outbox), 1)

    def test_after_five_minutes_another_link_goes(self):
        self.ask()
        models.Notification.objects.update(scheduled_for=timezone.now() - timedelta(minutes=6))
        self.ask()
        self.assertEqual(len(mail.outbox), 2)

    def test_too_many_requests_from_one_place_are_ignored(self):
        for n in range(10):
            self.ask(email=f"nobody{n}@example.org")
        response = self.ask()
        self.assertContains(response, "If that address is on our list")
        self.assertEqual(mail.outbox, [])
        self.ask(ip="10.0.0.2")
        self.assertEqual(len(mail.outbox), 1, "somebody else is not held up")

    def test_the_link_goes_after_the_page_has_answered(self):
        request = RequestFactory().post(reverse("request_sign_in"), {"email": "anita@example.org"})
        request.user = AnonymousUser()
        response = views.request_sign_in(request)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(mail.outbox, [], "nothing is sent while the page is answering")
        self.assertTrue(models.Notification.objects.filter(kind=Kind.SIGN_IN, status=Status.SCHEDULED).exists())
        response.close()
        self.assertEqual(len(mail.outbox), 1)

    def test_behind_a_proxy_the_address_it_saw_is_used(self):
        request = RequestFactory().post("/", REMOTE_ADDR="10.9.9.9", HTTP_X_FORWARDED_FOR="1.1.1.1, 203.0.113.7")
        self.assertEqual(signin.client_ip(request), "10.9.9.9")
        with override_settings(BEHIND_PROXY=True):
            self.assertEqual(signin.client_ip(request), "203.0.113.7")


# ------------------------------------------------------------------ C5 missed days


class CatchUpTests(ChannelFixture):
    def setUp(self):
        self.today = timezone.localdate()
        models.Assignment.objects.create(teacher_slot=self.slot, teacher=self.teacher)

    def last_ran(self, days_ago):
        models.DailyTally.add(models.DailyTally.SWEEP, self.today - timedelta(days=days_ago))

    def starts_in(self, days):
        self.program.start_date = self.today + timedelta(days=days)
        self.program.end_date = self.program.start_date
        self.program.save()

    def reminders(self):
        return models.Notification.objects.filter(kind=Kind.PROGRAM_REMINDER)

    def test_the_first_run_ever_makes_up_nothing(self):
        self.starts_in(2)
        self.assertEqual(notify.queue_program_reminders(self.today), 0)

    def test_a_reminder_missed_while_the_scheduler_was_down_goes_when_it_is_back(self):
        self.starts_in(2)  # yesterday it was 3 days away: a reminder day
        self.last_ran(days_ago=2)
        self.assertEqual(notify.queue_program_reminders(self.today), 1)
        self.assertIn("in 2 days", self.reminders().get().body)

    def test_nothing_extra_when_no_day_was_missed(self):
        self.starts_in(2)
        self.last_ran(days_ago=1)
        self.assertEqual(notify.queue_program_reminders(self.today), 0)

    def test_the_day_before_reminder_goes_on_the_day_if_it_was_missed(self):
        self.starts_in(0)
        self.last_ran(days_ago=2)
        notify.queue_program_reminders(self.today)
        self.assertIn("today", self.reminders().get().body)

    def test_at_most_three_missed_days_are_made_up(self):
        self.starts_in(10)  # 14 days away was four days ago
        self.last_ran(days_ago=10)
        self.assertEqual(notify.queue_program_reminders(self.today), 0)

    def test_once_made_up_it_is_not_sent_again(self):
        self.starts_in(2)
        self.last_ran(days_ago=2)
        notify.queue_program_reminders(self.today)
        self.assertEqual(notify.queue_program_reminders(self.today), 0)

    def test_a_missed_milestone_warning_goes_late(self):
        models.create_stage_statuses(self.program)
        stage = self.program.stage_statuses.get(process_stage__code="venue_confirmation")
        stage.due_date = self.today + timedelta(days=5)  # 7 days before was two days ago
        stage.save()
        models.StageOwner.objects.create(
            program_category=self.category, process_stage=stage.process_stage, person=self.other.person
        )
        self.last_ran(days_ago=3)
        self.assertEqual(notify.queue_stage_alerts(self.today), 1)
        self.assertIn("is due in 5 days", models.Notification.objects.get(kind=Kind.STAGE_DUE).body)

    def test_a_missed_nudge_goes_late(self):
        models.Assignment.objects.all().delete()
        invitation = inviting.send_invitation(self.slot, self.teacher)
        invitation.sent_at = timezone.now() - timedelta(days=4)  # day 3 was missed
        invitation.save()
        self.assertEqual(notify.queue_invitation_nudges(), 0)
        self.last_ran(days_ago=2)
        self.assertEqual(notify.queue_invitation_nudges(), 1)

    def test_the_sweep_records_that_it_ran(self):
        notify.queue_all(self.today)
        self.assertEqual(models.DailyTally.total(models.DailyTally.SWEEP, self.today), 1)


class FeedbackCatchUpTests(FeedbackFixture):
    def test_a_missed_feedback_ask_goes_late(self):
        self.satsang_ended(days_ago=2)  # day 1 was missed
        models.DailyTally.add(models.DailyTally.SWEEP, self.today - timedelta(days=2))
        feedback.queue_reminders(self.today)
        self.assertTrue(models.Notification.objects.filter(kind=Kind.FEEDBACK).exists())
