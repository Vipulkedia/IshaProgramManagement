"""The quarter plan for full-time teachers, and Hatha Yoga staffed apart (14 Dec 2026)."""

from datetime import date, timedelta

from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from core import access, inviting, models, notify, quarterplan, teacher_calendar
from core.testing import regional_login


class QuarterFixture(TestCase):
    """The quarter after this one. IE 4D programs, and three full-time IE 4D teachers."""

    @classmethod
    def setUpTestData(cls):
        call_command("seed_reference", verbosity=0)
        cls.region = models.Region.objects.get(name="Delhi/UP")
        cls.noida = models.Centre.objects.create(region=cls.region, name="Noida")
        cls.hindi = models.Language.objects.get(name="Hindi")
        cls.ie4d = models.Training.objects.get(code="IE_4D")
        cls.ie_category = models.ProgramCategory.objects.get(code="IE")
        cls.ie4d_type, _ = models.ProgramType.objects.get_or_create(
            name="IE 4D", defaults={"category": cls.ie_category}
        )
        cls.first = quarterplan.add_quarters(quarterplan.quarter_of(timezone.localdate()), 1)
        cls.asha = cls.full_timer("Asha Rao")
        cls.bala = cls.full_timer("Bala Iyer")

    @classmethod
    def full_timer(cls, name, training=None, commitment=models.Teacher.Commitment.FULL_TIME):
        person = models.Person.objects.create(full_name=name, email=f"{name.split()[0].lower()}@example.org")
        teacher = models.Teacher.objects.create(person=person, commitment=commitment, serving_region=cls.region)
        models.TeacherTraining.objects.create(teacher=teacher, training=training or cls.ie4d)
        teacher.languages.add(cls.hindi)
        return teacher

    def ie(self, day_in_quarter, days=4):
        start = self.first + timedelta(days=day_in_quarter)
        program = models.Program.objects.create(
            program_type=self.ie4d_type, centre=self.noida, language=self.hindi,
            start_date=start, end_date=start + timedelta(days=days - 1),
        )
        models.TeacherSlot.objects.create(
            program=program, role=models.TeacherSlot.Role.CONDUCTING, required_training=self.ie4d
        )
        return program

    def drafted(self, program):
        return program.teacher_slots.get().invitations.get(status=models.Invitation.Status.DRAFT).teacher

    def suggest(self):
        return quarterplan.suggest(self.region.pk, self.first)


class QuarterTests(TestCase):
    def test_quarters_follow_the_financial_year(self):
        self.assertEqual(quarterplan.quarter_of(date(2027, 5, 20)), date(2027, 4, 1))
        self.assertEqual(quarterplan.add_quarters(date(2027, 10, 1), 1), date(2028, 1, 1))
        self.assertEqual(quarterplan.label(date(2027, 4, 1)), "April–June 2027")
        self.assertEqual(quarterplan.last_day(date(2028, 1, 1)), date(2028, 3, 31))


class SuggestTests(QuarterFixture):
    def test_work_is_spread_by_days(self):
        one, two = self.ie(5), self.ie(30)
        made, short = self.suggest()
        self.assertEqual((len(made), short), (2, []))
        self.assertNotEqual(self.drafted(one), self.drafted(two))
        self.assertIn("fewest days this quarter", made[0].why)
        self.assertFalse(models.Notification.objects.exists(), "nobody hears anything before Send")

    def test_rest_days_between_programs_unless_nobody_rested_is_free(self):
        models.Teacher.objects.filter(pk=self.bala.pk).update(is_active=False)
        self.ie(5)
        later = self.ie(11)  # starts two days after the first ends
        made, _ = self.suggest()
        self.assertEqual(self.drafted(later), self.asha)
        self.assertTrue(any("rest" in d.why for d in made))

    def test_away_opted_out_part_time_and_unqualified_are_left_off(self):
        program = self.ie(10)
        models.BlackoutDate.objects.create(teacher=self.asha, start_date=program.start_date, end_date=program.start_date)
        models.ProgramOptOut.objects.create(teacher=self.bala, program=program, reason="Travelling")
        self.full_timer("Chitra PT", commitment=models.Teacher.Commitment.PART_TIME)
        self.full_timer("Dev IEC", training=models.Training.objects.get(code="IEC"))
        made, short = self.suggest()
        self.assertEqual(made, [])
        self.assertEqual(short[0][0], program)

    def test_a_seat_already_drafted_or_filled_is_left_alone(self):
        program = self.ie(10)
        inviting.place(program.teacher_slots.get(), self.bala)
        made, _ = self.suggest()
        self.assertEqual(made, [])


