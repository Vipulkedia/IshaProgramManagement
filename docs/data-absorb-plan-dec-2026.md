# Plan: absorb the filled "Data to fill" sheet

Source: `data/archive/Data to fill - Nov 2026 updated.xlsx` (returned 2026-12-11).
Status (2026-12-12): **loaded into the real database**, the same as the practice run.
Report: `backups/data-absorb-2026-12-12-report.txt`. Afterwards Rohan Sharma was taken off
the 3 IEO conducting seats (19 Dec, 30 Jan, 13 Mar), which are empty now: he holds Satsang,
and IEO needs IE Completion (user). Mansi Gandhi keeps mansi.gandhi@sadhguru.org, without
-ext (user). Devi Sevaka holders will be added after go-live (user).

Earlier status: code built, practice run done on a copy.
Command: `python manage.py import_filled_sheet` (`--dry-run` rolls back). Backup taken first:
`backups/db.sqlite3.backup-before-data-absorb-2026-12-12`. A second run changes nothing.
`apply_final_mappings` is retired (it refuses to run without `--superseded-ok`).

Changes to the plan found while building:
- Centre reps have no on/off switch, so a rep who's no longer on the list loses the rep link.
  The person stays in the app. Anyone who was only an old rep record (often a handle like
  "Prakhar994") is made inactive.
- When a rep or owner is matched by phone to a non-teacher, the sheet's name wins ("Shayla
  Meera" becomes "Meera Gupta"). Old handles at the same centre are reused ("Nimai95" becomes
  Nimai Bansal).
- Where both emails are organisation ones, sadhguru.org wins over ishafoundation.org. A tie
  keeps the existing one.
- A placed teacher who no longer holds a seat's new training is left in place and listed.

## 1. What came back

| Tab | What changed | Size |
|---|---|---|
| Teachers | 65 new rows, contact details for 17 people, a new "Latest Training Date" column, some marked inactive | 80 old rows + 65 new |
| Default seats | Seat rules rewritten for every program type. 15 types left out. A new "Online/Offline" column | 55 rows |
| IE support jobs | "As many as needed" for every job. One new job: IE 4D practice correction support | 10 rows |
| People and roles | 3 admins, 1 staffing coordinator, 1 part-time coordinator, 2 nurturing coordinators, a new centre rep list, stage owners | 43 rows |
| Settings | The three target rows deleted. Nothing else changed | — |
| Questions | Q1 and Q2 answered. Q3–Q6 deleted (the seats tab answers them) | — |
| Lists | 4 new centres: Karnal, Sonipat, Panipat, Meerut | — |

Removed tabs: Teacher trainings, Program types, Upcoming programs, Past programs, Start here.
The two program tabs were stale anyway (programs were reloaded on 2026-12-04).

## 2. The steps

Each step runs as a dry run first, shows a report, then runs for real.
One new command does it all: `python manage.py import_filled_sheet [--dry-run]`.

0. **Back up** `db.sqlite3` into `backups/`.
1. **Clean the data as it comes in.** Phones to `+91…`. Strip hidden characters (two emails and
   one phone carry invisible marks). Trim double spaces in names.
2. **Teachers.**
   - Update the 80 existing rows by their hidden ID.
   - 5 of the 65 new rows are already in the app (added from the schedules): Arun Negi, Aryan
     Mishra, Ojaskara, Satyam Chauhan, Sai Deepthi (Burra). Merge, don't duplicate.
   - Ekta Khanna is already in the app as a centre rep. Make the same person a teacher.
   - Add the other 60 as new teachers.
   - Mark inactive anyone with "No", "In active", "Inactive" or "Not in region" in the notes:
     Karuna Kandra, Preeti Khatri, Pooja, Rahul Dwivedi, Maa Sandhya, Britty Baby (answer to Q1),
     Saheb, Nishant Raj, Akash Shah, Ekta Khanna, Chitrika.
   - Blank "Still active?" means Yes.
   - Home centre "Ashram" or "Dehradun" is not a centre. Leave the centre empty and keep it as
     the city.
3. **Trainings and training dates.** From `data/teacher-training.csv` (answer to question A).
   - Every name matches a Teachers row, and every training name matches the app.
   - The 80 older teachers' trainings match the app already. Nothing changes for them.
   - The 65 new rows get their trainings. Jyoti Jain has none listed, so she gets none for now.
   - "Latest Training Date" is the date of the person's highest training. It goes on that one
     training. 52 people have a date. Everyone else stays undated.
