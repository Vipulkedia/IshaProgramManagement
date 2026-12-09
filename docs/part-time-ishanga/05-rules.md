# Business rules

Numbered so later discussions can cite them. All time windows are configurable by an
administrator; defaults shown. Source references: FR = their Requirements doc.

## Time windows (settings, defaults)

| Setting | Default | Used by |
| --- | --- | --- |
| `offer_cutoff_days` | 14 | R-10, R-12 |
| `reminder_horizon_days` | 42 (6 weeks) | R-14 |
| `draft_or_ask_days` | 14 | R-40 |
| `reply_reminder_days` | 2 | R-62 |
| `reply_alert_days` | 5 | R-63 |
| `emergency_window_days` | 7 | R-52 |
| `feedback_nudge_days` | 1, 3, 7 | 07-feedback.md |

## A. Masters and scope

- **R-01** Every center belongs to exactly one region. Every center picker shows one region only.
- **R-02** An Ishanga, a program, and every center they touch share one region.
- **R-03** An Ishanga supports only programs in their own region. Additional centers must be
  in that region and not the home center.
- **R-04** An Ishanga has at least one language.
- **R-05** Records are never deleted. Masters go inactive; scheduling records change status.
- **R-06** Every change is written to an audit log with who and when.

## B. Availability

- **R-10** An Ishanga can offer for any program in their region that matches their category,
  languages and centers, any time until **14 days before** it starts. They can also withdraw
  an offer until then. After the cutoff, offers are closed (except ones already made or
  already assigned stay visible).
- **R-11** An Ishanga can mark a **whole day** as away. Marking a day away **deletes** their
  in-person offers for that day. They can switch it off before the cutoff.
- **R-12** Availability state of an Ishanga for a program, checked in this order:
  1. **Offered** — an offer exists.
  2. **Away** — an away day falls on any day of an in-person program (or the setup day before,
     for a Satsang Ishanga on a satsang), or on the **start day** of an online program.
  3. **Not answered yet** — today is more than 14 days before the start.
  4. **Possibly available** — otherwise (cutoff passed, no answer).
- **R-13** After the cutoff, only a scheduler can place someone who has not offered.
- **R-14** Early answers are encouraged: each Ishanga sees how many programs in the next
  6 weeks still need their answer. Schedulers can send an availability reminder to selected
  Ishangas. These reminders are **manual**, never automatic *(assumption)*.
- **R-15** There are **no** fixed availability windows (quarters). Removed in V3.

## C. Eligibility (can this Ishanga take this seat?)

For Ishanga *i*, program *p*, role *r*:

| # | Check | Type |
| --- | --- | --- |
| **R-20** | *i* is inactive | **Hard** — cannot be overridden |
| **R-21** | *i*'s category not eligible for *r* on this type (SPS never conducts) | **Hard** |
| **R-22** | *i* is newly trained and *r* is Conducting | **Hard** |
| **R-23** | *p*'s language not among *i*'s languages | **Hard** |
| **R-24** | *p* is in another region | **Hard** |
| **R-25** | *p* is in person and its center is neither *i*'s home nor an additional center | **Soft** — allowed with a reason |
| **R-26** | *i* is away on a day of *p* (online: start day; Satsang Ishanga on a satsang: also the day before) | **Soft** — allowed with a reason |
| **R-27** | *i* already has an active in-person assignment that overlaps *p* | Not a block — becomes a **move** (R-44) |

- **R-28** Overlap: two in-person assignments overlap if their date ranges touch. For a
  Satsang Ishanga on a Monthly Satsang, the range starts the day before (setup). Online
  programs never clash with anything.
- **R-29** A soft override is saved as `override_reason`. Hard blocks are refused with the reason.

## D. Ranking candidates (fairness order)

- **R-30** Candidates for a seat are sorted by, in order:
  1. Offered this program first.
  2. Furthest behind — in-person: target − (completed + upcoming); online: whether the
     month's online target is still unmet.
  3. Fewest engagements this calendar year (all assignments completed, accepted or waiting).
  4. Home center first.
  5. Name (alphabetical tie-break).
- **R-31** There is **no cap** on how many programs one Ishanga can be given.

## E. Drafting from offers

- **R-35** "Draft from offers" works on one month and one program type. For each program
  not yet scheduled, in date order:
  1. Take everyone who offered and is not already on it, ranked by R-30.
  2. Fill Conducting up to its requirement with the top-ranked eligible Satsang Ishangas who
     are not newly trained.
  3. Place newly trained Ishangas as **Observing**.
  4. Place everyone else eligible as **Supporting**.
  5. Skip anyone with a hard block or a same-day clash.
- **R-36** **Everyone** who offered and is eligible gets placed. Requirements are minimums,
  not maximums.
- **R-37** Drafts are invisible to Ishangas until sent.

## F. Placing, sending and moving

- **R-40** Placing a free person:
  - Program not yet sent **and** more than 14 days away → added as a **draft** (Suggested).
  - Program already sent, **or** within 14 days, **or** the seat replaces a decline/emergency
    → **asked now**: status Awaiting acceptance, email sent. The replaced assignment is
    marked replaced or released.
