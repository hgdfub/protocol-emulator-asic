#!/usr/bin/env python3
"""Tests of pagecheck.py (W11-DITTO B7): the public page against the recorded run it names.
From the repository root:  python3 -I docs/plans/w11/ditto/b7/test_pagecheck.py
Last line: 'B7PAGETEST SUMMARY tests=N pass=P fail=F'. A run directory and a page are constructed here.
Fixtures since checker fix 1 (2026-12-22; no assertion was changed): the constructed page names its run in visible
text (it did so in an HTML comment only), the constructed console ends on the full step list (it said steps=id,tools),
and the page is checked with the binding file BIND written here for its wording (--bind).
Fixtures since checker fix 2 (2026-12-22; no assertion was changed): the checker makes the table again from the run's
own row files, the rows again from the run's observations, and counts the console's 'B7CHECK ok' lines against ok=N,
so the constructed run holds the six row files and the six observation files of the recorded run
raw/w11b7s2-a3-20261222172435, TABLE is that run's page-table.md (it was three rows of it)
and the page holds its rows; the constructed console has as many 'B7CHECK ok' lines as its summary says.
Fixtures since "after B9", A2 (2026-12-23; no assertion was changed): run-green asks the console for the build line of
the recorded program image, so the constructed console holds the 'B7BUILD words=' line of the recorded run
(receipt_image=equal); it is no 'B7CHECK' line, the counts stand."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.join(HERE, "pagecheck.py")

CONSOLE = """# W11-DITTO B7 stage 2 build-machine run w11b7s2-x-20261222170000, start 2026-12-22T17:00:00Z (date -u), limit 1800 s, memory 1g, prio 2
# order, from the repository: recording commit c35bc901a8a3483155861e662af69ed370ed7857 (2026-12-22T15:10:26+00:00) is an ancestor of the expectation commit
#   8b12a7be350427a82cca25809b6cb72757984c70 (2026-12-22T15:38:11+00:00), which is an ancestor of the staged commit 0123456789abcdef0123456789abcdef01234567 (2026-12-22T16:50:00+00:00);
#   EXPECT.txt and the two passive tapes at the staged commit are the files of those commits (same blobs).
=== B7S2 start 2026-12-22T17:05:00Z commit 0123456789abcdef0123456789abcdef01234567 run w11b7s2-x-20261222170000
B7BUILD words=65 drive_words=64 wrap=0x01,0x33 added_lines=1 removed_lines=0 listing=OK cfg_in_receipt=yes receipt_image=equal hex_sha256=d23fd287a239021c459815a3781e6022b2f0c4f9c406fcd233a3f537c388bab9 cfg=VPIN_OD:0x12=0x0003,VPIN_IN:0x11=0x0087,SHIFT_CTL:0x00=0x0390
=== B7S2 STEP offline 2026-12-22T17:06:07Z SHADOW RUNS BEGIN: no shadow run on these sessions was made before this line, on any of the three
B7CHECK ok table: B7TABLE runs=6 pass=6 fail=0 fields_equal=60 fields_different=0 fields_not_observed=21
""" + "".join("B7CHECK ok other-%02d: a check of the job\n" % i for i in range(1, 57)) + """B7COST reader wall_s=141
B7S2 SUMMARY ok=57 wrong=0 steps=id,tools,tests,build,session,dry,offline,model,chip,red,table,reader commit=0123456789abcdef0123456789abcdef01234567 end=2026-12-22T17:11:00Z
"""
BIND = """name w11 b7
phrase Recorded run: docs/plans/w11/ditto/b7/raw/{run.name}/
phrase Recorded runs: docs/plans/w11/ditto/b7/raw/{first.name}/ (first) and raw/{run.name}/
phrase The tapes were committed in `{rec.commit}` ({rec.at} UTC)
phrase the expectation in `{exp.commit}` ({exp.at} UTC)
phrase shadow run started at {first.at} UTC
phrase in a job from commit `{first.staged}`
phrase the table is from the repeat at `{run.staged}`
"""
RECORDED = os.path.join(HERE, "raw", "w11b7s2-a3-20261222172435", "out", "b7s2")
with open(os.path.join(RECORDED, "page-table.md")) as _f:
    TABLE = _f.read()
ROWS = "\n".join(x for x in TABLE.split("\n") if x.startswith("|"))
READER = """run-b7: running in /tmp/b7-abc/src (build, then six runs; a few minutes)
B7 SUMMARY runs=6 pass=6 fail=0 checks_ok=44 checks_wrong=0 seconds=139 verdict=PASS
"""
PAGE = """Recorded run: docs/plans/w11/ditto/b7/raw/w11b7s2-x-20261222170000/
# Demonstration

