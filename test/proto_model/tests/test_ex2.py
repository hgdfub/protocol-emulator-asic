#!/usr/bin/env python3
"""Tests of the EX2 pre-gate work (W4, batch W4-1 item 2; owner ruling 2026-11-19: EX2 adopted, selection predicate
in form (ii)). Contract: docs/plans/w4-ex2/pregate/CONTRACT.md. Covered:
  - the selection predicate (ex2.select), form (ii) of docs/plans/w4-ex2/README.md section 6 `selection_predicate`,
    with t0 a frame start under the receiver rule the runner uses (uartstim.c7_frames; added 2026-11-19 after the
    calibration's decoy finding, docs/plans/w4-ex2/calibration/README.md 1.4);
  - N9's clause (b) for EX2-selected frames (n9.ex2_clause_b_findings), the entry's `replacement_rule` (b);
  - both per stimulus segment as the W3 matrix runner uses them (ex2.judge_segment, run_matrix.rx_n9a);
  - the W-06 short-low frames that form (ii) drops (the +2 % segments of r6-r8) moved into the middle of their
    window, the other 15 unchanged (uartstim.author_frame low_ns, uartcases.w06_short_low_ns);
  - the command line of the contract (ex2.main).
No OCaml, no cocotb, no sigrok-cli: sigrok's annotations come from recorded runs in protoemu-judge:w3 (cited per
fixture) or are written from pd.py's formulas.
usage: python3 -I test/proto_model/tests/test_ex2.py      One PASS/FAIL line per check, SUMMARY, exit 1 on a failure.
       PM_IMPL=test/proto_model/tests/stubs python3 -I ... runs the same tests against the red stubs.
Expected values are derived in the comments from the entry text, isa 10.6.1 (S_k = ceil(t_e) + 2 + ceil(H + k P)) and
pd.py 0.5.3 (bit_width = samplerate / baudrate, L223; sample point ceil(frame_start + (bit_width - 1) / 2 +
bitnum bit_width), L232-233, L435; putg range (s - floor(bw/2), s + ceil(bw/2)), L175-177; break_min =
ceil((1 + data_bits + parity + stop_bits) bit_width), L515-520), not from running the modules.
"""
import contextlib
import importlib
import io
import json
import os
import pathlib
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parent.parent.parent
for p in (REPO / "fw" / "host", REPO / "test" / "judges", HERE.parent):
    sys.path.insert(0, str(p))
# PM_IMPL: a directory whose modules are used instead (the red stubs in tests/stubs, or a mutant copy)
if os.environ.get("PM_IMPL"):
    sys.path.insert(0, os.environ["PM_IMPL"])

IMPORT_ERRORS = {}


def _imp(name):
    """Import errors are reported per test (a missing module makes every test that uses it FAIL), not as a crash."""
    try:
        return importlib.import_module(name)
    except Exception as e:  # noqa: BLE001
        IMPORT_ERRORS[name] = f"{type(e).__name__}: {e}"
        return None


ex2 = _imp("ex2")
n9 = _imp("n9")
uartstim = _imp("uartstim")
uc = _imp("uartcases")
rm = _imp("run_matrix")
vcd1 = _imp("vcd1")

RESULTS = []


class Check(Exception):
    pass


def fail(m):
    raise Check(m)


def eq(what, got, want):
    if got != want:
        fail(f"{what}: got {got!r}, want {want!r}")


def has(what, texts, sub, count=None):
    """At least one (or exactly `count`) of `texts` contains `sub`."""
    n = sum(sub in t for t in texts)
    if (count is None and n == 0) or (count is not None and n != count):
        fail(f"{what}: {n} of {texts!r} contain {sub!r}" + ("" if count is None else f", want {count}"))


def raises(what, f):
    try:
        f()
    except ValueError:
        return
    fail(f"{what}: no ValueError")


def test(name, f):
    try:
        f()
        RESULTS.append((name, None))
    except Check as e:
        RESULTS.append((name, str(e)))
    except Exception as e:  # noqa: BLE001
        RESULTS.append((name, f"exception {e!r}" + (f"; import errors {IMPORT_ERRORS}" if IMPORT_ERRORS else "")))


def low_line(t0, d):
    """Idle high, low from t0 for d ns, high again."""
    return [(0, 1), (t0, 0), (t0 + d, 1)]


# ---------------------------------------------------------------- configurations
# W-06 r7: 8O1, 3 Mbaud, clk 25 ns, NCO (0x000D55, 0x00035A) (uartcases.NCO[(25, 3000000)] before W9-Q28R, which made
# its H 0x000404; kept here as a fixed configuration of these predicate tests). L = 1 + 8 + 1 + 1 = 11;
# ceil(H + 10 P) = ceil((0x35A + 10 x 0xD55) / 256) = ceil((858 + 34130) / 256) = ceil(136.67) = 137;
# S_stop,max = t0 + (3 + 137) cycles = t0 + 3500 ns; + m_c (2 x 25 ns) = t0 + 3550 ns.
R7 = {"clk_ns": 25, "nco_per": 0x000D55, "nco_h": 0x00035A, "data_bits": 8, "parity": "odd"}
# r7's chip from the NCO table since W9-Q28R (t_ex2_chip): H 0x000404 (isa 10.6.4 table, 40 MHz, S84)
R7_TABLE = dict(R7, nco_h=0x000404)
# the +2 % segment, T_s = 326 ns: sigrok baudrate int(round(1e9 / 326)) = int(round(3067484.66)) = 3067485;
# bit_width = 1e9 / 3067485 = 326 - 110/3067485 = 325.99996414; 11 x bit_width = 3585.9996 -> break_min 3586
S_R7P = {"baudrate": 3067485, "data_bits": 8, "parity": "odd", "stop_bits": 1.0}
# W-06 r0's chip at 9600, clk 20 ns: NCO (0x145855, 0x0A0C5A) = (1333333, 658522); L = 10;
# ceil((658522 + 9 x 1333333) / 256) = ceil(12658519 / 256) = ceil(49447.34) = 49448; S_stop,max = t0 + 49451 cycles
# = t0 + 989020 ns; lower = t0 + 989060 ns. The evidence's line runs at exactly 9600 baud: bit_width
# 104166.666...; break_min = ceil(10 x 104166.67) = ceil(1041666.67) = 1041667 (README section 3: e1/e2).
C9600 = {"clk_ns": 20, "nco_per": 0x145855, "nco_h": 0x0A0C5A, "data_bits": 8, "parity": "none"}
S9600 = {"baudrate": 9600, "data_bits": 8, "parity": "none", "stop_bits": 1.0}
T0E = 208333                    # the evidence's start edge (gen_uart.py)
# a round configuration for the segment tests: T = 1000 ns, clk 20 ns, P = 50 cycles (nco_per 12800), H = 25 cycles
# (nco_h 6400); 8N1: ceil(25 + 9 x 50) = 475 -> S_stop,max = t0 + 478 cycles = t0 + 9560 ns; lower = t0 + 9600 ns.
# sigrok: baudrate int(round(1e9 / 1000)) = 1000000, bit_width 1000.0, break_min = 10000.
CHIP1K = {"clk_ns": 20, "nco_per": 12800, "nco_h": 6400, "data_bits": 8, "parity": "none"}


