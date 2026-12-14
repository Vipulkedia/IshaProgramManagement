"""The part-time plan (core/autoplan), against docs/part-time-ishanga/13-auto-scheduling-plan.md.

What is tested, in the plan's own order:

- **Dates** — 1st-Sunday satsangs and 3rd-Sunday practice corrections at the ticked
  centres; Ekadashi on the calendar's days in the Shrine hall; a month the region
  already scheduled by hand is left alone; a cancelled program is never made again.
- **Festivals** — read from both calendars, spelling aside; a date near one is flagged
  until moved or kept.
- **The picker** — hard rules (training, reach, days away, one thing a day, caps),
  the order of choice, support seats in rounds, Ekadashi's weekday rule, newly trained
  Ishangas supporting first; every placement a draft with a "why" line.
- **Sending** — the answer-by date is three weeks before; an automatic send holds
  back programs with a problem.
- **Answers** — reminders at 5 and 4 weeks; silence at 3 weeks is "at risk", never
  expired; a late Yes still counts; a No tells the coordinator with three names.
- **Centre changes** — a free seat, a swap the coordinator approves and the other
  person accepts, or a refusal at once.
- **Screens** — the coordinator's pages, Today's rows, the part-timer's pages.
"""

from datetime import date, timedelta
from unittest import mock

from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from core import inviting, models, notify, progress
from core.autoplan import alerts, answers, calendar, months, people, picker, rules, sending
from core.autoplan.months import add_months, first_of
from core.testing import regional_login


def sunday(month, nth):
    from core.scheduling import nth_weekday

    return nth_weekday(month.year, month.month, 6, nth)


@override_settings(
    TELEGRAM_BOT_TOKEN="",
    TELEGRAM_BOT_USERNAME="",
    TELEGRAM_WEBHOOK_SECRET="",
    SITE_BASE_URL="https://programs.example.org",
)
class PlanFixture(TestCase):
    """Delhi/UP with four centres, the three plan types, and a coordinator."""

    @classmethod
    def setUpTestData(cls):
        call_command("seed_reference", verbosity=0)
        people.forget_ranks()
        cls.region = models.Region.objects.get(name="Delhi/UP")
        cls.hindi = models.Language.objects.get(name="Hindi")
        cls.sps = models.Training.objects.get(code="SPS")
        cls.satsang_rung = models.Training.objects.get(code="SATSANG")
        make = lambda name: models.Centre.objects.create(region=cls.region, name=name)  # noqa: E731
        cls.gurugram, cls.dwarka, cls.south, cls.noida = (
            make("Gurugram"), make("Dwarka"), make("South Delhi"), make("Noida")
        )
        cls.gurugram.nearby.set([cls.dwarka, cls.south])
        cls.dwarka.nearby.set([cls.gurugram, cls.south])
        cls.south.nearby.set([cls.gurugram, cls.dwarka])
        cls.shrine = models.Venue.objects.create(centre=cls.south, name="SS Shrine")
        cls.aroopa = models.Venue.objects.create(centre=cls.south, name="SS Aroopa Hall")
        category = models.ProgramCategory.objects.get(code="SADHANA_SUPPORT")

        def program_type(name, conduct_training, support=True, **fields):
            found = models.ProgramType.objects.create(category=category, name=name, default_language=cls.hindi, **fields)
            models.SlotTemplate.objects.create(program_type=found, role="conducting", required_training=conduct_training, sort_order=0)
            if support:
                models.SlotTemplate.objects.create(
                    program_type=found, role="supporting", required_training=cls.sps, sort_order=1, is_required=False
                )
            return found

        cls.satsang = program_type("Monthly Satsang", cls.satsang_rung, setup_day_before=True, monitor_new_satsang=True)
        cls.pc = program_type("Shambhavi Practice Correction", cls.satsang_rung)
        cls.ekadashi = program_type("Ekadashi Sadhana", cls.sps, support=False)
        rules.put("pt-centres-satsang", f"{cls.gurugram.pk},{cls.dwarka.pk},{cls.south.pk}", region=cls.region)
        rules.put("pt-centres-pc", f"{cls.gurugram.pk}", region=cls.region)

        coordinator = models.Person.objects.create(full_name="Pooja Coordinator", email="pooja@example.org")
        cls.pt_user = User.objects.create_user("pooja", coordinator.email, "pw")
        cls.pt_login = regional_login(user=cls.pt_user, person=coordinator, role=models.Login.Role.PT_SCHEDULING)
        cls.coordinator = coordinator

    def setUp(self):
        self.today = timezone.localdate()
        self.month = add_months(first_of(self.today), 2)

    @classmethod
    def ishanga(cls, name, rung, home, experienced=True, **fields):
        person = models.Person.objects.create(full_name=name, email=f"{name.split()[0].lower()}@example.org")
        teacher = models.Teacher.objects.create(
            person=person, home_centre=home, serving_region=cls.region, experienced_override=experienced, **fields
        )
        teacher.languages.add(cls.hindi)
        models.TeacherTraining.objects.create(teacher=teacher, training=rung)
        return teacher

    def satsang_at(self, centre, day=None):
        day = day or sunday(self.month, 1)
        program = models.Program.objects.create(
            program_type=self.satsang, centre=centre, language=self.hindi, start_date=day, end_date=day
        )
        program.create_slots_from_template()
        return program

    def build(self):
        return sending.build(self.region, self.month, today=self.today)

    def drafts_for(self, teacher):
        return models.Invitation.objects.filter(teacher=teacher, status="draft")

    def conducting(self, program):
        return program.teacher_slots.get(role="conducting")


