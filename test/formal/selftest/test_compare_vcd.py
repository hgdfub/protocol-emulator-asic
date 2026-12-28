#!/usr/bin/env python3
"""Offline self-test of load_compare/compare_vcd.py (W7-M1b; test/formal/README.md section 2.3). No simulator.

Synthetic VCD pairs (scope tb.chip / tb.drv for the simulation, ftop.chip / ftop.drv for the trace) with 210 register
signals r0..r209, one wire w and the script counter drv.t / drv.on; a stand-in chip file declares r0..r209 as reg.
Every generated waveform marks its steps by a top-level 1-bit clk rising at each step (since W7-M1e, 2026-12-10: main
ruling W7-75 (2) accepts only step-marked waveforms; before, vcd() and vcd_w() wrote none; adding the marks changes no
result of the cases of W7-M1b..W7-M1d on the judge of 536a4305, CMPVCD SUMMARY ok=58 bad=0).
Cases (each must give the stated result):
  same         trace = simulation                                   full OK,   --state OK
  reg_off      register r0 one ahead in the trace                   full FAIL, --state FAIL
  wire_off     only wire w differs                                  full FAIL, --state OK (state = regs, ports, sub-instance signals)
  shift1       trace = simulation, --shift 1                        FAIL (a start one cycle off must not pass)
  counter      every register counts with t; trace one cycle later, --shift 1   OK (the shift is applied)
  flat         the trace written with dotted names in one scope (yosys sim -vcd style): OK; with r7 off: FAIL
  trace_x      a bit x in the trace: FAIL by default, OK with --skip-trace-x (used only for the start-sim report, where
               the "trace" is the yosys start simulation and its x bits are free in the start); a real difference
               still FAILs with --skip-trace-x
Gate state rule (W7-M1c, --state-list; README section 2.5), list = r0..r209 as state_signals.py writes it (r9 as the
slice [3:0]), bound --x-bound 5 (% of the state bits of a step that are x in the simulation):
  g_same       trace = simulation                                  OK
  g_reg_off    register r0 one ahead                               FAIL
  g_wire_off   only wire w differs (not a state signal)            OK
  g_drop       --plant-drop r5 (one register left out of the comparison)   FAIL (completeness: listed > compared)
  g_missing    the list names r999, absent from both waveforms    FAIL (completeness)
  g_bound      12 of 210 registers x in the simulation (96 of 1680 bits = 5.7%) FAIL; 8 registers (3.8%) OK
  g_free       r3 differs at the start step only: FAIL; with --free F where r3 is x at the start step in F: OK; r3 also
               differs at the next step: FAIL; --free F with r3 defined in F: FAIL
  g_flip       --flip r2:0 (bit 0 of r2 inverted in the trace at the start step) on an identical trace: FAIL;
               --flip of a name not in the compared set: exit 2 (an ineffective control must not count as FAIL)
  g_last       40 registers x in the simulation at every step but the last: --bound-steps all FAIL, last OK
  g_slice      r9 listed as [3:0]: a difference in bit 5 of r9 OK, in bit 1 FAIL
Proof-model bits (--model-free M, model_state.py's list) and SRAM words (kind sram-word, name <inst>.mem[<i>]; the
simulation names them <inst>.i_SRAM_1P_behavioral_bm_bist.memory[<i>], the yosys start simulation
<inst>.s.m1_sram_standin_mem[<i>], the SBY trace <inst>.s.m1_sram_standin_mem<hex i>):
  m_absent     the list names r_gone, absent from both waveforms: FAIL; with r_gone in M: OK (not in the proof model)
  m_undriven   r4 differs at every step: with r4[7:0] in M OK; with only r4[3:0] in M and bit 6 differing FAIL
  m_partial    r_gone in M only as [3:0] (bits 7:4 neither compared nor in M): FAIL
  w_same       words 0 and 1 in the simulation, only word 0 in the trace (the trace holds the words SBY accessed): OK
  w_off        trace word 0 differs: FAIL;  --flip p.mem[0]:0 on the same trace: FAIL
  w_nosim      a listed word absent from the simulation: FAIL
  w_xonly      start-simulation style (--words-absent xonly, word 1 absent there): word 1 x in the simulation OK,
               word 1 defined in the simulation FAIL
  w_tracex     word 0 x in the trace at every step, defined in the simulation (the SBY trace writer rebuilds a word
               from the memory ports and writes x where no port showed it; found in run w7m1c-final2): OK, the bits
               counted as bits_word_trace_x=48; --flip p.mem[0]:0 there: exit 2 (an x bit cannot be flipped, the
               control would be ineffective)
  g_tracex     a register bit x in the trace at one step under the state rule: FAIL (only SRAM words may be x there)
Main ruling W7-65 (W7-M1d; role 丁's blind cases of docs/plans/w7-e6, README section 2.5), state rule as above:
  r_start      (C39, M03) drv.on = 0 at the trace's first step, r0 differs there only: FAIL; the same with no
               difference: FAIL (the start step must be an aligned, compared step)
  r_short      (C42) the load ends at t = 9, the trace is driven at t = 8..10 and identical where both exist: FAIL (a
               driven trace step with no load step at that time)
  r_repeat     (C36, C36b) a trace with a clock (E6's format: top-level clk rising at each step) whose drv.t goes
               8, 9, 9, the third step identical to the second (C36) or holding the state of t = 10 (C36b): exit 2;
               an SBY-style trace (top-level smt_step, closing time stamp without state) with drv.t 8, 9, 9: exit 2,
               and with 8, 9, 10: OK (the closing time stamp is not a step); a load whose drv.t takes 9 twice: exit 2
  r_cover      (M14) the start-simulation form: --cover-to 8 on a "trace" of cycles 0..8: OK; --cover-to 10 on it:
               FAIL (it must cover every script cycle 0..start)
  r_absent     (M20) --model-free lists r5 as absent from the proof model while the trace carries r5: exit 2 (the
               rerun netlist must account for every state signal of the solver's trace); with --not-solver-trace
               (the start simulation, which is not the solver's trace): OK
Main ruling W7-75 (W7-M1e; role 丁's round-2 cases R2 of docs/plans/w7-e6, README section 2.5), state rule as above
(1676 listed bits per step; the 5 % bound is 83.8 bits):
  n02          (1) --free F with every listed bit x in F at the start step: FAIL, with and without a difference there
               (free start bits count against the bound); 6 registers free: OK; 6 free + 6 others x in the load: FAIL
  n36          (1) undriven bits of the proof model count against the bound: 12 registers undriven FAIL, 8 OK; 6 x in
               the load + 6 others undriven FAIL; the same 6 x in the load and undriven: OK (each bit counted once);
               absent bits (no wire in the proof model) are not counted: 12 absent entries OK
  n_ss         (1) the start-simulation form (--bound-steps last, --skip-trace-x): 12 registers x in the start
               simulation at the start cycle FAIL, 8 OK
  n12          (2) a waveform without step marks (no top-level 1-bit clk, no smt_step) is an error: the trace (with
               a repeated drv.t, and without), the load, the --free waveform: exit 2
  a10          (4) a value mismatch, or an undriven start step, together with an entry absent from the proof model but
               in the trace: FAIL (FAIL wins over that error); a repeated drv.t stays exit 2 (the steps are undefined,
               no comparison is made)
Run from the repository root: python3 test/formal/selftest/test_compare_vcd.py (locally through tools/hostguard with -I).
Prints "CMPVCD OK|BAD <case>" and "CMPVCD SUMMARY ok=N bad=M"; exit 0 iff M = 0.
"""
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
CMP = os.path.join(os.path.dirname(HERE), "load_compare", "compare_vcd.py")
NREG = 210


