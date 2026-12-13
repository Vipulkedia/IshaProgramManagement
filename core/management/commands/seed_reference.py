"""Seed the reference data the system needs before anything else can be imported.

Idempotent - safe to run repeatedly. Values here are the region's starting point and
are all editable in the admin afterwards; nothing is hard-coded in application logic.

Deadline rules and settings are only ever *added* here, never overwritten: they are the
two things an admin is expected to tune, and a re-run must not quietly put them back.
Changing a seeded value for a database that already exists is a migration's job.
"""

from django.core.management.base import BaseCommand
from django.db import transaction

from core import models

REGION_NAME = "Delhi/UP"

# Isha Yoga Center runs the mega programs — Mahashivratri, Guru Purnima, Lap of Master,
# Samyama — that this region schedules around, so they are recorded as a region of
# their own rather than crowding into Delhi/UP.
REGIONS = ["Delhi/UP", "IYC Coimbatore"]

LANGUAGES = ["Hindi", "English"]

# The progression cascades: holding a rung implies every lower rung. The order is the
# region's own (Final mappings, "Note for AI"): SPS, then Satsang, then IE completion,
# IE 4D, and finally IE 7D. An IE 7D teacher may conduct anything from SPS to IE 7D;
# a Satsang-trained teacher only what needs Satsang or SPS.
#
# The names stay as the region writes them — SPS is SPS on every screen and in every
# message. The expansion goes in the description, where somebody meeting the initials
# for the first time can find it without the term itself changing.
LADDER = [
    ("SPS", "SPS", 1,
     "Shambhavi Practice Support. Corrects Shambhavi Mahamudra, the practice taught in "
     "Inner Engineering, and supports practice-correction sessions."),
    ("SATSANG", "Satsang", 2,
     "Conducts the monthly Satsang, and everything SPS covers."),
    ("IEC", "IE Completion", 3,
     "Conducts the Inner Engineering completion program, however it is run — as it "
     "stands, online (IEO), or over a weekend (IEW)."),
    ("IE_4D", "IE 4D", 4, "Conducts the four-day Inner Engineering program."),
    ("IE_7D", "IE 7D", 5,
     "Conducts the seven-day Inner Engineering program, and the eight-day student "
     "format. The top of the progression."),
]

# Open only from IE Completion upwards.
ADDONS = [
    ("GURU_POOJA", "Guru Pooja", "Conducts Guru Pooja, and its correction and review sessions."),
    ("SHOONYA", "Shoonya Intensive", "Conducts the Shoonya Intensive."),
]

# Qualifications with no progression of their own.
STANDALONE = [
    ("DEVI_SEVAKA", "Devi Sevaka", "Conducts the Devi programs and rituals."),
]

CATEGORIES = [
    ("IE", "Inner Engineering"),
    ("HY", "Hatha Yoga"),
    ("SADHANA_SUPPORT", "Sadhana Support"),
    ("ADV_PGM", "Advanced Programs"),
    ("DEVI", "Devi"),
    ("NURTURING", "Nurturing"),
    ("OUTREACH", "Outreach"),
    ("TRAINING", "Training"),
    ("EVENTS", "Events"),
]

STAGES = [
    ("dates_fixed", "Program dates fixed with centres", 1),
    ("venue_confirmation", "Venue confirmation from centre", 2),
    ("teachers_invited", "Teachers invited", 3),
    ("teachers_confirmed", "Teachers confirmed", 4),
    ("weblisting", "Weblisting", 5),
]

# Weeks before the program start. From the region's Process and Timelines tab, with the
# short cycle's venue and teacher dates swapped in the October 2026 review: the venue is
# now wanted four weeks ahead and the teachers three.
#
# Picking a teacher sends their invitation, so "teachers invited" is ticked the moment
# every slot has been asked and "teachers confirmed" once every one has said yes.
LONG_CYCLE = {
    "dates_fixed": 52,
    "venue_confirmation": 10,
    "teachers_invited": 9,
    "teachers_confirmed": 8,
    "weblisting": 8,
}
SHORT_CYCLE = {
    "dates_fixed": 12,
    "venue_confirmation": 4,
    "teachers_invited": 3,
    "teachers_confirmed": 3,
    "weblisting": 3,
}

CYCLE_BY_CATEGORY = {
    "IE": LONG_CYCLE,
    "HY": LONG_CYCLE,
    "ADV_PGM": LONG_CYCLE,
    "TRAINING": LONG_CYCLE,
    "SADHANA_SUPPORT": SHORT_CYCLE,
    "DEVI": SHORT_CYCLE,
    "NURTURING": SHORT_CYCLE,
    "OUTREACH": SHORT_CYCLE,
    "EVENTS": SHORT_CYCLE,
}

FACILITIES = [
    ("Hall", "A hall large enough for the program"),
    ("Kitchen area", "Space to prepare food for participants"),
    ("Separate meditation room", "A quiet room apart from the main hall"),
    ("Dining area", "Space for participants to eat"),
    ("Accommodation", "Residential space for participants"),
    ("Parking", "Parking for participants"),
]

