"""Ekadashi dates and festivals, from two public calendars (decided 11 Dec 2026).

1. **Isha's calendar** — a trimmed copy kept in the project,
   ``data/isha-calendar-trimmed.ics`` (user, 13 Dec 2026): Ekadashi (Vaikuntha
   Ekadashi too), Amavasya and Purnima Meditation, and Shivaratri. Isha's full online
   calendar is no longer used.
2. **Google's "Holidays in India"** — public holidays and observances, 2021–2031,
   fetched from the web.

Both are copied into :class:`~core.models.CalendarDay`, replacing what was there, so the
plan reads them from the database and never waits on the network. If a calendar cannot
be read, the last copy stays.

Only a short list of **blocking festivals** matters (the rule ``pt-blocking-festivals``);
both calendars carry hundreds of entries that do not, like "Linga Snanam". Spelling
varies — Navratri, Navaratri, Navarathri — so the list holds each spelling, and matching
ignores case, spaces and punctuation. A short word such as "Holi" must stand on its own,
so "Holiday" never matches it, and "Mahashivaratri" never matches the monthly Shivaratri.
"""

import logging
import re
import urllib.request
from datetime import date, datetime, timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from ..models import CalendarDay, Setting
from . import rules

logger = logging.getLogger(__name__)

SOURCES = {
    CalendarDay.Source.INDIA: "https://calendar.google.com/calendar/ical/en.indian%23holiday%40group.v.calendar.google.com/public/basic.ics",
}

ISHA_FILE = settings.BASE_DIR / "data" / "isha-calendar-trimmed.ics"
# IYC's events, shown on every teacher's calendar page (user, 13 Dec 2026). The file is
# still to come: until it is in ``data/``, there are simply no IYC entries.
IYC_FILE = settings.BASE_DIR / "data" / "iyc-events.ics"

# Only keep what the plan could ever need: a year back, and as far ahead as given.
KEEP_BACK_DAYS = 400
REFRESHED_KEY = "pt-calendar-refreshed"
STALE_DAYS = 7


# --------------------------------------------------------------------- reading ICS


def _unfold(text):
    """iCalendar wraps long lines by starting the next with a space."""
    return re.sub(r"\r?\n[ \t]", "", text)


def _day(value):
    value = value.strip()
    try:
        return datetime.strptime(value[:8], "%Y%m%d").date()
    except ValueError:
        return None


def parse(text):
    """Every all-day or timed event as (uid, name, first day, last day), last inclusive."""
    events = []
    for block in re.findall(r"BEGIN:VEVENT(.*?)END:VEVENT", _unfold(text), re.S):
        fields = {}
        for line in block.splitlines():
            if ":" not in line:
                continue
            name, value = line.split(":", 1)
            key = name.split(";", 1)[0].upper()
            # A VALARM inside the event has its own UID; the event's comes first.
            fields.setdefault(key, (name, value))
        if "DTSTART" not in fields or "SUMMARY" not in fields:
            continue
        start = _day(fields["DTSTART"][1])
        if start is None:
            continue
        end = start
        if "DTEND" in fields:
            raw_end = _day(fields["DTEND"][1])
            all_day = "VALUE=DATE" in fields["DTSTART"][0].upper() or len(fields["DTSTART"][1].strip()) == 8
            if raw_end is not None:
                # An all-day event's end is the day after it finishes.
                end = raw_end - timedelta(days=1) if all_day else raw_end
                end = max(end, start)
        summary = fields["SUMMARY"][1].replace("\\,", ",").replace("\\;", ";").strip()
        uid = (fields.get("UID") or ("", f"{summary}-{start}"))[1].strip()[:200]
        events.append((uid, summary[:250], start, end))
    return events


def is_ekadashi(name):
    return "ekadashi" in name.lower()


# Isha's calendar, trimmed (user, 13 Dec 2026). These repeat every month or more and the
# plan never needs them. Kept: Ekadashi, Amavasya Meditation and Purnima Meditation (the
# real Amavasya and Purnima nights), Shivaratri, Shivanga, and every once-a-year event.
# Whole names only, so "Yearly Kalabhairava Shanti" and "Kalabhairava Ashtami" stay.
ISHA_SKIP = [
    "Linga Snanam",
    "Sadhguru Sannidhi Pooja",
    "Pradosham",
    "Amavasya Offering",
    "Purnima Offering",
    "Yantra Pooja",
    "Linga Bhairavi Procession",
    "Purnima Pooja",
    "Pancha Bhuta Kriya",
    "Kalabhairava Shanti",
    "Kala Ashtami",
]


def is_skipped(source, name):
    """Whether this entry is left out of our copy of the calendar."""
    return source == CalendarDay.Source.ISHA and _plain(name) in {_plain(n) for n in ISHA_SKIP}


