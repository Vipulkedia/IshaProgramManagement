"""Count the yearly targets April to March — the financial year — everywhere.

Decided 28 Nov 2026. Every region that counted January to December now counts April to
March; one that counted by six months now counts April–September and October–March.
Each region can still choose otherwise on the Settings screen.
"""

from django.db import migrations

SWITCH = {"year": "fy", "half": "fy-half"}
DESCRIPTION = (
    "The period the in-person target is for: fy (April to March, the default), fy-half "
    "(April–September, October–March), year (January to December) or half (January–June, "
    "July–December)."
)


def forwards(apps, schema_editor):
    Setting = apps.get_model("core", "Setting")
    RegionSetting = apps.get_model("core", "RegionSetting")
    setting, _ = Setting.objects.get_or_create(key="in-person-period", defaults={"value": "fy"})
    setting.value = SWITCH.get(setting.value, setting.value or "fy")
    setting.description = DESCRIPTION
    setting.save()
    for row in RegionSetting.objects.filter(key="in-person-period"):
        row.value = SWITCH.get(row.value, row.value)
        row.save()


def backwards(apps, schema_editor):
    Setting = apps.get_model("core", "Setting")
    RegionSetting = apps.get_model("core", "RegionSetting")
    undo = {v: k for k, v in SWITCH.items()}
    for row in list(Setting.objects.filter(key="in-person-period")) + list(
        RegionSetting.objects.filter(key="in-person-period")
    ):
        row.value = undo.get(row.value, row.value)
        row.save()


class Migration(migrations.Migration):
    dependencies = [("core", "0028_monthly_schedule_message")]

    operations = [migrations.RunPython(forwards, backwards)]
