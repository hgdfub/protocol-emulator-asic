"""Tests of the W6-C3 round-4 tightening of tools/coverage/closure_report.py (docs/plans/w6-c3/README.md section 13;
the independent review docs/plans/w6-cov-review/review.md, H1-H3, M1-M5, L3, L5; ruling W6-64 X1). Written 2026-12-03
by W6-C3 role 乙 (round 4) before the tool change, from the review's scenarios (its section 2 table and section 3 Q3);
role 丁's case files were not read. The inputs are in the round-4 forms (tools/coverage/tests/r4forms.py): the tool of
d1c0a536 (sha256 5fb90dac...) refuses those forms or judges the stated bad inputs a pass.
Run (C.12):
  PYTHONDONTWRITEBYTECODE=1 tools/hostguard/hostguard.sh python3 -m unittest -v tools/coverage/tests/test_round4.py
"""
import os
import pathlib
import shutil
import subprocess
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import r4forms as G  # noqa: E402
from test_closure_report import BINS, ROOT, TOOL  # noqa: E402
from test_round2 import MD5, MD5B, MD5C  # noqa: E402
from test_round3 import PKG, RAWNAME, R3Base  # noqa: E402
from test_tighten import R40, RTL_BUILD, S1, S2, sha, tool_sha  # noqa: E402

PROOF_PKG = "docs/plans/proofpkg"
PIN034 = ("PIN-034", "rb-outside-pad-cone")  # a FORMAL bin with one property (props.tsv)


class R4Base(R3Base):
    """R3Base with the round-4 forms: anchored calibration with `staged` (X1, M5), env/versions.env, the VARIANT
    table (C.27), tables with bin_sha256 and fixed record forms (H1, M3), anchored format-2 receipts (H2)."""

    def setUp(self):
        super().setUp()
        self.w("env/versions.env", G.VERSIONS_ENV)
        src = ROOT / "tools/coverage/variants.tsv"
        d = self.tmp / "tools/coverage/variants.tsv"
        shutil.copyfile(src, d)

    def calibrate(self, **kw):
        s = tool_sha()
        raw, t, r, rec = G.calib_texts(s, name=RAWNAME, **kw)
        rp = self.w("%s/raw/%s" % (PKG, RAWNAME), raw)
        self.w("%s/bm-runs.txt" % PKG, rec + "\n")
        self.calib_row(s, "%s/raw/%s" % (PKG, RAWNAME), sha(rp), kw.get("staged", G.STAGED), t, r)
        return t, r

    def calib_row(self, s, raw, rsha, staged, t, r, header=G.CALIB_H):
        self.w("tools/coverage/calibration.tsv", "%s\n%s\t2026-12-03\t%s\t%s\t%s\t%s\t%s\n" % (
            header, s, raw, rsha, staged, t, r))

    def bsha(self, i):
        return G.bins_line_sha(BINS, i)

    def tables(self, rows, cases=None, reviewed=None, changes=None, drop_case=(), drop_review=(), bin_of=None,
               verdicts=None):
        """Round-4 tables for the bins the rows declare: case records as review table rows (rev/cases.md), review
        records as REVIEW lines and plants as PLANT lines (rev/reviews.txt)."""
        decl = {}
        for row in rows:
            for line in pathlib.Path(row["cov"]).read_text().split("\n"):
                f = line.split("\t")
                if f[0] == "declare":
                    decl.setdefault(f[1], f[2])
        ids = sorted(decl)
        bfile = self.tmp / "tools/coverage/pred/b99_t.ml"
        bsha, lib = sha(bfile), G.lib_sha(str(bfile))
        binsha = {i: (bin_of or {}).get(i, self.bsha(i)) for i in ids}
        self.w("rev/cases.md", "".join(G.case_line(i, decl[i]) + "\n" for i in ids))
        recs = [G.review_line(i, (verdicts or {}).get(i, "AGREE"), bsha, lib, binsha[i]) for i in ids]
        recs += [G.plant_line(i, bsha) for i in ids]
        self.w("rev/reviews.txt", "\n".join(recs) + "\n")
        cs, rs = sha(self.tmp / "rev/cases.md"), sha(self.tmp / "rev/reviews.txt")
        n = len(ids)
        if cases is None:
            cases = ["%s\t%s\t%s\trev/cases.md:%d\t%s" % (i, decl[i], self.bsha(i), k + 1, cs) for k, i in enumerate(ids)
                     if i not in drop_case]
        if reviewed is None:
            reviewed = ["%s\tpred/b99_t.ml\t%s\t%s\t%s\tgeng\t2026-12-03\t%s\trev/reviews.txt:%d\t%s\trev/reviews.txt:%d\t%s"
                        % (i, bsha, lib, binsha[i], (verdicts or {}).get(i, "AGREE"), k + 1, rs, n + k + 1, rs)
                        for k, i in enumerate(ids) if i not in drop_review]
        c = self.w("tools/coverage/cases.tsv", G.CASES_H + "\n" + "".join(x + "\n" for x in cases))
        rv = self.w("tools/coverage/reviewed.tsv", G.REVIEWED_H + "\n" + "".join(x + "\n" for x in reviewed))
        ch = self.w("tools/coverage/changes.tsv", G.CHANGES_H + "\n" + "".join(x + "\n" for x in (changes or [])))
        return {"cases": c, "reviewed": rv, "changes": ch, "bsha": bsha, "lib": lib, "rs": rs, "cs": cs, "ids": ids}

    def receipts4(self, entries, path="tools/coverage/receipts.tsv", bm=True):
        """Format-2 receipts whose files are raw outputs of build-machine runs (C.21 round 4). entries: dicts with
        i, prop and optional text (the raw), k (its PROOF line), name, method, commit, bound, rtl, staged, bm_staged,
        bm_rc, rsha."""
        out, recs = [G.H2], []
        for n, e in enumerate(entries):
            name = e.get("name", "proof-%d.txt" % n)
            rtl = e.get("rtl", R40)
            if "text" in e:
                text, k = e["text"], e["k"]
            else:
                text, k = G.proof_raw(e["i"], e["prop"], rtl, staged=e.get("staged", G.STAGED))
            rel = e.get("rel", "%s/raw/%s" % (PROOF_PKG, name))
            p = self.w(rel, text)
            recs.append(G.bm_record(name, staged=e.get("bm_staged", G.STAGED), rc=e.get("bm_rc", 0), what="proof"))
            out.append("\t".join([e["i"], e["prop"], e.get("method", "k-induction"), e.get("bound", "unbounded"),
                                  e.get("commit", G.STAGED), "2026-12-03", rel, e.get("rsha", sha(p)), str(k), rtl]))
        if bm:
            self.w("%s/bm-runs.txt" % PROOF_PKG, "".join(x + "\n" for x in recs))
        return self.w(path, "\n".join(out) + "\n")

    def official(self, rows, receipts=None, **kw):
        self.calibrate()
        if receipts is not None and "pins" not in kw:
            t = kw.pop("tables", None) or self.tables(rows)
            kw["tables"] = t
            kw["pins"] = [(k, "tools/coverage/%s.tsv" % k, sha(t[k])) for k in ("cases", "reviewed", "changes")]
            kw["pins"].append(("receipts", "tools/coverage/receipts.tsv", sha(receipts)))
        return self.manifest(rows, **kw)

    def run_rows(self, rows, m, receipts=None):
        return self.run_tool(*[r["cov"] for r in rows], manifest=m, receipts=receipts)

    def report(self, receipts=None):
        return self.run_tool(self.put(G_cov(self.n)), receipts=receipts)


