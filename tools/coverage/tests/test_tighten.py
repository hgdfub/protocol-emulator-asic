"""Tests of the W6-C3 tightening of tools/coverage/closure_report.py (tools/coverage/README.md C.14-C.23 and the
dated 2026-12-02 notes; docs/plans/w6-c3/README.md). Written 2026-12-02 by W6-C3 role 乙 before the tool change.

Each high finding of the review docs/plans/w5-contract-review/review.md (52d54281) has a test built from the
review's own example of a failure judged a pass (its section 2 (1) items 1-11, named in each docstring). The inputs
are written by this file into a temporary --root that also holds copies of the pinned tables of the repository
(model/bins-reclass.tsv, tools/coverage/props.tsv, tools/coverage/held.tsv). Run (C.12):
  PYTHONDONTWRITEBYTECODE=1 tools/hostguard/hostguard.sh python3 -m unittest -v tools/coverage/tests/test_tighten.py
"""
import hashlib
import os
import pathlib
import shutil
import subprocess
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from test_closure_report import (BINS, ERROR_DIAG, HOW, KIND, ORDER, PINNED, ROOT, TOOL, Base, cov_text, ids_of,  # noqa: E402
                                 parse)
import r3forms as F  # noqa: E402
import r4forms as G  # noqa: E402  (W6-C3 round 4)

RECLASS = ("T-011", "LONG-010", "LAT-022")
M40 = "1" * 40
R40 = "2" * 40
R40B = "3" * 40
MD5 = "0123456789abcdef0123456789abcdef"
RTL_BUILD = (("FIFO_DEPTH", "8"), ("PKT_HW", "7"), ("LATCH_PRESENT", "1"), ("SHD_PRESENT", "1"), ("INIT_RTL", "1"),
             ("FOLLOW_RTL", "0"), ("REC_DEPTH_LOG2", "9"))
FULL_JUDGES = (("hostif-ref", "PASS"), ("t7-decode", "PASS"), ("replay", "PASS"))
SIM = [i for i in ids_of("SIM") if i not in RECLASS]
SIM_PLAIN = [i for i in SIM if not HOW[i].startswith("Sweep:")]
S1, S2, S3 = SIM_PLAIN[0], SIM_PLAIN[1], SIM_PLAIN[2]
VAR = ids_of("VARIANT")[0]
HIF = [i for i in ids_of("SIM-OUT") if i.startswith("HIF-")]
CAL_NAME = "r6job-20261202000000.txt"  # added 2026-12-02 (W6-C3 round 3; README C.16, C.18-C.20, C.23 round 3; measured docs/plans/w6-c3/raw/local/r3-old-on-new-20261202.txt: 21 tests fail on the round-3 tool only for the old fixture forms)
CAL_RAW = "docs/plans/r6pkg/raw/" + CAL_NAME
CAL_CELL = CAL_RAW + ":13"  # corrected 2026-12-03 (W6-C3 round 4; README C.18-C.21, C.23 round 4 (review H1, H2, M3, M5; ruling W6-64 X1); measured docs/plans/w6-c3/raw/local/r4-old-on-new-20261203.txt: the old suites fail on the round-4 tool for the old fixture forms): the RESULT line of r3forms.calib_texts is line 13
H2 = "id\tproperty\tmethod\tbound\tcommit\tdate\treceipt\tsha256\tresult_line\trtl"
PROPS = [l.split("\t") for l in (ROOT / "tools/coverage/props.tsv").read_text().split("\n")[1:] if l]


def sha(p):
    return hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()


def tsha(text):
    return hashlib.sha256(text.encode("ascii")).hexdigest()


def tool_sha():
    return sha(TOOL)


