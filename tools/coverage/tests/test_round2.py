"""Tests of the W6-C3 round-2 tightening of tools/coverage/closure_report.py (tools/coverage/README.md C.3, C.6, C.9,
C.16 and C.19 notes "round 2"; docs/plans/w6-c3/README.md section 7; ruling W6-42 (4), (5)). Written 2026-12-02 by
W6-C3 role 乙 (round 2) before the tool change; each test names its plan row and the input that the tool of round 1
(sha256 3d110c29...) judges wrongly. Run (C.12):
  PYTHONDONTWRITEBYTECODE=1 tools/hostguard/hostguard.sh python3 -m unittest -v tools/coverage/tests/test_round2.py
"""
import hashlib
import os
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from test_closure_report import ORDER, cov_text  # noqa: E402
import r3forms as F  # noqa: E402
import r4forms as G  # noqa: E402  (W6-C3 round 4)
from test_tighten import M40, MD5, R40, RTL_BUILD, S1, S2, S3, TBase, sha  # noqa: E402

MD5B = "fedcba9876543210fedcba9876543210"
MD5C = "00112233445566778899aabbccddeeff"
PV = "let helper = 1\n"
# every bin id in double quotes, so that a reviewed.tsv row of any id names a batch file that contains it (C.19)
B99 = "let ids = [ %s ]\n" % "; ".join('"%s"' % i for i in ORDER)


