"""The support jobs each IE program type gets.

Every IE gets the **40-day WhatsApp group**, starting the day after the program, one
Ishanga per 30 participants (at least one). An IEO also gets the **Pre-Step 7 WhatsApp
group** (the week before Step 7), the **Pre-Step 7 webinar** (the day before) and **Step
7 proctoring** (on the first live day). In our data an IEO's dates are its live Step 7
weekend.

The IEO timings are a first guess, to be confirmed by the region (integration plan,
"Things to gather" item 6). An admin changes them under Program types in the back office.
SPS is asked for throughout; a Satsang Ishanga qualifies too, since Satsang carries all
that SPS does — the plan's choice 3. The webinar is led by a Satsang Ishanga.
"""

from django.db import migrations

IE_TYPES = ["IE 4D", "IE 7D", "IE 8D (Student)", "IEC", "IEO", "IEW"]

GROUP = dict(kind="whatsapp_group", anchor="end", offset_days=1, duration_days=40,
             participants_per_ishanga=30, seats=1, role="supporting", training="SPS", sort_order=0)
IEO_EXTRA = [
    dict(kind="pre_step7_group", anchor="start", offset_days=-7, duration_days=7,
         participants_per_ishanga=30, seats=1, role="supporting", training="SPS", sort_order=1),
    dict(kind="pre_step7_webinar", anchor="start", offset_days=-1, duration_days=1,
         participants_per_ishanga=0, seats=1, role="conducting", training="SATSANG", sort_order=2),
    dict(kind="step7_proctoring", anchor="start", offset_days=0, duration_days=1,
         participants_per_ishanga=0, seats=1, role="supporting", training="SPS", sort_order=3),
]


def forwards(apps, schema_editor):
    ProgramType = apps.get_model("core", "ProgramType")
    Template = apps.get_model("core", "SupportJobTemplate")
    Training = apps.get_model("core", "Training")
    trainings = {t.code: t for t in Training.objects.filter(code__in=["SPS", "SATSANG"])}
    for program_type in ProgramType.objects.filter(name__in=IE_TYPES):
        rows = [GROUP] + (IEO_EXTRA if program_type.name == "IEO" else [])
        for row in rows:
            fields = dict(row)
            training = trainings.get(fields.pop("training"))
            Template.objects.get_or_create(
                program_type=program_type,
                kind=fields.pop("kind"),
                defaults={**fields, "required_training": training},
            )


class Migration(migrations.Migration):
    dependencies = [("core", "0026_support_jobs")]

    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
