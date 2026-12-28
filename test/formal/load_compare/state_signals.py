#!/usr/bin/env python3
"""State signal set of the v1:260 gate, derived from the netlist (W7-M1c item 1; test/formal/README.md section 2.5).

usage: state_signals.py NETLIST.il TOP OUT.txt
  NETLIST.il  RTLIL written by yosys after `read_verilog -lib <IHP macro models>; read_verilog <chip>; hierarchy -top
              TOP; proc` (no opt pass: no register is merged or removed), i.e. the product chip with every flip-flop
              and latch as a cell and the SRAM macros as blackbox instances.
Writes OUT.txt, one line per entry "<kind>\t<name>\t<msb>\t<lsb>" (a bit slice of a named signal):
  pin         every top-level port of TOP (inputs and outputs)
  reg         every bit of the output Q of every state cell (coarse $dff/$adff/$sdff/$aldff/$dffsr/$dlatch/$sr/$ff
              families and the fine-grained $_DFF_*/$_DLATCH_*/... gates), by the public wire it drives
  macro-port  every port of every instance of a blackbox module (the SRAM macros), named <instance>.<port>
  sram-word   the contents of a blackbox with the IHP SRAM ports A_ADDR and A_DOUT: 2**|A_ADDR| words of |A_DOUT| bits,
              named <instance>.mem[<i>] (compare_vcd.py maps each waveform's word names to this)
and prints "STATESET ff_cells=.. ff_bits=.. mem_cells=.. macro_cells=.. macro_ports=.. pins=.. entries=.. bits=..",
then "STATESET OK". Fails ("STATESET FAIL <reason>", exit 1) on anything it cannot classify, so that no state can hide:
a cell type that is neither a known combinational type nor a state type, a state cell whose output is not a public
wire, an instance of a module that is not a blackbox, a memory cell in TOP (not supported by the comparison), a
missing TOP. Exit 2 on a usage error.
"""
import re
import sys

STATE = {"$sr", "$ff", "$dff", "$dffe", "$dffsr", "$dffsre", "$adff", "$adffe", "$aldff", "$aldffe", "$sdff", "$sdffe",
         "$sdffce", "$dlatch", "$adlatch", "$dlatchsr"}
STATE_FINE = re.compile(r"^\$_(DFF|DFFE|DFFSR|DFFSRE|SDFF|SDFFE|SDFFCE|ALDFF|ALDFFE|DLATCH|DLATCHSR|SR|FF)_")
MEMORY = re.compile(r"^\$(mem|mem_v2|memrd|memrd_v2|memwr|memwr_v2|meminit|meminit_v2)$")
COMB = {"$not", "$pos", "$neg", "$and", "$or", "$xor", "$xnor", "$reduce_and", "$reduce_or", "$reduce_xor",
        "$reduce_xnor", "$reduce_bool", "$shl", "$shr", "$sshl", "$sshr", "$shift", "$shiftx", "$lt", "$le", "$eq",
        "$ne", "$eqx", "$nex", "$ge", "$gt", "$add", "$sub", "$mul", "$div", "$mod", "$divfloor", "$modfloor", "$pow",
        "$logic_not", "$logic_and", "$logic_or", "$mux", "$pmux", "$bmux", "$demux", "$bwmux", "$tribuf", "$lut",
        "$sop", "$alu", "$lcu", "$fa", "$macc", "$slice", "$concat", "$bweqx",
        "$_BUF_", "$_NOT_", "$_AND_", "$_NAND_", "$_OR_", "$_NOR_", "$_XOR_", "$_XNOR_", "$_ANDNOT_", "$_ORNOT_",
        "$_MUX_", "$_NMUX_", "$_MUX4_", "$_MUX8_", "$_MUX16_", "$_AOI3_", "$_OAI3_", "$_AOI4_", "$_OAI4_", "$_TBUF_"}
NOSIGNAL = {"$scopeinfo"}  # flatten's scope records: no signal


class Fail(Exception):
    pass


def parse_rtlil(path, strict=True):
    """{module: {"attrs": set, "wires": {name: (width, dir, port_index)}, "cells": [(type, name, {port: text})]}}"""
    mods, cur, cell, attrs = {}, None, None, set()
    for raw in open(path):
        ln = raw.strip()
        if not ln:
            continue
        w = ln.split()
        if w[0] == "attribute":
            attrs.add(w[1])
        elif w[0] == "module":
            cur = mods[w[1].lstrip("\\")] = {"attrs": attrs, "wires": {}, "cells": []}
            attrs = set()
        elif cur is None:
            continue
        elif w[0] == "wire":
            width, d, idx = 1, None, None
            i = 1
            while i < len(w) - 1:
                if w[i] == "width":
                    width = int(w[i + 1])
                    i += 2
                elif w[i] in ("input", "output", "inout"):
                    d, idx = w[i], int(w[i + 1])
                    i += 2
                elif w[i] in ("offset", "upto", "signed"):
                    if w[i] != "signed" and strict:
                        raise Fail(f"wire {w[-1]}: '{w[i]}' not supported")
                    i += 1
                else:
                    i += 1
            cur["wires"][w[-1]] = (width, d, idx)
            attrs = set()
        elif w[0] == "cell":
            cell = (w[1], w[2], {})
            cur["cells"].append(cell)
            attrs = set()
        elif w[0] == "connect" and cell is not None:
            cell[2][w[1].lstrip("\\")] = ln.split(None, 2)[2]
        elif w[0] == "end":
            attrs = set()
            if cell is not None:
                cell = None
            else:
                cur = None
        elif w[0] in ("parameter", "memory", "process", "switch", "case", "sync", "update", "assign"):
            if w[0] in ("memory", "process") and strict:
                raise Fail(f"'{w[0]}' in the netlist: run proc and memory_collect first")
        elif w[0] == "connect":
            pass
    return mods