class TBase(Base):
    """Base with a --root that holds the pinned tables, and the options --manifest and --hifdiff."""

    def setUp(self):
        super().setUp()
        # corrected 2026-12-03 (W6-C3 round 4; README C.27 and C.21/C.23 round 4: every report reads tools/coverage/variants.tsv, and an anchor reads env/versions.env; measured docs/plans/w6-c3/raw/local/r4-old-on-new-20261203.txt: 99 INVALID variants lines 'cannot be read')
        for rel in PINNED:
            d = self.tmp / rel
            d.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / rel, d)
        # corrected 2026-12-02 (W6-C3 round 2; README C.16 round 2: an official file names the predicate files under
        # --root in its pred lines; measured docs/plans/w6-c3/raw/local/r2-old-on-new-20261202.txt): the predicate
        # files are written before any run, so that orun can name them; b99_t.ml names every bin id (tables() used to
        # write it after the runs, with the declared ids only)
        self.w("tools/coverage/pred/pv.ml", "let helper = 1\n")
        self.w("tools/coverage/pred/b99_t.ml", "let ids = [ %s ]\n" % "; ".join('"%s"' % i for i in ORDER))
        # corrected 2026-12-15 (W7-C2 round 6; README C.19 round 6, review-r5 Q3: a reviewed row hashed with a Pred helper
        # line `missing` is INVALID; measured docs/plans/w7-c2/raw/local/r6-fixtures-on-r5-20261215.txt, green on the
        # round-5 tool): the --root holds the lockstep library's Pred helper files, as a staged tree does (stub text; the
        # library hash reads them through r4forms.helper_lines, so no expected verdict changes)
        self.w("tools/lockstep/src/pred.ml", "(* test fixture: the Pred helpers of the lockstep library *)\n")
        self.w("tools/lockstep/src/pred.mli", "(* test fixture: the Pred helpers' interface *)\n")
        self.twins = []

    def w(self, rel, text):
        p = self.tmp / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "w", encoding="ascii", newline="") as f:
            f.write(text)
        return p

    def run_tool(self, *runs, manifest=None, hifdiff=None, receipts=None, extra=()):
        cmd = [sys.executable, str(TOOL), "--root", str(self.tmp), "--bins", str(BINS)]
        if receipts is not None:
            cmd += ["--receipts", str(receipts)]
        if manifest is not None:
            cmd += ["--manifest", str(manifest)]
        if hifdiff is not None:
            cmd += ["--hifdiff", str(hifdiff)]
        # corrected 2026-12-02 (round 2): with a manifest, the other side's twins that manifest() added are in the set
        twins = [t for t in self.twins if manifest is not None]
        cmd += list(extra) + [str(r) for r in runs] + [str(t) for t in twins]
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=300,
                           env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        rec = parse(p.stdout)
        rec["rc"], rec["out"], rec["err"] = p.returncode, p.stdout, p.stderr
        return rec

    def pred_lines(self):
        """README C.3 round 2: the pred lines of the predicate files now under --root."""
        d = self.tmp / "tools/coverage/pred"
        return tuple("pred\tpred/%s=%s" % (n, sha(d / n)) for n in sorted(os.listdir(d))
                     if (n.endswith(".ml") or n.endswith(".mli")) and (d / n).is_file())

    def checks(self, r):
        return [f[1] for f in r["invalid"]]

    def line(self, r, typ):
        ls = [l.split("\t") for l in r["lines"] if l.startswith(typ + "\t")]
        self.assertEqual(len(ls), 1, "%s lines: %r\n%s" % (typ, ls, r["out"][-2000:] + r["err"][-2000:]))
        return ls[0]

    def calibrate(self):
        """corrected 2026-12-02 (W6-C3 round 3; README C.16, C.18-C.20, C.23 round 3; measured docs/plans/w6-c3/raw/local/r3-old-on-new-20261202.txt: 21 tests fail on the round-3 tool only for the old fixture forms): the row is anchored to the raw output of a build-machine R6 run (C.23 round 3), written as
        docs/plans/w6-c3/bmrun2.sh keeps it, with its bm-runs.txt line; returns (tool_line, result_line)."""
        s = tool_sha()
        raw, t, r, rec = F.calib_texts(s, name=CAL_NAME)
        rp = self.w(CAL_RAW, raw)
        self.w("docs/plans/r6pkg/bm-runs.txt", rec + "\n")
        # corrected 2026-12-03 (W6-C3 round 4; README C.18-C.21, C.23 round 4 (review H1, H2, M3, M5; ruling W6-64 X1); measured docs/plans/w6-c3/raw/local/r4-old-on-new-20261203.txt: the old suites fail on the round-4 tool for the old fixture forms): the staged column
        self.w("tools/coverage/calibration.tsv", "%s\n%s\t2026-12-02\t%s\t%s\t%s\t%d\t%d\n" % (
            F.CALIB_H, s, CAL_RAW, sha(rp), G.STAGED, t, r))
        return t, r

    def rec2(self, rows, files):
        """A format-2 receipt list (C.21). rows: (id, property, bound, receipt, result_line, rtl); files: {receipt: text}.
        corrected 2026-12-03 (W6-C3 round 4; README C.18-C.21, C.23 round 4 (review H1, H2, M3, M5; ruling W6-64 X1); measured docs/plans/w6-c3/raw/local/r4-old-on-new-20261203.txt: the old suites fail on the round-4 tool for the old fixture forms): each receipt is the raw output of a build-machine run (C.21 round 4): written at G.raw_of(receipt) as
        G.wrap_receipt makes it (result_line moves down by the lines added before), with its bm-runs.txt line; the
        commit column is that run's staged commit G.STAGED."""
        added = {}
        for p, text in files.items():
            wrapped, added[p] = G.wrap_receipt(text, p)
            self.w(G.raw_of(p), wrapped)
        self.w(G.PROOF_PKG + "/bm-runs.txt", "".join(G.bm_record(G.raw_of(p).rsplit("/", 1)[1], what="proof") + "\n"
                                                    for p in files))
        out = [H2]
        for i, prop, bound, rp, rl, rtl in rows:
            q = G.raw_of(rp)
            out.append("\t".join([i, prop, "k-induction", bound, G.STAGED, "2026-12-02", q, sha(self.tmp / q),
                                  str(rl + added.get(rp, 0)), rtl]))
        return self.w("receipts2.tsv", "\n".join(out) + "\n")

    @staticmethod
    def passline(i, prop, bound="unbounded", rtl=R40):
        return "PROOF\tPASS\t%s\t%s\t%s\trtl=%s" % (i, prop, bound, rtl)

    # official run sets -----------------------------------------------------------------------------------
    def orun(self, run, declares=(), hits=(), source="lockstep", verdict="PASS", result=None, md5=None, raw_md5=None,
             side="cyclesim", raw_side=None, model=M40, design=None, build=RTL_BUILD, stimulus=True, judges=FULL_JUDGES,
             mismatches=0):
        """One run of an official set: its coverage file and raw output; returns its manifest row (dict).
        Corrected 2026-12-02 (W6-C3 round 2; README C.16 round 2, measured docs/plans/w6-c3/raw/local/
        r2-old-on-new-20261202.txt): each run has its own stimulus (md5 of the run id unless given; one stimulus twice
        on one side is INVALID) and the file has the pred lines of the predicate files under --root."""
        md5 = md5 or hashlib.md5(run.encode("ascii")).hexdigest()
        # corrected 2026-12-02 (W6-C3 round 3; README C.16, C.18-C.20, C.23 round 3; measured docs/plans/w6-c3/raw/local/r3-old-on-new-20261202.txt: 21 tests fail on the round-3 tool only for the old fixture forms): the raw output's H.7 COUNTS line
        # agrees with its RESULT line and the file (compared, mismatches; C.16 round 3)
        res0 = result or ("RESULT 0 mismatches (1000 cycles, 100 fields per cycle, 10 DOUT compares)"
                          if source == "lockstep" else "RESULT PASS (1000 rows)")
        n_cmp, n_mo, n_mis = F.counts_of(res0, mismatches)
        extra = ()
        if stimulus is True:
            extra = ("stimulus\ts/%s.stim@md5:%s" % (run, md5),)
        elif stimulus:
            extra = ("stimulus\t" + stimulus,)
        if source in ("lockstep", "model-only"):
            extra = extra + self.pred_lines()
        cov = self.put(cov_text(run, source=source, verdict=verdict, declares=declares, hits=hits, model=model,
                                design=design or "hw@" + R40, build=build, extra=extra, judges=judges,
                                mismatches=mismatches, compared=n_cmp if source == "lockstep" else None),
                       name=run + ".cov")
        if source == "lockstep":
            # corrected 2026-12-15 (W7-C2 round 5; README C.16 round 5, review-r2 R2-M2: a raw header's build words equal the file's build lines): the header names the file's build in lockstep.exe's and diagrun.exe's forms
            head = "LOCKSTEP run=%s stim=s/%s.stim md5=%s rtl=%s seed=- build=%s rows=1000 faults=none" % (
                run, run, raw_md5 or md5, raw_side or side, " ".join("%s=%s" % (n.lower(), v) for n, v in build))
            res = result or "RESULT 0 mismatches (1000 cycles, 100 fields per cycle, 10 DOUT compares)"
            raw = "%s\n%s\n%s\n" % (head, F.counts_line(n_cmp, n_mis, n_mo), res)
        else:
            head = "MODEL-ONLY-RUN run=%s stim=s/%s.stim md5=%s build=%s rows=1000" % (
                run, run, raw_md5 or md5, ",".join("%s=%s" % (n.lower(), v) for n, v in build))
            res = result or "RESULT PASS (1000 rows)"
            raw = "%s\n%s\n" % (head, res)
        rawp = self.w("raw/%s.out" % run, raw)
        return {"id": run, "source": source, "cov": cov, "raw": rawp, "line": raw.split("\n").index(res.split("\n")[0]) + 1,
                "md5": md5, "side": side if source == "lockstep" else "-"}

    def tables(self, rows, cases=None, reviewed=None, changes=None, drop_case=(), drop_review=()):
        """cases.tsv, reviewed.tsv, changes.tsv for the bins the rows' files declare (good by default)."""
        decl = {}
        for row in rows:
            for line in pathlib.Path(row["cov"]).read_text().split("\n"):
                f = line.split("\t")
                if f[0] == "declare":
                    decl.setdefault(f[1], f[2])
        ids = sorted(decl)
        # corrected 2026-12-02 (round 2): the predicate files are setUp's, written before the runs
        # corrected 2026-12-03 (W6-C3 round 4; README C.18-C.21, C.23 round 4 (review H1, H2, M3, M5; ruling W6-64 X1); measured docs/plans/w6-c3/raw/local/r4-old-on-new-20261203.txt: the old suites fail on the round-4 tool for the old fixture forms): the records in the round-4 forms (G.records: REVIEW lines 1..n, PLANT lines n+1..2n, case-list table
        # rows 2n+1..3n); the case rows cite lines 2n+k+1
        bsha = sha(self.tmp / "tools/coverage/pred/b99_t.ml")
        # corrected 2026-12-15 (W7-C2 round 5; README C.19 round 5, review-r2 R2-L6: lib_sha256 also covers the lockstep library's Pred helpers under --root; measured docs/plans/w7-c2/raw/local/r5-old-on-new-20261215.txt)
        lib = tsha("%s  pv.ml\n" % sha(self.tmp / "tools/coverage/pred/pv.ml") + G.helper_lines(str(self.tmp)))
        self.w("rev/records.txt", "\n".join(G.records(ids, decl, bsha, lib)) + "\n")
        n = len(ids)
        if cases is None:
            cases = ["%s\t%s\trev/records.txt:%d" % (i, decl[i], 2 * n + k + 1) for k, i in enumerate(ids)
                     if i not in drop_case]
        if reviewed is None:
            reviewed = ["%s\tpred/b99_t.ml\t%s\t%s\tgeng\t2026-12-02\tAGREE\trev/records.txt:%d\trev/records.txt:%d"
                        % (i, bsha, lib, k + 1, n + k + 1) for k, i in enumerate(ids) if i not in drop_review]
        changes = changes or []
        # corrected 2026-12-02 (W6-C3 round 3; README C.16, C.18-C.20, C.23 round 3; measured docs/plans/w6-c3/raw/local/r3-old-on-new-20261202.txt: 21 tests fail on the round-3 tool only for the old fixture forms): the round-3 headers; rows
        # given in the round-2 form get the sha256 of their record files (C.18-C.20 round 3)
        cases = [F.add_shas("cases", x, self.tmp) for x in cases]
        reviewed = [F.add_shas("reviewed", x, self.tmp) for x in reviewed]
        changes = [F.add_shas("changes", x, self.tmp) for x in changes]
        c = self.w("tools/coverage/cases.tsv", F.CASES_H + "\n" + "".join(x + "\n" for x in cases))
        rv = self.w("tools/coverage/reviewed.tsv", F.REVIEWED_H + "\n" + "".join(x + "\n" for x in reviewed))
        ch = self.w("tools/coverage/changes.tsv", F.CHANGES_H + "\n" + "".join(x + "\n" for x in changes))
        return {"cases": c, "reviewed": rv, "changes": ch, "bsha": bsha, "lib": lib}

    def manifest(self, rows, model=M40, rtl=R40, sides="cyclesim,verilator", build=RTL_BUILD, pins=None,
                 extra_head=(), tables=None, raw_rows=None):
        if tables is None:
            tables = self.tables(rows)
        lines = ["protoemu-coverage-manifest 1", "model\t" + model, "rtl\t" + rtl, "sides\t" + sides]
        lines += ["build\t%s\t%s" % b for b in build]
        if pins is None:
            pins = [(k, "tools/coverage/%s.tsv" % k, sha(tables[k])) for k in ("cases", "reviewed", "changes")]
        lines += ["pin\t%s\t%s\t%s" % p for p in pins]
        lines += list(extra_head)
        rows = list(rows) + self.twin_rows(rows)
        for row in rows:
            lines.append("\t".join(["run", row["id"], row["source"], os.path.relpath(row["cov"], self.tmp), sha(row["cov"]),
                                    os.path.relpath(row["raw"], self.tmp), sha(row["raw"]), str(row["line"]), row["md5"],
                                    row["side"]]))
        lines += list(raw_rows or [])
        return self.w("manifest.tsv", "\n".join(lines) + "\n")

    def twin_rows(self, rows):
        """Corrected 2026-12-02 (W6-C3 round 2; README C.16 round 2: every lockstep stimulus has one run on each side,
        cyclesim and verilator; measured docs/plans/w6-c3/raw/local/r2-old-on-new-20261202.txt): for each lockstep
        row whose stimulus has no row on the other side, the same run on the other side (run id + '.vl' or '.cs',
        the writer's comment naming the side, the raw output's rtl= the other side), in twins/ and in self.twins;
        the row gets key 'twin' (the twin's coverage file)."""
        other = {"cyclesim": "verilator", "verilator": "cyclesim"}
        have = {(r["md5"], r["side"]) for r in rows}
        self.twins = []
        out = []
        for row in rows:
            if row["source"] != "lockstep" or row["side"] not in other or (row["md5"], other[row["side"]]) in have:
                continue
            side = other[row["side"]]
            tid = row["id"] + (".vl" if side == "verilator" else ".cs")
            text = pathlib.Path(row["cov"]).read_text().replace("run\t%s\n" % row["id"], "run\t%s\n" % tid, 1)
            text = text.replace("protoemu-coverage 1\n", "protoemu-coverage 1\n# twin on rtl side %s\n" % side, 1)
            cov = self.w("twins/%s.cov" % tid, text)
            raw = pathlib.Path(row["raw"]).read_text().replace("run=%s " % row["id"], "run=%s " % tid, 1)
            raw = raw.replace(" rtl=%s " % row["side"], " rtl=%s " % side, 1)
            rawp = self.w("twins/%s.out" % tid, raw)
            row["twin"] = cov
            self.twins.append(cov)
            out.append({"id": tid, "source": "lockstep", "cov": cov, "raw": rawp, "line": row["line"],
                        "md5": row["md5"], "side": side})
        return out


