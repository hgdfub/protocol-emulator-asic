#!/usr/bin/env python3
"""Offline self-test of load_compare/model_state.py (W7-M1c items 1 and 5; test/formal/README.md section 2.5). No yosys.

model_state.py classifies each bit of the gate's state list against the SBY model of a job (model/design.il, the
flattened netlist SBY proves): `in-model` (a cell output or a constant drives it, directly or through `connect`
aliases), `undriven` (the wire exists but nothing drives the bit: yosys removed its driver because no assertion or
cover reads it) or `absent` (no wire of that name: removed with its driver). Undriven and absent bits are free in the
formal start (the proof model does not contain them). Here a hand-written RTLIL module stands in for the model.
Cases (each must give the stated result):
  classify   r_in driven by a $dff, r_alias driven through a connect from a $mux output, r_const tied to a constant,
             r_half with bit 1 driven and bit 0 undriven, r_und undriven, r_gone absent, m.A_DOUT driven by $mem_v2
             RD_DATA, one sram-word entry (never free here), the pin p_in connected to a top-level input (an input
             of the model is driven: a free input, part of the model), r_int tied to an RTLIL integer constant (32
             bits, as SBY's model writes some constants; found in run w7m1c-final), r_any driven only by an $anyseq
             cell (SBY's prep turns undriven wires into $anyseq: a free input each step, not state): the exact free
             list and the count line
  no_top     the named top module is absent: exit 1
  bad_list   a malformed state list line: exit 2
Main ruling W7-65 (4) (W7-M1d; E6 case MS18): a cell type or port that model_state.py does not know is an error, never
"undriven" (as state_signals.py, README section 2.5):
  memrd      r_rd driven by a $memrd cell's output DATA (a known cell type whose output port is not Y/Q/RD_DATA):
             in the model, so not in the free list
  unk_type   a cell of an unknown type $frobnicate (output Y on r_in's wire): exit 1, "MODELSTATE FAIL"
  unk_port   a $dff with an extra port \\Z: exit 1, "MODELSTATE FAIL"
  instance   a cell whose type is a module (\\sub), i.e. a netlist that is not flat: exit 1, "MODELSTATE FAIL"
Main ruling W7-75 (3) (W7-M1e; E6 case N25): the cell types model_state.py accepts are the named list
load_compare/cell_types.tsv ("<type>\\t<input ports>\\t<output ports>", ports space-separated, "-" for none); any
other type, $fsm included, is an error (README section 2.5):
  ct_file    the list file exists, every line has three fields, no type twice, no $fsm; $dff, $memrd, $alu as in yosys
  ct_line    the default run prints "MODELSTATE celltypes <path> ..." naming the list
  ct_small   --cell-types FILE with exactly the five types the classify model uses: exit 0, the same free list
  ct_nodff   --cell-types FILE without $dff: exit 1, "MODELSTATE FAIL unknown cell type $dff"
  ct_dup, ct_badline, ct_missing   a type listed twice, a line without three fields, no such file: exit 1
  fsm        \\chip.r_und driven by $fsm CTRL_OUT: exit 1, "MODELSTATE FAIL unknown cell type $fsm"
Run from the repository root: python3 test/formal/selftest/test_model_state.py (locally through tools/hostguard -I).
Prints "MODELST OK|BAD <case>" and "MODELST SUMMARY ok=N bad=M"; exit 0 iff M = 0.
"""
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.join(os.path.dirname(HERE), "load_compare", "model_state.py")

MODEL = """attribute \\top 1
module \\ftop
  wire input 1 \\clk
  wire width 4 \\chip.r_in
  wire width 4 \\chip.r_alias
  wire width 4 $auto$mux$1
  wire width 2 \\chip.r_const
  wire width 2 \\chip.r_half
  wire width 3 \\chip.r_und
  wire width 16 \\chip.m.A_DOUT
  wire width 8 \\chip.m.A_ADDR
  wire width 4 \\chip.d
  wire \\chip.p_in
  wire width 32 \\chip.r_int
  wire width 2 \\chip.r_any
  cell $anyseq $anyseq$5
    parameter \\WIDTH 2
    connect \\Y \\chip.r_any
  end
  cell $dff $dff$1
    parameter \\WIDTH 4
    connect \\CLK \\clk
    connect \\D \\chip.d
    connect \\Q \\chip.r_in
  end
  cell $mux $mux$2
    parameter \\WIDTH 4
    connect \\A \\chip.r_in
    connect \\B \\chip.d
    connect \\S \\clk
    connect \\Y $auto$mux$1
  end
  cell $not $not$3
    connect \\A \\chip.r_und [0]
    connect \\Y \\chip.r_half [1]
  end
  cell $mem_v2 $mem$4
    parameter \\MEMID "\\\\chip.m.s.mem"
    connect \\RD_ADDR \\chip.m.A_ADDR
    connect \\RD_DATA \\chip.m.A_DOUT
  end
  connect \\chip.r_alias $auto$mux$1
  connect \\chip.r_const 2'01
  connect \\chip.p_in \\clk
  connect \\chip.r_int 7
end
"""

