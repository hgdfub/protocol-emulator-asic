#!/usr/bin/env python3
"""Tests of test/wp8c/phase.py (W3 WP8c, the synchronizer-phase demonstration). Written before phase.py.

usage: python3 test/wp8c/test_phase.py [--image WORK]
  without --image: the pure tests only (any host with python3; standard library)
  --image WORK:    also the image tests (protoemu-judge:w3, from the stage root after
                   dune build tools/ditto/ditto_cli.exe tools/asm/pasm.exe tools/modelrun/modelrun_cli.exe);
                   they run real model runs through tools/ditto and tools/modelrun in WORK
  PHASE_IMPL=DIR:  import phase.py from DIR instead of test/wp8c (the red stub test/wp8c/stubs, or a mutant)
Prints one PASS/FAIL line per check and a SUMMARY line; exit 1 on any FAIL. A check that raises is reported as
"FAIL (exception ...)" and counted apart, so a red run shows whether it is red by assertion.
"""
import os
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, os.environ.get("PHASE_IMPL", str(HERE)))
import phase  # noqa: E402

RESULTS = {"pass": 0, "fail": 0, "exc": 0}


def check(name, got, want):
    if got == want:
        RESULTS["pass"] += 1
        print(f"PASS {name}")
    else:
        RESULTS["fail"] += 1
        print(f"FAIL {name}: got {got!r}, want {want!r}")


def guarded(name, fn):
    try:
        fn()
    except Exception as e:  # reported, never swallowed
        RESULTS["exc"] += 1
        print(f"FAIL {name} (exception {type(e).__name__}: {e})")


def raises(fn, exc=ValueError):
    try:
        fn()
    except exc:
        return True
    except Exception as e:
        return f"raised {type(e).__name__}"
    return False


# ------------------------------------------------------------------------------------------------ pure tests

def t_shift_events():
    pads = [(0, "ui_in_3", 1), (22000, "ui_in_3", 0), (23000, "ui_in_3", 1)]
    check("shift_events: the time-0 level stays, every other event moves by +7",
          phase.shift_events(pads, 7), [(0, "ui_in_3", 1), (22007, "ui_in_3", 0), (23007, "ui_in_3", 1)])
    check("shift_events: a negative shift moves the events earlier",
          phase.shift_events(pads, -19), [(0, "ui_in_3", 1), (21981, "ui_in_3", 0), (22981, "ui_in_3", 1)])
    check("shift_events: shift 0 is the identity", phase.shift_events(pads, 0), pads)
    check("shift_events: an event moved to t <= 0 is refused",
          raises(lambda: phase.shift_events([(5, "ui_in_0", 1)], -5)), True)
    check("shift_events: the input list is not modified", pads,
          [(0, "ui_in_3", 1), (22000, "ui_in_3", 0), (23000, "ui_in_3", 1)])


def t_predicted_shift():
    P = 20
    cases = [((0, 0), 0), ((0, 1), -1), ((0, 19), -1), ((0, -1), 0), ((0, -19), 0),
             ((10, 10), 0), ((10, 11), -1), ((10, -9), 0), ((10, -10), 1), ((19, -1), 1), ((19, 19), 0),
             ((1, 1), 0), ((1, 2), -1)]
    check("predicted_shift at P = 20 (o, phi) -> floor((o - phi) / P)",
          [phase.predicted_shift(o, f, P) for (o, f), _ in cases], [w for _, w in cases])
    check("predicted_shift at P = 25: (0, 1) -> -1, (24, -1) -> +1, (12, -12) -> 0, (12, -13) -> +1",
          [phase.predicted_shift(0, 1, 25), phase.predicted_shift(24, -1, 25), phase.predicted_shift(12, -12, 25),
           phase.predicted_shift(12, -13, 25)], [-1, 1, 0, 1])
    check("predicted_shift refuses o outside [0, P)", raises(lambda: phase.predicted_shift(20, 0, 20)), True)
    check("predicted_shift refuses |phi| >= P", raises(lambda: phase.predicted_shift(0, 20, 20)), True)


