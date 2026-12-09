# Go-live fixes

The to-do list from the go-live review of 8 Dec 2026. Work through it one session at a time.
Each session below is sized for one fresh chat.

**How to start a session:** say *"Open docs/go-live-fixes.md and do Session F."*

**How to finish a session:** tick the items done, write the date and the commit next to the
session heading, and update "Where we are" at the top. When a session is finished, shrink it
to a short note under **Done** at the bottom.

---

## Where we are

Sessions A to E are done and released as **`v1.0`** on `main` (8 Dec 2026). From now on,
work on `main`. The `part-time-integration` branch is finished and can be ignored.

| Session | What | State |
|---|---|---|
| A–E | Bugs, safe sending, day one, server safety, clean data, merge | **done 2026-12-08** (`v1.0`) — see **Done** below |
| F | Put it on a server | **next** — needs four decisions from Praful |
| G | Before adding the other 22 regions | to do |
| — | Good to have | any time |

Data gaps are **not** on this list. The *Data to fill – Nov 2026* workbook covers them.

---

## Rules for every session

- **Back up first.** Copy `db.sqlite3` into `backups/` before any change to the data.
  Name it `db.sqlite3.backup-before-session-X`. Those backups stay out of git (`.gitignore`).
- **Test first.** Write a test that shows the problem, watch it fail, then fix it. Run the whole
  suite at the end: `.venv/Scripts/python.exe manage.py test core` (665 tests, about
  15 minutes). Save the output to a file and read the `Ran … / OK` lines: piping it into
  `tail` hides them and hides a failure.
- **Never send real messages from the laptop.** Don't run `send_due_notifications` (without
  `--dry-run` or `--queue-only`) or `circulate_brief` on the real database.
- **`.env` holds the real Telegram bot token.** Most tests swap in a fake token, but check
  that any new test that touches Telegram uses `override_settings(TELEGRAM_BOT_TOKEN=...)`.
- **The laptop's `.env` keeps `DEBUG=True`**, so Praful can keep testing there. The server
  must have `DEBUG=False`; the app refuses to start there with unsafe settings (D1).
- **Line numbers below were right on 8 Dec 2026.** Search for the function name if they have moved.
- Talk to Praful in plain words. Ask one question at a time.

---

## Session F — Put it on a server

**Needs decisions from Praful first. Ask one at a time:**

1. Which host: Railway or Render, about $5 a month (the plan in `docs/roadmap.md`)?
2. Which database: managed Postgres, such as Neon or Supabase free tier?
3. Which email: a Google Workspace account, or an email service (Brevo, Postmark, Amazon SES)?
4. Which web address (domain)?

Then:

