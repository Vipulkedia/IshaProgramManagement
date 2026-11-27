# Open questions, gaps and inconsistencies

## A. The source team's own unconfirmed assumptions

| # | Assumption | Where it matters |
| --- | --- | --- |
| A1 | A webinar needs one Conducting Satsang Ishanga | Program types |
| A2 | Observing and Monitoring count towards the in-person expectation (prototype counts them) | Progress |
| A3 | Online activities have no feedback form | Feedback |
| A4 | Newly trained = trained within a year **and** no completed Conducting/Supporting assignment | Draft, pool, Ishangas list |
| A5 | Seats for programs already sent, or within 14 days, are asked directly, not drafted | Schedule desk |
| A6 | Availability reminders are sent by a scheduler, not automatically | Availability |
| A7 | For someone in both Scheduling and Coordination, Home comes first, Today second | Navigation |
| A8 | Removing coverage sections also removed the eight-week strip on Today | Today |

## B. Known gaps (from their handover)

- The prototype holds only ~226 of 580 centers. Full list is in the Excel (see 10-reference-data.md).
- The User Guide predates V4 (still says Pulse, People, Plan, Program Coordinator).
- The person asked to move in the demo has no persona; their request is visible only in Emails.

## C. Inconsistencies we found (documents vs prototype, or within the design)

| # | Issue |
| --- | --- |
| C1 | **Languages.** A settled decision says "an Ishanga can support in a language they cannot conduct in", but the data model has a single language list per Ishanga, and the prototype applies the language check to every role. There is no way to record "can support in X but not conduct in X". |
| C2 | **Ratio minimum.** Docs: Supporting = ⌈participants ÷ 30⌉. Prototype: at least 1, even with 0 participants. |
| C3 | **Practice correction.** Decision says "1 SPS"; the type allows Satsang Ishangas too. Unclear whether a Satsang Ishanga alone is acceptable. |
| C4 | **Darshan.** "Set per program", but the type default is 0, so an unset Darshan never shows as short. |
| C5 | **Progress counts differ.** In-person progress counts Awaiting acceptance (not yet agreed); online progress does not. |
| C6 | **Program state names.** Docs: Short / Not scheduled / Draft / Waiting / Confirmed / Done. Prototype adds "Open" (nothing required, nothing placed) and older code uses "Partly confirmed". |
| C7 | **Leftover quarters.** Availability windows by quarter were dropped in V3, but quarter definitions remain in code and reports still filter by quarter (fine for reports; just not for availability). |
| C8 | **Time zone.** All timestamps are Asia/Kolkata, yet the design covers overseas regions (Americas, Europe, APAC). |
| C9 | **One category per Ishanga.** Satsang or SPS, never both. If Satsang Ishangas also hold SPS training, the model can't show it (it doesn't need to for eligibility, since Satsang can fill any Supporting seat — except Step 7 proctoring, which is SPS only). |
| C10 | **Step 7 proctoring is SPS only**, so a Satsang Ishanga can never do it, even though Satsang Ishangas fill every other Supporting seat. Worth confirming this is intended. |
| C11 | **"Did not attend"** exists but nothing says whether it affects progress, ranking or the "quiet" list. Prototype: it simply stops counting (only Completed counts). |
| C12 | **Pincode mapping** is supplied but no rule or screen uses it. |
| C13 | **Withdrawals list** window is "recently" in the docs, 120 days in the prototype. |

## D. Questions for us (to settle before brainstorming integrate vs separate)

1. **Sadhana Support vs this design.** We already let SPS and Satsang Ishangas pick Sadhana
   Support dates (our open call). Is Sadhana Support the same thing as their "Practice
   Correction Session", or something else?
2. **Same people?** Are our 63 part-time teachers in Delhi/UP the same pool as their Satsang
   and SPS Ishangas for Delhi and UP?
3. **Scope.** Are we only ever thinking about Delhi and UP, or would this need to serve every
   region, as their design does?
4. **Status of their project.** Has the organisation approved this design, and is the IT team
   already building it on Google Apps Script? Who decides integrate vs separate?
5. **Center names.** Which list is the truth — theirs (Gurgaon, Varanasi, one Lucknow,
   Moradabad, North West Delhi, Pitampura) or ours (Gurugram, Kashi, four Lucknows)?
6. **Online activities.** Webinars, WhatsApp groups and Step 7 proctoring are not in our
   system. Who runs these today, and are they part of what we would take on?
7. **Engagement targets.** Is "6 in person a year and 1 online a month" a real organisation
   rule today, or a proposal from this design?
8. **Satsang feedback form.** Is the existing Google Form still in use, and who reads it today?
