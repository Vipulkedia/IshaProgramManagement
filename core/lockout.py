"""A limit on wrong passwords, at the sign-in page and the back office alike.

Without one, a script can guess passwords all day. So:

- Five wrong passwords for one username lock that username's password sign-in.
- Twenty wrong passwords from one place (one internet address), whatever the
  usernames, lock that place.

A lock lifts 15 minutes after the wrong try that set it. A count also starts again
after 15 minutes with no wrong try, and the right password clears the username's count.
Signing in with a link is never locked: it goes only to the person's own email or
Telegram, so a stranger cannot use it, and it is the way in for somebody locked out.

Counts live in the cache, as the sign-in link limits do (signin.py). On a laptop,
restarting the app clears them. The default cache is per process, so with several web
workers on the server each keeps its own count: still a firm limit, just a few times
looser. A shared (database) cache would make it exact.
"""

from datetime import timedelta

from django.core.cache import cache
from django.utils import timezone

TRIES_PER_USERNAME = 5
TRIES_PER_PLACE = 20
LOCK_FOR = timedelta(minutes=15)

MESSAGE = "Too many wrong tries. Wait 15 minutes and try again, or sign in with a link instead."


def _username_key(username):
    return f"login-fails:user:{(username or '').strip().lower()}"


def _place_key(ip):
    return f"login-fails:ip:{ip}"


def _count(key):
    """Wrong tries counted under ``key``, or 0 if the last was 15 minutes ago or more."""
    value = cache.get(key)
    if not value:
        return 0
    count, last = value
    if timezone.now() - last >= LOCK_FOR:
        return 0
    return count


def is_locked(username, ip):
    if _count(_username_key(username)) >= TRIES_PER_USERNAME:
        return True
    return bool(ip) and _count(_place_key(ip)) >= TRIES_PER_PLACE


def failed(username, ip):
    """Count one wrong password, for the username and for the place."""
    keys = [_username_key(username)] + ([_place_key(ip)] if ip else [])
    for key in keys:
        cache.set(key, (_count(key) + 1, timezone.now()), timeout=int(LOCK_FOR.total_seconds()))


def succeeded(username):
    """The right password: the username starts again from nothing."""
    cache.delete(_username_key(username))
