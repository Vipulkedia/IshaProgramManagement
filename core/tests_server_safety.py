"""Server safety settings: Session D of docs/go-live-fixes.md.

The rules under test:

- On the server (DEBUG off), the app refuses to start while a setting is missing or
  still a laptop placeholder: the secret key, the web address, the sending address, the
  mail server, the allowed hosts. On a laptop (DEBUG on) and under test it starts as before.
- Missing pages and crashes show the app's own plain pages, with a way back.
- On the server, browsers are told to use https only. A login lasts 3 days, and a
  sign-in link 4 hours.
- The Telegram door needs the secret header as well as the secret path.
- Five wrong passwords for one username, or twenty from one place, lock the password
  sign-in for 15 minutes, on the sign-in page and the back office alike. The right
  password clears the count. Sign-in links still work.
"""

import os
import subprocess
import sys
from datetime import timedelta
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.contrib.auth.models import User
from django.contrib.auth.tokens import PasswordResetTokenGenerator, default_token_generator
from django.core.cache import cache
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from django.views.defaults import server_error

from config import safety
from core import lockout, signin
from core.tests_notifications import FAKE_TELEGRAM, ChannelFixture

ROOT = Path(__file__).resolve().parent.parent

GOOD = {
    "secret_key": "Qm4v-Tz8pLw2_Ns6Rb0Hc5Jx9Yk3Ea7Fg1Ud-Vo8Ir2Wt6Pl0Sn4Bh9Kc",
    "allowed_hosts": ["programs.isha.test"],
    "from_email": "programs@isha.test",
    "site_base_url": "https://programs.isha.test",
    "email_host": "smtp.gmail.com",
}

SERVER_ENV = {
    "DEBUG": "False",
    "SECRET_KEY": GOOD["secret_key"],
    "ALLOWED_HOSTS": "programs.isha.test",
    "DEFAULT_FROM_EMAIL": "programs@isha.test",
    "SITE_BASE_URL": "https://programs.isha.test",
    "EMAIL_HOST": "smtp.gmail.com",
}


def start_django(env, code="print('started')"):
    """Start the app's settings in a fresh Python, the way the server would."""
    script = "import django, os; os.environ['DJANGO_SETTINGS_MODULE']='config.settings'; django.setup(); " + code
    return subprocess.run(
        [sys.executable, "-c", script],
        cwd=ROOT, env={**os.environ, **env}, capture_output=True, text=True, timeout=60,
    )


# ------------------------------------------------------------------ D1 unsafe settings


class ServerProblemsTests(SimpleTestCase):
    def problems(self, **changes):
        return safety.server_problems(**{**GOOD, **changes})

    def test_good_server_values_have_no_problems(self):
        self.assertEqual(self.problems(), [])

    def test_the_laptop_secret_key_is_a_problem(self):
        self.assertEqual(len(self.problems(secret_key=safety.LAPTOP_SECRET_KEY)), 1)
        self.assertEqual(len(self.problems(secret_key="")), 1)
        self.assertEqual(len(self.problems(secret_key="short")), 1)
        self.assertEqual(len(self.problems(secret_key="ab" * 40)), 1, "long but plain")

    def test_a_web_address_on_the_laptop_or_without_https_is_a_problem(self):
        self.assertEqual(len(self.problems(site_base_url="http://127.0.0.1:8000")), 1)
        self.assertEqual(len(self.problems(site_base_url="http://programs.isha.test")), 1)
        self.assertEqual(len(self.problems(site_base_url="https://localhost")), 1)
        self.assertEqual(len(self.problems(site_base_url="")), 1)

    def test_the_placeholder_sending_address_is_a_problem(self):
        self.assertEqual(len(self.problems(from_email="programs@example.org")), 1)
        self.assertEqual(len(self.problems(from_email="")), 1)

    def test_no_mail_server_is_a_problem(self):
        self.assertEqual(len(self.problems(email_host="")), 1)

    def test_allowing_only_the_laptop_is_a_problem(self):
        self.assertEqual(len(self.problems(allowed_hosts=["localhost", "127.0.0.1"])), 1)
        self.assertEqual(len(self.problems(allowed_hosts=[])), 1)

    def test_every_problem_is_named(self):
        everything_wrong = safety.server_problems(
            secret_key="", allowed_hosts=[], from_email="", site_base_url="", email_host=""
        )
        self.assertEqual(len(everything_wrong), 5)


