# Go-live fixes

The to-do list from the go-live review of 8 Dec 2026. Work through it one session at a time.
Each session below is sized for one fresh chat.

**How to start a session:** say *"Open docs/go-live-fixes.md and do Session B."*

**How to finish a session:** tick the items done, write the date and the commit next to the
session heading, and update "Where we are" at the top.

---

## Where we are

| Session | What | State |
|---|---|---|
| A | Three bugs: the importer, last-minute invitations, the region wall | **done 2026-12-08** (released as v1.0) |
| B | Make sending safe | **done 2026-12-08** (released as v1.0) |
| C | No flood on day one; sign-in link limit | **done 2026-12-08** (released as v1.0) |
| D | Server safety settings | **done 2026-12-08** (released as v1.0) |
| E | Clean the database, merge the branch | **done 2026-12-08** — `main` is now the branch to use |
| F | Put it on a server | to do (needs decisions from Praful) |
| G | Before adding the other 22 regions | to do |
| — | Good to have | any time |

Data gaps are **not** on this list. The *Data to fill – Nov 2026* workbook covers them.

---

## Rules for every session

- **Back up first.** Copy `db.sqlite3` into `backups/` before any change to the data.
- **Test first.** Write a test that shows the problem, watch it fail, then fix it. Run the whole
  suite at the end: `.venv/Scripts/python.exe manage.py test core` (584 tests, about 8 minutes).
- **Never send real messages from the laptop.** Don't run `send_due_notifications` (without
  `--dry-run` or `--queue-only`) or `circulate_brief` on the real database.
- **`.env` holds the real Telegram bot token.** Most tests swap in a fake token, but check
  that any new test that touches Telegram uses `override_settings(TELEGRAM_BOT_TOKEN=...)`.
- **Line numbers below were right on 8 Dec 2026.** Search for the function name if they have moved.
- Talk to Praful in plain words. Ask one question at a time.

---

## Session A — Three bugs ✅ done 2026-12-08

- [x] **Importer deleted other regions' programs.** `delete_what_the_sheet_covers` in
  `core/management/commands/import_programs.py` now replaces Delhi/UP programs plus only the
  types the sheet itself puts elsewhere (IYC trainings, festival twins).
  Test: `test_other_regions_programs_are_never_replaced`.
- [x] **Invitations within 2 days of a program expired on sending.** `Invitation.compute_deadline`
  in `core/models/workflow.py` now gives at least 12 hours, but never past the end of the
  program's first day. Tests in `core/tests.py` (`InvitationTests`).
- [x] **Wrong-region access.** `connect_telegram` and `invite` in `core/views.py` now look teachers
  up through `access.teachers_for`. Tests in `core/tests_regions.py`.

Committed and pushed in Session E (tag `v1.0`).

---

## Session B — Make sending safe ✅ done 2026-12-08

Built and tested (`core/tests_sending.py`, 19 tests; 603 in all pass). Real database migrated
(`0031_sending_safely`; backup `backups/db.sqlite3.backup-before-session-b`). The
`TEST-SANDBOX` database is not migrated — run `migrate` after swapping it in.

What was built, in short:

- `Notification.claim()` takes a message with one conditional UPDATE before it is sent (new
  status *Sending*).
- `notify.attempt()` is the one place a row is sent. It retries `DeliveryFailed` at 5/15/45/135/405
  minutes (`retry_at`, `attempts`) and marks the row Failed after 6 tries.
- `notify.out_of_date()` calls off stale rows: status Cancelled, shown as *Called off* with the
  reason.
- `notify.queue_failure_alert()` sends a daily email to Admin logins. `HEALTHCHECK_URL`, `ADMINS`
  and `EMAIL_TIMEOUT` are new settings in `.env.example`.
- Telegram 403 or "chat not found" unlinks the account. A 429 of 10 seconds or less is waited
  out once.