def ident(i):
    return "s" + str(i)


def vcd(path, top, steps, reg_val, wire_val, t0=0, flat=False):
    """steps: list of t values; reg_val(t, i), wire_val(t) -> int. flat: yosys-sim style, hierarchical names with dots
    in the top scope (drv.t, chip.r0) instead of sub-scopes."""
    if flat:
        out = ["$timescale 1ns $end", f"$scope module {top} $end", "$var wire 1 ck clk $end",
               "$var reg 16 dt drv.t [15:0] $end", "$var wire 1 don drv.on $end"]
        out += [f"$var reg 8 {ident(i)} chip.r{i} [7:0] $end" for i in range(NREG)]
        out += ["$var wire 8 ww chip.w [7:0] $end", "$upscope $end", "$enddefinitions $end"]
    else:
        out = ["$timescale 1ns $end", f"$scope module {top} $end", "$var wire 1 ck clk $end", "$scope module drv $end",
               "$var reg 16 dt t [15:0] $end", "$var wire 1 don on $end", "$upscope $end", "$scope module chip $end"]
        out += [f"$var reg 8 {ident(i)} \\r{i} [7:0] $end" for i in range(NREG)]
        out += ["$var wire 8 ww w [7:0] $end", "$upscope $end", "$upscope $end", "$enddefinitions $end"]
    for k, t in enumerate(steps):
        out.append(f"#{10 * k + t0}")
        out.append("1ck")
        out.append(f"b{t:b} dt")
        out.append("1don")
        out += [("bx" if reg_val(t, i) is None else f"b{reg_val(t, i):b}") + f" {ident(i)}" for i in range(NREG)]
        out.append(f"b{wire_val(t):b} ww")
        out += [f"#{10 * k + t0 + 5}", "0ck"]
    open(path, "w").write("\n".join(out) + "\n")