- **R-41** Each program's draft is sent on its own (Send per program). A scheduler may also
  send all drafts for a month and type, after a preview by program and by Ishanga. Sending
  turns each draft into a request and emails the Ishanga.
- **R-42** Scheduling actions can be undone straight after (a few seconds, from the message).
- **R-43** Moving a **draft** is immediate: removed there, placed here.
- **R-44** Moving someone already **waiting or confirmed** elsewhere (overlapping day):
  needs confirmation, then sends a **new request** linked to the old one (`moves_from`).
  The old assignment **stays** until they accept. On accept, the old one is Released and its
  program's Center POC and team get a schedule change. That program may now be short.
- **R-45** A move request is the **only** allowed overlap between two active in-person assignments.
- **R-46** Removing someone who is waiting or confirmed needs a reason. Removing, overriding
  or releasing always writes history and the audit log.
- **R-47** Requirements per role default from the type; the Scheduling or Coordination team
  can change them per program.
- **R-48** Cancelling a program releases everyone on it and emails them and the Center POC.
  A cancelled program can be reinstated.

## G. Ishanga replies

- **R-50** Accept → Accepted. If it was a move, the old assignment is released (R-44). If the
  program is now fully accepted and every requirement is met, "Schedule confirmed" is emailed.
- **R-51** Can't make it (on a request) → Declined. **Reason required.** Scheduling Team is
  emailed; the seat shows on Today.
- **R-52** Withdraw after accepting, **more than 7 days** ahead → Declined. Center POC gets a
  schedule change.
- **R-53** Withdraw after accepting, **within 7 days** → **Emergency change**, with reason.
  Emailed to Scheduling, copied to Coordination and the Center POC.
- **R-54** A scheduler can "Keep" someone in emergency change (they can make it after all) →
  back to Accepted.
- **R-55** When a move request is declined, the person simply stays where they were.

## H. Program state and Today

- **R-58** A program is **Short** when it has been sent and an active count for a role is
  below its requirement, or an emergency change is open.
- **R-59** The **Today** queue shows, in this order: emergency changes; programs in the next
  30 days that are short after sending; requests with no reply for 5+ days. Each comes with
  the top 3 ranked replacements and a one-step Ask. When no one is free, it lists the best
  three people placed elsewhere that day, with "Ask to move".

## I. Daily job (07:00)

- **R-60** Programs past their end date become Completed; their Accepted assignments become Completed.
- **R-61** Nothing is sent to one Ishanga twice in one day.
- **R-62** Request waiting **2 days** → Acceptance reminder to the Ishanga (once).
- **R-63** Request waiting **5 days** → No response alert to Scheduling, copied to Coordination
  and the Center POC (once).
- **R-64** Completed Conducting/Supporting assignments without feedback → Feedback reminder on
  days 1, 3, 7 after the program, then escalation to Coordination.

## J. Expectations and progress

- **R-70** Each region sets: in-person minimum per **year** or **half-year** (default 6 a year),
  online minimum per **month** (default 1), WhatsApp participants per Ishanga (default 30).
  Regions without a setting use the defaults. Year = January to December.
- **R-71** **Any role** counts, including other in-person programs (Darshan, IE). Whether
  Observing and Monitoring count is an *assumption* (the prototype counts them).
- **R-72** In-person progress = Completed + Accepted + Awaiting acceptance in-person
  assignments in the region's period, against **max(regional minimum, personal commitment
  converted to the period)**. Conversion: year → half-year = ⌈n/2⌉; half-year → year = n×2.
- **R-73** Online: a month is **met** when Completed or Accepted online assignments in it reach
  max(regional monthly minimum, personal commitment). Shown as 12 month boxes.
- **R-74** A 40-day group counts once, in the month it starts.
- **R-75** An Ishanga's personal commitment cannot be below the regional minimum.

## K. People to reach out to (coordinator lists)

Active Ishangas only.

- **R-80 Behind** — in-person progress (done + upcoming) below target.
- **R-81 Quiet 90+ days** — last volunteered over 90 days ago or never, nothing upcoming,
  and not newly trained.
- **R-82 Newly trained** — per the definition; shows whether they have observed yet.
- **R-83 Withdrawals** — declined or emergency changes in the last ~4 months (120 days).
- **R-84** Each row offers call, message and add note.

## L. Programs and import

- **R-90** A program has: type, start date, end date (≥ start), mode, status (Confirmed,
  Completed, Cancelled), region, center (required unless Online; must be in the region),
  language, participants (required for ratio-based types).
- **R-91** Import from CSV with columns, in order: Program Type, Start Date, End Date, Mode,
  Status, Program Region, Program Center, Language. A row is rejected if: type, region,
  center or language is unknown; center is outside the region; an in-person row has no
  center; or an identical program (type, date, center, language) already exists. Rows are
  checked before import.
- **R-92** Default end date = start + length − 1.
