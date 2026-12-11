"""The planner's Year view: April to March, one row per teacher."""

from datetime import date, timedelta

from django.contrib.auth.models import User
from django.urls import reverse
from django.utils import timezone

from core import inviting, models, yearview
from core.testing import regional_login
from core.tests_progress import ProgressFixture

TODAY = date(2026, 6, 15)
FY = 2026  # April 2026 to March 2027


class YearGridTests(ProgressFixture):
    def grid(self, sort="name", who="ishangas"):
        teachers = yearview.filter_teachers(models.Teacher.objects.all(), who)
        return yearview.build(teachers, models.Program.objects.all(), FY, TODAY, sort)

    def row(self, rows, teacher):
        return next(r for r in rows if r.teacher == teacher)

    def test_the_columns_run_april_to_march(self):
        rows, months = self.grid()
        self.assertEqual([m.first for m in months][:2], [date(2026, 4, 1), date(2026, 5, 1)])
        self.assertEqual(months[-1].first, date(2027, 3, 1))

    def test_each_month_counts_confirmed_asked_and_drafts_separately(self):
        self.on(self.priya, date(2026, 5, 10))
        asked = self.satsang_on(self.noida, date(2026, 6, 20))
        inviting.place(asked.teacher_slots.get(role="conducting"), self.priya, ask_now=True)
        drafted = self.satsang_on(self.gurugram, date(2026, 7, 18))
        inviting.place(drafted.teacher_slots.get(role="conducting"), self.priya, ask_now=False)
        cells = self.row(self.grid()[0], self.priya).cells
        self.assertEqual((cells[1].confirmed, cells[1].items[0]["state"]), (1, "done"))
        self.assertEqual(cells[2].asked, 1)
        self.assertEqual(cells[3].drafts, 1)

    def test_march_2026_is_last_year_and_march_2027_the_last_column(self):
        self.on(self.priya, date(2026, 3, 15))
        self.on(self.priya, date(2027, 3, 15))
        cells = self.row(self.grid()[0], self.priya).cells
        self.assertEqual(sum(c.confirmed for c in cells), 1)
        self.assertEqual(cells[11].confirmed, 1)

    def test_a_busy_month_and_days_away(self):
        for day in (3, 10, 17):
            self.on(self.vikram, date(2026, 10, day))
        models.BlackoutDate.objects.create(teacher=self.rahul, start_date=date(2026, 8, 30), end_date=date(2026, 9, 2))
        rows, _ = self.grid()
        self.assertTrue(self.row(rows, self.vikram).cells[6].busy)
        rahul = self.row(rows, self.rahul).cells
        self.assertEqual([c.away for c in rahul[4:7]], [True, True, False], "August and September")

    def test_the_bottom_rows_count_programs_and_empty_seats_still_ahead(self):
        self.on(self.priya, date(2026, 5, 10))  # past, one seat left empty: not counted
        self.satsang_on(self.noida, date(2026, 8, 9))  # ahead, two empty seats
        _, months = self.grid()
        self.assertEqual((months[1].programs, months[1].empty_seats), (1, 0))
        self.assertEqual((months[4].programs, months[4].empty_seats), (1, 2))

    def test_sorting_by_least_used(self):
        self.on(self.priya, date(2026, 5, 10))
        self.on(self.priya, date(2026, 9, 10))
        self.on(self.vikram, date(2026, 5, 17))
        names = [r.teacher for r in self.grid(sort="least")[0]]
        self.assertEqual(names[-1], self.priya)
        self.assertLess(names.index(self.rahul), names.index(self.vikram))

    def test_full_time_teachers_have_their_own_filter(self):
        self.vikram.commitment = models.Teacher.Commitment.FULL_TIME
        self.vikram.save()
        rows, _ = self.grid(who="full_time")
        self.assertEqual([r.teacher for r in rows], [self.vikram])
        self.assertIsNone(rows[0].year, "no targets for full-time teachers")


class YearPageTests(ProgressFixture):
    def test_staffing_sees_the_year_and_the_switch(self):
        self.client.force_login(self.staff_user)
        page = self.client.get(reverse("plan_year"))
        self.assertEqual(page.status_code, 200)
        self.assertEqual(len(page.context["rows"]), 4)
        self.assertContains(page, reverse("plan"))
        month = self.client.get(reverse("plan"))
        self.assertContains(month, reverse("plan_year"))

    def test_a_centre_representative_cannot(self):
        self.client.force_login(self.rep_user)
        self.assertEqual(self.client.get(reverse("plan_year")).status_code, 403)

    def test_another_region_sees_nobody_from_here(self):
        karnataka = models.Region.objects.get(name="Karnataka")
        person = models.Person.objects.create(full_name="Kar Staff", email="kar@example.org")
        user = User.objects.create_user("kar", person.email, "pw")
        regional_login(region=karnataka, user=user, person=person, role=models.Login.Role.STAFFING)
        self.client.force_login(user)
        self.assertEqual(self.client.get(reverse("plan_year")).context["rows"], [])


