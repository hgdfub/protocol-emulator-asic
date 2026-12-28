#!/usr/bin/env python3
"""Tests of b7/pagecheck.py, checker fix 1 (W11-DITTO): the committed page docs/public/demo-shadow-defect.md with the
recorded repeat b7/raw/w11b7s2-a3-20261222172435 and the first job b7/raw/w11b7s2-a1-20261222170351; every bad case is
a copy of the page with one change (an edit that does not apply fails the test). The cases follow the independent
tester's findings F2 and F6 (docs/plans/w11/blind-demo/STATUS.txt). From the repository root:
  python3 -I docs/plans/w11/ditto/b7/test_pagecheck_fix1.py
Last line: 'B7PAGEFIX1TEST SUMMARY tests=N pass=P fail=F'."""
import os
import re
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", "..", "..", ".."))
TOOL = os.path.join(HERE, "pagecheck.py")
A1, A3 = "w11b7s2-a1-20261222170351", "w11b7s2-a3-20261222172435"
RUN, FIRST = os.path.join(HERE, "raw", A3), os.path.join(HERE, "raw", A1)
PAGE = os.path.join(ROOT, "docs", "public", "demo-shadow-defect.md")
TMP = tempfile.mkdtemp(prefix="b7fix1-")


def rd(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


def check(page_text):
    pp = os.path.join(TMP, "page.md")
    with open(pp, "w", encoding="utf-8") as f:
        f.write(page_text)
    p = subprocess.run([sys.executable, "-I", TOOL, RUN, pp, "--first", FIRST], capture_output=True, text=True, cwd=ROOT)
    return p.returncode, p.stdout + p.stderr


def edit(old, new, count=1):
    t = rd(PAGE)
    assert t.count(old) == count, "the edit does not apply: %r occurs %d times" % (old, t.count(old))
    return t.replace(old, new)


class Fix1(unittest.TestCase):
    def red(self, name, page_text):
        rc, out = check(page_text)
        self.assertEqual(rc, 1, out)
        self.assertIn("B7PAGE wrong %s:" % name, out)
        return out

    def green(self, page_text):
        rc, out = check(page_text)
        self.assertEqual(rc, 0, out)
        self.assertRegex(out.strip().splitlines()[-1], r"^B7PAGE checks=\d+ ok=\d+ wrong=0 words=\d+ verdict=PASS$")
        return out

    def test_01_the_committed_page(self):
        out = self.green(rd(PAGE))
        m = re.search(r"(?m)^B7PAGE ok numbers: (\d+) of (\d+) numbers", out)
        self.assertTrue(m and m.group(1) == m.group(2) and int(m.group(1)) >= 20, out)

    def test_02_prose_numbers_outside_the_old_named_checks(self):
        """F2 (B7P-16, B7P-17)"""
        out = self.red("numbers", edit("LATE on SCL in cycle 21383", "LATE on SCL in cycle 21384"))
        self.assertIn("21384 IS NOT", out)
        self.red("numbers", edit("down 27 fields", "down 28 fields"))
        self.red("numbers", edit("asked for 400 kHz, it clocks SCL at 200 kHz", "asked for 400 kHz, it clocks SCL at 100 kHz"))
        self.red("numbers", edit("38 cycles after SCL first rises", "39 cycles after SCL first rises"))
        self.red("numbers", edit("counter reached 16 in all three", "counter reached 15 in all three"))
        self.red("numbers", edit("lies 4 cycles earlier", "lies 5 cycles earlier"))
        self.red("numbers", edit("at 0x1C, the firmware's", "at 0x1D, the firmware's"))
        self.red("numbers", edit("40 MHz, early window 20 cycles, late window 1.", "40 MHz, early window 20 cycles, late window 2."))

    def test_03_a_number_bound_to_nothing(self):
        out = self.red("numbers", edit("## Limits", "It was tried 7 times.\n\n## Limits"))
        self.assertIn("7 is bound to nothing", out)
        # a number inside an HTML comment: green in fix 1, red since fix 2 by main's ruling (a comment holds no digit)
        self.red("lines", edit("removed on assembly.", "removed on assembly. 4242."))

    def test_04_placeholders(self):
        """F6, main's list"""
        for p in ("TBD", "todo", "FIXME", "XXX", "??", "{{seconds}}", "[main FILLS this]", "PLACEHOLDER"):
            self.red("no-placeholder", edit("## Limits", "It is %s.\n\n## Limits" % p))
        self.red("no-placeholder", edit("removed on assembly.", "removed on assembly. todo."))

    def test_05_both_runs_are_named_in_the_visible_text(self):
        vis = re.sub(r"<!--.*?-->", "", rd(PAGE), flags=re.S)
        self.assertIn(A1, vis)
        self.assertIn(A3, vis)
        self.red("names-run", edit("`%s`" % A3, "`w11b7s2-a2-20261222171303`"))
        self.red("names-run", edit("removed on assembly.", "removed on assembly. Run: b7/raw/w11b7s2-a2-20261222171303/ (the repeat)."))
        self.red("order", edit("`%s`" % A1, "`w11b7s2-a0-20261222160000`"))

    def test_06_commit_by_nine_digits_or_more_and_the_time_in_either_form(self):
        self.green(edit("`c35bc901a`", "`c35bc901a8a3`"))
        self.red("order", edit("`c35bc901a`", "`c35bc901a8a4`"))
        self.green(edit("15:38:11 UTC", "2026-12-22T15:38:11+00:00 UTC"))
        self.red("order", edit("2026-12-22 15:10:26 UTC", "2026-12-21 15:10:26 UTC"))


if __name__ == "__main__":
    res = unittest.main(exit=False, verbosity=1).result
    n = res.testsRun
    f = len(res.failures) + len(res.errors)
    print("B7PAGEFIX1TEST SUMMARY tests=%d pass=%d fail=%d" % (n, n - f, f))
    sys.exit(1 if f else 0)