def G_cov(n):
    from test_closure_report import cov_text
    return cov_text("k%d" % n)


# ------------------------------------------------------------------------------------------------ control
class T80Control(R4Base):
    def test_official_valid(self):
        """Control: the set in the round-4 forms is official and valid."""
        rows = self.good()
        r = self.run_rows(rows, self.official(rows))
        self.assertValid(r)
        self.assertEqual(self.line(r, "OFFICIAL"), ["OFFICIAL", "yes"])
        self.assertEqual(self.line(r, "CALIBRATION")[2], "match")
        self.assertEqual(self.status(r, S1), "CLOSED")

    def test_progress_view_calibrated(self):
        """Control (X1, M5): a report without a manifest reads the anchored round-4 row: CALIBRATION match."""
        t, r = self.calibrate()
        out = self.report()
        self.assertValid(out)
        self.assertEqual(self.line(out, "CALIBRATION"), ["CALIBRATION", "%s/raw/%s:%d" % (PKG, RAWNAME, r), "match"])


# ------------------------------------------------------------------------------------------------ H1
class T81BinText(R4Base):
    """H1: the review of a predicate and of a case list names the version of the bin's text it judged."""

    def test_reviewed_against_other_text(self):
        """A reviewed.tsv AGREE row whose bin_sha256 is not the current bins.tsv line: not admitted (superseded)."""
        rows = self.both("a1", declares=[(S1, "none")], hits=[(S1, "-", "cmp", 1, 1)])
        old = G.sha_bytes(b"an earlier text of the bin")
        t = self.tables(rows, bin_of={S1: old})
        r = self.run_rows(rows, self.official(rows, tables=t))
        self.assertValid(r)
        self.assertEqual(self.status(r, S1), "OPEN")
        self.assertIn("superseded", r["uncounted"]["a1"][2])

    def test_case_row_other_text(self):
        """A cases.tsv row whose bin_sha256 is not the current line: INVALID cases."""
        rows = self.both("a1", declares=[(S1, "none")], hits=[(S1, "-", "cmp", 1, 1)])
        t = self.tables(rows)
        lines = pathlib.Path(t["cases"]).read_text().split("\n")
        lines[1] = lines[1].replace(self.bsha(S1), G.sha_bytes(b"older"))
        t["cases"] = self.w("tools/coverage/cases.tsv", "\n".join(lines))
        self.assertInvalidAt(self.run_rows(rows, self.official(rows, tables=t)), "cases", "bin_sha256")

    def test_case_row_bad_form(self):
        rows = self.both("a1", declares=[(S1, "none")], hits=[(S1, "-", "cmp", 1, 1)])
        t = self.tables(rows)
        lines = pathlib.Path(t["cases"]).read_text().split("\n")
        lines[1] = lines[1].replace(self.bsha(S1), "xyz")
        t["cases"] = self.w("tools/coverage/cases.tsv", "\n".join(lines))
        self.assertInvalid(self.run_rows(rows, self.official(rows, tables=t)), "cases")

    def change_setup(self, change_bin):
        """S1 reviewed twice: an AGREE row of an older batch hash, then the current one; one change row."""
        rows = self.both("a1", declares=[(S1, "none")], hits=[(S1, "-", "cmp", 1, 1)])
        t = self.tables(rows)
        old = "a" * 64
        rv = pathlib.Path(t["reviewed"]).read_text().split("\n")
        first = rv[1].split("\t")
        older = list(first)
        older[2] = old
        recs = pathlib.Path(self.tmp / "rev/reviews.txt").read_text().split("\n")
        recs.append(G.review_line(S1, "AGREE", old, t["lib"], self.bsha(S1)))
        recs.append(G.plant_line(S1, old))
        p = self.w("rev/reviews.txt", "\n".join(x for x in recs if x) + "\n")
        n = len([x for x in recs if x])
        rs = sha(p)
        older[8], older[9], older[10], older[11] = "rev/reviews.txt:%d" % (n - 1), rs, "rev/reviews.txt:%d" % n, rs
        first[9], first[11] = rs, rs
        t["reviewed"] = self.w("tools/coverage/reviewed.tsv", "\n".join([rv[0], "\t".join(older), "\t".join(first)]) + "\n")
        self.w("rev/check.txt", "%s WRONG on the old batch\n%s OK on the new batch\n" % (S1, S1))
        chk = sha(self.tmp / "rev/check.txt")
        row = "\t".join([S1, old, t["bsha"], change_bin, "a case was missed", "rev/check.txt:1", chk, "rev/check.txt:2",
                         chk, "rev/reviews.txt:1", rs])
        t["changes"] = self.w("tools/coverage/changes.tsv", G.CHANGES_H + "\n" + row + "\n")
        return rows, t

    def test_change_row_same_text(self):
        """Control: the change row names the bin text of the new AGREE row: valid, S1 CLOSED."""
        rows, t = self.change_setup(self.bsha(S1))
        r = self.run_rows(rows, self.official(rows, tables=t))
        self.assertValid(r)
        self.assertEqual(self.status(r, S1), "CLOSED")

    def test_change_row_other_text(self):
        """A change row whose bin_sha256 is not its new AGREE row's: it justifies nothing, INVALID changes."""
        rows, t = self.change_setup(G.sha_bytes(b"older"))
        self.assertInvalid(self.run_rows(rows, self.official(rows, tables=t)), "changes")