# ---------------------------------------------------------------- P: the predicate

def t_p_r7_window():
    t0 = 20000
    for d, sel in ((3504, False),       # the W3 stimulus: below the bound (review F2)
                   (3550, False),       # = S_stop,max + m_c: the bound is strict
                   (3551, True), (3568, True), (3585, True),
                   (3586, False)):      # = break_min: sigrok reports Break (pd.py L478 diff >= break_min)
        eq(f"r7 + segment, D = {d} ns: selected", ex2.select(low_line(t0, d), t0, R7, S_R7P)["selected"], sel)
    r = ex2.select(low_line(t0, 3568), t0, R7, S_R7P)
    eq("S_stop,max", r["s_stop_max_ns"], t0 + 3500)
    eq("S_stop,max + m_c", r["lower_ns"], t0 + 3550)
    eq("break_min", r["break_min"], 3586)
    eq("D", (r["t0_ns"], r["D_ns"], r["D_samples"]), (t0, 3568, 3568))
    eq("margins (3568 - 3550, 3586 - 3568)", (r["margin_lower_ns"], r["margin_upper_samples"]), (18, 18))
    eq("no reasons", r["reasons"], [])
    r = ex2.select(low_line(t0, 3504), t0, R7, S_R7P)
    has("D = 3504: the chip-side bound", r["reasons"], "S_stop,max + m_c")
    eq("D = 3504: lower margin 3504 - 3550", r["margin_lower_ns"], -46)
    r = ex2.select(low_line(t0, 3586), t0, R7, S_R7P)
    has("D = 3586: sigrok's bound", r["reasons"], "break_min_sample_count")
    eq("D = 3586: upper margin", r["margin_upper_samples"], 0)


def t_p_evidence_9600():
    # evidence cases (docs/plans/w4-ex2/README.md section 3): c 9.75 T = 1015625 ns, d 9.25 T = 963542, e1 1041666,
    # e2 1041667, b 14 T = 1458333; judged with W-06 r0's chip (clk 20 ns)
    r = ex2.select(low_line(T0E, 1015625), T0E, C9600, S9600)
    eq("c: selected", r["selected"], True)
    eq("c: S_stop,max = t0 + 989020", r["s_stop_max_ns"], T0E + 989020)
    eq("c: margins (1015625 - 989060, 1041667 - 1015625)", (r["margin_lower_ns"], r["margin_upper_samples"]),
       (26565, 26042))
    eq("d: ends before the chip's stop sample", ex2.select(low_line(T0E, 963542), T0E, C9600, S9600)["selected"], False)
    r = ex2.select(low_line(T0E, 1041666), T0E, C9600, S9600)
    eq("e1: one sample under break_min", (r["selected"], r["margin_upper_samples"]), (True, 1))
    r = ex2.select(low_line(T0E, 1041667), T0E, C9600, S9600)
    eq("e2: = break_min", r["selected"], False)
    has("e2 reason", r["reasons"], "break_min_sample_count")
    eq("b: 14 T", ex2.select(low_line(T0E, 1458333), T0E, C9600, S9600)["selected"], False)
    eq("lower edge + 1", ex2.select(low_line(T0E, 989061), T0E, C9600, S9600)["selected"], True)
    eq("lower edge", ex2.select(low_line(T0E, 989060), T0E, C9600, S9600)["selected"], False)


def t_p_stop_bits():
    # the threshold follows the call's stop_bits (review E1/E2): 10.25 T = round(1067708.3) = 1067708 ns;
    # stop_bits 1.5: ceil(10.5 x 104166.67) = 1093750 (review: break_min 1093750)
    line = low_line(T0E, 1067708)
    eq("stop_bits 1.0", ex2.select(line, T0E, C9600, S9600)["selected"], False)
    r = ex2.select(line, T0E, C9600, dict(S9600, stop_bits=1.5))
    eq("stop_bits 1.5", (r["selected"], r["break_min"], r["margin_upper_samples"]), (True, 1093750, 26042))
    s = {k: v for k, v in S9600.items() if k != "stop_bits"}
    eq("stop_bits left out = 1.0", ex2.select(line, T0E, C9600, s)["break_min"], 1041667)
    for sb in (0.5, 0.0):
        raises(f"stop_bits {sb} (asserted >= 1.0)", lambda sb=sb: ex2.select(line, T0E, C9600, dict(S9600, stop_bits=sb)))


def t_p_line_shapes():
    t0 = 100000
    line = [(0, 1), (t0, 0), (t0 + 1015625, 1)]
    r = ex2.select(line, t0 + 500, C9600, S9600)
    eq("t0 inside the low (no edge there)", r["selected"], False)
    has("reason", r["reasons"], "falling edge")
    eq("t0 at the rising edge", ex2.select(line, t0 + 1015625, C9600, S9600)["selected"], False)
    eq("t0 on the idle line", ex2.select(line, 5000, C9600, S9600)["selected"], False)
    r = ex2.select([(0, 1), (t0, 0)], t0, C9600, S9600)
    eq("no rise", (r["selected"], r["D_ns"]), (False, None))
    has("reason", r["reasons"], "does not return high")
    # a high glitch inside the low ends the run there ("ends at its next rising edge")
    r = ex2.select([(0, 1), (t0, 0), (t0 + 5000, 1), (t0 + 5010, 0), (t0 + 1015625, 1)], t0, C9600, S9600)
    eq("glitch: D", (r["selected"], r["D_ns"]), (False, 5000))
    # review case F1 (reverse divergence, outside EX2): 0x0F, then the line held low; the low from t0 is the start bit
    T = 104167
    r = ex2.select([(0, 1), (t0, 0), (t0 + T, 1), (t0 + 5 * T, 0), (t0 + 16 * T, 1)], t0, C9600, S9600)
    eq("F1: not selected (its low run from t0 is one bit)", (r["selected"], r["D_ns"]), (False, T))


