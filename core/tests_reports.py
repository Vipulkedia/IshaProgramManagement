"""The monthly schedule for centre representatives, and the reports.

Stage F of the part-time Ishanga integration (docs/part-time-ishanga/12-integration-plan.md).
"""

from datetime import date, timedelta

from django.contrib.auth.models import User
from django.urls import reverse
from django.utils import timezone

from core import inviting, models, reports
from core.testing import regional_login
from core.tests_progress import ProgressFixture


class ScheduleTests(ProgressFixture):
    def setUp(self):
        start = timezone.localdate().replace(day=1) + timedelta(days=40)
        self.month = start.replace(day=1)
        self.program = self.satsang_on(self.noida, start)
        slots = {s.role: s for s in self.program.teacher_slots.all()}
        models.Assignment.objects.create(teacher_slot=slots["conducting"], teacher=self.priya)
        inviting.send_invitation(slots["supporting"], self.rahul)

    def test_only_confirmed_people_are_on_it(self):
        rows = reports.schedule_for(
            self.noida, self.month, reports.month_end(self.month.year, self.month.month), models.Program.objects.all()
        )
        self.assertEqual(rows[0]["people"], ["Conducting: Priya Sharma"])

    def test_send_goes_to_the_centre_representative(self):
        self.client.force_login(self.staff_user)
        page = self.client.get(reverse("monthly_schedule"), {"month": f"{self.month:%Y-%m}"})
        self.assertEqual([row["centre"] for row in page.context["rows"]], [self.noida])
        self.client.post(reverse("monthly_schedule"), {"month": f"{self.month:%Y-%m}", "centre": "all"})
        sent = models.Notification.objects.filter(kind=models.Notification.Kind.MONTHLY_SCHEDULE)
        self.assertEqual({n.person.full_name for n in sent}, {"Ravi Rep"})
        body = sent.first().body
        self.assertIn("Priya Sharma", body)
        self.assertNotIn("Rahul", body, "a request still waiting is never shown")

    def test_a_centre_representative_cannot_send_it(self):
        self.client.force_login(self.rep_user)
        self.assertEqual(self.client.get(reverse("monthly_schedule")).status_code, 403)


class ReportTests(ProgressFixture):
    def setUp(self):
        self.today = date(2026, 6, 15)
        self.on(self.priya, date(2026, 5, 1))
        self.on(self.priya, date(2026, 6, 1), centre=self.online)
        self.on(self.vikram, date(2026, 2, 1))  # last financial year
        cancelled = self.satsang_on(self.gurugram, date(2026, 4, 5))
        cancelled.status = models.Program.Status.CANCELLED
        cancelled.save()
        gone = self.on(self.rahul, date(2026, 5, 3))
        gone.withdraw(reason="Ill", by=models.Assignment.WithdrawnBy.TEACHER)
        models.Assignment.objects.filter(pk=gone.pk).update(withdrawn_at=timezone.make_aware(timezone.datetime(2026, 5, 1, 9)))

    def report(self, kind="year", part=None):
        first, last, label = reports.period(kind, 2026, part)
        return reports.build(models.Program.objects.all(), models.Teacher.objects.all(), first, last, label, self.today)

    def test_the_year_summary(self):
        summary = self.report().summary
        self.assertEqual(summary["Programs cancelled"], 1)
        self.assertEqual(summary["Pull-outs"], 1)
        self.assertEqual(summary["Programs held"], 3)

    def test_by_ishanga_counts_in_person_and_online(self):
        priya = next(row for row in self.report().ishangas if row["name"] == "Priya Sharma")
        self.assertEqual((priya["in_person"], priya["online"]), (1, 1))
        rahul = next(row for row in self.report().ishangas if row["name"] == "Rahul Verma")
        self.assertEqual(rahul["pull_outs"], 1)

    def test_a_quarter_and_a_month(self):
        self.assertEqual(self.report("quarter", 1).summary["Programs held"], 3, "Q1 is April to June")
        self.assertEqual(self.report("month", 4).summary["Programs cancelled"], 1)
        self.assertEqual(reports.period("month", 2026, 2)[:2], (date(2027, 2, 1), date(2027, 2, 28)))
        self.assertEqual(reports.period("quarter", 2026, 4)[:2], (date(2027, 1, 1), date(2027, 3, 31)))

    def test_a_year_is_a_financial_year(self):
        self.assertEqual(reports.period("year", 2026), (date(2026, 4, 1), date(2027, 3, 31), "FY 2026–27"))

    def test_by_centre(self):
        names = [row["centre"] for row in self.report().centres]
        self.assertEqual(names, ["Gurugram", "Noida", "Online"])

    def test_the_page_and_its_download(self):
        self.client.force_login(self.staff_user)
        page = self.client.get(reverse("reports"), {"by": "year", "year": "2026"})
        self.assertEqual(page.status_code, 200)
        csv = self.client.get(reverse("reports"), {"by": "year", "year": "2026", "download": "ishangas"})
        self.assertEqual(csv["Content-Type"], "text/csv")
        self.assertTrue(csv.content.decode("utf-8-sig").startswith("Ishanga,Home centre"))

    def test_another_region_sees_none_of_it(self):
        karnataka = models.Region.objects.get(name="Karnataka")
        person = models.Person.objects.create(full_name="Kar Staff", email="kar@example.org")
        user = User.objects.create_user("kar", person.email, "pw")
        regional_login(region=karnataka, user=user, person=person, role=models.Login.Role.STAFFING)
        self.client.force_login(user)
        page = self.client.get(reverse("reports"), {"by": "year", "year": "2026"})
        self.assertEqual(page.context["report"].summary["Programs held"], 0)
        self.assertEqual(page.context["report"].ishangas, [])
