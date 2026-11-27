# Build roadmap — v1 pilot

Stack (per [ADR-0001](adr/0001-custom-web-app-over-no-code.md)): **Django + PostgreSQL**, server-rendered pages (phone-friendly), hosted on a managed platform (Railway/Render tier ~$5/mo), managed Postgres free tier (Supabase/Neon), sign-in by one-tap link, Gmail/Workspace SMTP for email, WhatsApp Cloud API later ([ADR-0002](adr/0002-whatsapp-first-pluggable-chat.md)).

Why Django specifically: Python (matches the maintainer's environment), the most-documented "boring" web framework alive, and its built-in admin gives all reference-data screens (levels, languages, facilities, venues…) for free. No message queue, no Redis — scheduled jobs are a simple every-few-minutes cron hitting a "send due notifications" command.

Each phase ships something a coordinator actually uses. Stop/reassess after any phase.

## Phase 1 — The organized database (replaces the Google Sheet) — **built**

Done: Django project on SQLite locally / Postgres in production, the full schema, admin
screens for every entity, `seed_reference` and `import_sheet` commands, and 28 tests
covering eligibility, invitation deadlines, stage due dates, and venue suitability.
The region's workbook is imported — 592 programs, 80 teachers, 34 centres, 1,177 sessions.
Remaining human clean-up is listed in [migration-todo.md](migration-todo.md).
Still outstanding in this phase: Google sign-in (needs OAuth credentials from the org)
and the venue/facility data-entry pass with centre representatives.


- Schema per [schema.md](schema.md); Django admin for reference data.
- Coordinator-facing pages: centres, venues (with facilities), teachers with their Trainings and languages, program types with slot templates.
- **Migrate the existing sheet** (593 programs, 65 Ishangas, 15 HYTs) per the issues listed in [sheet-analysis.md](sheet-analysis.md): split `Location/Center` into centre + venue, normalise duplicate centre and language spellings, and run a human-reviewed pass to match first-name-only teacher references against the roster.
- **Venue and facility data must be created, not migrated** — a data-entry pass with centre representatives, since today's `Venue` column holds a booking status, not a place.

*Value shipped: the "everything dumped in a sheet" problem is over — one organized, searchable source of truth.*

## Phase 2 — Programs, lifecycle & the stage-deadline board — **built**

Done: the coordinator interface at `/` — a stage-deadline board grouped by milestone with
overdue/due-soon counts and one-click "mark done", a filterable program list, a program
detail page showing milestones, teacher slots and day-wise attendance, a teacher roster
with training and language filters, and sign-in. Nine more tests cover it (37 total).
Theme lives in `static/css/app.css`; interface is English only.
Still outstanding in this phase: stage owners, which need names from the Process and
Timelines tab entered as people. (The create-program form arrived with Phase 8, batch 5.)

## Phase 2 (original scope note) — Programs, lifecycle & the stage-deadline board

- Create a Program: pick type → language → centre → suggested suitable venues (computed) → dates/sessions → slots copied from template, editable.
- Status flow with warnings (weblist-while-understaffed etc.), cancel path.
- **The stage-deadline board — the main screen.** Configurable lead times per Program Category (IE/HY: venue 10 weeks, allocation 9, invitations and weblisting 8; Sadhana Support and PCS: 3–4 weeks) with an accountable owner per category and stage. Shows what is due or overdue, grouped by owner, in the urgency buckets the region already thinks in.

*Value shipped: the thing that actually stops slippage — everyone can see what is late and whose it is.*

## Phase 3 — Reminders and deadline alerts — **built**

Done: the notification engine in `core/notify.py` and the channel layer in
`core/channels/`. Queueing is a sweep over the database rather than an event handler, so
it is idempotent and self-healing — every row carries a `dedupe_key` and a unique index,
so a cron that missed two days catches up on the next tick without double-sending.
Stage-due alerts go to the owner of that category and stage (weekly once late, not
daily); program reminders at 28/14/7/3/1 days to assigned teachers, program coordinators
and centre representatives; weblisting notices. Every send is logged with its channel and
its error, and Settings → Message log shows queued, sent, skipped and failed. All offsets
live in the `Setting` table.
Still outstanding: nothing, though `stage_owners` are still unset for most categories, so
stage alerts reach nobody until those names are entered.

## Phase 4 — The invitation workflow — **built**

Done: `core/inviting.py` plus the `/staffing/` queue and `/slots/<id>/` screen. Candidates
are hard-filtered on training and language and ranked by availability, then whether they
have already been asked, then proximity, then lightest upcoming load — load last, so work
spreads across the roster instead of landing on the same three willing people. Geography
never hides anybody. Invitations carry accept/decline links that need no login; nudges go
on days 3 and 6; expiry closes the invitation and proposes the next shortlisted name to
the coordinators, who still press the button. Coordinators can also record an answer that
arrived by phone, and withdraw an invitation they regret.
Still outstanding: the workflow has almost nothing to act on until slot templates and
default languages are set per program type — see `backfill_programs`.

## Phase 5 — Chat: Telegram now, WhatsApp on approval — **Telegram built**

Done: the Telegram bot. Linking is per-person because a bot cannot open a conversation —
each teacher opens a personal link and presses Start once, which ties their chat to their
Person row. After that, invitations arrive with Accept and Decline buttons, and teachers
can send `/schedule`, `/invitations`, `/away <dates>` and `/stop`. Both a long-polling
runner (for laptops) and a webhook view (for the server) feed one handler, so there is a
single copy of the behaviour. Setup is written out in [telegram-setup.md](telegram-setup.md).

Still outstanding — **WhatsApp**:

- Meta Business verification + WhatsApp Cloud API onboarding. Start this paperwork now; approval takes time. Draft request in [whatsapp-request-email.md](whatsapp-request-email.md).
- Then: fill in `core/channels/whatsapp.py` and add `whatsapp` to the `channel-order` setting. `address_for` already works — the numbers are in the roster — so 65 teachers become reachable the moment `send` is real. Nothing above the channel layer changes.

*Value shipped: the system reaches teachers where they actually live — free, today, on Telegram, with WhatsApp a single file away.*

## Phase 6 — Attendance & registration counts

- Phone-friendly page per session: enter the day's headcount. No participant names exist, so this is a number, not a roll call.
- Registration counts per program (registered, confirmed, dropout, no-show, attended) brought in from the Foundation feed — manual paste to begin with.
- Simple reports: day-wise drop-off within a program, programs per teacher, activity per centre.

## Phase 7 — Availability polish — **replaced**

Google Calendar free/busy was dropped in the October 2026 review: teachers now mark their
own dates in the portal (Phase 8, batch 3), which is simpler and asks nothing of their
Google accounts. The unused `CalendarConnection` table was removed.

## Phase 8 — The October 2026 review ([workflow.md](workflow.md))

The region reviewed the whole flow and asked for thirteen changes. They are built in
seven batches, each tested and committed on its own.

| # | Batch | State |
|---|---|---|
| 1 | **Logins and roles** — admin, staffing coordinator, centre representative, teacher, custom logins; sign-in by one-tap link; a teacher's own page. Regional coordinator folded into Admin | **built** |
| 2 | **Automatic status**, the venue and teacher ticks, the renamed milestones and new short-cycle dates, cancelling frees teachers, only admins delete, past-and-never-weblisted flagged on the board | **built** |
| 3 | **Invitations on Telegram and email both**, decline emails to staffing, teachers marking days away and days free on a tap-the-day calendar, ranking by those days | **built** |
| 4 | **The centre representative's screen**, session timings per program type with the representative switch, venue-missing reminders, re-confirming teachers after a date change, support email on the brief | **built** |
| 5 | **Adding programs on the coordinator screens** — one, or in bulk: many centres, specific dates or a monthly/weekly pattern, a checked list with clashes before anything is saved | **built** |
| 6 | **The admin settings screen**, with the reminder on/off switch, and **message templates** — every message's wording moved to one place, an email and a Telegram version each, editable with a live preview | **built** |
| 7 | **The Sadhana Support open call** — the list to SPS and Satsang Ishangas on bulk add and monthly, first-to-pick claiming on a page or a Telegram button, staffing told, Take off to reopen | **built** |

All thirteen changes from the review are built. What remains is data — the region's
updated program workbook, slot templates on the programs that still lack them, venues,
map links, stage owners, and logins for the people who will use the system.

## Phase 9 — Part-time Ishanga scheduling ([plan](part-time-ishanga/12-integration-plan.md))

The other team's design for Satsang and SPS Ishangas, built into this system in six
stages, on the `part-time-integration` branch.

| Stage | What | State |
|---|---|---|
| A | **Many regions** — the 23 regions, regional logins (Admin is the only all-region role), the Ishanga nurturing coordinator role, per-region settings, local-time reminders, messages signed in the region's name, region filters, bulk add asking whose online programs these are | **built** |
| B | **Placing Ishangas** — drafts and Send, extra seats, Observing and Monitoring, the newly-trained rule, the setup day, days away made soft, decline reasons, pulling out and emergencies, the no-reply alert, Today and the month Plan, staffing history; the open call removed | **built** |
| C | **Yearly targets and progress** — the region's targets on Settings, each Ishanga's year (a bar in person, twelve boxes online), the furthest behind suggested first, the nurturing coordinator's home with Behind / Quiet / Newly trained / Pulled out lately, the Ishangas page, notes, active or inactive with a reason, marked experienced, did not attend, hand messages, and the Ishanga's own "Your year" and details | **built** |
| D | **Feedback** — the Satsang form or a short note per program type, a no-sign-in phone form in steps, asked the day after and reminded on days 3 and 7, the nurturing coordinators told on day 8, automatic flags, and the reading room with flag / mark reviewed / reopen and "Remind those missing" | **built** |
| E | **Support jobs on IE / IEO programs** — the 40-day WhatsApp group on every IE, and the Pre-Step 7 group, webinar and Step 7 proctoring on every IEO, made when the program is added (or by a button on older ones); seats placed like any other, on the job's dates, counting online, never clashing; one Ishanga per 30 participants; the planner's WhatsApp groups and Step 7 tabs | **built** |
| F+ | **After the build** — Nurture merged into Ishangas, the message log into Settings; the seat pop-up on the planner with each person's last program; targets counted by financial year (April to March); and Plan → **Year**, the financial year by teacher | **built** |
| F | **Centre reps and wrap-up** — the monthly schedule to each centre's representatives (confirmed people only), Reports by year / quarter / month with summary, by centre and by Ishanga, downloadable, and the docs | **built** |

## What is actually blocking progress now

The code for phases 1–5 is built. What is left is mostly **data**, and most of it needs
someone with local knowledge rather than a developer:

| Blocker | What it stops | Where it is done |
|---|---|---|
| No slot templates on program types | 340 upcoming programs have no teacher slots, so nothing can be staffed or invited | Admin → Program types → Slot templates, then `backfill_programs` |
| No default language on program types | The language gate has nothing to check, so it passes everybody | Same screen; `IEW - Hindi` and friends are obvious from the name |
| No stage owners | Stage-due alerts are computed correctly and reach nobody | Admin → Stage owners; names are on the workbook's Process and Timelines tab |
| No venue records | The system cannot suggest a suitable hall | Worksheet `4-venues.csv`, with centre representatives |
| 14 teachers with no email | They cannot be invited or sent a Telegram link | Roster, or worksheet `2-teachers-to-resolve.csv` |
| No Telegram bot token | Everything goes by email | [telegram-setup.md](telegram-setup.md), 10 minutes |
| No Google sign-in | Coordinators use username/password | Needs OAuth credentials from the org |

## Standing risks to watch

- **WhatsApp approval lead time** — the paperwork has not started. Telegram is live and free, so this is no longer on the critical path, but the region asked for WhatsApp and teachers live there.
- **Bus factor** — the technical devotee documents as they go; boring stack keeps AI tools effective as backup maintainer.
- **Adoption** — pilot with 2–3 friendly centres' programs first; the sheet stays read-only frozen, not deleted, until the region trusts the system.
- **The bot token is a password** — anyone holding it can send messages as the region. It belongs in `.env` and nowhere else.