3b. **New "newly trained" rule** (user, 2026-12-11). This replaces the app's rule today.
   - **Old rule:** trained in the last year and never led or supported, so they may not conduct
     or monitor.
   - **New rule:** there's no waiting time. **Only Satsang** has a newly trained stage (user,
     2026-12-12). SPS, IE Completion, IE 4D, IE 7D, Hatha Yoga and the rest have none: people
     with those trainings are never "newly trained".
   - **The one rule** (user, 2026-12-12): when a newly trained Satsang Ishanga conducts a
     **Monthly Satsang**, an experienced Ishanga with Satsang or higher must be there as
     **Monitoring**. This lasts until a coordinator presses **Mark experienced** (the button
     already exists on the teacher page). The period differs for each person.
   - Other programs: no monitor needed, and no limits. A newly trained Satsang Ishanga is
     treated like anyone else there.
   - My defaults:
     - **Who starts as newly trained:** nobody. Everyone who holds Satsang today was trained
       in Aug 2025 or earlier, or has no date. They all start experienced. (The 47 people
       trained in 2026 took SPS, which has no newly trained stage.) Edge case: Aarush Nagpal,
       Satsang on 13 Aug 2025, now volunteering long term in the ashram. Experienced too.
     - **From now on:** anyone given Satsang training is newly trained until marked
       experienced. Taking IE Completion or higher later doesn't change this.
     - **Placing one as Conducting on a Monthly Satsang** adds a required Monitoring seat to
       that satsang. The satsang shows as short until the seat is filled.
     - **Who may monitor:** an experienced Ishanga with Satsang or higher.
     - **Newly trained Satsang Ishangas can't monitor** others. Observing stays open to anyone.
   - Code to change: `Teacher.is_newly_trained`, the placing check in `core/inviting.py`, the
     suggestion filter in `core/models/programs.py`, the year view, `CONTEXT.md`,
     `docs/admin-guide.md`, and the tests that encode the old rule.
