# The back office — a guide for admins

For the admin who looks after the data: checking that what is in the system is
right, correcting it when it is not, and adding new programs, teachers, centres and
venues as the region's work goes on.

You do not need to be a programmer. You do need to be careful, because this is the
region's only copy of its schedule now that the workbook is frozen.

Read [CONTEXT.md](../CONTEXT.md) first — it defines Ishanga, Training, Program, Session
and the rest. This guide assumes those words mean what that file says they mean.

---

## 1. What you are responsible for

| | |
|---|---|
| **Correctness** | The data matches reality. Where it does not, you fix it or find out who knows |
| **Additions** | New programs, teachers, centres, venues, program types go in — and go in completely |
| **The clean-up list** | The migration decisions nobody has made yet ([migration-todo.md](migration-todo.md)) |
| **Not losing it** | Backups happen, and personal data does not leak |

You are **not** responsible for deciding *which* programs run or *who* teaches them.
That is the call of the people running the region's programs. You make sure the system
reflects what they decided.

---

## 2. Getting set up

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows;  source .venv/bin/activate on Mac/Linux
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```

Then http://127.0.0.1:8000/. You need an **Admin** login. The very first one is made
with `python manage.py createsuperuser`; after that, admins make everyone else's under
**Logins** in the back office (§6.10).

`python manage.py seed_reference` creates the region, languages, trainings, program
categories, process stages, deadline rules, facilities and settings. It never duplicates
rows, so it is safe to run when reference data looks missing.

> ⚠️ **It is not safe to run after you have tuned anything.** Trainings, categories,
> stages, **deadline rules** and **settings** are written with update-or-create, so a
> re-run silently resets them to the seeded defaults. If you change a stage's
> `weeks_before` — say Satsang venue confirmation from 3 weeks to 4 — that edit is
> undone the next time anyone seeds. Change the values in `seed_reference.py` as well,
> or do not re-run it. Languages, facilities and the region are safe either way.

---

## 3. The two front doors

**The coordinator screens** (`/`, `/programs/`, `/teachers/`) are read-and-tick: see
what is due, mark milestones done, browse. They are what everyone else uses, and each
person sees only what their login covers.

**The back office** (`/admin/`) is where you live. Everything is editable there, which
is exactly why it is the part that needs care.

A useful habit: **make the change in the back office, then check it looks right on the
coordinator screens.** They are the same data seen two ways, and the second view catches
mistakes the first one hides.

---

## 4. How the pieces fit

The shape you need to hold in your head:

```
Region ── Centre ── Venue
              │
              └── Program ── Session (one per day)
                     │           └── SessionAttendance (a headcount)
                     ├── TeacherSlot ── Assignment ── Teacher ── Person
                     ├── ProgramStageStatus (the milestones)
                     └── ProgramRegistration (Foundation's counts)

ProgramCategory ── ProgramType ── SlotTemplate
```

Three things that trip people up:

- **A Centre is not a place a program happens.** Programs happen at **Venues**. A Centre
  is an organisational base; Sadhguru Sannidhi alone has several venues.
- **A Person is not a Teacher.** `Person` holds the name and contact details. `Teacher`
  is a role attached to a Person. To add a teacher you create both — see §6.2.
- **Ishanga and Hatha Yoga Teacher are not separate lists.** They are one roster. An HYT
  is a teacher holding the HY training; an Ishanga is one holding a progression rung.
  A person can be both.

---

## 5. Job one: check what is already there

The workbook import brought in 592 programs, 80 teachers and 34 centres. It was verified
at the time, but re-check after any import or bulk edit:

```bash
python manage.py check_import "Program Schedule - Delhi-UP Apr'26-Apr'27.xlsx"
```

It changes nothing and can be run as often as you like. It prints three sections, and
**they mean very different things**:

| Section | What it means | What to do |
|---|---|---|
| **Losses** | A workbook row with no database record | A bug. Do not carry on — raise it |
| **Waiting for a human decision** | The importer refused to guess | Yours to resolve. See below |
| **Missing in the workbook itself** | The source never had this data | Nothing to fix in the import |

Add `--sample 10` to print database records beside their raw workbook rows. **Do this
occasionally and read them.** The count check proves nothing was *lost*; it cannot prove
everything was *understood*, because it reads the workbook with the importer's own code.
A column read wrongly would be read wrongly twice. Only your eye catches that.

### The outstanding clean-up

[migration-todo.md](migration-todo.md) lists what still needs deciding — duplicate centre
spellings, six unmatched teacher names, venues that must be created rather than migrated.
Each item has a fill-in worksheet so the job can be handed to someone who knows the
region:

```bash
python manage.py make_worksheets            # writes data/migration-worksheets/*.csv
# open in Excel, fill in, save as CSV
python manage.py load_worksheets --dry-run  # validates, changes nothing
python manage.py load_worksheets            # applies
```

Always dry-run first. The loader validates every value and reports anything it cannot
understand with its row number, so one typo never spoils the rest.

---

## 6. The routine jobs

### 6.1 Add programs — one, or many at once

**Programs → Add programs** on the coordinator screens. Anyone whose login can add
programs sees the button; a custom login sees only its own program types and centres.

1. **Which program** — the type, and the language if it differs from the usual one.
2. **Where** — tick one centre for a single program, or several (or **Tick all**).
3. **When** — specific dates (pick them with the calendar), **every month** on a set day
   ("3rd Sunday"), or **every week** on a set day, between two dates.
4. **Check the list.** Nothing is saved yet. Every centre on every date is listed, with
   anything already at that centre on those days. The same program on the same first day
   is left unticked, since it is almost always a second click. Untick anything you do not
   want, then **Add the ticked programs**.

The back office (**Admin → Core → Programs → Add program**) still works for a single
program with unusual details. Either way, the system does the same things for you:

- **Days** — one Session per day between the start and end dates
- **Teacher slots** — copied from the program type's slot template
- **Milestones** — one per process stage, with due dates counted backwards from the
  start date using that category's rules
- **Session timings** — from the program type's defaults (§6.7)
- **Status** — Planned, or Venue confirmed if it already has a hall; the centre
  representative is then reminded to add one

That last one matters most: **the "What's due" board is a query over milestones.** A
program with no milestones is invisible on it, and nobody gets reminded about anything.
If the green bar says the category has no deadline rules, that is deliberate for
Holiday — and a problem for anything else.

> **If you change the dates later**, save again and the system adds any new days and
> moves every milestone that is still outstanding. Milestones already marked **done**
> keep their original date, because they record when work actually happened. Days are
> never deleted — one may already carry an attendance headcount. If the program got
> shorter, delete the surplus days yourself from the Sessions list.

### 6.2 Add a teacher

**Staffing coordinators can do this themselves** (from 14 Dec 2026): **Teachers → Add a
teacher**. One page: name, email, phone, full or part time, region (their own only), home
centre, languages, trainings, and the date of a recent training. Somebody already on
file with the same email or phone is not added twice — the page names them instead.
Corrections afterwards (name, contact details, trainings) are still an admin's, below.

In the back office it is two steps, because contact details live in one place and roles
attach to them.

1. **Admin → Core → People → Add person.** Name, email, WhatsApp number in
   `+919876543210` form.
2. **Admin → Core → Teachers → Add teacher.** Pick the person, set the home centre, tick
   the languages, and add their trainings in the **Teacher trainings** rows below.

**Get the trainings right — they decide what the person is allowed to teach.**

- The **progression** SPS → Satsang → IE Completion → IE 4D → IE 7D **cascades**. Record
  only the highest rung reached. An IE 7D Ishanga is automatically qualified for
  everything from SPS up, including IEC, IEO and IEW — every IE format is on this one
  progression
- **Add-ons** (Guru Pooja, Shoonya), **HY certification** and **Devi Sevaka** are checked
  **exactly** and never cascade. If someone conducts Guru Pooja, record it explicitly
- Add-ons are only open from IE Completion upwards
- A progression rung is also what makes somebody an **Ishanga** in every message the
  system sends — see 8.2

A teacher with **no email cannot be invited** when Phase 4 lands. The roster flags these;
chasing them is worthwhile work.

### 6.3 Add a centre or venue

**Centre** is the organisational base — name, city, region.

**Regions** — all 23 of the Foundation's are there. Delhi/UP has its centres; the others
start empty. When a region comes on, add its centres here (Back office → **Centres** →
*Add centre*, and pick the region). Back office → **Regions** shows each region's **time
zone** — its reminders go out at 8 am there — which you can change in the list. The
overseas ones are a best guess. Untick **Active** to hide a region from every picker.

**Venue** is a bookable hall. Set its **ownership** (Property = we own it, Hired), whether
it is **paid**, its **hall capacity**, and its **facilities**, so whoever picks a hall can
see whether it is big enough and has what the program needs.

Also set the **address** and the **map link**. For the map link: find the hall in Google
Maps, press **Share**, copy the link, paste it in. It goes onto every program brief, and it
is the part people actually use — a written address here is often ambiguous, and someone
driving in from another city at five in the morning needs something to tap. The venue list
has a **Map** column showing at a glance which halls still need one.

Venue data mostly does not exist yet — the old workbook's "Venue" column held a booking
status, not a place. Building it out with centre representatives is the single biggest
outstanding job.

### 6.4 Put a teacher on a program

On the coordinator screens, not the back office. A staffing coordinator works from two
pages:

- **Plan** — one month, one program type (say, Monthly Satsang in March). Each program
  is a row of seats: grey dashed empty, teal dashed a **draft**, amber waiting for an
  answer, green confirmed, red a required seat still empty after the program was sent.
  **Suggest a draft** fills every empty required seat still ahead with the best free
  name. Change any you like, then **Review and send** — tick the ones you are sure of.
- **Today** — emergencies first (somebody pulled out within a week), then programs in the
  next 30 days that are short, then requests nobody has answered for five days. Each has
  the three best free people and a one-tap **Place**; once placed, **Send invite** is
  right there.

**Placing somebody always makes a draft.** Nobody is told until you press **Send
invite** — on that one draft (in a seat's pop-up, on the program page, on Today, in the
Year view), on the drafts you tick under **Review and send**, or on a whole program with
**Send all drafts**. Draft as many as you like while you decide; send only the ones you
are sure of.

Tap any seat on Plan → Month to see the best people for it, with each one's last program.
On Plan → Year, tap a teacher's month to see the open seats they could take that month,
and place them there.

Some rules the screens enforce:

- A **newly trained** Satsang Ishanga may conduct. When they conduct a **Monthly Satsang**,
  a required **Monitoring** seat appears for an experienced Ishanga with Satsang or higher.
  They may not monitor others. Press **Mark experienced** on their teacher record when they
  are ready; the monitor seat then goes, if empty. Only Satsang has this stage. The
  setting `monitor-new-satsang` turns the monitor off.
- **Supporting is nice to have** on every program. Only Conducting counts towards
  "Staffed".
- **IEC-W**: when adding an IE Completion, tick **Wave** for a Wave run (the old IEW).
- Somebody who **marked the day away** can still be placed, but you must give a reason.
- A **Satsang Ishanga on a Monthly Satsang** also gives the setup day before. That day
  counts for clashes and days away, and their request says so.
- **Extra seats** — another supporter, Observing, Monitoring — are added at the bottom of
  the program's Teachers card. They never leave a program short.
- **Taking somebody off** needs a reason. So does a teacher declining or pulling out.
  Everything is kept in the program's **History**, at the bottom of its page. The
  History also records changes to the program itself — cancelled, brought back, dates
  moved, venue changed, details edited, status set by hand — with who did it and what it
  was before. Changes on the **Settings** page are listed under *Recent changes* there.

Pulling out within a week is an **emergency**: staffing coordinators hear at once on every
channel. If the person can come after all, **Keep** them from the Today page.

Only **one active assignment per seat** is allowed. Never delete an assignment; take the
person off instead.

### 6.4a Look after Ishangas as people

Every part-time Ishanga has the region's **yearly target**: by default 6 programs in
person a year and 1 online a month. The year is the **financial year, April to March**;
a region can count by half of it, or by calendar year, instead. Change them per region on
**Settings → Yearly targets**. Each program type says which target it counts towards (back office → Program
types → *Counts towards*); a run at the Online centre always counts online.

- **Ishangas** (nurturing and staffing coordinators, admins) — three numbers, then
  lists a tab apart: who is **behind**, who has been **quiet** 90 days, who is **newly
  trained**, who **pulled out or declined** lately, who has **marked no dates**, and
  **everyone**. Each row shows their year — a bar for in person (dark done, light coming
  up) and twelve boxes for online — and their phone. Nurturing coordinators open it on
  *Behind* and can **Add a note** on any row; staffing coordinators open it on
  *Everyone* and read. Anyone can tick some and **send a message by hand**. Write those
  messages in the back office under **Hand messages**; "Thank you for the year" is there
  already. (This page took in the old *Nurture* tab in November 2026.)
- On an Ishanga's page: **notes**, **Make inactive** (a reason is required, and kept),
  and **Mark experienced** to let somebody trained this year conduct.
- After a program, **Did not attend** beside a name stops it counting towards their year.

Ishangas see their own year on their page, and can change their phone and the other
centres they will go to under **My details**.

### 6.4a-2 The year at a glance (Plan → Year)

**Plan** has two views: **Month** (one month, one kind of program, where you place
people) and **Year**. The Year view is the whole financial year, April to March, one row
per teacher:

- Each box is how many programs they have that month — **green** confirmed or done,
  **amber** asked with no answer yet, **dashed** a draft. **Red** means three or more in
  one month. **Striped** means they marked days away. Tap a box to see the programs.
- The last column is their year against the target, and their online months.
- The bottom rows count each month's programs and **seats still empty** — tap a number to
  open that month in the Month view.
- Filter by part-time Ishangas, full-time teachers or everyone; by training; by home
  centre. Sort by name, most behind target, least used or most used.

### 6.4b Feedback after a program

The day after a program ends, every Conducting and Supporting part-time Ishanga on it
gets a link — on Telegram and by email — to a short form. It needs no sign-in, works on
a phone in two or three steps, and they can change their answers later from the same
link. They are reminded on days 3 and 7; on day 8 the region's nurturing coordinators
get an email naming whoever has not shared. (Days are settings: `feedback-reminder-days`,
`feedback-escalate-days`.)

**Which form** is set on each program type in the back office (*Feedback form*): the
Satsang form for Monthly Satsang; one box, "Share your experience", for practice
correction and in-person IE; none for everything else. Change it there.

**Feedback** in the menu is the reading room. Pick a program on the left; on the right,
each question appears once with every Ishanga's answer under it. Answers in red raised
a flag by themselves — setup late, an AV issue, a question they could not handle,
corrections not given. Nurturing coordinators can **Flag for leadership**, **Mark
reviewed** (say what was done; it clears the flags) and **Reopen**, and press **Remind
those missing**. Staffing coordinators can read but not mark.

### 6.4c Support jobs on IE programs

Every IE program gets a **40-day WhatsApp group** job, starting the day after it ends.
Every IEO also gets the **Pre-Step 7 WhatsApp group** (the week before Step 7), the
**Pre-Step 7 webinar** (the day before) and **Step 7 proctoring** (the first live day).
They are made when the program is added; an older program shows **Add the support jobs**
on its page.

They are not programs. On the program page, under **Support jobs**, each has its dates
and its seats — tap **Find an Ishanga** and place, send and accept as on any seat. For a
WhatsApp group, type the **participants**: it needs one Ishanga per 30, at least one, and
the seats follow (nobody already placed is ever dropped). The IE's Conducting teacher is
shown as in the group; nobody asks them.

These seats count towards the **online** target, never clash with an in-person program,
and a 40-day group ignores days away. **Plan → WhatsApp groups / Step 7** shows the
month's jobs and their seats. Change which jobs a type gets, and their timings, under
Program types → *Support jobs* in the back office. *The IEO timings are a first guess;
please confirm them.*

### 6.4d The monthly schedule, and reports

**Programs → Monthly schedule for centres** shows, for a month, each centre's programs
with the people confirmed on them. **Send** (one centre) or **Send to every centre
below** writes to each centre's representatives, on Telegram and by email. Drafts and
unanswered requests are never in it.

**Reports** (staffing and nurturing coordinators, admins) look back over a year, a
quarter or a month: a summary — programs held and cancelled, seats filled, pull-outs and
emergencies, declines, feedback shared — then one row per centre and one per part-time
Ishanga. **Download** gives either table as a spreadsheet file (CSV). Each person sees
only their own regions.

**Programs** and **Teachers** each have a **Download Excel** button next to *Filter*. It
gives every page of the list, with the filters you chose, and nothing you cannot already
see on screen. The program file lists who is confirmed on each program.

### 6.4e What came in December 2026

Five new ways of working. Each one has its own screen; this is what each is for and
where the switches are.

**My calendar — the teacher's own page.** Every teacher lands here after signing in. It
shows this month and the next three, one month at a time, and works on a phone. On it a
teacher can:

- mark **days away** (tap the first day, then the last, then *Save days away*) with a
  reason — Silence, EoE, Training or Other;
- press **I can't** on a program they could be asked for, so planners skip them. On a
  program they are already on, *I can't* is a pull-out and staffing is told;
- press **I'll take this** on an **opt-in seat** (extra IE Supporting seats, practice
  correction support). It is theirs at once, first come first served, and staffing is
  told.

The calendar also shows India holidays, Ekadashi and other Isha days, and events at the
Isha Yoga Center. *My programs* is the list of what they are on; the two pages link to
each other.

**Part-time plan — Monthly Satsang, Practice Correction and Ekadashi.** Planned one
month at a time, on the **Part-time plan** page. For May:

1. **15 March** — *Ask part-timers what they can't do.* May's dates go on every
   part-timer's calendar.
2. **1–7 April** — the week to mark days away and press *I can't*. That is the only
   thing a part-timer is asked to do.
3. **8 April** — *Draft the month.* The app picks people for every seat, fairly, using
   what they marked. Nobody is told yet. Change anyone you like.
4. *Put people on their dates.* Everyone drafted is on duty **without replying**, and
   gets one notice. If plans change, they press *I can't*.

A Practice Correction only goes ahead where the centre has **confirmed a hall** by the
build day. The monthly limits (2 duties, 1 conducting, 1 Ekadashi, 2 WhatsApp groups at
once) and the dates are on **Part-time rules**. The switch *Run each month by itself* is
there too, and is **off**: until it is turned on, nothing happens unless somebody
presses a button. The app warns staffing if a month was never drafted, or if a week of
it is short.

**Quarter plan — IE programs, full-time teachers.** On **Plan → Quarter**. It covers IE
4D, 7D, 8D Student and IE Completion (Conducting seats only), one financial quarter at a
time. Ask for days away, press *Suggest*, move people by **drag and drop**, then *Send*:
each teacher gets one message with all their programs, and says yes to all or one by
one. These requests do not expire. If a teacher has not answered after 7 days, staffing
is told once. Which types it covers, the rest days between programs and the 7 days are
on the **Settings** page.

**HY is staffed on its own.** Only HY teachers see and take HY programs. The **HY
staffing coordinator** login (today: Dakshith Thakur) staffs HY only. A staffing
coordinator with no program types ticked on their login staffs everything *except* HY.

**IE support jobs.** IEO is online and conducted by the Isha Yoga Center, so it has no
seats of its own here — only **support jobs** (Step 7 callers and POCs, WhatsApp groups).
All support seats are for **part-timers** by default; pick lists have *show the others
too*. The part-time monthly plan fills the Step 7 callers and POCs (POCs need the *IEO
POC* add-on training, and rotate) and the 40-day groups. How many seats each job has
comes from the sheet `data/support-jobs.csv`. When that sheet changes, load it again:

```
python manage.py apply_support_jobs data/support-jobs.csv
```

If a job's dates move, the people on it are asked to confirm the new dates.

### 6.5 Milestones and status — mostly automatic now

The system ticks most milestones and moves the status by itself:

| When this happens | It ticks | Status becomes |
|---|---|---|
| A venue is put on the program | Venue confirmation | Venue confirmed |
| Every slot has been sent an invitation | Teachers invited | — |
| Every slot has a teacher who said yes | Teachers confirmed | Staffed |
| The weblisted date is filled in | Weblisting | Weblisted |
| The last day passes, and it was weblisted | — | Completed |

You still tick a milestone by hand when the system cannot see the fact — most often a
**hired hall** that has no venue record. Open the program, click **Mark done**. A tick
you make stays until you undo it; a tick the system made comes off again if its fact
stops being true (a teacher drops out, say).

Ticking **Weblisting** by hand fills in the weblisted date for you, and undoing it clears
the date. Weblisting a program with empty slots is allowed, with a warning.

If a program's last day passes and it was **never weblisted**, it is not marked
completed. It appears on the board under **Past — needs closing**. Open it and press
**It ran — mark completed**, or **Cancel program** if it never happened.

**Cancelled by mistake, or back on after all?** Open the program and press **Bring it
back** (or set the status back in the back office — it does the same). The teachers the
cancel freed are not put straight back: each one still free on those days keeps their
seat and is asked *"This program is back on — can you still come?"* with Yes and No. A No
frees the seat and tells staffing. Anyone now busy on another program or away those days
is not put back, and the green bar names them so you can fill their seat. Invitations
that were waiting for an answer are not sent again; ask afresh. A program whose last day
has passed cannot be brought back.

You can still set the status by hand in the back office, to correct it. The system leaves
your choice alone until something about the program changes.

### 6.6 Record attendance and registration counts

**Attendance** is a headcount per day, not a roll call — the region never receives
participant names. Admin → Core → Session attendance, or the Sessions list inside a
program.

**Registration counts** come from the Foundation: Admin → Programs → open one → the
Registration section at the bottom.

### 6.7 Add a program type or change its default slots

**Admin → Core → Program types.** A program type belongs to a category, and its
**Slot templates** decide what teacher slots every new program of that type gets — role
plus required training.

Setting these once per type is worth an hour of anyone's time: it is why adding a program
takes thirty seconds rather than five minutes.

On the same screen:

- **Default session timings** — a start and end time per day. Day 1 is the first day; the
  last day you list carries on for longer programs, so one row covers a program with the
  same hours every day. Copied onto each day of a new program.
- **Centre representative may change session timings** — tick it for programs whose
  hours really do vary by centre, mostly Hatha Yoga. Leave it unticked and only an admin
  changes them.

### 6.7a What centre representatives do

A centre representative signs in and sees only their own centre's programs. On the board,
**No venue yet** lists the ones still needing a hall. On a program, **Add the venue** (or
**Venue & details**) opens their screen: hall, address, map link, capacity, language,
dates, enrolment meeting, two program coordinators (name and phone), the support email,
and session timings where allowed.

A new hall typed there is added to the centre's halls, with its address and map link, so
the next program can simply pick it. Coordinators are matched on their phone number, so
typing the same person twice does not make two of them.

Until a program has a venue, its representative is reminded by Telegram and email. Only
programs starting in the next **60 days** count; further out, there is no reminder yet.
Each representative gets **one summary** listing all their programs with no venue,
soonest first — not one message per program. It goes every 7 days, or every 2 days while
any of them is within 14 days of its venue milestone, and at once when a program is
added or comes within the 60 days. The four numbers are the `venue-reminder-…` settings,
on the Settings screen.

If the dates change after teachers have said yes, each teacher gets a message asking
whether they can still come, with Yes and No buttons. The staffing coordinators are
emailed. A teacher who says No frees their slot, and staffing hears about it. The same
happens when an admin changes the dates in the back office. Days that fall outside the new
dates are removed, unless a headcount was recorded on them.

### 6.8 Set the stage owners

**Admin → Core → Stage owners.** One row per category + stage + person, and the
**region** they own it for. Leave the region empty for somebody who owns that stage in
every region. This is what makes the "Owner" column on the board say a name instead of
"not set". Currently unset
for most stages, which is why the board looks anonymous.

### 6.9 Send the program brief

This replaces the reply-all schedule email. Open the program from `/programs/` and press
**Circulate the brief**. Everyone with a part to play — conducting and supporting
Ishangas, practice correction Ishangas, program coordinators, the centre coordinator —
gets the same card: dates, centre, hall, address, map link, and every person's role and
phone number, with a **Confirm** button.

The part worth understanding: **all the copies stay in step.** When one person confirms,
every other copy is rewritten within a second, so the tick appears in everybody's chat at
once. Nobody is notified about somebody else's answer — they just see the current picture
whenever they look. That is what reply-all was for, without eight replies to eight people.

- People on Telegram get the live card. People without Telegram get the same brief by
  email with a Confirm link — their answer shows on everyone else's card too
- Pressing the button again after a teacher is swapped or the venue is confirmed sends
  nothing to anyone who already has a card; it just brings the copies up to date
- Answers that arrive by phone go in from the same table — **Confirm for them**
- Anyone with neither email nor Telegram is reported after sending. Their line still
  appears on everyone else's card, so nobody is invisible

To see the card before sending it to anyone:

```
python manage.py circulate_brief --program 811 --preview
```

**Ishanga or teacher?** Decided by the person's own trainings, not by the program.
Anyone holding a progression rung — SPS, Satsang, IE Completion, IE 4D, IE 7D — is a
"Conducting Ishanga"; anyone else, in practice a Hatha Yoga teacher, is a "Conducting
teacher". It follows the person, so the same Ishanga is an Ishanga on a Surya Kriya too,
and one card can carry a Conducting Ishanga and a Supporting teacher.

There is nothing to tick. If the wrong word appears, the trainings on that teacher are
wrong — fix those (6.2) and the wording follows. An empty slot has nobody to ask, so it
takes its word from the training the slot calls for.

**Sending it automatically.** Off by default. Admin → Core → Settings → `brief-lead-days`.
Set it to `7` and the brief goes out a week before each program, which is the region's own
habit today. Leave it at `0` and briefs only go out when somebody presses the button.

When it is on, anyone the first round **failed to reach** — Telegram down, the mail server
out — is tried again on every run until it arrives. Somebody **added after** the brief went
out is not sent it by the system: that stays your call, so press **Circulate** again.

---

### 6.9a Change a reminder, or what a message says

**Settings** (in the menu, admins only) has every timing in plain words: which days
before a program everyone is reminded (and an off switch), when invitations are nudged
and when they expire, when milestone owners are warned, how often centres are chased
for a missing venue, and whether the brief goes out by itself.

The **Settings for** picker at the top chooses whose: **every region** (the shared
values) or one region. A region's page shows what that region works to. Change a value
there and only that region changes; set it back to the shared value and the region
follows the shared one again.

Messages end with **{team}**, which reads "Isha Delhi/UP program scheduling" for a
Delhi/UP program and "Isha Karnataka program scheduling" for one in Karnataka. Keep it
in any template you rewrite, rather than typing a region's name.

**Settings → Message templates** lists every message the system sends. Each has an
**Email** and a **Telegram** version. Open one to rewrite it; the preview beside it shows
the result with made-up details. Words in curly brackets — `{name}`, `{program}`,
`{dates}` — are filled in by the system; the list of the ones each message knows is
under the editor. **Back to built-in** removes your version. WhatsApp, when it comes,
will use the Telegram version.

### 6.9b The Sadhana Support open call — switched off

Until November 2026, SPS and Satsang Ishangas picked Sadhana Support dates themselves,
first come first served. That is gone: the team now places Ishangas (§6.4). Old
assignments still carry **picked from the open call** in the back office, as a record.

Three settings on the **Settings** screen shape placing Ishangas: when a placement asks
at once rather than drafting (`14` days), when staffing hears about an unanswered request
(`5` days), and how close a pull-out must be to count as an emergency (`7` days). Each can
be set per region.

### 6.10 Give someone a login

Back office → **Logins** → *Add login*.

1. **Person** — pick them. Add them under People first if they are not there.
2. **Role** — Admin, Staffing coordinator, Ishanga nurturing coordinator, Centre
   representative, Teacher, or Custom.
3. **Username** — leave empty to use their email.
4. **Password** — leave empty. They sign in with a link sent to their email or Telegram.
   Fill it in only for somebody who would rather have a password.

Then, depending on the role:

**Admin is the only role that covers every region.** Several people can be admins.
Every other role is regional: tick its **Regions**. A staffing, nurturing or custom login
with no region ticked sees nothing, and the form will not save one.

| Role | Also set |
|---|---|
| Admin | Nothing. Admins see every region |
| Staffing coordinator | **Regions** (at least one). Then the **Program types** and **Centres** they look after within them — leave both empty for all |
| Ishanga nurturing coordinator | **Regions** (at least one). They get **Ishangas** and **Feedback** in the menu; they can add notes, make an Ishanga inactive, and mark one experienced. They place nobody |
| Centre representative | Nothing here — but they must already be recorded as a **centre coordinator** for their centre. That record is what decides which centre they see |
| Custom | **Regions**, what they may do — **add**, **edit** (which includes staffing), **delete** — and the program types and centres |
| Teacher | Nothing. You rarely need this: a teacher who asks for a sign-in link gets a login by themselves |

Sign-in links for anyone above a teacher go **by email only**, never Telegram — so make
sure admins, staffing coordinators and centre representatives have an email on file.
The Telegram connection link is shown on screen only for a teacher with no email, for
you to send them privately; never paste it into a group.

To take a login away, untick **Active** on their user, or delete the login. Changing
somebody's role to Admin, or away from it, also gives or takes the back office.

Asking for a sign-in link has two limits, so nobody can flood an inbox or use up the
day's emails: **one link per person every 5 minutes**, and **10 requests an hour from
one internet address**. Past either, the page says the same as always but sends nothing.
Somebody who says "I asked and nothing came" should wait five minutes and look in spam
before asking again.

A sign-in link works once, for **4 hours**. A sign-in lasts **3 days**; after that,
the person signs in again.

**Wrong passwords.** Five wrong passwords for one username, or twenty from one internet
address, lock password sign-in for **15 minutes** — on the sign-in page and the back
office alike. The page says so. Somebody locked out can:

- wait 15 minutes, or
- sign in with a link instead (the link is never locked).

On a laptop, restarting the app also clears every lock.

### 6.11 The daily email limit

The mail account allows only so many emails a day — Gmail about 500, Google Workspace
about 2,000. The **`daily-email-cap`** setting (back office → **Settings**, 450 to start)
keeps the system under it. Set it a little below the account's real limit; 0 means no
limit.

When the day's emails reach the limit, the rest **wait until 6 the next morning** — they
are not lost. Sign-in links, invitations, re-confirm requests and cancellations go first,
and the last tenth of the day's limit is kept for them, so a teacher can still sign in
after a busy morning of reminders. Telegram messages have no limit and are never held.
A held message shows in **Settings → Message log** as *Scheduled*, with "Waiting:
today's email limit is used up".

### 6.12 The first time messages go out

On the real server, the first run of the scheduler works out every message that is due
at once. Before letting it send, look at what it would send:

1. Run `python manage.py send_due_notifications --queue-only`. It fills the queue and
   sends nothing.
2. Open **Settings → Message log**, under *Scheduled*, with Praful. Check who gets what,
   and how many. Expect, for Delhi/UP: one venue summary per centre representative,
   program reminders for programs at 28, 14, 7, 3 and 1 days, and milestone warnings.
   There should be no "now weblisted" notices: programs that came in by the import
   were already weblisted when they were added.
3. If something is wrong, stop. Cancel the rows in the back office (Notifications) or
   fix the setting, and run step 1 again — it never queues the same message twice.
4. When it looks right, turn on the scheduled run (every 5 minutes) **the same day**. The
   first one sends what is queued. Do not leave the queue overnight: a reminder that is
   more than a day late is called off rather than sent, and is not queued again.
5. Two things the first days will show, both normal: feedback requests for programs that
   ended in the last week (as a first request, never "a reminder"), and an email to the
   admins listing anybody with no email on file who should have heard something.

**Laptop email.** On the laptop (`DEBUG=True`) every email goes to one inbox —
`LAPTOP_EMAIL_TO` in `.env`, or the mail account's own inbox — with "for <who>" in the
subject. Real people are only emailed from the server.

**If part of the automatic run breaks,** the rest still runs and messages still go. The
admins get an email ("Part of the automatic run is broken") once a day per broken part,
and the still-alive monitor (`HEALTHCHECK_URL`) is not called, so it raises its alarm.
Only one sending run goes at a time; one that finds another still going stops.

**Failed and unreachable messages.** Within the hour, the admins get one email listing
messages that failed after several tries, and teachers who could not be reached because
they have no email on file — with their phone number, to call. Every Send page shows the
same warning before you send.

**The email limit** (`daily-email-cap`) counts the last 24 hours, as Gmail does. When it
is reached, emails wait and are tried again each hour, but not between 10 pm and 6 am.

The first run makes up no missed days: there are none yet. From then on, if the
scheduler is down for a day or two, the next run sends the reminders it missed — up to
three days late — so nobody loses a "starts tomorrow".

## 7. What the system will not let you do

These are enforced, not advisory. If you hit one, the system is telling you something
real:

- A program's **end date cannot precede its start date**
- A program's **venue must belong to its centre**
- **A teacher cannot also be a program coordinator** — an organisational rule, deliberate
- Only **one active assignment per teacher slot**
- Only **one pending invitation per slot**
- **One session per program per day**; a teacher cannot hold the same training twice
- Progression rungs must have a rank; nothing else may have one

---

## 8. Things that are easy to get wrong

**Creating a second Person for someone who already exists.** Always search first. Two
Person rows for one human splits their history and their contact details. Names come in
variants — search for part of the name, not the whole thing.

**Recording every rung of the progression.** Only the highest. Recording SPS *and*
Satsang *and* IE is not wrong exactly, but it is noise, and it hides which rung they
actually reached.

**Assuming a training cascades when it does not.** Only the progression cascades. IE
formats, add-ons and HY certification are exact.

**Editing dates and expecting nothing else to move.** It does move things now — read the
green bar after you save, and check the Sessions list if the program got shorter.
Teachers who said yes are asked to confirm the new dates; teachers asked but not yet
answered are sent the request again, with the new dates and a new deadline.

**Two rows for one person, or two of one program.** The back office warns — it does not
refuse — when you save a person whose email or phone is already somebody else's, or a
program of the same type at the same centre on the same start date. Read the yellow bar.

**Confusing centre and venue.** "SS - Aroopa Hall" is a *venue* at the *centre* Sadhguru
Sannidhi. The old workbook mixed the two in one column, which is where several of the
duplicate-centre problems came from.

**Marking a program Weblisted before it is staffed.** The system warns rather than blocks
— deliberately, because reality sometimes runs that way. But it is worth a second look.

**Re-running `seed_reference` after tuning a deadline rule.** It overwrites your change
without saying so (see §2). This is the one command that can quietly undo your work.

---

## 9. Before you delete anything

**Deleting is the one action with no undo.** There are no backups of individual rows.

The system protects some deletions and silently cascades others, and the difference is
not obvious:

**Refused** — the system blocks you if the thing is in use:
program types, centres, venues and languages used by any program; trainings held by any
teacher; teachers who have any assignment or invitation; a centre that is someone's home
centre.

**Silently takes other things with it** — this is the dangerous set:

| Deleting this | Also deletes |
|---|---|
| A **Program** | Its days *and their attendance figures*, its teacher slots *and their assignments*, its milestones, its registration counts |
| A **Teacher slot** | Its assignments, invitations and shortlist |
| A **Person** | Their teacher record, trainings, days away and programs they said they can't do |
| A **Centre** | Its coordinator and volunteer records |

**Prefer marking things inactive over deleting them.** Person, Teacher, Centre, Venue,
Training, Program type and Program category all carry an **is active** tick. Unticking it
takes the thing out of use while keeping its history.

**Programs are cancelled, never deleted.** Press **Cancel program** on its page, or set
the status to **Cancelled** in the back office. Either way its teachers are freed at once
and told, open invitations are taken back, and queued messages about it are called off.
Deleting is only for a true mistake, like a duplicate, and only one at a time: the
back office has no bulk delete for programs. It also **refuses** to delete a program
anyone has been placed on or asked about, or that has feedback, a headcount, or a brief
that went out — cancel that one instead.

If you genuinely must delete a program, note what it was somewhere first.

---

## 10. Personal data and backups

**This system holds real people's names, email addresses and phone numbers** — around
200 people today. Treat it accordingly:

- Do not share your login
- Do not export the teacher roster to somewhere it does not need to be
- `db.sqlite3` and the region's workbooks **are** committed to the private GitHub
  repository, on purpose (decided December 2026). `.gitignore` explains why. Anyone who
  can see the repository can see this data, so keep the list of people with access short
- If you copy the database somewhere for safe keeping, that copy holds the same data

**Backups are somebody's job and currently manual.** Before any change to the data, copy
`db.sqlite3` into `backups/`. Automatic daily backups come with the move to a server;
confirm with Praful where they live before you rely on there being any.

---

## 11. When something looks wrong

1. **Re-run `check_import`.** If it reports losses, stop and raise it
2. **Check the coordinator screens too** — the same data seen a second way
3. **Read the docs**: [CONTEXT.md](../CONTEXT.md) for what a word means,
   [schema.md](schema.md) for why the database is shaped this way,
   [interview-notes.md](interview-notes.md) for why a rule exists at all
4. **Do not edit `db.sqlite3` directly** with a SQLite tool. The validation rules in §7
   live in the application, not the database, and a direct edit walks straight past them

Everything the system does to your data is covered by tests: `python manage.py test core`
should end with **OK** (about 890 tests, around 10 minutes). If it does not, something is
broken — that is worth raising before you trust the data.

---

## 11a. Something broke and Praful is away

Keep calm: nothing here is lost by waiting a day. Work down this list.

1. **Read your email first.** The app tells the admins by itself when:
   - one of its daily jobs broke ("Part of the automatic run is broken") — the other
     jobs still ran;
   - messages could not be sent ("… messages could not be sent", or "… reached nobody —
     please call") — at most one email an hour, with each person's phone number and what
     to do;
   - a program brief gave up after 6 tries ("Brief not delivered to …") — call that
     person instead.
2. **Is the app open?** Open it in a browser. If it does not load, the server is down.
   Nothing in the database is lost. Contact whoever hosts it; until it is back, call
   people on the phone for anything urgent this week.
3. **Messages not going out?** Open **Message log** (in the admin menu). *Failed* rows
   are tried again by themselves. *Nobody to send to* means the person has no email —
   add it on their page, or phone them. Gmail allows about 500 emails a day; past that,
   the rest wait and go the next hour they can.
4. **A teacher says they got a wrong or strange message?** Look them up in Message log
   to see exactly what was sent and when. Fix the data (a date, a venue) on the program
   page — the people on it are told about date changes by themselves.
5. **Something is wrong with one program?** Its **History** (bottom of its page) shows
   every change, who made it and what it was before. Put it back by hand the same way.
6. **Do not** edit `db.sqlite3` with another tool, run commands you are not sure of, or
   delete people or programs to "clean up". Cancel a program; mark a person inactive.
7. **Before any bigger change**, copy `db.sqlite3` into `backups/` with today's date in
   the name. If a change goes badly, that copy is how you get back.
8. **Still stuck?** Write down what you saw, the time, and which page — a screenshot is
   best — and keep it for Praful. Phone the people affected so no program is left
   without a teacher.

---

## 12. What is not built yet

So you know where the edges are ([roadmap.md](roadmap.md) has the full plan):

- **No WhatsApp.** WhatsApp is waiting on Meta Business approval; until then WhatsApp
  numbers are contact details rather than a way to send
- **Telegram is on hold** (December 2026). Everything goes by email and the app. The
  setting `channel-order` is `email`; putting `telegram,email` back turns it on again,
  once the server bot is set up (see [telegram-setup.md](telegram-setup.md))
- **No live map link on most venues**, so most briefs currently say "Map: not on file".
  That is data entry, not code — see §6.3
- **Programs have no language set** from the import, because the workbook never recorded
  one. It matters from Phase 4, when language becomes a hard filter on who can teach
- **Google sign-in** is not wired up; logins are a one-tap link or a password. It is
  planned for when the app moves to a server, since Google needs the web address
