"""Batch 4 of the October 2026 review: the centre representative's screen, default
session timings, venue reminders, and re-confirming teachers when dates move.
"""

from datetime import time, timedelta

from django.contrib.auth.models import User
from django.urls import reverse
from django.utils import timezone

from core import editing, models, notify, telegram_bot
from core.tests_notifications import ChannelFixture
from core.testing import regional_login


class CentreFixture(ChannelFixture):
    """ChannelFixture's Dwarka program, plus a centre representative for Dwarka."""

    def setUp(self):
        self.rep_person = models.Person.objects.create(
            full_name="Ravi Rep", email="ravi@example.org"
        )
        models.CentreCoordinator.objects.create(person=self.rep_person, centre=self.centre)
        user = User.objects.create_user("ravi", self.rep_person.email, "pw")
        self.rep = models.Login.objects.create(
            user=user, person=self.rep_person, role=models.Login.Role.CENTRE_REP
        )

    def post_details(self, **changes):
        data = {
            "language": self.hindi.pk,
            "start_date": self.program.start_date.isoformat(),
            "end_date": self.program.end_date.isoformat(),
        }
        data.update(changes)
        return self.client.post(reverse("program_local", args=[self.program.pk]), data)


class CentreScreenTests(CentreFixture):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.rep.user)

    def test_the_representative_opens_their_own_centres_program(self):
        response = self.client.get(reverse("program_local", args=[self.program.pk]))
        self.assertEqual(response.status_code, 200)

    def test_another_centres_program_does_not_exist_for_them(self):
        elsewhere = models.Centre.objects.create(region=self.region, name="Kanpur")
        other = models.Program.objects.create(
            program_type=self.program_type, centre=elsewhere,
            start_date=self.program.start_date, end_date=self.program.end_date,
        )
        response = self.client.get(reverse("program_local", args=[other.pk]))
        self.assertEqual(response.status_code, 404)

    def test_a_staffing_coordinator_cannot_change_local_details(self):
        person = models.Person.objects.create(full_name="Sita", email="s@example.org")
        user = User.objects.create_user("sita", person.email, "pw")
        regional_login(user=user, person=person, role=models.Login.Role.STAFFING)
        self.client.force_login(user)
        response = self.client.get(reverse("program_local", args=[self.program.pk]))
        self.assertEqual(response.status_code, 403)

    def test_a_new_hall_is_added_to_the_centre_and_confirms_the_venue(self):
        response = self.post_details(
            new_venue_name="Community Hall",
            venue_address="Sector 6, Dwarka",
            venue_maps_url="https://maps.app.goo.gl/abc",
            venue_capacity="80",
        )
        self.assertRedirects(response, reverse("program_detail", args=[self.program.pk]))
        self.program.refresh_from_db()
        hall = self.program.venue
        self.assertEqual((hall.name, hall.centre), ("Community Hall", self.centre))
        self.assertEqual((hall.address, hall.maps_url, hall.hall_capacity),
                         ("Sector 6, Dwarka", "https://maps.app.goo.gl/abc", 80))
        self.assertEqual(self.program.status, models.Program.Status.VENUE_CONFIRMED)

    def test_a_blank_field_never_wipes_what_the_hall_already_has(self):
        hall = models.Venue.objects.create(centre=self.centre, name="Hall", address="Old Road")
        self.post_details(venue=hall.pk, venue_address="")
        hall.refresh_from_db()
        self.assertEqual(hall.address, "Old Road")

    def test_coordinators_become_people_matched_on_their_number(self):
        self.post_details(
            coordinator_1_name="Meera", coordinator_1_phone="98765 43210",
            coordinator_2_name="Kunal", coordinator_2_phone="+91-99999-11111",
            enrolment_meeting_date=(timezone.localdate() + timedelta(days=5)).isoformat(),
            support_email="dwarka@example.org",
        )
        names = set(self.program.coordinators.values_list("person__full_name", flat=True))
        self.assertEqual(names, {"Meera", "Kunal"})
        meera = models.Person.objects.get(full_name="Meera")
        self.assertEqual(meera.whatsapp_number, "+919876543210")

        self.post_details(coordinator_1_name="Meera S.", coordinator_1_phone="+919876543210")
        self.assertEqual(models.Person.objects.filter(whatsapp_number="+919876543210").count(), 1)
        self.assertEqual(self.program.coordinators.count(), 1, "Kunal was taken off")
        self.program.refresh_from_db()
        self.assertEqual(self.program.support_email, "")

    def test_a_teacher_cannot_be_made_a_program_coordinator(self):
        self.teacher.person.whatsapp_number = "+919000000001"
        self.teacher.person.save()
        response = self.post_details(coordinator_1_name="Anita", coordinator_1_phone="9000000001")
        self.assertContains(response, "cannot also be a program coordinator")
        self.assertFalse(self.program.coordinators.exists())

    def test_a_name_without_a_number_is_refused(self):
        response = self.post_details(coordinator_1_name="Meera")
        self.assertContains(response, "Please give a number")

    def test_timings_are_hidden_unless_the_admin_allows_them(self):
        self.program.create_sessions()
        response = self.client.get(reverse("program_local", args=[self.program.pk]))
        self.assertFalse(response.context["timings_allowed"])

        self.program_type.cr_can_edit_timings = True
        self.program_type.save()
        session = self.program.sessions.first()
        self.post_details(**{f"start_{session.pk}": "06:00", f"end_{session.pk}": "08:30"})
        session.refresh_from_db()
        self.assertEqual((session.start_time, session.end_time), (time(6), time(8, 30)))

    def test_the_board_shows_programs_with_no_venue(self):
        response = self.client.get(reverse("dashboard"))
        self.assertIn(self.program, response.context["no_venue"])


