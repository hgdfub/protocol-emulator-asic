#!/usr/bin/env python3
"""Which state bits are in a job's proof model (W7-M1c items 1 and 5; test/formal/README.md section 2.5).

usage: model_state.py [--cell-types LIST] MODEL.il TOP PREFIX STATE_LIST OUT.txt
  MODEL.il    the flattened RTLIL SBY proves (OUT/JOB/JOB/model/design.il), top module TOP (ftop)
  PREFIX      the chip instance prefix of the names in the model ("chip.")
  STATE_LIST  the gate's state list (state_signals.py, plus sram-word lines)
Each bit of each entry is classified in the model's top module:
  in-model  driven, i.e. connected (directly or through `connect` aliases) to an output port of a cell (the input
            and output ports of each accepted cell type are in the named list LIST, default load_compare/
            cell_types.tsv: Y, Q, RD_DATA, DATA of $memrd, X and CO of $alu, ...), a constant or an input of TOP (a
            free input of the model)
  undriven  the wire PREFIX<name> exists but nothing drives the bit, or only an $anyseq/$anyconst cell (a free value)
  absent    no wire PREFIX<name> in the model
  memory    sram-word entries: never free here (the comparison handles SRAM words, README 2.5)
yosys's opt_clean removes a cell whose outputs nothing reads, and an unused wire with no driver; a driven public wire is
kept. So an undriven or absent bit is state the proof model does not contain (no assertion or cover of the job reads
it): the formal start constrains nothing there and covers any load value. OUT.txt lists those bits as entries
"<kind>\\t<name>\\t<msb>\\t<lsb>\\t<undriven|absent>" (compare_vcd.py --model-free). Prints "MODELSTATE entries=..
bits=.. in_model=.. undriven=.. absent=.. memory=..", the undriven and absent names, then "MODELSTATE OK".
Exit 1 ("MODELSTATE FAIL <reason>") if TOP is missing or the netlist cannot be read, and on anything it cannot classify
(main ruling W7-65 (4), as state_signals.py): a cell type not in the named list (also a module instance, i.e. a
netlist that is not flat; $fsm is not in it), a port of a listed type that the list does not name, and a list that
cannot be read (main ruling W7-75 (3): the accepted types are the named list, nothing else; it prints "MODELSTATE
celltypes LIST types=.. sha256=.." first); 2 on a usage error or a malformed state list.
"""
import hashlib
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from state_signals import Fail, chunks, parse_rtlil  # noqa: E402

FREE_CELLS = {"$anyseq", "$anyconst", "$allseq", "$allconst"}  # an unconstrained value (SBY's prep makes undriven
# wires $anyseq): not state


CELL_TYPES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cell_types.tsv")


def load_cell_types(path):
    """the named list of accepted cell types (main ruling W7-75 (3)): type -> (input ports, output ports)"""
    t = {}
    try:
        lines = open(path).read().splitlines()
    except OSError as e:
        raise Fail(f"cell-type list {path}: {e}")
    for k, ln in enumerate(lines, 1):
        if not ln.strip() or ln.startswith("#"):
            continue
        f = ln.split("\t")
        if len(f) != 3 or not f[0].startswith("$") or f[0] in t:
            raise Fail(f"cell-type list {path} line {k}: '{ln[:80]}' (need '<type>\\t<inputs>\\t<outputs>', each type once)")
        t[f[0]] = tuple(set() if x.strip() == "-" else set(x.split()) for x in f[1:])
    if not t:
        raise Fail(f"cell-type list {path}: no types")
    return t


def ports_of(typ, cells):
    """(inputs, outputs) of a cell type, or None if it is not in the named list"""
    return cells.get(typ)


def read_list(path):
    out = []
    for ln in open(path):
        if ln.strip() and not ln.startswith("#"):
            k, n, m, lo = ln.rstrip("\n").split("\t")
            out.append((k, n, int(m), int(lo)))
    return out


def model_connects(path, top):
    """module-level `connect A B` lines of TOP (parse_rtlil keeps only the cells' connects)"""
    out, cur, depth = [], None, 0
    for raw in open(path):
        w = raw.split()
        if not w:
            continue
        if w[0] == "module":
            cur = w[1].lstrip("\\")
            depth = 0
        elif w[0] in ("cell", "process", "switch", "case"):
            depth += 1
        elif w[0] == "end":
            if depth:
                depth -= 1
            else:
                cur = None
        elif w[0] == "connect" and cur == top and depth == 0:
            out.append(raw.strip().split(None, 1)[1])
    return out