# ------------------------------------------------------------------------------------------------------ findings
class T20ModelAdapter(TBase):
    def test_model_adapter_lockstep_is_failing(self):
        """Review section 2 (1) 1: a --rtl model file (design model-adapter, PASS, 0 mismatches) closes a SIM bin and
        marks a VARIANT bin RTL."""
        f = self.put(cov_text("ma1", design="model-adapter", declares=[(S1, "none"), (VAR, "none")],
                              hits=[(S1, "-", "cmp", 1, 3), (VAR, "-", "cmp", 1, 4)]))
        r = self.run_tool(f)
        self.assertValid(r)
        self.assertEqual(self.status(r, S1), "OPEN")
        self.assertEqual(self.status(r, VAR), "OPEN")
        self.assertEqual(r["uncounted"]["ma1"][2], "failing:design=model-adapter")

    def test_run038_pair_of_model_adapter_runs(self):
        """Review section 2 (1) 1 (P.7.2): a RUN-038 pair file of two model-adapter runs is accepted."""
        f = self.put(cov_text("pair", design="model-adapter", cycles=3000, declares=[("RUN-038", "none")],
                              hits=[("RUN-038", "-", "cmp", 1, 2999)]))
        r = self.run_tool(f)
        self.assertValid(r)
        self.assertEqual(self.status(r, "RUN-038"), "OPEN")

    def test_side_model_never_admitted(self):
        a = self.orun("a1", declares=[(S1, "none")], hits=[(S1, "-", "cmp", 1, 1)])
        self.calibrate()
        r = self.run_tool(a["cov"], manifest=self.manifest([a], sides="cyclesim,model"))
        self.assertInvalid(r, "manifest")
        b = self.orun("b1", declares=[(S1, "none")], hits=[(S1, "-", "cmp", 1, 1)], raw_side="model")
        r = self.run_tool(b["cov"], manifest=self.manifest([b]))
        self.assertInvalid(r, "manifest")
        c = self.orun("c1", declares=[(S1, "none")], hits=[(S1, "-", "cmp", 1, 1)], side="verilator")
        r = self.run_tool(c["cov"], manifest=self.manifest([c], sides="cyclesim"))
        self.assertInvalid(r, "manifest")


