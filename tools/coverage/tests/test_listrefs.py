"""Tests of closure_report.py --list-refs and tools/coverage/stage-refs.sh (W6-C3 round 3, ruling W6-57; tools/coverage/
README.md C.26). Written 2026-12-02 by W6-C3 role 乙 before the option and the helper exist, after the W定15 regression
rerun main-reg2 (docs/plans/w6-c4/raw/main-reg2-20261202203327.txt, lines 15-21): its stage root, made by
docs/plans/w6-c4/bmrun.sh, lacked the receipt that the calibration row of the tool names, and every COV test that runs
the tool was INVALID (COV-TESTS wrong=7, RUNSET closure_exit=3); W6-47 failed the same way (model/bins-reclass.tsv).
The class: a caller stages fixed path lists, the tool reads files that its tables name. The cure tested here: the tool
lists every file it reads by itself (--list-refs, exit 1 naming each missing one), and one helper used by every
runner stages the listed files of the staged commit and fails before the build-machine run when one is still missing.
Run (C.12):
  PYTHONDONTWRITEBYTECODE=1 tools/hostguard/hostguard.sh python3 -m unittest -v tools/coverage/tests/test_listrefs.py
"""
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import r3forms as F  # noqa: E402
from test_closure_report import BINS, ROOT, TOOL  # noqa: E402
from test_round3 import PKG, RAWNAME, R3Base  # noqa: E402
from test_tighten import S1, sha  # noqa: E402

HELPER = ROOT / "tools/coverage/stage-refs.sh"
HG = ROOT / "tools/hostguard/hostguard.sh"
# the stage of docs/plans/w6-c4/bmrun.sh (its PATHS without the OCaml sources and hw/: the files the tool reads)
C4_PATHS = ("model/bins.tsv", "model/bins-reclass.tsv", "tools/coverage", "docs/plans/w4-runset", "docs/plans/w6-c4")