def split_two(text, wires):
    """'A B' of a module connect -> (bits of A, bits of B); a sigspec is one token, a {...} group or 'name [i:j]'"""
    toks = text.replace("{", " { ").replace("}", " } ").split()
    parts, i = [], 0
    while i < len(toks) and len(parts) < 2:
        if toks[i] == "{":
            j = toks.index("}", i)
            parts.append(" ".join(toks[i:j + 1]))
            i = j + 1
        else:
            s = toks[i]
            i += 1
            if i < len(toks) and toks[i].startswith("["):
                s += " " + toks[i]
                i += 1
            parts.append(s)
    if len(parts) != 2 or i != len(toks):
        raise Fail(f"cannot split connect '{text}'")
    return bits(parts[0], wires), bits(parts[1], wires)


def bits(spec, wires):
    out = []
    for name, hi, lo, wd in chunks(spec, wires):
        if name is None:
            out += [None] * wd
        else:
            out += [(name, i) for i in range(hi, lo - 1, -1)]
    return out


def main(argv):
    argv = list(argv)
    ctf = CELL_TYPES
    if argv[:1] == ["--cell-types"]:
        if len(argv) < 2:
            print(__doc__, file=sys.stderr)
            return 2
        ctf = argv[1]
        argv = argv[2:]
    if len(argv) != 5:
        print(__doc__, file=sys.stderr)
        return 2
    model, top, prefix, lst, out = argv
    try:
        entries = read_list(lst)
    except (OSError, ValueError) as e:
        print(f"MODELSTATE usage error: state list {lst}: {e}", file=sys.stderr)
        return 2
    try:
        cells = load_cell_types(ctf)
        print(f"MODELSTATE celltypes {ctf} types={len(cells)} sha256={hashlib.sha256(open(ctf, 'rb').read()).hexdigest()[:16]}")
        mods = parse_rtlil(model, strict=False)
        if top not in mods:
            raise Fail(f"module {top} not in {model}")
        m = mods[top]
        wires = m["wires"]
        parent = {}

        def find(x):
            while parent.get(x, x) != x:
                parent[x] = parent.get(parent[x], parent[x])
                x = parent[x]
            return x

        def union(a, b):
            ra, rb = find(a), find(b)
            if ra != rb:
                parent[ra] = rb

        driven_root = set()
        for a_text in model_connects(model, top):
            a, b = split_two(a_text, wires)
            if len(a) != len(b):
                raise Fail(f"connect width mismatch: {a_text}")
            for x, y in zip(a, b):
                if x is None or y is None:
                    driven_root.add(x if y is None else y)  # a constant drives the other side
                    continue
                union(x, y)
        drivers = []
        for typ, cname, conns in m["cells"]:
            io = ports_of(typ, cells)
            if io is None:
                raise Fail(f"unknown cell type {typ} (cell {cname}); main ruling W7-65 (4)")
            unk = sorted(set(conns) - io[0] - io[1])
            if unk:
                raise Fail(f"unknown port(s) {' '.join(unk)} of cell {cname} ({typ}); main ruling W7-65 (4)")
            if typ in FREE_CELLS:
                continue
            for port, spec in conns.items():
                if port in io[1]:
                    drivers += [b for b in bits(spec, wires) if b is not None]
        drivers += [(w, i) for w, (wd, d, idx) in wires.items() if d in ("input", "inout") for i in range(wd)]
        roots = {find(b) for b in drivers} | {find(b) for b in driven_root if b is not None}
    except (Fail, OSError, ValueError) as e:
        print(f"MODELSTATE FAIL {e}")
        return 1
    n = {"bits": 0, "in_model": 0, "undriven": 0, "absent": 0, "memory": 0}
    free, names = [], {"undriven": [], "absent": []}
    for kind, name, hi, lo in entries:
        n["bits"] += hi - lo + 1
        if kind == "sram-word":
            n["memory"] += hi - lo + 1
            continue
        wn = "\\" + prefix + name
        if wn not in wires:
            n["absent"] += hi - lo + 1
            free.append((kind, name, hi, lo, "absent"))
            names["absent"].append(name)
            continue
        run = None
        for i in range(hi, lo - 1, -1):
            st = "in-model" if find((wn, i)) in roots else "undriven"
            n["in_model" if st == "in-model" else "undriven"] += 1
            if st == "undriven":
                if run and run[3] == i + 1:
                    run[3] = i
                else:
                    run = [kind, name, i, i, "undriven"]
                    free.append(run)
            else:
                run = None
        if any(f[1] == name and f[4] == "undriven" for f in free):
            names["undriven"].append(name)
    with open(out, "w") as fh:
        fh.write(f"# bits of the state list not in the proof model {model} (model_state.py)\n")
        for f in free:
            fh.write("\t".join(str(x) for x in f) + "\n")
    print(f"MODELSTATE entries={len(entries)} bits={n['bits']} in_model={n['in_model']} undriven={n['undriven']} "
          f"absent={n['absent']} memory={n['memory']}")
    for k in ("undriven", "absent"):
        print(f"MODELSTATE {k} ({len(names[k])}): {' '.join(names[k])}")
    print("MODELSTATE OK")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