class T21Manifest(TBase):
    def good(self):
        a = self.orun("a1", declares=[(S1, "none"), (S2, "none")], hits=[(S1, "-", "cmp", 2, 5)])
        return a

    def test_official_valid(self):
        a = self.good()
        self.calibrate()
        m = self.manifest([a])
        r = self.run_tool(a["cov"], manifest=m)
        self.assertValid(r)
        self.assertEqual(self.line(r, "OFFICIAL"), ["OFFICIAL", "yes"])
        self.assertEqual(self.line(r, "MANIFEST"), ["MANIFEST", str(m), "sha256=" + sha(m)])
        # corrected 2026-12-02 (W6-C3 round 3; README C.16, C.18-C.20, C.23 round 3; measured docs/plans/w6-c3/raw/local/r3-old-on-new-20261202.txt: 21 tests fail on the round-3 tool only for the old fixture forms)
        self.assertEqual(self.line(r, "CALIBRATION"), ["CALIBRATION", CAL_CELL, "match"])
        self.assertEqual(self.status(r, S1), "CLOSED")
        self.assertEqual(self.status(r, S2), "OPEN")
        pins = {l.split("\t")[1]: l.split("\t") for l in r["lines"] if l.startswith("PIN\t")}
        for k in ("cases", "reviewed", "changes", "reclass", "props", "held"):
            self.assertEqual(pins[k][4], "match", pins[k])
        self.assertEqual(pins["cases"][2:4], ["tools/coverage/cases.tsv", "sha256=" + sha(self.tmp / "tools/coverage/cases.tsv")])
        types = [l.split("\t")[0] for l in r["lines"]]
        self.assertEqual(types[:5], ["COVERAGE-REPORT", "TOOL", "BINS", "RECEIPTS", "RUNSET"])
        self.assertLess(types.index("RUN"), types.index("MANIFEST"))
        self.assertLess(types.index("MANIFEST"), types.index("CALIBRATION"))
        self.assertEqual(types.index("OFFICIAL"), types.index("VALIDITY") + 1)

    def test_official_needs_calibration(self):
        a = self.good()
        r = self.run_tool(a["cov"], manifest=self.manifest([a]))
        self.assertValid(r)
        self.assertEqual(self.line(r, "OFFICIAL"), ["OFFICIAL", "no", "calibration=none"])
        self.assertEqual(self.line(r, "CALIBRATION"), ["CALIBRATION", "none"])

    def test_no_manifest_not_official(self):
        self.calibrate()
        r = self.run_tool(self.put(cov_text("r1")))
        self.assertValid(r)
        self.assertEqual(self.line(r, "OFFICIAL"), ["OFFICIAL", "no", "no-manifest"])
        self.assertEqual(self.line(r, "MANIFEST"), ["MANIFEST", "none"])
        r = self.run_tool(self.put(cov_text("r2")))
        self.assertEqual(self.line(r, "OFFICIAL"), ["OFFICIAL", "no", "no-manifest"])

    def test_result_error_while_file_says_pass(self):
        """Review section 2 (1) 2: the file says verdict PASS, the run's RESULT line says ERROR (H.8.3: another hook's
        on_end raised after the writer wrote)."""
        a = self.orun("e1", declares=[(S1, "none")], hits=[(S1, "-", "cmp", 1, 1)],
                      result='RESULT ERROR: row 999: hook other raised Failure("x")')
        self.calibrate()
        r = self.run_tool(a["cov"], manifest=self.manifest([a]))
        self.assertInvalid(r, "manifest")

    def test_file_no_manifest_lists(self):
        """Review section 2 (1) 3: a well-formed file in the run directory that no V2 run wrote (hand-written,
        synthetic or stale)."""
        a = self.good()
        stray = self.put(cov_text("stray", declares=[(S2, "none")], hits=[(S2, "-", "cmp", 1, 1)]), name="stray.cov")
        self.calibrate()
        m = self.manifest([a])
        r = self.run_tool(self.tmp / "runs", manifest=m)
        self.assertInvalid(r, "manifest")
        self.assertTrue(any(str(stray) in f[2] for f in r["invalid"] if f[1] == "manifest"), r["invalid"])

    def test_row_without_file(self):
        a, b = self.good(), self.orun("b1", declares=[(S3, "none")])
        r = self.run_tool(a["cov"], manifest=self.manifest([a, b]))
        self.assertInvalid(r, "manifest")

    def test_hash_and_line_mismatches(self):
        a = self.good()
        m = self.manifest([a])
        with open(a["raw"], "a") as f:
            f.write("trailing\n")
        r = self.run_tool(a["cov"], manifest=m)
        self.assertInvalid(r, "manifest")
        a = self.orun("h2", declares=[(S1, "none")])
        m = self.manifest([a])
        with open(a["cov"], "r+") as f:
            t = f.read().replace("seed\t-", "seed\t7")
            f.seek(0)
            f.write(t)
        r = self.run_tool(a["cov"], manifest=m)
        self.assertInvalid(r, "manifest")
        a = self.orun("h3", declares=[(S1, "none")])
        a["line"] = 1
        r = self.run_tool(a["cov"], manifest=self.manifest([a]))
        self.assertInvalid(r, "manifest")

    def test_two_result_lines(self):
        a = self.orun("t2", declares=[(S1, "none")],
                      result="RESULT 0 mismatches (1000 cycles, 1 fields per cycle, 1 DOUT compares)\nRESULT 0 mismatches (1)")
        a["line"] = 3
        r = self.run_tool(a["cov"], manifest=self.manifest([a]))
        self.assertInvalid(r, "manifest")

    def test_scope_result_is_not_a_run_result(self):
        a = self.orun("sc", declares=[(S1, "none")], result="RESULT scope=core0 0 mismatches (1000 cycles)")
        r = self.run_tool(a["cov"], manifest=self.manifest([a]))
        self.assertInvalid(r, "manifest")

    def test_verdict_mapping(self):
        a = self.orun("v1", declares=[(S1, "none")], verdict="FAIL", mismatches=3,
                      result="RESULT MISMATCH (first at row 5, cycle 2; 3 mismatching cycles of 1000 compared)")
        b = self.orun("v2", declares=[(S2, "none")], verdict="ERROR", result="RESULT ERROR: bad stimulus")
        c = self.orun("v3", declares=[(S3, "none")], hits=[(S3, "-", "cmp", 1, 1)],
                      result="RESULT MODEL-ONLY from cycle 263 (row 266): core0: host error; 266 cycles compared, 37 model-only")
        self.calibrate()
        r = self.run_tool(a["cov"], b["cov"], c["cov"], manifest=self.manifest([a, b, c]))
        self.assertValid(r)
        self.assertEqual(self.status(r, S3), "CLOSED")
        d = self.orun("v4", declares=[(S1, "none")], verdict="INVALID", result="RESULT MISMATCH (first at row 5)")
        r = self.run_tool(d["cov"], manifest=self.manifest([d]))
        self.assertInvalid(r, "manifest")

    def test_stimulus_md5(self):
        a = self.orun("m1", declares=[(S1, "none")], raw_md5="f" * 32)
        r = self.run_tool(a["cov"], manifest=self.manifest([a]))
        self.assertInvalid(r, "manifest")
        b = self.orun("m2", declares=[(S1, "none")], stimulus="s/m2.stim@md5:" + "e" * 32)
        r = self.run_tool(b["cov"], manifest=self.manifest([b]))
        self.assertInvalid(r, "manifest")
        c = self.orun("m3", declares=[(S1, "none")], stimulus=None)
        r = self.run_tool(c["cov"], manifest=self.manifest([c]))
        self.assertInvalid(r, "manifest")

    def test_rtl_sim_row_refused(self):
        a = self.good()
        rs = self.put(cov_text("rs1", source="rtl-sim", judges=FULL_JUDGES, design="hw@" + R40,
                               extra=("stimulus\ts/rs1.stim@md5:" + MD5,)), name="rs1.cov")
        raw = self.w("raw/rs1.out", "RTLSIM run=rs1\nRESULT PASS\n")
        row = {"id": "rs1", "source": "rtl-sim", "cov": rs, "raw": raw, "line": 2, "md5": MD5, "side": "-"}
        r = self.run_tool(a["cov"], rs, manifest=self.manifest([a, row]))
        self.assertInvalid(r, "manifest")

    def test_model_only_rows(self):
        a = self.orun("mo1", source="model-only", declares=[("DIAG-021", "none")], hits=[("DIAG-021", "-", "cmp", 1, 3)])
        self.calibrate()
        r = self.run_tool(a["cov"], manifest=self.manifest([a]))
        self.assertValid(r)
        self.assertEqual(self.status(r, "DIAG-021"), "CLOSED")
        b = self.orun("mo2", source="model-only", declares=[("DIAG-021", "none")], result="RESULT ERROR: row 3: x")
        r = self.run_tool(b["cov"], manifest=self.manifest([b]))
        self.assertInvalid(r, "manifest")

    def test_manifest_format(self):
        a = self.good()
        good = self.manifest([a]).read_text()
        for bad in (good.replace("protoemu-coverage-manifest 1", "protoemu-coverage-manifest 2"),
                    good.replace("model\t" + M40, "model\t" + M40[:7]),
                    "\n".join(l for l in good.split("\n") if not l.startswith("pin\tcases")),
                    "\n".join(l for l in good.split("\n") if not l.startswith("build\tPKT_HW")),
                    good.replace("sides\tcyclesim,verilator", "sides\tcyclesim,cyclesim"),
                    good + "model\t" + M40 + "\n",
                    good.replace("\n", "\r\n"),
                    good + "\n"):
            m = self.w("bad-manifest.tsv", bad)
            r = self.run_tool(a["cov"], manifest=m)
            self.assertInvalid(r, "manifest")
        r = self.run_tool(a["cov"], manifest=self.tmp / "nope.tsv")
        self.assertInvalid(r, "read")


class T22Pins(TBase):
    def test_mixed_commits(self):
        """Review section 2 (1) 4: lockstep files of two RTL commits and a model-only file of a third model commit
        close one verdict."""
        a = self.orun("p1", declares=[(S1, "none")], hits=[(S1, "-", "cmp", 1, 1)])
        b = self.orun("p2", declares=[(S2, "none")], hits=[(S2, "-", "cmp", 1, 1)], design="hw@" + R40B)
        c = self.orun("p3", source="model-only", declares=[("DIAG-021", "none")], model="4" * 40)
        self.calibrate()
        r = self.run_tool(a["cov"], b["cov"], c["cov"], manifest=self.manifest([a, b, c]))
        self.assertInvalid(r, "pins")
        # corrected 2026-12-02 (round 2, measured r2-old-on-new-20261202.txt): p2's twin on verilator (twin_rows)
        # has p2's design too
        self.assertEqual(sorted(set(f[2].split(":")[0] for f in r["invalid"] if f[1] == "pins")),
                         sorted([str(b["cov"]), str(b["twin"]), str(c["cov"])]))

    def test_build_and_bare_design(self):
        a = self.orun("p4", declares=[(S1, "none")], design=R40)
        self.calibrate()
        r = self.run_tool(a["cov"], manifest=self.manifest([a]))
        self.assertValid(r)
        b = self.orun("p5", declares=[(S1, "none")], build=RTL_BUILD[:6] + (("REC_DEPTH_LOG2", "8"),))
        r = self.run_tool(b["cov"], manifest=self.manifest([b]))
        self.assertInvalid(r, "pins")
        c = self.orun("p6", declares=[(S1, "none")], design="d0")
        r = self.run_tool(c["cov"], manifest=self.manifest([c]))
        self.assertInvalid(r, "pins")


