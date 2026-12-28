"""Tests of tools/coverage/closure_report.py against its contract tools/coverage/README.md (C.1-C.12).

The tool runs as a subprocess on the real model/bins.tsv (frozen, 939 bins) and on coverage files, receipt
lists and receipt files written to a temporary directory. Written 2026-11-19 by W4-N role 乙 before the tool.
Run (C.12):
  PYTHONDONTWRITEBYTECODE=1 tools/hostguard/hostguard.sh python3 -m unittest -v tools/coverage/tests/test_closure_report.py
"""
import hashlib
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[3]
TOOL = ROOT / "tools" / "coverage" / "closure_report.py"
BINS = ROOT / "model" / "bins.tsv"
FROZEN = "411378eca242e9710d2653915e9cd827894824b84396c9af75bc57038a852eef"  # README C.2 (S83, owner ruling 2026-12-11)


def load_bins():
    rows = []
    with open(BINS, encoding="utf-8") as f:
        lines = f.read().split("\n")
    for line in lines[1:]:
        if line:
            rows.append(line.split("\t"))
    return rows


BIN_ROWS = load_bins()
KIND = {r[0]: r[4] for r in BIN_ROWS}
HOW = {r[0]: r[3] for r in BIN_ROWS}
ORDER = [r[0] for r in BIN_ROWS]
ERROR_DIAG = ["BEG-062", "BEG-063", "BEG-081", "BEG-082", "PKTX-031", "PKTX-046", "PKTX-049", "PKTX-050",
              "PKRX-065", "PKRX-080", "DIAG-040"]


def ids_of(*kinds):
    return [i for i in ORDER if KIND[i] in kinds]


# Added 2026-12-02 (W6-C3): README C.14 makes the registry's bins FORMAL in every report; C.17 is the judge set of
# a passing rtl-sim file; C.21 makes only format-2 receipt lines close a FORMAL bin, one per property of props.tsv.
RECLASS = ("T-011", "LONG-010", "LAT-022")
KIND_EFF = {i: ("FORMAL" if i in RECLASS else k) for i, k in KIND.items()}
FULL_JUDGES = (("hostif-ref", "PASS"), ("t7-decode", "PASS"), ("replay", "PASS"))
# corrected 2026-12-03 (W6-C3 round 4; README C.27 and C.21/C.23 round 4: every report reads tools/coverage/variants.tsv, and an anchor reads env/versions.env; measured docs/plans/w6-c3/raw/local/r4-old-on-new-20261203.txt: 99 INVALID variants lines 'cannot be read'): the temporary --root also holds copies of these two files
PINNED = ("model/bins-reclass.tsv", "tools/coverage/props.tsv", "tools/coverage/held.tsv", "tools/coverage/variants.tsv",
          "env/versions.env")
PROPS = [l.split("\t") for l in (ROOT / "tools/coverage/props.tsv").read_text().split("\n")[1:] if l]
RECEIPTS2_HEADER = "id\tproperty\tmethod\tbound\tcommit\tdate\treceipt\tsha256\tresult_line\trtl"
R40 = "2" * 40


def eff_ids(*kinds):
    return [i for i in ORDER if KIND_EFF[i] in kinds]


def cov_text(run, source="lockstep", verdict="PASS", mismatches=0, compared=None, cycles=1000,
             judges=(("hostif-ref", "PASS"),), herr=(), declares=(), hits=(), meta=True, test=None,
             seed="-", build=(("FIFO_DEPTH", "8"),), model="419519a", design="d0", end=True, extra=()):
    """A coverage file per C.3. declares: (id, spec); hits: (id, label, seg, count, first)."""
    lines = ["protoemu-coverage 1", "run\t" + run, "test\t" + (test or "test-" + run), "seed\t" + seed,
             "source\t" + source]
    for name, value in build:
        lines.append("build\t%s\t%s" % (name, value))
    if source in ("lockstep", "model-only"):
        lines.append("model\t" + model)
    if source in ("lockstep", "rtl-sim"):
        lines.append("design\t" + design)
    lines.append("cycles\t%d" % cycles)
    if source == "lockstep":
        lines.append("compared\t%d" % (cycles if compared is None else compared))
        lines.append("mismatches\t%d" % mismatches)
    if source == "rtl-sim":
        for name, v in judges:
            lines.append("judge\t%s\t%s" % (name, v))
    lines.append("verdict\t" + verdict)
    for a, b in herr:
        lines.append("herr\t%s\t%s" % (a, b))
    lines.extend(extra)
    decl = list(declares)
    if meta and source != "rtl-sim" and not any(d[0] == "META-001" for d in decl):
        decl.insert(0, ("META-001", "none"))
    for i, spec in decl:
        lines.append("declare\t%s\t%s" % (i, spec))
    for h in hits:
        lines.append("hit\t%s\t%s\t%s\t%s\t%s" % tuple(h))
    if end is True:
        lines.append("end\t%d\t%d" % (len(decl), len(hits)))
    elif end:
        lines.append(end)
    return "\n".join(lines) + "\n"


def parse(out):
    lines = out.splitlines()
    rec = {"lines": lines, "bin": {}, "bin_order": [], "invalid": [], "open": {}, "formal_open": {},
           "excluded": {}, "conditional": [], "model_only": [], "uncounted": {}, "counts": {},
           "cand_b": [], "cand_e": [], "closure": [l for l in lines if l.startswith("CLOSURE")]}
    for l in lines:
        f = l.split("\t")
        t = f[0]
        if t == "BIN":
            rec["bin"][f[1]] = f
            rec["bin_order"].append(f[1])
        elif t == "INVALID":
            rec["invalid"].append(f)
        elif t == "OPEN":
            rec["open"][f[1]] = f
        elif t == "FORMAL-OPEN":
            rec["formal_open"][f[1]] = f
        elif t == "EXCLUDED":
            rec["excluded"][f[1]] = f
        elif t == "CONDITIONAL":
            rec["conditional"].append(f)
        elif t == "MODEL-ONLY":
            rec["model_only"].append(f)
        elif t == "UNCOUNTED":
            rec["uncounted"][f[1]] = f
        elif t == "COUNTS":
            rec["counts"][f[1]] = f
        elif t == "CANDIDATE-B":
            rec["cand_b"].append(f)
        elif t == "CANDIDATE-E":
            rec["cand_e"].append(f)
    return rec


class Base(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.tmp = pathlib.Path(self._td.name)
        self.n = 0
        # corrected 2026-12-02 (W6-C3; README C.14, C.21, C.22: the tool reads these fixed paths under --root;
        # measured docs/plans/w6-c3/raw/local/old-on-new-20261202.txt, 63 failures, 61 of them "reclass ... cannot
        # be read"): the temporary --root holds copies of the three pinned tables of the repository
        for rel in PINNED:
            d = self.tmp / rel
            d.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / rel, d)

    def tearDown(self):
        self._td.cleanup()

    def put(self, text, name=None, sub="runs"):
        self.n += 1
        d = self.tmp / sub
        d.mkdir(parents=True, exist_ok=True)
        p = d / (name or ("f%03d.cov" % self.n))
        with open(p, "w", encoding="ascii", newline="") as f:
            f.write(text)
        return p

    def receipts(self, rows, header="id\tproperty\tmethod\tbound\tcommit\tdate\treceipt", make_files=True):
        lines = [header]
        for r in rows:
            lines.append("\t".join(r))
            if make_files and len(r) >= 7:  # a short row (test of the field count) names no file
                p = self.tmp / r[6]
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text("receipt (test fixture)\n")
        p = self.tmp / "receipts.tsv"
        p.write_text("\n".join(lines) + "\n")
        return p

    def tool(self, *runs, receipts=None, bins=None, extra=(), root=None):
        cmd = [sys.executable, str(TOOL), "--root", str(root or self.tmp), "--bins", str(bins or BINS)]
        if receipts is not None:
            cmd += ["--receipts", str(receipts)]
        cmd += list(extra) + [str(r) for r in runs]
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=300,
                           env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        rec = parse(p.stdout)
        rec["rc"], rec["out"], rec["err"] = p.returncode, p.stdout, p.stderr
        return rec

    # assertion helpers -------------------------------------------------------------------------------
    def closure(self, r):
        self.assertEqual(len(r["closure"]), 1, "exactly one CLOSURE line (C.1)\n" + r["out"][-3000:] + r["err"])
        return r["closure"][0].split("\t")

    def assertInvalid(self, r, check):
        c = self.closure(r)
        self.assertEqual(c[1], "INVALID", r["out"][-3000:])
        self.assertEqual(r["rc"], 3)
        checks = [f[1] for f in r["invalid"]]
        self.assertIn(check, checks, "INVALID lines: %r" % r["invalid"])
        self.assertEqual(r["bin"], {}, "an INVALID report prints no BIN lines (C.6)")
        # C.6 addition (step 2): no VALIDITY line and no lists; errors=<n> counts the INVALID lines; each INVALID
        # line has 4 fields and a <path>:<line> location; CLOSURE is the last line.
        types = {l.split("\t")[0] for l in r["lines"]}
        for t in ("VALIDITY", "OPEN", "FORMAL-OPEN", "EXCLUDED", "CONDITIONAL", "MODEL-ONLY", "SUPPORT",
                  "UNCOUNTED", "COUNTS", "CANDIDATE-B", "CANDIDATE-E"):
            self.assertNotIn(t, types, "an INVALID report prints no %s line (C.6)" % t)
        self.assertEqual(c, ["CLOSURE", "INVALID", "errors=%d" % len(r["invalid"])])
        for f in r["invalid"]:
            self.assertEqual(len(f), 4, f)
            self.assertRegex(f[2], r"^(.+:[0-9]+|-:0)$", f)
        self.assertTrue(r["lines"][-1].startswith("CLOSURE\t"), r["lines"][-1:])

    def assertValid(self, r):
        c = self.closure(r)
        self.assertIn(c[1], ("COMPLETE", "INCOMPLETE"), "report not valid:\n" + "\n".join(
            "\t".join(f) for f in r["invalid"]) + r["err"][-2000:])
        self.assertIn("VALIDITY\tOK", r["lines"])
        # C.6 bins-once / R3: a valid report has exactly one BIN line per bins.tsv id, in bins.tsv order
        self.assertEqual(r["bin_order"], ORDER, "BIN lines are not one per id in bins.tsv order")
        return c

    def status(self, r, i):
        return r["bin"][i][3]


