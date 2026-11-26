"""RR intervals -> clean beats -> windowed RMSSD + respiratory rate from RSA.

Flow:
    1 Hz samples --build_beats--> (t, rr, brk) --clean_rr--> valid mask
                 --rmssd--> RMSSD from differences of adjacent, valid, contiguous beats
                 --resp_rate--> spectral peak of the tachogram in the respiratory band
"""
from __future__ import annotations

import numpy as np

RR_MIN_MS, RR_MAX_MS = 300, 2000      # 30..200 bpm
LOCAL_MEDIAN_BEATS = 11               # local median window (beats)
MAX_REL_DEV = 0.20                    # deviation from local median -> artifact/ectopic beat
MAX_SUCC_DIFF_MS = 200                # successive-difference filter |RR[i]-RR[i-1]|
MIN_DIFFS_PER_WINDOW = 100            # ~1/3 of the beats in 5 min at HR 60
RESP_BAND_HZ = (0.13, 0.50)           # 7.8 .. 30 breaths/min
LF_LOW_HZ = 0.04
MIN_RESP_HF_FRACTION = 0.35           # share of the respiratory band within 0.04-0.5 Hz


def build_beats(ts, hr, rr_lists):
    """Flatten per-second RR lists into a sequence of beats.

    Returns (t, rr, brk): brk[i] = True when at least one RR value may be missing between
    beat i-1 and beat i (a packet gap > 1 s, or a second with no RR while HR > 60, i.e. when
    every second should contain >= 1 beat). Differences are never taken across a break.
    """
    t_out, rr_out, brk_out = [], [], []
    prev_ts = None
    pending_break = True
    for t, h, rrs in zip(ts, hr, rr_lists, strict=False):
        if prev_ts is not None and t - prev_ts > 1:
            pending_break = True
        if not rrs:
            if h > 60:
                pending_break = True
            prev_ts = t
            continue
        for v in rrs:
            t_out.append(t)
            rr_out.append(v)
            brk_out.append(pending_break)
            pending_break = False
        prev_ts = t
    return np.asarray(t_out, float), np.asarray(rr_out, float), np.asarray(brk_out, bool)


def clean_rr(rr, brk=None):
    """Mask of valid beats: physiological range + within 20 % of the local median.

    The local median is computed within a contiguous segment (brk splits segments), so a
    missed beat (RR ~ 2x) or a double detection (2x ~ RR/2) is rejected.
    """
    rr = np.asarray(rr, float)
    if brk is None:
        brk = np.zeros(len(rr), bool)
    valid = (rr >= RR_MIN_MS) & (rr <= RR_MAX_MS)
    half = LOCAL_MEDIAN_BEATS // 2
    seg_starts = np.flatnonzero(np.r_[True, brk[1:]])
    seg_ends = np.r_[seg_starts[1:], len(rr)]
    for s, e in zip(seg_starts, seg_ends, strict=True):
        seg = rr[s:e]
        in_range = valid[s:e]
        for i in range(e - s):
            lo, hi = max(0, i - half), min(e - s, i + half + 1)
            ref = seg[lo:hi][in_range[lo:hi]]
            if len(ref) < 3 or abs(seg[i] - np.median(ref)) > MAX_REL_DEV * np.median(ref):
                valid[s + i] = False
    return valid


def successive_diffs(rr, brk, valid):
    """Differences RR[i]-RR[i-1] only for pairs that are both valid, unbroken and |d| <= 200 ms."""
    rr = np.asarray(rr, float)
    d = np.diff(rr)
    ok = valid[1:] & valid[:-1] & ~np.asarray(brk, bool)[1:] & (np.abs(d) <= MAX_SUCC_DIFF_MS)
    return d[ok]


def rmssd(rr, brk=None, valid=None, min_diffs=MIN_DIFFS_PER_WINDOW):
    """RMSSD [ms], or None when there are too few valid differences."""
    rr = np.asarray(rr, float)
    if brk is None:
        brk = np.zeros(len(rr), bool)
    if valid is None:
        valid = clean_rr(rr, brk)
    d = successive_diffs(rr, brk, valid)
    if len(d) < min_diffs:
        return None
    return float(np.sqrt(np.mean(d ** 2)))


def resp_rate(rr, valid, fs=4.0):
    """Respiratory rate [1/min] from RSA, or None.

    Tachogram: beat time = cumulative RR (artifacts replaced by the median), linear
    interpolation to 4 Hz, linear detrend, Hann window, periodogram. A peak in the
    0.13-0.5 Hz band is accepted only if that band carries >= 35 % of the 0.04-0.5 Hz
    power (clear RSA).
    """
    rr = np.asarray(rr, float)
    if len(rr) < 120 or valid.mean() < 0.8:
        return None
    x = np.where(valid, rr, np.median(rr[valid]))
    bt = np.cumsum(x) / 1000.0
    grid = np.arange(bt[0], bt[-1], 1 / fs)
    if len(grid) < 240:
        return None
    y = np.interp(grid, bt, x)
    y = y - np.polyval(np.polyfit(grid, y, 1), grid)
    y = y * np.hanning(len(y))
    nfft = 4096
    p = np.abs(np.fft.rfft(y, n=nfft)) ** 2
    f = np.fft.rfftfreq(nfft, 1 / fs)
    band = (f >= RESP_BAND_HZ[0]) & (f <= RESP_BAND_HZ[1])
    total = p[(f >= LF_LOW_HZ) & (f <= RESP_BAND_HZ[1])].sum()
    if total <= 0 or p[band].sum() / total < MIN_RESP_HF_FRACTION:
        return None
    return float(f[band][np.argmax(p[band])] * 60)


def window_metrics(t, rr, brk, start, end, win_s=300):
    """Metrics in consecutive windows over [start, end), every win_s seconds."""
    out = []
    for w0 in range(int(start), int(end) - win_s + 1, win_s):
        sel = (t >= w0) & (t < w0 + win_s)
        r, b = rr[sel], brk[sel].copy()
        if len(r):
            b[0] = True  # the first beat of a window has no predecessor in it
        v = clean_rr(r, b) if len(r) else np.zeros(0, bool)
        out.append({
            "t0": w0,
            "n_beats": int(len(r)),
            "clean_frac": float(v.mean()) if len(r) else 0.0,
            "rmssd": rmssd(r, b, v) if len(r) else None,
            "hr": float(60000 / np.mean(r[v])) if v.any() else None,
            "resp": resp_rate(r, v) if len(r) else None,
        })
    return out
