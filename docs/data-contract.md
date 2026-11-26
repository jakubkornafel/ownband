# Data contract: analysis → dashboard

The analysis (`ownband analyze`) writes JSON files to `$OWNBAND_EXPORT_DIR` (default `data/export/`).
The dashboard reads only these files.

- Times: ISO 8601 with the local UTC offset; the time zone comes from `OWNBAND_TZ` or the system.
- A missing value is `null`.
- Methods behind each field are described in [methodology.md](methodology.md).

The examples below use `//` comments for explanation; the real files are plain JSON.

## 1. `$OWNBAND_EXPORT_DIR/nights.json`: list of nights (newest last)

```json
[{
  "date": "2026-03-14",              // wake-up day
  "sleep_start": "2026-03-13T23:20:00+01:00",
  "sleep_end": "2026-03-14T07:05:00+01:00",
  "time_in_bed_min": 465, "asleep_min": 430, "awake_min": 35,
  "efficiency_pct": 92.5,
  "stages_min": {"light": 230, "deep": 85, "rem": 115},   // optional; null values when not computed
  "stages_method": "estimate",       // optional: "estimate" = stages estimated without EEG (methodology §8); null/absent = stages not computed
  "hrv_rmssd_ms": 48.0,              // main nightly HRV (methodology §3)
  "hrv_rmssd_baseline_ms": 45.5,     // personal mean of up to 14 previous nights (null when < 3)
  "rhr_bpm": 56,                     // resting heart rate during sleep
  "rhr_baseline_bpm": 57,            // personal mean of up to 14 previous nights (null when < 3)
  "resp_rate_bpm": 14.2,
  "skin_temp_delta_c": 0.1,          // vs. personal mean of previous nights (null when < 3)
  "recovery_pct": 62,                // 0-100, OwnBand's own formula (methodology §5)
  "recovery_basis": "personal",      // optional: "personal" | "provisional" | null (methodology §5)
  "baseline_nights": 9,              // optional: previous nights that contributed to the baseline
  "hrv_ref_ms": null,                // optional: blended HRV base used for a provisional score; null when personal
  "rhr_ref_bpm": null,               // optional: blended RHR base used for a provisional score; null when personal
  "reference": {                     // optional: population reference, for orientation only
    "hrv_rmssd_ms": [27.6, 35, 42.4],  // [low, mid, high]
    "rhr_bpm": [55.3, 60, 64.7],       // [low, mid, high]
    "age_band": "30-39",               // "18-29" | "30-39" | "40-49" | "50-59" | "60+" | "adult"
    "source": "population"
  },
  "data_quality": "good",            // good | partial | poor
  "hypnogram": [{"t": "2026-03-13T23:20:00+01:00", "state": "light"}],
                                     // state changes: asleep | awake | light | deep | rem
                                     // stages_method = "estimate": awake|light|deep|rem on 30-s epochs; otherwise asleep|awake per 1 min
  "hrv_series": [{"t": "...", "rmssd_ms": 46.3}],   // e.g. every 5 min during sleep
  "hr_series": [{"t": "...", "bpm": 58}]            // e.g. every 1-5 min during sleep
}]
```

Example of a provisional night (night 2, one previous night available, age band unknown):

```json
{
  "recovery_pct": 55,
  "recovery_basis": "provisional",
  "baseline_nights": 1,
  "hrv_rmssd_baseline_ms": null,
  "rhr_baseline_bpm": null,
  "hrv_ref_ms": 36.7,
  "rhr_ref_bpm": 59.3,
  "reference": {"hrv_rmssd_ms": [26.3, 35, 43.7], "rhr_bpm": [55.3, 60, 64.7],
                "age_band": "adult", "source": "population"}
}
```

## 2. `$OWNBAND_EXPORT_DIR/days.json`: calendar days

```json
[{"date": "2026-03-14", "hr_avg_bpm": 72, "hr_max_bpm": 131, "hr_min_bpm": 54,
  "wear_min": 1390, "hr_hourly": [{"hour": 0, "avg": 60, "min": 55, "max": 71}]}]
```

## 3. `$OWNBAND_EXPORT_DIR/meta.json`

```json
{"last_sync": "2026-03-14T08:30:00+01:00", "device": "WHOOP 5.0", "battery_pct": null, "generated_at": "..."}
```

## 4. Compatibility

- Fields marked optional may be absent in files written by older versions; new optional fields
  may be added in future versions.
- Consumers must treat any unknown or missing field as optional and must not fail on it.
- `null` always means "no data" (not computed, not enough history, or not measured), never zero.
