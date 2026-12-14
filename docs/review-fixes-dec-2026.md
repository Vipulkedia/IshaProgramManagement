# Review fixes — Dec 2026

The to-do list from the whole-app review of 14 Dec 2026. Five reviewers looked at security,
messages, planning logic, screens and data. Their worst findings were checked in the code.

**How to start a batch:** say *"Open docs/review-fixes-dec-2026.md and do Batch N."*

**How to finish a batch:** tick the items, write the date and commit next to the batch
heading, and update "Where we are".

---

## Where we are

| Batch | What | Size | State |
|---|---|---|---|
| 1 | Nothing stops, nothing leaks | small | **done 2026-12-14** |
| 2 | No double bookings, right people on Send | large | **done 2026-12-14** |
| 3 | Messages reach people and say the right thing | medium | **done 2026-12-14** |
| 4 | Clearer screens | large | **done 2026-12-14** |
| 5 | Small security fixes and docs | small | **done 2026-12-14** |

All five batches are built (14 Dec 2026, 896 tests). Committed as `e92f6f4` on `pt-auto-scheduling` (not pushed, not merged).

**Left out on purpose (Praful, 14 Dec 2026):**
- Merging `pt-auto-scheduling` into `main`: later.
- Personal data in git: leave as is for now (stays F7 in `docs/go-live-fixes.md`).
- **Telegram is on hold.** For now the app and email carry everything. Telegram-only
  findings wait under **When Telegram comes back** at the bottom.

**Not code:** the data gaps (halls missing for 192 of 284 programs, 7 centres with no rep,
10 teachers with no email) are for the region to fill in.

## Choices made for you (say if you disagree)

1. **Laptop email.** While `DEBUG=True` (the laptop), every email goes to one inbox:
   `LAPTOP_EMAIL_TO` in `.env`, or the mail account's own inbox when that is empty. The
   subject shows who it was really for. The server (`DEBUG=False`) sends normally.
2. **Telegram on hold** means: channel order is email only, and the "connect Telegram" buttons
   and prompts are hidden. The bot code stays, ready to switch back on.
3. **Part-time Send.** Only drafts the plan made go straight on. A draft a coordinator made
   by hand goes out as a normal ask that needs a yes.
4. **Clashes.** Nobody can be put on, or accept, a seat on a day they already have a
   confirmed duty. They see a plain reason. An unanswered ask elsewhere is a warning only.
5. **People with no email.** They can still be planned. Every Send page and the daily admin
   email list them with their phone number, so somebody calls them.
6. **Teacher words.** Teachers see "I can't" everywhere (not Pull out, Decline or Withdraw).
   Coordinators see "Take off".
7. **First page after login** depends on the role: staffing and part-time planners → Today,
   nurturing → Nurturing, centre rep → halls to add, teachers → My calendar, admins and
   program coordinators → What's due.

---

## Rules for every batch

Same as `docs/go-live-fixes.md`: back up `db.sqlite3` into `backups/` before any data change,
test first, run the whole suite at the end (single process, about 9 minutes; save output
to a file and read the `Ran … / OK` lines), never send real messages from the laptop,
commit when Praful says so.

---

## Batch 1 — Nothing stops, nothing leaks — done 14 Dec 2026

Tests: `core/tests_review_batch1.py` (21). Backup: `backups/db.sqlite3.backup-before-review-batch-1`.
Also done here: 3.5's code half (a `--queue-only` run is not counted as a day that ran).


- [x] **1.1 One broken sweep must not stop all sending.** In `notify.queue_all`, run each
  sweep on its own. If one breaks: log it, go on with the rest, and email the admins once a
  day per broken sweep. `send_due` still runs. The day counts as a "day that ran" only if
  every sweep worked (keeps the catch-up rule honest).
- [x] **1.2 A message that went out is never sent twice because saving failed.** In
  `notify.attempt`, if saving "sent" fails after a real send (database busy), try the save
  again a few times and never let it stop the run.
- [x] **1.3 The health monitor goes quiet when things are broken.** `still_alive` pings only
  when every sweep worked and the run did not fail every message it tried.
