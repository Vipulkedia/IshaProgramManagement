"""Data to fill - Dec 2026 - remaining.xlsx: only what is still missing (14 Dec 2026)."""
from datetime import date
import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation
from core import models as m
from core.autoplan import people

OUT = "data/Data to fill - Dec 2026 - remaining.xlsx"
TODAY = date(2026, 12, 14)
HEAD = PatternFill("solid", fgColor="1F4E78")
EXAMPLE = PatternFill("solid", fgColor="E2EFDA")
YELLOW = PatternFill("solid", fgColor="FFF2CC")
WRAP = Alignment(wrap_text=True, vertical="top")

old = openpyxl.load_workbook("data/Data to fill - Dec 2026.xlsx")["Lists"]
lists = {old.cell(1, c).value: [old.cell(r, c).value for r in range(2, old.max_row + 1) if old.cell(r, c).value]
         for c in range(1, old.max_column + 1)}
lists["ActiveChoice"] = ["Full time teacher now", "Still part time", "Not active"]
lists["Active"] = ["Active", "Not active"]

wb = openpyxl.Workbook()
start = wb.active
start.title = "Start here"


def tab(title, heading, help_text, columns, widths, hidden_id=False):
    ws = wb.create_sheet(title)
    ws.cell(1, 1, heading).font = Font(b=True, sz=14)
    ws.cell(2, 1, help_text).alignment = WRAP
    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=len(columns))
    ws.row_dimensions[2].height = 75
    for i, (name, width) in enumerate(zip(columns, widths), start=1):
        c = ws.cell(4, i, name)
        c.fill, c.font, c.alignment = HEAD, Font(b=True, sz=10, color="FFFFFF"), WRAP
        ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = width
    if hidden_id:
        ws.column_dimensions["A"].hidden = True
    return ws


def row(ws, r, values, fill_from=None, example=False):
    for i, v in enumerate(values, start=1):
        c = ws.cell(r, i, v)
        c.font, c.alignment = Font(sz=10, color="595959" if example else None), WRAP
        if example:
            c.fill = EXAMPLE
        elif fill_from and i >= fill_from:
            c.fill = YELLOW


def pick(ws, col, first, last, list_name):
    letter = openpyxl.utils.get_column_letter(list(lists).index(list_name) + 1)
    dv = DataValidation(type="list", formula1=f"Lists!${letter}$2:${letter}${len(lists[list_name]) + 1}", allow_blank=True)
    ws.add_data_validation(dv)
    dv.add(f"{col}{first}:{col}{last}")


# 1. Teachers to complete
ws = tab("Teachers to complete", "Teachers to complete",
         "You chose Keep for these 9 people. The app found them on the program schedules, so it has only their first name. "
         "Please fill in what you know. Trainings: list them with commas, e.g. SPS, Satsang. Highest training date = the date "
         "of their highest training. Leave a cell empty if you don't know.",
         ["ID", "Name in the app", "Where the app has them", "Full name (if different)", "Phone (WhatsApp)", "Email",
          "Home centre", "City they live in", "Languages they teach in", "Trainings (comma list)", "Highest training date", "Notes"],
         [6, 18, 40, 22, 16, 28, 16, 18, 18, 26, 14, 30], hidden_id=True)
row(ws, 5, [None, "Example: Asha", "IE 4D, 16 Apr 2026, South Delhi (conducting)", "Asha Sharma", "+91 98100 00000",
            "asha@example.com", "South Delhi", "Saket, Delhi", "Hindi, English", "Satsang", "2023-08-01", None], example=True)
r = 6
for pk in [121, 125, 123, 133, 130, 119, 131, 122, 132]:
    t = m.Teacher.objects.get(person_id=pk)
    where = "\n".join(
        f"{a.teacher_slot.program.type_label}, {a.teacher_slot.program.start_date:%d %b %Y}, "
        f"{a.teacher_slot.program.centre.name if a.teacher_slot.program.centre_id else 'no centre'} ({a.teacher_slot.get_role_display().lower()})"
        for a in m.Assignment.objects.filter(teacher=t, withdrawn_at__isnull=True).select_related(
            "teacher_slot__program__program_type", "teacher_slot__program__centre").order_by("teacher_slot__program__start_date")
    ) or "No programs"
    row(ws, r, [pk, t.person.full_name.strip(), where] + [None] * 9, fill_from=4)
    r += 1
pick(ws, "G", 6, r - 1, "Centres")
ws.freeze_panes = "C6"

# 2. Checks
ws = tab("Checks", "Checks",
         "You wrote 'will update later' for these, and Ghaziabad still has no rep. One-word answers are fine.",
         ["ID", "Who / what", "What we have", "Question", "Your answer", "Notes"], [6, 24, 50, 40, 30, 30], hidden_id=True)
