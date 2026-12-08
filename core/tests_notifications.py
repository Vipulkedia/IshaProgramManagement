"""Tests for reaching people: channels, the message queue, invitations, and the bot.

Kept apart from `tests.py` — which covers eligibility, deadlines and the board — because
this half of the system is defined by what happens at its edges. Nothing here talks to
Telegram: `core.channels.telegram.call` is the single door to the outside and every test
patches it, so the whole bot is exercised without a network or a token.
"""

from datetime import date, timedelta
from unittest import mock

import requests
from django.contrib.auth.models import User
from django.core import mail
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from core import channels, inviting, models, notify, telegram_bot
from core.testing import regional_login

# A token shaped like a real one, so a stray call fails loudly rather than reaching Meta.
FAKE_TELEGRAM = {
    "TELEGRAM_BOT_TOKEN": "123456:test-token",
    "TELEGRAM_BOT_USERNAME": "isha_delhi_up_bot",
    "TELEGRAM_WEBHOOK_SECRET": "s3cret",
    "SITE_BASE_URL": "https://programs.example.org",
}


@override_settings(
    # Neutral by default, and never whatever happens to be in the developer's .env.
    # Once a real bot exists, its token is loaded into settings at import, and without
    # this the suite would quietly behave one way on the maintainer's laptop and another
    # on a fresh clone. Classes that want a bot merge FAKE_TELEGRAM over the top.
    TELEGRAM_BOT_TOKEN="",
    TELEGRAM_BOT_USERNAME="",
    TELEGRAM_WEBHOOK_SECRET="",
    SITE_BASE_URL="https://programs.example.org",
)
class ChannelFixture(TestCase):
    """One program, one slot needing an IE Ishanga, two qualified Hindi teachers."""

    @classmethod
    def setUpTestData(cls):
        call_command("seed_reference", verbosity=0)
        cls.region = models.Region.objects.get(name="Delhi/UP")
        cls.centre = models.Centre.objects.create(region=cls.region, name="Dwarka")
        cls.hindi = models.Language.objects.get(name="Hindi")
        cls.ie = models.Training.objects.get(code="IEC")
        cls.category = models.ProgramCategory.objects.get(code="IE")
        cls.program_type = models.ProgramType.objects.create(
            category=cls.category, name="IEW - Hindi"
        )
        cls.program = models.Program.objects.create(
            program_type=cls.program_type,
            centre=cls.centre,
            language=cls.hindi,
            start_date=timezone.localdate() + timedelta(days=40),
            end_date=timezone.localdate() + timedelta(days=41),
        )
        cls.slot = models.TeacherSlot.objects.create(
            program=cls.program,
            role=models.TeacherSlot.Role.CONDUCTING,
            required_training=cls.ie,
        )
        cls.teacher = cls.make_teacher("Anita Sharma", email="anita@example.org")
        cls.other = cls.make_teacher("Bhavesh Rao", email="bhavesh@example.org")

    @classmethod
    def make_teacher(cls, name, email="", centre=None):
        person = models.Person.objects.create(full_name=name, email=email)
        teacher = models.Teacher.objects.create(
            person=person, home_centre=centre or cls.centre
        )
        models.TeacherTraining.objects.create(teacher=teacher, training=cls.ie)
        teacher.languages.add(cls.hindi)
        return teacher

    @staticmethod
    def link_telegram(person, chat_id="555"):
        account = models.ChatAccount.objects.create(
            person=person, provider=models.ChatAccount.Provider.TELEGRAM
        )
        account.complete_link(chat_id, handle="tester")
        return account


class ChannelRoutingTests(ChannelFixture):
    """Which way a message goes out, and what happens when no way exists."""

    def test_email_alone_is_used_when_no_chat_account_exists(self):
        used = channels.deliver(
            channels.Message(subject="Hello", body="Body"), self.teacher.person
        )
        self.assertEqual(used, "email")
        self.assertEqual(mail.outbox[-1].to, ["anita@example.org"])

    @override_settings(**FAKE_TELEGRAM)
    def test_telegram_is_preferred_over_email_once_connected(self):
        self.link_telegram(self.teacher.person, "9001")
        with mock.patch("core.channels.telegram.call") as api:
            used = channels.deliver(
                channels.Message(subject="Hello", body="Body"), self.teacher.person
            )
        self.assertEqual(used, "telegram")
        self.assertEqual(api.call_args.args[0], "sendMessage")
        self.assertEqual(api.call_args.kwargs["chat_id"], "9001")
        self.assertEqual(mail.outbox, [], "no point emailing what already arrived")

    @override_settings(**FAKE_TELEGRAM)
    def test_a_failing_telegram_falls_back_to_email_rather_than_losing_the_message(self):
        self.link_telegram(self.teacher.person, "9001")
        with mock.patch(
            "core.channels.telegram.call",
            side_effect=channels.telegram.TelegramError("bot was blocked"),
        ):
            used = channels.deliver(
                channels.Message(subject="Hello", body="Body"), self.teacher.person
            )
        self.assertEqual(used, "email")
        self.assertEqual(mail.outbox[-1].to, ["anita@example.org"])

    def test_a_person_with_no_contact_details_raises_rather_than_passing_quietly(self):
        nobody = models.Person.objects.create(full_name="No Contact")
        with self.assertRaises(channels.Undeliverable):
            channels.deliver(channels.Message(body="Body"), nobody)

    def test_whatsapp_is_addressable_but_refuses_loudly(self):
        """The stub must never look like a successful send."""
        person = models.Person.objects.create(
            full_name="Has WhatsApp", whatsapp_number="+919876543210"
        )
        self.assertEqual(
            channels.CHANNELS["whatsapp"].address_for(person), "+919876543210"
        )
        with self.assertRaises(NotImplementedError):
            channels.CHANNELS["whatsapp"].send(channels.Message(body="x"), "+919876543210")

    def test_the_order_is_configurable_without_a_deploy(self):
        models.Setting.objects.update_or_create(
            key="channel-order", defaults={"value": "email,telegram"}
        )
        self.assertEqual(channels.channel_order(), ["email", "telegram"])

    def test_an_unconfigured_telegram_is_simply_not_a_route(self):
        self.link_telegram(self.teacher.person, "9001")
        self.assertEqual(channels.reachable_on(self.teacher.person), ["email"])


