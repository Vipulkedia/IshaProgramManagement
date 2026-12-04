# Fill-in worksheets

Six files. Open in Excel or Google Sheets, fill the blanks, save as CSV keeping the
file names, then hand them back to be loaded. Nothing is changed until they are loaded,
and the loader checks every value first and reports anything it cannot understand.

Do them in order — sheets 1 to 3 are quick decisions, 4 to 6 are the data entry.
**Sheet 4 (venues) is the big one and is best done with your centre representatives.**

---

## 1-centres.csv — tidy the centre list (10 minutes)

The import created a centre for every distinct place name it saw, so some are the same
centre written two ways, and some are only where a teacher lives.

The *Why it might need attention* column flags what to look at. Set *Action* to:

- `keep` — it is a real, distinct centre (already filled in as the default)
- `merge` — it is the same as another centre; put the surviving centre's name in the
  last column. Everything attached moves across and the duplicate disappears
- `inactive` — real but not a Delhi/UP centre where programs run (a teacher's home town).
  It stays for reference but stops appearing in scheduling lists

## 2-teachers-to-resolve.csv — six names the import would not guess (10 minutes)

These appear in the old schedule but match nobody in the roster, so those programs are
currently **unassigned**. The import deliberately refused to guess: the schedule's
"Akash Pandey" is not the roster's "Akash Kumar".

Set *Action* to:

- `same-as` — it is someone already in the roster; put their full name in the next column
- `add` — a real teacher who is missing from the roster; fill in the remaining columns
  and they will be created and assigned
- `ignore` — leave the program unassigned

## 3-programs-to-check.csv — programs with no centre (5 minutes)

Mostly holidays and online programs, which correctly belong to no centre. Almost
certainly all `keep`. Change to `set-centre` if one really does belong somewhere, or
`delete` if it should not be there at all.

## 4-venues.csv — the big one, do it with your centre representatives

One row per centre is there as a prompt. **Add a row for every hall you actually use**,
including hired ones. Copy the centre name exactly as it appears.

- *Ours or hired?* — `ours` for our own property, `hired` for anything booked
- *Do we pay for it?* — `yes` or `no` (a hired hall can still be free)
- *Hall capacity* — maximum participants. Some capacities are in the old workbook's
  `Foundation backend` tab, keyed by IPRS ID
- *Facilities* — separate with a semicolon, e.g. `Hall; Kitchen area`. Use only the
  option names listed in the column heading; say if a facility is missing from the list

## 5-teacher-requirements.csv — already guessed, needs checking

Every program type except holidays, with a guess at what the conducting teacher must be
trained for, sorted by how often it runs this year — so the top rows matter most and the
tail can wait. Mark *Correct?* as `yes`, or overwrite the guess. Fill in supporting
requirements where a program needs more than one teacher.

Training codes: the progression is `SPS`, `SATSANG`, `IE`; IE formats are `IEC`,
`IE_4D`, `IE_7D`, `IE_8D`, `IEO`, `IEW`; add-ons are `GURU_POOJA`, `SHOONYA`;
Hatha Yoga certification is `HYT`.

Remember the progression cascades — asking for `SATSANG` also lets IE Ishangas take it.
Enter the **minimum** a teacher must hold, not the ideal.

## 6-languages.csv — mostly filled in already

Where the program name says the language (`IEW - Hindi`), it is filled in. Complete the
blanks, or leave a row blank if that program type runs in more than one language — those
get set per program instead.
