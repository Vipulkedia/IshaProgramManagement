# Go-live fixes

The to-do list from the go-live review of 8 Dec 2026. Work through it one session at a time.
Each session below is sized for one fresh chat.

**How to start a session:** say *"Open docs/go-live-fixes.md and do Session F."*

**How to finish a session:** tick the items done, write the date and the commit next to the
session heading, and update "Where we are" at the top. When a session is finished, shrink it
to a short note under **Done** at the bottom.

---

## Where we are

Sessions A to E are done and released as **`v1.0`** (8 Dec 2026). The "good to
have" list was done on 9 Dec 2026. From now on, work on `main`.

| Session | What | State |
|---|---|---|
| A–E | Bugs, safe sending, day one, server safety, clean data, merge | **done 2026-12-08** (`v1.0`) — see **Done** below |
| — | Good to have | **done 2026-12-09** — see **Done** below |
| F | Put it on a server | **next** — needs four decisions from Praful |
| — | Whole-app review, 14 Dec 2026 | **built** (Batches 1–5) — see `docs/review-fixes-dec-2026.md`; not yet committed or merged |
| G | Before adding the other 22 regions | to do |
| — | Later | WhatsApp, once approved |

Data gaps are **not** on this list. The *Data to fill – Nov 2026* workbook covers them.

---

## Rules for every session

- **Back up first.** Copy `db.sqlite3` into `backups/` before any change to the data.
  Name it `db.sqlite3.backup-before-session-X`. Those backups stay out of git (`.gitignore`).
- **Test first.** Write a test that shows the problem, watch it fail, then fix it. Run the whole
  suite at the end: `.venv/Scripts/python.exe manage.py test core` (896 tests on 14 Dec
  2026, about 10 minutes). Save the output to a file and read the `Ran … / OK` lines: piping it into
  `tail` hides them and hides a failure.
- **Never send real messages from the laptop.** Don't run `send_due_notifications` (without
  `--dry-run` or `--queue-only`) or `circulate_brief` on the real database.
- **Commit and push when Praful says so**, then write the commit next to the session's note
  under **Done**.
- **`.env` holds the real Telegram bot token.** Most tests swap in a fake token, but check
  that any new test that touches Telegram uses `override_settings(TELEGRAM_BOT_TOKEN=...)`.
- **The laptop's `.env` keeps `DEBUG=True`**, so Praful can keep testing there. The server
  must have `DEBUG=False`; the app refuses to start there with unsafe settings (D1).
- **Code is named by function, not line number**, because line numbers go stale. Search for
  the name.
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
- [ ] **F4b. Before the data moves to the server** (from the 14 Dec review):
  - Delete the 7 preview logins (`preview.*`) and `preview-logins.txt`. Two are tied to
    real teachers (Gayatri, Mandeep) and one to a real centre rep.
  - Run `clearsessions` so no old login session travels with the data.
  - The shared cache in F1 must be in place **before** launch, not after: without it the
    login lockout counts per web worker.
  - Check which header the host puts the real visitor address in. If there is a CDN in
    front, `BEHIND_PROXY` may see the CDN's address for everybody, and one person's wrong
    passwords could lock out the whole site.
  - The server uses real email (`DEBUG=False`). On the laptop every email goes to one inbox
    (`core/mail.py`, `LAPTOP_EMAIL_TO`).
- [ ] **F5. Telegram on the server — ON HOLD (Praful, 14 Dec 2026).** For now the app and
  email carry everything: the `channel-order` setting is `email`. To switch Telegram back on,
  set it to `telegram,email`, then do the steps below. Run `set_telegram_webhook` once, with the webhook secret
  set (D4 makes it required). **Never run `run_telegram_bot` on the laptop after that.** The
  poller deletes the webhook when it starts (`telegram.delete_webhook()` in
  `run_telegram_bot.py`) and silently breaks the
  server bot. Add this warning to `docs/telegram-setup.md`.
- [ ] **F6. First run and pilot.**
  - Follow `docs/admin-guide.md` §6.12 "The first time messages go out" (C6).
  - Invite a small group of teachers first, and watch the message log closely for two
    weeks (`docs/how-to-work-with-claude.md`, section 8).
- [ ] **F7. Take the personal data out of git** (Praful chose: after the server is up).
  - The database and workbooks (names, emails, phones) are in the private repo and its
    history. Once F3's daily backups work and a test restore has passed, stop committing
    `db.sqlite3`, `backups/` and `data/*.xlsx` (add them to `.gitignore`, `git rm --cached`).
  - Ask Praful whether to also wipe them from history (a force-push that rewrites the repo).
  - Update `docs/admin-guide.md` §10 and the `.gitignore` notes to match.
