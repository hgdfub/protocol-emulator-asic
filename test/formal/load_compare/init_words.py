#!/usr/bin/env python3
"""The SRAM words of the init the solver loaded, as a one-step waveform (W7-M1d, main ruling W7-65 (8b); test/formal/
README.md section 2.5).

usage: init_words.py SOLVER.il TOP PREFIX STATE_LIST START OUT.vcd
  SOLVER.il   the netlist SBY hands the solver (solver_script.py: OUT/JOB/JOB/model/design_smt2.ys rerun with
              write_rtlil), top module TOP (ftop); its $mem_v2 cells carry the memory contents of the formal start in
              their INIT parameter (the start builder's `sim -w` writes the simulated state back as the init)
  PREFIX      the chip instance prefix of the memory names ("chip.")
  STATE_LIST  the gate's state list (state_signals.py plus the sram-word lines)
  START       the job's start cycle (the script cycle of the formal start)
SRAM word bits x in the SBY trace are not compared at that step (the provisional SRAM-x rule, README 2.5); its backstop
compares the words with the load at the start cycle. Since W7-M1d that backstop reads the init the solver actually
loaded, not the start builder's waveform view/start_sim.vcd: OUT.vcd holds, in yosys-sim style (scope TOP, flat names),
a top-level clk high at its one step (the step mark, main ruling W7-75 (2)), drv.t = START, drv.on = 1 and every word <memid without PREFIX>[<i>] of every $mem_v2 cell (word i = INIT bits
i*WIDTH .. (i+1)*WIDTH-1; an INIT constant written short is left-extended as RTLIL does: with its leading bit if that
is x or z, else with 0); compare_vcd.py maps the names to <inst>.mem[<i>] and compares them with the load
(--skip-trace-x: an init bit x is free in the formal start).
Prints "INITWORDS memories=.. words=.. bits=.. defined=.. x=..", one line per memory, then "INITWORDS OK".
Exit 1 ("INITWORDS FAIL <reason>"): TOP missing, a $meminit/$meminit_v2/$mem cell (an init not held in $mem_v2 INIT),
a $mem_v2 without MEMID, SIZE, WIDTH or INIT or whose INIT is longer than SIZE*WIDTH, a MEMID outside PREFIX, a memory
whose words are not sram-word entries of STATE_LIST; exit 2 on a usage error.
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from compare_vcd import canon  # noqa: E402


class Fail(Exception):
    pass


def cells(path, top):
    """[(type, name, {parameter: text})] of the cells of module TOP"""
    out, cur, stack, found = [], None, [], False
    for raw in open(path):
        w = raw.split()
        if not w:
            continue
        if w[0] == "module":
            cur, stack = w[1].lstrip("\\"), []
            found = found or cur == top
        elif w[0] in ("cell", "process", "switch"):
            stack.append(w[0])
            if w[0] == "cell" and cur == top:
                out.append((w[1], w[2], {}))
        elif w[0] == "end":
            if stack:
                stack.pop()
            else:
                cur = None
        elif w[0] == "parameter" and cur == top and stack == ["cell"]:
            out[-1][2][w[1].lstrip("\\")] = raw.strip().split(None, 2)[2] if len(w) > 2 else ""
    if not found:
        raise Fail(f"module {top} not in {path}")
    return out


def const(text, width):
    """RTLIL constant text -> MSB-first string of `width` characters"""
    m = re.fullmatch(r"(\d+)'([01xzm-]*)", text)
    if not m:
        raise Fail(f"INIT '{text[:40]}' is not a binary RTLIL constant")
    n, bits = int(m.group(1)), m.group(2).replace("-", "x").replace("m", "x")
    if n != width or len(bits) > n:
        raise Fail(f"INIT of {n} bits ({len(bits)} written), {width} expected")
    if len(bits) < n:
        pad = bits[0] if bits and bits[0] in "xz" else "0"
        bits = pad * (n - len(bits)) + bits
    return bits


def main(argv):
    if len(argv) != 6:
        print(__doc__, file=sys.stderr)
        return 2
    model, top, prefix, lst, start, out = argv
    try:
        start = int(start)
        listed = set()
        for ln in open(lst):
            if ln.strip() and not ln.startswith("#"):
                k, n, _, _ = ln.rstrip("\n").split("\t")
                if k == "sram-word":
                    listed.add(n)
    except (OSError, ValueError) as e:
        print(f"INITWORDS usage error: {e}", file=sys.stderr)
        return 2
    try:
        mems, lines = [], []
        for typ, name, par in cells(model, top):
            if typ in ("$meminit", "$meminit_v2", "$mem"):
                raise Fail(f"cell {name} ({typ}): the init is not held in a $mem_v2 INIT parameter")
            if typ != "$mem_v2":
                continue
            for p in ("MEMID", "SIZE", "WIDTH", "INIT"):
                if p not in par:
                    raise Fail(f"$mem_v2 {name} without parameter {p}")
            memid = par["MEMID"].strip('"').replace("\\\\", "\\").lstrip("\\")
            if not memid.startswith(prefix):
                raise Fail(f"$mem_v2 {name}: MEMID {memid} outside the prefix {prefix}")
            size, width = int(par["SIZE"]), int(par["WIDTH"])
            off = int(par.get("OFFSET", "0"))
            bits = const(par["INIT"], size * width)
            base = memid[len(prefix):]
            for i in range(size):
                wname = f"{base}[{off + i}]"
                if canon(wname) not in listed:
                    raise Fail(f"$mem_v2 {name}: word {wname} ({canon(wname)}) is not an sram-word entry of {lst}")
                w = bits[len(bits) - (i + 1) * width:len(bits) - i * width]
                mems.append((wname, width, w))
            nd = sum(1 for c in bits if c in "01")
            lines.append(f"INITWORDS memory {memid} size={size} width={width} offset={off} defined={nd} "
                         f"x={len(bits) - nd}")
    except (Fail, OSError, ValueError) as e:
        print(f"INITWORDS FAIL {e}")
        return 1
    hdr = ["$timescale 1ns $end", f"$scope module {top} $end", "$var wire 1 c clk $end",
           "$var reg 32 t drv.t [31:0] $end", "$var wire 1 o drv.on $end"]
    hdr += [f"$var reg {w} m{k} {prefix}{n} [{w - 1}:0] $end" for k, (n, w, _) in enumerate(mems)]
    body = ["#0", "1c", f"b{start:b} t", "1o"] + [f"b{v} m{k}" for k, (_, _, v) in enumerate(mems)]
    with open(out, "w") as fh:
        fh.write("\n".join(hdr + ["$upscope $end", "$enddefinitions $end"] + body) + "\n")
    nb = sum(w for _, w, _ in mems)
    nd = sum(1 for _, _, v in mems for c in v if c in "01")
    print(f"INITWORDS memories={len(lines)} words={len(mems)} bits={nb} defined={nd} x={nb - nd}")
    for ln in lines:
        print(ln)
    print("INITWORDS OK")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