def t_v_changes():
    # V of ui_in_3 (bit 3): reset artefact V(0) = V(1) = 0, level 1 from cycle 2, edges at 7 (fall) and 9 (rise)
    vs = [0, 0, 8, 8, 8, 8, 8, 0, 0, 8, 8]
    check("v_changes: the change at cycle 2 (the level before the run) is not an edge",
          phase.v_changes(vs, 3), [(7, 0), (9, 1)])
    check("v_changes: other bits are ignored", phase.v_changes([0, 0, 1, 1, 9, 9, 1], 3), [(4, 1), (6, 0)])
    check("v_changes: first = 2 includes the cycle-2 change", phase.v_changes(vs, 3, first=2), [(2, 1), (7, 0), (9, 1)])


def _rows(vs, qs):
    return list(zip(vs, qs))


def t_compare():
    vs_chip = [0, 0, 8, 8, 8, 0, 0, 0, 8, 8]
    vs_la = [0, 0, 8, 8, 0, 0, 0, 8, 8, 8]            # both edges one cycle earlier
    q_chip = [0, 0, 0, 0, 0, 1 << 23, 1 << 23, 0, 0, 0]   # PC0 bit 0
    q_la = [0, 0, 0, 0, 1 << 23, 1 << 23, 0, 0, 1 << 22, 0]   # PC moved one cycle earlier; uio_oe[7] in cycle 8
    r = phase.compare(_rows(vs_chip, q_chip), _rows(vs_la, q_la), 3)
    check("compare: per-edge shifts (LA cycle - chip cycle)", r.get("shifts"), [-1, -1])
    check("compare: edges", r.get("edges"), 2)
    check("compare: cycles whose V differs", r.get("v_cycles"), 2)
    check("compare: cycles whose Q differs (4, 6, 8)", r.get("q_cycles"), 3)
    check("compare: cycles whose pad outputs Q[22:0] differ (uio_oe[7] = bit 22 counts, PCs do not)",
          r.get("pad_cycles"), 1)
    check("compare: first cycle whose Q differs", r.get("first_q"), 4)
    same = phase.compare(_rows(vs_chip, q_chip), _rows(vs_chip, q_chip), 3)
    check("compare: identical runs give zeros and shifts [0, 0]",
          (same.get("shifts"), same.get("v_cycles"), same.get("q_cycles"), same.get("pad_cycles"), same.get("first_q")),
          ([0, 0], 0, 0, 0, None))
    d0 = phase.compare(_rows([1, 0, 0], [0, 0, 0]), _rows([0, 0, 0], [5, 0, 0]), 3)
    check("compare: a difference in cycle 0 counts", (d0.get("v_cycles"), d0.get("q_cycles"), d0.get("first_q")),
          (1, 1, 0))
    bad = phase.compare(_rows([0, 0, 8, 0], [0] * 4), _rows([0, 0, 8, 8], [0] * 4), 3)
    check("compare: different edge sequences give shifts None", bad.get("shifts"), None)
    check("compare: runs of different length are refused",
          raises(lambda: phase.compare(_rows([0], [0]), _rows([0, 0], [0, 0]), 3)), True)


TRACE = """# ditto trace 1: C V M OP Q per cycle (tools/ditto/trace.ml)
# script x
# driver: tools/ditto/drive.ml, OP gap 72, shift 142 cycles, 4 cycles
period 25
cycles 4
0 0000 0000 - 000000000000
1 0020 0000 2.301.0001 000000800000
2 1028 0008 - 0000008000FF
3 0008 0008 - 7FFFFFFFFFFF
"""


