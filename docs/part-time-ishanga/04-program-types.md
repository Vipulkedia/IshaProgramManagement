# Program types

Eight types are seeded. An administrator can add more and edit these. Each type sets:
kind, default mode, length, what it counts towards, feedback form, Schedule tab, and for
each role (Conducting, Supporting) which categories are eligible and the minimum (or a
participant ratio). Observing and Monitoring are open on every type and need no setup.

## The seeded types

| Type | Short name | Kind | Mode | Length | Conducting | Supporting | Counts towards | Feedback | Schedule tab |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Monthly Satsang | Satsang | Program | In Person | 1 day | Satsang, **min 1** | SPS or Satsang, **min 1** | In-person | Satsang form | Satsang |
| Practice Correction Session | Practice correction | Program | In Person | 1 day | — | SPS or Satsang, **min 1** | In-person | Short note | Practice correction |
| Sadhguru Darshan | Darshan | Program | In Person | 1 day | — | SPS or Satsang, min 0 (set per program) | In-person | Short note | Darshan |
| Inner Engineering (in person) | Inner Engineering | Program | In Person | 3 days | — | SPS or Satsang, min 0 | In-person | Short note | Inner Engineering |
| Pre-Step 7 Webinar | Webinar | Program | Online | 1 day | Satsang, min 1 *(assumption)* | SPS or Satsang, min 0 | Online | None | Webinars |
| Pre-Step 7 WhatsApp Group | Pre-Step 7 group | Activity | Online | 7 days | — | SPS or Satsang, **by ratio** | Online | None | WhatsApp groups |
| 40-Day Mandala WhatsApp Group | Mandala group | Activity | Online | 40 days | — | SPS or Satsang, **by ratio** | Online | None | WhatsApp groups |
| IE Step 7 Proctoring and Support | Step 7 proctoring | Activity | Online | 1 day | — | **SPS only**, min 0 | Online | None | Step 7 proctoring |

Lengths come from the prototype; the documents only say "length in days".

## Settled facts about these types

- **Satsang:** 1 Conducting Satsang Ishanga and at least 1 Supporting.
- **Practice correction:** 1 SPS (the type allows Satsang Ishangas too, min 1 Supporting).
- **Darshan:** number set per program.
- **Other types:** no ideal number; everyone interested is accepted. (Minimum 0 means "no
  requirement"; everyone eligible who offered still gets placed.)
- **Satsang and practice correction are separate events.** SPS Ishangas are scheduled for both.
- **Setup** is for Satsang Ishangas only, bundled with the Sunday satsang, on the day before.
  It is a flag on the type (`setup_day_before`), only on Monthly Satsang.
- **One language per event.** An Ishanga can support in a language they cannot conduct in
  *(stated as a decision, but the data model has only one list of languages per Ishanga —
  see 11-open-questions.md)*.
- **Ratio-based types** (WhatsApp groups): Supporting requirement =
  ⌈participants ÷ participants-per-Ishanga⌉. Default 30 participants per Ishanga, set per
  region. The program must carry a participant count.
- **A 40-day group counts once**, in the month it starts.
- Online programs have no center; they belong to a region and a language.

## Online grouping on the Schedule desk

- **Webinars** — Pre-Step 7 Webinar
- **WhatsApp groups** — Pre-Step 7 WhatsApp Group + 40-Day Mandala WhatsApp Group together
- **Step 7 proctoring** — IE Step 7 Proctoring and Support

In-person types each have their own tab: Satsang, Practice correction, Darshan, Inner Engineering.

## Adding a program type (admin)

Form fields: name, short name, Program or Activity, mode, length in days, counts towards
(in-person / online), feedback (Satsang form / Short note / None), Schedule tab (online
only: own tab or share an existing one), and for Conducting and Supporting: on/off, which
categories, minimum or "by participants". SPS can never be ticked for Conducting. At least
one role must be on. A new type appears as a tab on the Schedule desk at once.

**Our system:** we already have program types `Monthly Satsang`, `Sadhguru Darshan`,
`Shambhavi Practice Correction`, plus `Samyama Satsang`, `Influencer Satsang`,
`Guru Pooja Correction`, `Sadhana Day` and others, with teacher slots that require a
training. We do not have the online activities (webinars, WhatsApp groups, Step 7
proctoring) as program types.
