# Integration plan — part-time Ishanga scheduling into our system

**Status:** being built on the `part-time-integration` branch. **Stage A built** (27 Nov 2026). **Stage B built** (28 Nov 2026). **Stage C built** (28 Nov 2026). **Stage D built** (28 Nov 2026). **Stage E built** (28 Nov 2026) — the IEO timings are a first guess, see section 7 item 6. **Stage F built** (28 Nov 2026). All six stages are built.
**For:** Praful, and the technical volunteer who will build it.
**Built on:** files 01–11 in this folder (their design) and our own system as it stands
after the October review (`docs/workflow.md`).

The "Where" columns name real files, so the builder can start straight away. Everything
else is plain English.

---

## 1. The whole plan on one page

We take their design into our system. We do **not** build a second tool.

Most of their ideas already have a home with us:

| Their word | Ours | What we do |
|---|---|---|
| Ishanga (part-time, Satsang or SPS) | Part-time Teacher with an SPS or Satsang training | Keep ours. Add a few fields. |
| Category (Satsang / SPS) | The teacher's highest training rung | Keep ours. Nothing to add. |
| Away day | Blackout date | Keep ours. It becomes a soft rule: sorted lower, not blocked. |
| Scheduling Team | Staffing coordinator | Keep ours. |
| Center POC | Centre representative | Keep ours. Add a monthly schedule message. Hide drafts and unanswered requests from them. |
| Request → Accept / Decline | Invitation | Keep ours. Add a **draft** step and a reason on decline. |
| Program type roles | Slot templates | Keep ours. Add **extra** seats and two new roles. |
| Schedule confirmed email | Program brief | Keep ours. The brief already does this, better. |
| Email | Email **and** Telegram | Keep ours. Every new message goes on both. |

What is genuinely **new** for us:

1. **Many regions.** All 23, each with its own staff and settings.
2. **A new way to place Ishangas:** the team drafts, then sends, then the Ishanga accepts.
   Our first-to-pick open call goes away.
3. **Observing and Monitoring** seats, and the **newly trained** rule.
4. **Pull-outs:** a reason on every decline, and **emergencies** when someone pulls out
   within 7 days.
5. **Yearly targets and progress:** who is behind, who has gone quiet.
6. **Feedback** after each program, and a screen to read it.
7. **Support jobs on IE programs:** the 40-day WhatsApp group, and for IEO the Pre-Step 7
   webinar, the Pre-Step 7 WhatsApp group and the Step 7 proctoring.
8. A new role: the **Ishanga nurturing coordinator**.

We build it in **six stages**, A to F (section 4). Each stage works on its own and is
tested before the next starts.

---

## 2. What you decided (27 Nov 2026)

| # | Question | Your answer |
|---|---|---|
| 1 | How do Ishangas get placed on Satsang and practice-correction programs? | **The team places them**, using the numbers, the rules and their own judgement. Then the Ishanga accepts or declines. **No "offer" step.** |
| 2 | What do Ishangas still tell us ahead of time? | **Days free and days away**, on their calendar page, as today. |
| 3 | The Sadhana Support open call (first to pick gets the date)? | **Switched off.** |
| 4 | Which of their extra pieces do we take? | **All four:** targets and progress, feedback, online support jobs, Observing and Monitoring. |
| 5 | Which regions? | **All 23, from the start.** |
| 6 | What do other regions use the system for? | **Everything, like Delhi/UP:** venues, deadlines, weblisting, the brief, all program types. |
| 7 | Whose centre list? | **Ours for Delhi/UP.** Other regions' centres get added later, on a screen in the system. No bulk load of their 580. |
| 8 | Are the WhatsApp groups, Pre-Step 7 webinar and Step 7 proctoring programs? | **No.** They are jobs that belong to an IE program. (WhatsApp group: after every IE. The other two: IEO only.) |
| 9 | Their "Regional Coordination Team"? | **A new fixed role, called "Ishanga nurturing coordinator."** |

**Changes after review (27 Nov 2026):**

