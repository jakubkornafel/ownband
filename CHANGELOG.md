# Changelog

All notable changes are documented here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)
and the project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.1.0] - 2026-11-26

### Added
- Bluetooth LE history sync and live heart rate for WHOOP 5.0 (`ownband sync`, `ownband live`), with device
  discovery by name prefix.
- Frame decoder: 1 Hz heart rate, RR intervals, motion, gravity, skin temperature, battery and wrist events.
- Analysis (`ownband analyze`): sleep window and wake bouts, nightly HRV (RMSSD), resting heart rate, breathing
  rate, skin-temperature delta, data quality, 14-night baselines and a transparent recovery score.
- Provisional recovery from the first night, against population reference ranges, until a personal
  baseline exists.
- Estimated sleep stages (wake/NREM/REM after Walch et al. 2019, deep-sleep heuristic) with a training script
  for the public PhysioNet dataset (`ownband train-stages`); weights are not distributed.
- Mobile-first PWA dashboard: Today, Sleep, Recovery breakdown, 24 h heart rate, Trends, Settings; dark and
  light themes; English, Polish and Spanish; offline support.
- Optional Coach chat (`/api/chat`, Server-Sent Events) via the Anthropic API or a local Claude CLI.
- `ownband serve`: one local server for dashboard, data and Coach API; generic SSH deploy script and
  systemd user unit.
- Synthetic sample data generator.

### Security
- The server only answers requests whose `Host` is localhost or listed in `OWNBAND_ALLOWED_HOSTS` (DNS
  rebinding), rejects foreign `Origin` headers (CSRF), requires `Content-Type: application/json` on
  `POST /api/chat` and never sends CORS headers.
