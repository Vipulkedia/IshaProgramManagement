# Yoga Program Management

A management system for the Isha Foundation's Delhi/UP region, running ~10–20 programs a week across centres, venues, Ishangas, Hatha Yoga Teachers, volunteers, and participants. Covers the program catalog, scheduling, teacher assignment, and attendance.

Terms marked **(open)** are not yet settled — see `docs/interview-notes.md`.

## Language

### Program catalog

**Program Category**:
The broad grouping of offerings, as used in the region's schedule: IE, HY, Sadhana Support, Adv Pgm, Devi, Nurturing, Outreach, Training, Events, Holiday.
_Avoid_: Level 1, program level, type

**Program Type**:
A specific named offering in the catalog (~74 today: IEW - Hindi, Surya Kriya, Monthly Satsang, Angamardana, Shivanga Initiation, …). Carries the required Training for each Teacher Slot and the venue/capacity requirements.
_Avoid_: Level 2, program name

**Program**:
One scheduled run of a Program Type: a centre + venue + date range + assigned teachers + coordinators + a delivery language (Hindi, English). The thing volunteers mean when they say "we're running a program next week".
_Avoid_: Batch, event, run

**Program Status**:
Where a Program is in its life: Planned (dates fixed with centres, up to a year ahead) → Venue Confirmed → Staffed (Ishangas allocated and emailed) → Weblisted (published for registration; set manually by a person) → Completed. Cancelled is reachable from any state before Completed. Full staffing before weblisting is expected but not enforced — the system warns, not blocks.
_Avoid_: Stage, phase

**Session**:
A single day of a Program. A 3-day Program has 3 Sessions. Programs run 1–9 days; most are single-day, and 4–5 day programs are the common multi-day shape.
_Avoid_: Day, class

**Weblisting**:
Publishing a Program for public registration on the Foundation's site, producing an Event Link. Due 8 weeks ahead for IE/HY programs, 3 weeks ahead for Satsang and practice-correction programs.

### Teachers

**Ishanga**:
A trained volunteer who conducts non-Hatha-Yoga Programs. Holds a set of Trainings, one or more languages, a home centre, contact details, and active/inactive status. ~65 in the region today.
_Avoid_: Non-HY teacher, Sewaka (see open question), instructor

**Hatha Yoga Teacher (HYT)**:
A certified teacher for Hatha Yoga Programs. Certification is binary — any HYT can conduct any HY Program, with no levels. ~15 serve the region, several based outside it. A person may be both an HYT and an Ishanga.
_Avoid_: HY Ishanga, HY level

**Teacher**:
Collective term for Ishangas and Hatha Yoga Teachers when a rule applies to both (availability, invitations, reminders).

**Training**:
A qualification a Teacher has completed. Trainings come in four kinds: the **progression** (SPS → Satsang Ishanga → IE Ishanga), which cascades — a higher rung carries everything below it; **IE formats** (IEC, 4D, 7D, …), which say which IE Programs an IE Ishanga may conduct, from completion-only to all formats; **add-ons** (Guru Pooja, Shoonya Intensive), open only to IE Ishangas and granting specific extra Programs; and **HY certification**, standing on its own.
_Avoid_: Level, grade, "Trained For"

**SPS**:
The first rung of the progression. An SPS Ishanga corrects practices, answers participant questions in WhatsApp groups, and supports practice-correction sessions — they do not conduct Satsangs or IE Programs.

**Satsang Ishanga**:
The second rung. Qualified to conduct monthly Satsangs, and everything SPS covers.

**IE Ishanga**:
The third rung, qualified to conduct Inner Engineering Programs — either completion format only, or all formats, depending on the IE formats held. Only IE Ishangas may take add-on Trainings.

