# SPDX-License-Identifier: Apache-2.0
"""Tests for tools/gates/pctest_judge.py (W6-F1b item N5a, 2026-12-01; written before the tool).

pctest_judge.py is the verdict of the harden job's pctest step (env/harden/harden-job.sh): the Tiny Tapeout precheck
(tt-support-tools d66cf179, --tech ihp-sg13cmos5l) run on a known-good GDS and on its copy with one TopMetal1 (126/0)
rectangle (tools/gates/add_forbidden_shape.py). PASS only when
  good: precheck exit 0 and its results.md has exactly the 9 rows of the pinned precheck for ihp-sg13cmos5l, all ✅;
  bad:  precheck exit != 0, the same 9 rows, ❌ on exactly "KLayout Checks" (Forbidden layer TopMetal1.drawing) and
        "Layer check" (invalid layers exactly {(126, 0)}), every other row ✅.
Fixtures (fixtures/pctest/, verbatim copies, sha256 in fixtures/pctest/README):
  h1-sep-pos-results.md   the h1 GDS on 2026-09-28 (P0-3 spike, 9 rows ✅, exit 0)
  h1-sep-negd-results.md  its TopMetal1 copy on 2026-09-28 (gbneg-d, exit 1)
  n5n7b-pcgood-results.md run w6f1-n5n7b-20261201T030939Z, the h1 GDS without its LEF (Pin check ❌ Errno 2, exit 1)
  n5n7b-pcbad-results.md  the same run's TopMetal1 copy without the LEF (3 rows ❌, exit 1)
usage: tools/hostguard/hostguard.sh python3 tools/gates/tests/test_pctest_judge.py
       PCTEST_JUDGE_UNDER_TEST=<path> runs the cases against another copy."""
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SUT = os.environ.get("PCTEST_JUDGE_UNDER_TEST", os.path.join(os.path.dirname(HERE), "pctest_judge.py"))
FIX = os.path.join(HERE, "fixtures", "pctest")
GOOD = os.path.join(FIX, "h1-sep-pos-results.md")
BAD = os.path.join(FIX, "h1-sep-negd-results.md")
N_GOOD = os.path.join(FIX, "n5n7b-pcgood-results.md")
N_BAD = os.path.join(FIX, "n5n7b-pcbad-results.md")
SHA = {
    "h1-sep-pos-results.md": "110b9623329adb5831d80d501e191948194d39a4b640f24f43d3dd70857efedf",
    "h1-sep-negd-results.md": "23cbdb0b767b2f7eec9c5d1102a6a97aa0f82ece05c62c6a77e0d5e335db805c",
    "n5n7b-pcgood-results.md": "6d91fcddbe06702d7503447eab593080e86373746a907a0dbac9b89d4d65db3f",
    "n5n7b-pcbad-results.md": "bb1c11e9b607d5665b2ec6f1b0df61788ce9e215fd67e3c00bbf6bbed10a4c18",
}


def judge(good, good_rc, bad, bad_rc):
    return subprocess.run([sys.executable, SUT, "--good-md", good, "--good-rc", str(good_rc), "--bad-md", bad,
                           "--bad-rc", str(bad_rc)], capture_output=True, text=True, timeout=60)


class Base(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.t)

    def write(self, name, text):
        p = os.path.join(self.t, name)
        with open(p, "w", encoding="utf-8") as f:
            f.write(text)
        return p

    def variant(self, src, old, new, name="v.md"):
        text = open(src, encoding="utf-8").read()
        self.assertEqual(text.count(old), 1, f"fixture text {old!r} not found exactly once in {src}")
        return self.write(name, text.replace(old, new))

    def assertPass(self, r):
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertRegex(r.stdout, r"(?m)^PCTEST RESULT PASS ")
        self.assertNotIn("FAIL", r.stdout)

    def assertFail(self, r, *needles):
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertRegex(r.stdout, r"(?m)^PCTEST RESULT FAIL ")
        for n in needles:
            self.assertIn(n, r.stdout)

    def assertMalformed(self, r, needle):
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn(needle, r.stdout + r.stderr)
        self.assertNotIn("PCTEST RESULT PASS", r.stdout)


class Fixtures(Base):
    def test_fixtures_are_verbatim_copies(self):
        for name, sha in SHA.items():
            with open(os.path.join(FIX, name), "rb") as f:
                self.assertEqual(hashlib.sha256(f.read()).hexdigest(), sha, name)


