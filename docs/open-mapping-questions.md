# Open mapping questions

Everything the *Final mappings* workbook has not yet settled, as of 6 August 2026.

Nothing here blocks the system. Where a training is unconfirmed the slot carries no
requirement, so every teacher shows as eligible rather than the wrong ones being hidden.
Where a centre is unknown the program simply has no centre.

To see this list again at any time:

```
python manage.py apply_final_mappings --dry-run
```

When the regional coordinator sends an updated workbook, drop it in and run the same
command without `--dry-run`. It is safe to run repeatedly.

---

## 1. Trainings marked TBR (16 program types)

The sheet flags these for the regional coordinator. Six already carry a provisional
answer from the sheet, which the system is using; the other ten have nothing yet.

| Program type | Category | Sheet says | In the system now |
| --- | --- | --- | --- |
| Pre-Samyama Meet | Nurturing | 1 IE 4D/7D, 1 Hatha Yoga TT, 4-5 Satsang | 6 slots: IE 4D conducting, HYT supporting, 4 × Satsang practice correction |
| Guru Pooja Correction | Sadhana Support | Guru pooja | Guru Pooja |
| Guru Pooja Review | Sadhana Support | Guru pooja | Guru Pooja |
| Volunteers Meet | Nurturing | IE 4D/7D | IE 4D |
| Ananda Alai | Outreach | IE 4D/7D | IE 4D |
| Residential Sadhana Upgrade (2 days) | Sadhana Support | IE Completion | IE Completion |
| IEC | IE | *(blank)* | no requirement |
| IEO | IE | *(blank)* | no requirement |
| IEW | IE | *(blank)* | no requirement |
| Influencer Satsang | Outreach | *(blank)* | no requirement |
| Samyama Satsang | Sadhana Support | *(blank)* | no requirement |
| Shivanga Spurthi | Sadhana Support | *(blank)* | no requirement |
| Ishanga Training | Training | *(blank)* | no requirement |
| Satsang Training | Training | *(blank)* | no requirement |
| SPS Training | Training | *(blank)* | no requirement |
| YogaVeera Training | Training | *(blank)* | no requirement |

Two readings the sheet leaves open, worth settling alongside the rows above:

- **"4-5 Satsang"** on Pre-Samyama Meet. Four are set up, on the view that a coordinator
  removing a spare slot notices it more easily than a missing one.
- **"IE 4D/7D"** is read as *IE 4D or better*. Because the progression cascades, asking
  for IE 4D already admits every IE 7D teacher.

## 2. Where IEO and IEW sit on the progression

The progression the sheet describes runs SPS → Satsang → IE Completion → IE 4D → IE 7D.
IEO (online) and IEW (weekend) are not on it, and the sheet leaves their training blank.

Until the coordinator places them they are held as separate qualifications, checked
exactly — holding IE 7D does *not* imply IEO. Nobody currently holds either, so nothing
depends on the answer yet. There are 12 IEO and 11 IEW programs on the calendar.

## 3. Three programs with no centre

The workbook leaves their location blank.

| Program | Dates |
| --- | --- |
| IE 4D (English) | 25 Jun 2026 |
| IE 4D (Hindi) | 8 Apr 2027 |
| IE 4D (English) | 15 Apr 2027 |

Guru Purnima (29 Jul 2026) and Mahashivratri (6 Mar 2027) also have no centre, but that
is correct: every centre marks them, so no one centre owns the entry.

## 4. Eight teachers whose city is only "Lucknow" or "Delhi"

Both cities have several centres, so the nearest one cannot be worked out. Six teachers
give their city as Lucknow and two as Delhi. Guessed as South Lucknow and South Delhi
for now; the guess only affects who is suggested first, never who is allowed.

Names are deliberately not written here — see the note at the foot of this file. The
command prints them, and the roster at `/teachers/` filters to them:

    /teachers/?q=Lucknow

## 5. One program that lost its hall

Pre-Samyama Meet, 11 October 2026, was booked into **SS New Hall**. That hall is not on
the final venue list, so the program now has a centre (South Delhi) and no hall.

## 6. Hall names for hired venues

Only the halls the organization owns are named — nine at Sadhguru Sannidhi, two at
SY Lucknow, one at SY Kashi, plus Online. The workbook notes that hired venues change
constantly, so the region records the centre and leaves the hall open. Hall details can
be added later if they become worth keeping.

## 7. One teacher's commitment is unclear

One Ishanga is listed with a home centre of "France" and an `@sadhguru.org` address,
but is not marked "Full Time IYC" on the sheet. Recorded as part time, serving Delhi/UP,
with no home centre. Worth a check — they are the only teacher on the roster whose city
is France.

## 8. The process timelines are not confirmed

Every row of the workbook's *Process and Timelines* tab is marked NOT CONFIRMED — the
week counts and the stage owners alike. The system still uses the counts already in it
(venue confirmation 10 weeks ahead, allocation 9, invitations and weblisting 8; 3–4 weeks
for Satsang and practice correction), and no stage owners are recorded. Nothing was
changed from the tab.

---

*No teacher names appear in this file. The repository's own rule (see `.gitignore`) is
that real names, addresses and phone numbers are never committed — version control
copies them to other machines and, once pushed, to a third party's servers. Run the
command, or open the roster, to see who each item refers to.*