def t_p_chip_dependence():
    t0 = 20000
    # H one cycle later: ceil((1114 + 34130) / 256) = ceil(137.67) = 138 -> S_stop,max = t0 + 141 cycles = t0 + 3525 ns,
    # lower t0 + 3575 > t0 + 3568
    r = ex2.select(low_line(t0, 3568), t0, dict(R7, nco_h=R7["nco_h"] + 256), S_R7P)
    eq("H + 1 cycle", (r["selected"], r["lower_ns"]), (False, t0 + 3575))
    # L from the chip: parity none, L = 10: ceil((858 + 9 x 3413) / 256) = ceil(31575 / 256) = ceil(123.34) = 124 ->
    # S_stop,max = t0 + 127 cycles = t0 + 3175 ns, lower t0 + 3225
    r = ex2.select(low_line(t0, 3230), t0, dict(R7, parity="none"), dict(S_R7P, parity="none"))
    eq("chip 8N1 at the r7 NCO", (r["selected"], r["lower_ns"], r["break_min"]), (True, t0 + 3225, 3260))
    r = ex2.select(low_line(t0, 3230), t0, R7, dict(S_R7P, parity="none"))
    eq("chip 8O1 (L = 11), sigrok call 8N1", (r["selected"], r["lower_ns"], r["break_min"]), (False, t0 + 3550, 3260))
    # the clock: 140 cycles at 20 ns = 2800 ns, + 40
    eq("clk 20 ns", ex2.select(low_line(t0, 3568), t0, dict(R7, clk_ns=20), S_R7P)["lower_ns"], t0 + 2840)
    # the constant m_c = 2 cycles
    eq("m_c", ex2.M_C_CYCLES, 2)


def t_p_samplerate():
    # samplerate 5e8 (2 ns per sample): bit_width = 52083.33; break_min = ceil(520833.33) = 520834;
    # D = 1041666 ns = 520833 samples (selected), 1041668 ns = 520834 samples (not)
    r = ex2.select(low_line(T0E, 1041666), T0E, C9600, S9600, samplerate=5 * 10**8)
    eq("2 ns samples: below", (r["selected"], r["break_min"], r["D_samples"]), (True, 520834, 520833))
    eq("2 ns samples: at", ex2.select(low_line(T0E, 1041668), T0E, C9600, S9600, samplerate=5 * 10**8)["selected"], False)


def t_p_invalid():
    line = low_line(T0E, 1015625)
    for what, chip, s in (("sigrok parity zero", C9600, dict(S9600, parity="zero")),
                          ("sigrok parity ignore", C9600, dict(S9600, parity="ignore")),
                          ("chip data_bits 10", dict(C9600, data_bits=10), S9600),
                          ("chip parity mark", dict(C9600, parity="mark"), S9600),
                          ("clk 0", dict(C9600, clk_ns=0), S9600),
                          ("baudrate 0", C9600, dict(S9600, baudrate=0)),
                          ("no nco_h", {k: v for k, v in C9600.items() if k != "nco_h"}, S9600)):
        raises(what, lambda chip=chip, s=s: ex2.select(line, T0E, chip, s))
    raises("first change not at 0", lambda: ex2.select([(5, 1), (T0E, 0), (T0E + 1015625, 1)], T0E, C9600, S9600))
    raises("times not increasing", lambda: ex2.select([(0, 1), (T0E, 0), (T0E, 1)], T0E, C9600, S9600))
    raises("level 2", lambda: ex2.select([(0, 1), (T0E, 2)], T0E, C9600, S9600))
    raises("repeated level", lambda: ex2.select([(0, 1), (T0E, 0), (T0E + 5, 0), (T0E + 1015625, 1)], T0E, C9600,
                                                 S9600))
    raises("time not a whole ns", lambda: ex2.select([(0, 1), (T0E + 0.5, 0), (T0E + 1015625, 1)], T0E, C9600, S9600))


# ---------------------------------------------------------------- P: t0 must be a frame start (EX2 calibration 1.4)
# The entry (selection_predicate): "for a frame with start edge t0 (a falling edge from idle high)". A frame start is
# one of the receiver rule the runner uses, uartstim.c7_frames: a fall from high, not before the previous frame's
# first stop-bit centre (after a stop bit sampled 0: not before the line is high again), with the line still low at
# the start bit's centre (else a false start). The independent bad cases a_0f_inwin_r0p (decoy t0 760620) and
# a_glitch_r0m (decoy 270010) were SELECTED by select() alone (docs/plans/w4-ex2/calibration/README.md 1.4).
# CHIP1K at T = 1000 ns, sigrok baudrate 1000000 (bit_width 1000.0, break_min 10000): selected iff 9600 < D < 10000.
S1K = {"baudrate": 1000000, "data_bits": 8, "parity": "none", "stop_bits": 1.0}
FS = "not a frame start"
# 0xFF at 1000 (low 1000-2000, then high; stop-bit centre 1000 + 9.5 T = 10500), then a 9750 ns low from 11000, back
# to back (contract P item 1: no minimum idle)
BB = [(0, 1), (1000, 0), (2000, 1), (11000, 0), (20750, 1)]


def t_p_frame_start():
    def refused(what, line, t0, **kw):
        r = ex2.select(line, t0, CHIP1K, S1K, **kw)
        eq(f"{what}: selected", r["selected"], False)
        has(f"{what}: reason", r["reasons"], FS)

    def started(what, line, t0, sel, **kw):
        r = ex2.select(line, t0, CHIP1K, S1K, **kw)
        eq(f"{what}: selected", r["selected"], sel)
        eq(f"{what}: no frame-start reason", [x for x in r["reasons"] if FS in x], [])
    # (1) a_0f_inwin's shape: 0x0F at 1000 (d0-d3 = 1: rise at 2000), d4 falls at 6000 and the line stays low 9750 ns
    # (inside the window). The frame at 1000 samples its stop bit (10500) low, so the receiver waits for the rise at
    # 15750: the fall at 6000 is inside the frame.
    line = [(0, 1), (1000, 0), (2000, 1), (6000, 0), (15750, 1)]
    refused("0x0F, the d4 fall", line, 6000)
    started("0x0F, its start (D = 1000)", line, 1000, False)
    # (2) a_glitch_r0m's shape: fall 1000, a 10 ns high glitch 1100-1110 inside the start bit, low until 10860 (the
    # run from 1110 is 9750). The start bit's centre (1500) is low: the frame starts at 1000 and samples its stop
    # bit (10500) low, so the receiver waits for 10860.
    line = [(0, 1), (1000, 0), (1100, 1), (1110, 0), (10860, 1)]
    refused("the fall after a glitch in the start bit", line, 1110)
    started("the start before the glitch (D = 100)", line, 1000, False)
    # (3) back to back: selected. The same low from 10200, inside 0xFF's stop bit before its centre: not a start.
    started("back to back", BB, 11000, True)
    refused("a fall before the previous stop-bit centre", [(0, 1), (1000, 0), (2000, 1), (10200, 0), (19950, 1)], 10200)
    # (4) a false start (300 ns low: high again at the start bit's centre 1500), then a frame at 5000
    line = [(0, 1), (1000, 0), (1300, 1), (5000, 0), (14750, 1)]
    refused("a false start", line, 1000)
    started("the frame after a false start", line, 5000, True)
    # (5) the receiver's bit time and arming time; default: the sigrok call's bit time 1e9 / baudrate, armed from 0.
    # At 1100 ns 0xFF samples its stop bit at 1000 + 9.5 x 1100 = 11450, inside the next low: 11000 is not a frame
    # start; armed at t_from = 11000 it is.
    started("BB, receiver bit time 1000 ns", BB, 11000, True, bit_ns=1000)
    refused("BB, receiver bit time 1100 ns", BB, 11000, bit_ns=1100)
    started("BB, receiver bit time 1100 ns armed at 11000", BB, 11000, True, bit_ns=1100, t_from=11000)
    # baudrate 909091: bit time 1099.9999 ns, break_min ceil(10 x 1099.9999) = 11000 > 9750: only the start refuses
    r = ex2.select(BB, 11000, CHIP1K, dict(S1K, baudrate=909091))
    eq("BB, the default bit time follows the call's baudrate", (r["selected"], [x for x in r["reasons"] if FS in x]
                                                                != []), (False, True))
    for bad in (0, -1000, "1000", True):
        raises(f"receiver bit_ns {bad!r}", lambda bad=bad: ex2.select(BB, 11000, CHIP1K, S1K, bit_ns=bad))