# ------------------------------------------------------------------------ calendars


ICS = """BEGIN:VCALENDAR
BEGIN:VEVENT
DTSTART;VALUE=DATE:20270322
DTEND;VALUE=DATE:20270323
UID:holi-2027
SUMMARY:Holi
END:VEVENT
BEGIN:VEVENT
DTSTART;VALUE=DATE:20271011
DTEND;VALUE=DATE:20271021
UID:navratri-2027
SUMMARY:Navaratri - Linga Bhairavi
END:VEVENT
BEGIN:VEVENT
DTSTART;VALUE=DATE:20270205
DTEND;VALUE=DATE:20270206
UID:shiv
SUMMARY:Shivaratri
BEGIN:VALARM
UID:alarm-uid
END:VALARM
END:VEVENT
BEGIN:VEVENT
DTSTART;VALUE=DATE:20270217
DTEND;VALUE=DATE:20270218
UID:ek
SUMMARY:Ekadashi
END:VEVENT
END:VCALENDAR
"""


class CalendarTests(PlanFixture):
    def test_reads_all_day_events_with_their_last_day(self):
        events = {name: (start, end) for _, name, start, end in calendar.parse(ICS)}
        self.assertEqual(events["Holi"], (date(2027, 3, 22), date(2027, 3, 22)))
        self.assertEqual(events["Navaratri - Linga Bhairavi"], (date(2027, 10, 11), date(2027, 10, 20)))
        uids = [uid for uid, *_ in calendar.parse(ICS)]
        self.assertIn("shiv", uids, "the event's own UID, not its alarm's")

    def test_festival_spelling_is_matched_but_lookalikes_are_not(self):
        self.assertTrue(calendar.matches("Holi", "Holi"))
        self.assertFalse(calendar.matches("Holiday in lieu", "Holi"))
        self.assertTrue(calendar.matches("Maha Shivarathri (20th year)", "Mahashivarathri"))
        self.assertFalse(calendar.matches("Shivaratri", "Mahashivaratri"), "the monthly Shivaratri is not Mahashivaratri")
        self.assertTrue(calendar.matches("First Day of Sharad Navratri", "Navratri"))

    def test_refresh_stores_ekadashi_and_keeps_the_last_copy_if_a_fetch_fails(self):
        calendar.refresh(date(2026, 12, 1), fetcher=lambda url: ICS, reader=lambda: ICS)
        self.assertEqual(calendar.ekadashi_days(date(2027, 2, 1), date(2027, 2, 28)), [date(2027, 2, 17)])

        def broken(*args):
            raise OSError("offline")

        done = calendar.refresh(date(2026, 12, 2), fetcher=broken, reader=broken)
        self.assertTrue(all(isinstance(v, str) for v in done.values()))
        self.assertEqual(calendar.ekadashi_days(date(2027, 2, 1), date(2027, 2, 28)), [date(2027, 2, 17)])

    def test_isha_comes_from_the_file_and_only_india_is_fetched(self):
        fetched = []
        file = ICS.replace("20270217", "20270216")
        calendar.refresh(date(2026, 12, 1), fetcher=lambda url: fetched.append(url) or ICS, reader=lambda: file)
        self.assertEqual(len(fetched), 1, "only India's holidays come from the web")
        self.assertEqual(calendar.ekadashi_days(date(2027, 2, 1), date(2027, 2, 28)), [date(2027, 2, 16)])

    def test_the_real_ekadashi_file_is_there_and_read(self):
        names = {name for _, name, *_ in calendar.parse(calendar.read_isha_file())}
        self.assertIn("Ekadashi", names)
        self.assertIn("Vaikuntha Ekadashi", names)

    def test_isha_calendar_leaves_out_the_monthly_temple_events(self):
        isha = models.CalendarDay.Source.ISHA
        self.assertTrue(calendar.is_skipped(isha, "Linga Snanam"))
        self.assertTrue(calendar.is_skipped(isha, "Purnima Offering"))
        self.assertFalse(calendar.is_skipped(isha, "Purnima Meditation"))
        self.assertFalse(calendar.is_skipped(isha, "Yearly Kalabhairava Shanti"), "whole names only")
        self.assertFalse(calendar.is_skipped(models.CalendarDay.Source.INDIA, "Linga Snanam"))


# ---------------------------------------------------------------------------- dates


