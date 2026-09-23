# Isha brand assets

Everything we have of Isha's look, in one place. Take files from here when making
anything new — a poster, a slide, a page.

The website does **not** load files from this folder. It uses its own copies in
[static/img/](../static/img/). If you change a logo here, copy it there too.

```
brand/
├── logos/
│   ├── isha-foundation/     the Isha Foundation mark
│   └── inner-engineering/   the Inner Engineering Online lockup
├── photos/                  Sadhguru
├── icons/                   gold line icons from the Inner Engineering page
├── illustrations/
│   └── research-stats/      the "research shows" figures
└── reference/               saved copy of the Inner Engineering page (not in git)
```

## Logos

| File | What it is | Use it for |
|---|---|---|
| `isha-foundation/isha-logo.svg` | Vector mark, dark fill | Default choice. Scales to any size. |
| `isha-foundation/isha-logo-light.svg` | Same mark, white fill | Dark or saffron backgrounds. |
| `isha-foundation/isha-logo-black-web.svg` | The black mark as used on isha.sadhguru.org | When you need to match the website exactly. |
| `isha-foundation/isha-logo.png` | Picture version | Tools that can't open SVG (Word, WhatsApp). |
| `isha-foundation/isha-logo.pdf` | Print version | Printers and designers. |
| `inner-engineering/inner-engineering-online.png` | "Transform Your Life with Inner Engineering" lockup | Inner Engineering material only. The text is white, so put it on a dark background. |

The Isha Foundation logos came from a public logo pack (seeklogo), not from Isha directly.
Ask the region for the official file before printing anything large.

## Colours

Taken from Isha's own Inner Engineering page. The full list, with every shade the app
uses, is at the top of [static/css/app.css](../static/css/app.css).

| Name | Hex | Role |
|---|---|---|
| Saffron | `#cf4520` | Main accent. Buttons, links, highlights. |
| Saffron deep | `#892a16` | Hover and pressed states. |
| Gold | `#cca146` | Second accent. The icons are this colour. |
| Paper | `#faf7f0` | Page background. |
| Sand | `#f5f1e9` | Soft fills. |
| Stone | `#e4ded4` | Thin lines and borders. |
| Ink | `#28231e` | Body text. A warm near-black, never pure black. |
| Teal | `#4a9ca6` | Rare accent on the Isha page. |

All the colours are warm. There is no cool grey anywhere.

## Fonts

Isha uses **Fedra** (Fedra Sans and Fedra Serif Display) by Typotheque. It is a paid
font. We do not have the files and cannot copy them. Until a licence is bought, the app
uses the computer's normal fonts.

Other fonts the Isha site loads: **Mukta** and **Mukta Malar** (for Indian scripts),
**Merriweather** and **Open Sans**. These are free on Google Fonts, so they are the safe
stand-ins if you need something close.

## Icons

Gold line drawings, small PNGs. Names are ours — the site gave them numbers.

| File | Shows |
|---|---|
| `meditator.png` | A person sitting with hands together |
| `yoga-pose.png` | A figure in a yoga pose |
| `faq-chat.png` | Two speech bubbles with a question mark |
| `message.png` | One speech bubble |
| `content-box.png` | An open box with a play button |
| `live-signal.svg` | "Live" broadcast signal |

## What is left out, and why

- **Photos of named people** (the testimonials on the Inner Engineering page) and the
  site's third-party scripts stay in `reference/`, which git ignores. They are not ours
  to keep in the repository.
- **Social media icons** (YouTube, Instagram and so on) belong to those companies, not
  Isha. They are still in `reference/` if needed.
- **The SurveySparrow logo** was on the page but is a survey tool's brand, not Isha's.
