"""Forms for the coordinator-facing pages. The back office keeps its own, in admin.py."""

import re
from datetime import datetime

from django import forms
from django.contrib.admin.forms import AdminAuthenticationForm
from django.contrib.auth.forms import AuthenticationForm
from django.core.exceptions import ValidationError

from . import lockout, scheduling, wording
from .progress import PERIOD_CHOICES
from .models import Centre, Language, Person, ProgramType, Region, RegionSetting, Setting, Teacher, Training, Venue

WEEKDAYS = [(0, "Monday"), (1, "Tuesday"), (2, "Wednesday"), (3, "Thursday"),
            (4, "Friday"), (5, "Saturday"), (6, "Sunday")]
NTHS = [(1, "1st"), (2, "2nd"), (3, "3rd"), (4, "4th"), (scheduling.LAST, "Last")]
DATE_FORMATS = ["%Y-%m-%d", "%d %b %Y", "%d %B %Y", "%d/%m/%Y", "%d-%m-%Y"]


def parse_dates(text):
    """Dates typed or picked into one box, separated by commas or new lines."""
    found, bad = [], []
    for part in re.split(r"[,\n;]+", text or ""):
        part = part.strip()
        if not part:
            continue
        for fmt in DATE_FORMATS:
            try:
                found.append(datetime.strptime(part, fmt).date())
                break
            except ValueError:
                continue
        else:
            bad.append(part)
    return found, bad


