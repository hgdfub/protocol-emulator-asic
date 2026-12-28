#!/usr/bin/env python3
"""Offline self-test of load_compare/script_diff.py and load_compare/init_words.py (W7-M1d, main ruling W7-65 (7) and
(8b); test/formal/README.md section 2.5). No simulator, no yosys.

script_diff.py LOAD_A LOAD_B N: do the scripted hosts of two Icarus loads (scope tb.drv: rst_n, ui_in, uio_in, aligned
by drv.t) drive different pins in some script cycle 0..N-1 (before the start cycle N)? Exit 0 "SCRIPTDIFF DIFFER",
1 "SCRIPTDIFF SAME", 2 on an error. Cases:
  sd_same      identical pins 0..11, N = 10: SAME (exit 1)
  sd_late      ui_in differs only from cycle 10 on, N = 10: SAME (the start state of cycle 10 does not depend on it)
  sd_early     ui_in differs at cycle 9, N = 10: DIFFER (exit 0), first t=9 named
  sd_rst       rst_n differs at cycle 1: DIFFER
  sd_short     load B ends at cycle 5, N = 10: exit 2 (a cycle before the start is missing)
  sd_nopin     load B has no drv.uio_in: exit 2
init_words.py SOLVER.il TOP PREFIX STATE_LIST START OUT.vcd: the SRAM words of the init the solver loaded ($mem_v2
INIT of the netlist SBY hands the solver) written as a one-step waveform at script cycle START, for the comparison
with the load (the backstop of the SRAM-x rule). Cases:
  iw_ok        one $mem_v2 (MEMID \\chip.p.s.m1_sram_standin_mem, 4 words of 16 bits, INIT words 0x1234, x, 0x00ff,
               0x0000): exit 0, "INITWORDS memories=1 words=4 bits=64 defined=48 x=16"; the waveform against a load
               with the same words (word 1 anything) under the state rule (compare_vcd.py, --skip-trace-x): OK;
               against a load with word 2 = 0x00fe: FAIL; --flip p.mem[0]:0 on the init: FAIL
  iw_short     INIT written short as 64'x (RTLIL left-extension): exit 0, defined=0 x=64
  iw_meminit   a $meminit_v2 cell in the netlist (init not in $mem_v2): exit 1
  iw_prefix    MEMID outside the chip prefix: exit 1
  iw_unlisted  a memory whose words are not in the state list: exit 1
  iw_badlen    INIT of 60 bits for 4 x 16: exit 1
  iw_notop     TOP absent: exit 1
W7-M1e (main ruling W7-75 (2)): iw_mark  the init waveform marks its step by a top-level 1-bit clk (high at #0).
cell_types_check.py LIST DATDIR (main ruling W7-75 (3), E6 case N25): measures the named list of the cell types
model_state.py accepts (load_compare/cell_types.tsv) against the image's yosys, DATDIR = `yosys-config --datdir`: each
listed type must be a module of DATDIR/simlib.v or simcells.v with exactly the listed input and output ports, or (if no
such module) be named ID(<type>) in DATDIR/include/kernel/celltypes.h (header_only, ports not measured). Cases on a
synthetic DATDIR ($not, $dff, $fsm, $assert in simlib.v, $_DFF_P_ in simcells.v, $input_port in celltypes.h):
  ct_ok        five listed types: exit 0, "CELLTYPES listed=5 same=4 diff=0 header_only=1 notfound=0 image_not_listed=1"
               naming $fsm (a type of the image that the list leaves out: model_state.py rejects it)
  ct_diff      $dff listed with an extra input EN: exit 1;  ct_dir  $not with Y listed as an input: exit 1
  ct_init      $initstate declared "output reg Y = 1;" (as the image's simlib.v, run w7m1e-gate): port Y, exit 0
  ct_notfound  a listed $frob: exit 1;  ct_nosimlib  DATDIR without simlib.v: exit 1;  ct_usage  one argument: exit 2
Run from the repository root: python3 test/formal/selftest/test_load_tools.py (locally through tools/hostguard -I).
Prints "LOADTOOLS OK|BAD <case>" and "LOADTOOLS SUMMARY ok=N bad=M"; exit 0 iff M = 0.
"""
import os
import shutil
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
LC = os.path.join(os.path.dirname(HERE), "load_compare")
SD, IW, CMP = (os.path.join(LC, x) for x in ("script_diff.py", "init_words.py", "compare_vcd.py"))
CT = os.path.join(LC, "cell_types_check.py")


