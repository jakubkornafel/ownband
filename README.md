<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/brand/logo-dark.svg">
    <img alt="OwnBand" src="docs/brand/logo-light.svg" height="72">
  </picture>
</p>

<p align="center">
  <b>Your data, your band, your agent.</b><br>
  A local-first dashboard, analysis pipeline and AI coach for the data recorded by your own wearable band.
</p>

<p align="center">
  <a href="https://github.com/jakubkornafel/ownband/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/jakubkornafel/ownband/actions/workflows/ci.yml/badge.svg"></a>
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/license-MIT-3FD8A0"></a>
  <img alt="Python 3.11+" src="https://img.shields.io/badge/python-3.11%2B-5CC8E6">
</p>

<p align="center">
  <img src="docs/images/hero.png" alt="OwnBand on a phone: Today, Recovery breakdown and Coach (synthetic data)" width="900">
</p>

> **Not a medical device.** OwnBand is a hobby and research tool. It does not diagnose, treat or prevent any
> condition. Wrist photoplethysmography (PPG) is not medical-grade. Talk to a doctor about your health.
>
> **Not affiliated with or endorsed by WHOOP, Inc.** WHOOP is a trademark of its owner. OwnBand only works
> *with* a band you own, by reading the data it already records.

## What it is

OwnBand reads what your band has already recorded, analyses it on your own computer and shows it in a
dashboard you host yourself, with an optional AI coach that explains the numbers. It is not a replacement
for the band maker's app or service; it is a way to see, keep and understand your own data.

- **Your data stays with you.** Raw Bluetooth frames, the analysis and the dashboard all run on your
  machine. No account, no cloud, no telemetry.
- **Glass box, not black box.** Every score is broken down into its parts, with the exact formula one tap away
  ([methodology](docs/methodology.md)).
- **Useful from night one.** Until your personal baseline exists (3 nights), recovery is shown as
  *provisional*, compared against population reference ranges, and clearly labelled as such.
- **Honest about uncertainty.** Sleep stages are an *estimate* and say so; poor-quality nights are flagged
  instead of silently scored.

## Features

| | |
|---|---|
| **Today** | Recovery ring with a one-line explanation, HRV and resting heart rate vs your baseline, last night's sleep and the day's heart rate — on one phone screen, no scrolling. |
| **Sleep** | Sleep window, efficiency, wake-ups, a hypnogram (wake / REM / light / deep, marked as an estimate) and overnight heart rate and HRV on a shared time axis. |
| **Recovery** | The score as an equation: starting point + HRV term + resting-HR term, each with its value, baseline and points. |
| **Heart rate** | 24-hour hourly heart rate with min–max bands, sleep blocks and a resting-HR reference line. |
| **Trends** | 7 / 30 / 90 days of recovery, HRV and resting HR with a personal normal band, and sleep duration. |
| **Coach** *(optional)* | A chat agent that reads your exported numbers and explains what changed and why. Uses the Anthropic API or a local Claude CLI; off unless you configure it. |
| **PWA** | Installable on iPhone and Android, works offline, dark and light theme, English, Polish and Spanish. |

## Screenshots

<p align="center">
  <img src="docs/images/provisional-dark.png" width="200" alt="Provisional recovery on night one">
  <img src="docs/images/sleep-light.png" width="200" alt="Sleep: hypnogram and overnight heart rate and HRV">
  <img src="docs/images/trends-dark.png" width="200" alt="Trends over 30 days">
  <img src="docs/images/coach-empty-light.png" width="200" alt="Coach">
</p>
<p align="center"><img src="docs/images/desktop-today-dark.png" width="820" alt="Desktop layout"></p>

All screenshots use the synthetic sample data from `scripts/make_sample.py`.

## How it works

```
 band (BLE) ──► ownband sync ──► data/raw/*.jsonl ──► ownband analyze ──► data/export/*.json
                                 (raw frames)        (sleep, HRV,      (nights, days, meta)
                                                      RHR, stages,             │
                                                      recovery)                ▼
                                                                   ownband serve (127.0.0.1)
                                                                    ├── /        dashboard (PWA)
                                                                    ├── /data/   your export
                                                                    └── /api/    Coach (optional) ──► Anthropic API
                                                                                                    or local Claude CLI
```

1. **Sync** — `ownband sync` connects to the band over Bluetooth LE, asks for its stored history and saves the
   raw frames, untouched, to `data/raw/`.
2. **Analyze** — `ownband analyze` decodes the frames (1 Hz heart rate, RR intervals, motion, skin temperature),
   detects the main sleep period, computes nightly HRV (RMSSD), resting heart rate, breathing rate, an
   estimated hypnogram, baselines and recovery, and writes three JSON files
   ([data contract](docs/data-contract.md)).
3. **Serve** — `ownband serve` hosts the dashboard and the data on `127.0.0.1`. Reach it from your phone
   through a private network such as Tailscale ([self-hosting](docs/self-hosting.md)).

## Quickstart