class YearPickTests(ProgressFixture):
    """Tap a teacher's month: their drafts to send, and open seats they could take."""

    def setUp(self):
        from datetime import timedelta

        from django.utils import timezone

        self.today = timezone.localdate()
        self.when = self.today + timedelta(days=40)
        self.month = f"{self.when:%Y-%m}"
        self.client.force_login(self.staff_user)

    def pick(self, teacher):
        return self.client.get(reverse("year_pick", args=[teacher.pk]), {"month": self.month, "next": "/plan/year/"})

    def choices(self, teacher, **extra):
        return self.client.get(
            reverse("year_pick", args=[teacher.pk]), {"month": self.month, "next": "/plan/year/", **extra}
        ).context["choices"]

    def seats(self, row):
        """The choice of seats on one row, as role names; "+supporting" adds a seat."""
        out = []
        for option in row["options"]:
            kind, _, value = option["value"].partition(":")
            out.append(models.TeacherSlot.objects.get(pk=value).role if kind == "slot" else f"+{value}")
        return out

    def test_one_row_per_program_with_the_seats_the_teacher_may_take(self):
        program = self.satsang_on(self.noida, self.when)
        rows = self.choices(self.rahul)
        # Rahul is SPS: he may support, but conducting needs a Satsang Ishanga.
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["program"], program)
        self.assertEqual(self.seats(rows[0]), ["supporting"])
        rows = self.choices(self.priya)
        self.assertEqual(len(rows), 1, "one row, not one per seat")
        self.assertEqual(self.seats(rows[0]), ["conducting", "supporting"])

    def test_placing_from_it_makes_a_draft_and_the_draft_can_be_sent_from_it(self):
        program = self.satsang_on(self.noida, self.when)
        seat = program.teacher_slots.get(role="supporting")
        self.client.post(
            reverse("year_place", args=[program.pk]),
            {"teacher": self.rahul.pk, "seat": f"slot:{seat.pk}", "next": "/plan/year/"},
        )
        draft = seat.invitations.get()
        self.assertTrue(draft.is_draft)
        page = self.pick(self.rahul)
        self.assertEqual(page.context["choices"], [], "already on that program")
        self.assertEqual(page.context["items"][0]["state"], "draft")
        self.assertContains(page, reverse("send_invite", args=[draft.pk]))
        self.client.post(reverse("send_invite", args=[draft.pk]), {"next": "/plan/year/"})
        draft.refresh_from_db()
        self.assertEqual(draft.status, "pending")

    def test_a_full_program_offers_to_add_a_supporting_seat(self):
        program = self.satsang_on(self.noida, self.when)
        inviting.place(program.teacher_slots.get(role="supporting"), self.rahul, ask_now=True)
        self.assertEqual(self.seats(self.choices(self.priya)[0]), ["conducting", "+supporting"])
        neha = self.choices(self.neha)
        self.assertEqual(self.seats(neha[0]), ["conducting", "+supporting"], "newly trained may conduct")
        models.Assignment.objects.create(teacher_slot=program.teacher_slots.get(role="conducting"), teacher=self.vikram)
        rows = self.choices(self.priya)
        self.assertEqual(self.seats(rows[0]), ["+supporting"])
        self.assertFalse(rows[0]["has_open"])

    def test_adding_a_seat_and_placing_happen_together(self):
        program = self.satsang_on(self.noida, self.when)
        models.Assignment.objects.create(teacher_slot=program.teacher_slots.get(role="supporting"), teacher=self.rahul)
        self.client.post(
            reverse("year_place", args=[program.pk]),
            {"teacher": self.priya.pk, "seat": "new:supporting", "next": "/plan/year/"},
        )
        seats = program.teacher_slots.filter(role="supporting")
        self.assertEqual(seats.count(), 2)
        added = seats.order_by("-pk").first()
        self.assertFalse(added.is_required, "an added Supporting seat is nice to have")
        self.assertEqual(added.invitations.get().teacher, self.priya)

    def test_a_seat_is_not_left_behind_when_placing_fails(self):
        program = self.satsang_on(self.noida, self.when)
        models.BlackoutDate.objects.create(teacher=self.priya, start_date=self.when, end_date=self.when)
        self.client.post(
            reverse("year_place", args=[program.pk]),
            {"teacher": self.priya.pk, "seat": "new:supporting", "next": "/plan/year/"},
        )
        self.assertEqual(program.teacher_slots.filter(role="supporting").count(), 1, "no reason given")

    def test_somebody_elses_draft_can_be_replaced(self):
        program = self.satsang_on(self.noida, self.when)
        inviting.place(program.teacher_slots.get(role="conducting"), self.vikram)
        labels = [o["label"] for o in self.choices(self.priya)[0]["options"]]
        self.assertIn("Conducting — instead of the draft of Vikram Singh", labels)

    def test_a_day_away_asks_for_a_reason(self):
        self.satsang_on(self.noida, self.when)
        models.BlackoutDate.objects.create(teacher=self.rahul, start_date=self.when, end_date=self.when)
        page = self.pick(self.rahul)
        self.assertTrue(page.context["choices"][0]["away"])
        self.assertContains(page, 'name="reason" required')

    def test_search_and_pages(self):
        # From the 1st, so all twelve fall in the month whatever today is.
        first = self.when.replace(day=1)
        for day in range(12):
            self.satsang_on(self.gurugram if day % 2 else self.noida, first + timedelta(days=day))
        page = self.pick(self.priya)
        self.assertEqual(len(page.context["choices"]), 10)
        self.assertEqual(page.context["total"], 12)
        self.assertIn("page=2", page.context["next_query"])
        self.assertEqual(len(self.choices(self.priya, page=2)), 2)
        found = self.choices(self.priya, q="gurugram")
        self.assertEqual(len(found), 6)
        self.assertTrue(all(row["where"] == "Gurugram" for row in found))

    def test_the_year_page_offers_the_drafts_to_send(self):
        program = self.satsang_on(self.noida, self.when)
        inviting.place(program.teacher_slots.get(role="conducting"), self.priya)
        page = self.client.get(reverse("plan_year"))
        self.assertEqual(page.context["draft_count"], 1)
        self.assertContains(page, reverse("year_pick", args=[self.priya.pk]))
        send = self.client.get(reverse("plan_send"))
        self.assertEqual(len(send.context["drafts"]), 1)


