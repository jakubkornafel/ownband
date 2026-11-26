# Methodology: sleep, HRV, RHR, breathing, recovery

This document describes how OwnBand turns raw data recorded by a WHOOP 5.0 band into nightly
sleep, heart-rate variability (HRV), resting heart rate (RHR), breathing-rate, skin-temperature
and recovery values. OwnBand is an independent project and is not affiliated with WHOOP, Inc.
Nothing here reproduces a vendor algorithm; all formulas are OwnBand's own or come from the
published literature cited below.

Entry point: `ownband analyze` (module `ownband.analysis.pipeline`) reads `data/raw/` and writes
`nights.json`, `days.json` and `meta.json` to the export directory (`$OWNBAND_EXPORT_DIR`,
default `data/export/`). The file format is specified in [data-contract.md](data-contract.md).

Code map:

| module | role |
|---|---|
| `ownband.decode` | packet decoder |
| `ownband.analysis.sleep` | sleep window and wake detection |
| `ownband.analysis.hrv` | RR intervals, HRV, breathing rate |
| `ownband.analysis.stages` | sleep-stage estimate (section 8) |
| `ownband.analysis.train_stages` | stage-model training (`ownband train-stages`) |
| `ownband.analysis.pipeline` | glue code and export (`ownband analyze`) |

Tests: `pytest`.

```
data/raw/*.jsonl ─► decode.load_raw ─► 1 Hz samples (deduplicated by ts)
                                         ├─► sleep.to_epochs ─► minutes ─► detect_sleep ─► sleep window + wake
                                         └─► hrv.build_beats ─► beats ─► 5-min windows: clean_rr → RMSSD, breathing
                                                                                  │
                            night = sleep window + the 5-min windows inside it ◄──┘ ─► baseline ─► recovery
```

Glossary of terms used below:

- **RR interval**: time between two consecutive heartbeats, in milliseconds.
- **RMSSD**: root mean square of successive RR differences, the standard short-term HRV measure.
  Higher usually means more parasympathetic ("rest and digest") activity.
- **PPG**: photoplethysmography, the optical pulse sensor in wrist wearables. It measures the
  pulse wave rather than the heart's electrical signal (ECG), so its RR intervals are less precise.
- **RSA**: respiratory sinus arrhythmia, the natural speeding up and slowing down of the heart
  with each breath. It lets us estimate breathing rate from RR intervals.
- **PSG**: polysomnography, the laboratory gold standard for sleep staging (EEG and more).

## 1. Decoding (packet type 47, k=18, 1 Hz)

Packet-layout facts marked "goose" are protocol details as documented by the goose project
(github.com/b-nnett/goose; protocol reference only, no code reused). The rest was established
empirically.

| offset | field | evidence |
|---|---|---|
| 7, u32 | unix timestamp | goose protocol documentation |
| 14, u8 | heart rate | goose (HR marker for k=18) |
| 15 / 16+2i | RR count / RR values u16 [ms] | median RR / (60000/HR) = **0.999**, so the unit is ms, not 1/1024 s |
| 33, f32 | motion intensity | empirical: ~0.007 at rest at night, 0.1–0.6 when moving, spikes when walking |
| 37/41/45, f32 | gravity vector [g] | empirical: \|g\| ≈ 1.0 (P1–P99 about 0.88–1.06) |
| 65, u16 | skin temperature × 100 (**confirmed**) | bench test: the value drops by a few °C within minutes after taking the band off and placing it on a table, then rises minute by minute after putting it back on |
| 73, u8 | band state flags | bit 5 (32) is set continuously over the band's own sleep period; bit 4 (16) marks rest in the evening |

Events of type 48 with id 9/10 are WRIST_ON/WRIST_OFF (timestamp u32 at offset 4). A band that
is off the wrist does not record k=18 packets.

The goose candidates for temperature (body+24) and breathing (body+26) fall in the middle of the
gravity floats; for this firmware they are wrong and are not used. `u16@49` and `u16@53` increase
during the day and stay flat at night (likely a step or energy counter); not used. Battery level
is a candidate: event type 48 id 3, `u16@13 / 10` (percent), decreasing over the day together with
`u16@17`, which looks like battery voltage in mV.

## 2. Sleep (`ownband.analysis.sleep`, 1-minute epochs)

1. A second "has motion" when intensity > 0.02. A minute counts as "worn" when it has ≥ 30
   samples with HR > 0.