class SendAndAnswerTests(QuarterFixture):
    def setUp(self):
        self.one, self.two = self.ie(5), self.ie(30)
        inviting.place(self.one.teacher_slots.get(), self.asha)
        inviting.place(self.two.teacher_slots.get(), self.asha)
        self.bundle = quarterplan.send(self.region.pk, self.first)[0]

    def test_one_message_per_teacher_and_requests_that_never_run_out(self):
        invitations = list(self.bundle.invitations.all())
        self.assertEqual(len(invitations), 2)
        self.assertTrue(all(i.status == "pending" and i.deadline_at is None for i in invitations))
        kinds = set(models.Notification.objects.values_list("kind", flat=True))
        self.assertEqual(kinds, {models.Notification.Kind.QUARTER_PLAN})
        message = models.Notification.objects.get()
        self.assertIn("2 programs", message.subject)
        self.assertIn(f"/quarter/{self.bundle.token}/", message.body)

    def test_yes_to_all(self):
        response = self.client.post(reverse("quarter_answer", args=[self.bundle.token]), {"action": "all"}, follow=True)
        self.assertContains(response, "confirmed for 2 programs")
        self.assertEqual(models.Assignment.objects.filter(teacher=self.asha).count(), 2)

    def test_one_by_one_and_a_no_needs_a_reason(self):
        first, second = self.bundle.invitations.order_by("teacher_slot__program__start_date")
        url = reverse("quarter_answer", args=[self.bundle.token])
        self.client.post(url, {"action": "yes", "invitation": first.pk})
        response = self.client.post(url, {"action": "no", "invitation": second.pk, "reason": ""}, follow=True)
        self.assertContains(response, "say why")
        self.client.post(url, {"action": "no", "invitation": second.pk, "reason": "Family wedding"})
        second.refresh_from_db()
        self.assertEqual((second.status, second.reason), ("declined", "Family wedding"))
        self.assertEqual(models.Assignment.objects.filter(teacher=self.asha).count(), 1)

    def test_a_silent_bundle_is_nudged_once_and_reported_once(self):
        staffer = models.Person.objects.create(full_name="Sita", email="sita@example.org")
        regional_login(user=User.objects.create_user("sita"), person=staffer, role=models.Login.Role.STAFFING)
        later = self.bundle.sent_at + timedelta(days=7, hours=1)
        notify.queue_invitation_nudges(later)
        notify.queue_no_reply_alerts(later)
        self.assertFalse(models.Notification.objects.filter(kind__in=["nudge", "no_reply"]).exists())
        self.assertEqual(quarterplan.run(later)["at risk"], 1)
        self.assertEqual(quarterplan.run(later)["at risk"], 0)
        alert = models.Notification.objects.get(kind=models.Notification.Kind.QUARTER_AT_RISK)
        self.assertEqual(alert.person, staffer)
        nudge_day = self.bundle.sent_at + timedelta(days=3, hours=1)
        models.QuarterBundle.objects.filter(pk=self.bundle.pk).update(at_risk_at=timezone.now())
        self.assertEqual(quarterplan.run(nudge_day)["nudges"], 1)
        self.assertEqual(quarterplan.run(nudge_day)["nudges"], 0)

    def test_the_teacher_sees_them_as_asked_on_their_calendar(self):
        rows = {r.program: r.state for r in teacher_calendar.programs_for(self.asha, self.first - timedelta(days=30))}
        self.assertEqual(rows.get(self.one), teacher_calendar.ASKED)


