#!/usr/bin/env python3
"""Tests of b4page.py (W11-DITTO B4): the rows of the public page for the three new chip runs, the proof of the order
(predictions committed, then the chip runs) and the red checks on the new rows. No simulator; git is used to read
the committed predictions. From the repository root:  python3 -I docs/plans/w11/ditto/b4/test_b4page.py
Last line: 'B4PAGETEST SUMMARY tests=N pass=P fail=F'.
The good case is the recorded job itself (raw/w11b4-r1-20261222155255, staged at the prediction commit 920e38837):
expected values below are that job's console lines (B4CMP ok tape: 360, 360, 288 words; words 18, 18, 28) and the
committed files; the bad cases are copies of the job directory with one thing changed."""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", "..", "..", ".."))
TOOL = os.path.join(HERE, "b4page.py")
JOB = os.path.join(HERE, "raw", "w11b4-r1-20261222155255")
PRED = "920e388377cbb0f4f9f20dec97e81eeb33a03a15"
LATER = "df216ed403d806dc5aab7af5bf55a995258b2b97"          # holds the same prediction files, committed after the chip runs
TA = os.path.join(ROOT, "docs", "plans", "w7-a5", "r3", "set", "W-04.r19.9O2.3M.p25", "tape.words")
TMP = tempfile.mkdtemp(prefix="b4page-")


def make(job=JOB, commit=PRED, ta=TA, name="out"):
    out = os.path.join(TMP, name)
    shutil.rmtree(out, ignore_errors=True)
    p = subprocess.run([sys.executable, "-I", TOOL, "make", "--job", job, "--pred-commit", commit, "--ta", ta, "--out", out],
                       capture_output=True, text=True, cwd=ROOT)
    return p.returncode, p.stdout + p.stderr, out


def rd(p):
    with open(p) as f:
        return f.read()


def copy_job(name):
    d = os.path.join(TMP, name, "w11b4-r1-20261222155255")
    shutil.rmtree(os.path.dirname(d), ignore_errors=True)
    shutil.copytree(JOB, d)
    return d


