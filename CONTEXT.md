# Yoga Program Management

A management system for the Isha Foundation's Delhi/UP region, running ~10–20 programs a week across centres, venues, Ishangas, Hatha Yoga Teachers, volunteers, and participants. Covers the program catalog, scheduling, teacher assignment, and attendance.

Terms marked **(open)** are not yet settled — see `docs/interview-notes.md`.

## Language

### Program catalog

**Program Category**:
The broad grouping of offerings, as used in the region's schedule: IE, HY, Sadhana Support, Adv Pgm, Devi, Nurturing, Outreach, Training, Events. Nine, settled by the region's *Final mappings* workbook. There is no Holiday category: the two festival days the region actually marks, Guru Purnima and Mahashivratri, are Events, and the rest were calendar decoration.
_Avoid_: Level 1, program level, type, Holiday

**Program Type**:
A specific named offering in the catalog (68 today: IEW, Surya Kriya, Monthly Satsang, Angamardana, Shivanga Initiation, …). Named once, not once per language — the language belongs to the Program. Carries the required Training for each Teacher Slot and the venue/capacity requirements.
_Avoid_: Level 2, program name

**To Be Reviewed (TBR)**:
A Program Type whose required Training the regional coordinator has still to confirm. The mapping sheet marks these; the system carries the flag and whatever training the sheet provisionally names. Fourteen are open today. Answers that arrive after the sheet went out are applied over it in `apply_final_mappings`, which clears the flag.

**Program**:
One scheduled run of a Program Type: a region + centre + venue + date range + assigned teachers + coordinators + a delivery language (Hindi, English). The thing volunteers mean when they say "we're running a program next week". Centre and venue can both be empty — an online run, or a day the whole region marks together.
_Avoid_: Batch, event, run

**Program Status**:
Where a Program is in its life: Planned → Venue Confirmed or Staffed (either can come first) → Weblisted → Completed. **Worked out by the system** from what it can see: a venue on the program, every Teacher Slot filled, a weblisted date, the last day passed. A person can still set it by hand to correct it. Shown alongside two ticks, **Venue ✓** and **Teachers ✓**, because the status alone can only say the furthest step reached. A program becomes Completed only if it was weblisted; one whose last day passes without being weblisted is flagged on the board as *Past — needs closing* for a person to look at. Cancelled is reachable from any state before Completed, is always a person's decision, and frees the program's teachers at once. Programs are cancelled, never deleted, except by an admin removing a true mistake. Full staffing before weblisting is expected but not enforced — the system warns, not blocks.
_Avoid_: Stage, phase

**Session**:
A single day of a Program. A 3-day Program has 3 Sessions. Programs run 1–9 days; most are single-day, and 4–5 day programs are the common multi-day shape. Each Session's start and end time comes from its Program Type's **Session Timings** when the Program is added.

**Linked Review**:
A short review Program that comes with another Program, set on the Program Type (back office → Program types → "Comes with a review program"). Today: every **IE 4D** gets a **Shaktichalana Kriya (SCK) Review** on its second day, 7–10 AM, with one Conducting seat. It is added with the IE, moves with it, and is cancelled with it. Its Conducting seat follows the IE's Conducting teacher — on when they say yes, off when they come off — and nobody is asked separately; a coordinator may still place someone else by hand. It never clashes with its IE and does not count towards Yearly Targets. An SCK Review can still be added on its own, unlinked, like any Program.
_Avoid_: calling it a support job (it is a real Program at the centre)

**Session Timings**:
A Program Type's default start and end time for each day, set by an Admin. The last day set carries on for longer runs. Whether a Centre Representative may change them for one run is a switch on the Program Type — on for most Hatha Yoga, where times vary by centre, off where they must not.
_Avoid_: Day, class

**Weblisting**:
Publishing a Program for public registration on the Foundation's site, producing an Event Link. Due 8 weeks ahead for IE/HY programs, 3 weeks ahead for Satsang and practice-correction programs. The Foundation does the publishing itself (*Final mappings*, "Foundation backend"); the region tracks it as a milestone and holds the resulting link.

**IEO (Inner Engineering Online)**:
Inner Engineering run online in **7 steps**: six recorded sessions, then one live transmission session, which is **Step 7**. "Pre-Step 7" means the support participants get before that live session.

