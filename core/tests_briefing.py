"""Tests for the program brief — the card that replaced the reply-all schedule email.

The claim this file exists to hold up is a single one: **every copy agrees**. One person
presses Confirm and the other seven copies say so, without anybody being notified and
without anybody having to ask. Almost everything below is that claim from a different
angle — a second channel, a repeat press, a forwarded card, somebody who came off the
program after the cards went out.

Nothing here touches the network. ``core.channels.telegram.call`` is the only door to the
outside and :class:`FakeTelegram` stands in the doorway, so the sending, the editing and
the button presses are all exercised without a token.
"""

from datetime import timedelta
from unittest import mock

from django.contrib.auth.models import User
from django.core import mail
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from core import briefing, inviting, models, telegram_bot

TELEGRAM_ON = {
    "TELEGRAM_BOT_TOKEN": "123456:test-token",
    "TELEGRAM_BOT_USERNAME": "isha_delhi_up_bot",
    "TELEGRAM_WEBHOOK_SECRET": "s3cret",
    "SITE_BASE_URL": "https://programs.example.org",
}

MAPS_LINK = "https://maps.app.goo.gl/abc123"


class FakeTelegram:
    """Stands in for the Bot API, and remembers what it was asked to do.

    Message ids are handed out for real, because the whole design turns on holding one
    per recipient and editing exactly that message afterwards. A fake that returned the
    same id for everybody would let a broken refresh pass.
    """

    def __init__(self):
        self.sent = []
        self.edits = []
        self.alerts = []
        self._next_id = 1000

    def __call__(self, method, **params):
        if method == "sendMessage":
            self._next_id += 1
            self.sent.append(
                {
                    "chat_id": str(params["chat_id"]),
                    "text": params["text"],
                    "markup": params.get("reply_markup"),
                    "message_id": self._next_id,
                }
            )
            return {"message_id": self._next_id}
        if method == "editMessageText":
            self.edits.append(
                {
                    "chat_id": str(params["chat_id"]),
                    "message_id": str(params["message_id"]),
                    "text": params["text"],
                    "markup": params.get("reply_markup"),
                }
            )
            return {"message_id": params["message_id"]}
        if method == "answerCallbackQuery":
            self.alerts.append(params.get("text", ""))
            return True
        return {}

    def latest_text_for(self, chat_id):
        """What that chat is showing now — the last edit, or the original send."""
        for edit in reversed(self.edits):
            if edit["chat_id"] == str(chat_id):
                return edit["text"]
        for sent in reversed(self.sent):
            if sent["chat_id"] == str(chat_id):
                return sent["text"]
        return ""

    def edits_for(self, chat_id):
        return [edit for edit in self.edits if edit["chat_id"] == str(chat_id)]


