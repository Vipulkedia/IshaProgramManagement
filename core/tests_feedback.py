"""Feedback after a program: who is asked, the form, the reminders, the flags, the reading room.

Stage D of the part-time Ishanga integration (docs/part-time-ishanga/12-integration-plan.md).
"""

from datetime import timedelta

from django.contrib.auth.models import User
from django.urls import reverse
from django.utils import timezone

from core import feedback, models, notify
from core.testing import regional_login
from core.tests_progress import ProgressFixture

FORM = models.ProgramType.FeedbackForm


class FeedbackFixture(ProgressFixture):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.satsang.feedback_form = FORM.SATSANG
        cls.satsang.save()

    def setUp(self):
        self.today = timezone.localdate()

    def satsang_ended(self, days_ago=1, centre=None):
        """A Monthly Satsang that ended ``days_ago``, Priya conducting and Rahul supporting."""
        program = self.satsang_on(centre or self.noida, self.today - timedelta(days=days_ago))
        slots = {s.role: s for s in program.teacher_slots.all()}
        self.conducting = models.Assignment.objects.create(teacher_slot=slots["conducting"], teacher=self.priya)
        self.supporting = models.Assignment.objects.create(teacher_slot=slots["supporting"], teacher=self.rahul)
        return program

    def nurturer(self, region=None, name="nita"):
        person = models.Person.objects.create(full_name=f"{name.title()} Nurture", email=f"{name}@example.org")
        user = User.objects.create_user(name, person.email, "pw")
        regional_login(region=region, user=user, person=person, role=models.Login.Role.NURTURING)
        return user

    def good_satsang_answers(self, **overrides):
        answers = {
            "setup": "Neat", "setupOnTime": "yes", "volSetup": "4", "volSatsang": "6",
            "av": "None.", "acc": "1", "shared": "yes", "exp": "Lovely",
            "unsure": "no", "orient": "Good",
        }
        answers.update(overrides)
        return answers


class WhoIsAskedTests(FeedbackFixture):
    def test_conducting_and_supporting_are_asked_the_day_after(self):
        program = self.satsang_ended(days_ago=1)
        program.teacher_slots.create(role="observing", is_required=False)
        models.Assignment.objects.create(teacher_slot=program.teacher_slots.get(role="observing"), teacher=self.vikram)
        feedback.open_requests(self.today)
        asked = {f.assignment.teacher for f in models.Feedback.objects.all()}
        self.assertEqual(asked, {self.priya, self.rahul})

    def test_nobody_is_asked_before_the_program_ends_or_about_old_programs(self):
        self.satsang_ended(days_ago=0)
        self.satsang_ended(days_ago=60)
        feedback.open_requests(self.today)
        self.assertFalse(models.Feedback.objects.exists())

    def test_a_type_with_no_form_asks_nobody(self):
        self.satsang.feedback_form = FORM.NONE
        self.satsang.save()
        self.satsang_ended()
        feedback.open_requests(self.today)
        self.assertFalse(models.Feedback.objects.exists())


class FormRulesTests(FeedbackFixture):
    def test_required_answers_are_asked_for(self):
        self.satsang_ended()
        answers, errors = feedback.clean(self.conducting, {"setup": "Neat"})
        self.assertIn("exp", errors)
        self.assertNotIn("vol", errors, "optional")

    def test_practice_questions_only_when_they_gave_practice_support(self):
        self.satsang_ended()
        base = self.good_satsang_answers(scorr="Yes", sfb="None")
        _, errors = feedback.clean(self.supporting, {**base, "ps": "no"})
        self.assertEqual(errors, {})
        _, errors = feedback.clean(self.supporting, {**base, "ps": "yes"})
        self.assertIn("indiv", errors)

    def test_the_automatic_flags(self):
        self.assertEqual(feedback.flags(self.good_satsang_answers()), {})
        raised = feedback.flags(
            self.good_satsang_answers(setupOnTime="no", av="Mic kept cutting", unsure="What is karma?")
        )
        self.assertEqual(set(raised), {"setupOnTime", "av", "unsure"})
        self.assertIn("indiv", feedback.flags({"ps": "yes", "indiv": "Not really, too crowded"}))
        self.assertEqual(feedback.flags({"av": "No issues.", "unsure": "nil"}), {})


class ReminderTests(FeedbackFixture):
    def sent(self, kind=models.Notification.Kind.FEEDBACK):
        return models.Notification.objects.filter(kind=kind)

    def test_asked_on_day_one_reminded_on_three_then_the_nurturer_is_told(self):
        self.nurturer()
        program = self.satsang_ended(days_ago=1)
        feedback.queue_reminders(self.today)
        self.assertEqual({n.person for n in self.sent()}, {self.priya.person, self.rahul.person})
        self.assertNotIn("gentle reminder", self.sent().first().body)

        before = self.sent().count()
        feedback.queue_reminders(self.today + timedelta(days=1))
        self.assertEqual(self.sent().count(), before, "nothing on day 2")
        feedback.queue_reminders(self.today + timedelta(days=2))
        self.assertIn("gentle reminder", self.sent().order_by("-pk").first().body)

        feedback.queue_reminders(self.today + timedelta(days=7))
        told = self.sent(models.Notification.Kind.FEEDBACK_MISSING)
        self.assertEqual([n.person.full_name for n in told], ["Nita Nurture"])
        self.assertIn("Priya Sharma", told.get().body)
        self.assertEqual(told.get().program, program)

    def test_once_shared_there_are_no_more_reminders(self):
        self.satsang_ended(days_ago=1)
        feedback.queue_reminders(self.today)
        for item in models.Feedback.objects.all():
            feedback.record(item, {"note": "x"})
        before = self.sent().count()
        feedback.queue_reminders(self.today + timedelta(days=2))
        self.assertEqual(self.sent().count(), before)

    def test_the_message_carries_a_button_to_the_form(self):
        self.satsang_ended(days_ago=1)
        feedback.queue_reminders(self.today)
        row = self.sent().filter(person=self.priya.person).first()
        action = notify.render(row).actions[0]
        self.assertEqual(action.label, "Share feedback")
        self.assertIn(models.Feedback.objects.get(assignment=self.conducting).token, action.url)