**Support WhatsApp Group**:
A WhatsApp group formed after every IE Program finishes, to support its participants through the first **40 days** of their practice. It is **not a Program** — it is a feature of one IE Program, and belongs to it. It still needs a few SPS or Satsang Ishangas assigned to it, and the IE Program's Conducting teacher is often in the group too.
_Avoid_: WhatsApp program, Mandala program

**Support Job**:
An online job that belongs to one IE Program: the 40-day **Support WhatsApp Group** (every IE), and for an IEO the **Pre-Step 7 WhatsApp group**, the **Pre-Step 7 webinar** and **Step 7 proctoring**. Each program type says which jobs it gets and when (back office → Program types). Its seats are ordinary Teacher Slots marked with the job: placed, sent and accepted like any seat, on the job's own dates. They count towards the **online** target, never clash with in-person programs, never make the program short, and get no reminders, brief or feedback. A group needs one Ishanga per 30 participants, at least one. The IE's Conducting teacher is shown in its groups without being asked.
_Avoid_: calling a job a program

### Teachers

**Ishanga**:
A trained volunteer who conducts non-Hatha-Yoga Programs. Holds a set of Trainings, one or more languages, a current city, a home centre, contact details, and active/inactive status. 65 in the region today.
_Avoid_: Non-HY teacher, Sewaka (see open question), instructor

**Hatha Yoga Teacher (HYT)**:
A certified teacher for Hatha Yoga Programs. Certification is binary — any HYT can conduct any HY Program, with no levels. 15 serve the region, several based outside it. A person may be both an HYT and an Ishanga. Only HYTs see Hatha Yoga Programs or can be placed on them, whatever a seat's own training says, and every HYT sees every HY Program in the Region, wherever they live (decided 14 Dec 2026). HY is staffed apart, by the **HY Staffing Coordinator**.
_Avoid_: HY Ishanga, HY level

**Teacher**:
Collective term for Ishangas and Hatha Yoga Teachers when a rule applies to both (availability, invitations, reminders). It is what the system stores, because it is the one word that covers everybody on the roster.

Which of the two words a message uses is decided by the person's own Trainings, never by the Program: anyone holding a progression rung is addressed as an Ishanga, on a Surya Kriya as much as on an IE 7 Day, and one Program Brief can carry a Conducting Ishanga and a Supporting teacher. An unfilled Teacher Slot borrows the word from the Training it requires.

**Commitment**:
Whether a Teacher is with the Foundation **full time** or gives their time **part time**. Full-time teachers move between regions as they are needed, so they belong to no one centre: their base is the Serving Region. 18 of the region's teachers are full time.

**Current City**:
Where a Teacher actually lives, in their own words — Sonipat, Lucknow, Mumbai, Coimbatore. Distinct from the Home Centre, which is derived from it.

**Home Centre**:
The Centre nearest a Teacher's Current City, within about 100 km. Empty when no Centre is that close, and empty for every full-time Teacher. Only decides who is suggested first, never who is allowed.

**Serving Region**:
The Region a Teacher is available to right now. Shortlists draw from it, so a full-time Teacher posted to another region does not clutter the suggestions.

**Training**:
A qualification a Teacher has completed. Trainings come in four kinds: the **progression** (SPS → Satsang → IE Completion → IE 4D → IE 7D), which cascades — a higher rung carries everything below it, so an IE 7D teacher may conduct anything from SPS to IE 7D while a Satsang teacher may conduct only what needs Satsang or SPS; **add-ons** (Guru Pooja, Shoonya Intensive), open only from IE Completion upwards and granting specific extra Programs; **HY certification**, standing on its own; and **standalone** qualifications with no progression of their own (Devi Sevaka).

Every IE format sits on the progression. There is no separate qualification for IEO or IEW — online and weekend are ways of running the completion program, conducted by anyone from IE Completion up — and IE 8D (Student) is conducted by IE 7D teachers.
_Avoid_: Level, grade, "Trained For", IE format

**SPS**:
**Shambhavi Practice Support** — the first rung of the progression. An SPS Ishanga corrects Shambhavi Mahamudra, the practice taught in Inner Engineering Programs, answers participant questions in WhatsApp groups, and supports practice-correction sessions. They do not conduct Satsangs or IE Programs.

