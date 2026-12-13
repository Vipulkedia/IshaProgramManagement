# Program workflow — from "added" to "done"

This is the full journey of one program. It joins two things:

- what the system **does today**, and
- the **changes you asked for** in your review (`to-do copy.md`).

Each part is tagged so you can tell them apart:

| Tag | Means |
|---|---|
| ✅ **Today** | Built and working now |
| 🆕 **New** | You asked for it in your review. Not built yet |
| ✔️ **Decided** | You have made the choice |

---

## At a glance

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

---

## 1. Who uses the system

There are four fixed roles. On top of these, the admin can make custom logins. 🆕

| Role | What they can do | Sees |
|---|---|---|
| **Admin** | Everything. Makes logins for others. Sets all defaults, timings, reminders and message templates. | All centres, all programs |
| **Staffing coordinator** 🆕 | Picks teachers, sends invites, follows up. Gets an email when a teacher says no. | All programs they are given |
| **Centre representative (CR)** 🆕 | Adds venue and local details for **their own centre only**. See the list in step 2. | Their own centre only |
| **Teacher** 🆕 | Marks the dates they are away or free. Sees their past and coming programs, with who else is on them. | Only their own programs |

### Custom logins 🆕

The admin can build a login to fit a person. For each login, the admin ticks:

- **What they can do:** add, view, edit, delete.
- **Which program types:** one, a few, or all.
- **Which centres:** one, a few, or all.

**Example — "Support program scheduler":** can add Sadhana Support programs and do
everything for them (staffing, reminders, emails). Cannot touch any other program.

> **Old names.** The old flow used "data steward" and "regional coordinator". Both now
> fold into **Admin**, or into a custom login the admin makes for them.

---

## 2. Program status — now automatic 🆕

**Old rule (today ✅):** a person always changes the status by hand.
**New rule 🆕:** the system changes it on its own, based on facts it can see.
A person can still set it by hand if something is wrong.

```mermaid
flowchart LR
    P[Planned] --> V[Venue confirmed]
    P --> T[Staffed]
    V --> B["Venue confirmed<br/>+ Staffed"]
    T --> B
    B --> W[Weblisted]
    W --> C[Completed]
    P -.-> X[Cancelled]
    V -.-> X
    T -.-> X
    W -.-> X
```

| Status | Set when… | By |
|---|---|---|
| **Planned** | The program is added with no venue | System |
| **Venue confirmed** | A venue is added (at the start, or later) | System |
| **Staffed** | Every teacher slot has a teacher who said yes | System |
| **Weblisted** | Someone fills in the weblisted date | System |
| **Completed** | It was weblisted **and** its last day has passed | System |
| **Cancelled** | Someone cancels it | Person only |

**Venue and staffing can happen in either order.** So the program page will show two
separate ticks: **Venue ✓** and **Teachers ✓**. The status shows the furthest step
reached. Neither tick hides the other.

✔️ **Decided:** if the last day passes but the program was **never weblisted**, it is
**not** marked Completed. It shows on the "What's due" board as "Past — needs closing"
so a person looks at it.

---

## 3. Deadlines

Deadlines count back from the program's first day.

| Milestone | Long programs<br/>(IE, HY, Advanced, Training) | Short programs<br/>(Satsang, Sadhana Support, Devi, Nurturing, Outreach, Events) |
|---|---|---|
| Dates fixed with centres | 52 weeks before | 12 weeks before |
| Venue confirmed | 10 weeks before | **4** weeks before 🆕 |
| Teachers invited | 9 weeks before | **3** weeks before 🆕 |
| Teachers confirmed (all said yes) | 8 weeks before | 3 weeks before |
| Weblisted | 8 weeks before | 3 weeks before |

**What changed 🆕**

- For short programs, you swapped two dates: venue is now 4 weeks, teachers 3 weeks.
- "Invitations sent" is no longer a separate job. **Picking a teacher sends the invite.**
  So the old "Teachers chosen" becomes **Teachers invited**, and the old
  "Invitations sent" becomes **Teachers confirmed**. The system ticks both on its own.

✔️ **Decided:** use the new names, **Teachers invited** and **Teachers confirmed**. They
keep your dates and give each line a clear meaning.

