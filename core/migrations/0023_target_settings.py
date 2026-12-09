"""The yearly targets every part-time Ishanga works to, and one ready-made hand message.

Defaults from the part-time design: six in-person programs a year and one online a
month. Each region can change them on the Settings screen. There are no personal
targets — the region decided everybody in a region works to the same one.
"""

from django.db import migrations

SETTINGS = {
    "in-person-target": ("6", "In-person programs each part-time Ishanga is expected to do per period."),
    "in-person-period": ("year", "The period that target is for: year (January to December) or half (six months)."),
    "online-target-per-month": ("1", "Online activities each part-time Ishanga is expected to do a month."),
    "count-observing": ("yes", "Whether Observing and Monitoring count towards the targets."),
}


def forwards(apps, schema_editor):
    Setting = apps.get_model("core", "Setting")
    HandMessage = apps.get_model("core", "HandMessage")
    for key, (value, description) in SETTINGS.items():
        Setting.objects.get_or_create(key=key, defaults={"value": value, "description": description})
    HandMessage.objects.get_or_create(
        name="Thank you for the year",
        defaults={
            "subject": "Thank you for this year",
            "body": (
                "Namaskaram {name},\n\n"
                "Thank you for every program you supported this year. Each one reached "
                "people because you gave your time.\n\n"
                "{team}"
            ),
        },
    )


class Migration(migrations.Migration):
    dependencies = [("core", "0022_targets_and_care")]

    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