class MovingWindowTests(ProgressFixture):
    def test_the_window_can_start_in_any_month(self):
        self.on(self.priya, date(2027, 5, 10))  # after March: outside the financial year
        teachers = yearview.filter_teachers(models.Teacher.objects.all(), "ishangas")
        rows, months = yearview.build(teachers, models.Program.objects.all(), date(2026, 7, 1), TODAY)
        self.assertEqual((months[0].first, months[-1].first), (date(2026, 7, 1), date(2027, 6, 1)))
        priya = next(r for r in rows if r.teacher == self.priya)
        self.assertEqual(priya.cells[10].confirmed, 1)

    def test_the_arrows_move_three_months(self):
        self.client.force_login(self.staff_user)
        page = self.client.get(reverse("plan_year"), {"start": "2026-04", "who": "all"})
        self.assertEqual(page.context["months"][0].first, date(2026, 4, 1))
        self.assertIn("start=2026-07", page.context["later"])
        self.assertIn("start=2026-01", page.context["earlier"])
        self.assertIn("who=all", page.context["later"], "filters are kept")
        later = self.client.get(reverse("plan_year"), {"start": "2026-07"})
        self.assertEqual(later.context["months"][0].first, date(2026, 7, 1))

    def test_picking_a_financial_year_jumps_to_its_april(self):
        self.client.force_login(self.staff_user)
        page = self.client.get(reverse("plan_year"), {"start": "2026-07", "fy": "2025"})
        self.assertEqual(page.context["months"][0].first, date(2025, 4, 1))