The region still watches programs in groups by time left: more than 12 weeks, 10–12,
8–10, 6–8, 5–6, and under 5 weeks. ✅

---

## 4. Step by step

### Step 0 · Set up each program type (once)

**Who:** Admin.

Each program type (IEW, Surya Kriya, Monthly Satsang…) needs:

| Setting | Status |
|---|---|
| **Default teacher slots** — how many, their role, the training each needs | ✅ Today. 🆕 Must be set in admin so no one adds slots by hand |
| Default language | ✅ |
| Which training it needs (some still say "To Be Reviewed") | ✅ |
| Stage owners — who gets the deadline alerts | ✅ |
| **Default session timings for each day** — filled in when a program is added | 🆕 |
| **Can the CR change session timings?** — a yes/no switch per program type | 🆕 |

Teachers also need to be on the roster, with trainings, languages, email, and (once)
their Telegram linked. ✅

Without slots and stage owners, a new program has nothing to fill and nobody gets alerts.

---

### Step 1 · Add the program

**Who:** Admin, or anyone the admin has given "add" rights to.

Pick the program type, centre, dates and language. The venue can wait.

**Two ways to add 🆕**

1. **One at a time** ✅ — as today.
2. **Bulk scheduling** 🆕 — pick one program (say "Monthly Satsang"), then tick every
   centre it should run at. One save adds them all.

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

The preview lets you check the list before it is saved. It also warns you if any of
those dates clash with a program already at that centre.

**The system then does this on its own:**

- Makes one day entry per day of the program. ✅
- Copies the teacher slots from the program type. ✅
- Fills in the session timings from the program type. 🆕
- Makes the milestones, each with its due date. ✅
- If a venue was picked, sets status to **Venue confirmed**. If not, **Planned**. 🆕
- If no venue, starts reminding the CR at once (see step 2). 🆕

---

### Step 2 · Centre rep adds the venue and local details

**Who:** the centre representative, in their own login. 🆕

A program with no venue is the CR's **top job**.

**What the CR can add or change** (their centre only):