def load_vcd(path, n, ui=lambda t: 0x40, rst=lambda t: int(t >= 2), uio=True, words=None):
    """Icarus-style load: tb.drv (t, on, rst_n, ui_in, uio_in), tb.chip r0 and SRAM words of p (words: {i: fn(t)})"""
    out = ["$timescale 1ns $end", "$scope module tb $end", "$var reg 1 ck clk $end", "$scope module drv $end",
           "$var reg 16 dt t [15:0] $end", "$var wire 1 don on $end", "$var wire 1 drs rst_n $end",
           "$var wire 8 dui ui_in [7:0] $end"]
    out += ["$var wire 8 duio uio_in [7:0] $end"] if uio else []
    out += ["$upscope $end", "$scope module chip $end", "$var reg 8 r0 \\r0 [7:0] $end"]
    if words:
        out += ["$scope module p $end", "$scope module i_SRAM_1P_behavioral_bm_bist $end"]
        out += [f"$var reg 16 w{k} \\memory[{k}] [15:0] $end" for k in words]
        out += ["$upscope $end", "$upscope $end"]
    out += ["$upscope $end", "$upscope $end", "$enddefinitions $end", "#0", "0ck"]
    for t in range(n + 1):
        out += [f"#{10 * t + 5}" if t else "#0", "1ck" if t else "", f"b{t:b} dt", "1don", f"{rst(t)}drs",
                f"b{ui(t):b} dui"] + (["b0 duio"] if uio else []) + [f"b{t % 256:b} r0"]
        out += [f"b{fn(t):b} w{k}" for k, fn in (words or {}).items()]
        out += [f"#{10 * t + 10}", "0ck"]
    open(path, "w").write("\n".join(x for x in out if x) + "\n")


NET = """autoidx 9
attribute \\top 1
module \\ftop
  wire input 1 \\clk
  wire width 2 \\chip.p.A_ADDR
  wire width 16 \\chip.p.A_DOUT
  cell $mem_v2 $mem$1
    parameter \\MEMID "\\\\{memid}"
    parameter \\SIZE 4
    parameter \\OFFSET 0
    parameter \\ABITS 2
    parameter \\WIDTH 16
    parameter \\INIT {init}
    parameter \\RD_PORTS 1
    parameter \\WR_PORTS 0
    connect \\RD_ADDR \\chip.p.A_ADDR
    connect \\RD_DATA \\chip.p.A_DOUT
  end
{extra}end
"""
INIT_OK = "64'" + "0000000000000000" + format(0x00ff, "016b") + "x" * 16 + format(0x1234, "016b")
LIST = "".join(f"sram-word\tp.mem[{i}]\t15\t0\n" for i in range(4)) + "reg\tr0\t7\t0\n"
MEMINIT = ("  cell $meminit_v2 $mi$2\n    parameter \\MEMID \"\\\\chip.p.s.m1_sram_standin_mem\"\n    parameter \\ABITS 2\n"
           "    parameter \\WIDTH 16\n    parameter \\WORDS 1\n    parameter \\PRIORITY 0\n    connect \\ADDR 2'00\n"
           "    connect \\DATA 16'0000000000000001\n    connect \\EN 16'1111111111111111\n  end\n")


SIMLIB = """// synthetic simlib.v
module \$not (A, Y);
parameter A_WIDTH = 0;
parameter Y_WIDTH = 0;
input [A_WIDTH-1:0] A;
output [Y_WIDTH-1:0] Y;
assign Y = ~A;
endmodule

module \$dff (CLK, D, Q);
parameter WIDTH = 0;
input CLK;
input [WIDTH-1:0] D;
output reg [WIDTH-1:0] Q;
always @(posedge CLK) Q <= D;
endmodule

module \$fsm (CLK, ARST, CTRL_IN, CTRL_OUT);
input CLK, ARST;
input [1:0] CTRL_IN;
output reg [1:0] CTRL_OUT;
endmodule

module \$assert (A, EN);
input A, EN;
endmodule
"""
SIMCELLS = """// synthetic simcells.v
module \$_DFF_P_ (D, C, Q);
input D, C;
output reg Q;
always @(posedge C) Q <= D;
endmodule
"""


