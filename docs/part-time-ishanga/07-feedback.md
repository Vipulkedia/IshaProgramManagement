# Feedback

## Who fills what

| Program's feedback form | Who fills it | What |
| --- | --- | --- |
| **Satsang** (Monthly Satsang only) | Every **Conducting** and **Supporting** Ishanga whose assignment is Completed | Common questions, then their role's section; Supporting Ishangas who gave practice support answer extra questions |
| **Note** (Practice correction, Darshan, IE in person) | Conducting and Supporting | One text box: "Share your experience" |
| **None** (all online types) | Nobody | — *(assumption)* |

Observing and Monitoring Ishangas never fill feedback. An Ishanga can edit what they shared.

## The Satsang form

Based on the existing Google Form. The **sadhana question** from the original form is removed.

### Common section — everyone

| Key | Question | Answer type | Required |
| --- | --- | --- | --- |
| setup | How was the satsang set up and aesthetics? | Text | Yes |
| setupOnTime | Did the set up finish on time? (30 minutes before the satsang) | Yes / No | Yes |
| volSetup | Number of Volunteers during Set up | Number | Yes |
| volSatsang | Number of Volunteers during Satsang | Number | Yes |
| av | Were there any issues with AV? If yes, please mention them. | Text | Yes |
| vol | How was your experience with the volunteers? Any new volunteers, who can be more involved? Which area? | Text | No |
| acc | Number of accompanying Ishangas (If none, mention '0') | Number, **prefilled from the schedule** | Yes |
| shared | Have you shared your feedback to fellow Ishangas? | Yes / No / Did not have an Ishanga with me | Yes |
| exp | Please share your experience of facilitating the Satsang. | Text | Yes |
| learn | Is there any learning you may have acquired while organizing this Satsang? | Text | No |

### Conducting section

| Key | Question | Type | Required |
| --- | --- | --- | --- |
| qa | How did the Q & A session go in your experience? Were you at ease within yourself or struggling? | Text | No |
| unsure | Were there any questions you were unsure of or unable to handle? If yes, please share the question. | Text | Yes |
| corr | How effectively were you able to cover the common corrections for the participants? | Text | No |
| orient | How did the Volunteer Orientation go? | Text | Yes |

### Support section

| Key | Question | Type | Required |
| --- | --- | --- | --- |
| orient | How did the Volunteer Orientation go? (shared with Conducting) | Text | Yes |
| scorr | Were the relevant common corrections covered? | Text | Yes |
| sfb | Do you have any feedback for the Q & A session, Notes flow, AV handling, etc.? | Text | Yes |
| ps | Did you also give practice support? | Yes / No | Yes |

### Practice Support section — only if `ps` = Yes

| Key | Question | Type | Required |
| --- | --- | --- | --- |
| indiv | Were you able to effectively give the individual corrections that you noted? | Text | Yes |
| psfb | Do you have any specific feedback regarding the satsang? | Text | No |

### Note form

| Key | Question | Type | Required |
| --- | --- | --- | --- |
| note | Share your experience | Text | Yes |

On a phone the form is 2–3 steps with quick-answer chips and +/− counters.

## Flags

**Automatic** (computed from answers):

| Flag | Trigger |
| --- | --- |
| Setup not finished on time | `setupOnTime` = No |
| AV issue | `av` is not a "no issue" answer |
| Question needing follow-up | `unsure` is not a "none" answer |
| Corrections not given | `ps` = Yes and `indiv` starts with "No" or "Not" |

"No issue" / "none" answers in the prototype: no, none, nil, na, n/a, nothing, "-", no issue(s),
no issue at all, all good, nope (case-insensitive, optional full stop).

**Manual:** a coordinator flags a feedback for leadership, with a note.

**Review:** "Mark reviewed" records the action taken and clears **all** flags on that feedback.
"Reopen" brings them back. Opening a feedback for the first time clears its unread badge.

## Reminders

After the program ends, for each Completed Conducting/Supporting assignment with no feedback:
reminder to the Ishanga on day **1, 3 and 7**, then **escalation** to the Regional
Coordination Team. Coordinators can also "Remind those missing" by hand.

## The reading room (coordinator screen)

- Filter by program type.
- Left: past programs grouped To review / All / Missing, with counts and flags.
- Right: each question once, with every Ishanga's answer beneath it, grouped into Satsang,
  Conducting, Support and Practice Support sections. Flagged answers tinted red.
- Per feedback: Flag for leadership (note), Mark reviewed (action taken), Reopen.

**Our system:** no feedback capture today.
