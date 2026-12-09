"""December 2026 review of the planner.

- The SCK Review that comes with every IE 4D (core/linked.py).
- "Program dates fixed with centres" ticks itself once a hall is booked or it is weblisted.
- The seat pop-up lists everybody who can take the seat, ten to a page, with a search.
- The Centre view's program pop-up adds and removes seats.
- The Program view shows one, two or three months.
"""

from datetime import time, timedelta
from types import SimpleNamespace

from django.urls import reverse
from django.utils import timezone

from core import editing, inviting, lifecycle, linked, models, notify, progress, scheduling
from core.tests_placing import PlacingFixture


class ReviewFixture(PlacingFixture):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        ie_rung = models.Training.objects.get(code="IE_4D")
        ie_category = models.ProgramCategory.objects.get(code="IE")
        cls.sck = models.ProgramType.objects.create(
            category=models.ProgramCategory.objects.get(code="SADHANA_SUPPORT"),
            name="Shaktichalana Kriya Review",
        )
        models.SlotTemplate.objects.create(program_type=cls.sck, role="conducting", required_training=ie_rung)
        models.SessionTemplate.objects.create(
            program_type=cls.sck, day_number=1, start_time=time(7), end_time=time(10)
        )
        cls.ie4d = models.ProgramType.objects.create(
            category=ie_category, name="IE 4D", typical_duration_days=4, review_type=cls.sck, review_day=2,
            default_language=cls.hindi,
        )
        models.SlotTemplate.objects.create(program_type=cls.ie4d, role="conducting", required_training=ie_rung)
        models.SlotTemplate.objects.create(program_type=cls.ie4d, role="supporting", required_training=cls.sps)
        cls.anil = cls.ishanga("Anil Kapoor", ie_rung, cls.noida)
        cls.meera = cls.ishanga("Meera Joshi", ie_rung, cls.gurugram)

    def add_ie(self, days_away=60, centre=None):
        start = timezone.localdate() + timedelta(days=days_away)
        rows = scheduling.preview(self.ie4d, [centre or self.noida], [start], 4)
        return scheduling.create(self.ie4d, rows, language=self.hindi)[0]

    def review_of(self, program):
        return program.linked_reviews.get()

    def conduct(self, program, teacher):
        invitation = inviting.place(program.teacher_slots.get(role="conducting"), teacher, ask_now=True)
        inviting.record_response(invitation, accepted=True, channel="web")
        return invitation


class ReviewIsAddedTests(ReviewFixture):
    def test_an_ie_4d_comes_with_its_sck_review_on_day_2(self):
        ie = self.add_ie()
        review = self.review_of(ie)
        self.assertEqual(review.program_type, self.sck)
        self.assertEqual((review.start_date, review.end_date), (ie.start_date + timedelta(days=1),) * 2)
        self.assertEqual(review.centre, ie.centre)
        session = review.sessions.get()
        self.assertEqual((session.start_time, session.end_time), (time(7), time(10)))

    def test_the_review_has_one_conducting_seat_and_nothing_else(self):
        review = self.review_of(self.add_ie())
        self.assertEqual(list(review.teacher_slots.values_list("role", flat=True)), ["conducting"])

    def test_an_sck_review_can_still_be_added_on_its_own(self):
        day = timezone.localdate() + timedelta(days=30)
        alone = scheduling.create(self.sck, scheduling.preview(self.sck, [self.noida], [day], 1))[0]
        self.assertIsNone(alone.part_of)
        self.assertFalse(alone.linked_reviews.exists())

    def test_a_review_already_there_is_linked_not_doubled(self):
        start = timezone.localdate() + timedelta(days=60)
        there = scheduling.create(
            self.sck, scheduling.preview(self.sck, [self.noida], [start + timedelta(days=1)], 1)
        )[0]
        ie = self.add_ie(60)
        self.assertEqual(self.review_of(ie), there)
        self.assertEqual(models.Program.objects.filter(program_type=self.sck).count(), 1)

    def test_the_backfill_links_old_ones_and_adds_missing_ones_only_ahead(self):
        today = timezone.localdate()
        past = models.Program.objects.create(
            program_type=self.ie4d, centre=self.noida, start_date=today - timedelta(days=30),
            end_date=today - timedelta(days=27),
        )
        ahead = models.Program.objects.create(
            program_type=self.ie4d, centre=self.gurugram, start_date=today + timedelta(days=30),
            end_date=today + timedelta(days=33),
        )
        found, made = linked.link_all([past, ahead], create_from=today)
        self.assertEqual((found, made), (0, 1))
        self.assertFalse(past.linked_reviews.exists(), "a past program never gets a new review")
        self.assertTrue(ahead.linked_reviews.exists())
        self.assertEqual(linked.link_all([past, ahead], create_from=today), (0, 0), "safe to run again")


