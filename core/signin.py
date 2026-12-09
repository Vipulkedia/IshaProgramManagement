"""Signing in with a one-tap link instead of a password.

Most people with a login are volunteers who sign in a few times a year. A password they
have to remember is a password they will forget, and a reset they have to ask somebody
for is a teacher who never marks their dates. So anyone with a login can ask for a link
instead, sent to the email or Telegram already on file — the same places their
invitations go, which is what makes it safe.

The link is single use: it is signed against the moment they last signed in, so using it
spends it. It also lapses after ``PASSWORD_RESET_TIMEOUT``: 4 hours (settings.py).

Teachers do not wait for an admin to make them a login. Anybody on the teacher roster
who asks for a link gets a teacher login made on the spot, because the link can only
reach them anyway, and seeing their own programs needs nobody's permission.
"""

import logging
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.tokens import default_token_generator
from django.core.cache import cache
from django.utils import timezone
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode

from . import channels
from .models import Login, Notification, Person

logger = logging.getLogger(__name__)

# One link per person this often. Asking again sooner sends nothing more: the first is
# still on its way, and a script cannot fill somebody's inbox.
LINK_EVERY = timedelta(minutes=5)

# Requests from one place (one internet address) in an hour, known addresses or not.
# More than that is somebody trying addresses, or a script using up the day's emails.
REQUESTS_PER_HOUR = 10


def link_for(user, next_path=""):
    """An absolute, single-use sign-in link for ``user``, landing on ``next_path``."""
    from urllib.parse import quote

    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    landing = f"?next={quote(next_path)}" if next_path else ""
    return channels.site_url(f"/sign-in/{uid}/{token}/{landing}")


def user_from(uid, token):
    """The user a link belongs to, or None if it is unknown, spent, or out of date."""
    User = get_user_model()
    try:
        user = User.objects.get(pk=force_str(urlsafe_base64_decode(uid)))
    except (User.DoesNotExist, ValueError, TypeError, OverflowError):
        return None
    if not user.is_active or not default_token_generator.check_token(user, token):
        return None
    return user


def login_for_person(person):
    """The person's login, making a teacher login if they are on the roster and lack one.

    Returns None for anybody else without a login: coordinators and centre
    representatives are given theirs by an admin, with the right role and reach.
    """
    login = Login.objects.filter(person=person).select_related("user").first()
    if login is not None:
        return login if login.user.is_active else None
    if not hasattr(person, "teacher") or not person.teacher.is_active:
        return None

    User = get_user_model()
    username = (person.email or "").strip().lower() or f"teacher-{person.pk}"
    if User.objects.filter(username__iexact=username).exists():
        username = f"teacher-{person.pk}"
    user = User(username=username, email=person.email or "")
    user.set_unusable_password()
    user.save()
    return Login.objects.create(user=user, person=person, role=Login.Role.TEACHER)


def may_sign_in_by_chat(login):
    """Whether a sign-in link may go to this login's Telegram.

    Only for teachers. A Telegram chat is tied to a person by a connection link, and a
    coordinator can be shown that link to pass on by hand — so the chat is good enough
    proof of identity to see one teacher's own programs, and not good enough for a
    login that can change other people's. Everybody else's link goes by email.
    """
    return login is not None and login.role == Login.Role.TEACHER


def person_for_email(email):
    email = (email or "").strip()
    if not email:
        return None
    return Person.objects.filter(email__iexact=email, is_active=True).first()


def client_ip(request):
    """The internet address a request came from.

    On the server, requests arrive through the host's proxy, which adds the address it
    saw to the end of ``X-Forwarded-For``. Only the last entry is the proxy's own; the
    rest could be typed by anybody. Set ``BEHIND_PROXY`` there, and nowhere else.
    """
    if getattr(settings, "BEHIND_PROXY", False):
        hops = [hop.strip() for hop in request.META.get("HTTP_X_FORWARDED_FOR", "").split(",")]
        hops = [hop for hop in hops if hop]
        if hops:
            return hops[-1]
    return request.META.get("REMOTE_ADDR", "")


def too_many_from(ip):
    """Count one request from ``ip``. True once it has asked too often this hour."""
    key = f"sign-in-requests:{ip}"
    cache.add(key, 0, timeout=3600)
    try:
        count = cache.incr(key)
    except ValueError:  # it lapsed between the two lines
        cache.set(key, 1, timeout=3600)
        count = 1
    return count > REQUESTS_PER_HOUR


def asked_recently(person):
    return Notification.objects.filter(
        person=person,
        kind=Notification.Kind.SIGN_IN,
        scheduled_for__gte=timezone.now() - LINK_EVERY,
    ).exists()


def queue_link(person):
    """Queue a sign-in link for ``person``. Returns the message, or None if none is due.

    None for somebody with no login (and no place on the teacher roster), and for
    somebody who was sent one in the last five minutes. The stored message never holds
    the link itself — that is added as the message is sent — so the message log cannot
    be used to sign in as anybody.
    """
    from . import notify

    login = login_for_person(person)
    if login is None or asked_recently(person):
        return None
    return notify.queue_sign_in(person, chat_allowed=may_sign_in_by_chat(login))


def send_queued(pk):
    """Send a queued sign-in link now, if no scheduler run has taken it already.

    Called once the page has answered. If it never runs, the next scheduler run sends it.
    """
    from . import notify

    try:
        row = Notification.objects.filter(pk=pk, status=Notification.Status.SCHEDULED).first()
        if row is not None:
            notify.send_one(row)
    except Exception:  # noqa: BLE001 — the page has answered; the scheduler will try again
        logger.exception("sign-in link %s could not be sent at once", pk)