class NotificationQueueTests(ChannelFixture):
    """The sweeps rerun constantly, so they must never stack up copies."""

    def test_queueing_the_same_thing_twice_writes_one_row(self):
        for _ in range(2):
            notify.queue(
                models.Notification.Kind.PROGRAM_REMINDER,
                self.teacher.person,
                subject="s",
                body="b",
                scheduled_for=timezone.now(),
                dedupe_key="reminder:1:1:7",
            )
        self.assertEqual(models.Notification.objects.count(), 1)

    def test_program_reminders_go_to_the_assigned_teacher_on_the_configured_days(self):
        models.Assignment.objects.create(teacher_slot=self.slot, teacher=self.teacher)
        self.program.start_date = timezone.localdate() + timedelta(days=7)
        self.program.end_date = self.program.start_date
        self.program.save()

        self.assertEqual(notify.queue_program_reminders(), 1)
        self.assertEqual(notify.queue_program_reminders(), 0, "a rerun adds nothing")
        row = models.Notification.objects.get()
        self.assertEqual(row.person, self.teacher.person)
        self.assertIn("7 days", row.subject)

    def test_no_reminder_on_a_day_that_is_not_one_of_the_offsets(self):
        models.Assignment.objects.create(teacher_slot=self.slot, teacher=self.teacher)
        self.program.start_date = timezone.localdate() + timedelta(days=9)
        self.program.save()
        self.assertEqual(notify.queue_program_reminders(), 0)

    def test_cancelled_programs_remind_nobody(self):
        models.Assignment.objects.create(teacher_slot=self.slot, teacher=self.teacher)
        self.program.start_date = timezone.localdate() + timedelta(days=7)
        self.program.status = models.Program.Status.CANCELLED
        self.program.save()
        self.assertEqual(notify.queue_program_reminders(), 0)

    def test_the_centre_representative_is_reminded_alongside_the_teacher(self):
        rep = models.Person.objects.create(full_name="Centre Rep", email="rep@example.org")
        models.CentreCoordinator.objects.create(person=rep, centre=self.centre)
        models.Assignment.objects.create(teacher_slot=self.slot, teacher=self.teacher)
        self.program.start_date = timezone.localdate() + timedelta(days=7)
        self.program.end_date = self.program.start_date
        self.program.save()

        notify.queue_program_reminders()
        self.assertEqual(
            set(models.Notification.objects.values_list("person__full_name", flat=True)),
            {"Anita Sharma", "Centre Rep"},
        )

    def test_stage_alerts_reach_the_owner_of_that_stage_and_category(self):
        owner = models.Person.objects.create(full_name="Stage Owner", email="o@example.org")
        stage = models.ProcessStage.objects.get(code="venue_confirmation")
        models.StageOwner.objects.create(
            program_category=self.category, process_stage=stage, person=owner
        )
        models.ProgramStageStatus.objects.create(
            program=self.program,
            process_stage=stage,
            due_date=timezone.localdate() + timedelta(days=7),
        )
        self.assertEqual(notify.queue_stage_alerts(), 1)
        self.assertEqual(models.Notification.objects.get().person, owner)

    def test_a_late_milestone_is_chased_weekly_not_daily(self):
        owner = models.Person.objects.create(full_name="Stage Owner", email="o@example.org")
        stage = models.ProcessStage.objects.get(code="teachers_invited")
        models.StageOwner.objects.create(
            program_category=self.category, process_stage=stage, person=owner
        )
        status = models.ProgramStageStatus.objects.create(
            program=self.program,
            process_stage=stage,
            due_date=timezone.localdate() - timedelta(days=3),
        )
        self.assertEqual(notify.queue_stage_alerts(), 0, "day 3 late is not a chase day")

        status.due_date = timezone.localdate() - timedelta(days=7)
        status.save()
        self.assertEqual(notify.queue_stage_alerts(), 1)

    def test_a_milestone_with_no_owner_alerts_nobody_rather_than_everybody(self):
        models.ProgramStageStatus.objects.create(
            program=self.program,
            process_stage=models.ProcessStage.objects.get(code="weblisting"),
            due_date=timezone.localdate() + timedelta(days=7),
        )
        self.assertEqual(notify.queue_stage_alerts(), 0)

    def test_a_message_nobody_can_receive_is_marked_skipped_not_failed(self):
        person = models.Person.objects.create(full_name="Unreachable")
        notify.queue(
            models.Notification.Kind.PROGRAM_REMINDER,
            person,
            subject="s",
            body="b",
            scheduled_for=timezone.now(),
            dedupe_key="x",
        )
        self.assertEqual(notify.send_due()["skipped"], 1)
        self.assertEqual(
            models.Notification.objects.get().status, models.Notification.Status.SKIPPED
        )

    def test_send_due_leaves_messages_scheduled_for_later_alone(self):
        notify.queue(
            models.Notification.Kind.PROGRAM_REMINDER,
            self.teacher.person,
            subject="s",
            body="b",
            scheduled_for=timezone.now() + timedelta(days=1),
            dedupe_key="later",
        )
        self.assertEqual(notify.send_due()["sent"], 0)
        self.assertEqual(mail.outbox, [])

    def test_the_command_queues_and_sends_in_one_pass(self):
        """Both halves in one cron tick: the sweep writes, the sender delivers."""
        models.Assignment.objects.create(teacher_slot=self.slot, teacher=self.teacher)
        self.program.start_date = timezone.localdate() + timedelta(days=3)
        self.program.end_date = self.program.start_date
        self.program.save()
        # Reminders are timed for the morning, so one already due proves the sending
        # half ran without making the test depend on the hour it is run at.
        notify.queue(
            models.Notification.Kind.WEBLISTED,
            self.other.person,
            subject="already due",
            body="b",
            scheduled_for=timezone.now() - timedelta(minutes=1),
            dedupe_key="due-now",
        )

        call_command("send_due_notifications", verbosity=0)

        # Asserted by recipient rather than by outbox length. The three-day reminder this
        # sweep also queues is timed for 8 a.m., so from breakfast onwards it is due in
        # the same pass and a count of one only held if the suite was run before then.
        self.assertIn(
            ["bhavesh@example.org"], [message.to for message in mail.outbox]
        )
        self.assertEqual(
            models.Notification.objects.get(dedupe_key="due-now").status,
            models.Notification.Status.SENT,
        )
        self.assertTrue(
            models.Notification.objects.filter(
                kind=models.Notification.Kind.PROGRAM_REMINDER
            ).exists(),
            "the sweep must have queued the 3-day reminder as well",
        )

    def test_reminders_are_timed_for_the_morning_rather_than_whenever_cron_ran(self):
        models.Assignment.objects.create(teacher_slot=self.slot, teacher=self.teacher)
        self.program.start_date = timezone.localdate() + timedelta(days=1)
        self.program.end_date = self.program.start_date
        self.program.save()

        notify.queue_program_reminders()

        row = models.Notification.objects.get()
        self.assertEqual(timezone.localtime(row.scheduled_for).hour, notify.SEND_HOUR)

    def test_queue_only_writes_the_rows_and_sends_nothing(self):
        models.Assignment.objects.create(teacher_slot=self.slot, teacher=self.teacher)
        self.program.start_date = timezone.localdate() + timedelta(days=3)
        self.program.end_date = self.program.start_date
        self.program.save()

        call_command("send_due_notifications", "--queue-only", verbosity=0)

        self.assertEqual(mail.outbox, [])
        self.assertEqual(
            models.Notification.objects.get().status,
            models.Notification.Status.SCHEDULED,
        )