def list_refs(root, *extra, tool=TOOL):
    p = subprocess.run([sys.executable, "-I", str(tool), "--root", str(root), "--list-refs"] + list(extra),
                       capture_output=True, text=True, timeout=300, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    refs = {}
    for ln in p.stdout.split("\n"):
        f = ln.split("\t")
        if f[0] == "REF" and len(f) >= 3:
            refs[f[1]] = f[2]
    return p.returncode, p.stdout + p.stderr, refs


class TListRefs(R3Base):
    def lr(self, *extra):
        """corrected 2026-12-02 before the first green run (same commit series): the temporary --root has no
        model/bins.tsv, so the tool is given --bins as TBase.run_tool gives it; measured: the first run on the new
        option listed model/bins.tsv MISSING in 3 tests (the docs/plans/w6-c3/STATUS.txt round-3 part)."""
        return list_refs(self.tmp, "--bins", str(BINS), *extra)

    def official_set(self):
        rows = self.both("l1", declares=[(S1, "none")], hits=[(S1, "-", "cmp", 1, 1)])
        tb = self.tables(rows)
        self.calibrate()
        return rows, tb

    def test_lists_what_the_tool_reads(self):
        """The fixed inputs, the calibration row's raw output and run record, every record file the tables cite."""
        self.official_set()
        rc, out, refs = self.lr()
        self.assertEqual(rc, 0, out)
        for rel in ("model/bins-reclass.tsv", "tools/coverage/props.tsv", "tools/coverage/held.tsv",
                    "tools/coverage/calibration.tsv", "tools/coverage/cases.tsv", "tools/coverage/reviewed.tsv",
                    "tools/coverage/changes.tsv", "%s/raw/%s" % (PKG, RAWNAME), "%s/bm-runs.txt" % PKG,
                    "rev/records.txt", "tools/coverage/pred/b99_t.ml"):
            self.assertEqual(refs.get(rel), "present", "%s: %s" % (rel, out))
        self.assertRegex(out, r"(?m)^REFS\trefs=[0-9]+\tpresent=[0-9]+\tmissing=0$")

    def test_missing_refs_named(self):
        """A stage without the calibration raw output or a review record: exit 1, each missing file named."""
        self.official_set()
        os.remove(self.tmp / PKG / "raw" / RAWNAME)
        os.remove(self.tmp / "rev/records.txt")
        rc, out, refs = self.lr()
        self.assertEqual(rc, 1, out)
        self.assertEqual(refs.get("%s/raw/%s" % (PKG, RAWNAME)), "MISSING", out)
        self.assertEqual(refs.get("rev/records.txt"), "MISSING", out)
        self.assertRegex(out, r"(?m)^REFS\trefs=[0-9]+\tpresent=[0-9]+\tmissing=2$")

    def test_ref_outside_root_is_missing(self):
        rows, tb = self.official_set()
        text = pathlib.Path(tb["cases"]).read_text().replace("rev/records.txt:", "../elsewhere/records.txt:")
        self.w("tools/coverage/cases.tsv", text)
        rc, out, refs = self.lr()
        self.assertEqual(rc, 1, out)
        self.assertEqual(refs.get("../elsewhere/records.txt"), "MISSING", out)

    def test_other_tool_row_not_listed(self):
        """C.23 round 3: a row of another tool's sha256 is never opened, so its files are not refs."""
        self.w("tools/coverage/calibration.tsv", "%s\n%s\t2026-12-02\t%s/raw/other.txt\t%s\t3\t9\n" % (
            F.CALIB_H, "a" * 64, PKG, "b" * 64))
        rc, out, refs = self.lr()
        self.assertEqual(rc, 0, out)
        self.assertNotIn("%s/raw/other.txt" % PKG, refs)

    def test_no_runs_with_list_refs(self):
        rc, out, _r = self.lr("runs")
        self.assertEqual(rc, 2, out)

    def test_repository_tree(self):
        """Control: the working tree of the repository holds every file the tool reads by itself."""
        rc, out, refs = list_refs(ROOT)
        self.assertEqual(rc, 0, out)
        self.assertIn("tools/coverage/cases.tsv", refs)


@unittest.skipUnless(shutil.which("git") and (ROOT / ".git").exists(), "needs the git repository")
class TStageRefs(unittest.TestCase):
    """The stage of docs/plans/w6-c4/bmrun.sh (git archive of HEAD, raw/ directories removed), with the working tree's
    closure_report.py over HEAD's (so that the option under test is the one of this tree)."""

    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.stage = pathlib.Path(self._td.name) / "stage"
        self.stage.mkdir()
        a = subprocess.run(["git", "-C", str(ROOT), "archive", "HEAD"] + list(C4_PATHS), capture_output=True,
                           check=True, timeout=300).stdout
        subprocess.run(["tar", "-x", "-C", str(self.stage)], input=a, check=True, timeout=300)
        for d in ("docs/plans/w4-runset/raw", "docs/plans/w6-c4/raw"):
            shutil.rmtree(self.stage / d, ignore_errors=True)
        shutil.copyfile(TOOL, self.stage / "tools/coverage/closure_report.py")
        self.tool = self.stage / "tools/coverage/closure_report.py"

    def tearDown(self):
        self._td.cleanup()

    def helper(self):
        p = subprocess.run(["bash", str(HELPER), str(self.stage), "HEAD", str(ROOT)], capture_output=True, text=True,
                           timeout=600, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        return p.returncode, p.stdout + p.stderr

    def test_c4_stage_lacks_refs(self):
        """The stated bad input: the w6-c4 stage alone misses the review records the case table cites."""
        rc, out, refs = list_refs(self.stage, tool=self.tool)
        self.assertEqual(rc, 1, out)
        self.assertEqual(refs.get("docs/plans/w4-n-pred1-review/review.md"), "MISSING", out)

    def test_helper_makes_the_stage_self_sufficient(self):
        rc, out = self.helper()
        self.assertEqual(rc, 0, out)
        self.assertRegex(out, r"(?m)^STAGE-REFS OK refs=[0-9]+ added=[1-9][0-9]*$")
        rc, out, refs = list_refs(self.stage, tool=self.tool)
        self.assertEqual(rc, 0, out)
        self.assertEqual(refs.get("docs/plans/w4-n-pred1-review/review.md"), "present", out)

    def test_helper_fails_on_a_ref_git_lacks(self):
        """A ref that the staged commit does not hold (a review record that was never committed): exit 1, named."""
        cases = self.stage / "tools/coverage/cases.tsv"
        lines = cases.read_text().split("\n")
        f = lines[1].split("\t")
        # corrected 2026-12-03 (W6-C3 round 4; README C.18 round 4 adds bin_sha256 before review; measured
        # docs/plans/w6-c3/raw/local/r4-listrefs-fixture-20261203.txt: with the round-4 cases.tsv committed, column 3
        # is bin_sha256, so the edit no longer touched the review ref and the helper passed): the review column by name
        f[lines[0].split("\t").index("review")] = "docs/plans/no-such-package/review.md:1"
        lines[1] = "\t".join(f)
        cases.write_text("\n".join(lines))
        rc, out = self.helper()
        self.assertEqual(rc, 1, out)
        self.assertIn("STAGE-REFS MISSING docs/plans/no-such-package/review.md", out)


if __name__ == "__main__":
    unittest.main()
