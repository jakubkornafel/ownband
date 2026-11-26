# OwnBand — brand

## Name

**OwnBand** — *Your data, your band, your agent.* The name says what the product is for: the band on your
wrist is yours, so is what it records, and so is the agent that explains it. It reads the same in English,
Polish and Spanish, is free on PyPI (`ownband`) and does not imitate any device maker's name.

The name is defined in one place per layer, so a later rename is mechanical:

| Layer | Where |
|---|---|
| Dashboard | `dashboard/js/brand.js` (`BRAND.name`, `BRAND.coach`, storage key prefix) |
| Python | `src/ownband/__init__.py` (`APP_NAME`, `COACH_NAME`), env prefix `OWNBAND_` |
| Static | `dashboard/manifest.webmanifest`, `<title>` in `dashboard/index.html`, `docs/brand/*.svg` |
| Coach | first line of `src/ownband/coach/system_prompt.md` |

### Names considered

| Name | Why | Why not (as of 2026-11) |
|---|---|---|
| **OwnBand** ✔ | Ownership is the point; "band" = the wearable and a signal band; slogan writes itself | — |
| Lento | Slow tempo = recovery; easy in EN/PL/ES | Says nothing about ownership; PyPI `lento` taken (music library) |
| Vagal | Vagal tone is what HRV reflects; no app or repo collisions found | Clinical; pronounced differently in EN and PL/ES |
| Sereno | Calm (ES/IT); *el sereno* was the night watchman | An Apple Watch stress-monitoring app called Sereno exists |
| Lull | Short, soft, about sleep | Many sleep-sound apps are called Lull |
| Pausa | Pause (ES/IT/PL *pauza*) | "Pauser" HR app and a "pausa" break-reminder repo |

Rejected early: Nocta (a Nike apparel trademark), Tono (an HRV recovery app in beta), Kalma (Finnish
deity of death).

## Tagline

**Your data, your band, your agent.** Use it under the logo and in the README header. Never position the
product as a replacement for a vendor's subscription; position it as ownership and understanding of your
own data.

## Logo

- **Mark** (`docs/brand/mark.svg`): an open ring — the band, and the same ring the app uses for the recovery
  score — with a heartbeat that runs out through the opening and ends in a point: the data leaves the band
  and comes to you. Ring in iris → glacier, pulse in mint, on a deep night square.
- **Wordmark** (`docs/brand/wordmark.svg`): "OwnBand", Inter SemiBold (opsz 32), tracking −2.5 %, converted
  to outlines. Always one word with two capitals; never "Ownband" or "OWN BAND".
- **Lockups**: `logo-dark.svg` (light text, for dark backgrounds) and `logo-light.svg`.
- Clear space: half the mark's height on every side. Minimum size: 20 px mark, 96 px lockup width.
- Don't close the ring, recolour the pulse per screen, rotate the mark, or put it on a busy photo.

## Icons

Generated from the mark: `dashboard/icons/icon.svg`, `icon-192.png`, `icon-512.png`,
`icon-maskable-512.png` (mark at 74 % inside the safe zone), `apple-touch-icon.png` (180 px, opaque),
`favicon-32.png`.

## Colour

Dark-first. Colour carries meaning: three recovery levels plus two neutral data colours. Nothing glows
for decoration.

| Token | Dark | Light | Use |
|---|---|---|---|
| `--bg` | `#0A0C10` | `#F4F5F7` | page |
| `--surface` | `#13171E` | `#FFFFFF` | cards |
| `--surface-2` | `#1B2029` | `#EEF0F3` | tracks, wells |
| `--text` / `--text-2` / `--text-3` | `#EEF1F6` / `#A3ACBA` / `#8A93A2` | `#0E1116` / `#4A5360` / `#5F6774` | text |
| `--rec-high` (67–100) | `#3FD8A0` mint | `#0B8F62` | high recovery |
| `--rec-mid` (34–66) | `#F2B544` saffron | `#A86F00` | moderate |
| `--rec-low` (0–33) | `#F0605D` ember | `#C8322F` | low |
| `--sleep` | `#8F8CFF` iris | `#5B57E0` | sleep, HRV |
| `--signal` | `#5CC8E6` glacier | `#137FA8` | heart rate |
| brand ring / pulse | `#9B8CFF → #5CC8E6` / `#3FD8A0` | same | logo only |

Text contrast is at least 4.5:1 on surfaces in both themes; large coloured numbers at least 3:1. Colour is
never the only signal: the level label ("High / Moderate / Low") always sits next to it.

## Typography

[Inter](https://rsms.me/inter/) variable (weight + optical size), bundled locally with Latin Extended for
Polish. Hero numbers 56–72 px / 680 / opsz 32; titles 17–22 px / 650; body 15 px / 450; captions 13 px;
overlines 11 px / 650 / uppercase / +0.08 em. All numbers use tabular figures; units are half the size of
the number and secondary in colour.

## Voice

Calm, direct, specific — a coach who knows your numbers.

- Lead with the answer, then the evidence: *"Moderate recovery, mostly because HRV is 8 % below your
  baseline."*
- Separate data from inference: *"your data shows… / a likely explanation is…"*.
- Say what we don't know: *provisional*, *estimate*, *poor-quality night*.
- No shame, no hype, no streaks. One bad night is information, not failure.
- Plain words; explain a technical term in a short clause the first time.

## Product principles

1. An answer in three seconds: Today fits one phone screen.
2. Glass box: every number has a path to its formula and raw data.
3. Colour means something.
4. Honest gaps: null is "no data", never zero.
5. Stable layout: no rearranging between versions.
6. Your data, offline: no CDN, no telemetry.