class InvitationWorkflowTests(ChannelFixture):
    """Sending, answering and expiring an invitation — the heart of the system."""

    def test_inviting_queues_a_message_carrying_both_reply_links(self):
        invitation = inviting.send_invitation(self.slot, self.teacher)
        row = models.Notification.objects.get(kind=models.Notification.Kind.INVITATION)
        self.assertEqual(row.invitation, invitation)

        message = notify.render(row)
        self.assertEqual([action.label for action in message.actions], ["Accept", "Can't make it"])
        self.assertFalse(message.actions[1].callback, "declining needs a reason, so it opens a page")
        self.assertIn(invitation.token, message.actions[0].url)

    def test_an_answered_invitation_stops_offering_its_buttons(self):
        invitation = inviting.send_invitation(self.slot, self.teacher)
        row = models.Notification.objects.get(kind=models.Notification.Kind.INVITATION)
        invitation.accept()
        self.assertEqual(notify.render(row).actions, [])

    def test_a_slot_already_awaiting_a_reply_refuses_a_second_invitation(self):
        inviting.send_invitation(self.slot, self.teacher)
        with self.assertRaises(ValueError):
            inviting.send_invitation(self.slot, self.other)

    def test_a_filled_slot_refuses_an_invitation(self):
        models.Assignment.objects.create(teacher_slot=self.slot, teacher=self.teacher)
        with self.assertRaises(ValueError):
            inviting.send_invitation(self.slot, self.other)

    def test_accepting_confirms_the_teacher(self):
        invitation = inviting.send_invitation(self.slot, self.teacher)
        applied, reply = inviting.record_response(
            invitation, accepted=True, channel=models.Invitation.Channel.EMAIL
        )
        self.assertTrue(applied)
        self.assertIn("confirmed", reply)
        self.assertEqual(self.slot.assigned_teacher, self.teacher)

    def test_answering_twice_changes_nothing_the_second_time(self):
        invitation = inviting.send_invitation(self.slot, self.teacher)
        inviting.record_response(invitation, accepted=True, channel="email")
        applied, reply = inviting.record_response(
            invitation, accepted=False, channel="email"
        )
        self.assertFalse(applied)
        self.assertIn("already", reply)
        self.assertEqual(models.Assignment.objects.count(), 1)

    def make_login(self, name, role, **extra):
        person = models.Person.objects.create(full_name=name, email=f"{name.lower()}@example.org")
        user = User.objects.create_user(name.lower(), person.email, "pw")
        return regional_login(user=user, person=person, role=role, **extra)

    def test_declining_tells_whoever_does_the_staffing_and_names_the_next_candidate(self):
        staffing = self.make_login("Staffer", models.Login.Role.STAFFING)
        admin = self.make_login("Admin", models.Login.Role.ADMIN)
        local = models.Person.objects.create(full_name="Local volunteer", email="v@example.org")
        models.ProgramCoordinator.objects.create(person=local, program=self.program)
        models.ShortlistEntry.objects.create(
            teacher_slot=self.slot, teacher=self.other, rank=1
        )

        invitation = inviting.send_invitation(self.slot, self.teacher)
        inviting.record_response(invitation, accepted=False, channel="email")

        told = set(
            models.Notification.objects.filter(
                kind=models.Notification.Kind.PROPOSAL
            ).values_list("person", flat=True)
        )
        self.assertEqual(told, {staffing.person_id, admin.person_id})
        proposal = models.Notification.objects.filter(kind=models.Notification.Kind.PROPOSAL).first()
        self.assertIn(self.other.person.full_name, proposal.body)

    def test_a_staffing_coordinator_for_other_centres_is_not_told(self):
        elsewhere = models.Centre.objects.create(name="Elsewhere", region=self.region)
        staffing = self.make_login("Staffer", models.Login.Role.STAFFING)
        staffing.centres.add(elsewhere)

        invitation = inviting.send_invitation(self.slot, self.teacher)
        inviting.record_response(invitation, accepted=False, channel="email")

        self.assertFalse(
            models.Notification.objects.filter(
                kind=models.Notification.Kind.PROPOSAL, person=staffing.person
            ).exists()
        )

    def test_the_next_name_is_proposed_and_never_invited_automatically(self):
        self.make_login("Admin", models.Login.Role.ADMIN)
        models.ShortlistEntry.objects.create(
            teacher_slot=self.slot, teacher=self.other, rank=1
        )
        invitation = inviting.send_invitation(self.slot, self.teacher)
        inviting.record_response(invitation, accepted=False, channel="email")

        self.assertFalse(
            models.Invitation.objects.filter(teacher=self.other).exists(),
            "teacher selection stays in human hands",
        )

    def test_a_reply_after_the_deadline_is_refused_and_the_slot_reopens(self):
        invitation = inviting.send_invitation(self.slot, self.teacher)
        invitation.deadline_at = timezone.now() - timedelta(hours=1)
        invitation.save()

        applied, reply = inviting.record_response(
            invitation, accepted=True, channel="email"
        )

        self.assertFalse(applied)
        self.assertIn("expired", reply)
        invitation.refresh_from_db()
        self.assertEqual(invitation.status, models.Invitation.Status.EXPIRED)
        self.assertEqual(models.Assignment.objects.count(), 0)

    def test_the_expiry_sweep_closes_overdue_invitations(self):
        invitation = inviting.send_invitation(self.slot, self.teacher)
        invitation.deadline_at = timezone.now() - timedelta(minutes=1)
        invitation.save()

        self.assertEqual(notify.expire_invitations(), 1)
        invitation.refresh_from_db()
        self.assertEqual(invitation.status, models.Invitation.Status.EXPIRED)

    def test_nudges_arrive_on_the_configured_days_only(self):
        invitation = inviting.send_invitation(self.slot, self.teacher)
        invitation.sent_at = timezone.now() - timedelta(days=3)
        invitation.save()
        self.assertEqual(notify.queue_invitation_nudges(), 1)
        self.assertEqual(notify.queue_invitation_nudges(), 0, "one nudge per nudge day")

        invitation.sent_at = timezone.now() - timedelta(days=4)
        invitation.save()
        self.assertEqual(notify.queue_invitation_nudges(), 0, "day 4 is not a nudge day")

    def test_no_nudge_once_the_deadline_has_passed(self):
        invitation = inviting.send_invitation(self.slot, self.teacher)
        invitation.sent_at = timezone.now() - timedelta(days=3)
        invitation.deadline_at = timezone.now() - timedelta(hours=1)
        invitation.save()
        self.assertEqual(notify.queue_invitation_nudges(), 0)

    def test_withdrawing_a_pending_invitation_frees_the_slot(self):
        invitation = inviting.send_invitation(self.slot, self.teacher)
        inviting.withdraw_invitation(invitation)
        self.assertEqual(invitation.status, models.Invitation.Status.WITHDRAWN)
        inviting.send_invitation(self.slot, self.other)  # must not raise

    def test_every_invitation_gets_an_unguessable_token_of_its_own(self):
        first = inviting.send_invitation(self.slot, self.teacher)
        first.decline()
        second = inviting.send_invitation(self.slot, self.other)
        self.assertNotEqual(first.token, second.token)
        self.assertGreater(len(first.token), 20)