# ------------------------------------------------------------------------------------------------ H2, L5
class T82Receipts(R4Base):
    """H2: a format-2 receipt counts only if its file is a committed raw output of a build-machine run (the anchor of
    C.23), its PROOF line is the file's only one, and no FAIL, FAILED, ERROR, UNKNOWN or TIMEOUT word appears in it."""

    def run_r(self, entries, **kw):
        rec = self.receipts4(entries, **kw)
        return self.run_tool(self.put(G_cov(self.n)), receipts=rec)

    def test_control_closed_formal(self):
        r = self.run_r([{"i": PIN034[0], "prop": PIN034[1]}])
        self.assertValid(r)
        self.assertEqual(self.status(r, PIN034[0]), "CLOSED-FORMAL")

    def test_pass_then_fail(self):
        text, k = G.proof_raw(PIN034[0], PIN034[1], R40, after=(
            "PROOF\tFAIL\t%s\t%s\tunbounded\trtl=%s" % (PIN034[0], PIN034[1], R40),))
        self.assertInvalidAt(self.run_r([{"i": PIN034[0], "prop": PIN034[1], "text": text, "k": k}]), "receipts",
                             "PROOF")

    def test_error_word(self):
        for w in ("ERROR", "FAIL", "FAILED", "UNKNOWN", "TIMEOUT"):
            text, k = G.proof_raw(PIN034[0], PIN034[1], R40, after=("SBY engine 1 retry: %s (solver)" % w,))
            self.assertInvalid(self.run_r([{"i": PIN034[0], "prop": PIN034[1], "text": text, "k": k}]), "receipts")

    def test_hand_written_one_line(self):
        """A one-line file typed by hand, outside docs/plans/<P>/raw/: INVALID receipts."""
        text = G.passline(PIN034[0], PIN034[1], R40) + "\n"
        self.assertInvalid(self.run_r([{"i": PIN034[0], "prop": PIN034[1], "text": text, "k": 1,
                                        "rel": "proofs/pin034.txt"}]), "receipts")

    def test_one_line_under_raw(self):
        """The same line under docs/plans/<P>/raw/ with a bm-runs line but no wrapper or bm-run line."""
        text = G.passline(PIN034[0], PIN034[1], R40) + "\n"
        self.assertInvalid(self.run_r([{"i": PIN034[0], "prop": PIN034[1], "text": text, "k": 1}]), "receipts")

    def test_no_bm_runs_line(self):
        self.assertInvalid(self.run_r([{"i": PIN034[0], "prop": PIN034[1]}], bm=False), "receipts")

    def test_bm_runs_other_commit(self):
        self.assertInvalid(self.run_r([{"i": PIN034[0], "prop": PIN034[1], "bm_staged": G.STAGED_B}]), "receipts")

    def test_bm_runs_rc_not_zero(self):
        self.assertInvalid(self.run_r([{"i": PIN034[0], "prop": PIN034[1], "bm_rc": 1}]), "receipts")

    def test_staged_line_other_commit(self):
        self.assertInvalid(self.run_r([{"i": PIN034[0], "prop": PIN034[1], "staged": G.STAGED_B}]), "receipts")

    def test_image_not_pinned(self):
        text, k = G.proof_raw(PIN034[0], PIN034[1], R40, image="sha256:" + "e" * 64)
        self.assertInvalid(self.run_r([{"i": PIN034[0], "prop": PIN034[1], "text": text, "k": k}]), "receipts")

    def test_short_commit(self):
        """L5: `commit` is the staged commit, 40 hex."""
        self.assertInvalid(self.run_r([{"i": PIN034[0], "prop": PIN034[1], "commit": "abc1234"}]), "receipts")

    def test_bmc_unbounded(self):
        """L5: a bounded method with bound unbounded."""
        for m in ("BMC", "sby bmc"):
            self.assertInvalid(self.run_r([{"i": PIN034[0], "prop": PIN034[1], "method": m}]), "receipts")