class ReviewFollowsTests(ReviewFixture):
    def test_the_conducting_teacher_is_put_on_the_review_when_they_say_yes(self):
        ie = self.add_ie()
        review = self.review_of(ie)
        invitation = inviting.place(ie.teacher_slots.get(role="conducting"), self.anil, ask_now=True)
        self.assertFalse(review.teacher_slots.get().assignments.exists(), "not before they say yes")
        inviting.record_response(invitation, accepted=True, channel="web")
        seat = review.teacher_slots.get()
        self.assertEqual(seat.assigned_teacher, self.anil)
        self.assertFalse(seat.invitations.exists(), "nobody is asked separately")

    def test_coming_off_the_ie_takes_them_off_the_review_and_the_next_one_goes_on(self):
        ie = self.add_ie()
        self.conduct(ie, self.anil)
        assignment = ie.teacher_slots.get(role="conducting").assignments.get(withdrawn_at__isnull=True)
        inviting.pull_out(assignment, "unwell")
        seat = self.review_of(ie).teacher_slots.get()
        self.assertIsNone(seat.assigned_teacher)
        self.conduct(ie, self.meera)
        self.assertEqual(seat.assigned_teacher, self.meera)

    def test_somebody_placed_on_the_review_by_hand_stays(self):
        ie = self.add_ie()
        seat = self.review_of(ie).teacher_slots.get()
        invitation = inviting.place(seat, self.meera, ask_now=True)
        inviting.record_response(invitation, accepted=True, channel="web")
        self.conduct(ie, self.anil)
        self.assertEqual(seat.assigned_teacher, self.meera)

    def test_the_ie_and_its_review_never_clash(self):
        ie = self.add_ie()
        self.conduct(ie, self.anil)
        self.assertFalse(inviting.clashes(self.anil, ie))
        self.assertFalse(inviting.clashes(self.anil, self.review_of(ie)))
        # Another program that Friday does clash.
        other = self.satsang_at(self.gurugram, 61)
        self.assertTrue(inviting.clashes(self.anil, other))

    def test_moving_the_ie_moves_the_review(self):
        ie = self.add_ie()
        self.conduct(ie, self.anil)
        before = notify.when(ie)
        ie.start_date += timedelta(days=7)
        ie.end_date += timedelta(days=7)
        ie.save()
        editing.dates_changed(ie, before)
        review = self.review_of(ie)
        self.assertEqual(review.start_date, ie.start_date + timedelta(days=1))
        self.assertEqual(review.sessions.get().session_date, review.start_date)
        self.assertEqual(review.teacher_slots.get().assigned_teacher, self.anil, "still theirs")
        self.assertIsNone(
            review.teacher_slots.get().assignments.get(withdrawn_at__isnull=True).reconfirm_requested_at,
            "they answer for the IE, not separately for the review",
        )

    def test_cancelling_the_ie_cancels_the_review(self):
        ie = self.add_ie()
        self.conduct(ie, self.anil)
        lifecycle.cancel(ie)
        review = self.review_of(ie)
        self.assertEqual(review.status, models.Program.Status.CANCELLED)
        self.assertIsNone(review.teacher_slots.get().assigned_teacher)

    def test_the_review_does_not_count_towards_the_target(self):
        ie = self.add_ie(20)
        self.conduct(ie, self.anil)
        self.assertEqual(progress.counts_as(self.review_of(ie)), progress.NONE)
        self.assertEqual(inviting.this_year(self.anil, ie.start_date), 1, "the IE only")

    def test_suggest_a_draft_leaves_the_review_seat_alone(self):
        ie = self.add_ie()
        inviting.suggest_draft([self.review_of(ie)])
        self.assertFalse(self.review_of(ie).teacher_slots.get().invitations.exists())


class DatesFixedTests(ReviewFixture):
    def stage(self, program):
        return program.stage_statuses.get(process_stage__code="dates_fixed")

    def test_a_venue_or_weblisting_ticks_dates_fixed(self):
        program = self.satsang_at(self.noida, 60)
        models.create_stage_statuses(program)
        self.assertEqual(self.stage(program).status, "pending")
        program.weblisted_at = timezone.now()
        program.save()
        lifecycle.sync(program)
        self.assertEqual(self.stage(program).status, "done")
        self.assertTrue(self.stage(program).completed_automatically)

    def test_a_hall_booked_ticks_it_too(self):
        program = self.satsang_at(self.noida, 60)
        models.create_stage_statuses(program)
        program.venue = models.Venue.objects.create(centre=self.noida, name="Hall")
        program.save()
        lifecycle.sync(program)
        self.assertEqual(self.stage(program).status, "done")

    def test_a_venue_ticked_by_hand_counts(self):
        program = self.satsang_at(self.noida, 60)
        models.create_stage_statuses(program)
        program.stage_statuses.get(process_stage__code="venue_confirmation").mark_done()
        lifecycle.sync(program)
        self.assertEqual(self.stage(program).status, "done")


