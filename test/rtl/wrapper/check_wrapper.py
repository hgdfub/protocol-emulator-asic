#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Product wrapper check (design v1 3.7 / G-A; isa 9.2): the hand-written Tiny Tapeout top may only wire
ports, and it must wire them the one right way. Product copy of probe/hardcaml-spike/tools/check_wrapper.py
(the spike file is a P0-3 receipt and stays as it is); changes: the core is protoemu_chip and receives the
full ui_in[7:0] and uio_in[7:0] (isa 9.2), the default core file is protoemu_chip.v.
The accepted syntax, the port contract, the connectivity rules, the core port check, the command line and
the exit codes are written in hw/README.md section 6 (written before this copy was made); that section is
the contract, this docstring only points to it.
Only the Python standard library is used.
usage: check_wrapper.py WRAPPER.v [--core-v CORE.v] [--top NAME] [--core NAME]
  --core-v defaults to protoemu_chip.v next to the wrapper; missing -> usage error (exit 2).
  exit 0 = OK, 1 = rejected, 2 = usage"""
import argparse
import os
import re
import sys

DEFAULT_TOP = "tt_um_hgdfub_protoemu"
DEFAULT_CORE = "protoemu_chip"
DEFAULT_CORE_FILE = "protoemu_chip.v"
TOKEN = re.compile(
    r"""(?P<ws>\s+)
      |(?P<directive>`[A-Za-z_]+)
      |(?P<const>\d*'[sS]?[bBoOdDhH][0-9a-fA-FxXzZ_?]+)
      |(?P<num>\d+)
      |(?P<id>[A-Za-z_][A-Za-z0-9_$]*)
      |(?P<punct>[()\[\]{};:,.=#])
      |(?P<other>\S)""",
    re.X,
)
PORT_DIRS = {"input", "output"}
# hw/README.md 6.2 (W4-A fix): an ID is a Verilog simple identifier that is not a keyword of IEEE 1364-2005
# (Annex B) or IEEE 1800-2017 (Annex B, SystemVerilog); a keyword where a name is expected is rejected naming it
KEYWORDS = frozenset("""
always and assign automatic begin buf bufif0 bufif1 case casex casez cell cmos config deassign default defparam
design disable edge else end endcase endconfig endfunction endgenerate endmodule endprimitive endspecify endtable
endtask event for force forever fork function generate genvar highz0 highz1 if ifnone incdir include initial inout
input instance integer join large liblist library localparam macromodule medium module nand negedge nmos nor
noshowcancelled not notif0 notif1 or output parameter pmos posedge primitive pull0 pull1 pulldown pullup
pulsestyle_ondetect pulsestyle_onevent rcmos real realtime reg release repeat rnmos rpmos rtran rtranif0 rtranif1
scalared showcancelled signed small specify specparam strong0 strong1 supply0 supply1 table task time tran tranif0
tranif1 tri tri0 tri1 triand trior trireg unsigned use uwire vectored wait wand weak0 weak1 while wire wor xnor xor
accept_on alias always_comb always_ff always_latch assert assume before bind bins binsof bit break byte chandle
checker class clocking const constraint context continue cover covergroup coverpoint cross dist do endchecker
endclass endclocking endgroup endinterface endpackage endprogram endproperty endsequence enum eventually expect
export extends extern final first_match foreach forkjoin global iff ignore_bins illegal_bins implements implies
import inside int interconnect interface intersect join_any join_none let local logic longint matches modport
nettype new nexttime null package packed priority program property protected pure rand randc randcase randsequence
ref reject_on restrict return s_always s_eventually s_nexttime s_until s_until_with sequence shortint shortreal
soft solve static string strong struct super sync_accept_on sync_reject_on tagged this throughout timeprecision
timeunit type typedef union unique unique0 until until_with untyped var virtual void wait_order weak wildcard with
within
""".split())
CORE_INSTANCE = "core"   # hw/README.md 6.2: the MACROS keys are core.prog_sram_0 ... core.rec_sram (isa 9.2)
# the Tiny Tapeout port contract (tt-support-tools project.py check_ports, required_ports)
TT_PORTS = {"clk": ("input", 1), "ena": ("input", 1), "rst_n": ("input", 1), "ui_in": ("input", 8),
            "uio_in": ("input", 8), "uio_oe": ("output", 8), "uio_out": ("output", 8), "uo_out": ("output", 8)}
# the wrapper's connection contract with the core: core port -> (direction, [TT port bit per core
# bit, index 0 = LSB]). Inputs: the TT input bit that must drive it; outputs: the TT output bit it
# must drive. The TT input bit that appears nowhere here (ena) must reach no core port (isa 9.2).
CONTRACT = {
    "clk": ("input", [("clk", 0)]),
    "rst_n": ("input", [("rst_n", 0)]),
    "ui_in": ("input", [("ui_in", k) for k in range(8)]),
    "uio_in": ("input", [("uio_in", k) for k in range(8)]),
    "uo_out": ("output", [("uo_out", k) for k in range(8)]),
    "uio_out": ("output", [("uio_out", k) for k in range(8)]),
    "uio_oe": ("output", [("uio_oe", k) for k in range(8)]),
}


class Reject(Exception):
    pass


def strip_comments(text):
    # keep newlines so line numbers stay right
    def blank(m):
        return re.sub(r"[^\n]", " ", m.group(0))
    text = re.sub(r"/\*.*?\*/", blank, text, flags=re.S)
    return re.sub(r"//[^\n]*", blank, text)


def tokenize(text):
    toks, line = [], 1
    pos = 0
    while pos < len(text):
        m = TOKEN.match(text, pos)
        kind = m.lastgroup
        val = m.group(0)
        if kind == "id" and val in KEYWORDS:
            kind = "kw"
        if kind != "ws":
            toks.append((kind, val, line))
        line += val.count("\n")
        pos = m.end()
    return toks


def const_bits(tok, line):
    """Sized constant -> list of ('const', '0'|'1'|'x'|'z'), MSB first."""
    m = re.fullmatch(r"(\d*)'[sS]?([bBoOdDhH])([0-9a-fA-FxXzZ_?]+)", tok)
    if not m.group(1):
        raise Reject(f"line {line}: unsized constant {tok!r} not allowed (width must be explicit)")
    width = int(m.group(1))
    base = {"b": 2, "o": 8, "d": 10, "h": 16}[m.group(2).lower()]
    digits = m.group(3).replace("_", "").lower()
    if base == 10:
        if not digits.isdigit():
            raise Reject(f"line {line}: constant {tok!r} not allowed")
        bits = bin(int(digits))[2:]
    else:
        per = {2: 1, 8: 3, 16: 4}[base]
        bits = ""
        for d in digits:
            if d in "xz?":
                bits += ("z" if d == "?" else d) * per
            else:
                bits += format(int(d, base), f"0{per}b")
    bits = bits[-width:].rjust(width, "0") if len(bits) >= width else bits.rjust(width, "0")
    return [("const", b) for b in bits]


class Parser:
    def __init__(self, toks, lines, core, known=None):
        # known: every net declared anywhere in the module (a first pass collects them), because
        # Verilog lets a wire be declared after its first use; None = the first pass itself
        self.t, self.i, self.lines, self.core = toks, 0, lines, core
        self.known = known
        self.nets = {}          # name -> (msb, lsb, kind: 'input'|'output'|'wire')
        self.assigns = []       # (line, lhs bits MSB first, rhs bits MSB first)
        self.inst = None        # (line, {port: (line, bits MSB first | None)})
        self.problems = []

    def peek(self, k=0):
        j = self.i + k
        return self.t[j] if j < len(self.t) else ("eof", "<end of file>", self.lines)

    def take(self, want=None, kind=None):
        tok = self.peek()
        if kind == "id" and tok[0] == "kw":
            raise Reject(f"line {tok[2]}: keyword {tok[1]!r} where a name is expected (an ID is not a keyword)")
        if (want is not None and tok[1] != want) or (kind is not None and tok[0] != kind):
            exp = want if want is not None else kind
            raise Reject(f"line {tok[2]}: expected {exp!r}, found {tok[1]!r}")
        self.i += 1
        return tok

    def directive(self):
        kind, val, line = self.take(kind="directive")
        if val == "`default_nettype":
            arg = self.take()[1]     # 'none' (an ID) or 'wire' (a keyword)
            if arg not in ("none", "wire"):
                raise Reject(f"line {line}: `default_nettype {arg} not allowed")
        elif val == "`timescale":
            # `timescale 1ns / 1ps  -> tokens: num id other(/) num id; consume to end of line
            while self.peek()[2] == line and self.peek()[0] != "eof":
                self.i += 1
        else:
            raise Reject(f"line {line}: compiler directive {val} not allowed (could hide logic)")

    def rng(self):
        self.take("[")
        hi = int(self.take(kind="num")[1])
        self.take(":")
        lo = int(self.take(kind="num")[1])
        self.take("]")
        return hi, lo

    def declare(self, name, msb, lsb, kind, line):
        if name in self.nets:
            raise Reject(f"line {line}: {name!r} declared twice")
        self.nets[name] = (msb, lsb, kind)

    def ref(self):
        """-> list of (name, index), MSB first."""
        tok = self.take(kind="id")
        name, line = tok[1], tok[2]
        nets = self.nets if self.known is None else self.known
        if name not in nets:
            if self.known is None:      # first pass: declarations only
                while self.peek()[1] in ("[", ":", "]") or self.peek()[0] == "num":
                    self.i += 1
                return []
            raise Reject(f"line {line}: undeclared net {name!r}")
        msb, lsb, _ = nets[name]
        step = -1 if msb >= lsb else 1
        idx = list(range(msb, lsb + step, step))
        if self.peek()[1] == "[":
            self.take("[")
            hi = int(self.take(kind="num")[1])
            lo = hi
            if self.peek()[1] == ":":
                self.take(":")
                lo = int(self.take(kind="num")[1])
            self.take("]")
            if hi not in idx or lo not in idx:
                raise Reject(f"line {line}: {name}[{hi}:{lo}] outside the declared range [{msb}:{lsb}]")
            s = -1 if hi >= lo else 1
            if s != step and hi != lo:
                raise Reject(f"line {line}: {name}[{hi}:{lo}] reverses the declared bit order")
            idx = list(range(hi, lo + s, s))
        return [(name, k) for k in idx]

    def wexpr(self):
        tok = self.peek()
        if tok[1] == "{":
            self.take("{")
            bits = self.wexpr()
            while self.peek()[1] == ",":
                self.take(",")
                bits += self.wexpr()
            self.take("}")
            return bits
        if tok[0] == "const":
            self.take()
            return const_bits(tok[1], tok[2])
        if tok[0] == "id":
            return self.ref()
        raise Reject(f"line {tok[2]}: {tok[1]!r} not allowed in a wiring expression (no operators)")

    def module(self, top):
        self.take("module")
        ntok = self.take(kind="id")
        name = ntok[1]
        if name != top:
            raise Reject(f"line {ntok[2]}: module {name!r} is not the expected top {top!r}")
        self.take("(")
        ports = {}
        while True:
            d = self.take()      # 'input' / 'output' are keywords; anything else is named below
            if d[1] not in PORT_DIRS:
                raise Reject(f"line {d[2]}: port direction {d[1]!r} not allowed")
            if self.peek()[1] == "wire":
                self.take("wire")
            msb, lsb = self.rng() if self.peek()[1] == "[" else (0, 0)
            pname = self.take(kind="id")[1]
            ports[pname] = (d[1], abs(msb - lsb) + 1)
            self.declare(pname, msb, lsb, d[1], d[2])
            if self.peek()[1] == ",":
                self.take(",")
                continue
            break
        self.take(")")
        if ports != TT_PORTS:
            raise Reject(f"ports {sorted(ports.items())} differ from the Tiny Tapeout contract {sorted(TT_PORTS.items())}")
        for p, (_, w) in TT_PORTS.items():
            if w > 1 and self.nets[p][:2] != (w - 1, 0):
                raise Reject(f"port {p} must be declared [{w - 1}:0]")
        self.take(";")
        instances = 0
        while True:
            tok = self.peek()
            if tok[1] == "endmodule":
                self.take("endmodule")
                if instances != 1:
                    raise Reject(f"line {tok[2]}: 'endmodule' with {instances} instances of {self.core!r} "
                                 "(exactly one is required)")
                return instances
            if tok[1] == "wire":
                self.take("wire")
                msb, lsb = self.rng() if self.peek()[1] == "[" else (0, 0)
                while True:
                    w = self.take(kind="id")
                    self.declare(w[1], msb, lsb, "wire", w[2])
                    if self.peek()[1] != ",":
                        break
                    self.take(",")
                self.take(";")
            elif tok[1] == "assign":
                self.take("assign")
                lhs = self.ref()
                self.take("=")
                rhs = self.wexpr()
                self.take(";")
                if self.known is not None and len(lhs) != len(rhs):
                    raise Reject(f"line {tok[2]}: assign width mismatch ({len(lhs)} bits = {len(rhs)} bits)")
                self.assigns.append((tok[2], lhs, rhs))
            elif tok[0] == "id" and self.peek(1)[0] in ("id", "kw") and self.peek(2)[1] == "(":
                if instances:
                    raise Reject(f"line {tok[2]}: a second instance {tok[1]} {self.peek(1)[1]} "
                                 f"(exactly one instance, of {self.core!r}, is allowed)")
                self.instance()
                instances += 1
            elif tok[0] == "id" and self.peek(1)[1] == "#":
                raise Reject(f"line {tok[2]}: parameter override '#' on an instance of {tok[1]!r} not allowed")
            else:
                raise Reject(f"line {tok[2]}: {tok[1]!r} not allowed in the wrapper (only wire, assign, instances)")

    def instance(self):
        mod = self.take(kind="id")
        if mod[1] != self.core:
            raise Reject(f"line {mod[2]}: instance of {mod[1]!r}; only the core {self.core!r} may be instantiated")
        itok = self.take(kind="id")
        if itok[1] != CORE_INSTANCE:
            raise Reject(f"line {itok[2]}: instance name {itok[1]!r}; the core instance must be named "
                         f"{CORE_INSTANCE!r} (the MACROS keys are core.prog_sram_0 ... core.rec_sram; isa 9.2)")
        self.take("(")
        conns = {}
        while True:
            self.take(".")
            ptok = self.take(kind="id")
            self.take("(")
            bits = None
            if self.peek()[1] != ")":
                bits = self.wexpr()
            self.take(")")
            if ptok[1] in conns:
                raise Reject(f"line {ptok[2]}: core port .{ptok[1]} connected twice")
            conns[ptok[1]] = (ptok[2], bits)
            if self.peek()[1] == ",":
                self.take(",")
                continue
            break
        self.take(")")
        self.take(";")
        self.inst = (mod[2], conns)


def fmt(src):
    if src[0] == "const":
        return f"constant {src[1]}"
    if src[0] == "core":
        return f"core .{src[1]}[{src[2]}]"
    if src[0] == "undriven":
        return f"nothing (undriven {src[1]}[{src[2]}])"
    if src[0] == "loop":
        return f"a combinational alias loop at {src[1]}[{src[2]}]"
    return f"{src[1]}[{src[2]}]"


def connectivity(p):
    """Semantic checks on the parsed wrapper; returns a list of problems."""
    problems = []
    drivers = {}   # (net, idx) -> list of sources: ('port', n, k) | ('bit', n, k) | ('const', v) | ('core', port, k)

    def drive(bit, src, why):
        drivers.setdefault(bit, []).append((src, why))

    for name, (msb, lsb, kind) in p.nets.items():
        if kind == "input":
            for k in range(min(msb, lsb), max(msb, lsb) + 1):
                drive((name, k), ("port", name, k), "TT input port")
    for line, lhs, rhs in p.assigns:
        for l, r in zip(lhs, rhs):
            drive(l, r if r[0] == "const" else ("bit",) + r, f"assign on line {line}")
    line, conns = p.inst
    for port in conns:
        if port not in CONTRACT:
            problems.append(f"line {conns[port][0]}: core has no port .{port} (core ports: {', '.join(CONTRACT)})")
    for port, (direction, bits) in CONTRACT.items():
        if port not in conns or conns[port][1] is None:
            problems.append(f"core port .{port} is not connected")
            continue
        pline, expr = conns[port]
        if len(expr) != len(bits):
            problems.append(f"line {pline}: core port .{port} is {len(bits)} bits wide, connected to {len(expr)} bits (width)")
            continue
        if direction == "output":
            for k, b in enumerate(reversed(expr)):
                if b[0] == "const":
                    problems.append(f"line {pline}: core output .{port}[{k}] connected to a constant")
                else:
                    drive(b, ("core", port, k), f"core output .{port} (line {pline})")
    for bit, ds in sorted(drivers.items()):
        if len(ds) > 1:
            problems.append(f"{bit[0]}[{bit[1]}] has more than one driver: {'; '.join(w for _, w in ds)}")
        # (a TT input bit driven inside the wrapper always shows here: the port is its first driver)
        if p.nets[bit[0]][2] == "output" and any(s[0] == "port" for s, _ in ds):
            problems.append(f"output port {bit[0]}[{bit[1]}] is driven as an input")
    # an output port is never used as an input (hw/README.md 6.4, W4-A fix): no output-port bit on the
    # right-hand side of an assign or in a core input (or unknown) port connection
    reads = [(line, r) for line, _, rhs in p.assigns for r in rhs]
    reads += [(pl, b) for port, (pl, expr) in conns.items()
              if CONTRACT.get(port, ("input",))[0] != "output" for b in expr or []]
    seen_reads = set()
    for line, b in reads:
        if b[0] != "const" and p.nets[b[0]][2] == "output" and (line, b) not in seen_reads:
            seen_reads.add((line, b))
            problems.append(f"line {line}: output port bit {b[0]}[{b[1]}] is read (an output port is never used as an input)")

    def resolve(bit):
        seen = set()
        while True:
            if bit in seen:
                return ("loop",) + bit
            seen.add(bit)
            ds = drivers.get(bit, [])
            if not ds:
                return ("undriven",) + bit
            src = ds[0][0]
            if src[0] == "bit":
                bit = (src[1], src[2])
                continue
            return src

    # ena anywhere in any core port connection (also when the width is wrong)
    for port, (pline, expr) in conns.items():
        for b in expr or []:
            if b[0] != "const" and resolve(b) == ("port", "ena", 0):
                problems.append(f"line {pline}: ena reaches core port .{port} (ena must not reach the core)")
                break
    for port, (direction, bits) in CONTRACT.items():
        if direction == "output":
            # every TT output bit from the matching core output bit, whatever the core port has
            for k, want in enumerate(bits):
                got = resolve(want)
                if got != ("core", port, k):
                    problems.append(f"output {want[0]}[{want[1]}] is driven by {fmt(got)}, expected core .{port}[{k}]")
            continue
        if port not in conns or conns[port][1] is None or len(conns[port][1]) != len(bits):
            continue
        pline, expr = conns[port]
        lsb_first = list(reversed(expr))
        for k, want in enumerate(bits):
            b = lsb_first[k]
            got = b if b[0] == "const" else resolve(b)
            if got != ("port",) + want and got != ("port", "ena", 0):   # ena: reported above
                problems.append(f"line {pline}: core port .{port}[{k}] is driven by {fmt(got)}, expected {want[0]}[{want[1]}]")
    return problems


def check(text, top=DEFAULT_TOP, core=DEFAULT_CORE):
    """Return a list of rejection reasons (empty = OK)."""
    clean = strip_comments(text)
    toks = tokenize(clean)
    try:
        first = Parser(toks, clean.count("\n") + 1, core)
        parse(first, top)
        p = Parser(toks, clean.count("\n") + 1, core, known=first.nets)
        parse(p, top)
    except Reject as e:
        return [str(e)]
    return connectivity(p)


def parse(p, top):
    modules = 0
    while p.peek()[0] != "eof":
        tok = p.peek()
        if tok[0] == "directive":
            p.directive()
        elif tok[1] == "module":
            modules += 1
            if modules > 1:
                raise Reject(f"line {tok[2]}: more than one module")
            n = p.module(top)
            if n != 1:
                raise Reject(f"expected exactly one instance, found {n}")
        else:
            raise Reject(f"line {tok[2]}: {tok[1]!r} outside a module")
    if modules == 0:
        raise Reject("no module")


def check_core_ports(core_text, core=DEFAULT_CORE):
    """The core Verilog must declare exactly the ports of CONTRACT (names, directions, widths)."""
    text = strip_comments(core_text)
    m = re.search(rf"\bmodule\s+{re.escape(core)}\s*\((.*?)\)\s*;(.*?)\bendmodule\b", text, re.S)
    if not m:
        return [f"module {core} not found in the core Verilog"]
    listed = [x.strip() for x in m.group(1).split(",") if x.strip()]
    decl = {}
    for d, hi, lo, name in re.findall(r"^\s*(input|output|inout)\s*(?:wire\s*)?(?:\[(\d+):(\d+)\])?\s*(\w+)\s*;", m.group(2), re.M):
        decl[name] = (d, abs(int(hi) - int(lo)) + 1 if hi else 1)
    want = {p: (d, len(bits)) for p, (d, bits) in CONTRACT.items()}
    problems = []
    for name in sorted(set(listed) | set(decl) | set(want)):
        got = decl.get(name)
        if name not in listed or got is None:
            if name in want:
                problems.append(f"core port {name} missing from module {core}")
            else:
                problems.append(f"core port {name} (in {core}) is not in the wrapper contract")
        elif name not in want:
            problems.append(f"core port {name} {got} is not in the wrapper contract (it would stay unconnected)")
        elif got != want[name]:
            problems.append(f"core port {name} is {got}, the contract says {want[name]}")
    return problems


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("wrapper")
    ap.add_argument("--core-v")
    ap.add_argument("--top", default=DEFAULT_TOP)
    ap.add_argument("--core", default=DEFAULT_CORE)
    a = ap.parse_args(argv)
    core_v = a.core_v or os.path.join(os.path.dirname(os.path.abspath(a.wrapper)), DEFAULT_CORE_FILE)
    if not os.path.exists(core_v):
        print(f"check_wrapper: core Verilog {core_v} not found (give --core-v); the core port check cannot be skipped")
        return 2
    reasons = check(open(a.wrapper).read(), a.top, a.core) + check_core_ports(open(core_v).read(), a.core)
    if reasons:
        for r in reasons:
            print(f"WRAPPER FAIL {a.wrapper}: {r}")
        return 1
    print(f"WRAPPER OK {a.wrapper} (core ports from {core_v})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