class MonthTests(PlanFixture):
    def test_makes_satsangs_on_the_first_sunday_and_practice_correction_on_the_third(self):
        built = months.make_programs(self.region, self.month, self.today)
        satsangs = models.Program.objects.filter(program_type=self.satsang)
        self.assertEqual(
            sorted(p.centre.name for p in satsangs), ["Dwarka", "Gurugram", "South Delhi"]
        )
        self.assertTrue(all(p.start_date == sunday(self.month, 1) for p in satsangs))
        pc = models.Program.objects.get(program_type=self.pc)
        self.assertEqual((pc.centre, pc.start_date), (self.gurugram, sunday(self.month, 3)))
        self.assertEqual(len(built.created), 4)
        self.assertTrue(all(p.teacher_slots.exists() for p in built.created), "seats come from the type")

    def test_ekadashi_falls_on_the_calendar_days_in_the_shrine_hall(self):
        day = self.month + timedelta(days=9)
        models.CalendarDay.objects.create(source="isha", uid="e1", name="Ekadashi", start=day, end=day, is_ekadashi=True)
        months.make_programs(self.region, self.month, self.today)
        ekadashi = models.Program.objects.get(program_type=self.ekadashi)
        self.assertEqual((ekadashi.centre, ekadashi.venue, ekadashi.start_date), (self.south, self.shrine, day))

    def test_a_kind_the_region_scheduled_by_hand_is_left_alone(self):
        self.satsang_at(self.noida)
        months.make_programs(self.region, self.month, self.today)
        self.assertEqual(models.Program.objects.filter(program_type=self.satsang).count(), 1)
        self.assertEqual(models.PlanMonth.objects.get(month=self.month).hand_planned, "satsang")
        # The month had no Practice Correction at all, so those dates are made.
        self.assertTrue(models.Program.objects.filter(program_type=self.pc).exists())
        models.PlanMonth.objects.filter(month=self.month).update(built_at=timezone.now())
        months.make_programs(self.region, self.month, self.today)
        self.assertEqual(models.Program.objects.filter(program_type=self.satsang).count(), 1)

    def test_building_again_never_remakes_a_cancelled_program(self):
        months.make_programs(self.region, self.month, self.today)
        gone = models.Program.objects.get(program_type=self.satsang, centre=self.dwarka)
        gone.status = "cancelled"
        gone.save()
        models.PlanMonth.objects.filter(month=self.month).update(built_at=timezone.now())
        months.make_programs(self.region, self.month, self.today)
        self.assertEqual(models.Program.objects.filter(program_type=self.satsang, centre=self.dwarka).count(), 1)

    def test_a_date_near_a_blocking_festival_is_flagged_until_kept(self):
        program = self.satsang_at(self.gurugram)
        setup_day = program.start_date - timedelta(days=1)
        models.CalendarDay.objects.create(source="india", uid="h", name="Holi", start=setup_day, end=setup_day)
        flags = months.festival_flags(program)
        self.assertEqual(len(flags), 1)
        self.assertIn("setup day", flags[0])
        self.assertEqual(months.flagged([program]), [program])
        models.PlanSeen.objects.create(key=months.festival_key(program))
        self.assertEqual(months.flagged([program]), [])


# --------------------------------------------------------------------------- picker


