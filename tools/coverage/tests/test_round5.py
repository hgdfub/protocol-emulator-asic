"""Tests of the W7-C2 round-5 tightening of tools/coverage/closure_report.py (docs/plans/w7-c2/PLAN.md section 2; the
findings left open at the freeze, docs/plans/w6-cov-review/FREEZE.md:37-39: review round 2 R2-M2, R2-M5 (a), R2-L4,
R2-L6, R2-L7 and role 丁's round 3 R3-G1, R3-G2, R3-G3). Written 2026-12-15 by W7-C2 role 乙 before the tool change,
from the review's scenarios (docs/plans/w6-cov-review/review-r2.md sections 5 and 6 Q3) and FREEZE's wording of
R3-G1-G3; role 丁's case files (docs/plans/w6-e6/) were not read. Each test except the controls is red on the
frozen tool (sha256 4420734f..., the W6 tool with only FROZEN_BINS_SHA256 changed):
docs/plans/w7-c2/raw/local/r5-red-*.txt.
The checktables parts (R2-M3, R2-M4, R3-O2) are in docs/plans/w6-c3/test_checktables.py, the binstatus (h) parts in
docs/plans/w4-runset/test_binstatus.py.
Run:
  PYTHONDONTWRITEBYTECODE=1 tools/hostguard/hostguard.sh python3 -I tools/coverage/tests/test_round5.py
"""
import hashlib
import os
import pathlib
import shutil
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import r4forms as G  # noqa: E402
from test_closure_report import ROOT  # noqa: E402
from test_round4 import PIN034, R4Base, G_cov  # noqa: E402
from test_tighten import R40, RTL_BUILD, S1, sha  # noqa: E402

B6 = tuple((n, "6") if n == "FIFO_DEPTH" else (n, v) for n, v in RTL_BUILD)
OTHER_IMAGE = "sha256:" + "e" * 64
HELPERS = ("tools/lockstep/src/pred.ml", "tools/lockstep/src/pred.mli")


def edit(p, old, new):
    p = pathlib.Path(p)
    text = p.read_text()
    assert old in text, (p, old)
    p.write_text(text.replace(old, new, 1))


class R5Base(R4Base):
    def run_r(self, entries, **kw):
        rec = self.receipts4(entries, **kw)
        return self.run_tool(self.put(G_cov(self.n)), receipts=rec)

    def receipt_after(self, *after):
        text, k = G.proof_raw(PIN034[0], PIN034[1], R40, after=after)
        return self.run_r([{"i": PIN034[0], "prop": PIN034[1], "text": text, "k": k}])

    def one(self, run="a1"):
        return self.both(run, declares=[(S1, "none")], hits=[(S1, "-", "cmp", 1, 1)])

    def both_o(self, run, **kw):
        """orun (the file's build in its header) on both sides, one stimulus."""
        md5 = hashlib.md5(run.encode("ascii")).hexdigest()
        return [self.orun(run, side="cyclesim", md5=md5, **kw), self.orun(run + ".vl", side="verilator", md5=md5, **kw)]

    def edit_both(self, rows, old, new):
        for r in rows:
            edit(r["raw"], old, new)


# ------------------------------------------------------------------------------------------------ R2-M2
class T100RtlBuild(R5Base):
    """R2-M2 (a): the RTL build of an official report is the W4-W5 build of H.2 (a tool constant); a manifest at another
    build is INVALID manifest until an owner ruling changes the constant with variants.tsv."""

    def test_control_rtl_build(self):
        a = self.both_o("p1", declares=[(S1, "none")], hits=[(S1, "-", "cmp", 1, 1)])
        r = self.run_rows(a, self.official(a))
        self.assertValid(r)
        self.assertEqual(self.status(r, S1), "CLOSED")

    def test_manifest_other_build(self):
        """A manifest at FIFO_DEPTH 6 with lockstep files of that build: frozen tool OFFICIAL yes, S1 CLOSED."""
        a = self.both_o("p6", declares=[(S1, "none")], hits=[(S1, "-", "cmp", 1, 1)], build=B6)
        self.assertInvalidAt(self.run_rows(a, self.official(a, build=B6)), "manifest", "build")

    def test_manifest_follow_rtl_1(self):
        b = tuple((n, "1") if n == "FOLLOW_RTL" else (n, v) for n, v in RTL_BUILD)
        a = self.both_o("pf", declares=[(S1, "none")], hits=[(S1, "-", "cmp", 1, 1)], build=b)
        self.assertInvalidAt(self.run_rows(a, self.official(a, build=b)), "manifest", "build")