def chunks(spec, wires):
    """Sigspec text -> [(name or None for a constant, msb, lsb, width)], MSB first."""
    toks = spec.replace("{", " { ").replace("}", " } ").split()
    out = []
    for t in toks:
        if t in ("{", "}"):
            continue
        m = re.fullmatch(r"\[(\d+)(?::(\d+))?\]", t)
        if m:
            if not out or out[-1][0] is None:
                raise Fail(f"bit select without a signal in '{spec}'")
            n = out[-1][0]
            hi, lo = int(m.group(1)), int(m.group(2) if m.group(2) is not None else m.group(1))
            out[-1] = (n, hi, lo, hi - lo + 1)
        elif re.fullmatch(r"\d+'[01xzm-]*", t):
            out.append((None, 0, 0, int(t.split("'")[0])))
        elif re.fullmatch(r"-?\d+", t):  # an RTLIL integer constant: 32 bits
            out.append((None, 0, 0, 32))
        else:
            if t not in wires:
                raise Fail(f"unknown signal {t} in '{spec}'")
            wd = wires[t][0]
            out.append((t, wd - 1, 0, wd))
    return out


def derive(mods, top):
    if top not in mods:
        raise Fail(f"module {top} not in the netlist")
    m = mods[top]
    ents, n = [], {"ff_cells": 0, "ff_bits": 0, "mem_cells": 0, "macro_cells": 0, "macro_ports": 0, "pins": 0,
                   "sram_words": 0}
    words = []
    for name, (wd, d, idx) in sorted(((k, v) for k, v in m["wires"].items() if v[1]), key=lambda kv: kv[1][2]):
        ents.append(("pin", name.lstrip("\\"), wd - 1, 0))
        n["pins"] += 1
    for typ, cname, conns in m["cells"]:
        if typ in STATE or STATE_FINE.match(typ):
            n["ff_cells"] += 1
            if "Q" not in conns:
                raise Fail(f"state cell {cname} ({typ}) without Q")
            for name, hi, lo, wd in chunks(conns["Q"], m["wires"]):
                if name is None:
                    raise Fail(f"state cell {cname} ({typ}): Q bit tied to a constant")
                if not name.startswith("\\"):
                    raise Fail(f"state cell {cname} ({typ}): Q on internal wire {name}, not a public name")
                ents.append(("reg", name[1:], hi, lo))
                n["ff_bits"] += wd
        elif MEMORY.match(typ):
            n["mem_cells"] += 1
            raise Fail(f"memory cell {cname} ({typ}) in {top}: not supported by the comparison")
        elif typ.startswith("$"):
            if typ in COMB or typ in NOSIGNAL:
                continue
            raise Fail(f"cell {cname}: unclassified cell type {typ}")
        else:
            sub = mods.get(typ.lstrip("\\"))
            if sub is None or "\\blackbox" not in sub["attrs"]:
                raise Fail(f"cell {cname}: instance of {typ}, which is not a blackbox module (flatten or blackbox it)")
            n["macro_cells"] += 1
            for pname, (wd, d, idx) in sorted(((k, v) for k, v in sub["wires"].items() if v[1]),
                                              key=lambda kv: kv[1][2]):
                ents.append(("macro-port", f"{cname.lstrip(chr(92))}.{pname.lstrip(chr(92))}", wd - 1, 0))
                n["macro_ports"] += 1
            pw = {k.lstrip("\\"): v[0] for k, v in sub["wires"].items() if v[1]}
            if "A_ADDR" in pw and "A_DOUT" in pw:
                for i in range(2 ** pw["A_ADDR"]):
                    words.append(("sram-word", f"{cname.lstrip(chr(92))}.mem[{i}]", pw["A_DOUT"] - 1, 0))
                n["sram_words"] += 2 ** pw["A_ADDR"]
    return ents + words, n


def main(argv):
    if len(argv) != 3:
        print(__doc__, file=sys.stderr)
        return 2
    il, top, out = argv
    try:
        ents, n = derive(parse_rtlil(il), top)
    except (Fail, OSError, ValueError) as e:
        print(f"STATESET FAIL {e}")
        return 1
    bits = sum(hi - lo + 1 for _, _, hi, lo in ents)
    with open(out, "w") as fh:
        fh.write(f"# state signal set of {top} derived from {il} by state_signals.py (kind, name, msb, lsb)\n")
        for e in ents:
            fh.write("\t".join(str(x) for x in e) + "\n")
    print(f"STATESET ff_cells={n['ff_cells']} ff_bits={n['ff_bits']} mem_cells={n['mem_cells']} "
          f"macro_cells={n['macro_cells']} macro_ports={n['macro_ports']} pins={n['pins']} entries={len(ents)} bits={bits} "
          f"sram_words={n['sram_words']}")
    print("STATESET OK")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
