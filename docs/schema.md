# Database schema — v1

The relational schema for the Delhi/UP pilot. Vocabulary follows [CONTEXT.md](../CONTEXT.md); decisions are in [interview-notes.md](interview-notes.md); the reality check against the live sheet is in [sheet-analysis.md](sheet-analysis.md). Target database: PostgreSQL.

## Entity-relationship overview

```mermaid
erDiagram
    REGION ||--o{ CENTRE : contains
    CENTRE ||--o{ VENUE : has
    VENUE }o--o{ FACILITY : offers
    PROGRAM_CATEGORY ||--o{ PROGRAM_TYPE : groups
    PROGRAM_TYPE }o--o{ FACILITY : requires
    PROGRAM_TYPE ||--o{ SLOT_TEMPLATE : "default slots"
    PROGRAM_TYPE ||--o{ PROGRAM : "is run as"
    CENTRE ||--o{ PROGRAM : hosts
    VENUE ||--o{ PROGRAM : "at"
    PROGRAM ||--o{ SESSION : "has days"
    PROGRAM ||--o{ TEACHER_SLOT : needs
    PROGRAM ||--o{ PROGRAM_STAGE_STATUS : "milestones"
    PROGRAM ||--o| PROGRAM_REGISTRATION : "counts from Foundation"
    SESSION ||--o| SESSION_ATTENDANCE : "headcount"
    TEACHER_SLOT ||--o{ SHORTLIST_ENTRY : "ranked candidates"
    TEACHER_SLOT ||--o{ INVITATION : "one at a time"
    TEACHER_SLOT ||--o| ASSIGNMENT : "filled by"
    PERSON ||--o| TEACHER : "may be"
    TEACHER }o--o{ TRAINING : holds
    TRAINING ||--o{ SLOT_TEMPLATE : "required by"
    TEACHER ||--o{ SHORTLIST_ENTRY : "candidate in"
    TEACHER ||--o{ INVITATION : receives
    TEACHER ||--o{ ASSIGNMENT : holds
    TEACHER ||--o{ BLACKOUT_DATE : declares
    TEACHER }o--o{ LANGUAGE : "trained in"
    PROGRAM ||--o{ PROGRAM_COORDINATOR : "1–2"
    PERSON ||--o{ PROGRAM_COORDINATOR : "appointed as"
    PROCESS_STAGE ||--o{ STAGE_DEADLINE_RULE : "lead time per category"
    PROCESS_STAGE ||--o{ STAGE_OWNER : "owner per category"
    PERSON ||--o| LOGIN : "may sign in as"
    LOGIN }o--o{ PROGRAM_TYPE : "held to"
    LOGIN }o--o{ CENTRE : "held to"
```

## Trainings — the qualification model

One table covers Ishanga progression, IE formats, add-ons, and HY certification, because they differ only in how eligibility is checked.

**training**
| column | notes |
|---|---|
| id | PK |
| code, name | e.g. `SPS`, `SATSANG`, `IE`, `IEC`, `IE_4D`, `IE_7D`, `GURU_POOJA`, `SHOONYA`, `HYT` |
| kind | `ladder` \| `ie_format` \| `addon` \| `hy` |
| rank | ladder only: SPS=1, Satsang=2, IE=3. Higher implies all lower. |
| prerequisite_training_id | add-ons point at `IE` — only IE Ishangas may hold them |
| is_active | |

**teacher_training** — `teacher_id + training_id, trained_on (nullable)`. The set a person holds.

**Eligibility check** — given a slot's `required_training_id`:
- `kind = ladder` → the teacher's highest ladder rank must be ≥ the required rank (an IE Ishanga therefore qualifies for Satsang and SPS work without those rows existing).
- `kind = ie_format | addon | hy` → the teacher must hold that exact training. "All formats" is simply holding every `ie_format` row; "completion only" is holding just `IEC`.

This mirrors the roster exactly: someone recorded as `IE - 7D, 4D, IEC` holds the `IE` ladder rung plus three format rows.

## People

**person** — one row per human; every role points here so contact details live in one place.
`id, full_name, email, whatsapp_number (E.164), home_timezone, is_active`

**teacher** — anyone who conducts Programs. Ishanga vs Hatha Yoga Teacher is not a column: an HYT is a teacher holding the `HYT` training, an Ishanga one holding a ladder training. A person can be both.
`person_id (PK, FK→person), home_centre_id, is_active, notes`

**teacher_language** — `teacher_id + language_id` (hard eligibility gate). **language** — `id, name`.

**blackout_date** — `id, teacher_id, start_date, end_date, note` — days a teacher *cannot* teach.

**available_date** — `id, teacher_id, start_date, end_date, note` — days a part-time teacher *can* teach. Both are kept as merged ranges; `core/dates.py` turns the days somebody taps on the calendar into ranges and back.

**Role tables** (roles are rows, not flags):
- **centre_coordinator** — `person_id, centre_id, kind ('representative' | 'logistic')`
- **volunteer** — `person_id, centre_id` — directory only, by design
- **program_coordinator** — `person_id, program_id` (1–2 per program)