class R2Base(TBase):
    """Official run sets on both sides with pred lines: the predicate files are fixed before any coverage file is
    written, so that every file can name their sha256 (C.3 `pred`, C.16 `pins`)."""

    def setUp(self):
        super().setUp()
        self.w("tools/coverage/pred/pv.ml", PV)
        self.w("tools/coverage/pred/b99_t.ml", B99)

    def twin_rows(self, rows):
        """The tests of this file write both sides themselves: no twins (TBase.twin_rows, added after this file's red
        run of 419bf720, would hide the one-side inputs of T50 and T52)."""
        self.twins = []
        return []

    def pred_lines(self):
        d = self.tmp / "tools/coverage/pred"
        return tuple("pred\tpred/%s=%s" % (n, sha(d / n)) for n in sorted(os.listdir(d))
                     if (n.endswith(".ml") or n.endswith(".mli")) and (d / n).is_file())

    def tables(self, rows, cases=None, reviewed=None, changes=None, drop_case=(), drop_review=()):
        """As TBase.tables, but the predicate files are the fixed ones of setUp (not rewritten)."""
        decl = {}
        for row in rows:
            for line in pathlib.Path(row["cov"]).read_text().split("\n"):
                f = line.split("\t")
                if f[0] == "declare":
                    decl.setdefault(f[1], f[2])
        ids = sorted(decl)
        # corrected 2026-12-03 (W6-C3 round 4; README C.18-C.21, C.23 round 4 (review H1, H2, M3, M5; ruling W6-64 X1); measured docs/plans/w6-c3/raw/local/r4-old-on-new-20261203.txt: the old suites fail on the round-4 tool for the old fixture forms): the records in the round-4 forms (G.records); the case rows cite lines 2n+k+1
        bsha = sha(self.tmp / "tools/coverage/pred/b99_t.ml")
        # corrected 2026-12-15 (W7-C2 round 5; README C.19 round 5, review-r2 R2-L6: lib_sha256 also covers the lockstep library's Pred helpers under --root; measured docs/plans/w7-c2/raw/local/r5-old-on-new-20261215.txt)
        lib = hashlib.sha256(("%s  pv.ml\n" % sha(self.tmp / "tools/coverage/pred/pv.ml") + G.helper_lines(str(self.tmp))
                              ).encode("ascii")).hexdigest()
        self.w("rev/records.txt", "\n".join(G.records(ids, decl, bsha, lib)) + "\n")
        n = len(ids)
        if cases is None:
            cases = ["%s\t%s\trev/records.txt:%d" % (i, decl[i], 2 * n + k + 1) for k, i in enumerate(ids)
                     if i not in drop_case]
        if reviewed is None:
            reviewed = ["%s\tpred/b99_t.ml\t%s\t%s\tgeng\t2026-12-02\tAGREE\trev/records.txt:%d\trev/records.txt:%d"
                        % (i, bsha, lib, k + 1, n + k + 1) for k, i in enumerate(ids) if i not in drop_review]
        # corrected 2026-12-02 (W6-C3 round 3; README C.16, C.18-C.20, C.23 round 3; measured docs/plans/w6-c3/raw/local/r3-old-on-new-20261202.txt: 21 tests fail on the round-3 tool only for the old fixture forms): the round-3 headers; rows
        # in the round-2 form get the sha256 of their record files (C.18-C.20 round 3)
        cases = [F.add_shas("cases", x, self.tmp) for x in cases]
        reviewed = [F.add_shas("reviewed", x, self.tmp) for x in reviewed]
        changes = [F.add_shas("changes", x, self.tmp) for x in (changes or [])]
        c = self.w("tools/coverage/cases.tsv", F.CASES_H + "\n" + "".join(x + "\n" for x in cases))
        rv = self.w("tools/coverage/reviewed.tsv", F.REVIEWED_H + "\n" + "".join(x + "\n" for x in reviewed))
        ch = self.w("tools/coverage/changes.tsv", F.CHANGES_H + "\n" + "".join(x + "\n" for x in changes))
        return {"cases": c, "reviewed": rv, "changes": ch, "bsha": bsha, "lib": lib}

    def run2(self, run, declares=(), hits=(), side="cyclesim", md5=MD5, verdict="PASS", mismatches=0, result=None,
             pred=True, source="lockstep", stim_path=None, test=None, seed="-", comment=None):
        """One run of an official set (its coverage file and raw output); returns its manifest row."""
        # corrected 2026-12-02 (W6-C3 round 3; README C.16, C.18-C.20, C.23 round 3; measured docs/plans/w6-c3/raw/local/r3-old-on-new-20261202.txt: 21 tests fail on the round-3 tool only for the old fixture forms): the raw output's H.7 COUNTS
        # line agrees with its RESULT line and the file (compared, mismatches; C.16 round 3)
        res0 = result or ("RESULT 0 mismatches (1000 cycles, 100 fields per cycle, 10 DOUT compares)"
                          if source == "lockstep" else "RESULT PASS (1000 rows)")
        n_cmp, n_mo, n_mis = F.counts_of(res0, mismatches)
        extra = ["stimulus\t%s@md5:%s" % (stim_path or "s/%s.stim" % run, md5)]
        if pred:
            extra += list(self.pred_lines())
        text = cov_text(run, source=source, verdict=verdict, declares=declares, hits=hits, model=M40,
                        design="hw@" + R40, build=RTL_BUILD, extra=tuple(extra), mismatches=mismatches, test=test,
                        seed=seed, compared=n_cmp if source == "lockstep" else None)
        if comment is not None:
            text = text.replace("protoemu-coverage 1\n", "protoemu-coverage 1\n# %s\n" % comment, 1)
        cov = self.put(text, name=run + ".cov")
        if source == "lockstep":
            # corrected 2026-12-15 (W7-C2 round 5; README C.16 round 5, review-r2 R2-M2: a raw header's build words equal the file's build lines): the header names the file's build in lockstep.exe's and diagrun.exe's forms
            head = "LOCKSTEP run=%s stim=s/%s.stim md5=%s rtl=%s seed=- build=fifo_depth=8 pkt_hw=7 latch_present=1 shd_present=1 init_rtl=1 follow_rtl=0 rec_depth_log2=9 rows=1000 faults=none" % (
                run, run, md5, side)
            res = result or "RESULT 0 mismatches (1000 cycles, 100 fields per cycle, 10 DOUT compares)"
            raw = "%s\n%s\n%s\n" % (head, F.counts_line(n_cmp, n_mis, n_mo), res)
        else:
            head = "MODEL-ONLY-RUN run=%s stim=s/%s.stim md5=%s build=fifo_depth=8,pkt_hw=7,latch_present=1,shd_present=1,init_rtl=1,follow_rtl=0,rec_depth_log2=9 rows=1000" % (run, run, md5)
            res = result or "RESULT PASS (1000 rows)"
            raw = "%s\n%s\n" % (head, res)
        rawp = self.w("raw/%s.out" % run, raw)
        return {"id": run, "source": source, "cov": cov, "raw": rawp, "line": raw.split("\n").index(res) + 1,
                "md5": md5, "side": side if source == "lockstep" else "-"}

    def both(self, run, **kw):
        """The run on cyclesim and its twin on verilator (run id + '.vl'; the writer's comment names the side)."""
        a = self.run2(run, side="cyclesim", comment="written by test; rtl side cyclesim", **kw)
        b = self.run2(run + ".vl", side="verilator", comment="written by test; rtl side verilator", **kw)
        return [a, b]

    def pair(self, run_a, run_b, side, md5a=MD5, md5b=MD5B, result="RUN038 RESULT HIT pair compared", suffix=""):
        """A RUN-038 pair file (pred README P.7.3) of two run rows, and its raw output (run038.exe stdout)."""
        rid = "run038.%s.%s" % (run_a, run_b)
        stim = "s/a.stim@md5:%s+s/b.stim@md5:%s" % (md5a, md5b)
        text = cov_text(rid, declares=[("RUN-038", "none")], hits=[("RUN-038", "-", "cmp", 1, 999)], model=M40,
                        design="hw@" + R40, build=RTL_BUILD, extra=("stimulus\t" + stim,), test="run038-pair")
        text = text.replace("protoemu-coverage 1\n", "protoemu-coverage 1\n# written by run038.exe; A %s B %s\n"
                            % (run_a, run_b), 1)
        cov = self.put(text, name=rid + ".cov")
        raw = ["RUN038 INPUT A run=%s stim=s/a.stim md5=%s rows=1000 verdict=PASS mismatches=0 compared=1000" % (run_a, md5a),
               "RUN038 INPUT B run=%s stim=s/b.stim md5=%s rows=1000 verdict=PASS mismatches=0 compared=1000" % (run_b, md5b),
               "RUN038 PREMISE passing OK", "RUN038 COUNTS rows=1000 v_rows_differ=990 items_compared=9 exempt_differ=3",
               result]
        # corrected 2026-12-02 (W6-C3 round 3; README C.16, C.18-C.20, C.23 round 3; measured docs/plans/w6-c3/raw/local/r3-old-on-new-20261202.txt: 21 tests fail on the round-3 tool only for the old fixture forms): the five premises of P.7.3 (C.16 round 3)
        raw[2:3] = ["RUN038 PREMISE %s OK" % p for p in F.PREMISES]
        rawp = self.w("raw/%s%s.out" % (rid, suffix), "\n".join(raw) + "\n")
        return {"id": rid, "source": "lockstep", "cov": cov, "raw": rawp, "line": len(raw), "md5": md5b, "side": side}

    def official(self, rows, **kw):
        self.calibrate()
        return self.manifest(rows, **kw)

    def run_rows(self, rows, m):
        return self.run_tool(*[r["cov"] for r in rows], manifest=m)