| # | Change |
|---|---|
| 10 | **No personal targets.** Every Ishanga works to their region's target. |
| 11 | **Training dates come later.** Until they arrive, nobody counts as "newly trained." |
| 12 | **No reply and emergency alerts go to the staffing coordinator.** Not the centre rep. |
| 13 | **Centre reps never see drafts**, unanswered requests or declines. Only confirmed people. |
| 14 | **A day away is a soft rule.** The person is sorted lower and can still be placed, with a reason. |
| 15 | **One Admin role, always all regions.** Several people can be Admin. **Every other role is held to one or more regions.** |

---

## 3. What stays exactly as it is

- The program flow: add → venue → staff → weblist → brief → reminders → run.
- Automatic status, the two ticks, the milestones and deadlines.
- Bulk adding programs.
- The program brief and its Confirm buttons.
- Teachers marking free days and away days on a tap-the-day calendar.
- Re-confirming teachers when dates change. Cancel frees everybody.
- Message templates and the settings screen. (They gain a region picker.)
- The Telegram bot. (It gains a few buttons.)
- The words: "centre", and "Teacher" in the code and data. Messages still say "Ishanga"
  for anyone with a training rung.
- Full-time teachers and Hatha Yoga teachers: invited as today. Targets and feedback are
  for part-time Ishangas only.

---

## 4. The six stages

| Stage | What it gives you | Rough size |
|---|---|---|
| **A. Many regions** | Every region with its own staff, settings, centres, time zone | Medium |
| **B. New way to place Ishangas** | Draft → send → accept. Extra seats. Observing and Monitoring. Emergencies. A "today" list. A month planner. Open call removed. | Large |
| **C. Targets and progress** | Who is behind or quiet. Fairer suggestions. The nurturing coordinator's screens. | Medium |
| **D. Feedback** | The form after each program, reminders, and a screen to read it | Medium |
| **E. IE support jobs** | WhatsApp group, Pre-Step 7 webinar and group, Step 7 proctoring, on each IE / IEO program | Medium |
| **F. Centre reps and wrap-up** | Monthly schedule per centre, reports, docs | Small |

**Why this order.** Every later stage needs to know "which region?" for its settings, so
A comes first. B is the heart of the change. C makes B fairer. D and E stand on their own.
F tidies up.

---

### Stage A — Many regions

**What people will notice**

- **Admin is the only all-region role.** Several people can be Admin. Every admin sees
  and does everything, in every region.
- **Every other role is regional:** staffing coordinators, nurturing coordinators, centre
  reps, teachers and custom logins. Each is held to one or more regions, and sees only
  those.
- Each region has its own settings: reminder days, targets, message sign-off.
- An admin can add centres to a region on a screen.
- Messages go out at 8 am **local time** for the region, not Delhi time.

**What changes in the system**

| Where | What |
|---|---|
| `core/models/places.py` → `Region` | Add `kind` (India / Overseas / Others), `timezone`, `is_active`. Load the 23 region names from their Excel. Keep our names "Delhi/UP" and "IYC Coimbatore". |
| `core/models/places.py` → `Centre` | No change to fields. Delhi/UP keeps its 19 centres. Other regions start empty. |
| New screen: **Regions and centres** | Admin adds or edits a region's centres (name, city, time zone, active). |
| `core/models/access.py` → `Login` | Add a `regions` scope, next to `centres` and `program_types`. **Required** (at least one) for every role except Admin. Admin ignores it and always covers all regions. A centre rep's centres must sit inside their regions. A teacher's region is their `serving_region`. |
| `core/models/access.py` → `Login.Role` | Add **Ishanga nurturing coordinator**. Let one login hold **more than one** role (their design: one person is often staffing *and* nurturing). |
| `core/access.py` → `programs_for`, `can` | Filter by region as well as centre and type. Teachers listed by their `serving_region`. |
| `core/models/notifications.py` → `Setting` | Add a per-region layer: a new `RegionSetting` table (region, key, value). `Setting.get(key, region=…)` looks there first, then at the global value. |
| `core/views.py` → `settings_page` | Region picker at the top. |
| `core/models/process.py` → stage owners | Add a region, so each region's owners get their own alerts. |
| `core/notify.py` → `at_local_hour`, `SIGNOFF` | Use the program's region time zone. The sign-off ("Isha Delhi/UP program scheduling") becomes a `{region}` fill-in word. |
| `core/scheduling.py` → `default_region` | Bulk add asks which region. |
| Dashboard, program list, teacher list | A region filter for anyone who covers more than one. |
| Languages | Add the ones their design lists that we lack (Tamil, Telugu, Kannada, and others). |

