"""Tests for sleep-stage estimation (stages.py): features, model forward pass, smoothing, deep heuristic.

They need neither models/stages_model.json nor scikit-learn (the test model is built by hand).
"""
import unittest

import numpy as np

from ownband import decode
from ownband.analysis import pipeline, sleep, stages


def toy_model(rem_bias=0.0, rem_threshold=0.5):
    """Logistic regression (no hidden layers): REM rises with hr_dog_std, wake with movement."""
    W = np.zeros((4, 3))
    W[0, stages.WAKE] = 5.0       # move_frac
    W[1, stages.REM] = 3.0        # hr_dog_std
    return {"mean": [0, 0, 0, 0], "std": [1, 1, 1, 1], "coefs": [W.tolist()],
            "intercepts": [[0.0, 1.0, rem_bias]], "rem_threshold": rem_threshold}


class TestFeatures(unittest.TestCase):
    def test_gauss_mean_of_constant(self):
        x = np.full(3000, 0.4)
        m = stages.gauss_window_mean(x, np.ones(3000, bool), 100)
        np.testing.assert_allclose(m, 0.4)

    def test_gauss_mean_ignores_missing_seconds(self):
        x = np.full(3000, 1.0)
        valid = np.ones(3000, bool)
        x[1000:1100], valid[1000:1100] = 99.0, False
        m = stages.gauss_window_mean(x, valid, 100)
        np.testing.assert_allclose(m, 1.0)

    def test_window_std_is_local(self):
        x = np.zeros(6000)
        x[3000:3600] = np.tile([0.0, 2.0], 300)  # variability only in the middle
        s = stages.window_std(x, 200)
        self.assertEqual(s[0], 0.0)
        self.assertGreater(s[110], 0.5)

    def test_hr_feature_higher_for_variable_hr(self):
        t = np.arange(7200)
        flat = 60 + 0.1 * np.sin(t / 50)
        var = flat.copy()
        var[3600:] += 8 * np.sin(t[3600:] / 200)  # minute-scale HR swings (as in REM)
        f = stages.hr_feature(var, 240)
        self.assertGreater(f[180], 3 * f[60])

    def test_move_seconds_relative_to_floor(self):
        sig = np.full(1000, 0.007)
        sig[10:15] = 0.05
        mv = stages.move_seconds(sig, np.ones(1000, bool))
        self.assertEqual(np.flatnonzero(mv).tolist(), [10, 11, 12, 13, 14])

    def test_cosine_proxy_shift(self):
        self.assertAlmostEqual(stages.cosine_proxy(0), -np.cos(-5 * 3600 * 2 * np.pi / 86400))
        self.assertAlmostEqual(stages.cosine_proxy(5 * 3600), -1.0)


class TestModel(unittest.TestCase):
    def test_predict_proba_softmax(self):
        m = toy_model()
        p = stages.predict_proba(m, np.array([[0, 0, 0, 0], [1, 0, 0, 0], [0, 1, 0, 0]]))
        np.testing.assert_allclose(p.sum(axis=1), 1)
        self.assertEqual(p.argmax(axis=1).tolist(), [stages.NREM, stages.WAKE, stages.REM])

    def test_mlp_forward_relu(self):
        # 1 hidden layer, 1 neuron = relu(x0 - 1); output: REM = 2*h
        m = {"mean": [0], "std": [1], "coefs": [[[1.0]], [[0.0, 0.0, 2.0]]],
             "intercepts": [[-1.0], [0.0, 0.0, 0.0]]}
        p = stages.predict_proba(m, np.array([[0.5], [3.0]]))
        np.testing.assert_allclose(p[0], [1 / 3] * 3)        # relu clips -> equal logits
        self.assertAlmostEqual(p[1, 2], np.exp(4) / (2 + np.exp(4)))


class TestSmoothing(unittest.TestCase):
    def test_short_rem_absorbed_and_long_kept(self):
        sleep_mask = np.ones(40, bool)
        rem = np.zeros(40, bool)
        rem[5:7] = True        # 1 min -> removed
        rem[20:30] = True      # 5 min -> kept
        rem[24] = False        # 30 s gap in REM -> filled
        out = stages.absorb_short_bouts(rem, sleep_mask)
        self.assertFalse(out[5:7].any())
        self.assertTrue(out[20:30].all())

    def test_awake_never_rem(self):
        proba = np.tile([0.0, 0.1, 0.9], (40, 1))
        awake = np.zeros(40, bool)
        awake[10:20] = True
        is_rem, _ = stages.classify_sleep(proba, awake, 0.5)
        self.assertFalse(is_rem[10:20].any())
        self.assertTrue(is_rem[25:35].all())


