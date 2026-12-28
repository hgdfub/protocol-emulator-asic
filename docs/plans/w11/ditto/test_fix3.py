#!/usr/bin/env python3
"""Tests of W11-DITTO "after B9" (2026-12-23) on the b7 page check: the recorded run is a run of the recorded
program image (A2). From the repository root:  python3 -I -B docs/plans/w11/ditto/test_fix3.py
Last line: 'FIX3TEST SUMMARY tests=N pass=P fail=F'. The helpers are those of test_fix2.py (copies of the recorded
runs in a temporary directory, changed there; nothing under the repository is written)."""
import os
import sys
import unittest

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import test_fix2 as f2  # noqa: E402


class Image(f2.T):
    def test_01_the_recorded_runs_are_of_the_recorded_image(self):
        out = self.green(f2.b7())
        self.assertRegex(out, r"B7PAGE ok run-green: .*program image: the recorded one \(receipt_image=equal")

    def test_02_a_run_of_another_image_is_not_the_run_of_the_page(self):
        r = f2.copy(f2.A3)
        f2.sub(os.path.join(r, "console.txt"), " receipt_image=equal ", " receipt_image=different ", 2)
        out = self.red(f2.b7(run=r), "b7", "run-green")
        self.assertIn("receipt_image=different", out)

    def test_03_a_first_run_of_another_image(self):
        r = f2.copy(f2.A1)
        f2.sub(os.path.join(r, "console.txt"), " receipt_image=equal ", " receipt_image=different ", None)
        self.red(f2.b7(first=r), "b7", "run-green")

    def test_04_a_console_that_does_not_say_which_image(self):
        r = f2.copy(f2.A3)
        f2.sub(os.path.join(r, "console.txt"), " receipt_image=equal ", " ", 2)
        self.red(f2.b7(run=r), "b7", "run-green")
        r = f2.copy(f2.A3)
        f2.sub(os.path.join(r, "console.txt"), " receipt_image=equal ", " receipt_image=not-given ", 2)
        self.red(f2.b7(run=r), "b7", "run-green")

    def test_05_a_run_made_with_other_image(self):
        """the console of a run made with --other-image: every check ok, the summary ends ' image=other'"""
        r = f2.copy(f2.A3)
        p = os.path.join(r, "console.txt")
        text = f2.rd(p)
        line = [x for x in text.split("\n") if x.startswith("B7S2 SUMMARY ")]
        self.assertEqual(len(line), 1)
        f2.wr(p, text.replace(line[0], line[0] + " image=other"))
        self.red(f2.b7(run=r), "b7", "run-green")


if __name__ == "__main__":
    res = unittest.main(exit=False, verbosity=1).result
    n = res.testsRun
    f = len(res.failures) + len(res.errors)
    print("FIX3TEST SUMMARY tests=%d pass=%d fail=%d" % (n, n - f, f))
    sys.exit(1 if f else 0)
