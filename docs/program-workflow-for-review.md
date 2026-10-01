# Program workflow — for your review

**For:** Regional Coordinator, Delhi-UP
**Draft of:** 30 September 2026

This paper shows how a program will move through the new system — from the day it is
added to the day it is done. It covers who does each step, and what the system does
on its own.

**How to review.** Please read each section and write your thoughts in the
**Your comments** box under it. Anything is useful: something missing, something that
won't work on the ground, a better way, or a question. Each section is numbered, so you
can also point to one, for example "on 4.3 …".

| Reviewed by | Date |
|---|---|
| &nbsp; | &nbsp; |

---

## The journey at a glance

```mermaid
flowchart LR
    S0["0 · Set up<br/>program types"] --> S1["1 · Add program<br/>(one or in bulk)"]
    S1 --> S2["2 · Centre rep<br/>adds venue + details"]
    S1 --> S3["3 · Staffing coordinator<br/>picks a teacher"]
    S3 --> S4["4 · Invite goes out<br/>on its own"]
    S4 -->|declined or<br/>no reply| S3
    S2 --> S5["5 · Weblist +<br/>ASAAN"]
    S4 --> S5
    S5 --> S6["6 · Program brief<br/>(final check)"]
    S6 --> S7["7 · Reminders"]
    S7 --> S8["8 · Run it +<br/>record numbers"]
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
| **Admin** | Everything. Makes logins for others. Sets all defaults, timings, reminders and message wording. | All centres, all programs |
| **Staffing coordinator** | Picks teachers and follows up on invites. Gets an email when a teacher says no. | The programs they are given |
| **Centre representative (CR)** | Adds the venue and local details for their own centre (list in 4.2). | Their own centre only |
| **Teacher** | Marks the dates they are away or free. Sees their past and coming programs, and who else is on them. | Only their own programs |

**Made-to-fit logins.** The admin can also make a login for one person's job. For each
login, the admin ticks:

- **What they can do:** add, view, edit, delete.
- **Which program types:** one, a few, or all.
- **Which centres:** one, a few, or all.

*Example — "Support program scheduler":* can add Sadhana Support programs and do
everything for them (staffing, reminders, emails). Cannot touch any other program.

> **Your comments**
>
> ______________________________________________________________________________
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
| **Staffed** | Every teacher spot has a teacher who said yes |
| **Weblisted** | Someone fills in the weblisted date |
| **Completed** | It was weblisted **and** its last day has passed |
| **Cancelled** | A person cancels it. It can be cancelled at any step before Completed |

- **Venue and teachers can come in either order.** So each program shows two ticks —
  **Venue ✓** and **Teachers ✓** — and neither hides the other.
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
own, as those things happen.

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

- **Teacher spots** — how many teachers, their role (conducting or supporting), and the
  training each one needs. Every new program copies these, so no one adds them by hand.
- **Default language.**
- **Stage owners** — who gets the deadline alerts for each step.
- **Default session timings for each day** — filled in when a program is added.
- **Can the CR change the session timings?** — a yes or no, for each program type.

Each teacher is on the list with their trainings, languages, email, and Telegram.

> **Your comments**
>
> ______________________________________________________________________________

### 4.1 · Add the program

**Who:** Admin, or anyone the admin has allowed to add programs.

Pick the program type, centre, dates and language. The venue can wait.

**Add one at a time, or many at once.** For programs that repeat at many centres, a
**bulk scheduling** screen lets you pick one program (say "Monthly Satsang"), tick every
centre, and add them all in one go.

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
- copies the teacher spots from the program type;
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
Telegram** — at least once a week, and more often as the program gets close.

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

**The system then, on its own:**

- once the venue is added, sets the status to **Venue confirmed**;
- if the CR changes the dates after teachers have said yes, tells the staffing
  coordinator and asks each teacher to confirm the new dates. A teacher who can't make
  them is taken off, and their spot opens up again;
- warns the stage owner 7 days before any deadline, then once a week while it is late.

> **Your comments**
>
> ______________________________________________________________________________
>
> ______________________________________________________________________________

### 4.3 · Staffing coordinator picks a teacher

**Who:** the staffing coordinator (or admin), on the Staffing screen.

For each empty spot, the system lists teachers who have the right training and language.
The best fits come first: free on those dates, not already asked, nearby, and not already
busy with many programs. Teachers far away are still shown, because teachers travel.

**How the system knows who is free:**

| Teacher | How it knows |
|---|---|
| Everyone | The programs they are already on |
| **Full-time** | Days they **can't** do — they mark these in their login |
| **Part-time** | Days they **can** do — they mark these in their login |

Marking dates is easy: a from–to range, single days, or many days at once. Changing or
removing them is just as easy. Teachers can also tell the Telegram bot they are away.

A part-time teacher who hasn't marked any dates is still shown, lower down, with the note
**"no dates given"**. Nobody is hidden just because their dates are missing.

> **Your comments**
>
> ______________________________________________________________________________
>
> ______________________________________________________________________________

### 4.4 · The invite goes out on its own

**Who:** the system. Putting a teacher into a spot **sends the invite** — there is no
separate step.

```mermaid
flowchart TD
    A["Coordinator puts a<br/>teacher in a spot"] --> B["Invite sent<br/>Telegram + email"]
    B --> C{"Teacher answers?"}
    C -->|Accept| D["Assigned ✓"]
    C -->|Decline| E["Email to staffing<br/>coordinator + admin"]
    C -->|"No reply:<br/>reminder day 3, day 6"| F["Expires day 7"]
    F --> E
    E --> G["System suggests<br/>the next name"]
    G --> H["Coordinator picks<br/>the next teacher"]
    H --> B
    D --> I{"All spots<br/>filled?"}
    I -->|Yes| J["Status → Staffed"]
