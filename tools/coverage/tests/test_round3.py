"""Tests of the W6-C3 round-3 tightening of tools/coverage/closure_report.py (ruling W6-55; docs/plans/w6-c3/README.md
section 12; tools/coverage/README.md notes "Tightened 2026-12-02 (W6-C3 round 3)" in C.4, C.15, C.16, C.18-C.20, C.23).
Written 2026-12-02 by W6-C3 role 乙 (round 3) before the tool change, from role 丁's findings in
docs/plans/w6-e6/disagreements.txt (D1 R17, D2 T07, G1 R02, G2 C08, G4; the cases themselves were not read). The
official sets are written in the round-3 forms (tools/coverage/tests/r3forms.py): the tool of 42f61581 (sha256
cbf03f7c...) refuses those forms or judges the stated bad inputs a pass, so every test here is red on it.
Run (C.12):
  PYTHONDONTWRITEBYTECODE=1 tools/hostguard/hostguard.sh python3 -m unittest -v tools/coverage/tests/test_round3.py
"""
import hashlib
import os
import pathlib
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import r3forms as F  # noqa: E402
from test_closure_report import cov_text  # noqa: E402
from test_round2 import MD5, MD5B, MD5C, R2Base  # noqa: E402
from test_tighten import H2, M40, R40, RTL_BUILD, S1, S2, S3, sha, tool_sha  # noqa: E402
import r4forms as G  # noqa: E402  (W6-C3 round 4)

PKG = "docs/plans/r6pkg"
RAWNAME = "r6job-20261202000000.txt"