@override_settings(**TELEGRAM_ON)
class BriefFixture(TestCase):
    """An IE 7 Day with a full complement, the way the region's own schedule mail reads.

    Conducting and supporting Ishangas, one practice correction Ishanga, one unfilled
    practice correction slot, a program coordinator and a centre coordinator.
    """

    @classmethod
    def setUpTestData(cls):
        call_command("seed_reference", verbosity=0)
        cls.region = models.Region.objects.get(name="Delhi/UP")
        cls.centre = models.Centre.objects.create(
            region=cls.region, name="Sadhguru Sannidhi Chattarpur"
        )
        cls.venue = models.Venue.objects.create(
            centre=cls.centre,
            name="Aroopa Hall",
            address="No. 4, Osho Drive, Mandi Road\nGadaipur",
            maps_url=MAPS_LINK,
        )
        cls.hindi = models.Language.objects.get(name="Hindi")
        cls.ie = models.Training.objects.get(code="IEC")
        cls.ie_category = models.ProgramCategory.objects.get(code="IE")
        cls.hy_category = models.ProgramCategory.objects.get(code="HY")

        cls.program_type = models.ProgramType.objects.create(
            category=cls.ie_category, name="IE 7 Day"
        )
        cls.program = models.Program.objects.create(
            program_type=cls.program_type,
            centre=cls.centre,
            venue=cls.venue,
            language=cls.hindi,
            start_date=timezone.localdate() + timedelta(days=20),
            end_date=timezone.localdate() + timedelta(days=27),
        )

        cls.conducting = cls.slot(models.TeacherSlot.Role.CONDUCTING, 1)
        cls.supporting = cls.slot(models.TeacherSlot.Role.SUPPORTING, 2)
        cls.correction = cls.slot(models.TeacherSlot.Role.PRACTICE_CORRECTION, 3)
        cls.spare = cls.slot(models.TeacherSlot.Role.PRACTICE_CORRECTION, 4)

        cls.praful = cls.teacher("Praful Kedia", "praful@example.org", "9811111111")
        cls.anuj = cls.teacher("Anuj Grover", "anuj@example.org", "9822222222")
        cls.dimple = cls.teacher("Dimple Batra", "dimple@example.org", "9833333333")
        cls.assign(cls.conducting, cls.praful)
        cls.assign(cls.supporting, cls.anuj)
        cls.assign(cls.correction, cls.dimple)

        cls.monica = models.Person.objects.create(
            full_name="Monica Thapar", email="monica@example.org", whatsapp_number="9844444444"
        )
        models.ProgramCoordinator.objects.create(person=cls.monica, program=cls.program)
        cls.ravi = models.Person.objects.create(
            full_name="Ravi Sharma", email="ravi@example.org", whatsapp_number="9855555555"
        )
        models.CentreCoordinator.objects.create(person=cls.ravi, centre=cls.centre)

    @classmethod
    def slot(cls, role, order):
        return models.TeacherSlot.objects.create(
            program=cls.program, role=role, required_training=cls.ie, sort_order=order
        )

    @classmethod
    def teacher(cls, name, email, phone):
        person = models.Person.objects.create(
            full_name=name, email=email, whatsapp_number=phone
        )
        teacher = models.Teacher.objects.create(person=person, home_centre=cls.centre)
        models.TeacherTraining.objects.create(teacher=teacher, training=cls.ie)
        teacher.languages.add(cls.hindi)
        return teacher

    @classmethod
    def assign(cls, slot, teacher):
        return models.Assignment.objects.create(teacher_slot=slot, teacher=teacher)

    @staticmethod
    def connect(person, chat_id):
        account = models.ChatAccount.objects.create(
            person=person, provider=models.ChatAccount.Provider.TELEGRAM
        )
        account.complete_link(chat_id, handle="tester")
        return account

    def press(self, chat_id, data, fake):
        """A Telegram button press, all the way through the real update handler."""
        with mock.patch("core.channels.telegram.call", new=fake):
            telegram_bot.handle_update(
                {
                    "update_id": 1,
                    "callback_query": {
                        "id": "cb1",
                        "data": data,
                        "message": {"message_id": 1, "chat": {"id": int(chat_id)}},
                    },
                }
            )

    def button(self, recipient, decision="yes"):
        return f"brief:{decision}:{recipient.pk}"

    def line_for(self, person):
        return models.BriefRecipient.objects.get(program=self.program, person=person)


