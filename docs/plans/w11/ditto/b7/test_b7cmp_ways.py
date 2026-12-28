#!/usr/bin/env python3
"""Tests of the keys each way of running must show (W11-DITTO B7, ruling Q3 of checker fix 2, 2026-12-23):
docs/plans/w11/ditto/b7/WAYKEYS.txt declares them per way, b7cmp.py is red when a declared key of the run's way is
missing from the observation file, and "not observed" is a legal outcome only for a key the way does not declare.
No simulator. From the repository root:  python3 -I docs/plans/w11/ditto/b7/test_b7cmp_ways.py
Last line: 'B7WAYSTEST SUMMARY tests=N pass=P fail=F'.
The observation files are those of the run of record (raw/w11b7s2-a3-20261222172435/out/b7s2/obs, read, never
written) and copies of them cut here; the expectation is the committed EXPECT.txt."""
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.join(HERE, "b7cmp.py")
TABLE = os.path.join(HERE, "b7table.py")
EXPECT = os.path.join(HERE, "EXPECT.txt")
WAYKEYS = os.path.join(HERE, "WAYKEYS.txt")
RUN = os.path.join(HERE, "raw", "w11b7s2-a3-20261222172435", "out", "b7s2")
NAMES = ["%s-%s" % (s, w) for s in ("defect", "control") for w in ("cyclesim", "model", "rtl")]
TMP = tempfile.mkdtemp(prefix="b7ways-")
MANDATORY = ("way", "session", "divcnt", "latch.", "tape.")          # the keys b7cmp.py asked of every way before Q3


def rd(p):
    with open(p) as f:
        return f.read()


def wr(name, text):
    p = os.path.join(TMP, name)
    with open(p, "w") as f:
        f.write(text)
    return p


def rec(name):
    return os.path.join(RUN, "obs", name + ".obs")


def key(line):
    return line.partition("=")[0]


def run(*args):
    p = subprocess.run([sys.executable, "-I", TOOL, *args], capture_output=True, text=True)
    out = p.stdout + p.stderr
    last = [x for x in out.splitlines() if x.startswith("B7CMP SUMMARY")]
    s = dict(kv.split("=", 1) for kv in last[-1].split()[2:]) if last else {}
    return p.returncode, out, s


def cmp_(obs, *more):
    return run("--expect", EXPECT, "--obs", obs, *more)


def without(name, drop):
    """the recorded file NAME without the lines whose key DROP(key) holds for; comment lines stay"""
    return "".join(x + "\n" for x in rd(rec(name)).splitlines() if x.startswith("#") or not drop(key(x)))