# ------------------------------------------------------------------------------------------------------
class T00ExitCodes(Base):
    """W4 plan §4 通则: every non-complete outcome must give a non-zero rc (C.11)."""

    def test_incomplete_rc1(self):
        r = self.tool(self.put(cov_text("r1")))
        self.assertEqual(self.closure(r)[1], "INCOMPLETE")
        self.assertEqual(r["rc"], 1)

    def test_invalid_rc3(self):
        r = self.tool(self.put(cov_text("r1", hits=[("META-001", "-", "cmp", 1, 5)])))
        self.assertEqual(self.closure(r)[1], "INVALID")
        self.assertEqual(r["rc"], 3)

    def test_usage_rc2_without_closure_line(self):
        r = self.tool(self.put(cov_text("r1")), extra=["--no-such-option"])
        self.assertEqual(r["rc"], 2)
        self.assertEqual(r["closure"], [])

    def test_empty_runset_invalid(self):
        r = self.tool()
        self.assertInvalid(r, "runset")


class T01Bins(Base):
    def test_header_lines_and_hash_match(self):
        r = self.tool(self.put(cov_text("r1")))
        self.assertValid(r)
        self.assertEqual(r["lines"][0], "COVERAGE-REPORT\tprotoemu-coverage-report 1")
        tool_sha = hashlib.sha256(TOOL.read_bytes()).hexdigest()
        self.assertIn("TOOL\tsha256=" + tool_sha, r["lines"])
        b = [l for l in r["lines"] if l.startswith("BINS\t")]
        self.assertEqual(len(b), 1)
        f = b[0].split("\t")
        self.assertEqual(f[2:], ["sha256=" + FROZEN, "frozen=" + FROZEN, "match", "bins=939"])

    def test_one_bin_line_per_id_in_order(self):
        r = self.tool(self.put(cov_text("r1")))
        self.assertValid(r)
        self.assertEqual(r["bin_order"], ORDER)
        self.assertEqual(len(r["bin_order"]), 939)
        for i in ORDER:
            f = r["bin"][i]
            self.assertEqual(len(f), 11, f)
            self.assertEqual(f[2], KIND_EFF[i])  # corrected 2026-12-02 (W6-C3, measured docs/plans/w6-c3/raw/local/probe-old-20261202.txt): kind after the registry (C.14)
            self.assertTrue(f[10].startswith("uncounted="), f)

    def copy_bins(self, edit):
        text = BINS.read_text(encoding="utf-8")
        p = self.tmp / "bins-copy.tsv"
        p.write_text(edit(text), encoding="utf-8")
        return p

    def test_hash_mismatch_invalid(self):
        p = self.copy_bins(lambda t: t.replace("Deliberately unreachable", "Deliberately  unreachable", 1))
        r = self.tool(self.put(cov_text("r1")), bins=p)
        self.assertInvalid(r, "bins-hash")
        b = [l for l in r["lines"] if l.startswith("BINS\t")][0].split("\t")
        self.assertEqual(b[4], "MISMATCH")

    def test_duplicate_id_invalid(self):
        lines = BINS.read_text(encoding="utf-8").split("\n")
        p = self.tmp / "dup.tsv"
        p.write_text("\n".join(lines[:3] + [lines[2]] + lines[3:]), encoding="utf-8")
        r = self.tool(self.put(cov_text("r1")), bins=p)
        self.assertInvalid(r, "bins-once")

    def test_bad_kind_invalid(self):
        p = self.copy_bins(lambda t: t.replace("\tSIM\n", "\tSIMX\n", 1))
        r = self.tool(self.put(cov_text("r1")), bins=p)
        self.assertInvalid(r, "bins-format")

    def test_meta_missing_invalid(self):
        p = self.copy_bins(lambda t: "\n".join(l for l in t.split("\n") if not l.startswith("META-001\t")))
        r = self.tool(self.put(cov_text("r1", meta=False)), bins=p)
        self.assertInvalid(r, "bins-format")

    def test_bad_header_invalid(self):
        p = self.copy_bins(lambda t: t.replace("how reached", "how_reached", 1))
        r = self.tool(self.put(cov_text("r1")), bins=p)
        self.assertInvalid(r, "bins-format")

    def test_bad_utf8_invalid(self):
        # README C.2 correction (step 2): strict UTF-8, no CR, LF at the end of the last line
        raw = BINS.read_bytes()
        cases = {"bad-utf8": raw.replace("λ".encode("utf-8"), b"\xce", 1),
                 "latin1-byte": raw.replace(b"Deliberately", b"Deliberat\xe9ly", 1),
                 "crlf": raw.replace(b"\n", b"\r\n"),
                 "no-final-lf": raw.rstrip(b"\n"),
                 "control-byte": raw.replace(b"Deliberately", b"Deliberately\x07", 1)}
        for name, data in cases.items():
            with self.subTest(name=name):
                p = self.tmp / ("bins-%s.tsv" % name)
                p.write_bytes(data)
                r = self.tool(self.put(cov_text("r-" + name)), bins=p)
                self.assertInvalid(r, "bins-format")

    def test_missing_bins_file_invalid(self):
        r = self.tool(self.put(cov_text("r1")), bins=self.tmp / "nope.tsv")
        self.assertInvalid(r, "read")


class T02SimCases(Base):
    def test_closed_open_missing(self):
        f = self.put(cov_text("r1", declares=[("DEC-003", "list:A,B,C"), ("DEC-004", "list:A,B,C")],
                              hits=[("DEC-003", "A", "cmp", 2, 10), ("DEC-003", "B", "cmp", 1, 11),
                                    ("DEC-003", "C", "cmp", 1, 12), ("DEC-004", "B", "cmp", 4, 20)]))
        r = self.tool(f)
        c = self.assertValid(r)
        self.assertEqual(c[1], "INCOMPLETE")
        b3, b4 = r["bin"]["DEC-003"], r["bin"]["DEC-004"]
        self.assertEqual(b3[3:6], ["CLOSED", "3/3", "4"])
        self.assertEqual(b4[3:6], ["OPEN", "1/3", "4"])
        self.assertEqual(r["open"]["DEC-004"][2:], ["SIM", "1/3", "missing=A,C"])
        self.assertNotIn("DEC-003", r["open"])

    def test_none_case(self):
        r = self.tool(self.put(cov_text("r1", declares=[("DEC-005", "none")], hits=[("DEC-005", "-", "cmp", 1, 3)])))
        self.assertValid(r)
        self.assertEqual(r["bin"]["DEC-005"][3:5], ["CLOSED", "1/1"])

    def test_hex_range_missing_runs(self):
        hits = [("DEC-003", "0x%02X" % v, "cmp", 1, v) for v in range(16) if v not in (3, 4, 5, 15)]
        r = self.tool(self.put(cov_text("r1", declares=[("DEC-003", "range:0x00..0x0F")], hits=hits)))
        self.assertValid(r)
        self.assertEqual(r["bin"]["DEC-003"][3:5], ["OPEN", "12/16"])
        self.assertEqual(r["open"]["DEC-003"][4], "missing=0x03..0x05,0x0F")

    def test_decimal_range(self):
        hits = [("DEC-003", str(v), "cmp", 1, v) for v in range(1, 17)]
        r = self.tool(self.put(cov_text("r1", declares=[("DEC-003", "range:1..16")], hits=hits)))
        self.assertValid(r)
        self.assertEqual(r["bin"]["DEC-003"][3:5], ["CLOSED", "16/16"])

    def test_noncanonical_labels_invalid(self):
        for spec, label in (("range:0x00..0x0F", "0x0a"), ("range:0x00..0x0F", "0x00A"), ("range:0x00..0x0F", "10"),
                            ("range:1..16", "01"), ("range:1..16", "17"), ("list:A,B", "a")):
            with self.subTest(spec=spec, label=label):
                r = self.tool(self.put(cov_text("r-" + label, declares=[("DEC-003", spec)],
                                                hits=[("DEC-003", label, "cmp", 1, 1)])))
                self.assertInvalid(r, "unknown-case")

    def test_undeclared_bin_open_no_predicate(self):
        r = self.tool(self.put(cov_text("r1")))
        self.assertValid(r)
        self.assertEqual(r["bin"]["DEC-003"][3:6], ["OPEN", "0/?", "0"])
        self.assertEqual(r["open"]["DEC-003"][4], "missing=(no predicate declared)")

    def test_meta_open(self):
        r = self.tool(self.put(cov_text("r1")))
        self.assertValid(r)
        self.assertEqual(r["bin"]["META-001"][2:5], ["UNREACH", "OPEN", "0/1"])


