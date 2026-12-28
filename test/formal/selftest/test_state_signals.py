#!/usr/bin/env python3
"""Offline self-test of load_compare/state_signals.py (W7-M1c item 1; test/formal/README.md section 2.5). No yosys.

state_signals.py reads the RTLIL netlist of the product chip (yosys `proc`, IHP macros as blackboxes) and writes the
state signal set of the v1:260 gate: every bit of every flip-flop / latch cell output, every memory, every top-level pin
and every port of a blackbox macro instance. Here a hand-written RTLIL module stands in for the chip.
Cases (each must give the stated result):
  good        every state kind present ($adff, $dff, $dffe with a split Q, $dlatch, $sdff, $aldff, $dffsr, $sr, $ff,
              comb cells, one blackbox macro): exit 0, the exact expected entry set, and the count line
  unknown     a cell of an unclassified internal type ($frobnicate): exit 1 (no state cell may hide behind a new type)
  internal_q  a flip-flop whose output is an internal ($-named) wire, not a name both waveforms carry: exit 1
  submodule   an instance of a module that is not a blackbox (an unflattened hierarchy): exit 1
  memory      a $mem_v2 cell in the chip (memories inside the chip are not supported by the comparison): exit 1
  no_top      the named top module is absent: exit 1
  fine_ff     a fine-grained flip-flop ($_DFF_P_) is a state cell: exit 0 and its bit listed
  sram_words  a blackbox with ports A_ADDR (2 bits) and A_DOUT (4 bits), the IHP SRAM macro port names: its 4 words are
              listed as sram-word <instance>.mem[<i>] [3:0] (the contents of the macro, README section 2.5)
Run from the repository root: python3 test/formal/selftest/test_state_signals.py (locally through tools/hostguard -I).
Prints "STATESIG OK|BAD <case>" and "STATESIG SUMMARY ok=N bad=M"; exit 0 iff M = 0.
"""
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.join(os.path.dirname(HERE), "load_compare", "state_signals.py")

MACRO = """attribute \\blackbox 1
module \\MACRO
  wire width 4 input 1 \\A
  wire width 8 output 2 \\Q
end
"""

TOP = """attribute \\top 1
module \\top
  wire input 1 \\clk
  wire input 2 \\rst_n
  wire width 8 input 3 \\ui_in
  wire width 8 output 4 \\uo_out
  wire width 5 \\r_a
  wire width 3 \\r_b
  wire width 4 \\r_c
  wire \\l_d
  wire width 2 \\s_e
  wire width 6 \\al_f
  wire width 2 \\sr_g
  wire \\sr_h
  wire \\ff_i
  wire width 8 \\w
  wire width 8 \\mq
  wire width 5 $0\\r_a[4:0]
  cell $adff $procdff$1
    parameter \\ARST_POLARITY 1'0
    parameter \\ARST_VALUE 5'00000
    parameter \\CLK_POLARITY 1'1
    parameter \\WIDTH 5
    connect \\ARST \\rst_n
    connect \\CLK \\clk
    connect \\D $0\\r_a[4:0]
    connect \\Q \\r_a
  end
  cell $dff $procdff$2
    parameter \\CLK_POLARITY 1'1
    parameter \\WIDTH 3
    connect \\CLK \\clk
    connect \\D \\w [2:0]
    connect \\Q \\r_b
  end
  cell $dffe $procdff$3
    parameter \\WIDTH 4
    connect \\CLK \\clk
    connect \\EN \\rst_n
    connect \\D \\w [7:4]
    connect \\Q { \\r_c [3:2] \\r_c [1:0] }
  end
  cell $dlatch $procdlatch$4
    parameter \\WIDTH 1
    connect \\EN \\rst_n
    connect \\D \\w [0]
    connect \\Q \\l_d
  end
  cell $sdff $sdff$5
    parameter \\WIDTH 2
    connect \\CLK \\clk
    connect \\SRST \\rst_n
    connect \\D \\w [1:0]
    connect \\Q \\s_e
  end
  cell $aldff $aldff$6
    parameter \\WIDTH 6
    connect \\CLK \\clk
    connect \\ALOAD \\rst_n
    connect \\AD \\w [5:0]
    connect \\D \\w [5:0]
    connect \\Q \\al_f
  end
  cell $dffsr $dffsr$7
    parameter \\WIDTH 2
    connect \\CLK \\clk
    connect \\SET 2'00
    connect \\CLR 2'00
    connect \\D \\w [1:0]
    connect \\Q \\sr_g
  end
  cell $sr $sr$8
    parameter \\WIDTH 1
    connect \\SET \\w [0]
    connect \\CLR \\w [1]
    connect \\Q \\sr_h
  end
  cell $ff $ff$9
    parameter \\WIDTH 1
    connect \\D \\w [2]
    connect \\Q \\ff_i
  end
  cell $and $and$10
    parameter \\A_WIDTH 8
    parameter \\B_WIDTH 8
    parameter \\Y_WIDTH 8
    connect \\A \\ui_in
    connect \\B \\w
    connect \\Y \\uo_out
  end
  cell $mux $mux$11
    parameter \\WIDTH 8
    connect \\A \\ui_in
    connect \\B \\mq
    connect \\S \\rst_n
    connect \\Y \\w
  end
  cell \\MACRO \\m0
    connect \\A \\w [3:0]
    connect \\Q \\mq
  end
@EXTRA@
end
"""

