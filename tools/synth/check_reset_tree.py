#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Product reset-tree check on a synthesised gate netlist (W4-K step K2, 2026-11-21; design v1 3.9 and 3.5 T6,
isa 3.9). The contract, written before this code, is tools/synth/check_reset_tree.md (section Contract); this file is
the spike's probe/hardcaml-spike/tools/check_reset_tree.py (review M4) with the product changes: rule R5 (not
vacuous; --expect-flops), the default top tt_um_hgdfub_protoemu. Input: yosys write_json of the flattened top, and
the standard-cell liberty.

Rules (a violation of any is a FAIL; all are reported):
  R0 every cell is a liberty cell or an allowed blackbox (--blackbox, e.g. the SRAM macros, which
     have no reset by design, v1 3.9: scrubbed after reset); unmapped yosys cells ($...) fail,
     except $scopeinfo with no connections (the hierarchy annotation yosys flatten leaves);
  R1 every sequential cell is a flip-flop (liberty ff group; latches fail) with an asynchronous
     clear pin (T6: "a RESET_B type"); an asynchronous preset, if the cell has one, must be tied
     to its inactive constant;
  R2 the synchroniser: among the flops whose clear is driven by the rst_n port (through buffers
     only), a first stage takes a constant 1 on D, a second stage takes the first stage's Q on D
     (through buffers only); both are clocked from the clk port;
  R3 every other flop has its clear driven by the second stage's Q (= rst_sync; buffers allowed,
     nothing else: no inverter, no gate, no constant, no other port, no other flop, not rst_n);
  R4 rst_n reaches nothing but the two stages' clear pins (it must not bypass the synchroniser into any
     other flop's clear, and must not feed logic, a macro or an output); rst_sync may feed logic (R+C);
  R5 at least one flop other than the two stages is cleared by rst_sync; with --expect-flops N the
     netlist has exactly N flip-flops.
"Through buffers": a cell whose only output function is its only input (buf_*, dlygate*); the
check follows chains of them. Pin directions and functions come from the liberty (top-level pins
of each cell; test_cell groups are ignored) or, for blackboxes, from the netlist's module view.
usage: check_reset_tree.py NETLIST.json --liberty LIB [--top NAME] [--rst-port rst_n]
                           [--clk-port clk] [--blackbox CELLTYPE ...] [--expect-flops N]
