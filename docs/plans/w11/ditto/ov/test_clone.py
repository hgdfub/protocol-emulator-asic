#!/usr/bin/env python3
"""Tests of ov/pagecheck.py (the page check of docs/public/ditto.md) that need a changed repository tree, and the
good example on a scratch clone (W11-DITTO "after B9", second part, 2026-12-23).
From any directory:  python3 -I -B docs/plans/w11/ditto/ov/test_clone.py      (one process; a few minutes)
Last line: 'DITTOPAGECLONETEST SUMMARY tests=N pass=P fail=F'.

The scratch clone is the one of test_fix2_clone.py (a sparse checkout of the paths the checkers read, with the
working tree's changes under docs/plans/w11/ditto and docs/public laid over it and committed there), with every
tracked file made to look touched as in test_fix3_nowrite.py. Every change is made in the clone only and taken back
after its test; nothing of the repository this file lies in is written."""
import os
import sys
import unittest

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import test_fix2_clone as c2  # noqa: E402
import test_fix3_nowrite as nw  # noqa: E402

setUpModule = nw.setUpModule
CHECK = c2.DITTO + "/ov/pagecheck.py"
LAST = r"^DITTOPAGE checks=(\d+) ok=\1 wrong=0 numbers=(\d+)/\2 open_placeholders=\d+ verdict=PASS$"


class OvClone(nw.NoWrite):
    """nw.NoWrite.held: the command from the root of the clone and from another directory; nothing written"""
    test_01_d1_check = test_02_d1_page = test_03_d3_table = test_04_d3_page = test_05_b4_page_make = None
    test_06_b7_cmp = test_07_b7_table = test_08_b7_page = test_09_run_page = None

    def tearDown(self):
        c2.restore()

    def red(self, name, *says):
        rc, out = c2.sh([CHECK])
        self.assertEqual(rc, 1, out[-3000:])
        self.assertNotIn("Traceback", out)
        self.assertIn("DITTOPAGE wrong %s:" % name, out, out[-3000:])
        self.assertRegex(out.strip().split("\n")[-1], r"verdict=FAIL$")
        for s in says:
            self.assertIn(s, out, out[-3000:])

    def test_21_green_on_the_clone_and_nothing_written(self):
        rc, out = c2.sh([CHECK])
        self.assertEqual(rc, 0, out[-3000:])
        self.assertRegex(out.strip().split("\n")[-1], LAST)
        self.held("ov/pagecheck.py", [CHECK])
        self.held("ov/pagecheck.py with the page named", [CHECK, "docs/public/ditto.md"])

    def test_22_a_source_changed_and_not_committed(self):
        c2.change("docs/specs/tape.md", "the values of its 13 external input pins", "the values of its 14 external input pins")
        self.red("numbers", "changed and not committed")

    def test_23_a_source_changed_and_committed(self):
        c2.change("docs/specs/tape.md", "the values of its 13 external input pins", "the values of its 14 external input pins")
        c2.commit("one pin more in the specification")
        self.red("numbers", "13 IS NOT pins")
        c2.restore()
        c2.change("docs/plans/w9/g3/G3-DRAFT.md", "checkpoints n/n, 10,179 checkpoints in all", "checkpoints n/n, 10,180 checkpoints in all")
        c2.commit("one checkpoint more in the receipt")
        self.red("numbers", "10,179 IS NOT set4.cp")
        c2.restore()
        c2.change("docs/plans/w11/receipts/smbus/RECEIPT.md", "mode=glrec listed=19 pass=19 fail=0 skip=0 extra=0 mismatch_total=0 verdict=OK`",
                  "mode=glrec listed=19 pass=19 fail=0 skip=0 extra=0 mismatch_total=1 verdict=OK`")
        c2.commit("a mismatch in a receipt")
        self.red("numbers", "0 IS NOT pf.gl.mis")
        c2.restore()
        c2.change("docs/public/verification.md", "## 3. Record and replay (Ditto)", "## 3a. Record and replay (Ditto)")
        c2.commit("a section of the linked page renumbered")
        self.red("links")

    def test_24_a_file_of_a_recorded_run_changed(self):
        c2.change(c2.DITTO + "/b4/page/page-table.md", "| N3 | LISTEN high; pulse-capture firmware | equal, 288 of 288 words |",
                  "| N3 | LISTEN high; pulse-capture firmware | equal, 289 of 288 words |")
        self.red("sources", "not tracked or changed: ['docs/plans/w11/ditto/b4/page/page-table.md']")
        c2.commit("the made table changed")
        self.red("numbers", "288 IS NOT n3.words")

    def test_25_the_one_command_gives_the_page_checks_another_run(self):
        c2.change(c2.DITTO + "/run-demos.sh", '"$W/b7/pagecheck.py" "$W/b7/raw/w11b7s2-a3-20261222172435"', '"$W/b7/pagecheck.py" "$W/b7/raw/w11b7s2-a1-20261222170351"')
        self.red("sources", "NOT there as committed")
        c2.commit("the shadow page held to the first run")
        self.red("sources", "gives no page check the path docs/plans/w11/ditto/b7/raw/w11b7s2-a3-20261222172435")

    def test_26_the_page_changed_and_not_committed_is_still_checked(self):
        c2.change("docs/public/ditto.md", "184 seconds in the recorded run", "148 seconds in the recorded run")
        self.red("numbers", "148 IS NOT total.s")


if __name__ == "__main__":
    res = unittest.main(exit=False, verbosity=1).result
    n = res.testsRun
    f = len(res.failures) + len(res.errors)
    print("DITTOPAGECLONETEST SUMMARY tests=%d pass=%d fail=%d" % (n, n - f, f))
    sys.exit(1 if f else 0)
