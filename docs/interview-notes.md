# Interview notes — decisions so far

Working notes from the requirements interview (2026-07-30). Vocabulary lives in [CONTEXT.md](../CONTEXT.md); this file holds workflow decisions and facts that aren't glossary material.

## Scale & context facts

- 100+ Programs per week, globally distributed centres, multiple timezones.
- ~1,000 teachers max currently; L1 is the largest cohort and growing.
- 20–50 Program Types; 5–10 Facility spec types.
- Org runs on Google Workspace + Odoo ERP. Budget-sensitive; productivity gain must justify cost.
- Teacher email accounts are a mix of org-issued and personal Gmail.
- Existing data lives in a Google Sheet (structure TBD — to inspect before migration).
- Registration happens centrally at the Foundation; this system imports per-Program registration lists.

## Workflow decisions

### Teacher assignment
- One Invitation outstanding per slot at a time — no parallel first-come-first-served invites.
- Coordinator prepares a ranked Shortlist per slot; on decline/expiry the system proposes
  the next candidate but a human always approves before any Invitation is sent
  (teacher selection is sensitive — no silent auto-invites).
- Slot templates default from Program Type; editable per Program (e.g., high registrations).

### Availability view
- Layered sources: (1) Assignments in this system — authoritative; (2) Blackout Dates — reliable
  if entered; (3) Google Calendar free/busy — optional bonus, "not connected" ≠ "unavailable".
- Language is a hard filter; geography a soft preference (nearby first, especially L1/L2; never hidden).

### Reminders (all editable settings, not code)
- Program reminders → assigned Teachers + Program Coordinators + Centre Coordinators:
  on Weblisted, then 28, 14, 7, 3, 1 days before first Session.
- Invitation nudges → invited teacher: day 3 and day 6; auto-expire day 7.
- Invitation response deadline: 7 days, but never later than 2 days before program start.

### Lifecycle
- Planned → Staffing → Staffed → Weblisted → Completed; Cancelled from any pre-Completed state.
- Weblisted is flipped manually by a person; website integration is out of scope for v1.
- Weblisting an understaffed program: warn loudly, don't block.

### Scope lines (v1)
- Volunteers: per-Centre directory only; no per-program roster or signup workflow ("Grace").
- Participants: not modelled at all — the Foundation gives counts, never names.
- Registration front-end: out of scope.
- Attendance: a headcount per Session, entered by Teacher or Program Coordinator.
- Notification channels: Email (baseline, everyone) + WhatsApp; Telegram fallback if WhatsApp
  proves too costly/complicated. Channel must be pluggable.
- Teacher self-service: `/schedule` chat command shows upcoming Assignments; calendar view.

### Operating model
- V1 is a single-Region pilot (e.g., North India). Regional Coordinators (dedicated core
  volunteer team) create Programs and run the assignment process. Centre Coordinators
  receive notifications. Foundation-level rollout only if the pilot succeeds — so the data
  model carries Region from day one, but permissions stay simple.

### Pilot region scale
- 20–40 Centres; 10–20 Programs/week (incl. Sadhana Support); 100–150 teachers.
- Median ~50 participants per Program. Mega programs (10–20k participants) are OUT of scope for v1.

### Odoo
- Used for finance/other back-office; NOT for program management. No expectation to build
  inside Odoo or integrate. Treat as scenery in v1; plain exports if accounting ever needs data.

### Maintenance & budget
- One part-time technical volunteer (among the regional core team) can maintain the system,
  with AI assistance. Design for boring, documented, low-ops parts anyway (volunteers drift).
- Running-cost cap: ₹3,000/month all-in (hosting + WhatsApp fees + tools).

### Platform (decided — see docs/adr/0001 and 0002)
- Custom web app on boring managed parts: managed Postgres (free tier), ~$5/mo app hosting,
  Gmail for email, WhatsApp Cloud API for chat (Telegram fallback, channel pluggable).
- Coordinators use a phone-friendly web app; teachers need no login — they interact via
  WhatsApp/email and signed links.

## Revised by the real sheet (see sheet-analysis.md)

The org is Isha Foundation; the pilot region is Delhi/UP. Real terms now in use:
**Ishanga** (non-HY teacher), **Hatha Yoga Teacher / HYT**, **Conducting** and **Supporting**
teacher slots, **Weblisting**, **ASAAN** (Foundation program system), **IPRS ID** (hall records).

Confirmed by the data: ~11 programs/week, 1–9 day durations (most single-day), 65 Ishangas +
15 HYTs in the roster, 10 Program Categories, 74 Program Types.

### Resolved — the real Training model
Not the L1–L7 ladder described in the brief. Four kinds:
- **Progression (cascades):** SPS → Satsang Ishanga → IE Ishanga.
  SPS corrects practices and answers questions in WhatsApp groups (and supports PCS);
  Satsang Ishangas conduct monthly Satsangs; IE Ishangas conduct Inner Engineering.
- **IE formats:** which IE Programs an IE Ishanga may conduct — completion-only (IEC)
  through all formats (IEC + 4D + 7D + …). Stored per format, since the roster records
  intermediate combinations like "IE - 4D, IEC", not just the two extremes.
- **Add-ons:** Guru Pooja, Shoonya Intensive — open only to IE Ishangas.
- **HY certification:** binary and standalone; a person may hold it as well as a ladder rung.

*Confirmed:* the progression cascades — an Ishanga recorded only as "IEC" is also qualified
for Satsang and SPS work. The roster records the highest training reached, not the earlier
ones, so migration must expand a recorded training into its implied ladder rung.

### Resolved — no participants, counts only
The region never receives participant names. The system holds **no participant records**.
Instead: per-Program counts from the Foundation (registered, confirmed, dropout, no-show,
attended) and a **per-Session headcount** entered by the teacher or program coordinator.
This removes the participant entity and the registration-import pipeline entirely.

### Adopted without needing to ask
- Stage-deadline tracking (venue 10 wks, allocation 9 wks, invitations + weblisting 8 wks;
  Satsang/PCS compressed to 3–4 wks) becomes the dashboard's organising idea, with
  per-category configurable lead times.
- Venue Confirmation is a first-class milestone, not a field.
- Alerts route to the owner of that (category, stage), not the whole regional team.
- Program-level staffing roll-up shown alongside per-slot detail, matching the familiar view.

## Open questions (deferred to build time)

- Venue + facility data must be created from scratch with centre representatives.
- Teacher name matching in migration (first names only in the schedule) needs human review.
- Registration count feed from the Foundation: manual paste, export, or API?
- Exact WhatsApp Business API onboarding steps for the org's Meta account.