class FormPageTests(FeedbackFixture):
    def test_the_form_needs_no_sign_in_and_can_be_edited(self):
        self.satsang_ended()
        feedback.open_requests(self.today)
        item = models.Feedback.objects.get(assignment=self.conducting)
        url = reverse("feedback_form", args=[item.token])
        page = self.client.get(url)
        self.assertEqual(page.status_code, 200)
        common = dict((q.key, v) for q, v, _ in page.context["sections"][0][2])
        self.assertEqual(common["acc"], "1", "the supporting Ishanga, filled in already")

        self.client.post(url, self.good_satsang_answers())
        item.refresh_from_db()
        self.assertIsNotNone(item.submitted_at)
        self.client.post(url, self.good_satsang_answers(exp="Even better"))
        item.refresh_from_db()
        self.assertEqual(item.answers["exp"], "Even better")
        self.assertIsNotNone(item.edited_at)

    def test_a_short_note_form(self):
        self.satsang.feedback_form = FORM.NOTE
        self.satsang.save()
        self.satsang_ended()
        feedback.open_requests(self.today)
        item = models.Feedback.objects.get(assignment=self.conducting)
        response = self.client.post(reverse("feedback_form", args=[item.token]), {})
        self.assertIn("note", response.context["errors"])
        self.client.post(reverse("feedback_form", args=[item.token]), {"note": "Went well"})
        item.refresh_from_db()
        self.assertEqual(item.answers, {"note": "Went well"})

    def test_the_ishanga_sees_what_they_owe_on_their_page(self):
        self.satsang_ended()
        feedback.open_requests(self.today)
        login = models.Login.objects.create(
            user=User.objects.create_user("priya", "p@example.org", "pw"),
            person=self.priya.person,
            role=models.Login.Role.TEACHER,
        )
        self.client.force_login(login.user)
        self.assertEqual(len(self.client.get(reverse("my_programs")).context["feedback_owed"]), 1)


class ReadingRoomTests(FeedbackFixture):
    def setUp(self):
        super().setUp()
        self.program = self.satsang_ended()
        feedback.open_requests(self.today)
        self.item = models.Feedback.objects.get(assignment=self.conducting)
        feedback.record(self.item, self.good_satsang_answers(av="Speaker crackled"))

    def test_each_question_once_with_the_flagged_answer_in_red(self):
        self.client.force_login(self.nurturer())
        page = self.client.get(reverse("feedback_room"), {"program": self.program.pk})
        sections = dict(page.context["board"])
        av = next(answers for q, answers in sections["The satsang"] if q.key == "av")
        self.assertTrue(av[0].flagged)
        self.assertEqual(page.context["selected"].missing, 1, "Rahul has not shared")
        self.item.refresh_from_db()
        self.assertIsNotNone(self.item.first_seen_at)

    def test_reviewed_needs_a_note_and_clears_the_flags_reopen_brings_them_back(self):
        self.client.force_login(self.nurturer())
        url = reverse("feedback_review", args=[self.item.pk])
        self.client.post(url, {"action": "reviewed"})
        self.item.refresh_from_db()
        self.assertFalse(self.item.is_reviewed)
        self.client.post(url, {"action": "reviewed", "note": "Told the AV team"})
        self.item.refresh_from_db()
        self.assertEqual(feedback.open_flags(self.item), [])
        self.client.post(url, {"action": "reopen"})
        self.item.refresh_from_db()
        self.assertEqual(feedback.open_flags(self.item), ["AV issue"])

    def test_flag_for_leadership(self):
        self.client.force_login(self.nurturer())
        self.client.post(reverse("feedback_review", args=[self.item.pk]), {"action": "flag", "note": "Tell Swami"})
        self.item.refresh_from_db()
        self.assertIn("Flagged for leadership: Tell Swami", feedback.open_flags(self.item))

    def test_staffing_reads_but_cannot_mark(self):
        self.client.force_login(self.staff_user)
        self.assertEqual(self.client.get(reverse("feedback_room"), {"program": self.program.pk}).status_code, 200)
        response = self.client.post(reverse("feedback_review", args=[self.item.pk]), {"action": "reopen"})
        self.assertEqual(response.status_code, 403)

    def test_another_region_sees_nothing(self):
        karnataka = models.Region.objects.get(name="Karnataka")
        self.client.force_login(self.nurturer(region=karnataka, name="kar"))
        page = self.client.get(reverse("feedback_room"), {"tab": "all"})
        self.assertEqual(page.context["groups"], [])
        self.assertEqual(self.client.get(reverse("feedback_room"), {"program": self.program.pk}).status_code, 404)

    def test_remind_those_missing(self):
        self.client.force_login(self.nurturer())
        self.client.post(reverse("feedback_remind", args=[self.program.pk]))
        reminded = models.Notification.objects.filter(kind=models.Notification.Kind.FEEDBACK)
        self.assertEqual({n.person for n in reminded}, {self.rahul.person})
