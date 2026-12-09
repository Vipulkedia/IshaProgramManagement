# Context

## The problem

Part-time Ishangas are volunteers trained to conduct or support satsangs and practice
sessions. Unlike full-time teachers, who are always available, part-time Ishangas fit seva
around their lives. Two things matter:

1. **Fill every seat fairly.** Each month every center runs satsangs, practice correction
   sessions and more, and each needs the right Ishangas.
2. **Keep part-time Ishangas engaged, and watch their activity.** Each is expected to do a
   minimum amount of seva a year. Someone who goes quiet should be noticed and contacted.

Today this runs on spreadsheets and messages. The design replaces that with one tool where
each person has one place for their part of the work.

## What the tool covers

Region by region, in India and overseas:

- **Availability** — Ishangas say which programs they can support, and which days they are away.
- **Scheduling** — schedulers place Ishangas into seats, fairly, and send requests.
- **Acceptance** — Ishangas accept or decline; withdrawals close to the date are emergencies.
- **Schedule communication** — the confirmed schedule goes to the Ishangas and the Center POC.
- **Feedback** — after a satsang, each Ishanga who conducted or supported fills a form;
  coordinators read and act on it.
- **Engagement tracking** — progress against yearly/monthly expectations; lists of who is
  behind, quiet, newly trained or recently withdrew.

## Out of scope (settled)

- Ishanga training itself.
- The setup coordinator who is not an Ishanga (not a user).
- The IE Ishanga (ignored).
- Full-time teachers (the whole tool is about Satsang and SPS Ishangas).

## Who uses it

| Who | Their job in the tool |
| --- | --- |
| Satsang or SPS Ishanga | Offer availability, mark away days, accept or decline, share feedback, see their year |
| Scheduling Team | Fill every seat fairly each month; handle emergencies, shortfalls, silent replies |
| Regional Coordination Team | Look after the people: who is behind or quiet, feedback, the Ishanga records |
| Center POC | See who is coming to their center, with phone numbers; get schedule emails |
| System Administrator | Settings, program types, email templates, users, audit log; all regions |

One person can hold several roles (commonly Scheduling + Coordination together). A person
can be both staff and an Ishanga, and chooses a view. Details in 03-roles-and-access.md.

## Shape of the organisation (settled)

- Two levels only: **region → center**. No other hierarchy.
- An Ishanga belongs to **one region** and supports only programs there.
- An Ishanga has a **home center** and may add **additional centers** from the same region.
- Staff are scoped to regions; Center POCs to specific centers.

## Platform (their plan)

Google Apps Script web app, data in a Google Sheets workbook (one sheet per table), Google
sign-in restricted to the Isha domain, MailApp for email, a daily job at 07:00 for reminders
and alerts. They say the prototype's code is for demonstration only; the build should keep
the **behaviour and visual language, not the code**.

## How the design evolved

| Version | Change | Driven by |
| --- | --- | --- |
| V1 | First full prototype: list/drawer/modal screens for every role; Satsang feedback form copied from the existing Google Form | Requirements doc, form screenshots, 31 answered questions |
| V2 | Redesigned around each person's job: "Today" queue for schedulers, plan board with seat circles, coordinator home, feedback reading room, phone-first Ishanga screens, undo, ⌘K search | Varun: "make the whole UX clear and supportive" |
| V3 | Scheduling desk (one month × one program type) with an Ishangas panel, drag-and-drop and moves; **availability without fixed windows** (14-day cutoff, "possibly available"); admins can add program types and templates; buttons in emails; wording rules | Team feedback document ("Scheduling App Feedback") |
| V4 (current) | Renames: Pulse → Home, People → Ishangas, Plan → Schedule, Program Coordinator → **Center POC**; Year/Month filters on Programs; coverage sections removed from every Home | Varun |

Note: earlier versions had **quarterly availability windows** (open/close dates per quarter).
V3 dropped them. Traces remain in the prototype code (a QUARTERS list, quarter-based
reports). Treat windows as gone.

## Next steps they had planned (as of 3 Oct 2026)

1. Confirm or correct the open assumptions.
2. Load the full center master (the prototype has only ~226 of 580 centers).
3. Update the User Guide for V4.
4. Review the prototype with the team again, especially the Schedule desk and moves.
5. Hand the documents to IT; agree the Apps Script structure, triggers and deployment.

## Online links the source team used

| Item | Link |
| --- | --- |
| Prototype (V4) | https://claude.ai/artifact/WdW2vqHDdd9UMbLj8B8inu |
| Data Schema | https://claude.ai/code/artifact/1cc4bc2a-039e-48d2-8e9d-dc90e2ce4621 |
| Design and Functional Logic | https://claude.ai/code/artifact/17d6a94b-c23a-4f47-b0fb-0554ecb4af74 |
| Requirements and User Stories | https://claude.ai/code/artifact/cf8af4f8-1e9b-4bef-9c58-e8ccd5fb78a2 |
| User Guide (V3; outdated names) | https://claude.ai/code/artifact/5aad109d-7b55-427c-97f9-cc45ff7d2158 |
| Original requirements | https://docs.google.com/document/d/1g4_JQPmctVaMfNJ2czk0L84-6-SS0sX8otUqPrcjLFE |
| Center and region master | https://docs.google.com/spreadsheets/d/1lShp7OWhp-TDTG8XHi2jtOaCzud9WH0Q2XiREKpNXHo |

We have not read the User Guide or the original requirements doc; only the files in the folder.