# ------------------------------------------------------------------------------------------------ 1c: V2 sides
class T50Sides(R2Base):
    def test_both_sides_closed(self):
        """Control: one stimulus on both sides, both passing, pred lines of the tree: official, S1 CLOSED."""
        rows = self.both("a1", declares=[(S1, "none")], hits=[(S1, "-", "cmp", 1, 1)])
        r = self.run_rows(rows, self.official(rows))
        self.assertValid(r)
        self.assertEqual(self.line(r, "OFFICIAL"), ["OFFICIAL", "yes"])
        self.assertEqual(self.status(r, S1), "CLOSED")

    def test_manifest_with_one_side(self):
        """Ruling W6-42 (4): `sides cyclesim` (no Verilator, v1:226) is INVALID; round 1 admits it."""
        # pred=False: without pred lines the round-1 tool reads the file (with them it stops at the unknown key)
        a = self.run2("a1", declares=[(S1, "none")], hits=[(S1, "-", "cmp", 1, 1)], pred=False)
        r = self.run_rows([a], self.official([a], sides="cyclesim"))
        self.assertInvalid(r, "manifest")

    def test_stimulus_on_one_side_only(self):
        """Both sides named, but the stimulus ran on cyclesim only: INVALID; round 1 closes S1 with it."""
        a = self.run2("a1", declares=[(S1, "none")], hits=[(S1, "-", "cmp", 1, 1)], pred=False)  # as above
        r = self.run_rows([a], self.official([a]))
        self.assertInvalid(r, "manifest")

    def test_failing_side_blocks_the_other(self):
        """A Verilator mismatch beside a Cyclesim pass of one stimulus: S1 OPEN, the cyclesim run's hit uncounted
        passing:side-failing; round 1 closes S1 with the cyclesim run."""
        a = self.run2("f1", side="cyclesim", declares=[(S1, "none")], hits=[(S1, "-", "cmp", 1, 1)])
        b = self.run2("f1.vl", side="verilator", declares=[(S1, "none")], hits=[(S1, "-", "cmp", 1, 1)], verdict="FAIL",
                      mismatches=2, result="RESULT MISMATCH (first at row 5, cycle 2; 2 mismatching cycles of 1000 compared)")
        r = self.run_rows([a, b], self.official([a, b]))
        self.assertValid(r)
        self.assertEqual(self.status(r, S1), "OPEN")
        self.assertEqual(r["uncounted"]["f1"][2], "passing:side-failing")
        self.assertEqual(r["uncounted"]["f1.vl"][2], "failing:verdict=FAIL,mismatches=2")

    def test_model_only_rows_need_no_side(self):
        """Control: a model-only row (side -) beside a two-side lockstep set is valid and counts its DIAG hit."""
        rows = self.both("a1", declares=[(S1, "none")])
        mo = self.run2("mo1", source="model-only", md5=MD5C, declares=[("DIAG-021", "none")],
                       hits=[("DIAG-021", "-", "cmp", 1, 3)])
        r = self.run_rows(rows + [mo], self.official(rows + [mo]))
        self.assertValid(r)
        self.assertEqual(self.status(r, "DIAG-021"), "CLOSED")


