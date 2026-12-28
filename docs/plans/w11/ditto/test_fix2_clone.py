#!/usr/bin/env python3
"""Tests of checker fix 2 (W11-DITTO, 2026-12-22) that need a changed repository tree: the expectation, the
predictions or a recording changed after the run it was compared with, committed or left in the working tree
(the second blind round's F6, CL-PB7-R1, CL-PB7-R3, CL-PD3-R4), and the good examples on a scratch clone.

From any directory:  python3 -I docs/plans/w11/ditto/test_fix2_clone.py        (one process; a few minutes)
Last line: 'FIX2CLONETEST SUMMARY tests=N pass=P fail=F'.

The test makes one scratch clone in a temporary directory (git clone --shared --no-checkout, then a sparse checkout
of the paths the checkers read), copies into it the files under docs/plans/w11/ditto (b9/ apart) and docs/public that
differ from the head commit in the tree this file lies in, so that the tree being worked on is what is judged, commits
them in the clone, and runs the checkers there. Every change is made in the clone only and taken back after its test;
nothing of the repository this file lies in is written.
"""
import atexit
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", "..", ".."))
TMP = tempfile.mkdtemp(prefix="fix2clone-")
atexit.register(shutil.rmtree, TMP, ignore_errors=True)
CL = os.path.join(TMP, "clone")
SPARSE = ["/docs/public/", "/docs/plans/w11/ditto/", "/tools/ditto/", "/tools/hostguard/", "/docs/plans/w7-a5/r3/set/", "/docs/plans/w7-a3/set/",
          "/docs/plans/w7-a3/set4/", "/docs/plans/w9/q28r/r3set/", "/docs/specs/", "/docs/plans/2026-09-28-p0-hdl-image-recipe.md",
          "/docs/plans/w7-z/REPORT.md", "/docs/plans/w7-a5b/", "/docs/plans/w7-a3/registry.txt", "/test/rec/",
          "/env/hdl/Dockerfile", "/env/versions.env",          # these two: the image recipe, for run/pagecheck.py (after B9, E1)
          "/docs/plans/w9/g3/G3-DRAFT.md", "/docs/plans/w11/receipts/ssi/RECEIPT.md", "/docs/plans/w11/receipts/manchester/RECEIPT.md",
          "/docs/plans/w11/receipts/smbus/RECEIPT.md",         # these four: sources of docs/public/ditto.md, for ov/pagecheck.py
          "/test/predefect/", "/test/judges/", "/test/proto_model/", "/fw/host/", "/fw/i2c/", "/fw/pulse_capture/",
          "/docs/plans/w4-ev9/raw/w4ev9-g-20261123072214/res/w3p/fetched/out/w3p/w3p/build/i2c_master_shadow/"]
#         the last two lines: what the eight run tools import and what their tests read (test_fix4_nocache.py, ruling Q4)
DITTO = "docs/plans/w11/ditto"
ROW = "W-04.r19.9O2.3M.p25"
TA = "docs/plans/w7-a5/r3/set/%s/tape.words" % ROW
T0 = "docs/plans/w7-a3/set/%s/tape.words" % ROW
B4COMMIT = "920e388377cbb0f4f9f20dec97e81eeb33a03a15"
ME = ["-c", "user.name=fix2-test", "-c", "user.email=fix2-test@example.invalid"]
BASE = None


def git(root, *args, check=True):
    p = subprocess.run(["git", "-C", root] + list(args), capture_output=True, text=True, timeout=600)
    if check and p.returncode != 0:
        raise RuntimeError("git %s: %s" % (" ".join(args[:3]), p.stderr.strip()[:300]))
    return p.stdout


def setUpModule():
    global BASE
    subprocess.run(["git", "clone", "-q", "--shared", "--no-checkout", ROOT, CL], check=True, capture_output=True, timeout=600)
    git(CL, "sparse-checkout", "set", "--no-cone", *SPARSE)
    git(CL, "checkout", "-q", "--detach", git(ROOT, "rev-parse", "HEAD").strip())
    changed = git(ROOT, "diff", "--name-only", "HEAD", "--", DITTO, "docs/public").split("\n")
    changed += git(ROOT, "ls-files", "--others", "--exclude-standard", "--", DITTO, "docs/public").split("\n")
    n = 0
    for f in changed:
        if not f or f.startswith(DITTO + "/b9/"):
            continue
        src, dst = os.path.join(ROOT, f), os.path.join(CL, f)
        if os.path.isfile(src):
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copyfile(src, dst)
        elif os.path.exists(dst):
            os.remove(dst)
        n += 1
    if n:
        git(CL, "add", "-A", "--", DITTO, "docs/public")
        git(CL, *ME, "commit", "-q", "--allow-empty", "-m", "the tree under test")
    BASE = git(CL, "rev-parse", "HEAD").strip()


def restore():
    assert os.path.commonpath([CL, TMP]) == TMP and BASE
    git(CL, "reset", "-q", "--hard", BASE)
    git(CL, "clean", "-q", "-fd", "--", "docs")


def sh(args):
    p = subprocess.run([sys.executable, "-I"] + args, capture_output=True, text=True, cwd=CL, timeout=900)
    return p.returncode, p.stdout + p.stderr


def d1():
    return sh([DITTO + "/d1/pagecheck.py", "--page", "docs/public/demo-time-travel.md", "--raw", DITTO + "/d1/raw/d1-j4/out/d1/d1-fresh.txt", "--quiet"])


def d3():
    return sh([DITTO + "/d3/pagecheck.py", DITTO + "/d3/raw/w11d3-g1-20261222130002", "docs/public/demo-decode-many.md", "--b4", DITTO + "/b4/page"])