**Eligibility**:
Whether a teacher may fill a given Teacher Slot. Computed, never stored. Hard gates: qualification (HY Programs require an HYT; other slots require the slot's required Training) and language. Geography is a soft preference — nearby teachers sort first, but distant ones are never hidden, since teachers travel.

**Teacher Slot**:
One teacher position on a Program: a role (Conducting or Supporting) plus its own required Training. Today's schedule records one Conducting and one Supporting teacher per program; the model allows up to 5 slots. The Program Type carries a default slot template; each Program copies it at creation and coordinators may adjust for that run.
_Avoid_: Vacancy, opening, C/S Ishanga

### People & roles

**Person**:
One record per human (name, contact, WhatsApp number, timezone). Roles attach to a Person as separate facts, so contact details live in exactly one place. Organizational rule: the same person cannot be both a Teacher and a Program Coordinator.

**Regional Coordinator**:
One of the region's dedicated core volunteers who create Programs and run the assignment process. Responsibilities split by Program Category (separate owners for IE, HY, and Satsang) and by process stage (dates, venue, allocation, schedule emails, weblisting). The primary hands-on users of the system.
_Avoid_: Scheduler, admin

**Centre Coordinator**:
A standing role: the Centre Representatives responsible for a Centre (1–2 today, up to 3), plus a Logistic Contact. Receives reminders and lifecycle notifications for that Centre's Programs.
_Avoid_: Centre volunteer, centre in-charge, POC

**Program Coordinator**:
A per-Program appointment: 1–2 volunteers who handle logistics of one specific run. Not a permanent title. Receives the same reminders as the Program's teachers.
_Avoid_: Organizer, POC

**Volunteer**:
A person in a Centre's pool who does the on-ground work of a Program — setup, food, footwear, cleaning. Programs are fully volunteer-run; paid professionals are rare. The system keeps only a per-Centre directory; who volunteers for which program is not tracked.
_Avoid_: Helper, sevak

**Registration Counts**:
Per-Program figures supplied by the Foundation — registered, confirmed, dropout, no-show, attended, capacity. The region never receives participant names, so the system holds no participant records at all.
_Avoid_: Participants, registrations list

**Attendance**:
A headcount per Session, entered by a Teacher or Program Coordinator — how many people came each day. Not a per-person mark, because names are unavailable.
_Avoid_: Roll call, present/absent

### Places

**Region**:
A grouping of Centres — Delhi/UP for version one. The unit at which scheduling operates. Foundation-level rollout follows if the pilot succeeds.
_Avoid_: Zone, territory

**Centre**:
A geographic and organizational base belonging to one Region (Gurugram, Noida, Faridabad, Kanpur, East Delhi, SY Lucknow, SY Kashi, …). Has Centre Representatives and a volunteer pool. A Centre is not itself a place where a Program runs — Programs run at Venues.
_Avoid_: Location, sector, branch

**Venue**:
A specific bookable space where Programs run — a single hall, not a campus. Sadhguru Sannidhi alone has several (Aroopa Hall, Sadhana Hall, Shrine, New Hall, Devi Sannidhanam, Lawn). Belongs to exactly one Centre. Has an ownership (Property vs Hired), a cost basis (free or paid — hired venues can be free too), a hall capacity, a set of Facilities, and a Map Link.
_Avoid_: Hall, location, place

**Map Link**:
A link that opens a Venue in a maps app, pasted in from Google Maps' Share button. Carried on every Program Brief. Written addresses in this region are routinely ambiguous, and an Ishanga driving in from another city at five in the morning needs something to tap.
_Avoid_: Directions, coordinates, pin

**Venue Confirmation**:
The centre's agreement that a Venue is available for a Program — a distinct milestone, due 10 weeks ahead (3 weeks for Satsang). Tracked per Program as Awaited, Confirmed, Online, or Not Applicable.

**Property**:
A Venue the organization owns. Preferred by default when scheduling at its Centre. A Centre can have more than one.
_Avoid_: Our place, ashram

**Facility**:
One of a small catalog (~5–10) of physical specs a Venue can offer: hall, kitchen area, separate meditation room, etc. Program Types declare which Facilities they require.
_Avoid_: Amenity, spec

**Venue Suitability**:
Computed, never stored: a Venue suits a Program Type when it offers every required Facility and its hall capacity covers the expected participants. Replaces any manually maintained venue-approval checklist.

### Assignment workflow

**Invitation**:
A request to one specific teacher to fill one Teacher Slot — the "schedule email" of today's process, due 8 weeks ahead for IE/HY and 3 weeks for Satsang. Exactly one Invitation is outstanding per slot at a time. States: Pending → Accepted, Declined, or Expired.
_Avoid_: Request, offer, schedule email

**Shortlist**:
A ranked list of candidate teachers a coordinator prepares for a Teacher Slot. When an Invitation is declined or expires, the system proposes the next candidate and waits for one-click coordinator approval — teacher selection is sensitive, so the system never sends an Invitation without a human go-ahead.
_Avoid_: Queue, backup list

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
Date ranges a teacher has declared unavailable (holiday, travel), stored in this system — independent of their Google Calendar.
_Avoid_: Leave, time off

**Availability**:
A computed signal about whether a teacher can take a Program, layered by reliability: (1) existing Assignments — authoritative; (2) Blackout Dates — reliable if entered; (3) Google Calendar free/busy — optional bonus shown only when the teacher has connected a calendar. Never a hard filter: an unconnected calendar shows as "unknown", not "unavailable".

**Stage Deadline**:
The point by which a process milestone must be done, counted backwards in weeks from the Program's start: dates fixed ~1 year, Venue Confirmation 10 weeks, allocation 9 weeks, Invitations 8 weeks, Weblisting 8 weeks. Satsang and practice-correction programs run a compressed 3–4 week cycle. Programs are watched in buckets (>12 weeks, 10–12, 8–10, 6–8, 5–6, <5 weeks to start).
_Avoid_: SLA, due date

### Foundation systems

**ASAAN**:
The Foundation's central program system. Programs are marked Scheduled or Not Scheduled in it; the region tracks that as a milestone.

**Event Link**:
The public `isha.co` registration URL produced by Weblisting.

**IPRS ID**:
The Foundation's identifier used for venue/hall records, carrying the authoritative hall capacity.
