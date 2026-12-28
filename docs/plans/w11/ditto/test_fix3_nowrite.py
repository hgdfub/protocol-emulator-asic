#!/usr/bin/env python3
"""Test of W11-DITTO "after B9", A1 (2026-12-23): no checker of the three demonstrations writes anything under the
tree it reads. From any directory:  python3 -I -B docs/plans/w11/ditto/test_fix3_nowrite.py   (one process)
Last line: 'FIX3NOWRITETEST SUMMARY tests=N pass=P fail=F'.

The test makes the scratch clone of test_fix2_clone.py (a sparse checkout of the paths the checkers read, with the
working tree's changes under docs/plans/w11/ditto and docs/public laid over it and committed there), makes every
tracked file look touched (its modification time moved; git then wants to refresh its index at the next status),
and runs each checker by its documented command line (python3 -I, as the headers say; no -B), from the root of the
clone and from another directory, outputs given to a directory outside the clone. Before and after each command it
lists every directory and file under the clone, the .git directory included, with the sha256 of every file: the two
lists must be equal.

Not run here: the readers' commands run-d1.sh, run-d3.sh, run-b7.sh and run-demos.sh (they need the HDL image: dune,
the OCaml tools, Icarus). They copy their sources to a scratch directory and work there; the recorded reader's jobs
compare the tree before and after them (b9/READER-NOTES.md part 2 and N-2)."""
import hashlib
import os
import shutil
import subprocess
import sys
import unittest

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import test_fix2_clone as c2  # noqa: E402

CL, DITTO, TMP = c2.CL, c2.DITTO, c2.TMP
OUT = os.path.join(TMP, "outside")
A3 = DITTO + "/b7/raw/w11b7s2-a3-20261222172435"
A1 = DITTO + "/b7/raw/w11b7s2-a1-20261222170351"
G1 = DITTO + "/d3/raw/w11d3-g1-20261222130002"
B4JOB = DITTO + "/b4/raw/w11b4-r1-20261222155255"
REC = DITTO + "/b9/raw/w11b9-rec5-20261223070510"       # the job the page is bound to (since e2812367b)


def setUpModule():
    c2.setUpModule()
    os.makedirs(OUT, exist_ok=True)
    for f in c2.git(CL, "ls-files").split("\n"):          # same content, another time: the index is stale for all
        p = os.path.join(CL, f)
        if f and os.path.isfile(p):
            st = os.stat(p)
            os.utime(p, (st.st_atime, st.st_mtime - 7))


def listing():
    out = {}
    for d, dirs, files in os.walk(CL):
        out[os.path.relpath(d, CL) + "/"] = "dir"
        for f in files:
            p = os.path.join(d, f)
            if os.path.islink(p):
                out[os.path.relpath(p, CL)] = "link " + os.readlink(p)
            else:
                with open(p, "rb") as fh:
                    out[os.path.relpath(p, CL)] = hashlib.sha256(fh.read()).hexdigest()
    return out


def run(args, cwd):
    p = subprocess.run([sys.executable, "-I"] + args, capture_output=True, text=True, cwd=cwd, timeout=900)
    return p.returncode, p.stdout + p.stderr


class NoWrite(unittest.TestCase):
    def held(self, name, args, want_rc=0):
        """args: the command from the root of the clone; run from there and, with full paths, from another directory"""
        for where, cwd, a in (("from the root", CL, args),
                              ("from another directory", OUT, [os.path.join(CL, x) if x.startswith("docs/") else x for x in args])):
            before = listing()
            rc, out = run(a, cwd)
            after = listing()
            new = sorted(set(after) - set(before))
            gone = sorted(set(before) - set(after))
            changed = sorted(k for k in before if k in after and before[k] != after[k])
            self.assertEqual((new, gone, changed), ([], [], []),
                             "%s, %s, wrote under the tree it reads: new %s; gone %s; changed %s" % (name, where, new[:8], gone[:8], changed[:8]))
            self.assertEqual(rc, want_rc, "%s, %s: %s" % (name, where, out[-400:]))
            for d, dirs, _files in os.walk(CL):               # leave nothing for the next command to hide behind
                for x in dirs:
                    if x == "__pycache__":
                        shutil.rmtree(os.path.join(d, x))

    def test_01_d1_check(self):
        self.held("d1/check_d1.py", [DITTO + "/d1/check_d1.py", "--out", DITTO + "/d1/raw/d1-j4/out/d1/d1-fresh", "--expect", DITTO + "/d1/EXPECT.txt"])

    def test_02_d1_page(self):
        self.held("d1/pagecheck.py", [DITTO + "/d1/pagecheck.py", "--page", "docs/public/demo-time-travel.md", "--raw",
                                      DITTO + "/d1/raw/d1-j4/out/d1/d1-fresh.txt", "--quiet"])

    def test_03_d3_table(self):
        d = os.path.join(OUT, "d3demo")
        shutil.rmtree(d, ignore_errors=True)
        shutil.copytree(os.path.join(CL, G1, "out", "d3", "demo"), d)
        self.held("d3/d3table.py", [DITTO + "/d3/d3table.py", d])

    def test_04_d3_page(self):
        self.held("d3/pagecheck.py", [DITTO + "/d3/pagecheck.py", G1, "docs/public/demo-decode-many.md", "--b4", DITTO + "/b4/page"])

    def test_05_b4_page_make(self):
        self.held("b4/b4page.py make", [DITTO + "/b4/b4page.py", "make", "--job", B4JOB, "--pred-commit", c2.B4COMMIT, "--ta", c2.TA,
                                        "--out", os.path.join(OUT, "b4page")])

    def test_06_b7_cmp(self):
        self.held("b7/b7cmp.py", [DITTO + "/b7/b7cmp.py", "--expect", DITTO + "/b7/EXPECT.txt", "--obs", A3 + "/out/b7s2/obs/defect-rtl.obs",
                                  "--row", os.path.join(OUT, "row.json")])

    def test_07_b7_table(self):
        rows = [A3 + "/out/b7s2/rows/%s-%s.json" % (s, w) for s in ("control", "defect") for w in ("cyclesim", "model", "rtl")]
        self.held("b7/b7table.py", [DITTO + "/b7/b7table.py", "--out", os.path.join(OUT, "table.md"), "--page", os.path.join(OUT, "page-table.md")] + rows)

    def test_08_b7_page(self):
        self.held("b7/pagecheck.py", [DITTO + "/b7/pagecheck.py", A3, "docs/public/demo-shadow-defect.md", "--first", A1])

    def test_09_run_page(self):
        self.held("run/pagecheck.py", [DITTO + "/run/pagecheck.py", REC, "docs/public/demo-run.md"])


if __name__ == "__main__":
    res = unittest.main(exit=False, verbosity=1).result
    n = res.testsRun
    f = len(res.failures) + len(res.errors)
    print("FIX3NOWRITETEST SUMMARY tests=%d pass=%d fail=%d" % (n, n - f, f))
    sys.exit(1 if f else 0)
