#!/usr/bin/env python3
"""Pure-Python tests of test/predefect/predefect.py (W3-P): the SHADOW build of fw/i2c/i2c_master.s (one INIT line),
the pre-registered expectation (docs/plans/w3-predefect-tdd/preregistration.txt) as code, and the stimulus helpers.
Run: PYTHONDONTWRITEBYTECODE=1 python3 -B test/predefect/tests/test_predefect.py   (PD_IMPL=DIR: predefect.py from DIR)
"""
import os
import pathlib
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parent.parent.parent
sys.path.insert(0, str(HERE.parent))
if os.environ.get("PD_IMPL"):
    sys.path.insert(0, os.environ["PD_IMPL"])
import predefect as pd  # noqa: E402

SRC = (REPO / "fw" / "i2c" / "i2c_master.s").read_text()


class ShadowBuild(unittest.TestCase):
    def test_one_init_line_before_the_start(self):
        out = pd.shadow_source(SRC)
        a, b = SRC.splitlines(), out.splitlines()
        self.assertEqual(len(b), len(a) + 1)
        i = [k for k in range(len(b)) if k >= len(a) or a[k] != b[k]][0]
        self.assertEqual(b[i].split(";")[0].split(), ["INIT", "vp1,", "LOW"])
        self.assertTrue(b[i + 1].strip().startswith("SETV vp1=0"))
        self.assertEqual(b[:i] + b[i + 1:], a)

    def test_refuses_a_source_without_the_unique_start_line(self):
        with self.assertRaises(ValueError):
            pd.shadow_source(SRC.replace("SETV vp1=0                  ; START", "SETV vp1=0 ; start"))


class Expectation(unittest.TestCase):
    def test_config(self):
        self.assertEqual((pd.CONFIG[20]["E"], pd.CONFIG[20]["L"], pd.CONFIG[25]["E"], pd.CONFIG[25]["L"]), (26, 1, 20, 1))
        self.assertEqual((pd.CONFIG[20]["H"], pd.CONFIG[25]["H"]), (46, 36))
        self.assertEqual((pd.CONFIG[20]["nco_h"], pd.CONFIG[25]["nco_per"]), (0x2E00, 0x1400))

    def test_detection_cycle_formula(self):
        # a = floor(T/clk) + 2; cycle = a + ceil(H) + 2 + lambda + L
        self.assertEqual(pd.expected_cycle(40015, 20), 2000 + 54)
        self.assertEqual(pd.expected_cycle(40024, 25), 1600 + 44)

    def test_expected_fields(self):
        e = pd.expected_latch(20, 40015)
        self.assertEqual(e, {"LATCH.KIND": 1, "LATCH.CORE": 0, "LATCH.VPIN": 0, "LATCH.EXPECTED": 0,
                             "LATCH.OBSERVED": 1, "LATCH.ERR": 2, "LATCH.CODE": 0, "LATCH.PC": 0x14,
                             "LATCH.CYCLE": 2054})

    def test_init_lag(self):
        self.assertEqual((pd.init_lag(20), pd.init_lag(25)), (49, 39))


class Stimulus(unittest.TestCase):
    SCL = [(0, 1), (31250, 0), (33750, 1), (36250, 0), (38750, 1)]
    SDA = [(0, 1), (30000, 0), (32500, 1)]

    def test_start_and_first_rise(self):
        self.assertEqual(pd.start_time(self.SCL, self.SDA), 30000)
        self.assertEqual(pd.first_scl_rise_after_start(self.SCL, self.SDA), 33750)

    def test_start_needs_scl_high_and_rises_count_after_it(self):
        # an SDA fall while SCL is low (19000-21000 ns) is a data change, not a START; the SCL rise at 21000 ns
        # comes before the START at 30000 ns
        scl = [(0, 1), (19000, 0), (21000, 1), (31250, 0), (33750, 1)]
        sda = [(0, 1), (20000, 0), (25000, 1), (30000, 0)]
        self.assertEqual(pd.start_time(scl, sda), 30000)
        self.assertEqual(pd.first_scl_rise_after_start(scl, sda), 33750)

    def test_nth_fall(self):
        self.assertEqual(pd.scl_fall_after_start(self.SCL, self.SDA, 2), 36250)
        self.assertIsNone(pd.scl_fall_after_start(self.SCL, self.SDA, 9))

    def test_pad_events(self):
        ev = pd.pad_events(self.SCL, self.SDA, 100)
        self.assertIn((0, "uio_in_2", 1), ev)
        self.assertIn((31350, "uio_in_2", 0), ev)
        self.assertIn((30100, "uio_in_3", 0), ev)
        self.assertEqual(len(ev), len(self.SCL) + len(self.SDA))


class Judge(unittest.TestCase):
    def test_matching_latch(self):
        exp = pd.expected_latch(25, 40024)
        self.assertEqual(len(exp), 9)
        got = {k: (f"0x{v:X}") for k, v in exp.items()}
        self.assertEqual(pd.compare_latch(got, exp), [])

    def test_each_field_reported(self):
        exp = pd.expected_latch(20, 40015)
        self.assertEqual(len(exp), 9)
        for k in exp:
            got = {kk: f"0x{v:X}" for kk, v in exp.items()}
            got[k] = f"0x{exp[k] + 1:X}"
            with self.subTest(field=k):
                self.assertEqual(len(pd.compare_latch(got, exp)), 1)

    def test_empty_latch_for_the_control(self):
        self.assertEqual(pd.compare_empty({"LATCH.KIND": "0x0", "DIVCNT": "0x0"}), [])
        self.assertEqual(len(pd.compare_empty({"LATCH.KIND": "0x1", "DIVCNT": "0x3"})), 2)


if __name__ == "__main__":
    unittest.main()