Left for later: reusing one SMTP connection per run (speed only; safe without it).

All of it is in `core/notify.py`, `core/channels/` and `config/settings.py`.

- [x] **B1. Stop double sends.** `send_due` (`notify.py:980`) takes rows without claiming them. Two
  runs that overlap send the same messages twice. Overlap is likely: each email opens its own
  SMTP login (`channels/email.py:198`), so 200 emails can take longer than 5 minutes.
  The sign-in link also sends straight from the web page (`signin.py:88`).
  *Fix:* claim each row before sending: a "sending" status set inside
  `select_for_update(skip_locked=True)`, or a single-run lock for the command. Reuse one SMTP
  connection per batch.
  *Check:* a test that runs `send_due` twice on the same rows sends each once.
- [x] **B2. Add an email time limit.** `config/settings.py` sets no `EMAIL_TIMEOUT`, so a stuck mail
  server hangs the run forever. *Fix:* `EMAIL_TIMEOUT = 20`.
- [x] **B3. Retry failed sends. Don't mislabel them.** `deliver_tracked` (`channels/__init__.py:58`)
  turns every send error into `Undeliverable`. Then `send_one` (`notify.py:960`) marks it
  *Skipped – no way to reach them*, and it is never retried. A Gmail outage or daily-limit error
  silently drops messages, including invitation emails.
  *Fix:* keep "no address on file" apart from "the send failed". Retry failed sends later
  (count the tries, wait longer each time), and mark them Failed after about 5 tries. The
  message log should show the true reason.
- [x] **B4. Tell someone when things break.**
  - Nothing alerts anyone when sends fail or the site crashes. `LOGGING` in `settings.py:151`
    only writes to the console.
  - *Fix:* at the end of each run, if any messages failed, email the admins a short summary,
    once a day at most.
  - Add a console handler for the `django` logger at ERROR, so crashes are logged.
  - Optional: a "still alive" ping to a free monitor (for example healthchecks.io) after each
    run, so a stopped scheduler is noticed.
- [x] **B5. Don't send stale messages.** `send_one` doesn't check, at send time, whether a message
  still makes sense. After an outage, "starts tomorrow" can arrive after the program began, and
  invitations can go out after they closed.
  *Fix:* at send time, mark as Skipped (with a reason) any message whose day has passed by more
  than about 24 hours, and any invitation or nudge whose invitation is no longer open.
- [x] **B6. Telegram manners.**
  - When a teacher blocks the bot (403), unlink their chat (`ChatAccount.unlink()`), so the
    app stops trying. Today only `/stop` does this.
  - Honour Telegram's "slow down" reply (429 with `retry_after`).
  - The files are `channels/telegram.py:92` and `:224-247`.

---

## Session C — No flood on day one; sign-in link limit ✅ done 2026-12-08

Built and tested (`core/tests_day_one.py`, 33 tests; 636 in all pass). Real database migrated
(`0032_day_one`; backup `backups/db.sqlite3.backup-before-session-c`). The `TEST-SANDBOX`
database is not migrated — run `migrate` after swapping it in.

A rehearsal on the real database (inside a transaction that was thrown away) queued, for
day one: 14 venue summaries (one per centre rep), 17 program reminders, and no
"weblisted" notices.

Praful's choices: venue reminders look **60 days** ahead, and each rep gets **one summary**.

- [x] **C1. Venue reminders: only for programs coming up soon.** `queue_venue_reminders` now
  looks `venue-reminder-within-days` ahead (60; on the Settings screen) and queues one
  summary per person, listing all their programs soonest first, with an "Add the venues"
  button to the board. It goes weekly (or every 2 days if any is near its venue
  milestone), and at once when a program is added or comes within range. New field
  `Notification.queued_at` tells which programs are new since the last summary. The
  `venue_reminder` template's words changed to `{name}`, `{count}`, `{programs}`.
