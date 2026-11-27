# Data model

Their design: a Google Sheets workbook, one sheet per table. This file keeps the **logical**
model (tables, fields, rules) and drops Sheets-specific detail except where it shapes the data.

## Conventions

- Keys: string with a prefix and random suffix, never reused (`PRG-7f3a9c`).
- Dates `yyyy-mm-dd`; timestamps ISO 8601 in Asia/Kolkata.
- Many-to-many values live in child tables. Only exception: feedback answers, stored as JSON.
- Nothing is deleted (except an withdrawn offer row — see Offers). Masters have `active`;
  scheduling records have `status`.
- Every create, change and status move also writes an AuditLog row.

## Table map

| Group | Tables |
| --- | --- |
| Location and language | Regions, Centers, Languages |
| Program setup | ProgramTypes, ProgramTypeRoles |
| Rules | RegionRules, Settings, EmailTemplates |
| Staff | Users, UserRoles, UserRegions, UserCenters |
| Ishangas | Ishangas, IshangaLanguages, IshangaCenters, IshangaNotes |
| Calendar | Programs, ProgramRequirements |
| Availability | Offers, AwayDays |
| Scheduling | Assignments, AssignmentHistory |
| Feedback | FeedbackQuestions, Feedback, FeedbackReviews |
| Logs | EmailLog, AuditLog |

## Masters

**Regions** — `region_id` (REG-), `name` (unique, e.g. "Delhi and UP"), `region_type`
(India / Overseas / Others), `active`.

**Centers** — `center_id` (CEN-), `region_id` (required), `name` (unique within region), `active`.

**Languages** — `language` (key), `active`. Seed: English, Hindi, Tamil, Telugu, Kannada,
Marathi, Gujarati, Malayalam, Bengali, Spanish, Italian, French, German, Russian,
Traditional Chinese, Simplified Chinese, Bahasa.

**ProgramTypes** — `type_id` (TYP-), `name` (unique), `short_name`, `abbreviation` (3 letters),
`kind` (Program / Activity), `default_mode` (In Person / Online / Streamed), `length_days`,
`counts_towards` (InPerson / Online), `feedback_form` (Satsang / Note / None), `schedule_tab`,
`ratio_based` (bool), `setup_day_before` (bool), `active`.

**ProgramTypeRoles** — key (`type_id`, `role`). `role` (Conducting / Supporting),
`eligible_categories` (Satsang, SPS — SPS never for Conducting), `default_min` (ignored for
Supporting when ratio-based). Observing and Monitoring need no row.

**RegionRules** — `region_id` (key), `in_person_min` (6), `period` (Year / Half-year),
`online_per_month` (1), `participants_per_ishanga` (30). Missing row = defaults.

**Settings** — key/value; see the time windows table in 05-rules.md.

**EmailTemplates** — `template_id` (system ids: assign, remind, alert, schedule, change,
emergency, decline, fbremind, fbescalate, avail, cancel), `name`, `subject`, `body` (both may
use `{fields}`), `button` (IshangaPortal / App / None), `sent_by` (System / Manual), `active`.
Placeholders: name, program, place, date, role, setup, region, reason, days, roster, change, count.

## People

**Users** (staff and Center POCs) — `user_id` (USR-), `name`, `email` (unique, sign-in),
`phone`, `active`.

**UserRoles** — (`user_id`, `role`): SystemAdministrator / RegionalCoordination / Scheduling / CenterPOC.

**UserRegions** — (`user_id`, `region_id`). Required for Coordination and Scheduling; also set
for Center POC. Admin needs none.

**UserCenters** — (`user_id`, `center_id`). Required for Center POC; center must be in one of
the user's regions.

**Ishangas** —

| Field | Rule |
| --- | --- |
| `ishanga_id` | ISH- |
| `name`, `phone` | |
| `email` | unique; sign-in |
| `category` | Satsang / SPS |
| `trained_on` | date |
| `region_id` | they support only programs here |
| `home_center_id` | in their region |
| `status` | Active / Inactive |
| `experienced_override` | bool; clears "newly trained" |
| `commit_in_person` | int, nullable; personal target; ≥ regional minimum after period conversion |
| `commit_period` | Year / Half-year |
| `commit_online` | int per month, nullable; ≥ regional minimum |
| `profile_reviewed_at` | empty until the Ishanga saves their profile once |
| `created_at` | |

**IshangaLanguages** — (`ishanga_id`, `language`). At least one.

**IshangaCenters** — (`ishanga_id`, `center_id`). Additional centers; same region; not home.

**IshangaNotes** — `note_id`, `ishanga_id`, `text`, `by_user_id`, `at`. Coordinator notes and
status-change remarks.

## Programs and scheduling

**Programs** —

| Field | Rule |
| --- | --- |
| `program_id` | PRG- |
| `type_id` | |
| `start_date`, `end_date` | end ≥ start |
| `mode` | In Person / Online / Streamed |
| `status` | Confirmed / Completed / Cancelled; nightly job sets Completed after end date |
| `region_id` | |
| `center_id` | required unless Online; in the region |
| `language` | one per program |
| `participants` | required when the type is ratio-based |
| `source` | Imported / Created |
| `created_by`, `created_at` | |

**ProgramRequirements** — (`program_id`, `role`) → `required`. Per-program override.