def vcd_w(path, top, steps, words, word_style, regs=lambda t, i: (t + i) % 200, flat=False):
    """r0..r209 plus SRAM words: words = {index: fn(t) -> int or None}; word_style: sim | trace | startsim"""
    if flat:
        hdr = [f"$scope module {top} $end", "$var wire 1 ck clk $end", "$var reg 16 dt drv.t [15:0] $end",
               "$var wire 1 don drv.on $end"]
        hdr += [f"$var reg 8 {ident(i)} chip.r{i} [7:0] $end" for i in range(NREG)]
        hdr += [f"$var reg 16 m{k} chip.p.s.m1_sram_standin_mem[{k}] [15:0] $end" for k in words]
        hdr += ["$upscope $end"]
    else:
        hdr = [f"$scope module {top} $end", "$var wire 1 ck clk $end", "$scope module drv $end",
               "$var reg 16 dt t [15:0] $end", "$var wire 1 don on $end", "$upscope $end", "$scope module chip $end"]
        hdr += [f"$var reg 8 {ident(i)} \\r{i} [7:0] $end" for i in range(NREG)]
        if word_style == "sim":
            hdr += ["$scope module p $end", "$scope module i_SRAM_1P_behavioral_bm_bist $end"]
            hdr += [f"$var reg 16 m{k} \\memory[{k}] [15:0] $end" for k in words]
            hdr += ["$upscope $end", "$upscope $end"]
        else:
            hdr += ["$scope module p $end", "$scope module s $end"]
            hdr += [f"$var wire 16 m{k} m1_sram_standin_mem<{k:02x}> $end" for k in words]
            hdr += ["$upscope $end", "$upscope $end"]
        hdr += ["$upscope $end", "$upscope $end"]
    out = ["$timescale 1ns $end"] + hdr + ["$enddefinitions $end"]
    for k, t in enumerate(steps):
        out += [f"#{10 * k}", "1ck", f"b{t:b} dt", "1don"]
        out += [f"b{regs(t, i):b} {ident(i)}" for i in range(NREG)]
        out += [("bx" if fn(t) is None else f"b{fn(t):b}") + f" m{w}" for w, fn in words.items()]
        out += [f"#{10 * k + 5}", "0ck"]
    open(path, "w").write("\n".join(out) + "\n")


def vcd_steps(path, top, steps, style):
    """steps: list of (t, on, reg_val(i) -> int); style: clk (top-level clk rising at each step, E6's writer) or smt
    (yosys-smtbmc: top-level smt_step and smt_clock, clk high at each step, low at half steps, and a closing time
    stamp with smt_step = N and no state)"""
    out = ["$timescale 1ns $end"]
    if style == "smt":
        out += ["$var integer 32 st smt_step $end", "$var event 1 ev smt_clock $end"]
    out += [f"$scope module {top} $end", "$var wire 1 ck clk $end", "$scope module drv $end",
            "$var reg 16 dt t [15:0] $end", "$var wire 1 don on $end", "$upscope $end", "$scope module chip $end"]
    out += [f"$var reg 8 {ident(i)} \\r{i} [7:0] $end" for i in range(NREG)]
    out += ["$upscope $end", "$upscope $end", "$enddefinitions $end"]
    prev = {}
    for k, (t, on, fn) in enumerate(steps):
        out.append(f"#{10 * k}")
        if style == "smt":
            out += ["1ev", f"b{k:b} st"]
        out.append("1ck")
        vals = [(f"b{t:b}", "dt"), (str(on), "don")] + [(f"b{fn(i):b}", ident(i)) for i in range(NREG)]
        for v, idc in vals:
            if prev.get(idc) != v:
                out.append(f"{v} {idc}" if v.startswith("b") else f"{v}{idc}")
                prev[idc] = v
        out += [f"#{10 * k + 5}", "0ck"]
    out.append(f"#{10 * len(steps)}")
    if style == "smt":
        out += ["1ev", f"b{len(steps):b} st", "1ck"]
    open(path, "w").write("\n".join(out) + "\n")


def run_out(args):
    return subprocess.run([sys.executable, CMP] + args, capture_output=True, text=True).stdout


def run(args):
    r = subprocess.run([sys.executable, CMP] + args, capture_output=True, text=True)
    last = [ln for ln in r.stdout.splitlines() if ln.startswith("LOADCMP OK") or ln.startswith("LOADCMP FAIL")]
    return r.returncode, (last[-1].split()[1] if last else f"rc={r.returncode} {r.stderr.strip()[-120:]}")