class R3Base(R2Base):
    """R2Base with the round-3 forms: raw outputs with their counts (G1), anchored calibration (G2), tables with
    record sha256 columns (G4); and a directory outside --root."""

    def setUp(self):
        super().setUp()
        self._od = tempfile.TemporaryDirectory()
        self.outside = pathlib.Path(self._od.name)

    def tearDown(self):
        self._od.cleanup()
        super().tearDown()

    def run2(self, run, declares=(), hits=(), side="cyclesim", md5=MD5, verdict="PASS", mismatches=0, result=None,
             pred=True, source="lockstep", stim_path=None, test=None, seed="-", comment=None, compared=None,
             raw_rows=1000, raw_compared=None, raw_mismatches=None, model_only=0, counts=True, cycles=1000):
        extra = ["stimulus\t%s@md5:%s" % (stim_path or "s/%s.stim" % run, md5)]
        if pred:
            extra += list(self.pred_lines())
        text = cov_text(run, source=source, verdict=verdict, declares=declares, hits=hits, model=M40,
                        design="hw@" + R40, build=RTL_BUILD, extra=tuple(extra), mismatches=mismatches, test=test,
                        seed=seed, compared=compared, cycles=cycles)
        if comment is not None:
            text = text.replace("protoemu-coverage 1\n", "protoemu-coverage 1\n# %s\n" % comment, 1)
        cov = self.put(text, name=run + ".cov")
        if source == "lockstep":
            raw, line = F.lockstep_raw(run, md5, side, rows=raw_rows,
                                       compared=cycles if raw_compared is None and compared is None else (
                                           raw_compared if raw_compared is not None else compared),
                                       mismatches=mismatches if raw_mismatches is None else raw_mismatches,
                                       model_only=model_only, result=result, counts=counts)
        else:
            raw, line = F.model_only_raw(run, md5, rows=raw_rows, result=result)
        rawp = self.w("raw/%s.out" % run, raw)
        return {"id": run, "source": source, "cov": cov, "raw": rawp, "line": line, "md5": md5,
                "side": side if source == "lockstep" else "-"}

    def pair(self, run_a, run_b, side, md5a=MD5, md5b=MD5B, result="RUN038 RESULT HIT pair compared", suffix="",
             premises=None, inputs=None, rows=1000, cycles=1000):
        rid = "run038.%s.%s" % (run_a, run_b)
        stim = "s/a.stim@md5:%s+s/b.stim@md5:%s" % (md5a, md5b)
        text = cov_text(rid, declares=[("RUN-038", "none")], hits=[("RUN-038", "-", "cmp", 1, cycles - 1)], model=M40,
                        design="hw@" + R40, build=RTL_BUILD, extra=("stimulus\t" + stim,), test="run038-pair",
                        cycles=cycles)
        text = text.replace("protoemu-coverage 1\n", "protoemu-coverage 1\n# written by run038.exe; A %s B %s\n"
                            % (run_a, run_b), 1)
        cov = self.put(text, name=rid + ".cov")
        raw, line = F.pair_raw(run_a, run_b, md5a, md5b, rows=rows, result=result, premises=premises, inputs=inputs)
        rawp = self.w("raw/%s%s.out" % (rid, suffix), raw)
        return {"id": rid, "source": "lockstep", "cov": cov, "raw": rawp, "line": line, "md5": md5b, "side": side}

    def tables(self, rows, cases=None, reviewed=None, changes=None, drop_case=(), drop_review=()):
        decl = {}
        for row in rows:
            for line in pathlib.Path(row["cov"]).read_text().split("\n"):
                f = line.split("\t")
                if f[0] == "declare":
                    decl.setdefault(f[1], f[2])
        ids = sorted(decl)
        # corrected 2026-12-03 (W6-C3 round 4; README C.18-C.21, C.23 round 4 (review H1, H2, M3, M5; ruling W6-64 X1); measured docs/plans/w6-c3/raw/local/r4-old-on-new-20261203.txt: the old suites fail on the round-4 tool for the old fixture forms): the records in the round-4 forms (G.records); the case rows cite lines 2n+k+1; every row gets the
        # bin_sha256 column (F.add_shas)
        bsha = sha(self.tmp / "tools/coverage/pred/b99_t.ml")
        # corrected 2026-12-15 (W7-C2 round 5; README C.19 round 5, review-r2 R2-L6: lib_sha256 also covers the lockstep library's Pred helpers under --root; measured docs/plans/w7-c2/raw/local/r5-old-on-new-20261215.txt)
        lib = hashlib.sha256(("%s  pv.ml\n" % sha(self.tmp / "tools/coverage/pred/pv.ml") + G.helper_lines(str(self.tmp))
                              ).encode("ascii")).hexdigest()
        recp = self.w("rev/records.txt", "\n".join(G.records(ids, decl, bsha, lib)) + "\n")
        rs = sha(recp)
        n = len(ids)
        if cases is None:
            cases = ["%s\t%s\trev/records.txt:%d\t%s" % (i, decl[i], 2 * n + k + 1, rs) for k, i in enumerate(ids)
                     if i not in drop_case]
        if reviewed is None:
            reviewed = ["%s\tpred/b99_t.ml\t%s\t%s\tgeng\t2026-12-02\tAGREE\trev/records.txt:%d\t%s\trev/records.txt:%d\t%s"
                        % (i, bsha, lib, k + 1, rs, n + k + 1, rs) for k, i in enumerate(ids) if i not in drop_review]
        cases = [F.add_shas("cases", x, self.tmp) for x in cases]
        reviewed = [F.add_shas("reviewed", x, self.tmp) for x in reviewed]
        changes = [F.add_shas("changes", x, self.tmp) for x in (changes or [])]
        c = self.w("tools/coverage/cases.tsv", F.CASES_H + "\n" + "".join(x + "\n" for x in cases))
        rv = self.w("tools/coverage/reviewed.tsv", F.REVIEWED_H + "\n" + "".join(x + "\n" for x in reviewed))
        ch = self.w("tools/coverage/changes.tsv", F.CHANGES_H + "\n" + "".join(x + "\n" for x in changes))
        return {"cases": c, "reviewed": rv, "changes": ch, "bsha": bsha, "lib": lib, "rs": rs, "ids": ids}

    def calibrate(self, **kw):
        """An anchored calibration row (C.23 round 3) for the tool under test."""
        s = tool_sha()
        raw, t, r, rec = F.calib_texts(s, name=RAWNAME, **kw)
        rp = self.w("%s/raw/%s" % (PKG, RAWNAME), raw)
        self.w("%s/bm-runs.txt" % PKG, rec + "\n")
        # corrected 2026-12-03 (W6-C3 round 4; README C.18-C.21, C.23 round 4 (review H1, H2, M3, M5; ruling W6-64 X1); measured docs/plans/w6-c3/raw/local/r4-old-on-new-20261203.txt: the old suites fail on the round-4 tool for the old fixture forms): the staged column
        self.w("tools/coverage/calibration.tsv", "%s\n%s\t2026-12-02\t%s/raw/%s\t%s\t%s\t%d\t%d\n" % (
            F.CALIB_H, s, PKG, RAWNAME, sha(rp), G.STAGED, t, r))
        return t, r

    # helpers --------------------------------------------------------------------------------------------
    def good(self):
        """Two stimuli on both sides (S1 hit, S2 declared), a model-only run: an official valid set."""
        rows = self.both("a1", md5=MD5, declares=[(S1, "none"), (S2, "none")], hits=[(S1, "-", "cmp", 2, 5)])
        rows += self.both("b1", md5=MD5B, declares=[(S1, "none")], hits=[(S1, "-", "cmp", 1, 7)])
        rows.append(self.run2("mo1", source="model-only", md5=MD5C, declares=[("DIAG-021", "none")],
                              hits=[("DIAG-021", "-", "cmp", 1, 3)]))
        return rows

    def outside_file(self, name, text):
        p = self.outside / name
        p.write_text(text)
        return p

    def rel(self, p):
        return os.path.relpath(p, self.tmp)

    def assertInvalidAt(self, r, check, text):
        self.assertInvalid(r, check)
        self.assertTrue(any(f[1] == check and text in f[3] for f in r["invalid"]),
                        "no INVALID %s line saying %r: %r" % (check, text, r["invalid"][:6]))

    def manifest_text(self, rows, **kw):
        return pathlib.Path(self.manifest(rows, **kw)).read_text()

    def remanifest(self, text):
        return self.w("manifest.tsv", text)