LIST = """# test list
reg\tr_in\t3\t0
reg\tr_alias\t3\t0
reg\tr_const\t1\t0
reg\tr_half\t1\t0
reg\tr_und\t2\t0
reg\tr_gone\t7\t0
macro-port\tm.A_DOUT\t15\t0
sram-word\tm.mem[3]\t15\t0
pin\tp_in\t0\t0
reg\tr_int\t31\t0
reg\tr_any\t1\t0
"""

WANT = {("r_half", 0, 0, "undriven"), ("r_und", 2, 0, "undriven"), ("r_gone", 7, 0, "absent"),
        ("r_any", 1, 0, "undriven")}


def run(d, name, model, lst, top="ftop", pre=()):
    m, ls, out = (os.path.join(d, name + x) for x in (".il", ".list", ".free"))
    open(m, "w").write(model)
    open(ls, "w").write(lst)
    r = subprocess.run([sys.executable, TOOL] + list(pre) + [m, top, "chip.", ls, out], capture_output=True, text=True)
    got = set()
    if r.returncode == 0 and os.path.exists(out):
        for ln in open(out):
            if ln.strip() and not ln.startswith("#"):
                k, n, hi, lo, why = ln.rstrip("\n").split("\t")
                got.add((n, int(hi), int(lo), why))
    return r.returncode, r.stdout + r.stderr, got