Application rule: a person with a `teacher` row cannot also hold `program_coordinator`.

## Places

**region** — `id, name, kind ('india'|'overseas'|'others'), timezone, is_active`. The 23 are loaded by migration 0019. **centre** — `id, region_id, name, city, timezone`.

**venue** — a single bookable hall, not a campus (Sadhguru Sannidhi has several).
`id, centre_id, name, address, ownership ('property'|'hired'), is_paid, hall_capacity, iprs_id (Foundation ref, nullable), is_active`

**facility** — `id, name`. **venue_facility** — `venue_id + facility_id`.

Venue suitability is **computed**: venue's facilities ⊇ program type's required facilities, and `hall_capacity ≥ program.expected_participants`.

## Catalog

**program_category** — `id, code, name` — IE, HY, Sadhana Support, Adv Pgm, Devi, Nurturing, Outreach, Training, Events, Holiday.

**program_type** — `id, category_id, name, typical_duration_days, cr_can_edit_timings, is_active`.

**session_template** — `program_type_id, day_number, start_time, end_time` — default timings, copied onto each new session; the highest day number at or below a session's day applies.

**program_type_facility** — `program_type_id + facility_id`.

**slot_template** — default teacher slots copied to each new Program of this type.
`id, program_type_id, role ('conducting'|'supporting'), required_training_id, sort_order`

## Programs

**program**
| column | notes |
|---|---|
| id | PK |
| program_type_id, centre_id, venue_id, language_id | venue nullable until confirmed |
| status | `planned → venue_confirmed → staffed → weblisted → completed`; `cancelled` from any pre-completed state |
| start_date, end_date | 1–9 days in practice |
| expected_participants | drives capacity check |
| event_link | the public `isha.co` URL produced by weblisting |
| asaan_status | `scheduled` \| `not_scheduled` \| `na` |
| foundation_event_id | links to the registration feed |
| notes, created_by, created_at | |

Status transitions live in one place in application code. Weblisting an understaffed program warns, never blocks.

**session** — `id, program_id, session_date, start_time, end_time`. Times are local to the venue's centre.

`program` also carries `enrolment_meeting_date` and `support_email`, both entered by the centre representative.

**teacher_slot** — copied from `slot_template` at creation, editable per run.
`id, program_id, role ('conducting'|'supporting'|'practice_correction'|'observing'|'monitoring'), required_training_id, sort_order, is_required`. Only required seats count towards Staffed; extra seats are added by coordinators.

## Stage deadlines — the dashboard's backbone

The region works to milestones counted backwards in weeks, with different lead times and owners per Program Category. These three tables make that configurable instead of hard-coded.

**process_stage** — `id, code, name, sort_order` — dates fixed, venue confirmation, teachers invited, teachers confirmed, weblisting. `program_stage_status.completed_automatically` says whether the system ticked a milestone (and may untick it) or a person did (and it stays). The program's status is computed from these facts in `core/lifecycle.py`.

**stage_deadline_rule** — `id, program_category_id, process_stage_id, weeks_before` — e.g. IE + venue = 10; Sadhana Support + venue = 3.

**stage_owner** — `id, program_category_id, process_stage_id, region_id (nullable: every region), person_id` — who is accountable; alerts route here rather than to the whole team.

**program_stage_status** — `program_id + process_stage_id, status ('pending'|'done'|'na'), due_date (computed from rule), completed_at, completed_by`.

The main screen is a query over this table: *stages past or near their due date, grouped by owner.*

## Registration & attendance

No participant table by design — the Foundation supplies **counts only**, never names.

**program_registration** — one row per program, refreshed from the Foundation feed.
`program_id (PK), registered, confirmed, dropout, no_show, attended, capacity, synced_at`

**session_attendance** — the region's own day-wise headcount, entered by a teacher or program coordinator.
`session_id (PK), attendee_count, marked_by, marked_at`

## Assignment workflow

**shortlist_entry** — `id, teacher_slot_id, teacher_id, rank, added_by`.

**invitation** — at most one `pending` per slot (partial unique index on `teacher_slot_id WHERE status='pending'`).
`id, teacher_slot_id, teacher_id, status ('pending'|'accepted'|'declined'|'expired'|'withdrawn'), sent_at, deadline_at, responded_at, response_channel`

`status` also takes `'draft'`: placed but not sent, invisible to the teacher, no deadline. The partial unique index covers `draft` and `pending` together — one open invitation per slot. `reason` holds a decline's reason, `override_reason` why somebody away was placed, `placed_by` who placed them.

Deadline = min(sent + 7 days, program start − 2 days). Each invitation is queued as one `notification` row per channel the teacher can be reached on; `notification.send_by` pins a row to one channel (blank means "the first that works"). On decline or expiry the system *proposes* the next shortlist entry; a coordinator click creates the next invitation — never automatic.

**assignment** — `id, teacher_slot_id (unique), teacher_id, invitation_id, created_at, withdrawn_at, withdrawal_reason, withdrawn_by ('teacher'|'coordinator'|'system'), is_emergency, reconfirm_requested_at, reconfirm_token`.