The tapes were committed in `c35bc901a` (15:10:26 UTC), the expectation in `8b12a7be3` (15:38:11 UTC), and the first
shadow run started at 17:06:07 UTC in a job from commit `012345678`.

""" + ROWS + """

Read from the shadow's own report or from the core's state (the rows above; the predicting PC and its cycle are
one observation): 15 of the 27 fields; 44 comparisons in the six runs, 44 equal, 0 different.

Restated from the passive tape or the program listing, which the writer of the expectation also had: 7 fields;
21 comparisons, 21 equal, 0 different. They show that both sides read the tape and the program alike; they are not
observations of the shadow.

Not observable: 5 fields in no way of running, and 1 comparison more in one way of running (a dash above).

It ends with `B7 SUMMARY runs=6 pass=6 fail=0 checks_ok=44 checks_wrong=0 seconds=139 verdict=PASS`.
"""


def make(console=CONSOLE, table=TABLE, reader=READER, page=PAGE):
    d = tempfile.mkdtemp(prefix="b7page-")
    run = os.path.join(d, "w11b7s2-x-20261222170000")
    os.makedirs(os.path.join(run, "out", "b7s2"))
    shutil.copytree(os.path.join(RECORDED, "rows"), os.path.join(run, "out", "b7s2", "rows"))
    shutil.copytree(os.path.join(RECORDED, "obs"), os.path.join(run, "out", "b7s2", "obs"))
    for name, text in (("console.txt", console), ("out/b7s2/page-table.md", table), ("out/b7s2/reader-console.txt", reader)):
        with open(os.path.join(run, name), "w") as f:
            f.write(text)
    pg = os.path.join(d, "page.md")
    with open(pg, "w") as f:
        f.write(page)
    with open(os.path.join(d, "bind.txt"), "w") as f:
        f.write(BIND)
    return run, pg


def check(**kw):
    run, pg = make(**kw)
    p = subprocess.run([sys.executable, "-I", TOOL, run, pg, "--bind", os.path.join(os.path.dirname(pg), "bind.txt")], capture_output=True, text=True)
    return p.returncode, p.stdout + p.stderr


class Page(unittest.TestCase):
    def test_01_good(self):
        rc, out = check()
        self.assertEqual(rc, 0, out)
        self.assertRegex(out.strip().splitlines()[-1], r"^B7PAGE checks=\d+ ok=\d+ wrong=0 words=\d+ verdict=PASS$")

    def red(self, name, **kw):
        rc, out = check(**kw)
        self.assertEqual(rc, 1, out)
        self.assertIn("B7PAGE wrong %s:" % name, out)

    def test_02_a_table_cell_changed(self):
        self.red("table", page=PAGE.replace("| defect: cycle | 21383 | 21383 | 21383 | 21383 |", "| defect: cycle | 21383 | 21383 | 21383 | 21384 |"))

    def test_03_a_table_row_left_out(self):
        self.red("table", page=PAGE.replace("| control: latch | none | none | none | none |\n", ""))

    def test_04_a_row_that_is_not_in_the_run(self):
        self.red("table", page=PAGE.replace("| control: latch |", "| control: divergence_count | 0 | 0 | 0 | 0 |\n| control: latch |"))

    def test_05_the_run_differs_and_the_page_does_not_say_so(self):
        t = TABLE.replace("| 21383 | 21383 | 21383 | 21383 |", "| 21383 | 21383 | 21383 | **21390** |").replace("0 different", "1 different")
        self.red("table", table=t)
        self.red("counts", table=t)

    def test_13_the_three_counting_lines(self):
        """the page gives the count of fields in three groups as the run wrote them (main, 2026-12-22)"""
        self.red("counts", page=PAGE.replace("44 comparisons in the six runs, 44 equal", "65 comparisons in the six runs, 65 equal"))
        self.red("counts", page=PAGE.replace("Restated from the passive tape", "Confirmed against the passive tape"))
        self.red("counts", page=PAGE.replace("they are not\nobservations of the shadow.", ""))
        self.red("counts", page=PAGE.replace("Not observable: 5 fields", "Not observable: 4 fields"))
        self.red("counts", table=TABLE.replace("21 comparisons, 21 equal, 0 different", "21 comparisons, 20 equal, 1 different"),
                 page=PAGE.replace("21 comparisons, 21 equal, 0 different", "21 comparisons, 20 equal, 1 different"))
        self.red("counts", table=TABLE.replace("Read from the shadow's own report", "All fields, read from the shadow's own report"))

    def test_06_run_not_green(self):
        self.red("run-green", console=CONSOLE.replace("ok=57 wrong=0", "ok=56 wrong=1"))

    def test_07_run_not_named(self):
        self.red("names-run", page=PAGE.replace("w11b7s2-x-20261222170000", "another-run"))

    def test_08_order(self):
        self.red("order", page=PAGE.replace("15:38:11", "15:38:12"))
        self.red("order", page=PAGE.replace("17:06:07", "15:00:00"))
        self.red("order", page=PAGE.replace("`8b12a7be3`", "`8b12a7be4`"))
        self.red("order", page=PAGE.replace("`012345678`", "the job"))
        # a first shadow run that is not after the expectation commit is not an order
        self.red("order", console=CONSOLE.replace("2026-12-22T17:06:07Z SHADOW RUNS BEGIN", "2026-12-22T15:30:00Z SHADOW RUNS BEGIN"),
                 page=PAGE.replace("17:06:07", "15:30:00"))

    def test_09_summary_line(self):
        self.red("summary-line", page=PAGE.replace("seconds=139", "seconds=100"))
        self.red("summary-line", reader=READER.replace("verdict=PASS", "verdict=FAIL").replace("pass=6 fail=0", "pass=5 fail=1"))

    def test_10_placeholder_and_length(self):
        self.red("no-placeholder", page=PAGE + "\n[PLACEHOLDER: x]\n")
        self.red("length", page=PAGE + "\n" + "word " * 900 + "\n")
        rc, out = check(page=PAGE + "\n<!-- " + "word " * 900 + " -->\n")          # comments are not visible text
        self.assertEqual(rc, 0, out)

    # the table's run is a repeat: the first shadow runs were made by an earlier job (--first FIRSTDIR)
    def first_case(self, console2=None, page=None, first_console=None):
        c2 = (CONSOLE.replace("w11b7s2-x-20261222170000", "w11b7s2-y-20261222180000")
              .replace("0123456789abcdef0123456789abcdef01234567", "89abcdef0123456789abcdef0123456789abcdef")
              .replace("2026-12-22T17:06:07Z SHADOW RUNS BEGIN: no shadow run on these sessions was made before this line, on any of the three",
                       "2026-12-22T18:04:00Z SHADOW RUNS: a repeat; the first shadow runs on these sessions were made by job w11b7s2-x-20261222170000")
              if console2 is None else console2)
        pg = (PAGE.replace("Recorded run: docs/plans/w11/ditto/b7/raw/w11b7s2-x-20261222170000/",
                           "Recorded runs: docs/plans/w11/ditto/b7/raw/w11b7s2-x-20261222170000/ (first) and raw/w11b7s2-y-20261222180000/")
              .replace("in a job from commit `012345678`.", "in a job from commit `012345678`; the table is from the repeat at `89abcdef0`.")
              if page is None else page)
        d = tempfile.mkdtemp(prefix="b7page-")
        first = os.path.join(d, "w11b7s2-x-20261222170000")
        run = os.path.join(d, "w11b7s2-y-20261222180000")
        for r, c in ((first, CONSOLE.replace("ok=57 wrong=0", "ok=51 wrong=6") if first_console is None else first_console), (run, c2)):
            os.makedirs(os.path.join(r, "out", "b7s2"))
            with open(os.path.join(r, "console.txt"), "w") as f:
                f.write(c)
        shutil.copytree(os.path.join(RECORDED, "rows"), os.path.join(run, "out", "b7s2", "rows"))
        shutil.copytree(os.path.join(RECORDED, "obs"), os.path.join(run, "out", "b7s2", "obs"))
        for name, text in (("out/b7s2/page-table.md", TABLE), ("out/b7s2/reader-console.txt", READER)):
            with open(os.path.join(run, name), "w") as f:
                f.write(text)
        pp = os.path.join(d, "page.md")
        with open(pp, "w") as f:
            f.write(pg)
        with open(os.path.join(d, "bind.txt"), "w") as f:
            f.write(BIND)
        p = subprocess.run([sys.executable, "-I", TOOL, run, pp, "--first", first, "--bind", os.path.join(d, "bind.txt")], capture_output=True, text=True)
        return p.returncode, p.stdout + p.stderr, c2, pg

    def test_11_the_first_shadow_run_was_an_earlier_job(self):
        rc, out, c2, pg = self.first_case()
        self.assertEqual(rc, 0, out)
        self.assertIn("first shadow run 2026-12-22T17:06:07Z", out)
        # the page gives the repeat's time as the time of the first shadow run
        rc, out, _, _ = self.first_case(page=pg.replace("17:06:07", "18:04:00"))
        self.assertEqual(rc, 1, out)
        self.assertIn("B7PAGE wrong order:", out)
        # the page does not name the first job, or not its commit
        rc, out, _, _ = self.first_case(page=pg.replace("raw/w11b7s2-x-20261222170000/ (first) and ", ""))
        self.assertEqual(rc, 1, out)
        self.assertIn("B7PAGE wrong order:", out)
        rc, out, _, _ = self.first_case(page=pg.replace("`012345678`", "an earlier commit"))
        self.assertEqual(rc, 1, out)
        self.assertIn("B7PAGE wrong order:", out)
        # the repeat's console does not say whose repeat it is, or claims to be the first itself
        rc, out, _, _ = self.first_case(console2=c2.replace("made by job w11b7s2-x-20261222170000", "made by job w11b7s2-z-20261222160000"))
        self.assertEqual(rc, 1, out)
        self.assertIn("B7PAGE wrong order:", out)
        rc, out, _, _ = self.first_case(console2=c2.replace("SHADOW RUNS: a repeat;", "SHADOW RUNS BEGIN: no shadow run on these sessions was made before this line;"))
        self.assertEqual(rc, 1, out)
        self.assertIn("B7PAGE wrong order:", out)
        # the job given as the first does not claim to be the first
        rc, out, _, _ = self.first_case(first_console=CONSOLE.replace("SHADOW RUNS BEGIN: no shadow run on these sessions was made before this line", "SHADOW RUNS: a repeat; x"))
        self.assertEqual(rc, 1, out)
        self.assertIn("B7PAGE wrong order:", out)

    def test_12_a_repeat_without_its_first_run_is_no_order(self):
        c2 = CONSOLE.replace("SHADOW RUNS BEGIN: no shadow run on these sessions was made before this line, on any of the three",
                             "SHADOW RUNS: a repeat; the first shadow runs on these sessions were made by job w11b7s2-a-1")
        self.red("order", console=c2)


if __name__ == "__main__":
    res = unittest.main(exit=False, verbosity=1).result
    n = res.testsRun
    f = len(res.failures) + len(res.errors)
    print("B7PAGETEST SUMMARY tests=%d pass=%d fail=%d" % (n, n - f, f))
    sys.exit(1 if f else 0)