# ------------------------------------------------------------------------------------------------ H3
class T83Variants(R4Base):
    """H3: VARIANT bins close only from files whose build carries their constants (tools/coverage/variants.tsv,
    C.27); the variant-model-only list comes from that table."""

    def test_lockstep_default_build_not_taken(self):
        """A lockstep hit of FIFO-014 (FIFO_DEPTH 6) from the RTL build (FIFO_DEPTH 8): not counted."""
        rows = self.both("v1", declares=[("FIFO-014", "none")], hits=[("FIFO-014", "-", "cmp", 1, 1)])
        r = self.run_rows(rows, self.official(rows))
        self.assertValid(r)
        self.assertEqual(self.status(r, "FIFO-014"), "OPEN")
        self.assertIn("not-taken", r["uncounted"]["v1"][2])

    def test_lockstep_rtl_row_taken(self):
        """Control: CFG-032 (FOLLOW_RTL 0, the RTL build's value): counted from lockstep, mark RTL."""
        rows = self.both("v2", declares=[("CFG-032", "none")], hits=[("CFG-032", "-", "cmp", 1, 1)])
        r = self.run_rows(rows, self.official(rows))
        self.assertValid(r)
        self.assertEqual(self.status(r, "CFG-032"), "CLOSED")
        self.assertEqual(r["bin"]["CFG-032"][9], "RTL")

    def mo(self, bid, build, line=True):
        a = self.run2("mo", source="model-only", md5=MD5C, declares=[(bid, "none")], hits=[(bid, "-", "cmp", 1, 1)])
        text = pathlib.Path(a["cov"]).read_text()
        heads = "".join("build\t%s\t%s\n" % b for b in RTL_BUILD)
        text = text.replace(heads, "".join("build\t%s\t%s\n" % b for b in build), 1)
        self.put(text, name="mo.cov")
        # corrected 2026-12-15 (W7-C2 round 5; README C.16 round 5, review-r2 R2-M2: the raw header's build is the file's; measured docs/plans/w7-c2/raw/local/r5-old-on-new-20261215.txt)
        raw = pathlib.Path(a["raw"])
        raw.write_text(" ".join("build=" + ",".join("%s=%s" % (n.lower(), v) for n, v in build) if w.startswith("build=")
                                else w for w in raw.read_text().split(" ")))
        extra = ("variant-model-only\t" + bid,) if line else ()
        return self.run_rows([a], self.official([a], extra_head=extra))

    def test_model_only_wrong_build(self):
        """A model-only hit of FIFO-014 from a FIFO_DEPTH 8 build with the manifest line: not counted."""
        r = self.mo("FIFO-014", RTL_BUILD)
        self.assertValid(r)
        self.assertEqual(self.status(r, "FIFO-014"), "OPEN")

    def test_model_only_right_build(self):
        """Control: FIFO_DEPTH 6 and the manifest line: CLOSED, mark model only."""
        b = tuple(("FIFO_DEPTH", "6") if n == "FIFO_DEPTH" else (n, v) for n, v in RTL_BUILD)
        r = self.mo("FIFO-014", b)
        self.assertValid(r)
        self.assertEqual(self.status(r, "FIFO-014"), "CLOSED")
        self.assertEqual(r["bin"]["FIFO-014"][9], "model only")

    def test_vmo_line_of_rtl_row(self):
        """A variant-model-only line for CFG-032, which the table marks rtl: INVALID manifest."""
        b = tuple(("FOLLOW_RTL", "0") if n == "FOLLOW_RTL" else (n, v) for n, v in RTL_BUILD)
        self.assertInvalidAt(self.mo("CFG-032", b), "manifest", "variant")

    def test_vmo_line_of_none_row(self):
        """A variant-model-only line for SHD-048 (no build constant: closes none): INVALID manifest."""
        self.assertInvalidAt(self.mo("SHD-048", RTL_BUILD), "manifest", "variant")

    def test_table_changed(self):
        rows = self.both("v1", declares=[("CFG-032", "none")], hits=[("CFG-032", "-", "cmp", 1, 1)])
        with open(self.tmp / "tools/coverage/variants.tsv", "a") as f:
            f.write("FIFO-015\tFIFO_DEPTH=6\tmodel-only\tforged\n")
        self.assertInvalid(self.run_rows(rows, self.official(rows)), "variants")

    def test_table_missing(self):
        rows = self.both("v1", declares=[("CFG-032", "none")], hits=[("CFG-032", "-", "cmp", 1, 1)])
        os.remove(self.tmp / "tools/coverage/variants.tsv")
        self.assertInvalid(self.run_rows(rows, self.official(rows)), "variants")


