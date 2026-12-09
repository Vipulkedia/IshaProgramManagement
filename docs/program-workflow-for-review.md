# Program workflow — for your review

**For:** Regional Coordinator, Delhi-UP
**Updated:** 1 December 2026 (first draft: 30 September 2026)

This paper shows how a program moves through the system — from the day it is added to
the day it is done. It covers who does each step, and what the system does on its own.

**How to review.** Please read each section and write your thoughts in the
**Your comments** box under it. Anything is useful: something missing, something that
won't work on the ground, a better way, or a question. Each section is numbered, so you
can also point to one, for example "on 4.3 …".

| Reviewed by | Date |
|---|---|
| &nbsp; | &nbsp; |

---

## What changed since the first draft

If you read the September draft, these are the big changes. Each one is explained in its
section below.

1. **All regions.** Every region can now run on the system, each with its own staff and
   settings. Admin is the only role that covers all regions. (Section 1)
2. **Placing is now a draft first.** Putting someone in a seat no longer sends the invite
   at once. Nobody is told until a coordinator presses **Send invite**. (4.3 and 4.4)
3. **A day away no longer blocks someone.** They are shown lower, and can still be
   placed if the coordinator gives a reason. (4.3)
4. **A reason is needed** to say no, or to pull out. Pulling out inside a week is an
   **emergency** on the staffing coordinator's **Today** list. (4.4)
5. **The Sadhana Support open call is switched off.** The team places Ishangas on these
   programs, like any other. (Section 5)
6. **New role: Ishanga nurturing coordinator.** They look after part-time Ishangas as
   people: who is behind their target, who has gone quiet. (Section 5)
7. **Feedback after each program**, and a screen to read it. (4.9)
8. **Online support jobs on IE programs**: WhatsApp groups, and for IEO the Pre-Step 7
   group, webinar and Step 7 proctoring. (Section 5)
9. **A monthly schedule** for each centre, and a **Reports** page. (4.10)

---

## The journey at a glance

```mermaid
flowchart LR
    S0["0 · Set up<br/>program types"] --> S1["1 · Add program<br/>(one or in bulk)"]
    S1 --> S2["2 · Centre rep<br/>adds venue + details"]
    S1 --> S3["3 · Team places<br/>teachers (draft)"]
    S3 --> S4["4 · Send invite →<br/>teacher answers"]
    S4 -->|said no or<br/>no reply| S3
    S2 --> S5["5 · Weblist +<br/>ASAAN"]
    S4 --> S5
    S5 --> S6["6 · Program brief<br/>(final check)"]
    S6 --> S7["7 · Reminders"]
    S7 --> S8["8 · Run it +<br/>record numbers"]
    S8 --> S9["9 · Feedback"]
```

Steps 2 and 3 run **side by side**. Either can finish first.

> **Your comments**
>
> ______________________________________________________________________________
>
> ______________________________________________________________________________

---

## 1. Who uses the system

| Role | What they do | What they see |
|---|---|---|
| **Admin** | Everything. Makes logins for others. Sets all defaults, timings, reminders and message wording. Several people can be Admin. | All regions, all programs |
| **Staffing coordinator** | Places teachers and Ishangas, sends invites, follows up. Hears when someone says no, doesn't reply, or pulls out. | The programs in their regions |
| **Ishanga nurturing coordinator** *(new)* | Looks after part-time Ishangas as people: who is behind, who has gone quiet, who is newly trained. Calls them and adds notes. Reads and reviews feedback. | Part-time Ishangas in their regions |
| **Centre representative (CR)** | Adds the venue and local details for their own centre (list in 4.2). Gets a monthly schedule. | Their own centre only. Only **confirmed** people — never drafts, waiting invites or refusals |
| **Teacher** | Marks the days they are free or away. Answers invites. Can pull out, with a reason. Fills in feedback. Sees their own year against the target. | Only their own programs |

- **Regions.** Every role except Admin is held to one or more regions, and sees only
  those. Each region has its own settings, and messages go out at its local time.
