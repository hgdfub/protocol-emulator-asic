#!/usr/bin/env python3
"""Independent black-box bad cases for tools/gd/autonomy.py (W9-GD, docs/plans/w9/gd/DRAFT.md §3.1-§3.3, revision r4).

Written from the specification only: whoever wrote these cases has not read autonomy.py, its tests or its mutants.
Every expected result is derived from DRAFT §3 revision r4 (cases whose result r2 or r4 changed say 'r2' / 'r4');
the hand computation of E, R, H, J, L, T_rel, S, |W| and U sits next to each case.
r2/r3 points used here: clock_period_ns must be 25 (--clock overrides, with the marker); d_spi integer >= 8,
g_cycles integer >= 0; J = first difference on an undeclared input (ui_in_0-4, uio_in_k with uio_oe_k = 0 / D when 1 /
X when X, rst_n) and A4 needs J > R; a frame is [CS_n fall, CS_n leaves 0) and counts in U when it overlaps W
(s <= w1 and e > w0), a non-multiple of 8 SCK rises is rounded up to whole bytes and reported as A7; the window needs
changes at two distinct times; --x is a fraction, --gap in bit times; exit 2 prints an 'ERROR:' line.
r4 points (§3.1 bench convention, §3.2 T_rel and W, §3.3 A7): every recording carries rst_n (VCD: a scalar wire
rst_n; pin log: the RSTN field) and the bench start mark S (VCD: a scalar wire bench_start, 0 at time 0, rising once
to 1 at S; pin log: one line 'start N' before 'end', S = N x clock_period_ns). T_rel = the last time rst_n goes from
non-1 (0 or X) to 1; T_rel = 0 when rst_n is 1 at time 0 and never leaves 1. W opens at the first declared change at
t > T_rel. A7 (exit 1) also when a run lacks rst_n or ends with rst_n != 1 (that run has no T_rel and no U), lacks S,
has S < T_rel, or has a declared change at T_rel < t < S. Exit 2: a 'start' line that is not 'start' plus one
non-negative integer, two 'start' lines, a 'start' line after 'end'; bench_start not 0 at time 0 or changing more
than once.
Run from the repository root:
    tools/hostguard/hostguard.sh python3 -I tools/gd/tests/indep/test_indep_autonomy.py

Classes
  BuilderSelfCheck      the VCD and pin-log builders below give input that test/judges/vcd1.py and
                        test/rec/capture.py accept (the pin log with its 'start' lines taken out: capture.py predates
                        them), with the values the cases rely on; every case's inputs pass those readers (autonomy.py
                        stubbed out)
  A1A2 ... RecordErrors results the spec decides (asserted)
  Bench, BenchFormat    r4: the bench convention (asserted)
  SpecGaps              the spec gives PASS, but the PASS is a weakness of the check (observed, not asserted)
  Unspecified           the spec does not decide (observed, not asserted)
Observed results are printed to stderr as lines starting with 'OBSERVED'.

Common numbers (unless a case says otherwise): bit_time_ns BT = 1000, clock_period_ns CP = 25, d_spi 8, g_cycles 12,
record length 100 000 ns. A host frame of b bytes costs (8*8*b + 12)*25 ns: 1 byte (8 SCK rises) 1900 ns,
0 bytes (CS_n low, no SCK) 300 ns, 2 bytes 3500 ns. The idle cap is 64 * 1000 = 64 000 ns.
r4 bench defaults (every Run, unless a case breaks the convention on purpose): rst_n 0 at time 0, rising at
REL = 500 ns (T_rel = 500, pin-log cycle 20); S = S0 = 1000 ns (bench_start rises at 1000; pin log 'start 40', the
line just before 'end'). Every pre-r4 case has its first declared change at 2000 ns or later and none in (500, 1000),
so these defaults change none of the r2/r3 computations; the cases whose result r4 changes are marked 'r4'.
"""
import copy
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
SCRIPT = REPO / "tools" / "gd" / "autonomy.py"
MARK = "(calibration values, not the gate)"
BT, CP, END = 1000, 25, 100000
REL, S0 = 500, 1000          # r4 defaults: rst_n rises at REL (T_rel), the start mark S at S0
MOSI, CSN, SCK, MISO = "ui_in_5", "ui_in_6", "ui_in_7", "uo_out_7"
FIELDS = (("ui", "ui_in"), ("uio", "uio_in"), ("uo", "uo_out"), ("uioo", "uio_out"), ("uioe", "uio_oe"))
WIRES = [f"{prefix}_{k}" for _, prefix in FIELDS for k in range(8)]
FMTS = ("vcd", "pinlog")
DROP = object()
OBSERVED = []


class Run:
    """One recording. Times are integers: ns for the VCD; for the pin log they are divided by `div` (default CP) to
    give cycle numbers. Every pad wire starts at 0 except CS_n (ui_in_6) = 1 (host idle).
    r4 bench convention: rst_n is 0 at time 0 and rises at `rel` (rel=None: rst_n is 1 throughout, T_rel = 0;
    .reset() writes any other rst_n history). The start mark is S = `start`: the VCD wire bench_start is 0 at time 0
    and rises at S; the pin log gets the line 'start <S/div>' just before 'end'. start=None: no mark (the VCD wire is
    there but stays 0; the pin log has no start line). omit |= {'rst_n'} / {'bench_start'} leaves the VCD wire out."""

    def __init__(self, end=END, rel=REL, start=S0):
        self.end = end
        self.init = {w: 0 for w in WIRES + ["rst_n"]}
        self.init[CSN] = 1
        self.ev = {w: {} for w in WIRES + ["rst_n"]}
        if rel is None:
            self.init["rst_n"] = 1
        else:
            self.ev["rst_n"][rel] = 1
        self.start = start
        self.bench_init = 0       # VCD: bench_start at time 0
        self.bench_ev = None      # VCD: bench_start changes {t: v}; None -> {start: 1} ({} when start is None)
        self.start_lines = None   # pin log: raw lines just before 'end'; None -> ['start <cycle>'] ([] if no start)
        self.after_end = []       # pin log: raw lines after 'end'
        self.xfields = []   # pin log only: (t0, t1, field, token): the whole field reads `token` in [t0, t1);
        #                     field 'rstn' is the RSTN field
        self.vcd_x = []     # VCD only: (t, wire) -> an 'x' value change (input the spec calls an error)
        self.vcd_raw = []   # VCD only: (t, wire, value) value records written as given, also when they change nothing
        self.omit = set()   # wires left out of the VCD (pad wires, 'rst_n', 'bench_start')

    def copy(self):
        return copy.deepcopy(self)

    def value_before(self, w, t):
        ts = [u for u in self.ev[w] if u < t]
        return self.ev[w][max(ts)] if ts else self.init[w]

    def value_at(self, w, t):
        return self.ev[w][t] if t in self.ev[w] else self.value_before(w, t)

    def set(self, w, t, v):
        assert t > 0, "initial values go in .init"
        self.ev[w][t] = v
        return self

    def reset(self, init, edges):
        """rst_n history: `init` at time 0, then the changes {t: v}."""
        self.init["rst_n"] = init
        self.ev["rst_n"] = dict(edges)
        return self

    def pulse(self, w, t0, t1):
        """Invert w during [t0, t1); no other change of w may fall in [t0, t1]."""
        assert 0 < t0 < t1 and not any(t0 <= u <= t1 for u in self.ev[w]), (w, t0, t1)
        v = self.value_before(w, t0)
        self.ev[w][t0] = 1 - v
        self.ev[w][t1] = v
        return self

    def frame(self, t0, nbits, close=True):
        """Host frame: CS_n low at t0; nbits SCK rises at t0+50+100i (falls at t0+100+100i); CS_n high again at
        t0 + 100*nbits + 100 (never if close is False)."""
        assert self.value_before(CSN, t0) == 1 and t0 not in self.ev[CSN], t0
        self.set(CSN, t0, 0)
        for i in range(nbits):
            self.set(SCK, t0 + 50 + 100 * i, 1)
            self.set(SCK, t0 + 100 + 100 * i, 0)
        if close:
            self.set(CSN, t0 + 100 * nbits + 100, 1)
        return self

    def bench_events(self):
        if self.bench_ev is not None:
            return dict(self.bench_ev)
        if self.start is None:
            return {}
        assert self.start > 0, "a VCD start mark rises at some S > 0"
        return {self.start: 1}

    def vcd(self):
        names = [w for w in WIRES + ["rst_n", "bench_start"] if w not in self.omit]
        ids = {w: f"s{i}" for i, w in enumerate(names)}
        init = dict(self.init, bench_start=self.bench_init)
        ev = dict(self.ev, bench_start=self.bench_events())
        out = ["$timescale 1ns $end", "$scope module top $end"]
        out += [f"$var wire 1 {ids[w]} {w} $end" for w in names]
        out += ["$upscope $end", "$enddefinitions $end", "#0", "$dumpvars"]
        out += [f"{init[w]}{ids[w]}" for w in names]
        out.append("$end")
        times = sorted({t for w in names for t in ev[w]} | {t for t, w in self.vcd_x if w in ids}
                       | {t for t, w, _ in self.vcd_raw if w in ids})
        for t in times:
            assert 0 < t <= self.end, (t, self.end)
            out.append(f"#{t}")
            out += [f"{ev[w][t]}{ids[w]}" for w in names if t in ev[w]]
            out += [f"{v}{ids[w]}" for tr, w, v in self.vcd_raw if tr == t and w in ids]
            out += [f"x{ids[w]}" for tx, w in self.vcd_x if tx == t and w in ids]
        if not times or times[-1] < self.end:
            out.append(f"#{self.end}")   # the VCD's end is its last time stamp (DRAFT §3.2)
        return "\n".join(out) + "\n"

    def pinlog(self, div=CP):
        """W6-C5 pin log 'n UI UIO UO UIOO UIOE RSTN' (hex fields, change-only), r4 'start N', last line 'end N'."""
        def cyc(t):
            q, r = divmod(t, div)
            assert r == 0, (t, div)
            return q
        n_end = cyc(self.end)
        bounds = {0} | {cyc(t) for w in WIRES + ["rst_n"] for t in self.ev[w]}
        for t0, t1, _, _ in self.xfields:
            bounds |= {cyc(t0), cyc(t1)}
        lines = ["# W6-C5 pin log: n ui uio uo uioo uioe rstn (hex), change-only (synthetic, independent test)"]
        prev = None
        for c in sorted(b for b in bounds if b < n_end):
            row = []
            for field, prefix in FIELDS + (("rstn", None),):
                tok = None
                for t0, t1, f, tk in self.xfields:
                    if f == field and cyc(t0) <= c < cyc(t1):
                        tok = tk
                if tok is None and prefix is None:
                    tok = f"{self.value_at('rst_n', c * div):x}"
                elif tok is None:
                    tok = f"{sum(self.value_at(f'{prefix}_{k}', c * div) << k for k in range(8)):02x}"
                row.append(tok)
            if row != prev:
                lines.append(f"{c} " + " ".join(row))
                prev = row
        if self.start_lines is not None:
            lines += self.start_lines
        elif self.start is not None:
            lines.append(f"start {cyc(self.start)}")
        lines.append(f"end {n_end}")
        lines += self.after_end
        return "\n".join(lines) + "\n"


def strip_start(text):
    """The pin log without its 'start' lines (test/rec/capture.py reads no start line)."""
    return "".join(ln for ln in text.splitlines(True) if not (ln.split() and ln.split()[0] == "start"))


def decl(**kw):
    d = {"protocol": "indep-synthetic", "reaction": "peer bit on ui_in_0 decides the chip reply on uo_out_0 "
         "(synthetic case, no protocol)", "bit_time_ns": BT, "clock_period_ns": CP,
         "peer_inputs": ["ui_in_0"], "chip_outputs": ["uo_out_0"]}
    for k, v in kw.items():
        if v is DROP:
            d.pop(k, None)
        else:
            d[k] = v
    return d


def peer2(**kw):
    """r4 cases: ui_in_1 is a second declared peer input that the bench drives the same way in A and B (a pull-up or
    an idle level), so it never makes E; its changes open W and count for the (T_rel, S) check."""
    return decl(peer_inputs=["ui_in_0", "ui_in_1"], **kw)


def base(E=15000, R=19000, end=END, prep=None):
    """A: peer ui_in_0 rises at 10000 and falls at 30000; chip uo_out_0 rises at 40000 and falls at 50000; host idle;
    r4 defaults T_rel = 500, S = 1000.
    Changes of the declared lines in A: 10000, 30000, 40000, 50000 -> W_A = [10000, 50000],
    |W_A| = 20000 + 10000 + 10000 = 40000 (no gap over 64 000), 30 % of it = 12000.
    prep(A) adds host traffic etc. before B is copied from A. B = A plus a 200 ns inversion of ui_in_0 at E (so E is
    the first peer difference) and of uo_out_0 at R (so R is the first chip difference); None leaves one out.
    With E, R in [10000, 49800] B's window spans the same 10000..50000, |W_B| = 40000."""
    a = Run(end)
    a.set("ui_in_0", 10000, 1).set("ui_in_0", 30000, 0).set("uo_out_0", 40000, 1).set("uo_out_0", 50000, 0)
    if prep:
        prep(a)
    b = a.copy()
    if E is not None:
        b.pulse("ui_in_0", E, E + 200)
    if R is not None:
        b.pulse("uo_out_0", R, R + 200)
    return a, b


def frames_30pct(r):
    """6 one-byte frames (6 x 1900 = 11400) + 2 empty frames (2 x 300 = 600) = 12000 ns, all inside [10000, 50000]."""
    for i in range(6):
        r.frame(20000 + 1000 * i, 8)
    r.frame(26000, 0)
    r.frame(26500, 0)


def idle_runs(n1, n0):
    """Long idle inside the protocol window (record 300 000 ns).
    A: ui_in_0 rises 10000, falls 11000; uo_out_0 rises 200000, falls 201000.
       changes 10000, 11000, 200000, 201000; gaps 1000, 189000 -> capped 64000, 1000 -> |W_A| = 66000
       (uncapped 191000).
    B: A + ui_in_0 low in [10500, 10700) (E = 10500) + uo_out_0 high in [12000, 12500) (R = 12000), L = 1.5.
       changes 10000, 10500, 10700, 11000, 12000, 12500, 200000, 201000; gaps 500, 200, 300, 1000, 500,
       187500 -> 64000, 1000 -> |W_B| = 67500.
    Host (both): n1 one-byte frames at 20000 + 1000i and n0 empty frames at 40000 + 200j, all inside both windows."""
    a = Run(300000)
    a.set("ui_in_0", 10000, 1).set("ui_in_0", 11000, 0).set("uo_out_0", 200000, 1).set("uo_out_0", 201000, 0)
    for i in range(n1):
        a.frame(20000 + 1000 * i, 8)
    for j in range(n0):
        a.frame(40000 + 200 * j, 0)
    b = a.copy()
    b.pulse("ui_in_0", 10500, 10700)
    b.pulse("uo_out_0", 12000, 12500)
    return a, b


# --- r4 scenario preps (used by Bench and checked in BuilderSelfCheck) -----------------------------------------------
def pullup_boot(r):
    """Reset released at 3000 (T_rel), S = 9000. The declared peer line ui_in_1 is pulled up at 1000, during reset.
    Host frames: one byte [1500, 2400) during reset, one byte each at 4000, 5000, 6000, 7000 between T_rel and S
    (the last ends at 7900), and frames_30pct in the protocol window."""
    r.reset(0, {3000: 1})
    r.start = 9000
    r.set("ui_in_1", 1000, 1)
    r.frame(1500, 8)
    for i in range(4):
        r.frame(4000 + 1000 * i, 8)
    frames_30pct(r)


