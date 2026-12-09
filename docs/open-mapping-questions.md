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

## 1. Trainings marked TBR (13 program types)

The sheet flags these for the regional coordinator. Five already carry a provisional
answer from the sheet, which the system is using; the other eight have nothing yet.

| Program type | Category | Sheet says | In the system now |
| --- | --- | --- | --- |
| Pre-Samyama Meet | Nurturing | 1 IE 4D/7D, 1 Hatha Yoga TT, 4-5 Satsang | 6 slots: IE 4D conducting, HYT supporting, 4 × Satsang practice correction |
| Guru Pooja Correction | Sadhana Support | Guru pooja | Guru Pooja |
| Guru Pooja Review | Sadhana Support | Guru pooja | Guru Pooja |
| Volunteers Meet | Nurturing | IE 4D/7D | IE 4D |
| Ananda Alai | Outreach | IE 4D/7D | IE 4D |
| Residential Sadhana Upgrade (2 days) | Sadhana Support | IE Completion | IE Completion |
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

## 2. Three programs with no centre

The workbook leaves their location blank.

| Program | Dates |
| --- | --- |
| IE 4D (English) | 25 Jun 2026 |
| IE 4D (Hindi) | 8 Apr 2027 |
| IE 4D (English) | 15 Apr 2027 |

Guru Purnima (29 Jul 2026) and Mahashivratri (6 Mar 2027) also have no centre, but that
is correct: every centre marks them, so no one centre owns the entry.

## 3. Eight teachers whose city is only "Lucknow" or "Delhi"

Both cities have several centres, so the nearest one cannot be worked out. Guessed for
now; the guess only affects who is suggested first, never who is allowed.

| Teacher | City as written | Guessed centre |
| --- | --- | --- |
| Ambika Singh | Lucknow | South Lucknow |
| Arpita Mishra | Lucknow | South Lucknow |
| Avantika Verma | Lucknow | South Lucknow |
| Geetika Lucknow | Lucknow | South Lucknow |
| Rahul Dwivedi | Lucknow | South Lucknow |
| Sudha Singh | Lucknow | South Lucknow |
| Anuj Grover | Delhi | South Delhi |
| Siddhant Magotra | Delhi | South Delhi |

Siddhant Magotra is the one the region has explicitly left open — his sheet entry reads
"Delhi / IYC", and a centre is to be frozen for him.

## 4. Hall names for hired venues

Only the halls the organization owns are named — nine at Sadhguru Sannidhi, two at
SY Lucknow, one at SY Kashi, plus Online. The workbook notes that hired venues change
constantly, so the region records the centre and leaves the hall open. Hall details can
be added later if they become worth keeping.

## 5. Britty Baby's commitment

Listed on the Ishangas tab with a home centre of "France" and an `@sadhguru.org`
address, but not marked "Full Time IYC". Recorded as part time, serving Delhi/UP, with
no home centre. Worth a check.

---

## Settled since the workbook went out

Answers the region gave on 6 August 2026. These are applied over the sheet by
`COORDINATOR_ANSWERS` and `renames` in `apply_final_mappings.py`, and their TBR flags
are cleared.

- **IEC, IEO and IEW all need IE Completion.** All three are the completion program —
  as it stands, run online, and run over a weekend. That closed the last question about
  the IE progression: every IE format sits on it, so IEO, IEW and IE 8D are no longer
  separate qualifications at all. Trainings are down from twelve to nine.
- **SS New Hall is Satya Sri Hall** under an older name. The two are merged, and the
  Pre-Samyama Meet on 11 October 2026 has its hall back.
- **The "NOT CONFIRMED" notes on the Process and Timelines tab are a mistake.** The
  timelines stand as written. They already matched what the system was using: venue
  confirmation 10 weeks ahead, allocation 9, invitations and weblisting 8; and 3 weeks,
  4, 3, 3 for Satsang and practice correction. Nothing changed.
- **Stage owners are still not recorded.** The tab names them — Vipul, Anuj, Uloopi,
  Dakshit, Samta, Himani, Raghavendra, Arundhati, Aryan, Anant, Nandan — but four of
  them (Vipul, Samta, Anant, Nandan) are not yet people in the system, and "Himani"
  matches two teachers on the roster. Say the word and they can be added.