exit 0 = OK, 1 = FAIL, 2 = usage / unreadable input. Only the Python standard library is used."""
import argparse
import json
import re
import sys


# ---------------------------------------------------------------- liberty

class Cell:
    def __init__(self, name):
        self.name = name
        self.pins = {}        # pin -> 'input' | 'output' | 'inout'
        self.functions = {}   # output pin -> function string
        self.seq = None       # None | 'ff' | 'latch'
        self.clear = None     # (pin, active_low) | None
        self.preset = None    # (pin, active_low) | None
        self.is_buffer = False
        self.const = None     # '0' | '1' for tie cells

    def finish(self):
        ins = [p for p, d in self.pins.items() if d == "input"]
        outs = [p for p, d in self.pins.items() if d == "output"]
        if len(ins) == 1 and len(outs) == 1 and self.seq is None:
            self.is_buffer = self.functions.get(outs[0], "").replace(" ", "") == ins[0]
        if not ins and len(outs) == 1 and self.functions.get(outs[0]) in ("0", "1"):
            self.const = self.functions[outs[0]]


class Lib:
    def __init__(self):
        self.cells = {}


LIB_TOKEN = re.compile(r'"(?:[^"\\]|\\.)*"|[A-Za-z0-9_.!&|*+\'\-\[\]]+|[(){}:;,]')


def _tokens(text):
    text = re.sub(r"/\*.*?\*/", " ", text, flags=re.S)
    text = re.sub(r"\\\s*\n", " ", text)
    return LIB_TOKEN.findall(text)


def _pin_expr(v):
    """'!RESET_B' -> ('RESET_B', True); 'RESET' -> ('RESET', False); else None."""
    v = v.strip().strip('"').replace(" ", "")
    m = re.fullmatch(r"(!?)([A-Za-z_][A-Za-z0-9_]*)('?)", v)
    if not m:
        return None
    return m.group(2), bool(m.group(1)) != bool(m.group(3))


def load_liberty(text):
    """Parse the groups we need: top-level cell groups, their direct pin groups (direction,
    function) and direct ff/latch groups (clear, preset). Nested groups are skipped."""
    toks = _tokens(text)
    lib = Lib()
    i = 0
    n = len(toks)

    def group_end(j):
        """toks[j] == '{' -> index after the matching '}'."""
        depth = 0
        while j < n:
            if toks[j] == "{":
                depth += 1
            elif toks[j] == "}":
                depth -= 1
                if depth == 0:
                    return j + 1
            j += 1
        return j

    def header(j):
        """toks[j] = name, toks[j+1] = '(' -> (args, index after ')')."""
        k = j + 2
        args = []
        while k < n and toks[k] != ")":
            if toks[k] != ",":
                args.append(toks[k].strip('"'))
            k += 1
        return args, k + 1

    def attrs_and_groups(j, end):
        """Direct children of a group body toks[j:end): yields ('attr', name, value) and
        ('group', name, args, body_start, body_end)."""
        while j < end:
            t = toks[j]
            if t == "}":
                j += 1
                continue
            if t == "{":                          # K3 (RT10): an anonymous block is a nested group: skipped
                j = group_end(j)
                continue
            if j + 1 < end and toks[j + 1] == "{":   # K3 (RT10): a group without an argument list (`test_cell {`)
                e = group_end(j + 1)
                yield ("group", t, [], j + 2, e - 1)
                j = e
                continue
            if j + 1 < end and toks[j + 1] == ":":
                k = j + 2
                val = []
                while k < end and toks[k] != ";":
                    val.append(toks[k])
                    k += 1
                yield ("attr", t, " ".join(val).strip('"'))
                j = k + 1
            elif j + 1 < end and toks[j + 1] == "(":
                args, k = header(j)
                if k < end and toks[k] == "{":
                    e = group_end(k)
                    yield ("group", t, args, k + 1, e - 1)
                    j = e
                else:
                    j = k + 1 if k < end and toks[k] == ";" else k
            else:
                j += 1

    # find the library group, then its cells
    while i < n and not (toks[i] == "library" and i + 1 < n and toks[i + 1] == "("):
        i += 1
    if i >= n:
        return lib
    _, k = header(i)
    end = group_end(k)
    for item in attrs_and_groups(k + 1, end - 1):
        if item[0] != "group" or item[1] != "cell" or not item[2]:
            continue
        cell = Cell(item[2][0])
        for sub in attrs_and_groups(item[3], item[4]):
            if sub[0] != "group":
                continue
            if sub[1] == "pin":
                d = f = None
                for a in attrs_and_groups(sub[3], sub[4]):
                    if a[0] == "attr" and a[1] == "direction":
                        d = a[2].strip('"')
                    elif a[0] == "attr" and a[1] == "function":
                        f = a[2].strip('"')
                for pname in sub[2]:
                    if d:
                        cell.pins[pname] = d
                    if f is not None:
                        cell.functions[pname] = f
            elif sub[1] in ("ff", "latch"):
                cell.seq = sub[1]
                for a in attrs_and_groups(sub[3], sub[4]):
                    if a[0] == "attr" and a[1] == "clear":
                        cell.clear = _pin_expr(a[2])
                    elif a[0] == "attr" and a[1] == "preset":
                        cell.preset = _pin_expr(a[2])
        cell.finish()
        lib.cells[cell.name] = cell
    return lib


# ---------------------------------------------------------------- netlist

def check(netlist, lib, top, rst_port="rst_n", clk_port="clk", blackboxes=(), expect_flops=None):
    """Return (problems, report lines)."""
    problems, report = [], []
    mods = netlist.get("modules", {})
    if top not in mods:
        return [f"top module {top!r} not in the netlist"], report
    m = mods[top]
    ports = m.get("ports", {})
    cells = m.get("cells", {})

    def pin_dirs(cname, c):
        t = c["type"]
        if t in lib.cells:
            return lib.cells[t].pins
        if t in blackboxes:
            if c.get("port_directions"):
                return c["port_directions"]
            bb = mods.get(t, {}).get("ports", {})
            return {p: v["direction"] for p, v in bb.items()}
        return None

    # R0 + driver/sink maps
    driver = {}   # bit -> ('port', name, idx) | ('cell', cname, pin)
    sinks = {}    # bit -> [(cname, pin)]
    for pname, p in ports.items():
        if p["direction"] == "input":
            for k, b in enumerate(p["bits"]):
                driver[b] = ("port", pname, k)
    scopeinfo = [n for n, c in cells.items() if c["type"] == "$scopeinfo" and not c.get("connections")]
    cells = {n: c for n, c in cells.items() if n not in scopeinfo}
    # readable names: the Q net of a flop (yosys names the cells $auto$...)
    netname = {}
    for nm, nn in sorted(m.get("netnames", {}).items(), key=lambda kv: ("$" in kv[0], kv[0])):
        for k, b in enumerate(nn.get("bits", [])):
            if not isinstance(b, str) and b not in netname:
                netname[b] = nm + (f"[{k}]" if len(nn["bits"]) > 1 else "")
    for cname, c in sorted(cells.items()):
        dirs = pin_dirs(cname, c)
        if dirs is None:
            kind = "unmapped yosys cell" if c["type"].startswith("$") else "unknown cell type"
            problems.append(f"R0 {cname}: {kind} {c['type']} (not in the liberty, not an allowed blackbox)")
            continue
        for pin, bits in c["connections"].items():
            d = dirs.get(pin)
            for b in bits:
                if isinstance(b, str):
                    continue
                if d == "output":
                    driver[b] = ("cell", cname, pin)
                elif d == "input":
                    sinks.setdefault(b, []).append((cname, pin))
                else:
                    problems.append(f"R0 {cname}: pin {pin} of {c['type']} has direction {d!r}")

    def root(bit):
        """Follow buffers backwards: -> (('const', v) | ('port', n, k) | ('cell', c, pin) | ('undriven',), [buffers])."""
        path = []
        for _ in range(10000):
            if isinstance(bit, str):
                return ("const", bit), path
            d = driver.get(bit)
            if d is None:
                return ("undriven",), path
            if d[0] == "cell":
                t = lib.cells.get(cells[d[1]]["type"])
                if t is not None and t.const is not None:
                    return ("const", t.const), path + [d[1]]
                if t is not None and t.is_buffer:
                    path.append(d[1])
                    inp = next(p for p, dd in t.pins.items() if dd == "input")
                    bit = cells[d[1]]["connections"][inp][0]
                    continue
            return d, path
        return ("loop",), path

    def conn(cname, pin):
        bits = cells[cname]["connections"].get(pin)
        return bits[0] if bits else None

    def describe(r):
        if r[0] == "const":
            return f"constant {r[1]}"
        if r[0] == "port":
            return f"port {r[1]}" + (f"[{r[2]}]" if len(ports[r[1]]["bits"]) > 1 else "")
        if r[0] == "cell":
            return f"{cells[r[1]]['type']} {r[1]}.{r[2]}"
        return r[0]

    # R1: sequential cells
    flops = []
    for cname, c in sorted(cells.items()):
        t = lib.cells.get(c["type"])
        if t is None or t.seq is None:
            continue
        if t.seq == "latch":
            problems.append(f"R1 {cname}: {c['type']} is a latch (flip-flops only)")
            continue
        if t.clear is None:
            problems.append(f"R1 {cname}: {c['type']} has no asynchronous clear (T6: every flop a RESET_B type)")
            continue
        if not t.clear[1]:
            problems.append(f"R1 {cname}: {c['type']} has an active-high clear {t.clear[0]} (this check expects RESET_B style)")
            continue
        if t.preset is not None:
            r, _ = root(conn(cname, t.preset[0]))
            inactive = "1" if t.preset[1] else "0"
            if r != ("const", inactive):
                problems.append(f"R1 {cname}: asynchronous preset {t.preset[0]} driven by {describe(r)}, must be tied to {inactive}")
        flops.append(cname)

    rst_bits = ports.get(rst_port, {}).get("bits", [])
    if len(rst_bits) != 1:
        return problems + [f"R2 no 1-bit input port {rst_port!r} in {top}"], report
    rst_bit = rst_bits[0]

    def clear_root(f):
        t = lib.cells[cells[f]["type"]]
        return root(conn(f, t.clear[0]))

    def q_pin(f):
        t = lib.cells[cells[f]["type"]]
        return next((p for p, fn in t.functions.items() if t.pins.get(p) == "output" and fn.replace(" ", "") == "IQ"), None)

    def label(f):
        q = q_pin(f) if cells.get(f, {}).get("type") in lib.cells else None
        b = conn(f, q) if q else None
        return f"{f} (Q net {netname[b]})" if b in netname else f

    by_rst = [f for f in flops if clear_root(f)[0] == ("port", rst_port, 0)]
    # R2: the synchroniser
    first = [f for f in by_rst if root(conn(f, "D"))[0] == ("const", "1")]

    def feeds(f):   # flops cleared by rst_n whose D comes from f's Q (buffers allowed)
        return [g for g in by_rst if g != f and q_pin(f) and root(conn(g, "D"))[0] == ("cell", f, q_pin(f))]

    chained = [f for f in first if feeds(f)]
    stage1 = chained[0] if len(chained) == 1 else (first[0] if first and not chained else None)
    stage2 = None
    if stage1 is not None:
        second = feeds(stage1)
        stage2 = second[0] if len(second) == 1 else None
    if stage1 is None:
        problems.append(f"R2 synchroniser first stage not found: {len(first)} flop(s) cleared by {rst_port} take a constant 1 on D "
                        f"(flops cleared by {rst_port}: {', '.join(by_rst) or 'none'})")
    elif stage2 is None:
        problems.append(f"R2 synchroniser second stage not found: no single flop cleared by {rst_port} takes {stage1}'s Q on D "
                        f"(flops cleared by {rst_port}: {', '.join(by_rst)})")
    for f in (stage1, stage2):
        if f is not None:
            r, _ = root(conn(f, "CLK"))
            if r != ("port", clk_port, 0):
                problems.append(f"R2 synchroniser stage {f} is clocked by {describe(r)}, not the {clk_port} port")
    sync_set = {stage1, stage2} - {None}
    for f in by_rst:
        if f not in sync_set:
            problems.append(f"R3 {label(f)}: clear driven by the {rst_port} port directly (bypasses the synchroniser)")
    # R3: every other flop from rst_sync
    rst_sync = ("cell", stage2, q_pin(stage2)) if stage2 is not None else None
    via_buf = on_sync = 0
    for f in flops:
        if f in sync_set or f in by_rst:
            continue
        r, path = clear_root(f)
        if rst_sync is not None and r == rst_sync:
            via_buf += bool(path)
            on_sync += 1
            continue
        where = describe(r)
        if r[0] == "const":
            problems.append(f"R3 {label(f)}: clear {lib.cells[cells[f]['type']].clear[0]} tied to {where} (never reset)")
        else:
            problems.append(f"R3 {label(f)}: clear driven by {where}, not by the synchroniser output"
                            + (f" (through {', '.join(path)})" if path else ""))
    # R5: not vacuous; the flop count
    if on_sync == 0:
        problems.append(f"R5 no flop other than the synchroniser is cleared by rst_sync (the check would be vacuous)")
    n_ff = sum(1 for c in cells.values() if c["type"] in lib.cells and lib.cells[c["type"]].seq == "ff")
    if expect_flops is not None and n_ff != expect_flops:
        problems.append(f"R5 the netlist has {n_ff} flip-flops, expected {expect_flops}")
    # R4: rst_n fan-out
    frontier, seen, leaves = [rst_bit], set(), []
    while frontier:
        b = frontier.pop()
        if b in seen:
            continue
        seen.add(b)
        for cname, pin in sinks.get(b, []):
            t = lib.cells.get(cells[cname]["type"])
            if t is not None and t.is_buffer:
                out = next(p for p, dd in t.pins.items() if dd == "output")
                frontier.extend(x for x in cells[cname]["connections"][out] if not isinstance(x, str))
            else:
                leaves.append((cname, pin))
        for pname, p in ports.items():
            if p["direction"] == "output" and b in p["bits"]:
                leaves.append(("<port>", pname))
    for cname, pin in sorted(leaves):
        t = lib.cells.get(cells[cname]["type"]) if cname in cells else None
        on_clear = cname in by_rst and t is not None and t.clear is not None and pin == t.clear[0]
        if not on_clear:   # (a clear pin of a flop other than the two stages is reported under R3)
            problems.append(f"R4 {rst_port} reaches {cname}.{pin} (only the synchroniser's clear pins may see it)")
    report.append(f"cells {len(cells)} (+{len(scopeinfo)} $scopeinfo annotations), flip-flops {len(flops)}, "
                  f"flops cleared by {rst_port}: {len(by_rst)}")
    if stage1 and stage2:
        report.append(f"synchroniser: first stage {label(stage1)} {cells[stage1]['type']}, second stage {label(stage2)} "
                      f"{cells[stage2]['type']}; rst_sync = its {q_pin(stage2)}")
        report.append(f"flops cleared by rst_sync: {on_sync} of {len(flops) - len(sync_set)} other flops (through buffers: {via_buf})")
    return problems, report


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("netlist")
    ap.add_argument("--liberty", required=True)
    ap.add_argument("--top", default="tt_um_hgdfub_protoemu")
    ap.add_argument("--rst-port", default="rst_n")
    ap.add_argument("--clk-port", default="clk")
    ap.add_argument("--blackbox", action="append", default=[])
    ap.add_argument("--expect-flops", type=int, default=None)
    a = ap.parse_args(argv)
    try:
        netlist = json.load(open(a.netlist))
        lib = load_liberty(open(a.liberty).read())
    except (OSError, ValueError) as e:
        print(f"check_reset_tree: cannot read input: {e}")
        return 2
    if not lib.cells:
        print(f"check_reset_tree: no cells in liberty {a.liberty}")
        return 2
    problems, report = check(netlist, lib, a.top, a.rst_port, a.clk_port, tuple(a.blackbox), a.expect_flops)
    for line in report:
        print(f"  {line}")
    if problems:
        print(f"RESET TREE FAIL {a.netlist}: {len(problems)} problem(s)")
        for p in problems:
            print(f"  - {p}")
        return 1
    print(f"RESET TREE OK {a.netlist}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