class CentreViewTests(ProgressFixture):
    def grid(self, start=date(2026, 4, 1), today=TODAY):
        centres = models.Centre.objects.filter(pk__in=[self.noida.pk, self.gurugram.pk])
        return yearview.build_centres(centres, models.Program.objects.all(), start, today)

    def test_every_centre_has_a_row_and_programs_sit_in_their_month(self):
        program = self.satsang_on(self.noida, date(2026, 8, 9))
        rows, months = self.grid()
        self.assertEqual({r.name for r in rows}, {self.noida.name, self.gurugram.name})
        noida = next(r for r in rows if r.centre == self.noida)
        gurugram = next(r for r in rows if r.centre == self.gurugram)
        self.assertEqual(noida.cells[4].month, date(2026, 8, 1))
        self.assertEqual([t.program for t in noida.cells[4].tags], [program])
        self.assertEqual(gurugram.total, 0, "a quiet centre still shows")
        self.assertEqual(months[4].programs, 1)

    def test_a_tag_says_how_the_seats_stand(self):
        open_one = self.satsang_on(self.noida, date(2026, 9, 6))
        soon = self.satsang_on(self.gurugram, TODAY + timedelta(days=10))
        full = self.satsang_on(self.noida, date(2026, 10, 4))
        for slot in full.teacher_slots.filter(is_required=True):
            models.Assignment.objects.create(teacher_slot=slot, teacher=self.priya)
        tags = {t.program: t for r in self.grid()[0] for c in r.cells for t in c.tags}
        self.assertEqual(tags[open_one].state, "open")
        self.assertEqual(tags[soon].state, "short")
        self.assertEqual((tags[full].state, tags[full].filled), ("full", tags[full].needed))

    def test_the_page_lists_centres_and_opens_programs(self):
        program = self.satsang_on(self.noida, timezone.localdate() + timedelta(days=40))
        self.client.force_login(self.staff_user)
        page = self.client.get(reverse("plan_centres"))
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, reverse("program_detail", args=[program.pk]))
        self.assertContains(page, reverse("plan_year"))

    def test_a_centre_representative_cannot(self):
        self.client.force_login(self.rep_user)
        self.assertEqual(self.client.get(reverse("plan_centres")).status_code, 403)