def main():
    ok = bad = 0
    d = tempfile.mkdtemp(prefix="cmpvcd-")
    chip = os.path.join(d, "chip.v")
    open(chip, "w").write("module protoemu_chip (clk);\n    input clk;\n" +
                          "".join(f"    reg [7:0] r{i};\n" for i in range(NREG)) + "    wire [7:0] w;\nendmodule\n")
    sim = os.path.join(d, "sim.vcd")
    vcd(sim, "tb", list(range(0, 12)), lambda t, i: (t + i) % 200, lambda t: 5)
    cases = []
    tr = os.path.join(d, "same.vcd")
    vcd(tr, "ftop", [8, 9, 10], lambda t, i: (t + i) % 200, lambda t: 5)
    cases += [("same full", [tr], "OK"), ("same --state", [tr, "--state", chip], "OK")]
    tr = os.path.join(d, "reg_off.vcd")
    vcd(tr, "ftop", [8, 9, 10], lambda t, i: (t + i + (1 if i == 0 else 0)) % 200, lambda t: 5)
    cases += [("reg_off full", [tr], "FAIL"), ("reg_off --state", [tr, "--state", chip], "FAIL")]
    tr = os.path.join(d, "wire_off.vcd")
    vcd(tr, "ftop", [8, 9, 10], lambda t, i: (t + i) % 200, lambda t: 6)
    cases += [("wire_off full", [tr], "FAIL"), ("wire_off --state", [tr, "--state", chip], "OK")]
    tr = os.path.join(d, "same.vcd")
    cases += [("shift1 (identical trace, --shift 1)", [tr, "--shift", "1"], "FAIL")]
    tr = os.path.join(d, "late.vcd")
    vcd(tr, "ftop", [8, 9, 10], lambda t, i: (t + 1 + i) % 200, lambda t: 5)
    cases += [("counter one later, --shift 1", [tr, "--shift", "1"], "OK"), ("counter one later, no shift", [tr], "FAIL")]
    tr = os.path.join(d, "flat.vcd")
    vcd(tr, "ftop", list(range(0, 12)), lambda t, i: (t + i) % 200, lambda t: 5, flat=True)
    cases += [("flat names (yosys sim VCD), same values", [tr], "OK")]
    tr = os.path.join(d, "flat_off.vcd")
    vcd(tr, "ftop", list(range(0, 12)), lambda t, i: (t + i + (1 if i == 7 else 0)) % 200, lambda t: 5, flat=True)
    cases += [("flat names, register r7 one ahead", [tr, "--state", chip], "FAIL")]
    tr = os.path.join(d, "trace_x.vcd")
    vcd(tr, "ftop", [8, 9, 10], lambda t, i: (t + i) % 200, lambda t: 5)
    txt = open(tr).read().replace("b1010 s0\n", "bx s0\n")  # r0 = 10 at t=10 (i=0): x in the trace
    open(tr, "w").write(txt)
    cases += [("trace bit x, full rule", [tr], "FAIL"), ("trace bit x, --skip-trace-x", [tr, "--skip-trace-x"], "OK"),
              ("trace bit x and r1 off, --skip-trace-x", [os.path.join(d, "reg_off.vcd"), "--skip-trace-x"], "FAIL")]
    # gate state rule (W7-M1c)
    sl = os.path.join(d, "state_list.txt")
    open(sl, "w").write("# synthetic state list\n" + "".join(
        f"reg\tr{i}\t{3 if i == 9 else 7}\t0\n" for i in range(NREG)))
    sl_miss = os.path.join(d, "state_list_missing.txt")
    open(sl_miss, "w").write(open(sl).read() + "reg\tr999\t7\t0\n")
    g = ["--state-list", sl, "--x-bound", "5"]
    same = os.path.join(d, "same.vcd")
    cases += [("g_same", [same] + g, "OK"), ("g_reg_off", [os.path.join(d, "reg_off.vcd")] + g, "FAIL"),
              ("g_wire_off", [os.path.join(d, "wire_off.vcd")] + g, "OK"),
              ("g_drop (--plant-drop r5)", [same] + g + ["--plant-drop", "r5"], "FAIL"),
              ("g_missing (r999 listed)", [same, "--state-list", sl_miss, "--x-bound", "5"], "FAIL")]
    simx12 = os.path.join(d, "sim_x12.vcd")
    vcd(simx12, "tb", list(range(0, 12)), lambda t, i: None if i < 12 else (t + i) % 200, lambda t: 5)
    simx8 = os.path.join(d, "sim_x8.vcd")
    vcd(simx8, "tb", list(range(0, 12)), lambda t, i: None if i < 8 else (t + i) % 200, lambda t: 5)
    simx40 = os.path.join(d, "sim_x40.vcd")
    vcd(simx40, "tb", list(range(0, 12)), lambda t, i: None if i < 40 and t < 10 else (t + i) % 200, lambda t: 5)
    st0 = os.path.join(d, "start_off.vcd")
    vcd(st0, "ftop", [8, 9, 10], lambda t, i: (t + i + (1 if i == 3 and t == 8 else 0)) % 200, lambda t: 5)
    st01 = os.path.join(d, "start_off2.vcd")
    vcd(st01, "ftop", [8, 9, 10], lambda t, i: (t + i + (1 if i == 3 and t <= 9 else 0)) % 200, lambda t: 5)
    fr = os.path.join(d, "free.vcd")
    vcd(fr, "ftop", list(range(0, 9)), lambda t, i: None if i == 3 and t == 8 else (t + i) % 200, lambda t: 5, flat=True)
    fr_def = os.path.join(d, "free_def.vcd")
    vcd(fr_def, "ftop", list(range(0, 9)), lambda t, i: (t + i) % 200, lambda t: 5, flat=True)
    sl9 = os.path.join(d, "slice5.vcd")
    vcd(sl9, "ftop", [8, 9, 10], lambda t, i: (t + i) % 200 ^ (32 if i == 9 else 0), lambda t: 5)
    sl1 = os.path.join(d, "slice1.vcd")
    vcd(sl1, "ftop", [8, 9, 10], lambda t, i: (t + i) % 200 ^ (2 if i == 9 else 0), lambda t: 5)
    last = os.path.join(d, "last.vcd")
    vcd(last, "ftop", list(range(0, 11)), lambda t, i: (t + i) % 200, lambda t: 5, flat=True)
    gcases = [("g_bound 12 registers x in the simulation", simx12, [same] + g, "FAIL"),
              ("g_bound 8 registers x in the simulation", simx8, [same] + g, "OK"),
              ("g_free r3 off at the start step, no --free", sim, [st0] + g, "FAIL"),
              ("g_free r3 off at the start step, --free with r3 x", sim, [st0] + g + ["--free", fr], "OK"),
              ("g_free r3 off at two steps, --free with r3 x", sim, [st01] + g + ["--free", fr], "FAIL"),
              ("g_free r3 off at the start step, --free with r3 defined", sim, [st0] + g + ["--free", fr_def], "FAIL"),
              ("g_flip r2:0 on an identical trace", sim, [same] + g + ["--flip", "r2:0"], "FAIL"),
              ("g_flip of an unlisted name: exit 2", sim, [same] + g + ["--flip", "w:0"], "rc=2"),
              ("g_last 40 registers x before the last step, --bound-steps all", simx40, [last] + g, "FAIL"),
              ("g_last 40 registers x before the last step, --bound-steps last", simx40,
               [last] + g + ["--bound-steps", "last"], "OK"),
              ("g_slice r9[3:0], bit 5 differs", sim, [sl9] + g, "OK"),
              ("g_slice r9[3:0], bit 1 differs", sim, [sl1] + g, "FAIL")]
    # proof-model bits and SRAM words (W7-M1c)
    slg = os.path.join(d, "state_list_gone.txt")
    open(slg, "w").write(open(sl).read() + "reg\tr_gone\t7\t0\n")
    mf_gone = os.path.join(d, "mf_gone.txt")
    open(mf_gone, "w").write("# model-free\nreg\tr_gone\t7\t0\tabsent\n")
    mf_gone_half = os.path.join(d, "mf_gone_half.txt")
    open(mf_gone_half, "w").write("reg\tr_gone\t3\t0\tabsent\n")
    mf_r4 = os.path.join(d, "mf_r4.txt")
    open(mf_r4, "w").write("reg\tr4\t7\t0\tundriven\n")
    mf_r4lo = os.path.join(d, "mf_r4lo.txt")
    open(mf_r4lo, "w").write("reg\tr4\t3\t0\tundriven\n")
    r4off = os.path.join(d, "r4off.vcd")
    vcd(r4off, "ftop", [8, 9, 10], lambda t, i: (t + i) % 200 ^ (64 if i == 4 else 0), lambda t: 5)
    gl = ["--x-bound", "5"]
    gcases += [("m_absent r_gone listed, no --model-free", sim, [same, "--state-list", slg] + gl, "FAIL"),
               ("m_absent r_gone listed, in --model-free", sim, [same, "--state-list", slg] + gl
                + ["--model-free", mf_gone], "OK"),
               ("m_undriven r4 off, r4[7:0] in --model-free", sim, [r4off] + g + ["--model-free", mf_r4], "OK"),
               ("m_undriven r4 bit 6 off, only r4[3:0] in --model-free", sim, [r4off] + g + ["--model-free", mf_r4lo],
                "FAIL"),
               ("m_partial r_gone[3:0] in --model-free only", sim, [same, "--state-list", slg] + gl
                + ["--model-free", mf_gone_half], "FAIL")]
    slw = os.path.join(d, "state_list_words.txt")
    open(slw, "w").write(open(sl).read() + "sram-word\tp.mem[0]\t15\t0\nsram-word\tp.mem[1]\t15\t0\n")
    gw = ["--state-list", slw, "--x-bound", "5"]
    wsim = os.path.join(d, "wsim.vcd")
    vcd_w(wsim, "tb", list(range(0, 12)), {0: lambda t: 0x1234, 1: lambda t: 0x00ff}, "sim")
    wsim_x1 = os.path.join(d, "wsim_x1.vcd")
    vcd_w(wsim_x1, "tb", list(range(0, 12)), {0: lambda t: 0x1234, 1: lambda t: None}, "sim")
    wsim_no1 = os.path.join(d, "wsim_no1.vcd")
    vcd_w(wsim_no1, "tb", list(range(0, 12)), {0: lambda t: 0x1234}, "sim")
    wtr = os.path.join(d, "wtr.vcd")
    vcd_w(wtr, "ftop", [8, 9, 10], {0: lambda t: 0x1234}, "trace")
    wtr_off = os.path.join(d, "wtr_off.vcd")
    vcd_w(wtr_off, "ftop", [8, 9, 10], {0: lambda t: 0x1235}, "trace")
    wss = os.path.join(d, "wss.vcd")
    vcd_w(wss, "ftop", list(range(0, 9)), {0: lambda t: 0x1234}, "startsim", flat=True)
    wtr_x = os.path.join(d, "wtr_x.vcd")
    vcd_w(wtr_x, "ftop", [8, 9, 10], {0: lambda t: None}, "trace")
    regx = os.path.join(d, "regx.vcd")
    vcd(regx, "ftop", [8, 9, 10], lambda t, i: None if (i == 7 and t == 9) else (t + i) % 200, lambda t: 5)
    gcases += [("w_tracex word 0 x in the trace at every step", wsim, [wtr_x] + gw, "OK"),
               ("w_tracex --flip p.mem[0]:0 on the x word: exit 2", wsim, [wtr_x] + gw + ["--flip", "p.mem[0]:0"],
                "rc=2"),
               ("g_tracex register r7 x in the trace at one step", sim, [regx] + g, "FAIL")]
    o = run_out(["t", wsim, wtr_x] + gw)
    good = " bits_word_trace_x=48 " in o
    ok += good
    bad += not good
    print(f"CMPVCD {'OK ' if good else 'BAD'} w_tracex count bits_word_trace_x=48")
    gcases += [("w_same word 0 in the trace, words 0 and 1 in the simulation", wsim, [wtr] + gw, "OK"),
               ("w_off trace word 0 differs", wsim, [wtr_off] + gw, "FAIL"),
               ("w_off --flip p.mem[0]:0", wsim, [wtr] + gw + ["--flip", "p.mem[0]:0"], "FAIL"),
               ("w_nosim word 1 absent from the simulation", wsim_no1, [wtr] + gw, "FAIL"),
               ("w_xonly word 1 x in the simulation, absent in the start sim", wsim_x1,
                [wss] + gw + ["--words-absent", "xonly", "--skip-trace-x"], "OK"),
               ("w_xonly word 1 defined in the simulation, absent in the start sim", wsim,
                [wss] + gw + ["--words-absent", "xonly", "--skip-trace-x"], "FAIL")]
    # main ruling W7-65 (W7-M1d)
    def reg(t, off=None):
        return lambda i: (t + i + (1 if off is not None and i == off else 0)) % 200
    st_und = os.path.join(d, "r_start_und.vcd")
    vcd_steps(st_und, "ftop", [(8, 0, reg(8, 0)), (9, 1, reg(9)), (10, 1, reg(10))], "clk")
    st_und0 = os.path.join(d, "r_start_und0.vcd")
    vcd_steps(st_und0, "ftop", [(8, 0, reg(8)), (9, 1, reg(9)), (10, 1, reg(10))], "clk")
    sim9 = os.path.join(d, "sim_to9.vcd")
    vcd(sim9, "tb", list(range(0, 10)), lambda t, i: (t + i) % 200, lambda t: 5)
    rep_same = os.path.join(d, "r_rep_same.vcd")
    vcd_steps(rep_same, "ftop", [(8, 1, reg(8)), (9, 1, reg(9)), (9, 1, reg(9))], "clk")
    rep_next = os.path.join(d, "r_rep_next.vcd")
    vcd_steps(rep_next, "ftop", [(8, 1, reg(8)), (9, 1, reg(9)), (9, 1, reg(10))], "clk")
    smt_rep = os.path.join(d, "r_smt_rep.vcd")
    vcd_steps(smt_rep, "ftop", [(8, 1, reg(8)), (9, 1, reg(9)), (9, 1, reg(9))], "smt")
    smt_ok = os.path.join(d, "r_smt_ok.vcd")
    vcd_steps(smt_ok, "ftop", [(8, 1, reg(8)), (9, 1, reg(9)), (10, 1, reg(10))], "smt")
    sim_rep = os.path.join(d, "sim_rep.vcd")
    vcd(sim_rep, "tb", list(range(0, 12)) + [9], lambda t, i: (t + i) % 200, lambda t: 5)
    ss08 = os.path.join(d, "r_ss08.vcd")
    vcd(ss08, "ftop", list(range(0, 9)), lambda t, i: (t + i) % 200, lambda t: 5, flat=True)
    mf_r5 = os.path.join(d, "mf_r5_absent.txt")
    open(mf_r5, "w").write("reg\tr5\t7\t0\tabsent\n")
    gcases += [("r_start drv.on 0 at the first trace step, r0 differs there", sim, [st_und] + g, "FAIL"),
               ("r_start drv.on 0 at the first trace step, no difference", sim, [st_und0] + g, "FAIL"),
               ("r_short the load ends at t = 9, trace driven to t = 10", sim9, [same] + g, "FAIL"),
               ("r_repeat clk trace drv.t 8, 9, 9 identical (C36)", sim, [rep_same] + g, "rc=2"),
               ("r_repeat clk trace drv.t 8, 9, 9 third holds t = 10 (C36b)", sim, [rep_next] + g, "rc=2"),
               ("r_repeat smt trace drv.t 8, 9, 9", sim, [smt_rep] + g, "rc=2"),
               ("r_repeat smt trace drv.t 8, 9, 10 (closing time stamp is not a step)", sim, [smt_ok] + g, "OK"),
               ("r_repeat load drv.t takes 9 twice", sim_rep, [same] + g, "rc=2"),
               ("r_cover start-sim form 0..8, --cover-to 8", sim, [ss08] + g + ["--skip-trace-x", "--cover-to", "8"],
                "OK"),
               ("r_cover start-sim form 0..8, --cover-to 10", sim, [ss08] + g + ["--skip-trace-x", "--cover-to", "10"],
                "FAIL"),
               ("r_absent r5 absent from the proof model but in the trace", sim, [same] + g + ["--model-free", mf_r5],
                "rc=2"),
               ("r_absent the same with --not-solver-trace", sim, [same] + g + ["--model-free", mf_r5,
                                                                                "--not-solver-trace"], "OK")]
    # main ruling W7-75 (W7-M1e; role 丁's round-2 cases of docs/plans/w7-e6, README section 2.5), state rule as above;
    # 1676 listed bits per step, the 5 % bound is 83.8 bits: 12 registers (96 bits, 5.7 %) are over it, 8 (3.8 %) not
    def regs_x(lo, hi, only_t=None):
        return lambda t, i: None if lo <= i < hi and (only_t is None or t == only_t) else (t + i) % 200
    fr_all = os.path.join(d, "n_free_all.vcd")
    vcd(fr_all, "ftop", list(range(0, 9)), regs_x(0, NREG, 8), lambda t: 5, flat=True)
    fr6 = os.path.join(d, "n_free6.vcd")
    vcd(fr6, "ftop", list(range(0, 9)), regs_x(20, 26, 8), lambda t: 5, flat=True)
    simx6 = os.path.join(d, "n_sim_x6.vcd")
    vcd(simx6, "tb", list(range(0, 12)), regs_x(0, 6), lambda t: 5)

    def mfile(name, regs_, why="undriven"):
        f = os.path.join(d, name)
        open(f, "w").write("".join(f"reg\tr{i}\t7\t0\t{why}\n" for i in regs_))
        return f
    mf12, mf8 = mfile("n_mf12.txt", range(30, 42)), mfile("n_mf8.txt", range(30, 38))
    mf6, mf_ov = mfile("n_mf6.txt", range(30, 36)), mfile("n_mf_ov.txt", range(0, 6))
    sl_abs = os.path.join(d, "n_list_absent12.txt")
    open(sl_abs, "w").write(open(sl).read() + "".join(f"reg\tg{k}\t7\t0\n" for k in range(12)))
    mf_abs = os.path.join(d, "n_mf_absent12.txt")
    open(mf_abs, "w").write("".join(f"reg\tg{k}\t7\t0\tabsent\n" for k in range(12)))
    ssx12 = os.path.join(d, "n_ss_x12.vcd")
    vcd(ssx12, "ftop", list(range(0, 9)), regs_x(40, 52, 8), lambda t: 5, flat=True)
    ssx8 = os.path.join(d, "n_ss_x8.vcd")
    vcd(ssx8, "ftop", list(range(0, 9)), regs_x(40, 48, 8), lambda t: 5, flat=True)
    ssargs = ["--bound-steps", "last", "--skip-trace-x", "--not-solver-trace", "--cover-to", "8"]

    def unmarked(src, name):  # the same waveform without its step marks (no top-level clk)
        f = os.path.join(d, name)
        open(f, "w").write("".join(ln for ln in open(src) if ln.strip() not in ("$var wire 1 ck clk $end", "1ck", "0ck")))
        return f
    n12 = unmarked(rep_next, "n12_rep_next_nomark.vcd")
    n12b = os.path.join(d, "n12_ok_steps.vcd")
    vcd_steps(n12b, "ftop", [(8, 1, reg(8)), (9, 1, reg(9)), (10, 1, reg(10))], "clk")
    n12b = unmarked(n12b, "n12_ok_steps_nomark.vcd")
    sim_nm = unmarked(sim, "n12_sim_nomark.vcd")
    fr_nm = unmarked(fr, "n12_free_nomark.vcd")
    gcases += [
        # (1) N02, N36: free start bits and undriven bits count against the bound, as x-load bits do
        ("n02 every listed bit free at the start step, r3 differs there (--free)", sim, [st0] + g + ["--free", fr_all],
         "FAIL"),
        ("n02 every listed bit free at the start step, no difference (--free)", sim, [same] + g + ["--free", fr_all],
         "FAIL"),
        ("n_free 6 registers free at the start step (2.9 %)", sim, [same] + g + ["--free", fr6], "OK"),
        ("n_free 6 x in the load + 6 others free at the start step (5.7 %)", simx6, [same] + g + ["--free", fr6], "FAIL"),
        ("n36 12 registers undriven in the proof model (5.7 %)", sim, [same] + g + ["--model-free", mf12], "FAIL"),
        ("n36 8 registers undriven in the proof model (3.8 %)", sim, [same] + g + ["--model-free", mf8], "OK"),
        ("n36 6 x in the load + 6 others undriven (5.7 %)", simx6, [same] + g + ["--model-free", mf6], "FAIL"),
        ("n36 6 x in the load, the same 6 undriven (counted once, 2.9 %)", simx6, [same] + g + ["--model-free", mf_ov],
         "OK"),
        ("n36 12 listed entries absent from the proof model and both waveforms (absent bits are not counted)", sim,
         [same, "--state-list", sl_abs, "--x-bound", "5", "--model-free", mf_abs], "OK"),
        ("n_ss start-sim form: 12 registers x in the start simulation at the start cycle (bounded step)", sim,
         [ssx12] + g + ssargs, "FAIL"),
        ("n_ss start-sim form: 8 registers x in the start simulation at the start cycle", sim, [ssx8] + g + ssargs, "OK"),
        # (2) N12: only step-marked waveforms (a top-level 1-bit clk or yosys-smtbmc's smt_step)
        ("n12 trace without step marks, drv.t 8, 9, 9, the third holds t = 10", sim, [n12] + g, "rc=2"),
        ("n12 trace without step marks, drv.t 8, 9, 10 identical to the load", sim, [n12b] + g, "rc=2"),
        ("n12 load without step marks", sim_nm, [same] + g, "rc=2"),
        ("n12 --free waveform without step marks", sim, [st0] + g + ["--free", fr_nm], "rc=2"),
        # (4) A10: FAIL wins over an ERROR condition found by the same comparison
        ("a10 r0 one ahead and r5 absent from the proof model but in the trace", sim,
         [os.path.join(d, "reg_off.vcd")] + g + ["--model-free", mf_r5], "FAIL"),
        ("a10 start undriven (drv.on 0 at the first step) and r5 absent but in the trace", sim,
         [st_und0] + g + ["--model-free", mf_r5], "FAIL"),
        ("a10 a repeated drv.t (steps undefined) with r0 off: still ERROR", sim, [rep_next] + g, "rc=2")]
    o = run_out(["t", sim, same] + g + ["--free", fr_all])
    good = "LOADCMP BOUND" in o and "LOADCMP FAIL" in o
    ok += good
    bad += not good
    print(f"CMPVCD {'OK ' if good else 'BAD'} n02 prints LOADCMP BOUND")
    for name, extra, want in cases:
        rc, got = run(["t", sim, extra[0]] + extra[1:])
        good = got == want and rc == (0 if want == "OK" else 1)
        ok += good
        bad += not good
        print(f"CMPVCD {'OK ' if good else 'BAD'} {name}: required {want} got {got} rc={rc}")
    for name, simf, extra, want in gcases:
        rc, got = run(["t", simf, extra[0]] + extra[1:])
        good = (rc == 2) if want == "rc=2" else (got == want and rc == (0 if want == "OK" else 1))
        ok += good
        bad += not good
        print(f"CMPVCD {'OK ' if good else 'BAD'} {name}: required {want} got {got} rc={rc}")
    print(f"CMPVCD SUMMARY ok={ok} bad={bad}")
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
