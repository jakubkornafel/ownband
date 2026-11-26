"""Provisional (population-based) and personal recovery."""
import unittest

from ownband.analysis import pipeline, reference


def night(hrv, rhr):
    return {"hrv_rmssd_ms": hrv, "rhr_bpm": rhr, "hrv_rmssd_baseline_ms": None, "rhr_baseline_bpm": None,
            "skin_temp_delta_c": None, "recovery_pct": None, "recovery_basis": None, "baseline_nights": 0,
            "hrv_ref_ms": None, "rhr_ref_bpm": None, "reference": None}


class TestReference(unittest.TestCase):
    def test_age_bands(self):
        self.assertEqual(reference.reference_for(None).age_band, "adult")
        self.assertEqual(reference.reference_for(35).age_band, "30-39")
        self.assertEqual(reference.reference_for(72).age_band, "60+")

    def test_reference_json_is_ordered(self):
        j = reference.reference_for(45).as_json()
        lo, mid, hi = j["hrv_rmssd_ms"]
        self.assertTrue(lo < mid < hi)
        self.assertEqual(j["source"], "population")

    def test_blended_base(self):
        self.assertEqual(reference.blended_base([], 35.0), 35.0)
        self.assertAlmostEqual(reference.blended_base([20.0], 35.0), 30.0)

    def test_provisional_from_night_one_then_personal(self):
        nights = [night(40.0, 58) for _ in range(5)]
        diags = [{"skin_temp_c": None} for _ in nights]
        pipeline.apply_baselines(nights, diags, age=None)
        self.assertEqual([n["recovery_basis"] for n in nights],
                         ["provisional", "provisional", "provisional", "personal", "personal"])
        self.assertEqual([n["baseline_nights"] for n in nights], [0, 1, 2, 3, 4])
        self.assertEqual(nights[3]["recovery_pct"], 50)          # a night exactly at baseline
        self.assertIsNotNone(nights[0]["hrv_ref_ms"])
        self.assertIsNone(nights[3]["hrv_ref_ms"])

    def test_provisional_is_damped(self):
        very_good = reference.recovery_pct(200.0, 35.0, 40, 60, damping=reference.PROVISIONAL_DAMPING)
        very_bad = reference.recovery_pct(5.0, 35.0, 90, 60, damping=reference.PROVISIONAL_DAMPING)
        self.assertEqual((very_good, very_bad), (80, 20))

    def test_missing_values(self):
        n = night(None, 60)
        pipeline.apply_baselines([n], [{"skin_temp_c": None}])
        self.assertIsNone(n["recovery_pct"])
        self.assertIsNone(n["recovery_basis"])


if __name__ == "__main__":
    unittest.main()