SETTINGS = [
    ("program-reminders-on", "yes", "Send reminders before programs at all. 'no' switches every one of them off"),
    ("program-reminder-days", "28,14,7,3,1", "Days before a program to remind teachers and coordinators"),
    ("invitation-response-days", "7", "Days a teacher has to answer an invitation"),
    ("invitation-nudge-days", "3,6", "Days after sending to nudge an unanswered invitation"),
    ("invitation-min-lead-days", "2", "An invitation deadline never falls later than this many days before the program"),
    ("stage-alert-lead-days", "7", "Warn the stage owner this many days before a milestone falls due"),
    ("channel-order", "telegram,email", "Which way to try reaching people, first to last. Email should stay last: it is the one everybody has"),
    ("venue-reminder-every-days", "7", "Remind the centre representative this often, in days, while a program has no venue"),
    ("venue-reminder-urgent-every-days", "2", "Remind this often instead once the venue milestone is close or late"),
    ("venue-reminder-urgent-within-days", "14", "How many days before the venue milestone is due counts as close"),
    ("venue-reminder-within-days", "60", "Remind about a missing venue only for programs starting within this many days"),
    ("daily-email-cap", "450", "Most emails to send in one day. Keep it a little under the mail account's own limit (Gmail about 500, Google Workspace about 2,000). 0 means no limit"),
    ("draft-or-ask-days", "14", "Placing somebody on a program this many days away or closer asks them at once; further out it is a draft until Send"),
    ("no-reply-alert-days", "5", "Tell staffing when a request has had no answer for this many days"),
    ("emergency-window-days", "7", "A teacher pulling out this many days before a program, or closer, is an emergency"),
    ("quarter-plan-types", "IE 4D", "The quarter plan for full-time teachers drafts the Conducting seats of these program types, names separated by commas"),
    ("quarter-rest-days", "7", "The quarter plan leaves at least this many days between one person's programs, unless nobody rested is free"),
    ("quarter-answer-days", "7", "Tell staffing when a teacher has not answered their quarter plan for this many days"),
    ("brief-lead-days", "0", "Circulate the program brief this many days before a program starts. 0 means never automatically — briefs then go out only when somebody presses Circulate. Set it to 7 to match the region's own habit"),
]


class Command(BaseCommand):
    help = "Seed reference data: region, languages, trainings, categories, stages, facilities, settings."

    def say(self, message):
        if not self.quiet:
            self.stdout.write(message)

    @transaction.atomic
    def handle(self, *args, **options):
        self.quiet = options.get("verbosity", 1) == 0
        for name in REGIONS:
            models.Region.objects.get_or_create(name=name)
        self.say(f"Regions: {', '.join(REGIONS)}")

        for name in LANGUAGES:
            models.Language.objects.get_or_create(name=name)
        self.say(f"Languages: {models.Language.objects.count()}")

        for code, name, rank, description in LADDER:
            models.Training.objects.update_or_create(
                code=code,
                defaults={"name": name, "description": description,
                          "kind": models.Training.Kind.LADDER, "rank": rank},
            )
        completion = models.Training.objects.get(code="IEC")

        for code, name, description in ADDONS:
            models.Training.objects.update_or_create(
                code=code,
                defaults={
                    "name": name,
                    "description": description,
                    "kind": models.Training.Kind.ADDON,
                    "rank": None,
                    "prerequisite": completion,
                },
            )
        for code, name, description in STANDALONE:
            models.Training.objects.update_or_create(
                code=code,
                defaults={"name": name, "description": description,
                          "kind": models.Training.Kind.STANDALONE, "rank": None},
            )
        models.Training.objects.update_or_create(
            code="HYT",
            defaults={"name": "Hatha Yoga Teacher",
                      "description": "Certified to conduct any Hatha Yoga program. Binary — "
                                     "there are no levels.",
                      "kind": models.Training.Kind.HY, "rank": None},
        )
        self.say(f"Trainings: {models.Training.objects.count()}")

        for code, name in CATEGORIES:
            models.ProgramCategory.objects.update_or_create(code=code, defaults={"name": name})
        self.say(f"Program categories: {models.ProgramCategory.objects.count()}")

        for code, name, order in STAGES:
            models.ProcessStage.objects.update_or_create(
                code=code, defaults={"name": name, "sort_order": order}
            )
        self.say(f"Process stages: {models.ProcessStage.objects.count()}")

        rules = 0
        for category_code, cycle in CYCLE_BY_CATEGORY.items():
            category = models.ProgramCategory.objects.get(code=category_code)
            for stage_code, weeks in cycle.items():
                stage = models.ProcessStage.objects.get(code=stage_code)
                models.StageDeadlineRule.objects.get_or_create(
                    program_category=category,
                    process_stage=stage,
                    defaults={"weeks_before": weeks},
                )
                rules += 1
        self.say(f"Stage deadline rules: {rules}")

        for name, description in FACILITIES:
            models.Facility.objects.get_or_create(name=name, defaults={"description": description})
        self.say(f"Facilities: {models.Facility.objects.count()}")

        for key, value, description in SETTINGS:
            setting, created = models.Setting.objects.get_or_create(
                key=key, defaults={"value": value, "description": description}
            )
            if not created and setting.description != description:
                # The wording is ours to keep current; the value is the admin's.
                setting.description = description
                setting.save(update_fields=["description"])
        self.say(f"Settings: {models.Setting.objects.count()}")

        self.say(self.style.SUCCESS("Reference data seeded."))