# ------------------------------------------------------------------------------------------------ M1
class T84SideNote(R4Base):
    """M1: the lockstep header's rtl= note is an admitted one and faults=none."""

    def edit_raw(self, rows, old, new, which=0):
        p = pathlib.Path(rows[which]["raw"])
        text = p.read_text()
        self.assertIn(old, text)
        p.write_text(text.replace(old, new, 1))

    def setup(self):
        return self.both("n1", declares=[(S1, "none")], hits=[(S1, "-", "cmp", 1, 1)])

    def test_admitted_notes(self):
        """Control: (standin good) on Cyclesim, (design good, x-initial zero) on Verilator."""
        rows = self.setup()
        self.edit_raw(rows, " rtl=cyclesim ", " rtl=cyclesim(standin good) ", 0)
        self.edit_raw(rows, " rtl=verilator ", " rtl=verilator(design good, x-initial zero) ", 1)
        r = self.run_rows(rows, self.official(rows))
        self.assertValid(r)
        self.assertEqual(self.status(r, S1), "CLOSED")

    def test_variant_notes(self):
        for note in ("(standin good, core-variant c1)", "(standin comb_read)", "(standin good, boundary-variant b2)"):
            rows = self.setup()
            self.edit_raw(rows, " rtl=cyclesim ", " rtl=cyclesim%s " % note, 0)
            self.assertInvalidAt(self.run_rows(rows, self.official(rows)), "manifest", "rtl=")

    def test_verilator_note_form(self):
        rows = self.setup()
        self.edit_raw(rows, " rtl=verilator ", " rtl=verilator(design good, x-initial one) ", 1)
        self.assertInvalidAt(self.run_rows(rows, self.official(rows)), "manifest", "rtl=")

    def test_faults(self):
        for new in (" faults=stuck:core0.PC", "", " faults=none faults=none"):
            rows = self.setup()
            self.edit_raw(rows, " faults=none", new, 0)
            self.assertInvalidAt(self.run_rows(rows, self.official(rows)), "manifest", "faults")


# ------------------------------------------------------------------------------------------------ M2
class T85PinReceipts(R4Base):
    """M2: in an official report the receipt list is tools/coverage/receipts.tsv pinned by the manifest."""

    def setup(self):
        rows = self.both("p1", declares=[(S1, "none")], hits=[(S1, "-", "cmp", 1, 1)])
        rec = self.receipts4([{"i": PIN034[0], "prop": PIN034[1]}])
        return rows, rec

    def test_control(self):
        rows, rec = self.setup()
        r = self.run_rows(rows, self.official(rows, receipts=rec), receipts=rec)
        self.assertValid(r)
        self.assertEqual(self.status(r, PIN034[0]), "CLOSED-FORMAL")

    def test_receipts_without_pin(self):
        rows, rec = self.setup()
        self.assertInvalid(self.run_rows(rows, self.official(rows), receipts=rec), "pin")

    def test_pin_without_receipts(self):
        rows, rec = self.setup()
        self.assertInvalid(self.run_rows(rows, self.official(rows, receipts=rec)), "pin")

    def test_other_list_than_pinned(self):
        rows, rec = self.setup()
        m = self.official(rows, receipts=rec)
        other = self.w("receipts-b.tsv", pathlib.Path(rec).read_text())
        self.assertInvalid(self.run_rows(rows, m, receipts=other), "pin")

    def test_pin_other_path(self):
        rows, rec = self.setup()
        t = self.tables(rows)
        pins = [(k, "tools/coverage/%s.tsv" % k, sha(t[k])) for k in ("cases", "reviewed", "changes")]
        other = self.w("lists/receipts.tsv", pathlib.Path(rec).read_text())
        pins.append(("receipts", "lists/receipts.tsv", sha(other)))
        self.assertInvalid(self.run_rows(rows, self.official(rows, tables=t, pins=pins), receipts=other), "pin")


