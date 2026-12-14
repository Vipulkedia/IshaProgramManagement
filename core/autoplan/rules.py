"""Every number in the part-time plan, with its starting value — all of them changeable.

The PT scheduling coordinator edits these per region on the Part-time rules page
(decided 11 Dec 2026: "all major variables on one page"). They live in the ordinary
Setting table, so a region that has set nothing follows the shared value, and every
change is recorded with who made it.

Three program types make up the plan. Each is found by name, so a renamed type only
needs its setting changed:

- ``satsang``  — Monthly Satsang, on the 1st Sunday, with setup the day before.
- ``pc``       — Shambhavi Practice Correction, on the 3rd Sunday.
- ``ekadashi`` — Ekadashi Sadhana, on the Ekadashi days of Isha's calendar.
"""

from dataclasses import dataclass

from ..models import Centre, ProgramType, Setting, Venue

SATSANG, PC, EKADASHI = "satsang", "pc", "ekadashi"
KINDS = [SATSANG, PC, EKADASHI]

KIND_NAMES = {
    SATSANG: "Monthly Satsang",
    PC: "Practice Correction",
    EKADASHI: "Ekadashi Sadhana",
}

# How each kind falls in a month: the nth Sunday, or the calendar's Ekadashi days.
SUNDAY = 6
NTH_SUNDAY = {SATSANG: 1, PC: 3}


@dataclass(frozen=True)
class Rule:
    key: str
    label: str
    kind: str  # "int", "bool", "text"
    default: object
    group: str
    help: str = ""
    low: int = 0
    high: int = 365


SENDING = "Building and sending"
CAPS = "Caps — the most one person gets (a must-have seat goes over only when nobody else is free)"
PREFER = "Preferences — followed when possible, never forced"
MINIMUMS = "Minimums — the least each person does"
SEATS = "Practice correction support at each satsang"
JOBS = "IE support jobs: IEO seats, WhatsApp groups, opt-in seats"
NEW = "Newly trained Satsang Ishangas"
ANSWERS = "Answers and reminders"
FESTIVALS = "Festivals"
TYPES = "The program types in the plan"

CAP_HELP = (
    "Nice-to-have seats never go over this. A must-have seat (conducting, monitoring) does when nobody "
    "else is free: it goes to whoever is least over, and you see a note (14 Dec 2026)."
)