```

- One invite per spot at a time.
- It goes on **both** Telegram and email, with **Accept** and **Decline** buttons.
- No answer? A reminder on day 3 and day 6. On day 7 the invite runs out.
- The reply deadline is never later than 2 days before the program.
- If a teacher says no, or the invite runs out, the **staffing coordinator and admin get
  an email**. The system suggests the next name, but **a person always picks** who is
  asked next.
- If a teacher answers by phone, the coordinator can enter it.
- An invite sent by mistake can be taken back.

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
its own a set number of days before the program.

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

**The system then, on its own:** after the last day, sets the status to **Completed**
(if it was weblisted).

> **Your comments**
>
> ______________________________________________________________________________
>
> ______________________________________________________________________________

---

## 5. Sadhana Support — open call to Ishangas

Sadhana Support programs are staffed a different way. Instead of asking one teacher at a
time, the programs are offered to a group, and **the first to pick a date gets it.**

```mermaid
flowchart LR
    A["Sadhana Support<br/>programs scheduled"] --> B["Next 3 months sent to<br/>SPS + Satsang Ishangas"]
    B --> C["An Ishanga<br/>picks a date"]
    C --> D["Assigned ✓<br/>at once"]
    D --> E["Date locked<br/>for everyone else"]
    D --> F["Staffing coordinator<br/>+ admin told"]
```

- The list of the next 3 months goes to **SPS and Satsang Ishangas**. It goes out when
  programs are added in bulk, then a fresh list on the 1st of each month.
- The first Ishanga to pick a date gets it. The date then shows as **"Taken"** to
  everyone else.
- If a program needs more than one teacher, the date stays open until every spot is
  filled.
- The staffing coordinator and admin are told who took which date. The coordinator can
  still take someone off; the date then opens up again.

> **Your comments**
>
> ______________________________________________________________________________
>
> ______________________________________________________________________________

---

## 6. Things that can happen at any time

| What happens | What the system does |
|---|---|
| **A program is cancelled** | Teachers on it are freed at once, so they show as free for other programs. Programs are cancelled, not deleted, so there is a record. Only the admin can delete, for true mistakes like a duplicate. |
| **The dates change** | Deadlines move to match. New days are added; days no longer needed are removed by the admin. Teachers who had said yes are asked to confirm the new dates. |
| **A teacher drops out** | They are marked as withdrawn. Their spot opens up, and the coordinator picks someone new (4.3). |
| **The venue or a teacher changes after the brief went out** | Circulate again. Everyone's card updates. No second message. |

> **Your comments**
>
> ______________________________________________________________________________
>
> ______________________________________________________________________________

---

## 7. What the admin can adjust

| Setting | Starting value |
|---|---|
| Reminder to the CR when the venue is missing | Weekly, more often near the date |
| Deadline warning to stage owners | 7 days before, then weekly while late |
| Invite reminders | Day 3 and day 6 |
| Invite runs out after | 7 days |
| Latest reply deadline | 2 days before the program |
| Reminders before the program | 28, 14, 7, 3, 1 days before · on |
| Program brief sent on its own | Off |
| Teacher spots, per program type | Set per type |
| Session timings, per program type and day | Set per type |
| Can the CR change session timings | Set per type |
| Logins, and what each person can see and do | — |
| Wording of every message | See section 8 |

> **Your comments**
>
> ______________________________________________________________________________

---

## 8. Message wording

Every message the system sends has a **template** the admin can edit: invitations,
reminders, the brief, the weblisted notice, the venue reminder, and the "teacher said no"
email.

- The admin writes the warm parts: the greeting, the tone, the closing.
- The system fills in the details: name, program, dates, venue, link and so on.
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

For the system to work well from day one, we need a few things filled in. Your help here
would make a big difference.

| What | Why it matters |
|---|---|
| Teacher spots for each program type | Without them, a new program has no spots to fill |
| Default language for each program type | So new programs start with the right language |
| Stage owners for each step | So the right person gets the deadline alerts |
| Default session timings for each program type | So new programs start with the right times |
| Venues and their map links | So CRs can pick a venue instead of typing it each time |
| Emails for 14 teachers who don't have one yet | So they can get invites and reminders |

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