def t_read_trace(work):
    p = pathlib.Path(work) / "t.trace"
    p.write_text(TRACE)
    t = phase.read_trace(p)
    check("read_trace: period", t.get("period"), 25)
    check("read_trace: rows (V, Q) - V, not M", t.get("rows"),
          [(0, 0), (0x20, 0x800000), (0x1028, 0x8000FF), (0x8, 0x7FFFFFFFFFFF)])
    check("read_trace: the driver's OP-respacing shift", t.get("shift"), 142)
    check("trace_shift: from the meta lines",
          phase.trace_shift(["script x", "driver: tools/ditto/drive.ml, OP gap 72, shift 7 cycles, 9 cycles"]), 7)
    check("trace_shift: no driver line -> None", phase.trace_shift(["script x"]), None)


REPLAY_BAD = """replay: tape at word 0: 120 words, design ID 0x16EFA322, closed, e = 4529; records: ...
replay: tape closed (RECCLOSE): replay covers cycles [origin, 4529)
replay: cycles replayed: 4529
replay: checkpoints in the tape: 2; compared and matching: 2
replay: per-cycle compare with the reference trace: 4529 cycles, 37 mismatches
replay: first differing cycle 2603, PC0[0]: reference Q 0x000000800000, replay Q 0x000001000000
replay: RESULT MISMATCH
"""
REPLAY_OK = """replay: tape at word 0: 120 words, design ID 0x16EFA322, closed, e = 4529; records: ...
replay: checkpoints in the tape: 2; compared and matching: 2
replay: per-cycle compare with the reference trace: 4529 cycles, 0 mismatches
replay: RESULT 0 mismatches (2 checkpoints, 4529 cycles compared)
"""


def t_parse_replay():
    b = phase.parse_replay(REPLAY_BAD)
    check("parse_replay: mismatch report", (b.get("cycles"), b.get("mismatches"), b.get("clean"), b.get("checkpoints")),
          (4529, 37, False, (2, 2)))
    g = phase.parse_replay(REPLAY_OK)
    check("parse_replay: clean report", (g.get("cycles"), g.get("mismatches"), g.get("clean"), g.get("checkpoints")),
          (4529, 0, True, (2, 2)))
    n = phase.parse_replay("replay: REFUSED: design ID 0x1 is not in the registry\n")
    check("parse_replay: no per-cycle line -> None, not clean", (n.get("cycles"), n.get("mismatches"), n.get("clean")),
          (None, None, False))


def t_stimuli():
    for clk, first in ((20, 22000), (25, 27000)):
        pads, info = phase.uart_stimulus(clk)
        edges = pads[1:]
        check(f"uart_stimulus {clk} ns: the line idles high from time 0", pads[:1], [(0, "ui_in_3", 1)])
        check(f"uart_stimulus {clk} ns: 22 edges (0x55, 0xAA, 0x0F back to back, 8N1)", len(edges), 22)
        check(f"uart_stimulus {clk} ns: every edge exactly on a clock edge", all(t % clk == 0 for t, _, _ in edges), True)
        check(f"uart_stimulus {clk} ns: first edge (start bit) after 1000 cycles and 2 idle bits",
              edges[:2], [(first, "ui_in_3", 0), (first + 1000, "ui_in_3", 1)])
        check(f"uart_stimulus {clk} ns: levels alternate", [lv for _, _, lv in edges], [0, 1] * 11)
        check(f"uart_stimulus {clk} ns: info", (info.get("bit_ns"), info.get("edges"), info.get("expected_words")),
              (1000, 22, [0x00AA, 0x0154, 0x001E]))
        check(f"uart_stimulus {clk} ns: last edge = the 0x0F frame's stop bit", info.get("last_ns"), first + 29000)
        tp, ti = phase.turnaround_stimulus(clk)
        check(f"turnaround_stimulus {clk} ns: one rising edge on ui_in_0 at edge 300", (tp, ti.get("edges")),
              ([(300 * clk, "ui_in_0", 1)], 1))