# ------------------------------------------------------------------------------------------------ control
class T70Control(R3Base):
    def test_official_valid(self):
        """Control: the set in the round-3 forms is official and valid (calibration anchored, tables with record
        sha256, raw outputs with counts)."""
        rows = self.good()
        r = self.run_rows(rows, self.official(rows))
        self.assertValid(r)
        self.assertEqual(self.line(r, "OFFICIAL"), ["OFFICIAL", "yes"])
        # corrected 2026-12-03 (W6-C3 round 4; README C.18-C.21, C.23 round 4 (review H1, H2, M3, M5; ruling W6-64 X1); measured docs/plans/w6-c3/raw/local/r4-old-on-new-20261203.txt: the old suites fail on the round-4 tool for the old fixture forms): the RESULT line of r3forms.calib_texts is line 13
        self.assertEqual(self.line(r, "CALIBRATION"), ["CALIBRATION", "%s/raw/%s:%d" % (PKG, RAWNAME, 13), "match"])
        self.assertEqual(self.status(r, S1), "CLOSED")
        self.assertEqual(self.status(r, "DIAG-021"), "CLOSED")

    def test_model_only_result_with_counts(self):
        """Control (G1): a lockstep MODEL-ONLY run whose RESULT names the COUNTS line's compared and model-only rows."""
        res = "RESULT MODEL-ONLY from cycle 263 (row 266): core0: host error; 266 cycles compared, 37 model-only"
        rows = self.both("m1", declares=[(S1, "none")], hits=[(S1, "-", "cmp", 1, 1)], compared=266, model_only=37,
                         result=res)
        r = self.run_rows(rows, self.official(rows))
        self.assertValid(r)
        self.assertEqual(self.status(r, S1), "CLOSED")

    def test_failing_run_with_counts(self):
        """Control (G1): a FAIL run whose file and COUNTS line agree (2 mismatching cycles) is bound and failing."""
        rows = self.both("f1", declares=[(S1, "none")], hits=[(S1, "-", "cmp", 1, 1)], verdict="FAIL", mismatches=2)
        r = self.run_rows(rows, self.official(rows))
        self.assertValid(r)
        self.assertEqual(self.status(r, S1), "OPEN")

    def test_pair_rows(self):
        """Control (G1): RUN-038 pair rows with the five premises and the RUN038 COUNTS line."""
        ra = self.both("ra", md5=MD5, declares=[(S1, "none")])
        rb = self.both("rb", md5=MD5B, declares=[(S2, "none")])
        p1 = self.pair("ra", "rb", "cyclesim")
        p2 = self.pair("ra.vl", "rb.vl", "verilator")
        rows = ra + rb + [p1, p2]
        r = self.run_rows(rows, self.official(rows))
        self.assertValid(r)
        self.assertEqual(self.status(r, "RUN-038"), "CLOSED")


