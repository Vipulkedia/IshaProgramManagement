# Glossary

Terms as the source design uses them. **Our system:** notes show the nearest concept in our
program management system, for the later integration discussion.

## People and categories

| Term | Meaning |
| --- | --- |
| **Ishanga** | A trained volunteer who conducts or supports programs. In this design, always part-time. |
| **Satsang Ishanga** | Category trained to conduct satsangs. Can fill Conducting **or** Supporting seats. |
| **SPS Ishanga** | Category trained for practice support. **Never conducts.** Fills Supporting seats only. |
| **Category** | Satsang or SPS. One per Ishanga. Decides which roles they can fill. |
| **Newly trained** | Trained within the last 365 days **and** has never completed a Conducting or Supporting assignment, **and** a coordinator has not marked them experienced. Can only Observe, never Conduct. |
| **Experienced (override)** | A coordinator's switch that clears "newly trained" early. |
| **Active / Inactive** | Ishanga status. Inactive Ishangas cannot be placed. A status change carries a note. |
| **Home center** | The Ishanga's main center. Must be in their region. |
| **Additional centers** | Other centers in the same region they are willing to support. |
| **Personal commitment** | An Ishanga's own target, if higher than the region's minimum. Cannot be lower. |
| **Scheduling Team** | Staff who place Ishangas and send requests. Scoped to regions. |
| **Regional Coordination Team** | Staff who look after the Ishangas as people, and feedback. Scoped to regions. |
| **Center POC** | Point of contact at a center. Sees who is confirmed for their center. Formerly called "Program Coordinator". |
| **System Administrator** | Sees all regions; settings, users, audit. |
| **Setup coordinator** | A non-Ishanga who arranges setup. Not a user (out of scope). |

**Our system:** Ishangas are `Teacher` records with `commitment = part_time`; category comes
from trainings (`SPS`, `Satsang` are training rungs). Our "Ishanga vs teacher" wording rule is
decided by trainings. The Center POC is close to our centre coordinator / centre
representative.

## Roles on a program

| Role | Meaning |
| --- | --- |
| **Conducting** | Leads the program. Satsang Ishangas only, never newly trained. |
| **Supporting** | Supports the program. Satsang or SPS Ishangas (some types SPS only). |
| **Observing** | A newly trained Ishanga attends to learn. Open on every program; no requirement. No feedback. |
| **Monitoring** | An experienced Ishanga observes a newly trained one. Open on every program; no requirement. No feedback. |
| **Practice support** | Inside the Satsang feedback form: a Supporting Ishanga who also helped with practice corrections answers extra questions. Not a separate role. |
| **Setup** | Satsang Ishangas on a Monthly Satsang also attend setup the **day before**. Bundled with the satsang, not a separate assignment. |

## Programs

| Term | Meaning |
| --- | --- |
| **Program type** | A kind of program (Monthly Satsang, Practice Correction Session, …). Sets staffing, counting, feedback. See 04-program-types.md. |
| **Kind** | Program or Activity. Activities are ongoing online things (WhatsApp groups, proctoring). |
| **Mode** | In Person, Online, Streamed. Online has no center. |
| **Program status** | Confirmed, Completed, Cancelled. Set by staff (and nightly job for Completed). Not the same as the scheduling state. |
| **Program state** | Computed scheduling health: Not scheduled, Draft, Waiting, Short, Confirmed, Done, Cancelled (and Open — see 06-data-model.md). |
| **Requirement** | Minimum number of Ishangas a role needs on a program. From the type, a participant ratio, or a per-program override. |
| **Seat** | One required (or optional) place for a role on a program. Drawn as a circle. |
| **Short** | A sent program whose active count for a role is below its requirement, or has an open emergency change. |
| **Schedule tab** | Which tab on the scheduling desk a type appears under. Some online types share a tab. |

## Availability

| Term | Meaning |
| --- | --- |
| **Offer** | An Ishanga says "I can support this program." Per program. |
| **Away day** | An Ishanga blocks a whole day. Clears their in-person offers on that day. |
| **Offer cutoff** | Offers can be made or withdrawn until 14 days before the program (configurable). |
| **Not answered yet** | No offer, not away, and the cutoff has not passed. |
| **Possibly available** | No offer, not away, and the cutoff **has** passed. Only a scheduler can place them. |
| **Programs needing your answer** | Programs in the next 6 weeks (42 days) open to the Ishanga with no answer yet. |

## Scheduling

| Term | Meaning |
| --- | --- |
| **Draft** (status "Suggested") | A placement the Ishanga cannot see yet. |
| **Draft from offers** | Automatic placing of everyone eligible who offered, for one month and type. |
| **Send / Approve** | Turns a program's drafts into requests; emails each Ishanga. Program by program, or all drafts for a month and type after a preview. |
| **Ask (directly)** | Places someone straight into "Awaiting acceptance" with an email; used when the program is already sent, within 14 days, or replacing someone. |
| **Waiting** (status "Awaiting acceptance") | Request sent, no reply yet. |
| **Confirmed** (status "Accepted") | The Ishanga accepted. |
| **Move / Ask to move** | Placing someone who is already waiting or confirmed elsewhere on an overlapping day. They get a new request and stay where they are until they accept. |
| **Manual override** | Placing someone outside a *soft* rule (away that day, outside their centers). Needs a reason. |
| **Emergency change** | An accepted Ishanga withdraws within 7 days of the program. |
| **Released** | An assignment ended because they were replaced, moved, or the program was cancelled. |
| **Removed** | A scheduler took someone off. Needs a reason (except for drafts). |
| **Did not attend** | Set by staff after a Completed assignment; reversible. |
| **Pool / candidate pool** | Everyone in the region for one seat, grouped and ranked. |
| **Fairness order** | How candidates are ranked. See rule R-30 in 05-rules.md. |

## Expectations

| Term | Meaning |
| --- | --- |
| **In-person expectation** | Default 6 in-person engagements a **year** (or per half-year), any role. |
| **Online expectation** | Default 1 online activity a **month**. |
| **Progress** | Count towards the target. Includes upcoming accepted and waiting assignments, not just completed. |
| **Behind** | Progress (done + upcoming) below target. |
| **Quiet 90+ days** | Last volunteered over 90 days ago (or never), nothing coming up, and not newly trained. |
| **Last volunteered** | End date of their latest Completed assignment. |

## Wording rules (settled)

- "center", not "centre"
- "schedule", not "roster"
- "supports" or "available for", not "serves"
- "volunteered", not "served" ("last volunteered")
- "Center POC", not "Program Coordinator"