2. A minute is "still" when it has ≤ 3 s of motion. A rest block is where, in a centred 31-minute
   window, ≥ 75 % of minutes are still; blocks separated by ≤ 20 min are merged; the main sleep
   period must last ≥ 3 h.
3. **Onset** = start of the first run of 10 consecutive minutes with ≤ 2 s of motion.
4. **End** = after the last 10 quiet minutes, the first awake minute in which HR (max over 3 min)
   is ≥ the median HR of the last hour of sleep + 8 bpm (searched up to 60 min ahead). Motion
   without an HR rise is treated as light sleep, not waking.
5. **Wake** episodes inside the period: ≥ 2 consecutive minutes with ≥ 6 s of motion, or a single
   minute with ≥ 20 s; a 1-minute gap between episodes joins them. A single roll onto one's side
   stays sleep.
6. `time_in_bed_min` = end − onset (sleep latency is not measured separately);
   `efficiency_pct` = asleep / time in bed. One night per wake-up day (the longest period).
7. **Stages (light/deep/REM) are an ESTIMATE** (`stages_method: "estimate"`), described in
   section 8. Wake in the hypnogram always comes from this section (point 5); stages only
   subdivide sleep minutes.

Validation: on the author's pilot nights the detected sleep window matched the band's own
sleep flag (bit 5 of offset 73) to within a few minutes, with about 97 % second-by-second
agreement.

## 3. HRV (`ownband.analysis.hrv`)

RR cleaning (order matters):

1. `build_beats`: a break (`brk`) is inserted before a beat when the packet gap is > 1 s, or when
   a second has no RR at HR > 60 (at that rate at least one beat must end in every second, so a
   missing RR means something was dropped).
2. `clean_rr`: keep 300–2000 ms; reject an RR that deviates > 20 % from the local median
   (11 beats, within a continuous segment). This catches missed beats (RR × 2), double detections
   (RR / 2) and ectopic beats.
3. Differences are taken only between two valid consecutive beats with no break; difference
   filter |ΔRR| ≤ 200 ms.
4. RMSSD in 5-minute windows (from onset), requiring at least 100 valid differences.

**Stable window** = RMSSD computed, ≥ 80 % clean beats, no wake minutes in the window.
**Nightly HRV = median RMSSD of stable windows** (at least 3).

Why the whole-night median rather than "the last slow-wave sleep period" as some vendors use:
without validated stages we do not know which window is slow-wave sleep. The median of stable
windows is robust to single artefacts and brief awakenings. For comparison,
`ownband analyze` also prints the median over the last third of sleep (a "late sleep" proxy).

**Plausibility checks for low RMSSD.** Low nightly RMSSD values on pilot recordings were checked
for decoding artefacts:

- units: RR / (60000/HR) = 0.999, so RR is in ms;
- coverage: sum of RR / elapsed time ≈ 0.96, so RR intervals are not duplicated across seconds;
- in stable windows the filter rejects almost nothing (raw RMSSD equals filtered RMSSD); very
  high values (40–200 ms) came only from windows containing movement;
- the RR spectrum shows a clear respiratory peak around 0.22–0.27 Hz (RSA), so beat-to-beat
  variability is not smoothed away by the firmware.

Low RMSSD was consistent with a high nocturnal HR on the same nights. Limitation: RR intervals
come from PPG, not ECG.

## 4. RHR, breathing, skin temperature

- **RHR** = 10th percentile of the per-minute median HR over sleep minutes (robust to single dips).
- **Breathing rate** from RSA: tachogram (beat time = cumulative RR, artefacts replaced by the
  median), interpolated to 4 Hz, detrended, Hann window, periodogram. The peak is searched in
  0.13–0.5 Hz (7.8–30 breaths/min); a window is accepted when that band carries ≥ 35 % of the
  power in 0.04–0.5 Hz. Night value = median of stable windows (at least 6), otherwise null.
- **skin_temp_delta_c** = median of `u16@65 / 100` over sleep minutes (excluding wake) minus the
  mean of those medians over previous nights (at least 3). The field is confirmed (section 1).
  The first 10 minutes after the band is put on are skipped as warm-up: from a WRIST_ON event, or
  from the first sample after a k=18 gap > 60 s.

## 5. Baseline and recovery