# ------------------------------------------------------------------------------------ 7b: manifest duplicates
class T51ManifestDuplicates(R2Base):
    def test_two_rows_one_raw(self):
        """Two run rows that name one raw output (RAW_SHA256 equal): INVALID; round 1 admits it."""
        rows = self.both("a1", declares=[(S1, "none")], hits=[(S1, "-", "cmp", 1, 1)])
        rows2 = self.both("a2", md5=MD5B, declares=[(S2, "none")], hits=[(S2, "-", "cmp", 1, 1)])
        rows2[0]["raw"] = rows[0]["raw"]  # a2's row names a1's raw output
        m = self.official(rows + rows2)
        r = self.run_rows(rows + rows2, m)
        self.assertInvalid(r, "manifest")
        self.assertTrue(any("RAW_SHA256" in f[3] for f in r["invalid"] if f[1] == "manifest"), r["invalid"])

    def test_one_stimulus_twice_on_one_side(self):
        """One stimulus run twice on cyclesim (two ids, two raws, different hits): INVALID; round 1 admits it."""
        rows = self.both("a1", declares=[(S1, "none"), (S2, "none")], hits=[(S1, "-", "cmp", 1, 1)])
        x = self.run2("a1b", side="cyclesim", declares=[(S1, "none"), (S2, "none")], hits=[(S2, "-", "cmp", 1, 1)])
        r = self.run_rows(rows + [x], self.official(rows + [x]))
        self.assertInvalid(r, "manifest")
        self.assertTrue(any("twice on side cyclesim" in f[3] for f in r["invalid"] if f[1] == "manifest"), r["invalid"])


# --------------------------------------------------------------------------------------- C.16 pair rows (RUN-038)
class T52PairRows(R2Base):
    def setup_pair(self, result="RUN038 RESULT HIT pair compared", b_side_vl="verilator", b_id=None):
        ra = self.both("ra", md5=MD5)
        rb = self.both("rb", md5=MD5B)
        p1 = self.pair("ra", b_id or "rb", "cyclesim", result=result)
        p2 = self.pair("ra.vl", "rb.vl", b_side_vl, result=result)
        return ra + rb + [p1, p2]

    def test_pair_rows_close_run038(self):
        """C.16 pair rows: the RUN-038 pair file of each side, bound to run038.exe's RESULT HIT line and to its two
        input rows; RUN-038 CLOSED. Round 1 refuses every pair row (no RESULT line), so no official report can hold
        the pair file."""
        rows = self.setup_pair()
        r = self.run_rows(rows, self.official(rows))
        self.assertValid(r)
        self.assertEqual(self.line(r, "OFFICIAL"), ["OFFICIAL", "yes"])
        self.assertEqual(self.status(r, "RUN-038"), "CLOSED")

    def test_pair_result_not_hit(self):
        rows = self.setup_pair(result="RUN038 RESULT MISS v-differ")
        r = self.run_rows(rows, self.official(rows))
        self.assertInvalid(r, "manifest")
        self.assertTrue(any("RUN038 RESULT HIT" in f[3] for f in r["invalid"] if f[1] == "manifest"), r["invalid"])

    def test_pair_input_not_a_row(self):
        rows = self.setup_pair(b_id="rz")
        r = self.run_rows(rows, self.official(rows))
        self.assertInvalid(r, "manifest")
        self.assertTrue(any("RUN038 INPUT B" in f[3] for f in r["invalid"] if f[1] == "manifest"), r["invalid"])

    def test_pair_on_one_side_only(self):
        ra = self.both("ra", md5=MD5)
        rb = self.both("rb", md5=MD5B)
        rows = ra + rb + [self.pair("ra", "rb", "cyclesim")]
        r = self.run_rows(rows, self.official(rows))
        self.assertInvalid(r, "manifest")


