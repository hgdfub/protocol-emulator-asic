#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Machine-made gate-level netlist mutations for the probe's GL negative control (plan 7.3-3).

Each mutant changes one macro connection in tt_submission/<top>.v; the GL cocotb suite must go
red on every mutant (env/p0/run-probe.sh step glneg), after it went green on the original.

  m1_rec_sram_addr1_bridged_to_addr0  core.rec_sram A_ADDR[1] connected to the A_ADDR[0] net
  m2_prog_sram_1_dout0_stuck0         core.prog_sram_1 A_DOUT[0] disconnected (fresh wire), its
                                      former net tied to 1'b0

Deviation from the plan's wording ("swap two A_ADDR lines"): a swap of two address bits is an
equivalent mutant at the pins (the macro is always read and written through the same permuted
address, and nothing preloads it), so it cannot turn any test red; a bridge makes two addresses
alias and can. The RTL analogues of both mutants were checked red first
(docs/plans/p0-sram-probe-tdd/rtl-mutants-v2.txt: REC_ADDR_BRIDGE, DOUT1_BIT0).

Netlist format handled: OpenSTA VerilogWriter (OpenSTA 857316ff, pinned by OpenROAD dcf36133):
" <cell> <inst> (.PIN(net),\\n    .BUS({msb,\\n    ...,\\n    lsb}),...);", escaped names
"\\core.rec_sram ", bus bits "\\core.a3 [8]", unconnected bus bits "_NCn". A bus connection is a
Verilog concatenation, so its first element is the port's most significant bit.
Usage: mutate_netlist.py --in <netlist.v> --out-dir <dir>. Exit 1 if any mutant cannot be made.
Python standard library only."""
import argparse
import difflib
import os
import re
import sys
from collections import namedtuple


class MutationError(Exception):
    pass


Mutation = namedtuple("Mutation", "name inst port width bit kind src_bit open_wire")
MUTATIONS = [
    Mutation("m1_rec_sram_addr1_bridged_to_addr0", "core.rec_sram", "A_ADDR", 9, 1, "bridge", 0, None),
    Mutation("m2_prog_sram_1_dout0_stuck0", "core.prog_sram_1", "A_DOUT", 16, 0, "stuck0", None,
             "mut_prog_sram_1_dout0_open"),
]

Instance = namedtuple("Instance", "cell name start open_paren end")   # end = index after ");"


class Connection:
    def __init__(self, port, start, end, elements):
        self.port = port
        self.start = start          # index of "{"
        self.end = end              # index after "}"
        self.elements = elements    # stripped element texts, MSB first

    def bit(self, b):
        return self.elements[len(self.elements) - 1 - b]


def _skip_escaped(text, i):
    """text[i] == '\\': return the index of the whitespace that ends the escaped identifier."""
    j = i + 1
    while j < len(text) and not text[j].isspace():
        j += 1
    return j


def _match_paren(text, i, open_ch="(", close_ch=")"):
    """text[i] == open_ch: index of the matching close_ch, skipping escaped identifiers."""
    depth = 0
    j = i
    while j < len(text):
        c = text[j]
        if c == "\\":
            j = _skip_escaped(text, j)
            continue
        if c == open_ch:
            depth += 1
        elif c == close_ch:
            depth -= 1
            if depth == 0:
                return j
        j += 1
    raise MutationError(f"unbalanced {open_ch}{close_ch} from offset {i}")


def _norm(elem):
    e = elem.strip()
    if re.search(r"\\\S+$", e):          # ends with an escaped identifier: keep its terminator
        e += " "
    return e


def _decode(name):
    return name[1:].rstrip() if name.startswith("\\") else name


HEADER = re.compile(r"^[ \t]*([A-Za-z_][\w$]*)[ \t]+(\\\S+[ \t]|[A-Za-z_][\w$]*)[ \t]*\(", re.M)


def find_instance(text, name):
    hits = []
    for m in HEADER.finditer(text):
        if m.group(1) in ("module", "input", "output", "inout", "wire", "assign"):
            continue
        if _decode(m.group(2)) == name:
            op = m.end() - 1
            close = _match_paren(text, op)
            if not text.startswith(";", close + 1):
                raise MutationError(f"instance {name}: no ';' after its port list")
            hits.append(Instance(m.group(1), name, m.start(), op, close + 2))
    if len(hits) != 1:
        raise MutationError(f"instance {name}: found {len(hits)} times, expected 1")
    return hits[0]


def port_connection(text, inst, port):
    body = text[inst.open_paren:inst.end]
    idx = [m.start() for m in re.finditer(r"\.%s\s*\(" % re.escape(port), body)]
    if len(idx) != 1:
        raise MutationError(f"{inst.name}: port .{port}( found {len(idx)} times")
    p = inst.open_paren + idx[0] + body[idx[0]:].index("(")
    close = _match_paren(text, p)
    expr = text[p + 1:close]
    lead = len(expr) - len(expr.lstrip())
    if not expr.strip().startswith("{"):
        raise MutationError(f"{inst.name}.{port}: connection is not a concatenation: {expr.strip()!r}")
    b0 = p + 1 + lead
    b1 = _match_paren(text, b0, "{", "}")
    inner = text[b0 + 1:b1]
    elems, cur, j = [], [], 0
    while j < len(inner):
        c = inner[j]
        if c == "\\":
            k = _skip_escaped(inner, j)
            cur.append(inner[j:k + 1] if k < len(inner) else inner[j:k])
            j = k + 1
            continue
        if c == ",":
            elems.append("".join(cur))
            cur = []
        else:
            cur.append(c)
        j += 1
    elems.append("".join(cur))
    return Connection(port, b0, b1 + 1, [_norm(e) for e in elems])


def _rebuild(conn, elements):
    return "{" + ",\n    ".join(elements) + "}"


def apply(text, m):
    inst = find_instance(text, m.inst)
    conn = port_connection(text, inst, m.port)
    if len(conn.elements) != m.width:
        raise MutationError(f"{m.inst}.{m.port}: {len(conn.elements)} bits, expected {m.width}")
    pos = m.width - 1 - m.bit
    old = conn.bit(m.bit)
    if re.fullmatch(r"_NC\d+", old.strip()) or not old.strip():
        raise MutationError(f"{m.inst}.{m.port}[{m.bit}] is unconnected ({old!r})")
    elems = list(conn.elements)
    if m.kind == "bridge":
        new = conn.bit(m.src_bit)
        if new.strip() == old.strip():
            raise MutationError(f"{m.inst}.{m.port}[{m.bit}] already on the [{m.src_bit}] net")
        elems[pos] = new
        out = text[:conn.start] + _rebuild(conn, elems) + text[conn.end:]
        desc = f"{m.name}: {m.inst} {m.port}[{m.bit}] {old.strip()} -> {new.strip()} (net of {m.port}[{m.src_bit}])"
    elif m.kind == "stuck0":
        elems[pos] = m.open_wire
        out = text[:conn.start] + _rebuild(conn, elems) + text[conn.end:]
        hdr = re.search(r"^module\b[^;]*?\);\n", out, re.M | re.S)
        if not hdr:
            raise MutationError("no module header")
        out = out[:hdr.end()] + f" wire {m.open_wire};\n" + out[hdr.end():]
        k = out.rindex("endmodule")
        out = out[:k] + f" assign {old} = 1'b0;\n" + out[k:]   # old keeps an escaped name's space
        desc = (f"{m.name}: {m.inst} {m.port}[{m.bit}] disconnected from {old.strip()} "
                f"(now drives {m.open_wire}); {old.strip()} tied to 1'b0")
    else:
        raise MutationError(f"unknown mutation kind {m.kind}")
    return out, desc


def changed_lines(a, b):
    """(removed, added) line counts between two texts."""
    rem = add = 0
    for line in difflib.unified_diff(a.splitlines(), b.splitlines(), lineterm="", n=0):
        if line.startswith("---") or line.startswith("+++") or line.startswith("@@"):
            continue
        if line.startswith("-"):
            rem += 1
        elif line.startswith("+"):
            add += 1
    return rem, add


EXPECTED_CHANGES = {"bridge": (1, 1), "stuck0": (1, 3)}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--in", dest="src", required=True)
    ap.add_argument("--out-dir", required=True)
    a = ap.parse_args(argv)
    with open(a.src, encoding="utf-8") as f:
        text = f.read()
    report, rc, outs = [f"# mutate_netlist.py on {a.src}\n"], 0, {}
    for m in MUTATIONS:
        try:
            out, desc = apply(text, m)
            ch = changed_lines(text, out)
            if ch != EXPECTED_CHANGES[m.kind]:
                raise MutationError(f"{m.name}: diff has {ch} (removed, added) lines, expected {EXPECTED_CHANGES[m.kind]}")
        except MutationError as e:
            print(f"{m.name}: NOT APPLIED: {e}")
            report.append(f"{m.name}: NOT APPLIED: {e}\n")
            rc = 1
            continue
        outs[m.name] = out
        print(desc)
        report.append(desc + "\n")
        report += difflib.unified_diff(text.splitlines(keepends=True), out.splitlines(keepends=True),
                                       fromfile=os.path.basename(a.src), tofile=m.name + ".v", n=2)
    if rc == 0:
        os.makedirs(a.out_dir, exist_ok=True)
        for name, out in outs.items():
            with open(os.path.join(a.out_dir, name + ".v"), "w", encoding="utf-8") as f:
                f.write(out)
        with open(os.path.join(a.out_dir, "mutations.txt"), "w", encoding="utf-8") as f:
            f.writelines(report)
        print(f"wrote {len(outs)} mutants to {a.out_dir}")
    return rc


if __name__ == "__main__":
    sys.exit(main())