class SessionTimingTests(ChannelFixture):
    def test_new_days_take_the_types_timings_and_the_last_day_carries_on(self):
        models.SessionTemplate.objects.create(
            program_type=self.program_type, day_number=1, start_time=time(18), end_time=time(21)
        )
        models.SessionTemplate.objects.create(
            program_type=self.program_type, day_number=2, start_time=time(6), end_time=time(12)
        )
        program = models.Program.objects.create(
            program_type=self.program_type, centre=self.centre,
            start_date=timezone.localdate() + timedelta(days=10),
            end_date=timezone.localdate() + timedelta(days=12),
        )
        times = [(s.start_time, s.end_time) for s in program.create_sessions()]
        self.assertEqual(times, [(time(18), time(21)), (time(6), time(12)), (time(6), time(12))])

    def test_a_type_with_no_timings_leaves_them_empty(self):
        session = self.program.create_sessions()[0]
        self.assertIsNone(session.start_time)


class DatesChangedTests(CentreFixture):
    def setUp(self):
        super().setUp()
        self.assignment = models.Assignment.objects.create(teacher_slot=self.slot, teacher=self.teacher)
        staffer = models.Person.objects.create(full_name="Sita", email="sita@example.org")
        regional_login(
            user=User.objects.create_user("sita", staffer.email, "pw"),
            person=staffer, role=models.Login.Role.STAFFING,
        )
        self.program.create_sessions()
        self.client.force_login(self.rep.user)

    def move(self, days=7):
        return self.post_details(
            start_date=(self.program.start_date + timedelta(days=days)).isoformat(),
            end_date=(self.program.end_date + timedelta(days=days)).isoformat(),
        )

    def test_moving_the_dates_asks_the_teacher_and_tells_staffing(self):
        self.move()
        self.assignment.refresh_from_db()
        self.assertTrue(self.assignment.awaiting_reconfirm)
        kinds = set(models.Notification.objects.values_list("kind", "send_by"))
        self.assertIn((models.Notification.Kind.RECONFIRM, "email"), kinds)
        self.assertIn((models.Notification.Kind.DATES_CHANGED, "email"), kinds)

    def test_the_days_follow_the_dates(self):
        self.move(days=30)
        days = list(self.program.sessions.values_list("session_date", flat=True))
        self.program.refresh_from_db()
        self.assertEqual(days, [self.program.start_date, self.program.end_date])

    def test_a_day_with_a_headcount_is_kept(self):
        first = self.program.sessions.first()
        models.SessionAttendance.objects.create(session=first, attendee_count=12)
        self.move(days=30)
        self.assertTrue(models.Session.objects.filter(pk=first.pk).exists())

    def test_the_link_asks_before_it_answers(self):
        self.move()
        self.assignment.refresh_from_db()
        url = reverse("reconfirm_response", args=[self.assignment.reconfirm_token, "no"])
        self.client.logout()
        self.assertContains(self.client.get(url), "free my place")
        self.assignment.refresh_from_db()
        self.assertIsNone(self.assignment.withdrawn_at, "a preview must not free a place")

    def test_yes_keeps_the_place(self):
        self.move()
        self.assignment.refresh_from_db()
        self.client.post(reverse("reconfirm_response", args=[self.assignment.reconfirm_token, "yes"]))
        self.assignment.refresh_from_db()
        self.assertFalse(self.assignment.awaiting_reconfirm)
        self.assertIsNone(self.assignment.withdrawn_at)

    def test_no_frees_the_slot_and_tells_staffing(self):
        self.move()
        self.assignment.refresh_from_db()
        self.client.post(reverse("reconfirm_response", args=[self.assignment.reconfirm_token, "no"]))
        self.assignment.refresh_from_db()
        self.assertIsNotNone(self.assignment.withdrawn_at)
        self.assertTrue(
            models.Notification.objects.filter(
                kind=models.Notification.Kind.PROPOSAL, dedupe_key__startswith="freed:"
            ).exists()
        )
        self.program.refresh_from_db()
        self.assertEqual(self.program.filled_slot_count, 0)

    def test_the_telegram_button_answers_too(self):
        self.move()
        account = self.link_telegram(self.teacher.person, "321")
        alert, reply = telegram_bot.handle_callback(
            {"data": f"rec:yes:{self.assignment.pk}", "message": {"chat": {"id": 321}}}
        )
        self.assertEqual(alert, "Noted")
        self.assignment.refresh_from_db()
        self.assertFalse(self.assignment.awaiting_reconfirm)
        self.assertTrue(account.is_linked)

    def test_the_admin_moving_dates_asks_the_teacher_too(self):
        before = notify.when(self.program)
        self.program.start_date += timedelta(days=3)
        self.program.end_date += timedelta(days=3)
        self.program.save()
        editing.dates_changed(self.program, before)
        self.assignment.refresh_from_db()
        self.assertTrue(self.assignment.awaiting_reconfirm)


