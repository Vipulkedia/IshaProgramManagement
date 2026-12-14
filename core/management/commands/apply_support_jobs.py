"""Load the support jobs sheet and set up who-takes-which-seat on IE programs (14 Dec 2026).

    python manage.py apply_support_jobs data/support-jobs.csv [--dry-run]

The sheet (data/support-jobs.csv) owns each program type's support jobs: when each
starts, how long it lasts, how many seats a new program gets, and whether part-timers
opt in or the part-time monthly plan fills it. Its free-text columns are read for their
numbers: "default 3, can be editable…" gives 3 seats; a note naming "9 days before, 4
days before and 1 day before" makes a job needed on those three days only.

It also sets the seats the user decided on 14 Dec 2026 (docs/ie-staffing-plan-dec-2026.md):

- every IE program but IEO: Conducting (the quarter plan's); Supporting seat 1, meant for
  full-timers and picked by hand; one extra Supporting seat that part-timers opt in to;
- IEO: no Conducting seat; six Supporting seats, filled by the part-time monthly plan.

Then every program from today on gets the same: missing jobs made, dates moved, seats
added to the new numbers. Seats somebody holds, was asked for or was drafted for are
never removed. Run it again whenever the sheet changes.
"""

import csv
import re
from collections import Counter

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from core import support
from core.models import (
    JobKind,
    Program,
    ProgramType,
    Setting,
    SlotTemplate,
    SupportJobTemplate,
    TeacherSlot,
    Training,
)
from core.quarterplan import DEFAULT_TYPES

IEO_SUPPORTING = 6  # user, 14 Dec 2026 — still to be confirmed as in-person seats on the day

# The sheet's job names, matched by their start.
JOBS = [
    ("40-day whatsapp", JobKind.WHATSAPP_GROUP),
    ("pre-step 7 whatsapp", JobKind.PRE_STEP7_GROUP),
    ("pre-step 7 webinar", JobKind.PRE_STEP7_WEBINAR),
    ("step 7 proctoring poc", JobKind.STEP7_POC),
    ("step 7 proctoring", JobKind.STEP7_PROCTORING),
]
# How a job new to a program type is set up, when the type has no template for it yet.
NEW_JOB = {
    JobKind.WHATSAPP_GROUP: dict(role="supporting", training="SPS", counts_towards="online", sort_order=0),
    JobKind.PRE_STEP7_GROUP: dict(role="supporting", training="SPS", counts_towards="online", sort_order=1),
    JobKind.PRE_STEP7_WEBINAR: dict(role="conducting", training="SATSANG", counts_towards="in_person", sort_order=2),
    JobKind.STEP7_PROCTORING: dict(role="supporting", training="SPS", counts_towards="in_person", sort_order=3),
    JobKind.STEP7_POC: dict(role="supporting", training="IEO_POC", counts_towards="in_person", sort_order=4),
    JobKind.PRACTICE_CORRECTION: dict(role="practice_correction", training="SPS", counts_towards="", sort_order=9),
}
# Types named in the sheet that the app keeps under another name.
SAME_AS = {"IEW": "IEC"}


def kind_of(job_name):
    name = job_name.strip().lower()
    if "practice correction" in name:
        return JobKind.PRACTICE_CORRECTION
    for start, kind in JOBS:
        if name.startswith(start):
            return kind
    return None


def first_number(text):
    found = re.search(r"\d+", text or "")
    return int(found.group()) if found else None


def listed_days(note):
    """"…9 days before, 4 days before and 1 day before" -> "-9,-4,-1"."""
    days = re.findall(r"(\d+)\s+days?\s+before", note or "", flags=re.IGNORECASE)
    return ",".join(f"-{d}" for d in days) if len(days) > 1 else ""


