"""The seat pop-up on the planner: who could fill a seat, with their last program."""

from datetime import timedelta

from django.urls import reverse
from django.utils import timezone

from core import inviting, models
from core.tests_progress import ProgressFixture


class SeatPickerTests(ProgressFixture):
    def setUp(self):
        self.today = timezone.localdate()
        self.program = self.satsang_on(self.noida, self.today + timedelta(days=40))
        self.seat = self.program.teacher_slots.get(role="conducting")
        self.url = reverse("slot_pick", args=[self.seat.pk])
        self.client.force_login(self.staff_user)

    def test_the_pop_up_lists_the_best_few_with_their_last_program(self):
        self.on(self.vikram, self.today - timedelta(days=20), centre=self.gurugram)
        self.on(self.vikram, self.today - timedelta(days=90), centre=self.dwarka)
        page = self.client.get(self.url, {"next": "/plan/?month=2027-01"})
        self.assertEqual(page.status_code, 200)
        rows = {row["teacher"]: row for row in page.context["candidates"]}
        self.assertEqual(rows[self.vikram]["last"].teacher_slot.program.centre, self.gurugram)
        self.assertIsNone(rows[self.priya]["last"])
        self.assertContains(page, "Gurugram")
        self.assertContains(page, 'name="next" value="/plan/?month=2027-01"')
        self.assertNotContains(page, "<html", msg_prefix="a fragment, not a page")

    def test_placing_from_the_pop_up_returns_to_the_planner(self):
        back = "/plan/?month=2027-01"
        response = self.client.post(
            reverse("invite", args=[self.seat.pk]), {"teacher": self.priya.pk, "next": back}
        )
        self.assertRedirects(response, back, fetch_redirect_response=False)
        self.assertTrue(self.seat.invitations.filter(teacher=self.priya).exists())

    def test_a_draft_can_be_swapped_and_a_waiting_request_is_shown_not_listed(self):
        inviting.place(self.seat, self.priya, ask_now=False)
        page = self.client.get(self.url)
        self.assertTrue(page.context["candidates"], "a draft can be swapped for someone else")
        self.assertContains(page, "take the draft off")

        self.seat.invitations.all().delete()
        inviting.send_invitation(self.seat, self.priya)
        page = self.client.get(self.url)
        self.assertEqual(page.context["candidates"], [])
        self.assertContains(page, "Take the request back")

    def test_a_filled_seat_shows_who_is_in_it(self):
        models.Assignment.objects.create(teacher_slot=self.seat, teacher=self.priya)
        page = self.client.get(self.url)
        self.assertContains(page, "Confirmed:")
        self.assertEqual(page.context["candidates"], [])

    def test_last_program_leaves_out_what_has_not_happened_or_was_missed(self):
        self.on(self.vikram, self.today + timedelta(days=5))
        missed = self.on(self.vikram, self.today - timedelta(days=5))
        missed.did_not_attend = True
        missed.save()
        self.assertNotIn(self.vikram.pk, inviting.last_programs([self.vikram.pk]))

    def test_a_centre_representative_cannot_open_it(self):
        self.client.force_login(self.rep_user)
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_the_planner_seats_open_the_pop_up(self):
        page = self.client.get(reverse("plan"), {"month": f"{self.program.start_date:%Y-%m}"})
        self.assertContains(page, f'data-pick="{self.url}"')
        self.assertContains(page, 'id="seat-picker"')
