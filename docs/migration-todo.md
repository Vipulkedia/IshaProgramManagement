# Migration clean-up list

What the workbook import could not decide on its own. Each item needs someone with
local knowledge — mostly a few minutes in the admin. To regenerate this list against the
database as it stands now, run `manage.py check_import "<workbook>.xlsx"` and read its
"Waiting for a human decision" section.

**How to answer these.** Every item below has a worksheet, so the whole job can be handed
to someone else and sent back:

```bash
python manage.py make_worksheets            # writes data/migration-worksheets/*.csv
python manage.py load_worksheets --dry-run  # check the answers, change nothing
python manage.py load_worksheets            # apply them
```

| Worksheet | Covers the items below |
|---|---|
| `1-centres.csv` | 1 (merge duplicates) and 2 (centres outside the region) |
| `2-teachers-to-resolve.csv` | 3 (unmatched teacher names) |
| `3-programs-to-check.csv` | 6 (programs with no centre) and 8 (the duplicate row) |
| `4-venues.csv` | 4 (venue and facility data) |
| `5-teacher-requirements.csv` | 7 (slot requirements per program type) |
| `6-languages.csv` | 5 (language per program type) |

`data/migration-worksheets/README.md` explains every column in plain language.

## 1. Merge duplicate centres (5 minutes, do this first)

The import created 34 centres. These pairs are probably the same place written two ways,
but only you know for certain:

- `Kashi` (from the contacts tab) / `SY Kashi` (from the schedule)
- `Lucknow` / `SY Lucknow` / `Isha Place Lucknow`

Also check whether these are genuinely separate centres or variants of others:
`East Lucknow`, `West Lucknow`, `South Lucknow`, `Delhi`, `Pitampura`,
`Delhi / IYC`, `Isha Yoga Center`.

To merge: open the surviving centre, move its programs and teachers over, delete the duplicate.

## 2. Centres that are not really in the region (2 minutes)

Created because teachers list them as a home location: `Full Time IYC`, `France`, `Mumbai`,
`Bengaluru`, `HP`, `Dehradun`, `Sonipat`, `Noida / East Delhi`. These are where teachers are
based, not Delhi/UP centres. Either mark them inactive or leave them — they do no harm, and
home centre only affects the "nearby teachers first" sort order.

## 3. Six teacher references the import refused to guess (10 minutes)

These appear in the schedule but not in the roster, so the programs are **unassigned**:

| In the schedule | Why it was not assigned |
|---|---|
| `Akash Pandey` | Roster has Akash Kumar — a different person, so no assignment was made |
| `Aryan Mishra` | Roster has Aryan Agrawal — likewise |
| `Satyam Chauhan` | Not in the roster at all |
| `Saurabh Thakur` | Not in the roster at all |
| `Navin` | Not in the roster at all |
| `Ahmed` | Not in the roster at all |

For each: either add the person to the roster (Teachers → Add) and assign them to the slot,
or correct the name. Three others were matched on a bare first name and are worth a glance:
`Abhilasha → Abhilasha Bhakoo`, `Arundhati → Arundhati Rajesh`, `Dibya → Dibya Dipti`.

## 4. Venue data has to be built, not migrated (the biggest job)

Only 5 venues exist, because the workbook's `Venue` column holds a booking status
(Awaited/Confirmed), not a place. Every hall the region uses needs entering once:

For each centre, add its venues with **hall capacity** and **facilities** (hall, kitchen
area, meditation room, dining, accommodation, parking). Hall capacities for some halls exist
in the workbook's `Foundation backend` tab, keyed by IPRS ID.

This is the one task worth doing with centre representatives rather than alone. Until it is
done, the system cannot suggest suitable venues — everything else works.

## 5. Programs have no language yet

The workbook does not record a language per program, though several program names imply it
(`IEW - Hindi`, `IEO - English`). Language is a hard filter when choosing teachers, so it
matters from Phase 4 onward, not before. Options: set it per program by hand, or set a
default language on each program type where the name makes it obvious.

## 6. Thirty-three programs have no centre

Holidays and online programs, listed in the workbook as `Delhi/UP Region`, `National`, or
`Online`. They imported correctly with no centre attached, which is right — a region-wide
holiday belongs to no single centre. Nothing to fix unless you want them removed.

## 7. Teacher slot requirements are empty

The import created 188 slots from the schedule's Conducting and Supporting columns, but the
workbook never records *what training* a slot needs. Rather than guess, set the defaults once
per program type: Program types → pick one → Slot templates → set the role and required
training. Every new program then inherits them.

## 8. One duplicate row

`IE 4D - Hindi` on 2027-04-08 appears twice with no centre. The second was skipped.
