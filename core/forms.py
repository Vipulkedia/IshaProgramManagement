"""Forms for the coordinator-facing pages. The back office keeps its own, in admin.py."""

import re
from datetime import datetime

from django import forms

from . import scheduling
from .models import Centre, Language, ProgramType, Venue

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
    language = forms.ModelChoiceField(
        queryset=Language.objects.all(),
        required=False,
        help_text="Leave empty to use the program's usual language.",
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

    def __init__(self, *args, program_types, centres, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["program_type"].queryset = program_types
        self.fields["centres"].queryset = centres

    def clean(self):
        cleaned = super().clean()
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