class PickerTests(PlanFixture):
    def test_conducting_goes_to_a_satsang_ishanga_within_reach_as_a_draft_with_a_reason(self):
        asha = self.ishanga("Asha Gupta", self.satsang_rung, self.gurugram)
        self.ishanga("Neel Far", self.satsang_rung, self.noida)  # Noida is not near Gurugram
        program = self.satsang_at(self.gurugram)
        picker.fill_month(self.region, self.month, self.today)
        invitation = self.conducting(program).invitations.get()
        self.assertEqual(invitation.teacher, asha)
        self.assertTrue(invitation.is_draft and invitation.auto_planned)
        self.assertTrue(invitation.why)
        self.assertFalse(models.Notification.objects.exists(), "nobody hears anything before Send")

    def test_an_sps_ishanga_never_conducts_a_satsang_and_away_days_are_respected(self):
        self.ishanga("Sid Sps", self.sps, self.gurugram)
        away = self.ishanga("Avni Away", self.satsang_rung, self.gurugram)
        program = self.satsang_at(self.gurugram)
        models.BlackoutDate.objects.create(teacher=away, start_date=program.start_date, end_date=program.start_date)
        filled = picker.fill_month(self.region, self.month, self.today)
        self.assertFalse(self.conducting(program).invitations.exists())
        self.assertEqual(len(filled.short), 1)
        self.assertIn("nobody free", filled.short[0][2])

    def test_somebody_who_said_they_cant_do_it_is_never_planned_for_it(self):
        away = self.ishanga("Avni Away", self.satsang_rung, self.gurugram)
        program = self.satsang_at(self.gurugram)
        models.ProgramOptOut.objects.create(teacher=away, program=program, reason="Exams")
        picker.fill_month(self.region, self.month, self.today)
        self.assertFalse(self.conducting(program).invitations.exists())

    def test_the_setup_day_counts_as_away_for_a_satsang_ishanga(self):
        away = self.ishanga("Avni Away", self.satsang_rung, self.gurugram)
        program = self.satsang_at(self.gurugram)
        setup = program.start_date - timedelta(days=1)
        models.BlackoutDate.objects.create(teacher=away, start_date=setup, end_date=setup)
        picker.fill_month(self.region, self.month, self.today)
        self.assertFalse(self.conducting(program).invitations.exists())

    def test_one_program_a_day_is_never_broken(self):
        asha = self.ishanga("Asha Gupta", self.satsang_rung, self.gurugram)
        self.satsang_at(self.gurugram)
        self.satsang_at(self.dwarka)
        picker.fill_month(self.region, self.month, self.today)
        conducting = self.drafts_for(asha).filter(teacher_slot__role="conducting")
        self.assertEqual(conducting.count(), 1, "one program a day, even for a must-have seat")

    def test_one_conducting_a_month_while_somebody_else_is_free(self):
        asha = self.ishanga("Asha Gupta", self.satsang_rung, self.gurugram)
        bina = self.ishanga("Bina Rao", self.satsang_rung, self.gurugram)
        self.satsang_at(self.gurugram, sunday(self.month, 1))
        self.satsang_at(self.gurugram, sunday(self.month, 2))
        picker.fill_month(self.region, self.month, self.today)
        for person in (asha, bina):
            self.assertEqual(self.drafts_for(person).filter(teacher_slot__role="conducting").count(), 1)

    def test_a_must_have_seat_goes_over_the_cap_when_nobody_else_is_free(self):
        asha = self.ishanga("Asha Gupta", self.satsang_rung, self.gurugram)
        self.satsang_at(self.gurugram, sunday(self.month, 1))
        self.satsang_at(self.gurugram, sunday(self.month, 2))
        filled = picker.fill_month(self.region, self.month, self.today)
        conducting = self.drafts_for(asha).filter(teacher_slot__role="conducting")
        self.assertEqual(conducting.count(), 2, "rather over her limit than no satsang")
        self.assertEqual(sum(picker.OVER in i.why for i in conducting), 1)
        self.assertEqual(len(filled.notes), 1)
        self.assertIn("Asha Gupta", filled.notes[0])
        self.assertFalse(filled.short)

    def test_not_at_the_same_centre_two_months_running(self):
        asha = self.ishanga("Asha Gupta", self.satsang_rung, self.gurugram)
        bina = self.ishanga("Bina Rao", self.satsang_rung, self.gurugram)
        before = self.satsang_at(self.gurugram, sunday(add_months(self.month, -1), 1))
        inviting.place(self.conducting(before), asha)
        program = self.satsang_at(self.gurugram)
        picker.fill_month(self.region, self.month, self.today)
        self.assertEqual(self.conducting(program).invitations.get().teacher, bina)

    def test_the_same_centre_two_months_running_is_a_wish_not_a_rule(self):
        asha = self.ishanga("Asha Gupta", self.satsang_rung, self.gurugram)
        before = self.satsang_at(self.gurugram, sunday(add_months(self.month, -1), 1))
        inviting.place(self.conducting(before), asha)
        program = self.satsang_at(self.gurugram)
        filled = picker.fill_month(self.region, self.month, self.today)
        self.assertEqual(self.conducting(program).invitations.get().teacher, asha, "nobody else can, so Asha again")
        self.assertEqual(filled.short, [])

    def home_share_setup(self):
        """Asha lives in Gurugram, Bina in Dwarka. Each last conducted at their own home
        two months ago, so rotation alone would send each to the other's centre."""
        asha = self.ishanga("Asha Gupta", self.satsang_rung, self.gurugram)
        bina = self.ishanga("Bina Rao", self.satsang_rung, self.dwarka)
        back = sunday(add_months(self.month, -2), 1)
        inviting.place(self.conducting(self.satsang_at(self.gurugram, back)), asha)
        inviting.place(self.conducting(self.satsang_at(self.dwarka, back)), bina)
        return asha, bina, self.satsang_at(self.gurugram), self.satsang_at(self.dwarka)

    def test_a_fair_share_of_satsangs_at_the_home_centre_comes_first(self):
        asha, bina, gurugram, dwarka = self.home_share_setup()
        picker.fill_month(self.region, self.month, self.today)
        mine = self.conducting(gurugram).invitations.get()
        self.assertEqual(mine.teacher, asha)
        self.assertEqual(self.conducting(dwarka).invitations.get().teacher, bina)
        self.assertIn("home centre", mine.why)

    def test_the_home_share_can_be_switched_off(self):
        asha, bina, gurugram, dwarka = self.home_share_setup()
        rules.put("pt-home-fair-share", "False", region=self.region)
        picker.fill_month(self.region, self.month, self.today)
        self.assertEqual(self.conducting(gurugram).invitations.get().teacher, bina, "rotation alone")
        self.assertEqual(self.conducting(dwarka).invitations.get().teacher, asha)

    def test_the_home_share_is_the_centres_satsangs_shared_among_those_who_live_there(self):
        for n in range(4):
            self.ishanga(f"Home{n} Person", self.satsang_rung, self.gurugram)
        self.ishanga("Sid Sps", self.sps, self.gurugram)  # cannot conduct, so not counted
        found = people.profiles(self.region, self.month, self.today)
        people.set_home_shares(self.region, self.month, found)
        shares = {p.name: p.home_share for p in found.values()}
        self.assertEqual(shares["Home0 Person"], 3, "12 satsangs a year, 4 Satsang Ishangas")
        self.assertEqual(shares["Sid Sps"], 0)

    def test_a_lone_ishangas_home_share_is_at_most_half_the_centres_satsangs(self):
        self.ishanga("Lone Person", self.satsang_rung, self.dwarka)
        found = people.profiles(self.region, self.month, self.today)
        people.set_home_shares(self.region, self.month, found)
        self.assertEqual(next(iter(found.values())).home_share, 6, "half of 12, not all 12")

    def test_the_one_due_to_conduct_comes_before_one_who_conducted_recently(self):
        recent = self.ishanga("Aarav Recent", self.satsang_rung, self.dwarka)
        due = self.ishanga("Zoya Due", self.satsang_rung, self.dwarka)
        last_month = self.satsang_at(self.dwarka, sunday(add_months(self.month, -1), 1))
        inviting.place(self.conducting(last_month), recent)
        three_back = self.satsang_at(self.south, sunday(add_months(self.month, -3), 1))
        inviting.place(self.conducting(three_back), due)
        program = self.satsang_at(self.gurugram)
        picker.fill_month(self.region, self.month, self.today)
        invitation = self.conducting(program).invitations.get()
        self.assertEqual(invitation.teacher, due)
        self.assertIn("due to conduct", invitation.why)

    def test_support_seats_go_in_turn_up_to_three_sps_first(self):
        for centre in (self.gurugram, self.dwarka):
            self.ishanga(f"Lead {centre.name}", self.satsang_rung, centre)
            self.satsang_at(centre)
        spses = [self.ishanga(f"Sps{n} Person", self.sps, self.gurugram) for n in range(5)]
        picker.fill_month(self.region, self.month, self.today)
        counts = sorted(
            models.Invitation.objects.filter(teacher_slot__role="supporting", status="draft", teacher_slot__program=p).count()
            for p in models.Program.objects.filter(program_type=self.satsang)
        )
        self.assertEqual(counts, [2, 3], "five SPS, one seat at a time in turn, up to three")
        placed = set(models.Invitation.objects.filter(teacher_slot__role="supporting").values_list("teacher_id", flat=True))
        self.assertEqual(placed, {t.pk for t in spses})
        self.assertFalse(
            models.TeacherSlot.objects.filter(role="supporting", is_required=True).exists(),
            "support seats the plan adds are nice to have — never what makes a program short",
        )

    def test_idle_sps_fill_up_to_seven_but_nobody_gets_a_second_duty_for_it(self):
        self.ishanga("Lead One", self.satsang_rung, self.gurugram)
        self.satsang_at(self.gurugram)
        for n in range(9):
            self.ishanga(f"Sps{n} Person", self.sps, self.gurugram)
        picker.fill_month(self.region, self.month, self.today)
        program = models.Program.objects.get(program_type=self.satsang)
        held = [s for s in program.teacher_slots.filter(role="supporting") if picker.held(s)]
        self.assertEqual(len(held), 7)

    def test_ekadashi_on_a_weekday_goes_to_somebody_free_on_weekdays(self):
        weekday = next(self.month + timedelta(days=n) for n in range(7) if (self.month + timedelta(days=n)).weekday() == 2)
        models.CalendarDay.objects.create(source="isha", uid="e", name="Ekadashi", start=weekday, end=weekday, is_ekadashi=True)
        self.ishanga("Aditi Office", self.satsang_rung, self.south)
        free = self.ishanga("Zubin Free", self.satsang_rung, self.south, free_on_weekdays=True)
        self.ishanga("Sps Notchosen", self.sps, self.south, free_on_weekdays=True)
        rules.put("pt-centres-satsang", "", region=self.region)
        rules.put("pt-centres-pc", "", region=self.region)
        self.build()
        ekadashi = models.Program.objects.get(program_type=self.ekadashi)
        self.assertEqual(self.conducting(ekadashi).invitations.get().teacher, free)

    def test_ekadashi_goes_to_a_satsang_ishanga_before_anyone_higher(self):
        weekday = next(self.month + timedelta(days=n) for n in range(7) if (self.month + timedelta(days=n)).weekday() == 2)
        models.CalendarDay.objects.create(source="isha", uid="e", name="Ekadashi", start=weekday, end=weekday, is_ekadashi=True)
        self.ishanga("Ira Higher", models.Training.objects.get(code="IEC"), self.south, free_on_weekdays=True)
        satsang = self.ishanga("Sam Satsang", self.satsang_rung, self.south)
        rules.put("pt-centres-satsang", "", region=self.region)
        rules.put("pt-centres-pc", "", region=self.region)
        self.build()
        ekadashi = models.Program.objects.get(program_type=self.ekadashi)
        self.assertEqual(self.conducting(ekadashi).invitations.get().teacher, satsang)

    def test_an_sps_ishanga_does_ekadashi_only_when_chosen(self):
        weekday = next(self.month + timedelta(days=n) for n in range(7) if (self.month + timedelta(days=n)).weekday() == 2)
        models.CalendarDay.objects.create(source="isha", uid="e", name="Ekadashi", start=weekday, end=weekday, is_ekadashi=True)
        self.ishanga("Sps Notchosen", self.sps, self.south)
        chosen = self.ishanga("Sps Chosen", self.sps, self.south, can_do_ekadashi=True)
        rules.put("pt-centres-satsang", "", region=self.region)
        rules.put("pt-centres-pc", "", region=self.region)
        self.build()
        ekadashi = models.Program.objects.get(program_type=self.ekadashi)
        self.assertEqual(self.conducting(ekadashi).invitations.get().teacher, chosen)

    def test_a_newly_trained_satsang_ishanga_supports_first_and_never_conducts_yet(self):
        new = self.ishanga("Nisha New", self.satsang_rung, self.gurugram, experienced=False)
        self.ishanga("Sps Person", self.sps, self.gurugram)
        program = self.satsang_at(self.gurugram)
        picker.fill_month(self.region, self.month, self.today)
        self.assertFalse(self.conducting(program).invitations.filter(teacher=new).exists())
        support = models.Invitation.objects.get(teacher=new)
        self.assertEqual(support.teacher_slot.role, "supporting")
        self.assertIn("newly trained", support.why)

    def test_a_ready_newly_trained_ishanga_conducts_first_with_a_monitor(self):
        new = self.ishanga("Nisha New", self.satsang_rung, self.gurugram, experienced=False)
        senior = self.ishanga("Aarav Senior", self.satsang_rung, self.gurugram)
        for n in range(1, 4):
            past = self.satsang_at(self.dwarka, sunday(add_months(first_of(self.today), -n), 1))
            invitation = inviting.place(past.teacher_slots.get(role="supporting"), new)
            inviting.send(invitation)
            invitation.refresh_from_db()
            invitation.accept()
        new.ready_to_conduct_at = timezone.now()
        new.save()
        program = self.satsang_at(self.gurugram)
        picker.fill_month(self.region, self.month, self.today)
        self.assertEqual(self.conducting(program).invitations.get().teacher, new)
        monitor = program.teacher_slots.get(role="monitoring", is_required=True)
        self.assertEqual(monitor.invitations.get().teacher, senior)

    def test_building_again_only_fills_gaps(self):
        self.ishanga("Asha Gupta", self.satsang_rung, self.gurugram)
        self.build()
        before = set(models.Invitation.objects.values_list("pk", flat=True))
        self.ishanga("Bina Rao", self.satsang_rung, self.dwarka)
        self.build()
        after = set(models.Invitation.objects.values_list("pk", flat=True))
        self.assertTrue(before <= after, "nobody already placed is moved")