class T101HeaderBuild(R5Base):
    """R2-M2 (b), G1: a raw output's header build equals the file's seven build lines (lockstep: the build= words;
    model-only: the one build= word)."""

    def test_lockstep_header_other_value(self):
        a = self.both_o("h1", declares=[(S1, "none")], hits=[(S1, "-", "cmp", 1, 1)])
        self.edit_both(a, "build=fifo_depth=8 ", "build=fifo_depth=6 ")
        self.assertInvalidAt(self.run_rows(a, self.official(a)), "manifest", "build")

    def test_lockstep_header_key_missing(self):
        a = self.both_o("h2", declares=[(S1, "none")], hits=[(S1, "-", "cmp", 1, 1)])
        self.edit_both(a, " rec_depth_log2=9 ", " ")
        self.assertInvalidAt(self.run_rows(a, self.official(a)), "manifest", "build")

    def test_lockstep_header_key_twice(self):
        a = self.both_o("h3", declares=[(S1, "none")], hits=[(S1, "-", "cmp", 1, 1)])
        self.edit_both(a, " rec_depth_log2=9 ", " rec_depth_log2=9 pkt_hw=1 ")
        self.assertInvalidAt(self.run_rows(a, self.official(a)), "manifest", "build")

    def test_lockstep_header_other_radix_same_value(self):
        """Control: 0b111 and 7 are one value (H.2: decimal, 0x or 0b)."""
        a = self.both_o("h4", declares=[(S1, "none")], hits=[(S1, "-", "cmp", 1, 1)])
        self.edit_both(a, " pkt_hw=7 ", " pkt_hw=0b111 ")
        r = self.run_rows(a, self.official(a))
        self.assertValid(r)
        self.assertEqual(self.status(r, S1), "CLOSED")

    def test_model_only_control(self):
        a = [self.orun("m0", source="model-only", declares=[("DIAG-021", "none")], hits=[("DIAG-021", "-", "cmp", 1, 3)])]
        self.assertValid(self.run_rows(a, self.official(a)))

    def test_model_only_header_other_value(self):
        a = [self.orun("m1", source="model-only", declares=[("DIAG-021", "none")], hits=[("DIAG-021", "-", "cmp", 1, 3)])]
        self.edit_both(a, "build=fifo_depth=8,", "build=fifo_depth=6,")
        self.assertInvalidAt(self.run_rows(a, self.official(a)), "manifest", "build")

    def test_model_only_header_word_x(self):
        """The fixture form before round 5 (`build=x`): no build at all."""
        a = [self.orun("m2", source="model-only", declares=[("DIAG-021", "none")], hits=[("DIAG-021", "-", "cmp", 1, 3)])]
        p = pathlib.Path(a[0]["raw"])
        lines = p.read_text().split("\n")
        lines[0] = " ".join("build=x" if w.startswith("build=") else w for w in lines[0].split(" "))
        p.write_text("\n".join(lines))
        self.assertInvalidAt(self.run_rows(a, self.official(a)), "manifest", "build")