class Page(unittest.TestCase):
    def setUp(self):
        self.assertTrue(os.path.exists(TOOL), "b4page.py is missing")

    def test_01_the_recorded_job(self):
        rc, out, d = make()
        self.assertEqual(rc, 0, out)
        last = out.strip().splitlines()[-1]
        self.assertRegex(last, r"^B4PAGE SUMMARY job=w11b4-r1-20261222155255 prediction_commit=920e388377cbb0f4f9f20dec97e81eeb33a03a15 "
                               r"prediction_time=2026-12-22T15:52:44Z rtl_start=2026-12-22T17:01:45Z rows=3 pass=3 red=3 red_ok=3 "
                               r"checks=\d+ ok=\d+ wrong=0 verdict=PASS$")
        self.assertEqual(rd(os.path.join(d, "summary.txt")).strip().splitlines()[-1], last)
        rows = [x for x in rd(os.path.join(d, "page-table.md")).splitlines() if x.startswith("|")]
        self.assertEqual(rows[:5], [
            "| | Changed against TA | Predicted tape against the chip's | Host words as predicted |",
            "|---|---|---|---|",
            "| N1 | LISTEN high | equal, 360 of 360 words | 18 of 18 |",
            "| N4 | LISTEN high; one wrong instruction | equal, 360 of 360 words | 18 of 18 |",
            "| N3 | LISTEN high; pulse-capture firmware | equal, 288 of 288 words | 28 of 28 |"])
        self.assertEqual(rows[5:], [
            "| R4 | N1's run against TA itself as prediction | tape differs at word 5 | red, as required |",
            "| R5 | N4's run against N1's prediction | tape differs at word 53; 0 of 18 host words equal | red, as required |",
            "| R6 | N3's run against fast-host words | 28 words read, 119 predicted | red, as required |"])
        for v in ("n1", "n4", "n3"):
            self.assertIn("B4PAGE ok committed-%s:" % v, out)
            self.assertIn("B4PAGE ok red-%s:" % v, out)
        self.assertIn("B4PAGE ok order:", out)

    def test_08_the_words_of_the_pulse_firmware_are_the_widths_of_the_line(self):
        """fw/pulse_capture/pulse_capture.s (its header): one word per level, the width in units of 2 cycles, +-1,
        starting with the first full low level after start. The line's levels are in TA's input records."""
        sys.path.insert(0, HERE)
        import b4page
        # changes of the line: (cycle, new level); idle high, then levels of 12, 14, 13, 26, 40 cycles and a long high
        ch = [(2, 1), (1000, 0), (1012, 1), (1026, 0), (1039, 1), (1065, 0), (1105, 1), (2000, 0)]
        ok, n, text = b4page.widths(ch, [6, 7, 6, 13, 20])
        self.assertTrue(ok, text)
        self.assertEqual(n, 5)
        self.assertFalse(b4page.widths(ch, [6, 7, 6, 15, 20])[0])           # one width two counts off
        self.assertFalse(b4page.widths(ch, [7, 6, 13, 20])[0])              # one level skipped
        self.assertFalse(b4page.widths(ch, [])[0])                          # no word
        self.assertFalse(b4page.widths(ch, [6, 7, 6, 13, 20, 447, 3])[0])   # more words than levels
        rc, out, d = make(name="out8")
        self.assertEqual(rc, 0, out)
        self.assertRegex(out, r"B4PAGE ok widths: the 119 words predicted for a fast host are the widths of 119 consecutive levels of the "
                              r"line in TA's input records \(units of 2 cycles, within 1\); the shortest level is 12 cycles; the first 8 words "
                              r"the chip delivered are the first 8 of them")

    def red(self, want, **kw):
        rc, out, d = make(**kw)
        self.assertEqual(rc, 1, out)
        self.assertIn("B4PAGE wrong %s:" % want, out)
        self.assertRegex(out.strip().splitlines()[-1], r"wrong=[1-9]\d* verdict=FAIL$")
        return out

    def test_02_a_run_whose_tape_is_not_the_committed_prediction(self):
        d = copy_job("t2")
        p = os.path.join(d, "out", "b4", "runs", "n1", "tape.words")
        w = rd(p).split()
        w[100] = "%04X" % (int(w[100], 16) ^ 1)
        with open(p, "w") as f:
            f.write("\n".join(w) + "\n")
        self.red("committed-n1", job=d)

    def test_03_words_that_are_not_the_committed_words(self):
        d = copy_job("t3")
        p = os.path.join(d, "out", "b4", "runs", "n3", "host.json")
        s = rd(p)
        import json
        h = json.loads(s)
        h["rx_words"][5] ^= 1
        with open(p, "w") as f:
            json.dump(h, f)
        self.red("committed-n3", job=d)

    def test_04_predictions_committed_after_the_chip_runs_are_no_predictions(self):
        out = self.red("order", commit=LATER)
        self.assertIn("B4PAGE wrong job-green:", out)        # and the job was not staged at that commit

    def test_05_a_job_that_is_not_green(self):
        d = copy_job("t5")
        p = os.path.join(d, "console.txt")
        s = rd(p)
        self.assertEqual(len(re.findall(r"^B4RUN SUMMARY ok=21 wrong=0 ", s, re.M)), 1)
        with open(p, "w") as f:
            f.write(s.replace("B4RUN SUMMARY ok=21 wrong=0 ", "B4RUN SUMMARY ok=20 wrong=1 "))
        self.red("job-green", job=d)

    def test_06_a_red_check_that_does_not_fail_is_wrong(self):
        # the run's own tape given as "TA": 'TA itself as the prediction of N1' then equals the run and R4 does not fail
        self.red("red-n1", ta=os.path.join(JOB, "out", "b4", "runs", "n1", "tape.words"))

    def test_07_a_row_that_failed_in_the_job(self):
        d = copy_job("t7")
        p = os.path.join(d, "out", "b4", "rows", "n4.json")
        s = rd(p)
        self.assertIn('"verdict": "PASS"', s)
        with open(p, "w") as f:
            f.write(s.replace('"verdict": "PASS"', '"verdict": "FAIL"'))
        self.red("row-n4", job=d)


if __name__ == "__main__":
    res = unittest.main(exit=False, verbosity=1).result
    n = res.testsRun
    f = len(res.failures) + len(res.errors)
    print("B4PAGETEST SUMMARY tests=%d pass=%d fail=%d" % (n, n - f, f))
    sys.exit(1 if f else 0)
