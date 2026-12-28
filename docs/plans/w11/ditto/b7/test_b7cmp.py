#!/usr/bin/env python3
"""Tests of b7cmp.py (W11-DITTO B7 stage 2): the field-by-field comparison of one run with EXPECT.txt.
No simulator. From the repository root:  python3 -I docs/plans/w11/ditto/b7/test_b7cmp.py
Last line: 'B7CMPTEST SUMMARY tests=N pass=P fail=F'.
The expectation used is the committed docs/plans/w11/ditto/b7/EXPECT.txt (not written by the author of this tool);
the observation files are constructed here: one that says what EXPECT.txt says, and bad ones.

Changed 2026-12-23 for main's ruling Q3 of checker fix 2 (each way declares the keys it must show, WAYKEYS.txt beside
EXPECT.txt; b7cmp.py is red on a file without one of them; "not observed" is legal only for a key the way does not
declare). What changed here and why, each place marked (Q3):
  - the constructed files are whole files of their way (`whole`, `as_way`): core0's PC in the 21 cycles of the
    window, the listing 0x00..0x40 and the way's own keys, with fillers where no field reads the value. The files
    of before held only the keys a field reads and are cut files by the ruling.
  - the constructed model file holds attn_first, as the model's way declares and as the recorded run's file does;
    only the chip's file is without it. So the counts of the six constructed runs are those of the recorded run:
    44 comparisons from the shadow (was 43), one comparison not observable in one way (was two), and the model's
    cell of latch_written_at_edge is '=' / 21384 (was a dash). Tests 10, 11, 13, 14, 16.
  - test 08: a model file without attn_first and core0's PC was green with three fields not-observed; by the ruling
    it is red. The test now asserts that, and keeps the assertion of before under a table in which the model does
    not declare those keys, and for the chip's file (no attn_first, not declared) with the committed table.
  - test 15 (a model run without the PC is shown with a dash): made with that same table, the assertions as before."""
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.join(HERE, "b7cmp.py")
EXPECT = os.path.join(HERE, "EXPECT.txt")
WAYKEYS = os.path.join(HERE, "WAYKEYS.txt")
TMP = tempfile.mkdtemp(prefix="b7cmp-")


def whole(d):
    """(Q3) d as a whole observation file of its way, as WAYKEYS.txt declares it; the values added are fillers that
    no field reads"""
    d = dict(d)
    r1 = int(d["tape.scl_rise1_cycle"])
    for c in range(r1 + 30, r1 + 51):
        d.setdefault("pc0.c%d" % c, "0x1B")
    for p in range(0x41):
        d.setdefault("listing.0x%02X" % p, "0000 (a line no field reads)")
    if d["way"] == "rtl":
        d.pop("attn_first", None)                              # the chip's run reads the latch after the run
        d.update({k: d.get(k, "0") for k in ("attn", "listen", "busy", "op_rej", "probe.R")})
    else:
        d.setdefault("attn_first", "none")
        if d["way"] == "model":
            d.setdefault("op_rej", "0")
    return d


def as_way(good, ses, way):
    """(Q3) the good file of one session as the whole file of another way"""
    return whole(dict(good, session=ses, way=way))


def ways_without(way, drop):
    """(Q3) the committed table with the keys DROP(key) holds for taken out of WAY's line"""
    out = []
    with open(WAYKEYS) as f:
        for x in f.read().splitlines():
            if x.startswith(way + " = "):
                x = " ".join(k for k in x.split(" ") if not drop(k))
            out.append(x)
    p = os.path.join(TMP, "WAYKEYS-less-%s.txt" % way)
    with open(p, "w") as f:
        f.write("\n".join(out) + "\n")
    return p


GOOD_DEFECT = {"way": "cyclesim", "session": "defect", "latch.kind": "1", "latch.cycle": "21383", "latch.core": "0",
               "latch.pc": "0x14", "latch.vpin": "0", "latch.expected": "0", "latch.observed": "1", "latch.err": "2",
               "latch.code": "0x00", "divcnt": "1", "attn_first": "21384", "tape.start_cycle": "21191",
               "tape.scl_rise1_cycle": "21341", "tape.ninth_clock_end": "23041", "listing.0x14": "4000 bit: WAIT TICK",
               "listing.0x1C": "C530 INB vp1, ss vp0.OUT=0", "pc0.c21379": "0x1C", "pc0.c21380": "0x1D",
               "pc0.c21381": "0x14", "pc0.c21382": "0x14", "pc0.c21383": "0x14"}