# --------------------------------------------------------------------- sending, answers


class SendingTests(PlanFixture):
    def setUp(self):
        super().setUp()
        self.asha = self.ishanga("Asha Gupta", self.satsang_rung, self.gurugram)
        self.program = self.satsang_at(self.gurugram)
        picker.fill_month(self.region, self.month, self.today)
        self.invitation = self.conducting(self.program).invitations.get()

    def test_sending_asks_everyone_with_three_weeks_to_answer(self):
        sent, held = sending.send_month(self.region, self.month)
        self.assertEqual(sent, [self.invitation])
        self.invitation.refresh_from_db()
        self.assertEqual(self.invitation.status, "pending")
        answer_by = timezone.localdate(self.invitation.deadline_at)
        self.assertEqual(answer_by, self.program.start_date - timedelta(weeks=3))
        self.assertTrue(models.Notification.objects.filter(kind="invitation", person=self.asha.person).exists())

    def test_the_daily_run_does_nothing_while_planning_is_off(self):
        with mock.patch.object(calendar, "refresh_if_stale") as refresh:
            done = alerts.run(self.today)
        refresh.assert_not_called()
        self.assertEqual(done["months built"], 0)

    def test_the_daily_run_builds_the_months_ahead_and_tells_the_coordinator(self):
        rules.put("pt-planning-on", "1", region=self.region)
        with mock.patch.object(calendar, "refresh_if_stale") as refresh:
            done = alerts.run(self.today)
        refresh.assert_called_once()
        self.assertEqual(done["months built"], rules.get("pt-months-ahead", self.region))
        self.assertEqual(done["months sent"], 0)
        self.assertTrue(models.Notification.objects.filter(kind="pt_coordinator").exists())
        self.invitation.refresh_from_db()
        self.assertEqual(self.invitation.status, "draft")  # nobody told until Send
        with mock.patch.object(calendar, "refresh_if_stale"):
            self.assertEqual(alerts.run(self.today)["months built"], 0)  # once only

    def test_an_automatic_send_holds_back_a_program_with_a_problem(self):
        short = self.satsang_at(self.dwarka, sunday(self.month, 1))  # nobody left for it
        sent, held = sending.send_month(self.region, self.month, hold_problems=True)
        self.assertIn(short, held)
        self.assertEqual(sent, [self.invitation])

    def test_reminders_at_five_and_four_weeks_then_at_risk_never_expired(self):
        sending.send_month(self.region, self.month)
        self.invitation.refresh_from_db()
        start = self.program.start_date
        five = timezone.make_aware(timezone.datetime.combine(start - timedelta(weeks=5), timezone.datetime.min.time())) + timedelta(hours=9)
        models.Invitation.objects.filter(pk=self.invitation.pk).update(sent_at=five - timedelta(days=20))
        self.assertEqual(alerts.queue_reminders(five), 1)
        notify.expire_invitations(now=self.invitation.deadline_at + timedelta(hours=1))
        self.invitation.refresh_from_db()
        self.assertEqual(self.invitation.status, "pending", "the clock never closes a planned request")
        self.assertEqual(alerts.mark_at_risk(self.invitation.deadline_at + timedelta(hours=1)), 1)
        self.invitation.refresh_from_db()
        self.assertIsNotNone(self.invitation.at_risk_at)
        self.assertTrue(models.Notification.objects.filter(kind="pt_at_risk", person=self.coordinator).exists())

    def test_a_late_yes_still_counts(self):
        sending.send_month(self.region, self.month)
        self.invitation.refresh_from_db()
        models.Invitation.objects.filter(pk=self.invitation.pk).update(deadline_at=timezone.now() - timedelta(days=1))
        self.invitation.refresh_from_db()
        applied, _ = inviting.record_response(self.invitation, True, "portal")
        self.assertTrue(applied)
        self.assertTrue(self.conducting(self.program).assignments.filter(teacher=self.asha).exists())

    def test_a_no_tells_the_coordinator_at_once_with_replacements(self):
        self.ishanga("Bina Rao", self.satsang_rung, self.dwarka)
        sending.send_month(self.region, self.month)
        self.invitation.refresh_from_db()
        inviting.record_response(self.invitation, False, "email", reason="Travelling")
        alert = models.Notification.objects.get(kind="pt_said_no", person=self.coordinator)
        self.assertIn("Bina Rao", alert.body)
        self.assertIn("Travelling", alert.body)
        self.assertFalse(models.Notification.objects.filter(kind="proposal").exists())
        rows = models.Invitation.objects.filter(status="declined")
        from core.autoplan import today

        self.assertEqual([i.pk for i in today.said_no(models.Program.objects.all())], [self.invitation.pk])
        self.assertTrue(rows.exists())


