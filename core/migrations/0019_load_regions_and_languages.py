"""The Foundation's 23 regions and the languages programs run in.

Region names come from the part-time Ishanga team's centre master (see
docs/part-time-ishanga/10-reference-data.md), except the two we already had: their
"Delhi and UP" is our "Delhi/UP", and their "Isha Yoga Center - Coimbatore" is our "IYC
Coimbatore". No centres are loaded — the region asked for each region's centres to be
added on the system as those regions come on.

Overseas time zones are a best guess at where most of each region's centres are; an
admin can change them in the back office.

Any staffing coordinator or custom login made before regions existed saw every program,
and every program then was in Delhi/UP — so that is the region they are given.
"""

from django.db import migrations

REGIONS = [
    # (name, kind, timezone)
    ("Andhra Pradesh and Telangana", "india", "Asia/Kolkata"),
    ("Chennai", "india", "Asia/Kolkata"),
    ("Delhi/UP", "india", "Asia/Kolkata"),
    ("Eastern India", "india", "Asia/Kolkata"),
    ("IYC Coimbatore", "india", "Asia/Kolkata"),
    ("Karnataka", "india", "Asia/Kolkata"),
    ("Kerala", "india", "Asia/Kolkata"),
    ("North India", "india", "Asia/Kolkata"),
    ("TN CBE", "india", "Asia/Kolkata"),
    ("TN East", "india", "Asia/Kolkata"),
    ("TN North", "india", "Asia/Kolkata"),
    ("TN South", "india", "Asia/Kolkata"),
    ("TN West", "india", "Asia/Kolkata"),
    ("West India", "india", "Asia/Kolkata"),
    ("Africa", "overseas", "Africa/Johannesburg"),
    ("APAC", "overseas", "Asia/Singapore"),
    ("East Europe", "overseas", "Europe/Bucharest"),
    ("Europe", "overseas", "Europe/Berlin"),
    ("Middle East", "overseas", "Asia/Dubai"),
    ("Nepal", "overseas", "Asia/Kathmandu"),
    ("Americas", "overseas", "America/New_York"),
    ("Russia", "overseas", "Europe/Moscow"),
    ("Others", "others", "Asia/Kolkata"),
]

LANGUAGES = [
    "English", "Hindi", "Tamil", "Telugu", "Kannada", "Marathi", "Gujarati", "Malayalam",
    "Bengali", "Spanish", "Italian", "French", "German", "Russian",
    "Traditional Chinese", "Simplified Chinese", "Bahasa",
]


def load(apps, schema_editor):
    Region = apps.get_model("core", "Region")
    Language = apps.get_model("core", "Language")
    Login = apps.get_model("core", "Login")

    for name, kind, tz in REGIONS:
        region, created = Region.objects.get_or_create(
            name=name, defaults={"kind": kind, "timezone": tz}
        )
        if not created and (region.kind, region.timezone) != (kind, tz):
            region.kind, region.timezone = kind, tz
            region.save(update_fields=["kind", "timezone"])

    for name in LANGUAGES:
        if not Language.objects.filter(name__iexact=name).exists():
            Language.objects.create(name=name)

    delhi = Region.objects.filter(name="Delhi/UP").first()
    if delhi:
        for login in Login.objects.filter(role__in=["staffing", "custom", "nurturing"]):
            if not login.regions.exists():
                login.regions.add(delhi)


class Migration(migrations.Migration):
    dependencies = [("core", "0018_regions_everywhere")]

    operations = [migrations.RunPython(load, migrations.RunPython.noop)]
