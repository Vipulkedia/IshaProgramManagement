"""Load the region's filled "Data to fill" sheet and the trainings file (Dec 2026).

What it reads:

- ``data/Data to fill - Nov 2026 updated.xlsx``: Teachers, Default seats, IE support jobs,
  People and roles, Questions (answers only), Lists (new centres).
- ``data/teacher-training.csv``: one row per teacher per training. "Latest Training
  Date" on the Teachers tab is the date of the person's highest training.

What it does, in order. The plan with the reasons is ``docs/data-absorb-plan-dec-2026.md``.

1. Adds the new centres and the Shivanga training.
2. Teachers: updates rows by hidden ID, matches new rows to people already in the app,
   adds the rest, sets trainings, training dates, active or not. Satsang Ishangas start
   experienced: only Satsang trained from now on is "newly trained".
3. Catalog: seats, trainings, renames, retirements, IEW into IEC-W, Guru Purnima into
   Guru Purnima Celebration, removes the types that never happen regionally.
4. Programs from today on: empty seats follow the new defaults; supporting is never
   required; seats with somebody in them are left alone; past programs untouched.
5. Support jobs: the new IE 4D practice correction support job.
6. People and roles: logins, centre representatives, step owners.

``--dry-run`` does it all and rolls back. For a practice run against a copy of the
database, point ``SQLITE_PATH`` at the copy instead and run it for real there.
Run it again safely: every step looks before it writes.
"""

import csv
import re
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from core import models, monitoring, support

SHEET = "data/Data to fill - Nov 2026 updated.xlsx"
TRAININGS = "data/teacher-training.csv"
DELHI_UP = "Delhi/UP"

NEW_CENTRES = ["Karnal", "Sonipat", "Panipat", "Meerut"]

# Values in "Home centre" that are not a centre. The place stays as the city.
NOT_A_CENTRE = {"ashram", "dehradun", "(not needed: full time)", ""}

# Notes that mean the person is not active for this region.
INACTIVE_NOTES = re.compile(r"\b(in ?active|not in region)\b", re.I)

# Answers from the Questions tab, decided by the region.
# Q1: Britty Baby is part time and inactive, being out of the region.
INACTIVE_BY_ANSWER = {"britty baby": "Out of the region (Questions tab, Q1, Dec 2026)."}

# Default seats tab: program types that leave the catalog (user, 2026-12-12).
RETIRE = [
    "Kashi Krama", "Gramotsavam", "Isha Vidhya Marathon", "Media/Influencer Retreat",
    "Prithvi Prem Seva", "Rally for Rivers Day", "World Nature Conservation Day", "World Soil Day",
]
# Merged into another type: (from, into, make the moved programs Wave).
MERGE = [("IEW", "IEC", True), ("Guru Purnima", "Guru Purnima Celebration", False)]
# Removed with their programs: they do not happen at regional level.
REMOVE = ["Ishanga Training", "Satsang Training", "Ecstasy of Enlightenment"]

# The one program type where a newly trained Satsang Ishanga is monitored.
MONITORED = "Monthly Satsang"

# The new support job (IE support jobs tab). It needs SPS: an assumption, asked on the
# Dec 2026 sheet's Checks tab.
IE4D_CORRECTION = dict(
    kind=models.JobKind.IE4D_PRACTICE_CORRECTION, anchor="end", offset_days=0, duration_days=1,
    seats=1, participants_per_ishanga=0, role="practice_correction", sort_order=9,
)

# People and roles: the sheet's role words -> Login role.
LOGIN_ROLES = {
    "admin": models.Login.Role.ADMIN,
    "staffing coordinator": models.Login.Role.STAFFING,
    "pt program and staffing coordinator": models.Login.Role.STAFFING,
    "ishanga nurturing coordinator": models.Login.Role.NURTURING,
}
# The PT coordinator staffs part-time work only until that role is built.
PT_ROLE = "pt program and staffing coordinator"
PT_CATEGORY = "SADHANA_SUPPORT"

# The same person under another spelling on the step-owner rows.
NAME_ALIASES = {"dakshith thakur": "dakshit thakur"}