- [ ] **F1. Deploy setup in the repo.**
  - A `Procfile` or platform config: `gunicorn config.wsgi`, `collectstatic`, `migrate` on
    release.
  - The scheduler: `send_due_notifications` every 5 minutes. Each message is claimed before
    it is sent (B1), so two runs that overlap don't send twice.
  - Use a shared cache (Django's database cache). Today the cache is per web worker, so
    the sign-in link limit (C4) and the login lockout (D5) count per worker, not in total.
- [ ] **F2. Move the data to Postgres.**
  - It has never been tested on Postgres.
  - Run the test suite against a Postgres database.
  - Move the data with `dumpdata` / `loaddata` (natural keys, leave out contenttypes and
    sessions), and compare row counts table by table.
- [ ] **F3. Backups.** Automatic daily database backups. Do one test restore and write the steps
  into `docs/admin-guide.md` §10 "Personal data and backups" (it says backups are
  "somebody's job").
- [ ] **F4. Email setup.**
  - Set up SPF, DKIM and DMARC for the sending domain, so mail doesn't land in spam.
  - Add a Reply-To address a person actually reads.
  - Set `daily-email-cap` a little under the chosen account's daily limit (C3; now 450).
  - Set `BEHIND_PROXY=True` on the host, so sign-in limits see real visitor addresses (C4).
  - Set `ADMINS` and, if wanted, `HEALTHCHECK_URL` (B4; both in `.env.example`).
  - Use a new, long `SECRET_KEY` on the server, never the laptop's (D1 checks this).
- [ ] **F5. Telegram on the server.** Run `set_telegram_webhook` once, with the webhook secret
  set (D4 makes it required). **Never run `run_telegram_bot` on the laptop after that.** The
  poller deletes the webhook when it starts (`run_telegram_bot.py:59`) and silently breaks the
  server bot. Add this warning to `docs/telegram-setup.md`.
- [ ] **F6. First run and pilot.**
  - Follow `docs/admin-guide.md` §6.12 "The first time messages go out" (C6).
  - Invite a small group of teachers first, and watch the message log closely for two
    weeks (`docs/how-to-work-with-claude.md`, section 8).

---

## Session G — Before adding the other 22 regions

Not needed for a Delhi/UP-only start. This is probably two or three sessions.

- [ ] **G1. Speed up the heavy pages.**
  - Measured on Delhi/UP alone:

    | Page | Database queries | Time |
    |---|---|---|
    | `/ishangas/` | 1,015 | 1.8 s |
    | `/plan/year/` | 906 | 1.6 s |
    | `/reports/` | 465 | |
    | `/` (dashboard) | 381 | |
    | `/slots/<id>/` | 192 | |
    | `/staffing/` | 173 | |

  - With 23 regions, the admin's pages would grow about 20 times.
  - Main causes:
    - `Setting.get` (`models/notifications.py:273`) makes 2 queries per call, about 329 times a
      page. Cache settings once per request.
    - Per-teacher queries in `progress.py:165,181,293,301` and `reports.py:160-162`.
    - Per-program queries in `lifecycle.slot_facts` (`lifecycle.py:69-79`) and
      `Program.filled_slot_count` (`models/programs.py:134,140`).
    - Per-slot queries in `views.py:933`.
  - `plan_year` (`views.py:1728`) has no region filter for admins. Add one, defaulting to the
    admin's own region.
  - `/staffing/` quietly stops at 200 seats (`views.py:926`). Add pages, or say "showing 200 of N".
  - Add `assertNumQueries` tests so it stays fast.
- [ ] **G2. Onboarding a region without a developer.**
  - There are no screens for regions, centres, venues, people, teachers, trainings or logins;
    it is all back office.
  - Every import tool is hard-coded to Delhi/UP (`import_programs.py:355`,
    `apply_final_mappings.py:33`).
  - *Fix:* a region Excel template (centres, people, teachers and their trainings), plus an
    importer that takes `--region` and works like `import_sheet` (dry run first, refuse to guess).
  - Make `import_programs` take a `--region` too.
  - **Ask Praful** whether regional admins should add their own teachers on screen instead.

---

## Good to have (any time)

- [ ] **History of changes.** Record who cancelled a program, who changed its dates, venue,
  settings or targets. Today only seat changes are logged (`StaffingEvent`).
- [ ] **Undo a cancel.** `lifecycle.cancel` (`lifecycle.py:244`) withdraws every placement, and
  setting the status back doesn't restore them.
- [ ] **Safer delete.** Block deleting a program that has placements or feedback; cancel it instead.
- [ ] **Date changes and open invitations.** When dates move, only accepted people are asked to
  reconfirm (`editing.py:138-148`). Pending invitations keep the old dates and deadline. Re-send
  them with the new dates and a new deadline.
- [ ] **Resend briefs.** `briefing.py:680` skips a program once anyone got its brief, so people
  missed in an outage never get it.
- [ ] **Duplicate guards.** `Person.email` and phone are not unique (`models/people.py:10-14`).
  Warn on duplicates in the back office. The back office also allows duplicate programs (bulk
  add warns, the back office doesn't).
- [ ] **Downloads.**
  - Add an Excel or CSV download of the program schedule and of the teacher list.
  - Add a UTF-8 BOM to the CSVs (`reports.py:180`), so Hindi shows correctly in Excel.
- [ ] **Small name leaks across regions.**
  - The centre rep's phone lookup error names a teacher from any region (`editing.py:49-53`).
  - Teachers with no region are visible to every region (`access.py:135`). That is a design
    choice; the data import should give everyone a region.
- [ ] **Personal data in git.** The database and workbooks (names, emails, phones) are in the private
  repo and its history. Long term: move them out of git, and keep them only in server backups.
- [ ] **Faster email runs.** Reuse one SMTP connection per sending run, not one per email.
  Speed only; sending is safe without it (left over from B1).
- [ ] **Move `/admin/`** to a less obvious address. The address is typed into about ten
  templates, and the login lockout (D5) already covers the risk. Only if wanted.
- [ ] **Not built yet:** venue suggestions (`Venue.suits` in `models/places.py:141` is never used),
  the weekly program-by-program view on Plan (`docs/next prompts.txt`), Google sign-in, and
  WhatsApp (`channels/whatsapp.py`, waiting on approval).
- [ ] **Tidy.** `.agents/` and `.claude/` hold duplicate copies of the same skills.

---

## Done

All five sessions were built on 8 Dec 2026 and released together as commit `e4feba0`,
tag **`v1.0`**. The full detail of each is in that commit and in the earlier copy of this
file in git history.

**Still true from these sessions:**

- The `TEST-SANDBOX` database (`backups/db.sqlite3.TEST-SANDBOX`) is far behind: its last
  migration is `0011`. Run `migrate` after swapping it in.
- The test logins `praful.cr` and `praful.teacher` are gone. To test as a centre rep or a
  teacher again, make a fresh twin login, and remove it before real use.
- With `DEBUG=True` the laptop shows Django's detailed error pages, not the new ones.
- To unlock a locked-out login: wait 15 minutes, sign in with a link, or restart the app.

**A — Three bugs.**
- The importer no longer deletes other regions' programs (`delete_what_the_sheet_covers`).
- Invitations close no sooner than 12 hours away, and never after the program's first day
  (`Invitation.compute_deadline`).
- Telegram connect and invite only reach teachers in your own region (`access.teachers_for`).

**B — Make sending safe** (`core/notify.py`, `core/channels/`; migration `0031`).
- Each message is claimed before it is sent, so nothing goes twice.
- Failed sends are retried at 5, 15, 45, 135 and 405 minutes, then marked Failed.
- Out-of-date messages are *called off*, with the reason.
- Admins get one email a day about failures; `HEALTHCHECK_URL` pings an outside monitor.
- Email has a 20-second time limit.
- A teacher who blocks the bot is unlinked; Telegram's "slow down" is obeyed.

**C — No flood on day one** (migration `0032`; Praful chose 60 days and one summary per rep).
- Venue reminders look 60 days ahead, as one summary per centre rep.
- The import doesn't announce old "now weblisted" news.
- A daily email limit (`daily-email-cap`, 450), with urgent messages first.
- Sign-in links: one per person per 5 minutes, 10 an hour per internet address.
- Missed days (up to 3) are made up on the next run.
- The first real run is written up in `docs/admin-guide.md` §6.12.

**D — Server safety settings.**
- The app refuses to start on a server with unsafe settings (`config/safety.py`).
- New 404 and 500 error pages.
- HTTPS settings; logins last 3 days; sign-in links last 4 hours.
- The Telegram webhook secret is required.
- Login lockout: 5 wrong passwords per username, or 20 per internet address, lock password
  sign-in for 15 minutes (`core/lockout.py`).

**E — Clean the database, merge the branch.**
- Test logins and all 43 old sign-in sessions removed; the database file compacted.
- Out-of-date docs fixed: README (open call), admin guide (database in git, backups, test
  count), `docs/to-do copy.md` (weblist warning is built).
- `main` fast-forwarded, tagged `v1.0`, pushed.