# ------------------------------------------------------------------------------------------------ R2-M5 (a), R2-L4
class T102CaseRecord(R5Base):
    """R2-M5 (a): a case-list review row whose deciding AGREE cell is conditional is not an agreement."""

    def with_case_row(self, row):
        rows = self.one()
        t = self.tables(rows)
        cm = self.tmp / "rev/cases.md"
        lines = cm.read_text().split("\n")
        k = next(n for n, x in enumerate(lines) if x.startswith("| %s |" % S1))
        lines[k] = row
        cm.write_text("\n".join(lines))
        cs = sha(cm)
        cases = pathlib.Path(t["cases"]).read_text().split("\n")
        cases = [("\t".join(x.split("\t")[:4] + [cs]) if x and not x.startswith("id\t") else x) for x in cases]
        t["cases"] = self.w("tools/coverage/cases.tsv", "\n".join(cases))
        return self.run_rows(rows, self.official(rows, tables=t))

    def test_conditional_agree(self):
        """review-r2 R2-M5 (a), its own example."""
        r = self.with_case_row("| %s | DISAGREE: list lacks case 2 | AGREE once case 2 is added |" % S1)
        self.assertInvalidAt(r, "cases", "conditional")

    def test_conditional_words(self):
        for cell in ("AGREE if the list gains case 2", "AGREE, pending the owner's ruling", "AGREE when R7 applies",
                     "AGREE (until W8)", "AGREE but case 3 is missing", "AGREE provided FIFO_DEPTH is 8",
                     "AGREE except case 4", "AGREE after the fix", "AGREE unless the bin changes",
                     "AGREE subject to review", "AGREE assuming case 2", "AGREE (Conditional)"):
            r = self.with_case_row("| %s | none | %s | note |" % (S1, cell))
            self.assertInvalidAt(r, "cases", "conditional")

    def test_measured_cells_stay(self):
        """Control: the six deciding-cell forms of the 394 cited lines (PLAN.md m3) stay agreements."""
        for cell in ("AGREE", "AGREE (resolved)", "AGREE (note 1.1)", "AGREE (resolved), low note 1.3",
                     "AGREE (note: lockstep, 1.1)", "AGREE (resolved), low note"):
            r = self.with_case_row("| %s | X1, DISAGREE low: only 0x5300 | %s | note |" % (S1, cell))
            self.assertValid(r)
            self.assertEqual(self.status(r, S1), "CLOSED")

    def test_first_agree_row_needs_no_change_row(self):
        """R2-L4 guard (green on both tools): a bin's first AGREE row stands without a change row."""
        rows = self.one()
        t = self.tables(rows)
        self.assertEqual(pathlib.Path(t["changes"]).read_text(), G.CHANGES_H + "\n")
        r = self.run_rows(rows, self.official(rows, tables=t))
        self.assertValid(r)
        self.assertEqual(self.status(r, S1), "CLOSED")


# ------------------------------------------------------------------------------------------------ R2-L6
def lib5(batch_file, root):
    """README C.19 round 5 (R2-L6): the round-4 text of lib_sha256 plus one line per Pred helper file of the lockstep
    library under --root (`<sha256>  <path>`, or `missing  <path>`)."""
    d = os.path.dirname(batch_file)
    me = os.path.basename(batch_file)
    out = []
    for n in sorted(os.listdir(d)):
        p = os.path.join(d, n)
        if n == me or not os.path.isfile(p):
            continue
        if n.endswith(".ml") or n.endswith(".mli") or n == "dune":
            out.append("%s  %s\n" % (G.sha_file(p), n))
    for rel in HELPERS:
        p = os.path.join(root, rel)
        out.append("%s  %s\n" % (G.sha_file(p) if os.path.isfile(p) else "missing", rel))
    return G.sha_bytes("".join(out).encode("ascii"))


def lib4(batch_file):
    """README C.19 round 4 (M4): the library hash without the Pred helpers (the frozen tool's)."""
    d = os.path.dirname(batch_file)
    me = os.path.basename(batch_file)
    out = []
    for n in sorted(os.listdir(d)):
        p = os.path.join(d, n)
        if n != me and os.path.isfile(p) and (n.endswith(".ml") or n.endswith(".mli") or n == "dune"):
            out.append("%s  %s\n" % (G.sha_file(p), n))
    return G.sha_bytes("".join(out).encode("ascii"))