- [ ] **F8. Google sign-in** (Praful chose: after the server). Needs the web address from
  decision 4 and a Google Cloud project for the sign-in keys.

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
    - `Setting.get` (`models/notifications.py`) makes 2 queries per call, about 329 times a
      page. Cache settings once per request.
    - Per-teacher queries in `progress.py` (`_live`, `_asked`, `for_teacher`) and in
      `reports.build` (the pull-outs, declined and feedback counts per Ishanga).
    - Per-program queries in `lifecycle.slot_facts` and `Program.filled_slot_count` /
      `is_fully_staffed` (`models/programs.py`).
    - Per-slot queries in the `staffing` view (`draft_in`, `inviting.best_free`, and the
      pending-invitation lookup for each slot).
  - `plan_year` (`views.py`) has no region filter for admins. Add one, defaulting to the
    admin's own region.
  - `/staffing/` quietly stops at 200 seats (the `[:200]` in the `staffing` view). Add pages,
    or say "showing 200 of N".
  - Add `assertNumQueries` tests so it stays fast.
- [ ] **G2. Onboarding a region without a developer.**
  - There are no screens for regions, centres, venues, people, teachers, trainings or logins;
    it is all back office.
  - Every import tool is hard-coded to Delhi/UP (`DELHI_UP` and `REGION_WIDE_LOCATION` in
    `import_programs.py`, `DELHI_UP` in `apply_final_mappings.py`).
  - *Fix:* a region Excel template (centres, people, teachers and their trainings), plus an
    importer that takes `--region` and works like `import_sheet` (dry run first, refuse to guess).
  - Make `import_programs` take a `--region` too.
  - **Ask Praful** whether regional admins should add their own teachers on screen instead.

---

## Done

**Good to have — 9 Dec 2026, commit `6114a0c`** (migration `0033`; tests in `core/tests_good_to_have.py`).
- **History of changes.** Cancelled, brought back, dates, venue, details, status set by
  hand and "marked completed" go into the program's History (`core/history.py`, new
  `StaffingEvent` kinds), with who and before → after. Settings changes are kept in
  `SettingChange` and shown under *Recent changes* on the Settings page.
- **Undo a cancel** (Praful chose "ask them again"). **Bring it back** on the program page,
  or set the status back in the back office (`lifecycle.restore`). Teachers the cancel freed
  who are still free get their seat back and a "back on — can you still come?" message;
  No frees the seat. Busy or away teachers are not put back. Reviews come back too.
- **Safer delete.** The back office refuses to delete a program with placements (even
  withdrawn), sent invitations, feedback, a headcount or a circulated brief.
- **Date changes and open invitations.** Unanswered invitations are sent again with the new
  dates and a new deadline (`inviting.resend_with_new_dates`).
- **Resend briefs.** The automatic brief run retries anyone it failed to reach
  (`BriefRecipient.tried_at`). People added later still wait for a coordinator.
- **Duplicate guards.** Back-office warnings (never blocks) for a person with the same email
  or phone, and a program of the same type, centre and start date.
- **Downloads.** *Download Excel* on Programs and Teachers (`core/downloads.py`); report
  CSVs start with a byte-order mark so Hindi shows in Excel.
- **Name leaks.** The coordinator-phone error no longer names the teacher. All 95 teachers
  have a region; the back office now warns when a teacher is saved without one.
- **Faster email runs.** One mail-server connection per sending run
  (`channels.email.one_connection`).
- **Decided not to do:** move `/admin/` (Praful: leave it); venue suggestions and the
  weekly program-by-program view on Plan (Praful: drop altogether — `Venue.suits` removed).
- **Moved:** personal data out of git → F7; Google sign-in → F8; WhatsApp → later.
- **Tidy:** nothing to do. `.claude/skills/*` are links to `.agents/skills/*`, not copies.
- The real database is migrated to `0033`. Its backup from before is
  `backups/db.sqlite3.backup-before-session-good-to-have`.

**Sessions A–E — 8 Dec 2026, tag `v1.0`.** All five were built on 8 Dec 2026 and released
together as commit `e4feba0`. On 9 Dec the repository was restarted with one commit,
`2924fc5` ("Starting point"), so `e4feba0` and the earlier copy of this file are no longer
on `origin`. They are kept on the local branch `old-history` (never push it to `origin`)
and in the old GitHub repository (`old-origin`). The `v1.0` tag points there too, and is
not on `origin`.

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