# ------------------------------------------------------------------------------------------------ D1
class T71Paths(R3Base):
    """D1 (ruling W6-55 (3)): no path field may leave --root (relative, no .. component, real path inside)."""

    def move_raw_out(self, rows, k, how):
        row = rows[k]
        data = pathlib.Path(row["raw"]).read_text()
        out = self.outside_file("x-%s.out" % row["id"], data)
        os.remove(row["raw"])
        if how == "dotdot":
            row["raw"] = pathlib.Path(os.path.join(str(self.tmp), os.path.relpath(out, self.tmp)))
        elif how == "symlink":
            os.symlink(out, row["raw"])
        return out

    def test_r17_raw_dotdot(self):
        """Role 丁's R17: a RAW path '../<dir>/x.out' (a regular file outside --root, its true sha256): VALIDITY OK and
        OFFICIAL yes on the tool of 42f61581; C.16 says 'RAW is not a regular file under --root' is INVALID."""
        rows = self.good()
        self.move_raw_out(rows, 0, "dotdot")
        m = self.official(rows)
        self.assertIn("\t../", m.read_text())
        self.assertInvalidAt(self.run_rows(rows, m), "manifest", "outside --root")

    def test_raw_absolute(self):
        rows = self.good()
        m = self.official(rows)
        out = self.move_raw_out(rows, 0, "keep")
        t = m.read_text().replace("\traw/a1.out\t", "\t%s\t" % out, 1)
        self.assertIn(str(out), t)
        self.assertInvalidAt(self.run_rows(rows, self.remanifest(t)), "manifest", "outside --root")

    def test_raw_symlink_out(self):
        rows = self.good()
        self.move_raw_out(rows, 0, "symlink")
        self.assertInvalidAt(self.run_rows(rows, self.official(rows)), "manifest", "outside --root")

    def test_cov_dotdot(self):
        rows = self.good()
        row = rows[1]
        out = self.outside_file("a1.vl.cov", pathlib.Path(row["cov"]).read_text())
        os.remove(row["cov"])
        row["cov"] = pathlib.Path(os.path.join(str(self.tmp), os.path.relpath(out, self.tmp)))
        m = self.official(rows)
        r = self.run_tool(*[x["cov"] for x in rows], manifest=m)
        self.assertInvalidAt(r, "manifest", "outside --root")

    def test_pin_dotdot(self):
        rows = self.good()
        tb = self.tables(rows)
        out = self.outside_file("cases.tsv", pathlib.Path(tb["cases"]).read_text())
        self.calibrate()
        m = self.manifest(rows, tables=tb, pins=[("cases", self.rel(out), sha(out)),
                                                ("reviewed", "tools/coverage/reviewed.tsv", sha(tb["reviewed"])),
                                                ("changes", "tools/coverage/changes.tsv", sha(tb["changes"]))])
        self.assertInvalid(self.run_rows(rows, m), "pin")

    def test_record_dotdot(self):
        """A case-table review record outside --root (a file with the id and AGREE)."""
        rows = self.good()
        tb = self.tables(rows)
        out = self.outside_file("rec.txt", "%s AGREE outside\n" % S1)
        lines = pathlib.Path(tb["cases"]).read_text().split("\n")
        k = next(n for n, l in enumerate(lines) if l.startswith(S1 + "\t"))
        f = lines[k].split("\t")
        f[3], f[4] = self.rel(out) + ":1", sha(out)  # corrected 2026-12-03 (W6-C3 round 4; README C.18-C.21, C.23 round 4 (review H1, H2, M3, M5; ruling W6-64 X1); measured docs/plans/w6-c3/raw/local/r4-old-on-new-20261203.txt: the old suites fail on the round-4 tool for the old fixture forms): review, review_sha256 are columns 4, 5
        lines[k] = "\t".join(f)
        tb["cases"] = self.w("tools/coverage/cases.tsv", "\n".join(lines))
        self.calibrate()
        self.assertInvalidAt(self.run_rows(rows, self.manifest(rows, tables=tb)), "cases", "outside --root")

    def test_receipt_dotdot(self):
        """A format-2 receipt file outside --root (C.4: a regular file under --root)."""
        rows = self.good()
        out = self.outside_file("proof.txt", "x\n" + "PROOF\tPASS\tLONG-008\tt4-lemma-l9\tunbounded\trtl=%s\n" % R40)
        rel = self.rel(out)
        rec = self.w("receipts2.tsv", H2 + "\n" + "\t".join(["LONG-008", "t4-lemma-l9", "k-induction", "unbounded",
                                                            "abc1234", "2026-12-02", rel, sha(out), "2", R40]) + "\n")
        r = self.run_tool(*[x["cov"] for x in rows], manifest=self.official(rows), receipts=rec)
        self.assertInvalidAt(r, "receipts", "outside --root")

    def test_manifest_file_outside_root(self):
        """Official mode: the manifest itself is one of the run set's records under --root."""
        rows = self.good()
        m = self.official(rows)
        out = self.outside_file("manifest.tsv", m.read_text())
        self.assertInvalidAt(self.run_rows(rows, out), "manifest", "outside --root")

    def test_receipt_list_outside_root(self):
        rows = self.good()
        m = self.official(rows)
        out = self.outside_file("receipts.tsv", "id\tproperty\tmethod\tbound\tcommit\tdate\treceipt\n")
        r = self.run_tool(*[x["cov"] for x in rows], manifest=m, receipts=out)
        self.assertInvalidAt(r, "receipts", "outside --root")

    def test_receipt_list_outside_root_not_official(self):
        """Control: without a manifest the receipt list may lie anywhere (a progress view)."""
        out = self.outside_file("receipts.tsv", "id\tproperty\tmethod\tbound\tcommit\tdate\treceipt\n")
        r = self.run_tool(self.put(cov_text("n1")), receipts=out)
        self.assertValid(r)


