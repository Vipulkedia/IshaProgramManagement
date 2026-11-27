"""Which program types ask for feedback, and when the reminders go.

From the part-time design (file 07): the Monthly Satsang uses the full Satsang form;
practice correction and in-person IE use one box, "Share your experience"; everything
else, including all online types, asks for none. An admin changes any of these on the
program type in the back office.
"""

from django.db import migrations

SETTINGS = {
    "feedback-reminder-days": (
        "1,3,7",
        "Days after a program ends to ask for feedback (the first) and remind (the rest).",
    ),
    "feedback-escalate-days": (
        "8",
        "Days after a program ends to tell the nurturing coordinators whose feedback is missing.",
    ),
}

SATSANG_FORM = ["Monthly Satsang"]
NOTE_FORM = [
    "Shambhavi Practice Correction",
    "Guru Pooja Correction",
    "IE 4D",
    "IE 7D",
    "IE 8D (Student)",
    "IEC",
    "IEW",
]


def forwards(apps, schema_editor):
    Setting = apps.get_model("core", "Setting")
    ProgramType = apps.get_model("core", "ProgramType")
    for key, (value, description) in SETTINGS.items():
        Setting.objects.get_or_create(key=key, defaults={"value": value, "description": description})
    ProgramType.objects.filter(name__in=SATSANG_FORM).update(feedback_form="satsang")
    ProgramType.objects.filter(name__in=NOTE_FORM).update(feedback_form="note")


class Migration(migrations.Migration):
    dependencies = [("core", "0024_feedback")]

    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
