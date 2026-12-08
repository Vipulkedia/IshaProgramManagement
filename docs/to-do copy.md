# Process flow — how a program moves from "added" to "done"

This is the whole journey of one program, step by step. Each step says who does it
and what the system does on its own.

# Roles and access defined:
1. Admin (all access): admin should be able to create access logins for specific people as per his requirements for e.g., access for create and/or view and/or edit and/or delete for specific program type or all programs and for specific or all centres, one example of a access that could be assigned: Support program scheduling (only access to add sadhana support programs and everything related to these programs including staffing and reminder Emails etc., no other program access)
admin should have the access to set default session timings for each day for each program type, which can be pre-populated once a given program is scheduled, but can be changed for specific program only by an admin or a centre representative
also admin should have the ability to control for each program type whether or not the class rep. can edit the session timings
2. Staffing coordinator (Staffing and front-end)
3. Teacher access (mark their blackout dates if they are full time, mark their availabile dates if they are part time) - and see the details of their past and upcoming programs along with staffing and other details of the program, date selection of blackout dates and available dates should be very dynamic - from and to, or specific dates or bulk dates and equally easy to change/modify given dates
4. Centre reps access: detailed access guidelines defined below


Another branch to think about: 

*PENDING: The moment the sadhana support programs are scheduled, this 3 months forward schedule should go to a specific set of teachers i.e. SPS and Satsang Ishangas so that they can choose as per their availability*


the program's status (Planned, Venue confirmed, Staffed,
Weblisted, Completed, Cancelled) 

In the program status above, the second and third stage can happen before each other. for e.g. for a program after planned, we could staff it and venue confirmation comes later and vice versa.
Additionally, while adding a program, if we are marking a specific venue then the program status should automatically update to "Venue confirmed", and later on the moment we add venue, the program status should update. Essentially, system should be smart so that the program status should be updated automatically. for e.g. if a program was weblisted and once the last date of the program is over, this program should automatically be marked as completed.

Deadlines count back from the program's start date. Two sets of deadlines are used:

| Step | Long programs (IE, HY, Advanced, Training) | Short programs (Satsang, Sadhana Support, Devi, Nurturing, Outreach, Events) |
|---|---|---|
| Dates fixed with centres | 52 weeks before | 12 weeks before |
| Venue confirmed | 10 weeks before | 4 weeks before |
| Teachers chosen | 9 weeks before | 3 weeks before |
| Invitations sent | 8 weeks before | 3 weeks before |
| Weblisted | 8 weeks before | 3 weeks before |

*The moment a teacher is chosen, the invites should automatically go to him, why is invitation a separate step?*

The region watches programs in groups by time left: more than 12 weeks, 10–12, 8–10,
6–8, 5–6, and under 5 weeks.

---

## 0. Before any program: set up the catalog (once per program type)

**Who:** the regional coordinator and the data steward.

Each program type (IEW, Surya Kriya, Monthly Satsang…) needs:
- **Teacher slots**: how many teachers, their role (conducting or supporting), and the
  training each one needs.
- **A default language.**
- **Which training it needs**, confirmed. Types marked "To Be Reviewed" are still waiting
  on this.
- **Stage owners**: who is in charge of each step for that kind of program.

Without these, a new program has no slots to fill and nobody gets the deadline alerts.

Teachers also need to be on the roster, with their trainings, languages and an email.
Each one should link their Telegram once (open their link, press Start).

*Note: We have to have default teacher slots for each type of program, we need not manually add teacher slots for each program. The default slots for each program type can be setup in the admin access*

## 1. Add the program

**Who:** the data steward, in Admin → Programs → Add program.

They pick the program type, centre, dates and language. The venue can wait.

**The system then does this on its own:**
- Makes one day entry for each day of the program.
- Makes the teacher slots, copied from the program type.
- Makes the five milestones in the table above, each with its due date.

 Each centre already has **centre coordinators** (the centre representatives and a logistics contact). Both groups get the reminders later.

**Status:** Planned.

*We need to add a view for bulk scheduling of programs, which can be used by admin or any specific individual that the admin defines and provides access as explained above, this view becomes necessary because manually adding a recurring program for each centre doesn't make sense, so this view should allow the user to add a particular program like "Monthly Satsang" for e.g. for as many centres as they would like, they just have to check mark the centres (just an idea on view, but use your brains).* 

## 2. Edit dates as required and confirm the venue

**Who:** the regional team and the centre representatives.

The centre agrees the dates and books a hall. The hall must have what the program needs
(room size, kitchen, a separate room, and so on). Someone marks each milestone **done**
on the program's page. The "What's due" board shows what is late and whose job it is.

**The system on its own:** warns the stage owner 7 days before a milestone is due, then
once a week while it is late.

**Status:** Venue confirmed (set by a person).

*This step should actually happen as below:

The moment a program is added without a venue then it is defintely something that should be the top priority of the centre representative, and the CR should get regular reminders (atleast once a week, this frequency can increase as the program is closer) on both Email/Telegram that venue confirmation is pending"

Frequency of all kinds of reminders across this program management system should be configurable by the admin