class T03CountingR1(Base):
    D = [("DEC-003", "none")]
    H = [("DEC-003", "-", "cmp", 7, 9)]

    def test_passing_lockstep_counts(self):
        r = self.tool(self.put(cov_text("r1", declares=self.D, hits=self.H)))
        self.assertValid(r)
        self.assertEqual(r["bin"]["DEC-003"][3], "CLOSED")
        self.assertEqual(r["bin"]["DEC-003"][10], "uncounted=0")
        self.assertIn("UNCOUNTED\tnone", r["lines"])

    def test_failing_runs_not_counted(self):
        cases = [dict(verdict="FAIL"), dict(verdict="PASS", mismatches=1), dict(verdict="PASS", compared=0),
                 dict(verdict="INVALID"), dict(verdict="ERROR")]
        for kw in cases:
            with self.subTest(**kw):
                r = self.tool(self.put(cov_text("r1", declares=self.D, hits=self.H, **kw)))
                self.assertValid(r)
                b = r["bin"]["DEC-003"]
                self.assertEqual(b[3:6], ["OPEN", "0/1", "0"])
                self.assertEqual(b[6], "-")
                self.assertEqual(b[10], "uncounted=7")
                u = r["uncounted"]["r1"]
                self.assertTrue(u[2].startswith("failing:"), u)
                self.assertEqual(u[3:], ["lines=1", "count=7"])
                run = [l.split("\t") for l in r["lines"] if l.startswith("RUN\t")][0]
                self.assertIn("failing", run)

    def test_failing_reason_text(self):
        r = self.tool(self.put(cov_text("r1", declares=self.D, hits=self.H, verdict="PASS", mismatches=1)))
        self.assertValid(r)
        self.assertEqual(r["uncounted"]["r1"][2], "failing:mismatches=1")

    def test_sim_not_from_model_only_or_unc(self):
        for src, seg in (("model-only", "cmp"), ("lockstep", "unc")):
            with self.subTest(src=src, seg=seg):
                r = self.tool(self.put(cov_text("r1", source=src, declares=self.D,
                                                hits=[("DEC-003", "-", seg, 2, 4)])))
                self.assertValid(r)
                self.assertEqual(r["bin"]["DEC-003"][3], "OPEN")
                self.assertEqual(r["bin"]["DEC-003"][10], "uncounted=2")
                self.assertEqual(r["uncounted"]["r1"][2], "passing:not-taken")

    def test_sim_not_from_rtl_sim(self):
        r = self.tool(self.put(cov_text("r1", source="rtl-sim", declares=self.D, hits=self.H, judges=FULL_JUDGES)))
        self.assertInvalid(r, "declare-source")  # corrected 2026-12-02 (W6-C3, measured docs/plans/w6-c3/raw/local/probe-old-20261202.txt): an rtl-sim file may not declare a SIM bin

    def test_runset_line(self):
        a = self.put(cov_text("ra", declares=self.D, hits=self.H))
        b = self.put(cov_text("rb", verdict="FAIL"))
        r = self.tool(a, b)
        self.assertValid(r)
        self.assertIn("RUNSET\truns=2\tpassing=1\tfailing=1", r["lines"])
        runs = [l.split("\t") for l in r["lines"] if l.startswith("RUN\t")]
        self.assertEqual([x[1] for x in runs], ["ra", "rb"])
        sha = hashlib.sha256(a.read_bytes()).hexdigest()
        self.assertIn("sha256=" + sha, runs[0])
        self.assertIn("file=" + str(a), runs[0])


class T04Variant(Base):
    def test_rtl_mark(self):
        r = self.tool(self.put(cov_text("r1", declares=[("FIFO-014", "none")], hits=[("FIFO-014", "-", "cmp", 1, 1)])))
        self.assertValid(r)
        self.assertEqual(r["bin"]["FIFO-014"][3], "CLOSED")
        self.assertEqual(r["bin"]["FIFO-014"][9], "RTL")
        self.assertIn("MODEL-ONLY\tnone", r["lines"])

    def test_model_only_mark(self):
        r = self.tool(self.put(cov_text("m1", source="model-only", declares=[("CFG-032", "none")],
                                        hits=[("CFG-032", "-", "cmp", 1, 1)])))
        self.assertValid(r)
        self.assertEqual(r["bin"]["CFG-032"][3], "CLOSED")
        self.assertEqual(r["bin"]["CFG-032"][9], "model only")
        mo = [f for f in r["model_only"] if f[1] != "none"]
        self.assertEqual([f[1] for f in mo], ["CFG-032"])

    def test_mixed_cases_model_only(self):
        d = [("CFG-038", "list:A,B")]
        a = self.put(cov_text("l1", declares=d, hits=[("CFG-038", "A", "cmp", 1, 1)]))
        b = self.put(cov_text("m1", source="model-only", declares=d, hits=[("CFG-038", "B", "cmp", 1, 1)]))
        r = self.tool(a, b)
        self.assertValid(r)
        self.assertEqual(r["bin"]["CFG-038"][3:5], ["CLOSED", "2/2"])
        self.assertEqual(r["bin"]["CFG-038"][9], "model only")

    def test_open_variant_mark_dash(self):
        r = self.tool(self.put(cov_text("r1", declares=[("FIFO-014", "list:A,B")], hits=[("FIFO-014", "A", "cmp", 1, 1)])))
        self.assertValid(r)
        self.assertEqual(r["bin"]["FIFO-014"][3], "OPEN")
        self.assertEqual(r["bin"]["FIFO-014"][9], "-")


class T05SimOut(Base):
    D = [("HIF-001", "none")]
    H = [("HIF-001", "-", "cmp", 1, 100)]

    def test_judges_green_counts(self):
        r = self.tool(self.put(cov_text("h1", source="rtl-sim", declares=self.D, hits=self.H,
                                        judges=FULL_JUDGES)))  # corrected 2026-12-02 (W6-C3, measured docs/plans/w6-c3/raw/local/probe-old-20261202.txt): the C.17 judge set
        self.assertValid(r)
        self.assertEqual(r["bin"]["HIF-001"][3], "CLOSED")

    def test_one_judge_fail(self):
        r = self.tool(self.put(cov_text("h1", source="rtl-sim", declares=self.D, hits=self.H,
                                        judges=(("hostif-ref", "PASS"), ("t7-decode", "FAIL"), ("replay", "PASS")))))
        self.assertValid(r)  # corrected 2026-12-02 (W6-C3, measured docs/plans/w6-c3/raw/local/probe-old-20261202.txt): the C.17 judge names
        self.assertEqual(r["bin"]["HIF-001"][3], "OPEN")
        self.assertEqual(r["uncounted"]["h1"][2], "failing:judge=t7-decode:FAIL")

    def test_not_from_lockstep(self):
        r = self.tool(self.put(cov_text("l1", declares=self.D, hits=self.H)))
        self.assertInvalid(r, "declare-source")  # corrected 2026-12-02 (W6-C3, measured docs/plans/w6-c3/raw/local/probe-old-20261202.txt): a lockstep file may not declare a SIM-OUT bin

    def test_rtl_sim_needs_no_meta(self):
        r = self.tool(self.put(cov_text("h1", source="rtl-sim", meta=False)))
        self.assertValid(r)