class Command(BaseCommand):
    help = "Load data/support-jobs.csv and set up the IE seats; bring future programs in line."

    def add_arguments(self, parser):
        parser.add_argument("path", help="The support jobs sheet, saved as CSV.")
        parser.add_argument("--dry-run", action="store_true", help="Show what would change; change nothing.")

    def handle(self, path, dry_run=False, **options):
        self.counts = Counter()
        try:
            with open(path, encoding="utf-8-sig", newline="") as handle:
                rows = [row for row in csv.DictReader(handle) if any((v or "").strip() for v in row.values())]
        except OSError as error:
            raise CommandError(f"Cannot read {path}: {error}")
        with transaction.atomic():
            # "Only specific teachers marked as IEO POC trained": an add-on training,
            # ticked on each such part-timer's page.
            _, made = Training.objects.get_or_create(
                code="IEO_POC", defaults={"name": "IEO POC", "kind": Training.Kind.ADDON}
            )
            self.counts["IEO POC training made"] += made
            self.load_jobs(rows)
            self.ie_seat_templates()
            self.quarter_types()
            self.future_programs()
            if dry_run:
                transaction.set_rollback(True)
        for what, n in sorted(self.counts.items()):
            self.stdout.write(f"  {what}: {n}")
        self.stdout.write(self.style.WARNING("Dry run: nothing changed.") if dry_run else self.style.SUCCESS("Done."))

    # ------------------------------------------------------------------ the sheet

    def load_jobs(self, rows):
        for number, row in enumerate(rows, start=2):
            type_name = row["Program type"].strip()
            type_name = SAME_AS.get(type_name, type_name)
            program_type = ProgramType.objects.filter(name__iexact=type_name).first()
            kind = kind_of(row["Job"])
            if program_type is None or kind is None:
                self.stdout.write(self.style.WARNING(f"Row {number}: skipped — no program type '{type_name}' or unknown job '{row['Job']}'."))
                self.counts["sheet rows skipped"] += 1
                continue
            template = SupportJobTemplate.objects.filter(program_type=program_type, kind=kind).first()
            if template is None:
                setup = NEW_JOB[kind]
                template = SupportJobTemplate(
                    program_type=program_type, kind=kind, role=setup["role"],
                    required_training=Training.objects.filter(code=setup["training"]).first(),
                    counts_towards=setup["counts_towards"], sort_order=setup["sort_order"],
                )
                self.counts["jobs new to a program type"] += 1
            template.anchor = (
                SupportJobTemplate.Anchor.START if row["Starts from"].strip().lower().startswith("first")
                else SupportJobTemplate.Anchor.END
            )
            template.offset_days = int(row["Days after (minus = before)"])
            template.duration_days = max(1, int(row["Lasts (days)"]))
            template.seats = first_number(row["Ishangas needed"]) or 1
            template.opt_in = row["Staffing system"].strip().lower().startswith("opt-in")
            template.on_days = listed_days(row.get("Notes / corrections"))
            template.save()
            self.counts["sheet rows applied"] += 1

    # ------------------------------------------------------------- the IE seats

    def ie_types(self):
        return ProgramType.objects.filter(category__code="IE")

    def ie_seat_templates(self):
        sps = Training.objects.filter(code="SPS").first()
        for program_type in self.ie_types():
            if program_type.name.upper().startswith("IEO"):
                gone, _ = program_type.slot_templates.filter(role="conducting").delete()
                self.counts["IEO Conducting templates removed"] += gone
                supporting = list(program_type.slot_templates.filter(role="supporting"))
                for template in supporting:
                    template.pool, template.opt_in, template.is_required = "part_time", False, False
                    template.save()
                for n in range(len(supporting), IEO_SUPPORTING):
                    SlotTemplate.objects.create(
                        program_type=program_type, role="supporting", required_training=sps,
                        is_required=False, pool="part_time", opt_in=False, sort_order=1 + n,
                    )
                    self.counts["IEO Supporting templates added"] += 1
                continue
            supporting = list(program_type.slot_templates.filter(role="supporting").order_by("sort_order", "pk"))
            if not supporting:
                supporting = [SlotTemplate.objects.create(
                    program_type=program_type, role="supporting", required_training=sps,
                    is_required=False, sort_order=1,
                )]
            first = supporting[0]
            first.pool, first.opt_in = "full_time", False
            first.save()
            if not any(t.opt_in for t in supporting[1:]):
                SlotTemplate.objects.create(
                    program_type=program_type, role="supporting", required_training=first.required_training or sps,
                    is_required=False, pool="part_time", opt_in=True, sort_order=first.sort_order + 1,
                )
                self.counts["IE extra Supporting templates added"] += 1

    def quarter_types(self):
        updated = Setting.objects.filter(key="quarter-plan-types", value="IE 4D").update(value=DEFAULT_TYPES)
        self.counts["quarter plan widened to all IE but IEO"] += updated

    # ------------------------------------------------------- programs from today

    def future_programs(self):
        today = timezone.localdate()
        programs = (
            Program.objects.filter(end_date__gte=today, part_of__isnull=True)
            .exclude(status=Program.Status.CANCELLED)
            .select_related("program_type__category")
        )
        with_jobs = set(SupportJobTemplate.objects.values_list("program_type_id", flat=True))
        for program in programs:
            if program.program_type_id in with_jobs:
                self.jobs_of(program)
            if support.is_ie(program):
                self.ie_seats(program)

    def jobs_of(self, program):
        made = support.create_jobs(program)
        self.counts["jobs added to programs"] += len(made)
        support.follow_dates(program)
        for job in program.support_jobs.all():
            template = support.template_for(job)
            if template is None:
                continue
            before = job.seats.count()
            after = support.set_seats(job, template.seats)
            if after != before:
                self.counts["job seat counts changed"] += 1
            job.seats.update(pool="part_time", opt_in=template.opt_in)

    def ie_seats(self, program):
        seats = program.teacher_slots.filter(support_job__isnull=True)
        if support.is_ieo(program):
            for seat in seats.filter(role="conducting"):
                if support.is_free(seat) and not seat.assignments.exists():
                    seat.delete()
                    self.counts["IEO Conducting seats removed"] += 1
            supporting = list(seats.filter(role="supporting"))
            TeacherSlot.objects.filter(pk__in=[s.pk for s in supporting]).update(pool="part_time", opt_in=False)
            sps = Training.objects.filter(code="SPS").first()
            top = max([s.sort_order for s in seats] or [0])
            for n in range(len(supporting), IEO_SUPPORTING):
                TeacherSlot.objects.create(
                    program=program, role="supporting", required_training=sps, is_required=False,
                    pool="part_time", opt_in=False, sort_order=top + 1 + n,
                )
                self.counts["IEO Supporting seats added"] += 1
            return
        supporting = list(seats.filter(role="supporting").order_by("sort_order", "pk"))
        if not supporting:
            return
        first = supporting[0]
        if first.pool != "full_time" or first.opt_in:
            first.pool, first.opt_in = "full_time", False
            first.save(update_fields=["pool", "opt_in"])
        if not any(s.opt_in for s in supporting[1:]):
            TeacherSlot.objects.create(
                program=program, role="supporting", required_training=first.required_training,
                is_required=False, pool="part_time", opt_in=True,
                sort_order=max(s.sort_order for s in seats) + 1,
            )
            self.counts["IE extra Supporting seats added"] += 1