class CardContentTests(BriefFixture):
    """What is actually on the card. The email it replaces had less."""

    def test_the_card_carries_everything_somebody_needs_to_turn_up(self):
        card = briefing.preview(self.program)
        text = card.body

        self.assertIn("IE 7 Day", text)
        self.assertIn("Hindi", text)
        self.assertIn(self.centre.name, text)
        self.assertIn("Aroopa Hall", text)
        self.assertIn("No. 4, Osho Drive, Mandi Road", text)
        self.assertIn(MAPS_LINK, text, "the map link is the part people actually use")
        for name in ["Praful Kedia", "Anuj Grover", "Dimple Batra", "Monica Thapar", "Ravi Sharma"]:
            self.assertIn(name, text)
        for phone in ["9811111111", "9822222222", "9844444444", "9855555555"]:
            self.assertIn(phone, text)

    def test_a_venue_with_no_map_says_so_rather_than_leaving_a_hole(self):
        self.venue.maps_url = ""
        self.venue.save()
        self.assertIn("Map: not on file", briefing.preview(self.program).body)

    def test_an_unfilled_slot_stays_on_the_card(self):
        """The empty seat is the one thing everyone on the thread needs to see."""
        self.assertIn("not yet allocated", briefing.preview(self.program).body)

    def test_the_wording_follows_the_person_not_the_program(self):
        """Training makes an Ishanga, so the same person keeps the word on a Surya Kriya."""
        hatha_type = models.ProgramType.objects.create(
            category=self.hy_category, name="Surya Kriya"
        )
        hatha = models.Program.objects.create(
            program_type=hatha_type,
            centre=self.centre,
            start_date=timezone.localdate() + timedelta(days=10),
            end_date=timezone.localdate() + timedelta(days=10),
        )
        slot = models.TeacherSlot.objects.create(
            program=hatha, role=models.TeacherSlot.Role.CONDUCTING
        )
        models.Assignment.objects.create(teacher_slot=slot, teacher=self.praful)

        self.assertIn("Conducting Ishanga", briefing.preview(self.program).body)
        self.assertIn("Conducting Ishanga", briefing.preview(hatha).body)

    def test_a_hatha_yoga_teacher_is_called_a_teacher_on_an_ie_program(self):
        """The other half of the rule, and the reason it is not the category's to decide."""
        person = models.Person.objects.create(full_name="Isha Gupta", email="hy@example.org")
        hyt = models.Teacher.objects.create(person=person, home_centre=self.centre)
        models.TeacherTraining.objects.create(
            teacher=hyt, training=models.Training.objects.get(code="HYT")
        )
        hyt.languages.add(self.hindi)
        models.Assignment.objects.get(teacher_slot=self.supporting).delete()
        models.Assignment.objects.create(teacher_slot=self.supporting, teacher=hyt)

        text = briefing.preview(self.program).body
        self.assertIn("Conducting Ishanga", text)
        self.assertIn("Supporting teacher", text)

    def test_an_empty_slot_borrows_the_word_from_the_training_it_asks_for(self):
        """Nobody to ask, so the slot speaks for whoever will fill it."""
        self.assertIn("Practice correction Ishanga", briefing.preview(self.program).body)

        self.spare.required_training = models.Training.objects.get(code="HYT")
        self.spare.save(update_fields=["required_training"])
        self.assertIn("Practice correction teacher", briefing.preview(self.program).body)

    def test_the_centre_representative_is_listed_above_the_logistics_contact(self):
        """The stored codes sort the other way round, which is a trap worth a test."""
        models.CentreCoordinator.objects.create(
            person=models.Person.objects.create(full_name="Logistics Person"),
            centre=self.centre,
            kind=models.CentreCoordinator.Kind.LOGISTIC,
        )
        labels = [row["label"] for row in briefing.roster(self.program)]
        self.assertLess(
            labels.index("Centre coordinator"), labels.index("Centre logistics")
        )

    def test_practice_correction_is_a_role_the_schedule_can_express(self):
        labels = [row["label"] for row in briefing.roster(self.program)]
        self.assertEqual(labels.count("Practice correction Ishanga"), 2)
        self.assertIn("Conducting Ishanga", labels)
        self.assertIn("Supporting Ishanga", labels)
        self.assertIn("Program coordinator", labels)
        self.assertIn("Centre coordinator", labels)