class Ways(unittest.TestCase):
    def red(self, r, what, rc=1):
        self.assertEqual(r[0], rc, "%s: %s" % (what, r[1][-600:]))
        self.assertNotIn("verdict=PASS", r[1], what)
        self.assertNotIn("Traceback", r[1], what)

    def test_01_each_ways_full_file_is_green_and_gives_the_recorded_row(self):
        for n in NAMES:
            row = os.path.join(TMP, "row-%s.json" % n)
            rc, out, s = cmp_(rec(n), "--row", row)
            self.assertEqual((rc, s.get("verdict"), s.get("different")), (0, "PASS", "0"), "%s: %s" % (n, out[-400:]))
            self.assertNotIn("B7CMP MISSING", out, n)
            a, b = json.loads(rd(row)), json.loads(rd(os.path.join(RUN, "rows", n + ".json")))
            a.pop("expect_sha256", None)
            b.pop("expect_sha256", None)
            self.assertEqual(a, b, "%s: the row made now is not the recorded row" % n)
            self.assertEqual(out.strip().splitlines(), rd(os.path.join(RUN, "cmp", n + ".txt")).strip().splitlines(),
                             "%s: the lines printed now are not the recorded lines" % n)

    def test_02_a_file_cut_after_the_mandatory_keys_is_red(self):
        """the cut of the ruling: only the keys b7cmp.py asked of every way before Q3 are left"""
        for n in NAMES:
            text = without(n, lambda k: not k.startswith(MANDATORY))
            self.assertIn("tape.ninth_clock_end=", text)
            self.assertNotIn("listing.", text)
            r = cmp_(wr("cut-%s.obs" % n, text))
            self.red(r, n)
            self.assertIn("verdict=FAIL", r[1], n)
            self.assertRegex(r[1], r"(?m)^B7CMP MISSING way=%s keys=\d+ " % n.split("-")[1], n)

    def test_03_a_plain_truncation_is_red_at_every_line(self):
        for n in ("defect-rtl", "control-model", "control-cyclesim"):
            lines = rd(rec(n)).splitlines()
            for keep in range(0, len(lines)):
                r = cmp_(wr("trunc.obs", "".join(x + "\n" for x in lines[:keep])))
                self.assertIn(r[0], (1, 2), "%s cut to %d lines: %s" % (n, keep, r[1][-300:]))
                self.assertNotIn("verdict=PASS", r[1], "%s cut to %d lines" % (n, keep))
                self.assertNotIn("Traceback", r[1], "%s cut to %d lines" % (n, keep))

    def test_04_a_file_cut_inside_its_last_line_is_refused(self):
        for n in ("defect-cyclesim", "control-rtl"):
            text = rd(rec(n))
            self.assertTrue(text.endswith("\n"))
            for cut in (1, 4):
                r = cmp_(wr("mid.obs", text[:-cut]))
                self.red(r, "%s less %d characters" % (n, cut), rc=2)
                self.assertIn("B7CMP REFUSED", r[1])

    def test_05_every_single_declared_key_is_asked_for(self):
        """not only the last ones: the recorded file with one line taken out is red, whichever line"""
        for n in ("defect-model", "control-rtl", "control-cyclesim"):
            keys = [key(x) for x in rd(rec(n)).splitlines() if x and not x.startswith("#")]
            self.assertGreater(len(keys), 100, n)
            for k in keys:
                r = cmp_(wr("one.obs", without(n, lambda x: x == k)))
                self.assertIn(r[0], (1, 2), "%s without %s: %s" % (n, k, r[1][-300:]))
                self.assertNotIn("verdict=PASS", r[1], "%s without %s" % (n, k))
                if k not in ("way", "session"):
                    self.assertEqual(r[0], 1, "%s without %s" % (n, k))
                    if k != "tape.scl_rise1_cycle":            # without it the cycles of core0's PC cannot be placed
                        self.assertRegex(r[1], r"(?m)^B7CMP MISSING way=\S+ keys=1 .*: %s$" % re.escape(k), "%s without %s" % (n, k))

    def test_06_a_key_one_way_declares_and_another_does_not(self):
        """attn_first: the offline replay and the model declare it, the chip's run does not (its recorded files do
        not hold it: the latch is read after the run)"""
        self.assertNotIn("attn_first=", rd(rec("defect-rtl")))
        rc, out, s = cmp_(rec("defect-rtl"))                    # absent and not declared: not observed, green
        self.assertEqual((rc, s.get("verdict")), (0, "PASS"), out)
        self.assertRegex(out, r"B7CMP not-observed +defect\.latch_written_at_edge ")
        for n in ("defect-cyclesim", "defect-model"):          # absent and declared: red, and not "not observed"
            r = cmp_(wr("noattn.obs", without(n, lambda k: k == "attn_first")))
            self.red(r, n)
            self.assertRegex(r[1], r"B7CMP DIFFERENT +defect\.latch_written_at_edge .*no observation", n)
            self.assertNotRegex(r[1], r"B7CMP not-observed +defect\.latch_written_at_edge ", n)
        for n in ("control-cyclesim", "control-model"):        # the control has no field that reads it: red all the same
            r = cmp_(wr("noattn.obs", without(n, lambda k: k == "attn_first")))
            self.red(r, n)
            self.assertRegex(r[1], r"(?m)^B7CMP MISSING way=\S+ keys=1 .*: attn_first$", n)

    def test_07_the_pc_and_the_listing_are_declared_by_all_three_ways(self):
        for n in ("defect-cyclesim", "defect-model", "defect-rtl"):
            r = cmp_(wr("nopc.obs", without(n, lambda k: k.startswith("pc0."))))
            self.red(r, n)
            for f in ("predicting_pc", "reference_cycle", "pc_instruction"):
                self.assertRegex(r[1], r"B7CMP DIFFERENT +defect\.%s " % f, n)
            self.assertNotRegex(r[1], r"B7CMP not-observed +defect\.(predicting_pc|reference_cycle|pc_instruction) ", n)
            r = cmp_(wr("nolst.obs", without(n, lambda k: k.startswith("listing."))))
            self.red(r, n)
            for f in ("pc_instruction", "predicting_instruction"):
                self.assertRegex(r[1], r"B7CMP DIFFERENT +defect\.%s " % f, n)
            r = cmp_(wr("nolst1.obs", without(n, lambda k: k == "listing.0x1C")))
            self.red(r, n)
            self.assertRegex(r[1], r"B7CMP DIFFERENT +defect\.predicting_instruction ", n)

    def ways(self, change):
        text = rd(WAYKEYS)
        new = change(text)
        self.assertNotEqual(new, text)
        return wr("WAYKEYS-changed.txt", new)

    def test_08_as_declared_with_another_table(self):
        """the outcome follows the table: a way that does not declare a key may leave it out (not observed, green), a
        way that declares a key its file does not hold is red"""
        def less(text):                                         # the model's line without attn_first and core0's PC
            out = []
            for x in text.splitlines():
                if x.startswith("model = "):
                    x = " ".join(k for k in x.split() if k != "attn_first" and not k.startswith("pc0."))
                out.append(x)
            return "\n".join(out) + "\n"
        w = self.ways(less)
        obs = wr("model-less.obs", without("defect-model", lambda k: k == "attn_first" or k.startswith("pc0.")))
        rc, out, s = cmp_(obs, "--ways", w)
        self.assertEqual((rc, s.get("verdict")), (0, "PASS"), out)
        for f in ("latch_written_at_edge", "predicting_pc", "reference_cycle"):
            self.assertRegex(out, r"B7CMP not-observed +defect\.%s " % f)
        self.red(cmp_(obs), "the same file with the committed table")
        w = self.ways(lambda t: re.sub(r"(?m)^(rtl = .* divcnt) ", r"\1 attn_first ", t))
        r = cmp_(rec("defect-rtl"), "--ways", w)                # declared for the chip's run too: its recorded file is red
        self.red(r, "rtl with attn_first declared")
        self.assertRegex(r[1], r"B7CMP DIFFERENT +defect\.latch_written_at_edge .*no observation")
        rc, out, s = cmp_(rec("defect-model"), "--ways", w)     # another way's line does not touch this way
        self.assertEqual((rc, s.get("verdict")), (0, "PASS"), out)

    def test_09_a_table_that_is_missing_cut_or_not_understood_is_refused(self):
        r = cmp_(rec("defect-model"), "--ways", os.path.join(TMP, "none.txt"))
        self.red(r, "no table", rc=2)
        self.assertIn("B7CMP REFUSED", r[1])
        for what, change in (("a way less", lambda t: "".join(x + "\n" for x in t.splitlines() if not x.startswith("rtl = "))),
                             ("a way twice", lambda t: t + [x for x in t.splitlines() if x.startswith("model = ")][0] + "\n"),
                             ("a key twice", lambda t: t.replace("cyclesim = way ", "cyclesim = way way ")),
                             ("a form it does not know", lambda t: t.replace("listing.0x<", "listing.<")),
                             ("a line it does not know", lambda t: t + "other = way session\n"),
                             ("an empty way", lambda t: re.sub(r"(?m)^model = .*$", "model =", t))):
            r = cmp_(rec("defect-cyclesim"), "--ways", self.ways(change))
            self.red(r, what, rc=2)
            self.assertIn("B7CMP REFUSED", r[1], what)

    def test_10_the_table_declares_the_keys_the_recorded_files_hold(self):
        """every key of each recorded observation file is declared for its way, and nothing else is"""
        sys.path.insert(0, HERE)
        import b7cmp
        ways = b7cmp.read_ways(WAYKEYS)
        self.assertEqual(sorted(ways), ["cyclesim", "model", "rtl"])
        for n in NAMES:
            obs = b7cmp.read_obs(rec(n))
            keys, unplaced = b7cmp.declared(ways[obs["way"]], obs)
            self.assertEqual(unplaced, [], n)
            self.assertEqual(sorted(keys), sorted(obs), n)
        self.assertNotIn("attn_first", ways["rtl"])
        self.assertIn("attn_first", ways["cyclesim"])
        self.assertIn("attn_first", ways["model"])

    def test_11_the_table_tool_refuses_the_row_of_a_cut_file(self):
        rows = []
        for n in NAMES:
            row = os.path.join(TMP, "t-%s.json" % n)
            obs = rec(n) if n != "control-model" else wr("cut.obs", without(n, lambda k: k.startswith("listing.")))
            rc, out, s = cmp_(obs, "--row", row)
            self.assertEqual(rc, 0 if n != "control-model" else 1, out[-300:])
            rows.append(row)
        p = subprocess.run([sys.executable, "-I", TABLE, "--out", os.path.join(TMP, "table.md"), *rows], capture_output=True, text=True)
        self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
        self.assertRegex(p.stdout + p.stderr, r"B7TABLE REFUSED .*control-model.*does not hold every key")


if __name__ == "__main__":
    res = unittest.main(exit=False, verbosity=1).result
    n = res.testsRun
    f = len(res.failures) + len(res.errors)
    print("B7WAYSTEST SUMMARY tests=%d pass=%d fail=%d" % (n, n - f, f))
    sys.exit(1 if f else 0)