class PageTests(QuarterFixture):
    def setUp(self):
        person = models.Person.objects.create(full_name="Sita", email="sita@example.org")
        user = User.objects.create_user("sita")
        regional_login(user=user, person=person, role=models.Login.Role.STAFFING)
        self.client.force_login(user)
        self.url = reverse("plan_quarter") + f"?q={self.first:%Y-%m}"

    def test_ask_suggest_send_from_the_page(self):
        program = self.ie(10)
        self.client.post(self.url, {"action": "ask", "q": f"{self.first:%Y-%m}"})
        self.assertEqual(models.Notification.objects.filter(kind="quarter_dates").count(), 2)
        self.client.post(self.url, {"action": "suggest", "q": f"{self.first:%Y-%m}"})
        response = self.client.get(self.url)
        self.assertContains(response, "fewest days this quarter")
        self.assertContains(response, "Send 1 draft")
        self.client.post(self.url, {"action": "send", "q": f"{self.first:%Y-%m}"})
        self.assertEqual(program.teacher_slots.get().invitations.get().status, "pending")


class HathaYogaTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_reference", verbosity=0)
        cls.region = models.Region.objects.get(name="Delhi/UP")
        cls.centre = models.Centre.objects.create(region=cls.region, name="Faridabad")
        cls.hindi = models.Language.objects.get(name="Hindi")
        hy = models.ProgramCategory.objects.get(code="HY")
        ie = models.ProgramCategory.objects.get(code="IE")
        start = timezone.localdate() + timedelta(days=20)
        cls.surya = models.Program.objects.create(
            program_type=models.ProgramType.objects.create(category=hy, name="Surya Kriya test"),
            centre=cls.centre, language=cls.hindi, start_date=start, end_date=start,
        )
        cls.hy_seat = models.TeacherSlot.objects.create(program=cls.surya, role="conducting")  # no training named
        cls.iew = models.Program.objects.create(
            program_type=models.ProgramType.objects.create(category=ie, name="IEW test"),
            centre=cls.centre, language=cls.hindi, start_date=start, end_date=start,
        )
        cls.hyt = cls.teacher("Hari HYT", "HYT")
        cls.ishanga = cls.teacher("Isha IEC", "IEC")

    @classmethod
    def teacher(cls, name, code):
        person = models.Person.objects.create(full_name=name, email=f"{name.split()[0].lower()}@example.org")
        teacher = models.Teacher.objects.create(person=person, serving_region=cls.region)
        models.TeacherTraining.objects.create(teacher=teacher, training=models.Training.objects.get(code=code))
        teacher.languages.add(cls.hindi)
        return teacher

    def login(self, role, name):
        person = models.Person.objects.create(full_name=name, email=f"{name}@example.org")
        return regional_login(user=User.objects.create_user(name), person=person, role=role)

    def test_only_hatha_yoga_teachers_can_take_a_hatha_yoga_seat(self):
        self.assertEqual(list(self.hy_seat.eligible_teachers()), [self.hyt])
        self.assertEqual(inviting.blocks(self.ishanga, self.hy_seat), "is not a Hatha Yoga teacher")

    def test_hatha_yoga_is_staffed_apart(self):
        staffing = self.login(models.Login.Role.STAFFING, "sita")
        hy = self.login(models.Login.Role.HY_STAFFING, "hema")
        self.assertEqual(set(access.programs_for(staffing.user)), {self.iew})
        self.assertEqual(set(access.programs_for(hy.user)), {self.surya})
        self.assertEqual(access.staffing_audience(self.surya), [hy.person])
        self.assertEqual(access.staffing_audience(self.iew), [staffing.person])

    def test_hatha_yoga_teachers_see_it_region_wide_and_nobody_else_does(self):
        self.hyt.home_centre = None  # lives outside the region
        self.hyt.save()
        self.ishanga.home_centre = self.centre
        self.ishanga.save()
        self.assertIn(self.surya, {r.program for r in teacher_calendar.programs_for(self.hyt)})
        self.assertNotIn(self.surya, {r.program for r in teacher_calendar.programs_for(self.ishanga)})
