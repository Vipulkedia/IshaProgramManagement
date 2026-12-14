"""Excel downloads of the program schedule and the teacher list.

Each download is exactly what the screen shows under the same filters — every page of
it, not just the one on screen — so nobody gets more than they could already read. Excel
rather than CSV, because Excel opens a CSV in the computer's own code page and turns
Hindi names into question marks; an .xlsx carries its own encoding.
"""

import io
import re

from django.http import HttpResponse
from django.utils import timezone
from openpyxl import Workbook
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter

from . import reports

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def workbook(title, headers, rows):
    """One sheet: a bold header row that stays put while scrolling, then the rows."""
    book = Workbook()
    sheet = book.active
    sheet.title = title[:31]
    sheet.append(headers)
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    sheet.freeze_panes = "A2"
    widths = [len(h) for h in headers]
    for row in rows:
        sheet.append(row)
        # Text starting with "=" would be saved as a formula. Keep it as plain text, so
        # nothing typed into a name or note can run when the file is opened.
        for cell in sheet[sheet.max_row]:
            if isinstance(cell.value, str) and cell.value.startswith("="):
                cell.data_type = "s"
        for i, value in enumerate(row):
            widths[i] = max(widths[i], min(len(str(value or "")), 60))
    for i, width in enumerate(widths, start=1):
        sheet.column_dimensions[get_column_letter(i)].width = width + 2
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def response(name, data):
    stamp = timezone.localdate().isoformat()
    safe = re.sub(r"[^A-Za-z0-9-]+", "-", name).strip("-")
    reply = HttpResponse(data, content_type=XLSX)
    reply["Content-Disposition"] = f'attachment; filename="{safe}-{stamp}.xlsx"'
    return reply


PROGRAM_HEADERS = [
    "Start", "End", "Program", "Category", "Region", "Centre", "Venue", "Language",
    "Status", "Seats filled", "Teachers confirmed", "Weblisted", "Web link",
]


def program_rows(programs):
    for program in programs:
        yield [
            program.start_date,
            program.end_date,
            program.type_label,
            program.program_type.category.name,
            program.region.name if program.region_id else "",
            program.centre.name if program.centre_id else "Region-wide or online",
            program.venue.name if program.venue_id else "",
            program.language.name if program.language_id else "",
            program.get_status_display(),
            program.staffing_summary,
            "; ".join(reports.confirmed_on(program)),
            "yes" if program.weblisted_at else "",
            program.event_link,
        ]


def programs(queryset):
    rows = list(program_rows(queryset.select_related("region")))
    return response("programs", workbook("Programs", PROGRAM_HEADERS, rows))


TEACHER_HEADERS = [
    "Name", "Email", "Phone", "Commitment", "Serving region", "Home centre", "City",
    "Trainings", "Languages", "Programs", "Active",
]


def teacher_rows(teachers):
    for teacher in teachers:
        person = teacher.person
        yield [
            person.full_name,
            person.email,
            person.whatsapp_number,
            teacher.get_commitment_display(),
            teacher.serving_region.name if teacher.serving_region_id else "",
            teacher.home_centre.name if teacher.home_centre_id else "",
            teacher.current_city,
            ", ".join(t.name for t in teacher.trainings.all()),
            ", ".join(language.name for language in teacher.languages.all()),
            getattr(teacher, "n_assignments", ""),
            "yes" if teacher.is_active else "no",
        ]


def teachers(queryset):
    rows = list(teacher_rows(queryset))
    return response("teachers", workbook("Teachers", TEACHER_HEADERS, rows))