class T06DiagHostError(Base):
    def test_diag_model_only_and_unc(self):
        a = self.put(cov_text("m1", source="model-only", declares=[("DIAG-001", "none")],
                              hits=[("DIAG-001", "-", "cmp", 1, 1)]))
        b = self.put(cov_text("l1", declares=[("DIAG-002", "none")], hits=[("DIAG-002", "-", "unc", 1, 1)]))
        r = self.tool(a, b)
        self.assertValid(r)
        self.assertEqual(r["bin"]["DIAG-001"][3], "CLOSED")
        self.assertEqual(r["bin"]["DIAG-002"][3], "CLOSED")

    def test_diag_not_from_rtl_sim(self):
        r = self.tool(self.put(cov_text("h1", source="rtl-sim", declares=[("DIAG-001", "none")],
                                        hits=[("DIAG-001", "-", "cmp", 1, 1)], judges=FULL_JUDGES)))
        self.assertInvalid(r, "declare-source")  # corrected 2026-12-02 (W6-C3, measured docs/plans/w6-c3/raw/local/probe-old-20261202.txt): an rtl-sim file may not declare a DIAG bin

    def test_herr_window_rule(self):
        d = [("PKTX-031", "list:SYNC,DATA"), ("DIAG-001", "none"), ("DEC-003", "none"), ("RUN-049", "none")]
        hits = [("PKTX-031", "SYNC", "herr", 1, 120), ("PKTX-031", "DATA", "herr", 1, 130),
                ("DIAG-001", "-", "herr", 1, 125), ("DEC-003", "-", "herr", 1, 126), ("RUN-049", "-", "cmp", 1, 300)]
        for src in ("model-only", "lockstep"):
            with self.subTest(src=src):
                r = self.tool(self.put(cov_text("x-" + src, source=src, declares=d, hits=hits, herr=[(100, 200)])))
                self.assertValid(r)
                self.assertEqual(r["bin"]["PKTX-031"][3:5], ["CLOSED", "2/2"])
                self.assertEqual(r["bin"]["DIAG-001"][3], "OPEN")
                self.assertEqual(r["bin"]["DEC-003"][3], "OPEN")
                self.assertEqual(r["bin"]["RUN-049"][3], "CLOSED" if src == "lockstep" else "OPEN")

    def test_herr_end_window(self):
        r = self.tool(self.put(cov_text("m1", source="model-only", declares=[("DIAG-040", "none")],
                                        hits=[("DIAG-040", "-", "herr", 1, 999)], herr=[(900, "end")])))
        self.assertValid(r)
        self.assertEqual(r["bin"]["DIAG-040"][3], "CLOSED")

    def test_herr_format_errors(self):
        bad = [
            dict(source="model-only", herr=[(100, 200)], hits=[("PKTX-031", "SYNC", "herr", 1, 99)]),
            dict(source="model-only", herr=[(100, 200)], hits=[("PKTX-031", "SYNC", "cmp", 1, 150)]),
            dict(source="lockstep", herr=[(100, 200)], hits=[("PKTX-031", "SYNC", "unc", 1, 100)]),
            dict(source="model-only", herr=[(100, 200), (150, 250)], hits=[]),
            dict(source="model-only", herr=[(200, 100)], hits=[]),
            dict(source="model-only", herr=[(100, 1001)], hits=[]),
            dict(source="model-only", herr=[], hits=[("PKTX-031", "SYNC", "herr", 1, 5)]),
            dict(source="model-only", herr=[], hits=[("PKTX-031", "SYNC", "unc", 1, 5)]),
        ]
        for i, kw in enumerate(bad):
            with self.subTest(i=i):
                r = self.tool(self.put(cov_text("b%d" % i, declares=[("PKTX-031", "list:SYNC")], **kw)))
                self.assertInvalid(r, "format")

    def test_herr_not_in_rtl_sim(self):
        r = self.tool(self.put(cov_text("h1", source="rtl-sim", herr=[(1, 2)])))
        self.assertInvalid(r, "format")


class T07Formal(Base):
    def test_statuses_and_cells(self):
        rec = self.receipts([
            ("RUN-036", "halted-OP lemma", "k-induction", "unbounded", "abc1234", "2026-11-19", "proofs/run036.txt"),
            ("PIN-009", "invariant I2", "BMC", "depth=40", "abc1234", "2026-11-19", "proofs/pin009.txt"),
            ("LONG-008", "lemma L9", "BMC", "depth=30", "def5678", "2026-11-18", "proofs/l9-bmc.txt"),
            ("LONG-008", "lemma L9", "k-induction", "unbounded", "def5678", "2026-11-19", "proofs/l9.txt"),
            ("T-011", "P1 support", "k-induction", "unbounded", "abc1234", "2026-11-19", "proofs/p1.txt"),
        ])
        r = self.tool(self.put(cov_text("r1")), receipts=rec)
        self.assertValid(r)
        # corrected 2026-12-02 (W6-C3, measured docs/plans/w6-c3/raw/local/probe-old-20261202.txt): C.21, a format-1
        # line never closes a bin (RUN-036, LONG-008 FORMAL-OPEN); C.14, T-011 is FORMAL with its line in the cell
        self.assertEqual(r["bin"]["RUN-036"][3], "FORMAL-OPEN")
        self.assertEqual(r["bin"]["RUN-036"][4:6], ["-", "-"])
        self.assertEqual(r["bin"]["RUN-036"][7], "proofs/run036.txt@abc1234:unbounded:2026-11-19:k-induction")
        self.assertEqual(r["bin"]["LONG-008"][3], "FORMAL-OPEN")
        self.assertEqual(r["bin"]["LONG-008"][7], "proofs/l9-bmc.txt@def5678:depth=30:2026-11-18:BMC ; "
                                                  "proofs/l9.txt@def5678:unbounded:2026-11-19:k-induction")
        self.assertEqual(r["bin"]["PIN-009"][3], "FORMAL-OPEN")
        self.assertIn("PIN-009", r["formal_open"])
        self.assertEqual(r["bin"]["PIN-034"][3], "FORMAL-OPEN")
        self.assertEqual(r["bin"]["PIN-034"][7], "-")
        self.assertEqual(r["formal_open"]["PIN-034"][2], "none")
        self.assertEqual(r["bin"]["T-011"][2:4], ["FORMAL", "FORMAL-OPEN"])
        self.assertEqual(r["bin"]["T-011"][7], "proofs/p1.txt@abc1234:unbounded:2026-11-19:k-induction")
        self.assertEqual(r["bin"]["T-011"][9], "reclass:SIM")
        self.assertIn("RECEIPTS\t%s\tsha256=%s\tlines=5" % (rec, hashlib.sha256(rec.read_bytes()).hexdigest()),
                      r["lines"])
        self.assertIn("formal_open=7", self.closure(r))

    def test_no_receipts(self):
        r = self.tool(self.put(cov_text("r1")))
        self.assertValid(r)
        self.assertIn("RECEIPTS\tnone", r["lines"])
        for i in ("RUN-036", "PIN-009", "PIN-034", "LONG-008"):
            self.assertEqual(r["bin"][i][3], "FORMAL-OPEN")

    def test_receipt_errors(self):
        ok = ("RUN-036", "p", "k-induction", "unbounded", "abc1234", "2026-11-19", "proofs/a.txt")
        cases = {
            "missing-file": dict(rows=[ok], make_files=False),
            "unknown-id": dict(rows=[("XXX-999",) + ok[1:]]),
            "bad-header": dict(rows=[ok], header="id\tproperty\tmethod\tbound\tcommit\tdate"),
            "bad-bound": dict(rows=[ok[:3] + ("forever",) + ok[4:]]),
            "bad-commit": dict(rows=[ok[:4] + ("XYZ",) + ok[5:]]),
            "bad-date": dict(rows=[ok[:5] + ("19.11.2026",) + ok[6:]]),
            "short-line": dict(rows=[ok[:6]]),
        }
        for name, kw in cases.items():
            with self.subTest(name=name):
                rec = self.receipts(**kw)
                r = self.tool(self.put(cov_text("r-" + name)), receipts=rec)
                self.assertInvalid(r, "receipts")


class T08Excl(Base):
    def test_excluded_reason_and_list(self):
        r = self.tool(self.put(cov_text("r1", declares=[("DEC-038", "none")], hits=[("DEC-038", "-", "cmp", 1, 1)])))
        # corrected 2026-12-02 (W6-C3, measured docs/plans/w6-c3/raw/local/probe-old-20261202.txt): C.6
        # declare-source, a declare of an EXCL bin is INVALID (was: valid, its hit uncounted=1); the statuses and
        # reasons are checked on a run set without that declare
        self.assertInvalid(r, "declare-source")
        r = self.tool(self.put(cov_text("r2")))
        self.assertValid(r)
        for i in ("DEC-038", "CFG-023", "CFG-040"):
            self.assertEqual(r["bin"][i][3], "EXCLUDED")
            self.assertEqual(r["bin"][i][8], HOW[i])
            self.assertEqual(r["excluded"][i][2], HOW[i])
        self.assertEqual(r["bin"]["DEC-038"][10], "uncounted=0")
        self.assertEqual(list(r["excluded"]), ["DEC-038", "CFG-023", "CFG-040"])