`assignment.did_not_attend` — marked after the program; it then stops counting towards targets.

**teacher_note** — `teacher_id, text, by (person), at` — a nurturing coordinator's notes; making somebody inactive or experienced writes one too. `teacher` also gains `additional_centres` (many-to-many, same region) and `experienced_override`.

**support_job** — `program_id, kind, start_date, end_date, participants` — an online job belonging to an IE program (`whatsapp_group`, `pre_step7_group`, `pre_step7_webinar`, `step7_proctoring`), one of each kind per program. Its seats are `teacher_slot` rows with `support_job_id` set; program-level staffing counts ignore them.

**support_job_template** — `program_type_id, kind, anchor ('start'|'end'), offset_days, duration_days, participants_per_ishanga (0 = fixed), seats, role, required_training_id, sort_order` — which jobs a type gets and when; copied onto each new program.

**feedback** — `assignment_id (one-to-one), token, answers (JSON), created_at, submitted_at, edited_at, first_seen_at, flag_note, flagged_by, flagged_at, review_note, reviewed_by, reviewed_at` — made the day after a program for each Conducting and Supporting part-time Ishanga; empty `submitted_at` means still missing. The questions are in `core/feedback.py`. `program_type.feedback_form` — `'satsang'|'note'|'none'`.

**hand_message** — `name, subject, body, is_active` — messages coordinators send by hand; `{name}` and `{team}` filled in.

`program_type.counts_towards` — `'in_person'|'online'|'none'`: which yearly target its programs count towards. The targets themselves are settings (`in-person-target`, `in-person-period`, `online-target-per-month`, `count-observing`), per region. Progress is computed in `core/progress.py`, never stored.

**staffing_event** — `program_id, teacher_slot_id, teacher_id, kind, note, by (person), at` — the staffing history shown on the program page: drafted, asked, sent, accepted, declined, pulled out, emergency, removed, kept, overridden. Withdrawal reopens the slot. `picked_by_teacher` marks an assignment the teacher took from the Sadhana Support open call themselves. When a program's dates move after the teacher said yes, `reconfirm_requested_at` is set and the token signs the yes/no link; "no" withdraws them.

## Notifications & settings

**notification** — every outbound message, scheduled or sent; doubles as the audit log.
`id, person_id, kind ('invitation'|'nudge'|'program_reminder'|'brief'|'weblisted'|'stage_due'|'proposal'|'chat_link'), program_id?, invitation_id?, channel ('email'|'telegram'|'whatsapp'), scheduled_for, sent_at, status, dedupe_key (unique)`

## Program brief

**brief_recipient** — one person's place on one Program's brief; unique on `(program_id, person_id)`.
`id, program_id, person_id, role_label, sort_order, standing ('awaiting'|'confirmed'|'problem'), responded_at, response_channel, note, copy_channel, copy_address, copy_reference, copy_fingerprint, circulated_at, token`

The last five columns are what make the card live. `copy_reference` is the provider's id for the message that was sent — a Telegram `message_id` — and `copy_fingerprint` is a digest of what that copy currently shows, so a refresh that would change nothing is skipped rather than attempted (Telegram treats a no-op edit as an error). Email copies have a `copy_channel` and no `copy_reference`: they were delivered but cannot be rewritten, so **`circulated_at` answers "have they been written to", `copy_reference` answers "can their copy be edited"**, and conflating the two re-sends the brief to every email recipient on every run.

`token` signs the no-login `/brief/<token>/confirm/` link, on the same reasoning as `invitation.token`.

Confirmation is deliberately not a column on `assignment`: coordinators confirm too, and they hold no assignment. See ADR-0003.

**setting** — `key, value` — reminder offsets, nudge days, the reminder on/off switch, so tuning needs no developer. Edited on the `/settings/` screen.

**region_setting** — `region_id, key, value` — one region's own value, overriding the shared `setting`. `Setting.get(key, region=…)` reads it first. The settings screen stores a row only when the region's value differs from the shared one.

**message_template** — `kind, channel ('email' | 'chat'), subject, body, is_active` — an admin's own wording for one message; absent means the built-in wording in `core/wording.py`. Each queued `notification` stores both versions it was rendered to (`subject`/`body` and `chat_subject`/`chat_body`), so the log shows exactly what each channel sent.

**login** — `user_id (FK→auth user), person_id (nullable), role ('admin' | 'staffing' | 'nurturing' | 'centre_rep' | 'teacher' | 'custom'), can_add, can_edit, can_delete` plus three many-to-many scopes: **regions** (required for staffing, nurturing and custom; admins cover every region; a centre representative's region is their centre's, a teacher's their serving region), and **program_types** and **centres** (empty means all within the regions). One row per person who may sign in. The fixed roles are presets of the same abilities; a centre representative's centre is read from their `centre_coordinator` row so the two cannot disagree. Admin also sets Django's `is_staff`/`is_superuser`, so the back office follows the role.