class CentreChangeTests(PlanFixture):
    def sent(self, slot, teacher):
        invitation = inviting.place(slot, teacher)
        invitation.auto_planned = True
        invitation.save()
        inviting.send(invitation)
        invitation.refresh_from_db()
        return invitation

    def test_a_supporter_moves_to_a_free_seat_at_once(self):
        sid = self.ishanga("Sid Sps", self.sps, self.gurugram)
        here, there = self.satsang_at(self.gurugram), self.satsang_at(self.dwarka)
        invitation = self.sent(here.teacher_slots.get(role="supporting"), sid)
        request = answers.request_centre_change(invitation, self.dwarka, "closer to work")
        self.assertEqual(request.status, "moved")
        self.assertTrue(there.teacher_slots.get(role="supporting").assignments.filter(teacher=sid, withdrawn_at__isnull=True).exists())
        invitation.refresh_from_db()
        self.assertEqual(invitation.status, "withdrawn")

    def test_a_conductor_swaps_once_the_coordinator_approves_and_the_other_agrees(self):
        asha = self.ishanga("Asha Gupta", self.satsang_rung, self.gurugram)
        bina = self.ishanga("Bina Rao", self.satsang_rung, self.dwarka)
        here, there = self.satsang_at(self.gurugram), self.satsang_at(self.dwarka)
        mine = self.sent(self.conducting(here), bina)  # Bina is at Gurugram, wants Dwarka (home)
        theirs = self.sent(self.conducting(there), asha)
        theirs_answer, _ = inviting.record_response(theirs, True, "email")
        request = answers.request_centre_change(mine, self.dwarka)
        self.assertEqual(request.status, "swap_proposed")
        self.assertEqual(request.swap_with, theirs)
        answers.approve_swap(request)
        self.assertTrue(models.Notification.objects.filter(kind="pt_swap_ask", person=asha.person).exists())
        answers.answer_swap(request, True)
        self.assertTrue(self.conducting(there).assignments.filter(teacher=bina, withdrawn_at__isnull=True).exists())
        self.assertTrue(self.conducting(here).assignments.filter(teacher=asha, withdrawn_at__isnull=True).exists())

    def test_with_no_seat_and_no_swap_it_says_no_at_once_and_remembers(self):
        asha = self.ishanga("Asha Gupta", self.satsang_rung, self.gurugram)
        here = self.satsang_at(self.gurugram)
        self.satsang_at(self.noida)  # nobody there to swap with
        invitation = self.sent(self.conducting(here), asha)
        request = answers.request_centre_change(invitation, self.noida)
        self.assertEqual(request.status, "refused")
        self.assertIn("still on Gurugram", request.answer)
        profile = people.profiles(self.region, self.month, self.today)[asha.pk]
        self.assertTrue(profile.refused_home)

    def test_inside_three_weeks_only_the_coordinator_changes_people(self):
        asha = self.ishanga("Asha Gupta", self.satsang_rung, self.gurugram)
        soon = self.today + timedelta(days=10)
        here = self.satsang_at(self.gurugram, soon)
        self.satsang_at(self.dwarka, soon)
        invitation = self.sent(self.conducting(here), asha)
        with self.assertRaises(ValueError):
            answers.request_centre_change(invitation, self.dwarka)