INVISIBLE = dict.fromkeys(map(ord, "⁠‬‪​‎‏﻿"), None)


def clean(value):
    if value is None:
        return ""
    if isinstance(value, (datetime, date)):
        return value
    return re.sub(r"\s+", " ", str(value).translate(INVISIBLE)).strip()


def key(name):
    return clean(name).lower()


def phone(value):
    """+91 and ten digits, from however the sheet wrote it. "" if there is none."""
    digits = re.sub(r"\D", "", clean(value) if not isinstance(value, (int, float)) else str(int(value)))
    if len(digits) == 10:
        return "+91" + digits
    if len(digits) == 12 and digits.startswith("91"):
        return "+" + digits
    return ("+" + digits) if digits else ""


def last10(value):
    return re.sub(r"\D", "", value or "")[-10:]


def email(value):
    text = clean(value).replace(" ", "")
    if text and "@" not in text and text.endswith(".sadhguru.org"):
        text = text[: -len(".sadhguru.org")] + "@sadhguru.org"  # himani.rathore.sadhguru.org
    return text


def email_rank(address):
    """Which address to keep as the main one: sadhguru.org (Google sign-in), then
    ishafoundation.org, then a personal one."""
    address = address.lower()
    return 2 if address.endswith("@sadhguru.org") else 1 if address.endswith("@ishafoundation.org") else 0


def as_date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return None