class T103PredHelpers(R5Base):
    """R2-L6: the predicates also depend on the lockstep library's Pred helpers; their files are in the library hash, and
    a predicate directory whose dune includes subdirectories cannot be hashed."""

    def setUp(self):
        super().setUp()
        for rel in HELPERS:
            d = self.tmp / rel
            d.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / rel, d)

    def tables5(self, rows, lib_of=lib5):
        """tables with the library hash lib_of(batch file, root) in the rows and REVIEW records."""
        t = self.tables(rows)
        bfile = self.tmp / "tools/coverage/pred/b99_t.ml"
        lib = lib_of(str(bfile), str(self.tmp))
        old = t["lib"]
        if lib == old:
            return t
        rec = self.tmp / "rev/reviews.txt"
        rec.write_text(rec.read_text().replace("lib=" + old, "lib=" + lib))
        rs = sha(rec)
        rv = pathlib.Path(t["reviewed"]).read_text().replace(old, lib).replace(t["rs"], rs)
        t["reviewed"] = self.w("tools/coverage/reviewed.tsv", rv)
        t["lib"], t["rs"] = lib, rs
        return t

    def test_control_helpers_in_lib(self):
        rows = self.one()
        r = self.run_rows(rows, self.official(rows, tables=self.tables5(rows)))
        self.assertValid(r)
        self.assertEqual(self.status(r, S1), "CLOSED")

    def test_helper_changed_after_review(self):
        """A row admitted with the round-4 library hash; then pred.ml changes: the frozen tool still admits it."""
        rows = self.one()
        t = self.tables5(rows, lib_of=lambda b, _root: lib4(b))
        edit(self.tmp / HELPERS[0], "\n", "\n(* changed after the review *)\n")
        r = self.run_rows(rows, self.official(rows, tables=t))
        self.assertValid(r)
        self.assertEqual(self.status(r, S1), "OPEN")
        # added 2026-12-15 (W7-C2 round 6; review-r5 F5: the part above is red only on a tool without the helper lines;
        # on the round-5 tool the round-4 hash is stale before pred.ml changes): a row admitted with the round-5
        # library hash, then pred.ml changes. A tool that ignores pred.ml's content fails here (a mutant whose pred.ml
        # line is fixed: still CLOSED after the change; one without the line: not CLOSED before it), measured
        # docs/plans/w7-c2/raw/local/r6-red-20261215.txt
        shutil.copyfile(ROOT / HELPERS[0], self.tmp / HELPERS[0])  # pred.ml as setUp copied it
        t = self.tables5(rows)
        r = self.run_rows(rows, self.official(rows, tables=t))
        self.assertValid(r)
        self.assertEqual(self.status(r, S1), "CLOSED")
        edit(self.tmp / HELPERS[0], "\n", "\n(* changed after the round-5 review *)\n")
        r = self.run_rows(rows, self.official(rows, tables=t))
        self.assertValid(r)
        self.assertEqual(self.status(r, S1), "OPEN")
        self.assertIn("superseded", r["uncounted"]["a1"][2])

    def test_helper_changed_new_lib(self):
        rows = self.one()
        t = self.tables5(rows)
        edit(self.tmp / HELPERS[1], "\n", "\n(* changed after the review *)\n")
        r = self.run_rows(rows, self.official(rows, tables=t))
        self.assertValid(r)
        self.assertEqual(self.status(r, S1), "OPEN")
        self.assertIn("superseded", r["uncounted"]["a1"][2])

    def test_include_subdirs(self):
        self.w("tools/coverage/pred/dune", "(library (name covpred))\n(include_subdirs unqualified)\n")
        rows = self.one()
        self.assertInvalidAt(self.run_rows(rows, self.official(rows, tables=self.tables5(rows))), "reviewed",
                             "include_subdirs")


