"""Train and validate the wake/NREM/REM classifier on the public Walch et al. 2019 dataset.

Data: PhysioNet "Motion and heart rate from a wrist-worn wearable and labeled sleep from
polysomnography" (sleep-accel 1.0.0, 31 subjects, Apple Watch + PSG, ~550 MB ZIP), unpacked
under ``<models_dir>/physionet``:
    mkdir -p models/physionet && cd models/physionet
    curl -L -o sleep-accel.zip https://physionet.org/content/sleep-accel/get-zip/1.0.0/ && unzip sleep-accel.zip

    python -m ownband.analysis.train_stages     # requires: numpy, scikit-learn, joblib

What it does:
1. Per subject: features as in stages.build_features (the same functions used on WHOOP data).
2. Leave-one-subject-out validation (LOSO, 31 folds): accuracy, Cohen's kappa, per-class recall.
3. The P(REM | asleep) threshold is chosen on out-of-fold predictions: max NREM/REM kappa after
   smoothing, subject to the median REM share (predicted vs PSG) differing by <= 3 p.p. (maximising
   kappa alone picks a threshold that overestimates REM).
4. Final model trained on all subjects -> <models_dir>/stages_model.json (weights + validation metrics).
Feature cache: <models_dir>/cache/*.npz.
"""
from __future__ import annotations

import glob
import json
import os
import sys
import time
from pathlib import Path

import numpy as np
from joblib import Parallel, delayed
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, cohen_kappa_score, confusion_matrix
from sklearn.neural_network import MLPClassifier

from ownband import config

from . import stages

SEED = 0


def data_dirs() -> list[str]:
    """PhysioNet ``labels`` directories found under ``<models_dir>/physionet``."""
    return glob.glob(str(config.get().models_dir / "physionet" / "*" / "labels"))


def cache_dir() -> Path:
    return config.get().models_dir / "cache"


# ───────────────────────────── PhysioNet data ─────────────────────────────

def load_subject(sid, base):
    path = cache_dir() / f"{sid}.npz"
    if path.exists():
        return dict(np.load(path))
    lab = np.loadtxt(f"{base}/labels/{sid}_labeled_sleep.txt")
    acc = np.loadtxt(f"{base}/motion/{sid}_acceleration.txt")
    hr = np.loadtxt(f"{base}/heart_rate/{sid}_heartrate.txt", delimiter=",")
    t0, t1 = lab[0, 0], lab[-1, 0] + stages.EPOCH_S
    acc = acc[(acc[:, 0] >= t0) & (acc[:, 0] < t1)]
    acc = acc[np.argsort(acc[:, 0])]
    hr = hr[(hr[:, 0] >= t0) & (hr[:, 0] < t1)]
    hr = hr[np.argsort(hr[:, 0])]

    n = int(t1 - t0)
    sec = np.floor(acc[:, 0] - t0).astype(int)
    cnt = np.bincount(sec, minlength=n)[:n]
    mag = np.linalg.norm(acc[:, 1:], axis=1)
    m1 = np.bincount(sec, mag, n)[:n] / np.maximum(cnt, 1)
    m2 = np.bincount(sec, mag ** 2, n)[:n] / np.maximum(cnt, 1)
    motion = np.sqrt(np.maximum(m2 - m1 ** 2, 0))       # std of |a| per second ~ motion intensity
    mvalid = cnt >= 10
    hr_1hz = np.interp(np.arange(n), hr[:, 0] - t0, hr[:, 1])

    n_ep = n // stages.EPOCH_S
    X = stages.build_features(hr_1hz, motion, mvalid, n_ep)

    y_raw = np.interp(t0 + np.arange(n_ep) * stages.EPOCH_S, lab[:, 0], lab[:, 1])
    hr_ep = np.floor((hr[:, 0] - t0) / stages.EPOCH_S).astype(int)
    has_hr = np.bincount(hr_ep[hr_ep < n_ep], minlength=n_ep) > 0
    mv_ep = mvalid[:n_ep * stages.EPOCH_S].reshape(n_ep, stages.EPOCH_S).mean(axis=1) >= 0.5
    ok = (y_raw >= 0) & has_hr & mv_ep
    y = np.where(y_raw == 0, stages.WAKE, np.where(y_raw == 5, stages.REM, stages.NREM))
    out = {"X": X[ok], "y": y[ok], "idx": np.flatnonzero(ok)}
    path.parent.mkdir(parents=True, exist_ok=True)
    np.savez(path, **out)
    return out


# ───────────────────────────── models and metrics ─────────────────────────────

def make_mlp():
    # hyperparameters in line with the MLP setup reported in Walch et al. 2019
    return MLPClassifier(activation="relu", hidden_layer_sizes=(15, 15, 15), max_iter=2000,
                         alpha=0.01, solver="adam", n_iter_no_change=20, random_state=SEED)


def make_lr():
    return LogisticRegression(C=1.0, class_weight="balanced", max_iter=2000)


def standardize(Xtr, Xte):
    m, s = Xtr.mean(axis=0), Xtr.std(axis=0)
    s[s == 0] = 1
    return (Xtr - m) / s, (Xte - m) / s, m, s


def fold(subjects, i, feat, factory):
    tr = [s for j, s in enumerate(subjects) if j != i]
    Xtr = np.vstack([feat(s) for s in tr])
    ytr = np.concatenate([s["y"] for s in tr])
    Xtr, Xte, _, _ = standardize(Xtr, feat(subjects[i]))
    clf = factory().fit(Xtr, ytr)
    return clf.predict_proba(Xte)