def main():
    ok = bad = 0
    d = tempfile.mkdtemp(prefix="modelst-")
    cases = []
    rc, txt, got = run(d, "classify", MODEL, LIST)
    cases.append(("classify: exit 0", rc == 0))
    cases.append(("classify: free list (undriven r_half[0], r_und, absent r_gone)", got == WANT))
    cases.append(("classify: count line", "MODELSTATE entries=11 bits=90 in_model=60 undriven=6 absent=8 memory=16" in txt))
    rc, txt, _ = run(d, "no_top", MODEL, LIST, top="top")
    cases.append(("top module absent: exit 1", rc == 1 and "MODELSTATE FAIL" in txt))
    rc, txt, _ = run(d, "bad_list", MODEL, "reg r_in 3 0\n")
    cases.append(("malformed state list: exit 2", rc == 2))
    # main ruling W7-65 (4)
    memrd = MODEL.replace("  connect \\chip.r_alias", "  wire width 4 \\chip.r_rd\n  cell $memrd $memrd$9\n"
                          "    parameter \\MEMID \"\\\\chip.m.s.mem\"\n    parameter \\ABITS 8\n    parameter \\WIDTH 4\n"
                          "    connect \\CLK \\clk\n    connect \\EN 1'1\n    connect \\ADDR \\chip.m.A_ADDR\n"
                          "    connect \\DATA \\chip.r_rd\n  end\n  connect \\chip.r_alias", 1)
    rc, txt, got = run(d, "memrd", memrd, LIST + "reg\tr_rd\t3\t0\n")
    cases.append(("memrd: $memrd DATA drives r_rd, in the model (exit 0, free list unchanged)", rc == 0 and got == WANT))
    unk = MODEL.replace("  connect \\chip.r_alias", "  cell $frobnicate $frob$9\n    connect \\A \\clk\n"
                        "    connect \\Y \\chip.r_und\n  end\n  connect \\chip.r_alias", 1)
    rc, txt, _ = run(d, "unk_type", unk, LIST)
    cases.append(("unk_type: unknown cell type $frobnicate: exit 1", rc == 1 and "MODELSTATE FAIL" in txt))
    unkp = MODEL.replace("    connect \\Q \\chip.r_in\n", "    connect \\Q \\chip.r_in\n    connect \\Z \\chip.r_und\n", 1)
    rc, txt, _ = run(d, "unk_port", unkp, LIST)
    cases.append(("unk_port: $dff with an unknown port \\Z: exit 1", rc == 1 and "MODELSTATE FAIL" in txt))
    inst = MODEL.replace("  connect \\chip.r_alias", "  cell \\sub u_sub\n    connect \\o \\chip.r_und\n  end\n"
                         "  connect \\chip.r_alias", 1)
    rc, txt, _ = run(d, "instance", inst, LIST)
    cases.append(("instance: a cell of module type \\sub (not flat): exit 1", rc == 1 and "MODELSTATE FAIL" in txt))
    # main ruling W7-75 (3) (W7-M1e; E6 case N25): the accepted cell types are a named list, load_compare/cell_types.tsv
    deflist = os.path.join(os.path.dirname(TOOL), "cell_types.tsv")
    rows, form = {}, os.path.exists(deflist)
    for ln in (open(deflist) if form else []):
        if ln.strip() and not ln.startswith("#"):
            f = ln.rstrip("\n").split("\t")
            form = form and len(f) == 3 and f[0] not in rows
            rows[f[0]] = f[1:] if len(f) == 3 else None
    cases.append(("ct_file: load_compare/cell_types.tsv exists, one 'type<TAB>inputs<TAB>outputs' line per type, no $fsm",
                  form and "$fsm" not in rows and rows.get("$dff") == ["CLK D", "Q"]
                  and rows.get("$memrd") == ["CLK EN ADDR", "DATA"] and rows.get("$alu") == ["A B CI BI", "X Y CO"]))
    rc, txt, got = run(d, "ct_line", MODEL, LIST)
    cases.append(("ct_line: the default run names the list it read (MODELSTATE celltypes ...cell_types.tsv)",
                  rc == 0 and "MODELSTATE celltypes " in txt and "cell_types.tsv" in txt))
    small = os.path.join(d, "small.tsv")
    open(small, "w").write("# five types\n$anyseq\t-\tY\n$dff\tCLK D\tQ\n$mux\tA B S\tY\n$not\tA\tY\n"
                           "$mem_v2\tRD_CLK RD_EN RD_ARST RD_SRST RD_ADDR WR_CLK WR_EN WR_ADDR WR_DATA\tRD_DATA\n")
    rc, txt, got = run(d, "ct_small", MODEL, LIST, pre=("--cell-types", small))
    cases.append(("ct_small: --cell-types with the five types the model uses: exit 0, the same free list",
                  rc == 0 and got == WANT))
    nodff = os.path.join(d, "nodff.tsv")
    open(nodff, "w").write("".join(ln for ln in open(small) if not ln.startswith("$dff\t")))
    rc, txt, _ = run(d, "ct_nodff", MODEL, LIST, pre=("--cell-types", nodff))
    cases.append(("ct_nodff: --cell-types without $dff: exit 1, unknown cell type $dff",
                  rc == 1 and "MODELSTATE FAIL unknown cell type $dff" in txt))
    dup = os.path.join(d, "dup.tsv")
    open(dup, "w").write(open(small).read() + "$dff\tCLK D\tQ\n")
    rc, txt, _ = run(d, "ct_dup", MODEL, LIST, pre=("--cell-types", dup))
    cases.append(("ct_dup: a type listed twice: exit 1", rc == 1 and "MODELSTATE FAIL" in txt))
    badl = os.path.join(d, "badline.tsv")
    open(badl, "w").write(open(small).read() + "$and\tA B\n")
    rc, txt, _ = run(d, "ct_badline", MODEL, LIST, pre=("--cell-types", badl))
    cases.append(("ct_badline: a line without three fields: exit 1", rc == 1 and "MODELSTATE FAIL" in txt))
    rc, txt, _ = run(d, "ct_missing", MODEL, LIST, pre=("--cell-types", os.path.join(d, "absent.tsv")))
    cases.append(("ct_missing: the list file does not exist: exit 1", rc == 1 and "MODELSTATE FAIL" in txt))
    fsm = MODEL.replace("  connect \\chip.r_alias", "  cell $fsm $fsm$9\n    connect \\CLK \\clk\n"
                        "    connect \\ARST \\clk\n    connect \\CTRL_IN \\chip.d\n    connect \\CTRL_OUT \\chip.r_und\n"
                        "  end\n  connect \\chip.r_alias", 1)
    rc, txt, _ = run(d, "fsm", fsm, LIST)
    cases.append(("fsm: \\chip.r_und driven by $fsm CTRL_OUT (not in the list): exit 1, unknown cell type $fsm",
                  rc == 1 and "MODELSTATE FAIL unknown cell type $fsm" in txt))
    for name, good in cases:
        ok += good
        bad += not good
        print(f"MODELST {'OK ' if good else 'BAD'} {name}")
    print(f"MODELST SUMMARY ok={ok} bad={bad}")
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