**Done when:** a test region with one centre, one staffing login and one program works
end to end, and Delhi/UP staff cannot see it.

---

### Stage B — The new way to place Ishangas

This is the heart of the change.

**What people will notice**

*The staffing coordinator:*

1. Opens a **month planner**: one month, one program type (say, Monthly Satsang, March).
   One row per program. Each seat is a circle: grey = empty, dashed = draft,
   amber = waiting, green = confirmed, red = short.
2. Taps a seat. Sees the best Ishangas for it, with why: free that day, home centre,
   how far behind their target, how many they did this year.
3. Places someone. **If the program is more than 14 days away and not sent yet, this is
   a draft.** The Ishanga sees nothing yet.
4. Can press **"Suggest a draft"** to fill every empty required seat in the month with
   the top name. Then changes what they like.
5. Presses **Send**, for one program or for the whole month after a preview.
   Each Ishanga gets the request on Telegram and email, with Accept and Decline.
6. Inside 14 days, or on a program already sent, placing someone **asks them at once**.
   No draft.
7. Can add **extra** Supporting seats. A satsang needs 1 Conducting and at least
   1 Supporting, but can take more.
8. Can add **Observing** (newly trained, to learn) and **Monitoring** (experienced, to
   watch a newly trained one) seats to any program. These are never required.

*The Ishanga:*

- Gets requests and answers them, as today.
- Must give a **reason** to decline.
- Can **pull out** of something they already accepted, from their page or Telegram.
  Within 7 days of the program this is an **emergency**: the staffing coordinator hears
  at once.

*The centre rep:*

- Sees only **confirmed** people on their centre's programs. Never drafts, never
  requests still waiting for an answer, never declines.
- The open-call page disappears.

*The "Today" list* (the staffing screen, reshaped). In this order:

1. Emergencies. Each with the 3 best replacements and one-tap "Ask". Or "Keep" if the
   person can come after all.
2. Programs in the next 30 days that are short after sending.
3. Requests with no answer for 5 days or more. Remind, or ask someone else.

**The rules for who can take a seat**

| Rule | Hard or soft |
|---|---|
| Inactive | Hard. Never shown. |
| Missing the training the seat needs (so an SPS Ishanga never conducts a satsang) | Hard |
| Newly trained, on a **Conducting** seat | Hard |
| Doesn't speak the program's language | Hard |
| Serves another region | Hard |
| Marked the day away | **Soft.** Sorted lower, marked "away that day". Can still be placed, but the coordinator must give a reason. |
| Already on another program those days | Shown, marked "already on…" |
| Not their home centre or one of their extra centres | Soft. Sorted lower, never hidden. |

**Newly trained** means: got their highest rung within the last year, has never
conducted or supported, and the nurturing coordinator has not marked them experienced.
Training dates will be provided later. Until someone has a date, they do **not** count
as newly trained, so nobody is blocked by missing data.

**Setup day.** A Satsang Ishanga on a Monthly Satsang also does setup the day before.
That day counts when checking clashes and away days. The request says "Setup is on
{day before} afternoon."

**The order candidates are shown in**

1. Not already on something those days.
2. Not away.
3. Not already asked about this program.
4. Free by their own calendar (then "no dates given", then "not on their free days").
5. Furthest behind their yearly target *(arrives in Stage C)*.
6. Fewest programs this calendar year.
7. Home centre, then extra centres, then the rest.
8. Name.

**What changes in the system**

