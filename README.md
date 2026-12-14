# Yoga Program Management

Scheduling and program management for the Isha Foundation's Delhi/UP region — the
program catalog, centres and venues, the Ishanga and Hatha Yoga Teacher roster, the
teacher invitation cycle, milestone deadlines, and attendance.

Currently at **Phase 5**: the database and back office, the coordinator screens, the
reminder engine, the teacher invitation cycle, My calendar for teachers, the part-time
monthly plan and the full-time quarter plan. A Telegram bot is built but **on hold**
(December 2026): for now everything goes by email and the app.
See [docs/roadmap.md](docs/roadmap.md) for what comes next.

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
| `/` | **What's due** — the board. Milestones grouped by stage, overdue first, with one-click "mark done". Only shows programs that have not yet happened — plus **Past — needs closing**, for programs whose last day went by without being weblisted |
| `/programs/` | Every program, filterable by status, category, centre, and free text |
| `/programs/add/` | **Add programs** — one, or the same program at many centres on many dates (specific dates, or every month / every week on a set day). Shows the full list, with clashes, before anything is saved |
| `/programs/<id>/` | One program: milestones, teacher slots, day-wise attendance, registration figures |
| `/staffing/` | **Slots with no teacher**, soonest first — the queue the invitation cycle is worked from |
| `/slots/<id>/` | One slot: everyone qualified, ranked, with the button that invites them |
| `/teachers/` | The roster, filterable by training and home centre; flags teachers with no email |
| `/teachers/<id>/` | One teacher: what they have coming up, what they have already taught, their trainings, languages and contact details, dates they have declared unavailable, and their Telegram connection |
| `/notifications/` | **Settings → Message log** — everything the system has queued, sent, or could not deliver, with the reason |
| `/settings/` | **Settings** (admins) — every reminder and timing in plain words, and **Message templates**: each message's wording for email and for Telegram |
| `/my/` | **My programs** — a teacher's own page: invitations waiting on them, what is coming up and who else is on it, what they have taught |
| `/my/dates/` | **My dates** — a teacher taps days on a calendar, or types a range. Full-time teachers mark days **away**; part-time teachers mark days they are **free** |
| `/programs/<id>/details/` | **Venue & details** — the centre representative's screen: hall, address, map link, capacity, dates, language, enrolment meeting, two coordinators, support email, and session timings where the program type allows |
| `/sign-in/` | Ask for a one-tap sign-in link by email or Telegram. No password needed |
| `/reply/<token>/…` | The accept and decline links in an invitation. **No sign-in** — see below |
| `/reconfirm/<token>/…` | "The dates changed — can you still come?" Yes keeps the place; No frees it. **No sign-in** |

The interface is English only; Hindi appears solely as program data.

## Who can sign in

Every login has one role. Each person sees only the pages and the programs their role
covers; a program outside it simply does not exist for them.

| Role | Can | Sees |
|---|---|---|
| **Admin** | Everything, including the back office, the message log and other people's logins | Every program |
| **Staffing coordinator** | Pick teachers, send invitations, follow up, circulate the brief | The program types and centres they are given — none ticked means all |
| **Centre representative** | Look after their own centre's programs | Their own centre, read from their centre representative record |
| **Teacher** | See their own programs and answer invitations | Only the programs they are on |
| **Custom** | Whatever the admin ticks: add, edit (which includes staffing), delete | The program types and centres the admin picks |

Admins make logins in the back office under **Logins**: pick the person, pick the role,
save. Teachers need no one to make theirs — anybody on the roster who asks for a sign-in
link gets a teacher login on the spot.

Most volunteers sign in with a **link** rather than a password: they type their email at
`/sign-in/`, or send `/signin` to the Telegram bot, and tap what arrives. A link works
once and lapses after 4 hours. A sign-in lasts 3 days. **Only teachers can be signed in by Telegram.** A chat
is tied to a person by a connection link that a coordinator may have passed on by hand,
which is proof enough to see one teacher's own programs and not enough for a login that
changes other people's; everyone else's link goes by email. The rules are in [core/models/access.py](core/models/access.py)
and are applied in one place, [core/access.py](core/access.py).

Answering an invitation never needs a login. A teacher taps a button in Telegram or a
link in an email; the unguessable token in that link is the authorisation. Asking a
volunteer to sign in first to answer one question would lose more replies than it would
protect.

## The look

