# IE staffing: who takes what, and which parts the app plans (Dec 2026)

Written 14 Dec 2026 from the user's notes and `data/support-jobs.csv`.
Status: **built 14 Dec 2026** on branch pt-auto-scheduling (sections 6–7). Section 7 wins over anything earlier.

---

## 1. The big picture

Three groups of people, three ways of staffing:

| What | Who takes it | How it gets staffed |
|---|---|---|
| **Conducting** an IE program (IE 4D, IE 7D, IE 8D Student, IEC) | Full-time teachers | **Quarter plan** — the app suggests, the coordinator adjusts, then sends |
| **Conducting** an IEO | Nobody in the region | Not staffed here at all |
| **Conducting** anything else (Shoonya, Guru Pooja, HY, Devi…) | Teachers from IYC, HY teachers, etc. | **By hand**, as today |
| **Every support job** — on IE programs and on other programs, in person and online | Part-time teachers (SPS and Satsang) — never full-timers | Either the **part-time auto-schedule** or **opt-in** (see below) |

**Part-time auto-schedule** (the monthly plan) grows from three programs to five kinds of work:

1. Monthly Satsang *(already)*
2. Shambhavi Practice Correction *(already)*
3. Ekadashi Sadhana *(already)*
4. **New: IEO Supporting seats** — 6 per IEO by default
5. **New: the online jobs marked "PT auto-schedule" in the sheet** — the 40-day WhatsApp (Mandala) group on every IE program, and Step 7 proctoring on every IEO

**Opt-in** (new): part-time teachers see these open seats on their calendar and press "I'll take this":

- Practice correction support on the last day of IE 4D, IE 7D, Shoonya Intensive and Guru Pooja
- The IEO's Pre-Step 7 WhatsApp group and Pre-Step 7 webinar

### Does it all tie together? Yes, with these points

- **No seat is planned twice.** The quarter plan only touches Conducting seats. The monthly plan only touches support seats and jobs. Opt-in only touches the opt-in jobs. Each seat has exactly one owner.
- **The calendar must match.** Today a full-time teacher's calendar shows an IE 4D as "open" partly because of its Supporting seat (they hold SPS). After this change, full-timers only see the Conducting seat, and part-timers only see the support seats. The same rule must apply in the coordinators' shortlists, or a coordinator could still put a full-timer on a support seat by hand.
- **The "IEO every 6 months" minimum finally has teeth.** Today the app only *reminds* the coordinator. Once IEO seats are in the monthly plan, the picker will put people who are due for IEO first.
- **There is enough people power.** About 70 IE 4D a year in Delhi/UP. Mandala groups at 3–4 people each is about 210–280 group seats a year. With 98 part-timers, that is 2–3 groups each a year, 40 days each. Practice correction support (6 per IE 4D) is opt-in, so it never forces anyone.
- **The 1-per-30-participants rule goes.** The sheet says a fixed number per program (default 3), changed by hand on any program. That is simpler, and it is what the region actually does.
- **Existing programs get the new numbers.** Future programs get the new seat counts. Seats somebody already holds are never removed.

---

## 2. What changes, in five batches

Tests run **once, at the end** of all batches, as asked. A database backup is taken before batch 1.

### Batch 1 — The numbers (settings and data)

- Update every support job to match `support-jobs.csv`: start day, length, default seats.
  - 40-day WhatsApp group: fixed default seats (no more 1-per-30).
  - Step 7 proctoring: 1 → 3 seats.
  - Pre-Step 7 webinar: 1 day before → 2 days before.
  - Pre-Step 7 WhatsApp group: one person, three days: 9, 4 and 1 days before the IEO. (For a 19–20 Dec IEO: 10th, 15th and 18th.) One seat, with the three days shown.
  - Practice correction support: was IE 4D only, 1 seat. Now IE 4D (6), IE 7D (6), Shoonya Intensive (12), Guru Pooja (6).
- Each job and each program type gets a mark: **PT auto-schedule** or **opt-in**.
- IEO: Supporting seats default 6; Conducting seat handled as you answer in Q3.
- On any single program, the coordinator can change the number of seats for each job and for Supporting. A simple number box on the program page.
- Quarter plan covers IE 4D, IE 7D, IE 8D (Student) and IEC. Not IEO.
- Apply the new defaults to future programs already in the app.

### Batch 2 — Who can take which seat

