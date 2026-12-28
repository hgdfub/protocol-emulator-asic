#!/usr/bin/env python3
"""W7-A5 broken R3 hooks for the audit's calibration (docs/plans/w7-a5/DESIGN.md §6.2 (d)): a one-line text mutant of
tools/r3/tb_rec_r3.v.

  mkbad.py MODE IN OUT     MODE = host | d2 | off

  host  the delay is applied to the recorder/host side as well: ui_in[7:5] get the same 0/1-cycle rule, selected by
        bits 15:13 of the hook's state
  d2    a delay of 2 cycles: a selected vpin gets its value of cycle n - 2 instead of n - 1
  off   no delay at all, while the R3 log still names the seed
Exactly one line of IN must match (else exit 1, nothing written). Prints 'MKBAD MODE line=L sha256=<OUT>'."""
import hashlib
import sys

HOOK = "  wire [12:0] vp_dut = (vp_in & ~r3_sel) | (r3_held & r3_sel);\n"
HOST = "  wire [2:0] host_dut = ui_in[7:5];\n"
MUT = {"host": (HOST, "  wire [2:0] host_dut = (ui_in[7:5] & ~r3_hsel) | (r3_hheld & r3_hsel);   // BROKEN HOOK host\n"),
       "d2": (HOOK, "  wire [12:0] vp_dut = (vp_in & ~r3_sel) | (r3_held2 & r3_sel);   // BROKEN HOOK d2\n"),
       "off": (HOOK, "  wire [12:0] vp_dut = vp_in;   // BROKEN HOOK off\n")}


def main(argv):
    if len(argv) != 3 or argv[0] not in MUT:
        print(__doc__)
        return 2
    mode, src, dst = argv
    old, new = MUT[mode]
    lines = open(src).readlines()
    hits = [i for i, x in enumerate(lines) if x == old]
    if len(hits) != 1:
        print(f"MKBAD {mode} REFUSE: {len(hits)} lines match {old.strip()!r} (one wanted)")
        return 1
    lines[hits[0]] = new
    data = "".join(lines)
    with open(dst, "w") as f:
        f.write(data)
    print(f"MKBAD {mode} line={hits[0] + 1} sha256={hashlib.sha256(data.encode()).hexdigest()}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