- **One person, several roles.** One login can hold more than one role. For example, a
  staffing coordinator who is also the nurturing coordinator.

**Made-to-fit logins.** The admin can also make a login for one person's job. For each
login, the admin ticks:

- **What they can do:** add, view, edit, delete.
- **Which program types:** one, a few, or all.
- **Which regions and centres:** one, a few, or all.

*Example — "Support program scheduler":* can add Sadhana Support programs and do
everything for them (staffing, reminders, emails). Cannot touch any other program.

> **Your comments**
>
> ______________________________________________________________________________
>
> ______________________________________________________________________________

---

## 1a. The tabs at the top

Each person sees only the tabs their login allows.

| Tab | What it is for |
|---|---|
| **What's due** | Deadlines coming up or late, and past programs that need closing |
| **Today** | The staffing coordinator's to-do list: emergencies, short programs, no replies (see 4.4) |
| **Programs** | Every program, with filters. Add programs here, one or in bulk. Send each centre its monthly schedule |
| **Plan** | Place people on programs. Three views: by **Centre**, by **Program** type, or by **Teacher** (see 4.3) |
| **Teachers** | The full roster: trainings, languages, region, contact details |
| **Nurturing** | Part-time Ishangas against the yearly target, and who to reach out to (see Section 5) |
| **Feedback** | What Ishangas shared after each program (see 4.9) |
| **Reports** | Numbers by year, quarter or month (see 4.10) |
| **Settings** | Reminders, timings, targets and message wording (Admin only) |

A teacher sees two tabs instead: **My programs** and **My dates**.

Your name and **Sign out** are under the small round person button at the top right.

> **Your comments**
>
> ______________________________________________________________________________

---

## 2. Program status

The system keeps each program's status up to date **on its own**, from what it can see.
If something looks wrong, a person can still change it by hand.

```mermaid
flowchart LR
    P[Planned] --> V[Venue confirmed]
    P --> T[Staffed]
    V --> B["Venue ✓<br/>+ Teachers ✓"]
    T --> B
    B --> W[Weblisted]
    W --> C[Completed]
```

| Status | When it is set |
|---|---|
| **Planned** | The program is added with no venue |
| **Venue confirmed** | A venue is added — when the program is added, or later |
| **Staffed** | Every **required** seat has someone who said yes |
| **Weblisted** | Someone fills in the weblisted date |
| **Completed** | It was weblisted **and** its last day has passed |
| **Cancelled** | A person cancels it. It can be cancelled at any step before Completed |

- **Venue and teachers can come in either order.** So each program shows two ticks —
  **Venue ✓** and **Teachers ✓** — and neither hides the other.
- **Only required seats count.** Extra seats a coordinator adds (an extra Supporting,
  Observing or Monitoring) never stop a program from being Staffed.
- **A draft doesn't count.** A seat with only a draft in it is still empty, because
  nobody has been asked yet.
- **Never weblisted, but the last day has passed?** It is **not** marked Completed. It
  shows on the "What's due" board as **"Past — needs closing"**, so someone looks at it.

> **Your comments**
>
> ______________________________________________________________________________
>
> ______________________________________________________________________________

---

## 3. Deadlines

Deadlines count back from the program's first day.

| Milestone | Long programs<br/>(IE, HY, Advanced, Training) | Short programs<br/>(Satsang, Sadhana Support, Devi, Nurturing, Outreach, Events) |
|---|---|---|
| Dates fixed with centres | 52 weeks before | 12 weeks before |
| Venue confirmed | 10 weeks before | 4 weeks before |
| Teachers invited | 9 weeks before | 3 weeks before |
| Teachers confirmed (all said yes) | 8 weeks before | 3 weeks before |
| Weblisted | 8 weeks before | 3 weeks before |

The system ticks "Venue confirmed", "Teachers invited" and "Teachers confirmed" on its
own, as those things happen. "Teachers invited" is ticked when invites are **sent**, not
when drafts are made.

