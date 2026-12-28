#!/usr/bin/env python3
"""Tests of d1/check_d1.py (W11-DITTO checker fix 1). From the repository root:
  python3 -I docs/plans/w11/ditto/d1/test_check_d1.py
Last line: 'D1CHECKTEST SUMMARY tests=N pass=P fail=F'.
The good example is the committed directory d1/raw/d1-j4/out/d1/d1-fresh exactly as it is committed (two of its tables
only as .txt.gz: the tester's false red R1), with the committed EXPECT.txt; bad cases are copies with one change."""
import gzip
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", "..", "..", ".."))
TOOL = os.path.join(HERE, "check_d1.py")
DIR = os.path.join(HERE, "raw", "d1-j4", "out", "d1", "d1-fresh")
EXPECT = os.path.join(HERE, "EXPECT.txt")
TMP = tempfile.mkdtemp(prefix="d1check-")


def run(out=DIR, expect=EXPECT):
    p = subprocess.run([sys.executable, "-I", TOOL, "--out", out, "--expect", expect], capture_output=True, text=True, cwd=ROOT)
    return p.returncode, p.stdout + p.stderr


def copy(name):
    d = os.path.join(TMP, name)
    shutil.rmtree(d, ignore_errors=True)
    shutil.copytree(DIR, d)
    return d


def sub(path, old, new):
    with open(path) as f:
        t = f.read()
    assert t.count(old) == 1, "the edit does not apply: %r in %s" % (old, path)
    with open(path, "w") as f:
        f.write(t.replace(old, new))


class Check(unittest.TestCase):
    def test_01_the_committed_directory_as_committed(self):
        """R1: table-TA.txt and table-T0.txt are committed as .txt.gz only"""
        self.assertFalse(os.path.exists(os.path.join(DIR, "table-TA.txt")))
        self.assertTrue(os.path.exists(os.path.join(DIR, "table-TA.txt.gz")))
        rc, out = run()
        self.assertEqual(rc, 0, out[-600:])
        self.assertEqual(out.strip().splitlines()[-1], "D1CHECK SUMMARY expect=882/882 cause=ok replay=ok red=none verdict=PASS")

    def test_02_the_same_tables_unpacked_give_the_same_lines(self):
        d = copy("t2")
        for t in ("table-TA.txt", "table-T0.txt"):
            with gzip.open(os.path.join(d, t + ".gz"), "rt") as f, open(os.path.join(d, t), "w") as g:
                g.write(f.read())
        self.assertEqual(run(d), run())

    def test_03_a_changed_table_is_still_red_and_a_broken_gz_is_red_not_a_crash(self):
        d = copy("t3")
        with gzip.open(os.path.join(d, "table-TA.txt.gz"), "rt") as f:
            t = f.read()
        self.assertIn("\n13496 0 ", t)
        with gzip.open(os.path.join(d, "table-TA.txt.gz"), "wt") as f:
            f.write(t.replace("\n13496 0 ", "\n13496 1 ", 1))
        rc, out = run(d)
        self.assertEqual(rc, 1, out[-600:])
        self.assertRegex(out, r"(?m)^D1CHECK RED expect-(rx|walk) ")
        with open(os.path.join(d, "table-TA.txt.gz"), "wb") as f:
            f.write(b"not a gzip file")
        rc, out = run(d)
        self.assertEqual(rc, 1, out[-600:])
        self.assertNotIn("Traceback", out)
        self.assertRegex(out, r"(?m)^D1CHECK RED replay ")

    def test_04_the_tape_edit_is_the_edit_of_the_cause(self):
        """the tester's note D1C-24: movepin.txt says another record was moved"""
        d = copy("t4")
        sub(os.path.join(d, "movepin.txt"), "cycle=13497 ", "cycle=13483 ")
        rc, out = run(d)
        self.assertEqual(rc, 1, out[-600:])
        self.assertRegex(out, r"(?m)^D1CHECK RED cause-14-tape ")
        d = copy("t4b")
        sub(os.path.join(d, "movepin.txt"), " by=-1 ", " by=1 ")
        rc, out = run(d)
        self.assertEqual(rc, 1, out[-600:])
        self.assertRegex(out, r"(?m)^D1CHECK RED cause-14-tape ")

    def test_05_a_hex_value_of_the_expectation_in_lower_case(self):
        """the tester's D1C-07"""
        e = os.path.join(TMP, "EXPECT.txt")
        shutil.copyfile(EXPECT, e)
        sub(e, "E word TA 0 0x02AA ", "E word TA 0 0x02aa ")
        rc, out = run(expect=e)
        self.assertEqual(rc, 0, out[-600:])
        sub(e, "E word TA 0 0x02aa ", "E word TA 0 0x02ab ")
        rc, out = run(expect=e)
        self.assertEqual(rc, 1, out[-600:])
        self.assertRegex(out, r"(?m)^D1CHECK RED expect-word ")


if __name__ == "__main__":
    res = unittest.main(exit=False, verbosity=1).result
    n = res.testsRun
    f = len(res.failures) + len(res.errors)
    print("D1CHECKTEST SUMMARY tests=%d pass=%d fail=%d" % (n, n - f, f))
    sys.exit(1 if f else 0)