Always written **SPS**, never expanded, in the database and on every screen and message — that is the region's own word for the rung and for the person. The expansion lives in the Training's description, for anyone meeting the initials for the first time.

**Satsang**:
The second rung. Qualified to conduct monthly Satsangs, and everything SPS covers.

**IE Completion**:
The third rung, and the entry point to Inner Engineering. Only from here upwards may a Teacher take add-on Trainings.

**IE 4D / IE 7D**:
The fourth and fifth rungs, for the four-day and seven-day Inner Engineering formats. IE 7D is the top of the progression and carries every rung below it.

**Eligibility**:
Whether a teacher may fill a given Teacher Slot. Computed, never stored. Hard gates: active; serving the Program's Region; qualification (HY Programs require an HYT; other slots require the slot's required Training); language; not **Newly Trained** for a Conducting or Monitoring seat; and not already on another Program those days. Everything else is soft: Blackout Dates and geography sort people lower but never hide them, since teachers travel.

**Newly Trained**:
A Satsang Ishanga not yet marked **experienced** (decided 12 Dec 2026). Only Satsang has this stage; SPS, IE Completion and higher, Hatha Yoga and the rest never do. There is no waiting time: they may conduct, and when they conduct a **Monthly Satsang** an experienced Ishanga with Satsang or higher must be there as **Monitoring**. They may not monitor others. It lasts until an Ishanga Nurturing Coordinator marks them experienced, however long that takes. Everybody holding Satsang on 12 Dec 2026 started as experienced. In the **Part-time Plan** they first support 3 satsangs, then say they are ready (a button, or by itself after 2 more months), and only then are given conducting.

**Teacher Slot**:
One teacher position on a Program — a **seat**: a role (Conducting, Supporting, Practice correction, **Observing** or **Monitoring**) plus its own required Training, and whether it is **required**. Required seats come from the Program Type's slot template and are what "Staffed" counts. Since 12 Dec 2026 only Conducting is required: Supporting is always nice to have, on every program and when added by hand, and a program goes ahead without it. The one other required seat is the Monitoring seat added for a newly trained Satsang Ishanga conducting a Monthly Satsang. A coordinator may add **extra** seats to any Program — another supporter, a newly trained Ishanga observing to learn, an experienced one monitoring them — which are welcome but never leave a Program short. A Monthly Satsang needs one Conducting (Satsang) and at least one Supporting (SPS) Ishanga, and its Satsang Ishangas also give the **setup day** before.
_Avoid_: Vacancy, opening, C/S Ishanga

### People & roles

**Person**:
One record per human (name, contact, WhatsApp number, timezone). Roles attach to a Person as separate facts, so contact details live in exactly one place. Organizational rule: the same person cannot be both a Teacher and a Program Coordinator.

**Login**:
What lets a person sign in, and decides what they see and do once they have. Every Login has one Role. Each is four facts underneath — what they may do (view, add, edit, delete), which Regions, which Program Types, and which Centres — and the fixed Roles are presets of those facts. **Admin is the only Role that covers every Region; every other Role is regional**, and a regional Login with no Region sees nothing.
_Avoid_: Account, user

**Admin**:
The Role that does everything, in every Region: every Program, the back office, the settings, and other people's Logins. Several people may be Admins; there is no Admin for one Region. The old "regional coordinator" and "data steward" both fold in here, or into a Custom Login made to fit.
_Avoid_: Regional coordinator, data steward, superuser

**Staffing Coordinator**:
The Role that picks teachers, sends Invitations and follows them up, for the Regions, Program Types and Centres they are given — every type but Hatha Yoga when none are ticked, since HY has its own HY Staffing Coordinator. Told by email when an Invitation is declined or runs out.
_Avoid_: Allocator, scheduler

**Yearly Target**:
What each part-time Ishanga is expected to do: by default **12 programs in person a year** (6 until 12 Dec 2026) and **1 online a month**. The year is the **financial year, April to March** (decided 28 Nov 2026); the twelve online boxes run April to March too. Set per Region — the same for everybody in it; there are no personal targets. A Region may count in person by half of the financial year instead (April–September, October–March), or by calendar year. Full-time and Hatha Yoga teachers have none.

