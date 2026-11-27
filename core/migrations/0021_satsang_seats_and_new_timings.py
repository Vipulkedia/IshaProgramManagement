"""Stage B's settings and catalog changes, and the end of the open call.

- **Monthly Satsang** gets the setup day before, and a required **Supporting** seat
  (SPS) in its template, so a satsang needs one Conducting and at least one Supporting
  Ishanga. Only programs added from now on get the new seat; existing ones are left as
  they are until the region's updated program workbook is applied.
- Three new timings, with their defaults: when a placement becomes a request straight
  away, when staffing hears about an unanswered request, and how close a pull-out must
  be to count as an emergency.
- The Sadhana Support open call is switched off: its two settings go, and any open-call
  message still waiting to be sent is called off.
"""

from django.db import migrations

SETTINGS = {
    "draft-or-ask-days": (
        "14",
        "Placing somebody on a program this many days away or closer asks them at once; "
        "further out it is a draft until Send.",
    ),
    "no-reply-alert-days": ("5", "Tell staffing when a request has had no answer for this many days."),
    "emergency-window-days": (
        "7",
        "A teacher pulling out this many days before a program, or closer, is an emergency.",
    ),
}


def forwards(apps, schema_editor):
    ProgramType = apps.get_model("core", "ProgramType")
    SlotTemplate = apps.get_model("core", "SlotTemplate")
    Training = apps.get_model("core", "Training")
    Setting = apps.get_model("core", "Setting")
    Notification = apps.get_model("core", "Notification")

    satsang = ProgramType.objects.filter(name="Monthly Satsang").first()
    sps = Training.objects.filter(code="SPS").first()
    if satsang is not None:
        satsang.setup_day_before = True
        satsang.save(update_fields=["setup_day_before"])
        templates = SlotTemplate.objects.filter(program_type=satsang)
        if not templates.filter(role="supporting").exists():
            last = max([t.sort_order for t in templates] or [0])
            SlotTemplate.objects.create(
                program_type=satsang,
                role="supporting",
                required_training=sps,
                sort_order=last + 1,
                is_required=True,
            )

    for key, (value, description) in SETTINGS.items():
        Setting.objects.get_or_create(key=key, defaults={"value": value, "description": description})

    Setting.objects.filter(key__in=["open-call-months", "open-call-rungs"]).delete()
    Notification.objects.filter(kind="open_call", status="scheduled").update(
        status="cancelled", error="The open call was switched off."
    )


class Migration(migrations.Migration):
    dependencies = [("core", "0020_placing_ishangas")]

    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