# ------------------------------------------------------------------------------------------------ R2-L7, R3-G1, R3-G2
class T104ReceiptLines(R5Base):
    """R2-L7, R3-G1, R3-G2: failure words in any case and of other engines; a second PROOF line that is indented, under
    a prefix or in lower case."""

    def test_control(self):
        # corrected 2026-12-15 (W7-C2 round 8; README C.21 round 8, rulings W7-217, W7-238, W7-241; measured docs/plans/
        # w7-c2/raw/local/r8-red-20261215.txt): the two lines are no lines of the receipt form, so the receipt is a
        # `receipts` failure (was valid, CLOSED-FORMAL); the PROOF-line and word rules of round 5 do not refuse them,
        # as before: the same text inside VIEW lines, which the form admits, stays valid and CLOSED-FORMAL
        r = self.receipt_after("SBY summary: engine_0 (abc pdr) returned pass", "proof log written")
        self.assertInvalidAt(r, "receipts", "receipt form")
        self.assertFalse(any("PROOF lines" in f[3] or "whole word" in f[3] for f in r["invalid"]), r["invalid"])
        text, k = G.proof_raw(PIN034[0], PIN034[1], R40, before=(
            "     VIEW start SBY summary: engine_0 (abc pdr) returned pass", "     VIEW start proof log written"))
        r = self.run_r([{"i": PIN034[0], "prop": PIN034[1], "text": text, "k": k}])
        self.assertValid(r)
        self.assertEqual(self.status(r, PIN034[0]), "CLOSED-FORMAL")

    def test_other_engine_words(self):
        for line in ("engine 1: CEX found at step 12", "solver: UNSAFE", "property falsified", "engine failure",
                     "engine 2: fail", "summary: Failed", "status: error", "result unknown", "timeout after 3600 s"):
            r = self.receipt_after(line)
            self.assertInvalidAt(r, "receipts", "word")

    def test_indented_second_pass(self):
        r = self.receipt_after("  PROOF\tPASS\t%s\t%s\tunbounded\trtl=%s" % (PIN034[0], PIN034[1], R40))
        self.assertInvalidAt(r, "receipts", "PROOF")

    def test_prefixed_second_pass(self):
        for pre in ("# ", "R6| ", "\t", "> "):
            r = self.receipt_after(pre + "PROOF\tPASS\t%s\t%s\tunbounded\trtl=%s" % (PIN034[0], PIN034[1], R40))
            self.assertInvalidAt(r, "receipts", "PROOF")

    def test_lower_case_proof(self):
        for line in ("proof\tpass\t%s\t%s\tunbounded\trtl=%s" % (PIN034[0], PIN034[1], R40), "Proof pass (retry)",
                     "proof fail"):
            r = self.receipt_after(line)
            self.assertInvalid(r, "receipts")


class T105R6Lines(R5Base):
    """R3-G1, R3-G2 for the calibration raw (C.23): an indented or lower-case R6 RESULT or TOOL line is a second one."""

    def test_control(self):
        self.calibrate(extra_after=("  r6 checks are listed above",))
        out = self.report()
        self.assertValid(out)
        self.assertEqual(self.line(out, "CALIBRATION")[2], "match")

    def test_indented_result(self):
        for line in ("  R6 RESULT FAIL", "R6|   R6 RESULT FAIL", "r6 result fail", "# R6 RESULT FAIL"):
            self.calibrate(extra_after=(line,))
            self.assertInvalidAt(self.report(), "calibration", "R6 RESULT")

    def test_indented_tool(self):
        self.calibrate(extra_after=("  R6 TOOL sha256=" + "f" * 64,))
        self.assertInvalidAt(self.report(), "calibration", "R6 TOOL")


# ------------------------------------------------------------------------------------------------ R3-G3
class T106ImagePin(R5Base):
    """R3-G3: the build-machine image of an anchored raw is one the tool pins (PROTOEMU_HDL_IMAGE_ID or
    PROTOEMU_JUDGE_IMAGE_ID); a key added to env/versions.env under --root admits nothing."""

    def add_key(self):
        self.w("env/versions.env", G.VERSIONS_ENV + "PROTOEMU_X_IMAGE_ID=%s\n" % OTHER_IMAGE)

    def test_receipt_added_key(self):
        self.add_key()
        text, k = G.proof_raw(PIN034[0], PIN034[1], R40, image=OTHER_IMAGE)
        r = self.run_r([{"i": PIN034[0], "prop": PIN034[1], "text": text, "k": k}])
        self.assertInvalidAt(r, "receipts", "image")

    def test_calibration_added_key(self):
        self.add_key()
        self.calibrate(image=OTHER_IMAGE)
        self.assertInvalidAt(self.report(), "calibration", "image")

    def test_hdl_key_other_value(self):
        """versions.env under --root names another value for the HDL key, and the raw has that image."""
        self.w("env/versions.env", "PROTOEMU_HDL_IMAGE_ID=%s\n" % OTHER_IMAGE)
        self.calibrate(image=OTHER_IMAGE)
        self.assertInvalidAt(self.report(), "calibration", "image")

    def test_pinned_image_missing_from_versions(self):
        """The raw has the pinned HDL image, but versions.env under --root lacks the key: refused."""
        self.w("env/versions.env", "PROTOEMU_X_IMAGE_ID=%s\n" % G.IMAGE)
        self.calibrate()
        self.assertInvalidAt(self.report(), "calibration", "image")


if __name__ == "__main__":
    unittest.main()
