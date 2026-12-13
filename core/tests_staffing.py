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


class DaysAwayTests(ChannelFixture):
    """Every teacher marks days away, each stretch with its reason (13 Dec 2026)."""

    def setUp(self):
        self.today = timezone.localdate()

    def day(self, n):
        return self.today + timedelta(days=n)

    def test_a_stretch_is_kept_with_its_reason_and_comment(self):
        dates.add_away(self.teacher, self.day(3), self.day(10), "silence", comment="At the ashram")
        row = self.teacher.blackouts.get()
        self.assertEqual((row.start_date, row.end_date, row.reason_text, row.note), (self.day(3), self.day(10), "Silence", "At the ashram"))

    def test_stretches_side_by_side_stay_apart(self):
        dates.add_away(self.teacher, self.day(1), self.day(3), "silence")
        dates.add_away(self.teacher, self.day(4), self.day(5), "training")
        self.assertEqual([r.reason_text for r in dates.upcoming(self.teacher)], ["Silence", "Training"])

    def test_others_needs_words_and_a_reason_is_needed(self):
        with self.assertRaisesMessage(ValueError, "other reason"):
            dates.add_away(self.teacher, self.day(1), self.day(1), "other")
        with self.assertRaisesMessage(ValueError, "choose a reason"):
            dates.add_away(self.teacher, self.day(1), self.day(1), "")
        row = dates.add_away(self.teacher, self.day(1), self.day(1), "other", "Family wedding")
        self.assertEqual(row.reason_text, "Family wedding")

    def test_past_days_are_refused_and_a_range_begun_earlier_starts_today(self):
        with self.assertRaisesMessage(ValueError, "already past"):
            dates.add_away(self.teacher, self.day(-5), self.day(-1), "eoe")
        row = dates.add_away(self.teacher, self.day(-5), self.day(2), "eoe")
        self.assertEqual(row.start_date, self.today)

    def test_taking_a_stretch_off_keeps_its_past_part(self):
        row = models.BlackoutDate.objects.create(teacher=self.teacher, start_date=self.day(-5), end_date=self.day(5))
        dates.remove_away(self.teacher, row.pk)
        row.refresh_from_db()
        self.assertEqual((row.start_date, row.end_date), (self.day(-5), self.day(-1)))


class RankingByOwnDatesTests(ChannelFixture):
    """The program runs on days 40 and 41."""

    def setUp(self):
        self.start = self.program.start_date
        self.full_timer = self.make_teacher("Full Timer", "ft@example.org")
        self.full_timer.commitment = models.Teacher.Commitment.FULL_TIME
        self.full_timer.save()

    def row_for(self, teacher):
        return next(r for r in inviting.rank_candidates(self.slot) if r["teacher"] == teacher)

    def test_a_part_timer_who_marked_nothing_is_free(self):
        self.assertEqual(inviting.availability_note(self.row_for(self.teacher)), "free")

    def test_a_teacher_away_on_those_days_is_marked_so(self):
        dates.add_away(self.full_timer, self.start, self.start, "training")
        self.assertTrue(self.row_for(self.full_timer)["blacked_out"])

    def test_soft_tags_can_still_be_invited(self):
        inviting.send_invitation(self.slot, self.teacher)


class OptOutTests(ChannelFixture):
    """"I can't do this one", said on the teacher's calendar."""

    def opt_out(self, teacher, reason="Exams that week"):
        return models.ProgramOptOut.objects.create(teacher=teacher, program=self.program, reason=reason)

    def test_they_rank_below_everyone_free_and_the_reason_shows(self):
        self.opt_out(self.teacher)
        rows = inviting.rank_candidates(self.slot)
        self.assertEqual(rows[-1]["teacher"], self.teacher)
        self.assertIn("Exams that week", inviting.availability_note(rows[-1]))

    def test_suggested_drafts_and_the_best_free_leave_them_off(self):
        self.opt_out(self.other)
        self.assertNotIn(self.other, [r["teacher"] for r in inviting.best_free(self.slot)])
        made = inviting.suggest_draft([self.program])
        self.assertEqual([d.teacher for d in made], [self.teacher])

    def test_placing_them_by_hand_needs_a_reason(self):
        self.opt_out(self.teacher)
        with self.assertRaisesMessage(ValueError, "said they can't do this program"):
            inviting.place(self.slot, self.teacher)
        invitation = inviting.place(self.slot, self.teacher, override_reason="They said yes on the phone")
        self.assertEqual(invitation.override_reason, "They said yes on the phone")

    def test_saying_it_of_a_program_covers_its_review(self):
        review = models.Program.objects.create(
            program_type=self.program_type, centre=self.centre, part_of=self.program,
            start_date=self.program.start_date, end_date=self.program.start_date,
        )
        self.opt_out(self.teacher)
        self.assertIsNotNone(inviting.opt_out_for(self.teacher, review))
