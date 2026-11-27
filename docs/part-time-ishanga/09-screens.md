# Screens

What each person sees in the V4 prototype. Kept brief: enough to know what the screens are
for, not how they look.

## Visual language (settled — one colour, one meaning, everywhere)

| State | Colour | Meaning |
| --- | --- | --- |
| Short | Red | A requirement unmet after sending, or an emergency open |
| Not scheduled | Grey, dashed | No one placed yet |
| Draft | Indigo, dashed ring | Placed, not sent |
| Waiting | Amber ring | Sent, no answer |
| Confirmed | Green ring | Accepted |
| Action needed from you | Saffron | Buttons and badges that need the viewer |

People are avatars with a coloured ring for their state. Empty seats are dashed circles, red
when required.

## Scheduling Team

**Today** — a queue of problems, each with its fix inside the card:
emergency changes (reason, best 3 replacements with Ask, Everyone else, Keep); short programs
in the next 30 days (best 3 replacements); no reply for 5+ days (Call, Message, Send reminder,
Ask someone else). When no one is free, it shows the best 3 placed elsewhere with Ask to move.
Side panels: this week's in-person programs; everyone being waited on, oldest first, with
"Remind all past 2 days"; links to drafts waiting and programs not scheduled in 30 days.

**Schedule (the scheduling desk)** — the main work screen.
- Pick a month (current month to the last published) and a program type tab. A red dot marks a
  tab with short or unscheduled programs.
- One row per program: date, center (or language for online), offers count, state, seats per role.
- Ishangas panel: with no seat chosen, everyone who can support this type, with this month's
  placements and their year's progress; with a seat chosen, the **candidate pool** for it.
- Actions: Draft from offers (month + type); Send per row; Send all drafts with preview;
  click a seat to fill; drag a person onto a seat; drag an avatar to another seat to move.
  On a phone: tap a seat → full-screen pool; move is tap then tap.

**Candidate pool for a seat** — groups in this order: Offered; Possibly available; Not
answered yet; Placed elsewhere (where, which day, draft/waiting/confirmed); Possible with a
reason; Not eligible (folded, with reasons). Each row shows progress against target, number
placed this month, last volunteered, home center, newly trained. If the first three groups are
empty: "No one is free for this seat" and Placed elsewhere shows first. Button labels: Place
(draft), Ask (direct), Move here (from a draft), Ask to move (from waiting/confirmed).

**Program detail** — header (dates, how far away, setup day for satsangs, center, language,
mode, Center POC). Tabs: Schedule (roles, requirement steppers, people with status and
actions, open seats with Fill, add Observing/Monitoring), Offered, Feedback (past programs),
History. Footer: Cancel / Reinstate, Edit, Email schedule, Draft from offers, Send requests.

**Programs** — list with type quick-filters, Year and Month selects, quick filters (Not
scheduled, Waiting for approval, Gaps), filter builder. Without a year/month: split into
Ongoing and upcoming, and Past. Bulk Suggest/Approve. New program, Import (CSV, validated).

**Availability (staff)** — for a chosen month: how many answered for the next six weeks.
By Ishanga (programs open to them, offered, away days, not answered, possibly available, last
offer; select and Send reminder). By program: grid of Ishangas × that month's programs of one
type, cells showing offered / away / possibly available / draft / waiting / confirmed (C, S, O, M).

## Regional Coordination Team

**Home** — four numbers: programs in the next 30 days fully confirmed; active Ishangas;
Ishangas who answered for the next six weeks; feedback received in the last 90 days.
**People to reach out to** — tabs Behind, Quiet 90+ days, Newly trained, Withdrawals, each row
with call, message, note. **Feedback signals** with the flagged quote.

**Ishangas** — table with in-person progress bar, twelve online month boxes, last
volunteered, next seva. Quick filters: Behind, Quiet 90+ days, Newly trained, Not answered for
the next six weeks. Filter builder (category, home center, language, status). Select rows →
Email with a hand-sent template. Profile drawer: contacts, year ribbon, coming up, profile,
notes, past seva; Set active/inactive with a note, Edit profile, Mark experienced. Add Ishanga.

**Feedback (reading room)** — see 07-feedback.md.

## Shared staff screens

**Calendar** — month grid or list, type filter, center picker, Email monthly schedule (one
email per center to its Center POC).
**Reports** — by year, quarter or month: Leadership summary, By center, By Ishanga.
**Emails** — everything sent, filterable, with the rendered button.

## System Administrator

Home adds "Needs attention" across all regions (emergencies, short, no reply, drafts waiting,
not scheduled in 60 days) and the next 30 days. Region selector on every screen.
**Settings** tabs: Expectations per region; Time windows; Program types (add/edit); Regions
and centers (add); Languages (add); Email templates (edit system ones, add hand-sent, choose
the button). **Users**: roles, regions, centers for Center POCs. **Audit log**: searchable.

## Satsang or SPS Ishanga (phone-first)

- **Home** — requests (role, date, setup, language, team; a move notice if it moves them) with
  Accept and Can't make it; next seva as a ticket; tasks (feedback due, programs needing an
  answer, profile to review); "Your year" ribbon.
- **Availability** — month chips; programs laid out by day for their region, centers and
  languages; tap to offer; Away toggle per day; online activities per month; programs within
  14 days are closed except ones already offered or assigned; side panel with programs needing
  an answer and confirmed + offered against target. Saves as they go.
- **My seva** — coming up and past, with feedback state. Withdraw from here (emergency if ≤ 7 days).
- **Feedback** — to share and shared; 2–3 step form.
- **Me** — their year, contact details, additional centers (own region), personal commitment,
  recent emails.

## Center POC

**Home** — the next program at their centers as a ticket with confirmed Ishangas, roles,
phone, call and message; schedule changes this week; the next 60 days with who is confirmed.
Plus Calendar and Emails. Never sees availability, drafts, waiting, declined, or other centers.

## Non-functional

- Ishanga screens work fully on a phone; staff screens work on a phone with tap-to-place.
- A region's month loads in under 3 seconds.
- Writes are locked against concurrent edits.