- One rule used everywhere (shortlists, calendar, quarter plan, monthly plan):
  - Support seats and support jobs → part-timers only.
  - Conducting on IE programs → full-timers (as today, by training).
- Full-timers' calendars stop showing IE programs as "open" because of a support seat.

### Batch 3 — Part-time auto-schedule takes on IEO and the online jobs

- The monthly plan also fills: IEO Supporting seats, Step 7 proctoring, and every Mandala group that starts that month.
- Order: the existing seats first (they are harder to fill), then IEO, then Mandala groups.
- Fair share for Mandala groups: fewest groups this year goes first; nobody runs two groups at the same time (a setting, start value 1).
- IEO seats and proctoring count toward the yearly 12 and the "IEO every 6 months" minimum, as already decided. Mandala groups don't count toward the 12.
- Waits on the IEO schedule for the next 6 months, which you will send. It loads the same way as the other program sheets.

### Batch 4 — Opt-in on the part-timer's calendar

- An open opt-in seat shows on the calendar of every part-timer who could take it (right training, their area for in-person, anywhere for online).
- "I'll take this" button. What happens next depends on Q6.
- If seats are still empty two weeks before, the staffing coordinator is told once.
- Pulling out works as it does today.

### Batch 5 — Quarter plan: drag and drop

My recommendation for the adjust step:

- The quarter page already shows each full-timer as a row, with their days away. Each suggested program shows as a small card on that teacher's row.
- **Drag a card from one teacher's row to another's** to change who conducts it. Rows where that teacher is away or busy turn grey, so you can't drop it there by mistake.
- Click a card to get the same choice as a list, for anyone who prefers clicking (and for phones, where dragging is clumsy).
- Nothing is sent until you press Send, as today.

---

## 3. Not changing

- How Satsang, Practice Correction and Ekadashi are planned.
- Staffing by hand for everything outside IE (Shoonya, Guru Pooja, HY, Devi, events).
- The HY staffing coordinator question from before is still open.

---

## 4. Questions (my recommendation in brackets)

1. **Mandala group seats.** Your note says 4 supporting seats. The sheet says default 3. Which is right — or is it 4 for IEO and 3 for the others? *(No recommendation — your call.)*
2. **IEO's 6 Supporting seats.** These are the IEO's own seats on its day, in person — separate from the 3 Step 7 proctoring seats, which are online? *(Yes, two separate things.)*
3. **IEO Conducting seat.** Nobody in the region staffs it. Remove it from IEO programs? *(Yes, remove it. Otherwise every IEO shows as "short" forever.)*
4. **IE 4D / 7D Supporting seat** (helping during the whole program, not just the last day). It is not in the sheet. Keep it? If yes, auto-schedule or opt-in? *(Keep it, opt-in, 1 seat.)*
5. **Guru Pooja.** The app already has a program type called "Guru Pooja Correction" (run by an SPS Ishanga). Is that the same as the new "Guru Pooja Practice Correction Support" job? *(If yes, the job replaces that program type, so it is not planned twice.)*
6. **Opt-in: first come, first served?** A part-timer presses "I'll take this" and the seat is theirs at once; the coordinator is told. Or should the coordinator approve each one first? *(First come, first served.)*
7. **Your point 4c ends with "also in".** Was there more to that sentence?

---

## 5. Answers (14 Dec 2026) — these win over anything above

1. Mandala group: **3 seats** on every IE program. One person may be in **up to 2 WhatsApp groups at the same time** (a setting).
2. IEO's 6 Supporting seats: *to be confirmed.* Built as 6 in-person Supporting seats, separate from the 3 Step 7 proctoring seats.
3. IEO Conducting seat: **removed**. IEO needs only support staffing.
4. IE programs have **two kinds of Supporting seat**:
   - **Supporting seat 1** — picked by hand by the staffing coordinator. The pick list shows **full-timers first**, with a switch to show part-timers too. Part-timers never see this seat on their calendar.
   - **Extra Supporting seats** (1 to start, number changeable per program) — **opt-in** for part-timers on their calendar.
   - Practice correction support on the last day — **opt-in** for part-timers.
   - The Conducting seat — suggested by the quarter plan, as before.
5. "Guru Pooja Correction" (program) and "Guru Pooja Practice Correction Support" (job) are **different**. Both stay.
6. Opt-in is **first come, first served**; the coordinator is told.
7. Nothing more in 4c.

