"""Forms for the coordinator-facing pages. The back office keeps its own, in admin.py."""

from django import forms

from .models import Language, Venue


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