# ------------------------------------------------------------------------------------------------ M3
class T86Records(R4Base):
    """M3: record lines in fixed forms; DISAGREE blocks; ids named as whole ids; review lines name the hashes."""

    def setup(self):
        return self.both("r1", declares=[(S1, "none")], hits=[(S1, "-", "cmp", 1, 1)])

    def test_agree_then_disagree(self):
        """(a) An AGREE row and a later DISAGREE row of the same hashes: not admitted (disagreed)."""
        rows = self.setup()
        t = self.tables(rows)
        rv = pathlib.Path(t["reviewed"]).read_text().rstrip("\n").split("\n")
        recs = pathlib.Path(self.tmp / "rev/reviews.txt").read_text().rstrip("\n").split("\n")
        recs.append(G.review_line(S1, "DISAGREE", t["bsha"], t["lib"], self.bsha(S1)))
        p = self.w("rev/reviews.txt", "\n".join(recs) + "\n")
        rs = sha(p)
        rows_tsv = [rv[0]]
        for x in rv[1:]:
            f = x.split("\t")
            f[9], f[11] = rs, rs
            rows_tsv.append("\t".join(f))
        dis = rows_tsv[1].split("\t")
        dis[7], dis[8] = "DISAGREE", "rev/reviews.txt:%d" % len(recs)
        rows_tsv.append("\t".join(dis))
        t["reviewed"] = self.w("tools/coverage/reviewed.tsv", "\n".join(rows_tsv) + "\n")
        r = self.run_rows(rows, self.official(rows, tables=t))
        self.assertValid(r)
        self.assertEqual(self.status(r, S1), "OPEN")
        self.assertIn("disagreed", r["uncounted"]["r1"][2])

    def test_disagree_then_agree(self):
        """Control: the last row of the current hashes decides; DISAGREE then AGREE admits."""
        rows = self.setup()
        t = self.tables(rows, verdicts={S1: "DISAGREE"})
        rv = pathlib.Path(t["reviewed"]).read_text().rstrip("\n").split("\n")
        recs = pathlib.Path(self.tmp / "rev/reviews.txt").read_text().rstrip("\n").split("\n")
        recs.append(G.review_line(S1, "AGREE", t["bsha"], t["lib"], self.bsha(S1)))
        p = self.w("rev/reviews.txt", "\n".join(recs) + "\n")
        rs = sha(p)
        out = [rv[0]]
        for x in rv[1:]:
            f = x.split("\t")
            f[9], f[11] = rs, rs
            out.append("\t".join(f))
        ag = out[1].split("\t")
        ag[7], ag[8] = "AGREE", "rev/reviews.txt:%d" % len(recs)
        out.append("\t".join(ag))
        t["reviewed"] = self.w("tools/coverage/reviewed.tsv", "\n".join(out) + "\n")
        r = self.run_rows(rows, self.official(rows, tables=t))
        self.assertValid(r)
        self.assertEqual(self.status(r, S1), "CLOSED")

    def rewrite_record(self, t, k, new, file="rev/reviews.txt", col_sha=(9, 11), table="reviewed"):
        recs = pathlib.Path(self.tmp / file).read_text().rstrip("\n").split("\n")
        recs[k - 1] = new
        p = self.w(file, "\n".join(recs) + "\n")
        rs = sha(p)
        rv = pathlib.Path(t[table]).read_text().rstrip("\n").split("\n")
        out = [rv[0]]
        for x in rv[1:]:
            f = x.split("\t")
            for c in col_sha:
                f[c] = rs
            out.append("\t".join(f))
        t[table] = self.w("tools/coverage/%s.tsv" % table, "\n".join(out) + "\n")
        return t

    @staticmethod
    def k_of(t, i, plant=False):
        """The line of id i's REVIEW record (or PLANT record) in rev/reviews.txt, or of its case row in rev/cases.md."""
        k = t["ids"].index(i) + 1
        return k + len(t["ids"]) if plant else k

    def test_review_record_prose(self):
        """(b) The review record `S1: not AGREE until PS` (not the REVIEW form): INVALID reviewed."""
        rows = self.setup()
        t = self.tables(rows)
        t = self.rewrite_record(t, self.k_of(t, S1), "%s: not AGREE until PS is added" % S1)
        self.assertInvalid(self.run_rows(rows, self.official(rows, tables=t)), "reviewed")

    def test_review_record_other_hash(self):
        """(d) An AGREE row copied forward: its record names another batch hash. INVALID reviewed."""
        rows = self.setup()
        t = self.tables(rows)
        t = self.rewrite_record(t, self.k_of(t, S1), G.review_line(S1, "AGREE", "b" * 64, t["lib"], self.bsha(S1)))
        self.assertInvalid(self.run_rows(rows, self.official(rows, tables=t)), "reviewed")

    def test_review_record_other_id(self):
        """(c) The record of another id (WAIT-004 for a row of T-004): INVALID reviewed."""
        rows = self.setup()
        t = self.tables(rows)
        t = self.rewrite_record(t, self.k_of(t, S1), G.review_line("X" + S1, "AGREE", t["bsha"], t["lib"],
                                                                     self.bsha(S1)))
        self.assertInvalid(self.run_rows(rows, self.official(rows, tables=t)), "reviewed")

    def test_plant_record_prose(self):
        rows = self.setup()
        t = self.tables(rows)
        t = self.rewrite_record(t, self.k_of(t, S1, plant=True), "%s KILLED (plant record)" % S1)
        self.assertInvalid(self.run_rows(rows, self.official(rows, tables=t)), "reviewed")

    def case_record(self, line, i=S1, rows=None):
        rows = rows or self.setup()
        t = self.tables(rows)
        t = self.rewrite_record(t, self.k_of(t, i), line, file="rev/cases.md", col_sha=(4,), table="cases")
        return self.run_rows(rows, self.official(rows, tables=t))

    def test_case_record_forms(self):
        """C.18 round 4: the case-list record is a review table row whose first cell is the id and whose last
        verdict cell says AGREE."""
        bad = ["%s: AGREE" % S1, "| %s | none | AGREE | DISAGREE (the list is short) |" % S1,
               "| %s | none | not AGREE until reviewed |" % S1, "| X%s | none | AGREE | other id |" % S1,
               "| T-004, %s | none | AGREE | two ids |" % S1]
        for line in bad:
            self.assertInvalid(self.case_record(line), "cases")

    def test_case_record_resolved(self):
        """Control (m4): `| id | X1, DISAGREE low | AGREE (resolved) | ... |` is an AGREE record."""
        r = self.case_record("| %s | X1, DISAGREE low: one case | AGREE (resolved) | text |" % S1)
        self.assertValid(r)

    def test_wait_line_does_not_name_t(self):
        """(c) "names the id": a line about WAIT-004 does not name T-004 (C.18-C.20 round 4 definition)."""
        rows = self.both("r2", declares=[("T-004", "none")], hits=[("T-004", "-", "cmp", 1, 1)])
        self.assertInvalid(self.case_record("| WAIT-004 | none | AGREE | T-004 |", i="T-004", rows=rows), "cases")
        rows = self.both("r3", declares=[("T-004", "none")], hits=[("T-004", "-", "cmp", 1, 1)])
        self.assertValid(self.case_record("| T-004 | none | AGREE | WAIT-004 is another bin |", i="T-004", rows=rows))


