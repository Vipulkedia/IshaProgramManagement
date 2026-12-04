Comprehensive Yoga program management system

I volunteer at a non-profit that runs 100+ yoga programs a week across teachers, venues, participants, centres, globally. I need you to design a comprehensive database management system for this and ofcourse suggest what platform and tools should we use to make this happen

core problems:

1. Teacher scheduling: Right now, matching teachers to programs, getting their confirmation, and sending reminders is manual. I want a system where:

A program needs a teacher or multiple teachers (upto 5), 1 leading teacher and other supporting teachers → how I desire with my limited understanding - I get a global view of teacher availability (based on their Google Calendar) filtered to only teachers eligible for that specific program 
The selected teachers gets notified (Email + a chat app) and has about a week to respond.
If they accept: done, reminders get scheduled automatically.
If they decline (or don't respond after reminders): I pick another teacher, and the cycle repeats.
The teacher should be able to see his schedule both through his calendar and a chat bot, for e.g. if they type /schedule, then all upcoming programs lined up for them should appear
Both the teacher and the program coordinating volunteers (upto 2-3)  (who may not be the same as the centre volunteer (mostly 1, upto 2-3)) get automatic reminders x days and x day before the program and when the status turns "weblisted", so there is lifecycle of a program from inception (decision) to weblisting and then actual completion.

2. 2nd one is an obvious problem that although I would say we largely have the data but it is not organized, it is all dumped in a google sheet that we are managing to hold together

Data model:

The data model has 6 to 7 interconnected entities that I can think of but I am a non-technical novice, you are the one I am looking upto to suggest the ideal data structure and schema which is robust and highly scalable yet not too complicated:
a) Programs are the anchor — everything else exists because a Program needs a session run. Programs have two levels: Level 1 is a broad type (e.g., Hatha Yoga, Sadhana Support, Regular Practice), Level 2 is the specific program name within that type. Each program has a minimum required teacher level.
b) A program can be a one day program or a run into multiple days, hardly any program is of greater than 10 days
c) we want to store day wise atttendance of each participant of a program
2) Teachers are of broadly two types: "Hata Yoga" and "Non-HY". A teacher can also be eligible for both Non-HY and Hata yoga, if a teacher had done Hata yoga certification. But Non-HY Teachers have an overall level — L1, L2,L3, L4 to L7 (can vary) — where higher levels can teach anything at or below their level (cascades downward: an L3 can teach L1/L2/L3 programs, an L1 can only teach L1 programs).  Teachers have a home timezone, a Google Calendar, contact info, an active/inactive status, and blackout dates for known unavailability beyond their live calendar.
3) Centre is essentially a geographic location where there is a presence of a set of volunteers who make things/programs happen and each centre has one or max 3 centre coordinator/coordinators. we may or may not have a property in that centre.  if we have property then wonderful we decide easily which programs to conduct at the property, but in centres where we do not have property we have to hire venue for programs.
4) Must be noted that just like a venue, our own property have constraints as to which programs and how many participants can it accomodate (hall capacity).
5) Venues are either free or paid, and have a fixed checklist of which Program types they're approved to host because certain programs requires a specific set of specs e.g. hall capacity.
- Program tie one Program + one Venue + one centre + one or two program coordinator + one date/time + one/2/3/4/5 assigned Teacher together
6) maybe an assignment table not sure

Current infra: The non-profit is on Google suite and uses Oddo ERP, and budget is always an issue as we are a non-profit but if the productivity improvement exceeds the cost then never mind