### Who sees which seat — one rule, used everywhere

Every seat says which group it is meant for:

| Seat | Meant for | Pick list shows | Calendar |
|---|---|---|---|
| Conducting (any program) | anyone with the training | everyone with the training | full-timers and part-timers who hold it |
| IE Supporting seat 1 | full-timers | full-timers; switch: "show part-timers too" | not shown to part-timers |
| Every other support seat and job | part-timers | part-timers; switch: "show full-timers too" | part-timers only |

Full-timers' calendars show a program only for its Conducting seat.

### How each seat gets filled

| Seat | Filled by |
|---|---|
| IE Conducting (4D, 7D, 8D, IEC) | Quarter plan |
| IE Supporting seat 1 | Coordinator, by hand |
| IE extra Supporting seats | Part-timers opt in |
| Practice correction support (IE 4D, IE 7D, Shoonya, Guru Pooja) | Part-timers opt in |
| Pre-Step 7 WhatsApp group, Pre-Step 7 webinar (IEO) | Part-timers opt in |
| 40-day Mandala group (all IE), Step 7 proctoring (IEO), IEO Supporting seats | Part-time monthly plan |
| Satsang, Practice Correction, Ekadashi | Part-time monthly plan (as before) |
| Everything else | Coordinator, by hand |

Opt-in seats still empty 14 days before their day: the staffing coordinator is told once.

---

## 6. What was built (14 Dec 2026)

- **Seats know who they are for.** Every seat has "meant for" (anyone / full-timers / part-timers) and "opt-in". Empty means: Conducting for anyone, any other seat for part-timers.
- **The sheet loads with one command:** `python manage.py apply_support_jobs data/support-jobs.csv` (add `--dry-run` to preview). Run it again whenever the sheet changes. It also brings every program from today on up to date. Seats somebody holds are never removed.
  - The sheet's later change is in: Step 7 proctoring is now **callers** (3) and **POCs** (2, only people with the new "IEO POC" training ticked on their page).
  - IEW in the sheet is IEC in the app (merged earlier).
  - The three upcoming IEO programs already had someone named in their Conducting seat, so those seats were kept. New IEOs get none.
- **Per-program seat numbers:** a "Seats" box on each job on the program page. Adding a Supporting seat by hand to an IE program makes an opt-in one.
- **Pick lists:** show the seat's group, with a "Show full-timers too" / "Show part-timers too" switch.
- **Calendar:** full-timers see programs for Conducting only. Part-timers see opt-in seats with **I'll take this**, and support jobs as rows on their own days. A 40-day group shows on its first day.
- **Opt-in:** first come, first served; staffing is emailed. Still empty 14 days before (setting) → staffing emailed once.
- **Part-time monthly plan:** after the three programs, fills IEO Supporting, Step 7 callers and POCs, and the 40-day groups that start that month. Shown at the bottom of the month page ("IE work this month") and sent with the month. Nobody is in more than 2 WhatsApp groups at once (setting).
- **Practice correction support is in person:** it now clashes with other programs that day.
- **Quarter plan:** covers IE 4D, IE 7D, IE 8D (Student), IEC. Drag a seat onto a teacher's row; rows they can't take go grey. Tapping a seat still opens the pick list.

---

## 7. Later the same day (14 Dec 2026) — these win over everything above

- **IEO is an online program conducted by IYC.** The region does only its support jobs. IEO programs have **no seats of their own** (no Conducting, no Supporting). The three upcoming IEOs' Conducting seats were removed; Rohan Sharma, named on all three, is now on each one's Step 7 proctoring POC seat. A Conducting or Supporting seat can no longer be added to an IEO, by hand or from a program sheet.
- **Opt-in seats are never a must.** An empty one never makes a program short and never holds it up. They show as "nice to have". The "still empty" email to staffing is **off** (setting `pt-opt-in-alert-days` = 0); a region can turn it on.
- **Sheet updated:** 40-day WhatsApp group now **4** seats on every IE program (this replaces "3"). Practice correction support added for IE 8D (Student) and IEC (6 each). Guru Pooja practice correction support now 4.
- **Step 7 POCs take turns.** Only people with the "IEO POC" training; whoever did it least recently goes first, so nobody gets two IEOs back to back while another POC is free. The list of POC-trained people will come from the region.
- **HY staffing coordinator:** Dakshith Thakur (login made; Delhi/UP). He keeps his own teacher calendar too.