checks = [
    (139, "Ayush Jain", "Home centre South Lucknow, but lives in Noida.", "Which centre?", "Centres"),
    (120, "Aryan Mishra", "Note says 'Moved to ashram full time'.", "Full time teacher now, still part time, or not active?", "ActiveChoice"),
    (145, "Harshit Bhalla", "Note says 'In Europe'. No email.", "Still active for Delhi/UP? (Email in Notes, please.)", "Active"),
    (173, "Vaibhav Dixit", "Note says 'Coimbatore'.", "Still active for Delhi/UP?", "Active"),
    (None, "Ghaziabad centre rep", "Ghaziabad has no centre rep.", "Who is it? Name, phone and email in Notes.", None),
]
for i, (pk, who, have, question, choice) in enumerate(checks, start=5):
    row(ws, i, [pk, who, have, question, None, None], fill_from=5)
    if choice:
        pick(ws, "E", i, i, choice)

# 3. Weekday available (optional)
pool = [t for t in people.pool(m.Region.objects.get(name="Delhi/UP"))
        if t.is_part_time and t.training_records.filter(training__code="SATSANG").exists()] if hasattr(m.Teacher, "is_part_time") else None
if pool is None:
    pool = [t for t in people.pool(m.Region.objects.get(name="Delhi/UP"))
            if t.commitment == "part_time" and t.training_records.filter(training__code="SATSANG").exists()]
pool.sort(key=lambda t: ((t.home_centre.name if t.home_centre_id else "zz"), t.person.full_name))
ws = tab("Weekday available", "Optional, when you have it: Satsang Ishangas free on weekdays?",
         "Ekadashi often falls on a weekday and runs all day. The plan asks people free on weekdays first, so nobody has to "
         "take a day off work. On weekends it spares them. Choose Yes (free on most weekdays: retired, not in a full-time job, "
         "student with free days) or No. Leave it empty if you don't know. A coordinator can also tick this on each teacher's page.",
         ["ID", "Name in the app", "Home centre", "Phone", "Free on weekdays?", "Notes"], [6, 26, 18, 18, 18, 40], hidden_id=True)
row(ws, 5, [None, "Example: Asha", "South Delhi", "+91 98xxxxxxxx", "Yes", "Retired, free any day"], example=True)
r = 6
for t in pool:
    row(ws, r, [t.person_id, t.person.full_name, t.home_centre.name if t.home_centre_id else "", t.person.whatsapp_number,
                "Yes" if t.free_on_weekdays else None, None], fill_from=5)
    r += 1
pick(ws, "E", 6, r - 1, "YesNo")
ws.freeze_panes = "C6"
weekday_count = len(pool)

# 4. Devi and Shivanga (optional)
coming = m.Program.objects.filter(program_type__category__name="Devi", start_date__gte=TODAY).exclude(status="cancelled") \
    .select_related("program_type", "centre").order_by("start_date")[:6]
listing = "; ".join(f"{p.type_label} {p.start_date:%d %b %Y} ({p.centre.name if p.centre_id else 'online'})" for p in coming)
ws = tab("Devi and Shivanga", "Optional, when you have it: who holds Devi Sevaka or Shivanga?",
         "Nobody in the app holds these two trainings yet. Devi programs need a Devi Sevaka to conduct. Shivanga Initiation and "
         f"Shivanga Spurthi need Shivanga. Coming up: {listing or 'none listed'}. One row per person per training. "
         "Someone not in the app yet? Add their phone and email too.",
         ["Full name", "Training", "Date trained (if known)", "Phone (only if new)", "Email (only if new)", "Notes"],
         [26, 16, 18, 18, 30, 36])
row(ws, 5, ["Example: Asha Sharma", "Devi Sevaka", "2024-02-10", None, None, None], example=True)
for r in range(6, 36):
    row(ws, r, [None] * 6, fill_from=1)
pick(ws, "B", 6, 35, "DeviShivanga")
ws.freeze_panes = "A6"

# Lists
ls = wb.create_sheet("Lists")
for c, (name, values) in enumerate(lists.items(), start=1):
    ls.cell(1, c, name).font = Font(b=True)
    for r, v in enumerate(values, start=2):
        ls.cell(r, c, v)

# Start here
lines = [
    ("Data to fill - Dec 2026 - remaining", Font(b=True, sz=14)),
    (None, None),
    ("Thank you for the December sheet. It is loaded. This one has only what is still missing.", None),
    (None, None),
    ("How to fill it:", Font(b=True)),
    ("  - Fill the YELLOW cells only. Grey-green rows are examples. Leave them as they are.", None),
    ("  - Some cells have a drop-down list. Click the cell to see it.", None),
    ("  - Leave a cell empty if you don't know.", None),
    (None, None),
    ("The tabs:", Font(b=True)),
    ("  1. Teachers to complete - 9 people you chose to keep. The app has only their first name.", None),
    ("  2. Checks - 4 people you marked 'will update later', and the Ghaziabad rep.", None),
    (f"  3. Weekday available (optional) - {weekday_count} Satsang Ishangas: free on weekdays?", None),
    ("  4. Devi and Shivanga (optional) - who holds these two trainings.", None),
    (None, None),
    ("Do not rename the tabs or move the columns. Hidden ID columns let the app read the sheet back.", None),
]
for i, (text, font) in enumerate(lines, start=1):
    c = start.cell(i, 1, text)
    if font:
        c.font = font
start.column_dimensions["A"].width = 110

wb.save(OUT)
print("saved", OUT, "| teachers 9 | checks", len(checks), "| weekday", weekday_count, "| devi coming", len(coming))