class CirculationTests(BriefFixture):
    """Sending the cards out, and what happens to people who cannot be reached."""

    def test_everyone_on_the_program_gets_one(self):
        fake = FakeTelegram()
        self.connect(self.praful.person, "7001")
        with mock.patch("core.channels.telegram.call", new=fake):
            summary = briefing.circulate(self.program)

        self.assertEqual(summary["people"], 5, "3 teachers, 1 program and 1 centre coordinator")
        self.assertEqual(summary["sent"], 5)
        self.assertEqual(len(fake.sent), 1, "only Praful is on Telegram")
        self.assertEqual(len(mail.outbox), 4, "the rest fall back to email")

    def test_running_it_twice_does_not_write_to_anybody_twice(self):
        fake = FakeTelegram()
        self.connect(self.praful.person, "7001")
        with mock.patch("core.channels.telegram.call", new=fake):
            briefing.circulate(self.program)
            again = briefing.circulate(self.program)

        self.assertEqual(again["sent"], 0)
        self.assertEqual(len(fake.sent), 1)
        self.assertEqual(len(mail.outbox), 4)

    def test_somebody_appearing_twice_is_written_to_once(self):
        """A centre coordinator who is also the supporting Ishanga. It happens constantly."""
        models.CentreCoordinator.objects.create(
            person=self.anuj.person,
            centre=self.centre,
            kind=models.CentreCoordinator.Kind.LOGISTIC,
        )
        briefing.circulate(self.program)

        self.assertEqual(
            models.BriefRecipient.objects.filter(
                program=self.program, person=self.anuj.person
            ).count(),
            1,
        )
        self.assertEqual(
            [m.to for m in mail.outbox].count(["anuj@example.org"]),
            1,
            "one person, one card, however many hats they wear",
        )

    def test_somebody_unreachable_still_appears_on_everyone_elses_card(self):
        """A gap in the roster, not a broken send. The others must still see the name."""
        nameless = models.Person.objects.create(full_name="No Contact At All")
        models.ProgramCoordinator.objects.create(person=nameless, program=self.program)

        summary = briefing.circulate(self.program)

        self.assertEqual(summary["unreachable"], 1)
        self.assertIn("No Contact At All", mail.outbox[0].body)

    def test_the_circulation_shows_up_in_the_message_log(self):
        briefing.circulate(self.program)
        rows = models.Notification.objects.filter(kind=models.Notification.Kind.BRIEF)
        self.assertEqual(rows.count(), 5)
        self.assertTrue(all(row.status == models.Notification.Status.SENT for row in rows))


class EveryCopyAgreesTests(BriefFixture):
    """The claim the whole design rests on."""

    def setUp(self):
        self.fake = FakeTelegram()
        self.chats = {
            self.praful.person: "7001",
            self.anuj.person: "7002",
            self.dimple.person: "7003",
        }
        for person, chat_id in self.chats.items():
            self.connect(person, chat_id)
        with mock.patch("core.channels.telegram.call", new=self.fake):
            briefing.circulate(self.program)
        self.fake.edits.clear()

    def test_one_confirmation_rewrites_every_other_copy(self):
        self.press("7001", self.button(self.line_for(self.praful.person)), self.fake)

        for chat_id in ["7001", "7002", "7003"]:
            text = self.fake.latest_text_for(chat_id)
            self.assertIn(f"{briefing.CONFIRMED} Conducting Ishanga", text)
            self.assertIn("1 of 5 confirmed", text)

    def test_each_copy_is_edited_at_its_own_message_id(self):
        """One shared id would let a broken refresh look like a working one."""
        self.press("7001", self.button(self.line_for(self.praful.person)), self.fake)

        edited = {(edit["chat_id"], edit["message_id"]) for edit in self.fake.edits}
        self.assertEqual(len(edited), 3)
        self.assertEqual(len({message_id for _chat, message_id in edited}), 3)

    def test_the_person_who_pressed_keeps_their_buttons(self):
        """Plans change. Taking the buttons away sends them hunting for a phone number."""
        self.press("7001", self.button(self.line_for(self.praful.person)), self.fake)

        own = self.fake.edits_for("7001")[-1]
        labels = [
            button[0]["text"] for button in own["markup"]["inline_keyboard"]
        ]
        self.assertEqual(labels, ["Confirm", "I have a problem"])
        self.assertIn("You have confirmed", own["text"])

    def test_pressing_the_same_button_twice_changes_nothing_anywhere(self):
        recipient = self.line_for(self.praful.person)
        self.press("7001", self.button(recipient), self.fake)
        self.fake.edits.clear()

        self.press("7001", self.button(recipient), self.fake)

        self.assertEqual(
            self.fake.edits, [], "a second press must not rewrite five people's cards"
        )

    def test_changing_your_mind_travels_the_same_way(self):
        recipient = self.line_for(self.praful.person)
        self.press("7001", self.button(recipient), self.fake)
        self.press("7001", self.button(recipient, "no"), self.fake)

        self.assertIn(
            f"{briefing.PROBLEM} Conducting Ishanga", self.fake.latest_text_for("7002")
        )
        self.assertIn("0 of 5 confirmed", self.fake.latest_text_for("7002"))

    def test_an_answer_by_email_link_lands_on_the_telegram_cards(self):
        """The two halves of the roster must never drift apart."""
        monica = self.line_for(self.monica)
        with mock.patch("core.channels.telegram.call", new=self.fake):
            response = self.client.post(
                reverse("brief_response", args=[monica.token, "confirm"])
            )

        self.assertEqual(response.status_code, 200)
        monica.refresh_from_db()
        self.assertEqual(monica.standing, models.BriefRecipient.Standing.CONFIRMED)
        self.assertIn(
            f"{briefing.CONFIRMED} Program coordinator",
            self.fake.latest_text_for("7001"),
        )

    def test_a_forwarded_card_cannot_be_answered_on_somebody_elses_behalf(self):
        self.press("7002", self.button(self.line_for(self.praful.person)), self.fake)

        self.assertEqual(
            self.line_for(self.praful.person).standing,
            models.BriefRecipient.Standing.AWAITING,
        )
        self.assertIn("addressed to somebody else", self.fake.latest_text_for("7002"))

    def test_a_slot_filling_shows_up_on_the_cards_people_already_hold(self):
        newcomer = self.teacher("Parvati", "parvati@example.org", "9866666666")
        invitation = inviting.send_invitation(self.spare, newcomer)
        with mock.patch("core.channels.telegram.call", new=self.fake):
            inviting.record_response(
                invitation, accepted=True, channel=models.Invitation.Channel.WEB
            )

        self.assertIn("Parvati", self.fake.latest_text_for("7001"))
        self.assertNotIn("not yet allocated", self.fake.latest_text_for("7001"))

    def test_a_card_that_cannot_be_edited_is_given_up_on_rather_than_retried_forever(self):
        blocked = FakeTelegram()

        def refuse(method, **params):
            if method == "editMessageText":
                raise briefing.channels.telegram.TelegramError(
                    "message to edit not found (400)"
                )
            return blocked(method, **params)

        with mock.patch("core.channels.telegram.call", side_effect=refuse):
            briefing.answer(
                self.line_for(self.praful.person),
                models.BriefRecipient.Standing.CONFIRMED,
                models.BriefRecipient.Channel.TELEGRAM,
            )

        self.assertFalse(self.line_for(self.anuj.person).has_live_copy)
        self.assertEqual(
            self.line_for(self.praful.person).standing,
            models.BriefRecipient.Standing.CONFIRMED,
            "the answer is recorded even when nobody's card could be rewritten",
        )


