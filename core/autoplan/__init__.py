"""Auto-scheduling part-time Ishangas (docs/part-time-ishanga/13-auto-scheduling-plan.md).

Most part-time work falls on dates known ahead: the Monthly Satsang on the 1st Sunday,
Practice Correction on the 3rd, Ekadashi Sadhana on the Ekadashi days. So the system
plans it: it makes the dates, picks the people by clear rules, and the PT scheduling
coordinator looks it over and presses Send. Each part-timer then sees their next three
months and answers Yes, No, or asks for a centre change. The coordinator steps in only
when somebody says No, stays silent, or asks for something the system cannot solve.

The plan is made of ordinary programs, seats and *draft* invitations, so everything
else in the app sees it without special cases. The modules:

- :mod:`.rules`     every number the coordinator can change, with its starting value.
- :mod:`.calendar`  Ekadashi dates and festivals, from Isha's and Google's calendars.
- :mod:`.months`    making a month's programs, and flagging festival clashes.
- :mod:`.people`    what the picker knows about each person: caps, minimums, rotation.
- :mod:`.picker`    filling the seats, and the replacements offered after a No.
- :mod:`.answers`   Yes, No, centre changes and swaps, "I'm ready to conduct".
- :mod:`.sending`   sending a month, by hand or by itself.
- :mod:`.alerts`    reminders, the 3-week deadline, and the coordinator's messages.
- :mod:`.today`     the coordinator's rows on the Today page.
"""