# ------------------------------------------------------------------------------------------------ D2
class T72FixedPins(R3Base):
    """D2 (ruling W6-55 (2)): a pin line's PATH is its table's fixed path."""

    def test_t07_cases_pinned_elsewhere(self):
        """Role 丁's T07: the run declares S1 list:A; the fixed table says none; the manifest pins a copy that says
        list:A at another path: CLOSED on the tool of 42f61581."""
        rows = self.both("c1", declares=[(S1, "list:A")], hits=[(S1, "A", "cmp", 1, 1)])
        tb = self.tables(rows)
        text = pathlib.Path(tb["cases"]).read_text()
        self.w("records/cases-pinned.tsv", text)
        tb["cases"] = self.w("tools/coverage/cases.tsv", text.replace("\t%s\tlist:A\t" % S1, "\t%s\tnone\t" % S1)
                             .replace("%s\tlist:A\t" % S1, "%s\tnone\t" % S1))
        self.assertIn("%s\tnone\t" % S1, tb["cases"].read_text())
        self.calibrate()
        other = self.tmp / "records/cases-pinned.tsv"
        m = self.manifest(rows, tables=tb, pins=[("cases", "records/cases-pinned.tsv", sha(other)),
                                                ("reviewed", "tools/coverage/reviewed.tsv", sha(tb["reviewed"])),
                                                ("changes", "tools/coverage/changes.tsv", sha(tb["changes"]))])
        self.assertInvalidAt(self.run_rows(rows, m), "pin", "fixed path")

    def test_reviewed_and_changes_elsewhere(self):
        rows = self.both("c2", declares=[(S1, "none")], hits=[(S1, "-", "cmp", 1, 1)])
        tb = self.tables(rows)
        for name in ("reviewed", "changes"):
            p = self.w("records/%s.tsv" % name, pathlib.Path(tb[name]).read_text())
            self.calibrate()
            pins = [(k, "tools/coverage/%s.tsv" % k, sha(tb[k])) for k in ("cases", "reviewed", "changes")]
            pins = [(k, "records/%s.tsv" % k, sha(p)) if k == name else (k, path, s) for k, path, s in pins]
            m = self.manifest(rows, tables=tb, pins=pins)
            self.assertInvalidAt(self.run_rows(rows, m), "pin", "fixed path")

    def test_pin_fixed_path_spelled_otherwise(self):
        """'./tools/coverage/cases.tsv' names the same file, but is not the fixed path as written."""
        rows = self.both("c3", declares=[(S1, "none")], hits=[(S1, "-", "cmp", 1, 1)])
        tb = self.tables(rows)
        self.calibrate()
        pins = [("cases", "./tools/coverage/cases.tsv", sha(tb["cases"]))] + [
            (k, "tools/coverage/%s.tsv" % k, sha(tb[k])) for k in ("reviewed", "changes")]
        self.assertInvalidAt(self.run_rows(rows, self.manifest(rows, tables=tb, pins=pins)), "pin", "fixed path")

    def test_pin_hifdiff_other_path(self):
        rows = self.both("c4", declares=[(S1, "none")], hits=[(S1, "-", "cmp", 1, 1)])
        tb = self.tables(rows)
        h = self.w("lists/hif.tsv", "id\tcase\tstimulus\traw\tsame_line\tcover_line\thw\tref\traw_sha256\tcheck\n")
        self.calibrate()
        pins = [(k, "tools/coverage/%s.tsv" % k, sha(tb[k])) for k in ("cases", "reviewed", "changes")]
        pins.append(("hifdiff", "lists/hif.tsv", sha(h)))
        self.assertInvalidAt(self.run_rows(rows, self.manifest(rows, tables=tb, pins=pins)), "pin", "fixed path")