- [x] **1.4 Laptop email goes to one address** (choice 1). Set in `config/settings.py`.
- [x] **1.5 Telegram on hold** (choice 2). Setting `channel-order` = `email` (data change:
  back up first). A helper `channels.telegram_on()`; hide the connect buttons and prompts.
- [x] **1.6 A part-time coordinator can only ask teachers from their own region.**
  `views_plan.pt_ask` uses `access.teachers_for`.
- [x] **1.7 "Go back to" links stay inside the app.** `pt_ask`, `pt_seen`, `pt_swap`,
  `pt_calendars` use `safe_next`.
- [x] **1.8 Go-live list.** Add to `docs/go-live-fixes.md` Session F: delete the 7 preview
  logins and `preview-logins.txt`; shared cache **before** launch (not after); check the
  host's real-visitor-address header; Telegram on hold.

## Batch 2 — No double bookings, right people on Send — done 14 Dec 2026

Tests: `core/tests_review_batch2.py` (18). Migration `0046` (`PlanMonth.made_keys`, answer
type "put on by the part-time plan"). Backup: `backups/db.sqlite3.backup-before-review-batch-2`.
Notes:
- The opt-in "take this seat" path already refused a confirmed clash (`optin.why_not` → `inviting.blocks`).
- An unanswered ask or draft elsewhere is still only a warning (choice 4).
- Two coordinators dragging the same quarter-plan seat: the last drop still wins. Left as is.


- [x] **2.1 Part-time Send** (choice 3). `cycle.waiting_drafts` / `send_dates`: plan-made
  drafts go straight on; hand-made drafts are sent as an ask. A draft with an override
  reason (coordinator chose them despite days away) goes out as an ask too, not skipped.
- [x] **2.2 Clash check everywhere** (choice 4): `Invitation.accept`, `record_response`,
  `cycle.send_dates` (also two drafts for one person on one day), `optin.take`,
  `quarterplan.send`, the "I'll take this" button.
- [x] **2.3 Quarter plan Send checks again.** Skip and report drafts where the person is
  now away, said "I can't", is booked elsewhere, or the program has started. Reuse
  `cycle.why_not_now`.
- [x] **2.4 Build again does not re-pick people who said no.** `picker.Run`: leave out anyone
  who declined, let it expire, or pulled out of that seat or program — also from "best to ask
  instead".
- [x] **2.5 IE date change and support jobs.** When `support.follow_dates` moves a job with a
  person on it: check clash and days away, and send them the "new dates — can you still
  come?" message like other seats. Same in `apply_support_jobs`.
- [x] **2.6 Opting out tells somebody.** `teacher_calendar.opt_out` deletes the person's
  draft; the seat now shows on Today as empty, and the next Build/Fill gaps refills it.
- [x] **2.7 Build does not bring back a satsang the coordinator moved or deleted.**
  `months.make_programs`: remember which months/centres were made, not just "is there one".
- [x] **2.8 Double click on Send is harmless.** Lock the month/quarter row while sending;
  a second press says "already sent" instead of an error page.
- [x] **2.9 Small truths.** Auto-placed people are recorded as "put on by the plan", not as
  "answered on web". The "over the cap" note is written only after the placement worked.
- [x] **2.10 A month that was never built raises a flag.** If the 8th passed and the month
  is not built, Today and the admins' email say so. Turning the switch on late warns that
  the opt-out week will be short.

## Batch 3 — Messages reach people and say the right thing — done 14 Dec 2026

Tests: `core/tests_review_batch3.py` (19). Migration `0047` (`BriefRecipient.tries`).
Backup: `backups/db.sqlite3.backup-before-review-batch-3`. Notes:
- 3.1: no separate daily email. The hourly failure email (3.2) lists anybody a message
  could not reach, with their phone number, so the admins hear only when it matters.
- Found while testing 3.11: "who could take it" (Today and the pull-out email) listed the
  person who had just pulled out. Fixed in `inviting.best_free`.
- The brief's first run when `brief-lead-days` is first set still sends every program in
  the window at once. That is the point of the setting; the admin guide says so.


- [x] **3.1 People with no email** (choice 5): list on every Send page, on Today, and in a
  daily admin email. Skipped messages count in the failure email.
- [x] **3.2 Better failure email.** Goes within the hour, not once a day; lists only new
  failures; says what to do.
