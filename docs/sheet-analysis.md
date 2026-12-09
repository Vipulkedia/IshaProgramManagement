# Analysis of the existing sheet

Source: `Program Schedule - Delhi-UP Apr'26-Apr'27.xlsx` (7 tabs). This is the Delhi/UP region's live working file. Read against the design in [schema.md](schema.md) to find where the design and reality disagree.

## What's in it

| Tab | Holds | Real rows |
|---|---|---|
| Process and Timelines | The region's actual working process, owners, and lead times | ~20 meaningful |
| Master_Programs | The program schedule — one row per Program | 593 |
| Foundation backend | Registration/attendance counts and hall capacities pulled from Foundation systems | ~1,760 |
| Dropdown Options | The controlled vocabularies (10 categories, 74 program names, 31 locations, statuses) | — |
| Ishangas | Ishanga roster: name, home centre, language, Trained For?, email, phone | 65 |
| Hatha Yoga Teacher | HYT roster: same columns, Trained For? empty | 15 |
| SectorCenter POCs | Per-centre logistic contact + 1–2 centre representatives | ~20 |

Volumes confirm the interview: 593 programs over ~13 months ≈ 11/week. Sadhana Support dominates (333 of 593), then HY (110) and IE (92). Duration: 401 single-day, 103 four-day, 46 five-day, max 9 days.

## The process the sheet encodes

Lead times are counted **backwards in weeks** from the program start, with different owners per Program Category:

| Milestone | IE / HY | Satsang & PCS |
|---|---|---|
| Program dates fixed with centres | 1 year ahead | — |
| Venue confirmation from centres | 10 weeks | 3 weeks |
| Ishanga allocation finalised | 9 weeks | 4 weeks |
| Ishanga schedule emails sent | 8 weeks | 3 weeks |
| Weblisting | 8 weeks | 3 weeks |

Owners are split by category *and* stage — IE: Vipul (dates, venue), Anuj + Uloopi (allocation), Anuj (emails), Samta (weblisting); HY: Dakshit throughout, Samta for weblisting; Satsang/PCS: Himani, Raghavendra, Arundhati, and Aryan/Anant/Nandan for weblisting.

The sheet also buckets programs by urgency: `>12 weeks`, `10–12`, `8–10`, `8`, `6–8`, `5–6`, `<5 weeks to start`.

## Where reality disagrees with the confirmed design

### 1. Ishanga qualifications are sets, not a cascading ladder — **blocking**

The interview established levels L1–L7 where a higher level can teach anything below it. The roster instead records named trainings, often several per person:

`Satsang` (29) · `SPS` (13) · `IE - 7D, 4D, IEC` (9) · `IEC` (4) · `IE - 4D, IEC` (4) · `Guru Pooja` (3) · `Shoonya Intensive` (2) · `IE - 7D, 4D` (1)

A single number cannot express "trained for IE 4D and IEC but not Guru Pooja". Set-of-Trainings can express a ladder (by granting a senior person all junior trainings); a ladder cannot express sets. Resolution needed before the schema is built.

### 2. Participants exist only as counts — **blocking**

`Foundation backend` supplies per-event counts: In Progress, Confirmed, Completed, Dropout, No Show — plus `Attendees(Auto)` per program in Master_Programs. There are **no participant names anywhere**. The confirmed design assumed named registration lists imported from the Foundation and per-participant, per-session attendance. That data does not exist today.

### 3. Venue is not modelled at all

The `Venue` column holds a *status* (Awaited 377 / Confirmed 211 / Online / NA), not a place. Actual venues are mixed into `Location/Center` alongside centres — `SS - Aroopa Hall`, `SY Lucknow (Sannidhi Hall)`, `SS - Shrine` are halls; `Noida`, `Kanpur`, `Faridabad` are centres; `Delhi/UP Region`, `National`, `Online` are neither. Hall capacities live separately in `Foundation backend`, keyed by IPRS ID. Migration must split this column into Centre + Venue, and venue capacity/facility data largely has to be built from scratch.

### 4. Venue confirmation is a milestone the design omits

Getting the centre to confirm a venue is its own tracked stage with a 10-week deadline. The schema treats venue as a simple field on the program.

### 5. Staffing status is tracked per program, not per slot

`Ishanga/Sewaka` is one status for the whole program (Not Confirmed 383 / Confirmed & Emailed 188). The design's per-slot invitations are finer-grained and better, but the familiar program-level roll-up should still be displayed.

### 6. Ownership is per category and per stage

The design has one undifferentiated Regional Coordinator role. Reality assigns each milestone to a named owner per category. Alerts should reach the right owner, not the whole team.

### 7. Slot usage is thinner than designed

Only `C Ishanga/HYT` (Conducting) and `S Ishanga/HYT` (Supporting) columns exist — filled on 143 and 43 of 593 rows respectively. The "up to 5 teachers" case isn't visible in this year's data. The slot-row design handles both; no change needed, but expectations should be calibrated.

## Data quality to fix during migration

- Centre names collide: `Gurugram`/`Gurgaon`, `Lucknow` vs `East/West/North/South Lucknow`, `Faridabad`/`Faridbad`.
- `Full Time IYC` vs `Full time IYC` (18 Ishangas are full-time at Isha Yoga Center; one is in France) — these need a home-centre concept beyond the region.
- Languages inconsistently written: `English/Hindi`, `English/ Hindi`, `English / Hindi`.
- Contacts embedded in free text: `Shayla 8383056374 / Meera...` in one cell; some rows hold two emails in one field.
- Teachers are referenced by first name only in Master_Programs (`Navin`, `Ramyashri`, `Ahmed`), which will not match the roster reliably — migration needs a human-reviewed name-matching pass.
- `Final Program Status` has drifted into 8 ad-hoc values (`NOT CONFIRMED`, `WEBLISTED`, `CONFIRMED`, `LINK MISSING`, `HOLIDAY`, `NOTIFY ISHANGA`, `WEBLISTING PENDING`, `IN ASAAN`) mixing lifecycle state with to-do notes.
- 1,600 rows of which 593 carry a program; the rest are blank scaffolding with formulas.
- The `ID` column is populated on only a minority of rows.

## Design implications

1. **Stage-deadline tracking is the sheet's real backbone** and deserves to be the dashboard's organising idea: "what is due this week, by owner". This matters more than the day-before reminders we specced.
2. **Per-category timelines** must be configurable — IE/HY run a 10-week cycle, Satsang a 3-week one.
3. **Venue and facility data must be created**, not migrated; plan a data-entry pass with centre representatives.
4. **The Trainings model** should be a set with an optional implication rule, pending the answer to the blocking question above.
