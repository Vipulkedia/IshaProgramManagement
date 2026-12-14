"""Django settings.

Values that differ between a laptop and the server come from environment variables
(a `.env` file locally). Defaults are the safe local ones, so `manage.py runserver`
works with no setup at all.
"""

import os
import sys
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

from config import safety

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def env_bool(name, default=False):
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


# DEBUG is off unless .env turns it on: a server with no settings is a safe server.
# On a laptop, .env says DEBUG=True. With DEBUG off, the app refuses to start until the
# server settings are real (see the end of this file).
DEBUG = env_bool("DEBUG", False)
SECRET_KEY = os.getenv("SECRET_KEY") or safety.LAPTOP_SECRET_KEY
ALLOWED_HOSTS = [h.strip() for h in os.getenv("ALLOWED_HOSTS", "localhost,127.0.0.1").split(",") if h.strip()]
CSRF_TRUSTED_ORIGINS = [o.strip() for o in os.getenv("CSRF_TRUSTED_ORIGINS", "").split(",") if o.strip()]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "core",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "core.context_processors.me",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# SQLite locally with no setup; DATABASE_URL (managed Postgres) on the server.
DATABASE_URL = os.getenv("DATABASE_URL", "")
if DATABASE_URL:
    from urllib.parse import urlparse

    parsed = urlparse(DATABASE_URL)
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": parsed.path.lstrip("/"),
            "USER": parsed.username or "",
            "PASSWORD": parsed.password or "",
            "HOST": parsed.hostname or "",
            "PORT": str(parsed.port or ""),
            "CONN_MAX_AGE": 600,
            "OPTIONS": {"sslmode": os.getenv("DB_SSLMODE", "require")},
        }
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            # SQLITE_PATH points the app at a copy, for a practice run of a data load.
            "NAME": os.getenv("SQLITE_PATH") or BASE_DIR / "db.sqlite3",
        }
    }

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Kolkata"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]

LOGIN_URL = "login"
# A login lasts 3 days, not Django's 2 weeks: a forgotten sign-in on a shared computer
# runs out sooner. Somebody who signs in often hardly notices.
SESSION_COOKIE_AGE = 3 * 24 * 3600
# A sign-in link works for 4 hours (Django's default is 3 days). Links are only sent
# when somebody asks for one, so they use it at once; an old one in an inbox is a key
# left under the mat.
PASSWORD_RESET_TIMEOUT = 4 * 3600
LOGIN_REDIRECT_URL = "home"  # each role's own first page (core.views.home)
LOGOUT_REDIRECT_URL = "login"
# The manifest backend fingerprints filenames for caching, but it can only resolve a
# name after `collectstatic` has built the manifest — so it is production-only.
# Locally and under test, serve the files as they are.
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {
        "BACKEND": (
            "django.contrib.staticfiles.storage.StaticFilesStorage"
            if DEBUG
            else "whitenoise.storage.CompressedManifestStaticFilesStorage"
        )
    },
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Email — Gmail/Workspace SMTP in production, console output while developing.
if os.getenv("EMAIL_HOST"):
    EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
    EMAIL_HOST = os.getenv("EMAIL_HOST")
    EMAIL_PORT = int(os.getenv("EMAIL_PORT", "587"))
    EMAIL_HOST_USER = os.getenv("EMAIL_HOST_USER", "")
    EMAIL_HOST_PASSWORD = os.getenv("EMAIL_HOST_PASSWORD", "")
    EMAIL_USE_TLS = env_bool("EMAIL_USE_TLS", True)
    if DEBUG:
        # The laptop holds real people. Every email goes to one inbox instead
        # (LAPTOP_EMAIL_TO, or the mail account's own) — see core/mail.py.
        EMAIL_BACKEND = "core.mail.LaptopRedirectBackend"
else:
    EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