# ---------------------------------------------------------------- B: clause (b)
# Recorded sigrok 0.5.3 output (protoemu-judge:w3), classes rx-data, rx-parity-err, rx-warnings, rx-break; t0 = the
# start edge. Evidence run 2 (docs/plans/w4-ex2/raw/run2/<case>.txt, 9600 baud, t0 = 208333):
C_8N1 = [(312500, 1145834, "rx-data", "00"), (1145833, 1250000, "rx-warnings", "Frame error")]
C_8E1 = [(312500, 1145834, "rx-data", "00"), (1250000, 1354167, "rx-warnings", "Frame error")]
C_8O1 = [(312500, 1145834, "rx-data", "00"), (1145833, 1250000, "rx-parity-err", "Parity error"),
         (1250000, 1354167, "rx-warnings", "Frame error")]
B_8N1 = C_8N1 + [(208333, 1666666, "rx-break", "Break condition")]
E2_8N1 = C_8N1 + [(208333, 1250000, "rx-break", "Break condition")]
D_8N1 = [(312500, 1145834, "rx-data", "00")]
# Review run B (docs/plans/w4-ex2/review/raw/runB/<case>.txt, t0 = 250000):
RC1 = [(258681, 328126, "rx-data", "00"), (328125, 336806, "rx-warnings", "Frame error")]        # 115200 8N1
RD1 = [(354167, 1083334, "rx-data", "00"), (1083334, 1187501, "rx-warnings", "Frame error")]     # 9600 7N1
RE1 = [(354167, 1187501, "rx-data", "00"), (1187500, 1291667, "rx-warnings", "Frame error")]     # 8N1, stop_bits 1.5
RB2 = [(354167, 1187501, "rx-data", "00"), (1187500, 1291667, "rx-parity-err", "Parity error"),
       (1291667, 1395834, "rx-warnings", "Frame error"), (250000, 1500000, "rx-break", "Break condition")]  # 8O1 break
RF1 = [(354167, 1187501, "rx-data", "0F"), (1187500, 1291667, "rx-warnings", "Frame error"),
       (250000, 1916667, "rx-break", "Break condition")]                                               # 0x0F then low
# Stop-bit samples by hand: 8N1 9600: ceil(208333 + 52082.83 + 9 x 104166.67) = ceil(1197915.83) = 1197916, FE
# (1197916 - 52083, 1197916 + 52084) = (1145833, 1250000); 8E1/8O1 (bitnum 10): ceil(1302082.5) = 1302083 ->
# (1250000, 1354167); 115200: ceil(250000 + 4339.78 + 78125) = 332465 -> (328125, 336806); 7N1 (bitnum 8):
# ceil(1135416.17) = 1135417 -> (1083334, 1187501). All equal the recorded rows.


def S(baud, parity="none", n=8, stop=1.0):
    return {"baudrate": baud, "data_bits": n, "parity": parity, "stop_bits": stop}


def t_b_recorded_pass():
    for what, rows, t0, s in (("c_8N1_shortlow", C_8N1, T0E, S(9600)),
                              ("c_8E1_shortlow", C_8E1, T0E, S(9600, "even")),
                              ("c_8O1_shortlow (PE)", C_8O1, T0E, S(9600, "odd")),
                              ("e1_8N1_frame_minus1 (same rows as c)", C_8N1, T0E, S(9600)),
                              ("review C1 115200", RC1, 250000, S(115200)),
                              ("review D1 7N1", RD1, 250000, S(9600, n=7)),
                              ("review E1 stop_bits 1.5", RE1, 250000, S(9600, stop=1.5))):
        eq(what, n9.ex2_clause_b_findings(rows, t0, s), [])


def t_b_recorded_fail():
    f = n9.ex2_clause_b_findings(B_8N1, T0E, S(9600))
    eq("b_8N1_break: one finding", len(f), 1)
    has("b_8N1_break", f, "rx-break")
    has("e2_8N1_frame", n9.ex2_clause_b_findings(E2_8N1, T0E, S(9600)), "rx-break")
    f = n9.ex2_clause_b_findings(D_8N1, T0E, S(9600))
    eq("d_8N1_control: one finding", len(f), 1)
    has("d_8N1_control: no FE", f, "Frame error")
    f = n9.ex2_clause_b_findings(RB2, 250000, S(9600, "odd"))
    eq("review B2 (8O1 break): only the Break", len(f), 1)
    has("review B2", f, "rx-break")
    f = n9.ex2_clause_b_findings(RF1, 250000, S(9600))
    eq("review F1: data and Break", len(f), 2)
    has("review F1 data", f, "rx-data")
    has("review F1 break", f, "rx-break")


def t_b_mutated_rows():
    def chk(what, rows, s, sub, t0=T0E):
        f = n9.ex2_clause_b_findings(rows, t0, s)
        if not f:
            fail(f"{what}: no finding")
        has(what, f, sub)
    data, fe = C_8N1
    chk("data 01", [(data[0], data[1], "rx-data", "01"), fe], S(9600), "rx-data")
    chk("data not hex", [(data[0], data[1], "rx-data", "zz"), fe], S(9600), "rx-data")
    chk("two rx-data rows", [data, data, fe], S(9600), "rx-data")
    chk("no rx-data row", [fe], S(9600), "rx-data")
    chk("no FE", [data], S(9600), "Frame error")
    chk("FE one sample late", [data, (1145834, 1250001, "rx-warnings", "Frame error")], S(9600), "1197916")
    chk("FE range end + 1", [data, (1145833, 1250001, "rx-warnings", "Frame error")], S(9600), "1197916")
    chk("FE at the parity sample (8E1 frame judged with its rows shifted one bit early)",
        [data, (1145833, 1250000, "rx-warnings", "Frame error")], S(9600, "even"), "1302083")
    chk("FE with another text", [data, (1145833, 1250000, "rx-warnings", "FE")], S(9600), "Frame error")
    # a start-bit FE (pd.py L248-250) at the start sample ceil(208333 + 52082.83) = 260416: (208333, 312500)
    chk("extra start-bit FE", [(208333, 312500, "rx-warnings", "Frame error"), data, fe], S(9600), "rx-warnings")
    chk("the right FE twice", [data, fe, fe], S(9600), "rx-warnings")
    chk("8O1 without PE", [r for r in C_8O1 if r[2] != "rx-parity-err"], S(9600, "odd"), "rx-parity-err")
    chk("8O1 with two PE", C_8O1 + [(1145833, 1250000, "rx-parity-err", "Parity error")], S(9600, "odd"), "rx-parity-err")
    chk("8E1 with PE", C_8E1 + [(1145833, 1250000, "rx-parity-err", "Parity error")], S(9600, "even"), "rx-parity-err")
    chk("8N1 with PE", C_8N1 + [(1145833, 1250000, "rx-parity-err", "Parity error")], S(9600), "rx-parity-err")
    chk("Break added", C_8N1 + [(208333, 1250000, "rx-break", "Break condition")], S(9600), "rx-break")
    eq("data and Break: two findings", len(n9.ex2_clause_b_findings(
        [(data[0], data[1], "rx-data", "01"), fe, (208333, 1250000, "rx-break", "Break condition")], T0E, S(9600))), 2)