def several_resets(r, pull=1000, boot=True):
    """rst_n 0, 1 at 500, 0 at 2000, 1 at 3000 (T_rel = 3000); S = 4000; ui_in_1 pulled up at `pull`. boot: one-byte
    host frames [1100, 2000), [2100, 3000), [3050, 3950) and frames_30pct."""
    r.reset(0, {500: 1, 2000: 0, 3000: 1})
    r.start = 4000
    r.set("ui_in_1", pull, 1)
    if boot:
        r.frame(1100, 8)
        r.frame(2100, 8)
        r.frame(3050, 8)
        frames_30pct(r)


def x_release(r, x_from=0, pull=1000, boot=True):
    """Pin log: RSTN 0 on [0, x_from), X on [x_from, 3000), 1 from 3000; S = 9000; ui_in_1 pulled up at `pull`.
    boot: one-byte host frames at 4000, 5000, 6000, 7000 (between 3000 and S) and frames_30pct."""
    r.reset(0, {3000: 1})
    r.xfields.append((x_from, 3000, "rstn", "x"))
    r.start = 9000
    r.set("ui_in_1", pull, 1)
    if boot:
        for i in range(4):
            r.frame(4000 + 1000 * i, 8)
        frames_30pct(r)


class Res:
    def __init__(self, cp):
        self.rc, self.out, self.err = cp.returncode, cp.stdout, cp.stderr
        self.fails = set()
        for line in (self.out + "\n" + self.err).splitlines():
            m = re.match(r"FAIL (A[1-7])(?!\d)", line)
            if m:
                self.fails.add(m.group(1))
        verdicts = [ln for ln in self.out.splitlines() if ln.strip()]
        if not any(ln.startswith("VERDICT") for ln in verdicts):
            verdicts = [ln for ln in self.err.splitlines() if ln.strip()]
        self.last = verdicts[-1] if verdicts else ""

    def __str__(self):
        return f"\nrc={self.rc}\n--- stdout\n{self.out}--- stderr\n{self.err}"


def invoke(args):
    cp = subprocess.run([sys.executable, "-I", str(SCRIPT), *args], cwd=REPO, capture_output=True, text=True,
                        timeout=60)
    return Res(cp)


def _readers():
    if str(REPO / "test" / "judges") not in sys.path:
        sys.path.insert(0, str(REPO / "test" / "judges"))
        sys.path.insert(0, str(REPO / "test" / "rec"))
    import vcd1
    import capture
    return vcd1, capture


def judge(d, a, b, fmt="vcd", extra=(), div=CP, decl_text=None, build=None):
    """Write the declaration and both recordings to a temporary directory and run autonomy.py on them.
    a, b: Run objects (built as `build`, default = fmt) or raw text. Every recording built from a Run without a
    deliberate 'x' is first checked with vcd1.parse_text / capture.read_pins (pin log: with its 'start' lines taken
    out), so an exit 2 never comes from a builder slip."""
    build = build or fmt
    vcd1, capture = _readers()
    with tempfile.TemporaryDirectory(prefix="indep-aut-") as tmp:
        p = Path(tmp)
        dp, ap, bp = p / "decl.json", p / ("a." + build), p / ("b." + build)
        dp.write_text(decl_text if decl_text is not None else json.dumps(d))
        for path, run in ((ap, a), (bp, b)):
            path.write_text(run if isinstance(run, str) else (run.vcd() if build == "vcd" else run.pinlog(div)))
            if isinstance(run, Run) and build == "vcd" and not run.vcd_x:
                vcd1.parse_text(path.read_text())
            elif isinstance(run, Run) and build == "pinlog":
                chk = p / ("check-" + path.name)
                chk.write_text(strip_start(path.read_text()))
                capture.read_pins(str(chk))
        return invoke(["--decl", str(dp), "--a", str(ap), "--b", str(bp), "--format", fmt, *extra])


class Base(unittest.TestCase):
    maxDiff = None

    def assertPass(self, r, marker=False):
        self.assertNotIn("Traceback", r.err, r)
        self.assertEqual(r.rc, 0, r)
        self.assertEqual(r.fails, set(), r)
        self.assertTrue(r.last.startswith("VERDICT: PASS"), r)
        if marker:
            self.assertIn(MARK, r.last, r)
        else:
            self.assertNotIn(MARK, r.out + r.err, r)

    def assertFail(self, r, expected, exact=True, marker=False, absent=()):
        self.assertNotIn("Traceback", r.err, r)
        self.assertEqual(r.rc, 1, r)
        if exact:
            self.assertEqual(r.fails, set(expected), r)
        else:
            self.assertTrue(set(expected) <= r.fails, r)
            self.assertFalse(set(absent) & r.fails, r)
        self.assertTrue(r.last.startswith("VERDICT: FAIL"), r)
        if marker:
            self.assertIn(MARK, r.last, r)
        else:
            self.assertNotIn(MARK, r.out + r.err, r)

    def assertInputError(self, r, error_line=True):
        """exit 2; r2: an input error prints a line starting 'ERROR:' (not required for command-line usage errors)."""
        self.assertNotIn("Traceback", r.err, r)
        self.assertEqual(r.rc, 2, r)
        self.assertNotIn("VERDICT: PASS", r.out, r)
        if error_line:
            self.assertTrue([ln for ln in (r.out + "\n" + r.err).splitlines() if ln.startswith("ERROR:")], r)

    def note(self, r, spec_note):
        """Print what the script did (asserts nothing; used for the part of an asserted case the spec leaves open)."""
        line = f"OBSERVED {self.id().split('.', 1)[1]}: rc={r.rc} fails={sorted(r.fails)} last={r.last!r} | {spec_note}"
        OBSERVED.append(line)
        print(line, file=sys.stderr)

    def observe(self, r, spec_note):
        """SpecGaps / Unspecified: record what the script did; only a crash or an unknown exit code is an error."""
        self.note(r, spec_note)
        self.assertNotIn("Traceback", r.err, r)
        self.assertIn(r.rc, (0, 1, 2), r)