Modelled on the [Inner Engineering programme page](https://isha.sadhguru.org/in/en/inner-engineering-pc),
since that is the flagship programme and the clearest statement of Isha's visual language.

**Colours are taken, not guessed.** Every hex in the theme block at the top of
[static/css/app.css](static/css/app.css) appears in isha.sadhguru.org's own stylesheets —
saffron `#cf4520`, warm paper `#faf7f0`, stone `#e4ded4`, sand `#d4c9b4`, gold `#cca146`,
ink `#28231e`. The palette is entirely warm; there is no cool grey anywhere in it, which is
what gives Isha's pages their particular calm. Change a value there and it changes everywhere.

| Asset | Where it lives | Used by |
|---|---|---|
| `static/img/isha-logo.svg` | vector, from the official logo pack | tab icon, masthead, footer |
| `static/img/isha-logo-light.svg` | same file, white fill for dark panels | login panel, admin header |
| `static/img/sadhguru.png` | transparent cut-out | login panel, dashboard hero |

One logo file throughout — the light variant is the same artwork with the fill inverted, not a
different mark. `fill` is inherited in SVG, so setting it on the root recolours every path
except the orange accent, which carries its own.

**Fonts are deliberately still system defaults.** Isha uses the Fedra family, licensed from
Typotheque; those files cannot be copied into this project, and a web-font licence is normally
tied to named domains. Swapping `--sans` and `--serif` in the theme block is the only change
needed once a licensed or substitute face is chosen.

The back office is themed to match. Django 5 publishes its whole admin palette as CSS
variables, so [static/css/admin.css](static/css/admin.css) rebrands it by redefining them
rather than by fighting its stylesheet. Dark mode is recoloured warm rather than switched off.

## Loading the region's workbook

```bash
python manage.py import_sheet "data/program-schedules/Program Schedule - Delhi-UP Apr'26-Apr'27.xlsx" --dry-run
```

Always dry-run first. It imports nothing and prints two lists: what it *would* import,
and what needs a human decision — duplicate centre spellings, teacher names it could
not match, rows with no real centre. Read that list, fix what you can in the workbook,
then run it again without `--dry-run`.

The importer refuses to guess. If a schedule cell says "Akash Pandey" and the roster
has "Akash Kumar", it reports the mismatch rather than assigning the wrong person.

## Checking the import landed

```bash
python manage.py check_import "data/program-schedules/Program Schedule - Delhi-UP Apr'26-Apr'27.xlsx"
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

## Applying the region's corrected mappings

The first import had to guess at a lot: which category a program belonged to, which
training it needed, which places were centres and which were halls. The region sent
those guesses back corrected in **Final mappings.xlsx**. One command applies it:

```bash
python manage.py apply_final_mappings --dry-run   # report, then roll back
python manage.py apply_final_mappings
```

It is idempotent, so run it again whenever the region sends an updated workbook — they
will, because a number of rows are still marked **TBR**, to be reviewed by the regional
coordinator. It ends by printing everything still unanswered; the same list, with more
detail, is in [docs/open-mapping-questions.md](docs/open-mapping-questions.md).

Decisions that came from the coordinator in conversation rather than from a cell in the
sheet are named tables at the top of `core/management/commands/apply_final_mappings.py`,
each with the reason it says what it says.

## Filling in what neither workbook supplies

Venue details, and any centre or program that turns up without a home later on, come in
through fill-in worksheets:

```bash
python manage.py make_worksheets      # writes data/migration-worksheets/*.csv
# open them in Excel or Google Sheets, fill in, save as CSV
python manage.py load_worksheets --dry-run
python manage.py load_worksheets
```

Rows are pre-filled with a best guess wherever one can be made, so the job is checking
rather than typing. The loader validates every value and reports anything it cannot
understand with its row number — a typo in one row never spoils the rest.

## Reminders, invitations, and the Telegram bot

Nothing is sent until one command runs, so this is the one thing that must be scheduled —
every five minutes is plenty:

```bash
python manage.py send_due_notifications
python manage.py send_due_notifications --dry-run    # what is queued and due, sends nothing
```

It does three things. First it brings every program's status up to date — that is how a
weblisted program becomes Completed the morning after its last day. Then it sweeps the
whole database working out which messages *ought* to exist — stage-due alerts to their owners, program reminders at 28/14/7/3/1 days,
nudges on unanswered invitations, invitations past their deadline. If the command did not
run for a day or two, this sweep also sends the reminders those days missed, up to three
days late; the very first run makes up nothing. Then it sends whatever has come due,
urgent messages (sign-in links, invitations) first. Both halves are safe to repeat: every queued message carries a key
describing what it is *about*, so a second sweep queues nothing twice, and every message
is claimed before it is sent, so two runs that overlap send it once. No message queue,
no worker, no Redis.

When a send breaks — the mail server is down, the day's quota is used up — the message is
tried again after 5 minutes, then 15, 45, 135 and 405, and marked **Failed** after the
sixth try. "No email and no Telegram" is different: that is **Skipped** at once, because
trying again cannot help. A message that has gone out of date by the time it can go — a
reminder more than a day late, a nudge for an invitation already answered, anything
about a cancelled program — is **called off** with the reason rather than sent. Admins
get at most one email an hour listing what failed since the last one, with phone numbers
for anyone who could not be reached. If one of the daily sweeps breaks, the others still
run and the admins are told. `HEALTHCHECK_URL` (see `.env.example`) lets an outside
monitor notice if the sending run stops altogether, or if every send in it failed.

Email stops at the `daily-email-cap` setting (450 to start), counted over the last 24
hours the way Gmail counts it. The rest wait and are tried each hour (never between 10 pm
and 6 am) rather than failing; the last tenth is kept for urgent messages.

**On a laptop** (`DEBUG=True`) every email goes to one test inbox — `LAPTOP_EMAIL_TO`, or
the sending account itself — with the real person's address in the subject. Nobody real
is ever emailed from a laptop.

Every offset is a row in the `Setting` table. Admins change them on the **Settings**
screen (`/settings/`), in plain words, including switching pre-program reminders off.

**What every message says** lives in [core/wording.py](core/wording.py), one template per
message for email and one for Telegram. Admins rewrite them on **Settings → Message
templates** (`/settings/messages/`), with a live preview; until they do, the built-in
wording is used. Templates use fill-in words — `{name}`, `{program}`, `{dates}`,
`{role_word}` — that the system fills in, and a line whose fill-ins are all empty is
left out. A misspelt fill-in word is refused when the template is saved.

Most messages go out over **Telegram first and email second**, per person, whichever they
can be reached on. Two kinds are different on purpose. **Invitations and their nudges go
both ways at once** — Telegram, where a teacher will see it, and email, where they can
find it again. **Decline and no-reply alerts go by email only**, to the admins and to the
staffing coordinators who cover that program, because somebody has to act on them.

**Telegram is on hold** (December 2026): the `channel-order` setting is `email`, so
everything goes by email and the Telegram buttons are hidden. Setting it back to
`telegram,email` turns it on again. Setting up the bot is written out step by step in
**[docs/telegram-setup.md](docs/telegram-setup.md)**.

An invitation carries **Accept** and **Decline**: buttons inside Telegram, links inside
the email. Both land in the same place. A teacher can also send the bot `/schedule` for
what they have coming up, or `/away 12 Aug 2026 to 20 Aug 2026` to take themselves out of
consideration for some dates.

**Ishangas are placed on the Plan screen** (`/plan/`): one month and one program type
at a time, a row of seats per program. Placing somebody is a **draft** — nobody hears
anything until a coordinator presses **Send invite**, for one seat, for the ones they
tick, or for the whole month. Then it is an ordinary invitation with Accept and Decline.
Sadhana Support is staffed the same way. (The old first-to-pick "open call" was switched
off in November 2026.)

Choosing a teacher on the slot page **is** the invitation — there is no separate send
step. When a teacher declines or lets an invitation expire, the system **proposes** the
next name on the shortlist to whoever does the staffing, and stops. It never invites anybody by itself —
teacher selection is the one thing the region was clear should stay in human hands.

## Switching the invitation workflow on for the imported schedule

The old workbook recorded what was scheduled, not how it should be staffed, so most
imported programs have no teacher slots at all — and a program with no slots cannot be
staffed. Once slot templates and default languages are set on the program types:

```bash
python manage.py backfill_programs --dry-run
python manage.py backfill_programs
```

It only fills blanks — programs that already have slots, a language or milestones are left
alone — so it is safe to run again after every round of catalog tidying. Its output names
the program types still missing a template.

## Where things are

| Path | What |
|---|---|
| [docs/admin-guide.md](docs/admin-guide.md) | **Running the back office** — checking the data, adding programs and teachers, what deletes silently, what not to do. The handover document for whoever looks after the data |
| [docs/telegram-setup.md](docs/telegram-setup.md) | **Setting up the bot** — BotFather, connecting teachers, the server webhook, and what to check when it misbehaves |
| [CONTEXT.md](CONTEXT.md) | The vocabulary. Read this first — it defines Ishanga, Training, Program, Session, and the rest |
| [docs/open-mapping-questions.md](docs/open-mapping-questions.md) | **What the region has still to confirm** — the TBR trainings, the programs with no centre, and the guesses waiting to be corrected |
| [docs/schema.md](docs/schema.md) | The database design and why it is shaped this way |
| [docs/sheet-analysis.md](docs/sheet-analysis.md) | What the region's workbook contains and every data problem found in it |
| [docs/roadmap.md](docs/roadmap.md) | The seven build phases |
| [docs/interview-notes.md](docs/interview-notes.md) | Every requirement decision and why it was made |
| [docs/adr/](docs/adr/) | The two decisions that would be expensive to reverse |
| [data/](data/) | The region's workbooks — `Final mappings.xlsx`, the program schedules in `program-schedules/`, and the sheets sent out to fill. Input to the import commands; not deployed |
| `backups/` | A copy of the database taken before each big change (the name says which), plus the test sandbox. In git, not deployed. Copy `db.sqlite3` here before any data change |
| `delete/` | Old database copies and leftover files, safe to throw away. Not in git |
| `core/models/` | The domain, split by area: people, places, catalog, programs, workflow, process, notifications, access |
| `core/access.py` | Who may see and do what — every screen asks here |
| `core/signin.py` | Signing in with a one-tap link |
| `core/channels/` | The only code that knows what a Telegram chat id or an SMTP server is. One file per channel |
| `core/notify.py` | Who to tell, and when — the queueing sweeps and the sender |
| `core/wording.py` | What every message says, per channel — the built-in templates and the fill-in words |
| `core/inviting.py` | Ranking candidates, sending an invitation, and applying whatever answer comes back |
| `core/telegram_bot.py` | The bot's side of the conversation — one handler for both the webhook and the poller |
| `core/admin.py` | The back-office screens |
| `core/management/commands/` | `seed_reference`, `import_sheet`, `apply_final_mappings`, `check_import`, `make_worksheets`, `load_worksheets`, `backfill_programs`, `send_due_notifications`, `invite_to_telegram`, `run_telegram_bot`, `set_telegram_webhook` |

## How teacher eligibility works

Two hard gates, both in [core/models/people.py](core/models/people.py):

**Training.** The progression SPS → Satsang Ishanga → IE Ishanga *cascades* — an IE
Ishanga is automatically qualified for Satsang and SPS work, so the roster only records
the highest rung reached. IE formats (IEC, 4D, 7D...), add-ons (Guru Pooja, Shoonya) and
Hatha Yoga certification are checked *exactly* and never cascade.

**Language.** A teacher must be trained in the program's language.

Geography is deliberately not a filter. Teachers travel, so nearby teachers sort first
but distant ones are never hidden.

**Their own dates** sort, and only one kind blocks. A day a teacher has marked **away**
means they cannot be chosen for a program on it. A part-time teacher's **free** days only
move them up or down: free on every day of the program ranks with everyone else; no days
marked at all is shown lower, tagged *no dates given*; free days that miss this program
are lower still. Missing data never hides anybody.

## Deploying later

Set `DATABASE_URL` and Django switches from SQLite to Postgres with no code change.
See [.env.example](.env.example) for every setting the server needs.

`DEBUG` is off unless `.env` turns it on, and with it off the app **refuses to start**
until the server settings are real: a long random `SECRET_KEY`, the server's name in
`ALLOWED_HOSTS`, a real `DEFAULT_FROM_EMAIL`, an https `SITE_BASE_URL` and an
`EMAIL_HOST`. The message names what is missing ([config/safety.py](config/safety.py)).
A laptop's `.env` says `DEBUG=True` and needs none of them. Before going live, run
`python manage.py check --deploy` with the server's settings; it should find nothing.

Missing pages and crashes show the app's own pages ([templates/404.html](templates/404.html),
[templates/500.html](templates/500.html)). With `DEBUG=True` you see Django's detailed
pages instead.

The Telegram webhook accepts a post only with the secret in its address **and** in the
header Telegram sends. Wrong passwords are limited: see [core/lockout.py](core/lockout.py).
