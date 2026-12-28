#!/usr/bin/env python3
"""Tests of b7/b7table.py and of the row files of b7/b7cmp.py, checker fix 1 (W11-DITTO), after the independent
tester's finding F5 and its notes on a cut row file and on missing rows (docs/plans/w11/blind-demo/STATUS.txt).
Rows are made here by b7cmp.py from the committed observations of the recorded repeat
(b7/raw/w11b7s2-a3-20261222172435/out/b7s2/obs) and the committed EXPECT.txt; the recorded row files of that run (written
before b7cmp.py recorded the expectation's sha256) are the second good example. From the repository root:
  python3 -I docs/plans/w11/ditto/b7/test_b7table.py
Last line: 'B7TABLETEST SUMMARY tests=N pass=P fail=F'."""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", "..", "..", ".."))
CMP, TABLE = os.path.join(HERE, "b7cmp.py"), os.path.join(HERE, "b7table.py")
EXPECT = os.path.join(HERE, "EXPECT.txt")
RUN = os.path.join(HERE, "raw", "w11b7s2-a3-20261222172435", "out", "b7s2")
SIX = [s + "-" + w for s in ("defect", "control") for w in ("cyclesim", "model", "rtl")]
TMP = tempfile.mkdtemp(prefix="b7table-")


def rd(p):
    with open(p) as f:
        return f.read()


with open(EXPECT, "rb") as _f:
    SHA = hashlib.sha256(_f.read()).hexdigest()


def rows(name, expect=None):
    """six row files made by b7cmp.py; expect: {run: EXPECT file} for the runs compared with another file"""
    d = os.path.join(TMP, name)
    os.makedirs(d, exist_ok=True)
    out = []
    for k in SIX:
        row = os.path.join(d, k + ".json")
        p = subprocess.run([sys.executable, "-I", CMP, "--expect", (expect or {}).get(k, EXPECT), "--obs", os.path.join(RUN, "obs", k + ".obs"),
                            "--row", row], capture_output=True, text=True, cwd=ROOT)
        assert p.returncode == 0, p.stdout + p.stderr
        out.append(row)
    return out


def table(row_files):
    out = os.path.join(TMP, "table.md")
    p = subprocess.run([sys.executable, "-I", TABLE, "--out", out, "--page", os.path.join(TMP, "page-table.md"), *row_files],
                       capture_output=True, text=True, cwd=ROOT)
    return p.returncode, p.stdout + p.stderr


class Table(unittest.TestCase):
    def test_01_each_row_file_records_the_expectation_it_was_compared_with(self):
        for r in rows("t1"):
            self.assertEqual(json.loads(rd(r)).get("expect_sha256"), SHA, r)

    def test_02_six_rows_of_one_expectation_and_the_table_names_it(self):
        sha = SHA
        rc, out = table(rows("t2"))
        self.assertEqual(rc, 0, out)
        self.assertRegex(out, r"(?m)^B7TABLE expectation sha256=%s rows_that_record_it=6 of 6; EXPECT\.txt beside this tool: the same file, "
                              r"last changed in commit 8b12a7be350427a82cca25809b6cb72757984c70$" % sha)
        self.assertRegex(out.strip().splitlines()[-1], r"^B7TABLE runs=6 pass=6 fail=0 ")
        self.assertEqual(rd(os.path.join(TMP, "page-table.md")), rd(os.path.join(RUN, "page-table.md")))

    def test_03_the_recorded_rows_written_before_the_sha256_was_recorded(self):
        rc, out = table([os.path.join(RUN, "rows", k + ".json") for k in SIX])
        self.assertEqual(rc, 0, out)
        self.assertRegex(out, r"(?m)^B7TABLE expectation sha256=not-recorded rows_that_record_it=0 of 6; the expected values of the rows are those of EXPECT\.txt "
                              r"beside this tool \(sha256 [0-9a-f]{64}, last changed in commit 8b12a7be350427a82cca25809b6cb72757984c70\)$")
        self.assertEqual(rd(os.path.join(TMP, "page-table.md")), rd(os.path.join(RUN, "page-table.md")))

    def test_04_rows_compared_with_two_expectation_files_are_refused(self):
        """F5 (B7T-12): defect.init_anchor_lag 40 in one comparison (a field no way observes; b7cmp.py passes)"""
        e = os.path.join(TMP, "EXPECT-40.txt")
        s = rd(EXPECT)
        self.assertEqual(s.count("defect.init_anchor_lag = 39"), 1)
        with open(e, "w") as f:
            f.write(s.replace("defect.init_anchor_lag = 39", "defect.init_anchor_lag = 40"))
        for first in (True, False):
            r = rows("t4-%s" % first, {"defect-model": e})
            if first:
                r = [r[1]] + r[:1] + r[2:]
            rc, out = table(r)
            self.assertEqual(rc, 2, out)
            self.assertRegex(out, r'B7TABLE REFUSED why="the rows were compared with different expectation files: sha256 [0-9a-f]{12}')
        # the same mix in row files that do not record the sha256: refused by the expected values themselves
        r = rows("t4c", {"defect-model": e})
        for p in r:
            d = json.loads(rd(p))
            del d["expect_sha256"]
            with open(p, "w") as f:
                json.dump(d, f)
        rc, out = table(r)
        self.assertEqual(rc, 2, out)
        self.assertRegex(out, r'B7TABLE REFUSED why="defect.init_anchor_lag: the rows give different expected values')
        # rows that record it beside rows that do not
        r = rows("t4d")
        d = json.loads(rd(r[0]))
        del d["expect_sha256"]
        with open(r[0], "w") as f:
            json.dump(d, f)
        rc, out = table(r)
        self.assertEqual(rc, 2, out)
        self.assertIn("B7TABLE REFUSED", out)

    def test_05_rows_of_an_expectation_that_is_not_the_committed_one(self):
        """all six rows compared with one changed file: the table says that it is not the file beside the tool"""
        e = os.path.join(TMP, "EXPECT-40b.txt")
        with open(e, "w") as f:
            f.write(rd(EXPECT).replace("defect.init_anchor_lag = 39", "defect.init_anchor_lag = 40"))
        rc, out = table(rows("t5", {k: e for k in SIX}))
        self.assertEqual(rc, 1, out)
        self.assertRegex(out, r"(?m)^B7TABLE wrong expectation: .*NOT the file")

    def test_06_a_cut_row_file_is_refused_without_a_traceback(self):
        r = rows("t6")
        s = rd(r[2])
        with open(r[2], "w") as f:
            f.write(s[:len(s) // 2])
        rc, out = table(r)
        self.assertEqual(rc, 2, out)
        self.assertNotIn("Traceback", out)
        self.assertRegex(out, r'B7TABLE REFUSED why=".*defect-rtl\.json')

    def test_07_a_missing_run_is_named(self):
        r = rows("t7")
        rc, out = table(r[:4] + r[5:])
        self.assertEqual(rc, 1, out)
        self.assertRegex(out, r"(?m)^B7TABLE wrong runs: missing control model$")
        self.assertRegex(out.strip().splitlines()[-1], r"^B7TABLE runs=5 ")


if __name__ == "__main__":
    res = unittest.main(exit=False, verbosity=1).result
    n = res.testsRun
    f = len(res.failures) + len(res.errors)
    print("B7TABLETEST SUMMARY tests=%d pass=%d fail=%d" % (n, n - f, f))
    sys.exit(1 if f else 0)