class T23Cases(TBase):
    def test_sweep_declared_none(self):
        """Review section 2 (1) 5: DEC-001 (Sweep, 65,536 words) declared none; one hit closes it."""
        f = self.put(cov_text("dn", declares=[("DEC-001", "none")], hits=[("DEC-001", "-", "cmp", 1, 1)]))
        r = self.run_tool(f)
        self.assertValid(r)  # not official: the case table is not read, and the report is not official
        self.assertEqual(self.line(r, "OFFICIAL")[1], "no")
        a = self.orun("dn", declares=[("DEC-001", "none")], hits=[("DEC-001", "-", "cmp", 1, 1)])
        # corrected 2026-12-03 (W6-C3 round 4; README C.18-C.21, C.23 round 4 (review H1, H2, M3, M5; ruling W6-64 X1); measured docs/plans/w6-c3/raw/local/r4-old-on-new-20261203.txt: the old suites fail on the round-4 tool for the old fixture forms): the case-list records of DEC-001 and META-001 are lines 5 and 6 (G.records, n = 2)
        t = self.tables([a], cases=["DEC-001\trange:0x0000..0xFFFF\trev/records.txt:5",
                                    "META-001\tnone\trev/records.txt:6"])
        self.calibrate()
        r = self.run_tool(a["cov"], manifest=self.manifest([a], tables=t))
        self.assertInvalid(r, "cases")

    def test_range_cut_short_and_row_none(self):
        a = self.orun("rc", declares=[("DEC-001", "range:0x0000..0x00FF")])
        t = self.tables([a], cases=["DEC-001\trange:0x0000..0xFFFF\trev/records.txt:5",
                                    "META-001\tnone\trev/records.txt:6"])  # round 4 correction as above
        r = self.run_tool(a["cov"], manifest=self.manifest([a], tables=t))
        self.assertInvalid(r, "cases")
        b = self.orun("rn", declares=[("DEC-001", "none")])
        t = self.tables([b])  # the table copies the declare: a Sweep bin with CASES none
        r = self.run_tool(b["cov"], manifest=self.manifest([b], tables=t))
        self.assertInvalid(r, "cases")

    def test_declare_without_row_and_bad_review(self):
        a = self.orun("nr", declares=[(S1, "none")])
        t = self.tables([a], drop_case=(S1,))
        r = self.run_tool(a["cov"], manifest=self.manifest([a], tables=t))
        self.assertInvalid(r, "cases")
        b = self.orun("br", declares=[(S1, "none")])
        t = self.tables([b])
        # corrected 2026-12-03 (W6-C3 round 4; README C.18-C.21, C.23 round 4 (review H1, H2, M3, M5; ruling W6-64 X1); measured docs/plans/w6-c3/raw/local/r4-old-on-new-20261203.txt: the old suites fail on the round-4 tool for the old fixture forms): the case-list record of S1 is its table row (G.case_line)
        self.w("rev/records.txt", self.tmp.joinpath("rev/records.txt").read_text().replace(
            "| %s | none | AGREE |" % S1, "| %s | none | DISAGREE |" % S1))
        r = self.run_tool(b["cov"], manifest=self.manifest([b], tables=t))
        self.assertInvalid(r, "cases")


class T24Reviewed(TBase):
    def test_unreviewed_predicate_does_not_count(self):
        """Review section 2 (1) 6: a predicate that passes its own batch check (only a Never expectation) closes its
        bin; nothing says an independent review agreed."""
        a = self.orun("u1", declares=[(S1, "none")], hits=[(S1, "-", "cmp", 1, 1)])
        t = self.tables([a], drop_review=(S1,))
        self.calibrate()
        r = self.run_tool(a["cov"], manifest=self.manifest([a], tables=t))
        self.assertValid(r)
        self.assertEqual(self.status(r, S1), "OPEN")
        self.assertEqual(r["uncounted"]["u1"][2], "passing:unreviewed")

    def test_plant_and_batch_records(self):
        a = self.orun("u2", declares=[(S1, "none")], hits=[(S1, "-", "cmp", 1, 1)])
        t = self.tables([a])
        # corrected 2026-12-03 (W6-C3 round 4; README C.18-C.21, C.23 round 4 (review H1, H2, M3, M5; ruling W6-64 X1); measured docs/plans/w6-c3/raw/local/r4-old-on-new-20261203.txt: the old suites fail on the round-4 tool for the old fixture forms): the plant record is the PLANT line (G.plant_line)
        self.w("rev/records.txt", self.tmp.joinpath("rev/records.txt").read_text().replace(S1 + "\tKILLED", S1 + "\tSURVIVED"))
        r = self.run_tool(a["cov"], manifest=self.manifest([a], tables=t))
        self.assertInvalid(r, "reviewed")
        b = self.orun("u3", declares=[(S1, "none")], hits=[(S1, "-", "cmp", 1, 1)])
        t = self.tables([b])
        rv = t["reviewed"].read_text().replace("pred/b99_t.ml", "pred/b98_x.ml")
        self.w("tools/coverage/pred/b98_x.ml", "let x = 0\n")
        t["reviewed"] = self.w("tools/coverage/reviewed.tsv", rv)
        r = self.run_tool(b["cov"], manifest=self.manifest([b], tables=t))
        self.assertInvalid(r, "reviewed")


