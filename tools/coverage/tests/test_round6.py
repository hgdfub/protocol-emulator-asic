"""Tests of the W7-C2 round-6 tightening of tools/coverage/closure_report.py (docs/plans/w7-c2/DISPATCH-3.md items 2-4,
8-10; the confirming reader's findings docs/plans/w7-c2/review-r5.md F1, F2, F4 and questions Q3, Q4; owner ruling
W7-218 on Q30 (a), CFG-039). Written 2026-12-15 by W7-C2 role 乙 (part 3) before each tool change. Each test except
the controls is red on the round-5 tool (sha256 17851634...9fdf): docs/plans/w7-c2/raw/local/r6-red-*.txt.
The checktables part (F3) is TCheckR6 in docs/plans/w6-c3/test_checktables.py; the T103 addition (F5) is in
test_round5.py.
Run:
  PYTHONDONTWRITEBYTECODE=1 tools/hostguard/hostguard.sh python3 -I tools/coverage/tests/test_round6.py
"""
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import r4forms as G  # noqa: E402
from test_round4 import PIN034  # noqa: E402
import test_round5 as R5  # noqa: E402
from test_round5 import HELPERS, R5Base  # noqa: E402
from test_round2 import MD5C  # noqa: E402
from test_tighten import R40, RTL_BUILD, S1  # noqa: E402


# ------------------------------------------------------------------------------------------------ F2 (R2-L7 residual)
class T110BoundedMethods(R5Base):
    """F2: a format-2 receipt with bound `unbounded` is admitted only for a named unbounded method (k-induction, kind,
    pdr, abc pdr, prove; case ignored); every bounded method form the W7 producers use or could print is refused."""

    def run_m(self, method, bound="unbounded"):
        text, k = G.proof_raw(PIN034[0], PIN034[1], R40, bound=bound)
        return self.run_r([{"i": PIN034[0], "prop": PIN034[1], "method": method, "bound": bound, "text": text,
                            "k": k}])

    def test_control_unbounded_methods(self):
        for m in ("k-induction", "kind", "pdr", "abc pdr", "prove", "K-Induction", "ABC PDR", "Prove"):
            r = self.run_m(m)
            self.assertValid(r)
            self.assertEqual(self.status(r, PIN034[0]), "CLOSED-FORMAL", m)

    def test_named_bounded_methods(self):
        """The dispatch's list: bmc, bmc3, abc bmc3, smtbmc, abc sim3, sim3, cover, any case."""
        for m in ("bmc3", "abc bmc3", "smtbmc", "abc sim3", "sim3", "cover", "BMC3", "ABC BMC3", "SMTBMC", "Cover",
                  "bmc", "BMC"):
            self.assertInvalidAt(self.run_m(m), "receipts", "method")

    def test_unnamed_methods(self):
        """Forms the W7 producers print (test/formal/jobs.py engine lines) or a person could write: not a named
        unbounded method, so not an unbounded proof."""
        for m in ("smtbmc yices", "smtbmc --keep-going yices", "sby bmc3", "structural script", "k-induction depth 20",
                  "abc pdr; abc bmc3", "pdr (bounded)", "induction"):
            self.assertInvalidAt(self.run_m(m), "receipts", "method")

    def test_control_bounded_receipt(self):
        """Control: a bounded method with a depth bound is a valid receipt; the bin stays FORMAL-OPEN."""
        r = self.run_m("abc bmc3", bound="depth=20")
        self.assertValid(r)
        self.assertNotEqual(self.status(r, PIN034[0]), "CLOSED-FORMAL")