class ShortlistRankingTests(ChannelFixture):
    """Who the coordinator is shown first, and who is left off entirely."""

    def test_a_teacher_booked_on_overlapping_dates_is_not_shortlisted(self):
        clash = models.Program.objects.create(
            program_type=self.program_type,
            centre=self.centre,
            language=self.hindi,
            start_date=self.program.start_date,
            end_date=self.program.end_date,
        )
        models.Assignment.objects.create(
            teacher_slot=models.TeacherSlot.objects.create(
                program=clash, role=models.TeacherSlot.Role.CONDUCTING
            ),
            teacher=self.teacher,
        )

        shortlisted = [entry.teacher for entry in inviting.build_shortlist(self.slot)]
        self.assertNotIn(self.teacher, shortlisted)
        self.assertIn(self.other, shortlisted)

    def test_declared_unavailability_keeps_a_teacher_off_the_shortlist(self):
        models.BlackoutDate.objects.create(
            teacher=self.teacher,
            start_date=self.program.start_date,
            end_date=self.program.end_date,
        )
        shortlisted = [entry.teacher for entry in inviting.build_shortlist(self.slot)]
        self.assertNotIn(self.teacher, shortlisted)

    def test_a_teacher_at_the_host_centre_sorts_above_one_from_elsewhere(self):
        far = models.Centre.objects.create(region=self.region, name="Kashi")
        visitor = self.make_teacher("Chandra Iyer", email="c@example.org", centre=far)
        ranked = [row["teacher"] for row in inviting.rank_candidates(self.slot)]
        self.assertLess(ranked.index(self.teacher), ranked.index(visitor))

    def test_distance_never_hides_anybody(self):
        """Sorting, not filtering — teachers in this region travel."""
        far = models.Centre.objects.create(region=self.region, name="Kashi")
        visitor = self.make_teacher("Chandra Iyer", email="c@example.org", centre=far)
        self.assertIn(
            visitor, [row["teacher"] for row in inviting.rank_candidates(self.slot)]
        )

    def test_the_language_gate_is_hard(self):
        person = models.Person.objects.create(full_name="English Only")
        teacher = models.Teacher.objects.create(person=person, home_centre=self.centre)
        models.TeacherTraining.objects.create(teacher=teacher, training=self.ie)
        teacher.languages.add(models.Language.objects.get(name="English"))
        self.assertNotIn(
            teacher, [row["teacher"] for row in inviting.rank_candidates(self.slot)]
        )

    def test_the_training_gate_is_hard(self):
        person = models.Person.objects.create(full_name="Only SPS")
        teacher = models.Teacher.objects.create(person=person, home_centre=self.centre)
        models.TeacherTraining.objects.create(
            teacher=teacher, training=models.Training.objects.get(code="SPS")
        )
        teacher.languages.add(self.hindi)
        self.assertNotIn(
            teacher, [row["teacher"] for row in inviting.rank_candidates(self.slot)]
        )

    def test_rebuilding_a_shortlist_replaces_it_rather_than_appending(self):
        inviting.build_shortlist(self.slot)
        first = self.slot.shortlist.count()
        inviting.build_shortlist(self.slot)
        self.assertEqual(self.slot.shortlist.count(), first)