class T25Changes(TBase):
    def test_changed_after_review(self):
        """Review section 2 (1) 11: a predicate changed after its review keeps counting."""
        a = self.orun("c1", declares=[(S1, "none")], hits=[(S1, "-", "cmp", 1, 1)])
        t = self.tables([a])
        self.w("tools/coverage/pred/b99_t.ml", self.tmp.joinpath("tools/coverage/pred/b99_t.ml").read_text() + "(* changed *)\n")
        self.calibrate()
        # corrected 2026-12-02 (W6-C3 round 2; README C.16 round 2 pins; measured r2-old-on-new-20261202.txt): the
        # file of the old version no longer counts as superseded, it is refused (its pred lines name the old version)
        r = self.run_tool(a["cov"], manifest=self.manifest([a], tables=t))
        self.assertInvalid(r, "pins")
        # the run made with the changed predicate (pred lines of the new version) is uncounted, superseded
        a = self.orun("c1", declares=[(S1, "none")], hits=[(S1, "-", "cmp", 1, 1)])
        r = self.run_tool(a["cov"], manifest=self.manifest([a], tables=t))
        self.assertValid(r)
        self.assertEqual(self.status(r, S1), "OPEN")
        self.assertEqual(r["uncounted"]["c1"][2], "passing:superseded")

    def test_second_version_needs_a_change_row(self):
        a = self.orun("c2", declares=[(S1, "none")], hits=[(S1, "-", "cmp", 1, 1)])
        t = self.tables([a])
        lines = t["reviewed"].read_text().split("\n")
        row = [l for l in lines if l.startswith(S1 + "\t")][0]
        # corrected 2026-12-03 (W6-C3 round 4; README C.18-C.21, C.23 round 4 (review H1, H2, M3, M5; ruling W6-64 X1); measured docs/plans/w6-c3/raw/local/r4-old-on-new-20261203.txt: the old suites fail on the round-4 tool for the old fixture forms): the earlier AGREE row cites its own REVIEW and PLANT lines (batch 9...9), appended to the record
        # file; every row then names the record file's new sha256
        rec = self.tmp / "rev/records.txt"
        n0 = len(rec.read_text().rstrip("\n").split("\n"))
        with open(rec, "a") as fh:
            fh.write(G.review_line(S1, "AGREE", "9" * 64, t["lib"], G.bins_line_sha(G.BINS, S1)) + "\n" +
                     G.plant_line(S1, "9" * 64) + "\n")
        rs = sha(rec)
        fx = row.split("\t")
        fx[2], fx[8], fx[10] = "9" * 64, "rev/records.txt:%d" % (n0 + 1), "rev/records.txt:%d" % (n0 + 2)
        old = "\t".join(fx)
        lines = [lines[0]] + ["\t".join(x.split("\t")[:9] + [rs, x.split("\t")[10], rs]) for x in lines[1:] if x]
        fo = old.split("\t")
        old = "\t".join(fo[:9] + [rs, fo[10], rs])
        rv = "\n".join([lines[0], old] + lines[1:]) + "\n"
        t["reviewed"] = self.w("tools/coverage/reviewed.tsv", rv)
        cl = t["cases"].read_text().rstrip("\n").split("\n")
        t["cases"] = self.w("tools/coverage/cases.tsv", "\n".join([cl[0]] + ["\t".join(x.split("\t")[:4] + [rs])
                                                                        for x in cl[1:]]) + "\n")
        self.calibrate()
        r = self.run_tool(a["cov"], manifest=self.manifest([a], tables=t))
        self.assertInvalid(r, "changes")
        # corrected 2026-12-03 (W6-C3 round 4; README C.18-C.21, C.23 round 4 (review H1, H2, M3, M5; ruling W6-64 X1); measured docs/plans/w6-c3/raw/local/r4-old-on-new-20261203.txt: the old suites fail on the round-4 tool for the old fixture forms): the change review record is the REVIEW line of the new version and the bin's text
        self.w("rev/change.txt", "%s WRONG on the old version\n%s OK on the new version\n%s\n" % (
            S1, S1, G.review_line(S1, "AGREE", t["bsha"], t["lib"], G.bins_line_sha(G.BINS, S1))))
        # corrected 2026-12-02 (W6-C3 round 3; README C.16, C.18-C.20, C.23 round 3; measured docs/plans/w6-c3/raw/local/r3-old-on-new-20261202.txt: 21 tests fail on the round-3 tool only for the old fixture forms): the round-3 header and sha256 columns
        t["changes"] = self.w("tools/coverage/changes.tsv", F.CHANGES_H + "\n" + F.add_shas(
            "changes", "%s\t%s\t%s\tfix\trev/change.txt:1\trev/change.txt:2\trev/change.txt:3" % (S1, "9" * 64, t["bsha"]),
            self.tmp) + "\n")
        r = self.run_tool(a["cov"], manifest=self.manifest([a], tables=t))
        self.assertValid(r)
        self.assertEqual(self.status(r, S1), "CLOSED")


class T26Formal(TBase):
    def test_receipt_reports_fail(self):
        """Review section 2 (1) 7: a line says unbounded and points to an existing receipt that reports FAIL."""
        rec = self.rec2([("PIN-034", "rb-outside-pad-cone", "unbounded", "proofs/p34.txt", 2, R40)],
                        {"proofs/p34.txt": "header\nPROOF\tFAIL\tPIN-034\trb-outside-pad-cone\tunbounded\trtl=%s\n" % R40})
        r = self.run_tool(self.put(cov_text("r1")), receipts=rec)
        self.assertInvalid(r, "receipts")

    def test_receipt_bounded_or_other_property(self):
        rec = self.rec2([("PIN-034", "rb-outside-pad-cone", "unbounded", "proofs/p.txt", 1, R40)],
                        {"proofs/p.txt": self.passline("PIN-034", "rb-outside-pad-cone", "depth=30") + "\n"})
        self.assertInvalid(self.run_tool(self.put(cov_text("r1")), receipts=rec), "receipts")
        rec = self.rec2([("PIN-034", "rb-outside-pad-cone", "unbounded", "proofs/q.txt", 1, R40)],
                        {"proofs/q.txt": self.passline("PIN-034", "some-other-property") + "\n"})
        self.assertInvalid(self.run_tool(self.put(cov_text("r2")), receipts=rec), "receipts")
        rec = self.rec2([("PIN-034", "rb-outside-pad-cone", "unbounded", "proofs/s.txt", 1, R40)],
                        {"proofs/s.txt": self.passline("PIN-034", "rb-outside-pad-cone") + "\n"})
        q = self.tmp / G.raw_of("proofs/s.txt")  # corrected 2026-12-03 (W6-C3 round 4; README C.18-C.21, C.23 round 4 (review H1, H2, M3, M5; ruling W6-64 X1); measured docs/plans/w6-c3/raw/local/r4-old-on-new-20261203.txt: the old suites fail on the round-4 tool for the old fixture forms): rec2 writes the receipt at G.raw_of
        q.write_text(q.read_text() + "edited\n")
        self.assertInvalid(self.run_tool(self.put(cov_text("r3")), receipts=rec), "receipts")

    def test_run036_needs_both_properties(self):
        """Review section 2 (1) 7: RUN-036 names two properties, and one line closes it."""
        rec = self.rec2([("RUN-036", "halted-op-lemma", "unbounded", "proofs/a.txt", 1, R40)],
                        {"proofs/a.txt": self.passline("RUN-036", "halted-op-lemma") + "\n"})
        r = self.run_tool(self.put(cov_text("r1")), receipts=rec)
        self.assertValid(r)
        self.assertEqual(self.status(r, "RUN-036"), "FORMAL-OPEN")
        rec = self.rec2([("RUN-036", "halted-op-lemma", "unbounded", "proofs/a.txt", 1, R40),
                         ("RUN-036", "ran0-rbout0", "unbounded", "proofs/b.txt", 2, R40)],
                        {"proofs/a.txt": self.passline("RUN-036", "halted-op-lemma") + "\n",
                         # corrected 2026-12-15 (W7-C2 round 8; README C.21 round 8; measured docs/plans/w7-c2/raw/
                         # local/r8-fixtures-on-r7-20261215.txt): the line before the PASS line is a VIEW line (was `x`)
                         "proofs/b.txt": G.VIEW_LINE + "\n" + self.passline("RUN-036", "ran0-rbout0") + "\n"})
        r = self.run_tool(self.put(cov_text("r2")), receipts=rec)
        self.assertValid(r)
        self.assertEqual(self.status(r, "RUN-036"), "CLOSED-FORMAL")
        # corrected 2026-12-03 (W6-C3 round 4; README C.18-C.21, C.23 round 4 (review H1, H2, M3, M5; ruling W6-64 X1); measured docs/plans/w6-c3/raw/local/r4-old-on-new-20261203.txt: the old suites fail on the round-4 tool for the old fixture forms): the receipt path and commit of rec2
        self.assertIn(G.raw_of("proofs/a.txt") + "@" + G.STAGED + ":unbounded:2026-12-02:k-induction:halted-op-lemma:rtl="
                      + R40, r["bin"]["RUN-036"][7])

    def test_format1_never_closes(self):
        rec = self.receipts([("RUN-036", "halted-OP lemma", "k-induction", "unbounded", "abc1234", "2026-11-19",
                              "proofs/run036.txt")])
        r = self.run_tool(self.put(cov_text("r1")), receipts=rec)
        self.assertValid(r)
        self.assertEqual(self.status(r, "RUN-036"), "FORMAL-OPEN")

    def test_identical_lines(self):
        rec = self.receipts([("RUN-036", "p", "k-induction", "unbounded", "abc1234", "2026-11-19", "proofs/x.txt")] * 2)
        self.assertInvalid(self.run_tool(self.put(cov_text("r1")), receipts=rec), "receipts")

    def test_reclassified_bin_closed_by_its_property(self):
        rec = self.rec2([("T-011", "p1-timeout-path", "unbounded", "proofs/t.txt", 1, R40)],
                        {"proofs/t.txt": self.passline("T-011", "p1-timeout-path") + "\n"})
        r = self.run_tool(self.put(cov_text("r1")), receipts=rec)
        self.assertValid(r)
        self.assertEqual(r["bin"]["T-011"][2:4], ["FORMAL", "CLOSED-FORMAL"])
        self.assertEqual(r["bin"]["T-011"][9], "reclass:SIM")

    def test_receipt_rtl_against_manifest(self):
        a = self.orun("f1", declares=[(S1, "none")])
        rec = self.rec2([("PIN-034", "rb-outside-pad-cone", "unbounded", "proofs/p.txt", 1, R40B)],
                        {"proofs/p.txt": self.passline("PIN-034", "rb-outside-pad-cone", rtl=R40B) + "\n"})
        self.calibrate()
        r = self.run_tool(a["cov"], manifest=self.manifest([a]), receipts=rec)
        self.assertInvalid(r, "pins")
        r = self.run_tool(self.put(cov_text("r9")), receipts=rec)
        self.assertValid(r)
        self.assertEqual(self.status(r, "PIN-034"), "CLOSED-FORMAL")