- [x] **3.3 Email limit counts the last 24 hours**, the way Gmail does, so a backlog does not
  hit Gmail's wall the next morning.
- [x] **3.4 Briefs stop retrying a dead address** after the same tries as other messages,
  and tell the admins.
- [x] **3.5 The first-run review keeps reminders.** (Code done in Batch 1.) `docs/admin-guide.md` §6.12 says to go live the same day.
- [x] **3.6 Two sending runs never pile up.** A simple lock: a run that finds another one
  still going stops at once.
- [x] **3.7 Nudges after a date change.** New dates → new 3-day and 6-day nudges (fresh key).
- [x] **3.8 Stale-message check for more kinds:** part-time month open/remind, quarter
  nudge, no-reply alert, feedback.
- [x] **3.9 Day one feedback.** No "we have not had yours yet" for programs that ended
  before the app went live.
- [x] **3.10 Inactive teacher gets nothing.** Check `Teacher.is_active` as well as the
  person.
- [x] **3.11 Pull-out email to the coordinator lists who to ask instead**, as the plan doc
  promises.
- [x] **3.12 Part-time deadline checks only run when part-time planning is switched on.**

## Batch 4 — Clearer screens — done 14 Dec 2026

- [x] **4.1 First page by role** (choice 7). Page tab titles match menu names.
- [x] **4.2 Menu and plan screens.** A one-line "Use this for…" at the top of each plan
  screen (Centre, Program, Teacher, Quarter, Part-time plan, Monthly schedule).
- [x] **4.3 "Are you sure?" on every button that messages people**, with the count and the
  channel. Part-time Send says plainly: "They will be on duty without replying."
  Same for "I'll take this" on My calendar (show the sentence, not a hover tip).
- [x] **4.4 One word for "I can't"** (choice 6), in screens and messages.
- [x] **4.5 Part-time plan buttons say what they do** ("Ask part-timers what they can't do",
  "Draft the month", "Put people on their dates") with a "what happens next" line.
- [x] **4.6 My calendar and My programs** link to each other and say what each is for.
  Calendar hint above the grid. Explain "Ekadashi/Amavasya", "IYC", "centre change".
- [x] **4.7 Plain empty states.** No computer commands on coordinator pages ("ask an admin").
- [x] **4.8 Centre rep and 403.** Reps see "No hall yet" first. The 403 button goes to the
  person's own first page.
- [x] **4.9 Settings.** Every field has a plain help line; the few that matter for go-live are
  marked. Message log in the menu for admins; "failed / skipped" explained.
- [x] **4.10 Phones.** Wide plan tables say "best on a laptop"; Today rows stack on a phone.
- [x] **4.11 Nurturing page** leads with the tasks, numbers after.

## Batch 5 — Small security fixes and docs — done 14 Dec 2026

- [x] **5.1 Brief page** shows phone numbers only to signed-in people.
- [x] **5.2 Excel/CSV downloads** can't run formulas (cells starting `=`, `+`, `-`, `@`).
- [x] **5.3 Feedback links** stop working 60 days after the program ends.
- [x] **5.4 Back office:** no "delete selected" for people and teachers; mark inactive instead.
- [x] **5.5 Admin guide** gets the December features: part-time monthly plan, quarter plan,
  HY, IE support jobs, My calendar, opt-in. Plus a "something broke and Praful is away"
  page.
- [x] **5.6 README** fixes (backups folder, people count).
- [x] **5.7 Close out:** update `docs/go-live-fixes.md` and this file.

---

## When Telegram comes back

- Re-running `invite_to_telegram` emails everyone again and kills the first link (reuse a
  valid token, or key the message on person + day).
- Stop trying Telegram for the rest of a run after the first network error.
- Webhook path secret: compare in constant time.
- Failure alert also by Telegram.

## Done

- **Batches 1–5, 14 Dec 2026** (branch `pt-auto-scheduling`, not merged). Tests in
  `core/tests_review_batch1.py` … `tests_review_batch5.py`. Migrations 0046 (plan keys,
  `Channel.PLAN`) and 0047 (brief tries) applied to the real database. Backups before each
  batch in `backups/db.sqlite3.backup-before-review-batch-N`. The real database's
  `channel-order` is `email` (Telegram on hold).