def t_b_row_scope():
    # rows starting before t0 are an earlier frame's; classes outside the four N9 reads are ignored
    eq("earlier FE ignored", n9.ex2_clause_b_findings([(100000, 150000, "rx-warnings", "Frame error")] + C_8N1, T0E,
                                                      S(9600)), [])
    eq("other classes ignored", n9.ex2_clause_b_findings(
        C_8N1 + [(208333, 312500, "rx-start", "Start bit"), (1145833, 1250000, "rx-parity-ok", "Stop bit")], T0E,
        S(9600)), [])
    # 9 data bits at bit_width 1000.0, t0 = 0: stop bitnum 10 -> s = ceil(499.5 + 10000) = 10500, FE (10000, 11000)
    eq("9N1", n9.ex2_clause_b_findings([(1000, 10000, "rx-data", "000"), (10000, 11000, "rx-warnings", "Frame error")],
                                       0, S(1000000, n=9)), [])
    raises("parity one", lambda: n9.ex2_clause_b_findings(C_8N1, T0E, S(9600, "one")))
    raises("row of three fields", lambda: n9.ex2_clause_b_findings([(1, 2, "rx-data")], T0E, S(9600)))
    raises("baudrate 0", lambda: n9.ex2_clause_b_findings(C_8N1, T0E, S(0)))


def t_b_sigrok_options():
    # the options of the sigrok call N9 (a) makes: baudrate int(round(baud)), stop_bits left at the default 1.0
    eq("uart_options 1e9/326", n9.uart_options(1e9 / 326, 8, "odd"),
       {"baudrate": 3067485, "data_bits": 8, "parity": "odd", "stop_bits": 1.0})
    eq("uart_options 1e9/106293", n9.uart_options(1e9 / 106293, 8, "none")["baudrate"], 9408)
    eq("break_min r6 - (T 341: baud 2932551, 10 x 341.00004)", n9.pd_break_min(n9.uart_options(1e9 / 341, 8, "none")),
       3411)
    eq("break_min 9600 8O1 (11 x 104166.67)", n9.pd_break_min(S(9600, "odd")), 1145834)


# ---------------------------------------------------------------- P + B per segment (ex2.judge_segment)
# One 8N1 segment at T = 1000 ns (CHIP1K): good 0x55 at 1000, short low at 11000 (low 9750 ns = 9 T + 3T/4), 3 T
# gap, good 0xAA at 24000. sigrok at bit_width 1000: sample of bit k = t0 + 500 + 1000 k; rx-data (t0 + 1000,
# t0 + 9000); FE at t0 + 9500: (t0 + 9000, t0 + 10000).
def seg_line(d):
    return [(0, 1), (1000, 0), (2000, 1), (3000, 0), (4000, 1), (5000, 0), (6000, 1), (7000, 0), (8000, 1), (9000, 0),
            (10000, 1), (11000, 0), (11000 + d, 1), (24000, 0), (26000, 1), (27000, 0), (28000, 1), (29000, 0),
            (30000, 1), (31000, 0), (32000, 1)]


SEG_FRAMES = [{"start_ns": 1000, "data": "0x55", "parity_bit": None, "stop_bit": 1, "kind": "good"},
              {"start_ns": 11000, "data": "0x00", "parity_bit": None, "stop_bit": 0, "kind": "short_low"},
              {"start_ns": 24000, "data": "0xAA", "parity_bit": None, "stop_bit": 1, "kind": "good"}]
SEG_ROWS = [(2000, 10000, "rx-data", "55"), (12000, 20000, "rx-data", "00"), (20000, 21000, "rx-warnings", "Frame error"),
            (25000, 33000, "rx-data", "AA")]


def t_seg_selected():
    f, rec, sel = ex2.judge_segment(seg_line(9750), SEG_FRAMES, SEG_ROWS, CHIP1K, 8, "none", 1000)
    eq("no counted finding", f, [])
    eq("selection per frame", [s["selected"] for s in sel], [False, True, False])
    # D 9750: 9750 - 9600 = 150 ns; 10000 - 9750 = 250 samples
    eq("margins", (sel[1]["margin_lower_ns"], sel[1]["margin_upper_samples"]), (150, 250))
    has("recorded: the selected frame", rec, "11000", count=1)
    has("recorded, not counted", rec, "recorded, not counted", count=1)
    eq("the good frames: D = 1000 (0x55: bit 0 is 1) and 2000 (0xAA)", (sel[0]["D_ns"], sel[2]["D_ns"]), (1000, 2000))


def t_seg_not_selected():
    # the short low ends at 9550 ns: past the stimulus's stop centre (9500) but not past S_stop,max + m_c (9600)
    f, rec, sel = ex2.judge_segment(seg_line(9550), SEG_FRAMES, SEG_ROWS, CHIP1K, 8, "none", 1000)
    eq("selection", [s["selected"] for s in sel], [False, False, False])
    has("counted: not selected", f, "not selected", count=1)
    has("counted: the frame", f, "11000")
    eq("nothing recorded as EX2", [r for r in rec if "recorded, not counted" in r], [])


def t_seg_clause_b_counted():
    rows = [r if r[0] != 12000 else (12000, 20000, "rx-data", "01") for r in SEG_ROWS]
    f, _, _ = ex2.judge_segment(seg_line(9750), SEG_FRAMES, rows, CHIP1K, 8, "none", 1000)
    has("data 01 in the selected frame", f, "rx-data", count=1)
    f, _, _ = ex2.judge_segment(seg_line(9750), SEG_FRAMES, SEG_ROWS + [(11000, 20750, "rx-break", "Break condition")],
                                CHIP1K, 8, "none", 1000)
    has("Break in the selected frame", f, "rx-break", count=1)
    f, _, _ = ex2.judge_segment(seg_line(9750), SEG_FRAMES, [r for r in SEG_ROWS if r[2] != "rx-warnings"], CHIP1K, 8,
                                "none", 1000)
    has("FE missing in the selected frame", f, "Frame error", count=1)
    rows = [r if r[0] != 2000 else (2000, 10000, "rx-data", "54") for r in SEG_ROWS]
    f, _, _ = ex2.judge_segment(seg_line(9750), SEG_FRAMES, rows, CHIP1K, 8, "none", 1000)
    has("a good frame's wrong data is still found (N9 (a) unchanged)", f, "frame 0", count=1)


