#!/usr/bin/env python3
"""Tests of d3/pagecheck.py with the rows of the new chip runs (W11-DITTO B4): pagecheck.py RUNDIR PAGE --b4 PAGEDIR.
From the repository root:  python3 -I docs/plans/w11/ditto/d3/test_pagecheck_b4.py
Last line: 'D3PAGEB4TEST SUMMARY tests=N pass=P fail=F'.
The D3 run is the recorded one (d3/raw/w11d3-g1-20261222130002); the B4 rows are made here by b4/b4page.py from the
recorded job, so the expected values are those of the two recorded runs.
Fixtures since checker fix 1 (2026-12-22; no assertion of the seven tests was changed): the first stage's page as
committed in 53f124c19 names its run only in an HTML comment and its numbers are bound to nothing, so by main's ruling
of 2026-12-22 it is no longer a good example. The first-stage page is now the committed page cut back to the first
stage's shape (the section of the new chip runs, the rows R4 to R6 and the sentence about them removed), and the page
with the new rows is the committed page itself."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", "..", "..", ".."))
TOOL = os.path.join(HERE, "pagecheck.py")
RUN = os.path.join(HERE, "raw", "w11d3-g1-20261222130002")
B4 = os.path.join(HERE, "..", "b4")
JOB = os.path.join(B4, "raw", "w11b4-r1-20261222155255")
PRED = "920e388377cbb0f4f9f20dec97e81eeb33a03a15"
TA = os.path.join(ROOT, "docs", "plans", "w7-a5", "r3", "set", "W-04.r19.9O2.3M.p25", "tape.words")
TMP = tempfile.mkdtemp(prefix="d3pageb4-")
with open(os.path.join(ROOT, "docs", "public", "demo-decode-many.md")) as _f:
    NOW = _f.read()


def first_stage(page):
    """the committed page cut back to the first stage's shape"""
    a, b = page.index("## Predicted first, then run on the chip"), page.index("## Run it")
    page = page[:a] + page[b:]
    for row in [x for x in page.splitlines() if x.startswith(("| R4 |", "| R5 |", "| R6 |"))]:
        page = page.replace(row + "\n", "")
    tail = " The\nN rows and R4 to R6 come from the job `w11b4-r1-20261222155255`."
    assert page.count(tail) == 1 and "| N1 |" not in page
    return page.replace(tail, "")


OLD = first_stage(NOW)
PAGEDIR = os.path.join(TMP, "b4page")
MADE = subprocess.run([sys.executable, "-I", os.path.join(B4, "b4page.py"), "make", "--job", JOB, "--pred-commit", PRED, "--ta", TA,
                       "--out", PAGEDIR], capture_output=True, text=True, cwd=ROOT)


def rd(p):
    with open(p) as f:
        return f.read()


def new_page():
    """the page with the B4 rows: the table of the runs before '## Run it', the red rows at the end of the table of
    red checks, the job and the order named. Since checker fix 1 this is the committed page; its rows of the new chip
    runs must be the rows b4page.py makes here from the recorded job"""
    rows = [x for x in rd(os.path.join(PAGEDIR, "page-table.md")).splitlines() if x.startswith("|")]
    assert all(x in NOW.splitlines() for x in rows)
    return NOW


def check(page, b4=None, run=RUN):
    pp = os.path.join(TMP, "page.md")
    with open(pp, "w") as f:
        f.write(page)
    p = subprocess.run([sys.executable, "-I", TOOL, run, pp] + ([] if b4 is None else ["--b4", b4]), capture_output=True, text=True, cwd=ROOT)
    return p.returncode, p.stdout + p.stderr


def pagedir(change):
    d = os.path.join(TMP, "b4page-bad")
    shutil.rmtree(d, ignore_errors=True)
    shutil.copytree(PAGEDIR, d)
    p = os.path.join(d, "summary.txt")
    s = rd(p)
    t = change(s)
    assert t != s
    with open(p, "w") as f:
        f.write(t)
    return d