Recovery compares tonight's HRV and RHR with a baseline: higher HRV and lower RHR than usual
read as better recovery. OwnBand uses its own simple formula; it does not reproduce any vendor
algorithm. There are two modes: **personal** (from night 4 on) and **provisional** (nights 1–3),
so the app gives a useful, clearly labelled number from the first night.

### 5.1 Personal baseline and recovery

- Personal baseline for HRV, RHR and skin temperature = mean of up to 14 **previous** nights
  (the current night is excluded). It is available when at least 3 such nights exist.
- Recovery score:

  ```
  hrv_c = clip((HRV / HRV_base − 1) / 0.25, −1, 1)             # ±25 % from baseline = full scale
  rhr_c = clip((RHR_base − RHR) / (0.10 · RHR_base), −1, 1)    # ±10 %; lower RHR = better
  recovery = clip(50 + 50 · (0.7 · hrv_c + 0.3 · rhr_c), 0, 100)
  ```

  50 = a night exactly at baseline. HRV carries 70 % of the weight, RHR 30 %.
- Output: `recovery_basis: "personal"`, `baseline_nights` = number of previous nights used,
  `hrv_ref_ms` and `rhr_ref_bpm` = null.

### 5.2 Provisional recovery (nights 1–3)

While fewer than 3 previous nights exist, a personal mean would be too noisy to trust (one odd
night would set the scale). Instead the baseline is a **shrinkage blend**: the user's own
previous nights are averaged together with a population reference value that counts as K
"virtual nights". Think of it as starting with a borrowed estimate and letting your own data
take over as it arrives.

```
base = (Σ previous_personal + K · ref_mid) / (n + K)       K = 2
```

- `n` = number of previous nights with a value for that metric (0, 1 or 2);
- `ref_mid` = the population reference midpoint (section 5.3), for HRV by age band, for RHR 60 bpm.

So on night 1 (n = 0) the base is the population reference; on night 3 (n = 2) the user's own
nights already carry half the weight.

The score uses the same `hrv_c` and `rhr_c` terms against this blended base, but with damped
amplitude:

```
recovery_provisional = clip(50 + 50 · 0.6 · (0.7 · hrv_c + 0.3 · rhr_c), 0, 100)
```

It therefore ranges 20–80 and can never read as extreme; a population comparison is too coarse
to justify a very high or very low score.

Output: `recovery_basis: "provisional"`, `baseline_nights: n`, and the blended base actually
used in `hrv_ref_ms` / `rhr_ref_bpm`. The personal baseline fields
(`hrv_rmssd_baseline_ms`, `rhr_baseline_bpm`) stay null until 3 previous nights exist. The
dashboard labels the score "Provisional" until the personal baseline exists; from night 4 on
the basis is `"personal"`.

Skin-temperature delta has no population reference and stays null until 3 previous nights exist.

### 5.3 Population reference ranges

These ranges are approximate and for orientation only. They come from ECG-based studies; wrist
PPG readings differ from ECG, and **RMSSD is highly individual**: two healthy people of the same
age can differ several-fold. A comparison with the population is therefore coarse and is used
only until the personal baseline exists.

Nocturnal RMSSD by age band, midpoint and typical spread (SD). The displayed range is
low–high = mid ± 0.67 · SD, which roughly corresponds to the interquartile range (the middle
half of people):

| age band | mid [ms] | SD [ms] | low–high [ms] |
|---|---|---|---|
| 18–29 | 43 | 19 | 30.3–55.7 |
| 30–39 | 35 | 11 | 27.6–42.4 |
| 40–49 | 31 | 11 | 23.6–38.4 |
| 50–59 | 25 | 9 | 19.0–31.0 |
| 60+ | 22 | 7 | 17.3–26.7 |
| unknown ("adult", default) | 35 | 13 | 26.3–43.7 |

Sleeping RHR reference (all ages): mid 60 bpm, SD 7, low–high 55.3–64.7 bpm.

Age is optional and set with `OWNBAND_AGE`; without it the "adult" row is used.

Sources: approximate values derived from Umetani et al. 1998, *J Am Coll Cardiol*
31(3):593–601 (24-hour rMSSD by decade of age) and Nunan et al. 2010, *Pacing Clin
Electrophysiol* 33(11):1407–1417 (short-term resting HRV norms).

### 5.4 Export fields

Per night (see [data-contract.md](data-contract.md)):