- [x] **C2. Old "now weblisted" notices.** `queue_weblisted` skips a program marked weblisted
  within a minute of being added (`ADDED_WEBLISTED`). The import stamps its own moment just
  before it adds each program, so none of its programs are announced.
- [x] **C3. Daily send limit.** `daily-email-cap` setting (450; back office, not region-wide).
  Emails are counted per day in the new `DailyTally` table. Past the limit, the email
  channel raises `DailyLimitReached`; the message is held until 6 the next morning, with
  no try counted. Urgent kinds (`notify.URGENT`: sign-in, invitation, reconfirm,
  cancelled, chat link) go first and may use the last tenth of the limit.
- [x] **C4. Limit sign-in link requests.** One link per person every 5 minutes, 10 requests
  an hour per IP address (in the cache), same page either way. The link is queued, and
  sent once the response has gone out (`response._resource_closers`); if that fails, the
  scheduler sends it. New `BEHIND_PROXY` setting: on Railway/Render set it to True, so
  the real visitor address is read from `X-Forwarded-For`.
  *Note for D5/F:* the default cache is per process. With several web workers the IP
  limit is per worker. Fine for now; a shared cache (database cache) would make it exact.
- [x] **C5. Missed days are lost.** Each run of `queue_all` is recorded in `DailyTally`. The
  next run makes up the days it missed, up to 3 (`notify.CATCH_UP_DAYS`): program
  reminders, milestone warnings, invitation nudges and feedback asks. The first run ever
  makes up nothing. README now says so.
- [x] **C6. First run on the real server.** Written into `docs/admin-guide.md` §6.12, with the
  email limit (§6.11) and the sign-in limits (§6.10).

---

## Session D — Server safety settings ✅ done 2026-12-08

Built and tested (`core/tests_server_safety.py`, 29 tests; 665 in all pass). No data
changes, so no migration and no backup.

**Laptop testing still works.** The local `.env` keeps `DEBUG=True`, so the startup check
never runs on the laptop. The check is skipped under `manage.py test` too.

- With `DEBUG=True` the laptop shows Django's detailed error pages, not the new ones. To
  see the new ones, ask Claude to show them: the tests render both.
- To unlock a locked-out login: wait 15 minutes, sign in with a link, or restart the app.

- [x] **D1. Refuse to start with unsafe settings.** `DEBUG` now defaults to False. With it off,
  `config/safety.py` lists what is wrong (secret key missing, short, plain or the laptop's;
  only laptop hosts; placeholder from-address; `SITE_BASE_URL` not https or on the laptop;
  no `EMAIL_HOST`), and `settings.py` refuses to start, naming each. `.env.example` explains
  `DEBUG` in a comment.