# ------------------------------------------------------------------------------------------------ F1 (R2-M5 (a) residual)
class T111DecidingCell(R5Base):
    """F1: the deciding cell is exactly AGREE, optionally followed by the citation forms C.18 round 6 names; a later
    cell whose first word is a condition word is a condition on the agreement."""

    with_case_row = R5.T102CaseRecord.with_case_row

    def test_reader_examples(self):
        """review-r5.md F1 and R7 P1, P2: each gave VALID, the bin CLOSED, on the round-5 tool."""
        for row in ("| %s | none | AGREE | only once case 2 is added |",
                    "| %s | none | AGREE provisionally | note |",
                    "| %s | none | AGREE iff case 2 is added | note |",
                    "| %s | none | AGREE (TBD: case 2) | note |",
                    "| %s | none | AGREE (needs case 2) | note |",
                    "| %s | none | AGREE, though case 2 is missing | note |",
                    "| %s | none | AGREE only with case 2 | note |"):
            self.assertInvalidAt(self.with_case_row(row % S1), "cases", "AGREE")

    def test_deciding_cell_other_forms(self):
        for cell in ("AGREE for now", "AGREE.", "AGREE (resolved) for now", "AGREE (note 1.1) tentatively",
                     "AGREE (see section 3)", "AGREE, low note: case 2 still missing", "AGREE (note: provisionally, 1.1)"):
            self.assertInvalidAt(self.with_case_row("| %s | none | %s | note |" % (S1, cell)), "cases", "AGREE")

    def test_later_cell_condition(self):
        for later in ("Pending case 2.", "(if case 2 is added)", "TBD", "needs case 2", "Only once case 2 is added",
                      "only with case 2", "provisionally", "Until W8.", "requires case 2", "Assuming case 2 exists."):
            self.assertInvalidAt(self.with_case_row("| %s | none | AGREE | %s |" % (S1, later)), "cases", "condition")

    def test_later_cell_condition_after_note(self):
        """The condition in a later cell that is not the first after the deciding cell."""
        self.assertInvalidAt(self.with_case_row("| %s | none | AGREE | fully | unless case 2 is missing |" % S1),
                             "cases", "condition")

    def test_control_measured_forms(self):
        """Control: the six measured deciding cells with other citations, and later cells taken from the 394 cited
        lines (docs/plans/w7-c2/raw/local/r6-measure-20261215.txt), stay agreements."""
        for cell, later in (("AGREE", "Only the close of a token or data packet (class 01 or 11) counts."),
                            ("AGREE (resolved)", "HALTED only with a DOUT value."),
                            ("AGREE (note 2.4)", "(X1 only if n1 = 0: negligible)"),
                            ("AGREE (resolved), low note 3.1.2", "The target must differ from n1. Hit at cls-c c_c 38."),
                            ("AGREE (note: lockstep, 1.1)", "Low Y1 note: TOUT is unchanged; at +20 it is 1."),
                            ("AGREE (resolved), low note", "")):
            r = self.with_case_row("| %s | X1, DISAGREE low: only 0x5300 | %s | %s |" % (S1, cell, later))
            self.assertValid(r)
            self.assertEqual(self.status(r, S1), "CLOSED")


# ------------------------------------------------------------------------------------------------ F4 (R2-M2 (b) residual)
class T112HeaderWords(R5Base):
    """F4: a raw header names no build name outside its parsed build words (C.16 round 5: "no other name occurs")."""

    def test_lockstep_extra_upper_name_after(self):
        a = self.both_o("w1", declares=[(S1, "none")], hits=[(S1, "-", "cmp", 1, 1)])
        self.edit_both(a, " rec_depth_log2=9 ", " rec_depth_log2=9 FIFO_DEPTH=6 ")
        self.assertInvalidAt(self.run_rows(a, self.official(a)), "manifest", "build")

    def test_lockstep_lower_name_before_build(self):
        a = self.both_o("w2", declares=[(S1, "none")], hits=[(S1, "-", "cmp", 1, 1)])
        self.edit_both(a, " build=fifo_depth=8 ", " fifo_depth=6 build=fifo_depth=8 ")
        self.assertInvalidAt(self.run_rows(a, self.official(a)), "manifest", "build")

    def test_lockstep_name_after_rows(self):
        """Guard (refused by the round-5 tool too, as a second pkt_hw word): a build word after rows= and faults=."""
        a = self.both_o("w3", declares=[(S1, "none")], hits=[(S1, "-", "cmp", 1, 1)])
        self.edit_both(a, " faults=none", " faults=none pkt_hw=1")
        self.assertInvalidAt(self.run_rows(a, self.official(a)), "manifest", "build")

    def test_model_only_extra_word(self):
        a = [self.orun("w4", source="model-only", declares=[("DIAG-021", "none")], hits=[("DIAG-021", "-", "cmp", 1, 3)])]
        self.edit_both(a, " rows=", " FIFO_DEPTH=6 rows=")
        self.assertInvalidAt(self.run_rows(a, self.official(a)), "manifest", "build")

    def test_control_other_words(self):
        """Control: the real header words (run, stim, md5, rtl, seed, rows, faults) are not build names."""
        a = self.both_o("w5", declares=[(S1, "none")], hits=[(S1, "-", "cmp", 1, 1)])
        r = self.run_rows(a, self.official(a))
        self.assertValid(r)
        self.assertEqual(self.status(r, S1), "CLOSED")