class T09Meta(Base):
    def test_meta_hit_invalid_any_run(self):
        variants = [dict(), dict(verdict="FAIL"), dict(mismatches=3),
                    dict(source="model-only"), dict(source="lockstep", hits_seg="unc"),
                    dict(source="model-only", herr=[(0, 50)], hits_seg="herr")]
        for i, kw in enumerate(variants):
            seg = kw.pop("hits_seg", "cmp")
            with self.subTest(i=i):
                r = self.tool(self.put(cov_text("m%d" % i, hits=[("META-001", "-", seg, 1, 7)], **kw)))
                self.assertInvalid(r, "meta-hit")

    def test_meta_hit_in_rtl_sim_invalid(self):
        r = self.tool(self.put(cov_text("h1", source="rtl-sim", declares=[("META-001", "none")],
                                        hits=[("META-001", "-", "cmp", 1, 7)])))
        self.assertInvalid(r, "meta-hit")

    def test_meta_hit_in_one_of_many(self):
        good = self.put(cov_text("a1"))
        bad = self.put(cov_text("a2", verdict="FAIL", hits=[("META-001", "-", "cmp", 1, 7)]))
        r = self.tool(good, bad)
        self.assertInvalid(r, "meta-hit")

    def test_meta_must_be_declared_model_side(self):
        for src in ("lockstep", "model-only"):
            with self.subTest(src=src):
                r = self.tool(self.put(cov_text("n-" + src, source=src, meta=False)))
                self.assertInvalid(r, "meta-declared")


class T10UnknownIdCase(Base):
    def test_unknown_id_in_declare(self):
        r = self.tool(self.put(cov_text("r1", declares=[("XXX-999", "none")])))
        self.assertInvalid(r, "unknown-id")

    def test_unknown_id_in_hit(self):
        r = self.tool(self.put(cov_text("r1", declares=[("DEC-003", "none")],
                                        hits=[("DEC-999", "-", "cmp", 1, 1)])))
        self.assertInvalid(r, "unknown-id")

    def test_label_not_declared(self):
        r = self.tool(self.put(cov_text("r1", declares=[("PKTX-031", "list:SYNC,DATA")],
                                        hits=[("PKTX-031", "EOP", "cmp", 1, 1)])))
        self.assertInvalid(r, "unknown-case")

    def test_hit_without_declare(self):
        r = self.tool(self.put(cov_text("r1", hits=[("DEC-003", "-", "cmp", 1, 1)])))
        self.assertInvalid(r, "unknown-case")

    def test_declare_in_other_file_does_not_help(self):
        a = self.put(cov_text("a1", declares=[("DEC-003", "none")]))
        b = self.put(cov_text("a2", hits=[("DEC-003", "-", "cmp", 1, 1)]))
        r = self.tool(a, b)
        self.assertInvalid(r, "unknown-case")

    def test_declare_differs(self):
        a = self.put(cov_text("a1", declares=[("DEC-003", "list:A,B")]))
        b = self.put(cov_text("a2", declares=[("DEC-003", "list:A,B,C")]))
        r = self.tool(a, b)
        self.assertInvalid(r, "declare-differs")

    def test_same_declare_ok(self):
        a = self.put(cov_text("a1", declares=[("DEC-003", "list:A,B")], hits=[("DEC-003", "A", "cmp", 1, 1)]))
        b = self.put(cov_text("a2", declares=[("DEC-003", "list:A,B")], hits=[("DEC-003", "B", "cmp", 1, 1)]))
        r = self.tool(a, b)
        self.assertValid(r)
        self.assertEqual(r["bin"]["DEC-003"][3:5], ["CLOSED", "2/2"])


class T11Format(Base):
    def bad(self, text, check="format"):
        r = self.tool(self.put(text))
        self.assertInvalid(r, check)
        return r

    def test_good_baseline(self):
        r = self.tool(self.put(cov_text("g1", declares=[("DEC-003", "none")], hits=[("DEC-003", "-", "cmp", 1, 1)])))
        self.assertValid(r)

    def test_comments_allowed(self):
        t = cov_text("g1", declares=[("DEC-003", "none")], hits=[("DEC-003", "-", "cmp", 1, 1)])
        lines = t.split("\n")
        lines.insert(3, "# a comment")
        lines.insert(len(lines) - 2, "# another")
        r = self.tool(self.put("\n".join(lines)))
        self.assertValid(r)

    def test_format_errors(self):
        base = cov_text("b", declares=[("DEC-003", "none")], hits=[("DEC-003", "-", "cmp", 1, 1)])
        L = base.rstrip("\n").split("\n")

        def j(lines):
            return "\n".join(lines) + "\n"

        cases = {
            "magic": j(["protoemu-coverage 2"] + L[1:]),
            "no-end": j(L[:-1]),
            "end-count": j(L[:-1] + ["end\t2\t2"]),
            "end-not-last": j(L[:-1] + ["end\t2\t1", "hit\tDEC-003\t-\tunc\t1\t2"]),
            "unknown-key": j(L[:2] + ["color\tblue"] + L[2:]),
            "dup-key": j(L[:2] + ["test\tagain"] + L[2:]),
            "missing-verdict": j([l for l in L if not l.startswith("verdict\t")]),
            "missing-cycles": j([l for l in L if not l.startswith("cycles\t")]),
            "missing-model": j([l for l in L if not l.startswith("model\t")]),
            "bad-source": j([l if not l.startswith("source\t") else "source\tcosim" for l in L]),
            "bad-verdict": j([l if not l.startswith("verdict\t") else "verdict\tOK" for l in L]),
            "header-after-declare": j([l for l in L if not l.startswith("verdict\t")][:-2] + ["verdict\tPASS"] + L[-2:]),
            "declare-after-hit": j(L[:-1] + ["declare\tDEC-004\tnone", "end\t3\t1"]),
            "dup-declare": j(L[:-2] + ["declare\tDEC-003\tnone"] + L[-2:-1] + ["end\t3\t1"]),
            "dup-hit": j(L[:-1] + ["hit\tDEC-003\t-\tcmp\t2\t3", "end\t2\t2"]),
            "count-zero": j(L[:-2] + ["hit\tDEC-003\t-\tcmp\t0\t1", "end\t2\t1"]),
            "first-ge-cycles": j(L[:-2] + ["hit\tDEC-003\t-\tcmp\t1\t1000", "end\t2\t1"]),
            "leading-zero": j(L[:-2] + ["hit\tDEC-003\t-\tcmp\t01\t1", "end\t2\t1"]),
            "bad-seg": j(L[:-2] + ["hit\tDEC-003\t-\tall\t1\t1", "end\t2\t1"]),
            "short-hit": j(L[:-2] + ["hit\tDEC-003\t-\tcmp\t1", "end\t2\t1"]),
            "empty-field": j(L[:2] + ["test\t"] + [l for l in L[2:] if not l.startswith("test\t")]),
            "space-in-field": j([l if not l.startswith("test\t") else "test\tmy test" for l in L]),
            "empty-line": j(L[:3] + [""] + L[3:]),
            "crlf": base.replace("\n", "\r\n"),
            "bad-run-id": j([l if not l.startswith("run\t") else "run\tr/1" for l in L]),
            "bad-casespec": j([l if not l.startswith("declare\tDEC-003") else "declare\tDEC-003\tcases:A" for l in L]),
            "empty-list": j([l if not l.startswith("declare\tDEC-003") else "declare\tDEC-003\tlist:" for l in L]),
            "dup-label": j([l if not l.startswith("declare\tDEC-003") else "declare\tDEC-003\tlist:A,A" for l in L]),
            "range-reversed": j([l if not l.startswith("declare\tDEC-003") else "declare\tDEC-003\trange:5..1" for l in L]),
            "range-width": j([l if not l.startswith("declare\tDEC-003") else "declare\tDEC-003\trange:0x0..0xFF" for l in L]),
            "range-lowerhex": j([l if not l.startswith("declare\tDEC-003") else "declare\tDEC-003\trange:0x00..0xff" for l in L]),
            "mismatches-in-model-only": cov_text("b", source="model-only", extra=["mismatches\t0"]),
            "judge-in-lockstep": cov_text("b", extra=["judge\tx\tPASS"]),
            "no-judge-rtl-sim": cov_text("b", source="rtl-sim", judges=()),
            "bad-judge": cov_text("b", source="rtl-sim", judges=(("x", "GREEN"),)),
            "dup-judge": cov_text("b", source="rtl-sim", judges=(("x", "PASS"), ("x", "PASS"))),
            "dup-build": cov_text("b", build=(("A", "1"), ("A", "2"))),
            "compared-gt-cycles": cov_text("b", compared=1001),
            "cycles-zero": cov_text("b", cycles=0),
        }
        for name, text in cases.items():
            with self.subTest(name=name):
                self.bad(text)

    def test_duplicate_run_id(self):
        a = self.put(cov_text("same"))
        b = self.put(cov_text("same"))
        r = self.tool(a, b)
        self.assertInvalid(r, "runset")

    def test_unreadable_path(self):
        r = self.tool(self.tmp / "no-such.cov")
        self.assertInvalid(r, "read")

    def test_empty_directory(self):
        d = self.tmp / "emptydir"
        d.mkdir()
        (d / "notes.txt").write_text("not a coverage file\n")
        r = self.tool(d)
        self.assertInvalid(r, "read")

    def test_directory_reads_cov_files(self):
        self.put(cov_text("z1", declares=[("DEC-003", "none")], hits=[("DEC-003", "-", "cmp", 1, 1)]), "b.cov", "dir")
        self.put(cov_text("a1"), "a.cov", "dir")
        self.put("garbage\n", "c.txt", "dir")
        r = self.tool(self.tmp / "dir")
        self.assertValid(r)
        self.assertIn("RUNSET\truns=2\tpassing=2\tfailing=0", r["lines"])
        self.assertEqual(r["bin"]["DEC-003"][3], "CLOSED")