# ------------------------------------------------------------------------------------------------ G1
class T73RawCounts(R3Base):
    """G1 (ruling W6-55 (3)): the file's cycles, compared and mismatches are the raw output's; the raw output is
    consistent with itself."""

    def test_r02_raw_and_file_forged_pass(self):
        """Role 丁's R02: a failing run's file (verdict PASS, mismatches 0) and raw RESULT line edited to PASS on both
        sides, the raw COUNTS line still saying mismatch_cycles=2: OFFICIAL yes on the tool of 42f61581."""
        rows = self.both("r2", declares=[(S1, "none")], hits=[(S1, "-", "cmp", 1, 1)], raw_mismatches=2,
                         result="RESULT 0 mismatches (1000 cycles, 100 fields per cycle, 10 DOUT compares)")
        self.assertIn("mismatch_cycles=2", pathlib.Path(rows[0]["raw"]).read_text())
        self.assertInvalidAt(self.run_rows(rows, self.official(rows)), "manifest", "mismatch_cycles")

    def test_file_compared_differs(self):
        rows = self.both("r3", declares=[(S1, "none")], compared=999, raw_compared=1000)
        self.assertInvalidAt(self.run_rows(rows, self.official(rows)), "manifest", "compared_cycles")

    def test_file_cycles_differs_from_rows(self):
        rows = self.both("r4", declares=[(S1, "none")], raw_rows=1001)
        self.assertInvalidAt(self.run_rows(rows, self.official(rows)), "manifest", "rows=")

    def test_no_counts_line(self):
        rows = self.both("r5", declares=[(S1, "none")], counts=False)
        self.assertInvalidAt(self.run_rows(rows, self.official(rows)), "manifest", "COUNTS")

    def test_two_counts_lines(self):
        res = F.counts_line(1000) + "\nRESULT 0 mismatches (1000 cycles, 100 fields per cycle, 10 DOUT compares)"
        rows = self.both("r6", declares=[(S1, "none")], result=res)
        for r in rows:
            r["line"] += 1
        self.assertInvalidAt(self.run_rows(rows, self.official(rows)), "manifest", "COUNTS")

    def test_pass_result_with_mismatch_block(self):
        """A '0 mismatches' raw output that still holds a FIRST-MISMATCH block (COUNTS edited to 0 as well)."""
        rows = self.both("r7", declares=[(S1, "none")], hits=[(S1, "-", "cmp", 1, 1)])
        for r in rows:
            t = pathlib.Path(r["raw"]).read_text().split("\n")
            t[1:1] = ["FIRST-MISMATCH row=5 cycle=2 items=1", "  MISMATCH row=5 cycle=2 item=x model=0 rtl=1 rtl-source=x"]
            pathlib.Path(r["raw"]).write_text("\n".join(t))
            r["line"] += 2
        self.assertInvalidAt(self.run_rows(rows, self.official(rows)), "manifest", "MISMATCH")

    def test_pass_result_counts_differ(self):
        """'RESULT 0 mismatches (900 cycles' while COUNTS says compared_cycles=1000."""
        rows = self.both("r8", declares=[(S1, "none")],
                         result="RESULT 0 mismatches (900 cycles, 100 fields per cycle, 10 DOUT compares)")
        self.assertInvalidAt(self.run_rows(rows, self.official(rows)), "manifest", "compared_cycles")

    def test_model_only_result_counts_differ(self):
        res = "RESULT MODEL-ONLY from cycle 263 (row 266): core0: host error; 266 cycles compared, 37 model-only"
        rows = self.both("r9", declares=[(S1, "none")], compared=266, model_only=0, result=res)
        self.assertInvalidAt(self.run_rows(rows, self.official(rows)), "manifest", "model_only_cycles")

    def test_mismatch_result_with_zero_counts(self):
        rows = self.both("r10", declares=[(S1, "none")], verdict="FAIL", mismatches=0,
                         result="RESULT MISMATCH (first at row 5, cycle 2; 2 mismatching cycles of 1000 compared)")
        self.assertInvalidAt(self.run_rows(rows, self.official(rows)), "manifest", "mismatch_cycles")

    def test_model_only_rows_differ(self):
        rows = [self.run2("mo2", source="model-only", md5=MD5C, declares=[("DIAG-021", "none")], raw_rows=999,
                          result="RESULT PASS (999 rows)")]
        self.assertInvalidAt(self.run_rows(rows, self.official(rows)), "manifest", "rows=")
        rows = [self.run2("mo3", source="model-only", md5=MD5B, declares=[("DIAG-021", "none")],
                          result="RESULT PASS (998 rows)")]
        self.assertInvalidAt(self.run_rows(rows, self.official(rows)), "manifest", "rows")

    def pair_set(self, **kw):
        ra = self.both("ra", md5=MD5, declares=[(S1, "none")])
        rb = self.both("rb", md5=MD5B, declares=[(S2, "none")])
        p1 = self.pair("ra", "rb", "cyclesim", **kw)
        p2 = self.pair("ra.vl", "rb.vl", "verilator", suffix="", **kw)
        return ra + rb + [p1, p2]

    def test_pair_counts_rows_differ(self):
        rows = self.pair_set(rows=999)
        self.assertInvalidAt(self.run_rows(rows, self.official(rows)), "manifest", "RUN038 COUNTS")

    def test_pair_premise_no(self):
        prem = [(p, "NO" if p == "v-differ" else "OK") for p in F.PREMISES]
        rows = self.pair_set(premises=prem)
        self.assertInvalidAt(self.run_rows(rows, self.official(rows)), "manifest", "PREMISE")

    def test_pair_premise_missing(self):
        rows = self.pair_set(premises=[("passing", "OK")])
        self.assertInvalidAt(self.run_rows(rows, self.official(rows)), "manifest", "PREMISE")

    def test_pair_input_differs_from_its_run(self):
        """INPUT A says compared=1000 verdict=PASS; its run's file says compared 999 (and the raw agrees with it)."""
        ra = [self.run2("ra", md5=MD5, declares=[(S1, "none")], compared=999),
              self.run2("ra.vl", md5=MD5, side="verilator", declares=[(S1, "none")], compared=999,
                        comment="written by test; rtl side verilator")]
        rb = self.both("rb", md5=MD5B, declares=[(S2, "none")])
        rows = ra + rb + [self.pair("ra", "rb", "cyclesim"), self.pair("ra.vl", "rb.vl", "verilator")]
        self.assertInvalidAt(self.run_rows(rows, self.official(rows)), "manifest", "INPUT A")