# --------------------------------------------------------------------------- counting


class CountingTests(PlanFixture):
    def test_step7_proctoring_counts_towards_the_yearly_goal_when_its_template_says_so(self):
        ieo = models.ProgramType.objects.create(category=models.ProgramCategory.objects.get(code="IE"), name="IEO")
        models.SupportJobTemplate.objects.create(program_type=ieo, kind="step7_proctoring", counts_towards="in_person")
        models.SupportJobTemplate.objects.create(program_type=ieo, kind="whatsapp_group", counts_towards="online")
        day = self.today + timedelta(days=30)
        program = models.Program.objects.create(program_type=ieo, centre=self.gurugram, start_date=day, end_date=day)
        proctor = models.SupportJob.objects.create(program=program, kind="step7_proctoring", start_date=day, end_date=day)
        group = models.SupportJob.objects.create(program=program, kind="whatsapp_group", start_date=day, end_date=day + timedelta(days=40))
        seat = models.TeacherSlot.objects.create(program=program, role="supporting", support_job=proctor)
        other = models.TeacherSlot.objects.create(program=program, role="supporting", support_job=group)
        self.assertEqual(progress.seat_counts(seat)[0], "in_person")
        self.assertEqual(progress.seat_counts(other)[0], "online")


# ---------------------------------------------------------------------------- screens


