#!/usr/bin/env python3
"""Tests of the EX2 runner wiring (W4, EX2 calibration step 3, 2026-11-19; receipt docs/plans/w4-ex2/calibration/
README.md). The EX2 entry (test/judge-exemptions.yaml, `selection_predicate` and `replacement_rule`): "The override
applies only when this predicate holds AND the replacement rule passes", and replacement rule (a) is "N3 ... is green
for the whole run". So sigrok's missing Break on a selected frame is waived (recorded, not counted) only when
  - the predicate selects the frame (ex2.select; tested in test_ex2.py),
  - clause (b) passes for that frame (n9.ex2_clause_b_findings), and
  - N3 is green for the whole run (run_matrix.ex2_exemption_state -> ex2.judge_segment(..., exemption_off=...)).
Otherwise the missing Break is counted as an n9a finding (isa 7.9: FE + BRK for this frame), next to clause (b)'s own
findings. Covered: ex2.judge_segment's exemption_off, the per-frame clause (b) condition, run_matrix.rx_n9a passing it
through, run_matrix.ex2_exemption_state. run_matrix.run_case's use of it needs a model run: shown by the broken-frame
run in the judge image (calibration README, step 3), not here.
usage: python3 -I test/proto_model/tests/test_ex2_wiring.py   (PM_IMPL=<dir> runs against the modules in <dir>)
One PASS/FAIL line per check, SUMMARY, exit 1 on a failure.
Fixture (as test_ex2.py's segment tests, derived there from pd.py and isa 10.6.1): one 8N1 segment at T = 1000 ns,
chip clk 20 ns, NCO_PER 12800 (P = 50 cycles), NCO_H 6400 (H = 25): S_stop,max + m_c = t0 + 9600 ns, break_min 10000.
Good 0x55 at 1000, short low at 11000 (low 9750 ns: selected), good 0xAA at 24000. sigrok: rx-data 00 at 12000-20000,
Frame error at the first stop bit sample 20500: putg range 20000-21000.
"""
import importlib
import os
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parent.parent.parent
for p in (REPO / "fw" / "host", REPO / "test" / "judges", HERE.parent):
    sys.path.insert(0, str(p))
if os.environ.get("PM_IMPL"):
    sys.path.insert(0, os.environ["PM_IMPL"])

IMPORT_ERRORS = {}


def _imp(name):
    try:
        return importlib.import_module(name)
    except Exception as e:  # noqa: BLE001
        IMPORT_ERRORS[name] = f"{type(e).__name__}: {e}"
        return None


ex2 = _imp("ex2")
uc = _imp("uartcases")
rm = _imp("run_matrix")

RESULTS = []


class Check(Exception):
    pass


def fail(m):
    raise Check(m)


def eq(what, got, want):
    if got != want:
        fail(f"{what}: got {got!r}, want {want!r}")


def has(what, texts, sub, count=None):
    n = sum(sub in t for t in texts)
    if (count is None and n == 0) or (count is not None and n != count):
        fail(f"{what}: {n} of {texts!r} contain {sub!r}" + ("" if count is None else f", want {count}"))


def test(name, f):
    try:
        f()
        RESULTS.append((name, None))
    except Check as e:
        RESULTS.append((name, str(e)))
    except Exception as e:  # noqa: BLE001
        RESULTS.append((name, f"exception {e!r}" + (f"; import errors {IMPORT_ERRORS}" if IMPORT_ERRORS else "")))


CHIP1K = {"clk_ns": 20, "nco_per": 12800, "nco_h": 6400, "data_bits": 8, "parity": "none"}


def seg_line(d):
    return [(0, 1), (1000, 0), (2000, 1), (3000, 0), (4000, 1), (5000, 0), (6000, 1), (7000, 0), (8000, 1), (9000, 0),
            (10000, 1), (11000, 0), (11000 + d, 1), (24000, 0), (26000, 1), (27000, 0), (28000, 1), (29000, 0),
            (30000, 1), (31000, 0), (32000, 1)]


FRAMES = [{"start_ns": 1000, "data": "0x55", "parity_bit": None, "stop_bit": 1, "kind": "good"},
          {"start_ns": 11000, "data": "0x00", "parity_bit": None, "stop_bit": 0, "kind": "short_low"},
          {"start_ns": 24000, "data": "0xAA", "parity_bit": None, "stop_bit": 1, "kind": "good"}]
ROWS = [(2000, 10000, "rx-data", "55"), (12000, 20000, "rx-data", "00"), (20000, 21000, "rx-warnings", "Frame error"),
        (25000, 33000, "rx-data", "AA")]
NOT_APPLIED = "EX2 not applied"
WAIVED = "recorded, not counted"


def seg(rows=ROWS, **kw):
    return ex2.judge_segment(seg_line(9750), FRAMES, rows, CHIP1K, 8, "none", 1000, **kw)


def t_in_force():
    f, rec, sel = seg()
    eq("selection", [s["selected"] for s in sel], [False, True, False])
    eq("no counted finding", f, [])
    has("waived and recorded", rec, WAIVED, count=1)
    f, rec, _ = seg(exemption_off=None)
    eq("exemption_off=None is the same", f, [])
    has("waived (explicit None)", rec, WAIVED, count=1)