class CentreViewActionTests(ProgressFixture):
    """Filling seats and adding programs from the Centre view's pop-ups."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        person = models.Person.objects.create(full_name="Ada Admin", email="ada@example.org")
        cls.admin_user = User.objects.create_user("ada", person.email, "pw")
        models.Login.objects.create(user=cls.admin_user, person=person, role=models.Login.Role.ADMIN)
        cls.sps_type = models.ProgramType.objects.create(
            category=cls.satsang.category, name="Shambhavi Practice Session", default_language=cls.hindi,
        )
        models.SlotTemplate.objects.create(
            program_type=cls.sps_type, role="conducting", required_training=cls.sps, sort_order=0
        )

    def ahead(self, days=40):
        return timezone.localdate() + timedelta(days=days)

    def test_drafted_seats_show_as_drafted_not_open(self):
        program = self.satsang_on(self.noida, self.ahead())
        for slot in program.teacher_slots.filter(is_required=True):
            inviting.place(slot, self.priya, ask_now=False)
        centres = models.Centre.objects.filter(pk=self.noida.pk)
        rows, _ = yearview.build_centres(
            centres, models.Program.objects.all(), timezone.localdate().replace(day=1), timezone.localdate()
        )
        tags = [t for c in rows[0].cells for t in c.tags]
        self.assertEqual(tags[0].state, "draft")

    def test_a_tag_opens_its_seats_and_each_seat_opens_the_seat_pop_up(self):
        program = self.satsang_on(self.noida, self.ahead())
        self.client.force_login(self.staff_user)
        page = self.client.get(reverse("plan_centres"))
        self.assertContains(page, reverse("program_pick", args=[program.pk]))
        self.assertNotContains(page, "cg-add", msg_prefix="a staffing login cannot add programs")
        pop = self.client.get(reverse("program_pick", args=[program.pk]))
        slot = program.teacher_slots.get(role="conducting")
        self.assertContains(pop, reverse("slot_pick", args=[slot.pk]) + "?from=program")
        seat = self.client.get(reverse("slot_pick", args=[slot.pk]), {"from": "program"})
        self.assertContains(seat, "All seats on this program")

    def test_staffing_cannot_add_from_the_centre_view(self):
        self.client.force_login(self.staff_user)
        url = reverse("centre_add", args=[self.noida.pk])
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_check_then_add_one_program_at_a_centre(self):
        day = self.ahead(50)
        self.satsang_on(self.noida, day)  # something already there that day
        self.client.force_login(self.admin_user)
        page = self.client.get(reverse("plan_centres"))
        self.assertContains(page, reverse("centre_add", args=[self.noida.pk]))
        url = reverse("centre_add", args=[self.noida.pk])
        form = {"month": f"{day:%Y-%m}", "program_type": self.sps_type.pk, "date": f"{day:%Y-%m-%d}"}
        check = self.client.get(url, form)
        self.assertContains(check, "Already at")
        self.assertContains(check, "Add it")
        self.assertEqual(models.Program.objects.filter(program_type=self.sps_type).count(), 0, "checking saves nothing")
        back = reverse("plan_centres") + "?start=2026-04"
        done = self.client.post(url, {**form, "next": back})
        self.assertRedirects(done, back, fetch_redirect_response=False)
        added = models.Program.objects.get(program_type=self.sps_type)
        self.assertEqual((added.centre, added.start_date), (self.noida, day))
        self.assertTrue(added.teacher_slots.exists(), "set up like any other program")

    def test_the_same_program_twice_is_not_added(self):
        day = self.ahead(50)
        self.satsang_on(self.noida, day)
        self.client.force_login(self.admin_user)
        url = reverse("centre_add", args=[self.noida.pk])
        form = {"month": f"{day:%Y-%m}", "program_type": self.satsang.pk, "date": f"{day:%Y-%m-%d}"}
        self.assertContains(self.client.get(url, form), "already there on that day")
        self.client.post(url, form)
        self.assertEqual(models.Program.objects.filter(program_type=self.satsang, centre=self.noida).count(), 1)

    def test_a_past_day_is_refused(self):
        self.client.force_login(self.admin_user)
        url = reverse("centre_add", args=[self.noida.pk])
        past = timezone.localdate() - timedelta(days=3)
        self.assertContains(self.client.get(url, {"program_type": self.satsang.pk, "date": f"{past:%Y-%m-%d}"}), "already passed")

    def test_the_plan_menu_opens_the_centre_view(self):
        self.client.force_login(self.staff_user)
        page = self.client.get(reverse("plan_centres"))
        self.assertContains(page, f'href="{reverse("plan_centres")}" class="active">Plan')


class WindowAcrossYearsTests(ProgressFixture):
    def test_an_april_window_has_one_target_column(self):
        months, _ = yearview.window(date(2026, 4, 1))
        years = yearview.target_years(months, TODAY)
        self.assertEqual([(y.label, y.is_current) for y in years], [("2026–27", True)])

    def test_a_slid_window_has_a_column_for_each_year_it_touches(self):
        months, _ = yearview.window(date(2025, 10, 1))
        last_year, this_year = yearview.target_years(months, TODAY)
        self.assertEqual((last_year.label, last_year.ref), ("2025–26", date(2026, 3, 31)))
        self.assertEqual((this_year.label, this_year.ref), ("2026–27", TODAY))
        ahead = yearview.target_years(yearview.window(date(2027, 1, 1))[0], TODAY)[1]
        self.assertEqual(ahead.ref, date(2027, 4, 1), "a year still ahead counts as of its first day")

    def test_last_years_column_counts_last_years_programs(self):
        self.on(self.priya, date(2026, 2, 10))  # FY 2025-26
        teachers = yearview.filter_teachers(models.Teacher.objects.filter(pk=self.priya.pk))
        rows, _ = yearview.build(teachers, models.Program.objects.all(), date(2025, 10, 1), TODAY)
        last_year, this_year = rows[0].years
        self.assertEqual((last_year.done, this_year.done), (1, 0))
        self.assertIs(rows[0].year, this_year, "sorting still uses this year")

    def test_the_totals_sit_under_the_month_row(self):
        self.client.force_login(self.staff_user)
        for name in ("plan_year", "plan_centres"):
            html = self.client.get(reverse(name)).content.decode()
            self.assertLess(html.index("Seats still empty"), html.index("</thead>"), name)

    def test_the_centre_view_can_show_one_region(self):
        other = models.Region.objects.exclude(pk=self.region.pk).first()
        far = models.Centre.objects.create(region=other, name="Faraway")
        person = models.Person.objects.create(full_name="Ada Admin", email="ada@example.org")
        admin = User.objects.create_user("ada", person.email, "pw")
        models.Login.objects.create(user=admin, person=person, role=models.Login.Role.ADMIN)
        self.client.force_login(admin)
        everyone = self.client.get(reverse("plan_centres"))
        self.assertContains(everyone, 'name="region"')
        names = {r.name for r in everyone.context["rows"]}
        self.assertTrue({"Noida", "Faraway"} <= names)
        mine = self.client.get(reverse("plan_centres"), {"region": self.region.pk})
        names = {r.name for r in mine.context["rows"]}
        self.assertIn("Noida", names)
        self.assertNotIn(far.name, names)