def t_seg_wrong_label():
    fr = [dict(f, kind="good") if f["start_ns"] == 11000 else f for f in SEG_FRAMES]
    f, _, sel = ex2.judge_segment(seg_line(9750), fr, SEG_ROWS, CHIP1K, 8, "none", 1000)
    eq("still selected (mechanical)", sel[1]["selected"], True)
    has("label", f, "written as", count=1)


def t_seg_receiver_window():
    # judge_segment and rx_n9a judge each t0 under the receiver rule of the runner's segment: uartcases.stimulus finds
    # the frames with c7_frames(line, n, parity, bit_ns, start_ns, end_ns). Line BB as two segments: [1000, 11000) at
    # T = 1000 holds 0xFF; [11000, 30000) at T = 1100 holds the 9750 ns low from 11000 (sigrok baudrate 909091,
    # break_min 11000; lower bound t0 + 9600: selected as a frame start). Over the whole line at 1100 ns the receiver
    # samples 0xFF's stop bit at 11450, inside that low (t_p_frame_start (5)).
    fb = {"start_ns": 11000, "data": "0x00", "parity_bit": None, "stop_bit": 0, "kind": "short_low"}
    _, _, sel = ex2.judge_segment(BB, [fb], [], CHIP1K, 8, "none", 1100, start_ns=11000, end_ns=30000)
    eq("judge_segment, segment from 11000: selected", sel[0]["selected"], True)
    f, _, sel = ex2.judge_segment(BB, [fb], [], CHIP1K, 8, "none", 1100)
    eq("judge_segment, receiver armed from 0: not a frame start",
       (sel[0]["selected"], [x for x in sel[0]["reasons"] if FS in x] != []), (False, True))
    has("judge_segment, receiver armed from 0: counted as an unselected short low", f, "not selected", count=1)
    case = uc.Case("W-06", "W-06.test", "rx", 8, "none", 1, 1000000, 20)
    fa = {"start_ns": 1000, "data": "0xFF", "parity_bit": None, "stop_bit": 1, "kind": "good"}
    stim = {"segments": [{"start_ns": 1000, "end_ns": 11000, "sign": "+", "bit_ns": 1000},
                         {"start_ns": 11000, "end_ns": 30000, "sign": "-", "bit_ns": 1100}],
            "frames": [fa, fb], "glitches": []}
    _, _, _, info = rm.rx_n9a(case, stim, BB, CHIP1K, lambda *a: [], "judge.vcd")
    eq("rx_n9a passes each segment's bounds", [(x["start_ns"], x["selected"]) for x in info], [(11000, True)])


# ---------------------------------------------------------------- the matrix runner's n9a column (run_matrix.rx_n9a)

def t_matrix_n9a():
    case = uc.Case("W-06", "W-06.test", "rx", 8, "none", 1, 1000000, 20)
    stim = {"segments": [{"start_ns": 1000, "end_ns": 37000, "sign": "+", "bit_ns": 1000}], "frames": SEG_FRAMES,
            "glitches": []}
    calls = []

    def fake(path, baud, n, parity):
        calls.append((path, baud, n, parity))
        return list(SEG_ROWS)
    fa, rec, allrows, info = rm.rx_n9a(case, stim, seg_line(9750), CHIP1K, fake, "judge.vcd")
    eq("sigrok called once per segment at 1e9 / bit_ns", calls, [("judge.vcd", 1e9 / 1000, 8, "none")])
    eq("n9a findings", fa, [])
    has("recorded", rec, "recorded, not counted", count=1)
    eq("rows kept", allrows, sorted(SEG_ROWS))
    eq("ex2 info: the short low", [(x["start_ns"], x["kind"], x["selected"]) for x in info], [(11000, "short_low", True)])
    fa, rec, _, info = rm.rx_n9a(case, stim, seg_line(9550), CHIP1K, fake, "judge.vcd")
    has("not selected: counted (was recorded only in W3)", fa, "not selected", count=1)
    eq("ex2 info", [(x["start_ns"], x["selected"]) for x in info], [(11000, False)])


# ---------------------------------------------------------------- uartstim: the short low's length

def t_stim_low_ns():
    T = 1000
    eq("default (9 T + 3T/4)", uartstim.author_frame(0, 8, "none", 1, T, "short_low"), ([(0, 9750), (1, 250)], 10000))
    eq("low_ns 9600", uartstim.author_frame(0, 8, "none", 1, T, "short_low", 1, 9600), ([(0, 9600), (1, 400)], 10000))
    eq("low_ns keyword, 8O1", uartstim.author_frame(0, 8, "odd", 1, T, "short_low", low_ns=10900),
       ([(0, 10900), (1, 100)], 11000))
    for what, args in (("at the stimulus's stop centre (9.5 T)", (0, 8, "none", 1, T, "short_low", 1, 9500)),
                       ("a whole frame", (0, 8, "none", 1, T, "short_low", 1, 10000)),
                       ("not a whole ns", (0, 8, "none", 1, T, "short_low", 1, 9600.5)),
                       ("on a break", (0, 8, "none", 1, T, "break", 1, 9600))):
        raises(what, lambda args=args: uartstim.author_frame(*args))
    ch, starts = uartstim.stream([(0x55, 8, "none", 1, "good", 0), (0, 8, "none", 1, "short_low", 3000, 1, 9750),
                                  (0xAA, 8, "none", 1, "good", 0)], T, t0=1000)
    eq("stream with an 8-tuple", (ch, starts), (seg_line(9750) + [], [1000, 11000, 24000]))


# ---------------------------------------------------------------- W-06: all 18 short lows selected, 3 moved