GOOD_DEFECT = whole(GOOD_DEFECT)                                # (Q3)
GOOD_CONTROL = {"way": "model", "session": "control", "latch.kind": "0", "latch.cycle": "0", "latch.core": "0",
                "latch.pc": "0x00", "latch.vpin": "0", "latch.expected": "0", "latch.observed": "0", "latch.err": "0",
                "latch.code": "0x00", "divcnt": "0", "tape.start_cycle": "21249", "tape.scl_rise1_cycle": "21369",
                "tape.ninth_clock_end": "22218"}
GOOD_CONTROL = whole(GOOD_CONTROL)                              # (Q3)
DEFECT_FIELDS = 21
CONTROL_FIELDS = 6


def obs(name, d):
    p = os.path.join(TMP, name)
    with open(p, "w") as f:
        f.write("# test\n" + "".join("%s=%s\n" % kv for kv in d.items()))
    return p


def run(*args):
    p = subprocess.run([sys.executable, "-I", TOOL, *args], capture_output=True, text=True)
    out = p.stdout + p.stderr
    last = [x for x in out.splitlines() if x.startswith("B7CMP SUMMARY")]
    s = dict(kv.split("=", 1) for kv in last[-1].split()[2:]) if last else {}
    return p.returncode, out, s


class Cmp(unittest.TestCase):
    def test_01_defect_as_expected(self):
        rc, out, s = run("--expect", EXPECT, "--obs", obs("d.obs", GOOD_DEFECT))
        self.assertEqual((rc, s.get("verdict"), s.get("different")), (0, "PASS", "0"), out)
        self.assertEqual((s.get("session"), s.get("way")), ("defect", "cyclesim"))
        eq = ("latch", "core", "vpin", "expected", "observed", "err", "code", "pc", "cycle", "latch_written_at_edge",
              "in_first_byte", "first_byte_ninth_clock_end", "failing_prediction_anchor_cycle", "init_anchor_cycle",
              "pc_instruction", "predicting_instruction", "predicting_pc", "reference_cycle")
        for f in eq:
            self.assertRegex(out, r"B7CMP equal +defect\.%s " % f)
        self.assertEqual(s.get("equal"), str(len(eq)))
        # the fields no run shows are listed, not silently dropped
        for f in ("init_anchor_lag", "init_anchor_reference_cycle", "vpin_line"):
            self.assertRegex(out, r"B7CMP not-observed +defect\.%s " % f)
        self.assertEqual(int(s["equal"]) + int(s["not_observed"]), DEFECT_FIELDS)

    def test_02_control_as_expected(self):
        rc, out, s = run("--expect", EXPECT, "--obs", obs("c.obs", GOOD_CONTROL))
        self.assertEqual((rc, s.get("verdict"), s.get("different")), (0, "PASS", "0"), out)
        for f in ("latch", "latch_fields", "divergence_count", "init_anchor_cycle"):
            self.assertRegex(out, r"B7CMP equal +control\.%s " % f)
        self.assertEqual(int(s["equal"]) + int(s["not_observed"]), CONTROL_FIELDS)

    def test_03_every_observed_field_is_compared(self):
        for key, bad, field in (("latch.kind", "2", "latch"), ("latch.kind", "0", "latch"), ("latch.cycle", "21384", "cycle"),
                                ("latch.cycle", "21382", "cycle"), ("latch.core", "1", "core"), ("latch.pc", "0x15", "pc"),
                                ("latch.vpin", "1", "vpin"), ("latch.expected", "1", "expected"), ("latch.observed", "0", "observed"),
                                ("latch.err", "-2", "err"), ("latch.err", "1", "err"), ("latch.code", "0x01", "code"),
                                ("attn_first", "21385", "latch_written_at_edge"), ("attn_first", "none", "latch_written_at_edge"),
                                ("tape.ninth_clock_end", "23040", "first_byte_ninth_clock_end"),
                                ("tape.scl_rise1_cycle", "21340", "failing_prediction_anchor_cycle"),
                                ("tape.start_cycle", "21192", "init_anchor_cycle"),
                                ("listing.0x14", "4001 bit: WAIT TICK", "pc_instruction"),
                                ("listing.0x14", "4000 WAIT TICK", "pc_instruction"),
                                ("pc0.c21381", "0x13", "pc_instruction"),
                                ("pc0.c21380", "0x14", "pc_instruction"),
                                ("listing.0x1C", "C530 INB vp1", "predicting_instruction"),
                                ("pc0.c21379", "0x1B", "predicting_pc"),
                                ("pc0.c21379", "0x1B", "reference_cycle")):
            d = dict(GOOD_DEFECT)
            d[key] = bad
            rc, out, s = run("--expect", EXPECT, "--obs", obs("bad.obs", d))
            self.assertEqual((rc, s.get("verdict")), (1, "FAIL"), "%s=%s: %s" % (key, bad, out))
            self.assertRegex(out, r"B7CMP DIFFERENT +defect\.%s " % field, "%s=%s" % (key, bad))

    def test_04_a_late_latch_is_not_in_the_first_byte(self):
        d = dict(GOOD_DEFECT)
        d["latch.cycle"] = "23041"
        rc, out, s = run("--expect", EXPECT, "--obs", obs("late.obs", d))
        self.assertEqual(rc, 1, out)
        self.assertRegex(out, r"B7CMP DIFFERENT +defect\.in_first_byte ")

    def test_05_control_with_a_divergence(self):
        for key, bad, field in (("divcnt", "1", "divergence_count"), ("latch.kind", "1", "latch"), ("latch.pc", "0x14", "latch_fields"),
                                ("latch.cycle", "5", "latch_fields")):
            d = dict(GOOD_CONTROL)
            d[key] = bad
            rc, out, s = run("--expect", EXPECT, "--obs", obs("badc.obs", d))
            self.assertEqual((rc, s.get("verdict")), (1, "FAIL"), out)
            self.assertRegex(out, r"B7CMP DIFFERENT +control\.%s " % field)

    def test_06_one_expected_field_changed(self):
        """the red check of the dispatch: EXPECT.txt with one field changed no longer passes on the good run"""
        with open(EXPECT) as f:
            text = f.read()
        for a, b, field in (("defect.cycle = 21383", "defect.cycle = 21384", "cycle"), ("defect.err = +2", "defect.err = +1", "err"),
                            ("defect.pc = 0x14", "defect.pc = 0x1C", "pc"), ("defect.latch = LATE", "defect.latch = EXTRA", "latch"),
                            ("control.divergence_count = 0", "control.divergence_count = 1", "divergence_count")):
            self.assertEqual(text.count(a), 1, a)
            p = os.path.join(TMP, "EXPECT-changed.txt")
            with open(p, "w") as f:
                f.write(text.replace(a, b))
            good = GOOD_CONTROL if a.startswith("control") else GOOD_DEFECT
            rc, out, s = run("--expect", p, "--obs", obs("d.obs", good))
            self.assertEqual((rc, s.get("verdict")), (1, "FAIL"), out)
            self.assertRegex(out, r"B7CMP DIFFERENT +%s\.%s " % (a.split(".")[0], field))

    def test_07_the_controls_run_given_as_the_defects(self):
        d = dict(GOOD_CONTROL, session="defect", way="cyclesim")
        rc, out, s = run("--expect", EXPECT, "--obs", obs("swap.obs", d))
        self.assertEqual((rc, s.get("verdict")), (1, "FAIL"), out)
        self.assertRegex(out, r"B7CMP DIFFERENT +defect\.latch ")
        self.assertRegex(out, r"B7CMP DIFFERENT +defect\.init_anchor_cycle ")

    def test_08_missing_observations_and_bad_files(self):
        d = dict(GOOD_DEFECT)
        del d["latch.cycle"]
        rc, out, s = run("--expect", EXPECT, "--obs", obs("nocycle.obs", d))
        self.assertEqual(rc, 1, out)                              # a latch field every way can show must be there
        self.assertRegex(out, r"B7CMP DIFFERENT +defect\.cycle .*no observation")
        m = {k: v for k, v in as_way(GOOD_DEFECT, "defect", "model").items() if k != "attn_first" and not k.startswith("pc0.")}
        # (Q3) this file was green with the three fields not-observed; the model declares these keys, so it is red
        rc, out, s = run("--expect", EXPECT, "--obs", obs("model.obs", m))
        self.assertEqual((rc, s.get("verdict")), (1, "FAIL"), out)
        for f in ("latch_written_at_edge", "predicting_pc", "reference_cycle"):
            self.assertRegex(out, r"B7CMP DIFFERENT +defect\.%s .*no observation" % f)
            self.assertNotRegex(out, r"B7CMP not-observed +defect\.%s " % f)
        self.assertRegex(out, r"(?m)^B7CMP MISSING way=model keys=22 ")
        # (Q3) the assertion as it stood, for a way that does not declare them
        less = ways_without("model", lambda k: k == "attn_first" or k.startswith("pc0."))
        rc, out, s = run("--expect", EXPECT, "--obs", obs("model.obs", m), "--ways", less)
        self.assertEqual((rc, s.get("verdict")), (0, "PASS"), out)
        for f in ("latch_written_at_edge", "predicting_pc", "reference_cycle"):
            self.assertRegex(out, r"B7CMP not-observed +defect\.%s " % f)
        r = as_way(GOOD_DEFECT, "defect", "rtl")               # (Q3) with the committed table: the chip's file
        self.assertNotIn("attn_first", r)
        rc, out, s = run("--expect", EXPECT, "--obs", obs("rtl.obs", r))
        self.assertEqual((rc, s.get("verdict")), (0, "PASS"), out)
        self.assertRegex(out, r"B7CMP not-observed +defect\.latch_written_at_edge ")
        rc, out, s = run("--expect", os.path.join(TMP, "none.txt"), "--obs", obs("d.obs", GOOD_DEFECT))
        self.assertEqual(rc, 2, out)
        rc, out, s = run("--expect", EXPECT, "--obs", obs("who.obs", dict(GOOD_DEFECT, session="other")))
        self.assertEqual(rc, 2, out)

    def test_09_a_field_the_tool_does_not_know_is_an_error(self):
        with open(EXPECT) as f:
            text = f.read()
        p = os.path.join(TMP, "EXPECT-more.txt")
        with open(p, "w") as f:
            f.write(text + "defect.new_field = 7\n")
        rc, out, s = run("--expect", p, "--obs", obs("d.obs", GOOD_DEFECT))
        self.assertEqual(rc, 2, out)
        self.assertIn("new_field", out)