**Progress**:
An Ishanga's year against the Yearly Target, worked out and never stored. In person counts what is **done** and what is **coming up** (accepted, or asked and not yet answered), in any role; Observing and Monitoring count unless the Region switches that off. A month online is **met** by programs done or accepted. A program at the Online centre counts online; each Program Type says which target it counts towards. **Did not attend**, marked by staff after a program, stops it counting. **Behind**: done plus coming up is below the target. **Quiet**: last volunteered over 90 days ago or never, nothing coming up, and not Newly Trained. The furthest behind are suggested first when choosing who to ask.

**Year View**:
The planner's second view (Plan → Year): the financial year, April to March, one row per teacher and one column per month. Each box is how many programs they have that month — confirmed or done, asked, drafted — with days away shaded and three or more in a month flagged as busy. The bottom rows count each month's programs and the seats still empty. For seeing who is leaned on, who is not asked, and which months need work; placing is still done in the Month view.

**Hand Message**:
A message an admin writes once ("Thank you for the year") for coordinators to send to Ishangas they tick on the Ishangas page. Nothing sends it by itself.

**Feedback**:
What a Conducting or Supporting part-time Ishanga shares after a program. Each Program Type says which form: the **Satsang form** (the region's Google Form, without the sadhana question), a **short note** ("Share your experience"), or **none**. Asked the day after, reminded on days 3 and 7, then the nurturing coordinators are told. Some answers raise a **flag** by themselves (setup late, AV issue, a question needing follow-up, corrections not given); a nurturing coordinator can also flag one for leadership. **Mark reviewed**, with what was done, clears the flags; **Reopen** brings them back. Read in the **reading room** (the Feedback page). Observing and Monitoring never fill one.

**Monthly Schedule**:
One message per centre to its representatives: every program at the centre that month, with the people **confirmed** on it — never a draft or a request still waiting. Sent by staffing from Programs → Monthly schedule for centres.

**HY Staffing Coordinator**:
The Role that staffs Hatha Yoga Programs, and only those, in their Regions (14 Dec 2026). The same powers as a Staffing Coordinator; told about HY declines and silences instead of them. A Staffing Coordinator with no Program Types ticked now covers every type *except* Hatha Yoga.
_Avoid_: HY coordinator (ambiguous with centre roles)

**Quarter Plan**:
The staffing coordinator's plan for **full-time** teachers, one financial quarter at a time (April–June, July–September, October–December, January–March), on Plan → Quarter (built 14 Dec 2026). It covers the Conducting seats of the types in the rule `quarter-plan-types` — IE 4D to start. Five steps: **ask** full-timers to mark days away; **suggest** — every empty seat drafted at once, the seats with fewest people free first, each to whoever has the fewest days that quarter, with `quarter-rest-days` (7) between one person's programs unless nobody rested is free; **adjust**; **send** — one message per teacher; **answers**. Suggested, never automatic: nobody hears anything until Send.
_Avoid_: Roster, auto-schedule (that is the Part-time Plan)

**Quarter Bundle**:
One teacher's requests from a Quarter Plan, sent as one message with one link: "Yes to all", or one by one. Each request is still its own Invitation, so reminders, briefs, Today and pull-outs work as for any other. Bundled requests never run out; they are nudged together on the usual days, and still unanswered after `quarter-answer-days` (7) the coordinators are told once for the whole bundle.

**PT Scheduling Coordinator**:
The Role that runs the **Part-time Plan** for one Region: builds and sends each month, answers Said-no and at-risk alerts on Today, approves centre swaps, and keeps the part-time rules. Sees only the plan's three Program Types (Monthly Satsang, Practice Correction, Ekadashi Sadhana).

**Part-time Plan**:
The app's own draft of who does each Monthly Satsang, Practice Correction and Ekadashi Sadhana, three months ahead (built 12 Dec 2026; switched off until go-live). It is made of ordinary Programs, Teacher Slots and draft Invitations, each with a short **why** line; nobody is told until the coordinator presses Send. Its rules — caps, minimums, support numbers, deadlines — live on the "Part-time rules" page, per Region.
_Avoid_: Roster, rota, auto-schedule

**Auto-planned Invitation**:
An Invitation the Part-time Plan made. Its answer is due **3 weeks** before the date, with reminders at 5 and 4 weeks. It never runs out: an unanswered one is marked **at risk** for the coordinator instead. A No goes to the coordinator with the 3 best people to ask instead. The Ishanga may ask for a **centre change**: the app moves them to a free seat, or offers a swap the coordinator approves.

**Nearby Centres**:
The centres a part-time Ishanga may be planned at besides their Home Centre — a list kept per centre on the part-time rules page (one-way: Gurugram near Dwarka does not make Dwarka near Gurugram). A person's own list on their teacher page replaces their centre's.

**Ishanga Nurturing Coordinator**:
The Role that looks after part-time Ishangas as people, in their Regions: who is behind their yearly target, who has gone quiet, who is newly trained, what their feedback says. They place nobody — that is the Staffing Coordinator's job. (The part-time design calls this the "Regional Coordination Team".)
_Avoid_: Regional coordinator, coordination team

**Custom Login**:
A Login the Admin assembles for one person by ticking what they may do and where. The region's example: a Sadhana Support scheduler who adds those Programs and does their staffing, and touches nothing else.

Process stages still have **Stage Owners** — the person in each category who is told when a milestone falls due. That is who gets the alert, not what they are allowed to do.

**Centre Coordinator**:
A standing role: the Centre Representatives responsible for a Centre (1–2 today, up to 3), plus a Logistic Contact. Receives reminders and lifecycle notifications for that Centre's Programs.

A **Centre Representative** with a Login looks after their own Centre's Programs and no others: the venue (hall, address, map link, capacity), the language and dates, the enrolment meeting, the two Program Coordinators, the support email, and the session timings where allowed. A Program with no venue is their top job, and they are reminded by Telegram and email until it has one — weekly, then every two days once the venue milestone is close. Dates may change even after teachers have said yes: each teacher is then asked to re-confirm, and anyone who cannot frees their slot.
_Avoid_: Centre volunteer, centre in-charge, POC

**Program Coordinator**:
A per-Program appointment: 1–2 volunteers who handle logistics of one specific run. Not a permanent title. Entered by the Centre Representative as a name and a phone number, and recognised by the number next time. Receives the same reminders as the Program's teachers, and appears on the Program Brief.
_Avoid_: Organizer, POC

**Volunteer**:
A person in a Centre's pool who does the on-ground work of a Program — setup, food, footwear, cleaning. Programs are fully volunteer-run; paid professionals are rare. The system keeps only a per-Centre directory; who volunteers for which program is not tracked.
_Avoid_: Helper, sevak

**Registration Counts**:
Per-Program figures supplied by the Foundation — registered, confirmed, dropout, no-show, attended, capacity. The region never receives participant names, so the system holds no participant records at all.
_Avoid_: Participants, registrations list

**Attendance**:
A headcount per Session, entered by a Teacher or Program Coordinator — how many people came each day. Not a per-person mark, because names are unavailable. The Foundation is the system of record for attendance; the region's own count is what teachers can see the same evening.
_Avoid_: Roll call, present/absent

### Places

**Region**:
A grouping of Centres. The Foundation's **23**: 14 in India, 8 overseas and "Others". Every region uses the whole system, the way Delhi/UP does. Delhi/UP keeps its own name and its own 19 centres; **IYC Coimbatore** runs the mega programs — Mahashivratri, Guru Purnima, Lap of Master, Samyama. Other regions' centres are added in the back office as each region comes on. Each region has a time zone (its reminders go out at 8 am there), signs its messages in its own name ("Isha Karnataka program scheduling"), and can set its own value for any setting; a value it has not set follows the shared one.
_Avoid_: Zone, territory

**Centre**:
A geographic and organizational base belonging to one Region. Nineteen in Delhi/UP (Gurugram, Noida, Faridabad, Kanpur, East Delhi, South Delhi, South Lucknow, Kashi, …), settled by the *Final mappings* workbook. Has Centre Representatives and a volunteer pool. A Centre is not itself a place where a Program runs — Programs run at Venues.
_Avoid_: Location, sector, branch

**Online**:
A Centre with no Region, because every Region runs programs on it. The Program says which Region is running one.

**Venue**:
A specific bookable space where Programs run — a single hall, not a campus. Sadhguru Sannidhi, in South Delhi, has several (SS Aroopa Hall, SS Sadhana Hall, SS Shrine, SS Devi Sannidhanam, SS Lawn, SS No. 5, SS No. 7, SS Satya Sri Hall), plus a campus-wide entry for when the hall is not chosen yet. Belongs to exactly one Centre. Has an ownership (Property, Hired, or Not applicable), a cost basis (free or paid — hired venues can be free too), a hall capacity, a set of Facilities, and a Map Link.

Only the halls the organization owns are named. Hired venues are booked as they are needed and change constantly, so the region records the Centre and leaves the hall open; hall details can be added later if they ever become worth keeping.
_Avoid_: Hall, location, place

**Map Link**:
A link that opens a Venue in a maps app, pasted in from Google Maps' Share button. Carried on every Program Brief. Written addresses in this region are routinely ambiguous, and an Ishanga driving in from another city at five in the morning needs something to tap.
_Avoid_: Directions, coordinates, pin

**Venue Confirmation**:
The centre's agreement that a Venue is available for a Program — a distinct milestone, due 10 weeks ahead (4 weeks for short programs). Ticked by the system when a venue is put on the program; ticked by hand for a hired hall the system has no record of. Tracked per Program as Awaited, Confirmed, Online, or Not Applicable.

**Property**:
A Venue the organization owns. Preferred by default when scheduling at its Centre. A Centre can have more than one.
_Avoid_: Our place, ashram

**Facility**:
One of a small catalog (~5–10) of physical specs a Venue can offer: hall, kitchen area, separate meditation room, etc. Program Types declare which Facilities they require.
_Avoid_: Amenity, spec

**Venue Suitability**:
Dropped (Dec 2026). The region decided not to have the system suggest halls; the centre representative picks the hall. Facilities and hall capacity are still recorded on each Venue, for people to read.

### Assignment workflow

**Invitation**:
A request to one specific teacher to fill one Teacher Slot. Placing a teacher always makes a **Draft** the teacher cannot see (decided 28 Nov 2026 — there is no "asks at once" any more). The coordinator presses **Send invite** on one Draft, ticks several and sends only those, or sends a whole Program's; each Draft sent becomes a request. Several people can be drafted while the coordinator decides. Requests go on Telegram and by email both. Exactly one Invitation is open per slot at a time. Nudged on day 3 and day 6, expires on day 7, and never runs later than two days before the program; after five days with no answer the Staffing Coordinators are told. Declining needs a reason, which staffing is sent. States: Draft → Pending → Accepted, Declined, or Expired.
_Avoid_: Request, offer, schedule email

**Shortlist**:
A ranked list of candidate teachers a coordinator prepares for a Teacher Slot. When an Invitation is declined or expires, the system proposes the next candidate and waits for one-click coordinator approval — teacher selection is sensitive, so the system never sends an Invitation without a human go-ahead.
_Avoid_: Queue, backup list

**Plan**:
The staffing coordinator's month view: one month, one Program Type, every Program a row of seats — grey dashed empty, teal dashed a Draft, amber waiting for an answer, green confirmed, red a required seat still empty after sending. **Suggest a draft** fills every empty required seat still ahead with the best free name, nobody placed twice on one day; the coordinator adjusts, then sends the ones they are sure of. The **Year** view does the same from the other side: tap a teacher's month to see the open seats they could take, and their drafts to send.

**Today**:
The staffing coordinator's first screen: **emergencies** (a teacher pulled out within a week), Programs in the next 30 days that are **short** after sending, and requests with **no reply** for five days — each with the three best free people and a one-tap Ask.

**Emergency**:
A teacher pulling out of a Program they accepted, within a week of it. Staffing is told at once on every channel; it stays on Today until the seat is filled, or the teacher is **kept** after all. Pulling out further ahead is not an emergency, and is emailed. Either way the teacher gives a reason, and the seat opens.

(The **Open Call** — first to pick a date gets it — was switched off in November 2026: the team now places Ishangas.)

**Assignment**:
The confirmed pairing of a Teacher and a Teacher Slot, created when an Invitation is accepted. Triggers automatic reminders and appears in the teacher's schedule.
_Avoid_: Booking, allocation

**Program Brief**:
What everyone with a part to play in one Program is sent once it is staffed — dates, centre, hall, address, map link, and every teacher and coordinator with their role and phone number. Replaces the reply-all "program schedule email". Not a thread: each person holds their own copy of the same card, and every copy is rewritten in place whenever anybody answers, so all of them show the same roster (ADR-0003).
_Avoid_: Schedule email, program email, broadcast

**Confirmation**:
One person's answer on a Program Brief — Confirmed, Yet to confirm, or a Problem with a short note. Replaces the "reply all" acknowledgement. Arrives by Telegram button, by the link in an email, or from a coordinator entering what somebody said on the phone; all three land on everyone's card identically. Distinct from an Invitation response, which decides *whether* somebody teaches — a Confirmation is given by someone already on the program, coordinators included.
_Avoid_: Acknowledgement, RSVP, accept

**Blackout Dates**:
Days a teacher has said they *cannot* teach — "days away". How **every** teacher tells us about their time, part time and full time alike: everybody is free unless they say otherwise (part-time teachers marked "days free" instead until 13 Dec 2026). Each stretch carries a **reason** — Silence, EoE, Training, or Others with a few words — and a comment of their own. The planners never pick somebody away; a coordinator placing by hand may, with a reason that is kept in the staffing history.
_Avoid_: Leave, time off, available dates

**Opt-out**:
A teacher saying "I can't do this one" about a Program on their **Teacher Calendar**, with a short reason. It does not mean they were on it — it tells the planners to leave them off. The Part-time Plan and the suggested drafts never pick them; a coordinator placing by hand sees the reason and must give one of their own. A draft with their name on it comes off. Taken back with Undo. Saying it of an IE 4D covers its SCK Review. Coming off a Program they are already *on* is not an opt-out but a pull-out (staffing told, the seat reopened), confirmed with a tick.
_Avoid_: Decline (that answers an Invitation), unavailable

**Teacher Calendar**:
The page every teacher lands on when they sign in ("My calendar", 13 Dec 2026): this month and the next three, one month at a time. It shows India's holidays, Isha's lunar days, IYC's events, their days away, and the Programs they could take — those with a seat their Trainings and languages fit. A part-time teacher sees their own area (home centre, the centres near it, and Online); a full-time teacher sees the whole Region. Programs they are on are filled in colour; ones somebody else has are shown as staffed. Teachers only say no here — an Opt-out or days away; choosing who does what stays with the planners.
_Avoid_: Portal, My dates

**Availability**:
A computed signal about whether a teacher can take a Program, layered by reliability: (1) existing Assignments — authoritative; (2) the Blackout Dates and Opt-outs the teacher has given themselves, on their Teacher Calendar or with `/away` on the bot. Missing data means free: a teacher who has told us nothing is planned like anybody else.

**Stage Deadline**:
The point by which a process milestone must be done, counted backwards in weeks from the Program's start: dates fixed ~1 year, Venue Confirmation 10 weeks, Teachers Invited 9 weeks, Teachers Confirmed 8 weeks, Weblisting 8 weeks. Short programs (Sadhana Support, Devi, Nurturing, Outreach, Events) run a compressed cycle: dates 12 weeks, venue 4, teachers invited 3, confirmed 3, weblisting 3. Picking a teacher sends the invitation, so Teachers Invited is ticked by the system once every slot has been asked, and Teachers Confirmed once every one has said yes. The venue milestone ticks itself when a venue is added, and weblisting when the weblisted date is filled in. A milestone a person ticks stays ticked; one the system ticked is unticked again if its fact stops being true. Programs are watched in buckets (>12 weeks, 10–12, 8–10, 6–8, 5–6, <5 weeks to start).
These come from the region's Process and Timelines tab. Some cells there carry a stray "NOT CONFIRMED" note; the region has confirmed that note is a mistake and the figures stand.
_Avoid_: SLA, due date

**Message Template**:
The wording of one kind of message on one channel — email, or chat (Telegram, and WhatsApp later). The Admin writes the greeting, the tone and the closing; the system fills in the facts through fill-in words such as `{name}`, `{program}` and `{role_word}`. Until an Admin rewrites one, the built-in wording is used.
_Avoid_: Script, copy

### Foundation systems

**ASAAN**:
The Foundation's central program system. Programs are marked Scheduled or Not Scheduled in it; the region tracks that as a milestone.

**Event Link**:
The public `isha.co` registration URL produced by Weblisting.

**IPRS ID**:
The Foundation's identifier used for venue/hall records, carrying the authoritative hall capacity.