@override_settings(**FAKE_TELEGRAM)
class TelegramBotTests(ChannelFixture):
    """What the bot does with what teachers send it."""

    def setUp(self):
        patcher = mock.patch("core.channels.telegram.call")
        self.api = patcher.start()
        self.addCleanup(patcher.stop)

    @staticmethod
    def message(chat_id, text):
        return {
            "message": {"chat": {"id": chat_id}, "text": text, "from": {"username": "x"}}
        }

    @staticmethod
    def button(chat_id, data):
        return {
            "callback_query": {
                "id": "cb1",
                "data": data,
                "message": {
                    "chat": {"id": chat_id},
                    "message_id": 5,
                    "text": "Invitation",
                },
            }
        }

    def sent_texts(self):
        return [
            call.kwargs["text"]
            for call in self.api.call_args_list
            if call.args and call.args[0] == "sendMessage"
        ]

    def methods_called(self):
        return [call.args[0] for call in self.api.call_args_list if call.args]

    def test_an_unknown_chat_is_told_it_is_unknown_and_nothing_else(self):
        telegram_bot.handle_update(self.message(4242, "/schedule"))
        text = self.sent_texts()[0]
        self.assertIn("not connected", text)
        self.assertNotIn(self.teacher.person.full_name, text)

    def test_start_with_a_valid_token_connects_the_person(self):
        account = models.ChatAccount.objects.create(person=self.teacher.person)
        token = account.new_link_token()

        telegram_bot.handle_update(self.message(777, f"/start {token}"))

        account.refresh_from_db()
        self.assertEqual(account.address, "777")
        self.assertTrue(account.is_linked)
        self.assertEqual(account.link_token, "", "the token must be single use")
        self.assertIn(self.teacher.person.full_name, self.sent_texts()[0])

    def test_a_pasted_code_connects_just_as_a_link_does(self):
        """Deep links pass through a browser and an app hand-off that can drop the
        payload. Anyone who can copy and paste must not be stuck because of it."""
        account = models.ChatAccount.objects.create(person=self.teacher.person)
        token = account.new_link_token()

        telegram_bot.handle_update(self.message(777, token))

        account.refresh_from_db()
        self.assertTrue(account.is_linked)
        self.assertEqual(account.address, "777")

    def test_a_pasted_whole_link_connects_too(self):
        account = models.ChatAccount.objects.create(person=self.teacher.person)
        token = account.new_link_token()

        telegram_bot.handle_update(
            self.message(777, f"https://t.me/isha_delhi_up_bot?start={token}")
        )

        account.refresh_from_db()
        self.assertTrue(account.is_linked)

    def test_the_connect_command_works_when_typed_by_hand(self):
        account = models.ChatAccount.objects.create(person=self.teacher.person)
        token = account.new_link_token()
        telegram_bot.handle_update(self.message(777, f"/connect {token}"))
        account.refresh_from_db()
        self.assertTrue(account.is_linked)

    def test_ordinary_chatter_from_a_stranger_is_not_mistaken_for_a_code(self):
        telegram_bot.handle_update(self.message(4242, "Namaskaram, who is this?"))
        self.assertIn("not connected", self.sent_texts()[0])

    def test_a_wrong_code_is_refused_rather_than_connecting_the_wrong_person(self):
        models.ChatAccount.objects.create(person=self.teacher.person).new_link_token()
        telegram_bot.handle_update(self.message(4242, "ThisIsNotAnyonesRealTokenAtAll"))
        self.assertIn("not valid", self.sent_texts()[0])
        self.assertFalse(
            models.ChatAccount.objects.filter(address="4242").exists(),
            "a bad code must connect nobody",
        )

    def test_a_used_token_cannot_connect_a_second_chat(self):
        account = models.ChatAccount.objects.create(person=self.teacher.person)
        token = account.new_link_token()
        telegram_bot.handle_update(self.message(777, f"/start {token}"))
        telegram_bot.handle_update(self.message(888, f"/start {token}"))

        account.refresh_from_db()
        self.assertEqual(account.address, "777")
        self.assertIn("not valid", self.sent_texts()[-1])

    def test_an_expired_token_is_refused(self):
        account = models.ChatAccount.objects.create(person=self.teacher.person)
        token = account.new_link_token()
        account.link_token_created = timezone.now() - timedelta(days=90)
        account.save()

        telegram_bot.handle_update(self.message(777, f"/start {token}"))

        self.assertIn("expired", self.sent_texts()[0])
        account.refresh_from_db()
        self.assertFalse(account.is_linked)

    def test_reconnecting_from_a_new_phone_moves_the_chat_across(self):
        old = self.link_telegram(self.other.person, "777")
        account = models.ChatAccount.objects.create(person=self.teacher.person)
        token = account.new_link_token()

        telegram_bot.handle_update(self.message(777, f"/start {token}"))

        old.refresh_from_db()
        account.refresh_from_db()
        self.assertEqual(account.address, "777")
        self.assertEqual(old.address, "", "one chat id can only belong to one person")

    def test_schedule_lists_only_confirmed_upcoming_programs(self):
        self.link_telegram(self.teacher.person, "777")
        models.Assignment.objects.create(teacher_slot=self.slot, teacher=self.teacher)
        past = models.Program.objects.create(
            program_type=self.program_type,
            centre=self.centre,
            start_date=timezone.localdate() - timedelta(days=30),
            end_date=timezone.localdate() - timedelta(days=29),
        )
        models.Assignment.objects.create(
            teacher_slot=models.TeacherSlot.objects.create(
                program=past, role=models.TeacherSlot.Role.CONDUCTING
            ),
            teacher=self.teacher,
        )

        telegram_bot.handle_update(self.message(777, "/schedule"))

        text = self.sent_texts()[0]
        self.assertIn("Dwarka", text)
        self.assertEqual(text.count("IEW - Hindi"), 1, "the past program must not appear")

    def test_schedule_says_so_plainly_when_there_is_nothing(self):
        self.link_telegram(self.teacher.person, "777")
        telegram_bot.handle_update(self.message(777, "/schedule"))
        self.assertIn("no programs coming up", self.sent_texts()[0])

    def test_invitations_lists_what_is_waiting_with_its_buttons(self):
        self.link_telegram(self.teacher.person, "777")
        inviting.send_invitation(self.slot, self.teacher)

        telegram_bot.handle_update(self.message(777, "/invitations"))

        markups = [
            call.kwargs.get("reply_markup")
            for call in self.api.call_args_list
            if call.args and call.args[0] == "sendMessage"
        ]
        self.assertTrue(any(markup for markup in markups), "buttons must be attached")

    def test_away_records_a_date_range(self):
        self.link_telegram(self.teacher.person, "777")
        telegram_bot.handle_update(self.message(777, "/away 12 Aug 2027 to 20 Aug 2027"))
        blackout = models.BlackoutDate.objects.get(teacher=self.teacher)
        self.assertEqual(blackout.start_date, date(2027, 8, 12))
        self.assertEqual(blackout.end_date, date(2027, 8, 20))

    def test_away_records_a_single_day(self):
        self.link_telegram(self.teacher.person, "777")
        telegram_bot.handle_update(self.message(777, "/away 5 Sep 2027"))
        blackout = models.BlackoutDate.objects.get(teacher=self.teacher)
        self.assertEqual(blackout.start_date, blackout.end_date)

    def test_away_asks_again_rather_than_guessing_at_something_unreadable(self):
        self.link_telegram(self.teacher.person, "777")
        telegram_bot.handle_update(self.message(777, "/away sometime next month"))
        self.assertFalse(models.BlackoutDate.objects.exists())
        self.assertIn("/away", self.sent_texts()[0])

    def test_the_example_dates_offered_are_always_still_ahead(self):
        """People copy the example verbatim, so a stale one gets them told off."""
        self.link_telegram(self.teacher.person, "777")
        telegram_bot.handle_update(self.message(777, "/away"))
        offered = self.sent_texts()[0]

        example = [
            line[len("/away ") :] for line in offered.splitlines()
            if line.startswith("/away ") and " to " not in line
        ][0]
        start, end = telegram_bot.parse_away(example)
        self.assertIsNotNone(start, "the example must be one the parser accepts")
        self.assertGreater(start, timezone.localdate(), "and one still in the future")

    def test_the_example_range_offered_also_parses(self):
        self.link_telegram(self.teacher.person, "777")
        telegram_bot.handle_update(self.message(777, "/away"))
        offered = self.sent_texts()[0]

        example = [
            line[len("/away ") :] for line in offered.splitlines() if " to " in line
        ][0]
        start, end = telegram_bot.parse_away(example)
        self.assertIsNotNone(start)
        self.assertGreater(end, start)

    def test_a_declared_blackout_immediately_affects_the_shortlist(self):
        self.link_telegram(self.teacher.person, "777")
        start = self.program.start_date
        telegram_bot.handle_update(
            self.message(777, f"/away {start:%d %b %Y} to {start:%d %b %Y}")
        )
        shortlisted = [entry.teacher for entry in inviting.build_shortlist(self.slot)]
        self.assertNotIn(self.teacher, shortlisted)

    def test_stop_silences_telegram_but_leaves_email_working(self):
        account = self.link_telegram(self.teacher.person, "777")
        telegram_bot.handle_update(self.message(777, "/stop"))
        account.refresh_from_db()
        self.assertFalse(account.is_active)
        self.assertEqual(channels.reachable_on(self.teacher.person), ["email"])

    def test_pressing_accept_confirms_the_teacher(self):
        self.link_telegram(self.teacher.person, "777")
        invitation = inviting.send_invitation(self.slot, self.teacher)

        telegram_bot.handle_update(self.button("777", f"inv:accept:{invitation.pk}"))

        invitation.refresh_from_db()
        self.assertEqual(invitation.status, models.Invitation.Status.ACCEPTED)
        self.assertEqual(invitation.response_channel, models.Invitation.Channel.TELEGRAM)
        self.assertEqual(self.slot.assigned_teacher, self.teacher)

    def test_the_answered_message_is_rewritten_so_it_cannot_be_pressed_again(self):
        self.link_telegram(self.teacher.person, "777")
        invitation = inviting.send_invitation(self.slot, self.teacher)
        telegram_bot.handle_update(self.button("777", f"inv:decline:{invitation.pk}"))
        self.assertIn("editMessageText", self.methods_called())
        self.assertIn("answerCallbackQuery", self.methods_called())

    def test_a_forwarded_button_cannot_answer_for_somebody_else(self):
        self.link_telegram(self.other.person, "888")
        invitation = inviting.send_invitation(self.slot, self.teacher)

        telegram_bot.handle_update(self.button("888", f"inv:accept:{invitation.pk}"))

        invitation.refresh_from_db()
        self.assertEqual(invitation.status, models.Invitation.Status.PENDING)
        self.assertEqual(models.Assignment.objects.count(), 0)

    def test_a_button_from_an_unknown_chat_does_nothing(self):
        invitation = inviting.send_invitation(self.slot, self.teacher)
        telegram_bot.handle_update(self.button("4242", f"inv:accept:{invitation.pk}"))
        invitation.refresh_from_db()
        self.assertEqual(invitation.status, models.Invitation.Status.PENDING)

    def test_the_log_names_the_command_and_the_sender_but_not_what_they_typed(self):
        self.link_telegram(self.teacher.person, "777")
        note = telegram_bot.describe(self.message(777, "/away 12 Aug 2027 to 20 Aug 2027"))
        self.assertIn("/away", note)
        self.assertIn("Anita Sharma", note)
        self.assertNotIn("12 Aug", note, "dates are the person's own business")

    def test_the_log_does_not_name_somebody_it_has_not_identified(self):
        note = telegram_bot.describe(self.message(4242, "/schedule"))
        self.assertIn("unknown chat", note)

    def test_logging_a_malformed_update_never_breaks_the_bot(self):
        telegram_bot.describe({})
        telegram_bot.describe({"callback_query": {}})

    def test_one_bad_update_does_not_stop_the_bot(self):
        telegram_bot.handle_update({"message": {"chat": {}, "text": "/schedule"}})
        telegram_bot.handle_update({"nonsense": True})
        telegram_bot.handle_update({"callback_query": {"id": "x", "data": "rubbish"}})

    def test_the_connection_link_carries_the_token(self):
        notify.queue_chat_link(self.teacher.person)
        account = models.ChatAccount.objects.get(person=self.teacher.person)
        row = models.Notification.objects.get(kind=models.Notification.Kind.CHAT_LINK)
        self.assertIn(f"?start={account.link_token}", row.body)
        self.assertIn("isha_delhi_up_bot", row.body)

    def test_an_already_connected_person_is_not_sent_another_link(self):
        self.link_telegram(self.teacher.person, "777")
        self.assertIsNone(notify.queue_chat_link(self.teacher.person))

    def test_the_rollout_command_skips_teachers_with_no_email(self):
        self.teacher.person.email = ""
        self.teacher.person.save()
        call_command("invite_to_telegram", verbosity=0)
        self.assertEqual(
            list(
                models.Notification.objects.filter(
                    kind=models.Notification.Kind.CHAT_LINK
                ).values_list("person__full_name", flat=True)
            ),
            ["Bhavesh Rao"],
        )