class T12FirstHit(Base):
    def test_first_counted_hit_and_sum(self):
        d = [("DEC-003", "list:A,B")]
        b = self.put(cov_text("run-b", test="tb", seed="11", declares=d,
                              hits=[("DEC-003", "A", "cmp", 2, 5), ("DEC-003", "B", "cmp", 1, 6)]))
        a = self.put(cov_text("run-a", test="ta", seed="22", declares=d,
                              hits=[("DEC-003", "A", "cmp", 3, 70), ("DEC-003", "B", "cmp", 4, 50)]))
        f = self.put(cov_text("run-0", verdict="FAIL", declares=d, hits=[("DEC-003", "A", "cmp", 9, 1)]))
        r = self.tool(b, a, f)
        self.assertValid(r)
        x = r["bin"]["DEC-003"]
        self.assertEqual(x[3:6], ["CLOSED", "2/2", "10"])
        self.assertEqual(x[6], "run=run-a test=ta seed=22 cycle=50")
        self.assertEqual(x[10], "uncounted=9")


class T13Verdict(Base):
    def full_set(self, drop=None, receipts_bound="unbounded"):
        # corrected 2026-12-02 (W6-C3, measured docs/plans/w6-c3/raw/local/probe-old-20261202.txt): the lockstep
        # file declares the SIM, DIAG, VARIANT bins after the registry (C.14, C.6 declare-source), the rtl-sim file
        # has the C.17 judge set, and the receipts are format 2, one per property of props.tsv (C.21)
        model_side = [i for i in eff_ids("SIM", "DIAG", "VARIANT") if i != drop]
        lk = self.put(cov_text("full-lockstep", cycles=10 ** 6, declares=[(i, "none") for i in eff_ids("SIM", "DIAG", "VARIANT")],
                               hits=[(i, "-", "cmp", 1, k) for k, i in enumerate(model_side)]))
        so = [i for i in ids_of("SIM-OUT") if i != drop]
        rs = self.put(cov_text("full-rtl", source="rtl-sim", cycles=10 ** 6, judges=FULL_JUDGES,
                               declares=[(i, "none") for i in ids_of("SIM-OUT")],
                               hits=[(i, "-", "cmp", 1, k) for k, i in enumerate(so)]))
        # corrected 2026-12-03 (W6-C3 round 4; README C.18-C.21, C.23 round 4 (review H1, H2, M3, M5; ruling W6-64 X1); measured docs/plans/w6-c3/raw/local/r4-old-on-new-20261203.txt: the old suites fail on the round-4 tool for the old fixture forms): each receipt is the raw output of a build-machine run (C.21 round 4: docs/plans/<P>/raw/<name>, its
        # staged-commit line, one PROOF line, the bm-run line, its bm-runs.txt line; commit = the staged commit)
        sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
        import r4forms as G
        lines, recs = [RECEIPTS2_HEADER], []
        for i, prop, _src in PROPS:
            bound = receipts_bound if i == "PIN-034" else "unbounded"
            name = "%s-%s.txt" % (i, prop)
            rp = self.tmp / G.PROOF_PKG / "raw" / name
            rp.parent.mkdir(parents=True, exist_ok=True)
            text, k = G.proof_raw(i, prop, R40, bound=bound)
            rp.write_text(text)
            recs.append(G.bm_record(name, what="proof"))
            lines.append("\t".join([i, prop, "k-induction", bound, G.STAGED, "2026-11-19", G.raw_of(name),
                                    hashlib.sha256(rp.read_bytes()).hexdigest(), str(k), R40]))
        (self.tmp / G.PROOF_PKG / "bm-runs.txt").write_text("".join(x + "\n" for x in recs))
        p = self.tmp / "receipts.tsv"
        p.write_text("\n".join(lines) + "\n")
        return lk, rs, p

    def test_complete(self):
        lk, rs, rec = self.full_set()
        r = self.tool(lk, rs, receipts=rec)
        c = self.assertValid(r)
        # corrected 2026-12-02 (W6-C3, measured docs/plans/w6-c3/raw/local/probe-old-20261202.txt): C.16, a report
        # without --manifest and calibration is not official and cannot say COMPLETE (was: COMPLETE bins=939
        # closed=931 closed_formal=4 excluded=3 meta=OPEN, rc 0); COMPLETE needs an official run set, which cannot
        # close the SIM-OUT bins before W7-W8 (C.16 refuses rtl-sim rows)
        self.assertEqual(c, ["CLOSURE", "INCOMPLETE", "open=0", "formal_open=0"])
        self.assertEqual(r["rc"], 1)
        self.assertEqual(r["lines"][r["lines"].index("VALIDITY\tOK") + 1], "OFFICIAL\tno\tno-manifest,calibration=none")
        self.assertEqual(r["open"], {})
        self.assertEqual(len(r["excluded"]), 3)
        self.assertEqual(len(r["conditional"]), 4)
        self.assertIn("MODEL-ONLY\tnone", r["lines"])
        self.assertEqual(r["bin"]["META-001"][3], "OPEN")
        self.assertEqual(r["counts"]["SIM"][2:], ["total=762", "CLOSED=762", "OPEN=0"])  # C.14: 765 - 3
        self.assertEqual(r["counts"]["FORMAL"][2:], ["total=7", "CLOSED-FORMAL=7", "FORMAL-OPEN=0"])  # C.14: 4 + 3
        self.assertEqual(r["counts"]["EXCL"][2:], ["total=3", "EXCLUDED=3"])
        self.assertEqual(r["counts"]["UNREACH"][2:], ["total=1", "CLOSED=0", "OPEN=1"])
        self.assertEqual(list(r["counts"]), ["SIM", "SIM-OUT", "VARIANT", "DIAG", "FORMAL", "EXCL", "UNREACH"])

    def test_incomplete_one_bin_missing(self):
        for drop in ("DEC-003", "HIF-001", "FIFO-014", "DIAG-001"):
            with self.subTest(drop=drop):
                lk, rs, rec = self.full_set(drop=drop)
                r = self.tool(lk, rs, receipts=rec)
                c = self.assertValid(r)
                self.assertEqual(c, ["CLOSURE", "INCOMPLETE", "open=1", "formal_open=0"])
                self.assertEqual(r["rc"], 1)
                self.assertEqual(list(r["open"]), [drop])
                self.assertEqual(r["open"][drop][4], "missing=-")

    def test_incomplete_formal_bounded(self):
        lk, rs, rec = self.full_set(receipts_bound="depth=25")
        r = self.tool(lk, rs, receipts=rec)
        c = self.assertValid(r)
        self.assertEqual(c, ["CLOSURE", "INCOMPLETE", "open=0", "formal_open=1"])
        self.assertEqual(list(r["formal_open"]), ["PIN-034"])

    def test_lists_order_after_closure(self):
        lk, rs, rec = self.full_set(drop="DEC-003")
        r = self.tool(lk, rs, receipts=rec)
        self.assertValid(r)
        types = [l.split("\t")[0] for l in r["lines"]]
        ci = types.index("CLOSURE")
        self.assertLess(types.index("BIN"), ci)
        self.assertLess(ci, types.index("OPEN"))
        self.assertLess(types.index("OPEN"), types.index("EXCLUDED"))
        self.assertLess(types.index("EXCLUDED"), types.index("CONDITIONAL"))
        self.assertLess(types.index("CONDITIONAL"), types.index("MODEL-ONLY"))
        self.assertLess(types.index("MODEL-ONLY"), types.index("UNCOUNTED"))
        self.assertLess(types.index("UNCOUNTED"), types.index("COUNTS"))

    def test_conditional_lines(self):
        r = self.tool(self.put(cov_text("r1")))
        self.assertValid(r)
        self.assertEqual([f[1] for f in r["conditional"]],
                         ["HIF-025,HIF-040..HIF-043", "INIT-*,FOL-*,SHD-035,INIT-026", "SHD-030,SHD-031", "VARIANT"])


