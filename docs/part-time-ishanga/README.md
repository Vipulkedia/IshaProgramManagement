# Part-time Ishanga Scheduling — structured context

These files distil a separate team's design work on scheduling **part-time (Satsang and SPS)
Ishangas**. They exist so an AI (or a person) can understand the domain, rules and data
without reading the original prototype and Word documents, which will be deleted.

**Status of the source work:** design only. A clickable prototype (called V4) and four
documents, dated 3 Oct 2026, written by Varun for an IT team to build on Google Apps Script
with Google Sheets. Nothing has been built for real.

**Purpose of this folder:** input to a later decision — integrate this into our program
management system, or build it separately. These files describe *their* design. They do
not recommend anything. Where it helps that later decision, a file notes how a concept
lines up with our system, marked **Our system:**.

## Read in this order

| File | What it holds |
| --- | --- |
| [01-context.md](01-context.md) | Why this exists, who uses it, scope, how the design evolved |
| [02-glossary.md](02-glossary.md) | Every term, defined once |
| [03-roles-and-access.md](03-roles-and-access.md) | The four staff roles, the Ishanga and the Center POC; who sees and does what |
| [04-program-types.md](04-program-types.md) | The eight kinds of program and the staffing each needs |
| [05-rules.md](05-rules.md) | The business rules, numbered: eligibility, availability, ranking, drafting, moves, replies, expectations, timings |
| [06-data-model.md](06-data-model.md) | Every table and field, the assignment life cycle, derived values, integrity rules |
| [07-feedback.md](07-feedback.md) | The post-program feedback form, flags and reminders |
| [08-emails.md](08-emails.md) | Every email: what fires it, who gets it |
| [09-screens.md](09-screens.md) | Each screen per role, briefly |
| [10-reference-data.md](10-reference-data.md) | Regions, centers and pincodes from the master sheet, with data problems found |
| [11-open-questions.md](11-open-questions.md) | Their unconfirmed assumptions, gaps, places the prototype disagrees with the documents, and questions for us |
| [12-integration-plan.md](12-integration-plan.md) | **Ours, not theirs.** The decision (27 Nov 2026) to integrate, and the staged plan for doing it |

## How to treat what's written here

- **Settled** = in the source team's "Decisions" list or stated firmly in their requirements.
- **Assumption** = they flagged it as not yet confirmed. Listed in 11-open-questions.md.
- **Prototype only** = seen in the prototype's code but not in the documents.
- Their spelling is "center"; ours is "centre". These files use theirs when describing their
  design.

## Sources (originals, to be deleted)

All in `Part-time Ishanga scheduling/`:

- `AI Chat Handover - Part Time Ishanga Scheduling.docx` — decisions, assumptions, version history
- `Requirements_and_User_Stories_Part_Time_Ishanga_Scheduling_.docx` — FR-01…FR-44, NFR-01…05, user stories
- `Design and Functional Logic - Part Time Ishanga Scheduling.docx` — architecture, screens, logic, emails
- `Data Schema - Part Time Ishanga Scheduling.docx` — tables, fields, status moves
- `Protoype V3 - Part Time Ishanga Scheduling.html` — the clickable prototype (actually V4; the
  file name is out of date)
- `Latest Center Region Master.xlsx` — regions, centers, pincode mapping

Online copies the source team linked (claude.ai artifacts and Google Docs/Sheets) are listed
in 01-context.md.