class RefuseToStartTests(SimpleTestCase):
    """In a fresh Python, as the server starts. Slow-ish: each starts Django once."""

    def test_the_server_refuses_to_start_with_laptop_values(self):
        result = start_django({**SERVER_ENV, "SECRET_KEY": "", "SITE_BASE_URL": "http://127.0.0.1:8000"})
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("will not start", result.stderr)
        self.assertIn("SECRET_KEY", result.stderr)
        self.assertIn("SITE_BASE_URL", result.stderr)

    def test_the_server_starts_with_real_values(self):
        result = start_django(SERVER_ENV)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("started", result.stdout)

    def test_a_laptop_starts_with_no_server_values(self):
        result = start_django({"DEBUG": "True", "SECRET_KEY": "", "SITE_BASE_URL": "", "EMAIL_HOST": ""})
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_the_tests_themselves_run_with_debug_off(self):
        """Django's test runner turns DEBUG off. That must not trip the check."""
        self.assertFalse(settings.DEBUG)


# ------------------------------------------------------------------ D2 error pages


class ErrorPageTests(TestCase):
    def test_a_missing_page_says_so_in_plain_words_with_a_way_back(self):
        response = self.client.get("/no-such-page/")
        self.assertEqual(response.status_code, 404)
        self.assertContains(response, "could not find that page", status_code=404)
        self.assertContains(response, 'href="/"', status_code=404)

    def test_a_missing_page_for_somebody_signed_in(self):
        self.client.force_login(User.objects.create_user("someone"))
        response = self.client.get("/no-such-page/")
        self.assertContains(response, "could not find that page", status_code=404)

    def test_a_crash_shows_the_apps_own_page(self):
        response = server_error(RequestFactory().get("/"))
        self.assertEqual(response.status_code, 500)
        page = response.content.decode()
        self.assertIn("Something went wrong", page)
        self.assertIn('href="/"', page)


# ------------------------------------------------------------------ D3 https, logins, links


class SignInLifetimeTests(TestCase):
    def test_a_login_lasts_three_days(self):
        self.assertEqual(settings.SESSION_COOKIE_AGE, 3 * 24 * 3600)

    def test_a_sign_in_link_lapses_after_four_hours(self):
        user = User.objects.create_user("anita")
        uid = urlsafe_base64_encode(force_bytes(user.pk))
        token = default_token_generator.make_token(user)
        self.assertEqual(signin.user_from(uid, token), user)
        later = PasswordResetTokenGenerator._now(default_token_generator) + timedelta(hours=4, minutes=1)
        with mock.patch.object(PasswordResetTokenGenerator, "_now", return_value=later):
            self.assertIsNone(signin.user_from(uid, token))


