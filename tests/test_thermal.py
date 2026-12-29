import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from qtp.thermal import Calibration, ThermalGovernor

CURVE = [
    {"after_seconds": 300, "expected_state": "fair", "step": 1},
    {"after_seconds": 900, "expected_state": "serious", "step": 2},
]


class TestModes(unittest.TestCase):
    def test_performance_holds_through_fair(self):
        gov = ThermalGovernor(mode="performance")
        self.assertEqual(gov.update(0, "nominal").step_index, 0)
        self.assertEqual(gov.update(60, "fair").step_index, 0)
        self.assertEqual(gov.update(120, "serious").step_index, 1)

    def test_balanced_steps_at_fair(self):
        gov = ThermalGovernor(mode="balanced")
        gov.update(0, "nominal")
        self.assertEqual(gov.update(60, "fair").step_index, 1)
        self.assertEqual(gov.update(120, "serious").step_index, 2)

    def test_battery_floor_even_when_cool(self):
        gov = ThermalGovernor(mode="battery")
        self.assertEqual(gov.update(0, "nominal").step_index, 1)

    def test_critical_forces_bottom_every_mode(self):
        for mode in ("performance", "balanced", "battery"):
            gov = ThermalGovernor(mode=mode)
            gov.update(0, "nominal")
            self.assertEqual(gov.update(10, "critical").step_index, 3)

    def test_low_battery_adds_step_except_performance(self):
        gov = ThermalGovernor(mode="balanced")
        gov.update(0, "nominal")
        d = gov.update(60, "nominal", battery_pct=15, charging=False)
        self.assertEqual(d.step_index, 1)
        gov = ThermalGovernor(mode="performance")
        gov.update(0, "nominal")
        d = gov.update(60, "nominal", battery_pct=15, charging=False)
        self.assertEqual(d.step_index, 0)


class TestHysteresis(unittest.TestCase):
    def test_no_flap_and_gradual_recovery(self):
        gov = ThermalGovernor(mode="balanced")
        gov.update(0, "nominal")
        gov.update(60, "serious")          # step 2
        d = gov.update(70, "nominal")      # cool, but inside window
        self.assertEqual(d.step_index, 2)
        d = gov.update(100, "fair")        # still inside 60 s window
        self.assertEqual(d.step_index, 2)
        d = gov.update(200, "nominal")     # window passed: one step up
        self.assertEqual(d.step_index, 1)
        d = gov.update(400, "nominal")     # another window: full
        self.assertEqual(d.step_index, 0)


class TestCurveAndCalibration(unittest.TestCase):
    def test_curve_anticipates_without_state_change(self):
        gov = ThermalGovernor(mode="performance", curve=CURVE)
        gov.update(0, "nominal")
        # Still nominal at 400 s, but curve expects fair by 300 s.
        self.assertEqual(gov.update(400, "nominal").step_index, 1)

    def test_calibration_learns_and_shifts_curve_earlier(self):
        cal = Calibration()
        # This phone heats fast: nominal->fair in 60 s (1 state/min,
        # vs curve-implied ~0.2/min), fair->serious in another 60 s.
        cal.observe_transition("nominal", "fair", 60)
        cal.observe_transition("fair", "serious", 60)
        self.assertTrue(cal.calibrated)
        gov = ThermalGovernor(mode="performance", curve=CURVE,
                              calibration=cal)
        gov.update(0, "nominal")
        # Uncalibrated anticipation would fire at 300 s; calibrated
        # fast-heating phone fires well before that.
        self.assertEqual(gov.update(150, "nominal").step_index, 1)

    def test_uncalibrated_says_so(self):
        self.assertFalse(Calibration().calibrated)

    def test_calibration_round_trip(self):
        cal = Calibration()
        cal.observe_transition("nominal", "fair", 120)
        cal.observe_time_to_serious(600)
        again = Calibration.from_dict(cal.to_dict())
        self.assertEqual(again.observations, cal.observations)
        self.assertAlmostEqual(again.heat_rate, cal.heat_rate)

    def test_governor_learns_from_samples(self):
        gov = ThermalGovernor(mode="balanced")
        gov.update(0, "nominal")
        gov.update(300, "fair")
        gov.update(600, "serious")
        self.assertTrue(gov.calibration.calibrated)
        self.assertGreater(gov.calibration.seconds_to_serious, 0)


if __name__ == "__main__":
    unittest.main()