**Offers** — `offer_id` (OFR-), `ishanga_id`, `program_id` (in the Ishanga's region),
`offered_at` (must be ≥ cutoff days before start). Unique per Ishanga + program. Withdrawing
**deletes** the row (and writes the audit log).

**AwayDays** — (`ishanga_id`, `date`) unique, `marked_at`. Marking removes that day's
in-person offers.

**Assignments** —

| Field | Rule |
| --- | --- |
| `assignment_id` | ASG- |
| `program_id`, `ishanga_id` | one *active* assignment per Ishanga per program |
| `role` | Conducting / Supporting / Observing / Monitoring |
| `status` | see life cycle below |
| `placed_by` | System or user |
| `override_reason` | required when placed outside soft rules, or removed |
| `approved_at` | when sent |
| `sent_at` | basis for reminder and alert ages |
| `responded_at` | |
| `reason` | Ishanga's decline or emergency reason |
| `emergency_at` | |
| `moves_from_assignment_id` | set on a move request; that one is released on accept |
| `replaced_by_assignment_id` | set on a declined/emergency one once a replacement is asked |
| `last_reminded_at` | |

**AssignmentHistory** — `assignment_id`, `at`, `by` (user, Ishanga or System), `event` text
(e.g. "Approved", "Accepted", "Reminder sent", "Asked to move from …").

### Assignment life cycle

Active statuses: **Suggested, Awaiting acceptance, Accepted.**

| From | To | By |
| --- | --- | --- |
| — | Suggested | Draft from offers, or scheduler placing into an unsent program |
| — | Awaiting acceptance | Scheduler asking directly (program sent, within 14 days, a replacement, or a move) |
| Suggested | Awaiting acceptance | Scheduler sends the program |
| Suggested | Removed | Scheduler removes or moves the draft |
| Awaiting acceptance | Accepted / Declined | Ishanga |
| Accepted | Declined | Ishanga withdraws > 7 days ahead |
| Accepted | Emergency change | Ishanga withdraws ≤ 7 days ahead |
| Emergency change | Accepted | Scheduler keeps them |
| Awaiting acceptance, Accepted, Emergency change | Released | Replaced; moved elsewhere on accepting a move; released; program cancelled |
| Awaiting acceptance, Accepted | Removed | Scheduler removes, with a reason |
| Accepted | Completed | Nightly job after end date |
| Completed | Did not attend | Coordinator or scheduler; reversible |

```
                 send                accept
 (draft) Suggested ───► Awaiting acceptance ───► Accepted ──nightly──► Completed ◄─► Did not attend
      │                    │      │                 │   │
      │ remove/move        │      │ decline         │   │ withdraw ≤7d
      ▼                    │      ▼                 │   ▼
   Removed                 │   Declined ◄──withdraw─┘  Emergency change ──keep──► Accepted
                           │                >7d            │
                           └──── Released ◄────────────────┘  (replaced / moved / cancelled)
```

## Feedback

See 07-feedback.md for the questions. Tables:

**FeedbackQuestions** — `key`, `section`, `question`, `type`, `required`.

**Feedback** — `feedback_id` (FBK-), `assignment_id` (unique; only Completed Conducting or
Supporting on a type whose form is not None), `program_id`, `ishanga_id` (copies for reading),
`submitted_at` (updated on edit), `answers` (JSON keyed by question key).

**FeedbackReviews** — `feedback_id` (key), `manual_flag_note`, `flagged_by`, `flagged_at`,
`reviewed_by`, `reviewed_at`, `review_note` (action taken), `seen_at` (first opened; drives
the unread badge). Mark reviewed clears all flags; reopen empties the review fields.

## Logs

**EmailLog** — `email_id`, `template_id`, `sent_at`, `subject`, `body` (as rendered), `to`,
`cc` (lists of name + email), `program_id`.

**AuditLog** — `at`, `by`, `action`, `detail`, `ref_type` (Program / Ishanga / Assignment /
Feedback / Setting), `ref_id`.

## Derived values (computed, never stored)

| Value | How |
| --- | --- |
| Requirement per role | Program override → else ratio (ratio-based Supporting) → else type default |
| Program state | Cancelled; **Done** if past; **Short** if an emergency is open or (after sending) an active count is below a requirement; **Not scheduled** if nothing placed; **Draft** if any Suggested; **Waiting** if any Awaiting acceptance; else **Confirmed**. Prototype also has **Open** = nothing placed and nothing required. |
| Availability for a program | R-12 in 05-rules.md |
| Newly trained | `trained_on` within 365 days, no Completed Conducting/Supporting assignment, no override |
| Progress | R-72, R-73 |
| Reply age | today − `sent_at`, for Awaiting acceptance |
| Last volunteered | latest end date of a Completed assignment |
| Automatic feedback flags | 07-feedback.md |

## Integrity rules

1. An Ishanga, a program and every center they touch share one region.
2. No two active in-person assignments for one Ishanga overlap (setup day counts for Satsang
   Ishangas on a satsang). A move request is the only allowed overlap.
3. SPS Ishangas never Conduct. Newly trained Ishangas never Conduct.
4. A Suggested assignment is never visible to the Ishanga.
5. Removing, overriding or releasing needs a reason and writes history and the audit log.

**Our system:** we already have Region, Centre, Language, ProgramType, Program, Teacher
(with languages, trainings, home centre, serving region, commitment), TeacherSlot,
Assignment, AvailableDate, BlackoutDate, MessageTemplate, Notification and Setting tables.
Rough matches: their Offers ≈ our open-call picks and AvailableDate; AwayDays ≈ our
BlackoutDate; ProgramTypeRoles ≈ our SlotTemplate (per role, a required training); Category ≈
the teacher's highest training rung; their Suggested (draft) ≈ our ShortlistEntry; their
Awaiting acceptance → Accepted/Declined ≈ our Invitation (pending, accepted, declined,
expired, withdrawn, with a deadline) leading to an Assignment. Not in ours: expectation
targets and progress, feedback forms and flags, move requests, emergency-change status,
Did not attend, Observing/Monitoring roles, online activities with participant ratios.