| Where | What |
|---|---|
| **Remove** `core/open_call.py`, `core/tests_open_call.py`, `templates/my_open_call.html` | The open call goes. |
| `core/urls.py`, `core/views.py` → `my_open_call`, `take_off`; `add_programs` (the `open_call.announce` call) | Remove. "Take off" becomes the general **Remove** (with a reason), on any assignment. |
| `core/telegram_bot.py` → `handle_open_call_button` | Remove. Add "Pull out" on `/schedule` items, and ask for a reason after Decline. |
| `core/notify.py` → `open_call_actions`, `open_call_monthly`, and its line in `queue_all` | Remove. Settings `open-call-months`, `open-call-rungs` deleted. Old `open_call` and `picked` messages stay in the log. |
| `core/models/workflow.py` → `Assignment.picked_by_teacher` | Keep, for history. |
| `core/models/workflow.py` → `Invitation.Status` | Add **Draft**. A draft has no `sent_at`, no deadline, no message, and is hidden from the teacher. Add a `reason` field (why they declined). |
| `core/inviting.py` → `send_invitation` | Split into **place** (draft or ask-now, by the 14-day rule) and **send** (draft → pending, queue the message). Add `send_month(type, month)` with a preview. Add `suggest_draft(type, month)`. |
| `core/models/programs.py` → `TeacherSlot`; `core/models/catalog.py` → `SlotTemplate` | Add `is_required` (yes for template seats, no for extras). Add roles **Observing** and **Monitoring**. "Staffed" and "short" count required seats only. |
| `core/lifecycle.py` → `slot_facts` | Count required seats only. |
| `core/models/programs.py` → `TeacherSlot.eligible_teachers` | Add the newly-trained gate on Conducting seats. |
| `core/models/people.py` → `Teacher` | Add `additional_centres` (same region, not home), `experienced_override`, and a computed `is_newly_trained` (from `TeacherTraining.trained_on`). |
| `core/models/catalog.py` → `ProgramType` | Add `setup_day_before` (on for Monthly Satsang only). |
| `core/inviting.py` → `clashes`, `is_blacked_out`, `rank_candidates`, `assess` | Widen the date range by the setup day. New sort order above. Replace "lightest upcoming load" with "fewest this year". Add a `reason`/`explain` line per candidate. A blackout no longer blocks: placing someone who is away asks the coordinator for a reason, kept on the assignment history. |
| `core/models/workflow.py` → `Assignment` | Add `withdrawal_reason`, `withdrawn_by` (teacher / coordinator / system), `is_emergency`. Teacher pull-out within `emergency-window-days` (7) sets the emergency flag. "Keep" clears it. |
| New: an **assignment history** table | Who placed, sent, removed, kept, and why. Their design needs this; our message log doesn't cover it. |
| Program page and centre rep screen (`core/views.py` → `program_detail`, `program_local`; their templates) | A centre rep sees only accepted people. Drafts, pending requests and declines are hidden from them. |
| `core/notify.py` + `Notification.Kind` + `core/wording.py` | New messages, each on email and Telegram, all to the **staffing coordinators** covering the program: **no reply after 5 days**, **emergency**, **pulled out**, **declined with reason**. The centre rep is not sent these. New settings: `draft-or-ask-days` 14, `no-reply-alert-days` 5, `emergency-window-days` 7. |
| `core/views.py` → `staffing`; `core/inviting.py` → `slots_needing_attention` | Reshape into the "Today" list above. |
| New screen: **month planner** | `/plan/<year-month>/<program type>/`. Rows, seat circles, tap a seat to see candidates (reuses `slot_detail`). Works on a phone. No drag-and-drop at first. |
| `core/views.py` → `my_programs` | A "Can't make it any more" button, with a reason. |
| Data | Add a Supporting seat (SPS) to Monthly Satsang's slot template. Look at the 15 part-time teachers who have no training rung at all. (`trained_on` dates come later.) |

**Done when:** a month of Delhi/UP satsangs can be drafted, sent, accepted, declined with
a reason, and pulled out of in an emergency, with every message arriving on both channels.

---

### Stage C — Targets and progress

**What people will notice**

- Each part-time Ishanga has a target: by default **6 in-person a year** and
  **1 online a month**. Each region can change these. Everyone in a region has the same
  target; there are no personal targets.
- Progress counts what's **done and what's coming** (accepted and waiting), in any role.
- The Ishanga sees **"Your year"** on their page: a bar for in-person, 12 boxes for
  online months.
- The **nurturing coordinator** gets a home screen:
  - Four numbers: programs in the next 30 days fully confirmed; active Ishangas; Ishangas
    who marked their dates for the next six weeks; feedback received in 90 days.
  - Four lists: **Behind**, **Quiet 90+ days**, **Newly trained**, **Pulled out recently**
    (last 120 days). Each row: call, message, add a note.
- On an Ishanga's record they can: add notes, set active / inactive with a note, mark
  experienced, edit the profile.