class AddProgramsForm(forms.Form):
    """One program, or the same program at many centres on many dates.

    Tick one centre and give one date for a single program. Tick several, or give a
    pattern, and the same form adds them all — after showing the list to check.
    """

    program_type = forms.ModelChoiceField(queryset=ProgramType.objects.none(), label="Program")
    region = forms.ModelChoiceField(
        queryset=Region.objects.none(),
        required=False,
        empty_label="Each centre's own region",
        help_text=(
            "Needed only for Online, which belongs to no region: say whose online "
            "programs these are. Every other centre's programs take that centre's region."
        ),
    )
    language = forms.ModelChoiceField(
        queryset=Language.objects.all(),
        required=False,
        help_text="Leave empty to use the program's usual language.",
    )
    wave = forms.BooleanField(
        required=False,
        label="Wave (IEC-W)",
        help_text="IE Completion only. Tick for a Wave run.",
    )
    centres = forms.ModelMultipleChoiceField(
        queryset=Centre.objects.none(), widget=forms.CheckboxSelectMultiple
    )
    mode = forms.ChoiceField(
        choices=[
            (scheduling.SPECIFIC, "On these dates"),
            (scheduling.MONTHLY, "Every month, on a set day"),
            (scheduling.WEEKLY, "Every week, on a set day"),
        ],
        initial=scheduling.SPECIFIC,
        widget=forms.RadioSelect,
        label="When",
    )
    specific_dates = forms.CharField(
        required=False,
        label="Dates",
        widget=forms.Textarea(attrs={"rows": 2, "placeholder": "2026-11-15, 2026-12-20"}),
        help_text="Each date a program starts. Pick them with the calendar, or type them separated by commas.",
    )
    nth = forms.TypedChoiceField(choices=NTHS, coerce=int, required=False, label="Which")
    weekday = forms.TypedChoiceField(choices=WEEKDAYS, coerce=int, required=False, initial=6, label="Day")
    first = forms.DateField(required=False, label="From", widget=forms.DateInput(attrs={"type": "date"}))
    last = forms.DateField(required=False, label="Until", widget=forms.DateInput(attrs={"type": "date"}))
    duration_days = forms.IntegerField(
        required=False,
        min_value=1,
        max_value=30,
        label="Days each",
        help_text="Leave empty to use the program's usual length.",
    )

    def __init__(self, *args, program_types, centres, regions=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["program_type"].queryset = program_types
        self.fields["centres"].queryset = centres
        regions = regions if regions is not None else Region.objects.filter(is_active=True)
        self.fields["region"].queryset = regions
        self.only_region = regions.first() if regions.count() == 1 else None
        if self.only_region is not None:
            # Nothing to choose: one region is all this person works in.
            self.fields["region"].initial = self.only_region.pk
            self.fields["region"].widget = forms.HiddenInput()
        # Centres in different regions can share a name (Chittoor), so say whose.
        if centres.exclude(region__isnull=True).values("region").distinct().count() > 1:
            self.fields["centres"].label_from_instance = (
                lambda c: f"{c.name} · {c.region.name}" if c.region_id else c.name
            )

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("region") is None and self.only_region is not None:
            cleaned["region"] = self.only_region
        region = cleaned.get("region")
        centres = cleaned.get("centres") or []
        if region is None:
            # Online belongs to no region. If the other ticked centres all share one,
            # that is whose these are; otherwise somebody has to say.
            named = {c.region for c in centres if c.region_id}
            if any(c.region_id is None for c in centres):
                if len(named) == 1:
                    cleaned["region"] = region = named.pop()
                else:
                    self.add_error("region", "Say which region these online programs belong to.")
        if region is not None:
            outside = [
                c.name for c in cleaned.get("centres") or [] if c.region_id and c.region_id != region.pk
            ]
            if outside:
                self.add_error(
                    "centres", f"Not in {region.name}: {', '.join(outside)}. Add those separately."
                )
        mode = cleaned.get("mode")
        if mode == scheduling.SPECIFIC:
            found, bad = parse_dates(cleaned.get("specific_dates"))
            if bad:
                self.add_error("specific_dates", f"Could not read: {', '.join(bad)}.")
            elif not found:
                self.add_error("specific_dates", "Give at least one date.")
            cleaned["starts"] = scheduling.start_dates(mode, specific=found)
        elif mode in {scheduling.MONTHLY, scheduling.WEEKLY}:
            first, last = cleaned.get("first"), cleaned.get("last")
            if not first or not last:
                self.add_error("first", "Give both a From and an Until date.")
            elif last < first:
                self.add_error("last", "Until must be on or after From.")
            if cleaned.get("weekday") is None:
                self.add_error("weekday", "Pick the day of the week.")
            if mode == scheduling.MONTHLY and not cleaned.get("nth"):
                self.add_error("nth", "Pick which one in the month.")
            cleaned["starts"] = scheduling.start_dates(
                mode, weekday=cleaned.get("weekday"), nth=cleaned.get("nth"), first=first, last=last
            ) if not self.errors else []
            if not self.errors and not cleaned["starts"]:
                self.add_error(None, "That pattern gives no dates between From and Until.")
        return cleaned


class AddTeacherForm(forms.Form):
    """A staffing coordinator adds a new teacher to their own region (14 Dec 2026).

    Only what placing somebody needs: who they are and how to reach them, full or part
    time, where they are based, their languages and trainings. Corrections afterwards are
    an admin's (the back office). Somebody already on file — the same email or phone — is not
    added twice: the form says who it is instead.
    """

    full_name = forms.CharField(max_length=200, label="Full name")
    email = forms.EmailField(
        required=False, label="Email",
        help_text="Requests and sign-in links go here. Without one they can only be reached on Telegram.",
    )
    whatsapp_number = forms.CharField(required=False, max_length=30, label="Phone (WhatsApp)")
    commitment = forms.ChoiceField(
        choices=Teacher.Commitment.choices, initial=Teacher.Commitment.PART_TIME,
        widget=forms.RadioSelect, label="Full time or part time",
    )
    serving_region = forms.ModelChoiceField(queryset=Region.objects.none(), label="Region", empty_label=None)
    home_centre = forms.ModelChoiceField(
        queryset=Centre.objects.none(), required=False, label="Home centre",
        help_text="The centre nearest where they live. A full-time teacher may have none.",
    )
    current_city = forms.CharField(required=False, max_length=100, label="City they live in")
    languages = forms.ModelMultipleChoiceField(
        queryset=Language.objects.order_by("name"), widget=forms.CheckboxSelectMultiple,
        label="Languages they teach in",
    )
    trainings = forms.ModelMultipleChoiceField(
        queryset=Training.objects.order_by("kind", "rank", "name"), widget=forms.CheckboxSelectMultiple,
        label="Trainings",
    )
    trained_on = forms.DateField(
        required=False, widget=forms.DateInput(attrs={"type": "date"}),
        label="When they finished their latest training",
        help_text=(
            "Only if it was recent. A newly trained Satsang Ishanga then gets their support "
            "satsangs first and a monitor. Leave empty for somebody long-standing."
        ),
    )

    def __init__(self, *args, regions=None, centres=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["serving_region"].queryset = regions if regions is not None else Region.objects.none()
        self.fields["home_centre"].queryset = centres if centres is not None else Centre.objects.none()
        if regions is not None and regions.count() == 1:
            self.fields["serving_region"].initial = regions.first()
            self.fields["serving_region"].widget = forms.HiddenInput()

    def clean_full_name(self):
        name = " ".join(self.cleaned_data["full_name"].split())
        if not name:
            raise ValidationError("Give their name.")
        return name

    def clean(self):
        from .editing import normalise_phone

        data = super().clean()
        email = (data.get("email") or "").strip().lower()
        phone = normalise_phone(data.get("whatsapp_number"))
        data["email"], data["whatsapp_number"] = email, phone
        if not email and not phone:
            raise ValidationError("Give an email or a phone number, so they can be reached.")
        same = None
        if email:
            same = Person.objects.filter(email__iexact=email).first()
        if same is None and phone:
            same = next(
                (p for p in Person.objects.exclude(whatsapp_number="") if normalise_phone(p.whatsapp_number) == phone),
                None,
            )
        if same is not None:
            self.already = same
            raise ValidationError(f"{same.full_name} is already on file with that email or phone.")
        region, centre = data.get("serving_region"), data.get("home_centre")
        if centre is not None and region is not None and centre.region_id not in (None, region.pk):
            self.add_error("home_centre", f"{centre.name} is not in {region.name}.")
        if data.get("commitment") == Teacher.Commitment.PART_TIME and centre is None:
            self.add_error("home_centre", "A part-time teacher needs a home centre: their programs come from near it.")
        return data


class LocalDetailsForm(forms.Form):
    """What a centre representative adds or changes about one of their centre's programs.

    The ten things from the region's review, in its own order. Session timings are added
    per day by the view, and only for program types whose admin has allowed it.
    """

    language = forms.ModelChoiceField(queryset=Language.objects.all(), required=False)
    start_date = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}))
    end_date = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}))

    venue = forms.ModelChoiceField(
        queryset=Venue.objects.none(),
        required=False,
        label="Hall",
        help_text="One of the centre's halls. Not listed? Type its name below instead.",
    )
    new_venue_name = forms.CharField(
        required=False, label="Or a new hall's name", max_length=150
    )
    venue_address = forms.CharField(
        required=False, label="Hall address", widget=forms.Textarea(attrs={"rows": 2})
    )
    venue_maps_url = forms.URLField(
        required=False,
        label="Google Maps link",
        max_length=500,
        help_text="Find the hall in Google Maps, press Share, and paste the link here.",
    )
    venue_capacity = forms.IntegerField(required=False, min_value=1, label="Hall capacity")

    enrolment_meeting_date = forms.DateField(
        required=False,
        label="Enrolment meeting with volunteers",
        widget=forms.DateInput(attrs={"type": "date"}),
    )
    coordinator_1_name = forms.CharField(required=False, max_length=200, label="Program coordinator 1 — name")
    coordinator_1_phone = forms.CharField(required=False, max_length=20, label="Program coordinator 1 — phone")
    coordinator_2_name = forms.CharField(required=False, max_length=200, label="Program coordinator 2 — name")
    coordinator_2_phone = forms.CharField(required=False, max_length=20, label="Program coordinator 2 — phone")
    support_email = forms.EmailField(required=False, label="Support email (the centre's)")

    def __init__(self, *args, program, sessions=(), timings_allowed=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.program = program
        self.sessions = list(sessions) if timings_allowed else []
        self.fields["venue"].queryset = Venue.objects.filter(
            centre=program.centre, is_active=True
        ).order_by("name")
        for session in self.sessions:
            label = session.session_date.strftime("%a %d %b")
            self.fields[f"start_{session.pk}"] = forms.TimeField(
                required=False, label=f"{label} — starts", widget=forms.TimeInput(attrs={"type": "time"})
            )
            self.fields[f"end_{session.pk}"] = forms.TimeField(
                required=False, label=f"{label} — ends", widget=forms.TimeInput(attrs={"type": "time"})
            )

    def timing_fields(self):
        """Pairs of bound fields, one pair per day, for the template."""
        return [(self[f"start_{s.pk}"], self[f"end_{s.pk}"]) for s in self.sessions]

    def clean(self):
        cleaned = super().clean()
        start, end = cleaned.get("start_date"), cleaned.get("end_date")
        if start and end and end < start:
            self.add_error("end_date", "The end date cannot be before the start date.")
        for n in (1, 2):
            name = (cleaned.get(f"coordinator_{n}_name") or "").strip()
            phone = (cleaned.get(f"coordinator_{n}_phone") or "").strip()
            if phone and not name:
                self.add_error(f"coordinator_{n}_name", "Please give the coordinator's name too.")
            if name and not phone:
                self.add_error(f"coordinator_{n}_phone", "Please give a number to reach them on.")
        for session in self.sessions:
            begins, ends = cleaned.get(f"start_{session.pk}"), cleaned.get(f"end_{session.pk}")
            if begins and ends and ends <= begins:
                self.add_error(f"end_{session.pk}", "It must end after it starts.")
        return cleaned


def day_list(text):
    """'28, 14, 7' -> [28, 14, 7]. Raises ValidationError on anything else."""
    try:
        days = sorted({int(part) for part in re.split(r"[,\s]+", text or "") if part.strip()}, reverse=True)
    except ValueError:
        raise forms.ValidationError("Use whole numbers separated by commas, like 28, 14, 7.")
    if any(day < 0 for day in days):
        raise forms.ValidationError("Days cannot be negative.")
    return days


class SettingsForm(forms.Form):
    """Every timing the admin controls, in words rather than setting keys.

    Each field maps to one row of the Setting table; :data:`KEYS` is that map. Saving
    writes only what changed, so a setting nobody touched keeps its own history.
    """

    program_reminders_on = forms.BooleanField(
        required=False, label="Send reminders before programs",
        help_text="Check before go-live. Off means nobody is reminded that a program is coming.",
    )
    program_reminder_days = forms.CharField(
        label="Days before a program to remind everyone",
        help_text="Check before go-live. Goes to teachers, program coordinators and centre coordinators. Example: 28, 14, 7, 3, 1",
    )
    invitation_nudge_days = forms.CharField(
        label="Nudge an unanswered invitation on these days after sending",
        help_text="A gentle reminder to a teacher who has not answered yet. Example: 3, 6",
    )
    invitation_response_days = forms.IntegerField(
        min_value=1, max_value=60, label="An invitation expires after (days)",
        help_text="Check before go-live. After this the seat opens up for someone else.",
    )
    invitation_min_lead_days = forms.IntegerField(
        min_value=0, max_value=30, label="…but always this many days before the program, at the latest",
        help_text="So a late request still closes in time to find someone else.",
    )
    stage_alert_lead_days = forms.IntegerField(
        min_value=0, max_value=60,
        label="Warn a milestone's owner this many days before it is due",
        help_text="Then on the day, and weekly while it is late.",
    )
    venue_reminder_within_days = forms.IntegerField(
        min_value=1, max_value=365,
        label="Remind the centre about a missing venue for programs in the next (days)",
        help_text="Further out, no reminder yet. One summary per person lists them all.",
    )
    venue_reminder_every_days = forms.IntegerField(
        min_value=1, max_value=60, label="Remind the centre about a missing venue every (days)",
        help_text="How often, while the program is still far off.",
    )
    venue_reminder_urgent_every_days = forms.IntegerField(
        min_value=1, max_value=30, label="…and every (days) once the venue is nearly due",
        help_text="Usually more often than the line above.",
    )
    venue_reminder_urgent_within_days = forms.IntegerField(
        min_value=0, max_value=90, label="'Nearly due' means within this many days of the venue milestone",
        help_text="Switches the centre to the faster reminders above.",
    )
    no_reply_alert_days = forms.IntegerField(
        min_value=1, max_value=30,
        label="Tell staffing when a request has had no answer for (days)",
        help_text="Staffing gets one note, so they can call the person or ask someone else.",
    )
    quarter_plan_types = forms.CharField(
        max_length=200, required=False,
        label="Quarter plan: program types it drafts (names, separated by commas)",
        help_text="Only these are drafted for full-time teachers. Others are staffed by hand.",
    )
    quarter_rest_days = forms.IntegerField(
        min_value=0, max_value=60, required=False,
        label="Quarter plan: days of rest between one person's programs",
        help_text="The draft keeps at least this gap. You can still place someone closer by hand.",
    )
    quarter_answer_days = forms.IntegerField(
        min_value=1, max_value=60, required=False,
        label="Quarter plan: tell staffing when a teacher has not answered for (days)",
        help_text="Counted from when the quarter's dates were sent.",
    )
    emergency_window_days = forms.IntegerField(
        min_value=0, max_value=30,
        label="A teacher pulling out this many days before a program, or closer, is an emergency",
        help_text="An emergency stays at the top of the Today page until the seat is filled again.",
    )
    in_person_target = forms.IntegerField(
        min_value=0, max_value=100,
        label="In-person programs each part-time Ishanga is expected to do",
        help_text="Shown on each part-time Ishanga's progress for the year.",
    )
    in_person_period = forms.ChoiceField(
        choices=PERIOD_CHOICES,
        label="…per",
    )
    online_target_per_month = forms.IntegerField(
        min_value=0, max_value=30, label="Online activities expected each month",
        help_text="Shown on each part-time Ishanga's progress.",
    )
    count_observing = forms.BooleanField(
        required=False, label="Observing and Monitoring count towards the targets",
        help_text="Tick if sitting in on a program should count like teaching it.",
    )
    brief_auto_on = forms.BooleanField(
        required=False, label="Send the program brief by itself",
        help_text="Check before go-live. The brief tells the team who does what for a program.",
    )
    brief_lead_days = forms.IntegerField(
        min_value=1, max_value=60, required=False,
        label="…this many days before the program",
        help_text="Otherwise it goes only when somebody presses Circulate.",
    )

    KEYS = {
        "program_reminder_days": "program-reminder-days",
        "invitation_nudge_days": "invitation-nudge-days",
        "invitation_response_days": "invitation-response-days",
        "invitation_min_lead_days": "invitation-min-lead-days",
        "stage_alert_lead_days": "stage-alert-lead-days",
        "venue_reminder_within_days": "venue-reminder-within-days",
        "venue_reminder_every_days": "venue-reminder-every-days",
        "venue_reminder_urgent_every_days": "venue-reminder-urgent-every-days",
        "venue_reminder_urgent_within_days": "venue-reminder-urgent-within-days",
        "no_reply_alert_days": "no-reply-alert-days",
        "emergency_window_days": "emergency-window-days",
        "quarter_plan_types": "quarter-plan-types",
        "quarter_rest_days": "quarter-rest-days",
        "quarter_answer_days": "quarter-answer-days",
        "in_person_target": "in-person-target",
        "in_person_period": "in-person-period",
        "online_target_per_month": "online-target-per-month",
    }

    @classmethod
    def current(cls, region=None):
        """The form's starting values: the shared ones, or what one region works to."""
        initial = {field: Setting.get(key, "", region=region) for field, key in cls.KEYS.items()}
        for field, default in (("quarter_plan_types", "IE 4D, IE 7D, IE 8D (Student), IEC"), ("quarter_rest_days", "7"), ("quarter_answer_days", "7")):
            initial[field] = initial[field] or default
        initial["program_reminders_on"] = Setting.get_bool("program-reminders-on", True, region=region)
        initial["count_observing"] = Setting.get_bool("count-observing", True, region=region)
        lead = Setting.get_int("brief-lead-days", 0, region=region)
        initial["brief_auto_on"] = lead > 0
        initial["brief_lead_days"] = lead or 7
        return initial

    def clean_program_reminder_days(self):
        return day_list(self.cleaned_data["program_reminder_days"])

    # Left empty, the quarter plan's rules keep their usual values.
    def clean_quarter_plan_types(self):
        return (self.cleaned_data.get("quarter_plan_types") or "").strip() or "IE 4D"

    def clean_quarter_rest_days(self):
        value = self.cleaned_data.get("quarter_rest_days")
        return 7 if value is None else value

    def clean_quarter_answer_days(self):
        value = self.cleaned_data.get("quarter_answer_days")
        return 7 if value is None else value

    def clean_invitation_nudge_days(self):
        return day_list(self.cleaned_data["invitation_nudge_days"])

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("brief_auto_on") and not cleaned.get("brief_lead_days"):
            self.add_error("brief_lead_days", "Say how many days before.")
        nudges, expiry = cleaned.get("invitation_nudge_days"), cleaned.get("invitation_response_days")
        if nudges and expiry and max(nudges) >= expiry:
            self.add_error("invitation_nudge_days", "Nudges must come before the invitation expires.")
        return cleaned

    def save(self, region=None, user=None):
        """Write the settings that changed. Returns how many did. Each change is recorded
        (``core/history.py``), so the Settings page can say who changed what.

        For one region, a value the same as the shared one is not stored — the region
        then keeps following the shared value if that changes later.
        """
        from . import history

        data = self.cleaned_data
        values = {}
        for field, key in self.KEYS.items():
            value = data[field]
            values[key] = ",".join(str(v) for v in value) if isinstance(value, list) else str(value)
        values["program-reminders-on"] = "yes" if data["program_reminders_on"] else "no"
        values["count-observing"] = "yes" if data["count_observing"] else "no"
        values["brief-lead-days"] = str(data["brief_lead_days"] if data["brief_auto_on"] else 0)
        changed = 0
        for key, value in values.items():
            before = Setting.get(key, "", region=region)
            if region is None:
                if Setting.get(key) != value:
                    Setting.put(key, value)
                    history.record_setting(key, before, value, user=user)
                    changed += 1
                continue
            own = RegionSetting.objects.filter(region=region, key=key).first()
            if value == Setting.get(key):
                if own is not None:
                    own.delete()
                    history.record_setting(key, before, value, region=region, user=user)
                    changed += 1
            elif own is None or own.value != value:
                Setting.put(key, value, region=region)
                history.record_setting(key, before, value, region=region, user=user)
                changed += 1
        return changed


class MessageTemplateForm(forms.Form):
    """One message's wording on one channel."""

    subject = forms.CharField(required=False, max_length=250)
    body = forms.CharField(widget=forms.Textarea(attrs={"rows": 14}))

    def __init__(self, *args, kind, channel, **kwargs):
        super().__init__(*args, **kwargs)
        self.kind = kind
        self.channel = channel
        if channel == wording.CHAT:
            self.fields["subject"].help_text = "Optional on Telegram. Leave empty to start straight with the message."

    def clean(self):
        cleaned = super().clean()
        unknown = wording.unknown_words(self.kind, cleaned.get("subject", ""), cleaned.get("body", ""))
        if unknown:
            known = ", ".join("{" + word + "}" for word in wording.MESSAGES[self.kind]["words"])
            self.add_error(
                None,
                f"This message does not know {', '.join('{' + w + '}' for w in unknown)}. "
                f"It can use: {known}.",
            )
        return cleaned


class LockoutMixin:
    """Password sign-in that stops after too many wrong tries (see lockout.py).

    Used by the sign-in page and the back office's, so wrong tries on either add up.
    A locked try never reaches the password check, so it cannot be used to guess.
    """

    locked = False

    def clean(self):
        from .signin import client_ip

        username = self.cleaned_data.get("username") or ""
        ip = client_ip(self.request) if self.request is not None else ""
        if lockout.is_locked(username, ip):
            self.locked = True
            raise ValidationError(lockout.MESSAGE, code="locked")
        try:
            cleaned = super().clean()
        except ValidationError as error:
            if any(e.code == "invalid_login" for e in error.error_list):
                lockout.failed(username, ip)
            raise
        lockout.succeeded(username)
        return cleaned


class SignInForm(LockoutMixin, AuthenticationForm):
    pass


class BackOfficeSignInForm(LockoutMixin, AdminAuthenticationForm):
    pass