| # | Detail | Can |
|---|---|---|
| 1 | Program language | Edit |
| 2 | Start date and end date | Edit |
| 3 | Venue address | Add |
| 4 | Venue Google Maps link | Add |
| 5 | Hall capacity | Add |
| 6 | Date of the enrolment meeting with volunteers | Add |
| 7 | Program coordinator 1 — name and contact number | Add |
| 8 | Program coordinator 2 — name and contact number | Add |
| 9 | Support email (the centre's email) | Add |
| 10 | Session timings (mostly Hatha Yoga, where times change) | Edit, only if the admin allows it for that program type |

**The system on its own:**

- Reminds the CR by **Email and Telegram** that the venue is missing. 🆕
  At least once a week. More often as the program gets close. The admin sets how often.
- When the venue is added, the status moves to **Venue confirmed** and the milestone
  is ticked. 🆕
- Warns the stage owner 7 days before any milestone is due, then weekly while late. ✅

✔️ **Decided:** the CR can change the dates even after teachers have said yes. The
system then tells the staffing coordinator and asks each teacher to confirm the new
dates. Anyone who can't, frees their slot.

✔️ **Decided:** items 7 and 8 take the coordinator's **name** as well as the number, so
the brief and reminders can greet them by name.

---

### Step 3 · Staffing coordinator picks a teacher

**Who:** the staffing coordinator 🆕 (or admin), on the Staffing screen.

For each empty slot, the system lists teachers with the right training and language. ✅
Best fits come first: free on those dates, not already asked, nearby, not too busy.
Far-away people are still shown, because teachers travel. ✅

**How the system knows who is free:**

| Teacher | How they tell us | Status |
|---|---|---|
| Everyone | Programs they are already on | ✅ |
| Everyone | `/away` on the Telegram bot | ✅ |
| **Everyone** (part time and full time) | Marks **days away** on **My calendar**, with a reason (Silence, EoE, Training, Others) and a comment | ✅ 13 Dec 2026 |
| **Everyone** | Says **"I can't do this one"** on any program on **My calendar**, with a reason | ✅ 13 Dec 2026 |

**Date picking must be easy** 🆕 — a from–to range, single days, or many days at once.
And just as easy to change or remove later.

✔️ **Decided (13 Dec 2026):** everyone marks days **away**, part time too. A teacher who
has marked nothing is treated as free. Every teacher lands on **My calendar**: the next
three months with India holidays, Isha lunar days, IYC events and the programs they
could take (part time: their own area; full time: the whole region). Programs they
are on are coloured in. Pulling out of one asks them to tick "Yes, I want to pull out".

---

### Step 4 · The invite goes out on its own

**Who:** the system. 🆕 Filling a slot **is** the invite. No separate button.

```mermaid
flowchart TD
    A["Coordinator fills slot<br/>with a teacher"] --> B["Invite sent<br/>Telegram + Email"]
    B --> C{"Teacher answers?"}
    C -->|Accept| D["Assigned ✓<br/>Slot filled"]
    C -->|Decline| E["Email to staffing<br/>coordinator + admin"]
    C -->|"No reply:<br/>nudge day 3, day 6"| F["Expires day 7"]
    F --> E
    E --> G["System suggests<br/>next name"]
    G --> H["Coordinator picks<br/>next teacher"]
    H --> B
    D --> I{"All slots<br/>filled?"}
    I -->|Yes| J["Status → Staffed<br/>Milestones ticked"]
```

- One invite per slot at a time. ✅
- Sent on **both** Telegram **and** Email, with Accept / Decline buttons. 🆕
  (Today it goes on Telegram, or Email only if the teacher has no Telegram.)
- Nudges on day 3 and day 6; expires on day 7. ✅ Admin can change these. 🆕
- The deadline is never later than 2 days before the program. ✅ Admin can change it. 🆕
- On a decline or expiry, the **staffing coordinator and admin get an email**. 🆕
- The system suggests the next name, but **a person picks** the next teacher. ✅
  It never invites anyone by itself.
- Phone answers can be typed in by the coordinator. ✅
- An invite sent by mistake can be taken back. ✅
- When every slot is filled: status → **Staffed**, milestones ticked. 🆕

---

### Step 5 · Weblist it and record it in ASAAN

**Who:** a person, by hand. The system does not talk to the website. ✅

- The Foundation lists the program on its site. That gives a public link (isha.co).
- A person fills in the **weblisted date** and pastes the **public link**.
- A person marks whether it is **Scheduled in ASAAN**.

**The system on its own:**

- Status → **Weblisted**. 🆕
- Tells the teachers and coordinators, with the public link. ✅

---

### Step 6 · Send the program brief (final check)

**Who:** a coordinator presses **Circulate the brief**. ✅ Or it goes out on its own a
set number of days before, if that is switched on (off for now). ✅

Everyone involved gets the same card: dates, centre, hall, address, map link, and every
person's role and phone number. Each person presses **Confirm** or reports a problem.
Every copy updates when anyone answers. ✅

The wording of the brief will use a message template the admin controls. 🆕

---

### Step 7 · Reminders before the program

**The system on its own** reminds teachers, program coordinators and centre coordinators
28, 14, 7, 3 and 1 days before the first day. ✅

- Admin can change these days. 🆕 *(The days can already be changed in the settings
  table, but it needs a friendly screen.)*
- Admin can switch these reminders **on or off**. 🆕

Teachers can send `/schedule` to the Telegram bot to see what's coming. ✅

---

### Step 8 · Run the program and record numbers

**Who:** the teacher or program coordinator. ✅

- Enter a headcount for each day. Just a number, no names.
- Enter the registration numbers the Foundation sends (registered, confirmed, dropped
  out, no-show, attended).

**Status:** → **Completed** on its own after the last day, if it was weblisted. 🆕

---

## 5. Side branch — Sadhana Support open call 🆕

> **Replaced in November 2026.** The open call was switched off when the part-time
> Ishanga design was built in: the team now places Ishangas, as drafts sent a month at a
> time, and each Ishanga accepts or declines. See
> [part-time-ishanga/12-integration-plan.md](part-time-ishanga/12-integration-plan.md),
> Stage B. What follows is kept as the record of the October decision.

**Your idea:** as soon as Sadhana Support programs are scheduled, send the next
**3 months** of them to **SPS and Satsang Ishangas**. They pick the ones they can do.

This is a different way to staff. Instead of the coordinator asking one person at a
time, Ishangas pick for themselves. **First to pick, gets it.**

```mermaid
flowchart LR
    A["Sadhana Support<br/>programs scheduled"] --> B["3-month list sent to<br/>SPS + Satsang Ishangas"]
    B --> C["An Ishanga picks<br/>a date"]
    C --> D["Assigned ✓<br/>at once"]
    D --> E["That date is locked<br/>for everyone else"]
    D --> F["Staffing coordinator<br/>+ admin told"]
```

✔️ **Decided:** the **first** Ishanga to pick a date gets it. That date is then blocked,
so no one else can pick it.

- Everyone else's list updates, so the taken date shows as "Taken".
- The staffing coordinator and admin are told who took which date.
- If a program needs **more than one** teacher, the date stays open until every spot is
  taken. Then it locks.
- The coordinator can still take someone off, if needed. The date then opens up again.
- This is the one place where a teacher is assigned without a coordinator choosing.
  That is fine here, because the teacher chose it.

✔️ **Decided:** the list goes out once when programs are added in bulk, then a fresh
list on the 1st of each month.

---

## 5a. Part-time Ishangas — how it works now ✅ (November 2026)

Built from the part-time Ishanga design, in six stages (A–F) —
see [part-time-ishanga/12-integration-plan.md](part-time-ishanga/12-integration-plan.md).

```mermaid
flowchart LR
    A["Team places Ishangas<br/>(Plan or Today)"] --> B{"More than<br/>2 weeks out?"}
    B -->|Yes| C["Draft —<br/>nobody told"]
    C --> D["Send"]
    B -->|No| D
    D --> E{"Ishanga answers"}
    E -->|Accept| F["Confirmed ✓"]
    E -->|"Can't make it<br/>(reason)"| G["Staffing told,<br/>asks someone else"]
    E -->|"No reply<br/>5 days"| H["Staffing told"]
    F -->|"Pulls out<br/>(reason)"| G
    F --> I["Program runs"]
    I --> J["Feedback<br/>days 1, 3, 7"]
    J --> K["Nurturing coordinator<br/>reads + reviews"]
```

1. **Every region** runs on the system, each with its own staff, settings and time
   zone. Admin is the only all-region role.
2. **The team places Ishangas** by the numbers, the rules and their own judgement. A
   placement is always a **draft** nobody sees until the coordinator presses **Send
   invite** — one at a time, or the ones they tick. The Ishanga accepts, or says why they can't. Pulling out inside a week is an
   **emergency** on the staffing coordinator's **Today** list. Centre reps only ever see
   confirmed people.
3. **Targets:** each region expects so many programs in person a financial year,
   April to March (6), and online a
   month (1). Whoever is furthest behind is suggested first. The **Ishanga nurturing
   coordinator** has lists of who is behind, quiet, newly trained or pulled out lately.
4. **Feedback** after each program: a short form on the phone, reminders on days 1, 3
   and 7, and a reading room with automatic red flags.
5. **Support jobs** on IE programs — the 40-day WhatsApp group, and for IEO the
   Pre-Step 7 group, webinar and Step 7 proctoring — are placed like any seat and count
   online.
6. **Monthly schedule** to each centre's reps, and **Reports** by year, quarter or month.

---

## 6. Things that can happen at any time

| Event | What happens | Status |
|---|---|---|
| **Cancel** | Can be cancelled at any step before Completed | ✅ |
| **Dates change** | Milestones move to match. New days are added. Extra days must be deleted by hand | ✅ |
| **Dates change after teachers said yes** | Teachers are asked to confirm the new dates. Their calendars update | 🆕 |
| **Program cancelled** | Teachers on it are freed at once, so they show as free for other programs | 🆕 |
| **Teacher drops out** | They pull out with a reason (or a coordinator takes them off, with a reason). Slot opens. Staffing is told; inside a week it is an emergency on Today | ✅ |
| **Venue or teacher changes after the brief** | Press Circulate again. Everyone's card updates. No second message | ✅ |

✔️ **Decided:** programs are always **cancelled**, never deleted. Cancel frees the
teachers just the same, and keeps a record of what happened. Only the admin can delete,
for true mistakes (like a duplicate).

---

## 7. What the admin can control 🆕

One settings screen for the admin. Everything below can be changed there.

| Setting | Default today |
|---|---|
| Venue-missing reminder to CR — how often, and how it speeds up near the date | New |
| Milestone warning — days before due | 7 days, then weekly |
| Invite nudges | Day 3 and day 6 |
| Invite expires after | 7 days |
| Invite deadline — latest, before the program | 2 days |
| Pre-program reminders — which days, and on/off | 28, 14, 7, 3, 1 · on |
| Program brief — send on its own, how many days before | Off |
| Default teacher slots, per program type | — |
| Default session timings, per program type, per day | New |
| Can the CR edit session timings, per program type | New |
| Logins and what each can see and do | New |
| Message templates | New — see below |

---

## 8. Message templates 🆕

Every message the system sends gets a template the admin can edit:
invitations, nudges, reminders, the brief, the weblisted notice, the venue reminder, and
the decline email.

- The admin writes the warm parts: the greeting, the tone, the closing.
- The system fills in the details on its own: name, program, dates, venue, link, and so on.
- Each message can have its own version for **Email** and **Telegram**. Telegram can use
  emojis and icons. Email can be longer and plainer.
- WhatsApp is postponed, but templates will have room for it later.
- "Ishanga" or "teacher" is still chosen by each person's trainings. ✅ The template uses
  a fill-in word for it, so no one writes it by hand.

Example of a Telegram template:

```
🙏 Namaskaram {name},

You are invited as {role_word} for {program}
📍 {centre} · {venue}
📅 {start_date} – {end_date}

Please reply by {deadline}.
```

---

## 9. What is left to build

**New from your review 🆕**

1. Logins and roles: admin, staffing coordinator, CR, teacher, and custom logins
2. Automatic status, with the two ticks (venue, teachers)
3. Invite sent the moment a slot is filled, on Telegram and Email
4. Emails to the staffing coordinator and admin on decline or expiry
5. CR screen for their own centre
6. Venue-missing reminders to the CR
7. Teacher portal: blackout dates and available dates, with easy date picking
8. Bulk scheduling screen
9. Default session timings per program type, with the CR switch
10. Admin settings screen for all reminders and timings
11. Message templates, per message and per channel
12. Free up teachers when a program is cancelled or its dates change
13. Sadhana Support open call: first to pick gets the date, then it locks. List goes out on bulk add, then monthly

**Carried over from before**

- Warning when weblisting a program with empty slots — planned, not built.
- Suggesting a suitable hall — the rule exists, but there are no venue records yet.
  (The CR screen will start filling these in.)
- WhatsApp — postponed for now.
- Data still to fill in: slot templates, default languages, stage owners, venues, map
  links, and emails for 14 teachers. Until then, steps 0–4 have little to work with.

---

## 10. Choices made

All choices are now decided.

| # | Question | Decision |
|---|---|---|
| 1 | Last day passed but never weblisted? | ✔️ **Decided:** don't mark Completed. Flag it on "What's due" |
| 2 | Rename milestones to "Teachers invited" and "Teachers confirmed"? | ✔️ **Decided:** yes |
| 3 | CR changes dates after teachers said yes? | ✔️ **Decided:** allowed. Teachers re-confirm. Coordinator told |
| 4 | Add coordinator **names** next to the phone numbers? | ✔️ **Decided:** yes |
| 5 | Part-time teacher with no dates marked? | ✔️ **Decided:** show them lower, tagged "no dates given" |
| 6 | Open call: two people want the same date? | ✔️ **Decided:** first to pick gets it. Date locks for others |
| 7 | Open call: how often does the list go out? | ✔️ **Decided:** on bulk add, then monthly |
| 8 | Cancel or delete a program? | ✔️ **Decided:** always cancel. It frees teachers and keeps a record |
