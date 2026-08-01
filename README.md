# Yoga Program Management

Scheduling and program management for the Isha Foundation's Delhi/UP region — the
program catalog, centres and venues, the Ishanga and Hatha Yoga Teacher roster, the
teacher invitation cycle, milestone deadlines, and attendance.

Currently at **Phase 1**: the database, the admin back office, and the migration from
the region's existing workbook. See [docs/roadmap.md](docs/roadmap.md) for what comes next.

## Running it on your machine

You need Python 3.11 or newer. Nothing else — no database to install, no server to set up.

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows;  source .venv/bin/activate on Mac/Linux
pip install -r requirements.txt

python manage.py migrate         # builds the database (SQLite file, db.sqlite3)
python manage.py seed_reference  # trainings, categories, stages, deadline rules, settings
python manage.py createsuperuser # your login
python manage.py runserver
```

Then open http://127.0.0.1:8000/ and sign in. The admin back office is at `/admin/`.

## The screens

| Page | What it is for |
|---|---|
| `/` | **What's due** — the board. Milestones grouped by stage, overdue first, with one-click "mark done". Only shows programs that have not yet happened |
| `/programs/` | Every program, filterable by status, category, centre, and free text |
| `/programs/<id>/` | One program: milestones, teacher slots, day-wise attendance, registration figures |
| `/teachers/` | The roster, filterable by training and home centre; flags teachers with no email |

Theme colours and fonts are all defined at the top of [static/css/app.css](static/css/app.css) —
approximated from isha.sadhguru.org and easy to replace with official brand values.
The interface is English only; Hindi appears solely as program data.

## Loading the region's workbook

```bash
python manage.py import_sheet "Program Schedule - Delhi-UP Apr'26-Apr'27.xlsx" --dry-run
```

Always dry-run first. It imports nothing and prints two lists: what it *would* import,
and what needs a human decision — duplicate centre spellings, teacher names it could
not match, rows with no real centre. Read that list, fix what you can in the workbook,
then run it again without `--dry-run`.

The importer refuses to guess. If a schedule cell says "Akash Pandey" and the roster
has "Akash Kumar", it reports the mismatch rather than assigning the wrong person.

## Checking the import landed

```bash
python manage.py check_import "Program Schedule - Delhi-UP Apr'26-Apr'27.xlsx"
python manage.py check_import "...xlsx" --sample 10   # print records beside their source row
```

Reads the workbook and the database side by side and separates three different things:
rows that were **lost** (a bug — there should never be any), rows the importer refused
to guess at and are **waiting for a decision**, and blanks the **workbook itself never
had**. It changes nothing and can be run as often as you like.

It proves nothing was lost. It cannot prove everything was understood, because it reads
the workbook with the importer's own code — a column read wrongly would be read wrongly
twice. `--sample` exists for that: it prints database records next to their raw workbook
cells so a person can compare them by eye.

## Filling in what the workbook could not supply

Venue details, teacher requirements per program type, and languages are not in the old
workbook, so they come in through fill-in worksheets rather than by hand:

```bash
python manage.py make_worksheets      # writes migration-worksheets/*.csv
# open them in Excel or Google Sheets, fill in, save as CSV
python manage.py load_worksheets --dry-run
python manage.py load_worksheets
```

Rows are pre-filled with a best guess wherever one can be made, so the job is checking
rather than typing. The loader validates every value and reports anything it cannot
understand with its row number — a typo in one row never spoils the rest.

## Where things are

| Path | What |
|---|---|
| [CONTEXT.md](CONTEXT.md) | The vocabulary. Read this first — it defines Ishanga, Training, Program, Session, and the rest |
| [docs/schema.md](docs/schema.md) | The database design and why it is shaped this way |
| [docs/sheet-analysis.md](docs/sheet-analysis.md) | What the region's workbook contains and every data problem found in it |
| [docs/roadmap.md](docs/roadmap.md) | The seven build phases |
| [docs/interview-notes.md](docs/interview-notes.md) | Every requirement decision and why it was made |
| [docs/adr/](docs/adr/) | The two decisions that would be expensive to reverse |
| `core/models/` | The domain, split by area: people, places, catalog, programs, workflow, process, notifications |
| `core/admin.py` | The back-office screens |
| `core/management/commands/` | `seed_reference`, `import_sheet`, `check_import`, `make_worksheets`, `load_worksheets` |

## How teacher eligibility works

Two hard gates, both in [core/models/people.py](core/models/people.py):

**Training.** The progression SPS → Satsang Ishanga → IE Ishanga *cascades* — an IE
Ishanga is automatically qualified for Satsang and SPS work, so the roster only records
the highest rung reached. IE formats (IEC, 4D, 7D...), add-ons (Guru Pooja, Shoonya) and
Hatha Yoga certification are checked *exactly* and never cascade.

**Language.** A teacher must be trained in the program's language.

Geography is deliberately not a filter. Teachers travel, so nearby teachers sort first
but distant ones are never hidden.

## Deploying later

Set `DATABASE_URL` and Django switches from SQLite to Postgres with no code change.
See [.env.example](.env.example) for every setting the server needs.