@transaction.atomic
def store(source, events, today=None):
    """Replace one source's entries with these. Returns how many were kept."""
    today = today or timezone.localdate()
    oldest = today - timedelta(days=KEEP_BACK_DAYS)
    CalendarDay.objects.filter(source=source).delete()
    rows, seen = [], set()
    for uid, name, start, end in events:
        if end < oldest or (uid, start) in seen or is_skipped(source, name):
            continue
        seen.add((uid, start))
        rows.append(
            CalendarDay(
                source=source, uid=uid, name=name, start=start, end=end,
                is_ekadashi=source == CalendarDay.Source.ISHA and is_ekadashi(name),
            )
        )
    CalendarDay.objects.bulk_create(rows, batch_size=500)
    return len(rows)


def read_isha_file():
    return ISHA_FILE.read_text(encoding="utf-8")


def read_iyc_file():
    """IYC's calendar file, or None while there is none yet."""
    return IYC_FILE.read_text(encoding="utf-8") if IYC_FILE.exists() else None


def fetch(url, timeout=60):
    request = urllib.request.Request(url, headers={"User-Agent": "program-management-calendar/1.0"})
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 — fixed https URLs
        return response.read().decode("utf-8", errors="replace")


def refresh(today=None, fetcher=fetch, reader=read_isha_file, iyc_reader=read_iyc_file):
    """Read Isha's file and IYC's, fetch India's holidays, and store them.

    Returns {source: count, or the error}. IYC's is left out while there is no file.
    """
    done = {}
    try:
        done[CalendarDay.Source.ISHA] = store(CalendarDay.Source.ISHA, parse(reader()), today)
    except Exception as error:  # noqa: BLE001 — keep the last copy, say what broke
        logger.warning("could not read the Isha calendar file: %s", error)
        done[CalendarDay.Source.ISHA] = f"could not read {ISHA_FILE.name}: {error}"
    try:
        text = iyc_reader()
        if text is not None:
            done[CalendarDay.Source.IYC] = store(CalendarDay.Source.IYC, parse(text), today)
    except Exception as error:  # noqa: BLE001 — keep the last copy, say what broke
        logger.warning("could not read the IYC calendar file: %s", error)
        done[CalendarDay.Source.IYC] = f"could not read {IYC_FILE.name}: {error}"
    for source, url in SOURCES.items():
        try:
            done[source] = store(source, parse(fetcher(url)), today)
        except Exception as error:  # noqa: BLE001 — keep the last copy, say what broke
            logger.warning("could not refresh the %s calendar: %s", source, error)
            done[source] = f"could not fetch: {error}"
    if all(isinstance(value, int) for value in done.values()):
        Setting.put(REFRESHED_KEY, (today or timezone.localdate()).isoformat())
    return done


def last_refreshed():
    raw = Setting.get(REFRESHED_KEY, "")
    try:
        return date.fromisoformat(raw)
    except (TypeError, ValueError):
        return None


def refresh_if_stale(today=None, fetcher=fetch, reader=read_isha_file, iyc_reader=read_iyc_file):
    today = today or timezone.localdate()
    last = last_refreshed()
    if last is None or (today - last).days >= STALE_DAYS:
        return refresh(today, fetcher, reader, iyc_reader)
    return {}


# ----------------------------------------------------------------- what the plan asks


def ekadashi_days(first, last):
    """The Ekadashi days from ``first`` to ``last``, inclusive, from Isha's calendar file."""
    days = (
        CalendarDay.objects.filter(is_ekadashi=True, start__gte=first, start__lte=last)
        .values_list("start", flat=True)
    )
    return sorted(set(days))


def _plain(text):
    return re.sub(r"[^a-z0-9]", "", text.lower())


def matches(name, keyword):
    """Whether a calendar entry's name is this festival, spelling aside."""
    key = _plain(keyword)
    if not key:
        return False
    if len(key) < 6:
        return re.search(rf"(?<![a-z]){re.escape(keyword.strip().lower())}(?![a-z])", name.lower()) is not None
    return key in _plain(name)


def festivals_near(first, last, region=None):
    """Blocking festivals on, or within the flag window either side of, these days.

    Returns the calendar entries, one per festival name and date.
    """
    keywords = rules.words("pt-blocking-festivals", region)
    if not keywords:
        return []
    window = timedelta(days=rules.get("pt-festival-days", region))
    candidates = CalendarDay.objects.filter(start__lte=last + window, end__gte=first - window)
    found, seen = [], set()
    for entry in candidates:
        if any(matches(entry.name, keyword) for keyword in keywords):
            key = (_plain(entry.name), entry.start)
            if key not in seen:
                seen.add(key)
                found.append(entry)
    return found
