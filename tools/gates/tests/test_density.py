# SPDX-License-Identifier: Apache-2.0
"""Tests for tools/gates/density.py (v1 section 3.12: D = stdcell area / (core area - macro area)).

Calibration points are the three real runs (fixtures/README): P0-1 empty template D ~ 0, SRAM probe
iter1 ~ 4.8 %, iter2 ~ 45.7 %; plus hand-edited copies (high density, disagreeing utilization, bad inputs)."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
GATES = os.path.dirname(HERE)
FIX = os.path.join(HERE, "fixtures")
sys.path.insert(0, GATES)
import density  # noqa: E402


def load(name):
    with open(os.path.join(FIX, name, "final", "metrics.json"), encoding="utf-8") as f:
        return json.load(f)


class Calibration(unittest.TestCase):
    def test_p0_baseline_is_about_zero(self):
        r = density.compute(load("p0-baseline"))
        # 633.226 / (902417 - 0) = 0.0702 %
        self.assertAlmostEqual(r.d_pct, 0.0702, places=3)
        self.assertFalse(r.alarm)

    def test_iter1(self):
        r = density.compute(load("iter1"))
        # 37180.7 / (902417 - 129691 = 772726) = 4.8116 %
        self.assertAlmostEqual(r.d_pct, 4.8116, places=3)
        self.assertEqual(r.denominator, 772726)
        self.assertFalse(r.alarm)

    def test_iter2(self):
        r = density.compute(load("iter2"))
        # 352977 / 772726 = 45.679 %
        self.assertAlmostEqual(r.d_pct, 45.679, places=2)
        self.assertLess(abs(r.diff_pp), 0.01)
        self.assertFalse(r.alarm)

    def test_hand_edited_high_density(self):
        m = load("iter2")
        m["design__instance__area__stdcell"] = 440000.0
        m["design__instance__utilization__stdcell"] = 440000.0 / 772726
        r = density.compute(m)
        self.assertAlmostEqual(r.d_pct, 56.942, places=2)
        self.assertFalse(r.alarm)

    def test_denominator_subtracts_macros(self):
        # same stdcell area, macros removed -> D must drop (catches a formula that ignores macros)
        m = load("iter2")
        m["design__instance__area__macros"] = 0
        m["design__instance__utilization__stdcell"] = 352977 / 902417
        self.assertAlmostEqual(density.compute(m).d_pct, 39.115, places=2)


class CrossCheck(unittest.TestCase):
    def test_utilization_disagrees(self):
        m = load("iter2")
        m["design__instance__utilization__stdcell"] = 0.40
        r = density.compute(m)
        self.assertTrue(r.alarm)
        self.assertAlmostEqual(r.diff_pp, 45.679 - 40.0, places=2)

    def test_just_inside_half_point(self):
        m = load("iter2")
        m["design__instance__utilization__stdcell"] = 352977 / 772726 + 0.0049
        self.assertFalse(density.compute(m).alarm)

    def test_just_outside_half_point(self):
        m = load("iter2")
        m["design__instance__utilization__stdcell"] = 352977 / 772726 - 0.0051
        self.assertTrue(density.compute(m).alarm)

    def test_util_including_macros_is_caught(self):
        # the whole-core utilization (design__instance__utilization, 53.5 %) is not D
        m = load("iter2")
        m["design__instance__utilization__stdcell"] = m["design__instance__utilization"]
        self.assertTrue(density.compute(m).alarm)


class BadInput(unittest.TestCase):
    def test_missing_key(self):
        for k in ("design__instance__area__stdcell", "design__core__area", "design__instance__area__macros",
                  "design__instance__utilization__stdcell"):
            m = load("iter1")
            del m[k]
            with self.assertRaises(density.DensityError, msg=k):
                density.compute(m)

    def test_non_numeric(self):
        m = load("iter1")
        m["design__core__area"] = "902417"
        with self.assertRaises(density.DensityError):
            density.compute(m)

    def test_macros_fill_the_core(self):
        m = load("iter1")
        m["design__instance__area__macros"] = m["design__core__area"]
        with self.assertRaises(density.DensityError):
            density.compute(m)


class Cli(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="density_test_")

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def cli(self, *args):
        return subprocess.run([sys.executable, os.path.join(GATES, "density.py"), *args],
                              capture_output=True, text=True)

    def test_run_dir_and_file(self):
        r = self.cli(os.path.join(FIX, "iter2"))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("D = 45.68%", r.stdout)
        r = self.cli(os.path.join(FIX, "iter1", "final", "metrics.json"))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("D = 4.81%", r.stdout)

    def test_alarm_exit_1(self):
        m = load("iter2")
        m["design__instance__utilization__stdcell"] = 0.40
        p = os.path.join(self.tmp, "metrics.json")
        with open(p, "w") as f:
            json.dump(m, f)
        r = self.cli(p)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("ALARM", r.stdout)

    def test_missing_file_exit_2(self):
        r = self.cli(os.path.join(self.tmp, "nope"))
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