class LeavingTheProgramTests(BriefFixture):
    """Somebody comes off the program after the cards have gone out."""

    def test_their_card_loses_its_buttons_and_their_line_goes(self):
        fake = FakeTelegram()
        self.connect(self.anuj.person, "7002")
        with mock.patch("core.channels.telegram.call", new=fake):
            briefing.circulate(self.program)

            self.supporting.assignments.update(withdrawn_at=timezone.now())
            briefing.circulate(self.program)

        self.assertFalse(
            models.BriefRecipient.objects.filter(
                program=self.program, person=self.anuj.person
            ).exists()
        )
        farewell = fake.edits_for("7002")[-1]
        self.assertIn("no longer listed on this program", farewell["text"])
        self.assertEqual(farewell["markup"], {"inline_keyboard": []})


class SweepTests(BriefFixture):
    """The cron only circulates briefs if the region has asked it to."""

    def test_nothing_goes_out_while_the_lead_time_is_zero(self):
        self.program.start_date = timezone.localdate() + timedelta(days=2)
        self.program.end_date = self.program.start_date
        self.program.save()

        self.assertEqual(briefing.circulate_due(), {})
        self.assertEqual(mail.outbox, [])

    def test_setting_a_lead_time_switches_it_on(self):
        models.Setting.objects.update_or_create(
            key="brief-lead-days", defaults={"value": "7"}
        )
        self.program.start_date = timezone.localdate() + timedelta(days=5)
        self.program.end_date = self.program.start_date
        self.program.save()

        done = briefing.circulate_due()

        self.assertEqual(list(done), [self.program.pk])
        self.assertEqual(len(mail.outbox), 5)

    def test_a_program_already_circulated_is_not_sent_again_by_the_sweep(self):
        models.Setting.objects.update_or_create(
            key="brief-lead-days", defaults={"value": "7"}
        )
        self.program.start_date = timezone.localdate() + timedelta(days=5)
        self.program.end_date = self.program.start_date
        self.program.save()
        briefing.circulate(self.program)
        mail.outbox.clear()

        self.assertEqual(briefing.circulate_due(), {})
        self.assertEqual(mail.outbox, [])