class Table(unittest.TestCase):
    TABLE = os.path.join(HERE, "b7table.py")

    def rows(self, bad=None, skip=None):
        out = []
        for ses, good in (("defect", GOOD_DEFECT), ("control", GOOD_CONTROL)):
            for way in ("cyclesim", "model", "rtl"):
                if (ses, way) == skip:
                    continue
                d = as_way(good, ses, way)                     # (Q3) was: attn_first taken out of the model's file too
                if (ses, way) == bad:
                    d["latch.cycle"] = "21390"
                row = os.path.join(TMP, "row-%s-%s.json" % (ses, way))
                run("--expect", EXPECT, "--obs", obs("t.obs", d), "--row", row)
                out.append(row)
        return out

    def table(self, rows):
        out = os.path.join(TMP, "table.md")
        p = subprocess.run([sys.executable, "-I", self.TABLE, "--out", out, *rows], capture_output=True, text=True)
        text = ""
        if os.path.exists(out):
            with open(out) as f:
                text = f.read()
            os.remove(out)
        return p.returncode, p.stdout + p.stderr, text

    def test_10_six_runs_as_expected(self):
        rc, out, text = self.table(self.rows())
        self.assertEqual(rc, 0, out)
        last = out.strip().splitlines()[-1]
        self.assertRegex(last, r"^B7TABLE runs=6 pass=6 fail=0 fields_equal=\d+ fields_different=0 fields_not_observed=\d+ "
                               r"shadow_fields=15 shadow_equal=44 shadow_different=0 restated_fields=7 restated_equal=21 restated_different=0 "  # (Q3) was 43
                               r"never_observed_fields=5$")
        n = dict(kv.split("=") for kv in last.split()[1:])
        self.assertEqual(int(n["fields_equal"]), int(n["shadow_equal"]) + int(n["restated_equal"]))
        # where each observed value is read from (main, 2026-12-22): the shadow's own report or the core's state, or
        # restated from the tape or the program listing, which the writer of the expectation also had
        self.assertIn("| cycle | 21383 | = | = | = | shadow |", text)
        self.assertIn("| latch_written_at_edge | 21384 | = | = | - | shadow |", text)      # (Q3) was '= | - | -'
        self.assertIn("| predicting_pc | 0x1C | = | = | = | shadow |", text)
        self.assertIn("| reference_cycle | 21379 | = | = | = | shadow |", text)
        self.assertIn("| divergence_count | 0 | = | = | = | shadow |", text)
        self.assertIn("| latch_fields | all 0 (kind 00 = empty) | = | = | = | shadow |", text)
        self.assertIn("| in_first_byte | yes | = | = | = | tape or listing |", text)
        self.assertIn("| first_byte_ninth_clock_end | 23041 | = | = | = | tape or listing |", text)
        self.assertIn("| init_anchor_cycle | 21191 | = | = | = | tape or listing |", text)
        self.assertIn("| init_anchor_cycle | 21249 | = | = | = | tape or listing |", text)
        self.assertIn("| failing_prediction_anchor_cycle | 21341 | = | = | = | tape or listing |", text)
        self.assertIn("| init_anchor_lag | 39 | - | - | - | not observable |", text)
        self.assertEqual(len([x for x in text.splitlines() if x.endswith("| tape or listing |")]), 7)
        self.assertEqual(len([x for x in text.splitlines() if x.endswith("| shadow |")]), 15)
        self.assertEqual(len([x for x in text.splitlines() if x.endswith("| not observable |")]), 5)
        self.assertEqual(len([x for x in text.splitlines() if x.startswith("| ") and not x.startswith(("| defect: field", "| control: field"))]),
                         DEFECT_FIELDS + CONTROL_FIELDS)

    def test_11_one_run_differs(self):
        rc, out, text = self.table(self.rows(bad=("defect", "rtl")))
        self.assertEqual(rc, 1, out)
        self.assertIn("runs=6 pass=5 fail=1", out)
        self.assertIn("| cycle | 21383 | = | = | DIFFERENT: 21390 | shadow |", text)
        self.assertIn("shadow_equal=43 shadow_different=1 ", out)                          # (Q3) was 42

    def page(self, rows):
        out, pg = os.path.join(TMP, "table.md"), os.path.join(TMP, "page-table.md")
        p = subprocess.run([sys.executable, "-I", self.TABLE, "--out", out, "--page", pg, *rows], capture_output=True, text=True)
        with open(pg) as f:
            text = f.read()
        os.remove(pg)
        return p.returncode, p.stdout + p.stderr, text

    def test_13_the_table_of_the_page(self):
        """the short table for the public page: the fields read from the shadow's own report or the core's state, with
        the values each run showed, and the count of fields in three groups (main, 2026-12-22)"""
        rc, out, text = self.page(self.rows())
        self.assertEqual(rc, 0, out)
        lines = text.splitlines()
        self.assertEqual(lines[0], "| Session: field | Expected | Offline replay | Reference model | On chip |")
        self.assertEqual(lines[1], "|---|---|---|---|---|")
        self.assertEqual(lines[2:16], ["| defect: latch | LATE | LATE | LATE | LATE |",
                                       "| defect: core | 0 | 0 | 0 | 0 |",
                                       "| defect: vpin | 0 | 0 | 0 | 0 |",
                                       "| defect: expected | 0 | 0 | 0 | 0 |",
                                       "| defect: observed | 1 | 1 | 1 | 1 |",
                                       "| defect: err | +2 | 2 | 2 | 2 |",
                                       "| defect: code | 0x00 | 0x00 | 0x00 | 0x00 |",
                                       "| defect: pc | 0x14 | 0x14 | 0x14 | 0x14 |",
                                       "| defect: cycle | 21383 | 21383 | 21383 | 21383 |",
                                       "| defect: latch_written_at_edge | 21384 | 21384 | 21384 | – |",   # (Q3) the model's cell was a dash
                                       "| defect: predicting_pc in reference_cycle | 0x1C in 21379 | 0x1C in 21379 | 0x1C in 21379 | 0x1C in 21379 |",
                                       "| control: latch | none | none | none | none |",
                                       "| control: latch_fields | all 0 (kind 00 = empty) | all 0 | all 0 | all 0 |",
                                       "| control: divergence_count | 0 | 0 | 0 | 0 |"])
        self.assertEqual(len([x for x in lines if x.startswith("| ")]), 1 + 14)
        self.assertNotIn("in_first_byte", text)                    # restated from the tape: not a row of this table
        tail = [x for x in lines[16:] if x]
        self.assertEqual(tail, [
            "Read from the shadow's own report or from the core's state (the rows above; the predicting PC and its cycle are one "
            "observation): 15 of the 27 fields; 44 comparisons in the six runs, 44 equal, 0 different.",   # (Q3) was 43, 43
            "Restated from the passive tape or the program listing, which the writer of the expectation also had: 7 fields; "
            "21 comparisons, 21 equal, 0 different. They show that both sides read the tape and the program alike; they are not "
            "observations of the shadow.",
            "Not observable: 5 fields in no way of running, and 1 comparison more in one way of running (a dash above)."])   # (Q3) was 2

    def test_14_the_table_of_the_page_shows_a_difference(self):
        rc, out, text = self.page(self.rows(bad=("defect", "rtl")))
        self.assertEqual(rc, 1, out)
        self.assertIn("| defect: cycle | 21383 | 21383 | 21383 | **21390** |", text)
        self.assertIn("44 comparisons in the six runs, 43 equal, 1 different.", text)      # (Q3) was 43, 42
        self.assertIn("21 comparisons, 21 equal, 0 different.", text)

    def test_16_a_restated_field_that_differs_is_counted_in_its_group(self):
        rows = self.rows()
        d = as_way(GOOD_DEFECT, "defect", "model")             # (Q3) was: without attn_first
        d["tape.start_cycle"] = "21192"
        run("--expect", EXPECT, "--obs", obs("t.obs", d), "--row", rows[1])
        rc, out, text = self.page(rows)
        self.assertEqual(rc, 1, out)
        self.assertIn("shadow_equal=44 shadow_different=0 restated_fields=7 restated_equal=20 restated_different=1 ", out)   # (Q3) was 43
        self.assertIn("44 comparisons in the six runs, 44 equal, 0 different.", text)      # (Q3) was 43, 43
        self.assertIn("21 comparisons, 20 equal, 1 different.", text)

    def test_17_a_source_the_table_does_not_know_is_refused(self):
        rows = self.rows()
        with open(rows[0]) as f:
            r = json.load(f)
        for x in r["rows"]:
            if x["field"] == "defect.cycle":
                x["how"] = "somewhere"
        with open(rows[0], "w") as f:
            json.dump(r, f)
        rc, out, text = self.table(rows)
        self.assertEqual(rc, 2, out)
        self.assertIn("B7TABLE REFUSED", out)

    def test_18_the_predicting_pc_row_of_the_page(self):
        rows = self.rows()
        d = as_way(GOOD_DEFECT, "defect", "rtl")               # (Q3) the whole file of the chip's way
        d["pc0.c21379"] = "0x1B"
        run("--expect", EXPECT, "--obs", obs("t.obs", d), "--row", rows[2])
        rc, out, text = self.page(rows)
        self.assertEqual(rc, 1, out)
        self.assertIn("| defect: predicting_pc in reference_cycle | 0x1C in 21379 | 0x1C in 21379 | 0x1C in 21379 | **0x1B in 21379** |", text)

    def test_15_a_model_run_without_pc(self):
        """the predicting PC is not observable in the model's final state
        (Q3) made with a table in which the model declares neither core0's PC nor attn_first: with the committed
        table such a file is red (test 08); the table tool's dash and counts are what this test is about"""
        less = ways_without("model", lambda k: k == "attn_first" or k.startswith("pc0."))
        rows = []
        for ses, good in (("defect", GOOD_DEFECT), ("control", GOOD_CONTROL)):
            for way in ("cyclesim", "model", "rtl"):
                d = {k: v for k, v in as_way(good, ses, way).items()
                     if not (way == "model" and k.startswith("pc0.")) and not (way != "cyclesim" and k == "attn_first")}
                row = os.path.join(TMP, "row2-%s-%s.json" % (ses, way))
                run("--expect", EXPECT, "--obs", obs("t.obs", d), "--row", row, "--ways", less)
                rows.append(row)
        rc, out, text = self.page(rows)
        self.assertEqual(rc, 0, out)
        self.assertIn("| defect: predicting_pc in reference_cycle | 0x1C in 21379 | 0x1C in 21379 | – | 0x1C in 21379 |", text)
        self.assertIn("41 comparisons in the six runs, 41 equal, 0 different.", text)

    def test_12_a_missing_run(self):
        rc, out, text = self.table(self.rows(skip=("control", "model")))
        self.assertEqual(rc, 1, out)
        self.assertIn("runs=5", out)
        self.assertIn("(no run)", text)


if __name__ == "__main__":
    res = unittest.main(exit=False, verbosity=1).result
    n = res.testsRun
    f = len(res.failures) + len(res.errors)
    print("B7CMPTEST SUMMARY tests=%d pass=%d fail=%d" % (n, n - f, f))
    sys.exit(1 if f else 0)
