"""Analysis pipeline: raw/*.jsonl -> export/{nights,days,meta}.json (see docs/data-contract.md).

    ownband analyze

Idempotent: always recomputes everything from all raw files (deduplicated by timestamp).
Methods and thresholds: docs/methodology.md.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import sys
from pathlib import Path

import numpy as np

from .. import config, decode
from . import hrv, reference, sleep, stages

WIN_S = 300                      # HRV window
STABLE_MIN_CLEAN = 0.8           # stable window: >= 80 % clean beats ...
MIN_STABLE_WINDOWS = 3           # ... and no wake minutes; at least 3 windows per night
MIN_RESP_WINDOWS = 6
RHR_PERCENTILE = 10              # RHR = 10th percentile of per-minute HR during sleep
BASELINE_NIGHTS = reference.BASELINE_NIGHTS
MIN_BASELINE_NIGHTS = reference.MIN_BASELINE_NIGHTS
SKIN_TEMP_RANGE_C = (25.0, 40.0)
SKIN_WARMUP_S = 600              # skin temperature needs ~10 min to settle after putting the band on
WEAR_GAP_S = 60                  # a gap in k=18 samples > 60 s means the band was off


def _tz():
    return config.get().tz


def iso(t: float) -> str:
    return dt.datetime.fromtimestamp(t, _tz()).isoformat(timespec="seconds")


def local_date(t: float) -> str:
    return dt.datetime.fromtimestamp(t, _tz()).date().isoformat()


def r1(x):
    return None if x is None else round(float(x), 1)


def hypnogram(p: sleep.SleepPeriod, st: stages.StageResult | None = None):
    """State changes. Without stages: asleep/awake minutes; with stages: 30 s epochs awake/light/deep/rem."""
    if st is None:
        seq = zip(p.t, ("awake" if a else "asleep" for a in p.awake), strict=False)
    else:
        seq = zip(st.t, (stages.STATES[s] for s in st.state), strict=False)
    out, prev = [], None
    for t, state in seq:
        if state != prev:
            out.append({"t": iso(t), "state": state})
            prev = state
    out.append({"t": iso(p.end), "state": "awake"})
    return out


def analyze_night(p, ep, beats, temp_by_min, sec=None, model=None):
    t_b, rr_b, brk_b = beats
    i0 = int(np.searchsorted(ep.t, p.start))
    worn = ep.worn[i0:i0 + len(p.t)]
    hr_min = ep.hr[i0:i0 + len(p.t)]

    windows = hrv.window_metrics(t_b, rr_b, brk_b, p.start, p.end, WIN_S)
    for w in windows:
        k = (w["t0"] - p.start) // 60
        w["stable"] = (w["rmssd"] is not None and w["clean_frac"] >= STABLE_MIN_CLEAN
                       and not p.awake[k:k + WIN_S // 60].any())
    stable = [w for w in windows if w["stable"]]
    valid = [w for w in windows if w["rmssd"] is not None]

    hrv_ms = float(np.median([w["rmssd"] for w in stable])) if len(stable) >= MIN_STABLE_WINDOWS else None
    resp = [w["resp"] for w in stable if w["resp"] is not None]
    asleep_hr = hr_min[~p.awake & ~np.isnan(hr_min)]
    rhr = int(round(np.percentile(asleep_hr, RHR_PERCENTILE))) if len(asleep_hr) >= 60 else None

    temps = [temp_by_min[t] for t, a in zip(p.t, p.awake, strict=False) if not a and t in temp_by_min]
    skin = float(np.median(temps)) if len(temps) >= 60 else None

    worn_frac = float(worn.mean()) if len(worn) else 0.0
    valid_frac = len(valid) / max(1, len(windows))
    if worn_frac >= 0.95 and valid_frac >= 0.7 and len(stable) >= 6:
        quality = "good"
    elif worn_frac >= 0.8 and len(stable) >= MIN_STABLE_WINDOWS:
        quality = "partial"
    else:
        quality = "poor"

    # stages: an estimate (stages.py); without a model or data -> null
    st = None
    if model is not None and sec is not None:
        st = stages.estimate(model, p.start, p.end, p.awake, *sec, beats)

    tib = len(p.t)
    awake = int(p.awake.sum())
    night = {
        "date": local_date(p.end),
        "sleep_start": iso(p.start),
        "sleep_end": iso(p.end),
        "time_in_bed_min": tib,
        "asleep_min": tib - awake,
        "awake_min": awake,
        "efficiency_pct": round(100 * (tib - awake) / tib, 1),
        "stages_min": stages.stage_minutes(st) if st else {"light": None, "deep": None, "rem": None},
        "stages_method": "estimate" if st else None,
        "hrv_rmssd_ms": r1(hrv_ms),
        "hrv_rmssd_baseline_ms": None,
        "rhr_bpm": rhr,
        "rhr_baseline_bpm": None,
        "resp_rate_bpm": r1(np.median(resp)) if len(resp) >= MIN_RESP_WINDOWS else None,
        "skin_temp_delta_c": None,
        "recovery_pct": None,
        "recovery_basis": None,
        "baseline_nights": 0,
        "hrv_ref_ms": None,
        "rhr_ref_bpm": None,
        "reference": None,
        "data_quality": quality,
        "hypnogram": hypnogram(p, st),
        "hrv_series": [{"t": iso(w["t0"]), "rmssd_ms": r1(w["rmssd"])} for w in valid],
        "hr_series": [{"t": iso(t), "bpm": int(round(h))} for t, h in zip(p.t, hr_min, strict=False)
                      if not np.isnan(h)],
    }
    # helper data (not exported): skin temperature for its baseline + diagnostics
    diag = {
        "skin_temp_c": skin,
        "wake_bouts": sleep.wake_bouts(p.awake),
        "n_windows": len(windows), "n_valid": len(valid), "n_stable": len(stable),
        "n_resp": len(resp),
        "hrv_all_valid_median": float(np.median([w["rmssd"] for w in valid])) if valid else None,
        "hrv_last_third_stable_median": _last_third(stable, p),
        "rem_onsets_min": stages.rem_cycles(st)[0] if st else None,
        "rem_cycle_min": stages.rem_cycles(st)[1] if st else None,
        "model_wake_frac": float((st.p_wake_model[st.state != stages.AWAKE] > 0.5).mean()) if st else None,
    }
    return night, diag


def _last_third(stable, p):
    cut = p.start + 2 * (p.end - p.start) / 3
    v = [w["rmssd"] for w in stable if w["t0"] >= cut]
    return float(np.median(v)) if v else None


recovery_pct = reference.recovery_pct


def apply_baselines(nights, diags, age: int | None = None):
    """Personal baseline = mean of up to 14 PREVIOUS nights (excluding the current one), null when < 3.

    Before that, a provisional recovery uses a blend of previous nights and a population reference
    (docs/methodology.md, section 5).
    """
    ref = reference.reference_for(age)
    for i, n in enumerate(nights):
        prev = nights[max(0, i - BASELINE_NIGHTS):i]
        prev_d = diags[max(0, i - BASELINE_NIGHTS):i]
        h = [x["hrv_rmssd_ms"] for x in prev if x["hrv_rmssd_ms"] is not None]
        r = [x["rhr_bpm"] for x in prev if x["rhr_bpm"] is not None]
        s = [d["skin_temp_c"] for d in prev_d if d["skin_temp_c"] is not None]
        if len(h) >= MIN_BASELINE_NIGHTS:
            n["hrv_rmssd_baseline_ms"] = r1(np.mean(h))
        if len(r) >= MIN_BASELINE_NIGHTS:
            n["rhr_baseline_bpm"] = int(round(np.mean(r)))
        if len(s) >= MIN_BASELINE_NIGHTS and diags[i]["skin_temp_c"] is not None:
            n["skin_temp_delta_c"] = round(diags[i]["skin_temp_c"] - float(np.mean(s)), 2)
        n["reference"] = ref.as_json()
        n["baseline_nights"] = min(len(h), len(r))
        personal = recovery_pct(n["hrv_rmssd_ms"], n["hrv_rmssd_baseline_ms"],
                                n["rhr_bpm"], n["rhr_baseline_bpm"])
        if personal is not None:
            n["recovery_pct"], n["recovery_basis"] = personal, "personal"
            continue
        hrv_ref = r1(reference.blended_base(h, ref.hrv_mid))
        rhr_ref = r1(reference.blended_base(r, ref.rhr_mid))
        provisional = recovery_pct(n["hrv_rmssd_ms"], hrv_ref, n["rhr_bpm"], rhr_ref,
                                   damping=reference.PROVISIONAL_DAMPING)
        if provisional is not None:
            n["recovery_pct"], n["recovery_basis"] = provisional, "provisional"
            n["hrv_ref_ms"], n["rhr_ref_bpm"] = hrv_ref, rhr_ref


def skin_temp_by_minute(samples, wrist_on=()):
    """Median skin temperature [C] per minute, excluding ~10 min of warm-up after putting the band on.

    Start of wear = a WRIST_ON event or the first sample after a k=18 gap > 60 s
    (a band that is off does not record k=18, so a gap also means it was put back on).
    """
    ts = np.array([s.ts for s in samples], np.int64)
    if not len(ts):
        return {}
    gap_starts = ts[np.r_[True, np.diff(ts) > WEAR_GAP_S]]
    starts = np.unique(np.r_[gap_starts, np.asarray(wrist_on, np.int64)])
    last_start = starts[np.searchsorted(starts, ts, side="right") - 1]
    out = {}
    for s, warm in zip(samples, ts - last_start >= SKIN_WARMUP_S, strict=False):
        c = s.skin_temp_raw / 100
        if warm and s.hr > 0 and SKIN_TEMP_RANGE_C[0] <= c <= SKIN_TEMP_RANGE_C[1]:
            out.setdefault(s.ts // 60 * 60, []).append(c)
    return {k: float(np.median(v)) for k, v in out.items()}


def build_days(ts, hr, ep):
    days = {}
    loc = [dt.datetime.fromtimestamp(t, _tz()) for t in ep.t]
    for i, d in enumerate(loc):
        if ep.worn[i] and not np.isnan(ep.hr[i]):
            days.setdefault(d.date().isoformat(), {}).setdefault(d.hour, []).append(ep.hr[i])
    sec_by_day = {}
    for t, h in zip(ts, hr, strict=False):
        if h > 0:
            sec_by_day.setdefault(local_date(t), []).append(h)
    out = []
    for day in sorted(days):
        hours = days[day]
        allm = [h for v in hours.values() for h in v]
        out.append({
            "date": day,
            "hr_avg_bpm": int(round(np.mean(sec_by_day[day]))),
            "hr_max_bpm": int(round(max(allm))),
            "hr_min_bpm": int(round(min(allm))),
            "wear_min": len(allm),
            "hr_hourly": [{"hour": h, "avg": int(round(np.mean(v))), "min": int(round(min(v))),
                           "max": int(round(max(v)))} for h, v in sorted(hours.items())],
        })
    return out


def write_json(out_dir: Path, name: str, obj) -> None:
    os.makedirs(out_dir, exist_ok=True)
    path = Path(out_dir) / name
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)  # atomic: the dashboard never reads half a file


def main(argv=None) -> int:
    cfg = config.get()
    raw = decode.load_raw()
    if not raw.samples:
        sys.exit(f"no k=18 samples in {cfg.raw_dir}/*.jsonl (run `ownband sync` first)")
    S = raw.samples
    ts = np.array([s.ts for s in S])
    hr = np.array([s.hr for s in S])
    motion = np.array([s.motion for s in S])

    ep = sleep.to_epochs(ts, hr, motion)
    beats = hrv.build_beats(ts, hr, [s.rr for s in S])
    temp_by_min = skin_temp_by_minute(S, raw.wrist_on)

    # one night per wake-up date: the longest sleep period
    best = {}
    for p in sleep.detect_sleep(ep):
        d = local_date(p.end)
        if d not in best or len(p.t) > len(best[d].t):
            best[d] = p
    model = stages.load_model()
    if model is None:
        print("no sleep-stage model -> stages skipped (run `ownband train-stages`, see docs/methodology.md)")
    sec = (ts, hr, motion)
    pairs = [analyze_night(best[d], ep, beats, temp_by_min, sec, model) for d in sorted(best)]
    nights = [n for n, _ in pairs]
    diags = [d for _, d in pairs]
    apply_baselines(nights, diags, cfg.age)

    meta = {
        "last_sync": iso(raw.last_rx) if raw.last_rx else None,
        "device": cfg.device_label,
        "battery_pct": int(round(raw.battery[-1][1])) if raw.battery else None,
        "generated_at": dt.datetime.now(cfg.tz).isoformat(timespec="seconds"),
    }
    write_json(cfg.export_dir, "nights.json", nights)
    write_json(cfg.export_dir, "days.json", build_days(ts, hr, ep))
    write_json(cfg.export_dir, "meta.json", meta)

    print(f"samples: {len(S)}  ({iso(ts[0])} .. {iso(ts[-1])})  RR beats: {len(beats[1])}")
    for n, d in zip(nights, diags, strict=False):
        print(f"{n['date']}: sleep {n['sleep_start'][11:16]}-{n['sleep_end'][11:16]}  "
              f"asleep {n['asleep_min']} min, awake {n['awake_min']} ({d['wake_bouts']} bouts), "
              f"eff {n['efficiency_pct']}%  | HRV {n['hrv_rmssd_ms']} ms "
              f"(stable windows {d['n_stable']}/{d['n_windows']})  RHR {n['rhr_bpm']}  "
              f"resp {n['resp_rate_bpm']}  recovery {n['recovery_pct']} ({n['recovery_basis']})  "
              f"[{n['data_quality']}]")
    print(f"wrote {cfg.export_dir}/nights.json ({len(nights)}), days.json, meta.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