Programs are watched in groups by time left: more than 12 weeks, 10–12, 8–10, 6–8, 5–6,
and under 5 weeks.

> **Your comments**
>
> ______________________________________________________________________________
>
> ______________________________________________________________________________

---

## 4. Step by step

### 4.0 · Set up each program type (done once)

**Who:** Admin.

Each program type (IEW, Surya Kriya, Monthly Satsang…) is set up with:

- **Seats** — how many people, their role, and the training each one needs. Every new
  program copies these, so no one adds them by hand. Monthly Satsang now has
  **1 Conducting and 1 Supporting** seat.
- **Default language.**
- **Stage owners** — who gets the deadline alerts for each step, in each region.
- **Default session timings for each day** — filled in when a program is added.
- **Can the CR change the session timings?** — a yes or no, for each program type.
- **Which feedback form** — the full Satsang form, one "share your experience" box, or
  none.
- **What it counts towards** — the in-person target, the online target, or neither.
- **Setup day before** — on for Monthly Satsang only. The Satsang Ishanga also gives the
  afternoon before, for setup.
- **Support jobs** — for IE and IEO programs (see Section 5).

Each teacher is on the list with their trainings, languages, region, home centre, any
extra centres they are happy to support, email, and Telegram.

> **Your comments**
>
> ______________________________________________________________________________

### 4.1 · Add the program

**Who:** Admin, or anyone the admin has allowed to add programs.

Pick the program type, centre, dates and language. The venue can wait.

**Add one at a time, or many at once.** For programs that repeat at many centres, a
**bulk scheduling** screen lets you pick one program (say "Monthly Satsang"), tick every
centre, and add them all in one go. You can also add a program straight from the
**Centre** view of the Plan tab, by tapping **+** in a month.

```
┌─ Bulk schedule ─────────────────────────────────────────┐
│ Program type:  [ Monthly Satsang        ▾ ]             │
│ Dates:         [ 3rd Sunday, every month ▾ ]  Apr–Sep   │
│                                                          │
│ Centres:   ☑ Noida   ☑ Gurugram   ☐ Lucknow   ☑ Dwarka  │
│            ☐ Kanpur  ☑ Faridabad  ☐ Varanasi  [All]     │
│                                                          │
│ Preview:  4 centres × 6 months = 24 programs             │
│                              [ Check list ]  [ Add all ] │
└──────────────────────────────────────────────────────────┘
```

You see the full list before it is saved. It warns you if a date clashes with a program
already at that centre.

**The system then, on its own:**

- makes an entry for each day of the program, with the default session timings;
- copies the seats from the program type;
- for an IE or IEO program, adds its support jobs (see Section 5);
- sets the deadlines;
- sets the status — **Venue confirmed** if a venue was given, **Planned** if not;
- if there is no venue, starts reminding the CR (see 4.2).

> **Your comments**
>
> ______________________________________________________________________________
>
> ______________________________________________________________________________

### 4.2 · Centre rep adds the venue and local details

**Who:** the centre representative, in their own login.

A program with no venue is the CR's **top job**. The system reminds the CR by **email and
Telegram** — every 7 days, and every 2 days once the venue deadline is under 2 weeks away.

**What the CR can add or change** (their own centre only):