RULES = [
    Rule("pt-planning-on", "Run each month by itself", "bool", False, SENDING,
         "On: each month's dates are made two months before, the opt-out week opens the month before, and "
         "the month is built on the days below. Off: only when you press the buttons (14 Dec 2026)."),
    Rule("pt-auto-send", "Send each month by itself, once built", "bool", False, SENDING,
         "Everyone is put on their dates, one notice each. Programs with a problem — nobody to conduct, a "
         "festival — are held back for you. You get a short summary."),
    Rule("pt-make-day", "A month's dates appear on calendars on this day, two months before", "int", 15, SENDING,
         "May's dates on 15 March. Centres are then asked to confirm a hall for Practice Correction.", low=1, high=28),
    Rule("pt-optout-day", "Opt-out week opens on this day of the month before", "int", 1, SENDING,
         "Each part-timer is asked to mark days away and \"I can't do this one\" (1 April for May).", low=1, high=20),
    Rule("pt-optout-remind-day", "…a reminder on this day (0: none)", "int", 0, SENDING, low=0, high=27),
    Rule("pt-build-day", "…and the month is built on this day", "int", 8, SENDING,
         "With what everyone marked; everyone is then put on their dates. Opened late, the build waits as many "
         "days after the opening.", low=2, high=28),
    Rule("pt-pc-needs-hall", "Practice Correction goes ahead only where the centre has confirmed a hall", "bool", True, SENDING,
         "A centre with no hall by the build day has no Practice Correction that month: it is cancelled, and "
         "can be brought back from its program page. New ones no longer copy last time's hall (14 Dec 2026)."),
    Rule("pt-months-ahead", "Months each part-timer sees ahead", "int", 3, SENDING, low=1, high=12),
    Rule("pt-max-conducting-month", "Conducting a month, at most", "int", 1, CAPS, CAP_HELP, low=0, high=10),
    Rule("pt-max-duties-month", "All duties a month, at most", "int", 2, CAPS, CAP_HELP, low=0, high=10),
    Rule("pt-max-ekadashi-month", "Ekadashi a month, at most", "int", 1, CAPS, CAP_HELP, low=0, high=10),
    Rule("pt-home-fair-share", "Give each Satsang Ishanga a fair share of satsangs at their home centre", "bool", True, PREFER,
         "The centre's satsangs in the year, shared among the Satsang Ishangas who live there. "
         "12 satsangs and 4 Ishangas: about 3 each, spread over the year. Followed when possible, never forced."),
    Rule("pt-home-share-most", "…but never more than this share of the centre's satsangs (%)", "int", 50, PREFER,
         "So a centre with only one Satsang Ishanga still sees others: with 50, that person gets about 6 of 12.",
         low=1, high=100),
    Rule("pt-no-same-centre-running", "Avoid conducting at the same centre two months running", "bool", True, PREFER,
         "Somebody else at that centre comes first. If nobody else can, the same person is still placed."),
    Rule("pt-min-conduct-months", "Satsang Ishanga: conduct a satsang at least once in (months)", "int", 3, MINIMUMS, low=1, high=24),
    Rule("pt-min-ekadashi-year", "Satsang Ishanga: Ekadashi at least this many a year", "int", 1, MINIMUMS, low=0, high=12),
    Rule("pt-min-support-months", "SPS Ishanga: support a satsang at least once in (months)", "int", 3, MINIMUMS, low=1, high=24),
    Rule("pt-min-ieo-months", "Everybody: IEO work at least once in (months)", "int", 6, MINIMUMS,
         "The plan places people who are due on IEO seats first.", low=1, high=24),
    Rule("pt-groups-at-once", "WhatsApp groups one person is in at the same time, at most", "int", 2, JOBS,
         "Counts 40-day groups and Pre-Step 7 groups, planned or taken from the calendar (user, 14 Dec 2026).", low=1, high=10),
    Rule("pt-group-alert-days", "Email staffing when a 40-day WhatsApp group still has an empty seat this many days before it starts (0: never)", "int", 7, JOBS,
         "Once per group. Counts a seat as empty when nobody is on it or has been asked (user, 14 Dec 2026).", low=0, high=60),
    Rule("pt-opt-in-alert-days", "Tell staffing when opt-in seats are still empty this many days before (0: never)", "int", 0, JOBS,
         "Off to start: opt-in seats are never a must and never hold a program up (user, 14 Dec 2026). "
         "Once per job or program. Opt-in seats: practice correction support, extra IE Supporting, the Pre-Step 7 jobs.", low=0, high=90),
    Rule("pt-support-ideal", "Fill every satsang, in turn, up to", "int", 3, SEATS,
         "None is a must: an empty support seat never makes a program short.", low=0, high=7),
    Rule("pt-support-max", "…then place idle SPS Ishangas, up to", "int", 7, SEATS, low=0, high=12),
    Rule("pt-new-support-first", "Support satsangs before conducting", "int", 3, NEW, low=0, high=12),
    Rule("pt-ready-months", "Months to press 'I'm ready to conduct' before it happens by itself", "int", 2, NEW, low=0, high=24),
    Rule("pt-confirm-weeks", "Answer by (weeks before the date)", "int", 3, ANSWERS, low=0, high=12),
    Rule("pt-reminder-weeks", "Remind on these weeks before the date", "text", "5, 4", ANSWERS,
         "Whole numbers, separated by commas. Each must be more than the answer-by weeks."),
    Rule("pt-blocking-festivals", "Festivals that flag a date", "text",
         "Navratri, Navaratri, Navarathri, Diwali, Deepavali, Holi, Mahashivaratri, Mahashivarathri, Guru Purnima, Chhath",
         FESTIVALS, "Separated by commas. Spelling varies between the calendars, so list each spelling."),
    Rule("pt-festival-days", "Flag a date this many days either side of a festival", "int", 1, FESTIVALS, low=0, high=7),
    Rule("pt-type-satsang", "Monthly Satsang is the type named", "text", "Monthly Satsang", TYPES),
    Rule("pt-type-pc", "Practice Correction is the type named", "text", "Shambhavi Practice Correction", TYPES),
    Rule("pt-type-ekadashi", "Ekadashi Sadhana is the type named", "text", "Ekadashi Sadhana", TYPES),
]

BY_KEY = {rule.key: rule for rule in RULES}
GROUPS = [SENDING, CAPS, PREFER, MINIMUMS, SEATS, JOBS, NEW, ANSWERS, FESTIVALS, TYPES]

# Settings that are shared by every region: which program types the plan is about.
SHARED_ONLY = {"pt-type-satsang", "pt-type-pc", "pt-type-ekadashi"}


def get(key, region=None):
    """A rule's value for a region, typed, falling back to its starting value."""
    rule = BY_KEY[key]
    if key in SHARED_ONLY:
        region = None
    if rule.kind == "int":
        raw = Setting.get(key, None, region=region)
        try:
            return int(str(raw).strip())
        except (TypeError, ValueError):
            return rule.default
    if rule.kind == "bool":
        return Setting.get_bool(key, rule.default, region=region)
    raw = Setting.get(key, None, region=region)
    return rule.default if raw is None else raw


def as_text(rule, value):
    if rule.kind == "bool":
        return "yes" if value else "no"
    return str(value)