# ---------------------------------------------------------------------------------------------------------------
class BuilderSelfCheck(unittest.TestCase):
    """The inputs are valid: vcd1.parse_text accepts the VCD text, capture.read_pins the pin log (its 'start' lines
    taken out), with the values the cases assume. (These do not run autonomy.py; test_every_case_builds_valid_input
    runs the inputs of every case through those readers with invoke() replaced by a stub.)"""

    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(REPO / "test" / "judges"))
        sys.path.insert(0, str(REPO / "test" / "rec"))
        import vcd1
        import capture
        cls.vcd1, cls.capture = vcd1, capture

    def parse(self, run):
        return self.vcd1.parse_text(run if isinstance(run, str) else run.vcd())

    def pins(self, text):
        with tempfile.TemporaryDirectory(prefix="indep-aut-") as tmp:
            p = Path(tmp) / "x.log"
            p.write_text(strip_start(text))
            return self.capture.read_pins(str(p))

    @staticmethod
    def tail(text, n=2):
        return text.splitlines()[-n:]

    def test_vcd_parses_and_holds_the_values(self):
        a, b = base(15000, 19000, prep=frames_30pct)
        b.frame(60000, 7, close=False)
        for run in (a, b):
            w = self.parse(run)
            self.assertEqual(w.end_time, END)
            self.assertEqual(len(w.names()), 42)          # 40 pads + rst_n + bench_start (r4)
            for t in (0, 499, 500, 9999, 10000, 15000, 15199, 15200, 19000, 20000, 20050, 26000, 50000, 60050, 99999):
                for name in ("ui_in_0", "uo_out_0", CSN, SCK, "rst_n"):
                    self.assertEqual(w.value_at(name, t), run.value_at(name, t), (name, t))
            self.assertEqual(w.changes("rst_n"), [(0, 0), (REL, 1)])
            self.assertEqual(w.changes("bench_start"), [(0, 0), (S0, 1)])
        self.assertEqual(self.parse(b).value_at("ui_in_0", 15100), 0)
        self.assertEqual(self.parse(a).value_at("ui_in_0", 15100), 1)
        b.pulse("rst_n", 17000, 17100)
        w = self.parse(b)
        self.assertEqual(w.changes("rst_n"), [(0, 0), (REL, 1), (17000, 0), (17100, 1)])

    def test_vcd_x_and_omitted_wire(self):
        a, _ = base()
        a.vcd_x.append((12000, "uo_out_0"))
        with self.assertRaises(self.vcd1.VcdError):
            self.parse(a)
        a, _ = base()
        a.omit |= {CSN, "rst_n", "bench_start"}
        names = self.parse(a).names()
        for gone in (CSN, "rst_n", "bench_start"):
            self.assertNotIn(gone, names)
        self.assertEqual(len(names), 39)

    def test_pinlog_parses_and_holds_the_values(self):
        a, b = base(15000, 23025, prep=frames_30pct)
        b.xfields.append((12000, 12500, "uo", "zz"))
        b.pulse("rst_n", 17000, 17100)
        text = b.pinlog()
        self.assertEqual(self.tail(text), ["start 40", "end 4000"])
        self.assertEqual(sum(1 for ln in text.splitlines() if ln.startswith("start")), 1)
        pins = self.pins(text)
        self.assertEqual(pins.n, END // CP)
        self.assertEqual(pins.ui[0], 0x40)                       # CS_n idle high
        self.assertEqual((pins.rstn[0], pins.rstn[19], pins.rstn[20], pins.rstn[3999]), (0, 0, 1, 1))
        self.assertEqual(pins.ui[600] & 1, 0)                    # E: B's ui_in_0 low at 15000 = cycle 600
        self.assertEqual(pins.ui[599] & 1, 1)
        self.assertEqual(pins.uo[921] & 1, 1)                    # R at 23025 = cycle 921
        self.assertEqual(pins.uo[920] & 1, 0)
        self.assertEqual(pins.uo[480], -1)                       # 'zz' field reads -1
        self.assertEqual((pins.rstn[679], pins.rstn[680], pins.rstn[683], pins.rstn[684]), (1, 0, 0, 1))
        self.assertEqual(pins.ui[800] & 0x40, 0)                 # frame at 20000: CS_n low
        self.assertEqual(pins.ui[802] & 0x80, 0x80)              # first SCK rise at 20050 = cycle 802
        a = Run(500, rel=10, start=20)
        a.set("ui_in_0", 56, 1)
        text = a.pinlog(div=1)
        self.assertIn("0 40 00 00 00 00 0", text)
        self.assertIn("10 40 00 00 00 00 1", text)
        self.assertIn("56 41 00 00 00 00 1", text)
        self.assertEqual(self.tail(text), ["start 20", "end 500"])

    def test_bench_variants(self):
        # VCD: no start mark (wire stays 0); bench_start with a bad history (still valid VCD); a repeated value
        r = Run(start=None)
        self.assertEqual(self.parse(r).changes("bench_start"), [(0, 0)])
        self.assertFalse([ln for ln in r.pinlog().splitlines() if ln.startswith("start")])
        self.assertEqual(self.tail(r.pinlog(), 1), ["end 4000"])
        for init, ev, want in ((1, {}, [(0, 1)]), (1, {1000: 0}, [(0, 1), (1000, 0)]),
                               (0, {1000: 1, 2000: 0}, [(0, 0), (1000, 1), (2000, 0)]),
                               (0, {1000: 1, 2000: 0, 3000: 1}, [(0, 0), (1000, 1), (2000, 0), (3000, 1)])):
            r = Run()
            r.bench_init, r.bench_ev = init, ev
            self.assertEqual(self.parse(r).changes("bench_start"), want, (init, ev))
        r = Run()
        r.vcd_raw.append((2000, "bench_start", 1))
        text = r.vcd()
        sid = re.search(r"\$var wire 1 (\S+) bench_start \$end", text).group(1)
        self.assertIn(f"#2000\n1{sid}\n", text)
        self.assertEqual(self.parse(text).changes("bench_start"), [(0, 0), (S0, 1)])
        # rst_n histories
        r = Run(rel=None, start=1)
        w = self.parse(r)
        self.assertEqual((w.changes("rst_n"), w.changes("bench_start")), ([(0, 1)], [(0, 0), (1, 1)]))
        r = Run(rel=None, start=0)
        text = r.pinlog()
        self.assertEqual(self.tail(text), ["start 0", "end 4000"])
        self.assertEqual(set(self.pins(text).rstn), {1})
        r = Run().reset(0, {500: 1, 2000: 0, 3000: 1})
        self.assertEqual(self.parse(r).changes("rst_n"), [(0, 0), (500, 1), (2000, 0), (3000, 1)])
        p = self.pins(r.pinlog())
        self.assertEqual([p.rstn[c] for c in (19, 20, 79, 80, 119, 120)], [0, 1, 1, 0, 0, 1])
        r = Run().reset(1, {200: 0, 3000: 1})
        self.assertEqual(self.parse(r).changes("rst_n"), [(0, 1), (200, 0), (3000, 1)])
        r = Run()
        r.xfields.append((90000, END, "rstn", "x"))
        text = r.pinlog()
        self.assertIn("3600 40 00 00 00 00 x", text)
        p = self.pins(text)
        self.assertEqual((p.rstn[3599], p.rstn[3600], p.rstn[3999]), (1, -1, -1))
        # pin-log start lines put by hand
        r = Run()
        r.start_lines = ["start 40", "start 60"]
        r.after_end = ["start 70"]
        text = r.pinlog()
        self.assertEqual(self.tail(text, 4), ["start 40", "start 60", "end 4000", "start 70"])
        self.assertEqual(self.pins(text).n, 4000)

    def test_r4_scenarios_hold_their_values(self):
        csn_falls = lambda w: [t for t, v in w.changes(CSN) if v == 0]      # noqa: E731
        win = [20000 + 1000 * i for i in range(6)] + [26000, 26500]
        a, b = base(15000, 19000, prep=pullup_boot)
        for run in (a, b):
            w = self.parse(run)
            self.assertEqual(w.changes("rst_n"), [(0, 0), (3000, 1)])
            self.assertEqual(w.changes("bench_start"), [(0, 0), (9000, 1)])
            self.assertEqual(w.changes("ui_in_1"), [(0, 0), (1000, 1)])
            self.assertEqual(csn_falls(w), [1500, 4000, 5000, 6000, 7000] + win)
            self.assertEqual(w.value_at(CSN, 7899), 0)
            self.assertEqual(w.value_at(CSN, 7900), 1)
            text = run.pinlog()
            self.assertEqual(self.tail(text), ["start 360", "end 4000"])
            p = self.pins(text)
            self.assertEqual((p.rstn[119], p.rstn[120], p.ui[39] & 2, p.ui[40] & 2), (0, 1, 0, 2))
        a, _ = base(15000, 19000, prep=several_resets)
        w = self.parse(a)
        self.assertEqual(w.changes("rst_n"), [(0, 0), (500, 1), (2000, 0), (3000, 1)])
        self.assertEqual(csn_falls(w), [1100, 2100, 3050] + win)
        self.assertEqual(w.value_at(CSN, 3950), 1)
        self.assertEqual(self.tail(a.pinlog()), ["start 160", "end 4000"])
        a, _ = base(15000, 19000, prep=x_release)
        p = self.pins(a.pinlog())
        self.assertEqual((p.rstn[0], p.rstn[119], p.rstn[120]), (-1, -1, 1))
        self.assertEqual(self.tail(a.pinlog()), ["start 360", "end 4000"])
        a, _ = base(15000, 19000, prep=lambda r: x_release(r, x_from=2000, pull=2500))
        p = self.pins(a.pinlog())
        self.assertEqual((p.rstn[79], p.rstn[80], p.rstn[119], p.rstn[120], p.ui[99] & 2, p.ui[100] & 2),
                         (0, -1, -1, 1, 0, 2))

    def test_every_case_builds_valid_input(self):
        """Every case's recordings pass the reader checks in judge(). autonomy.py is not run: invoke() is replaced by a
        stub that stops each case (or subtest) right after its inputs are written and checked."""
        class Built(Exception):
            pass

        def stub(args):
            raise Built()
        module = sys.modules[__name__]
        saved = module.invoke
        module.invoke = stub
        try:
            result = unittest.TestResult()
            unittest.TestSuite(unittest.TestLoader().loadTestsFromTestCase(c) for c in CASE_CLASSES).run(result)
        finally:
            module.invoke = saved
        bad = [(str(t), tb) for t, tb in result.errors + result.failures if "Built" not in tb.strip().splitlines()[-1]]
        self.assertEqual(bad, [])
        self.assertGreater(len(result.errors), 100)


# ---------------------------------------------------------------------------------------------------------------
class A1A2(Base):
    def test_green_reaction_L4(self):
        # E = 15000, R = 19000, L = 4000/1000 = 4; no host difference; U = 0; both windows 4+ changes -> PASS
        self.assertPass(judge(decl(), *base(15000, 19000)))

    def test_A1_peer_never_perturbed(self):
        # B's peer line equals A's: no E. R = 19000 exists. A3-A5 are not reported when A1 fails -> {A1}
        self.assertFail(judge(decl(), *base(None, 19000)), {"A1"})

    def test_A2_dumb_playback_output_identical(self):
        # E = 15000, chip output the same in A and B: no R -> {A2}
        self.assertFail(judge(decl(), *base(15000, None)), {"A2"})

    def test_A1_A2_identical_runs(self):
        self.assertFail(judge(decl(), *base(None, None)), {"A1", "A2"})

    def test_green_E_at_time_zero(self):
        # B's peer line starts at 1 (A: 0) and returns to 0 at 2000: they differ on [0, 2000) -> E = 0 (the interval
        # [0, end) includes 0). R = 4000 (pulse on uo_out_0), L = 4. W_B = [2000, 50000]; U = 0 -> PASS.
        # r4 check: B's change at 2000 is after S = 1000 (not in (500, 1000)); the initial value is no change -> PASS
        a, b = base(None, None)
        b.init["ui_in_0"] = 1
        b.set("ui_in_0", 2000, 0)
        b.pulse("uo_out_0", 4000, 4200)
        self.assertPass(judge(decl(), a, b))


class A3(Base):
    def test_A3_R_equals_E(self):
        # E = R = 15000 -> E < R fails; L = 0 <= 8 -> {A3}
        self.assertFail(judge(decl(), *base(15000, 15000)), {"A3"})

    def test_A3_R_before_E(self):
        # R = 14000 < E = 15000; L = -1 <= 8 -> {A3}
        self.assertFail(judge(decl(), *base(15000, 14000)), {"A3"})

    def test_green_R_one_ns_after_E(self):
        # R = 15001, L = 0.001 -> PASS
        self.assertPass(judge(decl(), *base(15000, 15001)))


class A4(Base):
    def test_A4_H_equals_R(self):
        # MOSI differs from 19000 = R -> H = R, not H > R -> {A4}
        a, b = base(15000, 19000)
        b.pulse(MOSI, 19000, 19200)
        self.assertFail(judge(decl(), a, b), {"A4"})

    def test_A4_H_between_E_and_R(self):
        a, b = base(15000, 19000)
        b.pulse(MOSI, 17000, 17200)
        self.assertFail(judge(decl(), a, b), {"A4"})

    def test_A4_H_before_E(self):
        a, b = base(15000, 19000)
        b.pulse(MOSI, 12000, 12200)
        self.assertFail(judge(decl(), a, b), {"A4"})

    def test_A4_H_at_time_zero(self):
        # B's MOSI starts at 1 (A: 0) until 1000 -> H = 0 < R -> {A4} (MOSI is a host pin, not a declared line:
        # its change at 1000 = S is no r4 matter)
        a, b = base(15000, 19000)
        b.init[MOSI] = 1
        b.set(MOSI, 1000, 0)
        self.assertFail(judge(decl(), a, b), {"A4"})

    def test_A4_SCK_only(self):
        # SCK pulse at 17000 while CS_n is high: no frame, but a host pin differs -> H = 17000 -> {A4}
        a, b = base(15000, 19000)
        b.pulse(SCK, 17000, 17050)
        self.assertFail(judge(decl(), a, b), {"A4"})

    def test_A4_CS_only(self):
        # CS_n low on [17000, 17100) in B only: an empty frame (300 ns, U_B = 300/40000 = 0.75 %); H = 17000 -> {A4}
        a, b = base(15000, 19000)
        b.pulse(CSN, 17000, 17100)
        self.assertFail(judge(decl(), a, b), {"A4"})

    def test_green_H_one_ns_after_R(self):
        a, b = base(15000, 19000)
        b.pulse(MOSI, 19001, 19201)
        self.assertPass(judge(decl(), a, b))

    def test_green_host_reacts_after_R_with_extra_frame(self):
        # B's host sends one more one-byte frame at 25000 (after R = 19000): H = 25000 > R;
        # U_B = 1900/40000 = 4.75 % -> PASS
        a, b = base(15000, 19000)
        b.frame(25000, 8)
        self.assertPass(judge(decl(), a, b))

    # --- r2: J = first difference on an undeclared input; A4 needs J absent or J > R
    def test_A4_J_undeclared_ui_in_between_E_and_R(self):
        # r2 (was a gap): host-side logic toggles undeclared ui_in_1 at 17000: E 15000 < J 17000 < R 19000 -> {A4}
        a, b = base(15000, 19000)
        b.pulse("ui_in_1", 17000, 17200)
        self.assertFail(judge(decl(), a, b), {"A4"})

    def test_A4_J_equals_R(self):
        a, b = base(15000, 19000)
        b.pulse("ui_in_2", 19000, 19200)
        self.assertFail(judge(decl(), a, b), {"A4"})

    def test_A4_J_before_E(self):
        # r2: ui_in_4 differs at 12000 (before E); before r2 this was the green 'undeclared input is not E' case
        a, b = base(15000, 19000)
        b.pulse("ui_in_4", 12000, 12200)
        b.pulse("uio_in_4", 10500, 10700)
        self.assertFail(judge(decl(), a, b), {"A4"})

    def test_green_J_one_ns_after_R(self):
        a, b = base(15000, 19000)
        b.pulse("ui_in_3", 19001, 19201)
        self.assertPass(judge(decl(), a, b))

    def test_A4_J_undeclared_uio_in_while_released(self):
        # uio_oe_4 = 0 in both runs, B's uio_in_4 high on [17000, 17200) -> J = 17000 < R -> {A4}
        a, b = base(15000, 19000)
        b.pulse("uio_in_4", 17000, 17200)
        self.assertFail(judge(decl(), a, b), {"A4"})

    def test_green_undeclared_uio_in_while_driven_in_both(self):
        # uio_oe_4 = 1 in both runs: uio_in_4 is the chip's own output, recorded as D in both -> no J -> PASS
        a, b = base(15000, 19000, prep=lambda r: r.init.__setitem__("uio_oe_4", 1))
        b.pulse("uio_in_4", 17000, 17200)
        self.assertPass(judge(decl(), a, b))

    def test_A4_J_rst_n_in_vcd(self):
        # B pulses rst_n low on [17000, 17100) -> J = 17000 < R -> A4.
        # r4 (was {A4}): every VCD now carries rst_n (the r3 vcd_rstn switch is gone). B's last release is 17100:
        # T_rel_B = 17100 > S_B = 1000 -> A7 (S < T_rel). W_B = [19000, 50000] (B's changes after 17100: 19000,
        # 19200, 30000, 40000, 50000), U_B = 0; A as base -> {A4, A7}. (Any rst_n difference after S moves that run's
        # T_rel past S; the A4-only rst_n case is Bench.test_A4_J_reset_released_at_different_times.)
        a, b = base(15000, 19000)
        b.pulse("rst_n", 17000, 17100)
        self.assertFail(judge(decl(), a, b), {"A4", "A7"})

    def test_A7_rst_n_pulse_after_R_in_vcd(self):
        # r4 (was test_green_rst_n_after_R_in_vcd, PASS): B's rst_n low on [25000, 25100): J = 25000 > R = 19000, so A4
        # holds; but T_rel_B = 25100 > S_B = 1000 -> A7. W_B = [30000, 50000], |W_B| = 20000, U_B = 0 -> {A7}
        a, b = base(15000, 19000)
        b.pulse("rst_n", 25000, 25100)
        self.assertFail(judge(decl(), a, b), {"A7"})


class A5(Base):
    def test_green_L_exactly_8(self):
        # R - E = 23000 - 15000 = 8000 ns = 8.000 bit times -> PASS
        self.assertPass(judge(decl(), *base(15000, 23000)))

    def test_A5_L_8_plus_1ns(self):
        # R - E = 8001 ns, L = 8.001 -> {A5}
        self.assertFail(judge(decl(), *base(15000, 23001)), {"A5"})

    def test_A5_L_8_plus_one_clock(self):
        # R - E = 8025 ns, L = 8.025 -> {A5}
        self.assertFail(judge(decl(), *base(15000, 23025)), {"A5"})

    def test_green_L_exactly_8_bit_time_312_5(self):
        # bit_time 312.5 ns: 8 bits = 2500 ns; R = 17500, L = 8 -> PASS (idle cap 20000 = the 10000->30000 gap)
        self.assertPass(judge(decl(bit_time_ns=312.5), *base(15000, 17500)))

    def test_A5_bit_time_312_5_plus_1ns(self):
        # R - E = 2501 ns, L = 8.0032 -> {A5}
        self.assertFail(judge(decl(bit_time_ns=312.5), *base(15000, 17501)), {"A5"})

    def test_A5_E_is_first_difference_over_all_peer_inputs(self):
        # peer_inputs ui_in_0, ui_in_1. ui_in_1 differs at 14500, ui_in_0 at 15000 -> E = 14500.
        # R = 23000 -> L = 8.5 -> {A5}. (A check that used only ui_in_0 would get L = 8 and pass.)
        a, b = base(15000, 23000)
        b.pulse("ui_in_1", 14500, 14700)
        self.assertFail(judge(decl(peer_inputs=["ui_in_0", "ui_in_1"]), a, b), {"A5"})

    def test_green_R_is_first_difference_over_all_chip_outputs(self):
        # chip_outputs uo_out_0, uo_out_1. uo_out_1 differs at 16000, uo_out_0 at 30500 -> R = 16000, L = 1 -> PASS
        # (using only uo_out_0 would give L = 15.5 and fail A5)
        a, b = base(15000, None)
        b.pulse("uo_out_1", 16000, 16200)
        b.pulse("uo_out_0", 30500, 30700)
        self.assertPass(judge(decl(chip_outputs=["uo_out_0", "uo_out_1"]), a, b))


class Pads(Base):
    def test_A2_only_undeclared_pads_differ(self):
        # E = 15000; B differs only on undeclared pads at 16000: uo_out_1, the trace-like uo_out_6, MISO uo_out_7,
        # and uio_0 driven high (oe 1, out 1) while A leaves it Z. uo_out_0 is equal -> no R -> {A2}
        a, b = base(15000, None)
        for w in ("uo_out_1", "uo_out_6", MISO, "uio_oe_0", "uio_out_0"):
            b.pulse(w, 16000, 16200)
        self.assertFail(judge(decl(), a, b), {"A2"})

    def test_green_undeclared_outputs_and_MISO_differ_before_E(self):
        # Differences on MISO (12000), uo_out_6 (12000), uo_out_1 (11000) are neither R nor H.
        # R = 19000 on uo_out_0, L = 4 -> PASS (counting them as R gives R < E, as H gives H < R)
        a, b = base(15000, 19000)
        b.pulse(MISO, 12000, 12200)
        b.pulse("uo_out_6", 12000, 12200)
        b.pulse("uo_out_1", 11000, 11200)
        self.assertPass(judge(decl(), a, b))

    def test_green_uio_Z_vs_Z_with_different_uio_out(self):
        # chip_outputs uo_out_0, uio_2. uio_oe_2 = 0 in both runs, B's uio_out_2 high on [12000, 12500):
        # drive Z vs Z, no difference, no change in either window. R = 19000 (uo_out_0), L = 4 -> PASS
        a, b = base(15000, 19000)
        b.pulse("uio_out_2", 12000, 12500)
        self.assertPass(judge(decl(chip_outputs=["uo_out_0", "uio_2"]), a, b))

    def test_green_uio_oe_alone_is_R(self):
        # chip_outputs uio_2; uio_out_2 = 0 in both. B: uio_oe_2 = 1 on [19000, 19200): drive 0 vs Z -> R = 19000,
        # L = 4. W_A from ui_in_0 only: [10000, 30000], |W_A| = 20000; |W_B| = 20000; U = 0 -> PASS
        # r2: uio_in_2 is declared a peer input (an open-drain style line), so it is not part of J; with uio_in_2
        # undeclared, see test_green_undeclared_uio_in_when_only_one_run_drives (r3: not compared)
        a, b = base(15000, None)
        b.pulse("uio_oe_2", 19000, 19200)
        self.assertPass(judge(decl(peer_inputs=["ui_in_0", "uio_in_2"], chip_outputs=["uio_2"]), a, b))

    def test_green_undeclared_uio_in_when_only_one_run_drives(self):
        # r3 (was Unspecified.test_undeclared_uio_in_when_only_one_run_drives, observed): chip_outputs uio_2, uio_in_2
        # undeclared. B drives uio_2 (oe 1, out 0) on [19000, 19200), A leaves it released: drive 0 vs Z -> R = 19000,
        # L = 4. For J, B's uio_in_2 is D there; r3: 'A、B 任一次为 D 的时段不比' -> not compared; all other inputs
        # equal -> no J. W_A = [10000, 30000] (ui_in_0 only), W_B adds 15000, 15200, 19000, 19200; U = 0 -> PASS
        a, b = base(15000, None)
        b.pulse("uio_oe_2", 19000, 19200)
        self.assertPass(judge(decl(chip_outputs=["uio_2"]), a, b))

    def test_A3_uio_driven_vs_Z_before_E(self):
        # chip_outputs uio_2. B drives uio_2 low (oe 1, out 0) on [12000, 12200): drive 0 vs Z -> R = 12000 < E -> {A3}
        # (r2: uio_in_2 declared, as above, so J stays out of it)
        a, b = base(15000, None)
        b.pulse("uio_oe_2", 12000, 12200)
        self.assertFail(judge(decl(peer_inputs=["ui_in_0", "uio_in_2"], chip_outputs=["uio_2"]), a, b), {"A3"})

    def test_green_minimal_vcd_notes_missing_input_pads(self):
        # r2: only ui_in_0, uo_out_0 and the three host pins recorded. Missing declared lines or host pins are input
        # errors; missing other input pads get a NOTE line each (r2 §3.2, J) -> PASS
        # r4: rst_n and bench_start stay in the VCD (the bench convention asks for them; they are not in WIRES)
        a, b = base(15000, 19000)
        for r in (a, b):
            r.omit |= set(WIRES) - {"ui_in_0", "uo_out_0", MOSI, CSN, SCK}
        r = judge(decl(), a, b)
        self.assertPass(r)
        self.assertIn("NOTE", r.out + r.err, r)

    def test_green_uio_out_change_while_driven(self):
        # uio_oe_2 = 1 throughout in both runs, B's uio_out_2 high on [19000, 19200) -> R = 19000, L = 4 -> PASS
        a, b = base(15000, None, prep=lambda r: r.init.__setitem__("uio_oe_2", 1))
        b.pulse("uio_out_2", 19000, 19200)
        self.assertPass(judge(decl(chip_outputs=["uio_2"]), a, b))

    def test_green_peer_on_uio_in(self):
        # peer_inputs uio_in_3 (rises 10000, falls 30000 in both); B low [15000, 15200) -> E = 15000; R = 19000: PASS
        a, b = base(None, 19000, prep=lambda r: r.set("uio_in_3", 10000, 1).set("uio_in_3", 30000, 0))
        b.pulse("uio_in_3", 15000, 15200)
        self.assertPass(judge(decl(peer_inputs=["uio_in_3"]), a, b))


class Interval(Base):
    def test_green_runs_of_different_length(self):
        # B ends at 60000, A at 100000: interval [0, 60000); E = 15000, R = 19000 inside -> PASS
        a, b = base(15000, 19000)
        b.end = 60000
        self.assertPass(judge(decl(), a, b))

    def test_A2_R_after_the_shorter_run_ends(self):
        # A ends at 60000; B's only chip difference is at 70000, outside [0, 60000) -> no R -> {A2}
        a, b = base(15000, None)
        a.end = 60000
        b.pulse("uo_out_0", 70000, 70200)
        self.assertFail(judge(decl(), a, b), {"A2"})

    def test_A2_R_exactly_at_min_end(self):
        # A ends at 60000; B's chip difference starts at 60000: not in [0, 60000) -> {A2}
        a, b = base(15000, None)
        a.end = 60000
        b.pulse("uo_out_0", 60000, 60200)
        self.assertFail(judge(decl(), a, b), {"A2"})

    def test_green_R_last_ns_before_min_end(self):
        # A ends at 60000. B: ui_in_0 high on [52500, 52700) (A: 0) -> E = 52500; uo_out_0 high from 59999 -> R = 59999;
        # L = 7.499 -> PASS
        a, b = base(None, None)
        a.end = 60000
        b.pulse("ui_in_0", 52500, 52700)
        b.pulse("uo_out_0", 59999, 60199)
        self.assertPass(judge(decl(), a, b))

    def test_A1_E_exactly_at_min_end(self):
        # A ends at 60000. B: chip difference at 55000 (R exists), peer difference only from 60000 -> no E -> {A1}
        a, b = base(None, None)
        a.end = 60000
        b.pulse("uo_out_0", 55000, 55200)
        b.pulse("ui_in_0", 60000, 60200)
        self.assertFail(judge(decl(), a, b), {"A1"})


class Link(Base):
    """A6: U_X = sum of the full cost of frames [s, e) overlapping W_X = [w0, w1] (s <= w1 and e > w0, r2) / |W_X|
    <= 30 %. In base(), w0 = 10000 and w1 = 50000 for both runs."""

    def test_green_U_exactly_30pct(self):
        # U_A = U_B = 12000 / 40000 = 0.30 -> PASS (catches float 0.3 or a strict '<')
        self.assertPass(judge(decl(), *base(15000, 19000, prep=frames_30pct)))

    def test_A6_one_empty_frame_over(self):
        # + one empty frame at 27000: 12300 / 40000 = 30.75 % -> {A6}
        def prep(r):
            frames_30pct(r)
            r.frame(27000, 0)
        self.assertFail(judge(decl(), *base(15000, 19000, prep=prep)), {"A6"})

    def test_A6_only_B_over(self):
        # A: 30 %. B: + an empty frame at 27000 (H = 27000 > R = 19000, so A4 holds): U_B = 30.75 % -> {A6}
        a, b = base(15000, 19000, prep=frames_30pct)
        b.frame(27000, 0)
        self.assertFail(judge(decl(), a, b), {"A6"})

    def test_A6_frame_starting_at_window_start_counts(self):
        # + an empty frame starting exactly at 10000 (first change; W includes both ends): 12300 -> {A6}
        def prep(r):
            frames_30pct(r)
            r.frame(10000, 0)
        self.assertFail(judge(decl(), *base(15000, 19000, prep=prep)), {"A6"})

    def test_A6_frame_starting_at_window_end_counts(self):
        # + an empty frame starting exactly at 50000 (last change): 12300 -> {A6}
        def prep(r):
            frames_30pct(r)
            r.frame(50000, 0)
        self.assertFail(judge(decl(), *base(15000, 19000, prep=prep)), {"A6"})

    def test_A6_frame_starting_1ns_before_window_overlaps(self):
        # r2 (was green): + a one-byte frame [9999, 10899): s <= w1 and e = 10899 > w0 -> counted in full:
        # 12000 + 1900 = 13900 -> 34.75 % -> {A6}
        def prep(r):
            frames_30pct(r)
            r.frame(9999, 8)
        self.assertFail(judge(decl(), *base(15000, 19000, prep=prep)), {"A6"})

    def test_green_frame_ending_exactly_at_window_start(self):
        # r2: + a one-byte frame [9100, 10000): e = w0, not e > w0 -> not counted -> 12000 -> PASS
        def prep(r):
            frames_30pct(r)
            r.frame(9100, 8)
        self.assertPass(judge(decl(), *base(15000, 19000, prep=prep)))

    def test_A6_frame_ending_1ns_inside_window(self):
        # r2: + a one-byte frame [9101, 10001): e > w0 -> counted -> 13900 -> {A6}
        def prep(r):
            frames_30pct(r)
            r.frame(9101, 8)
        self.assertFail(judge(decl(), *base(15000, 19000, prep=prep)), {"A6"})

    def test_A6_long_frame_from_before_window(self):
        # r2 (was a gap): CS_n low on [5000, 60010) with 400 SCK rises (50 bytes) inside W: the frame overlaps W ->
        # (8*8*50 + 12) x 25 = 80300 -> U = 200.75 % -> {A6} (400 is a multiple of 8: no A7)
        def prep(r):
            r.set(CSN, 5000, 0)
            for i in range(400):
                r.pulse(SCK, 20050 + 100 * i, 20100 + 100 * i)
            r.set(CSN, 60010, 1)
        self.assertFail(judge(decl(), *base(15000, 19000, prep=prep)), {"A6"})

    def test_A6_A7_partial_byte_is_rounded_up(self):
        # r2: 6 one-byte frames (11400) + a frame with 1 SCK rise: rounded up to 1 byte = 1900 -> 13300 = 33.25 %
        # -> A6, and A7 for the 1-rise frame. (Rounding down would give 11700 = 29.25 %, a fraction 11900 = 29.75 %.)
        def prep(r):
            for i in range(6):
                r.frame(20000 + 1000 * i, 8)
            r.frame(26000, 1)
        self.assertFail(judge(decl(), *base(15000, 19000, prep=prep)), {"A6", "A7"})

    def test_green_frame_starting_1ns_after_window(self):
        def prep(r):
            frames_30pct(r)
            r.frame(50001, 8)
        self.assertPass(judge(decl(), *base(15000, 19000, prep=prep)))

    def test_green_frames_outside_window_not_counted(self):
        # 8 one-byte frames + a 7-SCK frame before 10000 (the last ends at 9800); 47 one-byte frames + a 9-SCK frame
        # after 50000. None overlaps W: U = 0, and A7 looks only at frames counted in U -> PASS
        # (r4: host frames, not declared lines, so their place after S = 1000 is no bench matter)
        def prep(r):
            for i in range(8):
                r.frame(1000 + 1000 * i, 8)
            r.frame(9000, 7)
            for i in range(47):
                r.frame(51000 + 1000 * i, 8)
            r.frame(98000, 9)
        self.assertPass(judge(decl(), *base(15000, 19000, prep=prep)))

    def test_green_40_empty_frames_cost_G(self):
        # 40 empty frames (CS_n low 100 ns, no SCK) at 20000 + 200i: 40 x 300 = 12000 -> 30 % -> PASS
        def prep(r):
            for i in range(40):
                r.frame(20000 + 200 * i, 0)
        self.assertPass(judge(decl(), *base(15000, 19000, prep=prep)))

    def test_A6_41_empty_frames_cost_G(self):
        # 41 x 300 = 12300 -> 30.75 % -> {A6} (a check that skips frames with no bytes passes this)
        def prep(r):
            for i in range(41):
                r.frame(20000 + 200 * i, 0)
        self.assertFail(judge(decl(), *base(15000, 19000, prep=prep)), {"A6"})

    def test_green_two_byte_frames(self):
        # 3 frames of 16 SCK rises (2 bytes, (128 + 12) x 25 = 3500 each) = 10500, + 5 empty = 1500 -> 12000: PASS
        def prep(r):
            for i in range(3):
                r.frame(20000 + 2000 * i, 16)
            for j in range(5):
                r.frame(26000 + 200 * j, 0)
        self.assertPass(judge(decl(), *base(15000, 19000, prep=prep)))

    def test_A6_two_byte_frames_plus_one(self):
        def prep(r):
            for i in range(3):
                r.frame(20000 + 2000 * i, 16)
            for j in range(6):
                r.frame(26000 + 200 * j, 0)
        self.assertFail(judge(decl(), *base(15000, 19000, prep=prep)), {"A6"})

    # r2: d_spi must be an integer >= 8, so the former d_spi = 4 cases are declaration errors (DeclErrors)

    def test_green_g_cycles_zero_is_accepted(self):
        # r2: g_cycles 0 is allowed. d_spi 10, g_cycles 0: one-byte frame = 8*10*25 = 2000, empty frame = 0.
        # 6 one-byte + 10 empty = 12000 -> 30 % -> PASS (with g_cycles 12 the empties alone add 3000)
        def prep(r):
            for i in range(6):
                r.frame(20000 + 1000 * i, 8)
            for j in range(10):
                r.frame(27000 + 200 * j, 0)
        self.assertPass(judge(decl(d_spi=10, g_cycles=0), *base(15000, 19000, prep=prep)))

    def test_green_decl_d_spi_16_g_32_exactly_30pct(self):
        # d_spi 16, g_cycles 32: one-byte frame = (8*16*1 + 32) x 25 = 4000; 3 frames = 12000 -> 30 % -> PASS
        def prep(r):
            for i in range(3):
                r.frame(20000 + 1000 * i, 8)
        self.assertPass(judge(decl(d_spi=16, g_cycles=32), *base(15000, 19000, prep=prep)))

    def test_A6_decl_d_spi_16_g_32_one_frame_over(self):
        # 4 frames x 4000 = 16000 -> 40 % -> {A6}; with the defaults 8 / 12 they cost 4 x 1900 = 7600 = 19 % (green),
        # so this red case shows the declared d_spi / g_cycles are used
        def prep(r):
            for i in range(4):
                r.frame(20000 + 1000 * i, 8)
        self.assertFail(judge(decl(d_spi=16, g_cycles=32), *base(15000, 19000, prep=prep)), {"A6"})

    def test_A6_idle_over_64_bits_is_capped(self):
        # idle_runs(9, 10): cost 9 x 1900 + 10 x 300 = 20100. U_A = 20100 / 66000 = 30.45 % > 30 % -> {A6}
        # (U_B = 20100 / 67500 = 29.8 %). Without the cap U_A = 20100 / 191000 = 10.5 % would pass.
        self.assertFail(judge(decl(), *idle_runs(9, 10)), {"A6"})

    def test_green_idle_capped_exactly_30pct(self):
        # idle_runs(9, 9): cost 19800; U_A = 19800 / 66000 = 30 % exactly; U_B = 29.3 % -> PASS
        self.assertPass(judge(decl(), *idle_runs(9, 9)))

    def test_green_uio_out_under_oe0_does_not_open_window(self):
        # chip_outputs uo_out_0, uio_2. A and B: uio_out_2 high on [2000, 3000) with uio_oe_2 = 0 (drive stays Z:
        # no change). 8 one-byte frames start at 3100 + 950i (3100 ... 9750); only the last, [9750, 10650), overlaps
        # W = [10000, 50000] (r2) -> U = 1900 / 40000 = 4.75 % -> PASS. Opening W at 2000 would count all 8:
        # |W| = 48000, U = 15200 / 48000 = 31.7 % (A6 red). (r4: 2000 is after S = 1000, no bench matter; the same
        # wire inside (T_rel, S) is Unspecified.test_uio_out_under_oe0_between_T_rel_and_S)
        def prep(r):
            r.pulse("uio_out_2", 2000, 3000)
            for i in range(8):
                r.frame(3100 + 950 * i, 8)
        self.assertPass(judge(decl(chip_outputs=["uo_out_0", "uio_2"]), *base(15000, 19000, prep=prep)))


class A7(Base):
    def test_A7_seven_SCK_rises_in_window(self):
        # frame at 20000 with 7 SCK rises: counted in U, 7 is not a multiple of 8 -> {A7}
        # (its cost is at most (56 + 12) x 25 = 1700 = 4.25 %, so A6 holds under any reading)
        self.assertFail(judge(decl(), *base(15000, 19000, prep=lambda r: r.frame(20000, 7))), {"A7"})

    def test_A7_nine_SCK_rises_in_window(self):
        self.assertFail(judge(decl(), *base(15000, 19000, prep=lambda r: r.frame(20000, 9))), {"A7"})

    def test_A7_unterminated_frame_in_window(self):
        # CS_n falls at 45000 (in W) and stays low to the end of the record; 7 SCK rises -> {A7}
        self.assertFail(judge(decl(), *base(15000, 19000, prep=lambda r: r.frame(45000, 7, close=False))), {"A7"})

    def test_A7_frame_after_CS_low_from_time_zero(self):
        # CS_n low at time 0 (a frame starting at 0, outside W), high at 5000; frame at 20000 with 7 rises -> {A7}
        def prep(r):
            r.init[CSN] = 0
            r.set(CSN, 5000, 1)
            r.frame(20000, 7)
        self.assertFail(judge(decl(), *base(15000, 19000, prep=prep)), {"A7"})

    def test_A7_CS_low_from_time_zero_across_window(self):
        # r2 (was green): CS_n low from time 0 to 60000 -> frame [0, 60000) overlaps W -> counted; 7 SCK rises
        # -> A7 (rounded up to 1 byte = 1900 = 4.75 %, no A6) -> {A7}
        def prep(r):
            r.init[CSN] = 0
            for i in range(7):
                r.pulse(SCK, 20000 + 100 * i, 20050 + 100 * i)
            r.set(CSN, 60000, 1)
        self.assertFail(judge(decl(), *base(15000, 19000, prep=prep)), {"A7"})

    def test_green_SCK_rise_at_the_instant_CS_falls_counts(self):
        # r2 (was Unspecified): CS_n falls at 20000 and SCK rises at 20000, then 7 more rises: the coincident rise
        # is inside the frame -> 8 rises -> PASS
        def prep(r):
            r.set(CSN, 20000, 0)
            for i in range(8):
                r.pulse(SCK, 20000 + 100 * i, 20050 + 100 * i)
            r.set(CSN, 20900, 1)
        self.assertPass(judge(decl(), *base(15000, 19000, prep=prep)))

    def test_A7_SCK_rise_at_the_instant_CS_rises_does_not_count(self):
        # r2: rises at 20050 ... 20750, CS_n rises at 20750: that rise is outside the frame -> 7 rises -> {A7}
        def prep(r):
            r.set(CSN, 20000, 0)
            for i in range(8):
                r.pulse(SCK, 20050 + 100 * i, 20090 + 100 * i)
            r.set(CSN, 20750, 1)
        self.assertFail(judge(decl(), *base(15000, 19000, prep=prep)), {"A7"})

    def test_A7_only_simultaneous_changes_in_window(self):
        # r2 (was Unspecified): A's only declared changes are ui_in_0 and uo_out_1 both at 10000: changes at one
        # time only, window length 0 -> A7. B: E = 15000, R = 19000, L = 4, A1-A5 hold (A6 left open)
        a = Run()
        a.set("ui_in_0", 10000, 1).set("uo_out_1", 10000, 1)
        b = a.copy()
        b.pulse("ui_in_0", 15000, 15200)
        b.pulse("uo_out_0", 19000, 19200)
        self.assertFail(judge(decl(chip_outputs=["uo_out_0", "uo_out_1"]), a, b), {"A7"}, exact=False,
                        absent={"A1", "A2", "A3", "A4", "A5"})

    def test_green_SCK_rises_outside_any_frame(self):
        # 7 SCK rises in W while CS_n is high: no frame -> PASS
        def prep(r):
            for i in range(7):
                r.pulse(SCK, 20000 + 100 * i, 20050 + 100 * i)
        self.assertPass(judge(decl(), *base(15000, 19000, prep=prep)))

    def test_A7_run_A_window_has_one_change(self):
        # A: ui_in_0 rises at 10000, nothing else on declared lines (1 change). B: + ui_in_0 low [15000, 15200) (E),
        # uo_out_0 high [19000, 19200) (R), L = 4. -> A7; A1-A5 hold (A6 is left open: |W_A| = 0)
        a = Run()
        a.set("ui_in_0", 10000, 1)
        b = a.copy()
        b.pulse("ui_in_0", 15000, 15200)
        b.pulse("uo_out_0", 19000, 19200)
        self.assertFail(judge(decl(), a, b), {"A7"}, exact=False, absent={"A1", "A2", "A3", "A4", "A5"})

    def test_A7_run_A_window_has_no_change(self):
        a = Run()
        b = a.copy()
        b.pulse("ui_in_0", 15000, 15200)
        b.pulse("uo_out_0", 19000, 19200)
        self.assertFail(judge(decl(), a, b), {"A7"}, exact=False, absent={"A1", "A2", "A3", "A4", "A5"})

    def test_A7_run_B_window_has_one_change(self):
        # A: ui_in_0 high [10000, 10200), uo_out_0 high [12000, 12200). B: ui_in_0 stays 0 (E = 10000),
        # uo_out_0 rises at 12000 and stays (its only change): equal on [12000, 12200), R = 12200, L = 2.2 -> A7
        a = Run()
        a.pulse("ui_in_0", 10000, 10200).pulse("uo_out_0", 12000, 12200)
        b = Run()
        b.set("uo_out_0", 12000, 1)
        self.assertFail(judge(decl(), a, b), {"A7"}, exact=False, absent={"A1", "A2", "A3", "A4", "A5"})


class Overrides(Base):
    def test_k_override_passes_and_is_marked(self):
        # R - E = 9000: L = 9 -> without --k {A5}; with --k 10 PASS + marker
        a, b = base(15000, 24000)
        self.assertFail(judge(decl(), a, b), {"A5"})
        self.assertPass(judge(decl(), a, b, extra=["--k", "10"]), marker=True)

    def test_k_override_equal_to_default_is_still_marked(self):
        self.assertPass(judge(decl(), *base(15000, 19000), extra=["--k", "8"]), marker=True)

    def test_k_override_marks_a_fail_verdict(self):
        # L = 4 > 2 -> {A5} + marker
        self.assertFail(judge(decl(), *base(15000, 19000), extra=["--k", "2"]), {"A5"}, marker=True)

    def test_x_override_both_ways(self):
        # 8 one-byte frames (15200) + 3 empty (900) = 16100 / 40000 = 40.25 % -> default {A6}.
        # --x 50: PASS whether 50 means 50 % or a fraction 50. --x 0.35: FAIL whether it means 0.35 % or 35 %.
        def prep(r):
            for i in range(8):
                r.frame(20000 + 1000 * i, 8)
            for j in range(3):
                r.frame(28000 + 200 * j, 0)
        a, b = base(15000, 19000, prep=prep)
        self.assertFail(judge(decl(), a, b), {"A6"})
        self.assertPass(judge(decl(), a, b, extra=["--x", "50"]), marker=True)
        self.assertFail(judge(decl(), a, b, extra=["--x", "0.35"]), {"A6"}, marker=True)

    def test_gap_override_huge_switches_the_cap_off(self):
        # idle_runs(9, 10) fails A6 at the 64-bit cap (see Link); --gap 1e9 (bits or ns alike) means no cap:
        # U_A = 20100 / 191000 = 10.5 %, U_B = 20100 / 191000 -> PASS + marker
        self.assertPass(judge(decl(), *idle_runs(9, 10), extra=["--gap", "1000000000"]), marker=True)

    def test_k_override_decimal_bit_time_is_exact(self):
        # bit_time 100.1 ns (decimal, not a binary fraction). R - E = 1001 ns -> L = 1001 / 100.1 = 10 exactly.
        # default k: {A5}; --k 10: PASS + marker (Fraction(float(100.1)) would make L slightly > 10)
        a, b = base(15000, 16001)
        self.assertFail(judge(decl(bit_time_ns=100.1), a, b), {"A5"})
        self.assertPass(judge(decl(bit_time_ns=100.1), a, b, extra=["--k", "10"]), marker=True)

    def test_x_is_a_fraction(self):
        # r2: '--x 是比例，0.3 = 30 %'. U = 16100 / 40000 = 0.4025: --x 0.4 -> {A6}; --x 0.41 -> PASS;
        # --x 35 = 3500 % -> PASS; all marked
        def prep(r):
            for i in range(8):
                r.frame(20000 + 1000 * i, 8)
            for j in range(3):
                r.frame(28000 + 200 * j, 0)
        a, b = base(15000, 19000, prep=prep)
        self.assertFail(judge(decl(), a, b, extra=["--x", "0.4"]), {"A6"}, marker=True)
        self.assertPass(judge(decl(), a, b, extra=["--x", "0.41"]), marker=True)
        self.assertPass(judge(decl(), a, b, extra=["--x", "35"]), marker=True)

    def test_gap_is_in_bit_times(self):
        # r2: '--gap 以位时间计'. idle_runs(9, 10), cost 20100:
        # --gap 200 -> cap 200000 ns >= the 189000 gap: |W_A| = 191000, U_A = 10.5 %, |W_B| = 191000 -> PASS;
        # --gap 10 -> cap 10000 ns: |W_A| = 1000 + 10000 + 1000 = 12000, U_A = 167 % -> {A6}
        self.assertPass(judge(decl(), *idle_runs(9, 10), extra=["--gap", "200"]), marker=True)
        self.assertFail(judge(decl(), *idle_runs(9, 10), extra=["--gap", "10"]), {"A6"}, marker=True)

    def test_clock_override_equal_to_default_is_marked(self):
        # r2: --clock is a calibration option like --k: used -> marked
        self.assertPass(judge(decl(), *base(15000, 19000), extra=["--clock", "25"]), marker=True)


class Pinlog(Base):
    """Same scenarios as a W6-C5 pin log; cycle n is at n x 25 ns; record N = 4000 cycles.
    r4: RSTN 0 on cycles 0-19, 1 from cycle 20 (T_rel = 500); 'start 40' (S = 1000) just before 'end 4000'."""

    def test_pinlog_green_L_exactly_8(self):
        # E at cycle 600 (15000 ns), R at cycle 920 (23000 ns): L = 320 x 25 / 1000 = 8 -> PASS
        self.assertPass(judge(decl(), *base(15000, 23000), fmt="pinlog"))

    def test_pinlog_A5_one_cycle_over(self):
        # R at cycle 921: L = 8.025 -> {A5}
        self.assertFail(judge(decl(), *base(15000, 23025), fmt="pinlog"), {"A5"})

    def test_pinlog_A3_same_cycle(self):
        self.assertFail(judge(decl(), *base(15000, 15000), fmt="pinlog"), {"A3"})

    def test_pinlog_A1(self):
        self.assertFail(judge(decl(), *base(None, 19000), fmt="pinlog"), {"A1"})

    def test_pinlog_A2(self):
        self.assertFail(judge(decl(), *base(15000, None), fmt="pinlog"), {"A2"})

    def test_pinlog_A4_mosi(self):
        a, b = base(15000, 19000)
        b.pulse(MOSI, 17000, 17200)
        self.assertFail(judge(decl(), a, b, fmt="pinlog"), {"A4"})

    def test_pinlog_green_U_exactly_30pct(self):
        self.assertPass(judge(decl(), *base(15000, 19000, prep=frames_30pct), fmt="pinlog"))

    def test_pinlog_A6_one_empty_frame_over(self):
        def prep(r):
            frames_30pct(r)
            r.frame(27000, 0)
        self.assertFail(judge(decl(), *base(15000, 19000, prep=prep), fmt="pinlog"), {"A6"})

    def test_pinlog_A7_seven_SCK_rises(self):
        self.assertFail(judge(decl(), *base(15000, 19000, prep=lambda r: r.frame(20000, 7)), fmt="pinlog"), {"A7"})

    def test_pinlog_X_in_both_runs_is_not_a_difference(self):
        # UO field X on cycles [480, 500) in A and B: X equals X -> no difference; R = 19000 -> PASS
        a, b = base(15000, 19000, prep=lambda r: r.xfields.append((12000, 12500, "uo", "xx")))
        self.assertPass(judge(decl(), a, b, fmt="pinlog"))

    def test_pinlog_X_only_in_A_is_a_difference(self):
        # UO field X on [12000, 12500) in A only: uo_out_0 X vs 0 -> R = 12000 < E = 15000 -> {A3}
        a, b = base(15000, 19000)
        a.xfields.append((12000, 12500, "uo", "xx"))
        self.assertFail(judge(decl(), a, b, fmt="pinlog"), {"A3"})

    def test_pinlog_X_and_Z_fields_are_equal(self):
        # A writes 'xx', B writes 'zz' for the same cycles: both read as the third value X -> equal -> PASS
        a, b = base(15000, 19000)
        a.xfields.append((12000, 12500, "uo", "xx"))
        b.xfields.append((12000, 12500, "uo", "zz"))
        self.assertPass(judge(decl(), a, b, fmt="pinlog"))

    def test_pinlog_uio_out_X_under_oe0_is_not_a_difference(self):
        # chip_outputs uo_out_0, uio_2. A's UIOO field X on [12000, 12500), uio_oe_2 = 0 in both: drive Z vs Z -> PASS
        a, b = base(15000, 19000)
        a.xfields.append((12000, 12500, "uioo", "xx"))
        self.assertPass(judge(decl(chip_outputs=["uo_out_0", "uio_2"]), a, b, fmt="pinlog"))

    def test_pinlog_uio_oe_X_vs_0_is_a_difference(self):
        # A's UIOE field X on [12000, 12500): drive X vs Z -> R = 12000 < E -> {A3}
        # r2: all uio_in_k are declared peer inputs (their UIO field is equal in A and B, so E stays 15000), which
        # keeps J out of it; with them undeclared see test_pinlog_A4_undeclared_uio_in_when_oe_is_X_in_one_run
        a, b = base(15000, 19000)
        a.xfields.append((12000, 12500, "uioe", "xx"))
        d = decl(peer_inputs=["ui_in_0"] + [f"uio_in_{k}" for k in range(8)], chip_outputs=["uo_out_0", "uio_2"])
        self.assertFail(judge(d, a, b, fmt="pinlog"), {"A3"})

    def test_pinlog_A4_undeclared_uio_in_when_oe_is_X_in_one_run(self):
        # r3 (was Unspecified.test_pinlog_undeclared_uio_in_when_oe_is_X_in_one_run, observed): A's UIOE field X on
        # [12000, 12500), B's 0; all uio_in undeclared, chip_outputs uo_out_0 only. A's uio_in_k counts as X (oe X),
        # which is not D; B's is its released value 0; r3: '其余按值比，X 只与 X 相等' -> J = 12000 < R = 19000.
        # E = 15000, L = 4, U = 0 -> {A4}
        a, b = base(15000, 19000)
        a.xfields.append((12000, 12500, "uioe", "xx"))
        self.assertFail(judge(decl(), a, b, fmt="pinlog"), {"A4"})

    def test_pinlog_uio_oe_X_in_both_runs_is_equal(self):
        a, b = base(15000, 19000, prep=lambda r: r.xfields.append((12000, 12500, "uioe", "xx")))
        self.assertPass(judge(decl(chip_outputs=["uo_out_0", "uio_2"]), a, b, fmt="pinlog"))

    def test_pinlog_X_on_UI_in_one_run_is_a_host_difference(self):
        # A's UI field X on [12000, 12500): ui_in_0 X vs 1 -> E = 12000; host pins X vs (0, 1, 0) -> H = 12000;
        # R = 19000, L = 7, but H <= R -> {A4}
        a, b = base(15000, 19000)
        a.xfields.append((12000, 12500, "ui", "xx"))
        self.assertFail(judge(decl(), a, b, fmt="pinlog"), {"A4"})

    def test_pinlog_CS_X_to_0_starts_a_frame(self):
        # Both runs: UI field X on [20000, 20100), then CS_n = 0 from 20100 with 7 SCK rises.
        # CS_n goes from X (not 0) to 0 -> a frame starts at 20100, in W -> 7 rises -> {A7}
        def prep(r):
            r.xfields.append((20000, 20100, "ui", "xx"))
            r.frame(20100, 7)
        self.assertFail(judge(decl(), *base(15000, 19000, prep=prep), fmt="pinlog"), {"A7"})

    def test_pinlog_green_R_last_cycle_before_min_end(self):
        # A: N = 2400 (ends 60000 ns), B: N = 4000. B: ui_in_0 high [52500, 52700) -> E = 52500;
        # uo_out_0 high from cycle 2399 (59975 ns) -> R = 59975, L = 7.475 -> PASS
        a, b = base(None, None)
        a.end = 60000
        b.pulse("ui_in_0", 52500, 52700)
        b.pulse("uo_out_0", 59975, 60175)
        self.assertPass(judge(decl(), a, b, fmt="pinlog"))

    def test_pinlog_A2_R_at_min_end(self):
        # same, R moved to cycle 2400 = 60000 ns = A's end -> outside [0, 60000) -> {A2}
        a, b = base(None, None)
        a.end = 60000
        b.pulse("ui_in_0", 52500, 52700)
        b.pulse("uo_out_0", 60000, 60200)
        self.assertFail(judge(decl(), a, b, fmt="pinlog"), {"A2"})

    @staticmethod
    def _decimal_runs(r_cycle):
        """clock_period_ns 33.3, bit_time_ns 99.9 (3 cycles), N = 500; times below are cycles.
        A: ui_in_0 high [20, 300), uo_out_0 high [350, 400). B: ui_in_0 low on cycle 56 (E = 56 x 33.3 = 1864.8 ns),
        uo_out_0 high on cycle r_cycle. r_cycle 80: R - E = 24 x 33.3 = 799.2 ns = 8 x 99.9 -> L = 8 exactly
        (float arithmetic gives 8.000000000000002); r_cycle 81: L = 25 x 33.3 / 99.9 = 8.33.
        r4: RSTN rises at cycle 5 (T_rel = 166.5 ns), 'start 10' (S = 333 ns); first declared change cycle 20."""
        a = Run(500, rel=5, start=10)
        a.set("ui_in_0", 20, 1).set("ui_in_0", 300, 0).set("uo_out_0", 350, 1).set("uo_out_0", 400, 0)
        b = a.copy()
        b.pulse("ui_in_0", 56, 57)
        b.pulse("uo_out_0", r_cycle, r_cycle + 1)
        return a, b

    def test_pinlog_decimal_periods_need_the_clock_option(self):
        # r2: clock_period_ns must be 25 -> a 33.3 declaration without --clock is an input error
        d = decl(bit_time_ns=99.9, clock_period_ns=33.3)
        self.assertInputError(judge(d, *self._decimal_runs(80), fmt="pinlog", div=1))

    def test_pinlog_decimal_periods_L_exactly_8(self):
        # r2: with --clock 33.3 the declaration is accepted (calibration, marked); L = 8 exactly -> PASS
        d = decl(bit_time_ns=99.9, clock_period_ns=33.3)
        r = judge(d, *self._decimal_runs(80), fmt="pinlog", div=1, extra=["--clock", "33.3"])
        self.assertPass(r, marker=True)

    def test_pinlog_decimal_periods_one_cycle_over(self):
        d = decl(bit_time_ns=99.9, clock_period_ns=33.3)
        r = judge(d, *self._decimal_runs(81), fmt="pinlog", div=1, extra=["--clock", "33.3"])
        self.assertFail(r, {"A5"}, marker=True)

    # --- r2: J in the pin log
    def test_pinlog_A4_J_rstn(self):
        # r2 (was a gap): B's RSTN low on [17000, 17100): rst_n is an undeclared input -> J = 17000 < R -> A4.
        # r4 (was {A4}): T_rel_B = 17100 (cycle 684) > S = 1000 -> A7 -> {A4, A7} (W_B = [19000, 50000], U_B = 0)
        a, b = base(15000, 19000)
        b.pulse("rst_n", 17000, 17100)
        self.assertFail(judge(decl(), a, b, fmt="pinlog"), {"A4", "A7"})

    def test_pinlog_A7_rstn_pulse_after_R(self):
        # r4 (was test_pinlog_green_rstn_after_R, PASS): B's RSTN low on [25000, 25100): J = 25000 > R (A4 holds);
        # T_rel_B = 25100 > S = 1000 -> A7; W_B = [30000, 50000], U_B = 0 -> {A7}
        a, b = base(15000, 19000)
        b.pulse("rst_n", 25000, 25100)
        self.assertFail(judge(decl(), a, b, fmt="pinlog"), {"A7"})

    def test_pinlog_A4_J_undeclared_ui_in(self):
        a, b = base(15000, 19000)
        b.pulse("ui_in_3", 16000, 16200)
        self.assertFail(judge(decl(), a, b, fmt="pinlog"), {"A4"})

    def test_pinlog_green_uio_in_differs_under_oe_X_in_both(self):
        # both runs: UIOE field X on [12000, 12500); B's uio_in_4 high on [12100, 12300): J value X in both -> equal;
        # chip_outputs uo_out_0 only -> PASS
        a, b = base(15000, 19000, prep=lambda r: r.xfields.append((12000, 12500, "uioe", "xx")))
        b.pulse("uio_in_4", 12100, 12300)
        self.assertPass(judge(decl(), a, b, fmt="pinlog"))


class DeclErrors(Base):
    """Declaration not compliant (§3.1) -> exit 2. The recordings are the green base pair."""

    def _check(self, d=None, text=None):
        a, b = base(15000, 19000)
        self.assertInputError(judge(d, a, b, decl_text=text))

    def test_host_pins_as_peer_inputs(self):
        for bad in (["ui_in_5"], ["ui_in_6"], ["ui_in_7"], ["ui_in_0", "ui_in_7"]):
            with self.subTest(peer_inputs=bad):
                self._check(decl(peer_inputs=bad))

    def test_miso_as_chip_output(self):
        for bad in (["uo_out_7"], ["uo_out_0", "uo_out_7"]):
            with self.subTest(chip_outputs=bad):
                self._check(decl(chip_outputs=bad))

    def test_wrong_direction_or_unknown_names(self):
        for field, bad in (("peer_inputs", ["uo_out_0"]), ("peer_inputs", ["uo_out_7"]), ("peer_inputs", ["uio_2"]),
                           ("peer_inputs", ["ui_in_8"]),
                           ("peer_inputs", ["uio_in_8"]), ("peer_inputs", ["foo"]), ("peer_inputs", ["UI_IN_0"]),
                           ("chip_outputs", ["ui_in_0"]), ("chip_outputs", ["ui_in_5"]),
                           ("chip_outputs", ["uio_out_2"]),
                           ("chip_outputs", ["uio_in_2"]), ("chip_outputs", ["uo_out_8"]), ("chip_outputs", ["uio_8"]),
                           ("chip_outputs", ["uo_out_0", "bar"])):
            with self.subTest(**{field: bad}):
                self._check(decl(**{field: bad}))

    def test_empty_lists(self):
        for field in ("peer_inputs", "chip_outputs"):
            with self.subTest(field=field):
                self._check(decl(**{field: []}))

    def test_missing_fields(self):
        for field in ("protocol", "reaction", "bit_time_ns", "clock_period_ns", "peer_inputs", "chip_outputs"):
            with self.subTest(missing=field):
                self._check(decl(**{field: DROP}))

    def test_empty_text_fields(self):
        for field in ("protocol", "reaction"):
            with self.subTest(field=field):
                self._check(decl(**{field: ""}))

    def test_non_positive_times(self):
        for field, v in (("bit_time_ns", 0), ("bit_time_ns", -1000), ("clock_period_ns", 0), ("clock_period_ns", -25)):
            with self.subTest(**{field: v}):
                self._check(decl(**{field: v}))

    def test_clock_period_not_25(self):
        # r2 §3.1: clock_period_ns must be 25. 1 was the 'understated clock' gap (A6 49 % -> 1.96 %)
        for v in (1, 12.5, 24, 33.3, 50):
            with self.subTest(clock_period_ns=v):
                self._check(decl(clock_period_ns=v))

    def test_clock_period_understated_with_heavy_traffic(self):
        # r2 (was a gap): 10 one-byte frames + 2 empty = 19600 ns = 49 % at 25 ns -> {A6}; declaring 1 ns -> exit 2
        def prep(r):
            for i in range(10):
                r.frame(20000 + 1000 * i, 8)
            r.frame(30000, 0)
            r.frame(30200, 0)
        a, b = base(15000, 19000, prep=prep)
        self.assertFail(judge(decl(), a, b), {"A6"})
        self.assertInputError(judge(decl(clock_period_ns=1), a, b))

    def test_d_spi_and_g_cycles_bounds(self):
        # r2: d_spi an integer >= 8, g_cycles an integer >= 0 (d_spi 4 was a Link case before r2)
        for field, v in (("d_spi", 4), ("d_spi", 7), ("d_spi", 0), ("d_spi", -8), ("d_spi", 8.5),
                         ("g_cycles", -1), ("g_cycles", 1.5)):
            with self.subTest(**{field: v}):
                self._check(decl(**{field: v}))

    def test_bad_json(self):
        self._check(text='{"protocol": "x", ')

    def test_declaration_file_missing(self):
        with tempfile.TemporaryDirectory(prefix="indep-aut-") as tmp:
            a, b = base(15000, 19000)
            (Path(tmp) / "a.vcd").write_text(a.vcd())
            (Path(tmp) / "b.vcd").write_text(b.vcd())
            r = invoke(["--decl", str(Path(tmp) / "nosuch.json"), "--a", str(Path(tmp) / "a.vcd"),
                        "--b", str(Path(tmp) / "b.vcd"), "--format", "vcd"])
        self.assertInputError(r)


class RecordErrors(Base):
    """Recording errors (§3.3) -> exit 2."""

    def test_vcd_x_value(self):
        a, b = base(15000, 19000)
        b.vcd_x.append((12000, "uo_out_3"))
        self.assertInputError(judge(decl(), a, b))

    def test_vcd_missing_declared_lines(self):
        for run, wire, d in (("a", "ui_in_0", decl()), ("b", "uo_out_0", decl()),
                             ("a", "uio_oe_2", decl(chip_outputs=["uio_2"])),
                             ("b", "uio_out_2", decl(chip_outputs=["uio_2"])),
                             ("a", "uio_in_3", decl(peer_inputs=["ui_in_0", "uio_in_3"]))):
            with self.subTest(run=run, wire=wire):
                a, b = base(15000, 19000)
                (a if run == "a" else b).omit.add(wire)
                self.assertInputError(judge(d, a, b))

    def test_vcd_missing_host_pin(self):
        for wire in (MOSI, CSN, SCK):
            for run in ("a", "b"):
                with self.subTest(wire=wire, run=run):
                    a, b = base(15000, 19000)
                    (a if run == "a" else b).omit.add(wire)
                    self.assertInputError(judge(decl(), a, b))

    def test_vcd_without_timescale(self):
        a, b = base(15000, 19000)
        self.assertInputError(judge(decl(), a.vcd().replace("$timescale 1ns $end\n", ""), b))

    def test_recording_file_missing(self):
        with tempfile.TemporaryDirectory(prefix="indep-aut-") as tmp:
            a, _ = base(15000, 19000)
            (Path(tmp) / "d.json").write_text(json.dumps(decl()))
            (Path(tmp) / "a.vcd").write_text(a.vcd())
            r = invoke(["--decl", str(Path(tmp) / "d.json"), "--a", str(Path(tmp) / "a.vcd"),
                        "--b", str(Path(tmp) / "nosuch.vcd"), "--format", "vcd"])
        self.assertInputError(r)

    def test_pinlog_given_as_vcd(self):
        a, b = base(15000, 19000)
        self.assertInputError(judge(decl(), a, b, fmt="vcd", build="pinlog"))

    def test_vcd_given_as_pinlog(self):
        a, b = base(15000, 19000)
        self.assertInputError(judge(decl(), a, b, fmt="pinlog", build="vcd"))

    def test_pinlog_without_end_line(self):
        # (r4: the cut keeps the 'start 40' line; the missing 'end' alone is the error)
        a, b = base(15000, 19000)
        text = a.pinlog()
        self.assertInputError(judge(decl(), text[:text.rindex("end ")], b, fmt="pinlog"))

    def test_unknown_format(self):
        # a command-line usage error: exit 2, no 'ERROR:' line required
        a, b = base(15000, 19000)
        self.assertInputError(judge(decl(), a, b, fmt="csv", build="vcd"), error_line=False)

    def test_missing_b_argument(self):
        with tempfile.TemporaryDirectory(prefix="indep-aut-") as tmp:
            a, _ = base(15000, 19000)
            (Path(tmp) / "d.json").write_text(json.dumps(decl()))
            (Path(tmp) / "a.vcd").write_text(a.vcd())
            r = invoke(["--decl", str(Path(tmp) / "d.json"), "--a", str(Path(tmp) / "a.vcd"), "--format", "vcd"])
        self.assertInputError(r, error_line=False)


# ---------------------------------------------------------------------------------------------------------------
class Bench(Base):
    """r4 bench convention (§3.1; T_rel and W in §3.2; A7 in §3.3). Unless a case says otherwise: base(15000, 19000)
    (E = 15000, R = 19000, L = 4, no host or undeclared difference, declared changes at 10000 ... 50000,
    W = [10000, 50000], |W| = 40000, U = 0), rst_n 0 -> 1 at 500 (T_rel = 500, cycle 20), S = 1000 (cycle 40).
    peer2() declares ui_in_1 as a second peer input, driven the same in A and B (never E)."""

    def test_A7_no_rst_n_in_both_runs(self):
        # VCD without an rst_n wire in A and B: neither run has a T_rel -> no U, A7 (not an input error, §3.1).
        # E, R, L = 4 as in base; rst_n is in neither record, the other inputs are equal -> no J -> {A7}
        a, b = base(15000, 19000)
        for r in (a, b):
            r.omit.add("rst_n")
        self.assertFail(judge(decl(), a, b), {"A7"})

    def test_A7_no_rst_n_in_one_run(self):
        # VCD without rst_n in one run: that run has no T_rel -> A7 (exit 1, not 2). E, R, L, U as in base.
        # Left open (noted): whether J sees an rst_n that only one record has (A4 or not).
        for which in ("a", "b"):
            with self.subTest(missing_in=which):
                a, b = base(15000, 19000)
                (a if which == "a" else b).omit.add("rst_n")
                r = judge(decl(), a, b)
                self.assertFail(r, {"A7"}, exact=False, absent={"A1", "A2", "A3", "A5", "A6"})
                self.note(r, f"rst_n only in the other record ({which} lacks it): A4 open")

    def test_A7_rst_n_ends_at_0(self):
        # The run's rst_n falls at 90000 and stays 0 to the end (100000; pin log cycle 3600): not 1 at the end ->
        # no T_rel, no U, A7. One run only: rst_n differs from 90000 on, J = 90000 > R = 19000 (A4 holds); the other
        # run has U = 0 -> {A7}
        for fmt in FMTS:
            for which in ("a", "b", "ab"):
                with self.subTest(fmt=fmt, which=which):
                    a, b = base(15000, 19000)
                    for name, r in (("a", a), ("b", b)):
                        if name in which:
                            r.set("rst_n", 90000, 0)
                    self.assertFail(judge(decl(), a, b, fmt=fmt), {"A7"})

    def test_pinlog_A7_rst_n_ends_at_X(self):
        # RSTN field X ('x' or 'z') on [90000, 100000) (cycles 3600-3999): not 1 at the end -> no T_rel -> A7.
        # One run only: rst_n X vs 1 from 90000, J = 90000 > R -> {A7}
        for tok in ("x", "z"):
            for which in ("a", "ab"):
                with self.subTest(token=tok, which=which):
                    a, b = base(15000, 19000)
                    for name, r in (("a", a), ("b", b)):
                        if name in which:
                            r.xfields.append((90000, END, "rstn", tok))
                    self.assertFail(judge(decl(), a, b, fmt="pinlog"), {"A7"})

    def test_no_U_for_a_run_without_T_rel(self):
        # A's host sends 8 one-byte frames at 25000 + 1000i (15200 ns, all inside W_A = [10000, 50000]); B sends none:
        # H = 25000 > R = 19000 (A4 holds). Control: U_A = 15200 / 40000 = 38 % -> {A6}.
        # Then A's rst_n falls at 90000 and stays 0 (J = 90000 > R): A has no T_rel, U_A is not computed, A7 only
        # -> {A7} (an A6 here means U was computed for a run without T_rel)
        for fmt in FMTS:
            with self.subTest(fmt=fmt):
                a, b = base(15000, 19000)
                for i in range(8):
                    a.frame(25000 + 1000 * i, 8)
                self.assertFail(judge(decl(), a, b, fmt=fmt), {"A6"})
                a.set("rst_n", 90000, 0)
                self.assertFail(judge(decl(), a, b, fmt=fmt), {"A7"})

    def test_A7_vcd_missing_bench_start_wire(self):
        # no bench_start wire: no start mark -> A7 for that run (exit 1, not 2); T_rel = 500, U = 0 -> {A7}
        for which in ("a", "b", "ab"):
            with self.subTest(which=which):
                a, b = base(15000, 19000)
                for name, r in (("a", a), ("b", b)):
                    if name in which:
                        r.omit.add("bench_start")
                self.assertFail(judge(decl(), a, b), {"A7"})

    def test_A7_vcd_bench_start_never_rises(self):
        # bench_start present, 0 at time 0, never changes: not a format error (it changes 0 times), no S -> {A7}
        for which in ("a", "ab"):
            with self.subTest(which=which):
                a, b = base(15000, 19000)
                for name, r in (("a", a), ("b", b)):
                    if name in which:
                        r.start = None
                self.assertFail(judge(decl(), a, b), {"A7"})

    def test_pinlog_A7_missing_start_line(self):
        # no 'start' line before 'end': no start mark -> {A7}
        for which in ("a", "b", "ab"):
            with self.subTest(which=which):
                a, b = base(15000, 19000)
                for name, r in (("a", a), ("b", b)):
                    if name in which:
                        r.start = None
                self.assertFail(judge(decl(), a, b, fmt="pinlog"), {"A7"})

    def test_A7_S_before_T_rel(self):
        # Both runs: rst_n rises after S = 1000 -> S < T_rel -> A7. VCD: rst_n at 2000, and at 1001 (1 ns late).
        # Pin log: RSTN at cycle 41 (1025 ns, 1 cycle late) and at cycle 80, 'start 40'.
        # No declared change before 10000; W = [10000, 50000], U = 0 -> {A7}
        for fmt, rel in (("vcd", 2000), ("vcd", 1001), ("pinlog", 1025), ("pinlog", 2000)):
            with self.subTest(fmt=fmt, rel=rel):
                a, b = base(15000, 19000, prep=lambda r, rel=rel: r.reset(0, {rel: 1}))
                self.assertFail(judge(decl(), a, b, fmt=fmt), {"A7"})

    def test_A7_S_before_T_rel_in_B_only(self):
        # B's start mark at 400 (pin log 'start 16') < T_rel = 500; A keeps S = 1000. bench_start / the start line is
        # not an input (not E, H or J) -> {A7}
        for fmt in FMTS:
            with self.subTest(fmt=fmt):
                a, b = base(15000, 19000)
                b.start = 400
                self.assertFail(judge(decl(), a, b, fmt=fmt), {"A7"})

    def test_green_S_equals_T_rel(self):
        # rst_n rises at 1000 = S (pin log: cycle 40, 'start 40'): S >= T_rel holds, (T_rel, S) is empty -> PASS
        for fmt in FMTS:
            with self.subTest(fmt=fmt):
                self.assertPass(judge(decl(), *base(15000, 19000, prep=lambda r: r.reset(0, {1000: 1})), fmt=fmt))

    def test_A7_declared_change_between_T_rel_and_S(self):
        # T_rel = 500, S = 1000. In both runs one declared line changes inside (T_rel, S): A7.
        # VCD: ui_in_1 (peer) rises at 501 (1 ns after T_rel) or at 999 (1 ns before S); uo_out_1 (chip output)
        # rises at 501; uio_oe_2 high on [600, 800) with uio_out_2 = 0 (declared drive uio_2: Z -> 0 -> Z).
        # Pin log: ui_in_1 at 525 (cycle 21, 1 cycle after T_rel) or 975 (cycle 39); uo_out_1 at 525; uio_oe_2
        # [600, 800). Equal in A and B -> E = 15000, R = 19000 stay; W opens at that change, U = 0 -> {A7}
        d = peer2(chip_outputs=["uo_out_0", "uo_out_1", "uio_2"])
        cases = (("vcd", "ui_in_1", 501), ("vcd", "ui_in_1", 999), ("vcd", "uo_out_1", 501), ("vcd", "uio_oe_2", 600),
                 ("pinlog", "ui_in_1", 525), ("pinlog", "ui_in_1", 975), ("pinlog", "uo_out_1", 525),
                 ("pinlog", "uio_oe_2", 600))
        for fmt, wire, t in cases:
            with self.subTest(fmt=fmt, wire=wire, t=t):
                def prep(r, wire=wire, t=t):
                    if wire == "uio_oe_2":
                        r.pulse(wire, t, t + 200)
                    else:
                        r.set(wire, t, 1)
                self.assertFail(judge(d, *base(15000, 19000, prep=prep), fmt=fmt), {"A7"})

    def test_green_declared_change_at_S(self):
        # ui_in_1 (VCD also uo_out_1) rises exactly at S = 1000 (pin log cycle 40): not inside (T_rel, S) -> no A7;
        # it opens W: |W| = 9000 + 40000 = 49000, U = 0 -> PASS
        d = peer2(chip_outputs=["uo_out_0", "uo_out_1"])
        for fmt, wire in (("vcd", "ui_in_1"), ("vcd", "uo_out_1"), ("pinlog", "ui_in_1")):
            with self.subTest(fmt=fmt, wire=wire):
                self.assertPass(judge(d, *base(15000, 19000, prep=lambda r, w=wire: r.set(w, 1000, 1)), fmt=fmt))

    def test_green_declared_change_at_T_rel_is_neither_A7_nor_in_W(self):
        # ui_in_1 rises exactly at T_rel = 500 (with rst_n; pin log cycle 20); S = 9000; one-byte host frames at
        # 2000, 3000, 4000, 5000 (between T_rel and S, the last ends 5900); frames_30pct.
        # 500 is not > T_rel: no A7, not in W -> W = [10000, 50000], boot frames not counted, U = 12000 / 40000 = 30 %
        # -> PASS. Counting the change at T_rel: A7 (if [T_rel, S)) and W = [500, 50000]: 19600 / 49500 = 39.6 % (A6).
        def prep(r):
            r.set("ui_in_1", 500, 1)
            r.start = 9000
            for i in range(4):
                r.frame(2000 + 1000 * i, 8)
            frames_30pct(r)
        for fmt in FMTS:
            with self.subTest(fmt=fmt):
                self.assertPass(judge(peer2(), *base(15000, 19000, prep=prep), fmt=fmt))

    def test_green_pull_up_in_reset_and_boot_frames_not_in_U(self):
        # pullup_boot: T_rel = 3000, S = 9000; ui_in_1 rises at 1000 (during reset); host frames [1500, 2400) (in
        # reset) and [4000 + 1000i, 4900 + 1000i), i = 0..3 (between T_rel and S); frames_30pct in W.
        # Declared changes after T_rel: A 10000, 30000, 40000, 50000; B also 15000, 15200, 19000, 19200 ->
        # W = [10000, 50000], |W| = 40000 in both; the boot frames end by 7900 <= w0 -> not counted;
        # U = 12000 / 40000 = 30 % exactly. A7: rst_n ends 1, S >= T_rel, nothing declared in (3000, 9000) -> PASS.
        # If W opened at the pull-up (the pre-r4 rule): |W| = 49000, 12000 + 1900 + 7600 = 21500 -> 43.9 % (A6).
        for fmt in FMTS:
            with self.subTest(fmt=fmt):
                self.assertPass(judge(peer2(), *base(15000, 19000, prep=pullup_boot), fmt=fmt))

    def test_green_boot_frame_with_7_SCK_rises_not_in_U(self):
        # T_rel = 500; ui_in_1 rises at 300 (in reset); S = 9000; a frame [2000, 2800) with 7 SCK rises between T_rel
        # and S. W = [10000, 50000]: the frame is not counted in U, so its 7 rises are no A7 -> PASS (U = 0).
        # If W opened at the pull-up (300) the frame would count: A7.
        def prep(r):
            r.set("ui_in_1", 300, 1)
            r.start = 9000
            r.frame(2000, 7)
        for fmt in FMTS:
            with self.subTest(fmt=fmt):
                self.assertPass(judge(peer2(), *base(15000, 19000, prep=prep), fmt=fmt))

    def test_A6_frame_from_before_S_overlapping_W_counts_in_full(self):
        # S = 10000 (= the first declared change: allowed, not inside (T_rel, S)); frames_30pct (12000) + a one-byte
        # frame [9500, 10400) that starts before S (and before w0 = 10000) and ends after w0: s <= w1, e > w0 ->
        # counted in full: 13900 / 40000 = 34.75 % -> {A6}. (Leaving out frames that start before S gives 30 %.)
        def prep(r):
            r.start = 10000
            r.frame(9500, 8)
            frames_30pct(r)
        for fmt in FMTS:
            with self.subTest(fmt=fmt):
                self.assertFail(judge(decl(), *base(15000, 19000, prep=prep), fmt=fmt), {"A6"})

    def test_green_several_resets_only_the_last_release_counts(self):
        # several_resets: rst_n 0, 1 at 500, 0 at 2000, 1 at 3000 -> T_rel = 3000 (last non-1 -> 1); ui_in_1 rises at
        # 1000 (after the first release, before the second reset); boot frames [1100, 2000), [2100, 3000),
        # [3050, 3950); S = 4000; frames_30pct. Declared changes after 3000 start at 10000 -> W = [10000, 50000];
        # boot frames not counted; U = 30 % exactly; nothing declared in (3000, 4000) -> PASS.
        # With the first release (500) as T_rel: ui_in_1 at 1000 is inside (500, 4000) -> A7, and W = [1000, 50000]:
        # 12000 + 5700 = 17700 / 49000 = 36.1 % -> A6.
        for fmt in FMTS:
            with self.subTest(fmt=fmt):
                self.assertPass(judge(peer2(), *base(15000, 19000, prep=several_resets), fmt=fmt))

    def test_A7_change_after_the_last_release_before_S(self):
        # several_resets without frames, ui_in_1 rising at 3500 (pin log cycle 140): T_rel = 3000 < 3500 < S = 4000
        # -> A7; W opens at 3500, U = 0 -> {A7}
        for fmt in FMTS:
            with self.subTest(fmt=fmt):
                a, b = base(15000, 19000, prep=lambda r: several_resets(r, pull=3500, boot=False))
                self.assertFail(judge(peer2(), a, b, fmt=fmt), {"A7"})

    def test_green_rst_n_1_at_time_0_then_reset(self):
        # rst_n 1 at time 0, 0 from 200, 1 from 3000 -> T_rel = 3000 (rst_n leaves 1, so 'T_rel = 0' does not apply).
        # ui_in_1 rises at 100 (before the reset pulse); boot frames [1100, 2000), [2100, 3000); S = 4000;
        # frames_30pct. W = [10000, 50000], U = 30 % -> PASS.
        # With T_rel = 0: ui_in_1 at 100 inside (0, 4000) -> A7, and W from 100: 15800 / 49900 = 31.7 % -> A6.
        def prep(r):
            r.reset(1, {200: 0, 3000: 1})
            r.set("ui_in_1", 100, 1)
            r.frame(1100, 8)
            r.frame(2100, 8)
            r.start = 4000
            frames_30pct(r)
        for fmt in FMTS:
            with self.subTest(fmt=fmt):
                self.assertPass(judge(peer2(), *base(15000, 19000, prep=prep), fmt=fmt))

    def test_pinlog_green_X_then_1_is_a_release(self):
        # x_release: RSTN X on cycles 0-119, 1 from cycle 120: X -> 1 is non-1 -> 1, T_rel = 3000; ui_in_1 rises at
        # 1000 (while X); S = 9000; boot frames 4000 ... 7900; frames_30pct -> W = [10000, 50000], U = 30 % -> PASS.
        # Second form: RSTN 0 on [0, 2000), X on [2000, 3000), 1 from 3000 (no 0 -> 1 edge at all), ui_in_1 rising at
        # 2500 (while X) -> T_rel = 3000 -> PASS. Red if only 0 -> 1 is taken as a release (no T_rel: A7; or
        # T_rel = 0: A7 for the pull-up, and W from it: 19600 / 49000 = 40 % or 19600 / 47500 = 41.3 %, A6).
        for x_from, pull in ((0, 1000), (2000, 2500)):
            with self.subTest(x_from=x_from):
                a, b = base(15000, 19000, prep=lambda r, x=x_from, p=pull: x_release(r, x_from=x, pull=p))
                self.assertPass(judge(peer2(), a, b, fmt="pinlog"))

    def test_pinlog_A7_change_after_X_release_before_S(self):
        # x_release without frames, ui_in_1 rising at 3025 (cycle 121, 1 cycle after the X -> 1 release at 3000),
        # S = 9000 -> A7; W from 3025, U = 0 -> {A7}
        a, b = base(15000, 19000, prep=lambda r: x_release(r, pull=3025, boot=False))
        self.assertFail(judge(peer2(), a, b, fmt="pinlog"), {"A7"})

    def test_green_rst_n_always_1_T_rel_is_0(self):
        # rst_n 1 from time 0, never leaves 1 -> T_rel = 0. VCD: S = 1 (bench_start must be 0 at time 0) or
        # S = 10000 (= the first declared change); pin log: 'start 0' or 'start 400'. Nothing declared in (0, S),
        # W = [10000, 50000] -> PASS
        for fmt, start in (("vcd", 1), ("vcd", 10000), ("pinlog", 0), ("pinlog", 10000)):
            with self.subTest(fmt=fmt, start=start):
                def prep(r, start=start):
                    r.reset(1, {})
                    r.start = start
                self.assertPass(judge(decl(), *base(15000, 19000, prep=prep), fmt=fmt))

    def test_A7_rst_n_always_1_declared_change_before_S(self):
        # rst_n 1 throughout (T_rel = 0), S = 1000; ui_in_1 rises at 500 (VCD) or 25 (pin log cycle 1): inside (0, S)
        # -> A7; W opens there, U = 0 -> {A7}. (An r3-style recording - rst_n always 1 - with a late pull-up.)
        for fmt, t in (("vcd", 500), ("pinlog", 25)):
            with self.subTest(fmt=fmt):
                def prep(r, t=t):
                    r.reset(1, {})
                    r.set("ui_in_1", t, 1)
                self.assertFail(judge(peer2(), *base(15000, 19000, prep=prep), fmt=fmt), {"A7"})

    def test_A7_start_mark_after_the_protocol_began(self):
        # A only: S = 12000 (pin log 'start 480'), after A's first declared change 10000, which lies in (500, 12000)
        # -> A7 for A. B keeps S = 1000; the start mark is no input -> {A7}
        for fmt in FMTS:
            with self.subTest(fmt=fmt):
                a, b = base(15000, 19000)
                a.start = 12000
                self.assertFail(judge(decl(), a, b, fmt=fmt), {"A7"})

    def test_A7_window_has_one_change_after_T_rel(self):
        # A: ui_in_0 high on [200, 400) (during reset) and from 10000 on; nothing else declared. B = A + ui_in_0 low on
        # [15000, 15200) (E = 15000) + uo_out_0 high on [19000, 19200) (R = 19000), L = 4.
        # A's declared changes after T_rel = 500: 10000 only -> window length 0 -> A7 (before r4: W_A = [200, 10000],
        # three changes, no A7). A1-A5 hold; A6 left open (|W_A| = 0)
        for fmt in FMTS:
            with self.subTest(fmt=fmt):
                a = Run()
                a.pulse("ui_in_0", 200, 400).set("ui_in_0", 10000, 1)
                b = a.copy()
                b.pulse("ui_in_0", 15000, 15200)
                b.pulse("uo_out_0", 19000, 19200)
                self.assertFail(judge(decl(), a, b, fmt=fmt), {"A7"}, exact=False,
                                absent={"A1", "A2", "A3", "A4", "A5"})

    def test_A4_J_reset_released_at_different_times(self):
        # A releases rst_n at 500, B at 600 (pin log cycles 20 and 24); S = 1000 in both, so both keep the convention.
        # rst_n differs on [500, 600) -> J = 500 < R (and < E) -> {A4}. W, U as in base.
        for fmt in FMTS:
            with self.subTest(fmt=fmt):
                a, b = base(15000, 19000)
                b.reset(0, {600: 1})
                self.assertFail(judge(decl(), a, b, fmt=fmt), {"A4"})

    def test_green_bench_start_redumped_with_same_value(self):
        # VCD: bench_start rises at 1000 and the file writes '1' for it again at 2000. §3.2: a change is a value
        # different from the one before -> one change only, S = 1000 -> PASS (not 'changes more than once')
        a, b = base(15000, 19000)
        a.vcd_raw.append((2000, "bench_start", 1))
        self.assertPass(judge(decl(), a, b))


class BenchFormat(Base):
    """r4 format errors of the start mark -> exit 2 with an 'ERROR:' line. Recordings otherwise the green base pair."""

    def test_pinlog_bad_start_line(self):
        # 'start' must be followed by one non-negative integer
        bad = ("start", "start -40", "start abc", "start 40 41", "start 1.5", "start 4e1", "start 0x28", "start 40.0")
        for line in bad:
            for which in ("a", "b") if line in ("start -40", "start 40 41") else ("a",):
                with self.subTest(line=line, which=which):
                    a, b = base(15000, 19000)
                    (a if which == "a" else b).start_lines = [line]
                    self.assertInputError(judge(decl(), a, b, fmt="pinlog"))

    def test_pinlog_two_start_lines(self):
        for lines in (["start 40", "start 40"], ["start 40", "start 60"]):
            for which in ("a", "b"):
                with self.subTest(lines=lines, which=which):
                    a, b = base(15000, 19000)
                    (a if which == "a" else b).start_lines = lines
                    self.assertInputError(judge(decl(), a, b, fmt="pinlog"))

    def test_pinlog_start_line_after_end(self):
        # only after 'end'; and one before plus one after 'end'
        for before in (False, True):
            with self.subTest(start_before_end_too=before):
                a, b = base(15000, 19000)
                if not before:
                    a.start = None
                a.after_end = ["start 40"]
                self.assertInputError(judge(decl(), a, b, fmt="pinlog"))

    def test_vcd_bench_start_not_0_at_time_0(self):
        for ev in ({}, {1000: 0}, {1000: 0, 2000: 1}):
            for which in ("a", "b"):
                with self.subTest(ev=ev, which=which):
                    a, b = base(15000, 19000)
                    r = a if which == "a" else b
                    r.bench_init, r.bench_ev = 1, ev
                    self.assertInputError(judge(decl(), a, b))

    def test_vcd_bench_start_changes_more_than_once(self):
        for ev in ({1000: 1, 2000: 0}, {1000: 1, 2000: 0, 3000: 1}, {1000: 1, 99000: 0}):
            for which in ("a", "b"):
                with self.subTest(ev=ev, which=which):
                    a, b = base(15000, 19000)
                    (a if which == "a" else b).bench_ev = ev
                    self.assertInputError(judge(decl(), a, b))


# ---------------------------------------------------------------------------------------------------------------
class SpecGaps(Base):
    """The script's answer under the spec is PASS, and the spec leaves the case to receipt review (the paragraph after
    §3.3) or does not cover it; shown here so the reviewers know what the script lets through. Observed, not
    asserted."""

    def test_gap_declared_heartbeat_dilutes_U(self):
        # review rule (5). Record 1 000 000 ns. Declared chip output uo_out_1 toggles every 60000 ns, 10000 ... 970000
        # (gaps < 64 bits), so W = [10000, 970000], |W| = 960000. 20 one-byte frames (38000 ns) in [20000, 40000):
        # U = 3.96 %, although over the actual exchange [10000, 50000] it is 95 % -> script PASS
        def prep(r):
            for i in range(17):
                r.set("uo_out_1", 10000 + 60000 * i, (i + 1) % 2)
            for i in range(20):
                r.frame(20000 + 1000 * i, 8)
        a, b = base(15000, 19000, end=1000000, prep=prep)
        self.observe(judge(decl(chip_outputs=["uo_out_0", "uo_out_1"]), a, b), "script: PASS (review rule 5)")

    def test_gap_host_sideband_declared_as_peer_input(self):
        # review rule (4). The host-driven sideband ui_in_1 is declared a peer input: its difference at 17000
        # (between E = 15000 and R = 19000) is then neither H nor J -> script PASS
        a, b = base(15000, 19000)
        b.pulse("ui_in_1", 17000, 17200)
        self.observe(judge(decl(peer_inputs=["ui_in_0", "ui_in_1"]), a, b), "script: PASS (review rule 4)")

    def test_gap_vcd_without_the_sideband_pad(self):
        # review rule (6). Same host sideband on ui_in_1, but both VCDs leave ui_in_1 out: J cannot see it;
        # the script prints a NOTE for the missing pad and judges -> PASS + NOTE
        a, b = base(15000, 19000)
        b.pulse("ui_in_1", 17000, 17200)
        a.omit.add("ui_in_1")
        b.omit.add("ui_in_1")
        self.observe(judge(decl(), a, b), "script: PASS + NOTE (review rule 6)")

    def test_gap_reaction_inside_declared_reset(self):
        # r4. rst_n and S are the bench's word: both runs record rst_n = 0 until 28000 and S = 28000, while E = 15000
        # and R = 19000 lie inside that 'reset' and 8 one-byte frames (15200 ns) run at [20000 + 1000i, 20900 + 1000i).
        # T_rel = S = 28000: (T_rel, S) is empty; W = [30000, 50000] (changes 30000, 40000, 50000), |W| = 20000; the
        # frames end by 27900 < w0 -> U = 0; L = 4, no H, no J -> PASS. Over the exchange [10000, 50000] the host
        # load is 15200 / 40000 = 38 % (A6 under r3). Nothing asks E, R (or the chip's output activity) to come after
        # T_rel or S, so a late rst_n release / start mark drops early host traffic from U.
        def prep(r):
            r.reset(0, {28000: 1})
            r.start = 28000
            for i in range(8):
                r.frame(20000 + 1000 * i, 8)
        self.observe(judge(decl(), *base(15000, 19000, prep=prep)), "script: PASS (spec: PASS; reaction in reset)")

    def test_gap_single_declared_edge_at_S_dilutes_U(self):
        # r4. Record 200 000 ns. A: ui_in_1 (declared peer, the bench's pull-up) rises at S = 1000 exactly - allowed,
        # not inside (T_rel, S); then idle until the exchange: ui_in_0 high [70000, 90000), uo_out_0 high
        # [100000, 110000); 8 one-byte frames at 80000 + 1000i and 3 empty at 88000 + 200j: 16100 ns.
        # B = A + ui_in_0 low [75000, 75200) (E = 75000) + uo_out_0 high [79000, 79200) (R = 79000), L = 4.
        # W_A: 1000, 70000, 90000, 100000, 110000 -> 64000 (69000 capped) + 20000 + 10000 + 10000 = 104000;
        # W_B likewise 104000. U = 16100 / 104000 = 15.5 % -> PASS; over the exchange [70000, 110000] U = 40.25 % (A6).
        # One declared edge at S buys 64 idle bit times of |W| (review rule 5 speaks of lines that keep toggling).
        a = Run(200000)
        a.set("ui_in_1", 1000, 1)
        a.set("ui_in_0", 70000, 1).set("ui_in_0", 90000, 0).set("uo_out_0", 100000, 1).set("uo_out_0", 110000, 0)
        for i in range(8):
            a.frame(80000 + 1000 * i, 8)
        for j in range(3):
            a.frame(88000 + 200 * j, 0)
        b = a.copy()
        b.pulse("ui_in_0", 75000, 75200)
        b.pulse("uo_out_0", 79000, 79200)
        self.observe(judge(peer2(), a, b), "script: PASS (spec: PASS; 15.5 % instead of 40.25 %)")


class Unspecified(Base):
    """The spec (r4) does not decide these; observed, not asserted."""

    # (r3: test_undeclared_uio_in_when_only_one_run_drives and test_pinlog_undeclared_uio_in_when_oe_is_X_in_one_run
    # are decided by the r3 sentence of §3.2 J and moved to Pads / Pinlog as asserted cases)

    def test_clock_option_differs_from_declaration(self):
        # --clock 33.3 but the declaration says 25 (VCD): exit 2, or judged with one of them?
        self.observe(judge(decl(), *base(15000, 19000), extra=["--clock", "33.3"]), "exit 2 or marked verdict")

    def test_integral_values_written_as_decimals(self):
        # 'd_spi 是 ≥ 8 的整数' / 'clock_period_ns 必须是 25': are 8.0 and 25.0 accepted?
        self.observe(judge(decl(d_spi=8.0), *base(15000, 19000)), "d_spi 8.0")
        self.observe(judge(decl(clock_period_ns=25.0), *base(15000, 19000)), "clock_period_ns 25.0")

    def test_x_threshold_exactness(self):
        # U = 16100 / 40000 = 0.4025 exactly; --x 0.4025: PASS with exact decimals, FAIL with float(0.4025) < 0.4025.
        # r2 asks for exact arithmetic for L; it does not say so for --x.
        def prep(r):
            for i in range(8):
                r.frame(20000 + 1000 * i, 8)
            for j in range(3):
                r.frame(28000 + 200 * j, 0)
        self.observe(judge(decl(), *base(15000, 19000, prep=prep), extra=["--x", "0.4025"]), "exact: PASS")

    def test_same_uio_pad_as_peer_input_and_chip_output(self):
        # peer_inputs uio_in_3, chip_outputs uio_3 (an open-drain style line); only that pad differs (ui_in_0, now
        # undeclared, is equal in both runs): E = 15000, R = 19000 (B drives uio_3), L = 4
        a, b = base(None, None, prep=lambda r: r.set("uio_in_3", 10000, 1).set("uio_in_3", 30000, 0))
        b.pulse("uio_in_3", 15000, 15200)
        b.pulse("uio_oe_3", 19000, 19200)
        self.observe(judge(decl(peer_inputs=["uio_in_3"], chip_outputs=["uio_3"]), a, b), "PASS or exit 2")

    def test_duplicate_peer_input(self):
        self.observe(judge(decl(peer_inputs=["ui_in_0", "ui_in_0"]), *base(15000, 19000)), "PASS or exit 2")

    def test_bit_time_as_string(self):
        self.observe(judge(decl(bit_time_ns="1000"), *base(15000, 19000)), "exit 2 likely")

    def test_window_of_longer_run_beyond_the_shorter_end(self):
        # B ends at 60000. A continues: declared uo_out_0 toggles at 70000, 90000 and A's host sends 8 one-byte frames
        # in [61000, 69000). Does W_A reach past 60000 (U_A = 15200 / 80000 = 19 % -> PASS)? Host or J differences
        # after 60000 cannot be seen: the comparison interval ends there.
        a, b = base(15000, 19000)
        b.end = 60000
        a.set("uo_out_0", 70000, 1).set("uo_out_0", 90000, 0)
        for i in range(8):
            a.frame(61000 + 1000 * i, 8)
        self.observe(judge(decl(), a, b), "PASS by the letter")

    def test_pinlog_SCK_X_to_1(self):
        # In both runs a frame at 20000 has 8 rises, but before the 1st rise the UI field is X for one cycle
        # (CS_n too): CS_n X->0 starts a second frame; SCK X->1 is not 0->1. Expected A7 by the letter.
        def prep(r):
            r.frame(20000, 8)
            r.xfields.append((20025, 20050, "ui", "xx"))
        self.observe(judge(decl(), *base(15000, 19000, prep=prep), fmt="pinlog"), "A7 by the letter")

    # --- r4
    def test_pinlog_start_line_not_just_before_end(self):
        # r4: '`end` 行之前一行 `start N`' - any line before 'end', or the line just before it? A's 'start 40' right
        # after the comment line (before the first data line), and between two data lines. PASS if any place before
        # 'end' will do; exit 2 (or A7, no mark found) if it must be the last line before 'end'.
        a, b = base(15000, 19000)
        b_text = b.pinlog()
        a.start = None
        lines = a.pinlog().splitlines()
        for where, text in (("after the comment", lines[:1] + ["start 40"] + lines[1:]),
                            ("between data lines", lines[:4] + ["start 40"] + lines[4:])):
            self.observe(judge(decl(), "\n".join(text) + "\n", b_text, fmt="pinlog"), f"start line {where}: PASS?")

    def test_pinlog_start_beyond_the_end(self):
        # both runs 'start 5000' with 'end 4000': S = 125000 ns lies after the record. Not listed as a format error;
        # by the letter every declared change after T_rel lies in (500, 125000) -> A7. Or exit 2?
        a, b = base(15000, 19000)
        for r in (a, b):
            r.start = 125000
        self.observe(judge(decl(), a, b, fmt="pinlog"), "A7 by the letter, or exit 2")

    def test_vcd_rst_n_falls_at_the_last_time_stamp(self):
        # A's rst_n falls at 100000, the VCD's last time stamp (= its end). §3.2: the value at a time includes the
        # change at that time -> rst_n is 0 at the end -> no T_rel -> A7 by the letter. The change lies outside the
        # comparison interval [0, 100000) (no J); a reader that takes the value just before the end says PASS.
        a, b = base(15000, 19000)
        a.set("rst_n", END, 0)
        self.observe(judge(decl(), a, b), "A7 by the letter, PASS if 'at the end' means just before it")

    def test_run_without_T_rel_in_a_pair_that_fails_A5(self):
        # R = 24000: L = 9 -> A5. A's rst_n falls at 90000 and stays 0 (J = 90000 > R): A has no T_rel.
        # '那次运行没有 T_rel，不算 U，只报 A7': {A5, A7} if 'only A7' means 'A7 instead of A6 for that run';
        # {A7} if it means the verdict reports only A7.
        a, b = base(15000, 24000)
        a.set("rst_n", 90000, 0)
        self.observe(judge(decl(), a, b), "{A5, A7} or {A7}")

    def test_uio_out_under_oe0_between_T_rel_and_S(self):
        # chip_outputs uo_out_0, uio_2. Both runs: uio_out_2 high on [600, 800) with uio_oe_2 = 0: the drive of uio_2
        # stays Z. '声明线没有变化' in (T_rel, S) = (500, 1000): PASS if the declared line is its drive (as in W);
        # A7 if the raw uio_out_2 wire counts.
        a, b = base(15000, 19000, prep=lambda r: r.pulse("uio_out_2", 600, 800))
        self.observe(judge(decl(chip_outputs=["uo_out_0", "uio_2"]), a, b), "PASS (drive) or A7 (raw wire)")

    def test_pinlog_start_number_with_sign_or_leading_zero(self):
        # 'start +40' and 'start 040': a non-negative integer in another spelling - accepted as 40, or exit 2?
        for line in ("start +40", "start 040"):
            a, b = base(15000, 19000)
            a.start_lines = [line]
            self.observe(judge(decl(), a, b, fmt="pinlog"), f"{line!r}: PASS or exit 2")


CASE_CLASSES = (A1A2, A3, A4, A5, Pads, Interval, Link, A7, Overrides, Pinlog, DeclErrors, RecordErrors, Bench,
                BenchFormat, SpecGaps, Unspecified)


def tearDownModule():
    if OBSERVED:
        print("\n" + "\n".join(OBSERVED), file=sys.stderr)


if __name__ == "__main__":
    unittest.main()