# ------------------------------------------------------------------------------------------------ M4
class T87Library(R4Base):
    """M4: the admission covers every file the library compiles."""

    def run_with(self, change):
        """Tables written for the library as it is, then `change` (a file of tools/coverage/pred), then the runs (so
        that their pred lines name the changed files) and the report."""
        pre = self.both("l0", declares=[(S1, "none")], hits=[(S1, "-", "cmp", 1, 1)])
        t = self.tables(pre)
        for p in (self.tmp / "runs").glob("*.cov"):
            p.unlink()
        for rel, text in change.items():
            self.w(rel, text)
        rows = self.both("l1", declares=[(S1, "none")], hits=[(S1, "-", "cmp", 1, 1)])
        return self.run_rows(rows, self.official(rows, tables=t))

    def test_control_current_library(self):
        """Control: a row whose lib_sha256 covers pv.ml, dune and covpred.ml as they are: admitted."""
        self.w("tools/coverage/pred/dune", "(library (name covpred))\n")
        self.w("tools/coverage/pred/covpred.ml", "let batches = [ B99_t.batch ]\n")
        r = self.run_with({})
        self.assertValid(r)
        self.assertEqual(self.status(r, S1), "CLOSED")

    def test_other_batch_changed(self):
        self.w("tools/coverage/pred/b98_o.ml", "let helper = 1\n")
        r = self.run_with({"tools/coverage/pred/b98_o.ml": "let helper = 2\n"})
        self.assertValid(r)
        self.assertEqual(self.status(r, S1), "OPEN")
        self.assertIn("superseded", r["uncounted"]["l1"][2])

    def test_dune_changed(self):
        self.w("tools/coverage/pred/dune", "(library (name covpred))\n")
        r = self.run_with({"tools/coverage/pred/dune": "(library (name covpred) (preprocess (pps ppx_x)))\n"})
        self.assertValid(r)
        self.assertEqual(self.status(r, S1), "OPEN")

    def test_covpred_changed(self):
        self.w("tools/coverage/pred/covpred.ml", "let batches = [ B99_t.batch ]\n")
        r = self.run_with({"tools/coverage/pred/covpred.ml": "let batches = [ wrap B99_t.batch ]\n"})
        self.assertValid(r)
        self.assertEqual(self.status(r, S1), "OPEN")