GOOD = {("pin", "clk", 0, 0), ("pin", "rst_n", 0, 0), ("pin", "ui_in", 7, 0), ("pin", "uo_out", 7, 0),
        ("reg", "r_a", 4, 0), ("reg", "r_b", 2, 0), ("reg", "r_c", 3, 2), ("reg", "r_c", 1, 0), ("reg", "l_d", 0, 0),
        ("reg", "s_e", 1, 0), ("reg", "al_f", 5, 0), ("reg", "sr_g", 1, 0), ("reg", "sr_h", 0, 0),
        ("reg", "ff_i", 0, 0), ("macro-port", "m0.A", 3, 0), ("macro-port", "m0.Q", 7, 0)}


def run(d, name, extra, macro=MACRO, top="top"):
    il = os.path.join(d, name + ".il")
    out = os.path.join(d, name + ".txt")
    open(il, "w").write(macro + TOP.replace("@EXTRA@", extra))
    r = subprocess.run([sys.executable, TOOL, il, top, out], capture_output=True, text=True)
    ents = set()
    if r.returncode == 0 and os.path.exists(out):
        for ln in open(out):
            if ln.strip() and not ln.startswith("#"):
                k, n, m, lo = ln.split("\t")
                ents.add((k, n, int(m), int(lo)))
    return r.returncode, r.stdout + r.stderr, ents


def main():
    ok = bad = 0
    d = tempfile.mkdtemp(prefix="statesig-")
    cases = []
    rc, txt, ents = run(d, "good", "")
    cases.append(("good: exit 0", rc == 0))
    cases.append(("good: entry set", ents == GOOD))
    cases.append(("good: count line ff_cells=9 ff_bits=25 macro_cells=1 pins=4 entries=16 bits=55",
                  "STATESET ff_cells=9 ff_bits=25 mem_cells=0 macro_cells=1 macro_ports=2 pins=4 entries=16 bits=55"
                  in txt))
    rc, txt, _ = run(d, "unknown", "  cell $frobnicate $f$1\n    connect \\A \\w\n    connect \\Y \\mq\n  end")
    cases.append(("unknown cell type: exit 1", rc == 1 and "STATESET FAIL" in txt))
    rc, txt, _ = run(d, "internal_q", "  wire width 2 $auto$x\n  cell $dff $d$1\n    parameter \\WIDTH 2\n"
                     "    connect \\CLK \\clk\n    connect \\D \\w [1:0]\n    connect \\Q $auto$x\n  end")
    cases.append(("flip-flop output on an internal wire: exit 1", rc == 1 and "STATESET FAIL" in txt))
    sub = "module \\SUB\n  wire input 1 \\a\nend\n"
    rc, txt, _ = run(d, "submodule", "  cell \\SUB \\u1\n    connect \\a \\clk\n  end", macro=MACRO + sub)
    cases.append(("instance of a non-blackbox module: exit 1", rc == 1 and "STATESET FAIL" in txt))
    rc, txt, _ = run(d, "memory", "  cell $mem_v2 $mem$1\n    parameter \\MEMID \"\\\\m\"\n    parameter \\SIZE 4\n"
                     "    parameter \\WIDTH 8\n  end")
    cases.append(("memory cell in the chip: exit 1", rc == 1 and "STATESET FAIL" in txt))
    rc, txt, _ = run(d, "no_top", "", top="chip")
    cases.append(("top module absent: exit 1", rc == 1 and "STATESET FAIL" in txt))
    rc, txt, ents = run(d, "fine_ff", "  wire \\fq\n  cell $_DFF_P_ $x$1\n    connect \\C \\clk\n    connect \\D \\w [3]\n"
                        "    connect \\Q \\fq\n  end")
    cases.append(("fine-grained flip-flop listed", rc == 0 and ("reg", "fq", 0, 0) in ents))
    sram = ("attribute \\blackbox 1\nmodule \\SRAM\n  wire width 2 input 1 \\A_ADDR\n  wire width 4 output 2 \\A_DOUT\n"
            "end\n")
    rc, txt, ents = run(d, "sram_words", "  wire width 4 \\sq\n  cell \\SRAM \\sr\n    connect \\A_ADDR \\w [1:0]\n"
                        "    connect \\A_DOUT \\sq\n  end", macro=MACRO + sram)
    words = {("sram-word", f"sr.mem[{i}]", 3, 0) for i in range(4)}
    cases.append(("sram macro words listed", rc == 0 and words <= ents and "sram_words=4" in txt))
    for name, good in cases:
        ok += good
        bad += not good
        print(f"STATESIG {'OK ' if good else 'BAD'} {name}")
    print(f"STATESIG SUMMARY ok={ok} bad={bad}")
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