class ServerHeadersTests(SimpleTestCase):
    def test_the_server_tells_browsers_to_use_https_only(self):
        result = start_django(
            SERVER_ENV,
            "from django.conf import settings as s; print(s.SECURE_HSTS_SECONDS, s.SECURE_SSL_REDIRECT)",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.split(), ["3600", "True"])

    def test_djangos_own_server_check_finds_nothing(self):
        result = subprocess.run(
            [sys.executable, "manage.py", "check", "--deploy", "--fail-level", "WARNING"],
            cwd=ROOT, env={**os.environ, **SERVER_ENV}, capture_output=True, text=True, timeout=120,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


# ------------------------------------------------------------------ D4 Telegram door


@override_settings(**FAKE_TELEGRAM)
class TelegramDoorTests(ChannelFixture):
    def test_the_right_path_without_the_secret_header_is_refused(self):
        with mock.patch("core.telegram_bot.handle_update") as handler:
            response = self.client.post(
                "/telegram/s3cret/", data='{"update_id": 1}', content_type="application/json"
            )
        self.assertEqual(response.status_code, 403)
        handler.assert_not_called()


# ------------------------------------------------------------------ D5 login lockout


class LockoutTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user("coordinator", password="right-horse-battery")
        self.admin = User.objects.create_superuser("boss", password="right-horse-battery")

    def sign_in(self, username="coordinator", password="wrong", ip="10.0.0.1", where="login"):
        url = reverse("login") if where == "login" else reverse("admin:login")
        return self.client.post(url, {"username": username, "password": password}, REMOTE_ADDR=ip)

    def signed_in(self):
        return "_auth_user_id" in self.client.session

    def test_four_wrong_tries_still_let_the_right_password_in(self):
        for _ in range(4):
            self.sign_in()
        self.sign_in(password="right-horse-battery")
        self.assertTrue(self.signed_in())

    def test_five_wrong_tries_lock_the_username(self):
        for _ in range(5):
            self.sign_in()
        response = self.sign_in(password="right-horse-battery")
        self.assertFalse(self.signed_in())
        self.assertContains(response, "Too many wrong tries")
        self.assertContains(response, "sign in with a link")

    def test_the_lock_lifts_after_15_minutes(self):
        for _ in range(5):
            self.sign_in()
        later = timezone.now() + timedelta(minutes=16)
        with mock.patch("core.lockout.timezone.now", return_value=later):
            self.sign_in(password="right-horse-battery")
        self.assertTrue(self.signed_in())

    def test_the_right_password_clears_the_count(self):
        for _ in range(4):
            self.sign_in()
        self.sign_in(password="right-horse-battery")
        self.client.logout()
        for _ in range(4):
            self.sign_in()
        self.sign_in(password="right-horse-battery")
        self.assertTrue(self.signed_in())

    def test_a_locked_username_does_not_lock_anybody_else(self):
        for _ in range(5):
            self.sign_in()
        self.sign_in(username="boss", password="right-horse-battery", ip="10.0.0.2")
        self.assertTrue(self.signed_in())

    def test_case_does_not_get_round_the_lock(self):
        for name in ["coordinator", "Coordinator", "COORDINATOR", "coordinator ", "CoOrdinator"]:
            self.sign_in(username=name)
        self.assertTrue(lockout.is_locked("coordinator", "10.0.0.9"))

    def test_many_wrong_tries_from_one_place_lock_that_place(self):
        for n in range(20):
            self.sign_in(username=f"guess{n}")
        self.sign_in(password="right-horse-battery")
        self.assertFalse(self.signed_in(), "the same place is held up")
        self.sign_in(password="right-horse-battery", ip="10.0.0.2")
        self.assertTrue(self.signed_in(), "somebody elsewhere is not")

    def test_the_back_office_sign_in_is_locked_too(self):
        for _ in range(5):
            self.sign_in(username="boss", where="admin")
        response = self.sign_in(username="boss", password="right-horse-battery", where="admin")
        self.assertFalse(self.signed_in())
        self.assertContains(response, "Too many wrong tries")

    def test_wrong_tries_on_either_door_add_up(self):
        for where in ["login", "admin", "login", "admin", "login"]:
            self.sign_in(username="boss", where=where)
        self.sign_in(username="boss", password="right-horse-battery", where="admin")
        self.assertFalse(self.signed_in())

    def test_the_ordinary_wrong_password_message_is_unchanged(self):
        response = self.sign_in()
        self.assertContains(response, "did not match")
        self.assertNotContains(response, "Too many wrong tries")
