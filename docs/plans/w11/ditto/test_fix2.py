#!/usr/bin/env python3
"""Tests of checker fix 2 (W11-DITTO, 2026-12-22): the two classes of findings of the second blind round.

  A  the text of a page that no check owns: every line of the page file is of one class (fenced line, comment line,
     table row, heading, prose) and every class is owned; comments hold no row, no fence and no digit; digits of any
     script are digits
  B  a check that says ok for an input that is missing, cut, of another run or at odds with itself

From any directory:  python3 -I docs/plans/w11/ditto/test_fix2.py        (one process; about ten minutes)
Last line: 'FIX2TEST SUMMARY tests=N pass=P fail=F'. Everything is built in a temporary directory from the committed
pages and the recorded runs; nothing of the repository is written. The cases that need a changed tree (an
expectation, a prediction or a recording changed after the run) are in test_fix2_clone.py.
"""
import atexit
import gzip
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", "..", ".."))
TMP = tempfile.mkdtemp(prefix="fix2-")
atexit.register(shutil.rmtree, TMP, ignore_errors=True)

P1 = os.path.join(ROOT, "docs", "public", "demo-time-travel.md")
P3 = os.path.join(ROOT, "docs", "public", "demo-decode-many.md")
P7 = os.path.join(ROOT, "docs", "public", "demo-shadow-defect.md")
D1RUN = os.path.join(HERE, "d1", "raw", "d1-j4")
D1OUT = os.path.join(D1RUN, "out", "d1", "d1-fresh")
D1EXP = os.path.join(HERE, "d1", "EXPECT.txt")
D3NAME = "w11d3-g1-20261222130002"
D3RUN = os.path.join(HERE, "d3", "raw", D3NAME)
A3NAME, A1NAME = "w11b7s2-a3-20261222172435", "w11b7s2-a1-20261222170351"
A3, A1 = os.path.join(HERE, "b7", "raw", A3NAME), os.path.join(HERE, "b7", "raw", A1NAME)
B4NAME = "w11b4-r1-20261222155255"
B4JOB = os.path.join(HERE, "b4", "raw", B4NAME)
B4PAGE = os.path.join(HERE, "b4", "page")
B4COMMIT = "920e388377cbb0f4f9f20dec97e81eeb33a03a15"
TA = os.path.join(ROOT, "docs", "plans", "w7-a5", "r3", "set", "W-04.r19.9O2.3M.p25", "tape.words")
B7EXP = os.path.join(HERE, "b7", "EXPECT.txt")


