"""Sleep detection from movement (actigraphy) on 1-minute epochs.

    seconds --to_epochs--> minutes: worn, move_s (seconds with movement), hr
            --rest_blocks--> long rest blocks (main-sleep candidates)
            --refine--> onset / end + wake minutes inside (awakenings)
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

MOVE_THRESHOLD = 0.02     # motion intensity > 0.02 = a second with movement (rest ~0.007)
STILL_MAX_MOVE_S = 3      # "still" minute: <= 3 s of movement
QUIET_MAX_MOVE_S = 2      # stricter, for onset/end
REST_WINDOW_MIN = 31      # smoothing window (centred)
REST_MIN_FRACTION = 0.75  # min. share of still minutes in the window
MERGE_GAP_MIN = 20        # merge blocks separated by brief activity
MIN_SLEEP_MIN = 180       # main sleep >= 3 h
ONSET_QUIET_MIN = 10      # onset = start of the first 10 quiet minutes
WAKE_MOVE_S = 6           # wake minute: >= 6 s of movement
WAKE_MAJOR_MOVE_S = 20    # a single minute with >= 20 s of movement = awake
MIN_WORN_SAMPLES = 30     # worn minute: >= 30 samples with HR > 0
FINAL_SEARCH_MIN = 60     # search for final wake up to 60 min after the last quiet stretch
FINAL_HR_RISE_BPM = 8     # final wake = movement + HR >= sleep median + 8


@dataclass
class Epochs:
    t: np.ndarray        # minute start (unix)
    worn: np.ndarray     # bool
    move_s: np.ndarray   # number of seconds with movement
    hr: np.ndarray       # median HR (nan when missing)


@dataclass
class SleepPeriod:
    start: int           # unix, onset
    end: int             # unix, end (exclusive)
    awake: np.ndarray    # bool per minute in [start, end)
    t: np.ndarray        # minute starts


def to_epochs(ts, hr, motion) -> Epochs:
    ts = np.asarray(ts, np.int64)
    m = ts // 60
    m0, m1 = m.min(), m.max()
    n = int(m1 - m0 + 1)
    idx = (m - m0).astype(int)
    worn_cnt = np.bincount(idx, weights=(np.asarray(hr) > 0), minlength=n)
    move = np.bincount(idx, weights=(np.asarray(motion) > MOVE_THRESHOLD), minlength=n)
    hr_med = np.full(n, np.nan)
    order = np.argsort(idx, kind="stable")
    bounds = np.searchsorted(idx[order], np.arange(n + 1))
    hrs = np.asarray(hr, float)[order]
    for i in range(n):
        h = hrs[bounds[i]:bounds[i + 1]]
        h = h[h > 0]
        if len(h):
            hr_med[i] = np.median(h)
    return Epochs(t=(np.arange(n) + m0) * 60, worn=worn_cnt >= MIN_WORN_SAMPLES,
                  move_s=move.astype(int), hr=hr_med)


def _runs(mask):
    """[(start, end_exclusive)] of runs of True."""
    d = np.diff(np.r_[0, mask.astype(int), 0])
    return list(zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1), strict=True))


def rest_blocks(ep: Epochs):
    """Rest blocks (minute indices) >= MIN_SLEEP_MIN after smoothing and merging."""
    still = ep.worn & (ep.move_s <= STILL_MAX_MOVE_S)
    k = np.ones(REST_WINDOW_MIN) / REST_WINDOW_MIN
    frac = np.convolve(still.astype(float), k, mode="same")
    blocks = _runs(frac >= REST_MIN_FRACTION)
    merged = []
    for s, e in blocks:
        if merged and s - merged[-1][1] <= MERGE_GAP_MIN:
            merged[-1] = (merged[-1][0], e)
        else:
            merged.append((s, e))
    return [(s, e) for s, e in merged if e - s >= MIN_SLEEP_MIN]


def score_awake(move_s):
    """Per-minute wake: >= 2 consecutive minutes with >= 6 s of movement, or 1 minute with >= 20 s.

    Single short movements (turning over) remain sleep.
    """
    move_s = np.asarray(move_s)
    cand = move_s >= WAKE_MOVE_S
    awake = move_s >= WAKE_MAJOR_MOVE_S
    for s, e in _runs(cand):
        if e - s >= 2:
            awake[s:e] = True
    # a 1-minute gap between two wake bouts is still the same awakening
    gap = ~awake[1:-1] & awake[:-2] & awake[2:]
    awake[1:-1] |= gap
    return awake


def _final_arousal(ep: Epochs, quiet_end: int) -> int:
    """Sleep end: first wake minute (from movement) + HR jump >= 8 bpm after the last quiet stretch.

    After the last 10 fully quiet minutes there is often still light sleep with small movements
    (HR unchanged). Final wake = movement AND an HR rise above the median of the last hour of
    sleep. Without such an event within FINAL_SEARCH_MIN we keep the end of the quiet stretch.
    """
    ref = ep.hr[max(0, quiet_end - 60):quiet_end]
    ref = ref[~np.isnan(ref)]
    if not len(ref):
        return quiet_end
    hr_ref = np.median(ref)
    hi = min(len(ep.t), quiet_end + FINAL_SEARCH_MIN)
    awake = score_awake(ep.move_s[quiet_end:hi])
    for i in np.flatnonzero(awake):
        m = quiet_end + i
        h = ep.hr[m:m + 3]
        if not np.all(np.isnan(h)) and np.nanmax(h) >= hr_ref + FINAL_HR_RISE_BPM:
            return m
    return quiet_end


def refine(ep: Epochs, s: int, e: int) -> SleepPeriod | None:
    """Onset = first 10 quiet minutes in the block; end = final wake after the last 10 quiet minutes."""
    quiet = ep.worn & (ep.move_s <= QUIET_MAX_MOVE_S)
    # the smoothed block may overlap wake at its edges -> search in [s-15, e+15]
    lo, hi = max(0, s - REST_WINDOW_MIN // 2), min(len(quiet), e + REST_WINDOW_MIN // 2)
    q = quiet[lo:hi].astype(int)
    full = np.convolve(q, np.ones(ONSET_QUIET_MIN, int), mode="valid") == ONSET_QUIET_MIN
    hits = np.flatnonzero(full)
    if not len(hits):
        return None
    onset = lo + hits[0]
    end = _final_arousal(ep, lo + hits[-1] + ONSET_QUIET_MIN)
    if end - onset < MIN_SLEEP_MIN:
        return None
    awake = score_awake(ep.move_s[onset:end]) | ~ep.worn[onset:end]
    return SleepPeriod(start=int(ep.t[onset]), end=int(ep.t[end - 1] + 60),
                       awake=awake, t=ep.t[onset:end])


def detect_sleep(ep: Epochs) -> list[SleepPeriod]:
    out = []
    for s, e in rest_blocks(ep):
        p = refine(ep, s, e)
        if p is not None:
            out.append(p)
    return out


def wake_bouts(awake):
    """Number of wake bouts (runs of awake minutes)."""
    return len(_runs(np.asarray(awake, bool)))
