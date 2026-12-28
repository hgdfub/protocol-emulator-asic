#!/usr/bin/env python3
"""Tests of b4/b4page.py, checker fix 1 (W11-DITTO), after the independent tester's findings F3, F4, R3 and its note
on --ta (docs/plans/w11/blind-demo/STATUS.txt). The good case is the recorded job raw/w11b4-r1-20261222155255 with the
prediction commit 920e38837; the bad cases are copies of the job directory with one thing changed. git is used to read
the committed predictions. From the repository root:  python3 -I docs/plans/w11/ditto/b4/test_b4page_fix1.py
Last line: 'B4PAGEFIX1TEST SUMMARY tests=N pass=P fail=F'."""
import os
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
TA = os.path.join(ROOT, "docs", "plans", "w7-a5", "r3", "set", "W-04.r19.9O2.3M.p25", "tape.words")
TB = os.path.join(ROOT, "docs", "plans", "w9", "q28r", "r3set", "W-04.r19.9O2.3M.p25", "tape.words")
TMP = tempfile.mkdtemp(prefix="b4fix1-")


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


def console(d, change):
    p = os.path.join(d, "console.txt")
    s = rd(p)
    t = change(s)
    assert t != s, "the change does not apply"
    with open(p, "w") as f:
        f.write(t)


class Fix1(unittest.TestCase):
    def red(self, want, **kw):
        rc, out, d = make(**kw)
        self.assertEqual(rc, 1, out)
        self.assertIn("B4PAGE wrong %s:" % want, out)
        self.assertRegex(out.strip().splitlines()[-1], r"wrong=[1-9]\d* verdict=FAIL$")
        return out

    def test_01_the_recorded_job_and_the_committed_page_directory(self):
        rc, out, d = make()
        self.assertEqual(rc, 0, out)
        for name in ("job-green", "ta", "order", "row-n1", "row-n4", "row-n3"):
            self.assertIn("B4PAGE ok %s:" % name, out)
        # the committed page directory is what the checker writes from the recorded job
        for f in ("page-table.md", "summary.txt", "red-n1.txt", "red-n4.txt", "red-n3.txt"):
            self.assertEqual(rd(os.path.join(d, f)), rd(os.path.join(HERE, "page", f)), f)

    def test_02_a_row_file_says_which_run_it_is(self):
        """F3 (B4P-16): rows/n4.json replaced by a copy of rows/n1.json"""
        d = copy_job("t2")
        shutil.copyfile(os.path.join(d, "out", "b4", "rows", "n1.json"), os.path.join(d, "out", "b4", "rows", "n4.json"))
        out = self.red("row-n4", job=d)
        self.assertIn("B4PAGE ok row-n1:", out)

    def test_03_green_is_the_summary_of_the_full_step_list(self):
        """F4 (B4P-24): the summary line of a job without the chip runs, over the old rows/ and runs/"""
        d = copy_job("t3")
        console(d, lambda s: s.replace("B4RUN SUMMARY ok=21 wrong=0 steps=id,tools,tests,asm,plan,rtl ", "B4RUN SUMMARY ok=11 wrong=0 steps=id,tools,tests,asm,plan "))
        self.red("job-green", job=d)
        # the full list in the summary line, but the lines of the chip runs' own checks are not in the console
        d = copy_job("t3b")
        console(d, lambda s: "\n".join(x for x in s.split("\n") if not x.startswith("B4CHECK ok rtl-n3:")))
        self.red("job-green", job=d)
        d = copy_job("t3c")
        console(d, lambda s: s.replace("B4CHECK ok input-n4:", "B4CHECK wrong input-n4:"))
        self.red("job-green", job=d)

    def test_04_a_short_commit_id_is_refused_with_a_line_that_says_so(self):
        """R3 (B4P-02)"""
        rc, out, d = make(commit=PRED[:9])
        self.assertEqual(rc, 2, out)
        self.assertRegex(out, r'B4PAGE REFUSED why="--pred-commit .*40 hex digits.*920e38837')
        self.assertNotIn("B4PAGE wrong", out)
        self.assertFalse(os.path.exists(os.path.join(d, "summary.txt")))

    def test_05_the_recording_given_is_the_one_the_job_ran_on(self):
        """the tester's note (B4P-19): TB has the same input records as TA and was accepted as --ta"""
        self.red("ta", ta=TB)


if __name__ == "__main__":
    res = unittest.main(exit=False, verbosity=1).result
    n = res.testsRun
    f = len(res.failures) + len(res.errors)
    print("B4PAGEFIX1TEST SUMMARY tests=%d pass=%d fail=%d" % (n, n - f, f))
    sys.exit(1 if f else 0)