# per W-06 row (ca.w06_rows order r0..r8): S_stop,max + m_c - t0 (ns), break_min (+ segment, - segment), D (+, -).
# Lower bounds = the review's firmware stop-sample upper end + 2 cycles (review/raw/w06-margins.txt "firmware stop
# sample lo..<hi": hi = (3 + ceil(H + (L-1) P)) clk); e.g. r3 8N1 115200 clk 25: ceil((43150 + 9 x 88889) / 256) =
# ceil(3293.56) = 3294 -> 3297 cycles = 82425 ns, + 50. break_min: ceil(L_frame x 1e9 / round(1e9 / T)), e.g. r0 +:
# T 102124, baud 9792, 10 x 102124.18 -> 1021242; r6 -: T 341, baud 2932551, 10 x 341.00004 -> 3411. D unchanged:
# (1 + n + p) T + floor(3 T / 4), e.g. r1 -: 10 x 106293 + 79719 = 1142649. Moved (+ segments of r6-r8): the middle
# (lower + break_min) // 2. W9-Q28R (2026-12-17) changed the 3 Mbaud H of the NCO table (isa 10.6.1 as rewritten by
# S84; docs/plans/w9/q28r/margin.py): 50 MHz 0x0004A8 -> 0x000553, 40 MHz 0x00035A -> 0x000404, so the lower bounds
# of r6-r8 move: r6 8N1 clk 20: ceil((1363 + 9 x 4267) / 256) = ceil(155.34) = 156 -> 159 cycles = 3180 ns, + 40 =
# 3220 (was 3200); r7 8O1 clk 25: ceil((1028 + 10 x 3413) / 256) = ceil(137.34) = 138 -> 141 cycles = 3525 ns, + 50 =
# 3575 (was 3550); r8 8E1 clk 20: ceil((1363 + 10 x 4267) / 256) = ceil(172.004) = 173 -> 176 cycles = 3520 ns, + 40 =
# 3560 (was 3540). Moved: r6 (3220 + 3260) // 2 = 3240 (default 3178; before W9-Q28R 3230), r7 (3575 + 3586) // 2 =
# 3580 (default 3504; was 3568), r8 (3560 + 3586) // 2 = 3573 (default 3504; was 3563). The - segments (D = default)
# stay inside: 3220 < 3324 < 3411, 3575 < 3665 < 3752, 3560 < 3665 < 3752.
W06 = {0: (989060, (1021242, 1062926), (995709, 1036356)),
       1: (1093250, (1123367, 1169218), (1097833, 1142649)),
       2: (1093220, (1123367, 1169218), (1097833, 1142649)),
       3: (82475, (85100, 88581), (82972, 86365)),
       4: (91120, (93610, 97439), (91482, 95223)),
       5: (91150, (93610, 97439), (91482, 95223)),
       6: (3220, (3260, 3411), (3240, 3324)),
       7: (3575, (3586, 3752), (3580, 3665)),
       8: (3560, (3586, 3752), (3573, 3665))}
W06_DEFAULT_PLUS = {6: 3178, 7: 3504, 8: 3504}


def w06_cases():
    cs = [c for c in uc.all_cases() if c.cid == "W-06"]
    eq("W-06 rows", len(cs), 9)
    return cs


def t_w06_lengths():
    for i, c in enumerate(w06_cases()):
        for k, (sign, _) in enumerate(c.rx["segments"]):
            T = uc._bit_ns(c, sign)
            eq(f"{c.run} {sign}: short low", uc.w06_short_low_ns(c, T), W06[i][2][k])
            default = (1 + c.n + uc.p_bits(c.parity)) * T + (3 * T) // 4
            moved = sign == "+" and i in W06_DEFAULT_PLUS
            eq(f"{c.run} {sign}: moved", uc.w06_short_low_ns(c, T) != default, moved)
            if moved:
                eq(f"{c.run} {sign}: was", default, W06_DEFAULT_PLUS[i])


def t_w06_stimulus_selected():
    n_sel = 0
    with tempfile.TemporaryDirectory() as td:
        for i, c in enumerate(w06_cases()):
            st = uc.stimulus(c, td, pathlib.Path(td) / c.run)
            chip = uc.ex2_chip(c)
            for k, s in enumerate(st["segments"]):
                fr = [f for f in st["frames"] if s["start_ns"] <= f["start_ns"] < s["end_ns"]]
                sl = [f for f in fr if f["kind"] == "short_low"]
                eq(f"{c.run} {s['sign']}: one short low", len(sl), 1)
                r = ex2.select(st["line"], sl[0]["start_ns"], chip, n9.uart_options(1e9 / s["bit_ns"], c.n, c.parity))
                t0 = sl[0]["start_ns"]
                eq(f"{c.run} {s['sign']}: (selected, D, lower - t0, break_min)",
                   (r["selected"], r["D_ns"], r["lower_ns"] - t0, r["break_min"]),
                   (True, W06[i][2][k], W06[i][0], W06[i][1][k]))
                n_sel += r["selected"]
                # every other frame of the segment is not selected (N9 (a) judges them as before)
                for f in fr:
                    if f is not sl[0]:
                        eq(f"{c.run} frame at {f['start_ns']} ({f['kind']})", ex2.select(
                            st["line"], f["start_ns"], chip, n9.uart_options(1e9 / s["bit_ns"], c.n, c.parity))[
                            "selected"], False)
    eq("W-06 short lows selected", n_sel, 18)


def t_w06_frame_starts_unchanged():
    # moving a short low's rise keeps the frame length: every frame starts where it started in W3 (each frame's length
    # from author_frame's default, plus its gap)
    with tempfile.TemporaryDirectory() as td:
        for c in w06_cases():
            st = uc.stimulus(c, td, pathlib.Path(td) / c.run)
            for (sign, T, frames), s in zip(uc.author_segments(c), st["segments"]):
                t, want = s["start_ns"], []
                for fr in frames:
                    v, n, p, sb, kd, gap, mb = fr[:7]
                    want.append(t)
                    t += uartstim.author_frame(v, n, p, sb, T, kd, mb)[1] + gap
                got = [f["start_ns"] for f in st["frames"] if s["start_ns"] <= f["start_ns"] < s["end_ns"]]
                eq(f"{c.run} {sign}: frame starts", got, want)