class TestDeep(unittest.TestCase):
    def test_threshold_by_third_and_still_and_nrem(self):
        n = 300
        t1, t2, t3 = stages.DEEP_SCORE_BY_THIRD
        score = np.full(n, (t2 + t3) / 2)  # >= 1st and 2nd third thresholds, < 3rd third threshold
        nrem = np.ones(n, bool)
        still = np.ones(n, bool)
        nrem[20:40] = False                # REM
        still[60:80] = False               # movement
        deep = stages.split_deep(score, nrem, still)
        self.assertTrue(deep[:20].all())
        self.assertFalse(deep[20:40].any() or deep[60:80].any())
        self.assertTrue(deep[100:200].all())
        self.assertFalse(deep[200:].any())

    def test_short_deep_dropped_and_gaps_filled(self):
        n = 90
        score = np.zeros(n)
        score[0:4] = 3                     # 2 min -> too short
        score[30:40] = 3
        score[41:50] = 3                   # 30 s gap -> filled
        deep = stages.split_deep(score, np.ones(n, bool), np.ones(n, bool))
        self.assertFalse(deep[:4].any())
        self.assertTrue(deep[30:50].all())

    def test_deep_score_local_dip_not_night_trend(self):
        rng = np.random.default_rng(0)
        n = 600
        hr = np.linspace(80, 65, n) + rng.normal(0, 0.5, n)   # HR falls throughout the night
        rm = 15 + rng.normal(0, 1, n)
        hr[100:140] -= 5                                        # local HR dip + RMSSD peak
        rm[100:140] += 5
        s = stages.deep_score(hr, rm, np.ones(n, bool))
        self.assertGreater(np.nanmean(s[105:135]), 2)
        # the downward trend alone does not make the end of the night "deep"
        self.assertLess(abs(np.nanmean(s[450:550])), 0.5)


class TestEndToEnd(unittest.TestCase):
    def night(self):
        rng = np.random.default_rng(1)
        n = 4 * 3600
        ts = 1_700_000_000 + np.arange(n)
        hr = 62 + rng.normal(0, 0.5, n)
        hr[2 * 3600:2 * 3600 + 1800] += 6 * np.sin(np.arange(1800) / 120)  # "REM": HR swings
        motion = np.full(n, 0.007) + rng.normal(0, 0.0005, n)
        motion[3 * 3600:3 * 3600 + 120] = 0.2                              # awakening with movement
        rr = 60000 / hr
        beats = (ts.astype(float), rr, np.r_[True, np.zeros(n - 1, bool)])
        awake = np.zeros(n // 60, bool)
        awake[180:182] = True
        return ts, hr, motion, beats, awake

    def test_estimate_shapes_and_consistency(self):
        ts, hr, motion, beats, awake = self.night()
        res = stages.estimate(toy_model(rem_bias=-2.0), ts[0], ts[-1] + 1, awake, ts, hr, motion, beats)
        self.assertEqual(len(res.state), len(awake) * 2)
        self.assertTrue((res.state[360:364] == stages.AWAKE).all())
        self.assertEqual(int((res.state == stages.AWAKE).sum()), 4)
        m = stages.stage_minutes(res)
        self.assertEqual(sum(m.values()), int((~awake).sum()))
        self.assertTrue((res.state[260:290] == stages.REM_S).all())     # middle of the HR-swing window

    def test_hypnogram_states(self):
        ts, hr, motion, beats, awake = self.night()
        res = stages.estimate(toy_model(rem_bias=-2.0), ts[0], ts[-1] + 1, awake, ts, hr, motion, beats)
        p = sleep.SleepPeriod(start=int(ts[0]), end=int(ts[-1] + 1), awake=awake,
                              t=ts[0] + 60 * np.arange(len(awake)))
        hyp = pipeline.hypnogram(p, res)
        self.assertTrue({h["state"] for h in hyp} <= set(stages.STATES))
        self.assertEqual(hyp[-1]["state"], "awake")
        self.assertTrue(all(a["state"] != b["state"] for a, b in zip(hyp[:-2], hyp[1:-1], strict=True)))
        self.assertEqual({h["state"] for h in pipeline.hypnogram(p)}, {"asleep", "awake"})


class TestSkinTemp(unittest.TestCase):
    def test_warmup_after_wrist_on_and_gap_skipped(self):
        def smp(t, temp):
            return decode.Sample(ts=t, hr=60, rr=(), motion=0.007, gravity=(0, 0, 1),
                                   skin_temp_raw=int(temp * 100), state_flags=0)
        t0 = 1_700_000_000
        on = [smp(t0 + i, 33.0) for i in range(1800)]               # worn from t0
        # off for 6 min (no k=18), then warming up 30 -> 33 C after it is put back on
        back = t0 + 1800 + 360
        warm = [smp(back + i, 30.0 + 3.0 * min(i, 600) / 600) for i in range(1800)]
        m = pipeline.skin_temp_by_minute(on + warm)
        self.assertNotIn(t0 // 60 * 60, m)                          # first 10 min discarded
        self.assertIn((t0 + 660) // 60 * 60, m)
        self.assertFalse(any((back + 60) // 60 * 60 <= k < (back + 540) // 60 * 60 for k in m))
        self.assertTrue(all(v >= 32.9 for v in m.values()))
        # WRIST_ON without a data gap also triggers the warm-up window
        m2 = pipeline.skin_temp_by_minute(on, wrist_on=[t0 + 900])
        self.assertFalse(any((t0 + 960) // 60 * 60 <= k < (t0 + 1440) // 60 * 60 for k in m2))


if __name__ == "__main__":
    unittest.main()