@override_settings(**FAKE_TELEGRAM)
class TelegramClientTests(ChannelFixture):
    """The Bot API client itself. Nothing here patches `call` — that is the subject.

    Every other test in this file patches `call`, which is right for testing behaviour
    but means the wrappers around it were never executed. A signature mistake in one of
    them therefore survived a green suite and only surfaced when the bot ran. These
    tests stub the HTTP call instead, so the wrappers really run.
    """

    def stub_post(self, result=None):
        """Patch requests.post with a successful Bot API response."""
        response = mock.Mock()
        response.json.return_value = {"ok": True, "result": result if result is not None else {}}
        return mock.patch("core.channels.telegram.requests.post", return_value=response)

    def test_every_api_wrapper_actually_runs(self):
        """A smoke pass over the whole client — the guard that was missing.

        Each of these builds its parameters differently, and one of them got the HTTP
        timeout confused with Telegram's own long-poll timeout. Calling every wrapper
        once catches that entire class of mistake.
        """
        api = channels.telegram
        with self.stub_post(result=[]):
            api.get_updates(offset=42)
            api.get_me()
            api.send_message("1", "hello")
            api.send_message("1", "hello", actions=[channels.Action("Go", url="https://x/")])
            api.edit_message_text("1", 5, "done")
            api.answer_callback_query("cb1", "Noted")
            api.set_webhook("https://example.org/telegram/x/", secret_token="s")
            api.delete_webhook()
            api.set_my_commands(telegram_bot.COMMANDS)

    def test_the_long_poll_wait_is_telegrams_not_our_own_http_deadline(self):
        """The two clocks share a name in the Bot API. Keeping them distinct matters."""
        with self.stub_post(result=[]) as post:
            channels.telegram.get_updates(offset=7, wait_seconds=25)

        sent = post.call_args.kwargs["json"]
        self.assertEqual(sent["timeout"], 25, "what Telegram is asked to wait")
        self.assertEqual(sent["offset"], 7)
        self.assertGreater(
            post.call_args.kwargs["timeout"],
            sent["timeout"],
            "our patience must outlast Telegram's or every quiet poll looks like a failure",
        )

    def test_a_message_is_posted_with_its_text_and_destination(self):
        with self.stub_post() as post:
            channels.telegram.send_message("9001", "Namaskaram")
        sent = post.call_args.kwargs["json"]
        self.assertEqual(sent["chat_id"], "9001")
        self.assertEqual(sent["text"], "Namaskaram")

    def test_an_over_long_message_is_truncated_rather_than_rejected(self):
        with self.stub_post() as post:
            channels.telegram.send_message("1", "x" * 9000)
        self.assertLessEqual(
            len(post.call_args.kwargs["json"]["text"]), channels.telegram.MAX_TEXT
        )

    def test_a_network_failure_never_writes_the_bot_token_into_a_log(self):
        """The token is in every request URL, and requests puts URLs in its errors."""
        leaky = requests.ConnectionError(
            "failed: https://api.telegram.org/bot123456:test-token/sendMessage"
        )
        with mock.patch("core.channels.telegram.requests.post", side_effect=leaky):
            with self.assertRaises(channels.telegram.TelegramError) as caught:
                channels.telegram.call("sendMessage", chat_id="1", text="hi")

        self.assertNotIn("test-token", str(caught.exception))
        self.assertIn("<token>", str(caught.exception))
        self.assertIsNone(
            caught.exception.__cause__,
            "the original exception would print the URL too",
        )

    def test_telegrams_own_error_is_reported_as_it_stands(self):
        response = mock.Mock()
        response.json.return_value = {
            "ok": False,
            "error_code": 403,
            "description": "Forbidden: bot was blocked by the user",
        }
        with mock.patch("core.channels.telegram.requests.post", return_value=response):
            with self.assertRaises(channels.telegram.TelegramError) as caught:
                channels.telegram.call("sendMessage", chat_id="1", text="hi")
        self.assertIn("bot was blocked", str(caught.exception))

    @override_settings(TELEGRAM_BOT_TOKEN="")
    def test_no_token_fails_with_a_sentence_a_person_can_act_on(self):
        with self.assertRaises(channels.telegram.NotConfigured) as caught:
            channels.telegram.call("getMe")
        self.assertIn("BotFather", str(caught.exception))

    def test_actions_become_one_button_per_row(self):
        keyboard = channels.telegram.keyboard_for(
            [channels.Action("Accept", callback="inv:accept:1"),
             channels.Action("Decline", callback="inv:decline:1")]
        )
        self.assertEqual(len(keyboard["inline_keyboard"]), 2, "decisions get their own row")

    def test_a_callback_wins_over_a_url_because_it_answers_in_the_chat(self):
        keyboard = channels.telegram.keyboard_for(
            [channels.Action("Accept", url="https://x/", callback="inv:accept:1")]
        )
        button = keyboard["inline_keyboard"][0][0]
        self.assertEqual(button["callback_data"], "inv:accept:1")
        self.assertNotIn("url", button)


