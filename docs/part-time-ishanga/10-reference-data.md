# Reference data: regions, centers, pincodes

Source: `Latest Center Region Master.xlsx` (three sheets). Checked on 12 Oct 2026.

## Regions — 23

| Type | Regions |
| --- | --- |
| India (14) | Andhra Pradesh and Telangana, Chennai, Delhi and UP, Eastern India, Isha Yoga Center - Coimbatore, Karnataka, Kerala, North India, TN CBE, TN East, TN North, TN South, TN West, West India |
| Overseas (8) | Africa, APAC, East Europe, Europe, Middle East, Nepal, Americas, Russia |
| Others (1) | Others |

## Centers — 580

| Region | Centers | Region | Centers |
| --- | --- | --- | --- |
| Andhra Pradesh and Telangana | 68 | Chennai | 26 |
| Americas | 59 | APAC | 22 |
| West India | 54 | Delhi and UP | 19 |
| Europe | 49 | North India | 18 |
| Karnataka | 39 | Kerala | 17 |
| Eastern India | 37 | Africa | 6 |
| TN South | 35 | Middle East | 6 |
| TN East | 34 | Russia | 2 |
| TN CBE | 30 | East Europe, Nepal, Others, IYC Coimbatore | 1 each |
| TN West | 28 | | |
| TN North | 27 | | |

**Delhi and UP (19):** Agra, Central Delhi, Dwarka, East Delhi, Faridabad, Ghaziabad, Gurgaon,
Kanpur, Lucknow, Moradabad, Muzaffarnagar, Noida, North Delhi, North West Delhi, Pitampura,
Prayagraj, South Delhi, Varanasi, West Delhi.

## Pincode → center mapping — 20,787 rows

India only. Columns: Pincode, Center, Region. By region: Eastern India 4,881; West India 3,724;
North India 2,792; AP & Telangana 1,913; Delhi and UP 1,864; Kerala 1,813; Karnataka 1,366;
TN South 611; TN East 604; TN North 538; TN West 227; Chennai 218; TN CBE 204; Others 31;
IYC 1. The source design does not say how the pincode mapping is used (likely: suggest a home
center from an address).

## Data problems found

1. **Duplicate center name.** "Chittoor" is in both *Andhra Pradesh and Telangana* and *TN North*.
   Allowed by their rule (unique within a region), but any lookup by name alone will be ambiguous.
2. **Pincode sheet names centers missing from the Centers sheet:**
   - Thalaserry (Kerala) — 35 pincodes
   - Vatakara (Kerala) — 28
   - Vaikom (Kerala) — 19
   - Chengalpattu (Chennai) — 24, and Chengalpattu (TN North) — 7. The Centers sheet has
     "Chengalpattu - Chennai" instead.
3. **The prototype has only part of this list** (~226 of 580; e.g. Americas has 1 center
   instead of 59; Delhi and UP lacks Pitampura). The handover says the full sheet must be loaded.
4. **"Pitampura" was a known gap** in the handover (in the pincode sheet, not in Centers). This
   Excel now lists Pitampura under Delhi and UP, so that gap is closed here.
5. Typos to expect in names: "Zaghreb", "Welington", "De Hague", "Secundrabad".

## How this lines up with our system (Delhi and UP)

Our database has region **"Delhi/UP"** (theirs: "Delhi and UP") with 19 centres. Names differ:

| Only in theirs | Only in ours | Probably the same |
| --- | --- | --- |
| Moradabad, North West Delhi, Pitampura, Lucknow (one center) | East / North / South / West Lucknow (four centres) | Gurgaon = **Gurugram**; Varanasi = **Kashi** |

Matching both: Agra, Central Delhi, Dwarka, East Delhi, Faridabad, Ghaziabad, Kanpur,
Muzaffarnagar, Noida, North Delhi, Prayagraj, South Delhi, West Delhi.

Our region "IYC Coimbatore" ≈ their "Isha Yoga Center - Coimbatore". Our "Online" is a centre
with no region; theirs has no Online center (online programs just have no center).