def b7():
    return sh([DITTO + "/b7/pagecheck.py", DITTO + "/b7/raw/w11b7s2-a3-20261222172435", "docs/public/demo-shadow-defect.md",
               "--first", DITTO + "/b7/raw/w11b7s2-a1-20261222170351"])


def change(path, old=None, new=None):
    p = os.path.join(CL, path)
    with open(p, encoding="utf-8") as f:
        t = f.read()
    if old is None:
        t += new
    else:
        assert t.count(old) == 1, "the edit does not apply: %r occurs %d times in %s" % (old, t.count(old), path)
        t = t.replace(old, new)
    with open(p, "w", encoding="utf-8") as f:
        f.write(t)


def commit(what):
    git(CL, "add", "-A", "--", "docs", "env")
    git(CL, *ME, "commit", "-q", "-m", what)


class Clone(unittest.TestCase):
    def tearDown(self):
        restore()

    def red(self, res, marker):
        rc, out = res
        self.assertEqual(rc, 1, out[-3000:])
        self.assertNotIn("Traceback", out)
        self.assertIn(marker, out, out[-3000:])
        return out

    def green(self, res):
        rc, out = res
        self.assertEqual(rc, 0, out[-3000:])
        return out

    def test_01_the_good_examples_on_the_clone(self):
        out = self.green(d1())
        self.assertRegex(out, r"(?m)^PAGECHECK ok tapes ")
        self.assertRegex(out.strip().split("\n")[-1], r"^PAGECHECK SUMMARY .* red=none verdict=PASS$")
        out = self.green(d3())
        self.assertIn("docs/plans/w11/ditto/b4/pred in the checked tree is what 920e38837 holds", out)
        self.assertRegex(out.strip().split("\n")[-1], r"^PAGECHECK checks=14 ok=14 wrong=0 words=\d+ verdict=PASS$")
        out = self.green(b7())
        self.assertRegex(out, r"(?m)^B7PAGE ok expectation:")
        self.assertRegex(out.strip().split("\n")[-1], r"^B7PAGE checks=\d+ ok=\d+ wrong=0 words=\d+ verdict=PASS$")
        out = self.green(sh([DITTO + "/d1/check_d1.py", "--out", DITTO + "/d1/raw/d1-j4/out/d1/d1-fresh", "--expect", DITTO + "/d1/EXPECT.txt"]))
        self.assertRegex(out, r"(?m)^D1CHECK ok files ")
        out = self.green(sh([DITTO + "/b4/b4page.py", "make", "--job", DITTO + "/b4/raw/w11b4-r1-20261222155255", "--pred-commit", B4COMMIT,
                             "--ta", TA, "--out", os.path.join(TMP, "b4page")]))
        for f in ("page-table.md", "summary.txt"):
            with open(os.path.join(TMP, "b4page", f)) as a, open(os.path.join(CL, DITTO, "b4", "page", f)) as b:
                self.assertEqual(a.read(), b.read(), "b4/page/%s is not what b4page.py writes" % f)

    def test_02_the_expectation_of_the_shadow_runs_changed_in_a_field_the_page_does_not_show(self):
        """F6: CL-PB7-R3 (left in the working tree), CL-PB7-R1 (committed)"""
        change(DITTO + "/b7/EXPECT.txt", "defect.init_anchor_lag = ", "defect.init_anchor_lag = 1")
        out = self.red(b7(), "B7PAGE wrong expectation:")
        self.assertIn("is NOT what 8b12a7be3 holds", out)
        commit("the expectation changed after the shadow runs")
        out = self.red(b7(), "B7PAGE wrong expectation:")
        self.assertIn("is NOT what 8b12a7be3 holds", out)

    def test_03_a_prediction_changed_after_the_chip_runs(self):
        """CL-PD3-R4: committed by a later commit; left in the working tree; a file added beside the predictions"""
        change(DITTO + "/b4/pred/n3.pops", None, "99999 0000\n")
        self.red(d3(), "PAGECHECK wrong b4-order:")
        commit("a prediction changed after the chip runs")
        out = self.red(d3(), "PAGECHECK wrong b4-order:")
        self.assertIn("is NOT what 920e38837 holds", out)
        restore()
        with open(os.path.join(CL, DITTO, "b4", "pred", "n9.pops"), "w") as f:
            f.write("0 0000\n")
        self.red(d3(), "PAGECHECK wrong b4-order:")

    def test_04_a_recording_changed_after_the_runs_that_read_it(self):
        change(TA, None, "0000\n")
        self.red(d1(), "PAGECHECK RED tapes ")
        self.red(d3(), "PAGECHECK wrong demo-pass:")
        restore()
        change(T0, None, "0000\n")
        self.red(d1(), "PAGECHECK RED tapes ")
        commit("a recording changed after the run")
        self.red(d1(), "PAGECHECK RED tapes ")

    def test_05_a_file_a_number_is_read_from_changed_and_not_committed(self):
        """the number itself unchanged: the file is not the named committed file any more"""
        change("docs/specs/isa.md", None, "\nA line added after the page was checked.\n")
        self.red(d3(), "PAGECHECK wrong counts:")
        restore()
        change(DITTO + "/b7/REC.md", None, "\nA line added after the page was checked.\n")
        self.red(b7(), "B7PAGE wrong numbers:")


if __name__ == "__main__":
    prog = unittest.main(exit=False, verbosity=1)
    r = prog.result
    bad = len(r.failures) + len(r.errors)
    print("FIX2CLONETEST SUMMARY tests=%d pass=%d fail=%d" % (r.testsRun, r.testsRun - bad, bad))
    sys.exit(1 if bad else 0)