# ------------------------------------------------------------------------------------------------ G2, item 7
class T74Calibration(R3Base):
    """G2 (ruling W6-55 (3)): a calibration row counts only if it names a build-machine raw output under docs/plans/
    with its sha256, a bm-runs.txt line, and the R6 lines it quotes. Item 7: rows of another tool sha256."""

    def calib_row(self, s, raw, rsha, t, r):
        # corrected 2026-12-03 (W6-C3 round 4; README C.18-C.21, C.23 round 4 (review H1, H2, M3, M5; ruling W6-64 X1); measured docs/plans/w6-c3/raw/local/r4-old-on-new-20261203.txt: the old suites fail on the round-4 tool for the old fixture forms): the staged column
        self.w("tools/coverage/calibration.tsv", "%s\n%s\t2026-12-02\t%s\t%s\t%s\t%s\t%s\n" % (
            F.CALIB_H, s, raw, rsha, G.STAGED, t, r))

    def report(self):
        return self.run_tool(self.put(cov_text("k%d" % self.n)))

    def test_control_match(self):
        t, r = self.calibrate()
        out = self.report()
        self.assertValid(out)
        self.assertEqual(self.line(out, "CALIBRATION"), ["CALIBRATION", "%s/raw/%s:%d" % (PKG, RAWNAME, r), "match"])

    def test_c08_self_written_receipt_old_row(self):
        """Role 丁's C08: a two-line file under --root and a four-column row: CALIBRATION match on 42f61581."""
        s = tool_sha()
        self.w("r6/receipt.txt", "R6 TOOL sha256=%s\nR6 RESULT PASS\n" % s)
        self.w("tools/coverage/calibration.tsv", "tool_sha256\tdate\treceipt\tline\n%s\t2026-12-02\tr6/receipt.txt\t2\n" % s)
        self.assertInvalid(self.report(), "calibration")

    def test_two_line_receipt_in_new_row(self):
        s = tool_sha()
        p = self.w("r6/receipt.txt", "R6 TOOL sha256=%s\nR6 RESULT PASS\n" % s)
        self.calib_row(s, "r6/receipt.txt", sha(p), 1, 2)
        self.assertInvalidAt(self.report(), "calibration", "docs/plans/")

    def test_two_line_receipt_under_docs_plans(self):
        """Under docs/plans/<P>/raw/ but without the bm-run line and the bm-runs.txt record."""
        s = tool_sha()
        p = self.w("%s/raw/%s" % (PKG, RAWNAME), "R6 TOOL sha256=%s\nR6 RESULT PASS\n" % s)
        self.calib_row(s, "%s/raw/%s" % (PKG, RAWNAME), sha(p), 1, 2)
        self.assertInvalidAt(self.report(), "calibration", "bm-run")

    def test_not_in_bm_runs(self):
        self.calibrate()
        self.w("%s/bm-runs.txt" % PKG, "2026-12-02T00:00:00Z  other  rc=0  raw/other.txt\n")
        self.assertInvalidAt(self.report(), "calibration", "bm-runs.txt")

    def test_bm_runs_rc_not_zero(self):
        self.calibrate(bm_rc=1)
        self.assertInvalidAt(self.report(), "calibration", "bm-runs.txt")

    def test_raw_bm_line_missing_or_failed_or_early(self):
        for kw in ({"bm_line": False}, {"rc": 1}, {"bm_before": True}):
            self.calibrate(**kw)
            self.assertInvalidAt(self.report(), "calibration", "bm-run: container rc=")

    def test_raw_sha_differs(self):
        self.calibrate()
        with open(self.tmp / PKG / "raw" / RAWNAME, "a") as f:
            f.write("appended\n")
        self.assertInvalidAt(self.report(), "calibration", "sha256")

    def test_quoted_lines_wrong(self):
        s = tool_sha()
        t, r = self.calibrate()
        p = self.tmp / PKG / "raw" / RAWNAME
        for tl, rl in ((t + 1, r), (t, r - 1), (r, t)):
            self.calib_row(s, "%s/raw/%s" % (PKG, RAWNAME), sha(p), tl, rl)
            self.assertInvalidAt(self.report(), "calibration", "R6")

    def test_second_r6_result_line(self):
        self.calibrate(extra_r6=("R6| R6 RESULT FAIL",))
        self.assertInvalidAt(self.report(), "calibration", "R6 RESULT")

    def test_raw_outside_root(self):
        t, r = self.calibrate()
        p = self.tmp / PKG / "raw" / RAWNAME
        out = self.outside_file(RAWNAME, p.read_text())
        os.remove(p)
        os.symlink(out, p)
        self.assertInvalidAt(self.report(), "calibration", "outside --root")
        os.remove(p)
        shutil.copyfile(out, p)
        self.calib_row(tool_sha(), "%s/raw/../raw/%s" % (PKG, RAWNAME), sha(p), t, r)
        self.assertInvalidAt(self.report(), "calibration", "outside --root")

    def test_other_tool_row_ignored(self):
        """Item 7: a well-formed row of another tool sha256 whose raw output does not exist: not opened, CALIBRATION
        none, the report valid (C.23 round 3: such rows are checked for the form of their fields only)."""
        self.calib_row("a" * 64, "%s/raw/none.txt" % PKG, "b" * 64, 3, 9)
        out = self.report()
        self.assertValid(out)
        self.assertEqual(self.line(out, "CALIBRATION"), ["CALIBRATION", "none"])

    def test_other_tool_row_malformed(self):
        for row in (("a" * 64, "../x/raw/r.txt", "b" * 64, "3", "9"), ("a" * 64, "%s/raw/r.txt" % PKG, "xyz", "3", "9"),
                    ("a" * 64, "%s/raw/r.txt" % PKG, "b" * 64, "9", "3"), ("a" * 64, "elsewhere/r.txt", "b" * 64, "3", "9")):
            self.calib_row(*row)
            self.assertInvalid(self.report(), "calibration")


