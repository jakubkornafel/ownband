"""Population reference values and the recovery formulas (personal and provisional).

The personal score needs a baseline of at least 3 previous nights. Before that, a *provisional*
score compares the night against a blend of the user's own nights and a population reference,
with damped amplitude. See docs/methodology.md, section 5.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

MIN_BASELINE_NIGHTS = 3
BASELINE_NIGHTS = 14
PRIOR_WEIGHT_K = 2          # weight of the population reference, in "nights"
PROVISIONAL_DAMPING = 0.6   # provisional score range: 50 +/- 30
IQR_FACTOR = 0.67           # mid +/- 0.67 SD ~ interquartile range of a normal distribution

# Nocturnal RMSSD [ms] by age band: (mid, SD). Approximate, for orientation only.
# Derived from Umetani et al. 1998 (24-h rMSSD by decade) and Nunan et al. 2010 (resting norms).
HRV_BY_AGE = (
    ((18, 29), "18-29", 43.0, 19.0),
    ((30, 39), "30-39", 35.0, 11.0),
    ((40, 49), "40-49", 31.0, 11.0),
    ((50, 59), "50-59", 25.0, 9.0),
    ((60, 130), "60+", 22.0, 7.0),
)
HRV_ADULT = ("adult", 35.0, 13.0)
RHR_SLEEP = (60.0, 7.0)     # sleeping resting heart rate [bpm]: (mid, SD), all ages


@dataclass(frozen=True)
class Reference:
    age_band: str
    hrv_mid: float
    hrv_sd: float
    rhr_mid: float
    rhr_sd: float

    def as_json(self) -> dict:
        def rng(mid, sd):
            return [round(mid - IQR_FACTOR * sd, 1), round(mid, 1), round(mid + IQR_FACTOR * sd, 1)]
        return {"hrv_rmssd_ms": rng(self.hrv_mid, self.hrv_sd), "rhr_bpm": rng(self.rhr_mid, self.rhr_sd),
                "age_band": self.age_band, "source": "population"}


def reference_for(age: int | None) -> Reference:
    band, mid, sd = HRV_ADULT
    if age is not None:
        for (lo, hi), name, m, s in HRV_BY_AGE:
            if lo <= age <= hi:
                band, mid, sd = name, m, s
                break
    return Reference(band, mid, sd, *RHR_SLEEP)


def _terms(hrv_ms, hrv_base, rhr, rhr_base):
    hrv_c = float(np.clip((hrv_ms / hrv_base - 1) / 0.25, -1, 1))
    rhr_c = float(np.clip((rhr_base - rhr) / (0.10 * rhr_base), -1, 1))
    return hrv_c, rhr_c


def recovery_pct(hrv_ms, hrv_base, rhr, rhr_base, damping: float = 1.0):
    """50 = a night at baseline. HRV +/-25 % = +/-1, RHR +/-10 % = -/+1 (lower is better).

    score = 50 + 50 * damping * (0.7 * hrv_c + 0.3 * rhr_c), clipped to 0..100.
    """
    if None in (hrv_ms, hrv_base, rhr, rhr_base) or not hrv_base or not rhr_base:
        return None
    hrv_c, rhr_c = _terms(hrv_ms, hrv_base, rhr, rhr_base)
    return int(round(np.clip(50 + 50 * damping * (0.7 * hrv_c + 0.3 * rhr_c), 0, 100)))


def blended_base(previous: list[float], ref_mid: float, k: int = PRIOR_WEIGHT_K) -> float:
    """Shrinkage baseline: (sum of the user's previous nights + K * reference) / (n + K)."""
    return (float(np.sum(previous)) + k * ref_mid) / (len(previous) + k)