def t_turnaround_family(work):
    fam = phase.family("turnaround", 25, work)
    lines = [l.split("#")[0].split() for l in fam.get("lines", [])]
    lines = [l for l in lines if l]
    check("family turnaround 25: period line", ["period", "25"] in lines, True)
    check("family turnaround 25: the fixture's OPs (OSEL, LISTEN_EN, START)",
          [l[1:] for l in lines if l[0] == "op"],
          [["259", "wcfg", "3", "0x03", "0x0001"], ["260", "wcfg", "3", "0x05", "0"], ["261", "start", "0"]])
    check("family turnaround 25: run 320", ["run", "320"] in lines, True)
    check("family turnaround 25: loads wait_setx.hex at 256 on core 0",
          [(l[1], l[2], pathlib.Path(l[3]).name) for l in lines if l[0] == "load"], [("256", "0", "wait_setx.hex")])
    check("family turnaround 25: bit, edges", (fam.get("bit"), fam.get("n_edges")), (0, 1))


def t_cell_problems():
    good = {"o": 0, "phi": 1, "period": 20, "n_edges": 2, "shifts": [-1, -1], "v_cycles": 2, "shift_equal": True}
    check("cell_problems: a cell as predicted has none", phase.cell_problems(good), [])
    check("cell_problems: a shift other than predicted",
          len(phase.cell_problems(dict(good, shifts=[-1, 0], v_cycles=1))) > 0, True)
    check("cell_problems: V cycles other than the moved edges", len(phase.cell_problems(dict(good, v_cycles=3))) > 0, True)
    check("cell_problems: missing edges", len(phase.cell_problems(dict(good, shifts=None))) > 0, True)
    check("cell_problems: wrong edge count", len(phase.cell_problems(dict(good, n_edges=3))) > 0, True)
    check("cell_problems: unequal OP-respacing shifts", len(phase.cell_problems(dict(good, shift_equal=False))) > 0, True)
    zero = {"o": 5, "phi": 5, "period": 20, "n_edges": 1, "shifts": [0], "v_cycles": 0, "shift_equal": True}
    check("cell_problems: the diagonal o = phi is no move", phase.cell_problems(zero), [])


def t_jumps():
    check("jumps: the phis at which the value differs from the previous row",
          phase.jumps([(-2, 0), (-1, 0), (0, 0), (1, 22), (2, 22)]), [1])
    check("jumps: two jumps", phase.jumps([(-11, 3), (-10, 3), (-9, 0), (10, 0), (11, 3)]), [-9, 11])
    check("jumps: none", phase.jumps([(0, 4), (1, 4)]), [])


# ------------------------------------------------------------------------------------------------ image tests