- They and staffing can select several Ishangas and send them a **hand-written-style
  message** from a template (for example, "Thank you for the year").
- Staff can mark **Did not attend** after a program. It stops that one counting.
- The month planner shows each candidate's progress.

**What changes in the system**

| Where | What |
|---|---|
| Region settings (Stage A) | `in-person-target` 6, `in-person-period` year / half-year, `online-target-per-month` 1, `participants-per-ishanga` 30, `count-observing` yes. |
| `core/models/catalog.py` → `ProgramType` | Add `counts_towards`: in-person / online / none. |
| `core/models/workflow.py` → `Assignment` | Add `did_not_attend` (staff can switch it back). |
| New `core/progress.py` | Works out, never stores: done, coming up, target, behind, quiet, last volunteered, newly trained, pulled out recently. A 40-day group counts once, in the month it starts. |
| `core/inviting.py` → `rank_candidates` | Use "furthest behind". |
| New model `TeacherNote` | Note, who, when. Active/inactive changes write one too. |
| New screens | Nurturing coordinator home (`/nurture/`). Teacher list gains progress bar and month boxes. Teacher detail gains notes and the buttons above. |
| `core/views.py` → `my_programs` / teacher's own page | "Your year". Edit phone, email, extra centres. |
| `core/models/notifications.py` → `MessageTemplate`; `Notification.Kind` | Templates marked **sent by hand**, and a `manual` message kind. |

**Done when:** the four lists match a hand count for Delhi/UP, and the suggestion order
puts the furthest-behind Ishanga first when all else is equal.

---

### Stage D — Feedback

**What people will notice**

- After a program ends, every **Conducting** and **Supporting** Ishanga gets a link to a
  short form, on Telegram and email. Observing and Monitoring don't fill one.
- **Monthly Satsang** uses the full Satsang form (their questions, with the sadhana
  question removed). Practice sessions and some others use one box: "Share your
  experience". Some types have no form. The admin sets which, per program type.
- The form works well on a phone: 2–3 short steps. They can edit it later.
- Reminders on day 1, 3 and 7 after the program. Then the nurturing coordinator is told.
- The nurturing coordinator gets a **reading room**: each past program, each question
  once, every Ishanga's answer below it. Problems show in red automatically: setup late,
  AV issues, a question needing follow-up, corrections not given. They can flag one for
  leadership, mark it reviewed with what was done, or reopen it.
- Staffing can read feedback but not mark it.

**What changes in the system**

| Where | What |
|---|---|
| `core/models/catalog.py` → `ProgramType` | Add `feedback_form`: Satsang / short note / none. |
| New `core/models/feedback.py` | `Feedback` (one per assignment, answers stored together, submitted / edited time, flag note, reviewed note, who, when, first seen). *As built:* the questions live in `core/feedback.py`, not a table — they are their Google Form and change rarely. |
| New `core/feedback.py` | Who owes feedback; the automatic flags; "no issue" answers (no, none, nil, n/a…). |
| New pages | The form, reached by a no-login link (same idea as invitation links) or from the Ishanga's page. The reading room at `/feedback/`. |
| `core/notify.py` + `Notification.Kind` + `core/wording.py` | New sweep for reminders on days 1, 3, 7 (`feedback-reminder-days`) and the escalation. A Telegram button opens the form. |

**Done when:** an Ishanga fills the Satsang form on a phone from a Telegram link, the
flags show in the reading room, and a missing form triggers the reminders.

---

### Stage E — Support jobs on IE programs

**What people will notice**

- Every **IE program** gets a **40-day WhatsApp group** job. It starts when the program
  ends.
- Every **IEO program** also gets three more jobs: **Pre-Step 7 webinar**,
  **Pre-Step 7 WhatsApp group**, and **Step 7 proctoring** (on the live Step 7 day).
- Each job has seats for SPS or Satsang Ishangas. They are placed, sent and accepted
  exactly like seats on a satsang.
- WhatsApp groups need **1 Ishanga per 30 participants**, at least 1. The number comes
  from the program's confirmed registrations, or its expected participants.
- The IE program's Conducting teacher shows as a member of the group automatically. No
  request is sent to them.
- These jobs count towards the **online** target. They never clash with in-person
  programs.