Requirements: Linux with Bluetooth (BlueZ), Python 3.11+ and [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/jakubkornafel/ownband && cd ownband
make install          # uv sync with dev + coach extras
make sample serve     # try the dashboard on synthetic data: http://127.0.0.1:8799
```

With your band:

```bash
cp .env.example .env  # optional: time zone, age band, device address, coach…
make sync             # pull history over Bluetooth (keep the band close)
make analyze          # write data/export/*.json
make serve            # open http://127.0.0.1:8799
```

Optional sleep stages (needs the public PhysioNet dataset, ~1 GB, and scikit-learn):

```bash
make models           # download sleep-accel, train the model into models/ (never committed)
make analyze
```

## Compatibility & limitations

| Device | Status |
|---|---|
| WHOOP 5.0 (works with) | History sync, HR/RR/motion/skin-temperature decoding — tested on firmware 50.43.x, see below |
| WHOOP 4.0 / MG | Untested; the frame format may differ |
| Standard BLE heart-rate straps, Polar, Garmin | Not yet — on the roadmap. The analysis only needs 1 Hz heart rate, RR intervals and motion, so adapters are welcome ([CONTRIBUTING](CONTRIBUTING.md)) |

**Important — firmware 50.43.x:** reading the stored history requires a valid membership certificate on
the band. It is valid for 45 days and is renewed by the official app. Without a valid certificate, only
the standard Bluetooth heart-rate service (0x2A37) is available, in real time, with no history. OwnBand does
not bypass or alter this mechanism.

Other limitations:

- Discovery picks the first Bluetooth device whose name starts with `WHOOP` (configurable with
  `OWNBAND_DEVICE_NAME_PREFIX`, or pin one with `OWNBAND_DEVICE_ADDRESS`).
- Linux with BlueZ is the only tested platform for sync; the dashboard runs in any modern browser.
- The protocol is undocumented and may change with firmware updates.
- Wrist PPG is not medical-grade; see [Methodology and limitations](#methodology-and-limitations).

## Privacy model

- Everything runs locally. OwnBand makes **no network requests** of its own, except Bluetooth to your band and,
  only if you enable the Coach, the model provider you choose.
- With the Coach enabled, each question sends a compact summary of your last 30 nights (plus three nights
  in more detail) to that provider. Leave `OWNBAND_COACH_PROVIDER=off` to keep everything offline.
- The server binds to `127.0.0.1` and has no authentication, by design. Never expose it to the public
  internet; use a private network (e.g. `tailscale serve`, not Funnel).
- `data/`, `models/` and `.env` are git-ignored. Raw frames contain your health data: back them up like any
  other personal record.

## Methodology and limitations

Read [docs/methodology.md](docs/methodology.md) before trusting a number. In short:

- **HRV** is the median RMSSD of clean, still 5-minute windows during sleep, from PPG-derived RR intervals.
- **Recovery** = 50 + HRV term (±35) + resting-HR term (±15) against your 14-night baseline. Before 3 nights
  it is *provisional*: compared with a blend of your nights and population reference ranges, damped to 20–80.
- **Sleep stages** are an estimate (wake/NREM/REM after Walch et al. 2019, plus an unvalidated deep-sleep
  heuristic). Treat them as night-to-night trends, not as polysomnography.
- No gold-standard validation against ECG or PSG on this device has been done yet.

## Roadmap

- [ ] Packaged releases (`pipx install ownband`) and a systemd timer for daily sync
- [ ] Respiratory rate and skin temperature trends in the dashboard
- [ ] Journal (alcohol, caffeine, illness, training) and its effect on recovery
- [ ] Training load / strain from daytime heart rate
- [ ] Validation study against a chest strap (ECG RR) and home sleep tests
- [ ] Adapters for other devices: standard BLE heart-rate straps (0x180D/0x2A37 with RR intervals), Polar, Garmin
- [ ] Export to CSV / Parquet

## Contributing

Bug reports, protocol notes for other firmware and adapters are very welcome — see
[CONTRIBUTING.md](CONTRIBUTING.md). Please never attach raw recordings or exports of your own data to issues.
Security issues: [SECURITY.md](SECURITY.md).

## Acknowledgements and prior art

- **[goose](https://github.com/b-nnett/goose)** by b-nnett — an inspiration and the protocol reference for the
  BLE command set and frame layout. No code from goose is used; OwnBand's implementation is independent Python
  written from observing the protocol.
- **Walch O, Huang Y, Forger D, Goldstein C.** *Sleep stage prediction with raw acceleration and
  photoplethysmography heart rate data derived from a consumer wearable device.* SLEEP 42(12), 2019.
  doi:[10.1093/sleep/zsz180](https://doi.org/10.1093/sleep/zsz180). The stage features follow the method
  described in the paper; the implementation is our own.
- **PhysioNet sleep-accel dataset** (Walch, 2019), v1.0.0,
  [physionet.org/content/sleep-accel/1.0.0](https://physionet.org/content/sleep-accel/1.0.0/), licensed under the
  [Open Data Commons Attribution License v1.0](https://opendatacommons.org/licenses/by/1-0/). Also cite:
  Goldberger AL et al. *PhysioBank, PhysioToolkit, and PhysioNet.* Circulation 101(23):e215–e220, 2000.
  The dataset and the trained weights are **not** included in this repository; `make models` downloads and
  trains them locally.
- Population HRV reference ranges are approximate, after Umetani et al. 1998 (J Am Coll Cardiol 31(3)) and
  Nunan et al. 2010 (Pacing Clin Electrophysiol 33(11)).
- [Inter](https://rsms.me/inter/) typeface by Rasmus Andersson (SIL Open Font License 1.1), bundled for offline use.

## License

[MIT](LICENSE) © 2026 SofiaLabs. Bundled third-party assets keep their own licenses (Inter: OFL 1.1).