DEFAULT_FROM_EMAIL = os.getenv("DEFAULT_FROM_EMAIL", "programs@example.org")
SERVER_EMAIL = DEFAULT_FROM_EMAIL
# Seconds to wait on the mail server. Without a limit, one stuck connection hangs the
# sending run for good. A send that times out is tried again later.
EMAIL_TIMEOUT = int(os.getenv("EMAIL_TIMEOUT", "20"))
# Laptop only: the one inbox every email goes to (core/mail.py). Empty = the mail account's own.
LAPTOP_EMAIL_TO = os.getenv("LAPTOP_EMAIL_TO", "")

# Who is emailed the details when a page crashes on the server: comma-separated
# addresses. Empty means nobody, and the crash is only in the server log.
ADMINS = [(a.strip(), a.strip()) for a in os.getenv("ADMINS", "").split(",") if a.strip()]

# A "still alive" address the sending run calls at the end of every run, for an outside
# monitor that raises the alarm when the calls stop. Empty means no call.
HEALTHCHECK_URL = os.getenv("HEALTHCHECK_URL", "")

# Where this app answers from the outside. Accept/decline links in invitations are built
# from it, so a wrong value produces links nobody can open — set it before going live.
SITE_BASE_URL = os.getenv("SITE_BASE_URL", "http://127.0.0.1:8000").rstrip("/")

# Telegram. With no token the bot simply does not exist: nothing breaks, every message
# goes by email, and the "connect Telegram" buttons say so.
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_BOT_USERNAME = os.getenv("TELEGRAM_BOT_USERNAME", "").lstrip("@")
# Part of the webhook's URL and of the header Telegram echoes back. Anything else 403s.
TELEGRAM_WEBHOOK_SECRET = os.getenv("TELEGRAM_WEBHOOK_SECRET", "")

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {"require_debug_false": {"()": "django.utils.log.RequireDebugFalse"}},
    "handlers": {
        "console": {"class": "logging.StreamHandler"},
        "mail_admins": {
            "level": "ERROR",
            "filters": ["require_debug_false"],
            "class": "django.utils.log.AdminEmailHandler",
        },
    },
    "loggers": {
        "core": {"handlers": ["console"], "level": os.getenv("LOG_LEVEL", "INFO")},
        # Django's own default only prints while DEBUG is on, so on the server a crashed
        # page would leave no trace. Warnings and errors always go to the server log,
        # and errors are emailed to ADMINS too.
        "django": {"handlers": ["console", "mail_admins"], "level": "WARNING"},
    },
}

# On a host that puts a proxy in front of the app (Railway, Render), the visitor's
# address is the last one in X-Forwarded-For. Used to limit sign-in link requests.
# Leave it off anywhere without such a proxy, or anybody could pretend to be anywhere.
BEHIND_PROXY = env_bool("BEHIND_PROXY", False)

if not DEBUG:
    SECURE_SSL_REDIRECT = env_bool("SECURE_SSL_REDIRECT", True)
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    # Tells browsers to use only https for this site, for this many seconds. Start at
    # an hour: a browser remembers it, so a mistake made with a long value is stuck for
    # that long. Raise it (to a year, 31536000) once the site has run well for a while.
    SECURE_HSTS_SECONDS = int(os.getenv("SECURE_HSTS_SECONDS", "3600"))
    # The same for any address under this one (say, www.): nothing of ours is plain http.
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    # Not "preload": that asks browser makers to hard-code https for the domain, for
    # good. Only for a domain owned for years, and only once a long HSTS has run well.
    SILENCED_SYSTEM_CHECKS = ["security.W021"]

    # Refuse to start with laptop values. Never while running the tests: they use
    # their own throwaway database and send nothing, whatever .env says.
    running_tests = sys.argv[1:2] == ["test"]
    problems = [] if running_tests else safety.server_problems(
        secret_key=os.getenv("SECRET_KEY", ""),
        allowed_hosts=ALLOWED_HOSTS,
        from_email=DEFAULT_FROM_EMAIL,
        site_base_url=SITE_BASE_URL,
        email_host=os.getenv("EMAIL_HOST", ""),
    )
    if problems:
        raise ImproperlyConfigured(
            "The app will not start: DEBUG is off, so this is a server, and these settings "
            "are not ready.\n- " + "\n- ".join(problems)
            + "\nOn a laptop, put DEBUG=True in .env instead."
        )
