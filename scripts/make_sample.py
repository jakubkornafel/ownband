#!/usr/bin/env python3
"""Generate 100 % synthetic sample data in the export format (docs/data-contract.md).

No real recording is used: every night, heart-rate curve and hypnogram comes from a seeded
random model with plausible physiology. Recovery uses the same code as the analysis
(ownband.analysis.reference), including the provisional score of the first nights.

    python scripts/make_sample.py [--out dashboard/sample] [--nights 45] [--end YYYY-MM-DD] [--seed 7]
"""
from __future__ import annotations

import argparse
import json
import math
import random
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from ownband.analysis import reference  # noqa: E402

TZ_NAME = "Europe/Berlin"   # any IANA zone; the sample is not tied to a person or place


def clamp(x, lo, hi):
    return max(lo, min(hi, x))


class Gen:
    def __init__(self, seed: int, tz):
        self.r = random.Random(seed)
        self.tz = tz

    def iso(self, dt: datetime) -> str:
        return dt.replace(second=0, microsecond=0).isoformat()

    def night(self, d: date, hrv: float, rhr: float):
        r, tz = self.r, self.tz
        bed = datetime(d.year, d.month, d.day, 23, 20, tzinfo=tz) - timedelta(days=1)
        bed += timedelta(minutes=r.gauss(0, 30))
        wake = datetime(d.year, d.month, d.day, 7, 5, tzinfo=tz) + timedelta(minutes=r.gauss(0, 25))
        if d.weekday() >= 5:
            wake += timedelta(minutes=r.randint(20, 70))
        total = int((wake - bed).total_seconds() // 60)
        # minute-by-minute state: wake bouts inside the night
        awake = [False] * total
        for _ in range(r.choice([1, 2, 2, 3, 3, 4])):
            at = r.randint(30, total - 20)
            for k in range(at, min(total, at + r.choice([2, 3, 4, 6, 9]))):
                awake[k] = True
        for k in range(total - r.randint(2, 6), total):
            awake[k] = True
        # stage cycles (~90 min): light -> deep -> light -> REM; deep early, REM late
        states, minute = [], 0
        while minute < total:
            f = minute / total
            for st, m in (("light", r.randint(15, 28)), ("deep", max(4, int(r.randint(22, 40) * (1.15 - f)))),
                          ("light", r.randint(10, 22)), ("rem", int(r.randint(8, 16) * (0.6 + 1.5 * f)))):
                states += [st] * m
                minute += m
        states = ["awake" if a else s for s, a in zip(states[:total], awake, strict=False)]
        hyp, prev = [], None
        for k, s in enumerate(states):
            if s != prev:
                hyp.append({"t": self.iso(bed + timedelta(minutes=k)), "state": s})
                prev = s
        hyp.append({"t": self.iso(wake), "state": "awake"})
        stages_min = {k: states.count(k) for k in ("light", "deep", "rem")}
        hr_s, hrv_s = [], []
        for k in range(total):
            f = k / total
            base = rhr + 8 * math.exp(-f * 4.5) + 3 * f ** 3 + (5 if states[k] == "awake" else 0)
            base += {"deep": -2.0, "rem": 2.5}.get(states[k], 0)
            hr_s.append({"t": self.iso(bed + timedelta(minutes=k)), "bpm": round(base + r.gauss(0, 1.4))})
        for k in range(0, total, 5):
            f = k / total
            v = hrv * (0.8 + 0.3 * math.sin(math.pi * min(f * 1.2, 1))) * (1.15 if states[k] == "deep" else 1)
            v = round(max(v + r.gauss(0, hrv * .08), 6), 1)
            hrv_s.append({"t": self.iso(bed + timedelta(minutes=k)), "rmssd_ms": v})
        n_awake = sum(awake)
        return {
            "sleep_start": self.iso(bed), "sleep_end": self.iso(wake),
            "time_in_bed_min": total, "asleep_min": total - n_awake, "awake_min": n_awake,
            "efficiency_pct": round(100 * (total - n_awake) / total, 1),
            "stages_min": stages_min, "stages_method": "estimate",
            "hypnogram": hyp, "hrv_series": hrv_s, "hr_series": hr_s,
        }

    def day(self, d: date, rhr: float):
        r, out = self.r, []
        for h in range(24):
            if h < 7:
                avg, spread = rhr + 4 + r.gauss(0, 1.5), (4, 10)
            else:
                avg, spread = rhr + 16 + 6 * math.sin((h - 7) / 16 * math.pi) + r.gauss(0, 4), (12, 30)
            if h in (7, 18) and r.random() < 0.45:   # commute by bike / workout
                avg, spread = avg + 24, (20, 55)
            lo, hi = avg - r.uniform(*spread) * 0.5, avg + r.uniform(*spread)
            out.append({"hour": h, "avg": round(avg), "min": round(lo), "max": round(hi)})
        allm = [x["min"] for x in out] + [x["max"] for x in out]
        return {"date": d.isoformat(), "hr_avg_bpm": round(sum(x["avg"] for x in out) / 24),
                "hr_max_bpm": max(allm), "hr_min_bpm": min(allm), "wear_min": 1440 - r.randint(10, 60),
                "hr_hourly": out}


def main(argv=None) -> int:
    from zoneinfo import ZoneInfo
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(Path(__file__).resolve().parents[1] / "dashboard" / "sample"))
    ap.add_argument("--nights", type=int, default=45)
    ap.add_argument("--end", default="2026-11-26")
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args(argv)
    tz = ZoneInfo(TZ_NAME)
    g = Gen(a.seed, tz)
    end = date.fromisoformat(a.end)
    dates = [end - timedelta(days=a.nights - 1 - i) for i in range(a.nights)]
    gap, poor = dates[17], dates[30]
    ref = reference.reference_for(None)
    nights, days, hist_h, hist_r = [], [], [], []
    trend = 46.0
    for i, d in enumerate(dates):
        stress = 0.78 if 24 <= i <= 27 else 1.0          # a few weaker nights (a cold)
        trend += 0.15 * (46.0 - trend) + g.r.gauss(0, 0.6)
        hrv = round(clamp(trend * stress * (1 + g.r.gauss(0, 0.09)), 18, 90), 1)
        rhr = round(55 + (1 - stress) * 22 - (hrv - 46) * 0.12 + g.r.gauss(0, 1.2))
        if d == gap:
            days.append({"date": d.isoformat(), "hr_avg_bpm": None, "hr_max_bpm": None, "hr_min_bpm": None,
                         "wear_min": 0, "hr_hourly": []})
            continue
        n = {"date": d.isoformat(), **g.night(d, hrv, rhr)}
        quality = "poor" if d == poor else "good"
        n_hrv = None if quality == "poor" else hrv
        prev_h, prev_r = hist_h[-14:], hist_r[-14:]
        hb = round(sum(prev_h) / len(prev_h), 1) if len(prev_h) >= 3 else None
        rb = round(sum(prev_r) / len(prev_r)) if len(prev_r) >= 3 else None
        n.update({"hrv_rmssd_ms": n_hrv, "hrv_rmssd_baseline_ms": hb, "rhr_bpm": rhr, "rhr_baseline_bpm": rb,
                  "resp_rate_bpm": round(14.2 + g.r.gauss(0, 0.4), 1),
                  "skin_temp_delta_c": round(g.r.gauss(0, 0.15) + (0.45 if stress < 1 else 0), 2) if hb else None,
                  "data_quality": quality, "reference": ref.as_json(),
                  "baseline_nights": min(len(prev_h), len(prev_r)), "hrv_ref_ms": None, "rhr_ref_bpm": None})
        if quality == "poor":
            n["hrv_series"] = []
        personal = reference.recovery_pct(n_hrv, hb, rhr, rb)
        if personal is not None:
            n["recovery_pct"], n["recovery_basis"] = personal, "personal"
        else:
            href = round(reference.blended_base(prev_h, ref.hrv_mid), 1)
            rref = round(reference.blended_base(prev_r, ref.rhr_mid), 1)
            prov = reference.recovery_pct(n_hrv, href, rhr, rref, damping=reference.PROVISIONAL_DAMPING)
            n["recovery_pct"], n["recovery_basis"] = prov, ("provisional" if prov is not None else None)
            if prov is not None:
                n["hrv_ref_ms"], n["rhr_ref_bpm"] = href, rref
        nights.append(n)
        if n_hrv is not None:
            hist_h.append(n_hrv)
        hist_r.append(rhr)
        days.append(g.day(d, rhr))
    last = datetime.fromisoformat(nights[-1]["sleep_end"]) + timedelta(minutes=42)
    meta = {"last_sync": last.isoformat(), "device": "Sample device", "battery_pct": 64,
            "generated_at": last.isoformat(), "sample": True}
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    for name, obj in (("nights", nights), ("days", days), ("meta", meta)):
        (out / f"{name}.json").write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")))
    print(f"{len(nights)} nights -> {out}  recovery: {[x['recovery_pct'] for x in nights]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