# --------------------------------------------------------------------------------------------- 4b: pred lines
class T53PredLines(R2Base):
    def test_pred_lines_accepted(self):
        """C.3 `pred`: a file with pred lines is valid (round 1: unknown key, INVALID format)."""
        f = self.put(cov_text("p1", declares=[(S1, "none")], hits=[(S1, "-", "cmp", 1, 1)], extra=self.pred_lines()))
        r = self.run_tool(f)
        self.assertValid(r)
        self.assertEqual(self.status(r, S1), "CLOSED")

    def test_pred_line_format(self):
        good = self.pred_lines()[0]
        for bad in (("pred\tpred/x.ml",), ("pred\tpred/x.ml=" + "A" * 64,), ("pred\tcheck/x.ml=" + "a" * 64,),
                    ("pred\tpred/x.txt=" + "a" * 64,), (good, good), ("pred\tpred/x.ml=1\tpred/y.ml=2",)):
            f = self.put(cov_text("pf", extra=bad))
            self.assertInvalid(self.run_tool(f), "format")
        f = self.put(cov_text("rs", source="rtl-sim", judges=(("hostif-ref", "PASS"),), extra=(good,)))
        self.assertInvalid(self.run_tool(f), "format")

    def test_official_file_without_pred_lines(self):
        """Review §3 4: an official file that does not say which predicates wrote it: INVALID pins (round 1: valid)."""
        rows = self.both("n1", declares=[(S1, "none")], hits=[(S1, "-", "cmp", 1, 1)], pred=False)
        r = self.run_rows(rows, self.official(rows))
        self.assertInvalid(r, "pins")

    def test_official_file_of_other_predicates(self):
        """The run set was written with another b99_t.ml than the tree's: INVALID pins."""
        rows = self.both("o1", declares=[(S1, "none")], hits=[(S1, "-", "cmp", 1, 1)])
        self.w("tools/coverage/pred/b99_t.ml", B99 + "(* changed after the runs *)\n")
        r = self.run_rows(rows, self.official(rows))
        self.assertInvalid(r, "pins")
        self.w("tools/coverage/pred/b99_t.ml", B99)
        self.w("tools/coverage/pred/pv.mli", "val helper : int\n")  # a file the runs did not name
        r = self.run_rows(rows, self.official(rows))
        self.assertInvalid(r, "pins")


# ------------------------------------------------------------------------------------------- 7a: duplicate runs
class T54DuplicateRuns(R2Base):
    BASE = dict(declares=[(S1, "none")], hits=[(S1, "-", "cmp", 1, 1)], test="t", seed="1",
                extra=("stimulus\ts/x.stim@md5:" + MD5,))

    def copies(self, edit):
        t = cov_text("x1", **self.BASE)
        a = self.put(t)
        b = self.put(edit(t.replace("run\tx1", "run\tx2")))
        return self.run_tool(a, b)

    def test_copy_with_other_test_line(self):
        """The known gap of round 1: a copy with another test name escapes 'equal except for the run line'."""
        self.assertInvalid(self.copies(lambda t: t.replace("test\tt\n", "test\tt-copy\n")), "runset")

    def test_copy_with_added_comment(self):
        self.assertInvalid(self.copies(lambda t: t.replace("protoemu-coverage 1\n", "protoemu-coverage 1\n# copy\n")),
                           "runset")

    def test_copy_with_other_seed_and_path(self):
        self.assertInvalid(self.copies(lambda t: t.replace("seed\t1\n", "seed\t2\n").replace("s/x.stim@", "other/x.stim@")),
                           "runset")

    def test_other_stimulus_is_not_a_copy(self):
        """Control: equal but for the stimulus md5 (another stimulus) is not a copy."""
        r = self.copies(lambda t: t.replace("md5:" + MD5, "md5:" + MD5B))
        self.assertValid(r)

    def test_two_sides_are_not_copies_only_when_official(self):
        """The two sides' files of one stimulus are equal but for run id and comment: allowed only in an official
        report whose manifest gives them different sides (the control of T50); without a manifest they are a copy."""
        rows = self.both("a1", declares=[(S1, "none")], hits=[(S1, "-", "cmp", 1, 1)])
        r = self.run_tool(rows[0]["cov"], rows[1]["cov"])
        self.assertInvalid(r, "runset")


if __name__ == "__main__":
    unittest.main()
