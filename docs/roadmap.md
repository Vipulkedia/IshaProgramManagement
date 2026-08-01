# Build roadmap — v1 pilot

Stack (per [ADR-0001](adr/0001-custom-web-app-over-no-code.md)): **Django + PostgreSQL**, server-rendered pages (phone-friendly), hosted on a managed platform (Railway/Render tier ~$5/mo), managed Postgres free tier (Supabase/Neon), Google sign-in for coordinators, Gmail/Workspace SMTP for email, WhatsApp Cloud API later ([ADR-0002](adr/0002-whatsapp-first-pluggable-chat.md)).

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
- Google sign-in for regional coordinators.

*Value shipped: the "everything dumped in a sheet" problem is over — one organized, searchable source of truth.*

## Phase 2 — Programs, lifecycle & the stage-deadline board — **built**

Done: the coordinator interface at `/` — a stage-deadline board grouped by milestone with
overdue/due-soon counts and one-click "mark done", a filterable program list, a program
detail page showing milestones, teacher slots and day-wise attendance, a teacher roster
with training and language filters, and sign-in. Nine more tests cover it (37 total).
Theme lives in `static/css/app.css`; interface is English only.
Still outstanding in this phase: a create-program form (the admin covers it meanwhile),
and stage owners, which need names from the Process and Timelines tab entered as people.

## Phase 2 (original scope note) — Programs, lifecycle & the stage-deadline board

- Create a Program: pick type → language → centre → suggested suitable venues (computed) → dates/sessions → slots copied from template, editable.
- Status flow with warnings (weblist-while-understaffed etc.), cancel path.
- **The stage-deadline board — the main screen.** Configurable lead times per Program Category (IE/HY: venue 10 weeks, allocation 9, invitations and weblisting 8; Sadhana Support and PCS: 3–4 weeks) with an accountable owner per category and stage. Shows what is due or overdue, grouped by owner, in the urgency buckets the region already thinks in.

*Value shipped: the thing that actually stops slippage — everyone can see what is late and whose it is.*

## Phase 3 — Email reminders and deadline alerts

- Notification engine + settings table (all offsets editable).
- Stage-due alerts to the owner of that category and stage.
- Weblisted notifications and program reminders (28/14/7/3/1 days) to teachers, program coordinators, and centre representatives.
- Every send logged; a "notifications" screen shows what went out and what's queued.

*Value shipped: nobody manually chases milestones or reminds anyone about confirmed programs.*

## Phase 4 — The invitation workflow (the heart)

- Eligible-teacher view per slot: Training + language hard-filtered (progression cascades; formats, add-ons, and HY certification checked exactly); sorted by availability (assignments → blackouts) and proximity; "show all" override.
- Ranked shortlist per slot; send invitation by email with accept/decline links (no teacher login).
- Nudges day 3 & 6; expiry day 7 (never later than start − 2 days); on decline/expiry the system proposes the next candidate for one-click approval.

*Value shipped: the core pain — manual teacher matching and chasing — is automated, with humans still in control.*

## Phase 5 — WhatsApp

- Meta Business verification + WhatsApp Cloud API onboarding (start this paperwork during Phase 3 — approval takes time).
- Invitations, nudges, and reminders also via WhatsApp templates; accept/decline via reply buttons.
- `/schedule` bot: any teacher messages the number, gets their upcoming assignments.
- Telegram fallback decision point if costs/approval disappoint.

*Value shipped: the system reaches teachers where they actually live.*

## Phase 6 — Attendance & registration counts

- Phone-friendly page per session: enter the day's headcount. No participant names exist, so this is a number, not a roll call.
- Registration counts per program (registered, confirmed, dropout, no-show, attended) brought in from the Foundation feed — manual paste to begin with.
- Simple reports: day-wise drop-off within a program, programs per teacher, activity per centre.

## Phase 7 — Availability polish (optional, data-driven)

- Google Calendar free/busy enrichment: domain-wide grant for org accounts, opt-in connect link for personal Gmail; shown as Free/Busy/Unknown — never a hard filter.
- Teacher self-service blackout entry via WhatsApp bot.

*Only build this if Phase 4 usage shows coordinators actually wanting it.*

## Standing risks to watch

- **WhatsApp approval lead time** — start early (Phase 3), have Telegram ready.
- **Bus factor** — the technical devotee documents as they go; boring stack keeps AI tools effective as backup maintainer.
- **Adoption** — pilot with 2–3 friendly centres' programs first; the sheet stays read-only frozen, not deleted, until the region trusts the system.