- The month planner gets tabs for **WhatsApp groups** and **Step 7**.

**What changes in the system**

| Where | What |
|---|---|
| New model `SupportJob` | Belongs to one program. Kind, start date, end date, participants. |
| New model `SupportJobTemplate` on `ProgramType` | Which jobs a type gets, when each starts relative to the program, how long, and how seats are counted (fixed or per participants). |
| `core/models/programs.py` → `TeacherSlot` | Add an optional `support_job`. A seat on a job is still a teacher slot, so drafts, sending, accepting, pulling out, targets and feedback all work unchanged. |
| `core/inviting.py` → `clashes` | Online jobs never clash. |
| `core/scheduling.py` → `create` | Make the jobs when an IE / IEO program is added. |
| Program page | A "Support jobs" section. |

**Done when:** adding an IEO program makes its four jobs with the right dates, and an
Ishanga can be placed on each and accept.

---

### Stage F — Centre reps and wrap-up

| What | Where |
|---|---|
| **Monthly schedule** per centre: one message to the centre rep with everyone confirmed that month | Button on the program list or calendar; new message kind |
| **Reports**: by year, quarter or month — summary, by centre, by Ishanga | New `/reports/` screen |
| Update our docs | `CONTEXT.md` (new terms, Open Call removed), `docs/workflow.md`, `docs/roadmap.md`, `docs/admin-guide.md`, `docs/schema.md` |

---

## 5. Small choices I made for you — please say if any is wrong

| # | My choice | Their design said | Why |
|---|---|---|---|
| 1 | A **draft** step exists on every program, but only Satsang-type programs will use it much. IE and Hatha Yoga staffing work as today unless someone chooses to draft. | Drafts for everything (but they only covered part-time) | One way of working, not two |
| 2 | A request still **expires on day 7** (nudges day 3 and 6). We **add** the day-5 "no reply" alert. | Reminder day 2, alert day 5, never expires | Keeps what works. Days are settings anyway |
| 3 | A **Satsang Ishanga can also do Step 7 proctoring** | SPS only | Our training ladder: Satsang carries everything SPS can do. Their own team wasn't sure (their C10) |
| 4 | **Observing and Monitoring count** towards targets | Not settled | Their prototype counts them. A per-region setting |
| 5 | Online support jobs have **no feedback form** | Their assumption | Easy to switch on per job later |
| 6 | **Monthly Satsang gets a Supporting seat** (1 Conducting + 1 Supporting at least) | Same | Their settled rule. Today our template has 1 Conducting only |
| 7 | One login can hold **several roles** | Same | A staffing coordinator is often the nurturing coordinator too |
| 8 | Targets apply to **part-time Ishangas only** | Same | Full-time teachers are out of their scope |

---

## 6. What we are leaving out (for now)

| Their feature | Why it's out |
|---|---|
| Ishangas **offering** for programs | Your decision 1 |
| **"Ask to move"** someone already booked elsewhere that day | Not needed to start. The coordinator can remove and re-ask. Can add later. |
| **Undo** for a few seconds after each action | Nice, not needed. Drafts can be changed freely anyway. |
| Drag-and-drop on the planner | Tap-to-place first. Works on phones too. |
| ⌘K quick search | Later |
| **CSV import** of programs | Our bulk add covers it |
| **Pincode → centre** mapping | Their design never uses it either |
| Their 580-centre list | Your decision 7 |

---

## 7. Things to gather (not code)

These need people, not a programmer. They can start now.

1. **Training dates** (`trained_on`) for the 42 part-time SPS and Satsang Ishangas —
   **later stage**. Until then, nobody counts as "newly trained."
2. The **15 part-time teachers with no training rung**: what are they?
3. **Extra centres** each Ishanga is happy to support.
4. Who the **admins** are (all regions). For each new region: its **staffing
   coordinator**, **nurturing coordinator** and **centres**.
5. Each region's real **targets**, if not 6 a year and 1 a month.
6. **IEO timing details** for Stage E: how many days before Step 7 the Pre-Step 7 group
   starts and how long it runs, and when the webinar is.
7. Which program types use the **Satsang form**, the **short note**, or **no form**.

---

## 8. Next step

You read this and tell me which choices in section 5 are wrong. Then we start
**Stage A**.