- [x] **D2. Error pages.** `templates/404.html` (in the app's look) and `templates/500.html`
  (stands alone, needs no database). Plain words, a link home.
- [x] **D3. HTTPS and lifetimes.**
  - `SECURE_HSTS_SECONDS` 3600 (env can raise it), with `SECURE_HSTS_INCLUDE_SUBDOMAINS`.
    Preload is not set and its warning (W021) is silenced: it is permanent.
  - `SESSION_COOKIE_AGE` 3 days. `PASSWORD_RESET_TIMEOUT` 4 hours, for everyone (links are
    only sent on request). Wording changed in the email, the Telegram reply, the sign-in
    page and the README.
  - `check --deploy --fail-level WARNING` with server values finds nothing; a test runs it.
- [x] **D4. Telegram webhook.** The secret header is now required (compared safely).
- [x] **D5. Login lockout.** `core/lockout.py`, a cache-based counter: 5 wrong passwords per
  username or 20 per internet address lock password sign-in for 15 minutes, on `/login/`
  and `/admin/` alike (`SignInForm`, `BackOfficeSignInForm` in `core/forms.py`). The right
  password clears the count. Sign-in links are never locked. Written into
  `docs/admin-guide.md` §6.10.
  - *Not done:* moving `/admin/`. The address is typed into about ten templates, and the
    lockout covers the risk. Revisit if wanted.
  - *Note for F:* like the sign-in link limit (C4), the count is per web worker. A
    shared (database) cache would make both exact.

Committed and pushed in Session E (tag `v1.0`).

---

## Session E — Clean the database, merge the branch ✅ done 2026-12-08 (commit e4feba0, tag v1.0)

Backup: `backups/db.sqlite3.backup-before-session-e`. The session backups (B, C, E) are
kept out of git in `.gitignore`: they still hold the test logins and old sessions.

- [x] **E1. Remove the test logins** `praful.cr` and `praful.teacher` (and their Person and Teacher
  records). See memory note `cr-test-login`.
  Removed: 2 users, 2 logins, 2 people, 1 teacher, 1 centre-rep row. Nothing else
  pointed at them. To test as a rep or teacher again, make a fresh twin (and remove it).
- [x] **E2. Clear old sessions.** `django_session` has 17 rows still valid, and the database is in
  git. Run `manage.py clearsessions`, then delete the rest. The server must use a new
  `SECRET_KEY` anyway (D1).
  All 43 rows gone; the file was then compacted (`VACUUM`) so the deleted rows are not
  left inside it. Everyone signed in on the laptop has to sign in again.
- [x] **E3. Fix out-of-date docs.** All four done. The admin guide's backups paragraph also
  said the database "cannot" be on GitHub; fixed too.
  - `README.md:221-228` still describes the monthly "open call", which was removed in Stage B.
  - `docs/admin-guide.md:646-648` says "Do not commit db.sqlite3", but it is now committed
    on purpose.
  - `docs/admin-guide.md:666` says "48 tests".
  - `docs/to-do copy.md` lists the weblist warning as not built; it is built.
- [x] **E4. Merge and tag.** `part-time-integration` is ahead of `main` and can fast-forward. Merge
  it, tag the release (for example `v1.0`), and push. From then on, the server runs `main`.
  Done: A–E committed on `part-time-integration`, `main` fast-forwarded to it, tagged
  `v1.0`, all pushed.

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
  - The scheduler: `send_due_notifications` every 5 minutes, with a single-run lock (see B1).
- [ ] **F2. Move the data to Postgres.**
  - It has never been tested on Postgres.
  - Run the test suite against a Postgres database.
  - Move the data with `dumpdata` / `loaddata` (natural keys, leave out contenttypes and
    sessions), and compare row counts table by table.
- [ ] **F3. Backups.** Automatic daily database backups. Do one test restore and write the steps
  into `docs/admin-guide.md` (it now says backups are "somebody's job", line 651).
- [ ] **F4. Email setup.**
  - Set up SPF, DKIM and DMARC for the sending domain, so mail doesn't land in spam.
  - Add a Reply-To address a person actually reads.
  - Set `daily-email-cap` a little under the chosen account's daily limit (Session C).
  - Set `BEHIND_PROXY=True` on the host, so sign-in limits see real visitor addresses.
- [ ] **F5. Telegram on the server.** Run `set_telegram_webhook` once. **Never run
  `run_telegram_bot` on the laptop after that.** The poller deletes the webhook when it starts
  (`run_telegram_bot.py:159`) and silently breaks the server bot. Add this warning to
  `docs/telegram-setup.md`.
- [ ] **F6. Pilot.** Invite a small group of teachers first, and watch the message log closely for
  two weeks (`docs/how-to-work-with-claude.md`, section 8).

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
- [ ] **Not built yet:** venue suggestions (`Venue.suits` in `models/places.py:141` is never used),
  the weekly program-by-program view on Plan (`docs/next prompts.txt`), Google sign-in, and
  WhatsApp (`channels/whatsapp.py`, waiting on approval).
- [ ] **Tidy.** `.agents/` and `.claude/` hold duplicate copies of the same skills.