class T14Candidates(Base):
    def test_candidates(self):
        a = self.put(cov_text("ra", declares=[("DEC-003", "none"), ("DEC-004", "none"), ("DEC-002", "list:A,B,C"),
                                              ("PKTX-031", "list:SYNC")],
                              hits=[("DEC-003", "-", "cmp", 1, 1), ("DEC-004", "-", "cmp", 1, 1),
                                    ("DEC-002", "A", "cmp", 1, 1), ("DEC-002", "B", "cmp", 1, 1)]))
        b = self.put(cov_text("rb", source="model-only",
                              declares=[("DEC-004", "none"), ("DEC-002", "list:A,B,C"), ("PKTX-031", "list:SYNC")],
                              hits=[("DEC-004", "-", "cmp", 1, 1), ("PKTX-031", "SYNC", "cmp", 1, 1)]))
        c = self.put(cov_text("rc", declares=[("DEC-004", "none"), ("DEC-002", "list:A,B,C")],
                              hits=[("DEC-004", "-", "cmp", 1, 2), ("DEC-002", "C", "cmp", 1, 1)]))
        r = self.tool(a, b, c, extra=["--candidates"])
        self.assertValid(r)
        # DEC-003 only from ra; DEC-004 from ra and rc (rb's model-only hit is not counted for SIM);
        # PKTX-031 only from rb; DEC-002 from ra and rc.
        self.assertEqual([f[1:] for f in r["cand_b"]], [["DEC-003", "ra"], ["PKTX-031", "rb"]])
        self.assertEqual([f[1:] for f in r["cand_e"]], [["DEC-002", "list:A,B,C", "cases=3"]])
        types = [l.split("\t")[0] for l in r["lines"]]
        self.assertGreater(types.index("CANDIDATE-B"), types.index("COUNTS"))

    def test_no_candidates_without_flag_or_when_invalid(self):
        a = self.put(cov_text("ra", declares=[("DEC-003", "none")], hits=[("DEC-003", "-", "cmp", 1, 1)]))
        r = self.tool(a)
        self.assertEqual(r["cand_b"], [])
        bad = self.put(cov_text("rb", hits=[("META-001", "-", "cmp", 1, 1)]))
        r = self.tool(a, bad, extra=["--candidates"])
        self.assertInvalid(r, "meta-hit")
        self.assertEqual(r["cand_b"] + r["cand_e"], [])