- `recovery_basis`: `"personal"` | `"provisional"` | null (null when recovery cannot be computed,
  e.g. no HRV for the night);
- `baseline_nights`: int, number of previous nights that contributed to the baseline;
- `hrv_ref_ms` / `rhr_ref_bpm`: the blended base used for a provisional score; null when personal;
- `reference`: the population reference for orientation:
  `{"hrv_rmssd_ms": [low, mid, high], "rhr_bpm": [low, mid, high], "age_band": "30-39" | "adult" | …, "source": "population"}`.

## 6. Data quality (`data_quality`)

- `good`: worn ≥ 95 % of sleep minutes, ≥ 70 % of windows with RMSSD, ≥ 6 stable windows;
- `partial`: worn ≥ 80 % and ≥ 3 stable windows;
- `poor`: everything else.

`days.json`: `hr_avg_bpm` over all seconds with HR > 0; min/max/hourly values from per-minute
medians (robust to single spikes); `wear_min` = worn minutes.

## 7. Limitations

- Thresholds were chosen and checked on a small number of pilot nights plus synthetic tests;
  there is no gold-standard reference (PSG/ECG) for this device. Lying still before falling
  asleep may be counted as sleep.
- Stages are an estimate without EEG (section 8); sleep latency is not reported separately
  (time in bed is counted from onset).
- Recovery is available from night 1, but only as a **provisional** score (damped, 20–80,
  partly based on population references). The **personal** score, based only on the user's own
  history, starts on night 4 (baseline from ≥ 3 previous nights).
- Skin-temperature delta appears only from night 4.
- Population references are approximate, ECG-derived and age-band level; they say little about
  any individual.

## 8. Sleep stages: an ESTIMATE without EEG (`ownband.analysis.stages`, `ownband.analysis.train_stages`)

```
sleep period (sleep) ─► 1 Hz grid ─► 30-s epochs: Walch features ─► MLP ─► P(wake|NREM|REM)
                                                                          │
  wake from sleep module (minutes) ───────────────────────────────────────┤
                                    sleep: smoothed P(REM|sleep) > threshold ─► REM / NREM
                                    NREM ─► deep HEURISTIC ─► light / deep
```

### 8.1 Wake/NREM/REM: a published method

Method: Walch et al. 2019, "Sleep stage prediction with raw acceleration and photoplethysmography
heart rate data derived from a consumer wearable device", *SLEEP*, doi:10.1093/sleep/zsz180.

The authors do not publish trained weights, so the model is trained from scratch on their public
dataset: PhysioNet "Motion and heart rate from a wrist-worn wearable and labeled sleep from
polysomnography" (sleep-accel) v1.0.0, https://physionet.org/content/sleep-accel/1.0.0/
(31 subjects, Apple Watch + PSG), licensed under the Open Data Commons Attribution License v1.0
(ODC-By 1.0). PhysioNet: Goldberger et al. 2000, "PhysioBank, PhysioToolkit, and PhysioNet",
*Circulation* 101(23):e215–e220.

**Trained weights are not distributed with OwnBand.** Users download the dataset and train the
model locally with `ownband train-stages` (or `make models`, which does both). The dataset and the
weights live in `models/` (`$OWNBAND_MODELS_DIR`). Without `models/stages_model.json`, stages are
null and the rest of the analysis is unchanged. Inference is plain numpy (a forward pass);
scikit-learn is needed only for training.

Features (a window of about 10 min around each epoch: t − 285 s … t + 30 + 285 s, as in Walch):

- **motion**: share of seconds with motion, Gaussian-weighted mean (σ = 50 s). A second has
  motion when the signal is > 3 × the recording's median. Deviation from Walch: the paper uses
  activity counts from a raw 50 Hz accelerometer, while the band provides only a 1 Hz intensity
  (f32 at offset 33); on Apple Watch data the signal is the per-second standard deviation of |a|.
  The relative threshold (3 × noise level) is meant to make the feature mean the same thing on
  both devices. On the band, 3 × ≈0.007 ≈ 0.021, practically the motion threshold from section 2;
