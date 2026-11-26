"""Sleep-stage estimation (an ESTIMATE, no EEG): wake/NREM/REM + heuristic NREM split into light/deep.

    sleep-period seconds ──features──► 30 s epochs: [movement, HR deviations, clock cosine, time]
                         │
                         ├──model (MLP, weights from train_stages.py, trained on PhysioNet sleep-accel)
                         │      └──► P(wake), P(NREM), P(REM) per epoch
                         │
    wake from sleep.py ──┴──► awake | (asleep: REM if P(REM|asleep) > threshold, else NREM)
                                   └──► NREM ──deep heuristic (low HR, high RMSSD, no movement,
                                                 mostly in the first third of the night)──► light | deep

The features follow the method described in Walch et al. 2019 (SLEEP, doi:10.1093/sleep/zsz180);
the implementation is our own:
- feature window for epoch e: seconds (t_e - 285, t_e + 30 + 285), i.e. ~10 min around the epoch;
- movement: Gaussian-weighted mean (sigma 50 s). The paper uses "activity counts" from the raw
  50 Hz accelerometer, which WHOOP does not expose. Here: the share of seconds with movement
  (signal > 3x the recording's noise floor), which can be computed identically from Apple Watch
  data (training) and WHOOP data (inference);
- HR: 1 Hz interpolation, convolution with a difference of Gaussians (sigma 120 s and 600 s,
  scale 0.75), normalised by the 90th percentile of |.| over the whole recording; the feature is
  the standard deviation within the window;
- clock: -cos(2*pi*(t - t0 - 5 h)/24 h), t0 = first epoch of the recording; plus time since t0 [h].

Inference is pure numpy (MLP forward pass from saved weights), so the analysis pipeline does not
need scikit-learn. Without a model file stages are not computed (None); the rest of the analysis
works as before.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from ownband import config

from . import hrv

EPOCH_S = 30
WINDOW_S = 285                 # 10*30 - 15 s on each side of the epoch (Walch et al. 2019)
GAUSS_SIGMA_S = 50             # Gaussian smoothing sigma (Walch et al. 2019)
DOG_LEN = 285                  # DoG kernel length (same as the window)
DOG_SIGMAS_S = (120, 600)
DOG_SCALE = 0.75
HR_NORM_PERCENTILE = 90
COSINE_SHIFT_H = 5
MOVE_FLOOR_RATIO = 3.0         # a second with movement: signal > 3x the recording median (WHOOP: ~0.021)

MODEL_FILENAME = "stages_model.json"


def model_path() -> Path:
    """Location of the trained stage model (``<models_dir>/stages_model.json``)."""
    return config.get().models_dir / MODEL_FILENAME


WAKE, NREM, REM = 0, 1, 2      # model classes (three-class scheme as in Walch et al. 2019)
STATES = ("awake", "light", "deep", "rem")
AWAKE, LIGHT, DEEP, REM_S = range(4)

# --- smoothing of the model output ---
REM_SMOOTH_EPOCHS = 5          # moving average of P(REM|asleep) over 2.5 min
MIN_BOUT_EPOCHS = 3            # REM/NREM bouts < 1.5 min are absorbed by their neighbours

# --- deep-sleep heuristic (NOT from the model; see the methodology docs) ---
DEEP_HR_SMOOTH_EPOCHS = 5      # epoch HR: 2.5 min average
DEEP_TREND_EPOCHS = 121        # overnight trend (HR falls through the night): 60 min rolling median
DEEP_RMSSD_HALF_S = 90         # local RMSSD: 3 min window around the epoch centre
DEEP_RMSSD_MIN_DIFFS = 60
DEEP_STILL_HALF_S = 60         # zero seconds with movement within +-60 s
DEEP_SCORE_SMOOTH_EPOCHS = 5   # SWS is a sustained state: score averaged over 2.5 min
DEEP_SCORE_BY_THIRD = (0.5, 1.0, 1.5)   # score threshold in the 1st/2nd/3rd third of the night
DEEP_MIN_BOUT_EPOCHS = 6       # deep shorter than 3 min -> light
DEEP_FILL_GAP_EPOCHS = 2       # gaps <= 1 min between deep stretches -> deep


# ───────────────────────────── features ─────────────────────────────

def _window_bounds(n_epochs):
    """For epoch e: first and last+1 second of the window (t_e-285, t_e+30+285), open ends."""
    starts = np.arange(n_epochs) * EPOCH_S
    return starts - WINDOW_S + 1, starts + EPOCH_S + WINDOW_S


def gauss_window_mean(x, valid, n_epochs):
    """Gaussian-weighted (sigma 50 s) mean of x in the epoch window; missing seconds are skipped."""
    lo, hi = _window_bounds(n_epochs)
    length = hi[0] - lo[0]                       # 599 s
    k = np.exp(-0.5 * ((np.arange(length) - length // 2) / GAUSS_SIGMA_S) ** 2)
    xv = np.where(valid, x, 0.0)
    num = np.convolve(xv, k, mode="same")        # odd length -> centred at t_e + 15
    den = np.convolve(valid.astype(float), k, mode="same")
    c = np.minimum(np.arange(n_epochs) * EPOCH_S + EPOCH_S // 2, len(x) - 1)
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(den[c] > 0, num[c] / den[c], 0.0)


def window_std(x, n_epochs):
    """Standard deviation of x in the epoch window (clipped to the recording bounds)."""
    lo, hi = _window_bounds(n_epochs)
    lo, hi = np.clip(lo, 0, len(x)), np.clip(hi, 0, len(x))
    c1 = np.r_[0, np.cumsum(x)]
    c2 = np.r_[0, np.cumsum(x * x)]
    n = np.maximum(hi - lo, 1)
    m = (c1[hi] - c1[lo]) / n
    return np.sqrt(np.maximum((c2[hi] - c2[lo]) / n - m * m, 0))


def dog_filter(y):
    """Remove the mean, mirror-pad the edges, convolve with a difference of Gaussians."""
    y = np.asarray(y, float) - np.mean(y)
    mu = DOG_LEN // 2
    i = np.arange(DOG_LEN)
    k = (np.exp(-0.5 * ((i - mu) / DOG_SIGMAS_S[0]) ** 2)
         - DOG_SCALE * np.exp(-0.5 * ((i - mu) / DOG_SIGMAS_S[1]) ** 2))
    pad = np.r_[y[:mu][::-1], y, y[-mu:][::-1]]
    return np.convolve(pad, k, mode="valid")


def hr_feature(hr_1hz, n_epochs):
    """Windowed std of DoG-filtered HR, normalised by the 90th percentile of |.|."""
    d = dog_filter(hr_1hz)
    scale = np.percentile(np.abs(d), HR_NORM_PERCENTILE)
    return window_std(d / scale if scale > 0 else d, n_epochs)


def move_seconds(signal, valid):
    """Seconds with movement: signal > MOVE_FLOOR_RATIO x the recording median (noise floor)."""
    floor = np.median(signal[valid]) if valid.any() else 0.0
    return valid & (signal > MOVE_FLOOR_RATIO * floor)


def cosine_proxy(t_rel_s):
    """Circadian clock proxy, shifted by 5 h relative to the start of the recording."""
    return -np.cos((t_rel_s - COSINE_SHIFT_H * 3600) * 2 * np.pi / 86400)


def build_features(hr_1hz, motion_1hz, motion_valid, n_epochs):
    """Feature matrix (n_epochs, 4). Input: regular 1 Hz grids from the start of the recording.

    hr_1hz: HR already interpolated (no gaps); motion_1hz: motion-intensity signal
    (WHOOP: f32 @33; Apple Watch: std of |a| per second); motion_valid: whether a second has motion data.
    """
    mv = move_seconds(np.asarray(motion_1hz, float), np.asarray(motion_valid, bool))
    t_rel = np.arange(n_epochs) * EPOCH_S
    return np.column_stack([
        gauss_window_mean(mv.astype(float), np.asarray(motion_valid, bool), n_epochs),
        hr_feature(hr_1hz, n_epochs),
        cosine_proxy(t_rel),
        t_rel / 3600.0,
    ])


FEATURE_NAMES = ("move_frac", "hr_dog_std", "cosine", "time_h")


# ───────────────────────────── model ─────────────────────────────

def load_model(path=None):
    """Load model weights from ``path`` (default: :func:`model_path`), or None if missing."""
    path = Path(path) if path is not None else model_path()
    if not path.exists():
        return None
    with open(path) as f:
        return json.load(f)


def predict_proba(model, X):
    """Forward pass of an MLP (relu, softmax) or a logistic regression (no hidden layers)."""
    a = (np.asarray(X, float) - np.asarray(model["mean"])) / np.asarray(model["std"])
    layers = list(zip(model["coefs"], model["intercepts"], strict=True))
    for w, b in layers[:-1]:
        a = np.maximum(a @ np.asarray(w) + np.asarray(b), 0)
    w, b = layers[-1]
    z = a @ np.asarray(w) + np.asarray(b)
    z = z - z.max(axis=1, keepdims=True)
    e = np.exp(z)
    return e / e.sum(axis=1, keepdims=True)


def _runs(mask):
    d = np.diff(np.r_[0, np.asarray(mask, int), 0])
    return list(zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1), strict=True))


def absorb_short_bouts(is_rem, sleep_mask, min_len=MIN_BOUT_EPOCHS):
    """Short REM or NREM stretches (within sleep) take over the state of their neighbours."""
    out = is_rem.copy()
    for val in (True, False):
        for s, e in _runs((out == val) & sleep_mask):
            if e - s < min_len:
                out[s:e] = not val
    return out & sleep_mask


def classify_sleep(proba, awake_epochs, rem_threshold):
    """Sleep epochs (from sleep.py) -> REM / NREM. Wake comes from sleep.py (validated against the
    strap's own flag); the model only decides NREM vs REM: P(REM | asleep) = P(REM) / (P(NREM) + P(REM))."""
    sleep_mask = ~np.asarray(awake_epochs, bool)
    p_rem = proba[:, REM] / np.maximum(proba[:, NREM] + proba[:, REM], 1e-9)
    k = np.ones(REM_SMOOTH_EPOCHS) / REM_SMOOTH_EPOCHS
    p_rem_s = np.convolve(p_rem, k, mode="same")
    is_rem = absorb_short_bouts((p_rem_s > rem_threshold) & sleep_mask, sleep_mask)
    return is_rem, p_rem_s


# ───────────────────────────── deep-sleep heuristic ─────────────────────────────

def _robust_z(x, ref):
    ref = ref[~np.isnan(ref)]
    if len(ref) < 10:
        return np.full_like(x, np.nan)
    med = np.median(ref)
    mad = 1.4826 * np.median(np.abs(ref - med))
    return (x - med) / mad if mad > 0 else np.full_like(x, np.nan)


def local_rmssd(epoch_t, t_b, rr_b, brk_b):
    """RMSSD [ms] in a 3 min window around each epoch centre (NaN with < 60 valid differences)."""
    valid = hrv.clean_rr(rr_b, brk_b)
    d = np.diff(rr_b)
    ok = valid[1:] & valid[:-1] & ~brk_b[1:] & (np.abs(d) <= hrv.MAX_SUCC_DIFF_MS)
    td, d2 = t_b[1:][ok], d[ok] ** 2
    c = np.r_[0, np.cumsum(d2)]
    mid = np.asarray(epoch_t) + EPOCH_S / 2
    lo = np.searchsorted(td, mid - DEEP_RMSSD_HALF_S)
    hi = np.searchsorted(td, mid + DEEP_RMSSD_HALF_S)
    n = hi - lo
    with np.errstate(invalid="ignore", divide="ignore"):
        r = np.sqrt((c[hi] - c[lo]) / n)
    return np.where(n >= DEEP_RMSSD_MIN_DIFFS, r, np.nan)


def rolling_median(x, mask, width=DEEP_TREND_EPOCHS):
    """Centred rolling median of x where mask is set; NaN when there is no data."""
    h = width // 2
    v = np.where(mask, x, np.nan)
    out = np.full(len(x), np.nan)
    for i in range(len(x)):
        w = v[max(0, i - h):i + h + 1]
        if np.isfinite(w).any():
            out[i] = np.nanmedian(w)
    return out


def deep_score(hr_epoch, rmssd_epoch, nrem_mask):
    """score = z(-(HR - trend)) + z(RMSSD - trend).

    Trend = 60 min rolling median over NREM epochs: what matters is a LOCAL HR dip / RMSSD peak,
    not the absolute level (HR typically falls throughout the night, so without detrending deep
    sleep would land at the end of the night, the opposite of physiology). Robust z-scores
    (median/MAD) among NREM epochs.
    """
    k = np.ones(DEEP_HR_SMOOTH_EPOCHS) / DEEP_HR_SMOOTH_EPOCHS
    hr_s = np.convolve(np.nan_to_num(hr_epoch, nan=np.nanmedian(hr_epoch)), k, mode="same")
    hr_r = hr_s - rolling_median(hr_s, nrem_mask)
    rm_r = rmssd_epoch - rolling_median(rmssd_epoch, nrem_mask & np.isfinite(rmssd_epoch))
    z_hr = _robust_z(hr_r, np.where(nrem_mask, hr_r, np.nan))
    z_rm = _robust_z(rm_r, np.where(nrem_mask, rm_r, np.nan))
    raw = -z_hr + z_rm
    ok = np.isfinite(raw)
    k = np.ones(DEEP_SCORE_SMOOTH_EPOCHS)
    num = np.convolve(np.where(ok, raw, 0), k, mode="same")
    den = np.convolve(ok.astype(float), k, mode="same")
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(den > 0, num / den, np.nan)


def split_deep(score, nrem_mask, still_mask):
    """deep = NREM, no movement, score >= a threshold that depends on the third of the night; then clean up."""
    n = len(score)
    third = np.minimum(np.arange(n) * 3 // max(n, 1), 2)
    thr = np.asarray(DEEP_SCORE_BY_THIRD)[third]
    deep = nrem_mask & still_mask & ~np.isnan(score) & (np.nan_to_num(score, nan=-np.inf) >= thr)
    for s, e in _runs(~deep):            # fill short gaps (only within NREM)
        if 0 < s and e < n and e - s <= DEEP_FILL_GAP_EPOCHS and nrem_mask[s:e].all():
            deep[s:e] = True
    for s, e in _runs(deep):
        if e - s < DEEP_MIN_BOUT_EPOCHS:
            deep[s:e] = False
    return deep


# ───────────────────────────── full estimate for one night ─────────────────────────────

@dataclass
class StageResult:
    t: np.ndarray            # 30 s epoch starts (unix)
    state: np.ndarray        # AWAKE / LIGHT / DEEP / REM_S
    p_rem: np.ndarray        # smoothed P(REM | asleep)
    p_wake_model: np.ndarray  # model P(wake) (diagnostic only; wake comes from sleep.py)


def per_second_grid(ts, hr, motion, start, end):
    """1 Hz grid over [start, end): interpolated HR, motion + presence mask."""
    n = int(end - start)
    idx = np.asarray(ts, np.int64) - int(start)
    sel = (idx >= 0) & (idx < n)
    idx = idx[sel]
    hr = np.asarray(hr, float)[sel]
    mot = np.zeros(n)
    mvalid = np.zeros(n, bool)
    mot[idx] = np.asarray(motion, float)[sel]
    mvalid[idx] = True
    good = hr > 0
    grid = np.arange(n)
    hr_1hz = np.interp(grid, idx[good], hr[good]) if good.sum() >= 2 else np.full(n, np.nan)
    hr_raw = np.full(n, np.nan)
    hr_raw[idx[good]] = hr[good]
    return hr_1hz, hr_raw, mot, mvalid


def estimate(model, start, end, awake_min, ts, hr, motion, beats):
    """Stages for the sleep period [start, end). awake_min: per-minute wake from sleep.py."""
    hr_1hz, hr_raw, mot, mvalid = per_second_grid(ts, hr, motion, start, end)
    n_ep = (int(end) - int(start)) // EPOCH_S
    if n_ep < 20 or np.isnan(hr_1hz).any():
        return None
    epoch_t = int(start) + np.arange(n_ep) * EPOCH_S
    proba = predict_proba(model, build_features(hr_1hz, mot, mvalid, n_ep))

    awake_ep = np.repeat(np.asarray(awake_min, bool), 60 // EPOCH_S)[:n_ep]
    is_rem, p_rem = classify_sleep(proba, awake_ep, model["rem_threshold"])
    nrem = ~awake_ep & ~is_rem

    mv = move_seconds(mot, mvalid).astype(int)
    c = np.r_[0, np.cumsum(mv)]
    mid = np.arange(n_ep) * EPOCH_S + EPOCH_S // 2
    lo = np.clip(mid - DEEP_STILL_HALF_S, 0, len(mv))
    hi = np.clip(mid + DEEP_STILL_HALF_S, 0, len(mv))
    still = (c[hi] - c[lo]) == 0

    hr_ep = np.array([np.nanmean(hr_raw[i * EPOCH_S:(i + 1) * EPOCH_S])
                      if np.isfinite(hr_raw[i * EPOCH_S:(i + 1) * EPOCH_S]).any() else np.nan
                      for i in range(n_ep)])
    t_b, rr_b, brk_b = beats
    sel = (t_b >= start - DEEP_RMSSD_HALF_S) & (t_b < end + DEEP_RMSSD_HALF_S)
    brk_n = brk_b[sel].copy()
    if len(brk_n):
        brk_n[0] = True
    rm = local_rmssd(epoch_t, t_b[sel], rr_b[sel], brk_n)
    deep = split_deep(deep_score(hr_ep, rm, nrem), nrem, still)

    state = np.full(n_ep, LIGHT)
    state[awake_ep] = AWAKE
    state[is_rem] = REM_S
    state[deep] = DEEP
    return StageResult(t=epoch_t, state=state, p_rem=p_rem, p_wake_model=proba[:, WAKE])


def stage_minutes(res: StageResult):
    """light/deep/rem minutes (int); light = remainder, so the sum = sleep minutes by epochs."""
    m = {s: int(np.sum(res.state == i)) * EPOCH_S / 60 for i, s in enumerate(STATES)}
    deep, rem = int(round(m["deep"])), int(round(m["rem"]))
    asleep = int(round(m["light"] + m["deep"] + m["rem"]))
    return {"light": asleep - deep - rem, "deep": deep, "rem": rem}


def rem_cycles(res: StageResult, merge_gap_min=20):
    """REM episode onsets (REM stretches merged across gaps < 20 min) -> intervals [min]."""
    eps = []
    for s, e in _runs(res.state == REM_S):
        if eps and (s - eps[-1][1]) * EPOCH_S / 60 < merge_gap_min:
            eps[-1] = (eps[-1][0], e)
        else:
            eps.append((s, e))
    onsets = [s * EPOCH_S / 60 for s, _ in eps]
    return onsets, list(np.diff(onsets))