class T27Judges(TBase):
    def test_rtl_sim_with_one_judge(self):
        """Review section 2 (1) 9: an rtl-sim run with only the T7 decoder, no host_if reference model, no replay."""
        h = HIF[0]
        f = self.put(cov_text("j1", source="rtl-sim", judges=(("t7-decode", "PASS"),), declares=[(h, "none")],
                              hits=[(h, "-", "cmp", 1, 1)]))
        r = self.run_tool(f)
        self.assertValid(r)
        self.assertEqual(self.status(r, h), "OPEN")
        self.assertEqual(r["uncounted"]["j1"][2], "failing:judge=hostif-ref|injected-op:missing,judge=replay:missing")

    def test_full_judge_sets(self):
        h = HIF[0]
        f = self.put(cov_text("j2", source="rtl-sim", judges=FULL_JUDGES, declares=[(h, "none")], hits=[(h, "-", "cmp", 1, 1)]))
        g = self.put(cov_text("j3", source="rtl-sim", judges=(("injected-op", "PASS"), ("t7-decode", "PASS"), ("replay", "PASS")),
                              declares=[(HIF[1], "none")], hits=[(HIF[1], "-", "cmp", 1, 1)]))
        r = self.run_tool(f, g)
        self.assertValid(r)
        self.assertEqual(self.status(r, h), "CLOSED")
        self.assertEqual(self.status(r, HIF[1]), "CLOSED")


class T28DeclareSource(TBase):
    def test_wrong_source_declares(self):
        """Review section 3 15: a lockstep file declaring a HIF bin none would collapse its case list."""
        for run, src, i in (("d1", "lockstep", HIF[0]), ("d2", "lockstep", "RUN-036"), ("d3", "model-only", "DEC-038"),
                            ("d4", "lockstep", "T-011"), ("d5", "rtl-sim", S1)):
            kw = {"judges": FULL_JUDGES} if src == "rtl-sim" else {}
            r = self.run_tool(self.put(cov_text(run, source=src, declares=[(i, "none")], **kw)))
            self.assertInvalid(r, "declare-source")


class T29Held(TBase):
    def test_held_bin_declared(self):
        self.w("tools/coverage/held.tsv", "id\tquestion\twhere\n%s\ttest question\tnowhere\n" % S1)
        r = self.run_tool(self.put(cov_text("h1", declares=[(S1, "none")])))
        self.assertInvalid(r, "held")

    def test_real_table_matches(self):
        r = self.run_tool(self.put(cov_text("h2", declares=[(S1, "none")])))
        self.assertValid(r)
        pins = {l.split("\t")[1]: l.split("\t") for l in r["lines"] if l.startswith("PIN\t")}
        self.assertEqual(pins["held"][4], "match")
        self.assertEqual(pins["props"][4], "match")
        self.assertEqual(pins["reclass"][4], "match")


class T30Calibration(TBase):
    def test_states(self):
        f = self.put(cov_text("k1"))
        r = self.run_tool(f)
        self.assertEqual(self.line(r, "CALIBRATION"), ["CALIBRATION", "none"])
        self.w("tools/coverage/calibration.tsv", "tool_sha256\tdate\treceipt\n")
        self.assertInvalid(self.run_tool(f), "calibration")
        # corrected 2026-12-02 (W6-C3 round 3; README C.16, C.18-C.20, C.23 round 3; measured docs/plans/w6-c3/raw/local/r3-old-on-new-20261202.txt: 21 tests fail on the round-3 tool only for the old fixture forms): the same states in the round-3 row form
        t, rl = self.calibrate()
        p = self.tmp / CAL_RAW
        # corrected 2026-12-03 (W6-C3 round 4; README C.18-C.21, C.23 round 4 (review H1, H2, M3, M5; ruling W6-64 X1); measured docs/plans/w6-c3/raw/local/r4-old-on-new-20261203.txt: the old suites fail on the round-4 tool for the old fixture forms): the staged column
        self.w("tools/coverage/calibration.tsv", "%s\n%s\t2026-12-02\t%s\t%s\t%s\t%d\t%d\n" % (
            F.CALIB_H, tool_sha(), CAL_RAW, sha(p), G.STAGED, t, t + 1))
        self.assertInvalid(self.run_tool(f), "calibration")
        self.w("tools/coverage/calibration.tsv", "%s\n%s\t2026-12-02\t%s\t%s\t%s\t%d\t%d\n" % (
            F.CALIB_H, "a" * 64, CAL_RAW, sha(p), G.STAGED, t, t + 1))
        r = self.run_tool(f)
        self.assertValid(r)
        self.assertEqual(self.line(r, "CALIBRATION"), ["CALIBRATION", "none"])
        self.calibrate()
        r = self.run_tool(f)
        self.assertEqual(self.line(r, "CALIBRATION"), ["CALIBRATION", CAL_CELL, "match"])


class T31Reclass(TBase):
    def test_registry_read(self):
        r = self.run_tool(self.put(cov_text("g1")))
        self.assertValid(r)
        for i in RECLASS:
            self.assertEqual(r["bin"][i][2:4], ["FORMAL", "FORMAL-OPEN"])
            self.assertEqual(r["bin"][i][9], "reclass:SIM")
            self.assertIn(i, r["formal_open"])
        rl = [l.split("\t") for l in r["lines"] if l.startswith("RECLASS\t")]
        self.assertEqual([x[1:4] for x in rl], [[i, "SIM", "FORMAL"] for i in ("T-011", "LONG-010", "LAT-022")])
        self.assertTrue(all(x[4].startswith("owner 2026-11-28") for x in rl), rl)
        self.assertEqual(r["counts"]["FORMAL"][2:], ["total=7", "CLOSED-FORMAL=0", "FORMAL-OPEN=7"])
        self.assertEqual(r["counts"]["SIM"][2], "total=%d" % len(SIM))
        self.assertIn("formal_open=7", self.closure(r))

    def test_registry_missing_or_changed(self):
        f = self.put(cov_text("g1"))
        os.remove(self.tmp / "model/bins-reclass.tsv")
        self.assertInvalid(self.run_tool(f), "reclass")
        text = (ROOT / "model/bins-reclass.tsv").read_text()
        lines = text.split("\n")
        t011 = lines[1].split("\t")
        nodate = "\n".join([lines[0], "\t".join(t011[:3] + ["owner ruling without a date"] + t011[4:])] + lines[2:])
        for bad in (text + "%s\tSIM\tFORMAL\towner 2026-11-28 x\ty\n" % S1,          # not admitted by the ruling
                    text.replace("T-011\tSIM\tFORMAL\towner 2026-11-28", "T-011\tSIM\tEXCL\towner 2026-11-28"),
                    text.replace("LAT-022\tSIM", "LAT-022\tDIAG"),
                    text + lines[1] + "\n",                                          # id twice
                    nodate,
                    text.replace("T-011\t", "ZZ-999\t", 1)):
            self.w("model/bins-reclass.tsv", bad)
            r = self.run_tool(f)
            self.assertInvalid(r, "reclass")
            self.assertGreaterEqual(self.checks(r).count("reclass"), 2, r["invalid"])  # the hash and the row