class Command(BaseCommand):
    help = "Load the filled Data to fill sheet (Dec 2026) and the trainings file."

    def add_arguments(self, parser):
        parser.add_argument("--file", default=SHEET)
        parser.add_argument("--trainings", default=TRAININGS)
        parser.add_argument("--dry-run", action="store_true", help="Do everything, then roll back.")

    # ------------------------------------------------------------------ report

    def count(self, what, n=1):
        self.counts[what] += n

    def note(self, heading, line):
        self.notes[heading].append(line)

    def report(self):
        out = self.stdout.write
        for heading in self.order:
            rows = [(k, v) for k, v in self.counts.items() if k.startswith(heading + ":")]
            notes = self.notes.get(heading, [])
            if not rows and not notes:
                continue
            out(self.style.MIGRATE_HEADING(f"\n{heading}"))
            for k, v in rows:
                out(f"  {k.split(':', 1)[1].strip()}: {v}")
            for line in notes:
                out(f"    - {line}")

    # ------------------------------------------------------------------ main

    def handle(self, *args, **options):
        import openpyxl

        path, csv_path = Path(options["file"]), Path(options["trainings"])
        for p in (path, csv_path):
            if not p.exists():
                raise CommandError(f"Cannot find {p.resolve()}")
        self.book = openpyxl.load_workbook(path, data_only=True)
        self.today = timezone.localdate()
        self.counts, self.notes = defaultdict(int), defaultdict(list)
        self.order = ["Centres", "Trainings", "Teachers", "Catalog", "Programs ahead",
                      "Support jobs", "Settings", "Logins", "Centre representatives",
                      "Step owners", "Still to check"]
        self.region = models.Region.objects.get(name=DELHI_UP)
        self.trainings_by_name = {}
        self.made_people = set()

        try:
            with transaction.atomic():
                self.centres()
                self.new_trainings()
                self.teachers(csv_path)
                self.catalog()
                self.programs_ahead()
                self.support_jobs()
                self.settings()
                self.logins()
                self.centre_reps()
                self.step_owners()
                if options["dry_run"]:
                    raise _RollBack()
        except _RollBack:
            self.report()
            self.stdout.write(self.style.WARNING("\nDry run: everything above was rolled back."))
            return
        self.report()
        self.stdout.write(self.style.SUCCESS("\nLoaded."))

    # ------------------------------------------------------------------ sheet helpers

    def table(self, tab, header_row=4):
        """The tab's rows under its header, as dicts by heading. Blank rows dropped."""
        ws = self.book[tab]
        heads = [clean(c.value) for c in ws[header_row]]
        rows = []
        for number, cells in enumerate(ws.iter_rows(min_row=header_row + 1, values_only=True), header_row + 1):
            row = {h: v for h, v in zip(heads, cells) if h}
            if any(clean(v) for v in row.values()):
                row["_row"] = number
                rows.append(row)
        return rows

    # ------------------------------------------------------------------ 1. reference

    def centres(self):
        self.centre_by_name = {c.name.lower(): c for c in models.Centre.objects.all()}
        for name in NEW_CENTRES:
            if name.lower() not in self.centre_by_name:
                self.centre_by_name[name.lower()] = models.Centre.objects.create(
                    name=name, city=name, region=self.region
                )
                self.count("Centres: added")
                self.note("Centres", f"{name} (Delhi/UP)")

    def new_trainings(self):
        shivanga, made = models.Training.objects.get_or_create(
            code="SHIVANGA",
            defaults=dict(
                name="Shivanga", kind=models.Training.Kind.STANDALONE,
                description="Leads Shivanga Initiation and Shivanga Spurthi.",
            ),
        )
        if made:
            self.count("Trainings: added")
            self.note("Trainings", "Shivanga (standalone)")
        self.trainings_by_name = {t.name.lower(): t for t in models.Training.objects.all()}

    def training(self, label):
        label = key(label)
        if label in {"", "not applicable", "any", "na"}:
            return None
        found = self.trainings_by_name.get(label)
        if found is None:
            raise CommandError(f"Unknown training on the sheet: {label!r}")
        return found

    # ------------------------------------------------------------------ 2. teachers

    def teachers(self, csv_path):
        held = defaultdict(list)
        with open(csv_path, encoding="utf-8-sig") as handle:
            for line in csv.DictReader(handle):
                who, what = key(line.get("Teacher")), clean(line.get("Training"))
                if who and what:
                    held[who].append(self.training(what))

        roster = {t.pk: t for t in models.Teacher.objects.select_related("person")}
        by_name = {key(t.person.full_name): t for t in roster.values()}
        persons_by_name = defaultdict(list)
        for person in models.Person.objects.all():
            persons_by_name[key(person.full_name)].append(person)
        persons_by_email = {p.email.lower(): p for p in models.Person.objects.exclude(email="")}

        for row in self.table("Teachers"):
            name = clean(row.get("Full name"))
            if not name or name.lower().startswith("example"):
                continue
            teacher = self.find_teacher(row, roster, by_name, persons_by_name, persons_by_email)
            self.update_teacher(teacher, row, held.get(key(name), []))

    def find_teacher(self, row, roster, by_name, persons_by_name, persons_by_email):
        name = clean(row.get("Full name"))
        if row.get("ID"):
            teacher = roster.get(int(row["ID"]))
            if teacher is None:
                raise CommandError(f"Teachers row {row['_row']}: no teacher with ID {row['ID']}")
            self.count("Teachers: updated by ID")
            return teacher
        teacher = by_name.get(key(name))
        if teacher is None:
            starts = [t for k, t in by_name.items() if k.startswith(key(name) + " ")]
            teacher = starts[0] if len(starts) == 1 else None
        if teacher is not None:
            self.count("Teachers: new rows matched to a teacher already in the app")
            self.note("Teachers", f"{name} = {teacher.person.full_name} (already in the app; merged)")
            return teacher
        address = email(row.get("Email")).lower()
        person = persons_by_email.get(address) if address else None
        if person is None:
            same = persons_by_name.get(key(name), [])
            person = same[0] if len(same) == 1 else None
        if person is not None and not hasattr(person, "teacher"):
            self.count("Teachers: existing people made teachers")
            self.note("Teachers", f"{name}: already in the app as {person.full_name}, now a teacher too")
        else:
            person = models.Person.objects.create(full_name=name)
            self.made_people.add(person.pk)
            self.count("Teachers: added")
        teacher = models.Teacher.objects.create(person=person)
        by_name[key(name)] = teacher
        return teacher

    def update_teacher(self, teacher, row, trainings):
        person = teacher.person
        name = clean(row.get("Full name"))
        if person.full_name != name and person.pk in self.made_people:
            person.full_name = name
        new_phone = phone(row.get("Phone (WhatsApp)"))
        if new_phone and new_phone != person.whatsapp_number:
            if person.whatsapp_number:
                self.note("Teachers", f"{name}: phone {person.whatsapp_number} -> {new_phone}")
            person.whatsapp_number = new_phone
            self.count("Teachers: phones set or changed")
        self.set_email(person, email(row.get("Email")), "Teachers")
        person.save()

        full_time = key(row.get("Full or part time")) == "full time"
        teacher.commitment = (
            models.Teacher.Commitment.FULL_TIME if full_time else models.Teacher.Commitment.PART_TIME
        )
        if key(row.get("Region they serve")) == DELHI_UP.lower():
            teacher.serving_region = self.region
        home = key(row.get("Home centre"))
        if full_time or home in NOT_A_CENTRE:
            teacher.home_centre = None
        elif home in self.centre_by_name:
            teacher.home_centre = self.centre_by_name[home]
        else:
            self.note("Still to check", f"{name}: home centre {row.get('Home centre')!r} is not a centre; left empty")
            teacher.home_centre = None
        city = clean(row.get("City they live in"))
        if city:
            teacher.current_city = city

        note = clean(row.get("Notes / corrections"))
        active = key(row.get("Still active?")) != "no"
        if note and INACTIVE_NOTES.search(note):
            active = False
        if key(name) in INACTIVE_BY_ANSWER:
            active = False
            note = note or INACTIVE_BY_ANSWER[key(name)]
        if active != teacher.is_active:
            self.count("Teachers: made inactive" if not active else "Teachers: made active")
            if not active:
                self.note("Teachers", f"{name} inactive ({note or 'Still active? = No'})")
        teacher.is_active = active
        if note and note not in teacher.notes:
            teacher.notes = (teacher.notes + "\n" if teacher.notes else "") + f"Data to fill, Dec 2026: {note}"
        teacher.save()

        languages = [key(part) for part in clean(row.get("Languages they teach in")).split(",") if key(part)]
        if languages:
            wanted = list(models.Language.objects.filter(name__iregex=r"^(" + "|".join(map(re.escape, languages)) + r")$"))
            if len(wanted) != len(languages):
                self.note("Still to check", f"{name}: a language not known to the app in {row.get('Languages they teach in')!r}")
            teacher.languages.set(wanted)

        self.set_trainings(teacher, name, trainings, as_date(row.get("Latest Training Date")))

    def set_email(self, person, new, heading):
        """Keep the organisation address as the main one; the other goes in the notes."""
        if not new or new.lower() == (person.email or "").lower():
            return
        old = person.email or ""
        if not old:
            person.email = new
            self.count(f"{heading}: emails set")
            return
        keep, other = (new, old) if email_rank(new) > email_rank(old) else (old, new)
        if keep != old:
            person.email = keep
            self.count(f"{heading}: emails changed to the organisation address")
        if other.lower() not in (person.notes or "").lower():
            person.notes = (person.notes + "\n" if person.notes else "") + f"Other email: {other}"

    def set_trainings(self, teacher, name, trainings, trained_on):
        have = {r.training_id: r for r in teacher.training_records.all()}
        if not trainings and not have:
            self.note("Still to check", f"{name}: no trainings")
        for training in trainings:
            if training.pk not in have:
                have[training.pk] = models.TeacherTraining.objects.create(teacher=teacher, training=training)
                self.count("Teachers: trainings added")
        extra = [r.training.name for pk, r in have.items() if pk not in {t.pk for t in trainings}]
        if trainings and extra:
            self.note("Still to check", f"{name}: the app also has {', '.join(extra)}, not in the trainings file; kept")
        if trained_on and have:
            records = list(have.values())
            top = max(records, key=lambda r: (r.training.kind == "ladder", r.training.rank or 0))
            if top.trained_on != trained_on:
                top.trained_on = trained_on
                top.save(update_fields=["trained_on"])
                self.count("Teachers: training dates set")
        # Only Satsang has a newly trained stage, and only for people trained from now on.
        if teacher.is_newly_trained() and not teacher.experienced_override:
            teacher.experienced_override = True
            teacher.save(update_fields=["experienced_override"])
            self.count("Teachers: Satsang Ishangas starting as experienced")

    # ------------------------------------------------------------------ 3. catalog

    def catalog(self):
        types = {t.pk: t for t in models.ProgramType.objects.select_related("category")}
        categories = {c.name.lower(): c for c in models.ProgramCategory.objects.all()}
        in_sheet = set()
        for row in self.table("Default seats"):
            if not row.get("ID"):
                continue
            pt = types.get(int(row["ID"]))
            if pt is None:
                raise CommandError(f"Default seats row {row['_row']}: no program type {row['ID']}")
            in_sheet.add(pt.pk)
            self.apply_type(pt, row, categories)

        by_name = {t.name: t for t in models.ProgramType.objects.all()}
        for name in RETIRE:
            pt = by_name.get(name)
            if pt and pt.is_active:
                if pt.programs.exists():
                    raise CommandError(f"{name} has programs; it was meant to have none.")
                pt.is_active = False
                pt.save(update_fields=["is_active"])
                self.count("Catalog: retired")
                self.note("Catalog", f"retired: {name}")
        for old, new, wave in MERGE:
            source, target = by_name.get(old), by_name.get(new)
            if source is None:
                continue
            moved = source.programs.update(program_type=target, **({"is_wave": True} if wave else {}))
            source.delete()
            self.count("Catalog: merged")
            self.note("Catalog", f"{old} -> {new}{' (Wave = yes)' if wave else ''}: {moved} programs moved, {old} removed")
        for name in REMOVE:
            pt = by_name.get(name)
            if pt is None:
                continue
            gone = [f"{p.start_date:%d %b %Y} {p.centre or p.region}" for p in pt.programs.all()]
            taken = models.Assignment.objects.filter(teacher_slot__program__program_type=pt).count()
            if taken:
                raise CommandError(f"{name}: {taken} placements; not removing it.")
            pt.programs.all().delete()
            pt.delete()
            self.count("Catalog: removed with their programs")
            self.note("Catalog", f"removed: {name} ({'; '.join(gone) or 'no programs'})")
        left = [t.name for pk, t in types.items()
                if pk not in in_sheet and t.name not in RETIRE + REMOVE + [m[0] for m in MERGE]
                and models.ProgramType.objects.filter(pk=pk).exists()]
        for name in left:
            self.note("Catalog", f"kept as it is, with no teachers: {name}")

    def apply_type(self, pt, row, categories):
        name = clean(row.get("Program type"))
        if name and name != pt.name:
            self.note("Catalog", f"renamed: {pt.name} -> {name}")
            self.count("Catalog: renamed")
            pt.name = name
        category = categories.get(key(row.get("Category")))
        if category and category.pk != pt.category_id:
            self.note("Catalog", f"{pt.name}: category {pt.category.name} -> {category.name}")
            self.count("Catalog: category changed")
            pt.category = category
        mode = key(row.get("addn info"))
        if mode == "online":
            pt.counts_towards = models.ProgramType.CountsTowards.ONLINE
        elif mode == "offline":
            pt.counts_towards = models.ProgramType.CountsTowards.IN_PERSON
        note = clean(row.get("Notes / corrections"))
        if note and not pt.mapping_note:
            pt.mapping_note = note[:200]
        pt.review_pending = False
        pt.monitor_new_satsang = pt.name == MONITORED
        pt.save()

        wanted = []
        conducting = row.get("Conducting: how many")
        n = int(conducting) if isinstance(conducting, (int, float)) else 0
        for _ in range(n):
            wanted.append(("conducting", self.training(row.get("Conducting: training needed")), True))
        if key(row.get("Supporting: how many")).startswith("flexible"):
            wanted.append(("supporting", self.training(row.get("Supporting: training needed")), False))
        before = [(s.role, s.required_training_id, s.is_required) for s in pt.slot_templates.all()]
        after = [(r, t.pk if t else None, req) for r, t, req in wanted]
        if before != after:
            pt.slot_templates.all().delete()
            for order, (role, training, required) in enumerate(wanted):
                models.SlotTemplate.objects.create(
                    program_type=pt, role=role, required_training=training,
                    is_required=required, sort_order=order,
                )
            self.count("Catalog: default seats changed")
            self.note("Catalog", f"{pt.name}: {self.describe(before)} -> {self.describe(after)}")

    def describe(self, seats):
        names = {t.pk: t.name for t in models.Training.objects.all()}
        if not seats:
            return "no seats"
        return ", ".join(
            f"{role.replace('_', ' ')}{' (' + names[t] + ')' if t else ''}{'' if req else ' nice-to-have'}"
            for role, t, req in seats
        )

    # ------------------------------------------------------------------ 4. programs ahead

    def programs_ahead(self):
        ahead = models.Program.objects.filter(start_date__gte=self.today).exclude(
            status__in=["cancelled", "completed"]
        ).select_related("program_type")
        made_optional = models.TeacherSlot.objects.filter(
            program__in=ahead, role="supporting", support_job__isnull=True, is_required=True
        ).update(is_required=False)
        self.count("Programs ahead: supporting seats made nice-to-have", made_optional)

        templates = defaultdict(list)
        for t in models.SlotTemplate.objects.all():
            templates[t.program_type_id].append(t)
        for program in ahead:
            changed = self.reseat(program, templates[program.program_type_id])
            if changed:
                self.count("Programs ahead: programs whose empty seats changed")
            if monitoring.sync(program):
                self.count("Programs ahead: monitor seats added")

    def reseat(self, program, wanted):
        changed = False
        for role in ("conducting", "supporting", "practice_correction"):
            want = [t for t in wanted if t.role == role]
            seats = list(program.teacher_slots.filter(role=role, support_job__isnull=True).order_by("sort_order", "pk"))
            held = [s for s in seats if not support.is_free(s)]
            empty = [s for s in seats if support.is_free(s)]
            for seat, template in zip(held, want):
                who = seat.assigned_teacher or getattr(seat.invitations.filter(
                    status__in=["draft", "pending"]).first(), "teacher", None)
                if template.required_training and who and not who.qualifies_for(template.required_training):
                    self.note("Still to check", f"{program}: {who} is on the {role} seat but does not hold "
                              f"{template.required_training.name}, which it now needs; left in place")
            room = max(0, len(want) - len(held))
            for seat in empty[room:]:
                seat.delete()
                changed = True
                self.count(f"Programs ahead: empty {role.replace('_', ' ')} seats removed")
            for seat, template in zip(empty[:room], want[len(held):]):
                if seat.required_training_id != template.required_training_id or seat.is_required != template.is_required:
                    seat.required_training_id = template.required_training_id
                    seat.is_required = template.is_required
                    seat.save(update_fields=["required_training", "is_required"])
                    changed = True
                    self.count(f"Programs ahead: empty {role.replace('_', ' ')} seats changed")
            for template in want[len(held) + len(empty[:room]):]:
                models.TeacherSlot.objects.create(
                    program=program, role=role, required_training_id=template.required_training_id,
                    is_required=template.is_required, sort_order=template.sort_order,
                )
                changed = True
                self.count(f"Programs ahead: {role.replace('_', ' ')} seats added")
            if role == "practice_correction" and held:
                self.note("Still to check", f"{program}: {len(held)} practice correction seat(s) with somebody in them; kept")
        return changed

    # ------------------------------------------------------------------ 5. support jobs

    def support_jobs(self):
        ie4d = models.ProgramType.objects.get(name="IE 4D")
        sps = models.Training.objects.get(code="SPS")
        _, made = models.SupportJobTemplate.objects.get_or_create(
            program_type=ie4d, kind=IE4D_CORRECTION["kind"],
            defaults={**{k: v for k, v in IE4D_CORRECTION.items() if k != "kind"}, "required_training": sps},
        )
        if made:
            self.count("Support jobs: job templates added")
            self.note("Support jobs", "IE 4D practice correction support: last day, 1 day, 1 seat, SPS")
        for program in models.Program.objects.filter(program_type=ie4d, end_date__gte=self.today).exclude(
            status__in=["cancelled", "completed"]
        ):
            for job in support.create_jobs(program):
                self.count(f"Support jobs: {job.label} added to IE 4D programs ahead")

    # ------------------------------------------------------------------ settings

    def settings(self):
        if models.Setting.objects.filter(key=monitoring.SETTING).exists():
            return
        models.Setting.put(
            monitoring.SETTING, "yes",
            "A newly trained Satsang Ishanga conducting a Monthly Satsang gets an experienced "
            "monitor (Satsang or higher) until marked experienced. yes or no.",
        )
        self.count("Settings: added")
        self.note("Settings", f"{monitoring.SETTING} = yes")

    # ------------------------------------------------------------------ 6. people and roles

    def roles_rows(self):
        """People and roles: the role rows (top), then the step-owner rows (below 'Step')."""
        ws = self.book["People and roles"]
        top, steps, in_steps = [], [], False
        for number, cells in enumerate(ws.iter_rows(min_row=5, values_only=True), 5):
            first = clean(cells[0])
            if first == "Step":
                in_steps = True
                continue
            if not first or first == "Who owns each step" or first.startswith("The person alerted"):
                continue
            (steps if in_steps else top).append((number, [c for c in cells]))
        return top, steps

    def person(self, name, address="", number="", centre=None):
        """Find somebody by email, then phone, then exact name, then (for a centre rep)
        an old rep of the same centre saved under a handle; else add them."""
        name = clean(name)
        address, number = email(address), phone(number)
        if key(name) in NAME_ALIASES:
            name_key = NAME_ALIASES[key(name)]
        else:
            name_key = key(name)
        found = None
        if address:
            found = models.Person.objects.filter(email__iexact=address).first()
        if found is None and number:
            tail = last10(number)
            found = next(
                (p for p in models.Person.objects.exclude(whatsapp_number="")
                 if last10(p.whatsapp_number) == tail and p.pk not in self.made_people),
                None,
            )
            if found is not None and key(found.full_name) != name_key and hasattr(found, "teacher"):
                self.note("Still to check", f"{name}: same phone as teacher {found.full_name}; treated as the same person")
        if found is None:
            same = [p for p in models.Person.objects.all() if key(p.full_name) == name_key]
            found = same[0] if len(same) == 1 else None
        if found is None and centre is not None:
            found = self.old_rep(centre, name)
        heading = {"reps": "Centre representatives", "steps": "Step owners"}.get(self._heading, "Logins")
        if found is None:
            found = models.Person.objects.create(full_name=name)
            self.made_people.add(found.pk)
            self.count(f"{heading}: people added")
            self.note(heading, f"new person: {name}")
        elif (key(found.full_name) != name_key and not hasattr(found, "teacher")
              and not key(found.full_name).startswith(name_key + " ")):
            # Not a teacher, so the Teachers tab does not own their name: the sheet's wins,
            # unless the old one is the same name, only fuller ("Tanushree Dwivedi").
            self.note(heading, f"renamed {found.full_name!r} -> {name!r}")
            found.full_name = name
        if number and not found.whatsapp_number:
            found.whatsapp_number = number
        self.set_email(found, address, heading)
        found.save()
        return found

    def old_rep(self, centre, name):
        """An old representative of this centre saved under a handle ("Shalinitandon46",
        "Nimai95"): the only one whose name or email holds this person's first name."""
        first = re.sub(r"[^a-z]", "", key(name).split(" ")[0])
        if len(first) < 4:
            return None
        hits = []
        for link in models.CentreCoordinator.objects.filter(
            centre=centre, kind=models.CentreCoordinator.Kind.REPRESENTATIVE
        ).select_related("person"):
            if link.person_id in self.made_people:
                continue
            handle = re.sub(r"[^a-z]", "", key(link.person.full_name) + (link.person.email or "").split("@")[0].lower())
            if first in handle:
                hits.append(link.person)
        return hits[0] if len(hits) == 1 else None

    def logins(self):
        self._heading = "logins"
        top, _ = self.roles_rows()
        User = get_user_model()
        pt_types = list(models.ProgramType.objects.filter(category__code=PT_CATEGORY, is_active=True))
        for number, cells in top:
            role_word = key(cells[0])
            if role_word not in LOGIN_ROLES or not clean(cells[2]):
                continue
            person = self.person(cells[2], cells[3], cells[4])
            role = LOGIN_ROLES[role_word]
            login = models.Login.objects.filter(person=person).select_related("user").first()
            if login is None:
                username = (person.email or "").lower() or f"person-{person.pk}"
                if User.objects.filter(username__iexact=username).exists():
                    username = f"person-{person.pk}"
                user = User(username=username, email=person.email or "")
                user.set_unusable_password()
                user.save()
                login = models.Login(user=user, person=person, role=role)
                login.save()
                self.count("Logins: added")
                self.note("Logins", f"{person.full_name}: {login.get_role_display()} (new)")
            elif login.role != role:
                was = login.get_role_display()
                login.role = role
                login.save()
                self.count("Logins: role changed")
                self.note("Logins", f"{person.full_name}: {was} -> {login.get_role_display()}")
            if role in models.Login.TICKED_REGIONS:
                login.regions.add(self.region)
            if role_word == PT_ROLE:
                login.program_types.set(pt_types)
                self.note("Logins", f"{person.full_name}: staffing limited to Sadhana Support (part-time) programs until the PT coordinator role is built")

    def centre_reps(self):
        self._heading = "reps"
        top, _ = self.roles_rows()
        named = defaultdict(set)
        for number, cells in top:
            if key(cells[0]) != "centre representative":
                continue
            centre = self.centre_by_name.get(key(cells[1]))
            if centre is None:
                raise CommandError(f"People and roles row {number}: no centre {cells[1]!r}")
            if not clean(cells[2]):
                self.note("Still to check", f"{centre.name}: no representative named; the old ones are kept")
                continue
            person = self.person(cells[2], cells[3], cells[4], centre=centre)
            _, made = models.CentreCoordinator.objects.get_or_create(
                person=person, centre=centre, kind=models.CentreCoordinator.Kind.REPRESENTATIVE
            )
            named[centre.pk].add(person.pk)
            if made:
                self.count("Centre representatives: added")
        for link in models.CentreCoordinator.objects.filter(
            kind=models.CentreCoordinator.Kind.REPRESENTATIVE, centre_id__in=list(named)
        ).select_related("person", "centre"):
            if link.person_id not in named[link.centre_id]:
                person = link.person
                self.note("Centre representatives", f"no longer a rep: {person.full_name} ({link.centre.name})")
                link.delete()
                self.count("Centre representatives: removed (the person stays in the app)")
                # Somebody who was only ever an old rep record (often a handle like
                # "Prakhar994" for a teacher already on the roster) is put to rest.
                if (not hasattr(person, "teacher") and not models.Login.objects.filter(person=person).exists()
                        and not person.centre_roles.exists() and not person.owned_stages.exists()
                        and person.is_active):
                    person.is_active = False
                    person.save(update_fields=["is_active"])
                    self.count("Centre representatives: old rep records with no other role made inactive")

    def step_owners(self):
        self._heading = "steps"
        _, steps = self.roles_rows()
        stages = {s.name.lower(): s for s in models.ProcessStage.objects.all()}
        categories = {c.name.lower(): c for c in models.ProgramCategory.objects.all()}
        for number, cells in steps:
            if not clean(cells[2]):
                continue
            stage, category = stages.get(key(cells[0])), categories.get(key(cells[1]))
            if stage is None or category is None:
                raise CommandError(f"People and roles row {number}: unknown step or category")
            person = self.person(cells[2], cells[3], cells[4])
            _, made = models.StageOwner.objects.get_or_create(
                program_category=category, process_stage=stage, region=self.region, person=person
            )
            if made:
                self.count("Step owners: set")
        empty = models.ProgramCategory.objects.exclude(stage_owners__isnull=False).values_list("name", flat=True)
        if empty:
            self.note("Step owners", "categories with no owner for any step: " + ", ".join(empty))


class _RollBack(Exception):
    """Raised to undo a dry run."""