# ------------------------------------------------------------------------------------------------ G4
class T75RecordSha(R3Base):
    """G4 (ruling W6-55 (3)): each record file a table row cites is pinned by its sha256 in the row."""

    def setup_set(self):
        rows = self.both("g1", declares=[(S1, "none")], hits=[(S1, "-", "cmp", 1, 1)])
        tb = self.tables(rows)
        self.calibrate()
        return rows, tb

    def test_record_file_changed(self):
        """A record file changed after the tables were written (a line appended; the cited line still names the id
        and AGREE): cases, reviewed (record and plant) are INVALID."""
        rows, tb = self.setup_set()
        m = self.manifest(rows, tables=tb)
        with open(self.tmp / "rev/records.txt", "a") as f:
            f.write("%s AGREE (added later)\n" % S3)
        r = self.run_rows(rows, m)
        self.assertInvalidAt(r, "cases", "sha256")
        self.assertInvalidAt(r, "reviewed", "sha256")

    def test_row_sha_wrong(self):
        rows, tb = self.setup_set()
        text = pathlib.Path(tb["cases"]).read_text().replace(tb["rs"], "0" * 64)
        tb["cases"] = self.w("tools/coverage/cases.tsv", text)
        self.assertInvalidAt(self.run_rows(rows, self.manifest(rows, tables=tb)), "cases", "sha256")

    def test_old_form_tables_refused(self):
        """Tables without the sha256 columns (the round-2 header) are INVALID."""
        rows, tb = self.setup_set()
        self.w("tools/coverage/cases.tsv", "id\tcases\treview\n%s\tnone\trev/records.txt:1\n" % S1)
        tb["cases"] = self.tmp / "tools/coverage/cases.tsv"
        self.assertInvalid(self.run_rows(rows, self.manifest(rows, tables=tb)), "cases")

    def test_change_row_record_sha(self):
        """A change row whose red, green and review records are cited with sha256; a wrong red sha256 is INVALID."""
        rows, tb = self.setup_set()
        # corrected 2026-12-03 (W6-C3 round 4; README C.18-C.21, C.23 round 4 (review H1, H2, M3, M5; ruling W6-64 X1); measured docs/plans/w6-c3/raw/local/r4-old-on-new-20261203.txt: the old suites fail on the round-4 tool for the old fixture forms): the change review record is the REVIEW line of the new version and the bin's text
        p = self.w("rev/change.txt", "%s WRONG old\n%s OK new\n%s\n" % (
            S1, S1, G.review_line(S1, "AGREE", tb["bsha"], tb["lib"], G.bins_line_sha(G.BINS, S1))))
        good = "\t".join([S1, tb["bsha"], tb["bsha"], "expectation corrected", "rev/change.txt:1", sha(p),
                          "rev/change.txt:2", sha(p), "rev/change.txt:3", sha(p)])
        tb = self.tables(rows, changes=[good])
        r = self.run_rows(rows, self.manifest(rows, tables=tb))
        self.assertValid(r)
        bad = good.replace("rev/change.txt:1\t" + sha(p), "rev/change.txt:1\t" + "1" * 64)
        tb = self.tables(rows, changes=[bad])
        self.assertInvalidAt(self.run_rows(rows, self.manifest(rows, tables=tb)), "changes", "sha256")


if __name__ == "__main__":
    unittest.main()