def t_n3_red():
    f, rec, sel = seg(exemption_off="N3 red for this run (1 finding)")
    eq("still selected (the predicate does not depend on N3)", sel[1]["selected"], True)
    has("the missing Break counted", f, NOT_APPLIED, count=1)
    has("... for the selected frame", f, "frame 1 at 11000 ns", count=1)
    has("... naming the reason", f, "N3 red", count=1)
    has("... naming the missing class", f, "rx-break", count=1)
    eq("not waived", [r for r in rec if WAIVED in r], [])
    has("recorded as not applied", rec, NOT_APPLIED, count=1)


def t_clause_b_red():
    rows = [r for r in ROWS if r[2] != "rx-warnings"]                      # FE missing in the selected frame
    f, rec, _ = seg(rows)
    has("clause (b) finding", f, "EX2 clause (b)", count=1)
    has("and the missing Break counted", f, NOT_APPLIED, count=1)
    has("... because clause (b) is red", [x for x in f if NOT_APPLIED in x], "clause (b)", count=1)
    eq("not waived", [r for r in rec if WAIVED in r], [])
    rows = [r if r[0] != 12000 else (12000, 20000, "rx-data", "80") for r in ROWS]   # data not 0
    f, rec, _ = seg(rows)
    has("data 80: missing Break counted", f, NOT_APPLIED, count=1)
    eq("data 80: not waived", [r for r in rec if WAIVED in r], [])


def t_break_present():
    rows = ROWS + [(11000, 20750, "rx-break", "Break condition")]           # sigrok gives the Break after all
    f, rec, _ = seg(rows, exemption_off="N3 red")
    has("clause (b) still names the Break", f, "EX2 clause (b)", count=1)
    eq("no missing-Break finding when sigrok gives one", [x for x in f if NOT_APPLIED in x], [])
    eq("not waived", [r for r in rec if WAIVED in r], [])


def t_unselected_unchanged():
    f, rec, sel = ex2.judge_segment(seg_line(9550), FRAMES, ROWS, CHIP1K, 8, "none", 1000, exemption_off="N3 red")
    eq("not selected", sel[1]["selected"], False)
    has("the unselected short low is counted as before", f, "not selected", count=1)
    eq("no EX2-not-applied line for an unselected frame", [x for x in f + rec if NOT_APPLIED in x], [])
    f2, _, _ = ex2.judge_segment(seg_line(9550), FRAMES, ROWS, CHIP1K, 8, "none", 1000)
    eq("same findings with the exemption in force", f, f2)


def t_rx_n9a_passes_it():
    case = uc.Case("W-06", "W-06.test", "rx", 8, "none", 1, 1000000, 20)
    stim = {"segments": [{"start_ns": 1000, "end_ns": 37000, "sign": "+", "bit_ns": 1000}], "frames": FRAMES,
            "glitches": []}
    fake = lambda path, baud, n, parity: list(ROWS)                      # noqa: E731
    fa, rec, _, info = rm.rx_n9a(case, stim, seg_line(9750), CHIP1K, fake, "judge.vcd")
    eq("in force by default", fa, [])
    fa, rec, _, info = rm.rx_n9a(case, stim, seg_line(9750), CHIP1K, fake, "judge.vcd", exemption_off="N3 red (x)")
    has("rx_n9a: counted when not in force", fa, NOT_APPLIED, count=1)
    eq("rx_n9a: not waived", [r for r in rec if WAIVED in r], [])
    eq("ex2 info unchanged", [(x["start_ns"], x["selected"]) for x in info], [(11000, True)])


def t_exemption_state():
    eq("N3 green: in force", rm.ex2_exemption_state([]), None)
    s = rm.ex2_exemption_state(["N3: word 6: got 0xC000, expected 0x0000 (frame at 11000 ns)"])
    if not isinstance(s, str):
        fail(f"N3 red: want a reason string, got {s!r}")
    has("reason names N3", [s], "N3 red")
    has("reason quotes the first finding", [s], "word 6")


def main():
    test("wiring.in_force_waives_and_records", t_in_force)
    test("wiring.n3_red_counts_the_missing_break", t_n3_red)
    test("wiring.clause_b_red_counts_the_missing_break", t_clause_b_red)
    test("wiring.break_present_not_counted_as_missing", t_break_present)
    test("wiring.unselected_frames_unchanged", t_unselected_unchanged)
    test("wiring.rx_n9a_passes_exemption_off", t_rx_n9a_passes_it)
    test("wiring.run_matrix_exemption_state_from_n3", t_exemption_state)
    nf = 0
    for name, r in RESULTS:
        print(f"PASS {name}" if r is None else f"FAIL {name}: {r}")
        nf += r is not None
    print(f"SUMMARY: {len(RESULTS)} tests, {len(RESULTS) - nf} passed, {nf} failed")
    sys.exit(1 if nf else 0)


if __name__ == "__main__":
    main()
