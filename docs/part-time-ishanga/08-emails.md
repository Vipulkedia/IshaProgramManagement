# Emails

Every email has a button: **Open Ishanga portal** (to Ishangas) or **Open in the app** (to
staff). Every send is logged. Templates are editable by the administrator; placeholders in
`{braces}`. Nothing is sent to one Ishanga twice in a day.

## System emails

| Template | Fired by | To | Copied to | Button |
| --- | --- | --- | --- | --- |
| Assignment for acceptance | Send, or Ask directly; a move request adds where they move from | Ishanga | — | Ishanga portal |
| Acceptance reminder | Daily job after 2 days, or Remind by hand | Ishanga | — | Ishanga portal |
| No response alert | Daily job after 5 days | Scheduling Team | Coordination, Center POC | App |
| Assignment declined | Decline, or withdrawal > 7 days ahead | Scheduling Team | — | App |
| Emergency change | Withdrawal ≤ 7 days ahead | Scheduling Team | Coordination, Center POC | App |
| Schedule confirmed | Program fully accepted with requirements met, or "Email schedule" | Accepted Ishangas | Center POC (Coordination for online) | Ishanga portal |
| Schedule change | Removal, withdrawal, replacement or move of an accepted Ishanga | Accepted Ishangas | Center POC | Ishanga portal |
| Monthly schedule | Calendar → "Email monthly schedule" (one per center) | Center POC | Confirmed Ishangas | Ishanga portal |
| Program cancelled | Cancel program | Assigned Ishangas | Center POC | Ishanga portal |
| Feedback reminder | Daily job on days 1, 3, 7, or Remind by hand | Ishanga | — | Ishanga portal |
| Feedback escalation | After the last reminder | Coordination | — | App |
| Availability reminder | Scheduler's "Send reminder" (manual only) | Ishanga | — | Ishanga portal |

## Hand-sent templates

Admins can add templates marked "sent by hand". Coordinators and schedulers select Ishangas on
the Ishangas page (or Availability page) and send one. Seeded example: "Thank you for the year".

## Sample wording (prototype)

All open with "Namaskaram {name}," and close with "Pranam, {region} Scheduling Team" (or
Coordination Team).

- **Assignment for acceptance** — "Please confirm: {program} on {date}". "You have been
  scheduled as {role} Ishanga for {program} at {place} on {date}. {setup} Please accept or
  decline … within {days} days." Satsang Ishangas on a satsang get "Setup is on {day before}
  afternoon." A move adds "Accepting moves you from … ; until then you stay there."
- **Availability reminder** — "{count} programs are waiting for your answer … You can offer any
  time until two weeks before each program; offering early helps the team plan."
- **Schedule confirmed** — lists each confirmed person as "Role: Name (Category Ishanga) phone".

**Our system:** we send by email and Telegram (WhatsApp pending), with editable message
templates on a Settings screen, invitation deadlines, and reconfirmation requests.