def rd(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


def wr(p, text):
    with open(p, "w", encoding="utf-8") as f:
        f.write(text)
    return p


def tmp():
    return tempfile.mkdtemp(dir=TMP)


def page(text):
    return wr(os.path.join(tmp(), "page.md"), text)


def copy(src, name=None):
    d = os.path.join(tmp(), name or os.path.basename(src))
    shutil.copytree(src, d)
    return d


def ed(text, old, new, count=1):
    assert text.count(old) == count or (count is None and old in text), "the edit does not apply: %r occurs %d times" % (old, text.count(old))
    return text.replace(old, new)


def sub(path, old, new, count=1):
    wr(path, ed(rd(path), old, new, count))


def rows_of(text):
    return [x for x in text.split("\n") if x.startswith("|")]


def sh(args, cwd=None):
    p = subprocess.run([sys.executable, "-I"] + args, capture_output=True, text=True, cwd=cwd or ROOT, timeout=900)
    return p.returncode, p.stdout + p.stderr


def d1(text=None, run=D1RUN, cwd=None):
    return sh([os.path.join(HERE, "d1", "pagecheck.py"), "--page", P1 if text is None else page(text), "--raw",
               os.path.join(run, "out", "d1", "d1-fresh.txt"), "--quiet"], cwd)


def d3(text=None, run=D3RUN, b4=B4PAGE, cwd=None):
    return sh([os.path.join(HERE, "d3", "pagecheck.py"), run, P3 if text is None else page(text), "--b4", b4], cwd)


def b7(text=None, run=A3, first=A1, cwd=None):
    return sh([os.path.join(HERE, "b7", "pagecheck.py"), run, P7 if text is None else page(text), "--first", first], cwd)


def check_d1(out=D1OUT, expect=D1EXP, cwd=None):
    return sh([os.path.join(HERE, "d1", "check_d1.py"), "--out", out, "--expect", expect], cwd)


def b4make(job=B4JOB, cwd=None):
    return sh([os.path.join(HERE, "b4", "b4page.py"), "make", "--job", job, "--pred-commit", B4COMMIT, "--ta", TA, "--out", tmp()], cwd)


MARK = {"d1": "PAGECHECK RED %s ", "d3": "PAGECHECK wrong %s:", "b7": "B7PAGE wrong %s:", "cd": "D1CHECK RED %s ", "b4": "B4PAGE wrong %s:"}
BEFORE = {"d1": "## Limits", "d3": "## Run it", "b7": "## Limits"}      # a heading of each page; text is added before it
RUNPAGE = {"d1": (d1, P1), "d3": (d3, P3), "b7": (b7, P7)}


class T(unittest.TestCase):
    def red(self, res, kind, *names):
        rc, out = res
        self.assertEqual(rc, 1, out[-3000:])
        self.assertNotIn("Traceback", out)
        for n in names:
            self.assertIn(MARK[kind] % n, out, out[-3000:])
        return out

    def green(self, res):
        rc, out = res
        self.assertEqual(rc, 0, out[-3000:])
        self.assertNotIn("Traceback", out)
        return out

    def added(self, kind, text, *names):
        """the page with TEXT as a paragraph of its own before a heading: red in the named checks"""
        run, path = RUNPAGE[kind]
        return self.red(run(ed(rd(path), BEFORE[kind], text + "\n\n" + BEFORE[kind])), kind, *names)


class A(T):
    """class A: text of a page that no check owns"""

    def test_a01_a_table_row_on_the_page_that_declares_no_table(self):
        """F1 (PD1-R37, PD1-R38)"""
        self.added("d1", "| cycle | value |\n|---|---|\n| late | flagged |", "lines")
        self.added("d1", "| sixty of the edges late, three words flagged", "lines")
        self.added("d1", "   | an indented row | of a table |", "lines")

    def test_a02_a_row_put_inside_a_comment(self):
        """F2 (a) (PD3-R49, PD3-R50, PB7-R48): a row in a comment is not a row of the page and may not stay there"""
        t = rd(P3)
        row = [x for x in rows_of(t) if x.startswith("| P1f |")][0]
        self.red(d3(ed(t, row + "\n", "<!--\n" + row + "\n-->\n")), "d3", "tables")
        self.red(d3(ed(t, row + "\n", "<!-- " + row + " -->\n")), "d3", "tables")
        t = rd(P7)
        row = [x for x in rows_of(t) if x.startswith("| control: divergence_count |")][0]
        self.red(b7(ed(t, row + "\n", "<!--\n" + row + "\n-->\n")), "b7", "table", "lines")

    def test_a03_a_row_written_with_a_leading_blank(self):
        """F3 (PB7-R49, PD3-R51, PB7-R53)"""
        t = rd(P7)
        last = rows_of(t)[-1]
        self.red(b7(ed(t, last + "\n", last + "\n | defect: wire | SCL | SCL | SCL | SCL |\n")), "b7", "table")
        true = [x for x in rows_of(t) if x.startswith("| control: latch |")][0]
        self.red(b7(ed(t, true + "\n", "<!--\n" + true + "\n-->\n | control: latch | none | LATE | none | none |\n")), "b7", "table")
        t = rd(P3)
        first = [x for x in rows_of(t) if x.startswith("| P1 |")][0]
        self.red(d3(ed(t, first + "\n", first + "\n | B | as recorded | \u2013 | \u2013 | \u2013 | none |\n")), "d3", "tables")
        # a true row of the run, indented, is not the row as the run wrote it
        self.red(d3(ed(t, first + "\n", " " + first + "\n")), "d3", "tables")

    def test_a04_a_comment_holds_no_row_no_fence_and_no_digit(self):
        """main's ruling on F2 (b) (PD3-G17, PB7-G15 are red by rule): 'an old table kept in a comment'"""
        old = "<!--\n| old | table |\n|---|---|\n| kept | here |\n-->"
        self.added("d3", old, "tables")
        self.added("b7", old, "lines")
        self.added("d1", old, "lines")
        self.added("b7", "<!--\n```\nbash old-command.sh\n```\n-->", "lines")
        self.added("d1", "<!-- see note \uff11\uff19 -->", "lines")                   # full-width digits
        self.added("d3", "<!-- was: one hundred and \u2167 -->", "tables")            # a Roman numeral sign
        # a comment without any of them, on lines of its own, is allowed
        self.green(b7(ed(rd(P7), BEFORE["b7"], "<!-- a note for the editor,\n     on two lines -->\n\n" + BEFORE["b7"])))

    def test_a05_digits_that_are_not_ascii_digits(self):
        """PD1-R41: a number in full-width digits; any character of a Unicode number category is a digit"""
        out = self.added("d1", "The walk took \uff17 queries.", "numbers")
        self.assertIn("is a digit that is not an ASCII digit", out)
        self.added("d3", "The tool ran \uff17 times.", "counts")
        self.added("b7", "It was tried \u00b2 times and \u2463 more.", "numbers")

    def test_a06_a_comment_shares_a_line_or_is_left_open(self):
        self.added("d1", "The edge is late <!-- by sixty cycles --> in this run.", "lines")
        self.added("b7", "<!-- a note --> The counter reached its limit.", "lines")
        self.added("d3", "The rows are those of the run. <!-- checked", "tables")
        self.red(d3(rd(P3) + "\n<!-- the rest of the page is hidden\n"), "d3", "tables")
        self.red(d1(rd(P1) + "\n```\nbash docs/plans/w11/ditto/d1/run-d1.sh\n"), "d1", "lines")

    def test_a07_every_fenced_line_is_owned(self):
        """a block opened by three tildes, or indented, is a fenced block; a command stands once"""
        rc, out = d1(ed(rd(P1), BEFORE["d1"], "~~~\nmake everything\n~~~\n\n" + BEFORE["d1"]))
        self.assertEqual(rc, 1, out[-2000:])
        self.assertRegex(out, r"(?m)^PAGECHECK RED (commands|excerpt) ")
        self.added("d3", "~~~\nmake everything\n~~~", "counts")
        self.added("b7", "  ```\n  make everything\n  ```", "numbers")
        t = rd(P7)
        cmd = [x for x in t.split("\n") if x.startswith("bash ") or x.startswith("docker ")][0]
        self.red(b7(ed(t, BEFORE["b7"], "```\n" + cmd + "\n```\n\n" + BEFORE["b7"])), "b7", "numbers")

    def test_a08_a_comment_that_is_indented_and_a_link_target(self):
        """a comment is a comment wherever its line begins; a link target is not text the reader sees (PD1-G11 green)"""
        self.added("d3", "  <!--\n  | P9 | kept for later |\n  -->", "tables")
        self.added("d1", "    <!-- step 7 of the walk -->", "lines")
        self.green(d1(ed(rd(P1), BEFORE["d1"], "See [the second tool](tools/v2/tool.md#section-3).\n\n" + BEFORE["d1"])))
        self.added("d1", "See [the second tool](section 3 of the notes).", "numbers")


    def test_a09_rows_that_markdown_reads_without_a_leading_bar(self):
        """a table written without leading bars, a line directly after a row, a row in a quote or a list item"""
        self.added("d1", "cycle | value\n--- | ---\nlate | flagged", "lines")
        t = rd(P7)
        last = rows_of(t)[-1]
        self.red(b7(ed(t, last + "\n", last + "\ndefect: wire, as on the bus\n")), "b7", "lines")
        self.added("d3", "> | P9 | quoted |", "tables")
        self.added("b7", "- | defect: wire | SCL |", "lines")
        # a block opened by four backquotes is closed by four, not by three: its lines are fenced lines
        rc, out = d1(ed(rd(P1), BEFORE["d1"], "````\nbash docs/plans/w11/ditto/d1/run-d1.sh\n```\nmake everything\n````\n\n" + BEFORE["d1"]))
        self.assertEqual(rc, 1, out[-2000:])
        self.assertRegex(out, r"(?m)^PAGECHECK RED (commands|excerpt) ")


class B(T):
    """class B: ok for an input that is missing, cut, of another run or at odds with itself"""

    def test_b12_the_records_are_what_the_judges_say_of_the_runs_own_files(self):
        """a number changed in a record and in the page alike: the judge, run again on the run's files, says another"""
        r = copy(D1RUN)
        sub(os.path.join(r, "out", "d1", "d1-fresh.txt"), "host operations 68,", "host operations 69,")
        out = self.red(d1(ed(rd(P1), "68 host operations", "69 host operations"), run=r), "d1", "judge")
        self.assertNotIn("PAGECHECK RED numbers", out)
        r = copy(D1RUN)
        shutil.rmtree(os.path.join(r, "out", "d1", "d1-fresh"))                  # the output file without its query files
        self.red(d1(run=r), "d1", "judge")
        r = copy(A3)                                                             # an observation that is not the row's
        sub(os.path.join(r, "out", "b7s2", "obs", "defect-model.obs"), "latch.err=2", "latch.err=3")
        out = self.red(b7(run=r), "b7", "table")
        self.assertIn("NOT the row files of defect-model", out)
        r = copy(A3)
        os.remove(os.path.join(r, "out", "b7s2", "obs", "control-rtl.obs"))
        self.red(b7(run=r), "b7", "table")
        b = copy(B4PAGE)                                                         # a page directory changed by hand, its sha256 line too
        sub(os.path.join(b, "page-table.md"), "| N1 |", "| N1  |")
        s = os.path.join(b, "summary.txt")
        lines = rd(s).split("\n")
        i = [k for k, x in enumerate(lines) if x.startswith("B4PAGE wrote page-table.md sha256=")][0]
        lines[i] = "B4PAGE wrote page-table.md sha256=" + hashlib.sha256(rd(os.path.join(b, "page-table.md")).encode()).hexdigest()
        wr(s, "\n".join(lines))
        out = self.red(d3(ed(rd(P3), "| N1 |", "| N1  |"), b4=b), "d3", "b4-green")
        self.assertIn("NOT what b4page.py writes from the recorded job", out)

    def test_b01_the_job_of_the_new_chip_runs_is_the_job_the_directory_is_named_for(self):
        """F4 (B4-R16)"""
        self.red(b4make(copy(B4JOB, "w11b4-r9-20261222160000")), "b4", "job-green", "row-n1")
        j = copy(B4JOB)
        sub(os.path.join(j, "console.txt"), B4NAME, "w11b4-r2-20261222160000", None)
        self.red(b4make(j), "b4", "job-green")
        j = copy(B4JOB)                                                          # a log of another job in the directory
        sub(os.path.join(j, "out", "b4", "logs", "compare-n1.txt"), "/work/" + B4NAME + "/", "/work/w11b4-r2-20261222160000/", None)
        self.red(b4make(j), "b4", "job-green")
        j = copy(B4JOB)
        r = os.path.join(j, "out", "b4", "rows", "n4.json")
        row = json.loads(rd(r))
        row["tape_sha256"] = "0" * 64
        wr(r, json.dumps(row))
        self.red(b4make(j), "b4", "row-n4")
        # the table and the summary of the page directory are of one make
        b = copy(B4PAGE)
        sub(os.path.join(b, "page-table.md"), "| N1 |", "| N1  |")
        self.red(d3(ed(rd(P3), "| N1 |", "| N1  |"), b4=b), "d3", "b4-green")

    def test_b02_the_record_of_the_decode_many_run(self):
        """F4 (PD3-R52); a step console that is missing; a table that is not the judge's"""
        r = copy(D3RUN)
        sub(os.path.join(r, "console.txt"), D3NAME, "w11d3-g2-20261222140000", None)
        self.red(d3(run=r), "d3", "names-run")
        r = copy(D3RUN)                                                          # a log of another run in the directory
        sub(os.path.join(r, "out", "d3", "demo", "r1.log"), "/work/" + D3NAME + "/", "/work/w11d3-g2-20261222140000/", None)
        self.red(d3(run=r), "d3", "names-run")
        r = copy(D3RUN)
        os.remove(os.path.join(r, "out", "d3", "demo-console.txt"))
        self.red(d3(run=r), "d3", "demo-pass")
        r = copy(D3RUN)
        os.remove(os.path.join(r, "out", "d3", "reader-console.txt"))
        self.red(d3(run=r), "d3", "reader-pass")
        # the run's table changed in a cell and the page with it: the rows are 'identical', the judge writes another
        r = copy(D3RUN)
        old, new = "| P1f | as recorded, pops by a fast host |", "| P1f | as recorded, pops by a slow host |"
        sub(os.path.join(r, "out", "d3", "demo", "table.md"), old, new)
        out = self.red(d3(ed(rd(P3), old, new), run=r), "d3", "demo-pass")
        self.assertIn("ANOTHER table.md", out)

    def test_b03_the_record_of_the_shadow_runs(self):
        """F4 (PB7-R50); the count of the job's checks; a table that is not the table of the run's rows"""
        r = copy(A3)
        sub(os.path.join(r, "console.txt"), A3NAME, "w11b7s2-a4-20261222180000", None)
        self.red(b7(run=r), "b7", "names-run")
        f = copy(A1)
        sub(os.path.join(f, "console.txt"), A1NAME, "w11b7s2-a0-20261222160000", None)
        self.red(b7(first=f), "b7", "names-run")
        r = copy(A3)                                                             # an output of another job in the directory
        sub(os.path.join(r, "out", "b7s2", "model", "defect.txt"), "/work/" + A3NAME + "/", "/work/w11b7s2-a2-20261222171303/", None)
        self.red(b7(run=r), "b7", "names-run")
        r = copy(A3)
        c = rd(os.path.join(r, "console.txt")).split("\n")
        i = [k for k, x in enumerate(c) if x.startswith("B7CHECK ok ")][3]
        wr(os.path.join(r, "console.txt"), "\n".join(c[:i] + c[i + 1:]))
        self.red(b7(run=r), "b7", "run-green")
        r = copy(A3)
        old = "| defect: latch | LATE | LATE | LATE | LATE |"
        new = "| defect: latch | LATE | LATE | LATE | EARLY |"
        sub(os.path.join(r, "out", "b7s2", "page-table.md"), old, new)
        out = self.red(b7(ed(rd(P7), old, new), run=r), "b7", "table")
        self.assertIn("ANOTHER page-table.md", out)
        r = copy(A3)
        shutil.rmtree(os.path.join(r, "out", "b7s2", "rows"))
        self.red(b7(run=r), "b7", "table")

    def test_b04_the_record_of_the_time_travel_run(self):
        """F4 for d1 (its record carries the name), the full list of the run's own checks, the recordings it read"""
        r = copy(D1RUN)
        sub(os.path.join(r, "console.txt"), "run d1-j4,", "run d1-j3,")
        self.red(d1(run=r), "d1", "names-run")
        r = copy(D1RUN)
        o = os.path.join(r, "out", "d1", "d1-fresh.txt")
        sub(o, "/work/d1-j4/", "/work/d1-j3/", None)
        self.red(d1(run=r), "d1", "names-run")
        r = copy(D1RUN)
        o = os.path.join(r, "out", "d1", "d1-fresh.txt")
        wr(o, "\n".join(x for x in rd(o).split("\n") if not x.startswith("D1CHECK ok control ")))
        self.red(d1(run=r), "d1", "run-green")
        r = copy(D1RUN)                                       # a check the run's checker did not pass, under a summary that says PASS
        o = os.path.join(r, "out", "d1", "d1-fresh.txt")
        sub(o, "D1CHECK ok control ", "D1CHECK RED control ")
        self.red(d1(run=r), "d1", "run-green")
        r = copy(D1RUN)                                       # a run made with the checker since fix 2 has the check 'files'
        o = os.path.join(r, "out", "d1", "d1-fresh.txt")
        sub(o, "\nD1CHECK SUMMARY ", "\nD1CHECK ok files the files are of one pair of tapes\nD1CHECK SUMMARY ")
        self.green(d1(run=r))
        r = copy(D1RUN)
        sub(os.path.join(r, "out", "d1", "d1-fresh.txt"), "D1 tapes: TA 5d0666ce539e6bd5", "D1 tapes: TA 5d0666ce539e6bd4")
        self.red(d1(run=r), "d1", "tapes")
        r = copy(D1RUN)
        sub(os.path.join(r, "out", "d1", "d1-fresh.txt"), "expect=882/882", "expect=881/881", None)
        self.red(d1(run=r), "d1", "order")

    def query_dir(self):
        return copy(D1OUT)

    def test_b05_every_query_file_is_asked_for_its_result_line(self):
        """F5 (CD-R19, CD-R25, CD-R27); the same question to the files of the replay check"""
        for name, check in (("cause-14.txt", "cause-14"), ("control.txt", "control"), ("cause-15.txt", "cause-15"), ("rx-TA.txt", "replay"),
                            ("cause-14-tape.txt", "cause-14-tape")):
            d = self.query_dir()
            p = os.path.join(d, name)
            wr(p, "\n".join(x for x in rd(p).split("\n") if not x.startswith("DQ RESULT")))        # cut before the result line
            out = self.red(check_d1(d), "cd", check)
            self.assertIn("result: 0 'DQ RESULT' lines", out)
        d = self.query_dir()
        sub(os.path.join(d, "cause-14.txt"), "DQ RESULT PASS ", "DQ RESULT FAIL ")
        sub(os.path.join(d, "cause-14.txt"), "checkpoints=9/9", "checkpoints=8/9")
        self.red(check_d1(d), "cd", "cause-14")
        d = self.query_dir()
        p = os.path.join(d, "control.txt")
        wr(p, rd(p) + rd(p).strip().split("\n")[-1] + "\n")                                          # two runs in one file
        self.red(check_d1(d), "cd", "control")
        d = self.query_dir()
        sub(os.path.join(d, "cause-15.txt"), "DQ RESULT PASS tape=docs/plans/w7-a5/", "DQ RESULT PASS tape=docs/plans/w7-a3/")
        self.red(check_d1(d), "cd", "cause-15")
        d = self.query_dir()
        with gzip.open(os.path.join(d, "table-T0.txt.gz"), "rt") as f:
            t = f.read()
        with gzip.open(os.path.join(d, "table-T0.txt.gz"), "wt") as f:
            f.write(ed(t, "query=table", "query=rx"))
        self.red(check_d1(d), "cd", "replay")
        d = self.query_dir()
        sub(os.path.join(d, "rx-T0.txt"), "# dq rx: 18 pushes, 18 pops", "# dq rx: 18 pushes, 17 pops")
        self.red(check_d1(d), "cd", "replay")

    def test_b06_the_files_are_of_one_pair_of_tapes_and_the_edits_are_the_ones_meant(self):
        """CD-R24 and the files that contradict each other"""
        d = self.query_dir()
        sub(os.path.join(d, "control.txt"), "move-pin:13483:13482", "move-pin:13497:13496", 2)       # the cause's own record
        self.red(check_d1(d), "cd", "control")
        d = self.query_dir()
        sub(os.path.join(d, "cause-15.txt"), "move-pin:13674:13673", "move-pin:13670:13669", 2)      # not the edge of word 15
        self.red(check_d1(d), "cd", "cause-15")
        d = self.query_dir()
        sub(os.path.join(d, "movepin.txt"), "MOVEPIN RESULT in=docs/plans/w7-a5/", "MOVEPIN RESULT in=docs/plans/w7-a3/")
        self.red(check_d1(d), "cd", "files")
        d = self.query_dir()
        p = os.path.join(d, "cmp.txt")
        wr(p, "\n".join(x for x in rd(p).split("\n") if not x.startswith("DQ RESULT")))
        self.red(check_d1(d), "cd", "files")
        d = self.query_dir()
        sub(os.path.join(d, "rx-T0.txt"), "tape=docs/plans/w7-a3/", "tape=docs/plans/w7-a5/r3/../../w7-a3/", 2)
        self.red(check_d1(d), "cd", "files")

    def test_b07_hex_words_of_the_expectation_are_numbers_and_cut_inputs_are_red_not_errors(self):
        """CD-G05 (green: 0x2AA = 0x02AA); a table, an expectation cut: RED, no traceback"""
        e = wr(os.path.join(tmp(), "EXPECT.txt"), rd(D1EXP).replace(" 0x02AA ", " 0x2AA "))
        self.assertIn(" 0x2AA ", rd(e))
        out = self.green(check_d1(expect=e))
        self.assertIn("D1CHECK SUMMARY expect=882/882 cause=ok replay=ok red=none verdict=PASS", out)
        e = wr(os.path.join(tmp(), "EXPECT.txt"), ed(rd(D1EXP), "E word TA 14 0x0555 ", "E word TA 14 0x555 "))
        self.green(check_d1(expect=e))
        e = wr(os.path.join(tmp(), "EXPECT.txt"), ed(rd(D1EXP), "E word TA 14 0x0555 ", "E word TA 14 0x0554 "))
        self.red(check_d1(expect=e), "cd", "expect-word")
        e = wr(os.path.join(tmp(), "EXPECT.txt"), rd(D1EXP) + "E wrod TA 14 0x0555\n")             # a kind the tool does not know
        self.red(check_d1(expect=e), "cd", "expect-kind")
        d = self.query_dir()
        with gzip.open(os.path.join(d, "table-TA.txt.gz"), "rt") as f:
            t = f.read().split("\n")
        with gzip.open(os.path.join(d, "table-TA.txt.gz"), "wt") as f:
            f.write("\n".join(t[:len(t) // 3] + t[-2:]))                                              # the middle is gone
        rc, out = check_d1(d)
        self.assertEqual(rc, 1, out[-2000:])
        self.assertNotIn("Traceback", out)
        self.assertRegex(out.strip().split("\n")[-1], r"^D1CHECK SUMMARY .* verdict=RED$")
        e = wr(os.path.join(tmp(), "EXPECT.txt"), rd(D1EXP)[:rd(D1EXP).index("E word TA 14 0x0555") + 6])   # cut inside a line
        rc, out = check_d1(expect=e)
        self.assertEqual(rc, 1, out[-2000:])
        self.assertNotIn("Traceback", out)
        rc, out = check_d1(expect=os.path.join(tmp(), "no-such-file.txt"))
        self.assertEqual(rc, 1, out[-2000:])
        self.assertNotIn("Traceback", out)
        self.assertRegex(out.strip().split("\n")[-1], r"^D1CHECK SUMMARY .* verdict=RED$")

    def test_b08_the_comparison_of_one_shadow_run(self):
        """b7cmp.py: two runs in one observation file; an expectation cut of a field"""
        cmp_ = os.path.join(HERE, "b7", "b7cmp.py")
        obs = os.path.join(A3, "out", "b7s2", "obs", "defect-rtl.obs")
        self.green(sh([cmp_, "--expect", B7EXP, "--obs", obs]))
        o = wr(os.path.join(tmp(), "defect-rtl.obs"), rd(obs) + rd(obs))
        rc, out = sh([cmp_, "--expect", B7EXP, "--obs", o])
        self.assertEqual(rc, 2, out[-2000:])
        self.assertIn("B7CMP REFUSED", out)
        e = wr(os.path.join(tmp(), "EXPECT.txt"), "\n".join(x for x in rd(B7EXP).split("\n") if not x.startswith("defect.init_anchor_lag ")))
        rc, out = sh([cmp_, "--expect", e, "--obs", obs])
        self.assertEqual(rc, 2, out[-2000:])
        self.assertIn("B7CMP REFUSED", out)

    def test_b09_a_row_file_at_odds_with_itself(self):
        """b7table.py: verdict against statuses, counts against statuses, the fields of the expectation"""
        tab = os.path.join(HERE, "b7", "b7table.py")

        def table(change):
            d = copy(os.path.join(A3, "out", "b7s2", "rows"))
            p = os.path.join(d, "defect-model.json")
            r = json.loads(rd(p))
            change(r)
            wr(p, json.dumps(r))
            o = tmp()
            return sh([tab, "--out", os.path.join(o, "table.md"), "--page", os.path.join(o, "page-table.md")]
                      + sorted(os.path.join(d, x) for x in os.listdir(d)))

        self.green(table(lambda r: None))

        def differs(r):
            r["rows"][2]["status"] = "DIFFERENT"                     # and the verdict still says PASS

        def miscount(r):
            r["counts"]["equal"] += 1

        def cut(r):
            gone = r["rows"].pop()
            r["counts"][gone["status"]] -= 1

        for change in (differs, miscount, cut):
            rc, out = table(change)
            self.assertEqual(rc, 2, out[-2000:])
            self.assertIn("B7TABLE REFUSED", out)

    def test_b10_a_log_of_the_decode_many_tool_with_two_result_lines(self):
        """d3table.py: the result line is the one result line and the last line of its log"""
        tab = os.path.join(HERE, "d3", "d3table.py")
        d = copy(os.path.join(D3RUN, "out", "d3", "demo"))
        self.green(sh([tab, d]))
        p = os.path.join(d, "p1.log")
        wr(p, rd(p) + rd(p).strip().split("\n")[-1] + "\n")
        rc, out = sh([tab, d])
        self.assertEqual(rc, 1, out[-2000:])
        self.assertRegex(out.strip().split("\n")[-1], r"^D3 SUMMARY .* verdict=FAIL$")
        d = copy(os.path.join(D3RUN, "out", "d3", "demo"))
        p = os.path.join(d, "rc.txt")
        wr(p, rd(p) + rd(p).split("\n")[0] + "\n")                                                   # a step twice
        rc, out = sh([tab, d])
        self.assertEqual(rc, 1, out[-2000:])

    def test_b11_the_committed_pages_from_another_working_directory(self):
        """the good examples do not depend on the directory they are started in; the new checks are in their output"""
        w = tmp()
        out = self.green(d1(cwd=w))
        self.assertRegex(out, r"(?m)^PAGECHECK ok lines ")
        self.assertRegex(out, r"(?m)^PAGECHECK ok tapes ")
        out = self.green(d3(cwd=w))
        self.assertRegex(out.strip().split("\n")[-1], r"^PAGECHECK checks=14 ok=14 wrong=0 words=\d+ verdict=PASS$")
        self.assertIn("the judge run again writes the same table.md and claims.txt", out)
        out = self.green(b7(cwd=w))
        self.assertRegex(out, r"(?m)^B7PAGE ok lines:")
        self.assertRegex(out, r"(?m)^B7PAGE ok expectation:")
        out = self.green(check_d1(cwd=w))
        self.assertRegex(out, r"(?m)^D1CHECK ok files ")
        out = self.green(b4make(cwd=w))
        self.assertRegex(out, r"(?m)^B4PAGE wrote page-table\.md sha256=[0-9a-f]{64}$")


if __name__ == "__main__":
    prog = unittest.main(exit=False, verbosity=1)
    r = prog.result
    bad = len(r.failures) + len(r.errors)
    print("FIX2TEST SUMMARY tests=%d pass=%d fail=%d" % (r.testsRun, r.testsRun - bad, bad))
    sys.exit(1 if bad else 0)
