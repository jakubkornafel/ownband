# Contributing to OwnBand

Thanks for helping. OwnBand handles health data, so a few rules matter more than usual.

## Ground rules

- **Never share personal data.** Do not attach raw recordings (`data/raw/*.jsonl`), exports or screenshots of
  real data to issues or pull requests. Use `scripts/make_sample.py` or minimal synthetic frames in tests.
- **No code from unlicensed projects.** Protocol knowledge is welcome; copied code from repositories without
  a license is not. Describe what you observed and write your own implementation.
- **Keep it local-first.** No telemetry, no third-party network calls, no CDN assets.
- **Methods change docs.** If you change a threshold or formula, update `docs/methodology.md` and, if the
  output changes, `docs/data-contract.md` and the dashboard formula preview (`dashboard/js/recovery.js`).

## Development

```bash
make install     # uv sync --all-extras
make test        # pytest
make lint        # ruff
make sample      # regenerate synthetic dashboard data
make serve       # http://127.0.0.1:8799
```

The dashboard is plain ES modules with no build step: edit and reload. Check it at 390×844 in both themes
and all three languages (EN/PL/ES); the Today screen must fit without scrolling.

## Pull requests

- One topic per PR, with a short description of the why.
- Add or update tests for analysis changes (`tests/`); they must run without network or models.
- Use conventional, imperative commit subjects (`analysis: ignore RR outliers above 2 s`).
- Update `CHANGELOG.md` under *Unreleased*.

## Supporting another device

The analysis needs per-second samples with heart rate, RR intervals (ms) and a motion intensity. A new
adapter should produce the same `Sample` records as `ownband.decode` and document its frame format in
`docs/methodology.md`.

## Code of conduct

By participating you agree to the [Code of Conduct](CODE_OF_CONDUCT.md).
