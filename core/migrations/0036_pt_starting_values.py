"""Starting values for the part-time plan, as agreed on 11 Dec 2026.

- The yearly goal rises from 6 to 12 duties (only if it is still the old default).
- Step 7 proctoring and the Pre-Step 7 webinar count towards it; the WhatsApp groups
  stay on the online target.
- Timings for the three plan types, where none are set: Satsang 7:30–9:30, Practice
  Correction 8–10, Ekadashi about 5:30 am to 5:30 pm.
- A draft "nearby" list for Delhi/UP's centres. A guess, for the coordinator to correct
  on the Part-time rules page. Centres that already have a list are left alone.
"""

from datetime import time

from django.db import migrations

NEARBY = {
    "Gurugram": ["Dwarka", "South Delhi", "Central Delhi", "West Delhi"],
    "Dwarka": ["Gurugram", "West Delhi", "Central Delhi", "South Delhi"],
    "West Delhi": ["Dwarka", "North Delhi", "Central Delhi"],
    "South Delhi": ["Gurugram", "Central Delhi", "Faridabad", "Dwarka"],
    "Central Delhi": ["Dwarka", "East Delhi", "North Delhi", "South Delhi", "West Delhi"],
    "North Delhi": ["West Delhi", "Central Delhi"],
    "East Delhi": ["Noida", "Ghaziabad", "Central Delhi"],
    "Noida": ["East Delhi", "Ghaziabad"],
    "Ghaziabad": ["Noida", "East Delhi"],
    "Faridabad": ["South Delhi"],
    "East Lucknow": ["North Lucknow", "South Lucknow", "West Lucknow"],
    "North Lucknow": ["East Lucknow", "South Lucknow", "West Lucknow"],
    "South Lucknow": ["East Lucknow", "North Lucknow", "West Lucknow"],
    "West Lucknow": ["East Lucknow", "North Lucknow", "South Lucknow"],
}

TIMINGS = {
    "Monthly Satsang": (time(7, 30), time(9, 30)),
    "Shambhavi Practice Correction": (time(8, 0), time(10, 0)),
    "Ekadashi Sadhana": (time(5, 30), time(17, 30)),
}

JOB_COUNTS = {
    "pre_step7_webinar": "in_person",
    "step7_proctoring": "in_person",
    "whatsapp_group": "online",
    "pre_step7_group": "online",
}


def forwards(apps, schema_editor):
    Setting = apps.get_model("core", "Setting")
    Centre = apps.get_model("core", "Centre")
    Region = apps.get_model("core", "Region")
    ProgramType = apps.get_model("core", "ProgramType")
    SessionTemplate = apps.get_model("core", "SessionTemplate")
    SupportJobTemplate = apps.get_model("core", "SupportJobTemplate")

    target = Setting.objects.filter(key="in-person-target").first()
    if target is not None and target.value.strip() == "6":
        target.value = "12"
        target.description = "Duties each part-time Ishanga aims for in the period (12 a year from Dec 2026)."
        target.save()

    for kind, counts in JOB_COUNTS.items():
        SupportJobTemplate.objects.filter(kind=kind, counts_towards="").update(counts_towards=counts)

    for name, (start, end) in TIMINGS.items():
        program_type = ProgramType.objects.filter(name=name).first()
        if program_type is not None and not SessionTemplate.objects.filter(program_type=program_type).exists():
            SessionTemplate.objects.create(program_type=program_type, day_number=1, start_time=start, end_time=end)

    region = Region.objects.filter(name="Delhi/UP").first()
    if region is None:
        return
    centres = {c.name: c for c in Centre.objects.filter(region=region)}
    for name, near in NEARBY.items():
        centre = centres.get(name)
        if centre is None or centre.nearby.exists():
            continue
        centre.nearby.set([centres[n] for n in near if n in centres])


class Migration(migrations.Migration):
    dependencies = [("core", "0035_pt_auto_scheduling")]

    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
