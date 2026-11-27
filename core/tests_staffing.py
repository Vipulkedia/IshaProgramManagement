"""Batch 3 of the October 2026 review: invitations on every channel, decline alerts by
email, and teachers marking their own days.
"""

from datetime import timedelta
from unittest import mock

from django.contrib.auth.models import User
from django.core import mail
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from core import dates, inviting, models, notify
from core.tests_notifications import FAKE_TELEGRAM, ChannelFixture
from core.testing import regional_login


class BothChannelsTests(ChannelFixture):
    @override_settings(**FAKE_TELEGRAM)
    def test_an_invitation_goes_by_telegram_and_by_email(self):
        self.link_telegram(self.teacher.person, "9001")
        invitation = inviting.send_invitation(self.slot, self.teacher)
        rows = models.Notification.objects.filter(invitation=invitation)
        self.assertEqual(sorted(rows.values_list("send_by", flat=True)), ["email", "telegram"])

        with mock.patch("core.channels.telegram.call", return_value={"message_id": 1}) as api:
            tally = notify.send_due()
        self.assertEqual(tally["sent"], 2)
        self.assertEqual(api.call_args.args[0], "sendMessage")
        self.assertEqual(mail.outbox[-1].to, ["anita@example.org"])

    def test_without_telegram_the_invitation_still_goes_by_email(self):
        invitation = inviting.send_invitation(self.slot, self.teacher)
        rows = models.Notification.objects.filter(invitation=invitation)
        self.assertEqual(list(rows.values_list("send_by", flat=True)), ["email"])

    def test_someone_reachable_nowhere_still_shows_in_the_log(self):
        nobody = self.make_teacher("No Contact")
        invitation = inviting.send_invitation(self.slot, nobody)
        row = models.Notification.objects.get(invitation=invitation)
        notify.send_one(row)
        row.refresh_from_db()
        self.assertEqual(row.status, models.Notification.Status.SKIPPED)

    @override_settings(**FAKE_TELEGRAM)
    def test_nudges_go_both_ways_too(self):
        self.link_telegram(self.teacher.person, "9001")
        invitation = inviting.send_invitation(self.slot, self.teacher)
        invitation.sent_at = timezone.now() - timedelta(days=3)
        invitation.save()
        notify.queue_invitation_nudges()
        nudges = models.Notification.objects.filter(kind=models.Notification.Kind.NUDGE)
        self.assertEqual(nudges.count(), 2)

    @override_settings(**FAKE_TELEGRAM)
    def test_a_decline_alert_goes_by_email_even_to_someone_on_telegram(self):
        person = models.Person.objects.create(full_name="Sita", email="sita@example.org")
        user = User.objects.create_user("sita", person.email, "pw")
        regional_login(user=user, person=person, role=models.Login.Role.STAFFING)
        self.link_telegram(person, "4242")

        invitation = inviting.send_invitation(self.slot, self.teacher)
        inviting.record_response(invitation, accepted=False, channel="email")
        proposal = models.Notification.objects.get(kind=models.Notification.Kind.PROPOSAL)
        self.assertEqual(proposal.send_by, "email")

        with mock.patch("core.channels.telegram.call") as api:
            notify.send_one(proposal)
        api.assert_not_called()
        self.assertEqual(mail.outbox[-1].to, ["sita@example.org"])


class DateRangeTests(ChannelFixture):
    def setUp(self):
        self.today = timezone.localdate()

    def day(self, n):
        return self.today + timedelta(days=n)

    def test_picked_days_are_kept_as_merged_ranges(self):
        dates.replace(self.teacher, dates.FREE, {self.day(1), self.day(2), self.day(3), self.day(7)})
        rows = list(self.teacher.available_dates.values_list("start_date", "end_date"))
        self.assertEqual(rows, [(self.day(1), self.day(3)), (self.day(7), self.day(7))])

    def test_saving_again_replaces_the_picture(self):
        dates.replace(self.teacher, dates.FREE, {self.day(1), self.day(2)})
        dates.replace(self.teacher, dates.FREE, {self.day(5)})
        self.assertEqual(dates.marked_days(self.teacher, dates.FREE), {self.day(5)})

    def test_the_past_part_of_a_range_is_left_alone(self):
        models.AvailableDate.objects.create(
            teacher=self.teacher, start_date=self.day(-5), end_date=self.day(5)
        )
        dates.replace(self.teacher, dates.FREE, set())
        row = self.teacher.available_dates.get()
        self.assertEqual((row.start_date, row.end_date), (self.day(-5), self.day(-1)))

    def test_a_range_can_be_added_and_taken_off(self):
        dates.add_range(self.teacher, dates.AWAY, self.day(10), self.day(20))
        dates.remove_range(self.teacher, dates.AWAY, self.day(14), self.day(15))
        rows = list(self.teacher.blackouts.values_list("start_date", "end_date"))
        self.assertEqual(rows, [(self.day(10), self.day(13)), (self.day(16), self.day(20))])

    def test_coverage_needs_every_day_of_the_program(self):
        dates.replace(self.teacher, dates.FREE, {self.day(1), self.day(2)})
        self.assertTrue(dates.covers(self.teacher, self.day(1), self.day(2)))
        self.assertFalse(dates.covers(self.teacher, self.day(2), self.day(3)))