class T15StepTwoAdditions(Base):
    """Contract additions and tightenings of step 2 (README C.1, C.3, C.4, C.6, C.7, C.9 'Added 2026-11-19')."""

    def test_help_is_usage_error(self):
        for opt in ("-h", "--help"):
            with self.subTest(opt=opt):
                r = self.tool(self.put(cov_text("r-" + opt.strip("-"))), extra=[opt])
                self.assertEqual(r["rc"], 2)
                self.assertEqual(r["closure"], [])

    def test_internal_error_rc4(self):
        f = self.put(cov_text("r1"))
        code = ("import hashlib, runpy, sys\n"
                "def boom(*a, **k):\n"
                "    raise RuntimeError('injected\\tfault')\n"
                "hashlib.sha256 = boom\n"
                "sys.argv = sys.argv[1:]\n"
                "runpy.run_path(sys.argv[0], run_name='__main__')\n")
        p = subprocess.run([sys.executable, "-c", code, str(TOOL), "--root", str(self.tmp), "--bins", str(BINS),
                            str(f)], capture_output=True, text=True, timeout=300,
                           env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        self.assertEqual(p.returncode, 4, p.stdout[-2000:] + p.stderr[-2000:])
        self.assertEqual(p.stdout, "CLOSURE\tERROR\tRuntimeError: injected fault\n")
        self.assertIn("Traceback", p.stderr)

    def test_run_lines_exact_and_in_run_id_order(self):
        b = self.put(cov_text("rb", source="rtl-sim", judges=(("hostif-ref", "PASS"), ("t7", "FAIL"))))
        a = self.put(cov_text("ra", test="ta", seed="7", herr=[(10, 20)],
                              build=(("FIFO_DEPTH", "8"), ("PKT_HW", "1")),
                              extra=["stimulus\tstim/a.txt@abc"]))
        m = self.put(cov_text("rm", source="model-only", verdict="ERROR", herr=[(5, "end")]))
        r = self.tool(b, m, a)
        self.assertValid(r)
        runs = [l.split("\t") for l in r["lines"] if l.startswith("RUN\t")]
        self.assertEqual([x[1] for x in runs], ["ra", "rb", "rm"])
        sha = lambda p: "sha256=" + hashlib.sha256(p.read_bytes()).hexdigest()
        self.assertEqual(runs[0], ["RUN", "ra", "lockstep", "test=ta", "seed=7", "verdict=PASS", "mismatches=0",
                                   "compared=1000", "cycles=1000", "judges=-", "herr=1", "build=FIFO_DEPTH=8,PKT_HW=1",
                                   "model=419519a", "design=d0", "stimulus=stim/a.txt@abc", "passing",
                                   "file=" + str(a), sha(a)])
        self.assertEqual(runs[1], ["RUN", "rb", "rtl-sim", "test=test-rb", "seed=-", "verdict=PASS", "mismatches=-",
                                   "compared=-", "cycles=1000", "judges=hostif-ref:PASS,t7:FAIL", "herr=0",
                                   "build=FIFO_DEPTH=8", "model=-", "design=d0", "stimulus=-", "failing",
                                   "file=" + str(b), sha(b)])
        self.assertEqual(runs[2][2], "model-only")
        self.assertEqual(runs[2][5:8], ["verdict=ERROR", "mismatches=-", "compared=-"])
        self.assertEqual(runs[2][12:16], ["model=419519a", "design=-", "stimulus=-", "failing"])
        self.assertIn("RUNSET\truns=3\tpassing=1\tfailing=2", r["lines"])

    def test_failing_reasons_joined(self):
        D = [("DEC-003", "none")]
        H = [("DEC-003", "-", "cmp", 1, 1)]
        cases = [
            (dict(verdict="FAIL", mismatches=2), "failing:verdict=FAIL,mismatches=2"),
            (dict(verdict="PASS", compared=0), "failing:compared=0"),
            # corrected 2026-12-02 (W6-C3, measured docs/plans/w6-c3/raw/local/probe-old-20261202.txt): the rtl-sim
            # file declares a SIM-OUT bin (C.6 declare-source) and has the C.17 judges besides a, b, c
            (dict(source="rtl-sim", verdict="FAIL", judges=(("a", "FAIL"), ("b", "PASS"), ("c", "FAIL")) + FULL_JUDGES,
                  declares=[("HIF-001", "none")], hits=[("HIF-001", "-", "cmp", 1, 1)]),
             "failing:verdict=FAIL,judge=a:FAIL,judge=c:FAIL"),
            (dict(source="model-only", verdict="INVALID"), "failing:verdict=INVALID"),
        ]
        for i, (kw, why) in enumerate(cases):
            with self.subTest(why=why):
                r = self.tool(self.put(cov_text("w%d" % i, **{"declares": D, "hits": H, **kw})))
                self.assertValid(r)
                self.assertEqual(r["uncounted"]["w%d" % i][2:], [why, "lines=1", "count=1"])

    def test_support_lines(self):
        rec = self.receipts([
            ("T-011", "P1 support", "k-induction", "unbounded", "abc1234", "2026-11-19", "proofs/p1.txt"),
            ("RUN-036", "halted-OP lemma", "k-induction", "unbounded", "abc1234", "2026-11-19", "proofs/r36.txt"),
            ("DEC-038", "note", "structural script", "depth=3", "abcdef0", "2026-11-18", "proofs/d38.txt"),
            ("DEC-003", "decode note", "structural script", "depth=3", "abcdef0", "2026-11-18", "proofs/d3.txt"),
        ])
        r = self.tool(self.put(cov_text("r1")), receipts=rec)
        self.assertValid(r)
        sup = [l.split("\t") for l in r["lines"] if l.startswith("SUPPORT\t")]
        # corrected 2026-12-02 (W6-C3, measured docs/plans/w6-c3/raw/local/probe-old-20261202.txt): C.14 makes T-011
        # FORMAL, so its line is in its BIN cell, not a SUPPORT line; a SIM bin's line (DEC-003) keeps the SIM case
        self.assertEqual(sup, [["SUPPORT", "DEC-038", "EXCL", "proofs/d38.txt@abcdef0:depth=3:2026-11-18:structural script"],
                               ["SUPPORT", "DEC-003", "SIM", "proofs/d3.txt@abcdef0:depth=3:2026-11-18:structural script"]])
        self.assertEqual(r["bin"]["T-011"][7], "proofs/p1.txt@abc1234:unbounded:2026-11-19:k-induction")
        self.assertEqual(r["bin"]["DEC-038"][3], "EXCLUDED")
        self.assertEqual(r["bin"]["DEC-038"][7], "-")
        types = [l.split("\t")[0] for l in r["lines"]]
        self.assertLess(types.index("MODEL-ONLY"), types.index("SUPPORT"))
        self.assertLess(types.index("SUPPORT"), types.index("UNCOUNTED"))
        r = self.tool(self.put(cov_text("r2")))
        self.assertIn("SUPPORT\tnone", r["lines"])

    def test_receipts_unreadable_is_read(self):
        r = self.tool(self.put(cov_text("r1")), receipts=self.tmp / "no-receipts.tsv")
        self.assertInvalid(r, "read")

    def test_receipt_tightenings(self):
        ok = ("RUN-036", "p", "k-induction", "unbounded", "abc1234", "2026-11-19", "proofs/a.txt")
        (self.tmp / "proofs").mkdir()
        (self.tmp / "proofs" / "a.txt").write_text("receipt\n")
        (self.tmp / "proofs" / "dir.txt").mkdir()
        head = "id\tproperty\tmethod\tbound\tcommit\tdate\treceipt"
        texts = {
            "absolute-path": head + "\n" + "\t".join(ok[:6] + (str(self.tmp / "proofs" / "a.txt"),)) + "\n",
            "not-a-date": head + "\n" + "\t".join(ok[:5] + ("2026-02-30",) + ok[6:]) + "\n",
            "receipt-is-dir": head + "\n" + "\t".join(ok[:6] + ("proofs/dir.txt",)) + "\n",
            "empty-line": head + "\n\n" + "\t".join(ok) + "\n",
            "crlf": head + "\r\n" + "\t".join(ok) + "\r\n",
            "no-final-lf": head + "\n" + "\t".join(ok),
            "depth-leading-zero": head + "\n" + "\t".join(ok[:3] + ("depth=07",) + ok[4:]) + "\n",
            "empty-field": head + "\n" + "\t".join(ok[:1] + ("",) + ok[2:]) + "\n",
        }
        for name, text in texts.items():
            with self.subTest(name=name):
                p = self.tmp / ("rec-%s.tsv" % name)
                p.write_bytes(text.encode("ascii"))
                r = self.tool(self.put(cov_text("r-" + name)), receipts=p)
                self.assertInvalid(r, "receipts")
        p = self.tmp / "rec-good.tsv"
        p.write_text(head + "\n" + "\t".join(ok) + "\n")
        r = self.tool(self.put(cov_text("r-good")), receipts=p)
        self.assertValid(r)
        self.assertEqual(r["bin"]["RUN-036"][3], "FORMAL-OPEN")  # corrected 2026-12-02 (W6-C3, measured docs/plans/w6-c3/raw/local/probe-old-20261202.txt): C.21, format 1 never closes
        self.assertEqual(r["bin"]["RUN-036"][7], "proofs/a.txt@abc1234:unbounded:2026-11-19:k-induction")

    def test_format_tightenings(self):
        base = cov_text("t", declares=[("DEC-003", "none")], hits=[("DEC-003", "-", "cmp", 1, 1)])
        cases = {
            "comment-after-end": base + "# trailing comment\n",
            "no-final-lf": base.rstrip("\n"),
            "non-ascii-in-comment": base.replace("seed\t-\n", "seed\t-\n# café\n"),
            "nul-byte": base.replace("seed\t-\n", "seed\t-\n#\x00\n"),
        }
        for name, text in cases.items():
            with self.subTest(name=name):
                p = self.tmp / ("fmt-%s.cov" % name)
                p.write_bytes(text.encode("utf-8"))
                r = self.tool(p)
                self.assertInvalid(r, "format")

    def test_missing_formatting(self):
        d = [("DEC-003", "range:1..10"), ("DEC-004", "list:C,A,B"), ("DEC-005", "none"),
             ("DEC-006", "range:0x000..0x00F")]
        hits = [("DEC-003", str(v), "cmp", 1, v) for v in (1, 3, 4, 7, 8, 9)]
        hits += [("DEC-004", "A", "cmp", 1, 1)]
        hits += [("DEC-006", "0x%03X" % v, "cmp", 1, v) for v in range(1, 15)]
        r = self.tool(self.put(cov_text("r1", declares=d, hits=hits)))
        self.assertValid(r)
        self.assertEqual(r["open"]["DEC-003"][3:], ["6/10", "missing=2,5..6,10"])
        self.assertEqual(r["open"]["DEC-004"][3:], ["1/3", "missing=C,B"])
        self.assertEqual(r["open"]["DEC-005"][3:], ["0/1", "missing=-"])
        self.assertEqual(r["open"]["DEC-006"][3:], ["14/16", "missing=0x000,0x00F"])
        self.assertEqual(r["bin"]["DEC-005"][4:7], ["0/1", "0", "-"])

    def test_large_hex_range_sweep(self):
        hits = [("DEC-001", "0x%04X" % v, "cmp", 1, v) for v in range(65536)]
        r = self.tool(self.put(cov_text("big", cycles=70000, declares=[("DEC-001", "range:0x0000..0xFFFF")],
                                        hits=hits)), extra=["--candidates"])
        self.assertValid(r)
        self.assertEqual(r["bin"]["DEC-001"][3:6], ["CLOSED", "65536/65536", "65536"])
        self.assertIn(["CANDIDATE-E", "DEC-001", "range:0x0000..0xFFFF", "cases=65536"], r["cand_e"])
        self.assertIn(["CANDIDATE-B", "DEC-001", "big"], r["cand_b"])

    def test_candidates_none(self):
        r = self.tool(self.put(cov_text("r1")), extra=["--candidates"])
        self.assertValid(r)
        self.assertEqual(r["cand_b"], [["CANDIDATE-B", "none"]])
        self.assertEqual(r["cand_e"], [["CANDIDATE-E", "none"]])

    def test_open_counts_exclude_meta(self):
        r = self.tool(self.put(cov_text("r1")))
        c = self.assertValid(r)
        # corrected 2026-12-02 (W6-C3, measured docs/plans/w6-c3/raw/local/probe-old-20261202.txt): C.14 moves the
        # three registry bins from SIM to FORMAL (was open=931 formal_open=4)
        self.assertEqual(c, ["CLOSURE", "INCOMPLETE", "open=928", "formal_open=7"])
        self.assertEqual(len(r["open"]), 928)
        self.assertEqual(len(r["formal_open"]), 7)
        self.assertNotIn("META-001", r["open"])
        self.assertEqual(list(r["open"]), eff_ids("SIM", "SIM-OUT", "VARIANT", "DIAG"))

    def test_declare_differs_is_textual(self):
        a = self.put(cov_text("a1", declares=[("DEC-003", "list:A,B")]))
        b = self.put(cov_text("a2", declares=[("DEC-003", "list:B,A")]))
        self.assertInvalid(self.tool(a, b), "declare-differs")

    def test_invalid_locations(self):
        f = self.put(cov_text("r1", hits=[("META-001", "-", "cmp", 1, 5)]))
        lines = f.read_text().split("\n")
        ln = [i + 1 for i, l in enumerate(lines) if l.startswith("hit\t")][0]
        r = self.tool(f)
        self.assertInvalid(r, "meta-hit")
        self.assertIn("%s:%d" % (f, ln), [x[2] for x in r["invalid"] if x[1] == "meta-hit"])
        r = self.tool()
        self.assertInvalid(r, "runset")
        self.assertEqual([x[2] for x in r["invalid"]], ["-:0"])
        p = self.tmp / "bins-edited.tsv"
        p.write_text(BINS.read_text(encoding="utf-8").replace("Deliberately unreachable", "Deliberately  unreachable", 1),
                     encoding="utf-8")
        r = self.tool(self.put(cov_text("r2")), bins=p)
        self.assertInvalid(r, "bins-hash")
        self.assertIn("%s:0" % p, [x[2] for x in r["invalid"] if x[1] == "bins-hash"])

    def test_invalid_report_run_lines(self):
        good = self.put(cov_text("g1"))
        bad = self.put(cov_text("b1", cycles=0))
        r = self.tool(good, bad)
        self.assertInvalid(r, "format")
        runs = [l.split("\t")[1] for l in r["lines"] if l.startswith("RUN\t")]
        self.assertEqual(runs, ["g1"])
        self.assertIn("RUNSET\truns=1\tpassing=1\tfailing=0", r["lines"])
        types = [l.split("\t")[0] for l in r["lines"]]
        self.assertEqual(types[:5], ["COVERAGE-REPORT", "TOOL", "BINS", "RECEIPTS", "RUNSET"])

    def test_meta_hit_reported_despite_other_failures(self):
        text = cov_text("m1", hits=[("META-001", "-", "cmp", 1, 5)], end="end\t9\t9")
        r = self.tool(self.put(text))
        self.assertInvalid(r, "meta-hit")
        self.assertInvalid(r, "format")

    def test_meta_hit_after_end_or_bad_magic(self):
        good = cov_text("m2")
        cases = {"after-end": good + "hit\tMETA-001\t-\tcmp\t1\t5\n",
                 "bad-magic": good.replace("protoemu-coverage 1", "protoemu-coverage 2", 1)
                 .replace("end\t1\t0", "hit\tMETA-001\t-\tcmp\t1\t5\nend\t1\t1")}
        for name, text in cases.items():
            with self.subTest(name=name):
                r = self.tool(self.put(text))
                self.assertInvalid(r, "meta-hit")
                self.assertInvalid(r, "format")

    def test_variant_not_from_rtl_sim(self):
        r = self.tool(self.put(cov_text("h1", source="rtl-sim", declares=[("FIFO-014", "none")],
                                        hits=[("FIFO-014", "-", "cmp", 1, 1)], judges=FULL_JUDGES)))
        self.assertInvalid(r, "declare-source")  # corrected 2026-12-02 (W6-C3, measured docs/plans/w6-c3/raw/local/probe-old-20261202.txt): an rtl-sim file may not declare a VARIANT bin


if __name__ == "__main__":
    unittest.main()