class ScreenTests(PlanFixture):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.pt_user)

    def test_the_coordinator_builds_looks_over_and_sends_a_month(self):
        asha = self.ishanga("Asha Gupta", self.satsang_rung, self.gurugram)
        self.assertEqual(self.client.get(reverse("pt_plan")).status_code, 200)
        response = self.client.post(reverse("pt_build"), {"region": self.region.pk, "month": f"{self.month:%Y-%m}"})
        self.assertEqual(response.status_code, 302)
        page = self.client.get(reverse("pt_month", args=[f"{self.month:%Y-%m}"]), {"region": self.region.pk})
        self.assertContains(page, "Asha Gupta")
        self.assertContains(page, "draft — not told yet")
        self.client.post(reverse("pt_send"), {"region": self.region.pk, "month": f"{self.month:%Y-%m}"})
        self.assertTrue(models.Invitation.objects.filter(teacher=asha, status="pending").exists())

    def test_the_rules_page_saves_a_regions_own_value_and_resets_it(self):
        page = self.client.get(reverse("pt_rules"), {"region": self.region.pk})
        self.assertContains(page, "Conducting a month, at most")
        data = {}
        for rule in rules.RULES:
            if rule.key in rules.SHARED_ONLY:
                continue
            value = rules.get(rule.key, self.region)
            if rule.kind == "bool":
                if value:
                    data[rule.key] = "on"
            else:
                data[rule.key] = str(value)
        data["pt-max-duties-month"] = "3"
        data["region"] = self.region.pk
        for centre in rules.centres_for("satsang", self.region):
            data.setdefault("centres-satsang", []).append(centre.pk)
        data["centres-pc"] = [self.gurugram.pk]
        data["centres-ekadashi"] = [self.south.pk]
        response = self.client.post(reverse("pt_rules") + f"?region={self.region.pk}", data)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(rules.get("pt-max-duties-month", self.region), 3)
        self.assertTrue(models.SettingChange.objects.filter(key="pt-max-duties-month").exists())
        self.client.post(reverse("pt_rules") + f"?region={self.region.pk}", {"reset": "pt-max-duties-month", "region": self.region.pk})
        self.assertEqual(rules.get("pt-max-duties-month", self.region), 2)

    def test_today_shows_a_no_with_one_tap_asks_and_the_menu_counts_it(self):
        asha = self.ishanga("Asha Gupta", self.satsang_rung, self.gurugram)
        program = self.satsang_at(self.gurugram)
        picker.fill_month(self.region, self.month, self.today)
        sending.send_month(self.region, self.month)
        # Bina joins after the plan went out, so she is free that day.
        self.ishanga("Bina Rao", self.satsang_rung, self.dwarka)
        invitation = self.conducting(program).invitations.get(teacher=asha)
        inviting.record_response(invitation, False, "email", reason="Unwell")
        page = self.client.get(reverse("staffing"))
        self.assertContains(page, "Said no")
        self.assertContains(page, "Ask Bina Rao")
        self.assertContains(page, '<span class="badge"', html=False)

    def test_the_part_timer_asks_for_a_centre_change_without_signing_in(self):
        self.client.logout()
        sid = self.ishanga("Sid Sps", self.sps, self.gurugram)
        here = self.satsang_at(self.gurugram)
        self.satsang_at(self.dwarka)
        invitation = inviting.place(here.teacher_slots.get(role="supporting"), sid)
        invitation.auto_planned = True
        invitation.save()
        inviting.send(invitation)
        page = self.client.get(reverse("centre_change", args=[invitation.token]))
        self.assertContains(page, "The plan already balances everyone")
        response = self.client.post(reverse("centre_change", args=[invitation.token]), {"centre": self.dwarka.pk})
        self.assertContains(response, "Done: there was a free seat at Dwarka")

    def test_cancelling_a_kind_for_a_month_sticks_when_built_again(self):
        sending.build(self.region, self.month, today=self.today)
        made = models.Program.objects.filter(program_type=self.pc).count()
        self.assertGreater(made, 0)
        page = self.client.get(reverse("pt_month", args=[f"{self.month:%Y-%m}"]) + f"?region={self.region.pk}")
        self.assertContains(page, "Cancel all Practice Correction")
        self.client.post(reverse("pt_cancel"), {"region": self.region.pk, "month": f"{self.month:%Y-%m}", "kind": "pc"})
        self.assertEqual(models.Program.objects.filter(program_type=self.pc, status="cancelled").count(), made)
        self.assertTrue(models.Program.objects.filter(program_type=self.satsang).exclude(status="cancelled").exists())
        sending.build(self.region, self.month, today=self.today)
        self.assertEqual(models.Program.objects.filter(program_type=self.pc).exclude(status="cancelled").count(), 0)

    def test_a_staffing_coordinator_does_not_see_the_part_time_plan(self):
        person = models.Person.objects.create(full_name="Sam Staff", email="sam@example.org")
        user = User.objects.create_user("sam", person.email, "pw")
        regional_login(user=user, person=person, role=models.Login.Role.STAFFING)
        self.client.force_login(user)
        self.assertEqual(self.client.get(reverse("pt_plan")).status_code, 403)

    def test_the_pt_coordinator_sees_only_the_plan_types(self):
        other_type = models.ProgramType.objects.create(
            category=models.ProgramCategory.objects.get(code="IE"), name="IEC"
        )
        other = models.Program.objects.create(program_type=other_type, centre=self.gurugram, start_date=self.month, end_date=self.month)
        mine = self.satsang_at(self.gurugram)
        from core import access

        seen = set(access.programs_for(self.pt_user).values_list("pk", flat=True))
        self.assertIn(mine.pk, seen)
        self.assertNotIn(other.pk, seen)
