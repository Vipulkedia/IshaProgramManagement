# Roles and access

## Sign-in and identity

- Everyone signs in with their Google account (Isha domain).
- The email is matched against two lists: **Users** (staff and Center POCs) and **Ishangas**.
- A person can be in both lists and chooses which view to use.
- Staff roles: `SystemAdministrator`, `RegionalCoordination`, `Scheduling`, `CenterPOC`.
  One user can hold several.

## Scope (who sees which data)

| Who | Scope |
| --- | --- |
| System Administrator | All regions. Region selector on every screen. |
| Regional Coordination, Scheduling | Their assigned regions. |
| Center POC | Their assigned centers (each must be in one of their regions). |
| Ishanga | Their own record and their own region. |

Personal data is visible only within these scopes (NFR-05).

## What a Center POC never sees

Availability, drafts, waiting requests, declined assignments, or other centers. They see
only **confirmed** Ishangas for their centers, with contact details.

## Permissions

| Action | Ishanga | Center POC | Regional Coordination | Scheduling | Administrator |
| --- | --- | --- | --- | --- | --- |
| Offer, mark away, accept, decline | Own | — | — | — | — |
| Share and edit own feedback | Own | — | — | — | — |
| See confirmed schedule | Own seva | Own centers | Region | Region | All |
| Create, import, edit, cancel programs | — | — | — | Region | All |
| Change a program's requirements | — | — | Region | Region | All |
| Draft, place, move, send, remove | — | — | — | Region | All |
| Add/edit Ishangas, status, notes, mark experienced | — | — | Region | — | All |
| Review and flag feedback | — | — | Region | View only | All |
| Mark attendance (Did not attend) | — | — | Region | Region | All |
| Email selected Ishangas (hand-sent templates) | — | — | Region | Region | All |
| Settings, users, audit log | — | — | — | — | All |

What an Ishanga can edit on their own record: phone, email, additional centers (own region
only), personal commitment (not below the regional minimum).

Note: the Scheduling Team **approves** (sends) schedules. There is no separate approver.

## Menus by role (V4)

| Role | Menu |
| --- | --- |
| Scheduling Team | Today, Schedule, Programs, Ishangas, Availability, Feedback, Calendar, Reports, Emails |
| Regional Coordination Team | Home, Ishangas, Feedback, Schedule (view only), Programs, Availability, Calendar, Reports, Emails |
| Both of the above | Home, Today, Schedule, Ishangas, Feedback, Programs, Availability, Calendar, Reports, Emails |
| System Administrator | Home, Schedule, Ishangas, Feedback, Programs, Availability, Calendar, Reports, Emails, Settings, Users, Audit log |
| Satsang or SPS Ishanga | Home, Availability, My seva, Me; under More: Feedback, Calendar, Emails |
| Center POC | Home, Calendar, Emails |

On a phone, the first four menu items sit in a bottom bar; the rest go under More. Staff can
press ⌘K anywhere to search for an Ishanga or a program.

## Demo personas in the prototype

Useful only to understand the prototype; all fictional.

| Persona | Roles |
| --- | --- |
| Anjali Bhatia | Scheduling + Coordination, Delhi and UP |
| Rohit Malhotra | Coordination |
| Karthik Subramanian | Scheduling, Chennai |
| Meera Krishnan | Administrator |
| Priya Sharma, Vikram Singh, Neha Agarwal | Satsang Ishangas |
| Rahul Verma, Kavita Joshi | SPS Ishangas |
| Sanjay Gupta | Center POC |

**Our system:** we have logins with roles (staff, centre representative, teacher) and
centre-scoped access. Our full-time teachers belong to a region, not a centre; part-time
teachers have a home centre. That matches their region → home center model for Ishangas.
