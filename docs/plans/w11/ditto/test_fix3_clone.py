#!/usr/bin/env python3
"""Tests of W11-DITTO "after B9" (2026-12-23) that need a changed repository tree: b7/WAYKEYS.txt, the table of the
keys each way of running must show, is held to a commit by the b7 page check as b7/EXPECT.txt is (main's ruling
on point 9 of the Q3 hand-back). From any directory:  python3 -I -B docs/plans/w11/ditto/test_fix3_clone.py
Last line: 'FIX3CLONETEST SUMMARY tests=N pass=P fail=F'. The scratch clone is that of test_fix2_clone.py."""
import os
import sys
import unittest

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import test_fix2_clone as c2  # noqa: E402

WAYKEYS = c2.DITTO + "/b7/WAYKEYS.txt"
setUpModule = c2.setUpModule


class WayKeys(unittest.TestCase):
    def tearDown(self):
        c2.restore()

    def red(self, what):
        rc, out = c2.b7()
        self.assertEqual(rc, 1, "%s: %s" % (what, out[-1500:]))
        self.assertNotIn("Traceback", out)
        self.assertIn("B7PAGE wrong expectation:", out, what)
        self.assertIn("WAYKEYS.txt", [x for x in out.split("\n") if x.startswith("B7PAGE wrong expectation:")][0], what)

    def test_01_green_as_committed(self):
        rc, out = c2.b7()
        self.assertEqual(rc, 0, out[-1500:])
        self.assertRegex(out, r"B7PAGE ok expectation: .*WAYKEYS\.txt in the checked tree is what [0-9a-f]{9} holds")

    def test_02_the_table_cut_in_the_working_tree(self):
        """the model's line without attn_first: b7cmp.py alone would pass the recorded files with it"""
        c2.change(WAYKEYS, " divcnt op_rej attn_first tape.start_cycle", " divcnt op_rej tape.start_cycle")
        self.red("a key less, not committed")

    def test_03_the_table_cut_and_committed(self):
        c2.change(WAYKEYS, " divcnt op_rej attn_first tape.start_cycle", " divcnt op_rej tape.start_cycle")
        c2.commit("a key less")
        self.red("a key less, committed")

    def test_04_a_comment_line_of_the_table_changed(self):
        c2.change(WAYKEYS, "# Two forms stand for several keys:", "# Two forms stand for many keys:")
        self.red("a comment reworded, not committed")

    def test_05_the_table_and_an_observation_cut_together(self):
        """the case of point 9: listing lines cut from a recorded observation file and their form cut from the table"""
        c2.change(WAYKEYS, "pc0.c<tape.scl_rise1_cycle+30..+50> listing.0x<00..40>\nmodel", "pc0.c<tape.scl_rise1_cycle+30..+50> listing.0x<00..3F>\nmodel")
        c2.change(c2.DITTO + "/b7/raw/w11b7s2-a3-20261222172435/out/b7s2/obs/control-cyclesim.obs", "listing.0x40=0532 JMP errfl\n", "")
        self.red("table and observation cut together")


class RunPage(unittest.TestCase):
    """docs/public/demo-run.md in the clone (after B9, E1): green as committed, red when a file it is held to is not
    the committed one or no longer says what the page says"""
    REC = c2.DITTO + "/b9/raw/w11b9-rec5-20261223070510"       # the job the page is bound to (since e2812367b)

    def tearDown(self):
        c2.restore()

    def check(self):
        return c2.sh([c2.DITTO + "/run/pagecheck.py", self.REC, "docs/public/demo-run.md"])

    def red(self, name, what):
        rc, out = self.check()
        self.assertEqual(rc, 1, "%s: %s" % (what, out[-1500:]))
        self.assertNotIn("Traceback", out)
        self.assertIn("RUNPAGE wrong %s:" % name, out, what)

    def test_06_green_as_committed(self):
        rc, out = self.check()
        self.assertEqual(rc, 0, out[-1500:])
        self.assertRegex(out.strip().split("\n")[-1], r"^RUNPAGE checks=(\d+) ok=\1 wrong=0 words=\d+ verdict=PASS$")

    def test_07_the_image_recipe_is_not_the_one_the_page_builds(self):
        c2.change("env/versions.env", "PYTEST_VERSION=", "PYTEST_PIN=")
        self.red("build-args", "a pin renamed, not committed")
        c2.commit("a pin renamed")
        self.red("build-args", "a pin renamed and committed: the argument has no value")
        c2.restore()
        c2.change("env/hdl/Dockerfile", "ARG VERILATOR_MIN\n", "ARG VERILATOR_MIN\nARG ONE_MORE_PIN\n")
        c2.commit("one more argument in the recipe")
        self.red("build-args", "the recipe takes an argument the page's build line does not give")

    def test_08_the_one_command_is_not_the_committed_one(self):
        c2.change(c2.DITTO + "/run-demos.sh", "--no-page-checks) PAGE=0; shift ;;", "--no-page-checks) PAGE=0; shift  ;;")
        self.red("options", "run-demos.sh changed and not committed")
        c2.restore()
        # 2026-12-24 (the pages as the reader of the public repository meets them): the page's one command now holds
        # --no-page-checks, and the checker does not hold a word of a declared command to the usage line
        # (run/pagecheck.py, in_cmd). The case is made with the option the page names in its text only, --no-red.
        # Before: the usage line without --no-page-checks; that case is no longer red (reported in b9/STATUS.txt).
        c2.change(c2.DITTO + "/run-demos.sh", "[--no-red] [--no-page-checks] d1|d3|b7|short|all ...   (see", "[--no-page-checks] d1|d3|b7|short|all ...   (see")
        c2.commit("the usage line without --no-red")
        self.red("options", "the script's usage line no longer takes an option the page names")

    def test_09_a_file_a_number_is_read_from_is_not_the_committed_one(self):
        c2.change("docs/plans/2026-09-28-p0-hdl-image-recipe.md", "1,229 s", "1,229 s ")
        self.red("numbers", "the file the build time is read from changed and not committed")


if __name__ == "__main__":
    res = unittest.main(exit=False, verbosity=1).result
    n = res.testsRun
    f = len(res.failures) + len(res.errors)
    print("FIX3CLONETEST SUMMARY tests=%d pass=%d fail=%d" % (n, n - f, f))
    sys.exit(1 if f else 0)