@override_settings(**FAKE_TELEGRAM)
class TelegramWebhookTests(ChannelFixture):
    """The public door Telegram posts through — and everything it turns away."""

    def test_the_wrong_secret_in_the_path_is_refused(self):
        response = self.client.post(
            "/telegram/wrong/", data="{}", content_type="application/json"
        )
        self.assertEqual(response.status_code, 403)

    def test_a_mismatched_header_is_refused_even_with_the_right_path(self):
        response = self.client.post(
            "/telegram/s3cret/",
            data="{}",
            content_type="application/json",
            headers={"x-telegram-bot-api-secret-token": "not-it"},
        )
        self.assertEqual(response.status_code, 403)

    @override_settings(TELEGRAM_WEBHOOK_SECRET="")
    def test_no_secret_configured_means_the_door_is_shut(self):
        response = self.client.post(
            "/telegram//", data="{}", content_type="application/json"
        )
        self.assertIn(response.status_code, (403, 404))

    def test_a_valid_update_is_accepted_and_handled(self):
        with mock.patch("core.telegram_bot.handle_update") as handler:
            response = self.client.post(
                "/telegram/s3cret/",
                data='{"update_id": 1}',
                content_type="application/json",
                headers={"x-telegram-bot-api-secret-token": "s3cret"},
            )
        self.assertEqual(response.status_code, 200)
        handler.assert_called_once()

    def test_a_handler_failure_still_returns_200(self):
        """An error status makes Telegram redeliver the same update for hours."""
        with mock.patch("core.telegram_bot.handle_update", side_effect=Exception("boom")):
            response = self.client.post(
                "/telegram/s3cret/",
                data='{"update_id": 1}',
                content_type="application/json",
                headers={"x-telegram-bot-api-secret-token": "s3cret"},
            )
        self.assertEqual(response.status_code, 200)

    def test_a_body_that_is_not_json_is_rejected_cleanly(self):
        response = self.client.post(
            "/telegram/s3cret/",
            data="not json",
            content_type="application/json",
            headers={"x-telegram-bot-api-secret-token": "s3cret"},
        )
        self.assertEqual(response.status_code, 400)


class PublicReplyTests(ChannelFixture):
    """Teachers answer without signing in — the token in the link is the authorisation."""

    def test_opening_the_link_only_confirms_and_changes_nothing(self):
        invitation = inviting.send_invitation(self.slot, self.teacher)
        response = self.client.get(f"/reply/{invitation.token}/accept/")
        self.assertEqual(response.status_code, 200)
        invitation.refresh_from_db()
        self.assertEqual(
            invitation.status,
            models.Invitation.Status.PENDING,
            "a link preview must not answer for anybody",
        )

    def test_posting_the_confirmation_applies_the_answer(self):
        invitation = inviting.send_invitation(self.slot, self.teacher)
        response = self.client.post(f"/reply/{invitation.token}/accept/")
        self.assertEqual(response.status_code, 200)
        invitation.refresh_from_db()
        self.assertEqual(invitation.status, models.Invitation.Status.ACCEPTED)

    def test_an_unknown_token_is_a_404(self):
        self.assertEqual(self.client.get("/reply/made-up/accept/").status_code, 404)

    def test_declining_frees_the_slot(self):
        invitation = inviting.send_invitation(self.slot, self.teacher)
        self.client.post(f"/reply/{invitation.token}/decline/", {"reason": "Travelling that week"})
        invitation.refresh_from_db()
        self.assertEqual(invitation.status, models.Invitation.Status.DECLINED)
        self.assertEqual(invitation.reason, "Travelling that week")
        self.assertIsNone(self.slot.assigned_teacher)

    def test_declining_without_a_reason_asks_for_one(self):
        invitation = inviting.send_invitation(self.slot, self.teacher)
        response = self.client.post(f"/reply/{invitation.token}/decline/")
        invitation.refresh_from_db()
        self.assertEqual(invitation.status, models.Invitation.Status.PENDING)
        self.assertContains(response, "Please say why")


