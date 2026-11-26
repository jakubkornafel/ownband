"""Tests: RR cleaning, RMSSD, respiratory rate from RSA, sleep detection, k=18 decoder."""
import struct
import unittest

import numpy as np

from ownband import decode
from ownband.analysis import hrv, sleep


class TestCleanRR(unittest.TestCase):
    def setUp(self):
        rng = np.random.default_rng(0)
        self.rr = 900 + rng.normal(0, 15, 400)  # RMSSD ~ 15*sqrt(2) ~ 21 ms

    def test_clean_series_untouched(self):
        self.assertTrue(hrv.clean_rr(self.rr).all())

    def test_missed_beat_rejected(self):
        rr = self.rr.copy()
        rr[100] = 1800  # missed beat -> RR ~2x
        v = hrv.clean_rr(rr)
        self.assertFalse(v[100])
        self.assertEqual(v.sum(), len(rr) - 1)

    def test_double_detection_rejected(self):
        rr = self.rr.copy()
        rr[200], rr[201] = 450, 450  # double detection: one beat split in half
        v = hrv.clean_rr(rr)
        self.assertFalse(v[200] or v[201])

    def test_out_of_range_rejected(self):
        rr = self.rr.copy()
        rr[5], rr[6] = 0, 2500
        v = hrv.clean_rr(rr)
        self.assertFalse(v[5] or v[6])

    def test_rmssd_robust_to_artifacts(self):
        clean = hrv.rmssd(self.rr)
        rr = self.rr.copy()
        rr[[50, 150, 250]] = [1800, 400, 1750]
        self.assertAlmostEqual(hrv.rmssd(rr), clean, delta=1.5)
        self.assertAlmostEqual(clean, 15 * np.sqrt(2), delta=2.5)

    def test_no_diff_across_break(self):
        rr = np.array([800.0, 810, 820, 1000, 1010, 1020] * 30)
        brk = np.zeros(len(rr), bool)
        brk[3::3] = True  # the 820 -> 1000 jump only happens across a break
        d = hrv.successive_diffs(rr, brk, np.ones(len(rr), bool))
        self.assertTrue(np.all(np.abs(d) == 10))

    def test_rmssd_none_when_too_few(self):
        self.assertIsNone(hrv.rmssd([800, 810, 820]))


class TestBuildBeats(unittest.TestCase):
    def test_gap_and_empty_second_mark_break(self):
        ts = [0, 1, 2, 5, 6]
        hr = [70, 70, 70, 70, 70]
        rr = [(850,), (860,), (), (870,), (880, 600)]
        t, r, b = hrv.build_beats(ts, hr, rr)
        self.assertEqual(r.tolist(), [850, 860, 870, 880, 600])
        self.assertEqual(b.tolist(), [True, False, True, False, False])


class TestRespRate(unittest.TestCase):
    def test_sinusoidal_rsa(self):
        # RSA 15/min (0.25 Hz) on RR ~ 900 ms
        t, rr = 0.0, []
        while t < 300:
            v = 900 + 40 * np.sin(2 * np.pi * 0.25 * t)
            rr.append(v)
            t += v / 1000
        rr = np.array(rr)
        rate = hrv.resp_rate(rr, np.ones(len(rr), bool))
        self.assertAlmostEqual(rate, 15.0, delta=0.5)

    def test_white_noise_rejected_or_in_band(self):
        rr = 900 + np.random.default_rng(1).normal(0, 1, 330).cumsum()  # no RSA, LF dominates
        self.assertIsNone(hrv.resp_rate(rr, np.ones(len(rr), bool)))


def synthetic_day(sleep_from_min=600, sleep_to_min=1080, total=1440, wake_at=(800, 801, 802)):
    """A 1 Hz day: activity outside sleep, quiet during sleep, a 3-minute awakening."""
    rng = np.random.default_rng(2)
    n = total * 60
    ts = np.arange(n) + 1_700_000_000 // 60 * 60
    minute = np.arange(n) // 60
    motion = np.where(rng.random(n) < 0.5, 0.2, 0.008)
    asleep = (minute >= sleep_from_min) & (minute < sleep_to_min)
    motion[asleep] = 0.007
    for m in wake_at:
        motion[(minute == m) & (rng.random(n) < 0.6)] = 0.3
    hr = np.where(asleep, 60, 85)
    return ts, hr, motion


class TestSleepDetection(unittest.TestCase):
    def test_detects_window_and_wake(self):
        ts, hr, motion = synthetic_day()
        ep = sleep.to_epochs(ts, hr, motion)
        periods = sleep.detect_sleep(ep)
        self.assertEqual(len(periods), 1)
        p = periods[0]
        self.assertLessEqual(abs((p.start - ts[0]) / 60 - 600), 2)
        self.assertLessEqual(abs((p.end - ts[0]) / 60 - 1080), 2)
        self.assertEqual(sleep.wake_bouts(p.awake), 1)
        self.assertEqual(int(p.awake.sum()), 3)

    def test_short_rest_is_not_sleep(self):
        ts, hr, motion = synthetic_day(sleep_from_min=600, sleep_to_min=700, wake_at=())
        self.assertEqual(sleep.detect_sleep(sleep.to_epochs(ts, hr, motion)), [])

    def test_single_minute_turnover_stays_asleep(self):
        a = sleep.score_awake([0, 0, 10, 0, 0, 7, 7, 0, 0, 25])
        self.assertEqual(a.tolist(), [False, False, False, False, False, True, True, False, False, True])

    def test_one_minute_gap_merges_bouts(self):
        a = sleep.score_awake([7, 7, 0, 7, 7])
        self.assertEqual(sleep.wake_bouts(a), 1)


class TestDecoder(unittest.TestCase):
    def test_parse_k18(self):
        p = bytearray(112)
        p[0], p[1] = 47, 18
        struct.pack_into("<I", p, 7, 1795650000)
        p[14], p[15] = 70, 2
        struct.pack_into("<HH", p, 16, 850, 860)
        struct.pack_into("<ffff", p, 33, 0.007, 0.1, 0.2, 0.97)
        struct.pack_into("<H", p, 65, 3412)
        p[73] = 32
        s = decode.parse_k18(bytes(p))
        self.assertEqual((s.ts, s.hr, s.rr, s.skin_temp_raw, s.state_flags), (1795650000, 70, (850, 860), 3412, 32))
        self.assertAlmostEqual(s.motion, 0.007, places=6)
        self.assertIsNone(decode.parse_k18(bytes([47, 26]) + bytes(74)))


if __name__ == "__main__":
    unittest.main()