def loso(subjects, feat, factory):
    return Parallel(n_jobs=-1)(delayed(fold)(subjects, i, feat, factory) for i in range(len(subjects)))


def metrics3(subjects, probas):
    y = np.concatenate([s["y"] for s in subjects])
    p = np.vstack(probas).argmax(axis=1)
    rec = np.diag(confusion_matrix(y, p, labels=[0, 1, 2], normalize="true")).tolist()
    return {"accuracy": round(accuracy_score(y, p), 3), "kappa": round(cohen_kappa_score(y, p), 3),
            "recall_wake": round(rec[0], 3), "recall_nrem": round(rec[1], 3), "recall_rem": round(rec[2], 3)}


def deployed_rem(subject, proba, thr):
    """NREM/REM as in stages.classify_sleep, on the subject's contiguous epoch grid; wake = PSG."""
    n = subject["idx"].max() + 1
    P = np.tile([1.0, 0.0, 0.0], (n, 1))         # epochs without data: treat as wake
    P[subject["idx"]] = proba
    awake = np.ones(n, bool)
    awake[subject["idx"]] = subject["y"] == stages.WAKE
    is_rem, _ = stages.classify_sleep(P, awake, thr)
    return is_rem[subject["idx"]]


def rem_metrics(subjects, probas, thr):
    yt, yp, frac_t, frac_p = [], [], [], []
    for s, p in zip(subjects, probas, strict=True):
        sl = s["y"] != stages.WAKE
        r = deployed_rem(s, p, thr)[sl]
        t = s["y"][sl] == stages.REM
        yt.append(t)
        yp.append(r)
        frac_t.append(t.mean())
        frac_p.append(r.mean())
    yt, yp = np.concatenate(yt), np.concatenate(yp)
    return {"threshold": round(float(thr), 3), "accuracy": round(accuracy_score(yt, yp), 3),
            "kappa": round(cohen_kappa_score(yt, yp), 3),
            "rem_recall": round(float(yp[yt].mean()), 3), "rem_precision": round(float(yt[yp].mean()), 3),
            "rem_frac_true_median": round(float(np.median(frac_t)), 3),
            "rem_frac_pred_median": round(float(np.median(frac_p)), 3),
            "rem_frac_abs_err_median": round(float(np.median(np.abs(np.subtract(frac_p, frac_t)))), 3)}


def export(clf, mean, std, extra, path=None):
    if isinstance(clf, MLPClassifier):
        coefs, inter = clf.coefs_, clf.intercepts_
    else:  # multinomial LR = MLP without hidden layers
        coefs, inter = [clf.coef_.T], [clf.intercept_]
    assert list(clf.classes_) == [stages.WAKE, stages.NREM, stages.REM]
    model = {"kind": type(clf).__name__, "features": list(stages.FEATURE_NAMES),
             "mean": mean.tolist(), "std": std.tolist(),
             "coefs": [c.tolist() for c in coefs], "intercepts": [b.tolist() for b in inter], **extra}
    path = Path(path) if path is not None else stages.model_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w") as f:
        json.dump(model, f, indent=1)
    return model


def our_features(s):
    return s["X"]


def main(argv=None):
    data = data_dirs()
    if not data:
        sys.exit(f"No PhysioNet data in {config.get().models_dir / 'physionet'} (see the module docstring)")
    base = os.path.dirname(data[0])
    sids = sorted(os.path.basename(p).split("_")[0] for p in glob.glob(f"{base}/labels/*_labeled_sleep.txt"))
    t = time.time()
    subjects = Parallel(n_jobs=4)(delayed(load_subject)(s, base) for s in sids)
    print(f"{len(subjects)} subjects, {sum(len(s['y']) for s in subjects)} epochs, features {time.time() - t:.0f} s")

    results = {}
    for name, feat, factory in [("transfer_mlp", our_features, make_mlp),
                                ("transfer_lr", our_features, make_lr)]:
        t = time.time()
        probas = loso(subjects, feat, factory)
        results[name] = (probas, metrics3(subjects, probas))
        print(f"LOSO {name:18s} {results[name][1]}  ({time.time() - t:.0f} s)")

    probas = results["transfer_mlp"][0]
    cache_dir().mkdir(parents=True, exist_ok=True)
    np.savez(cache_dir() / "oof_transfer_mlp.npz", *probas)
    grid = np.round(np.arange(0.15, 0.61, 0.025), 3)
    rm = [rem_metrics(subjects, probas, thr) for thr in grid]
    best_kappa = max(rm, key=lambda r: r["kappa"])
    calibrated = [r for r in rm if abs(r["rem_frac_pred_median"] - r["rem_frac_true_median"]) <= 0.03]
    best = max(calibrated, key=lambda r: r["kappa"]) if calibrated else best_kappa
    print("NREM/REM max kappa:          ", best_kappa)
    print("NREM/REM selected (calibr.):", best)

    X = np.vstack([our_features(s) for s in subjects])
    y = np.concatenate([s["y"] for s in subjects])
    Xs, _, m, sd = standardize(X, X[:1])
    clf = make_mlp().fit(Xs, y)
    out = stages.model_path()
    export(clf, m, sd, {
        "rem_threshold": best["threshold"],
        "trained_on": "PhysioNet sleep-accel 1.0.0 (Walch et al. 2019), 31 subjects, Apple Watch + PSG",
        "validation": {"scheme": "leave-one-subject-out",
                       "three_class_argmax": {k: v[1] for k, v in results.items()},
                       "nrem_vs_rem_deployed": best, "nrem_vs_rem_max_kappa": best_kappa},
        "trained_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }, path=out)
    print(f"saved {out}")


if __name__ == "__main__":
    main()