# ------------------------------------------------------------------------------------------------ M5, X1
class T88Calibration(R4Base):
    """M5 and X1: the anchored calibration row of round 4."""

    def bad(self, **kw):
        self.calibrate(**kw)
        return self.report()

    def test_parts_differ(self):
        self.assertInvalidAt(self.bad(tool_prefix="b| ", result_prefix="a| "), "calibration", "prefix")

    def test_second_tool_line(self):
        self.assertInvalidAt(self.bad(extra_r6=("R6| R6 TOOL sha256=" + "f" * 64,)), "calibration", "R6 TOOL")

    def test_check_line_missing_or_red(self):
        for checks in ({"e": None}, {"c": "red=OK green=FAIL"}, {"a1": "red=FAIL green=OK"}):
            self.assertInvalidAt(self.bad(checks=checks), "calibration", "R6 CHECK")

    def test_summary_missing(self):
        self.assertInvalidAt(self.bad(summary=False), "calibration", "R6 SUMMARY")

    def test_staged_line(self):
        for kw in ({"staged_lines": []}, {"staged_lines": [G.STAGED, G.STAGED]}, {"staged_lines": [G.STAGED_B]}):
            self.assertInvalidAt(self.bad(**kw), "calibration", "staged commit")

    def test_bm_runs_staged(self):
        """X1: the bm-runs.txt line names the staged commit (staged=<40 hex>)."""
        for kw in ({"bm_staged": ""}, {"bm_staged": G.STAGED_B}):
            self.assertInvalidAt(self.bad(**kw), "calibration", "staged=")

    def test_bm_runs_two_lines(self):
        t, r = self.calibrate()
        rec = pathlib.Path(self.tmp / PKG / "bm-runs.txt").read_text()
        self.w("%s/bm-runs.txt" % PKG, rec + rec)
        self.assertInvalidAt(self.report(), "calibration", "bm-runs.txt")

    def test_image_not_in_versions(self):
        """X1: the bm-run line's image is not an image ID of env/versions.env."""
        self.assertInvalidAt(self.bad(image="sha256:" + "e" * 64), "calibration", "versions.env")

    def test_versions_missing(self):
        self.calibrate()
        os.remove(self.tmp / "env/versions.env")
        self.assertInvalidAt(self.report(), "calibration", "versions.env")

    def test_old_header(self):
        """The round-3 header (no staged column): INVALID calibration."""
        s = tool_sha()
        raw, t, r, rec = G.calib_texts(s, name=RAWNAME)
        rp = self.w("%s/raw/%s" % (PKG, RAWNAME), raw)
        self.w("%s/bm-runs.txt" % PKG, rec + "\n")
        self.w("tools/coverage/calibration.tsv", "tool_sha256\tdate\traw\traw_sha256\ttool_line\tresult_line\n"
               "%s\t2026-12-03\t%s/raw/%s\t%s\t%d\t%d\n" % (s, PKG, RAWNAME, sha(rp), t, r))
        self.assertInvalid(self.report(), "calibration")

    def test_other_tool_staged_malformed(self):
        self.calib_row("a" * 64, "%s/raw/none.txt" % PKG, "b" * 64, "abc1234", 3, 9)
        self.assertInvalid(self.report(), "calibration")

    def test_other_tool_row_ignored(self):
        self.calib_row("a" * 64, "%s/raw/none.txt" % PKG, "b" * 64, G.STAGED, 3, 9)
        out = self.report()
        self.assertValid(out)
        self.assertEqual(self.line(out, "CALIBRATION"), ["CALIBRATION", "none"])


# ------------------------------------------------------------------------------------------------ C.26
class T89ListRefs(R4Base):
    """C.26 round 4: --list-refs names the new inputs (variants.tsv, env/versions.env, the receipt list and the raw
    outputs and bm-runs.txt files its rows cite)."""

    def refs(self):
        p = subprocess.run([sys.executable, str(TOOL), "--root", str(self.tmp), "--bins", str(BINS), "--list-refs"],
                           capture_output=True, text=True, timeout=120, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        return [l.split("\t")[1] for l in p.stdout.splitlines() if l.startswith("REF\t")]

    def test_new_refs(self):
        self.calibrate()
        self.receipts4([{"i": PIN034[0], "prop": PIN034[1], "name": "proof-a.txt"}])
        refs = self.refs()
        for want in ("tools/coverage/variants.tsv", "env/versions.env", "tools/coverage/receipts.tsv",
                     "%s/raw/proof-a.txt" % PROOF_PKG, "%s/bm-runs.txt" % PROOF_PKG):
            self.assertIn(want, refs)


# ------------------------------------------------------------------------------------------------ L3
class T90Props(R4Base):
    def test_formal_bin_without_row(self):
        """L3 (answered, regression): a FORMAL bin without a props.tsv row is INVALID props."""
        lines = (self.tmp / "tools/coverage/props.tsv").read_text().split("\n")
        self.w("tools/coverage/props.tsv", "\n".join(l for l in lines if not l.startswith("PIN-034\t")))
        self.assertInvalidAt(self.report(), "props", "PIN-034")


if __name__ == "__main__":
    unittest.main()
