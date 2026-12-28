#!/usr/bin/env python3
"""Tests of d3/pagecheck.py, checker fix 1 (W11-DITTO): the committed page docs/public/demo-decode-many.md with the
recorded run d3/raw/w11d3-g1-20261222130002 and the committed b4/page; every bad case is a copy with one change (an
edit that does not apply fails the test). The cases follow the independent tester's findings F2, F4, F6 and R2
(docs/plans/w11/blind-demo/STATUS.txt). From the repository root:
  python3 -I docs/plans/w11/ditto/d3/test_pagecheck_fix1.py
Last line: 'D3PAGEFIX1TEST SUMMARY tests=N pass=P fail=F'."""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", "..", "..", ".."))
TOOL = os.path.join(HERE, "pagecheck.py")
RUNNAME = "w11d3-g1-20261222130002"
RUN = os.path.join(HERE, "raw", RUNNAME)
B4 = os.path.join(HERE, "..", "b4", "page")
PAGE = os.path.join(ROOT, "docs", "public", "demo-decode-many.md")
TMP = tempfile.mkdtemp(prefix="d3fix1-")


def rd(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


def check(page_text, run=RUN, b4=B4):
    pp = os.path.join(TMP, "page.md")
    with open(pp, "w", encoding="utf-8") as f:
        f.write(page_text)
    p = subprocess.run([sys.executable, "-I", TOOL, run, pp, "--b4", b4], capture_output=True, text=True, cwd=ROOT)
    return p.returncode, p.stdout + p.stderr


def edit(old, new, count=1):
    t = rd(PAGE)
    assert t.count(old) == count, "the edit does not apply: %r occurs %d times" % (old, t.count(old))
    return t.replace(old, new)


def copy_run(name, change):
    d = os.path.join(TMP, name, RUNNAME)
    shutil.rmtree(os.path.dirname(d), ignore_errors=True)
    shutil.copytree(RUN, d)
    p = os.path.join(d, "console.txt")
    s = rd(p)
    t = change(s)
    assert t != s
    with open(p, "w") as f:
        f.write(t)
    return d


def copy_b4(name, change):
    d = os.path.join(TMP, name)
    shutil.rmtree(d, ignore_errors=True)
    shutil.copytree(B4, d)
    p = os.path.join(d, "summary.txt")
    s = rd(p)
    t = change(s)
    assert t != s
    with open(p, "w") as f:
        f.write(t)
    return d


class Fix1(unittest.TestCase):
    def red(self, name, page_text, **kw):
        rc, out = check(page_text, **kw)
        self.assertEqual(rc, 1, out)
        self.assertIn("PAGECHECK wrong %s:" % name, out)
        return out

    def green(self, page_text, **kw):
        rc, out = check(page_text, **kw)
        self.assertEqual(rc, 0, out)
        self.assertRegex(out.strip().splitlines()[-1], r"^PAGECHECK checks=14 ok=14 wrong=0 words=\d+ verdict=PASS$")
        return out

    def test_01_the_committed_page(self):
        out = self.green(rd(PAGE))
        m = re.search(r"(?m)^PAGECHECK ok counts: (\d+) of (\d+) numbers", out)
        self.assertTrue(m and m.group(1) == m.group(2) and int(m.group(1)) >= 25, out)

    def test_02_prose_numbers_outside_the_old_named_checks(self):
        """F2 (D3P-41, D3P-42)"""
        out = self.red("counts", edit("sends 18 frames", "sends 19 frames"))
        self.assertIn("19 IS NOT", out)
        self.red("counts", edit("bounded depths of 192 and 106 cycles", "bounded depths of 193 and 106 cycles"))
        self.red("counts", edit("in 372 RTL and 311 gate-level runs", "in 372 RTL and 312 gate-level runs"))
        self.red("counts", edit("firmware at 40 MHz", "firmware at 50 MHz"))
        self.red("counts", edit("Its 8-word FIFO", "Its 16-word FIFO"))
        self.red("counts", edit("(once, about 20 minutes)", "(once, about 5 minutes)"))

    def test_03_a_number_bound_to_nothing(self):
        out = self.red("counts", edit("## Run it", "The tool ran 7 times.\n\n## Run it"))
        self.assertIn("7 is bound to nothing", out)
        self.red("counts", edit("the same 121 input records", "121 input records again"))
        # a number inside an HTML comment: green in fix 1, red since fix 2 by main's ruling (a comment holds no digit)
        self.red("tables", edit("removed on assembly.", "removed on assembly. 4242."))

    def test_04_a_number_is_the_same_with_or_without_thousands_separators(self):
        """R2 (D3P-06)"""
        self.green(edit("34,259 clock cycles", "34259 clock cycles"))
        self.red("counts", edit("34,259 clock cycles", "34,258 clock cycles"))

    def test_05_green_is_the_summary_of_the_full_step_list(self):
        """F4: the summary of a run without the demo and reader steps (as the committed w11d3-red1 has it)"""
        line = [x for x in rd(os.path.join(RUN, "console.txt")).splitlines() if x.startswith("D3RUN SUMMARY ")]
        self.assertEqual(len(line), 1)
        self.assertIn("steps=id,build,r1,offline,red,green,demo,reader ", line[0])
        d = copy_run("t5", lambda s: s.replace("ok=12 wrong=0 steps=id,build,r1,offline,red,green,demo,reader ", "ok=12 wrong=0 steps=id,build,r1,offline,red "))
        self.red("run-green", rd(PAGE), run=d)
        d = copy_run("t5b", lambda s: s.replace("D3CHECK ok reader:", "D3CHECK wrong reader:"))
        self.red("run-green", rd(PAGE), run=d)
        d = copy_run("t5c", lambda s: "\n".join(x for x in s.split("\n") if not x.startswith("D3CHECK ok demo:")))
        self.red("run-green", rd(PAGE), run=d)
        red1 = os.path.join(HERE, "raw", "w11d3-red1-20261222124619")
        out = self.red("run-green", rd(PAGE).replace(RUNNAME, "w11d3-red1-20261222124619"), run=red1)
        self.assertIn("PAGECHECK ok names-run:", out)

    def test_06_placeholders(self):
        """F6, main's list"""
        for p in ("TBD", "todo", "FIXME", "XXX", "??", "{{seconds}}", "[main FILLS this]", "PLACEHOLDER"):
            self.red("no-placeholder", edit("## Run it", "It is %s.\n\n## Run it" % p))
        self.red("no-placeholder", edit("removed on assembly.", "removed on assembly. tbd."))

    def test_07_the_runs_are_named_in_the_visible_text(self):
        t = rd(PAGE)
        vis = re.sub(r"<!--.*?-->", "", t, flags=re.S)
        self.assertIn(RUNNAME, vis)
        self.assertIn("w11b4-r1-20261222155255", vis)
        self.red("names-run", edit("`%s`" % RUNNAME, "`w11d3-g0-20261222120000`"))
        self.red("names-run", edit("removed on assembly.", "removed on assembly. Run: d3/raw/w11d3-red1-20261222124619/ (console.txt)."))
        self.red("b4-names-run", edit("`w11b4-r1-20261222155255`", "`w11b4-p1-20261222153622`"))

    def test_08_commit_by_nine_digits_or_more_and_the_time_in_either_form(self):
        self.green(edit("`920e38837`", "`920e388377cb`"))
        self.red("b4-order", edit("`920e38837`", "`920e388370cb`"))
        self.green(edit("15:52:44 UTC", "2026-12-22T15:52:44Z UTC"))
        self.red("b4-order", edit("15:52:44 UTC", "15:52:45 UTC"))

    def test_09_the_rows_of_the_new_chip_runs_come_from_a_full_list_of_checks(self):
        """rule 5: b4-green took the summary line of b4page.py without asking which checks it counts"""
        self.red("b4-green", rd(PAGE), b4=copy_b4("t9", lambda s: "\n".join(x for x in s.split("\n") if not x.startswith("B4PAGE ok row-n4:"))))
        self.red("b4-green", rd(PAGE), b4=copy_b4("t9b", lambda s: s.replace("B4PAGE ok widths:", "B4PAGE wrong widths:")))

    def test_10_a_claim_wrong_above_a_passing_summary_line(self):
        """the tester's D3P-32 as first built: an inconsistent claims.txt"""
        d = os.path.join(TMP, "t10", RUNNAME)
        shutil.rmtree(os.path.dirname(d), ignore_errors=True)
        shutil.copytree(RUN, d)
        p = os.path.join(d, "out", "d3", "demo", "claims.txt")
        s = rd(p)
        self.assertEqual(s.count("D3CLAIM ok p1.words:"), 1)
        with open(p, "w") as f:
            f.write(s.replace("D3CLAIM ok p1.words:", "D3CLAIM wrong p1.words:"))
        self.red("demo-pass", rd(PAGE), run=d)


if __name__ == "__main__":
    res = unittest.main(exit=False, verbosity=1).result
    n = res.testsRun
    f = len(res.failures) + len(res.errors)
    print("D3PAGEFIX1TEST SUMMARY tests=%d pass=%d fail=%d" % (n, n - f, f))
    sys.exit(1 if f else 0)