def run(cmd):
    r = subprocess.run([sys.executable] + cmd, capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr


def main():
    ok = bad = 0
    d = tempfile.mkdtemp(prefix="loadtools-")
    res = []
    p = lambda n: os.path.join(d, n)  # noqa: E731
    load_vcd(p("a.vcd"), 11)
    load_vcd(p("late.vcd"), 11, ui=lambda t: 0x40 if t < 10 else 0x60)
    load_vcd(p("early.vcd"), 11, ui=lambda t: 0x40 if t != 9 else 0x60)
    load_vcd(p("rst.vcd"), 11, rst=lambda t: int(t >= 1))
    load_vcd(p("short.vcd"), 5)
    load_vcd(p("nouio.vcd"), 11, uio=False)
    for name, b, want, txt in (("sd_same", "a.vcd", 1, "SCRIPTDIFF SAME"), ("sd_late", "late.vcd", 1, "SCRIPTDIFF SAME"),
                               ("sd_early", "early.vcd", 0, "SCRIPTDIFF DIFFER first t=9"),
                               ("sd_rst", "rst.vcd", 0, "SCRIPTDIFF DIFFER first t=1"),
                               ("sd_short", "short.vcd", 2, None), ("sd_nopin", "nouio.vcd", 2, None)):
        rc, out = run([SD, p("a.vcd"), p(b), "10"])
        res.append((f"{name}: exit {want}" + (f", '{txt}'" if txt else ""), rc == want and (txt is None or txt in out)))
    lst = p("list.txt")
    open(lst, "w").write(LIST)

    def iw(name, init=INIT_OK, memid="chip.p.s.m1_sram_standin_mem", extra="", top="ftop", lst=lst):
        il = p(name + ".il")
        open(il, "w").write(NET.format(memid=memid, init=init, extra=extra))
        return run([IW, il, top, "chip.", lst, "10", p(name + ".vcd")])
    rc, out = iw("iw_ok")
    res.append(("iw_ok: exit 0 and the count line", rc == 0 and "INITWORDS memories=1 words=4 bits=64 defined=48 x=16"
                in out))
    words = {0: lambda t: 0x1234, 1: lambda t: 0x5555, 2: lambda t: 0x00ff, 3: lambda t: 0}
    load_vcd(p("wl.vcd"), 12, words=words)
    load_vcd(p("wl_off.vcd"), 12, words={**words, 2: lambda t: 0x00fe})
    lw = p("words.txt")
    open(lw, "w").write("".join(ln for ln in LIST.splitlines(True) if ln.startswith("sram-word")))
    g = ["--state-list", lw, "--x-bound", "5", "--min-signals", "1", "--skip-trace-x"]
    for name, ld, extra, want in (("iw_ok against a load with the same words", "wl.vcd", [], 0),
                                  ("iw_ok against a load with word 2 = 0x00fe", "wl_off.vcd", [], 1),
                                  ("iw_ok --flip p.mem[0]:0 on the init", "wl.vcd", ["--flip", "p.mem[0]:0"], 1)):
        rc, out = run([CMP, "iw", p(ld), p("iw_ok.vcd")] + g + extra)
        res.append((f"{name}: {'OK' if want == 0 else 'FAIL'}", rc == want and
                    f"LOADCMP {'OK' if want == 0 else 'FAIL'} iw" in out))
    rc, out = iw("iw_short", init="64'x")
    res.append(("iw_short: 64'x, exit 0, defined=0 x=64", rc == 0 and "defined=0 x=64" in out))
    rc, out = iw("iw_meminit", extra=MEMINIT)
    res.append(("iw_meminit: a $meminit_v2 cell: exit 1", rc == 1 and "INITWORDS FAIL" in out))
    rc, out = iw("iw_prefix", memid="other.p.s.m1_sram_standin_mem")
    res.append(("iw_prefix: MEMID outside the chip prefix: exit 1", rc == 1 and "INITWORDS FAIL" in out))
    lst2 = p("list2.txt")
    open(lst2, "w").write("reg\tr0\t7\t0\n")
    rc, out = iw("iw_unlisted", lst=lst2)
    res.append(("iw_unlisted: memory words not in the state list: exit 1", rc == 1 and "INITWORDS FAIL" in out))
    rc, out = iw("iw_badlen", init="60'" + "0" * 60)
    res.append(("iw_badlen: INIT 60 bits for 4 x 16: exit 1", rc == 1 and "INITWORDS FAIL" in out))
    rc, out = iw("iw_notop", top="nosuch")
    res.append(("iw_notop: TOP absent: exit 1", rc == 1 and "INITWORDS FAIL" in out))
    # W7-M1e (main ruling W7-75 (2)): the init waveform marks its step like every waveform the judge reads
    txt = open(p("iw_ok.vcd")).read() if os.path.exists(p("iw_ok.vcd")) else ""
    ck = re.search(r"\$scope module ftop \$end\n(?:\$var [^\n]*\n)*?\$var wire 1 (\S+) clk \$end", txt)
    body = txt.split("$enddefinitions $end", 1)[-1].split("#")
    step0 = next((b for b in body if b.startswith("0\n")), "")
    res.append(("iw_mark: the init waveform has a top-level 1-bit clk, high at its step (#0)",
                ck is not None and ("1" + ck.group(1)) in step0.split()))
    # W7-M1e (main ruling W7-75 (3), E6 case N25): cell_types_check.py LIST DATDIR measures the named list of cell
    # types against the image's yosys (DATDIR = yosys-config --datdir: simlib.v, simcells.v, include/kernel/celltypes.h)
    dd = p("datdir")
    os.makedirs(os.path.join(dd, "include", "kernel"))
    open(os.path.join(dd, "simlib.v"), "w").write(SIMLIB)
    open(os.path.join(dd, "simcells.v"), "w").write(SIMCELLS)
    open(os.path.join(dd, "include", "kernel", "celltypes.h"), "w").write("setup_type(ID($input_port), {}, {ID::Y});\n")

    def ct(name, text, datdir=dd, extra=()):
        f = p(name + ".tsv")
        open(f, "w").write(text)
        return run([CT, f, datdir] + list(extra))
    good_list = "# t\n$not\tA\tY\n$dff\tCLK D\tQ\n$_DFF_P_\tC D\tQ\n$input_port\t-\tY\n$assert\tA EN\t-\n"
    rc, out = ct("ct_ok", good_list)
    res.append(("ct_ok: every listed type found with the same ports (one only in celltypes.h): exit 0",
                rc == 0 and "CELLTYPES listed=5 same=4 diff=0 header_only=1 notfound=0 image_not_listed=1" in out
                and "$fsm" in out and "CELLTYPES OK" in out))
    rc, out = ct("ct_diff", good_list.replace("$dff\tCLK D\tQ", "$dff\tCLK D EN\tQ"))
    res.append(("ct_diff: $dff listed with a port the image's $dff does not have: exit 1",
                rc == 1 and "CELLTYPES FAIL" in out and "$dff" in out))
    rc, out = ct("ct_dir", good_list.replace("$not\tA\tY", "$not\tA Y\t-"))
    res.append(("ct_dir: $not with Y listed as an input: exit 1", rc == 1 and "CELLTYPES FAIL" in out))
    rc, out = ct("ct_notfound", good_list + "$frob\tA\tY\n")
    res.append(("ct_notfound: a listed type the image's yosys does not have: exit 1",
                rc == 1 and "CELLTYPES FAIL" in out and "$frob" in out))
    rc, out = ct("ct_nosimlib", good_list, datdir=p("nodir"))
    res.append(("ct_nosimlib: no simlib.v under DATDIR: exit 1", rc == 1 and "CELLTYPES FAIL" in out))
    rc, out = run([CT, p("ct_ok.tsv")])
    res.append(("ct_usage: one argument: exit 2", rc == 2))
    # run w7m1e-gate: the image's simlib.v declares $initstate's port as "output reg Y = 1;" (an initial value); the
    # port is Y (measured: CELLTYPES DIFF $initstate ... image out=1 = Y, a parse of the initializer, docs/plans/w7-m1e)
    dd2 = p("datdir_init")
    shutil.copytree(dd, dd2)
    with open(os.path.join(dd2, "simlib.v"), "a") as f:
        f.write("\nmodule \\$initstate (Y);\noutput reg Y = 1;\nreg [3:0] cnt = 1;\nendmodule\n")
    rc, out = ct("ct_init", good_list + "$initstate\t-\tY\n", datdir=dd2)
    res.append(("ct_init: a port declared with an initial value (output reg Y = 1): the port is Y, exit 0",
                rc == 0 and "same=5 " in out and "CELLTYPES OK" in out))
    for name, good in res:
        ok += good
        bad += not good
        print(f"LOADTOOLS {'OK ' if good else 'BAD'} {name}")
    print(f"LOADTOOLS SUMMARY ok={ok} bad={bad}")
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