class PageB4(unittest.TestCase):
    def setUp(self):
        self.assertEqual(MADE.returncode, 0, MADE.stdout + MADE.stderr)
        self.assertIn("## Run it", OLD)

    def red(self, name, page, b4=PAGEDIR):
        self.assertTrue(page != new_page() or b4 != PAGEDIR, "the bad case changes nothing")
        rc, out = check(page, b4)
        self.assertEqual(rc, 1, out)
        self.assertIn("PAGECHECK wrong %s:" % name, out)

    def test_01_the_first_stage_page_alone_is_as_before(self):
        rc, out = check(OLD)
        self.assertEqual(rc, 0, out)
        self.assertRegex(out.strip().splitlines()[-1], r"^PAGECHECK checks=11 ok=11 wrong=0 words=\d+ verdict=PASS$")

    def test_02_the_page_with_the_new_rows(self):
        rc, out = check(new_page(), PAGEDIR)
        self.assertEqual(rc, 0, out)
        self.assertRegex(out.strip().splitlines()[-1], r"^PAGECHECK checks=14 ok=14 wrong=0 words=\d+ verdict=PASS$")
        for name in ("b4-green", "b4-names-run", "b4-order", "tables"):
            self.assertIn("PAGECHECK ok %s:" % name, out)

    def test_03_new_rows_without_their_run_are_rows_of_no_run(self):
        rc, out = check(new_page())
        self.assertEqual(rc, 1, out)
        self.assertIn("PAGECHECK wrong tables:", out)

    def test_04_a_new_row_changed_left_out_or_moved(self):
        pg = new_page()
        self.red("tables", pg.replace("360 of 360 words | 18 of 18 |\n| N4", "361 of 361 words | 18 of 18 |\n| N4"))
        n3 = [x for x in pg.splitlines() if x.startswith("| N3 |")][0]
        self.red("tables", pg.replace(n3 + "\n", ""))
        r5 = [x for x in pg.splitlines() if x.startswith("| R5 |")][0]
        r6 = [x for x in pg.splitlines() if x.startswith("| R6 |")][0]
        self.red("tables", pg.replace(r5 + "\n" + r6 + "\n", r6 + "\n" + r5 + "\n"))
        self.red("tables", pg.replace("; 0 of 18 host words equal | red, as required |", "; 1 of 18 host words equal | red, as required |"))
        # a row of the first stage changed is still caught
        self.red("tables", pg.replace("| P2 | sample point 0x0404: 1 of 68", "| P2 | sample point 0x0404: 2 of 68"))

    def test_05_the_job_and_the_order_are_named(self):
        pg = new_page()
        self.red("b4-names-run", pg.replace("w11b4-r1-20261222155255", "a-job"))
        self.red("b4-order", pg.replace("`920e38837`", "an earlier commit"))
        self.red("b4-order", pg.replace("15:52:44", "15:52:45"))
        self.red("b4-order", pg.replace("17:01:45", "15:01:45"))

    def test_06_a_page_directory_that_is_not_green_or_not_in_order(self):
        pg = new_page()
        self.red("b4-green", pg, pagedir(lambda s: s.replace("wrong=0 verdict=PASS", "wrong=1 verdict=FAIL")))
        self.red("b4-green", pg, pagedir(lambda s: s.replace("red=3 red_ok=3", "red=3 red_ok=2")))
        late = pagedir(lambda s: s.replace("prediction_time=2026-12-22T15:52:44Z", "prediction_time=2026-12-22T17:52:44Z"))
        self.red("b4-order", pg.replace("15:52:44", "17:52:44"), late)
        self.red("b4-green", pg, os.path.join(TMP, "no-such-dir"))

    def test_07_the_bound_of_the_page_is_1000_visible_words(self):
        """main, 2026-12-22 (W11-B4-Q1): the limit of docs/public/demo-decode-many.md is 1,000 visible words (it was
        'under 900', main's own style bound for the first stage's page). The page as it is must pass; padded to
        exactly 1,000 visible words it passes; with 1,001 it fails on the length and on nothing else"""
        import re
        page = rd(os.path.join(ROOT, "docs", "public", "demo-decode-many.md"))
        n = len(re.sub(r"<!--.*?-->", "", page, flags=re.S).split())
        self.assertGreater(n, 900, "this test needs the page with the rows of the new chip runs")
        self.assertLessEqual(n, 1000)
        rc, out = check(page, os.path.join(B4, "page"))
        self.assertEqual(rc, 0, out)
        self.assertIn("words=%d verdict=PASS" % n, out)
        rc, out = check(page + "\n" + "word " * (1000 - n) + "\n", os.path.join(B4, "page"))
        self.assertEqual(rc, 0, out)
        self.assertIn("words=1000 verdict=PASS", out)
        rc, out = check(page + "\n" + "word " * (1001 - n) + "\n", os.path.join(B4, "page"))
        self.assertEqual(rc, 1, out)
        self.assertIn("PAGECHECK wrong length:", out)
        self.assertIn("wrong=1 words=1001 verdict=FAIL", out)


if __name__ == "__main__":
    res = unittest.main(exit=False, verbosity=1).result
    n = res.testsRun
    f = len(res.failures) + len(res.errors)
    print("D3PAGEB4TEST SUMMARY tests=%d pass=%d fail=%d" % (n, n - f, f))
    sys.exit(1 if f else 0)