class SeatPopUpTests(ReviewFixture):
    def setUp(self):
        self.client.force_login(self.staff_user)

    def pick(self, slot, **params):
        return self.client.get(reverse("slot_pick", args=[slot.pk]), params)

    def test_everyone_who_can_take_it_ten_to_a_page(self):
        for n in range(12):
            self.ishanga(f"Extra Person{n:02d}", self.sps, self.noida)
        program = self.satsang_at(self.noida, 40)
        page = self.pick(self.seat(program, "supporting"))
        total = page.context["total"]
        self.assertGreater(total, 10)
        self.assertEqual(len(page.context["candidates"]), 10)
        self.assertIn("page=2", page.context["next_query"])
        second = self.pick(self.seat(program, "supporting"), page=2)
        self.assertEqual(len(second.context["candidates"]), total - 10)

    def test_search_by_name_or_centre(self):
        program = self.satsang_at(self.noida, 40)
        found = self.pick(self.seat(program, "conducting"), q="vikram").context["candidates"]
        self.assertEqual([row["teacher"] for row in found], [self.vikram])
        by_centre = self.pick(self.seat(program, "conducting"), q="gurugram").context["candidates"]
        self.assertIn(self.vikram, [row["teacher"] for row in by_centre])
        self.assertNotIn(self.priya, [row["teacher"] for row in by_centre])

    def test_people_busy_those_days_are_listed_last_without_place(self):
        program = self.satsang_at(self.noida, 40)
        other = self.satsang_at(self.gurugram, 40)
        models.Assignment.objects.create(teacher_slot=self.seat(other, "conducting"), teacher=self.vikram)
        page = self.pick(self.seat(program, "conducting"))
        rows = page.context["candidates"]
        self.assertEqual(rows[-1]["teacher"], self.vikram)
        self.assertTrue(rows[-1]["clashes"])
        self.assertEqual(page.context["busy"], 1)

    def test_an_empty_seat_can_be_removed_from_it(self):
        program = self.satsang_at(self.noida, 40)
        self.assertTrue(self.pick(self.seat(program, "supporting")).context["can_remove"])

    def test_the_review_seat_says_it_fills_itself(self):
        ie = self.add_ie()
        page = self.pick(self.review_of(ie).teacher_slots.get())
        self.assertTrue(page.context["follows"])
        self.assertContains(page, "nobody needs asking")


class CentrePopUpTests(ReviewFixture):
    def setUp(self):
        self.client.force_login(self.staff_user)

    def test_seats_can_be_added_and_removed_from_the_program_pop_up(self):
        program = self.satsang_at(self.noida, 40)
        page = self.client.get(reverse("program_pick", args=[program.pk]))
        self.assertTrue(page.context["editable"])
        self.assertContains(page, reverse("add_seat", args=[program.pk]))
        self.assertContains(page, reverse("remove_seat", args=[self.seat(program, "supporting").pk]))
        self.assertContains(page, f'data-reopen="{reverse("program_pick", args=[program.pk])}"')


class MonthsShownTests(ReviewFixture):
    def setUp(self):
        self.client.force_login(self.staff_user)

    def test_two_or_three_months_at_once(self):
        today = timezone.localdate()
        first = today.replace(day=1)
        one = self.satsang_at(self.noida, 0)
        later = models.Program.objects.create(
            program_type=self.satsang, centre=self.noida, language=self.hindi,
            start_date=(first + timedelta(days=40)).replace(day=10),
            end_date=(first + timedelta(days=40)).replace(day=10),
        )
        later.create_slots_from_template()
        params = {"month": f"{first:%Y-%m}", "type": self.satsang.pk}
        shown = [r["program"] for r in self.client.get(reverse("plan"), params).context["rows"]]
        self.assertEqual(shown, [one])
        page = self.client.get(reverse("plan"), {**params, "months": 2})
        self.assertEqual([r["program"] for r in page.context["rows"]], [one, later])
        self.assertIn("months=2", page.content.decode())
        self.assertEqual(self.client.get(reverse("plan"), {**params, "months": 9}).context["span"], 1)