class Verdict(Base):
    def test_september_pair_passes(self):
        r = judge(GOOD, 0, BAD, 1)
        self.assertPass(r)
        self.assertIn("good: exit 0, 9 rows ✅", r.stdout)
        self.assertIn("bad: exit 1, ❌ exactly KLayout Checks + Layer check {(126, 0)}, 7 rows ✅", r.stdout)

    def test_run_n5n7b_fails_on_both_sides(self):
        # the red record of the job: the GDS staged without its LEF
        r = judge(N_GOOD, 1, N_BAD, 1)
        self.assertFail(r, "good: exit 1", "good: Pin check ❌", "Errno 2", "bad: unexpected ❌ Pin check")

    def test_good_nonzero_exit(self):
        self.assertFail(judge(GOOD, 1, BAD, 1), "good: exit 1")

    def test_good_with_a_red_row(self):
        g = self.variant(GOOD, "| Boundary check | ✅ |", "| Boundary check | ❌ Fail: Shapes outside project area |")
        self.assertFail(judge(g, 0, BAD, 1), "good: Boundary check ❌")

    def test_good_missing_a_row(self):
        g = self.variant(GOOD, "| Analog pin check | ✅ |\n", "")
        self.assertFail(judge(g, 0, BAD, 1), "good: rows", "missing Analog pin check")

    def test_good_extra_row(self):
        g = self.variant(GOOD, "| Analog pin check | ✅ |\n", "| Analog pin check | ✅ |\n| Magic DRC | ✅ |\n")
        self.assertFail(judge(g, 0, BAD, 1), "good: rows", "unexpected Magic DRC")

    def test_bad_zero_exit(self):
        self.assertFail(judge(GOOD, 0, BAD, 0), "bad: exit 0")

    def test_bad_all_green(self):
        self.assertFail(judge(GOOD, 0, GOOD, 1), "bad: Layer check not ❌", "bad: KLayout Checks not ❌")

    def test_bad_layer_check_other_layer(self):
        b = self.variant(BAD, "Invalid layers in GDS: {(126, 0)}", "Invalid layers in GDS: {(126, 0), (127, 0)}")
        self.assertFail(judge(GOOD, 0, b, 1), "bad: Layer check")

    def test_bad_layer_check_wrong_layer(self):
        b = self.variant(BAD, "Invalid layers in GDS: {(126, 0)}", "Invalid layers in GDS: {(134, 0)}")
        self.assertFail(judge(GOOD, 0, b, 1), "bad: Layer check")

    def test_bad_klayout_checks_green(self):
        b = self.variant(BAD, "| KLayout Checks | ❌ Fail: Forbidden layer TopMetal1.drawing found in "
                              "/work/spike-campaign/gbneg-d/tt_submission/tt_um_hgdfub_protoemu.gds |",
                         "| KLayout Checks | ✅ |")
        self.assertFail(judge(GOOD, 0, b, 1), "bad: KLayout Checks not ❌")

    def test_bad_klayout_checks_other_reason(self):
        b = self.variant(BAD, "Forbidden layer TopMetal1.drawing found", "Top macro name mismatch: expected x, got y")
        self.assertFail(judge(GOOD, 0, b, 1), "bad: KLayout Checks")

    def test_bad_extra_red_row(self):
        b = self.variant(BAD, "| Pin check | ✅ |", "| Pin check | ❌ Fail: [Errno 2] No such file or directory: 'x.lef' |")
        self.assertFail(judge(GOOD, 0, b, 1), "bad: unexpected ❌ Pin check")

    def test_bad_missing_a_row(self):
        b = self.variant(BAD, "| Cell name check | ✅ |\n", "")
        self.assertFail(judge(GOOD, 0, b, 1), "bad: rows", "missing Cell name check")

    def test_rows_out_of_order(self):
        text = open(GOOD, encoding="utf-8").read()
        a, b = "| Boundary check | ✅ |\n", "| Layer check | ✅ |\n"
        g = self.write("g.md", text.replace(a, "@@").replace(b, a).replace("@@", b))
        self.assertFail(judge(g, 0, BAD, 1), "good: rows")

    def test_result_cell_with_text_after_tick(self):
        g = self.variant(GOOD, "| Layer check | ✅ |", "| Layer check | ✅ but see log |")
        self.assertFail(judge(g, 0, BAD, 1), "good: Layer check")


class Malformed(Base):
    def test_unreadable(self):
        self.assertMalformed(judge(os.path.join(self.t, "none.md"), 0, BAD, 1), "pctest_judge:")

    def test_no_table(self):
        g = self.write("g.md", "INFO: precheck crashed\n")
        self.assertMalformed(judge(g, 0, BAD, 1), "no results table")

    def test_header_without_rows(self):
        g = self.write("g.md", "# Tiny Tapeout Precheck Results\n\n| Check | Result |\n|-----------|--------|\n\n")
        self.assertMalformed(judge(g, 0, BAD, 1), "no rows")

    def test_duplicate_row(self):
        g = self.variant(GOOD, "| Layer check | ✅ |\n", "| Layer check | ✅ |\n| Layer check | ✅ |\n")
        self.assertMalformed(judge(g, 0, BAD, 1), "twice")

    def test_rc_not_integer(self):
        r = subprocess.run([sys.executable, SUT, "--good-md", GOOD, "--good-rc", "x", "--bad-md", BAD, "--bad-rc", "1"],
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("usage: pctest_judge.py", r.stderr)

    def test_missing_argument(self):
        r = subprocess.run([sys.executable, SUT, "--good-md", GOOD, "--good-rc", "0"], capture_output=True, text=True,
                           timeout=60)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("usage: pctest_judge.py", r.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