# ------------------------------------------------------------------------------------------------ Q3
class T113MissingHelpers(R5Base):
    """Q3: a reviewed row whose library hash has a Pred-helper line `missing` (it equals the library hash of a tree
    without that helper) is INVALID reviewed."""

    def drop(self, *rels):
        for rel in rels:
            p = self.tmp / rel
            if p.exists():
                p.unlink()

    def test_control_helpers_present(self):
        rows = self.one()
        r = self.run_rows(rows, self.official(rows))
        self.assertValid(r)
        self.assertEqual(self.status(r, S1), "CLOSED")

    def test_pred_ml_missing(self):
        self.drop(HELPERS[0])
        rows = self.one()
        self.assertInvalidAt(self.run_rows(rows, self.official(rows)), "reviewed", "missing")

    def test_pred_mli_missing(self):
        self.drop(HELPERS[1])
        rows = self.one()
        self.assertInvalidAt(self.run_rows(rows, self.official(rows)), "reviewed", "missing")

    def test_both_missing(self):
        self.drop(*HELPERS)
        rows = self.one()
        self.assertInvalidAt(self.run_rows(rows, self.official(rows)), "reviewed", "missing")

    def test_missing_row_on_full_tree(self):
        """Guard (green on both tools): a row hashed without pred.ml, read on a tree that has it, is superseded."""
        keep = (self.tmp / HELPERS[0]).read_bytes()
        self.drop(HELPERS[0])
        rows = self.one()
        t = self.tables(rows)
        (self.tmp / HELPERS[0]).write_bytes(keep)
        r = self.run_rows(rows, self.official(rows, tables=t))
        self.assertValid(r)
        self.assertEqual(self.status(r, S1), "OPEN")


# ------------------------------------------------------------------------------------------------ Q4
class T114R6CheckLines(R5Base):
    """Q4: between the R6 TOOL and RESULT lines, an R6 CHECK or R6 SUMMARY line that is indented, under another part
    prefix, in another case or after other text is refused (round 5 did this for RESULT and TOOL)."""

    def test_control(self):
        self.calibrate(extra_r6=("R6| R6 INFO b bin=CFG-018 removed run=x", "R6| R6 a1 real HOLDS rc=1"))
        out = self.report()
        self.assertValid(out)
        self.assertEqual(self.line(out, "CALIBRATION")[2], "match")

    def test_check_lines(self):
        for line in ("  R6 CHECK b red=NOT-RED green=OK", "R6|   R6 CHECK b red=NOT-RED green=OK",
                     "R6| r6 check b red=NOT-RED green=OK", "X| R6 CHECK b red=NOT-RED green=OK",
                     "# R6 CHECK b red=NOT-RED green=OK", "R6| note: R6 CHECK b red=NOT-RED green=OK"):
            self.calibrate(extra_r6=(line,))
            self.assertInvalidAt(self.report(), "calibration", "R6 CHECK")

    def test_summary_lines(self):
        for line in ("  R6 SUMMARY checks=7 red_ok=6 green_ok=7", "R6|   R6 SUMMARY checks=7 red_ok=6 green_ok=7",
                     "R6| r6 summary checks=7 red_ok=6", "X| R6 SUMMARY checks=7 red_ok=6 green_ok=7"):
            self.calibrate(extra_r6=(line,))
            self.assertInvalidAt(self.report(), "calibration", "R6 SUMMARY")


# ------------------------------------------------------------------------------------------------ W7-218 (Q30 (a))
class T115Cfg039(R5Base):
    """Owner ruling W7-218 on Q30 (a): CFG-039's builds are PKT_HW 1, 2 or 4 (isa.md:602, the one core the build
    names); a model-only run at PKT_HW 3 (or 0, 5, 6) no longer counts."""

    def mo(self, value):
        bid = "CFG-039"
        build = tuple(("PKT_HW", value) if n == "PKT_HW" else (n, v) for n, v in RTL_BUILD)
        a = self.run2("mo", source="model-only", md5=MD5C, declares=[(bid, "none")], hits=[(bid, "-", "cmp", 1, 1)])
        text = pathlib.Path(a["cov"]).read_text()
        heads = "".join("build\t%s\t%s\n" % b for b in RTL_BUILD)
        text = text.replace(heads, "".join("build\t%s\t%s\n" % b for b in build), 1)
        self.put(text, name="mo.cov")
        raw = pathlib.Path(a["raw"])
        raw.write_text(" ".join("build=" + ",".join("%s=%s" % (n.lower(), v) for n, v in build) if w.startswith("build=")
                                else w for w in raw.read_text().split(" ")))
        return self.run_rows([a], self.official([a], extra_head=("variant-model-only\t" + bid,)))

    def test_pkt_hw_3_not_counted(self):
        r = self.mo("3")
        self.assertValid(r)
        self.assertEqual(self.status(r, "CFG-039"), "OPEN")

    def test_pkt_hw_0_5_6_not_counted(self):
        for v in ("0", "5", "6"):
            r = self.mo(v)
            self.assertValid(r)
            self.assertEqual(self.status(r, "CFG-039"), "OPEN", v)

    def test_control_one_core(self):
        for v in ("1", "2", "4"):
            r = self.mo(v)
            self.assertValid(r)
            self.assertEqual(self.status(r, "CFG-039"), "CLOSED", v)
            self.assertEqual(r["bin"]["CFG-039"][9], "model only")


if __name__ == "__main__":
    unittest.main()