- **heart rate**: interpolated to 1 Hz → convolved with a difference of Gaussians (σ 120 s and
  600 s) → divided by the night's 90th percentile of |·| → standard deviation within the window
  (following Walch's code);
- **clock**: `−cos(2π(t − t0 − 5 h) / 24 h)` (Walch's cosine circadian proxy) plus hours since t0;
  t0 = sleep onset (in Walch, the start of the PSG recording).

Model: MLP with 3 hidden layers of 15 units, ReLU, alpha 0.01 (hyperparameters from Walch's
repository).

Leave-one-subject-out validation (31 folds, 25,384 epochs):

| variant | accuracy | kappa | sensitivity wake / NREM / REM |
|---|---|---|---|
| **portable features (1 Hz motion + HR + cosine + time), MLP** | **0.722** | **0.30** | 0.47 / 0.90 / 0.26 |
| same features, logistic regression (balanced) | 0.584 | 0.29 | 0.70 / 0.55 / 0.64 |

The paper reports about 72 % accuracy for wake/NREM/REM with all features, so the result is
comparable. Kappa (agreement corrected for chance) of about 0.3 is "fair": the model recognises
NREM well and REM poorly.

How it is used: wake comes from the sleep module (validated against the band's sleep flag,
section 2); the model only decides NREM vs REM:
`P(REM|sleep) = P(REM) / (P(NREM) + P(REM))`, moving average over 5 epochs, REM when above a
threshold; then REM/NREM runs shorter than 1.5 min take the state of their neighbourhood. The
threshold 0.375 was chosen on out-of-fold predictions: highest kappa under the constraint that the
median REM share matches PSG within ±3 percentage points (the threshold with maximum kappa alone,
0.325, overestimated REM: 32 % vs 25 %). On PSG sleep epochs: accuracy 0.74, kappa 0.30, REM
sensitivity 0.49, REM precision 0.46, median per-subject error of REM share 4.3 percentage points.

### 8.2 Light/deep: a HEURISTIC (not validated)

The Walch dataset has N1–N4 labels, but a deep-sleep feature based on RMSSD needs RR intervals,
which the Apple Watch data there does not include, so this rule cannot be validated on it.
Rule (constants `DEEP_*` in `ownband.analysis.stages`):

1. Epoch HR (2.5-min mean) and local RMSSD (3-min window, ≥ 60 valid differences, cleaning as in
   section 3).
2. Subtract the night's trend from both (60-min rolling median over NREM epochs). HR typically
   falls throughout the night, so absolute levels would place deep sleep at the end of the night,
   the opposite of normal physiology. What matters is a *local* HR dip and RMSSD peak.
3. `score = z(−HR_residual) + z(RMSSD_residual)` (robust z-scores: median/MAD over NREM epochs),
   averaged over 2.5 min.
4. deep = NREM ∧ no seconds with motion within ±60 s ∧ score ≥ 0.5 / 1.0 / 1.5 in the
   1st/2nd/3rd third of the night (deep sleep concentrates in the first third); gaps ≤ 1 min are
   filled, runs < 3 min become light.

The thresholds were set in advance as "half / one / one and a half standard deviations". They
were loosened once (from 1.0/1.75/2.5, without smoothing or detrending) after a pilot recording
produced almost no deep sleep, and only at the end of the night. They were not fitted to a target
deep-sleep share.

### 8.3 Sanity checks

When reviewing output, compare stage shares with typical adult values:

| stage | typical share of sleep |
|---|---|
| light | ~50 % |
| deep | 15–25 % |
| REM | 20–25 % |

On the author's pilot nights REM fell within the typical range, deep sleep came out clearly below
it and light sleep above it. The first REM episode sometimes appeared later than the typical
70–120 min after onset, and a clean ~90-min cycle was not always visible; the model tends to see
the first hours, when HR is high, falling and not very variable, as almost pure NREM. This may be
real (sleep after heavy load can shift) or a limitation of the method; a few nights cannot settle
it.

### 8.4 Limitations (read before interpreting)

- This is an estimate from wrist motion and heart rate, not EEG. The gold standard for stages is
  PSG; without EEG, stage separation is indirect (stages differ in cardiac physiology and movement
  only statistically).
- The model is trained on Apple Watch data (31 people, one lab night each) and applied to WHOOP
  data: a different PPG sensor, a different definition of the motion signal; the "3 × noise"
  threshold is an assumption, not a measurement.
- Deep sleep is an unvalidated heuristic; treat the deep share as a relative indicator (night to
  night), not an absolute value.
- The field `stages_method: "estimate"` in `nights.json` signals this to the dashboard.