class CoordinatorScreenTests(BriefFixture):
    """What a coordinator sees and can do about it."""

    def setUp(self):
        User.objects.create_superuser("coord", "coord@example.org", "pw")
        self.client.login(username="coord", password="pw")

    def test_the_program_page_shows_who_has_answered(self):
        briefing.circulate(self.program)
        briefing.answer(
            self.line_for(self.praful.person),
            models.BriefRecipient.Standing.CONFIRMED,
            models.BriefRecipient.Channel.WEB,
        )

        page = self.client.get(reverse("program_detail", args=[self.program.pk]))

        self.assertContains(page, "Program brief")
        self.assertContains(page, "Conducting Ishanga")
        self.assertContains(page, "Yet to confirm")
        self.assertContains(page, "Confirmed")

    def test_the_circulate_button_sends_the_cards(self):
        response = self.client.post(
            reverse("circulate_brief", args=[self.program.pk]), follow=True
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(mail.outbox), 5)
        self.assertEqual(
            models.BriefRecipient.objects.filter(program=self.program).count(), 5
        )

    def test_an_answer_taken_over_the_phone_counts_the_same(self):
        briefing.circulate(self.program)
        recipient = self.line_for(self.dimple.person)

        self.client.post(
            reverse("record_brief_answer", args=[recipient.pk]),
            {"decision": "confirm"},
            follow=True,
        )

        recipient.refresh_from_db()
        self.assertEqual(recipient.standing, models.BriefRecipient.Standing.CONFIRMED)
        self.assertEqual(recipient.response_channel, models.BriefRecipient.Channel.WEB)


class WebResponseTests(BriefFixture):
    """The Confirm link, for everyone who is not on chat."""

    def setUp(self):
        briefing.circulate(self.program)
        self.recipient = self.line_for(self.monica)

    def test_a_link_preview_must_not_confirm_on_somebody_s_behalf(self):
        response = self.client.get(
            reverse("brief_response", args=[self.recipient.token, "confirm"])
        )

        self.assertEqual(response.status_code, 200)
        self.recipient.refresh_from_db()
        self.assertEqual(
            self.recipient.standing, models.BriefRecipient.Standing.AWAITING
        )

    def test_posting_confirms_and_shows_the_whole_roster_back(self):
        response = self.client.post(
            reverse("brief_response", args=[self.recipient.token, "confirm"])
        )

        self.recipient.refresh_from_db()
        self.assertEqual(
            self.recipient.standing, models.BriefRecipient.Standing.CONFIRMED
        )
        self.assertContains(response, "Praful Kedia")
        self.assertContains(response, "Ravi Sharma")

    def test_a_problem_carries_the_note_onto_everyone_else_s_card(self):
        self.client.post(
            reverse("brief_response", args=[self.recipient.token, "problem"]),
            {"note": "I can only reach on day two"},
        )

        self.recipient.refresh_from_db()
        self.assertEqual(self.recipient.standing, models.BriefRecipient.Standing.PROBLEM)
        self.assertIn("I can only reach on day two", briefing.preview(self.program).body)

    def test_an_unknown_token_is_a_404_and_not_a_hint(self):
        response = self.client.get(reverse("brief_response", args=["nonsense", "confirm"]))
        self.assertEqual(response.status_code, 404)


class CommandTests(BriefFixture):
    """The command a coordinator or a cron actually runs."""

    def test_preview_prints_the_card_and_sends_nothing(self):
        from io import StringIO

        out = StringIO()
        call_command("circulate_brief", program=self.program.pk, preview=True, stdout=out)

        self.assertIn(MAPS_LINK, out.getvalue())
        self.assertIn("Conducting Ishanga", out.getvalue())
        self.assertEqual(mail.outbox, [])
        self.assertEqual(models.BriefRecipient.objects.count(), 0, "preview writes nothing")

    def test_sending_by_program_id(self):
        call_command("circulate_brief", program=self.program.pk, verbosity=0)
        self.assertEqual(len(mail.outbox), 5)

    def test_refresh_only_sends_no_new_cards(self):
        call_command("circulate_brief", program=self.program.pk, refresh_only=True, verbosity=0)
        self.assertEqual(mail.outbox, [])