def numbers(key, region=None):
    """A comma list rule as whole numbers, largest first: '5, 4' -> [5, 4]."""
    found = []
    for part in str(get(key, region)).replace(";", ",").split(","):
        part = part.strip()
        if part.isdigit():
            found.append(int(part))
    return sorted(set(found), reverse=True)


def words(key, region=None):
    """A comma list rule as words: the blocking festivals."""
    return [part.strip() for part in str(get(key, region)).split(",") if part.strip()]


# --------------------------------------------------------------- the program types


def program_type(kind):
    """The ProgramType for one of the plan's kinds, or None if nothing has that name."""
    name = get(f"pt-type-{kind}")
    return ProgramType.objects.filter(name__iexact=str(name).strip()).first()


def types():
    """{kind: ProgramType} for the kinds that exist."""
    found = {}
    for kind in KINDS:
        found_type = program_type(kind)
        if found_type is not None:
            found[kind] = found_type
    return found


def plan_type_ids():
    return {t.pk for t in types().values()}


def kind_of(program):
    """Which of the plan's kinds a program is, or None."""
    for kind, found_type in types().items():
        if program.program_type_id == found_type.pk:
            return kind
    return None


# --------------------------------------------------------------- where they happen


def _ids(text):
    return [int(part) for part in str(text or "").split(",") if part.strip().isdigit()]


def centres_key(kind):
    return f"pt-centres-{kind}"


def default_centres(kind, region):
    """Where a kind is held when the coordinator has not said: where it was held most
    recently in this region. Ekadashi is at South Delhi only (SSC Chattarpur, decided
    11 Dec 2026) until the coordinator adds other centres."""
    from ..models import Program

    if kind == EKADASHI:
        return list(Centre.objects.filter(region=region, name__iexact="South Delhi", is_active=True))
    found_type = program_type(kind)
    if found_type is None:
        return []
    latest = (
        Program.objects.filter(program_type=found_type, region=region)
        .exclude(status="cancelled")
        .exclude(centre__isnull=True)
        .order_by("-start_date")
        .values_list("start_date", flat=True)
        .first()
    )
    if latest is None:
        return []
    first = latest.replace(day=1)
    ids = (
        Program.objects.filter(program_type=found_type, region=region, start_date__gte=first)
        .exclude(status="cancelled")
        .exclude(centre__isnull=True)
        .values_list("centre_id", flat=True)
    )
    return list(Centre.objects.filter(pk__in=set(ids), is_active=True).order_by("name"))


def centres_for(kind, region):
    """The centres that hold this kind each month, in this region."""
    raw = Setting.get(centres_key(kind), None, region=region)
    if raw is None:
        return default_centres(kind, region)
    return list(Centre.objects.filter(pk__in=_ids(raw), region=region, is_active=True).order_by("name"))


def ekadashi_venue(centre):
    """The hall Ekadashi uses at a centre: 'SS Shrine' at South Delhi (decided 11 Dec 2026),
    or a hall the coordinator has named for that centre."""
    raw = Setting.get(f"pt-ekadashi-venue-{centre.pk}", None, region=centre.region_id)
    if raw and str(raw).strip().isdigit():
        venue = Venue.objects.filter(pk=int(raw), centre=centre).first()
        if venue:
            return venue
    return Venue.objects.filter(centre=centre, name__iexact="SS Shrine").first()


# Delhi NCR: who can be given Ekadashi at SSC Chattarpur. A starting guess.
NCR = [
    "Central Delhi", "Dwarka", "East Delhi", "North Delhi", "South Delhi", "West Delhi",
    "Gurugram", "Noida", "Ghaziabad", "Faridabad",
]


def ekadashi_reach(centre):
    """The centres whose people can be given Ekadashi at this centre.

    Ekadashi is held in very few places, so it reaches further than a satsang does:
    the coordinator ticks which home centres it serves. At South Delhi the starting
    list is all of Delhi NCR.
    """
    raw = Setting.get(f"pt-ekadashi-reach-{centre.pk}", None, region=centre.region_id)
    if raw is not None:
        return set(_ids(raw)) | {centre.pk}
    if centre.name.lower() == "south delhi":
        return set(
            Centre.objects.filter(region=centre.region_id, name__in=NCR).values_list("pk", flat=True)
        ) | {centre.pk}
    return {centre.pk} | set(centre.nearby.values_list("pk", flat=True))


def put(key, value, region=None, user=None):
    """Write one rule for a region (or for everyone), recording the change."""
    from .. import history
    from ..models import RegionSetting

    before = Setting.get(key, "", region=region)
    value = str(value)
    if region is None:
        Setting.put(key, value)
    else:
        shared = Setting.get(key)
        if shared is not None and shared == value:
            RegionSetting.objects.filter(region=region, key=key).delete()
        else:
            Setting.put(key, value, region=region)
    history.record_setting(key, before, value, region=region, user=user)