# We will also create a login for Centre representatives, and they should have the ability to look at their own centre alone, nothing else, they should be able to see upcoming programs, should have accses to add/edit the below details to a program:
1. Program language (edit)
2. Program start date and end date (edit)
3. Program venue address (add)
4. Program venue google maps location link (add)
5. Venue hall capacity (add)
6. Date of Enrolment meeting planned with volunteers (add)
7. Program coordinator 1 Contact Number
8. Program coordinator 2 Contact Number
9. Support Email ID (Email ID of centre)
10. Session timings for mainly Hatha Yoga programs (because the timings for these programs are not fixed)


## 3. Choose teachers (the shortlist)

**Who:** the staffing coordinator (a new role yes, add this, this role will have staffing acceses) and admin (ofcourse), on the Staffing screen.

For each empty slot, the system lists teachers who have the right training and language.
It puts the best fits first: free on those dates, not already asked, nearby, and not
already busy with lots of programs. People far away are still shown, because teachers
travel. The coordinator picks and ranks a few names.

"Free on those dates" uses what the system knows: programs they are already on, and
dates they have marked as away (teachers can send `/away` to the Telegram bot).

*Important update:
For full-time teachers, they should be able to provide their blackout dates when they login to the portal and the part-time teachers should be able to provide their availability dates*

## 4. Invite teachers, one at a time

**Who:** the coordinator presses the button (I hope this means the moment the coordinator fills a slot, the invite goes out, filling a slot is an invitation). The system does the rest.

- One teacher gets an invitation for one slot. Only one invite is open per slot at a time.
- It arrives on Telegram and Email (with Accept / Decline buttons)
- No answer? A nudge on day 3 and day 6. On day 7 it expires. (should be configurable by admin)
- The deadline is never later than 2 days before the program. (configurable)
- If they decline or it expires, the system suggests the next name. **A person must
  press the button again.** It never invites anyone by itself. (Staffing coordinator and admin should get an email when a teacher declines or is not available)
- Answers given by phone can be typed in by the coordinator.
- A coordinator can take back an invite they sent by mistake.

When a teacher accepts, they are **assigned** to the slot. The milestones "Teachers
chosen" and "Invitations sent" are marked automatically once done.

**Status:** Staffed (set automatically, once every slot is filled).

## 5. Weblist it and record it in ASAAN

**Who:** a person, by hand. The system does not talk to the website.

- The Foundation lists the program on its site. That gives a public link (isha.co).
- A person marks the program **Weblisted**, fills in the **date it was weblisted**, and
  pastes in the **public link**.
- A person also marks whether the program is **Scheduled in ASAAN** (the Foundation's
  central program system).

**The system on its own:** once the weblisted date is filled in, it tells the assigned
teachers and coordinators, with the public link.

**Status:** Weblisted (set by a person).

Message templates: So for each type of communication i.e. messages/invitations/reminders, there should be a configurable message template (a certain way of greeting, other warm content) available to the admin so that he can configure the template, however variables (name, program venue, date etc.) will be filled in automatically

These message templates should be configures for Email, Whatsapp and Telegram, if one standard message template won't work on all three, then we can have separate templates, as we would want to keep the Whatsapp and Telegram communication effective using icons/emojis as relevant


## 6. Send the program brief (final staffing check, this should also be part of the configurable message templates)

**Who:** a coordinator presses **Circulate the brief**. Or it goes out on its own a set
number of days before the start, if that setting is on (it is off for now).

Everyone involved gets the same card: dates, centre, hall, address, map link, and every
person's role and phone number. Each person presses **Confirm**, or reports a problem.
Every copy updates when anyone answers, so all of them see who has confirmed. 

## 7. Reminders before the program

**The system on its own:** reminds the teachers, program coordinators and centre
coordinators 28, 14, 7, 3 and 1 days before the first day. (configurable with on/off switch as well)

Teachers can also send `/schedule` to the Telegram bot to see what is coming up.

## 8. Run the program and record numbers

**Who:** the teacher or the program coordinator.

- Enter a headcount for each day. No names, just a number.
- Enter the registration numbers the Foundation sends (registered, confirmed, dropped
  out, no-show, attended).

**Status:** Completed (set by a person).

---

## Things that can happen at any point

- **Cancel:** a program can be cancelled at any step before Completed.
- **Dates change:** save the new dates. Open milestones move to match. New days are
  added. Extra days must be deleted by hand.
- **A teacher drops out:** mark their assignment as withdrawn (don't delete it). The slot
  is empty again, so go back to step 3.
- **Venue or teacher changes after the brief went out:** press Circulate again. Everyone's
  card updates. Nobody gets a second message.

  When a program is added and a certain teacher slot is filled and accepted, later once the program is deleted for some reason or the dates are changed, then the teacher schedule should also  refresh accordingly so that the same teacher can be booked when adding the program again

---

## Still to decide or build


- ~~**Warning when weblisting a program with empty slots.**~~ Built: ticking the
  weblisting milestone with seats still empty shows a "Heads up" warning.
- **Suggesting a suitable hall.** The rule exists, but there are no venue records yet.
- **WhatsApp.** Indefinitely postponed
- **Data still to fill in:** slot templates, default languages, stage owners, venues,
  map links, and emails for 14 teachers. Until then, steps 0–4 have little to work with.