def t_ex2_chip():
    c = w06_cases()[7]
    eq("table chip (r7)", uc.ex2_chip(c), R7_TABLE)
    build = {"recs": [], "wrap": (None, None)}
    eq("the run's chip = what host_config writes", uc.ex2_chip(c, build), R7_TABLE)
    c.mut = {"nco_h_half": True}
    eq("a configuration mutant is evaluated with its own H (0xD55 // 2)", uc.ex2_chip(c, build)["nco_h"], 0xD55 // 2)
    eq("the stimulus does not move with a mutant", uc.w06_short_low_ns(c, 326), 3580)
    c.mut = {}


# ---------------------------------------------------------------- command line (ex2.main)

def run_cli(argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        rc = ex2.main(argv)
    return rc, out.getvalue().splitlines()


def t_cli_predicate():
    with tempfile.TemporaryDirectory() as td:
        d = pathlib.Path(td)
        w = vcd1.Wave({"uart_rx": low_line(20000, 3568)}, 30000)
        (d / "r7.vcd").write_text(vcd1.to_vcd_text(w))
        cases = [{"id": "mid", "line": low_line(20000, 3568), "t0_ns": 20000, "chip": R7, "sigrok": S_R7P,
                  "expect": "SELECTED"},
                 {"id": "w3", "line": low_line(20000, 3504), "t0_ns": 20000, "chip": R7, "sigrok": S_R7P,
                  "expect": "NOT_SELECTED"},
                 {"id": "sb05", "line": low_line(20000, 3568), "t0_ns": 20000, "chip": R7,
                  "sigrok": dict(S_R7P, stop_bits=0.5), "expect": "ERROR"},
                 {"id": "vcd", "vcd": "r7.vcd", "t0_ns": 20000, "chip": R7, "sigrok": S_R7P},
                 {"id": "noexp", "line": low_line(20000, 3586), "t0_ns": 20000, "chip": R7, "sigrok": S_R7P}]
        (d / "p.json").write_text(json.dumps(cases))
        rc, out = run_cli(["predicate", str(d / "p.json")])
        eq("rc", rc, 0)
        rows = {x.split("\t")[0]: x.split("\t") for x in out if "\t" in x}
        eq("mid", rows["mid"][1:4], ["SELECTED", "expect=SELECTED", "AGREE"])
        eq("w3", rows["w3"][1:4], ["NOT_SELECTED", "expect=NOT_SELECTED", "AGREE"])
        eq("sb05", rows["sb05"][1:4], ["ERROR", "expect=ERROR", "AGREE"])
        eq("vcd input", rows["vcd"][1], "SELECTED")
        eq("no expect", rows["noexp"][1], "NOT_SELECTED")
        has("summary", out[-1:], "SUMMARY: predicate 5 cases")
        cases[1]["expect"] = "SELECTED"
        (d / "p2.json").write_text(json.dumps(cases))
        rc, out = run_cli(["predicate", str(d / "p2.json")])
        eq("rc with a DISAGREE", rc, 1)
        has("DISAGREE (case lines; the SUMMARY line names the count)", out, "\tDISAGREE\t", count=1)
        has("summary count", out[-1:], "1 DISAGREE", count=1)
        (d / "p3.json").write_text(json.dumps([{"id": "x", "line": low_line(20000, 3568), "t0_ns": 20000, "chip": R7,
                                                "sigrok": dict(S_R7P, stop_bits=0.5)}]))
        eq("rc with an unexpected ERROR", run_cli(["predicate", str(d / "p3.json")])[0], 1)
        (d / "bad.json").write_text("{}")
        eq("rc on a file that is not a list", run_cli(["predicate", str(d / "bad.json")])[0], 2)


def t_cli_clause_b_and_segment():
    with tempfile.TemporaryDirectory() as td:
        d = pathlib.Path(td)
        (d / "b.json").write_text(json.dumps([
            {"id": "c8N1", "rows": C_8N1, "t0": T0E, "sigrok": S(9600), "expect": "PASS"},
            {"id": "b8N1", "rows": B_8N1, "t0": T0E, "sigrok": S(9600), "expect": "FAIL"},
            {"id": "next", "rows": C_8N1 + [(1300000, 1400000, "rx-break", "Break condition")], "t0": T0E,
             "next_t0": 1300000, "sigrok": S(9600), "expect": "PASS"}]))
        rc, out = run_cli(["clause-b", str(d / "b.json")])
        eq("clause-b rc", rc, 0)
        rows = {x.split("\t")[0]: x.split("\t") for x in out if "\t" in x}
        eq("c8N1", rows["c8N1"][1:4], ["PASS", "expect=PASS", "AGREE"])
        eq("b8N1", rows["b8N1"][1:4], ["FAIL", "expect=FAIL", "AGREE"])
        eq("next_t0 drops the next frame's rows", rows["next"][1], "PASS")
        for name, dd in (("sel", 9750), ("low", 9550)):
            (d / f"{name}.vcd").write_text(vcd1.to_vcd_text(vcd1.Wave({"uart_rx": seg_line(dd)}, 40000)))
        (d / "s.json").write_text(json.dumps([
            {"id": "sel", "vcd": "sel.vcd", "bit_ns": 1000, "chip": CHIP1K, "kinds": ["good", "short_low", "good"],
             "rows": SEG_ROWS, "expect": "PASS"},
            {"id": "low", "vcd": "low.vcd", "bit_ns": 1000, "chip": CHIP1K, "kinds": ["good", "short_low", "good"],
             "rows": SEG_ROWS, "expect": "FAIL"},
            {"id": "kinds", "vcd": "sel.vcd", "bit_ns": 1000, "chip": CHIP1K, "kinds": ["good", "short_low"],
             "rows": SEG_ROWS, "expect": "ERROR"}]))
        rc, out = run_cli(["segment", str(d / "s.json")])
        eq("segment rc", rc, 0)
        rows = {x.split("\t")[0]: x.split("\t") for x in out if "\t" in x}
        eq("sel", rows["sel"][1:4], ["PASS", "expect=PASS", "AGREE"])
        eq("low", rows["low"][1:4], ["FAIL", "expect=FAIL", "AGREE"])
        eq("kinds count differs from the frames found", rows["kinds"][1:4], ["ERROR", "expect=ERROR", "AGREE"])


def main():
    test("P.r7_plus_segment_window_and_margins", t_p_r7_window)
    test("P.evidence_lows_at_9600", t_p_evidence_9600)
    test("P.threshold_follows_stop_bits_and_asserts_1.0", t_p_stop_bits)
    test("P.start_edge_rise_glitch_and_review_F1", t_p_line_shapes)
    test("P.bound_from_the_chip_H_P_L_clk", t_p_chip_dependence)
    test("P.samplerate", t_p_samplerate)
    test("P.invalid_inputs_are_errors", t_p_invalid)
    test("P.t0_must_be_a_frame_start_under_the_receiver_rule", t_p_frame_start)
    test("B.recorded_sigrok_short_lows_pass", t_b_recorded_pass)
    test("B.recorded_sigrok_breaks_and_control_fail", t_b_recorded_fail)
    test("B.mutated_rows_fail", t_b_mutated_rows)
    test("B.row_scope_and_9_bits", t_b_row_scope)
    test("B.sigrok_call_options_and_break_min", t_b_sigrok_options)
    test("segment.selected_short_low_judged_by_clause_b", t_seg_selected)
    test("segment.unselected_short_low_counted", t_seg_not_selected)
    test("segment.clause_b_findings_counted", t_seg_clause_b_counted)
    test("segment.selected_frame_with_another_label", t_seg_wrong_label)
    test("segment.receiver_rule_of_the_runner_segment", t_seg_receiver_window)
    test("run_matrix.rx_n9a_counts_clause_b_and_unselected", t_matrix_n9a)
    test("uartstim.short_low_length", t_stim_low_ns)
    test("W-06.short_low_lengths_3_moved_15_unchanged", t_w06_lengths)
    test("W-06.all_18_short_lows_selected_on_the_stimulus", t_w06_stimulus_selected)
    test("W-06.frame_starts_unchanged", t_w06_frame_starts_unchanged)
    test("uartcases.ex2_chip_table_and_run", t_ex2_chip)
    test("cli.predicate", t_cli_predicate)
    test("cli.clause_b_and_segment", t_cli_clause_b_and_segment)
    nf = 0
    for name, r in RESULTS:
        print(f"PASS {name}" if r is None else f"FAIL {name}: {r}")
        nf += r is not None
    print(f"SUMMARY: {len(RESULTS)} tests, {len(RESULTS) - nf} passed, {nf} failed")
    sys.exit(1 if nf else 0)


if __name__ == "__main__":
    main()