class BackfillTests(ChannelFixture):
    """Switching the invitation workflow on for programs the workbook imported bare."""

    def make_bare_program(self, **kwargs):
        return models.Program.objects.create(
            program_type=kwargs.pop("program_type", self.program_type),
            centre=self.centre,
            start_date=timezone.localdate() + timedelta(days=60),
            end_date=timezone.localdate() + timedelta(days=61),
            **kwargs,
        )

    def test_slots_are_created_from_the_type_template(self):
        models.SlotTemplate.objects.create(
            program_type=self.program_type,
            role=models.SlotTemplate.Role.CONDUCTING,
            required_training=self.ie,
        )
        program = self.make_bare_program()

        call_command("backfill_programs", verbosity=0)

        slot = program.teacher_slots.get()
        self.assertEqual(slot.required_training, self.ie)

    def test_a_program_that_already_has_slots_is_left_alone(self):
        models.SlotTemplate.objects.create(
            program_type=self.program_type, role=models.SlotTemplate.Role.CONDUCTING
        )
        call_command("backfill_programs", verbosity=0)
        self.assertEqual(self.program.teacher_slots.count(), 1, "no duplicate slot")

    def test_the_language_comes_from_the_types_default(self):
        self.program_type.default_language = self.hindi
        self.program_type.save()
        program = self.make_bare_program()

        call_command("backfill_programs", verbosity=0)

        program.refresh_from_db()
        self.assertEqual(program.language, self.hindi)

    def test_a_language_already_set_is_never_overwritten(self):
        english = models.Language.objects.get(name="English")
        self.program_type.default_language = self.hindi
        self.program_type.save()
        program = self.make_bare_program(language=english)

        call_command("backfill_programs", verbosity=0)

        program.refresh_from_db()
        self.assertEqual(program.language, english)

    def test_milestones_are_created_from_the_categorys_rules(self):
        program = self.make_bare_program()
        call_command("backfill_programs", verbosity=0)
        self.assertEqual(program.stage_statuses.count(), 5)

    def test_a_dry_run_changes_nothing(self):
        models.SlotTemplate.objects.create(
            program_type=self.program_type, role=models.SlotTemplate.Role.CONDUCTING
        )
        program = self.make_bare_program()
        call_command("backfill_programs", "--dry-run", verbosity=0)
        self.assertEqual(program.teacher_slots.count(), 0)
        self.assertEqual(program.stage_statuses.count(), 0)

    def test_past_programs_are_left_out_unless_asked_for(self):
        models.SlotTemplate.objects.create(
            program_type=self.program_type, role=models.SlotTemplate.Role.CONDUCTING
        )
        past = models.Program.objects.create(
            program_type=self.program_type,
            centre=self.centre,
            start_date=timezone.localdate() - timedelta(days=10),
            end_date=timezone.localdate() - timedelta(days=9),
        )
        call_command("backfill_programs", verbosity=0)
        self.assertEqual(past.teacher_slots.count(), 0)

        call_command("backfill_programs", "--include-past", verbosity=0)
        self.assertEqual(past.teacher_slots.count(), 1)


class StaffingScreenTests(ChannelFixture):
    def setUp(self):
        User.objects.create_superuser("coordinator", "c@example.org", "pw")
        self.client.login(username="coordinator", password="pw")

    def test_the_staffing_queue_lists_slots_with_no_teacher(self):
        response = self.client.get(reverse("staffing"))
        self.assertEqual(response.status_code, 200)
        self.assertIn(self.slot, response.context["slots"])

    def test_a_filled_slot_drops_out_of_the_queue(self):
        models.Assignment.objects.create(teacher_slot=self.slot, teacher=self.teacher)
        response = self.client.get(reverse("staffing"))
        self.assertNotIn(self.slot, response.context["slots"])

    def test_a_withdrawn_assignment_puts_the_slot_back_in_the_queue(self):
        assignment = models.Assignment.objects.create(
            teacher_slot=self.slot, teacher=self.teacher
        )
        assignment.withdrawn_at = timezone.now()
        assignment.save()
        response = self.client.get(reverse("staffing"))
        self.assertIn(self.slot, response.context["slots"])

    def test_the_slot_page_ranks_the_candidates(self):
        response = self.client.get(reverse("slot_detail", args=[self.slot.pk]))
        self.assertEqual(response.status_code, 200)
        names = [row["teacher"].person.full_name for row in response.context["candidates"]]
        self.assertIn("Anita Sharma", names)

    def test_placing_from_the_slot_page_drafts_then_send_asks(self):
        # Forty days out and not yet sent: placing somebody is a draft nobody hears about.
        self.client.post(
            reverse("invite", args=[self.slot.pk]), {"teacher": self.teacher.pk}
        )
        invitation = models.Invitation.objects.get(teacher_slot=self.slot)
        self.assertTrue(invitation.is_draft)
        self.assertFalse(
            models.Notification.objects.filter(kind=models.Notification.Kind.INVITATION).exists()
        )
        self.client.post(reverse("send_program", args=[self.program.pk]))
        invitation.refresh_from_db()
        self.assertEqual(invitation.status, models.Invitation.Status.PENDING)
        self.assertTrue(
            models.Notification.objects.filter(
                kind=models.Notification.Kind.INVITATION
            ).exists()
        )

    def test_a_coordinator_can_record_an_answer_that_arrived_by_phone(self):
        invitation = inviting.send_invitation(self.slot, self.teacher)
        self.client.post(
            reverse("record_reply", args=[invitation.pk]), {"decision": "accept"}
        )
        invitation.refresh_from_db()
        self.assertEqual(invitation.status, models.Invitation.Status.ACCEPTED)
        self.assertEqual(invitation.response_channel, models.Invitation.Channel.WEB)

    def test_saving_a_shortlist_stores_it_in_rank_order(self):
        self.client.post(reverse("build_shortlist", args=[self.slot.pk]))
        ranks = list(self.slot.shortlist.order_by("rank").values_list("rank", flat=True))
        self.assertEqual(ranks, sorted(ranks))
        self.assertGreater(len(ranks), 0)

    def test_the_message_log_needs_a_login(self):
        self.client.logout()
        self.assertEqual(self.client.get(reverse("notification_log")).status_code, 302)
