"""Review fixes, Batch 5: small security fixes (docs/review-fixes-dec-2026.md).

- The brief link shows phone numbers only to people who are signed in.
- Excel and CSV downloads never run a formula typed into a name or note.
- A feedback link stops working 60 days after the program.
- The back office has no "delete selected" for people and teachers; mark inactive instead.
"""

import io
from datetime import timedelta
from unittest import mock

from django.contrib import admin
from django.contrib.auth.models import User
from django.test import RequestFactory, SimpleTestCase
from django.urls import reverse
from openpyxl import load_workbook

from core import briefing, downloads, feedback, models, reports
from core.tests_briefing import BriefFixture
from core.tests_feedback import FeedbackFixture


class BriefPhoneTests(BriefFixture):
    def setUp(self):
        briefing.circulate(self.program)
        self.url = reverse("brief_response", args=[self.line_for(self.monica).token, "confirm"])

    def test_no_phone_numbers_for_someone_not_signed_in(self):
        page = self.client.post(self.url).content.decode()
        self.assertIn("Ravi Sharma", page)
        self.assertNotIn("9855555555", page)

    def test_a_signed_in_person_sees_the_numbers(self):
        self.client.force_login(User.objects.create_user("someone", "s@example.org", "pw"))
        self.assertIn("9855555555", self.client.post(self.url).content.decode())


class FormulaTests(SimpleTestCase):
    def test_csv_cells_that_look_like_formulas_are_shown_as_text(self):
        columns = [("name", "Name"), ("n", "Count")]
        text = reports.as_csv([{"name": "=HYPERLINK(\"http://x\")", "n": -3}, {"name": "@sum", "n": 1}], columns)
        self.assertIn("'=HYPERLINK", text)
        self.assertIn("'@sum", text)
        self.assertIn(",-3", text, "numbers are left alone")

    def test_ordinary_text_is_untouched(self):
        self.assertEqual(reports.safe_cell("Priya Sharma"), "Priya Sharma")
        self.assertEqual(reports.safe_cell(5), 5)

    def test_excel_keeps_a_formula_like_name_as_plain_text(self):
        data = downloads.workbook("T", ["Name"], [["=1+1"], ["+91 98"]])
        sheet = load_workbook(io.BytesIO(data)).active
        self.assertEqual(sheet["A2"].data_type, "s")
        self.assertEqual(sheet["A2"].value, "=1+1")
        self.assertEqual(sheet["A3"].value, "+91 98")


class FeedbackLinkTests(FeedbackFixture):
    def item(self):
        self.satsang_ended()
        feedback.open_requests(self.today)
        return models.Feedback.objects.get(assignment=self.conducting)

    def test_the_link_works_within_60_days(self):
        page = self.client.get(reverse("feedback_form", args=[self.item().token]))
        self.assertTrue(page.context["sections"])

    def test_the_link_closes_60_days_after_the_program(self):
        item = self.item()
        later = self.today + timedelta(days=62)
        with mock.patch("core.views.timezone.localdate", return_value=later):
            page = self.client.get(reverse("feedback_form", args=[item.token]))
            self.client.post(reverse("feedback_form", args=[item.token]), self.good_satsang_answers())
        self.assertContains(page, "This feedback link has closed")
        item.refresh_from_db()
        self.assertIsNone(item.submitted_at)


class BackOfficeTests(BriefFixture):
    def request(self):
        request = RequestFactory().get("/admin/")
        request.user = User.objects.create_superuser("boss", "b@example.org", "pw")
        return request

    def test_no_delete_selected_for_people_or_teachers(self):
        request = self.request()
        for model in (models.Person, models.Teacher):
            with self.subTest(model.__name__):
                actions = admin.site._registry[model].get_actions(request)
                self.assertNotIn("delete_selected", actions)
                self.assertIn("mark_inactive", actions)

    def test_mark_inactive_keeps_them_on_record(self):
        model_admin = admin.site._registry[models.Person]
        with mock.patch.object(model_admin, "message_user"):
            model_admin.mark_inactive(self.request(), models.Person.objects.filter(pk=self.ravi.pk))
        self.ravi.refresh_from_db()
        self.assertFalse(self.ravi.is_active)