4. **Centres.** Add Karnal, Sonipat, Panipat, Meerut to Delhi/UP.
5. **Program types.**
   - Practice correction seats go away everywhere (including Pre-Samyama's 4 Satsang seats).
     The sheet says supporting Ishangas already do practice correction.
   - "Not applicable" or "any" training means no training needed.
   - Training changes: Shambhavi Practice Correction SPS → Satsang. Sadhana Day SPS → IE
     Completion. Samyama Satsang, SPS Training, YogaVeera Training → IE Completion. Ishanga
     Meet, Potluck, Influencer Satsang → IE 4D. HYT Regional Meet → Hatha Yoga Teacher. Guru
     Pooja Correction and Review → SPS.
   - No teachers at all: Guru Purnima Celebration, Kalabhairava Consecration Streaming,
     Mahashivratri, Sadhguru Darshan, Samyama. They stay on the calendar.
   - New training **Shivanga** (standalone) for Shivanga Initiation and Shivanga Spurthi.
   - Purnima Utsav moves from Events to Devi, needs Devi Sevaka.
   - Renames: Mahashivratri → "Mahashivratri celebration", Sadhguru Darshan → "Sadhguru
     Darshan streaming", Shivanga Spurthi → "Shivanga Spurthi streaming", SPS Training →
     "SPS Training orientation". The schedule importer keeps the old names as aliases, so
     future schedule sheets still match.
   - Online: IEO and Ananda Alai count towards the online target.
   - **The 15 left-out types** (question B, answered 2026-12-12):
     - **Retire** (no programs): Kashi Krama, Gramotsavam, Isha Vidhya Marathon,
       Media/Influencer Retreat, Prithvi Prem Seva, Rally for Rivers Day, World Nature
       Conservation Day, World Soil Day.
     - **IEW becomes IEC with "Wave".** IEW is the same format as IEC. Each program gets a new
       yes/no field, **Wave**. Yes is shown as "IEC-W", no as "IEC". The 11 IEW programs (all done,
       teachers recorded) move to IEC with Wave = yes. Then IEW is removed.
     - **Guru Purnima merges into "Guru Purnima Celebration"** (that type already exists). Its 4
       programs move over: Jul 2026 and Jul 2027, each with a Delhi/UP copy and an IYC copy.
     - **Removed, with their programs**, because they don't happen at regional level: Ishanga
       Training (IYC, 14–21 Jan 2027), Satsang Training (IYC, 14–21 Jan 2027), Ecstasy of
       Enlightenment (Delhi/UP, 8–11 Jan 2027). Nobody is placed on any of them.
     - **Kept, with no teachers:** Lap of Master, Devi Seva Training.
     - **The schedule importer** must follow the same rules, or the next schedule sheet would
       bring these back. "IEW" in a sheet → IEC with Wave = yes. "Guru Purnima" → Guru Purnima
       Celebration. The 3 removed types are skipped. The festival-twin rule (a Delhi/UP copy
       plus an IYC copy) follows the new names of Guru Purnima and Mahashivratri.
   - **Supporting seats** (question C, answered 2026-12-12). Supporting is **nice to have**. A
     program goes ahead without it.
     - Where the sheet says "Flexible", a new program opens with **1 nice-to-have supporting
       seat**, with the training the sheet names. An empty one never marks the program short
       and never holds it back from "Staffed". The coordinator adds more as needed.
     - Where the sheet says "not applicable", there's no supporting seat.
     - **No exceptions, Monthly Satsang included** (user, 2026-12-12). Its SPS supporting seat is
       nice to have too. This replaces the earlier "1 is a must" rule. The auto-scheduler can
       still aim for 3 supporters (7 at most), but none is required.
     - **Change in the app:** today a supporting seat added by hand counts as required, and so
       does Monthly Satsang's supporting seat. From now on both are nice to have. **Only
       conducting seats count** towards "Staffed". This applies to seats on programs already
       on the calendar too.
     - Nothing in the app ever stops a program from happening.
6. **Make it stick.** `apply_final_mappings` would undo step 5 on its next run. Put the new
   rules in its decision tables (or the workbook), so both agree.
7. **Programs already on the calendar.** From today on, reset seats that have nobody in them.
   Seats with a person placed are left alone. Past programs are not touched.
8. **IE support jobs.** Each job opens with 1 seat. "1 per 30 participants" stays as a guide.
   Coordinators add more. New job kind: IE 4D practice correction support, last day, 1 day,
   needs SPS.
9. **People and roles.**
   - Logins: admins Vipul Kedia, Praful Kedia, Uloopi (her teacher login becomes admin).
     Staffing: Mansi Gandhi. Nurturing: Arundhati Rajesh, Mahima Jain.
   - Himani Rathore ("PT program and staffing coordinator"): a staffing login for part-time
     (Sadhana Support) programs for now. It becomes the PT scheduling coordinator role when
     that is built (see `part-time-ishanga/13-auto-scheduling-plan.md`).
   - How these people sign in comes with go-live item F8 (Google sign-in). No passwords go out
     in this step.
   - Centre reps: the new list replaces the old one. Old reps not on it are switched off, not
     deleted. Ghaziabad has none.
   - Where one person has two emails, the `@sadhguru.org` one becomes their main email (Google
     sign-in needs it). The other goes in their notes.
   - Stage owners as given. Fix Himani's email typo (`himani.rathore.sadhguru.org`). New
     person: Samta Lochab. "Dakshith Thakur" is teacher Dakshit Thakur.
10. **Check.** Run the tests. Open the app and look at a teacher list, a program's seats, a
    centre page and the Today page.
11. **Commit** the command and its tests. The data itself stays out of git (go-live F7).

## 3. Questions (asked one at a time)

**2026-12-12:** D, E, F and every small check went out in a new sheet, `data/Data to fill - Dec
2026.xlsx`. It has tabs for: the 10 teachers to complete, who holds Devi Sevaka or Shivanga
(nobody yet), step owners, centre reps with no email (plus Ghaziabad, which has none), and the
checks. Read it back by the hidden ID column on "Teachers to complete". Match the rest by name.
Steps 1–11 can start without it. Its answers load afterwards as a small second run.

- ~~A. Trainings.~~ Answered 2026-12-11: `data/teacher-training.csv`. The date is the date of the
  highest training. See step 3.
- ~~B. The 15 program types left off the seats tab.~~ Answered 2026-12-12. See step 5.
- ~~C. "Flexible" supporting seats.~~ Answered 2026-12-12. See step 5.
- **D. 10 teachers in the app who were not on your sheet.** They came from the schedules:
  Ahmed, Akanksha, Akash Pandey, Brij Kishore, Maa Jayitri, Navin, Priya, Sachet, Saurabh
  Thakur, Vidhya Vinodhini. Keep or remove?
- **E. Steps with no owner.** Devi, Events, Outreach and Training have no owner for any step.
  Nurturing has one only for Weblisting. Who gets those alerts?
- **F. Shared phone numbers.** Neha Luthra (new teacher) and Neha Kapoor (Gurugram rep) share
  9958478234. Same person? Pallavi Raj and Ayush Jain share 9958837330. Whose is it?

- ~~G. Clash with the "support 3 satsangs first" rule.~~ **Answered 2026-12-12: both apply.** A
  new Satsang Ishanga's path:
  1. Supports 3 Monthly Satsangs.
  2. Presses "I'm ready to conduct", or is treated as ready 2 months later.
  3. Conducts Monthly Satsangs with an experienced monitor.
  4. A coordinator presses "Mark experienced". No more monitor.

  Steps 1–2 come with the auto-scheduling work (`part-time-ishanga/13-auto-scheduling-plan.md`,
  section 5). Their two numbers (3 satsangs, 2 months) go on the PT coordinator's settings page.
  Step 3 is built in this data work. Its on/off switch goes on the same settings page.

## 4. Small checks (any time, one reply is fine)

- Ishita Goel's email starts `shita.goel-ext@` — should it be `ishita.goel-ext@`?
- Ankit Sharma's email ends `sadhguru.com`, not `.org`. Tanuj's ends `ishafoundation.com`.
- Ayush Jain: home centre South Lucknow, lives in Noida. Ishita Goel: West Delhi, lives in
  Gurugram. Vipul Kedia: Gurugram, lives in Chennai.
- Aryan Mishra: "moved to ashram full time". Full time, or inactive?
- Tanuj (Dehradun), Harshit Bhalla (Europe), Naveen Kanojia (Kazakhstan), Vaibhav Dixit
  (Coimbatore): still active for us?
- Sandra has no phone. Harshit Bhalla has no email.
- Jyoti Jain has no training in the trainings file.
- Still open from the auto-scheduling plan (Q12): is the region's "Step 6" webinar the app's
  "Pre-Step 7" one?
