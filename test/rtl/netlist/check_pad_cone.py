#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Pad-cone check of the generated product Verilog (W7-R3, role 甲, 2026-12-13; hw/README.md section 4 and 25.2;
owner rulings Q18/Q19 of docs/plans/w7-r3/DISPATCH.md). Standard library only.
usage: check_pad_cone.py CORE.v
  CORE.v  the generated core (tt/src/protoemu_chip.v or a planted copy): one flat module protoemu_chip (RD-76)
The combinational cone of an output port is every net reached from it backwards through `assign` statements; it
stops at registers, input ports and macro outputs (nets no `assign` drives). Requirements (each failure is one line
"PADCONE FAIL <reason>"):
  - the cones of uo_out, uio_out and uio_oe contain no net named *_sink or *_tie0 (the skeleton sink of section 4,
    u_boundary$boundary_sink / u_boundary$boundary_tie0, is not ORed into any pad output);
  - no `assign` in those cones ANDs a term with the constant 0 (`x & gnd`, `gnd & x`, `x & N'b0…`, with
    `assign gnd = 1'b0;`): no unfoldable `x & 0` term reaches a pad;
  - the readback stages stay in the netlist (isa §3.11.1, §3.11.3 L2217-2219): `reg` u_boundary$chip_rbv1,
    chip_rbv2, chip_rbe1, chip_rbe2 are declared;
  - size bounds: the file at most 64 MiB, at most 4,000,000 statements, the cone walk at most 1,000,000 nets (a bound
    reached is a failure).
exit 0 + last line "PADCONE PASS ..." when every requirement holds, 1 + last line "PADCONE FAIL ..." otherwise,
2 = usage."""
import os
import re
import sys

MAX_BYTES = 64 << 20
MAX_STMTS = 4_000_000
MAX_CONE = 1_000_000
PADS = ("uo_out", "uio_out", "uio_oe")
READBACK = ("u_boundary$chip_rbv1", "u_boundary$chip_rbv2", "u_boundary$chip_rbe1", "u_boundary$chip_rbe2")

LIT = re.compile(r"\d*\s*'\s*[sS]?[bBoOdDhH]\s*[0-9a-fA-F_xXzZ]+")
IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_$]*")
ZERO = r"(?:gnd|\d*'[bBhH]0+)(?![0-9A-Za-z_$])"
AND_ZERO = re.compile(r"(?<!&)&\s*" + ZERO + r"|(?<![0-9A-Za-z_$'])" + ZERO + r"\s*&(?!&)")
ASSIGN = re.compile(r"^\s*assign\s+([A-Za-z_][A-Za-z0-9_$]*)\s*=\s*(.*)$", re.S)
REG = re.compile(r"^\s*reg\s+(?:\[[^\]]*\]\s*)?([A-Za-z_][A-Za-z0-9_$]*)\s*$")


def main(argv):
    if len(argv) != 2 or argv[1].startswith("-"):
        print(__doc__, file=sys.stderr)
        return 2
    path = argv[1]
    try:
        size = os.path.getsize(path)
    except OSError as e:
        print(f"PADCONE FAIL cannot read {path}: {e}")
        return 1
    fails = []
    if size > MAX_BYTES:
        print(f"PADCONE FAIL {path} is {size} bytes, above the bound {MAX_BYTES}")
        return 1
    with open(path, encoding="utf-8", errors="replace") as f:
        text = f.read()
    text = re.sub(r"//[^\n]*", "", text)
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    text = re.sub(r"\(\*.*?\*\)", "", text, flags=re.S)
    mods = re.findall(r"^\s*module\s+([A-Za-z_][A-Za-z0-9_$]*)", text, flags=re.M)
    if mods != ["protoemu_chip"]:
        fails.append(f"modules {mods}, expected exactly one, protoemu_chip")
    stmts = text.split(";")
    if len(stmts) > MAX_STMTS:
        print(f"PADCONE FAIL {len(stmts)} statements, above the bound {MAX_STMTS}")
        return 1
    drv = {}
    regs = set()
    for s in stmts:
        m = ASSIGN.match(s)
        if m:
            if m.group(1) in drv:
                fails.append(f"net {m.group(1)} assigned twice")
            drv[m.group(1)] = m.group(2)
            continue
        m = REG.match(s)
        if m:
            regs.add(m.group(1))
    if drv.get("gnd", "").strip() != "1'b0":
        fails.append("no 'assign gnd = 1'b0;'")
    for p in PADS:
        if p not in drv:
            fails.append(f"output {p} is not driven by an assign")
    seen = set()
    stack = [p for p in PADS if p in drv]
    zero_terms = []
    sinks = set()
    while stack:
        n = stack.pop()
        if n in seen:
            continue
        seen.add(n)
        if len(seen) > MAX_CONE:
            fails.append(f"cone walk reached the bound of {MAX_CONE} nets")
            break
        if re.search(r"(_sink|_tie0)$", n):
            sinks.add(n)
        rhs = drv.get(n)
        if rhs is None or n in regs:
            continue
        if AND_ZERO.search(rhs):
            zero_terms.append(f"{n} = {' '.join(rhs.split())[:120]}")
        for x in IDENT.findall(LIT.sub(" ", rhs)):
            if x not in seen:
                stack.append(x)
    for s in sorted(sinks):
        fails.append(f"pad cone contains the sink net {s}")
    for z in zero_terms[:20]:
        fails.append(f"pad cone contains an x & 0 term: {z}")
    if len(zero_terms) > 20:
        fails.append(f"... {len(zero_terms) - 20} more x & 0 terms in the pad cone")
    for r in READBACK:
        if r not in regs:
            fails.append(f"readback stage {r} is not a reg of the netlist")
    for f_ in fails:
        print(f"PADCONE FAIL {f_}")
    if fails:
        print(f"PADCONE FAIL {len(fails)} failure(s); cone {len(seen)} nets of {len(drv)} assigns; "
              f"sinks {len(sinks)}, x & 0 terms {len(zero_terms)}")
        return 1
    print(f"PADCONE PASS {path}: cone of uo_out, uio_out, uio_oe {len(seen)} nets of {len(drv)} assigns, "
          f"no *_sink / *_tie0 net, no x & 0 term; readback stages {' '.join(r.split('$')[1] for r in READBACK)} "
          f"present; {len(regs)} regs")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