| # | Detail | Can |
|---|---|---|
| 1 | Program language | Change |
| 2 | Start date and end date | Change |
| 3 | Venue address | Add |
| 4 | Venue Google Maps link | Add |
| 5 | Hall capacity | Add |
| 6 | Date of the enrolment meeting with volunteers | Add |
| 7 | Program coordinator 1 — name and phone number | Add |
| 8 | Program coordinator 2 — name and phone number | Add |
| 9 | Support email (the centre's email) | Add |
| 10 | Session timings (mostly Hatha Yoga, where times change) | Change — only if the admin allows it for that program type |

The CR sees only people who have **said yes**. Drafts, invites still waiting, and
refusals stay with the staffing team.

**The system then, on its own:**

- once the venue is added, sets the status to **Venue confirmed**;
- if the CR changes the dates after teachers have said yes, tells the staffing
  coordinator and asks each teacher to confirm the new dates. A teacher who can't make
  them is taken off, and their seat opens up again;
- warns the stage owner 7 days before any deadline, then once a week while it is late.

> **Your comments**
>
> ______________________________________________________________________________
>
> ______________________________________________________________________________

### 4.3 · The team places people in seats

**Who:** the staffing coordinator (or admin), on the **Plan** tab or the **Today** tab.

**The Plan tab has three views:**

| View | What it shows |
|---|---|
| **Centre** | Twelve months, one row per centre. Each program is a tag with its date and how many seats are filled. Tap one to fill its seats. Tap **+** to add a program. |
| **Program** | One month, one program type (say, Monthly Satsang in March). One row per program, each seat a circle: empty, draft, waiting, confirmed, or short. Tabs for **WhatsApp groups** and **Step 7** too. |
| **Teacher** | Twelve months, one row per person. Each box is how many programs they have that month. Good for spotting who is doing too much or too little. |

All three move three months at a time, and can be filtered by region.

**Placing someone.** Tap an empty seat. The system lists who could take it, best first,
with a short reason for each (free that day, home centre, behind their target…). Tap a
name to place them. **This is always a draft — nobody is told yet.**

- **Suggest a draft** fills every empty required seat in the month with the top name.
  The coordinator then changes what they like.
- Seats can be **added or removed**: an extra Supporting seat, or an **Observing** seat
  (a newly trained Ishanga, to learn) or a **Monitoring** seat (an experienced one, to
  watch a newly trained one). Extra seats are never required.

**Who can take a seat:**

| Rule | Hard or soft |
|---|---|
| Inactive | Hard. Never shown |
| Missing the training the seat needs (so an SPS Ishanga never conducts a satsang) | Hard |
| Newly trained, on a Conducting or Monitoring seat | Hard |
| Doesn't speak the program's language | Hard |
| Serves another region | Hard |
| Already on another in-person program those days | Hard |
| Marked the day away | **Soft.** Shown lower, marked "away that day". Can still be placed, but the coordinator must give a reason |
| Not their home centre or one of their extra centres | Soft. Shown lower, never hidden |

**Newly trained** means: got their highest training within the last year, has never
conducted or supported, and the nurturing coordinator hasn't marked them experienced.
Training dates aren't in the system yet, so for now **nobody counts as newly trained**.
Nobody is blocked by missing data.

**The order people are shown in:** not already on something those days → not away →
not already asked for this program → free by their own calendar → furthest behind their
yearly target → fewest programs this year → home centre, then extra centres, then the
rest.

**How the system knows who is free:**

| Teacher | How it knows |
|---|---|
| Everyone | The programs they are already on |
| **Full-time** | Days they **can't** do — they mark these in their login |
| **Part-time** | Days they **can** do — they mark these in their login |

Marking dates is easy: tap the days on a calendar. Teachers can also tell the Telegram
bot they are away. A part-time teacher who hasn't marked any dates is still shown, lower
down, with the note **"no dates given"**.

> **Your comments**
>
> ______________________________________________________________________________
>
> ______________________________________________________________________________

### 4.4 · Send the invite, and the answer comes back

**Who:** the staffing coordinator presses **Send invite**. Then the teacher answers.

Drafts can be sent one at a time, a few ticked together, a whole program at once, or a
whole month after a preview (**Review and send**). Several people can be drafted while
the coordinator decides; only the ones they are sure of are sent.

```mermaid
flowchart TD
    A["Coordinator places<br/>someone (draft)"] --> B["Send invite"]
    B --> C["Invite on<br/>Telegram + email"]
    C --> D{"Teacher answers?"}
    D -->|Accept| E["Confirmed ✓"]
    D -->|"Can't make it<br/>(with a reason)"| F["Staffing coordinator<br/>+ admin told"]
    D -->|"No reply: reminders day 3, 6<br/>staffing told day 5"| G["Runs out day 7"]
    G --> F
    F --> H["Coordinator places<br/>someone else"]
    H --> B
    E -->|"Pulls out<br/>(with a reason)"| I{"Within<br/>7 days?"}
    I -->|Yes| J["Emergency on<br/>the Today list"]
    I -->|No| F
    E --> K{"All required<br/>seats filled?"}
    K -->|Yes| L["Status → Staffed"]
```

- One invite per seat at a time.
- It goes on **both** Telegram and email, with **Accept** and **Decline** buttons.
- Saying no needs a **reason**. The staffing coordinator sees it.
- No answer? A reminder on day 3 and day 6. On day 5 the staffing coordinator is told.
  On day 7 the invite runs out.
- The reply deadline is never later than 2 days before the program.
- Someone who said yes can still **pull out**, with a reason — from their page or from
  Telegram. Within 7 days of the program, that is an **emergency**.
- The system suggests the next name, but **a person always picks** who is asked next.
- If a teacher answers by phone, the coordinator can enter it.
- A draft can be taken off at any time. Nobody was told, so nobody needs to be told.

**The Today list** is the staffing coordinator's to-do list, in this order:

1. **Emergencies** — someone pulled out within a week. Each shows the best replacements,
   or **Keep** if the person can come after all.
2. **Short** — invites sent, program within 30 days, and a required seat nobody has
   been asked for.
3. **No reply** — oldest first. A phone call may help.
4. **Seats without a teacher** — everything else still empty, soonest first.

> **Your comments**
>
> ______________________________________________________________________________
>
> ______________________________________________________________________________

### 4.5 · Weblist it and record it in ASAAN

**Who:** a person, by hand. The system does not connect to the website.

- The Foundation lists the program on its website. That gives a public link (isha.co).
- A person fills in the **date it was weblisted** and pastes the **public link**.
- A person marks whether it is **scheduled in ASAAN**.

**The system then, on its own:** sets the status to **Weblisted**, and sends the teachers
and coordinators the public link.

> **Your comments**
>
> ______________________________________________________________________________

### 4.6 · Send the program brief (final check)

**Who:** a coordinator presses **Circulate the brief**. It can also be set to go out on
its own a set number of days before the program (off for now).

Everyone involved gets the same card: dates, centre, hall, address, map link, and each
person's role and phone number. Each person presses **Confirm**, or reports a problem.
Every copy updates when anyone answers, so all of them see who has confirmed.

If the venue or a teacher changes later, the coordinator presses Circulate again.
Everyone's card updates. Nobody gets a second message.

> **Your comments**
>
> ______________________________________________________________________________

### 4.7 · Reminders before the program

**The system, on its own,** reminds the teachers, program coordinators and centre
coordinators **28, 14, 7, 3 and 1 days** before the first day. The admin can change
these days, or switch the reminders off.

Teachers can also ask the Telegram bot for their coming programs at any time.

> **Your comments**
>
> ______________________________________________________________________________

### 4.8 · Run the program and record numbers

**Who:** the teacher or the program coordinator.

- Enter a headcount for each day. Just a number, no names.
- Enter the registration numbers the Foundation sends: registered, confirmed, dropped
  out, no-show, attended.
- If a teacher didn't turn up, staff can mark **Did not attend**. That program then
  doesn't count towards their target.

**The system then, on its own:** after the last day, sets the status to **Completed**
(if it was weblisted).

> **Your comments**
>
> ______________________________________________________________________________
>
> ______________________________________________________________________________

### 4.9 · Feedback after the program *(new)*

**Who:** every **Conducting** and **Supporting** Ishanga on the program.

- The day after the program, each gets a link to a short form, on Telegram and email.
  It works well on a phone. They can change their answers later.
- **Monthly Satsang** uses the full Satsang form. Some programs use one box: "Share your
  experience". Some have no form. The admin sets this per program type.
- No answer? Reminders on day 1, 3 and 7. On day 8 the nurturing coordinator is told.
- The **Feedback** tab shows each program, each question once, and every Ishanga's
  answer under it. Problems show **in red** on their own: setup not finished on time, an
  AV problem, a question that needs follow-up, corrections not given.
- The nurturing coordinator can mark each one **reviewed**, with what was done, or flag
  it for leadership. The staffing team can read it, but not mark it.

> **Your comments**
>
> ______________________________________________________________________________
>
> ______________________________________________________________________________

### 4.10 · Monthly schedule and reports *(new)*

- **Monthly schedule.** From the Programs tab, a coordinator sends each centre's reps one
  message: that month's programs at their centre, with everyone confirmed.
- **Reports.** By year, quarter or month: a summary, a table by centre, and a table by
  Ishanga.

> **Your comments**
>
> ______________________________________________________________________________

---

## 5. Part-time Ishangas *(new)*

### 5.1 · Targets

- Each **part-time Ishanga** is expected to do **6 programs in person** a year (April to
  March) and **1 online activity a month**. Each region can change these numbers.
  Everyone in a region has the same target. There are no personal targets.
- Progress counts what's **done and what's coming** (said yes), in any role.
- Each Ishanga sees **"Your year"** on their own page: a bar for in person, and 12 boxes
  for the online months.
- Whoever is **furthest behind** is suggested first when placing (4.3).
- Full-time teachers and Hatha Yoga teachers have no targets.

### 5.2 · The Nurturing tab

The nurturing coordinator's home. It shows a few numbers at the top — programs in the
next 30 days fully confirmed, active part-time Ishangas, and how many have marked their
days for the next six weeks — then lists of who to reach out to:

- **Behind** their target
- **Quiet** — nothing in 90 days or more
- **Newly trained**
- **Pulled out recently**

On any Ishanga, the coordinator can add a note after a call, set them active or
inactive, or mark them experienced. They can tick several Ishangas and send them a
message, for example "Thank you for the year".

### 5.3 · Support jobs on IE programs

Some online work belongs to an IE program. These are **jobs on the program**, not
programs of their own.

| Program | Job |
|---|---|
| Every **IE** | A **40-day WhatsApp group**, starting when the program ends |
| **IEO** also gets | A **Pre-Step 7 webinar**, a **Pre-Step 7 WhatsApp group**, and **Step 7 proctoring** on the live Step 7 day |

- SPS and Satsang Ishangas are placed on these jobs exactly like a seat on a satsang:
  draft, send, accept.
- A WhatsApp group needs **1 Ishanga per 30 participants**, at least 1.
- The IE program's Conducting teacher is shown as a group member on their own. No invite
  is sent to them.
- These jobs count towards the **online** target. They never clash with in-person
  programs.

### 5.4 · Sadhana Support open call — switched off

The September draft had Sadhana Support dates offered to SPS and Satsang Ishangas, with
the first to pick getting the date. **This is switched off.** The team now places
Ishangas on these programs like any other, and each Ishanga accepts or declines.
Ishangas still mark their free days and days away, so the team can see who is free.

> **Your comments**
>
> ______________________________________________________________________________
>
> ______________________________________________________________________________

---

## 6. Things that can happen at any time

| What happens | What the system does |
|---|---|
| **A program is cancelled** | Everyone on it is freed at once, so they show as free for other programs. Programs are cancelled, not deleted, so there is a record. Only the admin can delete, for true mistakes like a duplicate. |
| **The dates change** | Deadlines move to match. New days are added; days no longer needed are removed by the admin. Teachers who had said yes are asked to confirm the new dates. |
| **A teacher pulls out** | They give a reason. Their seat opens up, and the staffing coordinator is told. Within 7 days of the program, it is an **emergency** on the Today list. |
| **A coordinator takes someone off** | They give a reason. It is kept on the seat's history. |
| **Someone is placed on a day they marked away** | Allowed, but the coordinator must give a reason. |
| **The venue or a teacher changes after the brief went out** | Circulate again. Everyone's card updates. No second message. |

> **Your comments**
>
> ______________________________________________________________________________
>
> ______________________________________________________________________________

---

## 7. What the admin can adjust

Each region can have its own value for most of these. If a region has none, the main
value is used.

| Setting | Starting value |
|---|---|
| Reminder to the CR when the venue is missing | Every 7 days; every 2 days once the venue deadline is under 2 weeks away |
| Deadline warning to stage owners | 7 days before, then weekly while late |
| Invite reminders | Day 3 and day 6 |
| Staffing told when there is no reply | After 5 days |
| Invite runs out after | 7 days |
| Latest reply deadline | 2 days before the program |
| Pulling out counts as an emergency | Within 7 days of the program |
| Reminders before the program | 28, 14, 7, 3, 1 days before · on |
| Program brief sent on its own | Off |
| Yearly in-person target | 6, April to March |
| Monthly online target | 1 |
| Observing and Monitoring count towards targets | Yes |
| Feedback reminders | Day 1, 3 and 7; nurturing coordinator told on day 8 |
| Seats, per program type | Set per type |
| Session timings, per program type and day | Set per type |
| Can the CR change session timings | Set per type |
| Feedback form, per program type | Set per type |
| Logins, and what each person can see and do | — |
| Wording of every message | See section 8 |

> **Your comments**
>
> ______________________________________________________________________________

---

## 8. Message wording

Every message the system sends has a **template** the admin can edit: invitations,
reminders, the brief, the weblisted notice, the venue reminder, the "teacher said no"
email, the no-reply and emergency alerts, the feedback request, and the monthly schedule.
There are also templates for messages sent **by hand**, such as "Thank you for the year".

- The admin writes the warm parts: the greeting, the tone, the closing.
- The system fills in the details: name, program, dates, venue, link, region and so on.
- Email and Telegram can each have their own version. Telegram can use emojis; email can
  be longer.
- Whether someone is called **"Ishanga"** or **"teacher"** comes from that person's own
  trainings, and is filled in by the system.

*Example — a Telegram invitation:*

```
🙏 Namaskaram {name},

You are invited as {Ishanga or teacher} for {program}
📍 {centre} · {venue}
📅 {start date} – {end date}

Please reply by {deadline}.
```

> **Your comments**
>
> ______________________________________________________________________________
>
> ______________________________________________________________________________

---

## 9. What we need from the region

For the system to work well, we need a few things filled in. A spreadsheet for this,
**"Data to fill - Nov 2026"**, has already been shared. Your help here would make a big
difference.

| What | Why it matters |
|---|---|
| Seats for each program type | Without them, a new program has no seats to fill |
| Default language for each program type | So new programs start with the right language |
| Stage owners for each step | So the right person gets the deadline alerts |
| Default session timings for each program type | So new programs start with the right times |
| Which feedback form each program type uses | So the right Ishangas get the right form |
| Venues and their map links | So CRs can pick a venue instead of typing it each time |
| Emails for teachers who don't have one yet | So they can get invites and reminders |
| Training dates for part-time Ishangas | So the system knows who is newly trained |
| What the 15 part-time teachers with no training on record have done | So they can be placed in the right seats |
| Extra centres each Ishanga is happy to support | So they are suggested there too |
| The region's targets, if not 6 a year and 1 a month | So "behind" means the right thing |
| IEO timings: when the Pre-Step 7 group starts and how long it runs, and when the webinar is | So those jobs get the right dates |
| Past programs that were never closed: did each one run? | So the "needs closing" list is cleared |
| Who the admins are, and each region's staffing coordinator, nurturing coordinator and centres | So each region can start |

> **Your comments**
>
> ______________________________________________________________________________
>
> ______________________________________________________________________________

---

## Anything else?

Anything not covered above — something we missed, a worry, or an idea.

> ______________________________________________________________________________
>
> ______________________________________________________________________________
>
> ______________________________________________________________________________
>
> ______________________________________________________________________________