class VenueReminderTests(CentreFixture):
    def reminders(self):
        return models.Notification.objects.filter(kind=models.Notification.Kind.VENUE_REMINDER)

    def test_a_program_with_no_venue_reminds_the_representative_at_once(self):
        notify.queue_venue_reminders()
        self.assertEqual(list(self.reminders().values_list("person", flat=True)), [self.rep_person.pk])

    def test_then_weekly_while_the_deadline_is_far(self):
        today = timezone.localdate()
        self.program.start_date = today + timedelta(days=120)
        self.program.end_date = today + timedelta(days=121)
        self.program.save()
        notify.queue_venue_reminders(today)
        notify.queue_venue_reminders(today + timedelta(days=3))
        self.assertEqual(self.reminders().count(), 1)
        notify.queue_venue_reminders(today + timedelta(days=7))
        self.assertEqual(self.reminders().count(), 2)

    def test_more_often_once_the_venue_is_nearly_due(self):
        models.create_stage_statuses(self.program)
        stage = self.program.stage_statuses.get(process_stage__code="venue_confirmation")
        stage.due_date = timezone.localdate() + timedelta(days=3)
        stage.save()
        self.assertEqual(notify.venue_reminder_interval(self.program, timezone.localdate()), 2)

    def test_no_reminder_once_there_is_a_venue(self):
        self.program.venue = models.Venue.objects.create(centre=self.centre, name="Hall")
        self.program.save()
        self.assertEqual(notify.queue_venue_reminders(), 0)

    def test_the_regular_sweep_sends_them(self):
        self.assertIn("venue reminders", notify.queue_all())