def t_image(work):
    work = pathlib.Path(work)
    did = phase.design_id()
    check("image: design ID is 0x + 8 hex digits", (isinstance(did, str) and did.startswith("0x") and len(did) == 10), True)
    reg = work / "registry.txt"
    reg.write_text(f"{did} 0x001 model/src stand-in (test)\n")

    # turnaround at 50 MHz: the edge exactly on edge 300; LA phases -1, 0, +1
    fam = phase.family("turnaround", 20, work / "fam_t20")
    sw = phase.sweep(fam, work / "t20", did, reg, os_=[0], phis=[-1, 0, 1], slices=[0])
    cells = {(c["o"], c["phi"]): c for c in sw.get("cells", [])}
    c1 = cells.get((0, 1), {})
    check("image turnaround 50 MHz o=0 phi=+1: the edge is resolved one cycle earlier", c1.get("shifts"), [-1])
    check("image turnaround 50 MHz o=0 phi=+1: V differs in 1 cycle, the pad outputs in 1 cycle",
          (c1.get("v_cycles"), c1.get("pad_cycles")), (1, 1))
    check("image turnaround 50 MHz o=0 phi=+1: Q differs (pad and PC) in at least 1 cycle", (c1.get("q_cycles") or 0) >= 1,
          True)
    check("image turnaround 50 MHz o=0 phi=+1: ditto replay's per-cycle count equals the trace compare",
          c1.get("ditto_mismatches"), c1.get("q_cycles"))
    for f in (0, -1):
        c = cells.get((0, f), {})
        check(f"image turnaround 50 MHz o=0 phi={f}: no move, no mismatch",
              (c.get("shifts"), c.get("v_cycles"), c.get("q_cycles"), c.get("ditto_mismatches")), ([0], 0, 0, 0))
    ch = sw.get("chip_replays", {}).get(0, {})
    check("image turnaround 50 MHz o=0: Ditto replay of the chip's own record is clean, M/OP round trip equal",
          (ch.get("clean"), ch.get("mismatches"), ch.get("check_ok")), (True, 0, True))
    check("image turnaround 50 MHz: no cell problems", sw.get("problems"), [])

    # turnaround at 40 MHz: o = 24, phi = -1 -> one cycle later
    fam25 = phase.family("turnaround", 25, work / "fam_t25")
    sw25 = phase.sweep(fam25, work / "t25", did, reg, os_=[24], phis=[-1, 0], slices=[])
    c25 = {(c["o"], c["phi"]): c for c in sw25.get("cells", [])}
    check("image turnaround 40 MHz o=24 phi=-1: one cycle later, 1 V cycle",
          (c25.get((24, -1), {}).get("shifts"), c25.get((24, -1), {}).get("v_cycles")), ([1], 1))
    check("image turnaround 40 MHz o=24 phi=0: no move", c25.get((24, 0), {}).get("shifts"), [0])

    # UART receive at 50 MHz: the 22 edges exactly on clock edges; LA phase +1 moves all of them
    famu = phase.family("uart_rx", 20, work / "fam_u20")
    swu = phase.sweep(famu, work / "u20", did, reg, os_=[0], phis=[0, 1], slices=[0])
    cu = {(c["o"], c["phi"]): c for c in swu.get("cells", [])}
    u1 = cu.get((0, 1), {})
    check("image uart_rx 50 MHz o=0 phi=+1: all 22 edges one cycle earlier", u1.get("shifts"), [-1] * 22)
    check("image uart_rx 50 MHz o=0 phi=+1: V differs in 22 cycles, pads in 0", (u1.get("v_cycles"), u1.get("pad_cycles")),
          (22, 0))
    check("image uart_rx 50 MHz o=0 phi=+1: Q (PC0) differs in some cycles, ditto replay agrees",
          ((u1.get("q_cycles") or 0) > 0, u1.get("ditto_mismatches") == u1.get("q_cycles")), (True, True))
    check("image uart_rx 50 MHz o=0 phi=+1: the received words are equal (and as sent)",
          (u1.get("words_equal"), swu.get("words", {}).get(0)), (True, [0x00AA, 0x0154, 0x001E]))
    u0 = cu.get((0, 0), {})
    check("image uart_rx 50 MHz o=0 phi=0: no move, no mismatch",
          (u0.get("shifts"), u0.get("v_cycles"), u0.get("q_cycles")), ([0] * 22, 0, 0))
    check("image uart_rx 50 MHz: no cell problems", swu.get("problems"), [])


def main(argv):
    work = None
    if "--image" in argv:
        work = argv[argv.index("--image") + 1]
    import tempfile
    tmp = tempfile.mkdtemp(prefix="wp8c_test_")
    guarded("shift_events", t_shift_events)
    guarded("predicted_shift", t_predicted_shift)
    guarded("v_changes", t_v_changes)
    guarded("compare", t_compare)
    guarded("read_trace", lambda: t_read_trace(tmp))
    guarded("parse_replay", t_parse_replay)
    guarded("stimuli", t_stimuli)
    guarded("turnaround family", lambda: t_turnaround_family(tmp))
    guarded("cell_problems", t_cell_problems)
    guarded("jumps", t_jumps)
    if work:
        pathlib.Path(work).mkdir(parents=True, exist_ok=True)
        guarded("image", lambda: t_image(work))
    total = RESULTS["pass"] + RESULTS["fail"] + RESULTS["exc"]
    print(f"SUMMARY {RESULTS['pass']} of {total} PASS; FAIL by assertion {RESULTS['fail']}, "
          f"by exception {RESULTS['exc']} (impl {phase.__file__})")
    return 0 if RESULTS["fail"] == 0 and RESULTS["exc"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