class RankingByOwnDatesTests(ChannelFixture):
    """The program runs on days 40 and 41."""

    def setUp(self):
        self.start = self.program.start_date
        self.full_timer = self.make_teacher("Full Timer", "ft@example.org")
        self.full_timer.commitment = models.Teacher.Commitment.FULL_TIME
        self.full_timer.save()

    def row_for(self, teacher):
        return next(r for r in inviting.rank_candidates(self.slot) if r["teacher"] == teacher)

    def test_a_part_timer_with_no_dates_is_shown_lower_and_tagged(self):
        rows = inviting.rank_candidates(self.slot)
        names = [r["teacher"] for r in rows]
        self.assertLess(names.index(self.full_timer), names.index(self.teacher))
        row = self.row_for(self.teacher)
        self.assertEqual(inviting.availability_note(row), "no dates given")

    def test_a_part_timer_free_on_those_days_ranks_with_the_full_timers(self):
        dates.add_range(self.teacher, dates.FREE, self.start, self.program.end_date)
        self.assertEqual(inviting.availability_note(self.row_for(self.teacher)), "free")

    def test_free_days_that_miss_the_program_rank_below_no_dates(self):
        dates.add_range(self.teacher, dates.FREE, self.start + timedelta(days=10), self.start + timedelta(days=12))
        rows = [r["teacher"] for r in inviting.rank_candidates(self.slot)]
        self.assertLess(rows.index(self.other), rows.index(self.teacher))
        self.assertIn("not on the days", inviting.availability_note(self.row_for(self.teacher)))

    def test_soft_tags_can_still_be_invited(self):
        """Only clashes and days away block; missing dates never do."""
        inviting.send_invitation(self.slot, self.teacher)

    def test_a_full_timer_away_on_those_days_cannot_be_chosen(self):
        dates.add_range(self.full_timer, dates.AWAY, self.start, self.start)
        self.assertTrue(self.row_for(self.full_timer)["blacked_out"])


class MyDatesPageTests(ChannelFixture):
    def sign_in(self, teacher):
        user = User.objects.create_user(teacher.person.full_name.split()[0].lower(), "", "pw")
        models.Login.objects.create(user=user, person=teacher.person, role=models.Login.Role.TEACHER)
        self.client.force_login(user)

    def test_a_part_timer_marks_the_days_they_can_teach(self):
        self.sign_in(self.teacher)
        first = timezone.localdate() + timedelta(days=3)
        second = first + timedelta(days=1)
        self.client.post(
            reverse("my_dates"),
            {"action": "calendar", "days": f"{first.isoformat()},{second.isoformat()}"},
        )
        self.assertEqual(
            list(self.teacher.available_dates.values_list("start_date", "end_date")),
            [(first, second)],
        )
        self.assertFalse(self.teacher.blackouts.exists())

    def test_a_full_timer_marks_the_days_they_are_away(self):
        self.other.commitment = models.Teacher.Commitment.FULL_TIME
        self.other.save()
        self.sign_in(self.other)
        start = timezone.localdate() + timedelta(days=5)
        self.client.post(
            reverse("my_dates"),
            {"action": "add", "start": start.isoformat(), "end": (start + timedelta(days=9)).isoformat()},
        )
        row = self.other.blackouts.get()
        self.assertEqual(row.day_count, 10)

    def test_the_page_shows_what_is_marked(self):
        self.sign_in(self.teacher)
        day = timezone.localdate() + timedelta(days=2)
        dates.replace(self.teacher, dates.FREE, {day})
        response = self.client.get(reverse("my_dates"))
        self.assertContains(response, f'data-day="{day.isoformat()}"')
        self.assertContains(response, "is-marked")

    def test_past_dates_are_refused(self):
        self.sign_in(self.teacher)
        past = timezone.localdate() - timedelta(days=3)
        response = self.client.post(
            reverse("my_dates"), {"action": "add", "start": past.isoformat()}, follow=True
        )
        self.assertContains(response, "already past")
        self.assertFalse(self.teacher.available_dates.exists())

    def test_a_coordinator_has_no_dates_page(self):
        user = User.objects.create_superuser("admin", "a@example.org", "pw")
        self.client.force_login(user)
        self.assertRedirects(self.client.get(reverse("my_dates")), reverse("dashboard"))