class T32Hifdiff(TBase):
    H10 = "id\tcase\tstimulus\traw\tsame_line\tcover_line\thw\tref\traw_sha256\tcheck"
    REF = "5" * 40

    def setup_hif(self, hw_in_raw=R40, check_word="AGREE", cover=True, declare=True, same="SAME"):
        h = HIF[0]
        rs = self.put(cov_text("hs", source="rtl-sim", judges=FULL_JUDGES,
                               declares=[(h, "list:a,b")] if declare else [(HIF[1], "none")],
                               hits=[(h, "a", "cmp", 1, 1)] if declare else []))
        raw = ["# W4-I part 2 run x", "# start; HEAD %s; hw commit %s (pinned); hif-ref commit %s (pinned)" % (M40, hw_in_raw, self.REF),
               "HIFDIFF COVER frames=3 ops=1" if cover else "HIFDIFF-SET COVER frames=3",
               "HIFDIFF RESULT stimb %s cycles=10 compared=10 first=- ops=1 locals=0" % same]
        rawp = self.w("raw/hif.txt", "\n".join(raw) + "\n")
        self.w("chk/blind.txt", "%s b %s (blind check)\n" % (h, check_word))
        lst = self.w("hif.tsv", self.H10 + "\n" + "\t".join([h, "b", "stimb", "raw/hif.txt", "4", "3", R40, self.REF,
                                                            sha(rawp), "chk/blind.txt:1"]) + "\n")
        return h, rs, lst

    def test_good_row_closes_case(self):
        h, rs, lst = self.setup_hif()
        r = self.run_tool(rs, hifdiff=lst)
        self.assertValid(r)
        self.assertEqual(r["bin"][h][3:5], ["CLOSED", "2/2"])
        self.assertEqual(r["bin"][h][9], "hifdiff")
        self.assertIn("HIFDIFF\t%s\tb\tstimb\traw/hif.txt:4" % h, r["lines"])

    def test_raw_names_another_hw(self):
        """Review section 2 (1) 10: the row's hw is typed as the run set's commit; the raw ran on another RTL."""
        h, rs, lst = self.setup_hif(hw_in_raw=R40B)
        self.assertInvalid(self.run_tool(rs, hifdiff=lst), "hifdiff")

    def test_other_row_failures(self):
        for kw in ({"check_word": "DISAGREE"}, {"cover": False}, {"declare": False}, {"same": "DIFF"}):
            h, rs, lst = self.setup_hif(**kw)
            self.assertInvalid(self.run_tool(rs, hifdiff=lst), "hifdiff")
        h, rs, lst = self.setup_hif()
        with open(self.tmp / "raw/hif.txt", "a") as f:
            f.write("edited after the blind check\n")
        self.assertInvalid(self.run_tool(rs, hifdiff=lst), "hifdiff")

    def test_no_rtl_sim_file_no_row(self):
        h, rs, lst = self.setup_hif()
        r = self.run_tool(self.put(cov_text("l1")), hifdiff=lst)
        self.assertInvalid(r, "hifdiff")


class T33Duplicates(TBase):
    def test_same_content_other_id(self):
        """Review section 3 23: two copies of one run under different ids."""
        t = cov_text("x1", declares=[(S1, "none")], hits=[(S1, "-", "cmp", 1, 1)], test="t", seed="1")
        a = self.put(t)
        b = self.put(t.replace("run\tx1", "run\tx2"))
        self.assertInvalid(self.run_tool(a, b), "runset")


class T34VariantOfficial(TBase):
    def test_model_only_variant_needs_manifest_line(self):
        a = self.orun("vm", source="model-only", declares=[(VAR, "none")], hits=[(VAR, "-", "cmp", 1, 1)],
                      build=(("FIFO_DEPTH", "6"),))
        self.calibrate()
        r = self.run_tool(a["cov"], manifest=self.manifest([a]))
        self.assertValid(r)
        self.assertEqual(self.status(r, VAR), "OPEN")
        self.assertEqual(r["uncounted"]["vm"][2], "passing:not-taken")
        r = self.run_tool(a["cov"], manifest=self.manifest([a], extra_head=("variant-model-only\t" + VAR,)))
        self.assertValid(r)
        self.assertEqual(self.status(r, VAR), "CLOSED")
        self.assertEqual(r["bin"][VAR][9], "model only")


class T35NotOfficialNeverComplete(TBase):
    def test_complete_set_without_manifest(self):
        """Review section 3 2 and 18: a set that closes every bin, without a manifest or calibration."""
        model_side = [i for i in ids_of("SIM", "DIAG", "VARIANT") if i not in RECLASS]
        lk = self.put(cov_text("full-lockstep", cycles=10 ** 6, declares=[(i, "none") for i in model_side],
                               hits=[(i, "-", "cmp", 1, k) for k, i in enumerate(model_side)]))
        so = ids_of("SIM-OUT")
        rs = self.put(cov_text("full-rtl", source="rtl-sim", cycles=10 ** 6, judges=FULL_JUDGES,
                               declares=[(i, "none") for i in so], hits=[(i, "-", "cmp", 1, k) for k, i in enumerate(so)]))
        files, rows = {}, []
        for i, prop, _src in PROPS:
            p = "proofs/%s-%s.txt" % (i, prop)
            files[p] = self.passline(i, prop) + "\n"
            rows.append((i, prop, "unbounded", p, 1, R40))
        rec = self.rec2(rows, files)
        self.calibrate()
        r = self.run_tool(lk, rs, receipts=rec)
        c = self.assertValid(r)
        self.assertEqual(c, ["CLOSURE", "INCOMPLETE", "open=0", "formal_open=0"])
        self.assertEqual(r["rc"], 1)
        self.assertEqual(self.line(r, "OFFICIAL"), ["OFFICIAL", "no", "no-manifest"])
        self.assertEqual(r["counts"]["FORMAL"][2:], ["total=7", "CLOSED-FORMAL=7", "FORMAL-OPEN=0"])


EXAMPLES = pathlib.Path(__file__).resolve().parent / "review-examples"
EXAMPLE_NAMES = ["item01-model-adapter", "item02-result-error", "item03-stray-file", "item04-mixed-commits",
                 "item05-sweep-declared-none", "item06-unreviewed-predicate", "item07-failed-proof",
                 "item07b-failed-proof-format2", "item08-rtl-sim-unbound", "item09-one-judge", "item10-hif-other-rtl",
                 "item11-stale-predicate"]


class T40ReviewExamples(TBase):
    """The committed inputs of the review's own examples of a failure judged a pass (section 2 (1) items 1-11;
    tools/coverage/tests/review-examples/, written by docs/plans/w6-c3/make_examples.py; what the tool of 13eea3a4
    printed on them: docs/plans/w6-c3/old_examples.py and its record). Added 2026-12-02 (W6-C3)."""

    def run_example(self, name):
        root = self.tmp / name
        shutil.copytree(EXAMPLES / name, root)
        for rel in PINNED:  # corrected 2026-12-03 (W6-C3 round 4; README C.27 and C.21/C.23 round 4: every report reads tools/coverage/variants.tsv, and an anchor reads env/versions.env; measured docs/plans/w6-c3/raw/local/r4-old-on-new-20261203.txt: 99 INVALID variants lines 'cannot be read')
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / rel, root / rel)
        case = [l.split("\t") for l in (root / "case.tsv").read_text().split("\n") if l]
        args = [f[1] for f in case if f[0] == "args"][0].split(" ")
        cmd = [sys.executable, str(TOOL), "--root", ".", "--bins", str(BINS)] + args
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=300, cwd=str(root),
                           env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        r = parse(p.stdout)
        r["rc"], r["out"], r["err"] = p.returncode, p.stdout, p.stderr
        return case, r

    def test_examples_present(self):
        self.assertEqual(sorted(d.name for d in EXAMPLES.iterdir() if d.is_dir()), EXAMPLE_NAMES)

    def test_each_example_caught(self):
        for name in EXAMPLE_NAMES:
            with self.subTest(example=name):
                case, r = self.run_example(name)
                want = [f[1] for f in case if f[0] == "closure"][0]
                checks = [f[1] for f in case if f[0] == "check"]
                if want == "INVALID":
                    self.assertTrue(checks, "an INVALID example names its check")
                    for c in checks:
                        self.assertInvalid(r, c)
                else:
                    self.assertEqual(self.assertValid(r)[1], want)
                for f in case:
                    if f[0] == "status":
                        self.assertEqual(self.status(r, f[1]), f[2], f)
                    elif f[0] == "uncounted":
                        self.assertEqual(r["uncounted"][f[1]][2], f[2], f)
                    elif f[0] == "old" and want != "INVALID":
                        self.assertNotEqual(self.status(r, f[1]), f[2], "still judged a pass: %r" % f)


if __name__ == "__main__":
    unittest.main()
