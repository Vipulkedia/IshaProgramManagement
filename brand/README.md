# Isha brand assets

Base brand kit for Isha Foundation projects: logos, colours, fonts, icons and a photo.
This folder is self-contained. Every path below is relative to this folder, and nothing
here points outside it.

## Read this first (for people and AI assistants)

1. **Colours:** use `tokens/colours.css` (CSS variables) or `tokens/colours.json`
   (same values, with a note on what each one is for). Do not invent new colours.
2. **Fonts:** load `fonts/fonts.css`, then use `var(--sans)` and `var(--serif)` from
   `tokens/colours.css`. Isha's real font is Fedra, which is paid and **not included**.
   The fonts here are free stand-ins.
3. **Logo:** use `logos/isha-foundation/isha-logo.svg` on light backgrounds and
   `isha-logo-light.svg` on dark or saffron backgrounds. Never stretch, recolour to a
   non-brand colour, or redraw it.
4. **The look is warm.** Warm off-white page (`--paper`), warm near-black text (`--ink`),
   saffron (`--saffron`) as the one accent. No cool greys, no pure black.
5. **Limits:** the logos are from a public logo pack, not an official Isha file. The icons
   are small (50–120 px) and blur if enlarged. See "Known gaps" at the end.

Quick start for a web page:

```html
<link rel="stylesheet" href="brand/fonts/fonts.css">
<link rel="stylesheet" href="brand/tokens/colours.css">
<style>
  body { font-family: var(--sans); color: var(--ink); background: var(--paper); }
  a, .button { color: var(--saffron); }
  h1, h2 { font-family: var(--serif); }
</style>
```

## Folder map

```
brand/
├── README.md                this file
├── tokens/
│   ├── colours.css          every colour, radius, shadow and font stack as CSS variables
│   └── colours.json         the same colours, machine-readable, with usage notes
├── fonts/
│   ├── fonts.css            @font-face rules for all fonts below
│   ├── mukta/               main sans-serif; Latin + Hindi (Devanagari)
│   ├── mukta-malar/         Latin + Tamil
│   ├── merriweather/        serif, for headings and quotes
│   └── open-sans/           neutral sans-serif fallback
├── logos/
│   ├── isha-foundation/     the Isha Foundation mark, 5 formats
│   └── inner-engineering/   the Inner Engineering Online lockup
├── photos/                  Sadhguru
├── icons/                   gold line icons
├── illustrations/
│   └── research-stats/      the "research shows" figures from the Inner Engineering page
└── reference/               saved copy of the Inner Engineering web page (may be absent)
```

## Logos

| File | What it is | Use it for |
|---|---|---|
| `logos/isha-foundation/isha-logo.svg` | Vector mark, dark fill | Default choice. Scales to any size. |
| `logos/isha-foundation/isha-logo-light.svg` | Same mark, white fill | Dark or saffron backgrounds. |
| `logos/isha-foundation/isha-logo-black-web.svg` | The black mark as used on isha.sadhguru.org | When you need to match the website exactly. |
| `logos/isha-foundation/isha-logo.png` | Picture version, 2000 × 1793 px | Tools that can't open SVG (Word, WhatsApp). |
| `logos/isha-foundation/isha-logo.pdf` | Print version | Printers and designers. |
| `logos/inner-engineering/inner-engineering-online.png` | "Transform Your Life with Inner Engineering" lockup, 317 × 246 px | Inner Engineering material only. The text is white, so place it on a dark background. Small, so don't enlarge. |

In the SVGs, `fill` is set on the root element, so changing that one attribute recolours
the whole mark. Only use brand colours (usually `--ink` or white).

## Colours

Taken from the stylesheets of Isha's own Inner Engineering page, not guessed. The full
set, including state colours (success, warning, error), is in `tokens/colours.css`.

| Name | Hex | Role |
|---|---|---|
| `--saffron` | `#cf4520` | Main accent. Buttons, links, highlights. |
| `--saffron-deep` | `#892a16` | Hover and pressed states. |
| `--gold` | `#cca146` | Second accent. The icons are this colour. |
| `--paper` | `#faf7f0` | Page background. |
| `--sand` | `#f5f1e9` | Soft fills. |
| `--stone` | `#e4ded4` | Thin lines and borders. |
| `--ink` | `#28231e` | Body text. A warm near-black, never pure black. |
| `--teal` | `#3f8891` | Rare accent. (`#4a9ca6` on the Isha page, darkened so text stays readable.) |

## Fonts

Isha uses **Fedra** (Fedra Sans and Fedra Serif Display) by Typotheque. It is a paid font
and is not included. If the new project buys a licence, put the files in `fonts/fedra/`
and put `"Fedra Sans"` first in `--sans` inside `tokens/colours.css`.

Until then, these free fonts are included. They are all fonts the Isha website itself
loads, from Google Fonts, under the SIL Open Font Licence (`OFL.txt` in each folder).
You may use, share and bundle them freely.

| Font | Folder | Weights | Use for |
|---|---|---|---|
| Mukta | `fonts/mukta/` | 200–800, 7 files | Main text. Also covers Hindi. |
| Mukta Malar | `fonts/mukta-malar/` | 200–800, 7 files | Tamil text. |
| Merriweather | `fonts/merriweather/` | 300–900, one variable file + italic | Headings, quotes. |
| Open Sans | `fonts/open-sans/` | 300–800, one variable file + italic | Fallback sans-serif. |

## Photos

| File | What it is |
|---|---|
| `photos/sadhguru.png` | Sadhguru, 1554 × 945 px, from the Inner Engineering page. |

## Icons

Gold line drawings (`#cca146`), small PNGs with transparent backgrounds. The names are
ours; the website gave them only numbers.

| File | Size | Shows |
|---|---|---|
| `icons/meditator.png` | 53 × 67 | A person sitting with hands together |
| `icons/yoga-pose.png` | 119 × 78 | A figure in a yoga pose |
| `icons/faq-chat.png` | 54 × 40 | Two speech bubbles with a question mark |
| `icons/message.png` | 68 × 78 | One speech bubble |
| `icons/content-box.png` | 81 × 79 | An open box with a play button |
| `icons/live-signal.svg` | vector | "Live" broadcast signal |

## Illustrations

`illustrations/research-stats/research-shows-one.svg` to `-five.svg`: the five figures
from the "research shows" section of the Inner Engineering page. Vector.

## What is left out, and why

- **Photos of named people** (the testimonials on the Inner Engineering page) and the
  site's third-party scripts are only in `reference/`, if that folder is present. They
  are not ours to redistribute. Do not use them in a new project.
- **Social media icons** (YouTube, Instagram and so on) belong to those companies.
  Get them from each company's own brand page.
- **The SurveySparrow logo** was on the page but belongs to a survey tool, not Isha.

## Known gaps

Things this kit does not have. Ask Isha (the regional team) for the official brand kit
to fill them.

- Official logo files straight from Isha.
- The Fedra font files and licence.
- Large or vector versions of the icons.
- More photos: events, ashrams, programs.
- Brand rules: clear space around the logo, minimum size, colour pairings, tone of voice.
