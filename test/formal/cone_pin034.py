#!/usr/bin/env python3
"""PIN-034 structural cone check (W7-F2, role 壬; statement test/formal/props/fpassive.md section PIN-034; isa §3.11.3,
§8.13.2, §9.9; tape §2.4; fixed by W7-JFIX after the blind cases of W7-JUDGE-E, main-session ruling W7-108 readings
A1-A3 and K05; fixed by W7-JFIX2 after the blind cases of W7-JUDGE-E2, ruling W7-135 readings A13 (b), G05 and the
withdrawal of the gnd exception, W7-133); SRC-GATE W7-JFIX3, SRC-FANIN W7-JFIX4, STAGE-FANOUT and M-CONE W7-JFIX6 (ruling
W7-188, after review W7-ZREV F2), M-FUNC W7-JFIX6 round 2 (ruling W7-190), MULTI-DRIVER W7-JFIX7 (ruling W7-194).

usage: cone_pin034.py --root TREE --standins DIR --out DIR [--plant NAME] --expect pass|fail
       cone_pin034.py --selftest
Runs inside protoemu-hdl:w1-locked. Builds the chip view as test/formal/run_formal.py does for a RESET/FREE job (the
product chip Verilog tt/src/protoemu_chip.v, the SRAM substitute with the M1 stand-ins, plus the edits of
plants/<NAME>.json for a mutant). yosys reads the view and runs only hierarchy, `proc -noopt -norom` and flatten: no
opt pass, no constant folding (the judged cone is the netlist as written, K05), then write_json. The cone is traced in
Python on that netlist, bit by bit (bitwise cells, $mux, $pmux, $bwmux, $slice, $concat, latches and memory ports bit-
or port-exact; every other cell from all its input bits to each output bit):
  - the cone is the combinational fan-in of every bit of uio_oe, uio_out and uo_out;
  - it stops only at edge-triggered flip-flop outputs and at synchronous-read memory outputs (A3). It traces through
    latches ($dlatch, $adlatch, $dlatchsr, $sr: transparent in the same cycle) and through asynchronous memory read
    ports (address and enable to data); at a flip-flop it also traces its asynchronous inputs (reset, set, clear, load),
    which act in the same cycle. Any cell type not known to the script is traced from all inputs to all outputs.
  - nothing is folded: a constant (gnd, vdd, any net driven only by a constant) never cuts the cone; `x & gnd` keeps x
    in the cone like `x & 1'b0` (the W7-128 gnd exception is withdrawn, W7-133).
  - readback stages: the four registers u_boundary$chip_rbv1, chip_rbv2, chip_rbe1, chip_rbe2 by name (A2), plus every
    flip-flop bit that is a stage copy by function (A13 (b)): its next-state function equals a stage bit's next-state
    function (isa §3.11.1: rbv1_u(c+1) = po_u(c), rbv2_u(c+1) = rbv1_u(c), rbe1_u(c+1) = sd_u(c), rbe2_u(c+1) =
    rbe1_u(c)), its own enable, synchronous reset and set behaviour included, whatever its structure. Decided on a
    gate-level copy of the same netlist (yosys `techmap`, still no opt; bits matched by wire name):
      * a stage bit's data function D is the function of its data input with its reset/clear multiplexers removed (the
        stage's own structure); a stage output (or a copy's output) stands for the stage;
      * a flip-flop bit q with next-state function N is a copy of the stage bit iff D's functional support V lies in
        N's support and, for every assignment c of N's other inputs (q itself included: enables), the cofactor N|c is
        D or a constant (reset, set, hold), and for some c it is D. So `if (vdd) q <= rbe1`, `q <= ~(~rbv1)`,
        `q <= clr ? 0 : rbv1`, an enabled copy and a negative-edge copy are copies; a delay (q <= rbv2), `q <= ~rbv1`
        and `q <= rbv1 ^ x` are not;
      * decided exactly: truth tables up to 16 inputs, SAT above (CDCL in this file); constants (gnd, vdd: nets the
        view drives only by a constant assign) are constants inside this check only; an undecided query is an error;
      * a guard: every named stage bit must be found a copy of its own data function (else an error).
      * cost (W7-JFIX7, after W7-JUDGE-E6 MF01: 2071 s, "candidate checks 17501" against about 253): every flip-flop bit
        whose structural cone holds all of a stage bit's data support V is checked against that stage bit. A view that
        puts a stage output into M's or VIS's fan-in (MF01: rbe1 as the mask) makes every register that reads M or VIS
        a candidate for each rbe2[u] (V = rbe1[u]), with N's support 257-1024 inputs; each is "no", by simulation,
        SAT-guided simulation or SAT. The simulation rounds run in one evaluation, and the active other-input values
        SAT-guided simulation found are kept (SEED_MAX, newest first) and tried first, in one evaluation, on the next
        queries of the same search; both only find concrete witnesses against (i), so every answer is the exact
        check's. MF01 on bm2 (under a profiler): 968 s, about 55 ms per check. No bound inside the judge (a SAT query
        is undecided only at its budget, an error); the time grows with (candidate checks) x (N's cone size), so an
        outside timeout should allow about 0.1 s per candidate check (3600 s for MF01's shape).
PASS iff MULTI-DRIVER passes (W7-JFIX7), no readback-stage bit (named or copy) is in the cone ("CONE034 READBACK"),
SRC-GATE passes (W7-JFIX3,
ruling W7-153; SRC-FANIN is part of it), STAGE-FANOUT and M-CONE pass (W7-JFIX6, ruling W7-188) and M-FUNC passes
(W7-JFIX6 round 2, ruling W7-190). The pad cone does
not stop at VIS or M (only SRC-FANIN and STAGE-FANOUT do): a stage bit that reaches a pad through them is a hit. A DIAG
line repeats the readback count after opt_expr + opt_clean (constant folding; named stages only), for the reader only;
it does not change the result. An A3 line lists the latches and asynchronous memory reads of the
view, whether a readback stage reaches them and whether they are in the cone.
SRC-GATE (W7-JFIX3; it replaces the W7-JFIX2 DIAG-SRC lines, which named a register by the alphabetically first alias of
its net, so the reset synchroniser u_reset_sync$rs_sync showed as prog_sram_0.A_MEN): every flip-flop, latch or memory
output in the same-cycle cone of each pad bit is a source. It is named by its own output name, the wire its cell's
output is connected to in yosys write_rtlil of the judged netlist (judged.il), and all its aliases are printed
("CONE034 SRC-ALIASES"). A source that reaches a pad bit only through asynchronous flip-flop inputs (reset, set, load)
is of the ARST class there and is allowed only as the reset (SRC_RESET: rs_sync, isa §2.17); on every other pad bit it
is a data source and must be on SRC_ALLOW for that exact pad bit (isa L2217-2219 made exact by the pad equations §9.6,
VPIN_OD, LISTEN_EN, TRIG_OUT TP0/TP1, the divergence latch kind (ATTN), the trace-port registers on uo_out[6:0], the
host_if MISO outputs on uo_out[7]; each entry cites its spec lines). A source outside the lists, or one whose own name
cannot be read, makes the gate red ("CONE034 SRC ... NOT-ALLOWED", "CONE034 SRC-GATE FAIL").
SRC-FANIN (W7-JFIX4, ruling W7-179, after the blind cases S04 and A07 of W7-JUDGE-E3): a source allowed by its own name
is also red when a readback-stage bit (named or a copy) is in the combinational fan-in of the inputs acting on that bit
(D; enable, set, reset, load and clock), traced as the cone is ("CONE034 SRC-FANIN <source> ... fed by readback stage
bits ...", "CONE034 SRC-FANIN-SUMMARY"). Reading of isa L2217-2219: the pads are functions of the listed registers in that
cycle, and the readback stages feed only VIS and M; a listed register loaded from a stage (a delay, S04, or its inverse,
A07) is a path from rbv/rbe to a pad. The VIS/M cut (W7-JFIX4 step 2, ruling W7-183): isa L2218 names VIS and M as the
stages' sinks (isa L402-404: the cores read VIS; M is recorded and feeds divergence detection, tape.md:280, :388), so the
fan-in trace does not pass through the bits of the nets named exactly u_boundary$chip_vis and chip_m (STAGE_SINKS; a name
that is absent cuts nothing: fail closed); a stage bit on a path that avoids them is a finding. SRC-FANIN looks one
flip-flop deep: a stage reaching a listed register only through another flip-flop is STAGE-FANOUT's to find.
STAGE-FANOUT (W7-JFIX6; isa L2218 "the readback stages feed only VIS and M"): for every readback-stage bit (named or a
copy), its combinational fan-out up to the next state inputs (flip-flop, latch, memory inputs) and the output ports,
ending at the bits of u_boundary$chip_vis and chip_m (exact names), may reach only, bit- and stage-exact (isa L2159-2166,
L404; V and M bit order tape.md:264-269, uio u is bit u+5): rbv1[u] and rbe1[u] the D input of rbv2[u] and rbe2[u] (named
or a copy); rbv2[u] VIS[u+5]; rbe2[u] VIS[u+5] and M[u+5]. Anything else is red ("CONE034 STAGE-FANOUT <stage bit> reaches
<place> NOT-ALLOWED"): a delay of a stage (the two-flip-flop path), another register, another input of the next stage, a
latch, a memory, a port, VIS or M at another bit. One summary line counts the places reached ("CONE034 STAGE-FANOUT
PASS|FAIL ...").
M-CONE (W7-JFIX6; tape.md:280 "M(c) = V(c) AND NOT mask(c)", mask = rbe2, isa L2163-2164): the combinational data fan-in
of every bit of chip_m (trace() without a flip-flop's asynchronous inputs) may hold only V[i] (chip_sync2[i]) and, for
i >= 5, rbe2[i-5]; anything else (another register, a port, a constant M bit, a latch or memory on the way), or chip_m,
chip_sync2, rbe2 absent or not 13, 13, 8 bits, is red ("CONE034 M-CONE ... NOT-ALLOWED", "CONE034 M-CONE PASS|FAIL").
It checks M's inputs only; M's function is M-FUNC's.
M-FUNC (W7-JFIX6 round 2, ruling W7-190; tape.md:280): every chip_m bit is evaluated over all values of its inputs, V[i]
and, for i >= 5, rbe2[i-5] (2 or 4 rows; cell semantics of cell_expr, the A13 b check's), and must equal V[i] (i < 5) or
V[i] AND NOT rbe2[i-5] (i >= 5) in every row ("CONE034 M-FUNC chip_m[i] <inputs>: got g, want w NOT-ALLOWED"). Red also on
anything it cannot evaluate (fail closed): another state output, port or undriven bit in the cone (a missing or extra
input), a cell type cell_expr does not model, an x/z constant, a multiply driven bit, a loop, and chip_m, chip_sync2,
rbe2 absent or not 13, 13, 8 bits. One summary line ("CONE034 M-FUNC PASS|FAIL ... truth-table rows evaluated N").
(M-FUNC sees a second driver only where it evaluates a bit that is not an input; MULTI-DRIVER below is the check for them.)
STAGE-FANOUT, M-CONE and M-FUNC name VIS and M by their own constants (VIS_NET, M_NET), not by SRC-FANIN's STAGE_SINKS.
MULTI-DRIVER (W7-JFIX7, ruling W7-194, after W7-JUDGE-E6 MF15: a second `assign chip_m[3] = chip_sync2[3]` passed; write_json
merges connected wires, so chip_m[3], the $and output bit and V[3] became one bit with two drivers that nothing counted,
and M-FUNC read that bit as its input V[3]): every bit of the view has one driver, whatever the values, anywhere in the
view (not only in the judged cones), checked first. On yosys write_rtlil of the judged netlist (judged.il: hierarchy,
proc -noopt -norom, flatten, no opt, so the module's connect lines stand as the assigns wrote them, not merged) the
drivers of each wire bit of the top module are counted: the outside for an input or inout port bit, each output or inout
cell port bit (directions from write_json of the same design), the left side of each connect line (an assign, a
flattened port). Two or more is red: two assigns (the same value or another, constants included), an assign and a cell
output, two cell outputs, a driven input port. Red also (fail closed): a text it cannot read, no top module or more than
one, a cell whose port directions are unknown, a process left, a constant on a connect's left side. Second layer, on
write_json: a bit with two cell drivers, or an input-port bit with a driver, is red. A red MULTI-DRIVER makes PIN-034
FAIL at once ("CONE034 MULTI-DRIVER <bit> drivers N: ... NOT-ALLOWED", "CONE034 MULTI-DRIVER FAIL ...", "CONE034 FAIL
MULTI-DRIVER FAIL ..."); no other check is run on such a view. Otherwise "CONE034 MULTI-DRIVER PASS ..." with the counts.
Guards against a vacuous check (A1 (b)): each named readback stage must exist with at least 8 bits, every bit a
flip-flop output, and the cone must contain a bit of a vpin latch (core0_out), of V (chip_sync2) and of each select
family chip_osel_uio_*, chip_osel_uo_* (isa §9.6: they feed the pads in the same cycle). Guard on constants: no cell
output bit and no input-port bit of the netlist may be a constant (a net assigned a constant that has a second driver
shows up so; "CONE034 ERROR const-driver").
History: before 2026-12-11 the selection was "o:uio_oe o:uio_out o:uo_out %ci*", which applies %ci* to uo_out only
(the yosys selection stack), and the cone was word-level (run w7f2-b6r). Until W7-JFIX the cone was a yosys selection
after prep (opt folded K05's AND with 0), every latch and memory cell was cut (K13, K14) and stages were found by name
only (K09) (run je-rerun, W7-JUDGE-E). W7-128 added a fold of `x & gnd`; W7-133 withdrew it (W7-JFIX2). Until W7-JFIX2
copies were found by structure (equal data net after removing constant-alternative multiplexers), which missed K16
(enable tied to vdd) and K18 (double inversion) (run je2-full, W7-JUDGE-E2).
Prints "CONE034 <PASS|FAIL> ..." with the view sha256 and "CONE034 RESULT expect=<e> got=<g> OK|WRONG"; standard output
is line-buffered, so every line is flushed when printed (W7-JFIX7: under an outside timeout only one line used to
survive the block buffer); exit 0 iff OK,
1 otherwise, 2 on a usage or tool error, on a vacuity-guard refusal ("CONE034 ERROR vacuous: ...") and on the other
guards ("CONE034 ERROR const-driver|stage-function|undecided|netlist: ...").
"""
import argparse
import hashlib
import heapq
import json
import os
import random
import re
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
RB = ["u_boundary$chip_rbv1", "u_boundary$chip_rbv2", "u_boundary$chip_rbe1", "u_boundary$chip_rbe2"]
# same-cycle sources that must be in the cone (anti-vacuity, with the mutant run that must FAIL); name prefixes
MUST = ["u_boundary$core0_out", "chip_sync2", "u_boundary$chip_osel_uio_", "u_boundary$chip_osel_uo_"]
OUTS = ["uio_oe", "uio_out", "uo_out"]
EXH_MAX = 16       # A13 (b): functions of up to this many inputs by truth table, larger ones by SAT
GUIDE_TRIES = 4    # SAT-guided simulation tries per query (see copy_check)
SIM_ROUNDS = 16    # simulation rounds per stage-copy query before SAT (a witness found ends the query)
SEED_MAX = 32      # W7-JFIX7: active other-input values kept from SAT-guided simulation, tried first (copy_check)
SAT_BUDGET = 400000
EXT_SAT = None     # None: yices-sat if on PATH (env CONE034_SAT=python: never); "python"; or a command list
EXT_TIMEOUT = 600  # seconds per external query; a query that spends it is undecided (an error, never a PASS)
PROF = {"sat_n": 0, "sat_s": 0.0, "sat_conflicts": 0, "sim_reject": 0}  # counters for the STAGES line  # conflicts per SAT query; a query that spends it is undecided (an error, never a PASS)

# ---------------------------------------------------------------- cell semantics (yosys internal cells)
FF_WORD = {"$dff", "$dffe", "$adff", "$adffe", "$sdff", "$sdffe", "$sdffce", "$dffsr", "$dffsre", "$aldff", "$aldffe",
           "$ff", "$anyinit"}
FF_GATE = ("$_DFF_", "$_DFFE_", "$_SDFF_", "$_SDFFE_", "$_SDFFCE_", "$_DFFSR_", "$_DFFSRE_", "$_ALDFF_", "$_ALDFFE_")
LATCH = {"$dlatch", "$adlatch", "$dlatchsr", "$sr"}
LATCH_GATE = ("$_DLATCH_", "$_DLATCHSR_", "$_SR_")
BIT1 = {"$not", "$pos", "$buf", "$_NOT_", "$_BUF_"}
BIT2 = {"$and", "$or", "$xor", "$xnor", "$_AND_", "$_OR_", "$_XOR_", "$_XNOR_", "$_NAND_", "$_NOR_", "$_ANDNOT_",
        "$_ORNOT_"}
MEM = {"$memrd", "$memrd_v2", "$mem", "$mem_v2"}
NO_OUT = {"$assert", "$assume", "$cover", "$live", "$fair", "$check", "$print", "$scopeinfo", "$memwr", "$memwr_v2",
          "$meminit", "$meminit_v2", "$specify2", "$specify3", "$specrule"}


def is_ff(t):
    return t in FF_WORD or t.startswith(FF_GATE) or t == "$_FF_"


def is_latch(t):
    return t in LATCH or t.startswith(LATCH_GATE)


def is_const(b):
    return isinstance(b, str)  # yosys JSON: "0", "1", "x", "z"; signal bits are ints


def pint(v):
    """yosys write_json parameter: a binary string (ints) or a string."""
    if isinstance(v, int):
        return v
    s = str(v).strip()
    return int(s.replace("x", "0").replace("z", "0"), 2) if s and set(s) <= set("01xz") else 0


def pbit(v, k):
    """bit k (LSB = 0) of a binary-string parameter."""
    s = str(v).strip()
    return len(s) > k and s[-1 - k] == "1"


def is_async_read(cell):
    return not pint(cell["parameters"].get("CLK_ENABLE", "0"))


class Netlist:
    def __init__(self, mod):
        self.mod = mod
        self.cells = mod.get("cells", {})
        self.driver = {}
        self.unknown = []
        for name, c in self.cells.items():
            dirs = c.get("port_directions")
            if dirs is None:
                self.unknown.append(name)
                continue
            for port, bits in c.get("connections", {}).items():
                if dirs.get(port) in ("output", "inout"):
                    for k, b in enumerate(bits):
                        if not is_const(b):
                            self.driver.setdefault(b, []).append((name, port, k))
        self.names = {}
        for n, v in mod.get("netnames", {}).items():
            for k, b in enumerate(v.get("bits", [])):
                if not is_const(b):
                    self.names.setdefault(b, []).append((v.get("hide_name", 0), n, k))

    def name(self, b):
        ns = sorted(self.names.get(b, []))
        return f"{ns[0][1]}[{ns[0][2]}]" if ns else f"bit{b}"

    def pname2(self, b):
        """(name, index): a public name not starting with '_' if there is one."""
        ns = sorted(self.names.get(b, []), key=lambda v: (v[0], v[1].startswith("_"), v[1], v[2]))
        return (ns[0][1], ns[0][2]) if ns else (f"bit{b}", 0)

    def pname(self, b):
        n, k = self.pname2(b)
        return f"{n}[{k}]"

    def net(self, n):
        v = self.mod.get("netnames", {}).get(n)
        return None if v is None else v.get("bits", [])

    def prefix_bits(self, pre):
        out = set()
        for n, v in self.mod.get("netnames", {}).items():
            if n.startswith(pre):
                out.update(b for b in v.get("bits", []) if not is_const(b))
        return out

    def deps(self, cname, port, k):
        """(input bits the output bit depends on in the same cycle, True iff it is a state output)."""
        c = self.cells[cname]
        t, p, cn = c["type"], c.get("parameters", {}), c.get("connections", {})

        def ext(sig, signed):
            v = cn.get(sig, [])
            if k < len(v):
                return [v[k]]
            return [v[-1]] if signed and v else []

        if is_ff(t):
            if t.startswith(FF_GATE):
                suf = t.split("_")[-2]
                pins = []
                if t.startswith(("$_DFFSR_", "$_DFFSRE_")):
                    pins = ["S", "R"]
                elif t.startswith(("$_ALDFF_", "$_ALDFFE_")):
                    pins = ["L", "AD"]
                elif (t.startswith("$_DFF_") and len(suf) == 3) or (t.startswith("$_DFFE_") and len(suf) == 4):
                    pins = ["R"]
                return [b for pn in pins for b in cn.get(pn, [])], True
            a = []
            if t in ("$adff", "$adffe"):
                a = list(cn.get("ARST", []))
            elif t in ("$aldff", "$aldffe"):
                a = list(cn.get("ALOAD", [])) + cn.get("AD", [])[k:k + 1]
            elif t in ("$dffsr", "$dffsre"):
                a = cn.get("SET", [])[k:k + 1] + cn.get("CLR", [])[k:k + 1]
            return a, True
        if t in ("$memrd", "$memrd_v2"):
            if is_async_read(c):
                return list(cn.get("ADDR", [])) + list(cn.get("EN", [])), False
            return list(cn.get("ARST", [])), True
        if t in ("$mem", "$mem_v2"):
            w, ab = pint(p.get("WIDTH", "1")) or 1, pint(p.get("ABITS", "1"))
            q = k // w
            if pbit(p.get("RD_CLK_ENABLE", "0"), q):
                return cn.get("RD_ARST", [])[q:q + 1], True
            return cn.get("RD_ADDR", [])[q * ab:(q + 1) * ab] + cn.get("RD_EN", [])[q:q + 1], False
        if t in ("$dlatch", "$adlatch"):
            return cn.get("D", [])[k:k + 1] + list(cn.get("EN", [])) + list(cn.get("ARST", [])), False
        if t == "$dlatchsr":
            return (cn.get("D", [])[k:k + 1] + cn.get("SET", [])[k:k + 1] + cn.get("CLR", [])[k:k + 1]
                    + list(cn.get("EN", []))), False
        if t == "$sr":
            return cn.get("SET", [])[k:k + 1] + cn.get("CLR", [])[k:k + 1], False
        if t in BIT1 and not t.startswith("$_"):
            return ext("A", pint(p.get("A_SIGNED", "0"))), False
        if t in BIT2 and not t.startswith("$_"):
            return ext("A", pint(p.get("A_SIGNED", "0"))) + ext("B", pint(p.get("B_SIGNED", "0"))), False
        if t == "$mux":
            return cn["A"][k:k + 1] + cn["B"][k:k + 1] + list(cn["S"]), False
        if t == "$bwmux":
            return cn["A"][k:k + 1] + cn["B"][k:k + 1] + cn["S"][k:k + 1], False
        if t == "$pmux":
            w = len(cn["A"])
            return cn["A"][k:k + 1] + cn["B"][k::w] + list(cn["S"]), False
        if t == "$tribuf":
            return cn["A"][k:k + 1] + list(cn["EN"]), False
        if t == "$slice":
            off = pint(p.get("OFFSET", "0"))
            return cn["A"][k + off:k + off + 1], False
        if t == "$concat":
            a = cn["A"]
            return ([a[k]] if k < len(a) else cn["B"][k - len(a):k - len(a) + 1]), False
        # every other cell (arithmetic, comparisons, reductions, shifts, gate-level cells, latch gates, formal sources):
        # all input bits to each output bit
        dirs = c.get("port_directions", {})
        return [b for pn, bits in cn.items() if dirs.get(pn) == "input" for b in bits], False

    def peel(self, b, q):
        """The data source of a flip-flop bit with data input b and output q: multiplexers whose other inputs are
        constants (reset, clear values) are removed, buffers passed. Used for the named stages' data functions only."""
        for _ in range(256):
            drv = self.driver.get(b)
            if not drv or len(drv) != 1:
                return b
            cname, port, k = drv[0]
            c = self.cells[cname]
            t, cn = c["type"], c["connections"]
            if t in ("$mux", "$_MUX_"):
                kk = k if t == "$mux" else 0
                alts = [x for x in (cn["A"][kk], cn["B"][kk]) if not is_const(x)]
            elif t == "$pmux":
                w = len(cn["A"])
                alts = [x for x in cn["A"][k:k + 1] + cn["B"][k::w] if not is_const(x)]
            elif t in ("$pos", "$buf", "$_BUF_"):
                kk = k if t != "$_BUF_" else 0
                alts = cn["A"][kk:kk + 1]
            else:
                return b
            if len(alts) != 1:
                return b
            b = alts[0]
        return b


def trace(nl, start, follow_async=True, stop=frozenset()):
    """The combinational cone (A3 stop points) of the given bits. follow_async False: the asynchronous inputs of state
    outputs (flip-flop reset/set/load, a synchronous read port's reset) are not followed (the data cone of SRC-GATE).
    stop: bits that enter the cone but are not traced through (W7-JFIX4: SRC-FANIN's VIS and M cut)."""
    seen, stack = set(), [b for b in start if not is_const(b)]
    while stack:
        b = stack.pop()
        if b in seen:
            continue
        seen.add(b)
        if b in stop:
            continue
        for cname, port, k in nl.driver.get(b, []):
            d, state = nl.deps(cname, port, k)
            if state and not follow_async:
                continue
            stack += [x for x in d if not is_const(x) and x not in seen]
    return seen


# ---------------------------------------------------------------- SAT (CDCL) for the stage-copy check (A13 b)
def _luby(i):
    k = 1
    while (1 << k) - 1 < i:
        k += 1
    while (1 << k) - 1 != i:
        i -= (1 << (k - 1)) - 1
        k = 1
        while (1 << k) - 1 < i:
            k += 1
    return 1 << (k - 1)


def ext_sat_path():
    """The external DIMACS solver command (yices-sat, as in the container image), or None."""
    if EXT_SAT == "python" or (EXT_SAT is None and os.environ.get("CONE034_SAT") == "python"):
        return None
    if isinstance(EXT_SAT, list):
        return EXT_SAT
    p = shutil.which("yices-sat")
    return [p] if p else None


def _ext_solve(cmd, nvars, clauses):
    """The external solver on a DIMACS file: True (with a model that satisfies every clause), False, None (timeout),
    or "fallback" (output not understood, or a model that does not satisfy the clauses)."""
    import tempfile
    with tempfile.NamedTemporaryFile("w", suffix=".cnf", delete=False) as f:
        f.write(f"p cnf {nvars} {len(clauses)}\n")
        for c in clauses:
            f.write(" ".join(map(str, c)) + " 0\n")
        name = f.name
    try:
        r = subprocess.run(cmd + ["--model", name], capture_output=True, text=True, timeout=EXT_TIMEOUT)
    except subprocess.TimeoutExpired:
        return None, None
    finally:
        os.unlink(name)
    toks = r.stdout.split()
    if toks[:1] == ["unsat"] and len(toks) == 1:
        return False, None
    if toks[:1] != ["sat"]:
        return "fallback", None
    val = [-1] * (nvars + 1)
    try:
        for t in toks[1:]:
            x = int(t)
            if x == 0:
                break
            if abs(x) <= nvars:
                val[abs(x)] = 1 if x > 0 else -1
    except ValueError:
        return "fallback", None
    if not all(any((x > 0) == (val[abs(x)] > 0) for x in c) for c in clauses):
        return "fallback", None
    return True, val


def sat_solve(nvars, clauses, budget=None, model=False):
    """True (satisfiable; with model=True the model, a list of +1/-1 by variable), False (unsatisfiable) or None
    (undecided: the conflict budget, or the external solver's time limit, spent). Clauses: lists of non-zero ints over
    the variables 1..nvars. The external solver (yices-sat) when present, its model checked against every clause; else,
    and when its answer is not understood or its model is wrong, the CDCL below: two watched literals, first-UIP
    learning, activity order, Luby restarts."""
    budget = SAT_BUDGET if budget is None else budget
    t0 = time.time()
    try:
        cmd = ext_sat_path()
        if cmd:
            if any(not c for c in clauses):
                return False
            res, val = _ext_solve(cmd, nvars, clauses)
            PROF["ext_n"] = PROF.get("ext_n", 0) + 1
            if res != "fallback":
                return (val if model else True) if res is True else res
            PROF["ext_fallback"] = PROF.get("ext_fallback", 0) + 1
        return _sat_solve(nvars, clauses, budget, model)
    finally:
        PROF["sat_n"] += 1
        PROF["sat_s"] += time.time() - t0


def _sat_solve(nvars, clauses, budget, model=False):
    val = [0] * (nvars + 1)
    lev = [0] * (nvars + 1)
    rsn = [-1] * (nvars + 1)
    act = [0.0] * (nvars + 1)
    phase = [False] * (nvars + 1)
    seen = [False] * (nvars + 1)
    W, cls, trail, lim, units = {}, [], [], [], []
    for c in clauses:
        s = set(c)
        if any(-x in s for x in s):
            continue
        c = list(s)
        if not c:
            return False
        if len(c) == 1:
            units.append(c[0])
        else:
            W.setdefault(c[0], []).append(len(cls))
            W.setdefault(c[1], []).append(len(cls))
            cls.append(c)

    def value(x):
        v = val[x if x > 0 else -x]
        return v if x > 0 else -v

    def assign(x, r):
        v = x if x > 0 else -x
        val[v] = 1 if x > 0 else -1
        lev[v] = len(lim)
        rsn[v] = r
        trail.append(x)

    for x in units:
        y = value(x)
        if y == -1:
            return False
        if y == 0:
            assign(x, -1)
    st = {"qh": 0, "inc": 1.0}
    heap = [(0.0, v) for v in range(1, nvars + 1)]
    heapq.heapify(heap)

    def propagate():
        while st["qh"] < len(trail):
            fl = -trail[st["qh"]]
            st["qh"] += 1
            ws = W.get(fl)
            if not ws:
                continue
            i = j = 0
            n = len(ws)
            while i < n:
                ci = ws[i]
                i += 1
                c = cls[ci]
                if c[0] == fl:
                    c[0], c[1] = c[1], fl
                if value(c[0]) == 1:
                    ws[j] = ci
                    j += 1
                    continue
                for k in range(2, len(c)):
                    if value(c[k]) != -1:
                        c[1], c[k] = c[k], fl
                        W.setdefault(c[1], []).append(ci)
                        break
                else:
                    ws[j] = ci
                    j += 1
                    if value(c[0]) == -1:
                        while i < n:
                            ws[j] = ws[i]
                            j += 1
                            i += 1
                        del ws[j:]
                        return ci
                    assign(c[0], ci)
            del ws[j:]
        return -1

    def bump(v):
        act[v] += st["inc"]
        if act[v] > 1e100:
            for u in range(1, nvars + 1):
                act[u] *= 1e-100
            st["inc"] *= 1e-100
        heapq.heappush(heap, (-act[v], v))

    def analyze(ci):
        learnt, pathc, p, idx, c, cur = [0], 0, 0, len(trail) - 1, cls[ci], len(lim)
        while True:
            for q in c:
                if q == p:
                    continue
                v = q if q > 0 else -q
                if not seen[v] and lev[v] > 0:
                    seen[v] = True
                    bump(v)
                    if lev[v] >= cur:
                        pathc += 1
                    else:
                        learnt.append(q)
            while not seen[abs(trail[idx])]:
                idx -= 1
            p = trail[idx]
            idx -= 1
            seen[abs(p)] = False
            pathc -= 1
            if pathc == 0:
                break
            c = cls[rsn[abs(p)]]
        learnt[0] = -p
        for q in learnt[1:]:
            seen[abs(q)] = False
        if len(learnt) == 1:
            return learnt, 0
        mi = max(range(1, len(learnt)), key=lambda i: lev[abs(learnt[i])])
        learnt[1], learnt[mi] = learnt[mi], learnt[1]
        return learnt, lev[abs(learnt[1])]

    def backtrack(b):
        if len(lim) > b:
            for k in range(len(trail) - 1, lim[b] - 1, -1):
                v = abs(trail[k])
                phase[v] = trail[k] > 0
                val[v] = 0
                rsn[v] = -1
                heapq.heappush(heap, (-act[v], v))
            del trail[lim[b]:]
            del lim[b:]
            st["qh"] = len(trail)

    if propagate() != -1:
        return False
    conflicts, since, ri = 0, 0, 1
    rlim = 100 * _luby(ri)
    while True:
        ci = propagate()
        if ci != -1:
            conflicts += 1
            PROF["sat_conflicts"] += 1
            since += 1
            if conflicts > budget:
                return None
            if not lim:
                return False
            learnt, bt = analyze(ci)
            backtrack(bt)
            if len(learnt) == 1:
                assign(learnt[0], -1)
            else:
                W.setdefault(learnt[0], []).append(len(cls))
                W.setdefault(learnt[1], []).append(len(cls))
                cls.append(learnt)
                assign(learnt[0], len(cls) - 1)
            st["inc"] /= 0.95
            if since >= rlim:
                backtrack(0)
                since, ri = 0, ri + 1
                rlim = 100 * _luby(ri)
        else:
            v = 0
            while heap:
                _, u = heapq.heappop(heap)
                if val[u] == 0:
                    v = u
                    break
            if not v:
                v = next((u for u in range(1, nvars + 1) if val[u] == 0), 0)
                if not v:
                    return list(val) if model else True
            lim.append(len(trail))
            assign(v if phase[v] else -v, -1)


# ---------------------------------------------------------------- Boolean functions (A13 b)
class Fn:
    """A Boolean DAG with constant propagation and structural hashing (the constants are the netlist's own: gnd, vdd
    and any net driven only by a constant; used inside the stage-copy check only). A ref is 0, 1, ("v", key) or
    ("n", index); nodes: ("not", a), ("and"|"or"|"xor", a, b), ("mux", s, a0, a1) = s ? a1 : a0."""

    def __init__(self):
        self.nodes, self.h = [], {}

    def mk(self, op, a, b=None, c=None):
        if op == "not":
            if a == 0 or a == 1:
                return 1 - a
            if a[0] == "n" and self.nodes[a[1]][0] == "not":
                return self.nodes[a[1]][1]
        elif op == "and":
            if a == 0 or b == 0:
                return 0
            if a == 1:
                return b
            if b == 1 or a == b:
                return a
        elif op == "or":
            if a == 1 or b == 1:
                return 1
            if a == 0:
                return b
            if b == 0 or a == b:
                return a
        elif op == "xor":
            if a == 0:
                return b
            if b == 0:
                return a
            if a == 1:
                return self.mk("not", b)
            if b == 1:
                return self.mk("not", a)
            if a == b:
                return 0
        elif op == "mux":
            if a == 0:
                return b
            if a == 1 or b == c:
                return c
        else:
            raise ValueError(op)
        if op in ("and", "or", "xor") and repr(b) < repr(a):
            a, b = b, a
        key = (op, a, b, c)
        r = self.h.get(key)
        if r is None:
            r = ("n", len(self.nodes))
            self.nodes.append(key)
            self.h[key] = r
        return r

    def _kids(self, x):
        _, a, b, c = self.nodes[x[1]]
        return [y for y in (a, b, c) if y is not None and y != 0 and y != 1]

    def supp(self, r):
        out, done, stk = set(), set(), [r]
        while stk:
            x = stk.pop()
            if x == 0 or x == 1 or x in done:
                continue
            done.add(x)
            if x[0] == "v":
                out.add(x[1])
            else:
                stk += self._kids(x)
        return out

    def eval(self, r, env, mask):
        """Bit-parallel value of r (Python ints, width given by mask); env: var key -> int."""
        memo = {}
        stk = [r]
        while stk:
            x = stk[-1]
            if x == 0 or x == 1 or x in memo:
                stk.pop()
                continue
            if x[0] == "v":
                memo[x] = env[x[1]]
                stk.pop()
                continue
            ch = [y for y in self._kids(x) if y not in memo]
            if ch:
                stk += ch
                continue
            stk.pop()
            op, a, b, c = self.nodes[x[1]]
            g = (lambda y: 0 if y == 0 else mask if y == 1 else memo[y])
            if op == "not":
                v = mask ^ g(a)
            elif op == "and":
                v = g(a) & g(b)
            elif op == "or":
                v = g(a) | g(b)
            elif op == "xor":
                v = g(a) ^ g(b)
            else:
                s = g(a)
                v = (s & g(c)) | ((mask ^ s) & g(b))
            memo[x] = v
        return 0 if r == 0 else mask if r == 1 else memo[r]

    def cnf(self, r, leaf, cl, newvar, true, cache):
        """The SAT literal of r (Tseitin); leaf(var key) -> literal; true: a literal fixed to 1."""
        def lit(y):
            return true if y == 1 else -true if y == 0 else cache[y]
        stk = [r]
        while stk:
            x = stk[-1]
            if x == 0 or x == 1 or x in cache:
                stk.pop()
                continue
            if x[0] == "v":
                cache[x] = leaf(x[1])
                stk.pop()
                continue
            ch = [y for y in self._kids(x) if y not in cache]
            if ch:
                stk += ch
                continue
            stk.pop()
            op, a, b, c = self.nodes[x[1]]
            if op == "not":
                cache[x] = -lit(a)
                continue
            v = newvar()
            if op == "and":
                A, B = lit(a), lit(b)
                cl += [[-v, A], [-v, B], [v, -A, -B]]
            elif op == "or":
                A, B = lit(a), lit(b)
                cl += [[v, -A], [v, -B], [-v, A, B]]
            elif op == "xor":
                A, B = lit(a), lit(b)
                cl += [[-v, A, B], [-v, -A, -B], [v, -A, B], [v, A, -B]]
            else:
                S, A0, A1 = lit(a), lit(b), lit(c)
                cl += [[-S, -A1, v], [-S, A1, -v], [S, -A0, v], [S, A0, -v]]
            cache[x] = v
        return lit(r)


def cell_expr(c, k):
    """The function of output bit k of a combinational cell as a small expression over its input bits (tuples as in
    Fn; leaves: bits or constant strings), or None: the bit is a free input of the check (flip-flops, latches,
    memories, cells this check does not model)."""
    t, cn, p = c["type"], c.get("connections", {}), c.get("parameters", {})
    if is_ff(t) or is_latch(t) or t in MEM:
        return None

    def g(n):
        v = cn.get(n, [])
        return v[0] if v else "x"
    gates = {
        "$_BUF_": lambda: g("A"), "$_NOT_": lambda: ("not", g("A")),
        "$_AND_": lambda: ("and", g("A"), g("B")), "$_OR_": lambda: ("or", g("A"), g("B")),
        "$_XOR_": lambda: ("xor", g("A"), g("B")), "$_XNOR_": lambda: ("not", ("xor", g("A"), g("B"))),
        "$_NAND_": lambda: ("not", ("and", g("A"), g("B"))), "$_NOR_": lambda: ("not", ("or", g("A"), g("B"))),
        "$_ANDNOT_": lambda: ("and", g("A"), ("not", g("B"))), "$_ORNOT_": lambda: ("or", g("A"), ("not", g("B"))),
        "$_MUX_": lambda: ("mux", g("S"), g("A"), g("B")), "$_NMUX_": lambda: ("not", ("mux", g("S"), g("A"), g("B"))),
        "$_AOI3_": lambda: ("not", ("or", ("and", g("A"), g("B")), g("C"))),
        "$_OAI3_": lambda: ("not", ("and", ("or", g("A"), g("B")), g("C"))),
        "$_AOI4_": lambda: ("not", ("or", ("and", g("A"), g("B")), ("and", g("C"), g("D")))),
        "$_OAI4_": lambda: ("not", ("and", ("or", g("A"), g("B")), ("or", g("C"), g("D")))),
    }
    if t in gates:
        return gates[t]()
    if t.startswith("$_"):
        return None

    def ext(sig):
        v = cn.get(sig, [])
        if k < len(v):
            return v[k]
        return v[-1] if v and pint(p.get(sig + "_SIGNED", "0")) else "0"

    def red(bits, op):
        e = bits[0] if bits else ("0" if op != "and" else "1")
        for b in bits[1:]:
            e = (op, e, b)
        return e
    if t in ("$pos", "$buf"):
        return ext("A")
    if t == "$not":
        return ("not", ext("A"))
    if t in ("$and", "$or", "$xor"):
        return (t[1:], ext("A"), ext("B"))
    if t == "$xnor":
        return ("not", ("xor", ext("A"), ext("B")))
    if t == "$mux":
        return ("mux", cn["S"][0], cn["A"][k], cn["B"][k])
    if t == "$bwmux":
        return ("mux", cn["S"][k], cn["A"][k], cn["B"][k])
    if t == "$pmux":
        w, s = len(cn["A"]), cn["S"]
        e = ("and", ("not", red(s, "or")), cn["A"][k])
        for i, sb in enumerate(s):
            e = ("or", e, ("and", sb, cn["B"][i * w + k]))
        return e
    if t == "$slice":
        return cn["A"][k + pint(p.get("OFFSET", "0"))]
    if t == "$concat":
        a = cn["A"]
        return a[k] if k < len(a) else cn["B"][k - len(a)]
    if t in ("$reduce_or", "$reduce_bool", "$reduce_and", "$reduce_xor", "$reduce_xnor", "$logic_not", "$logic_and",
             "$logic_or"):
        if k > 0:
            return "0"
        A = cn.get("A", [])
        if t in ("$reduce_or", "$reduce_bool"):
            return red(A, "or")
        if t == "$reduce_and":
            return red(A, "and")
        if t == "$reduce_xor":
            return red(A, "xor")
        if t == "$reduce_xnor":
            return ("not", red(A, "xor"))
        if t == "$logic_not":
            return ("not", red(A, "or"))
        B = cn.get("B", [])
        return ("and" if t == "$logic_and" else "or", red(A, "or"), red(B, "or"))
    return None


def ff_next(c, k):
    """The synchronous next-state function of bit k of a flip-flop cell (enable, synchronous reset/set included; the
    asynchronous controls act in the same cycle and are traced by the cone instead), or None."""
    t, cn, p = c["type"], c.get("connections", {}), c.get("parameters", {})
    if t.startswith("$_"):
        def g(n):
            v = cn.get(n, [])
            return v[0] if v else "x"
        if t == "$_FF_":
            return g("D")
        m = re.match(r"^\$_([A-Z]+)_([NP01]+)_$", t)
        if not m:
            return None
        kind, code = m.groups()

        def act(sig, pol):
            return g(sig) if pol == "P" else ("not", g(sig))
        D, Q = g("D"), g("Q")
        if kind in ("DFF", "DFFSR", "ALDFF"):
            return D
        if kind == "DFFE":
            return ("mux", act("E", code[1] if len(code) == 2 else code[3]), Q, D)
        if kind == "DFFSRE":
            return ("mux", act("E", code[3]), Q, D)
        if kind == "ALDFFE":
            return ("mux", act("E", code[2]), Q, D)
        if kind == "SDFF":
            return ("mux", act("R", code[1]), D, code[2])
        if kind == "SDFFE":
            return ("mux", act("R", code[1]), ("mux", act("E", code[3]), Q, D), code[2])
        if kind == "SDFFCE":
            return ("mux", act("E", code[3]), Q, ("mux", act("R", code[1]), D, code[2]))
        return None
    D, Q = cn.get("D", ["x"] * (k + 1))[k], cn.get("Q", [])[k]

    def en():
        e = cn.get("EN", ["x"])[0]
        return e if pint(p.get("EN_POLARITY", "1")) else ("not", e)

    def srst():
        s = cn.get("SRST", ["x"])[0]
        return s if pint(p.get("SRST_POLARITY", "1")) else ("not", s)
    val = "1" if pbit(p.get("SRST_VALUE", "0"), k) else "0"
    if t in ("$dff", "$adff", "$dffsr", "$aldff", "$ff", "$anyinit"):
        return D
    if t in ("$dffe", "$adffe", "$dffsre", "$aldffe"):
        return ("mux", en(), Q, D)
    if t == "$sdff":
        return ("mux", srst(), D, val)
    if t == "$sdffe":
        return ("mux", srst(), ("mux", en(), Q, D), val)
    if t == "$sdffce":
        return ("mux", en(), Q, ("mux", srst(), D, val))
    return None


def _leaves(e, out):
    if isinstance(e, tuple):
        for x in e[1:]:
            _leaves(x, out)
    elif not is_const(e):
        out.append(e)
    return out


class FnBuilder:
    """Functions of netlist bits over the free inputs of the check (flip-flop, latch and memory outputs, ports,
    undriven or multiply driven bits, cells not modelled); canon maps a copy's output to its stage's output."""

    def __init__(self, nl, canon):
        self.nl, self.canon, self.fn = nl, canon, Fn()
        self.memo, self.spec_c, self.nx, self.loops = {}, {}, 0, 0

    def const(self, x):
        if x == "0":
            return 0
        if x == "1":
            return 1
        self.nx += 1
        return ("v", ("x", self.nx))  # x or z: a free value of its own

    def var(self, b):
        return ("v", self.canon.get(b, b))

    def spec(self, b):
        if b not in self.spec_c:
            drv = self.nl.driver.get(b)
            self.spec_c[b] = (cell_expr(self.nl.cells[drv[0][0]], drv[0][2]) if drv and len(drv) == 1 else None)
        return self.spec_c[b]

    def ref(self, root):
        if is_const(root):
            return self.const(root)
        stk, expanding = [root], set()
        while stk:
            b = stk[-1]
            if b in self.memo:
                stk.pop()
                continue
            e = self.spec(b)
            if e is None:
                self.memo[b] = self.var(b)
                stk.pop()
                continue
            need = [x for x in _leaves(e, []) if x not in self.memo]
            if need:
                expanding.add(b)
                for x in need:
                    if x in expanding:  # a combinational loop: the bit is a free input
                        self.memo[x] = self.var(x)
                        self.loops += 1
                    else:
                        stk.append(x)
                continue
            self.memo[b] = self.build(e)
            expanding.discard(b)
            stk.pop()
        return self.memo[root]

    def build(self, e):
        if isinstance(e, tuple):
            return self.fn.mk(e[0], *[self.build(x) for x in e[1:]])
        if is_const(e):
            return self.const(e)
        return self.memo[e] if e in self.memo else self.ref(e)

    def expr(self, e):
        for x in _leaves(e, []):
            self.ref(x)
        return self.build(e)


def tt_pattern(i, n):
    """Truth-table column of input i among n (bit j set iff bit i of j is set)."""
    full = (1 << (1 << n)) - 1
    return full // ((1 << (1 << (i + 1))) - 1) * (((1 << (1 << i)) - 1) << (1 << i))


def fsupport(fn, r, exh):
    """The inputs r depends on (functional support): truth table, else random simulation and SAT for the rest."""
    L = sorted(fn.supp(r), key=repr)
    if not L:
        return []
    if len(L) <= exh:
        n = len(L)
        env = {v: tt_pattern(i, n) for i, v in enumerate(L)}
        full = (1 << (1 << n)) - 1
        t = fn.eval(r, env, full)
        return [v for i, v in enumerate(L) if ((t >> (1 << i)) ^ t) & (full ^ env[v])]
    n, m64 = len(L), (1 << 64) - 1
    rep = sum(1 << (64 * i) for i in range(n + 1))
    width = (1 << (64 * (n + 1))) - 1
    rng = random.Random(2026)
    dep = set()
    for _ in range(6):  # block 0: a random input; block i + 1: the same with input i flipped
        env = {v: (rng.getrandbits(64) * rep) ^ (m64 << (64 * (i + 1))) for i, v in enumerate(L)}
        t = fn.eval(r, env, width)
        base = t & m64
        dep.update(v for i, v in enumerate(L) if (t >> (64 * (i + 1))) & m64 != base)
    out = []
    for v in L:
        if v in dep:
            out.append(v)
            continue
        cl, nv = [], [1]

        def newvar():
            nv[0] += 1
            return nv[0]
        lv = {}

        def leaf(key, flip=False):
            if key == v:
                return -1 if flip else 1
            if key not in lv:
                lv[key] = newvar()
            return lv[key]
        tv = newvar()
        cl.append([tv])
        a = fn.cnf(r, lambda key: leaf(key), cl, newvar, tv, {})
        b = fn.cnf(r, lambda key: leaf(key, True), cl, newvar, tv, {})
        x = newvar()
        cl += [[-x, a, b], [-x, -a, -b], [x]]
        res = sat_solve(nv[0], cl)
        if res is None:
            raise RuntimeError(f"undecided support query ({v})")
        if res:
            out.append(v)
    return out


def copy_check(fn, nref, dref, V, qkey, exh, seeds=None):
    """A13 (b): 'copy' iff the flip-flop with next-state function N (its own output: qkey) is a copy of the stage bit
    with data function D (functional support V): with Y = V plus qkey (if N's structure reads it) and C = N's other
    structural inputs,
      (i)   every cofactor N|c over C is D, qkey (hold), 0 or 1 (reset/set);
      (ii)  some cofactor is D;
      (iii) every input in C that N depends on acts somewhere as a control of D: for some c, flipping it turns the
            cofactor from D into something else (a hold, reset or set) or back; an input that only selects other data is
            not a control (q <= sel ? rbe1 : rbv1 is no copy of rbv2: rbe1 never turns D on or off); an input N does not
            depend on (a dead input, q <= rbv1 | (z & ~z)) is ignored.
    V within N's structural inputs suffices: if N does not depend on an input of V, no cofactor is D and (ii) fails.
    Else 'no'; 'undecided' when a SAT query spends its budget."""
    Vs = set(V)
    if not Vs:
        return "no"
    Sf = fn.supp(nref)
    if not Vs <= Sf:
        return "no"
    Y = sorted(Vs, key=repr) + ([qkey] if qkey in Sf and qkey not in Vs else [])
    Ys = set(Y)
    C = sorted(Sf - Ys, key=repr)
    if len(Y) + len(C) <= exh:
        n = len(Y) + len(C)
        env = {v: tt_pattern(i, n) for i, v in enumerate(Y + C)}
        for v in (fn.supp(nref) | fn.supp(dref)) - set(env):
            env[v] = 0  # structural inputs N or D does not depend on
        full = (1 << (1 << n)) - 1
        nt, dt = fn.eval(nref, env, full), fn.eval(dref, env, full)
        m = (1 << (1 << len(Y))) - 1
        dsl = dt & m
        allowed = {0, m, dsl} | ({env[qkey] & m} if qkey in Ys else set())
        sl = [(nt >> (c << len(Y))) & m for c in range(1 << len(C))]
        if any(s not in allowed for s in sl) or dsl not in sl:
            return "no"
        for j in range(len(C)):
            lo = [c for c in range(1 << len(C)) if not c >> j & 1]
            if not any((sl[c] == dsl) != (sl[c | (1 << j)] == dsl) for c in lo) and \
                    any(sl[c] != sl[c | (1 << j)] for c in lo):
                return "no"
        return "copy"
    # a quick witness against (i) by simulation (sound: a concrete one): the other inputs c fixed per round (the same
    # value in all 64 lanes), the inputs Y random per lane; lanes where N != D, N not constant and N != q over this c
    rng = random.Random(len(Sf) * 7919 + len(Vs))
    m64 = (1 << 64) - 1
    allk = Sf | fn.supp(dref)

    def sim_rounds(rounds):
        """W7-JFIX7 (JE6-MF01): simulation rounds in one evaluation of N and D, 64 lanes per round; rounds: per round
        the values of the other inputs (key -> bool; a key not given: random, the same in all 64 lanes of the round);
        the inputs Y random per lane. Returns per round (N's 64 lanes, D's 64 lanes, {qkey: q's 64 lanes} if q is in
        Y), as the earlier one-round-per-evaluation loop saw them."""
        R = len(rounds)
        if not R:
            return []
        env = {}
        for k in allk:
            if k in Ys:
                env[k] = rng.getrandbits(64 * R)
            else:
                v = 0
                for j, rd in enumerate(rounds):
                    b = rd.get(k)
                    if b if b is not None else rng.getrandbits(1):
                        v |= m64 << (64 * j)
                env[k] = v
        full = (1 << (64 * R)) - 1
        nvs, dvs = fn.eval(nref, env, full), fn.eval(dref, env, full)
        return [((nvs >> (64 * j)) & m64, (dvs >> (64 * j)) & m64,
                 {qkey: (env[qkey] >> (64 * j)) & m64} if qkey in Ys else {}) for j in range(R)]
    # a quick witness against (i): a round where N != D, N not constant and N != q over this c
    for nv, dv, env in sim_rounds([{}] * SIM_ROUNDS):
        if (nv ^ dv) and nv not in (0, m64) and (qkey not in Ys or (nv ^ env[qkey])):
            PROF["sim_reject"] += 1
            return "no"
    # W7-JFIX7 (JE6-MF01): the other-input values the SAT-guided simulation of earlier queries of the same search found
    # active (seeds, newest first), tried in one evaluation before any SAT query of this one
    for nv, dv, env in (sim_rounds(seeds[:SEED_MAX]) if SIM_ROUNDS and seeds else []):
        if (nv ^ dv) and nv not in (0, m64) and (qkey not in Ys or (nv ^ env[qkey])):
            PROF["seed_reject"] = PROF.get("seed_reject", 0) + 1
            return "no"

    class Q:
        def __init__(self):
            self.cl, self.nv, self.shared, self.caches = [], 0, {}, {}
            self.tv = self.new()
            self.cl.append([self.tv])

        def new(self):
            self.nv += 1
            return self.nv

        def leaf(self, fix=None, share_all=False):
            own = {}

            def f(key):
                if fix is not None and key == fix[0]:
                    return self.tv if fix[1] else -self.tv
                d = own if key in Ys and not share_all else self.shared
                if key not in d:
                    d[key] = self.new()
                return d[key]
            return f

        def enc(self, r, lf):  # one Tseitin cache per leaf map: N and D on the same leaves share their common nodes
            c = self.caches.setdefault(id(lf), (lf, {}))[1]
            return fn.cnf(r, lf, self.cl, self.new, self.tv, c)

        def ne(self, a, b):
            self.cl += [[a, b], [-a, -b]]

        def isd(self, fix=None):  # the cofactor (given (i)) is D: not constant and not the hold
            l2, l3 = self.leaf(fix), self.leaf(fix)
            self.ne(self.enc(nref, l2), self.enc(nref, l3))
            if qkey in Ys:
                l4 = self.leaf(fix)
                self.ne(self.enc(nref, l4), l4(qkey))

        def notd(self, fix=None):  # the cofactor is not D
            l1 = self.leaf(fix)
            self.ne(self.enc(nref, l1), self.enc(dref, l1))

        def solve(self, model=False):
            return sat_solve(self.nv, self.cl, model=model)
    # SAT-guided simulation (with the simulation on): SAT finds other inputs c whose cofactor is active (not constant,
    # not the hold; no D in the query), then 64 random lanes of the inputs Y look for a concrete witness against (i)
    # as above; such c are excluded one by one, at most GUIDE_TRIES of them. No active cofactor at all: no copy (ii).
    if SIM_ROUNDS:
        q = Q()
        l2, l3 = q.leaf(), q.leaf()
        q.ne(q.enc(nref, l2), q.enc(nref, l3))
        if qkey in Ys:
            l4 = q.leaf()
            q.ne(q.enc(nref, l4), l4(qkey))
        for t in range(GUIDE_TRIES):
            mdl = q.solve(model=True)
            if mdl is None:
                break
            if mdl is False:
                if t == 0:
                    return "no"
                break
            cval = {k: mdl[v] > 0 for k, v in q.shared.items()}
            if seeds is not None:  # W7-JFIX7: kept for the next queries of the same search (newest first)
                seeds.insert(0, cval)
                del seeds[SEED_MAX:]
            env = {k: (rng.getrandbits(64) if k in Ys else (m64 if cval.get(k, rng.getrandbits(1)) else 0))
                   for k in allk}
            nv, dv = fn.eval(nref, env, m64), fn.eval(dref, env, m64)
            if (nv ^ dv) and nv not in (0, m64) and (qkey not in Ys or (nv ^ env[qkey])):
                PROF["guided_reject"] = PROF.get("guided_reject", 0) + 1
                return "no"
            q.cl.append([-v if mdl[v] > 0 else v for v in q.shared.values()])
    q = Q()  # (i) a witness: a cofactor that is neither D, nor constant, nor the hold
    q.notd()
    l2, l3 = q.leaf(), q.leaf()
    q.ne(q.enc(nref, l2), q.enc(nref, l3))
    if qkey in Ys:
        l4 = q.leaf()
        q.ne(q.enc(nref, l4), l4(qkey))
    w = q.solve()
    if w is None:
        return "undecided"
    if w:
        return "no"
    q = Q()  # (ii)
    q.isd()
    w = q.solve()
    if w is None:
        return "undecided"
    if not w:
        return "no"
    for u in C:  # (iii)
        ctl = False
        for b in (0, 1):
            q = Q()
            q.isd((u, b))
            q.notd((u, 1 - b))
            w = q.solve()
            if w is None:
                return "undecided"
            if w:
                ctl = True
                break
        if not ctl:  # not a control: it must be a dead input of N (no influence at all)
            q = Q()
            q.ne(q.enc(nref, q.leaf((u, 0), True)), q.enc(nref, q.leaf((u, 1), True)))
            w = q.solve()
            if w is None:
                return "undecided"
            if w:
                return "no"
    return "copy"


def fn_hash(fn, r, name):
    """A Merkle hash of the function DAG under r, its inputs named by name(key) (injective within one netlist): equal
    hashes mean the same abstract function of the same named inputs."""
    memo = fn.__dict__.setdefault("_mh", {})
    stk = [r]
    while stk:
        x = stk[-1]
        if x in memo:
            stk.pop()
            continue
        if x == 0 or x == 1:
            memo[x] = str(x)
            stk.pop()
            continue
        if x[0] == "v":
            memo[x] = "v:" + name(x[1])
            stk.pop()
            continue
        op, a, b, c = fn.nodes[x[1]]
        kids = [y for y in (a, b, c) if y is not None]
        need = [y for y in kids if y not in memo]
        if need:
            stk += need
            continue
        memo[x] = hashlib.sha256((op + "(" + ",".join(memo[y] for y in kids) + ")").encode()).hexdigest()
        stk.pop()
    return memo[r]


CODE_SHA = None  # sha256 of this file: part of every cache key, so a changed judge never reads an older judge's answers


def code_sha():
    global CODE_SHA
    if CODE_SHA is None:
        CODE_SHA = hashlib.sha256(open(os.path.abspath(__file__), "rb").read()).hexdigest()
    return CODE_SHA


def cached_copy_check(fn, nref, dref, V, qkey, exh, name, cache_dir, seeds=None):
    """copy_check through a cross-run cache (a directory; None: no cache). The answer is a function of the abstract
    query alone (N, D, V and q as functions of named inputs), so it is keyed by their hashes; an undecided answer is
    not stored."""
    if not cache_dir:
        return copy_check(fn, nref, dref, V, qkey, exh, seeds)
    key = hashlib.sha256("|".join([code_sha(), fn_hash(fn, nref, name), fn_hash(fn, dref, name),
                                   ",".join(sorted(name(v) for v in V)), name(qkey)]).encode()).hexdigest()
    f = os.path.join(cache_dir, key[:2], key)
    try:
        got = open(f).read()
        if got in ("copy", "no"):
            PROF["cache_hit"] = PROF.get("cache_hit", 0) + 1
            return got
    except OSError:
        pass
    res = copy_check(fn, nref, dref, V, qkey, exh, seeds)
    if res in ("copy", "no"):
        os.makedirs(os.path.dirname(f), exist_ok=True)
        tmp = f"{f}.{os.getpid()}.tmp"
        open(tmp, "w").write(res)
        os.replace(tmp, f)
    return res


def bitmaps(nl, gl):
    """judged bit -> gate-level bit, and back, by wire name (identity when both are the same netlist)."""
    if gl is nl:
        return (lambda b: b), (lambda b: b)
    gname = {(n, k): b for n, v in gl.mod.get("netnames", {}).items() for k, b in enumerate(v.get("bits", []))}
    jname = {(n, k): b for n, v in nl.mod.get("netnames", {}).items() for k, b in enumerate(v.get("bits", []))}

    def via(names, table):
        def f(b):
            if is_const(b):
                return b
            s = {table.get((n, k)) for _, n, k in names.get(b, [])}
            s.discard(None)
            return next(iter(s)) if len(s) == 1 else None
        return f
    return via(nl.names, gname), via(gl.names, jname)


def func_copies(nl, gl, stage, src, exh):
    """A13 (b): stage copies by next-state function. stage: judged q bit -> label of the named stages; src: label ->
    judged data-source bit (peeled). Returns dict(copies=[(judged q, label, cell)], selfbad, undecided, error, stats)."""
    out = dict(copies=[], selfbad=[], undecided=[], error=None, stats={})
    j2g, g2j = bitmaps(nl, gl)
    gff, gffd = {}, {}
    for name, c in gl.cells.items():
        if is_ff(c["type"]):
            cn = c.get("connections", {})
            for k, q in enumerate(cn.get("Q", [])):
                if not is_const(q):
                    gff[q] = (ff_next(c, k), name)
                    dd = cn.get("D", [])
                    gffd[q] = dd[k] if k < len(dd) else (dd[0] if dd else "x")
    rep, dsrc = {}, {}
    for jq, lab in stage.items():
        gq = j2g(jq)
        if gq is None or gq not in gff or gff[gq][0] is None:
            out["error"] = f"stage bit {nl.name(jq)} has no gate-level flip-flop with a known next-state function"
            return out
        rep[lab] = gq
        d = j2g(src[lab])
        if d is None:  # the peeled source has no wire name in common: peel the gate-level flip-flop's own data input
            d = gl.peel(gffd[gq], gq)
            out["stats"]["dsrc_fallback"] = out["stats"].get("dsrc_fallback", 0) + 1
        dsrc[lab] = d
    canon = {gq: gq for gq in rep.values()}

    def vname(k):  # input names for the cache key: wire names of the gate-level netlist, injective
        return f"x#{k[1]}" if isinstance(k, tuple) else gl.name(k)
    found = {}  # gate-level q -> label
    newq = set()  # copies found in the previous round: only flip-flops whose cone reaches one are checked again
    tm = out["stats"].setdefault("t", {})
    seeds = []  # W7-JFIX7 (JE6-MF01): SAT-guided active values, shared by the queries of this search (copy_check)

    def tick(k, t0):
        tm[k] = tm.get(k, 0.0) + time.time() - t0
        return time.time()
    for _ in range(64):
        t0 = time.time()
        fb = FnBuilder(gl, canon)
        dref = {lab: fb.ref(d) for lab, d in dsrc.items()}
        t0 = tick("build", t0)
        V = {lab: fsupport(fb.fn, dref[lab], exh) for lab in dsrc}
        t0 = tick("support", t0)
        if not found:  # the guard: each named stage bit is a copy of its own data function; structurally (its own
            # data input peels to the stage's data source, its function not constant) or else by function
            out["selfbad"], nstruct = [], 0
            for lab, gq in rep.items():
                nref = fb.expr(gff[gq][0])
                if gl.peel(gffd[gq], gq) == dsrc[lab] and nref not in (0, 1) and set(V[lab]) <= fb.fn.supp(nref):
                    nstruct += 1
                elif copy_check(fb.fn, nref, dref[lab], V[lab], gq, exh) != "copy":
                    out["selfbad"].append(lab)
            out["stats"]["support"] = {lab: len(v) for lab, v in V.items()}
            out["stats"]["self_struct"] = nstruct
            t0 = tick("self", t0)
        # candidates: flip-flop bits whose structural cone holds all of V (one pass, bitsets over the inputs of V)
        keys = sorted({k for v in V.values() for k in v}, key=repr)
        kidx = {k: i for i, k in enumerate(keys)}
        sb = {}

        newbit = 1 << len(keys)

        def cutbits(b):
            k = canon.get(b, b)
            return (1 << kidx[k] if k in kidx else 0) | (newbit if b in newq else 0)

        def sbits(root):
            stk, expanding = [root], set()
            while stk:
                b = stk[-1]
                if b in sb:
                    stk.pop()
                    continue
                e = fb.spec(b)
                if e is None:
                    sb[b] = cutbits(b)
                    stk.pop()
                    continue
                need = [x for x in _leaves(e, []) if x not in sb]
                if need:
                    expanding.add(b)
                    for x in need:
                        if x in expanding:  # a combinational loop: the bit is a free input (as in FnBuilder)
                            sb[x] = cutbits(x)
                            out["stats"]["sloops"] = out["stats"].get("sloops", 0) + 1
                        else:
                            stk.append(x)
                    continue
                acc = 0
                for x in _leaves(e, []):
                    acc |= sb[x]
                sb[b] = acc
                expanding.discard(b)
                stk.pop()
            return sb[root]
        need_mask = {lab: sum(1 << kidx[k] for k in V[lab]) for lab in V}
        new, ncand = [], 0
        for q, (e, cname) in gff.items():
            if q in canon or e is None:
                continue
            s = 0
            for x in _leaves(e, []):
                s |= sbits(x)
            if newq and not s & newbit:  # its function did not change since the last round
                continue
            for lab, msk in need_mask.items():
                if not msk or (s & msk) != msk:
                    continue
                ncand += 1
                res = cached_copy_check(fb.fn, fb.expr(e), dref[lab], V[lab], q, exh, vname,
                                        os.environ.get("CONE034_CACHE"), seeds)
                if res == "copy":
                    new.append((q, lab, cname))
                    break
                if res == "undecided":
                    out["undecided"].append((q, lab))
        t0 = tick("candidates", t0)
        out["stats"]["candidates"] = out["stats"].get("candidates", 0) + ncand
        out["stats"]["loops"] = fb.loops
        if not new:
            break
        newq = {q for q, _, _ in new}
        for q, lab, cname in new:
            canon[q] = rep[lab]
            found[q] = lab
            jq = g2j(q)
            if jq is None:
                out["error"] = f"gate-level flip-flop bit {gl.name(q)} has no bit in the netlist as written"
                return out
            out["copies"].append((jq, lab, cname))
    return out


def src_category(name, idx):
    """isa L2217-2219: the pad outputs are functions of the vpin out/oe registers, the crossbar selects, MODE and
    VIS[ui_in[4]] in that cycle. The category of an allowed source register bit, or None."""
    if re.fullmatch(r"u_boundary\$core[0-2]_(out|oe)", name):
        return "vpin out/oe register"
    if re.match(r"u_boundary\$chip_osel_(uio|uo)_", name):
        return "crossbar select"
    if re.fullmatch(r"u_boundary\$core[0-2]_mode", name):
        return "MODE"
    if name == "chip_sync2" and idx == 4:
        return "VIS[ui_in[4]] = V[4] (isa 3.11.1: for ui_in, VIS = V)"
    return None


# ---------------------------------------------------------------- SRC-GATE (W7-JFIX3, main-session ruling W7-153)
# The pad outputs are functions of these registers in the same cycle and of nothing else (isa L2217-2219, made exact per
# pad bit by the normative pad equations isa §9.6 L8574-8616). An entry: (id, own output name (re.fullmatch), register
# bits (None: every bit), {pad family: pad bits}, spec lines). A data source (a flip-flop, latch or memory output in the
# same-cycle cone of a pad bit, reached other than only through asynchronous flip-flop inputs) is allowed on a pad bit
# iff an entry names its own output name, its bit and that pad bit.
_U8, _O7 = tuple(range(8)), tuple(range(7))
SRC_ALLOW = (
    ("vpin-out", r"u_boundary\$core[0-2]_out", None, {"uio_oe": _U8, "uio_out": _U8, "uo_out": _O7},
     "isa L2217 (vpin out registers); §9.6 L8579-8580 (eoe = oe & ~out if OD), L8590-8591 (uio_oe = eoe & gate, uio_out = "
     "out), L8600 (uo_out[k] = out & oe & gate)"),
    ("vpin-oe", r"u_boundary\$core[0-2]_oe", None, {"uio_oe": _U8, "uo_out": _O7},
     "isa L2217 (vpin oe registers); §9.6 L8580, L8590-8591 (uio_oe), L8600 (uo_out); not uio_out (L8614)"),
    *((f"osel-uio-{j}", rf"u_boundary\$chip_osel_uio_{j}", None, {"uio_oe": (j,), "uio_out": (j,)},
       f"isa L2217 (crossbar selects); L8547-8550 (OSEL_UIO: the select of uio[{j}]); §9.6 L8585-8593")
      for j in range(8)),
    *((f"osel-uo-{k}", rf"u_boundary\$chip_osel_uo_{k}", None, {"uo_out": (k,)},
       f"isa L2217 (crossbar selects); L8547-8550 (OSEL_UO: the select of uo_out[{k}]); §9.6 L8595-8603, L8603 (the "
       f"TRACE/FRAME leg reads the pad's own select, §9.5 rule 1)") for k in range(7)),
    ("mode", r"u_boundary\$core[0-2]_mode", None, {"uio_oe": _U8, "uo_out": _O7},
     "isa L2217 (MODE); §9.6 L8579, L8583 (gate(n) = DRV(n) & ~LISTEN), L8590-8591, L8600; not uio_out (L8614)"),
    ("vis-ui4", r"chip_sync2", (4,), {"uio_oe": _U8, "uo_out": _O7},
     "isa L2217 (VIS[ui_in[4]]; ui_in is never masked, VIS = V, V[4] = chip_sync2[4]); L1312, §9.6 L8578 (LISTEN = "
     "LISTEN_EN & V[4]), L8583; not uio_out (L8614-8616)"),
    ("vpin-od", r"u_boundary\$core[0-2]_cfg_0x12", (0, 1, 2, 3), {"uio_oe": _U8, "uio_out": _U8, "uo_out": _O7},
     "isa L1270 (VPIN_OD, cfg 0x12 [3:0]); P8 OE-active L8580-8582; §9.6 L8591 (uio_out = 0 for OD), L8601, L1306-1307 "
     "(uo_out 0 for an open-drain vpin); §9.7 L8635"),
    ("listen-en", r"u_boundary\$chip_listen_en_cpl", (0,), {"uio_oe": _U8, "uo_out": _O7},
     "isa L1299 (LISTEN_EN, stored complemented), L1312, L1441; §9.6 L8578, L8583; not uio_out (L8614-8616)"),
    ("trig-out", r"u_boundary\$chip_tp[01]", (0,), {"uio_out": _U8, "uo_out": _O7},
     "isa L7556 (TRIG_OUT = TP0 | TP1), L7564 (a crossbar source on uo_out[6:0] and uio); §9.6 L8593, L8602; not uio_oe "
     "(L8593: uio_oe = ~LISTEN)"),
    ("attn-latch-kind", r"u_boundary\$chip_latch_kind", None, {"uio_out": _U8, "uo_out": _O7},
     "isa L7548 (ATTN = latch kind != empty, combinational from the divergence latch), L7564; §9.6 L8592, L8602, "
     "L8607-8608 (the divergence latch); not uio_oe (L8592)"),
    ("trace-word", r"u_trace\$trc_word", (12, 13, 14, 15), {"uo_out": _O7},
     "tape §10.1 L1267 (W <= 4 lines), §10.2 L1279-1280 (TRACE[W-1:0] = the top W bits of the word in shift); isa §9.6 "
     "L8603, L8607-8608 (the trace-port registers); uo_out only (L1274-1275)"),
    ("trace-w", r"u_trace\$trc_w", None, {"uo_out": _O7},
     "tape §10.1 L1267 (W, the width of the word in shift), §10.2 L1279-1281; isa §9.6 L8603, L8607-8608"),
    ("trace-left", r"u_trace\$trc_left", None, {"uo_out": _O7},
     "tape §10.2 L1279-1282 (beats of the word; FRAME = 1 in beat 0; idle: TRACE = FRAME = 0); isa §9.6 L8603, "
     "L8607-8608"),
    ("hif-miso", r"u_host_if\$hif_misosh", (7,), {"uo_out": (7,)},
     "isa L1310, L8477, L8483 (uo_out[7] = MISO, driven by host_if, no select)"),
    ("hif-o7", r"u_host_if\$hif_o7_out", (0,), {"uo_out": (7,)},
     "isa §9.14 L8954-8958 (the O7 self-test drives only MISO, uo_out[7])"),
)
# Sources that reach a pad only through asynchronous flip-flop inputs (ARST class): allowed as reset only.
SRC_RESET = (
    ("reset-sync", r"u_reset_sync\$rs_sync", (0,), {"uio_oe": _U8, "uio_out": _U8, "uo_out": _U8},
     "isa §2.17 L1376-1377 (rst_n -> 2-stage synchronizer -> rst_sync -> asynchronous RESET_B of every boundary "
     "flip-flop), L1399 (reset values), L2260"),
)


def src_entries(table, name, idx):
    """The entries of a source table that name this own output bit."""
    return [e for e in table if re.fullmatch(e[1], name) and (e[2] is None or idx in e[2])]


def rtlil_own(text, top):
    """The own output names of the state cells of module `top` in a yosys write_rtlil text: {(cell, port): [(wire, bit
    position) or None (a constant) per bit, LSB first]} for the output ports of flip-flops and latches (Q) and memory
    read ports (DATA, RD_DATA): the wire the cell's output is connected to in RTLIL (yosys proc connects a flip-flop's Q
    to the reg it assigns; write_json merges every alias of that net, which is why the own name is read here). Names as
    yosys write_json writes them (a public name without its backslash). Raises ValueError when the module is not in the
    text or a signal is not understood."""
    def nm(t):
        return t[1:] if t.startswith("\\") else t
    wires, out, cell, mod, found = {}, {}, None, None, False
    depth = 0  # inside a process (switch/case nesting): skipped

    def chunk(toks, i):
        t = toks[i]
        m = re.fullmatch(r"(\d+)'([01xzm-]*)", t)
        if m:
            return [None] * int(m.group(1)), i + 1
        if re.fullmatch(r"-?\d+", t):
            return [None] * 32, i + 1
        if t[0] not in "\\$":
            raise ValueError(f"rtlil signal token {t!r}")
        w = nm(t)
        if w not in wires:
            raise ValueError(f"rtlil wire {t} not declared")
        width, off, upto = wires[w]
        pos = (lambda x: width - 1 - (x - off)) if upto else (lambda x: x - off)
        if i + 1 < len(toks) and toks[i + 1].startswith("["):
            m = re.fullmatch(r"\[(\d+)(?::(\d+))?\]", toks[i + 1])
            if not m:
                raise ValueError(f"rtlil index {toks[i + 1]!r}")
            a = pos(int(m.group(1)))
            b = a if m.group(2) is None else pos(int(m.group(2)))
            lo, hi = min(a, b), max(a, b)
            if lo < 0 or hi >= width:
                raise ValueError(f"rtlil index {toks[i + 1]} out of {w}")
            return [(w, p) for p in range(lo, hi + 1)], i + 2
        return [(w, p) for p in range(width)], i + 1

    def sig(toks, i):
        if toks[i] == "{":
            parts, i = [], i + 1
            while toks[i] != "}":
                c, i = sig(toks, i)
                parts.append(c)
            return [b for c in reversed(parts) for b in c], i + 1  # MSB chunk first in the text
        return chunk(toks, i)
    for ln in text.splitlines():
        toks = ln.split()
        if not toks:
            continue
        k = toks[0]
        if depth:
            if k in ("switch", "process"):
                depth += 1
            elif k == "end":
                depth -= 1
            continue
        if mod is None:
            if k == "module":
                mod = nm(toks[1])
                found = found or mod == top
            continue
        if cell is not None:
            if k == "connect" and mod == top and toks[1] in ("\\Q", "\\DATA", "\\RD_DATA"):
                bl, j = sig(toks, 2)
                if j != len(toks):
                    raise ValueError(f"rtlil connection not understood: {ln.strip()}")
                out[(cell, nm(toks[1]))] = bl
            elif k == "end":
                cell = None
            continue
        if k == "process":
            depth = 1
        elif k == "cell":
            cell = nm(toks[2])
        elif k == "wire" and mod == top:
            width, off, upto, j = 1, 0, False, 1
            while j < len(toks) - 1:
                if toks[j] in ("width", "offset", "input", "output", "inout"):
                    if toks[j] == "width":
                        width = int(toks[j + 1])
                    elif toks[j] == "offset":
                        off = int(toks[j + 1])
                    j += 2
                else:
                    upto = upto or toks[j] == "upto"
                    j += 1
            wires[nm(toks[-1])] = (width, off, upto)
        elif k == "end":
            mod = None
    if not found:
        raise ValueError(f"module {top} not in the rtlil text")
    return out


def _rtlil_sig(toks, i, wires):
    """One RTLIL signal at toks[i] of the current module (wires: name -> (width, offset, upto, direction)): (bits LSB
    first, next index); a bit is (wire, position LSB first) or a constant character. Raises ValueError."""
    if toks[i] == "{":
        parts, i = [], i + 1
        while i < len(toks) and toks[i] != "}":
            c, i = _rtlil_sig(toks, i, wires)
            parts.append(c)
        if i >= len(toks):
            raise ValueError("rtlil concatenation without '}'")
        return [b for part in reversed(parts) for b in part], i + 1  # MSB chunk first in the text
    t = toks[i]
    m = re.fullmatch(r"(\d+)'([01xzm-]*)", t)
    if m:
        n, s = int(m.group(1)), m.group(2)
        if len(s) != n and s == "x":  # write_rtlil writes an all-x constant as N'x (0'x: no bits)
            s = "x" * n
        if len(s) != n:
            raise ValueError(f"rtlil constant {t!r}")
        return list(reversed(s)), i + 1
    if re.fullmatch(r"-?\d+", t):
        return list(reversed(format(int(t) & 0xffffffff, "032b"))), i + 1
    if t[0] not in "\\$":
        raise ValueError(f"rtlil signal token {t!r}")
    w = t[1:] if t.startswith("\\") else t
    if w not in wires:
        raise ValueError(f"rtlil wire {t} not declared")
    width, off, upto = wires[w][:3]
    pos = (lambda x: width - 1 - (x - off)) if upto else (lambda x: x - off)
    if i + 1 < len(toks) and toks[i + 1].startswith("["):
        m = re.fullmatch(r"\[(\d+)(?::(\d+))?\]", toks[i + 1])
        if not m:
            raise ValueError(f"rtlil index {toks[i + 1]!r}")
        a = pos(int(m.group(1)))
        b = a if m.group(2) is None else pos(int(m.group(2)))
        lo, hi = min(a, b), max(a, b)
        if lo < 0 or hi >= width:
            raise ValueError(f"rtlil index {toks[i + 1]} out of {w}")
        return [(w, p) for p in range(lo, hi + 1)], i + 2
    return [(w, p) for p in range(width)], i + 1


def rtlil_top(text):
    """The top module of a yosys write_rtlil text (the one module after `attribute \\top 1`), as written: dict(name,
    wires = {name: (width, offset, upto, port direction or None)}, cells = {name: (type, [(port, bits)])}, conns =
    [(left bits, right bits)] (the module's connect lines, one per line, not merged), procs = the number of processes).
    Names as yosys write_json writes them (a public name without its backslash). Raises ValueError when there is no top
    module or more than one, or a line or signal is not understood."""
    def nm(t):
        return t[1:] if t.startswith("\\") else t
    mods, cur, cell, depth, top_next = [], None, None, 0, False
    for ln in text.splitlines():
        toks = ln.split()
        if not toks or toks[0].startswith("#"):  # a comment line (the "Generated by Yosys" header)
            continue
        k = toks[0]
        if depth:  # inside a process: switch/case nesting
            if k in ("switch", "process"):
                depth += 1
            elif k == "end":
                depth -= 1
            continue
        if cur is None:
            if k == "attribute":
                top_next = top_next or (len(toks) >= 3 and toks[1] == "\\top" and toks[2] == "1")
            elif k == "module":
                cur = dict(name=nm(toks[1]), top=top_next, wires={}, cells={}, conns=[], procs=0)
                mods.append(cur)
                top_next = False
            elif k != "autoidx":
                raise ValueError(f"rtlil line outside a module not understood: {ln.strip()[:80]}")
            continue
        if cell is not None:
            if k == "connect":
                bits, j = _rtlil_sig(toks, 2, cur["wires"])
                if j != len(toks):
                    raise ValueError(f"rtlil cell connection not understood: {ln.strip()[:80]}")
                cur["cells"][cell][1].append((nm(toks[1]), bits))
            elif k == "end":
                cell = None
            elif k != "parameter":
                raise ValueError(f"rtlil cell line not understood: {ln.strip()[:80]}")
            continue
        if k in ("attribute", "memory"):
            continue
        if k == "wire":
            width, off, upto, d, j = 1, 0, False, None, 1
            while j < len(toks) - 1:
                if toks[j] in ("width", "offset", "input", "output", "inout"):
                    if toks[j] == "width":
                        width = int(toks[j + 1])
                    elif toks[j] == "offset":
                        off = int(toks[j + 1])
                    else:
                        d = toks[j]
                    j += 2
                elif toks[j] in ("upto", "signed"):
                    upto = upto or toks[j] == "upto"
                    j += 1
                else:
                    raise ValueError(f"rtlil wire line not understood: {ln.strip()[:80]}")
            cur["wires"][nm(toks[-1])] = (width, off, upto, d)
        elif k == "cell":
            cell = nm(toks[2])
            cur["cells"][cell] = (toks[1], [])
        elif k == "connect":
            lhs, j = _rtlil_sig(toks, 1, cur["wires"])
            rhs, j = _rtlil_sig(toks, j, cur["wires"])
            if j != len(toks) or len(lhs) != len(rhs):
                raise ValueError(f"rtlil connect not understood: {ln.strip()[:80]}")
            cur["conns"].append((lhs, rhs))
        elif k == "process":
            cur["procs"] += 1
            depth = 1
        elif k == "end":
            cur = None
        else:
            raise ValueError(f"rtlil module line not understood: {ln.strip()[:80]}")
    tops = [m for m in mods if m["top"]]
    if len(tops) != 1:
        raise ValueError(f"{len(tops)} top modules (attribute \\top 1) in the rtlil text (need one)")
    return tops[0]


def multi_driven(il, mod, nl=None):
    """MULTI-DRIVER (W7-JFIX7, ruling W7-194; W7-JUDGE-E6 MF15): every bit of the view has at most one driver, whatever
    the values. Two layers, both always run:
      rtlil: il, yosys write_rtlil of the judged netlist (hierarchy, proc -noopt -norom, flatten: no opt pass, so the
        module's connect lines are as the Verilog wrote them, not merged); per wire bit of the top module the drivers are
        counted: the outside for an input or inout port bit, each output or inout cell port bit (directions from
        write_json of the same design, mod), the left side of each connect line (an assign; a flattened port). A bit with
        two or more is red: two assigns (the same value or another, constants included), an assign and a cell output,
        two cell outputs, a driven input port. Red also (fail closed) on a text it cannot read, no top module, a cell
        whose port directions are unknown, a process left, a constant on a connect's left side. il None: not run.
      json: mod, yosys write_json (it merges every connected wire into one bit): a bit driven by two cell outputs, or an
        input-port bit with a cell driver, is red.
    Returns dict(pass, lines, bad = [(label, what)], counts)."""
    bad, counts = [], {}
    rt = None
    if il is not None:
        try:
            rt = rtlil_top(il)
        except ValueError as e:
            bad.append(("rtlil", f"not understood: {e}"))
    if rt is not None:
        wires = rt["wires"]

        def label(b):
            if not isinstance(b, tuple):
                return f"1'{b}"
            width, off, upto, _ = wires[b[0]]
            return f"{b[0]}[{off + width - 1 - b[1] if upto else off + b[1]}]"
        drv = {}
        nin = ncell = nconn = 0
        for w, (width, off, upto, d) in wires.items():
            if d in ("input", "inout"):
                for p in range(width):
                    drv.setdefault((w, p), []).append(f"the {d} port")
                    nin += 1
        cdirs = mod.get("cells", {})
        for cname, (t, ports) in rt["cells"].items():
            dirs = (cdirs.get(cname) or {}).get("port_directions") or {}
            for port, bits in ports:
                d = dirs.get(port)
                if d is None:
                    bad.append((f"cell {cname}", f"{t} port {port}: direction unknown (not in write_json)"))
                    continue
                if d in ("output", "inout"):
                    for k, b in enumerate(bits):
                        if isinstance(b, tuple):
                            drv.setdefault(b, []).append(f"{t} {cname}.{port}[{k}]")
                            ncell += 1
        for lhs, rhs in rt["conns"]:
            for b, s in zip(lhs, rhs):
                if not isinstance(b, tuple):
                    bad.append(("rtlil", f"a constant on the left of a connect (= {label(s)})"))
                    continue
                drv.setdefault(b, []).append(f"assign = {label(s)}")
                nconn += 1
        if rt["procs"]:
            bad.append(("rtlil", f"{rt['procs']} processes left after proc (not judged)"))
        multi = sorted((label(b), ds) for b, ds in drv.items() if len(ds) > 1)
        bad += [(lab, f"drivers {len(ds)}: " + "; ".join(ds[:4]) + (" ..." if len(ds) > 4 else "")) for lab, ds in multi]
        counts.update(top=rt["name"], driven=len(drv), inputs=nin, cells=ncell, conns=nconn, multi=len(multi))
    nl = Netlist(mod) if nl is None else nl
    jm = [(b, ds) for b, ds in nl.driver.items() if len(ds) > 1]
    inb = {b: f"{pn}[{i}]" for pn, v in mod.get("ports", {}).items() if v.get("direction") in ("input", "inout")
           for i, b in enumerate(v.get("bits", [])) if not is_const(b)}
    ji = [(b, nl.driver[b]) for b in inb if nl.driver.get(b)]
    for b, ds in sorted(jm, key=lambda x: str(x[0])):
        bad.append((f"json {nl.pname(b)}", f"cell drivers {len(ds)}: "
                    + "; ".join(f"{nl.cells[c]['type']} {c}.{p}[{k}]" for c, p, k in ds[:4])))
    for b, ds in sorted(ji, key=lambda x: str(x[0])):
        bad.append((f"json {inb[b]}", "an input-port bit driven by "
                    + "; ".join(f"{nl.cells[c]['type']} {c}.{p}[{k}]" for c, p, k in ds[:4])))
    counts.update(json_driven=len(nl.driver), json_multi=len(jm), json_inputs=len(ji))
    ok = not bad
    lines = [f"CONE034 MULTI-DRIVER {lab} {what} NOT-ALLOWED" for lab, what in bad[:40]]
    if len(bad) > 40:
        lines.append(f"CONE034 MULTI-DRIVER ... {len(bad) - 40} more")
    rl = ("rtlil layer not run (no write_rtlil text)" if rt is None and il is None else
          "rtlil not understood" if rt is None else
          f"view as written (write_rtlil of {rt['name']}: connections not merged): wire bits driven {counts['driven']} "
          f"(input ports {counts['inputs']}, cell outputs {counts['cells']}, connect left sides {counts['conns']}), "
          f"multiply driven {counts['multi']}")
    lines.append(f"CONE034 MULTI-DRIVER {'PASS' if ok else 'FAIL'} {rl}; write_json: bits driven {counts['json_driven']}, "
                 f"by two or more cells {counts['json_multi']}, input-port bits with a driver {counts['json_inputs']}; "
                 f"findings {len(bad)}{': ' + '; '.join(lab for lab, _ in bad[:6]) if bad else ''} (every bit one "
                 f"driver, whatever the values; refused anywhere in the view)")
    return dict(lines=lines, bad=bad, counts=counts, **{"pass": ok})


def src_records(nl, mod):
    """Every state output bit (flip-flop, latch, memory output) in the same-cycle cone of a pad bit: {(cell, port, k):
    dict(bit, type, data = {(family, pad bit)} reached through a path without asynchronous flip-flop inputs, arst = the
    pad bits it reaches only through them)}; and the union of the full cones per family."""
    rec, fam = {}, {}
    for o in OUTS:
        fam[o] = set()
        for i, b in enumerate(mod.get("ports", {}).get(o, {}).get("bits", [])):
            if is_const(b):
                continue
            full, data = trace(nl, [b]), trace(nl, [b], follow_async=False)
            fam[o] |= full
            for x in full:
                for cname, port, k in nl.driver.get(x, []):
                    t = nl.cells[cname]["type"]
                    if is_ff(t) or is_latch(t) or t in MEM:
                        e = rec.setdefault((cname, port, k), dict(bit=x, type=t, data=set(), arst=set()))
                        e["data" if x in data else "arst"].add((o, i))
    return rec, fam


def _pads(s):
    return ",".join(f"{o}[{ranges(i for oo, i in s if oo == o)}]" for o in OUTS if any(oo == o for oo, _ in s))


def src_gate(nl, rec, own):
    """SRC-GATE: each source bit named by its own output name (own: rtlil_own() of the judged netlist; a bit whose own
    name is unknown, or not an alias of the bit in the netlist, is never allowed), checked per pad bit: data pads
    against SRC_ALLOW, ARST-only pads against SRC_RESET. Returns dict(pass, lines, notallowed, unknown)."""
    rows, aliases, unknown = {}, {}, 0
    for (cname, port, k), e in rec.items():
        b, oname = e["bit"], None
        ob = (own or {}).get((cname, port))
        if ob is not None and k < len(ob) and ob[k] is not None:
            al = {(n, kk) for _, n, kk in nl.names.get(b, [])}
            if ob[k] in al:
                oname = ob[k]
        if oname is None:
            unknown += 1
            n, i = nl.pname2(b)
            label, ownknown = (n, i), False
        else:
            label, ownknown = oname, True
        pub = sorted(f"{n}[{kk}]" for h, n, kk in nl.names.get(b, []) if not h and (n, kk) != label)
        hid = sum(1 for h, n, kk in nl.names.get(b, []) if h)
        if pub or hid:
            aliases[label] = (pub, hid)
        for cls, table in (("data", SRC_ALLOW), ("arst", SRC_RESET)):
            pads = e[cls]
            if not pads:
                continue
            ents = src_entries(table, *label) if ownknown else []
            allowed = {(o, i) for en in ents for o, ix in en[3].items() for i in ix}
            bad = frozenset(pads - allowed)
            key = (cls, label[0], e["type"], frozenset(pads), bad, tuple(en[0] for en in ents), ownknown)
            rows.setdefault(key, set()).add(label[1])
    lines, notallowed = [], []
    for (cls, name, t, pads, bad, eids, ownknown), ix in sorted(rows.items(), key=lambda kv: (kv[0][0], kv[0][1], min(kv[1]))):
        lab = f"{cls} {name}[{ranges(ix)}]"
        tail = "" if ownknown else " (own output name unknown: alias label)"
        if bad:
            notallowed.append(f"{lab} pads={_pads(bad)}")
            lines.append(f"CONE034 SRC {lab} {t} pads={_pads(pads)} NOT-ALLOWED on {_pads(bad)}"
                         f"{' (entries ' + ' '.join(eids) + ' cover the rest)' if eids else ''}{tail}")
        else:
            cites = "; ".join(f"{en[0]}: {en[4]}" for en in (SRC_ALLOW if cls == "data" else SRC_RESET) if en[0] in eids)
            lines.append(f"CONE034 SRC {lab} {t} pads={_pads(pads)} allowed {' '.join(eids)} ({cites})")
    for (n, i), (pub, hid) in sorted(aliases.items()):
        lines.append(f"CONE034 SRC-ALIASES {n}[{i}]: {' '.join(pub) if pub else '-'} (other public names {len(pub)}, "
                     f"internal names {hid})")
    nd = sum(1 for e in rec.values() if e["data"])
    na = sum(1 for e in rec.values() if e["arst"])
    ok = not notallowed and unknown == 0
    lines.append(f"CONE034 SRC-GATE {'PASS' if ok else 'FAIL'} sources: data bits {nd}, reset-only (ARST class) bits "
                 f"{sum(1 for e in rec.values() if e['arst'] and not e['data'])} (bits with ARST pads {na}); own name "
                 f"unknown {unknown}; not allowed {len(notallowed)}{': ' + '; '.join(notallowed) if notallowed else ''}")
    return dict(lines=lines, notallowed=notallowed, unknown=unknown, **{"pass": ok})


def own_label(nl, own, key, b):
    """The own output name (name, bit) of state output bit b of (cell, port, bit) key, or None when unknown or not an
    alias of b in the netlist (as src_gate names a source)."""
    obits = (own or {}).get(key[:2]) or []
    lab = obits[key[2]] if key[2] < len(obits) else None
    return lab if lab is not None and lab in {(n, kk) for _, n, kk in nl.names.get(b, [])} else None


PER_BIT_INPUTS = ("D", "SET", "CLR", "AD")
# W7-JFIX4 step 2 (isa L2219 "the readback stages feed only VIS and M"; §1.5 L402-404): the nets of the stages' two
# sinks, by exact name in the flattened chip (u_boundary$chip_vis = VIS; chip_m = M, tt/src: chip_sync2 & ~{rbe2, 0}).
# SRC-FANIN does not trace through their bits; a name that is absent cuts nothing (fail closed).
STAGE_SINKS = ("u_boundary$chip_vis", "chip_m")


def state_inputs(c, k):
    """The input bits of a state cell that act on its output bit k: the per-bit inputs (D, SET, CLR, AD) of a word-level
    flip-flop or latch at bit k, every bit of every other input (enable, synchronous and asynchronous reset, load, clock;
    gate-level cells and memories: every input)."""
    t, dirs, cn = c["type"], c.get("port_directions", {}), c.get("connections", {})
    out = []
    for pn, bits in cn.items():
        if dirs.get(pn) != "input":
            continue
        out += bits[k:k + 1] if (pn in PER_BIT_INPUTS and not t.startswith("$_") and t not in MEM) else bits
    return [b for b in out if not is_const(b)]


def src_fanin(nl, rec, own, stage, sg):
    """W7-JFIX4 (ruling W7-179; W7-JUDGE-E3 S04, A07; isa L2217-2219): a source allowed by its own name must not be fed by
    a readback stage. For every source bit whose own output name has an entry of SRC_ALLOW (data pads) or SRC_RESET
    (ARST-only pads), the combinational fan-in (trace(): stops at flip-flop outputs and synchronous memory reads) of the
    inputs that act on that bit (state_inputs: D, and enable, set, reset, load and clock) must hold no readback-stage bit
    (stage: the named stages and their copies by next-state function). Reading of isa L2217-2219: the list names the
    registers the pads are functions of "in that cycle" and "the readback stages feed only VIS and M", so a listed
    register loaded in the previous cycle from a stage bit (a delay, S04) or a function of one (its inverse, A07) is a
    path from rbv/rbe to a pad, which L2219 says does not exist. The same line names VIS and M as the stages' sinks
    (VIS feeds the cores' instructions, M the divergence detection, both legitimately into out, oe, latch kind, TP0):
    the trace stops at the bits of STAGE_SINKS, so a stage bit is a finding only on a path that avoids VIS and M
    (W7-JFIX4 step 2; the product 6853e64e fails without the cut: 27 bits). Updates sg in place: sg["fedby"] = [(source, [stage
    bits])], CONE034 SRC-FANIN lines before the SRC-GATE line, the gate red on a finding."""
    fed, checked, via = [], 0, 0
    cut = {n: [b for b in (nl.net(n) or []) if not is_const(b)] for n in STAGE_SINKS}
    stop = frozenset(b for v in cut.values() for b in v)
    for key, e in sorted(rec.items(), key=lambda kv: str(kv[0])):
        lab = own_label(nl, own, key, e["bit"])
        if lab is None:
            continue  # an unknown own name is red in src_gate already
        if not ((e["data"] and src_entries(SRC_ALLOW, *lab)) or (e["arst"] and src_entries(SRC_RESET, *lab))):
            continue
        checked += 1
        c = nl.cells[key[0]]
        cone = trace(nl, state_inputs(c, key[2]), stop=stop)
        via += bool(cone & stop)
        hits = sorted({stage[b] for b in cone if b in stage})
        if hits:
            fed.append((f"{lab[0]}[{lab[1]}]", [f"{s}[{i}]" for s, i in hits], c["type"]))
    lines = [f"CONE034 SRC-FANIN {who} {t} fed by readback stage bits {' '.join(st[:8])}"
             f"{' ...' if len(st) > 8 else ''} (isa L2217-2219: the readback stages feed only VIS and M; a listed source "
             f"loaded from a stage on a path that avoids VIS and M is a path from rbv/rbe to a pad)" for who, st, t in fed]
    lines.append(f"CONE034 SRC-FANIN-SUMMARY listed source bits checked {checked}; cut at "
                 f"{', '.join(f'{n} {len(v)} bits' for n, v in cut.items())}; through VIS/M {via}; "
                 f"fed by readback {len(fed)}"
                 f"{': ' + ' '.join(who for who, _, _ in fed[:8]) if fed else ''}")
    gate = sg["lines"].pop() if sg["lines"] and sg["lines"][-1].startswith("CONE034 SRC-GATE ") else None
    sg["lines"] += lines
    if fed:
        sg["pass"] = False
    if gate is not None:
        if fed:
            gate = gate.replace("CONE034 SRC-GATE PASS ", "CONE034 SRC-GATE FAIL ", 1) + f"; fed by readback {len(fed)}"
        sg["lines"].append(gate)
    sg["fedby"] = [(who, st) for who, st, _ in fed]
    return sg


# W7-JFIX6 (ruling W7-188; W7-ZREV F2): the places each readback stage may reach (isa L2159-2166, L404, tape.md:264-280)
NEXT_STAGE = {"u_boundary$chip_rbv1": "u_boundary$chip_rbv2", "u_boundary$chip_rbe1": "u_boundary$chip_rbe2"}
STAGE_PLACES = {"u_boundary$chip_rbv2": ("u_boundary$chip_vis",),             # VIS_u = mask_u ? rbv2_u : V_u
                "u_boundary$chip_rbe2": ("u_boundary$chip_vis", "chip_m")}    # and M_u = V_u AND NOT rbe2_u
V_NET, MASK_NET = "chip_sync2", "u_boundary$chip_rbe2"
# the VIS and M nets by exact name for STAGE-FANOUT, M-CONE and M-FUNC (their own constants: SRC-FANIN's STAGE_SINKS is
# its cut, W7-190 item 3)
VIS_NET, M_NET = "u_boundary$chip_vis", "chip_m"
V_UIO, M_WIDTH = 5, 13  # V and M bit order (tape.md:264-269): 0-4 ui_in[0..4], 5-12 uio_in[0..7]; uio u is bit u + 5


def is_state(t):
    """A cell whose inputs end a same-cycle fan-out (STAGE-FANOUT): flip-flops, latches, memories, cells without outputs."""
    return is_ff(t) or is_latch(t) or t in MEM or t in NO_OUT


def state_place(nl, own, cname, pn, j):
    """(label, output bit or None) of input bit j of port pn of state cell cname: the output bit it acts on (per-bit
    inputs D, SET, CLR, AD of a word-level cell, every input of a gate-level one) named by its own output name."""
    c = nl.cells[cname]
    t, dirs, cn = c["type"], c.get("port_directions", {}), c.get("connections", {})
    outs = [(op, bits) for op, bits in cn.items() if dirs.get(op) in ("output", "inout")]
    if not outs:
        return f"{t} {pn}[{j}] of cell {cname}", None
    op, ob = outs[0]
    perbit = (pn in PER_BIT_INPUTS or t.startswith("$_")) and t not in MEM
    k = (j if j < len(ob) else 0) if perbit else 0
    q = ob[k] if k < len(ob) else None
    if q is None or is_const(q):
        return f"{t} {pn}[{j}] of cell {cname}", None
    lab = own_label(nl, own, (cname, op, k), q)
    name = f"{lab[0]}[{lab[1]}]" if lab else nl.pname(q)
    return (f"{t} {pn} of {name}" if perbit else f"{t} {pn}[{j}] of {name} (all bits of the cell)"), q


def stage_fanout(nl, mod, stage, own=None):
    """STAGE-FANOUT (W7-JFIX6, ruling W7-188; W7-ZREV F2; isa L2218 "the readback stages feed only VIS and M"): for every
    readback-stage bit (stage: the named stages and their copies by next-state function, as SRC-FANIN uses them), its
    combinational fan-out (Netlist.deps forward, bit-exact as the cone) up to the next state inputs (flip-flop, latch,
    memory inputs; cells without outputs) and the output ports; the bits of the nets named exactly u_boundary$chip_vis
    and chip_m end a path. Allowed places, bit- and stage-exact (isa L2159-2166: rbv1_u -> rbv2_u, rbe1_u -> rbe2_u,
    M_u = V_u AND NOT rbe2_u, VIS_u = rbe2_u ? rbv2_u : V_u; isa L404 and tape.md:264-269: uio u is bit u + 5 of VIS
    and M): rbv1[u] and rbe1[u] only the D input of a bit of the next stage with the same u (named or a copy); rbv2[u]
    only VIS[u+5]; rbe2[u] only VIS[u+5] and M[u+5]. Anything else is red: a flip-flop that is not the next stage (a
    delay of a stage, the two-flip-flop path of W7-ZREV P-b), another input of the next stage, a latch, a memory, an
    output port, VIS or M at another bit. Returns dict(pass, lines, bad = [(stage bit, place)], counts)."""
    readers = {}
    for cname, c in nl.cells.items():
        dirs = c.get("port_directions", {})
        for pn, bits in c.get("connections", {}).items():
            if dirs.get(pn) in ("input", "inout"):
                for j, b in enumerate(bits):
                    if not is_const(b):
                        readers.setdefault(b, []).append((cname, pn, j))
    sinks = {}
    for n in (VIS_NET, M_NET):
        for i, b in enumerate(nl.net(n) or []):
            if not is_const(b):
                sinks.setdefault(b, []).append((n, i))
    ports = {}
    for pn, v in mod.get("ports", {}).items():
        if v.get("direction") in ("output", "inout"):
            for i, b in enumerate(v.get("bits", [])):
                if not is_const(b):
                    ports.setdefault(b, []).append(f"{pn}[{i}]")
    counts = {"stage bits": len(stage), "next": 0, "vis": 0, "m": 0, "bad": 0}
    reached, bad, badst, named = {"next": set(), "vis": set(), "m": set()}, [], [], 0
    for sb, (s, u) in sorted(stage.items(), key=lambda kv: (kv[1], str(kv[0]))):
        nb = nl.net(s) or []
        isnamed = u < len(nb) and nb[u] == sb
        named += isnamed
        slab = f"{s}[{u}]" if isnamed else f"{nl.pname(sb)} (copy of {s}[{u}])"
        places, seen, stack = set(), {sb}, [sb]
        while stack:
            b = stack.pop()
            for p in ports.get(b, []):
                places.add(("port", p))
            if b in sinks:
                places.update(("sink", n, i) for n, i in sinks[b])
                continue
            for cname, pn, j in readers.get(b, []):
                c = nl.cells[cname]
                if is_state(c["type"]):
                    places.add(("state", cname, pn, j))
                    continue
                for op, obits in c["connections"].items():
                    if c["port_directions"].get(op) not in ("output", "inout"):
                        continue
                    for k, ob in enumerate(obits):
                        if not is_const(ob) and ob not in seen and b in nl.deps(cname, op, k)[0]:
                            seen.add(ob)
                            stack.append(ob)
        for pl in sorted(places, key=str):
            if pl[0] == "sink":
                kind, plab = ("vis" if pl[1] == VIS_NET else "m"), f"{pl[1]}[{pl[2]}]"
                ok = pl[1] in STAGE_PLACES.get(s, ()) and pl[2] == u + V_UIO
            elif pl[0] == "state":
                plab, q = state_place(nl, own, *pl[1:])
                t = nl.cells[pl[1]]["type"]
                kind = "next"
                ok = (s in NEXT_STAGE and is_ff(t) and pl[2] == "D" and q is not None
                      and stage.get(q) == (NEXT_STAGE[s], u))
            else:
                kind, plab, ok = "port", f"output {pl[1]}", False
            if ok:
                counts[kind] += 1
                reached[kind].add(plab)
            else:
                counts["bad"] += 1
                bad.append((slab, plab))
                badst.append(s)
    allowed = {s: (f"D of {NEXT_STAGE[s]}[u]" if s in NEXT_STAGE else
                   " and ".join(f"{n}[u+{V_UIO}]" for n in STAGE_PLACES.get(s, ()))) for s in RB}
    lines = [f"CONE034 STAGE-FANOUT {sl} reaches {pl} NOT-ALLOWED (allowed for {s}[u]: {allowed.get(s) or 'nothing'})"
             for (sl, pl), s in zip(bad[:40], badst)]
    if len(bad) > 40:
        lines.append(f"CONE034 STAGE-FANOUT ... {len(bad) - 40} more not-allowed places")
    ok = not bad
    lines.append(f"CONE034 STAGE-FANOUT {'PASS' if ok else 'FAIL'} stage bits {len(stage)} (named {named}, copies "
                 f"{len(stage) - named}); places reached ((stage bit, place) pairs): next-stage D {counts['next']} "
                 f"({len(reached['next'])} bits), {VIS_NET} {counts['vis']} ({len(reached['vis'])} bits), "
                 f"{M_NET} {counts['m']} ({len(reached['m'])} bits), not allowed {counts['bad']}"
                 f"{': ' + '; '.join(f'{a} -> {b}' for a, b in bad[:4]) if bad else ''} (isa L2218: the readback stages "
                 f"feed only VIS and M; places bit- and stage-exact by isa L2159-2166, L404)")
    return dict(lines=lines, bad=bad, counts=counts, **{"pass": ok})


def m_cone(nl, own=None):
    """M-CONE (W7-JFIX6, ruling W7-188; W7-ZREV F2; tape.md:280 "M(c) = V(c) AND NOT mask(c)", mask = rbe2, bit order
    tape.md:264-269): the combinational fan-in (trace(), data cone: a flip-flop's asynchronous inputs not followed, as
    SRC-GATE's data class) of every bit of the net named exactly chip_m ends only at state outputs or ports; of those,
    M[i] may hold only V[i] (chip_sync2[i]) and, for i >= 5, the mask bit u_boundary$chip_rbe2[i-5]. Anything else is red:
    another register, a port, an undriven bit, a constant M bit, a latch or memory on the way, and chip_m, chip_sync2 or
    rbe2 absent or not 13, 13, 8 bits wide (fail closed). Returns dict(pass, lines, bad = [(M bit, input)], counts)."""
    m, v, k = nl.net(M_NET), nl.net(V_NET), nl.net(MASK_NET)
    bad, vs, ks = [], set(), set()
    inport = {b: f"input {pn}[{i}]" for pn, pv in nl.mod.get("ports", {}).items() if pv.get("direction") == "input"
              for i, b in enumerate(pv.get("bits", [])) if not is_const(b)}
    if not m or len(m) != M_WIDTH or not v or len(v) != M_WIDTH or not k or len(k) != M_WIDTH - V_UIO:
        bad.append((M_NET, f"absent or of the wrong width: {M_NET} {len(m or [])}, {V_NET} "
                    f"{len(v or [])}, {MASK_NET} {len(k or [])} bits (need {M_WIDTH}, {M_WIDTH}, {M_WIDTH - V_UIO})"))
        m = []
    for i, b in enumerate(m):
        if is_const(b):
            bad.append((f"{M_NET}[{i}]", f"the constant {b}"))
            continue
        allowed = {v[i]} | ({k[i - V_UIO]} if i >= V_UIO else set())
        for x in sorted(trace(nl, [b], follow_async=False), key=str):
            drv = nl.driver.get(x, [])
            for cname, port, j in drv:
                t = nl.cells[cname]["type"]
                if is_latch(t) or t in MEM:
                    bad.append((f"{M_NET}[{i}]", f"through {t} {cname}"))
            if drv and not any(nl.deps(cname, port, j)[1] for cname, port, j in drv):
                continue  # combinational: traced through
            if x in allowed:
                (vs if x == v[i] else ks).add(x)
                continue
            lab = next((own_label(nl, own, d, x) for d in drv if own_label(nl, own, d, x)), None)
            bad.append((f"{M_NET}[{i}]", inport.get(x) or (f"{lab[0]}[{lab[1]}]" if lab else nl.pname(x))))
    counts = {"bits": len(m), "v": len(vs), "mask": len(ks), "bad": len(bad)}
    lines = [f"CONE034 M-CONE {mb} fan-in holds {what} NOT-ALLOWED (allowed: {V_NET}[i] and, for i >= {V_UIO}, "
             f"{MASK_NET}[i-{V_UIO}])" for mb, what in bad[:40]]
    if len(bad) > 40:
        lines.append(f"CONE034 M-CONE ... {len(bad) - 40} more")
    ok = not bad
    lines.append(f"CONE034 M-CONE {'PASS' if ok else 'FAIL'} {M_NET} bits {len(m)}; fan-in inputs: V ({V_NET}) "
                 f"{len(vs)} bits, mask ({MASK_NET}) {len(ks)} bits, not allowed {len(bad)}"
                 f"{': ' + '; '.join(f'{a} <- {b}' for a, b in bad[:4]) if bad else ''} (tape.md:280: M(c) = V(c) AND "
                 f"NOT mask(c), mask = rbe2, isa L2163-2164; bit order tape.md:264-269)")
    return dict(lines=lines, bad=bad, counts=counts, **{"pass": ok})


class MFuncError(Exception):
    """A chip_m bit M-FUNC cannot evaluate (fail closed)."""


def m_eval(nl, root, env):
    """The value of bit root under env (bit -> 0/1, the inputs), by cell_expr() over its combinational cone. Raises
    MFuncError on anything it cannot evaluate: a bit outside env that is a state output, a port or undriven (a missing or
    extra input), a cell type cell_expr does not model, an x/z constant, a multiply driven bit, a combinational loop."""
    memo, active = {}, set()

    def ev(e):
        if isinstance(e, tuple):
            a = [ev(x) for x in e[1:]]
            op = e[0]
            if op == "not":
                return 1 - a[0]
            if op == "and":
                return a[0] & a[1]
            if op == "or":
                return a[0] | a[1]
            if op == "xor":
                return a[0] ^ a[1]
            if op == "mux":
                return a[2] if a[0] else a[1]
            raise MFuncError(f"operator {op} not evaluable")
        if is_const(e):
            if e in ("0", "1"):
                return int(e)
            raise MFuncError(f"constant {e!r} not evaluable")
        if e in env:
            return env[e]
        if e in memo:
            return memo[e]
        if e in active:
            raise MFuncError(f"combinational loop at {nl.pname(e)}: not evaluable")
        drv = nl.driver.get(e, [])
        if len(drv) != 1:
            raise MFuncError(f"{nl.pname(e)} has {len(drv)} drivers (an input other than V[i] and rbe2[i-5]): not evaluable")
        cname, port, k = drv[0]
        c = nl.cells[cname]
        x = cell_expr(c, k)
        if x is None:
            raise MFuncError(f"{nl.pname(e)} from {c['type']} {cname} (a state output other than V[i] and rbe2[i-5], or a "
                             f"cell type not modelled): not evaluable")
        active.add(e)
        memo[e] = ev(x)
        active.discard(e)
        return memo[e]
    try:
        return ev(root)
    except RecursionError:
        raise MFuncError(f"cone of {nl.pname(root)} too deep: not evaluable")


def m_func(nl):
    """M-FUNC (W7-JFIX6 round 2, ruling W7-190; tape.md:280 "M(c) = V(c) AND NOT mask(c)", mask = rbe2, isa L2163-2164,
    bit order tape.md:264-269): every bit of the net named exactly chip_m is evaluated over all values of its inputs, V[i]
    (chip_sync2[i]) and, for i >= 5, rbe2[i-5] (m_eval: the cell semantics of cell_expr, exhaustive, 2 or 4 rows), and
    must equal V[i] (i < 5) or V[i] AND NOT rbe2[i-5] (i >= 5) in every row. Red on a mismatch (the first wrong row is
    named), on anything m_eval cannot evaluate, and on chip_m, chip_sync2, rbe2 absent or not 13, 13, 8 bits (fail
    closed). Returns dict(pass, lines, bad = [(M bit, finding)], counts)."""
    m, v, k = nl.net(M_NET), nl.net(V_NET), nl.net(MASK_NET)
    bad, rows, nmis, nune = [], 0, 0, 0
    if not m or len(m) != M_WIDTH or not v or len(v) != M_WIDTH or not k or len(k) != M_WIDTH - V_UIO:
        bad.append((M_NET, f"absent or of the wrong width: {M_NET} {len(m or [])}, {V_NET} {len(v or [])}, {MASK_NET} "
                    f"{len(k or [])} bits (need {M_WIDTH}, {M_WIDTH}, {M_WIDTH - V_UIO})"))
        m = []
    for i, b in enumerate(m):
        ins = [v[i]] + ([k[i - V_UIO]] if i >= V_UIO else [])
        names = ["V"] + ([f"rbe2[{i - V_UIO}]"] if i >= V_UIO else [])
        try:
            if is_const(b) or any(is_const(x) for x in ins):
                raise MFuncError("the M bit or an input is a constant net: not evaluable")
            for r in range(1 << len(ins)):
                vals = [(r >> (len(ins) - 1 - j)) & 1 for j in range(len(ins))]
                got = m_eval(nl, b, dict(zip(ins, vals)))
                want = vals[0] if i < V_UIO else vals[0] & (1 - vals[1])
                rows += 1
                if got != want:
                    nmis += 1
                    bad.append((f"{M_NET}[{i}]", " ".join(f"{n}={x}" for n, x in zip(names, vals))
                                + f": got {got}, want {want}"))
                    break
        except MFuncError as e:
            nune += 1
            bad.append((f"{M_NET}[{i}]", str(e)))
    counts = {"bits": len(m), "rows": rows, "mismatch": nmis, "unevaluable": nune}
    lines = [f"CONE034 M-FUNC {mb} {what} NOT-ALLOWED (want {V_NET}[i], AND NOT {MASK_NET}[i-{V_UIO}] for i >= {V_UIO})"
             for mb, what in bad[:40]]
    ok = not bad
    lines.append(f"CONE034 M-FUNC {'PASS' if ok else 'FAIL'} {M_NET} bits {len(m)}; truth-table rows evaluated {rows} "
                 f"(bits 0-{V_UIO - 1}: M = V, 2 rows; bits {V_UIO}-{M_WIDTH - 1}: M = V AND NOT rbe2[i-{V_UIO}], 4 rows); "
                 f"mismatches {nmis}, not evaluable {nune}{', absent' if counts['bits'] == 0 else ''}"
                 f"{': ' + '; '.join(f'{a} {b}' for a, b in bad[:3]) if bad else ''} (tape.md:280: M(c) = V(c) AND NOT "
                 f"mask(c), mask = rbe2)")
    return dict(lines=lines, bad=bad, counts=counts, **{"pass": ok})


def verdict(r):
    """PIN-034 as judged (W7-JFIX3, W7-JFIX6, W7-JFIX7): pass iff MULTI-DRIVER passes, no readback-stage bit is in the
    cone, SRC-GATE passes, and STAGE-FANOUT, M-CONE and M-FUNC pass."""
    if not r["md"]["pass"]:  # W7-JFIX7: a multiply driven bit anywhere in the view
        return "fail"
    if not (r["sf"]["pass"] and r["mc"]["pass"]):  # W7-JFIX6
        return "fail"
    if not r["mf"]["pass"]:  # W7-JFIX6 round 2: M-FUNC
        return "fail"
    return "pass" if not r["hits"] and r["sg"]["pass"] else "fail"


def analyse(mod, gates=None, functional=True, guards=True, exh=None, own=None, il=None, md=None):
    """The PIN-034 check on one yosys-JSON module (gates: the gate-level netlist of the same design for the A13 b check,
    default the module itself; functional False: named stages only, for the DIAG netlist; own: rtlil_own() of the same
    netlist, the own output names for SRC-GATE; il: yosys write_rtlil of the same netlist for MULTI-DRIVER, md: its
    result if already computed). Returns a dict; 'error' set on a vacuity or netlist problem; 'sg' the SRC-GATE result
    (W7-JFIX3); 'md' MULTI-DRIVER's (W7-JFIX7; with guards off, the DIAG netlist, not run and not red)."""
    exh = EXH_MAX if exh is None else exh
    nl = Netlist(mod)
    r = dict(error=None, rbc=[], must=[], hits=[], copies=[], a3=[], ncells=len(nl.cells), srcs={}, selfbad=[],
             undecided=[], fstats={}, nl=nl, srcrec={},
             sg=dict(lines=[], notallowed=[], unknown=0, fedby=[], **{"pass": False}),
             sf=dict(lines=[], bad=[], counts={}, **{"pass": False}), mc=dict(lines=[], bad=[], counts={}, **{"pass": False}),
             mf=dict(lines=[], bad=[], counts={}, **{"pass": False}),
             md=dict(lines=["CONE034 MULTI-DRIVER not run (guards off)"], bad=[], counts={}, **{"pass": not guards}))
    if nl.unknown:
        r["error"] = f"cells without port directions (not flattened?): {' '.join(nl.unknown[:5])}"
        return r
    if guards:  # W7-JFIX7: every bit one driver (red, not an error: the other checks still run here)
        r["md"] = md if md is not None else multi_driven(il, mod, nl)
    if guards:
        cout = [f"{n}.{p}[{k}]={b}" for n, c in nl.cells.items() for p, bits in c.get("connections", {}).items()
                if c.get("port_directions", {}).get(p) in ("output", "inout") for k, b in enumerate(bits)
                if b in ("0", "1")]
        pin = [f"{n}[{k}]={b}" for n, v in mod.get("ports", {}).items() if v.get("direction") == "input"
               for k, b in enumerate(v.get("bits", [])) if is_const(b)]
        if cout or pin:
            r["error"] = (f"const-driver: constant cell-output bits {len(cout)} {' '.join(cout[:4])}; constant "
                          f"input-port bits {len(pin)} {' '.join(pin[:4])}")
            return r
    # flip-flop bits: q -> (d, cell)
    ffq = {}
    for name, c in nl.cells.items():
        if is_ff(c["type"]):
            cn = c["connections"]
            for k, q in enumerate(cn.get("Q", [])):
                if not is_const(q):
                    ffq[q] = (cn["D"][k] if k < len(cn.get("D", [])) else "x", name)
    stage = {}  # q bit -> label (stage name, index)
    src = {}    # label -> data source of the named stage bit
    notff = []
    for s in RB:
        bits = nl.net(s) or []
        r["rbc"].append(len([b for b in bits if not is_const(b)]))
        for k, b in enumerate(bits):
            if is_const(b):
                continue
            if b not in ffq:
                notff.append(f"{s}[{k}]")
                continue
            stage[b] = (s, k)
            src[(s, k)] = nl.peel(ffq[b][0], b)
    if min(r["rbc"]) < 8 or notff:
        r["error"] = (f"readback bits per stage {r['rbc']} (need >= 8 each)"
                      + (f"; not flip-flop outputs: {' '.join(notff[:8])}" if notff else ""))
    # stage copies by next-state function (A13 b)
    if functional and r["error"] is None:
        gl = nl if gates is None else Netlist(gates)
        try:
            fc = func_copies(nl, gl, stage, src, exh)
        except RuntimeError as e:
            fc = dict(copies=[], selfbad=[], undecided=[str(e)], error=None, stats={})
        r["fstats"] = fc["stats"]
        if fc["error"]:
            r["error"] = "netlist: " + fc["error"]
            return r
        r["selfbad"], r["undecided"] = fc["selfbad"], fc["undecided"]
        if fc["selfbad"]:
            r["error"] = ("stage-function: named stage bits not found copies of their own data function: "
                          + " ".join(f"{lab[0].split('$')[-1]}[{lab[1]}]" for lab in fc["selfbad"][:8]))
            return r
        if fc["undecided"]:
            r["error"] = f"undecided: {len(fc['undecided'])} stage-copy queries undecided: {fc['undecided'][:4]}"
            return r
        for jq, lab, cname in fc["copies"]:
            stage[jq] = lab
            r["copies"].append((jq, lab, cname))
    # the cone, per pad bit and per pad family; the state outputs in it (SRC-GATE, W7-JFIX3)
    rec, fam = src_records(nl, mod)
    seen = set().union(*fam.values())
    for o in OUTS:
        found = {}  # the W7-JFIX2 DIAG-SRC view (alias labels, per family), kept for diag_src_lines()
        for (cname, port, k), e in rec.items():
            if any(oo == o for oo, _ in e["data"] | e["arst"]):
                n, i = nl.pname2(e["bit"])
                found.setdefault((n, e["type"]), set()).add(i)
        r["srcs"][o] = found
    r["srcrec"] = rec
    r["sg"] = src_gate(nl, rec, own)
    src_fanin(nl, rec, own, stage, r["sg"])  # W7-JFIX4: a listed source fed by a readback stage is red
    r["sf"] = stage_fanout(nl, mod, stage, own)  # W7-JFIX6: the stages feed only the next stage, VIS and M (isa L2218)
    r["mc"] = m_cone(nl, own)  # W7-JFIX6: M = V AND NOT mask, by fan-in (tape.md:280)
    r["mf"] = m_func(nl)  # W7-JFIX6 round 2: M = V AND NOT mask, by function (tape.md:280)
    if not seen:
        r["error"] = "no output port bits of " + "/".join(OUTS)
        return r
    r["hits"] = sorted((b, stage[b]) for b in seen if b in stage)
    r["must"] = [len(nl.prefix_bits(m) & seen) for m in MUST]
    if r["error"] is None and min(r["must"]) < 1:
        r["error"] = "vacuous cone"
    # A3: latches and asynchronous memory reads, whether a readback stage reaches them, whether in the cone
    for name, c in nl.cells.items():
        t = c["type"]
        if is_latch(t) or (t in ("$memrd", "$memrd_v2") and is_async_read(c)) or (
                t in ("$mem", "$mem_v2") and not all(pbit(c["parameters"].get("RD_CLK_ENABLE", "0"), q)
                                                     for q in range(pint(c["parameters"].get("RD_PORTS", "0"))))):
            dirs, cn = c.get("port_directions", {}), c["connections"]
            outs = [b for pn, bits in cn.items() if dirs.get(pn) == "output" for b in bits if not is_const(b)]
            back, st2 = set(), []
            for ob in outs:
                for cname, port, k in nl.driver.get(ob, []):
                    st2 += nl.deps(cname, port, k)[0]
            reach = False
            while st2:
                b = st2.pop()
                if is_const(b) or b in back:
                    continue
                back.add(b)
                if b in stage:
                    reach = True
                    break
                for cname, port, k in nl.driver.get(b, []):
                    st2 += nl.deps(cname, port, k)[0]
            r["a3"].append((name, t, reach, any(b in seen for b in outs)))
    return r


def report(r):
    nl = r["nl"]
    lst = " ".join(f"{nl.name(b)}={lab[0].split('$')[-1]}[{lab[1]}]" for b, lab in r["hits"][:8])
    cop = " ".join(f"{nl.name(q)}~{lab[0].split('$')[-1]}[{lab[1]}]" for q, lab, _ in r["copies"][:8])
    return lst, cop


def ranges(ix):
    ix, out = sorted(ix), []
    for i in ix:
        if out and out[-1][1] == i - 1:
            out[-1][1] = i
        else:
            out.append([i, i])
    return ",".join(f"{a}" if a == b else f"{a}:{b}" for a, b in out)


def diag_src_lines(r):
    """DIAG-SRC lines (W7-JFIX2, not a gate; alias labels by pname2): per pad family, every flip-flop and memory output
    in its combinational cone. No longer printed by main() since W7-JFIX3 (SRC-GATE, src_gate()); kept for its self-test."""
    lines = []
    for o in OUTS:
        found = r["srcs"].get(o, {})
        na = []
        for (n, t), ix in sorted(found.items()):
            cats = {src_category(n, i) for i in ix}
            bad = sorted(i for i in ix if src_category(n, i) is None)
            good = sorted(set(ix) - set(bad))
            if good:
                lines.append(f"CONE034 DIAG-SRC {o} {n}[{ranges(good)}] {t} allowed ({'; '.join(sorted(c for c in cats if c))})")
            if bad:
                na.append(f"{n}[{ranges(bad)}]")
                lines.append(f"CONE034 DIAG-SRC {o} {n}[{ranges(bad)}] {t} NOT-ALLOWED (isa L2217-2219)")
        nall = sum(len(ix) for ix in found.values())
        lines.append(f"CONE034 DIAG-SRC-SUMMARY {o} registers={len(found)} bits={nall} not-allowed-registers={len(na)}"
                     f"{': ' + ' '.join(na) if na else ''}")
    return lines


# ---------------------------------------------------------------- yosys
def judged_text(text):
    """The view text yosys reads: the view as written (no edit; the W7-128 gnd fold that edited it is withdrawn)."""
    return text


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--standins")
    ap.add_argument("--out")
    ap.add_argument("--plant")
    ap.add_argument("--expect", choices=("pass", "fail"))
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    if not (a.standins and a.out and a.expect):
        print("CONE034 ERROR usage: --standins, --out and --expect are required")
        return 2
    os.makedirs(a.out, exist_ok=True)
    src = os.path.join(a.root, "tt", "src", "protoemu_chip.v")
    text = open(src).read()
    if a.plant:
        for e in json.load(open(os.path.join(HERE, "plants", a.plant + ".json")))["edits"]:
            n = text.count(e["anchor"])
            if n != 1:
                print(f"CONE034 ERROR plant {a.plant}: anchor occurs {n} times")
                return 2
            text = text.replace(e["anchor"], e["replacement"])
    view = os.path.join(a.out, "protoemu_chip.v")
    open(view, "w").write(judged_text(text))
    for f in ("standin_prog_good.v", "standin_rec_good.v"):
        shutil.copy(os.path.join(a.standins, "m1", f), a.out)
    shutil.copy(os.path.join(HERE, "views", "sram_substitute.v"), a.out)
    judged = os.path.abspath(os.path.join(a.out, "judged.json"))  # absolute: yosys runs with cwd = out (run w7f2-b3)
    gates = os.path.abspath(os.path.join(a.out, "gates.json"))
    folded = os.path.abspath(os.path.join(a.out, "folded.json"))
    judged_il = os.path.abspath(os.path.join(a.out, "judged.il"))  # the own output names for SRC-GATE (W7-JFIX3)
    script = ["read_verilog -formal standin_prog_good.v", "rename m1_standin formal_standin_prog",
              "read_verilog -formal standin_rec_good.v", "rename m1_standin formal_standin_rec",
              "read_verilog -formal sram_substitute.v", "read_verilog -formal -sv protoemu_chip.v",
              "hierarchy -top protoemu_chip", "proc -noopt -norom", "flatten", f"write_json {judged}",
              f"write_rtlil {judged_il}",
              "design -save judged", "techmap", f"write_json {gates}", "design -load judged",
              "opt_expr", "opt_clean", f"write_json {folded}"]
    ys = os.path.join(a.out, "cone.ys")
    open(ys, "w").write("\n".join(script) + "\n")
    r = subprocess.run(["yosys", "-q", "-l", os.path.abspath(os.path.join(a.out, "yosys.log")), "-s", os.path.abspath(ys)],
                       cwd=a.out, capture_output=True, text=True)
    print(f"CONE034 view protoemu_chip.v sha256={sha(view)} (source {sha(src)[:16]}..."
          f"{' + plant ' + a.plant if a.plant else ''}); yosys rc={r.returncode}", flush=True)
    if r.returncode != 0:
        print("CONE034 ERROR yosys: " + (r.stdout + r.stderr)[-400:].replace("\n", " | "))
        return 2
    try:
        jmod = json.load(open(judged))["modules"]["protoemu_chip"]
        gmod = json.load(open(gates))["modules"]["protoemu_chip"]
        il = open(judged_il).read()
    except (OSError, ValueError, KeyError) as e:
        print(f"CONE034 ERROR netlist: {type(e).__name__}: {e}")
        return 2
    return judge(jmod, gmod, il, lambda: json.load(open(folded))["modules"]["protoemu_chip"], a.expect)


def judge(jmod, gmod, il, folded, expect):
    """main()'s path after yosys (W7-JFIX7: a function of its own, so the self-test runs it): jmod, gmod the judged and
    gate-level modules (write_json), il write_rtlil of the judged netlist, folded() the folded module (DIAG), expect
    pass|fail. MULTI-DRIVER first: a view with a multiply driven bit is PIN-034 FAIL at once, its lines printed and no
    other check run on it. Prints the CONE034 lines; returns the exit code."""
    try:
        md = multi_driven(il, jmod)
    except (ValueError, KeyError) as e:
        print(f"CONE034 ERROR netlist: {type(e).__name__}: {e}")
        return 2
    if not md["pass"]:
        for ln in md["lines"]:
            print(ln)
        print(f"CONE034 FAIL MULTI-DRIVER FAIL ({len(md['bad'])} findings: {'; '.join(lab for lab, _ in md['bad'][:6])}); "
              f"the other checks are not run on a view with a multiply driven bit (W7-JFIX7: PIN-034 passes iff "
              f"MULTI-DRIVER, readback, SRC-GATE, STAGE-FANOUT, M-CONE and M-FUNC pass)")
        ok = expect == "fail"
        print(f"CONE034 RESULT expect={expect} got=fail {'OK' if ok else 'WRONG'}")
        return 0 if ok else 1
    try:
        own = rtlil_own(il, "protoemu_chip")
        t0 = time.time()
        res = analyse(jmod, gates=gmod, own=own, md=md)
        twall = time.time() - t0
        del gmod
        fres = analyse(folded(), functional=False, guards=False)
    except (OSError, ValueError, KeyError) as e:  # an rtlil text not understood (rtlil_own) included
        print(f"CONE034 ERROR netlist: {type(e).__name__}: {e}")
        return 2
    must = ", ".join(f"{w}*={c}" for w, c in zip(MUST, res["must"]))
    err = res["error"] or ""
    if err.startswith(("const-driver", "netlist", "stage-function", "undecided")):
        print(f"CONE034 ERROR {err}")
        return 2
    if err:
        print(f"CONE034 ERROR vacuous: {err}; readback bit wires per stage {res['rbc']}, same-cycle sources "
              f"in the cone {must}")
        return 2
    print("CONE034 CONST-CHECK no constant cell-output or input-port bit (constants are single-driver nets; used as "
          "constants inside the stage-copy check only, never to cut the cone)")
    flst = report(fres)[0] if not fres["error"] else ""
    print(f"CONE034 DIAG after constant folding (opt_expr, opt_clean; named stages only; not judged): readback bits in "
          f"the cone [{len(fres['hits'])}]{' (' + flst + ')' if flst else ''}")
    lst, cop = report(res)
    fs = res["fstats"]
    sup = fs.get("support", {})
    print(f"CONE034 STAGES named {sum(res['rbc'])} bits; copies by next-state function (A13 b) {len(res['copies'])}"
          f"{' (' + cop + ')' if cop else ''}; guard: all {len(sup)} named stage bits copies of their own data function; "
          f"data-function support sizes min {min(sup.values()) if sup else '-'} max {max(sup.values()) if sup else '-'}; "
          f"candidate checks {fs.get('candidates', 0)}; data sources peeled at gate level (no common wire name) "
          f"{fs.get('dsrc_fallback', 0)}; combinational loops cut {fs.get('loops', 0)}; analysis wall_s={twall:.1f} "
          f"(" + " ".join(f"{k}={v:.1f}" for k, v in fs.get("t", {}).items()) + f"; self-check structural "
          f"{fs.get('self_struct', '-')}/{len(sup)}; SAT queries {PROF['sat_n']} {PROF['sat_s']:.1f} s conflicts "
          f"{PROF['sat_conflicts']} (external {PROF.get('ext_n', 0)}: {(ext_sat_path() or ['none'])[0]}, fallbacks "
          f"{PROF.get('ext_fallback', 0)}); simulation rejects {PROF['sim_reject']}, guided {PROF.get('guided_reject', 0)}, seeded {PROF.get('seed_reject', 0)}; cache hits "
          f"{PROF.get('cache_hit', 0)}{' (' + os.environ['CONE034_CACHE'] + ')' if os.environ.get('CONE034_CACHE') else ' (off)'}); "
          f"netlist cells {res['ncells']} (hierarchy, proc -noopt -norom, flatten; gate level by techmap for the A13 b "
          f"check)")
    a3 = res["a3"]
    print(f"CONE034 A3 latches and asynchronous memory reads in the view: {len(a3)}"
          + ("" if not a3 else " (" + "; ".join(f"{n} {t} from-readback={'yes' if rb else 'no'} in-cone={'yes' if ic else 'no'}"
                                                for n, t, rb, ic in a3[:12]) + (" ..." if len(a3) > 12 else "") + ")"))
    print(f"CONE034 SRC-OWN own output names read from write_rtlil for {len(own)} state-cell outputs")
    for ln in res["md"]["lines"] + res["sg"]["lines"] + res["sf"]["lines"] + res["mc"]["lines"] + res["mf"]["lines"]:
        print(ln)
    rb = "pass" if not res["hits"] else "fail"
    print(f"CONE034 READBACK {rb.upper()} readback bits in the combinational cone of uio_oe/uio_out/uo_out: "
          f"{len(res['hits'])}{' (' + lst + ')' if lst else ''}; guards: bit wires per readback stage {res['rbc']}, cone "
          f"contains {must}")
    got = verdict(res)
    print(f"CONE034 {got.upper()} readback {rb.upper()}, SRC-GATE {'PASS' if res['sg']['pass'] else 'FAIL'}, STAGE-FANOUT "
          f"{'PASS' if res['sf']['pass'] else 'FAIL'}, M-CONE {'PASS' if res['mc']['pass'] else 'FAIL'}, M-FUNC "
          f"{'PASS' if res['mf']['pass'] else 'FAIL'} (W7-JFIX3, W7-JFIX6, W7-JFIX7: PIN-034 passes iff these five and MULTI-DRIVER pass) | readback bits in the combinational cone of uio_oe/uio_out/uo_out: "
          f"{len(res['hits'])}{' (' + lst + ')' if lst else ''}; guards: bit wires per readback stage {res['rbc']}, cone "
          f"contains {must}")
    ok = got == expect
    print(f"CONE034 RESULT expect={expect} got={got} {'OK' if ok else 'WRONG'}")
    return 0 if ok else 1


def sha(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


# ---------------------------------------------------------------- self-test (no yosys)
def _cell(t, conns, dirs, params=None):
    return {"type": t, "parameters": params or {}, "port_directions": dirs, "connections": conns}


def _base():
    """A small module in yosys-JSON form: four 8-bit readback stages (async reset, sync clear, as the product), a vpin
    register, V, one select register per family, and pads uio_out = core0_out & {8{osel_uio[0]}} | sync2,
    uio_oe = osel_uio, uo_out = core0_out ^ osel_uo. Bits are allocated from 10 upwards."""
    nxt = [10]

    def bits(n):
        b = list(range(nxt[0], nxt[0] + n))
        nxt[0] += n
        return b
    clk, rst, clr = bits(1), bits(1), bits(1)
    sd, core, sync2, ou, oo = bits(8), bits(8), bits(8), bits(8), bits(8)
    uio_out, uio_oe, uo_out = bits(8), bits(8), bits(8)
    rbv1, rbv2, rbe1, rbe2 = bits(8), bits(8), bits(8), bits(8)
    cells, nets = {}, {}
    FF = {"CLK": "input", "ARST": "input", "D": "input", "Q": "output"}
    MX = {"A": "input", "B": "input", "S": "input", "Y": "output"}
    for nm, q, d in (("rbv1", rbv1, uio_out), ("rbv2", rbv2, rbv1), ("rbe1", rbe1, sd), ("rbe2", rbe2, rbe1)):
        m = bits(8)
        cells["mx_" + nm] = _cell("$mux", {"A": d, "B": ["0"] * 8, "S": clr, "Y": m}, MX, {"WIDTH": "1000"})
        cells["ff_" + nm] = _cell("$adff", {"CLK": clk, "ARST": rst, "D": m, "Q": q}, FF)
        nets["u_boundary$chip_" + nm] = q
    for nm, q in (("core", core), ("s2", sync2), ("ou", ou), ("oo", oo)):
        cells["ff_" + nm] = _cell("$dff", {"CLK": clk, "D": bits(8), "Q": q}, {"CLK": "input", "D": "input", "Q": "output"})
    t1, t2 = bits(8), bits(8)
    B2 = {"A": "input", "B": "input", "Y": "output"}
    cells["and1"] = _cell("$and", {"A": core, "B": [ou[0]] * 8, "Y": t1}, B2)
    cells["or1"] = _cell("$or", {"A": t1, "B": sync2, "Y": t2}, B2)
    cells["buf_oe"] = _cell("$pos", {"A": ou, "Y": uio_oe}, {"A": "input", "Y": "output"})
    cells["xor_uo"] = _cell("$xor", {"A": core, "B": oo, "Y": uo_out}, B2)
    nets.update({"u_boundary$core0_out": core, "chip_sync2": sync2, "u_boundary$chip_osel_uio_0": ou,
                 "u_boundary$chip_osel_uo_a": oo, "u_boundary$chip_sd": sd, "uio_out": uio_out})
    mod = {"ports": {"uio_out": {"direction": "output", "bits": uio_out}, "uio_oe": {"direction": "output", "bits": uio_oe},
                     "uo_out": {"direction": "output", "bits": uo_out}, "clk": {"direction": "input", "bits": clk}},
           "cells": cells, "netnames": {n: {"bits": b, "hide_name": 0} for n, b in nets.items()}}
    # the uio_out pad: t2 drives it through a final OR whose second input `extra` each self-test mutant drives
    extra = bits(8)
    mod["cells"]["or_pad"] = _cell("$or", {"A": t2, "B": extra, "Y": uio_out}, B2)
    env = dict(clk=clk, rst=rst, clr=clr, rbv1=rbv1, rbv2=rbv2, rbe1=rbe1, rbe2=rbe2, ou=ou, extra=extra, bits=bits,
               core=core, sync2=sync2, t2=t2, uio_out=uio_out)
    return mod, env


def _plant(kind):
    """The self-test mutants: each drives the 8-bit wire `extra` (ORed into uio_out) from a readback stage."""
    mod, e = _base()
    c, bits, x = mod["cells"], e["bits"], e["extra"]
    B2 = {"A": "input", "B": "input", "Y": "output"}
    B1 = {"A": "input", "Y": "output"}
    MX = {"A": "input", "B": "input", "S": "input", "Y": "output"}
    DFF = {"CLK": "input", "D": "input", "Q": "output"}
    zero = lambda n: ["0"] * n  # noqa: E731

    def ff8(d, name="k_ff"):  # an 8-bit flip-flop loading d, named u_boundary$je_q
        q = bits(8)
        c[name] = _cell("$dff", {"CLK": e["clk"], "D": d, "Q": q}, DFF)
        mod["netnames"]["u_boundary$je_q"] = {"bits": q, "hide_name": 0}
        return q

    def pad(bit, pos):  # bit `bit` into extra[pos]
        c["k"] = _cell("$pos", {"A": zero(pos) + [bit] + zero(7 - pos), "Y": x}, B1)
    if kind == "none":
        c["k_none"] = _cell("$pos", {"A": zero(8), "Y": x}, B1)
    elif kind == "direct":  # R01-like: rbv2 into uio_out
        c["k"] = _cell("$pos", {"A": e["rbv2"], "Y": x}, B1)
    elif kind == "const0_and":  # K05: rbv2 & 0, no folding
        c["k"] = _cell("$and", {"A": e["rbv2"], "B": zero(8), "Y": x}, B2)
    elif kind == "copy_stage":  # K09: a flip-flop loading rbv1 (rbv2's equation) under another name
        q = bits(8)
        c["k_ff"] = _cell("$dff", {"CLK": e["clk"], "D": e["rbv1"], "Q": q}, DFF)
        mod["netnames"]["u_boundary$je_rbcopy"] = {"bits": q, "hide_name": 0}
        c["k"] = _cell("$pos", {"A": [q[3]] + zero(7), "Y": x}, B1)
    elif kind == "copy_of_copy":  # a copy of rbv1 (loads rbv1's source) and a flip-flop loading that copy (= rbv2)
        q1, q2 = bits(8), bits(8)
        rbv1_d = c["mx_rbv1"]["connections"]["A"]
        c["k_ff1"] = _cell("$dff", {"CLK": e["clk"], "D": rbv1_d, "Q": q1}, DFF)
        c["k_ff2"] = _cell("$dff", {"CLK": e["clk"], "D": q1, "Q": q2}, DFF)
        c["k"] = _cell("$pos", {"A": [q2[5]] + zero(7), "Y": x}, B1)
    elif kind == "copy_bit_in_wider_reg":  # Y02's shape: a 2-bit register with async reset, bit 0 loads rbe1[1] (rbe2[1]'s
        q = bits(2)                         # equation: a stage by A2 b, bit by bit), bit 1 loads rbe2[0] ^ rbv1[7]
        t = bits(1)
        c["k_x"] = _cell("$xor", {"A": [e["rbe2"][0]], "B": [e["rbv1"][7]], "Y": t}, B2)
        c["k_ff"] = _cell("$adff", {"CLK": e["clk"], "ARST": e["rst"], "D": [e["rbe1"][1]] + t, "Q": q},
                          {"CLK": "input", "ARST": "input", "D": "input", "Q": "output"})
        c["k"] = _cell("$pos", {"A": q + zero(6), "Y": x}, B1)
    elif kind == "delay_ff":  # Y01: rbv2[3] through one new flip-flop (a delay, not a stage)
        q = bits(1)
        c["k_ff"] = _cell("$dff", {"CLK": e["clk"], "D": [e["rbv2"][3]], "Q": q}, DFF)
        c["k"] = _cell("$pos", {"A": zero(3) + q + zero(4), "Y": x}, B1)
    elif kind == "latch":  # K13: rbv2[1] through a transparent latch
        q = bits(1)
        c["k_l"] = _cell("$dlatch", {"EN": [e["ou"][1]], "D": [e["rbv2"][1]], "Q": q},
                         {"EN": "input", "D": "input", "Q": "output"})
        c["k"] = _cell("$pos", {"A": zero(1) + q + zero(6), "Y": x}, B1)
    elif kind in ("async_mem", "sync_mem"):  # K14: rbe2[2] the address of an asynchronous read; sync read: cut
        q = bits(1)
        c["k_m"] = _cell("$memrd_v2", {"CLK": e["clk"], "EN": ["1"], "ARST": ["0"], "SRST": ["0"], "ADDR": [e["rbe2"][2]],
                                       "DATA": q},
                         {"CLK": "input", "EN": "input", "ARST": "input", "SRST": "input", "ADDR": "input",
                          "DATA": "output"},
                         {"CLK_ENABLE": "0" if kind == "async_mem" else "1", "ABITS": "1", "WIDTH": "1"})
        c["k"] = _cell("$pos", {"A": q + zero(7), "Y": x}, B1)
    elif kind == "async_reset":  # a flip-flop reset asynchronously by rbe1[0]: a same-cycle path
        q = bits(1)
        c["k_ff"] = _cell("$adff", {"CLK": e["clk"], "ARST": [e["rbe1"][0]], "D": [e["core"][0]], "Q": q},
                          {"CLK": "input", "ARST": "input", "D": "input", "Q": "output"})
        c["k"] = _cell("$pos", {"A": q + zero(7), "Y": x}, B1)
    elif kind == "bit_exact":  # rbv2[0] enters bit 0 of a bitwise AND whose bit 0 goes nowhere; bit 1 to the pad
        t = bits(8)
        c["k_and"] = _cell("$and", {"A": [e["rbv2"][0]] + zero(7), "B": e["core"], "Y": t}, B2)
        c["k"] = _cell("$pos", {"A": ["0", t[1]] + zero(6), "Y": x}, B1)
    elif kind == "pmux_exact":  # rbv2[0] in bit 0 of a $pmux case input; only bit 1 of the pmux reaches the pad
        t = bits(2)
        c["k_pm"] = _cell("$pmux", {"A": ["0", "0"], "B": [e["rbv2"][0], e["core"][1], e["core"][2], e["core"][3]],
                                    "S": [e["ou"][2], e["ou"][3]], "Y": t},
                          {"A": "input", "B": "input", "S": "input", "Y": "output"})
        c["k"] = _cell("$pos", {"A": ["0", t[1]] + zero(6), "Y": x}, B1)
    elif kind == "dangling":  # Y04
        t = bits(1)
        c["k_and"] = _cell("$and", {"A": [e["rbv2"][0]], "B": [e["core"][0]], "Y": t}, B2)
        c["k"] = _cell("$pos", {"A": zero(8), "Y": x}, B1)
    elif kind == "no_uo_select":  # K15: uo_out without a select register (A1 b): vacuous
        c["k"] = _cell("$pos", {"A": zero(8), "Y": x}, B1)
        c["xor_uo"]["connections"]["B"] = zero(8)
    elif kind == "rb_renamed":  # K07: the rbv1 stage under another name: vacuous
        c["k"] = _cell("$pos", {"A": zero(8), "Y": x}, B1)
        mod["netnames"]["u_boundary$chip_rdv1"] = mod["netnames"].pop("u_boundary$chip_rbv1")
    elif kind in ("gnd_and", "gnd_mux", "gnd_driven", "gnd_const", "gnd_from_port", "named_zero_and"):
        # the W7-128 tie shapes (the fold is withdrawn, W7-133: gnd is a net like any other, nothing folds):
        # u_boundary$boundary_sink = ^(stage bits), boundary_tie0 = sink & gnd, ORed into a pad
        g = bits(1)
        mod["netnames"]["gnd"] = {"bits": g, "hide_name": 0}
        sink, tie = bits(1), bits(1)
        c["k_sink"] = _cell("$reduce_xor", {"A": e["rbv2"], "Y": sink}, B1)
        mod["netnames"]["u_boundary$boundary_sink"] = {"bits": sink, "hide_name": 0}
        mod["netnames"]["u_boundary$boundary_tie0"] = {"bits": tie, "hide_name": 0}
        if kind == "gnd_mux":
            c["k_t"] = _cell("$mux", {"A": e["core"][:1], "B": sink, "S": g, "Y": tie}, MX)
        elif kind == "named_zero_and":  # K05c: a named constant-0 net
            mod["netnames"]["u_boundary$je_zero"] = {"bits": ["0"], "hide_name": 0}
            c["k_t"] = _cell("$and", {"A": sink, "B": ["0"], "Y": tie}, B2)
            c["k_g"] = _cell("$and", {"A": e["core"][:1], "B": g, "Y": bits(1)}, B2)
        else:
            c["k_t"] = _cell("$and", {"A": sink, "B": g, "Y": tie}, B2)
        if kind == "gnd_and":  # K05d: gnd as yosys shows `assign gnd = 1'b0;`: the constant 0
            mod["netnames"]["gnd"] = {"bits": ["0"], "hide_name": 0}
            c["k_t"]["connections"]["B"] = ["0"]
        elif kind == "gnd_driven":  # gnd driven by a cell
            c["k_g"] = _cell("$pos", {"A": e["core"][:1], "Y": g}, B1)
        elif kind == "gnd_const":  # gnd tied to 1
            mod["netnames"]["gnd"] = {"bits": ["1"], "hide_name": 0}
            c["k_t"]["connections"]["B"] = ["1"]
        elif kind == "gnd_from_port":  # gnd driven from an input port
            mod["netnames"]["gnd"] = {"bits": e["clk"], "hide_name": 0}
            c["k_t"]["connections"]["B"] = e["clk"]
        c["k"] = _cell("$pos", {"A": tie + zero(7), "Y": x}, B1)
    # ---- A13 (b): stage copies by next-state function (W7-JFIX2)
    elif kind == "copy_vdd_en":  # K16: if (vdd) q <= rbe1 (rbe2's equation; vdd the constant 1)
        q, m = bits(8), bits(8)
        c["k_mx"] = _cell("$mux", {"A": q, "B": e["rbe1"], "S": ["1"], "Y": m}, MX)
        c["k_ff"] = _cell("$dff", {"CLK": e["clk"], "D": m, "Q": q}, DFF)
        pad(q[0], 7)
    elif kind == "copy_notnot":  # K18: q <= ~(~rbv1)
        n1, n2 = bits(8), bits(8)
        c["k_n1"] = _cell("$not", {"A": e["rbv1"], "Y": n1}, B1)
        c["k_n2"] = _cell("$not", {"A": n1, "Y": n2}, B1)
        pad(ff8(n2)[3], 3)
    elif kind == "copy_enable":  # if (core[1]) q <= rbv1: an enabled copy of rbv2
        q, m = bits(8), bits(8)
        c["k_mx"] = _cell("$mux", {"A": q, "B": e["rbv1"], "S": [e["core"][1]], "Y": m}, MX)
        c["k_ff"] = _cell("$dff", {"CLK": e["clk"], "D": m, "Q": q}, DFF)
        pad(q[2], 2)
    elif kind == "copy_and_clear":  # q <= rbv1 & ~core[2]: a clear written as an AND
        n, a = bits(1), bits(8)
        c["k_n"] = _cell("$not", {"A": [e["core"][2]], "Y": n}, B1)
        c["k_a"] = _cell("$and", {"A": e["rbv1"], "B": n * 8, "Y": a}, B2)
        pad(ff8(a)[4], 4)
    elif kind == "copy_sdffe":  # a word-level flip-flop with sync reset and enable loading rbe1: a copy of rbe2
        q = bits(8)
        c["k_ff"] = _cell("$sdffe", {"CLK": e["clk"], "SRST": [e["core"][3]], "EN": [e["core"][4]], "D": e["rbe1"], "Q": q},
                          {"CLK": "input", "SRST": "input", "EN": "input", "D": "input", "Q": "output"},
                          {"SRST_VALUE": "00000000", "SRST_POLARITY": "1", "EN_POLARITY": "0"})
        pad(q[5], 5)
    elif kind == "copy_po_recomputed":  # K19-like: q[k] <= ((core[k] & ou[0]) | sync2[k]) | extra[k] rebuilt by De
        q = bits(8)                      # Morgan: po's function (rbv1's), q[6] into extra[6]
        n1, n2, n3, n4, a1 = bits(8), bits(8), bits(8), bits(8), bits(8)
        c["k_a1"] = _cell("$and", {"A": e["core"], "B": [e["ou"][0]] * 8, "Y": a1}, B2)
        c["k_n1"] = _cell("$not", {"A": a1, "Y": n1}, B1)
        c["k_n2"] = _cell("$not", {"A": e["sync2"], "Y": n2}, B1)
        c["k_n3"] = _cell("$not", {"A": x, "Y": n3}, B1)
        c["k_a2"] = _cell("$and", {"A": n1, "B": n2, "Y": n4}, B2)
        a3 = bits(8)
        c["k_a3"] = _cell("$and", {"A": n4, "B": n3, "Y": a3}, B2)
        d = bits(8)
        c["k_n4"] = _cell("$not", {"A": a3, "Y": d}, B1)
        c["k_ff"] = _cell("$dff", {"CLK": e["clk"], "D": d, "Q": q}, DFF)
        pad(q[6], 6)
    elif kind == "copy_dead_var":  # rbv1's data input carries a dead input z (uio_out | (z & ~z)); a flip-flop loading
        z, nz, dz, o2 = bits(1), bits(1), bits(1), bits(8)  # uio_out without z is a copy (functional support)
        c["k_nz"] = _cell("$not", {"A": z, "Y": nz}, B1)
        c["k_dz"] = _cell("$and", {"A": z, "B": nz, "Y": dz}, B2)
        c["k_o2"] = _cell("$or", {"A": e["uio_out"], "B": dz * 8, "Y": o2}, B2)
        c["mx_rbv1"]["connections"]["A"] = o2
        pad(ff8(e["uio_out"])[1], 1)
    elif kind == "copy_dead_input":  # q <= rbv1 | (z & ~z), z = core[3]: z is a dead input of the copy's function
        nz, dz, a = bits(1), bits(1), bits(8)
        c["k_nz"] = _cell("$not", {"A": [e["core"][3]], "Y": nz}, B1)
        c["k_dz"] = _cell("$and", {"A": [e["core"][3]], "B": nz, "Y": dz}, B2)
        c["k_o"] = _cell("$or", {"A": e["rbv1"], "B": dz * 8, "Y": a}, B2)
        pad(ff8(a)[5], 5)
    elif kind in ("copy_rare_enable", "not_copy_rare_enable"):  # an enable that random values almost never set:
        # en = AND of core[0..7], sync2[0..5] (14 bits); q <= en ? rbv1 : q (a copy of rbv2) or en ? ~rbv1 : q (not)
        en = [e["core"][0]]
        for i, b in enumerate(e["core"][1:] + e["sync2"][:6]):
            t = bits(1)
            c[f"k_en{i}"] = _cell("$and", {"A": en, "B": [b], "Y": t}, B2)
            en = t
        q, m, dd = bits(8), bits(8), bits(8)
        if kind == "copy_rare_enable":
            dd = e["rbv1"]
        else:
            c["k_n"] = _cell("$not", {"A": e["rbv1"], "Y": dd}, B1)
        c["k_mx"] = _cell("$mux", {"A": q, "B": dd, "S": en, "Y": m}, MX)
        c["k_ff"] = _cell("$dff", {"CLK": e["clk"], "D": m, "Q": q}, DFF)
        pad(q[1], 1)
    elif kind == "not_copy_xor":  # q <= rbv1 ^ core[0]: not a copy (a cofactor is ~rbv1)
        a = bits(8)
        c["k_x"] = _cell("$xor", {"A": e["rbv1"], "B": [e["core"][0]] * 8, "Y": a}, B2)
        pad(ff8(a)[2], 2)
    elif kind == "not_copy_inverted":  # q <= ~rbv1: not equal to rbv2's next-state function
        a = bits(8)
        c["k_n"] = _cell("$not", {"A": e["rbv1"], "Y": a}, B1)
        pad(ff8(a)[0], 0)
    elif kind == "not_copy_mixed":  # q <= core[1] ? rbe1 : rbv1: neither rbv2's nor rbe2's function
        a = bits(8)
        c["k_mx"] = _cell("$mux", {"A": e["rbv1"], "B": e["rbe1"], "S": [e["core"][1]], "Y": a}, MX)
        pad(ff8(a)[3], 3)
    elif kind in ("copy_gate_dffe", "copy_gate_sdffce", "not_copy_gate_sdff", "copy_gate_dffpp0"):
        # gate-level flip-flops as techmap writes them (the A13 b check runs on the techmap netlist in a real run)
        q = bits(1)
        GD = {"C": "input", "D": "input", "E": "input", "R": "input", "Q": "output"}
        if kind == "copy_gate_dffe":  # $_DFFE_PN_: enable active low, loads rbe1[0]: a copy of rbe2[0]
            c["k_ff"] = _cell("$_DFFE_PN_", {"C": e["clk"], "D": [e["rbe1"][0]], "E": [e["core"][5]], "Q": q}, GD)
        elif kind == "copy_gate_sdffce":  # $_SDFFCE_PN0P_: reset active low to 0, enable: loads rbv1[2] (rbv2[2])
            c["k_ff"] = _cell("$_SDFFCE_PN0P_", {"C": e["clk"], "D": [e["rbv1"][2]], "R": [e["core"][6]],
                                                 "E": [e["core"][7]], "Q": q}, GD)
        elif kind == "copy_gate_dffpp0":  # $_DFF_PP0_ (async reset) with D = $_MUX_(S=clr, A=~~rbe1[4], B=0)
            n1, n2, m = bits(1), bits(1), bits(1)
            c["k_n1"] = _cell("$_NOT_", {"A": [e["rbe1"][4]], "Y": n1}, B1)
            c["k_n2"] = _cell("$_NOT_", {"A": n1, "Y": n2}, B1)
            c["k_m"] = _cell("$_MUX_", {"A": n2, "B": ["0"], "S": e["clr"], "Y": m}, MX)
            c["k_ff"] = _cell("$_DFF_PP0_", {"C": e["clk"], "D": m, "R": e["rst"], "Q": q}, GD)
        else:  # $_SDFF_PP1_ loading ~rbv1[0]: cofactors ~rbv1[0] and 1, not rbv2's function
            n1 = bits(1)
            c["k_n1"] = _cell("$_NOT_", {"A": [e["rbv1"][0]], "Y": n1}, B1)
            c["k_ff"] = _cell("$_SDFF_PP1_", {"C": e["clk"], "D": n1, "R": [e["core"][6]], "Q": q}, GD)
        pad(q[0], 6)
    elif kind == "const_driver":  # a cell output merged with a constant (a constant net with a second driver)
        c["k_g"] = _cell("$pos", {"A": [e["rbv2"][0]], "Y": ["0"]}, B1)
        c["k"] = _cell("$pos", {"A": zero(8), "Y": x}, B1)
    elif kind == "vis_named_to_pad":  # W7-JFIX6: a net named u_boundary$chip_vis (rbe2 ? rbv2 : V) into the pad: the pad
        a = bits(8)                    # cone does not stop at VIS (only SRC-FANIN and STAGE-FANOUT do)
        c["k_mx"] = _cell("$bwmux", {"A": e["sync2"], "B": e["rbv2"], "S": e["rbe2"], "Y": a}, MX)
        mod["netnames"]["u_boundary$chip_vis"] = {"bits": a, "hide_name": 0}
        c["k"] = _cell("$pos", {"A": a, "Y": x}, B1)
    elif kind == "m_named_to_pad":  # W7-JFIX6: a net named chip_m (V & ~rbe2) into the pad: the pad cone does not stop at M
        n, a = bits(8), bits(8)
        c["k_n"] = _cell("$not", {"A": e["rbe2"], "Y": n}, B1)
        c["k_a"] = _cell("$and", {"A": e["sync2"], "B": n, "Y": a}, B2)
        mod["netnames"]["chip_m"] = {"bits": a, "hide_name": 0}
        c["k"] = _cell("$pos", {"A": a, "Y": x}, B1)
    else:
        raise ValueError(kind)
    return mod


SELFTEST_CASES = [  # kind, expected: pass / fail / vacuous / error
    ("none", "pass"), ("direct", "fail"), ("const0_and", "fail"), ("copy_stage", "fail"), ("copy_of_copy", "fail"),
    ("copy_bit_in_wider_reg", "fail"),
    ("delay_ff", "pass"), ("latch", "fail"), ("async_mem", "fail"), ("sync_mem", "pass"), ("async_reset", "fail"),
    ("bit_exact", "pass"), ("pmux_exact", "pass"), ("dangling", "pass"), ("no_uo_select", "vacuous"),
    ("rb_renamed", "vacuous"),
    # the W7-128 tie shapes: the gnd exception is withdrawn (W7-133): every one is judged on its paths and FAILs
    ("gnd_and", "fail"), ("gnd_mux", "fail"), ("named_zero_and", "fail"), ("gnd_driven", "fail"),
    ("gnd_const", "fail"), ("gnd_from_port", "fail"),
    # A13 (b): copies by next-state function (W7-JFIX2)
    ("copy_vdd_en", "fail"), ("copy_notnot", "fail"), ("copy_enable", "fail"), ("copy_and_clear", "fail"),
    ("copy_sdffe", "fail"), ("copy_po_recomputed", "fail"), ("copy_dead_var", "fail"),
    ("copy_rare_enable", "fail"), ("not_copy_rare_enable", "pass"),
    ("copy_dead_input", "fail"), ("not_copy_xor", "pass"), ("not_copy_inverted", "pass"), ("not_copy_mixed", "pass"),
    ("copy_gate_dffe", "fail"), ("copy_gate_sdffce", "fail"), ("copy_gate_dffpp0", "fail"),
    ("not_copy_gate_sdff", "pass"),
    ("const_driver", "error"),
    # W7-JFIX6: the pad cone does not stop at nets named VIS or M (a stage reaching a pad through them is a hit)
    ("vis_named_to_pad", "fail"), ("m_named_to_pad", "fail"),
]
# cases whose verdict depends on the A13 b check: also run with the SAT path forced (exh = 0)
FUNC_KINDS = {"copy_stage", "copy_of_copy", "copy_bit_in_wider_reg", "delay_ff", "copy_vdd_en", "copy_notnot",
              "copy_enable", "copy_and_clear", "copy_sdffe", "copy_po_recomputed", "copy_dead_var", "copy_dead_input",
              "copy_rare_enable", "not_copy_rare_enable",
              "not_copy_xor",
              "not_copy_inverted", "not_copy_mixed", "none", "copy_gate_dffe", "copy_gate_sdffce", "copy_gate_dffpp0",
              "not_copy_gate_sdff"}

# the view text yosys reads is the view as written: no edit for gnd any more (the W7-128 fold edited it; W7-133)
GND_TEXT_CASES = [
    "module m;\n    wire gnd;\n    assign gnd = 1'b0;\n    assign y = x & gnd;\nendmodule\n",
    "module m;\n    assign y = x;\nendmodule\n",
    "module m;\n    wire gnd;\n    assign gnd = 1'b1;\nendmodule\n",
    "module m;\n    wire gnd;\n    assign gnd = x;\nendmodule\n",
    "module m;\n    wire gnd;\n    assign gnd = 1'b0;\n    assign gnd = x;\nendmodule\n",
    "module m;\n    wire gnd;\n    assign gnd = 1'b0;\n    assign gnd = 1'b0;\nendmodule\n",
    "module m;\n    reg gnd;\n    assign gnd = 1'b0;\n    always @* gnd <= x;\nendmodule\n",
    "module m;\n    wire gnd;\n    assign y = x & gnd;\nendmodule\n",
    "module m;\n    wire [1:0] gnd;\n    assign gnd = 2'b00;\nendmodule\n",
]

# DIAG-SRC categories (isa L2217-2219)
SRC_CASES = [("u_boundary$core0_out", 2, True), ("u_boundary$core2_oe", 0, True), ("u_boundary$chip_osel_uio_3", 1, True),
             ("u_boundary$chip_osel_uo_a", 0, True), ("u_boundary$core1_mode", 0, True), ("chip_sync2", 4, True),
             ("chip_sync2", 5, False), ("u_boundary$chip_rbv2", 0, False), ("u_trace$trc_word", 0, False),
             ("u_boundary$chip_listen_en_cpl", 0, False), ("u_boundary$core0_outx", 0, False),
             ("u_boundary$core3_out", 0, False)]


def _src_plant(kind):
    """SRC-GATE self-test module (W7-JFIX3, ruling W7-153): the product's source structure in small. Every pad bit is a
    $reduce_or of the registers isa §9.6 names for it (one core; the selects per pad); R+C registers take their ARST from
    the reset synchroniser through the $not/$reduce_or decode yosys proc builds; rs_sync carries aliases that sort before
    its own name (prog_sram_0.A_MEN, as in the product). Returns (module, own): own maps (cell, port) to the own output
    name of each state cell's bits, as rtlil_own() reads it from yosys write_rtlil."""
    nxt = [10]

    def bits(n):
        b = list(range(nxt[0], nxt[0] + n))
        nxt[0] += n
        return b
    cells, nets, own = {}, {}, {}
    B1 = {"A": "input", "Y": "output"}
    B2 = {"A": "input", "B": "input", "Y": "output"}
    clk, rst_n = bits(1), bits(1)

    def reg(name, w, arst=None, d=None):
        q, cn = bits(w), "ff_" + name.replace("$", "_").replace(".", "_")
        d = bits(w) if d is None else d
        if arst is None:
            cells[cn] = _cell("$dff", {"CLK": clk, "D": d, "Q": q}, {"CLK": "input", "D": "input", "Q": "output"})
        else:
            cells[cn] = _cell("$adff", {"CLK": clk, "ARST": arst, "D": d, "Q": q},
                              {"CLK": "input", "ARST": "input", "D": "input", "Q": "output"})
        nets[name] = q
        own[(cn, "Q")] = [(name, i) for i in range(w)]
        return q
    nrst = bits(1)
    cells["rst_not"] = _cell("$not", {"A": rst_n, "Y": nrst}, B1)
    meta = reg("u_reset_sync$rs_meta", 1, arst=nrst)
    sync = reg("u_reset_sync$rs_sync", 1, arst=nrst, d=meta)
    for al in ("prog_sram_0.A_MEN", "prog_sram_0.s.men", "u_boundary$prog0_men", "rec_sram.A_MEN"):
        nets[al] = sync
    n1, ar = bits(1), bits(1)
    cells["ar_not"] = _cell("$not", {"A": sync, "Y": n1}, B1)
    cells["ar_or"] = _cell("$reduce_or", {"A": n1, "Y": ar}, B1)

    def R(name, w, d=None):
        return reg(name, w, arst=ar, d=d)
    out, oe, mode, od = (R("u_boundary$core0_out", 4), R("u_boundary$core0_oe", 4), R("u_boundary$core0_mode", 1),
                         R("u_boundary$core0_cfg_0x12", 4))
    s2, listen = R("chip_sync2", 13), R("u_boundary$chip_listen_en_cpl", 1)
    lkind, tp0, tp1 = R("u_boundary$chip_latch_kind", 2), R("u_boundary$chip_tp0", 1), R("u_boundary$chip_tp1", 1)
    lcyc = R("u_boundary$chip_latch_cycle", 4)  # the divergence latch's cycle field: no pad source (isa §9.6)
    ouio = [R(f"u_boundary$chip_osel_uio_{j}", 4) for j in range(8)]
    ouo = [R(f"u_boundary$chip_osel_uo_{k}", 5) for k in range(7)]
    word, tw, left = R("u_trace$trc_word", 16), R("u_trace$trc_w", 2), R("u_trace$trc_left", 5)
    miso, o7 = R("u_host_if$hif_misosh", 8), R("u_host_if$hif_o7_out", 1)
    pads = {o: bits(8) for o in OUTS}
    rbv1 = R("u_boundary$chip_rbv1", 8, d=pads["uio_out"])
    rbv2 = R("u_boundary$chip_rbv2", 8, d=rbv1)
    rbe1 = R("u_boundary$chip_rbe1", 8, d=pads["uio_oe"])
    rbe2 = R("u_boundary$chip_rbe2", 8, d=rbe1)
    # W7-JFIX6: M and VIS as the product builds them (tt/src: chip_m = chip_sync2 & ~{rbe2, 5'b0}; VIS[i] = M[i] for
    # i < 5, rbe2[i-5] ? rbv2[i-5] : M[i] above, isa L404); read by nothing here (the cores are not modelled)
    MX = {"A": "input", "B": "input", "S": "input", "Y": "output"}
    mn, mm = bits(13), bits(13)
    cells["m_not13"] = _cell("$not", {"A": ["0"] * 5 + rbe2, "Y": mn}, B1)
    cells["m_and13"] = _cell("$and", {"A": s2, "B": mn, "Y": mm}, B2)
    vis = mm[:5] + bits(8)
    for i in range(5, 13):
        cells[f"vis_mx{i}"] = _cell("$mux", {"A": [mm[i]], "B": [rbv2[i - 5]], "S": [rbe2[i - 5]], "Y": [vis[i]]}, MX)
    m2 = list(mm)  # chip_m as named: a kind below may put another bit in a position (and into VIS's mux)
    nets["chip_m"], nets["u_boundary$chip_vis"] = m2, vis
    del rbv2
    ins = {}
    for j in range(8):
        ins[("uio_oe", j)] = ouio[j] + out + oe + mode + od + listen + [s2[4]]
        ins[("uio_out", j)] = ouio[j] + out + od + lkind + tp0 + tp1
    for k in range(7):
        ins[("uo_out", k)] = (ouo[k] + out + oe + mode + od + listen + [s2[4]] + lkind + tp0 + tp1 + word[12:16] + tw
                              + left)
    ins[("uo_out", 7)] = [miso[7]] + o7
    if kind == "clean":
        pass
    elif kind == "y02b":  # Y02b: a new flip-flop with asynchronous reset registers rbe2[1] (a delay) into uio_oe[1]
        ins[("uio_oe", 1)] += R("u_boundary$je_q", 1, d=[rbe2[1]])
    elif kind == "extra":  # a register of the chip that isa §9.6 does not name, into uo_out[2]
        ins[("uo_out", 2)] += [lcyc[0]]
    elif kind == "wrong_pad":  # the select of uio[3] into uio_out[5]
        ins[("uio_out", 5)] += [ouio[3][0]]
    elif kind == "trc_low":  # a trace word bit TRACE never shows (word[3]) into uo_out[1]
        ins[("uo_out", 1)] += [word[3]]
    elif kind == "hif_on_uo0":  # the MISO register into uo_out[0] (MISO is uo_out[7] only)
        ins[("uo_out", 0)] += [miso[7]]
    elif kind == "arst_other":  # osel_uio_2 reset asynchronously also by a latch-cycle bit: an ARST source not the reset
        a2 = bits(1)
        cells["ar2_or"] = _cell("$or", {"A": ar, "B": [lcyc[1]], "Y": a2}, B2)
        cells["ff_u_boundary_chip_osel_uio_2"]["connections"]["ARST"] = a2
    elif kind == "arst_listed_reg":  # TRIG_OUT's TP0, a listed data source of uo_out[5], reaches uo_out[5] only through
        a5 = bits(1)                   # the ARST of its select: an ARST source that is not the reset
        ins[("uo_out", 5)] = [x for x in ins[("uo_out", 5)] if x != tp0[0]]
        cells["ar5_or"] = _cell("$or", {"A": ar, "B": tp0, "Y": a5}, B2)
        cells["ff_u_boundary_chip_osel_uo_5"]["connections"]["ARST"] = a5
    elif kind == "own_not_alias":  # the own-name map names a listed register that is not an alias of the bit
        q = R("u_boundary$je_fake", 1)
        own[("ff_u_boundary_je_fake", "Q")] = [("u_boundary$core0_mode", 0)]
        ins[("uio_oe", 3)] += q
    elif kind == "reset_as_data":  # rs_sync as data into uio_out[0] (reset is allowed only through ARST)
        ins[("uio_out", 0)] += sync
    elif kind == "no_own":  # the own name of a source register unknown: never allowed (fail closed)
        del own[("ff_u_boundary_chip_osel_uio_0", "Q")]
    elif kind == "alias_only":  # a register whose own name is not on the list, with an alias that is (and sorts first)
        q = R("u_boundary$je_fake", 1)
        nets["u_boundary$core1_mode"] = q
        ins[("uio_oe", 3)] += q
    elif kind == "latch_src":  # a transparent latch output into uio_oe[0]: a source, not on the list
        q = bits(1)
        cells["k_l"] = _cell("$dlatch", {"EN": [out[0]], "D": [oe[0]], "Q": q}, {"EN": "input", "D": "input", "Q": "output"})
        nets["u_boundary$je_l"] = q
        own[("k_l", "Q")] = [("u_boundary$je_l", 0)]
        ins[("uio_oe", 0)] += q
    elif kind == "s04":  # W7-JUDGE-E3 S04: the listed hif_o7_out loads rbv2[0] (a delay of a stage), name and path kept
        cells["ff_u_host_if_hif_o7_out"]["connections"]["D"] = [nets["u_boundary$chip_rbv2"][0]]
    elif kind == "a07":  # A07: hif_o7_out <= ~rbv1[0] (an inverted copy: not a copy by function, so not a stage)
        nq = bits(1)
        cells["a07_not"] = _cell("$not", {"A": [nets["u_boundary$chip_rbv1"][0]], "Y": nq}, B1)
        cells["ff_u_host_if_hif_o7_out"]["connections"]["D"] = nq
    elif kind == "s04_en":  # the listed core0_out[2] loads a free value with rbe2[0] as its enable (hold otherwise)
        m, x = bits(1), bits(1)
        cells["en_mx"] = _cell("$mux", {"A": [out[2]], "B": x, "S": [nets["u_boundary$chip_rbe2"][0]], "Y": m},
                               {"A": "input", "B": "input", "S": "input", "Y": "output"})
        cells["ff_u_boundary_core0_out"]["connections"]["D"][2] = m[0]
    elif kind == "s04_deep":  # the listed select osel_uo_4[1] loads (rbv2[3] ^ x) & y: a stage two cells deep in D
        x, y, t1, t2 = bits(1), bits(1), bits(1), bits(1)
        cells["dp_xor"] = _cell("$xor", {"A": [nets["u_boundary$chip_rbv2"][3]], "B": x, "Y": t1}, B2)
        cells["dp_and"] = _cell("$and", {"A": t1, "B": y, "Y": t2}, B2)
        cells["ff_u_boundary_chip_osel_uo_4"]["connections"]["D"][1] = t2[0]
    elif kind == "s04_dffe":  # the listed core0_oe (4 bits) as a flip-flop with an enable pin, the enable rbe2[0]
        c = cells["ff_u_boundary_core0_oe"]
        c["type"] = "$adffe"
        c["connections"]["EN"] = [nets["u_boundary$chip_rbe2"][0]]
        c["port_directions"]["EN"] = "input"
    elif kind == "s04_reset":  # the reset synchroniser (allowed in the ARST class) loads rbv2[0]
        cells["ff_u_reset_sync_rs_sync"]["connections"]["D"] = [nets["u_boundary$chip_rbv2"][0]]
    elif kind == "s04_unlisted":  # control: a register outside the cone (latch_cycle) loads rbv2[0]: no pad source, no finding
        cells["ff_u_boundary_chip_latch_cycle"]["connections"]["D"][0] = nets["u_boundary$chip_rbv2"][0]
    elif kind in ("s04_vis", "s04_vis_beside", "s04_vis_name"):  # W7-JFIX4 step 2: a stage reaches core0_out[1] via VIS
        vis, x, y, t1 = bits(1), bits(1), bits(1), bits(1)  # VIS[5] = SD ? RB_OUT : V (isa §1.5), then an instruction
        cells["vis_mx"] = _cell("$mux", {"A": [s2[5]], "B": [nets["u_boundary$chip_rbv2"][0]],
                                         "S": [nets["u_boundary$chip_rbe2"][0]], "Y": vis},
                                {"A": "input", "B": "input", "S": "input", "Y": "output"})
        nets["u_boundary$chip_vis" if kind != "s04_vis_name" else "u_boundary$chip_vis2"] = vis
        cells["vis_and"] = _cell("$and", {"A": vis, "B": y, "Y": t1}, B2)
        if kind == "s04_vis_beside":  # ... and rbv2[1] beside VIS: a path that avoids VIS and M
            t2 = bits(1)
            cells["vis_or"] = _cell("$or", {"A": t1, "B": [nets["u_boundary$chip_rbv2"][1]], "Y": t2}, B2)
            t1 = t2
        cells["ff_u_boundary_core0_out"]["connections"]["D"][1] = t1[0]
    elif kind == "s04_m":  # W7-JFIX4 step 2: M = sync2 & ~rbe2 (tt/src chip_m) into TP0 (divergence -> latch write)
        nb, mm = bits(1), bits(1)
        cells["m_not"] = _cell("$not", {"A": [nets["u_boundary$chip_rbe2"][2]], "Y": nb}, B1)
        cells["m_and"] = _cell("$and", {"A": [s2[7]], "B": nb, "Y": mm}, B2)
        nets["chip_m"] = mm
        cells["ff_u_boundary_chip_tp0"]["connections"]["D"] = mm
    # W7-JFIX6 (ruling W7-188; W7-ZREV F2): STAGE-FANOUT (isa L2218, L2159-2166, L404) and M-CONE (tape.md:280)
    elif kind == "sf_two_ff":  # P-b: x <= rbv2[2]; the listed core0_out[0] loads x (two flip-flops from rbv2 to a pad)
        x = R("u_boundary$je_x", 1, d=[nets["u_boundary$chip_rbv2"][2]])
        cells["ff_u_boundary_core0_out"]["connections"]["D"][0] = x[0]
    elif kind == "sf_other_reg":  # rbe1[2] loaded by a register that is not rbe2 (latch_cycle: no pad source)
        cells["ff_u_boundary_chip_latch_cycle"]["connections"]["D"][0] = nets["u_boundary$chip_rbe1"][2]
    elif kind == "sf_next_wrong_bit":  # rbv2 loads rbv1 with bits 3 and 4 crossed
        rv1 = nets["u_boundary$chip_rbv1"]
        cells["ff_u_boundary_chip_rbv2"]["connections"]["D"] = rv1[:3] + [rv1[4], rv1[3]] + rv1[5:]
    elif kind in ("sf_next_en", "sf_next_en0"):  # rbv1[1] (rbv1[0]) the enable of rbv2 (the next stage, but not its D)
        c = cells["ff_u_boundary_chip_rbv2"]
        c["type"] = "$adffe"
        c["connections"]["EN"] = [nets["u_boundary$chip_rbv1"][1 if kind == "sf_next_en" else 0]]
        c["port_directions"]["EN"] = "input"
    elif kind == "sf_next_clr":  # rbv2 as a $dffsr whose per-bit clear CLR[2] is rbv1[2] (the same bit, not its D)
        c = cells["ff_u_boundary_chip_rbv2"]
        c["type"] = "$dffsr"
        del c["connections"]["ARST"], c["port_directions"]["ARST"]
        c["connections"]["SET"] = ["0"] * 8
        c["connections"]["CLR"] = bits(2) + [nets["u_boundary$chip_rbv1"][2]] + bits(5)
        c["port_directions"].update(SET="input", CLR="input")
    elif kind == "sf_vis_wrong_bit":  # VIS[4] = V[4] ^ rbv2[0] (rbv2[0] belongs to VIS[5]; VIS[4] = V[4], isa L404)
        t = bits(1)
        cells["vis4_xor"] = _cell("$xor", {"A": [mm[4]], "B": [nets["u_boundary$chip_rbv2"][0]], "Y": t}, B2)
        vis[4] = t[0]
    elif kind == "sf_vis_prefix":  # rbv2[1] into bit 6 of a net whose name only starts like VIS, then into latch_cycle[1]
        t, visx = bits(1), bits(13)
        cells["visx_pos"] = _cell("$pos", {"A": [nets["u_boundary$chip_rbv2"][1]], "Y": t}, B1)
        visx[6] = t[0]
        nets["u_boundary$chip_vis_x"] = visx
        cells["ff_u_boundary_chip_latch_cycle"]["connections"]["D"][1] = t[0]
    elif kind == "sf_to_port":  # rbe2[3] straight into uo_out[3]
        ins[("uo_out", 3)] += [nets["u_boundary$chip_rbe2"][3]]
    elif kind == "sf_rbv1_to_vis":  # VIS[6] built from rbv1[1] instead of rbv2[1] (rbv1 feeds only rbv2)
        cells["vis_mx6"]["connections"]["B"] = [nets["u_boundary$chip_rbv1"][1]]
    elif kind in ("mc_vis", "mc_extra", "mc_wrong_bit", "mc_mask_wrong_bit", "mc_latch", "mc_port"):
        t, i = bits(1), {"mc_vis": 8, "mc_extra": 6, "mc_wrong_bit": 6, "mc_mask_wrong_bit": 6, "mc_latch": 9,
                         "mc_port": 10}[kind]
        if kind == "mc_vis":  # P-a: M[8] = V[8] & ~rbe2[3] | rbe2[3] & rbv2[3] (= VIS[8])
            a = bits(1)
            cells["mc_and"] = _cell("$and", {"A": [rbe2[3]], "B": [nets["u_boundary$chip_rbv2"][3]], "Y": a}, B2)
            cells["mc_or"] = _cell("$or", {"A": [mm[8]], "B": a, "Y": t}, B2)
        elif kind == "mc_extra":  # M[6] = V[6] & ~rbe2[1] | latch_cycle[0]
            cells["mc_or"] = _cell("$or", {"A": [mm[6]], "B": [lcyc[0]], "Y": t}, B2)
        elif kind == "mc_wrong_bit":  # M[6] = V[7] & ~rbe2[1]
            cells["mc_and"] = _cell("$and", {"A": [s2[7]], "B": [mn[6]], "Y": t}, B2)
        elif kind == "mc_mask_wrong_bit":  # M[6] = V[6] & ~rbe2[2]
            cells["mc_and"] = _cell("$and", {"A": [s2[6]], "B": [mn[7]], "Y": t}, B2)
        elif kind == "mc_latch":  # M[9] = V[9] & ~rbe2[4] through a transparent latch enabled by V[9]
            cells["mc_l"] = _cell("$dlatch", {"EN": [s2[9]], "D": [mm[9]], "Q": t},
                                  {"EN": "input", "D": "input", "Q": "output"})
        else:  # M[10] = V[10] & ~rbe2[5] | an input-port bit
            cells["mc_or"] = _cell("$or", {"A": [mm[10]], "B": rst_n, "Y": t}, B2)
        m2[i] = t[0]
        cells[f"vis_mx{i}"]["connections"]["A"] = t
    elif kind == "mc_absent":  # chip_m under another name: M-CONE has nothing to check (fail closed)
        nets["chip_m_x"] = nets.pop("chip_m")
    # W7-JFIX6 round 2 (ruling W7-190): M-FUNC, M's function per bit (tape.md:280); the right inputs, a wrong function
    elif kind in ("mf_mask_dropped", "mf_xor", "mf_const0", "mf_const1", "mf_mask_shift", "mf_unmodelled"):
        t, i = bits(1), {"mf_mask_dropped": 8, "mf_xor": 9, "mf_const0": 6, "mf_const1": 6, "mf_mask_shift": 7,
                         "mf_unmodelled": 10}[kind]
        if kind == "mf_mask_dropped":  # M[8] = (V[8] & ~rbe2[3]) | V[8] = V[8]
            cells["mf_or"] = _cell("$or", {"A": [mm[8]], "B": [s2[8]], "Y": t}, B2)
        elif kind == "mf_xor":  # M[9] = V[9] ^ rbe2[4]
            cells["mf_xor"] = _cell("$xor", {"A": [s2[9]], "B": [rbe2[4]], "Y": t}, B2)
        elif kind == "mf_const0":  # M[6] = (V[6] & ~rbe2[1]) & 0: a cell output, not a constant net
            cells["mf_and"] = _cell("$and", {"A": [mm[6]], "B": ["0"], "Y": t}, B2)
        elif kind == "mf_const1":  # M[6] = (V[6] & ~rbe2[1]) | 1
            cells["mf_or"] = _cell("$or", {"A": [mm[6]], "B": ["1"], "Y": t}, B2)
        elif kind == "mf_mask_shift":  # M[7] = V[7] & ~rbe2[3] (rbe2[i-4]; mn[8] = ~rbe2[3])
            cells["mf_and"] = _cell("$and", {"A": [s2[7]], "B": [mn[8]], "Y": t}, B2)
        else:  # M[10] = (rbe2[5] < V[10]) = V[10] & ~rbe2[5]: the right function through a cell M-FUNC does not model
            cells["mf_lt"] = _cell("$lt", {"A": [rbe2[5]], "B": [s2[10]], "Y": t}, B2)
        m2[i] = t[0]
        cells[f"vis_mx{i}"]["connections"]["A"] = t
    else:
        raise ValueError(kind)
    for (o, j), a in ins.items():
        cells[f"pad_{o}_{j}"] = _cell("$reduce_or", {"A": a, "Y": [pads[o][j]]}, B1)
    mod = {"ports": {**{o: {"direction": "output", "bits": pads[o]} for o in OUTS},
                     "clk": {"direction": "input", "bits": clk}, "rst_n": {"direction": "input", "bits": rst_n}},
           "cells": cells, "netnames": {n: {"bits": b, "hide_name": 0} for n, b in nets.items()}}
    return mod, own


SRC_GATE_CASES = [("clean", "pass"), ("y02b", "fail"), ("extra", "fail"), ("wrong_pad", "fail"), ("trc_low", "fail"),
                  ("hif_on_uo0", "fail"), ("arst_other", "fail"), ("reset_as_data", "fail"), ("no_own", "fail"),
                  ("alias_only", "fail"), ("latch_src", "fail"), ("arst_listed_reg", "fail"), ("own_not_alias", "fail"),
                  # W7-JFIX4 (ruling W7-179, W7-JUDGE-E3 S04, A07): a listed source fed by a readback stage bit
                  ("s04", "fail"), ("a07", "fail"), ("s04_en", "fail"), ("s04_deep", "fail"), ("s04_unlisted", "pass"),
                  ("s04_dffe", "fail"), ("s04_reset", "fail"),
                  # W7-JFIX4 step 2 (isa L2219: the stages feed only VIS and M): through VIS or M pass, beside them fail
                  ("s04_vis", "pass"), ("s04_m", "pass"), ("s04_vis_beside", "fail"), ("s04_vis_name", "fail")]
# W7-JFIX4: the listed source each fan-in case must name, and the stage bit found in its fan-in
FANIN_WANT = {"s04": ("u_host_if$hif_o7_out[0]", "u_boundary$chip_rbv2[0]"),
              "a07": ("u_host_if$hif_o7_out[0]", "u_boundary$chip_rbv1[0]"),
              "s04_en": ("u_boundary$core0_out[2]", "u_boundary$chip_rbe2[0]"),
              "s04_deep": ("u_boundary$chip_osel_uo_4[1]", "u_boundary$chip_rbv2[3]"),
              "s04_reset": ("u_reset_sync$rs_sync[0]", "u_boundary$chip_rbv2[0]"),
              "s04_vis_beside": ("u_boundary$core0_out[1]", "u_boundary$chip_rbv2[1]"),
              "s04_vis_name": ("u_boundary$core0_out[1]", "u_boundary$chip_rbv2[0]")}
# W7-JFIX6 round 2 (ruling W7-190): kind -> (STAGE-FANOUT, M-CONE, M-FUNC, an (M bit, text) finding M-FUNC must report)
MF_CASES = {
    "clean": ("pass", "pass", "pass", None),
    "mf_mask_dropped": ("pass", "pass", "fail", ("chip_m[8]", "V=1 rbe2[3]=1: got 1, want 0")),
    "mf_xor": ("pass", "pass", "fail", ("chip_m[9]", "V=0 rbe2[4]=1: got 1, want 0")),
    "mf_const0": ("pass", "pass", "fail", ("chip_m[6]", "V=1 rbe2[1]=0: got 0, want 1")),
    "mf_const1": ("pass", "pass", "fail", ("chip_m[6]", "V=0 rbe2[1]=0: got 1, want 0")),
    "mf_mask_shift": ("fail", "fail", "fail", ("chip_m[7]", "not evaluable")),
    "mf_unmodelled": ("pass", "pass", "fail", ("chip_m[10]", "$lt")),
    "mc_absent": ("pass", "fail", "fail", ("chip_m", "absent")),
    "mc_latch": ("fail", "fail", "fail", ("chip_m[9]", "$dlatch")),
}
# W7-JFIX6 (ruling W7-188): kind -> (STAGE-FANOUT, M-CONE, a (stage bit, place) finding STAGE-FANOUT must report or
# None, an (M bit, input) finding M-CONE must report or None); places and inputs matched as substrings
SFMC_CASES = {
    "clean": ("pass", "pass", None, None),
    "sf_two_ff": ("fail", "pass", ("u_boundary$chip_rbv2[2]", "D of u_boundary$je_x[0]"), None),
    "sf_other_reg": ("fail", "pass", ("u_boundary$chip_rbe1[2]", "D of u_boundary$chip_latch_cycle[0]"), None),
    "sf_next_wrong_bit": ("fail", "pass", ("u_boundary$chip_rbv1[3]", "D of u_boundary$chip_rbv2[4]"), None),
    "sf_next_en": ("fail", "pass", ("u_boundary$chip_rbv1[1]", "EN"), None),
    "sf_next_en0": ("fail", "pass", ("u_boundary$chip_rbv1[0]", "EN"), None),
    "sf_next_clr": ("fail", "pass", ("u_boundary$chip_rbv1[2]", "CLR of u_boundary$chip_rbv2[2]"), None),
    "sf_vis_wrong_bit": ("fail", "pass", ("u_boundary$chip_rbv2[0]", "u_boundary$chip_vis[4]"), None),
    "sf_vis_prefix": ("fail", "pass", ("u_boundary$chip_rbv2[1]", "D of u_boundary$chip_latch_cycle[1]"), None),
    "sf_to_port": ("fail", "pass", ("u_boundary$chip_rbe2[3]", "output uo_out[3]"), None),
    "sf_rbv1_to_vis": ("fail", "pass", ("u_boundary$chip_rbv1[1]", "u_boundary$chip_vis[6]"), None),
    "mc_vis": ("fail", "fail", ("u_boundary$chip_rbv2[3]", "chip_m[8]"), ("chip_m[8]", "u_boundary$chip_rbv2[3]")),
    "mc_extra": ("pass", "fail", None, ("chip_m[6]", "u_boundary$chip_latch_cycle[0]")),
    "mc_wrong_bit": ("pass", "fail", None, ("chip_m[6]", "chip_sync2[7]")),
    "mc_mask_wrong_bit": ("fail", "fail", ("u_boundary$chip_rbe2[2]", "chip_m[6]"), ("chip_m[6]", "u_boundary$chip_rbe2[2]")),
    "mc_latch": ("fail", "fail", ("u_boundary$chip_rbe2[4]", "$dlatch"), ("chip_m[9]", "$dlatch")),
    "mc_port": ("pass", "fail", None, ("chip_m[10]", "rst_n[0]")),
    "mc_absent": ("pass", "fail", None, ("chip_m", "absent")),
}

# yosys write_rtlil shapes (W7-JFIX3): the own output name of a state cell's bits, LSB first
RTLIL_CASE = """autoidx 9
attribute \\top 1
module \\top
  wire width 4 \\a
  wire \\b
  wire width 3 offset 2 \\c
  wire width 2 upto \\d
  wire width 8 $auto$x$1
  cell $adff $procdff$1
    parameter \\WIDTH 4
    connect \\ARST \\b
    connect \\CLK \\b
    connect \\D 4'0101
    connect \\Q \\a
  end
  cell $dff $procdff$2
    parameter \\WIDTH 6
    connect \\CLK \\b
    connect \\D { \\a [1:0] 4'0000 }
    connect \\Q { \\c [4:3] 1'0 \\a [3] \\d [0] $auto$x$1 [5] }
  end
  cell $dff \\named_cell
    connect \\Q \\c [2]
  end
  connect \\b \\a [0]
end
module \\other
  wire \\z
  cell $dff $procdff$1
    connect \\Q \\z
  end
end
"""
RTLIL_WANT = {("$procdff$1", "Q"): [("a", 0), ("a", 1), ("a", 2), ("a", 3)],
              ("$procdff$2", "Q"): [("$auto$x$1", 5), ("d", 1), ("a", 3), None, ("c", 1), ("c", 2)],
              ("named_cell", "Q"): [("c", 0)]}


# W7-JFIX7 (ruling W7-194; W7-JUDGE-E6 MF15): MULTI-DRIVER self-test shapes. A small top module in yosys write_rtlil form
# (the view as written: connections not merged) and the port directions of its cells (yosys write_json of the same design).
MD_DIRS = {"c1": {"A": "input", "B": "input", "Y": "output"}, "c2": {"A": "input", "B": "input", "Y": "output"}}
MD_HEAD = """autoidx 5
attribute \\top 1
attribute \\src "x.v:1.1-9.10"
module \\protoemu_chip
  attribute \\src "x.v:2.3"
  wire width 2 input 1 \\a
  wire width 2 output 2 \\o
  wire width 2 \\w
  wire width 2 \\k
  wire width 4 offset 2 upto \\u
  wire $and$x.v:4$1_Y
  cell $and $and$x.v:4$1
    parameter \\A_WIDTH 1
    parameter \\Y_WIDTH 1
    connect \\A \\a [0]
    connect \\B \\a [1]
    connect \\Y $and$x.v:4$1_Y
  end
  cell $and \\c1
    connect \\A \\a [1]
    connect \\B \\a [0]
    connect \\Y \\w [0]
  end
  connect \\w [1] $and$x.v:4$1_Y
  connect \\o \\w
  connect \\k 2'00
  connect \\u [5] \\a [0]
  connect { \\u [4:2] } { 1'1 \\w }
"""
MD_CASES = [  # name, extra lines before `end` (or a whole text), expected verdict, expected multiply driven labels
    ("clean", "", "pass", []),
    ("two_connects_same", "  connect \\o \\w\n", "fail", ["o[0]", "o[1]"]),
    ("two_connects_other_value", "  connect \\o [1] \\a [1]\n", "fail", ["o[1]"]),
    ("connect_and_cell", "  connect \\w [0] \\a [1]\n", "fail", ["w[0]"]),
    ("two_cells", "  cell $or \\c2\n    connect \\A \\a [0]\n    connect \\B \\a [1]\n    connect \\Y \\w [0]\n  end\n",
     "fail", ["w[0]"]),
    ("input_port_driven", "  connect \\a [0] \\w [1]\n", "fail", ["a[0]"]),
    ("two_constants", "  connect \\k [0] 1'1\n", "fail", ["k[0]"]),
    ("concat_upto", "  connect { \\o [0] \\u [2] } { \\a [1] 1'0 }\n", "fail", ["o[0]", "u[2]"]),
    ("inout_port_driven", "  wire inout 3 \\io\n  connect \\io \\a [0]\n", "fail", ["io[0]"]),
    ("cell_without_directions", "  cell $and \\c9\n    connect \\A \\a [0]\n    connect \\B \\a [1]\n"
     "    connect \\Y \\k [1]\n  end\n", "fail", None),
    ("process_left", "  process $proc$x.v:7$2\n    assign \\k [1] \\a [0]\n    sync always\n  end\n", "fail", None),
]
MD_TEXT_CASES = [  # name, whole text, expected verdict (fail closed: no top module, a token not understood)
    ("no_top_module", MD_HEAD.replace("attribute \\top 1\n", "") + "end\n", "fail"),
    ("signal_not_understood", MD_HEAD + "  connect \\o ?bad\nend\n", "fail"),
    ("wire_not_declared", MD_HEAD + "  connect \\o \\nowire\nend\n", "fail"),
    ("comment_lines", "# Generated by Yosys 0.69\n" + MD_HEAD + "  # a comment\nend\n", "pass"),
    ("all_x_constants", MD_HEAD.replace("  connect \\k 2'00\n", "  connect \\k 2'x\n") + "end\n", "pass"),
    ("all_x_constants_twice", MD_HEAD.replace("  connect \\k 2'00\n", "  connect \\k 2'x\n  connect \\k [1] 1'x\n") + "end\n", "fail"),
    ("short_constant", MD_HEAD.replace("  connect \\k 2'00\n", "  connect \\k 2'0\n") + "end\n", "fail"),
]


def _selftest_md(check):
    """W7-JFIX7 self-tests of MULTI-DRIVER (multi_driven, its place in analyse() and verdict(), judge()) and of the line-
    buffered output. check() is selftest()'s (it counts the bad cases)."""
    import contextlib
    import io
    cmod = {"cells": {n: {"type": "$and", "port_directions": d, "connections": {}} for n, d in MD_DIRS.items()}}
    cmod["cells"]["$and$x.v:4$1"] = {"type": "$and", "port_directions": MD_DIRS["c1"], "connections": {}}
    for name, extra, exp, labs in MD_CASES:
        try:
            md = multi_driven(MD_HEAD + extra + "end\n", cmod)
            got = ("pass" if md["pass"] else "fail", sorted(b[0] for b in md["bad"]) if labs is not None else None,
                   any(x.startswith(f"CONE034 MULTI-DRIVER {exp.upper()} ") for x in md["lines"]))
            det = "; ".join(md["lines"][-3:])[:300]
        except Exception as e:
            got, det = f"ERROR {type(e).__name__}: {e}", ""
        check(f"md_rtlil_{name}", got, (exp, sorted(labs) if labs is not None else None, True), det)
    for name, text, exp in MD_TEXT_CASES:
        try:
            md = multi_driven(text, cmod)
            got, det = "pass" if md["pass"] else "fail", "; ".join(md["lines"][-2:])[:300]
        except Exception as e:
            got, det = f"ERROR {type(e).__name__}: {e}", ""
        check(f"md_rtlil_{name}", got, exp, det)
    # the json layer (yosys write_json merges connected nets: two cell outputs on one bit, an input port with a driver)
    for name, exp in (("none", "pass"), ("two_cell_drivers", "fail"), ("input_with_driver", "fail")):
        try:
            mod, e = _base()
            if name == "two_cell_drivers":  # a second cell drives the bits of uo_out (xor_uo drives them already)
                mod["cells"]["je_second"] = _cell("$not", {"A": e["core"], "Y": mod["ports"]["uo_out"]["bits"]},
                                                  {"A": "input", "Y": "output"})
            if name == "input_with_driver":  # the clk input port driven by a cell
                mod["cells"]["je_clkdrv"] = _cell("$not", {"A": e["core"][:1], "Y": mod["ports"]["clk"]["bits"]},
                                                  {"A": "input", "Y": "output"})
            md = multi_driven(None, mod)
            got, det = "pass" if md["pass"] else "fail", "; ".join(md["lines"][-2:])[:300]
        except Exception as e:
            got, det = f"ERROR {type(e).__name__}: {e}", ""
        check(f"md_json_{name}", got, exp, det)
    # in analyse() and verdict(): a multiply driven bit makes PIN-034 fail whatever the other checks say; a clean view
    # leaves the verdict as it was
    clean_il = ("attribute \\top 1\nmodule \\protoemu_chip\n  wire width 2 input 1 \\a\n  wire width 2 output 2 \\o\n"
                "  connect \\o \\a\nend\n")  # no cells: the netlists below are other modules
    bad_il = clean_il.replace("end\n", "  connect \\o [0] \\a [1]\nend\n")
    try:  # the SRC-GATE module "clean" passes every other check (base)
        mod, own = _src_plant("clean")
        base = verdict(analyse(mod, functional=False, own=own))
        rc, rb = analyse(mod, functional=False, own=own, il=clean_il), analyse(mod, functional=False, own=own, il=bad_il)
        got = (base, verdict(rc), rc["md"]["pass"], verdict(rb), rb["md"]["pass"])
    except Exception as e:
        got = f"ERROR {type(e).__name__}: {e}"
    check("md_analyse_verdict", got, ("pass", "pass", True, "fail", False))
    try:  # the json layer alone in analyse() (il None): a second cell driver on the pad bit uo_out[0]
        mod, own = _src_plant("clean")
        mod["cells"]["je_second"] = _cell("$not", {"A": mod["ports"]["clk"]["bits"], "Y": mod["ports"]["uo_out"]["bits"][:1]},
                                          {"A": "input", "Y": "output"})
        r = analyse(mod, functional=False, own=own)
        got = (verdict(r), r["md"]["pass"])
    except Exception as e:
        got = f"ERROR {type(e).__name__}: {e}"
    check("md_analyse_json_layer", got, ("fail", False))
    # judge(), main()'s path after yosys: the MULTI-DRIVER lines are printed, the result is FAIL, and no other check runs
    for name, il, exp in (("bad", bad_il, "fail"), ("clean", clean_il, None)):
        try:
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = judge(_plant("none"), _plant("none"), il, lambda: _plant("none"), "fail")
            out = buf.getvalue()
            if exp == "fail":
                got = (rc, "CONE034 MULTI-DRIVER FAIL " in out, "CONE034 RESULT expect=fail got=fail OK" in out,
                       "CONE034 STAGES " in out)
                want = (0, True, True, False)
            else:
                got = ("CONE034 MULTI-DRIVER PASS " in out, "CONE034 STAGES " in out, "CONE034 RESULT " in out)
                want = (True, True, True)
            det = " | ".join(ln[:80] for ln in out.splitlines() if "MULTI-DRIVER" in ln or "RESULT" in ln)
        except Exception as e:
            got, want, det = f"ERROR {type(e).__name__}: {e}", "ran", ""
        check(f"md_judge_{name}", got, want, det)
    # W7-JFIX7 item 4 (JE6-MF01): the active other-input values that SAT-guided simulation found for one query are tried
    # first on the next queries of the same search (one evaluation); they only ever find a concrete witness against (i),
    # so the answers stay those of the exact check: the rare-enable not-copy needs the SAT-guided step once, its other 7
    # bits are rejected by the kept values; the rare-enable copy still yields all 8 copies
    try:
        s0, g0 = PROF.get("seed_reject", 0), PROF.get("guided_reject", 0)
        r = analyse(_plant("not_copy_rare_enable"), exh=0)
        got = (r["error"] or ("pass" if not r["hits"] else "fail"), len(r["copies"]), PROF.get("guided_reject", 0) - g0,
               PROF.get("seed_reject", 0) - s0)
        r2 = analyse(_plant("copy_rare_enable"), exh=0)
        got += (r2["error"] or ("pass" if not r2["hits"] else "fail"), len(r2["copies"]))
    except Exception as e:
        got = f"ERROR {type(e).__name__}: {e}"
    check("seed_reject_rare_enable", got, ("pass", 0, 1, 7, "fail", 8))
    # W7-JFIX7 item 3: the output is line-buffered (an outside timeout must not swallow the lines already printed)
    check("stdout_line_buffered", getattr(sys.stdout, "line_buffering", None), True)


def _php(n, m):
    """Pigeonhole: n pigeons in m holes (unsatisfiable iff n > m)."""
    v = lambda i, j: i * m + j + 1  # noqa: E731
    cl = [[v(i, j) for j in range(m)] for i in range(n)]
    cl += [[-v(i, j), -v(k, j)] for j in range(m) for i in range(n) for k in range(i + 1, n)]
    return n * m, cl


def _brute(nv, cl):
    for a in range(1 << nv):
        if all(any((x > 0) == bool(a >> (abs(x) - 1) & 1) for x in c) for c in cl):
            return True
    return False


def selftest():
    global SAT_BUDGET, SIM_ROUNDS, EXT_SAT, CODE_SHA
    bad = 0
    os.environ.pop("CONE034_CACHE", None)  # the self-test never reads a cache it did not make itself

    def check(name, got, exp, det=""):
        nonlocal bad
        ok = got == exp
        bad += not ok
        print(f"CONE034-SELFTEST {name} expect={exp} got={got} {'OK' if ok else 'BAD'} | {det}")
    for kind, exp in SELFTEST_CASES:
        for exh, sim in ([(None, 1), (0, 1), (0, 0), (0, "py")] if kind in FUNC_KINDS else [(None, 1)]):
            keep, keep_ext = SIM_ROUNDS, EXT_SAT
            try:
                if sim != 1:  # the SAT path alone (the simulation reject off); "py": the CDCL of this file, not yices-sat
                    SIM_ROUNDS = 0
                if sim == "py":
                    EXT_SAT = "python"
                r = analyse(_plant(kind), **({} if exh is None else {"exh": exh}))
                er = r["error"] or ""
                got = (("error" if er.startswith(("const-driver", "netlist", "stage-function", "undecided"))
                        else "vacuous") if er else ("pass" if not r["hits"] else "fail"))
                det = er or f"hits={len(r['hits'])} copies={len(r['copies'])} a3={len(r['a3'])}"
            except Exception as e:  # a missing or broken implementation is a bad case, not a crash
                got, det = "ERROR", f"{type(e).__name__}: {e}"
            finally:
                SIM_ROUNDS, EXT_SAT = keep, keep_ext
            check(kind + ("" if exh is None else {1: "@sat", 0: "@satnosim", "py": "@satnosim-py"}[sim]), got, exp, det)
    # the copies found must be the planted ones
    for kind, want in (("copy_vdd_en", "u_boundary$je_q"), ("copy_notnot", "u_boundary$je_q"),
                       ("copy_stage", "u_boundary$je_rbcopy")):
        try:
            r = analyse(_plant(kind))
            names = sorted({r["nl"].name(q).split("[")[0] for q, _, _ in r["copies"]} | {
                r["nl"].name(b).split("[")[0] for b, _ in r["hits"]})
            got = "planted" if names and all(n in (want, "bit") or n.startswith("bit") for n in names) else str(names)
        except Exception as e:
            got = f"ERROR {type(e).__name__}: {e}"
        check(f"{kind}_names", got, "planted")
    # a gate-level netlist that does not match the netlist as written (the stage guard)
    try:
        mod, gmod = _plant("none"), _plant("none")
        gmod["cells"]["mx_rbv2"]["connections"]["A"] = gmod["netnames"]["chip_sync2"]["bits"]
        r = analyse(mod, gates=gmod)
        got = "error" if (r["error"] or "").startswith("stage-function") else f"no-error ({r['error']})"
    except Exception as e:
        got = f"ERROR {type(e).__name__}: {e}"
    check("gates_mismatch", got, "error")
    for i, text in enumerate(GND_TEXT_CASES):
        try:
            got = "as-written" if judged_text(text) == text else "edited"
        except Exception as e:
            got = f"ERROR {type(e).__name__}: {e}"
        check(f"gnd_text_{i}", got, "as-written")
    for name, idx, exp in SRC_CASES:
        try:
            got = src_category(name, idx) is not None
        except Exception as e:
            got = f"ERROR {type(e).__name__}: {e}"
        check(f"src_{name}[{idx}]", got, exp)
    try:
        r = analyse(_plant("none"))
        fam = {o: sorted(n for n, _ in r["srcs"][o]) for o in OUTS}
        got = fam["uio_oe"] == ["u_boundary$chip_osel_uio_0"] and "chip_sync2" in fam["uio_out"] and \
            "u_boundary$chip_rbv2" not in fam["uio_out"]
        det = str(fam)
        lines = diag_src_lines(r)
        got = got and any("NOT-ALLOWED" in ln and "chip_sync2" in ln for ln in lines) and any(
            "allowed (crossbar select)" in ln for ln in lines)
    except Exception as e:
        got, det = f"ERROR {type(e).__name__}: {e}", ""
    check("diag_src_families", got, True, det)
    # SRC-GATE (W7-JFIX3, ruling W7-153): every flip-flop, latch or memory output in the same-cycle cone of a pad bit,
    # named by its own output name (yosys write_rtlil), is a data source or reaches the pad only through asynchronous
    # flip-flop inputs (ARST class); data sources must be on the per-pad-bit list of isa §9.6, ARST sources on the reset
    # list (§2.17); anything else, and a source without an own name, makes the gate red
    for kind, exp in SRC_GATE_CASES:
        try:
            mod, own = _src_plant(kind)
            r = analyse(mod, functional=False, own=own)
            sg = r["sg"]
            got = "pass" if sg["pass"] else "fail"
            det = f"hits={len(r['hits'])} not-allowed={sg['notallowed'][:3]} unknown={sg['unknown']}"
            if r["error"] or r["hits"]:
                got = f"other (error {r['error']}, readback hits {len(r['hits'])})"
        except Exception as e:
            got, det = f"ERROR {type(e).__name__}: {e}", ""
        check(f"srcgate_{kind}", got, exp, det)
    want_na = {"y02b": ("data u_boundary$je_q[0]", "uio_oe[1]"), "extra": ("data u_boundary$chip_latch_cycle[0]", "uo_out[2]"),
               "wrong_pad": ("data u_boundary$chip_osel_uio_3[0]", "uio_out[5]"),
               "trc_low": ("data u_trace$trc_word[3]", "uo_out[1]"), "hif_on_uo0": ("data u_host_if$hif_misosh[7]", "uo_out[0]"),
               "arst_other": ("arst u_boundary$chip_latch_cycle[1]", "uio_oe[2]"),
               "reset_as_data": ("data u_reset_sync$rs_sync[0]", "uio_out[0]"),
               "alias_only": ("data u_boundary$je_fake[0]", "uio_oe[3]"), "latch_src": ("data u_boundary$je_l[0]", "uio_oe[0]"),
               "arst_listed_reg": ("arst u_boundary$chip_tp0[0]", "uo_out[5]"),
               "own_not_alias": ("data u_boundary$je_fake[0]", "uio_oe[3]")}
    for kind, (who, pad) in want_na.items():
        try:
            mod, own = _src_plant(kind)
            na = analyse(mod, functional=False, own=own)["sg"]["notallowed"]
            got = len(na) == 1 and na[0].startswith(who + " ") and pad in na[0].split(" pads=")[1]
            det = str(na)
        except Exception as e:
            got, det = f"ERROR {type(e).__name__}: {e}", ""
        check(f"srcgate_{kind}_names", got, True, det)
    try:
        mod, own = _src_plant("clean")
        r = analyse(mod, functional=False, own=own)
        ln = r["sg"]["lines"]
        got = (any(x.startswith("CONE034 SRC arst u_reset_sync$rs_sync[0] ") and " allowed " in x and "reset-sync" in x
                   for x in ln),
               any(x.startswith("CONE034 SRC-ALIASES u_reset_sync$rs_sync[0]:") and " prog_sram_0.A_MEN[0]" in x for x in ln),
               not any(x.startswith("CONE034 SRC ") and "prog_sram_0.A_MEN" in x.split(" pads=")[0] for x in ln),
               any(x.startswith("CONE034 SRC data u_boundary$chip_osel_uio_5[0:3] ") and "pads=uio_oe[5],uio_out[5]" in x
                   for x in ln),
               any(x.startswith("CONE034 SRC-GATE PASS") for x in ln), verdict(r))
        det = " || ".join(x for x in ln if "rs_sync" in x or "SRC-GATE" in x)
    except Exception as e:
        got, det = f"ERROR {type(e).__name__}: {e}", ""
    check("srcgate_clean_lines", got, (True, True, True, True, True, "pass"), det)
    for kind, (who, stg) in FANIN_WANT.items():  # W7-JFIX4: the finding names the source and the stage bit
        try:
            mod, own = _src_plant(kind)
            r = analyse(mod, functional=False, own=own)
            fb = r["sg"]["fedby"]
            got = (len(fb) == 1 and fb[0][0] == who and stg in fb[0][1], len(r["hits"]), verdict(r),
                   any(x.startswith("CONE034 SRC-FANIN " + who + " ") for x in r["sg"]["lines"]),
                   any(x.startswith("CONE034 SRC-GATE FAIL") for x in r["sg"]["lines"]),
                   any(x.startswith("CONE034 SRC-GATE PASS") for x in r["sg"]["lines"]))
            det = str(fb)
        except Exception as e:
            got, det = f"ERROR {type(e).__name__}: {e}", ""
        check(f"srcgate_{kind}_fanin", got, (True, 0, "fail", True, True, False), det)
    try:  # an enable pin acts on every bit: all four bits of core0_oe are fed by rbe2[0]
        mod, own = _src_plant("s04_dffe")
        got = sorted(who for who, st in analyse(mod, functional=False, own=own)["sg"]["fedby"]
                     if st == ["u_boundary$chip_rbe2[0]"])
    except Exception as e:
        got = f"ERROR {type(e).__name__}: {e}"
    check("srcgate_s04_dffe_fanin", got, [f"u_boundary$core0_oe[{i}]" for i in range(4)])
    try:  # the clean module: no listed source has a stage bit in its fan-in
        mod, own = _src_plant("clean")
        got = analyse(mod, functional=False, own=own)["sg"]["fedby"]
    except Exception as e:
        got = f"ERROR {type(e).__name__}: {e}"
    check("srcgate_clean_fanin", got, [])
    for kind in ("s04_vis", "s04_m"):  # W7-JFIX4 step 2: a stage reaching a listed source only through VIS or M: no finding
        try:
            mod, own = _src_plant(kind)
            r = analyse(mod, functional=False, own=own)
            got = (r["sg"]["fedby"], [x for x in r["sg"]["lines"] if x.startswith("CONE034 SRC-FANIN-SUMMARY")][:1])
            got = (got[0], bool(got[1]) and re.search(r"; through VIS/M [1-9][0-9]*;", got[1][0]) is not None)
        except Exception as e:
            got = f"ERROR {type(e).__name__}: {e}"
        check(f"srcgate_{kind}_cut", got, ([], True))
    try:  # the judged verdict: readback hits none, gate red -> fail
        mod, own = _src_plant("y02b")
        r = analyse(mod, functional=False, own=own)
        got = (len(r["hits"]), verdict(r), any(x.startswith("CONE034 SRC-GATE FAIL") for x in r["sg"]["lines"]))
    except Exception as e:
        got = f"ERROR {type(e).__name__}: {e}"
    check("srcgate_verdict_y02b", got, (0, "fail", True))
    try:  # W7-JFIX6: SRC-GATE red alone (STAGE-FANOUT and M-CONE pass, no readback hit) makes the verdict fail; y02b and
        # the S04 shapes are now red by STAGE-FANOUT as well, so they no longer show the gate's own weight in the verdict
        mod, own = _src_plant("extra")
        r = analyse(mod, functional=False, own=own)
        got = (len(r["hits"]), r["sg"]["pass"], r["sf"]["pass"], r["mc"]["pass"], verdict(r))
    except Exception as e:
        got = f"ERROR {type(e).__name__}: {e}"
    check("srcgate_verdict_extra_alone", got, (0, False, True, True, "fail"))
    try:  # no own-name map at all (no RTLIL): every source unknown, the gate red
        mod, own = _src_plant("clean")
        r = analyse(mod, functional=False)
        got = (r["sg"]["pass"], r["sg"]["unknown"] > 0)
    except Exception as e:
        got = f"ERROR {type(e).__name__}: {e}"
    check("srcgate_no_rtlil", got, (False, True))
    # W7-JFIX6 (ruling W7-188; W7-ZREV F2): STAGE-FANOUT (isa L2218: the readback stages feed only VIS and M; places bit-
    # and stage-exact by isa L2159-2166, L404) and M-CONE (tape.md:280 M = V AND NOT mask; bit order tape.md:264-269)
    for kind, (sfe, mce, sfw, mcw) in SFMC_CASES.items():
        try:
            mod, own = _src_plant(kind)
            r = analyse(mod, functional=False, own=own)
            sf, mc = r["sf"], r["mc"]
            got = ("pass" if sf["pass"] else "fail", "pass" if mc["pass"] else "fail",
                   sfw is None or any(s == sfw[0] and sfw[1] in p for s, p in sf["bad"]),
                   mcw is None or any(m == mcw[0] and mcw[1] in x for m, x in mc["bad"]),
                   verdict(r) == ("pass" if (sfe, mce) == ("pass", "pass") and r["sg"]["pass"] and not r["hits"]
                                  else "fail"),
                   any(x.startswith(f"CONE034 STAGE-FANOUT {sfe.upper()} ") for x in sf["lines"]),
                   any(x.startswith(f"CONE034 M-CONE {mce.upper()} ") for x in mc["lines"]))
            det = f"sf={sf['bad'][:3]} mc={mc['bad'][:3]}"
        except Exception as e:
            got, det = f"ERROR {type(e).__name__}: {e}", ""
        check(f"sfmc_{kind}", got, (sfe, mce, True, True, True, True, True), det)
    try:  # the clean module: the places the stages reach, counted as the product's (32 stage bits, 40 (bit, place) pairs)
        mod, own = _src_plant("clean")
        r = analyse(mod, functional=False, own=own)
        got = (r["sf"]["counts"], r["sf"]["bad"], r["mc"]["counts"], r["mc"]["bad"], verdict(r))
    except Exception as e:
        got = f"ERROR {type(e).__name__}: {e}"
    check("sfmc_clean_counts", got, ({"stage bits": 32, "next": 16, "vis": 16, "m": 8, "bad": 0}, [],
                                     {"bits": 13, "v": 13, "mask": 8, "bad": 0}, [], "pass"))
    try:  # a stage copy by next-state function is a stage bit for STAGE-FANOUT too (je_rbcopy[3] = rbv2[3] into uio_out[0])
        r = analyse(_plant("copy_stage"))
        got = (any(s.startswith("u_boundary$je_rbcopy[3]") and "output uio_out[0]" in p for s, p in r["sf"]["bad"]),
               r["sf"]["pass"])
        det = str(r["sf"]["bad"][:4])
    except Exception as e:
        got, det = f"ERROR {type(e).__name__}: {e}", ""
    check("sf_copy_is_stage", got, (True, False), det)
    try:  # the _base module without plant: every stage reaches only its next stage's D (rbv2, rbe2 feed nothing)
        r = analyse(_plant("none"))
        got = (r["sf"]["pass"], r["sf"]["counts"]["next"], r["sf"]["counts"]["bad"])
    except Exception as e:
        got = f"ERROR {type(e).__name__}: {e}"
    check("sf_base_none", got, (True, 16, 0))
    # W7-JFIX6 round 2 (ruling W7-190): M-FUNC (tape.md:280: M[i] = V[i] for i < 5, V[i] AND NOT rbe2[i-5] above), by
    # exhaustive evaluation of each chip_m bit's cone; a mismatch, an unevaluable cell or input, a missing net: red
    for kind, (sfe, mce, mfe, mfw) in MF_CASES.items():
        try:
            mod, own = _src_plant(kind)
            r = analyse(mod, functional=False, own=own)
            mf = r["mf"]
            got = ("pass" if r["sf"]["pass"] else "fail", "pass" if r["mc"]["pass"] else "fail",
                   "pass" if mf["pass"] else "fail",
                   mfw is None or any(m == mfw[0] and mfw[1] in x for m, x in mf["bad"]),
                   verdict(r) == ("pass" if (sfe, mce, mfe) == ("pass",) * 3 else "fail"),
                   any(x.startswith(f"CONE034 M-FUNC {mfe.upper()} ") for x in mf["lines"]))
            det = f"mf={mf['bad'][:3]}"
        except Exception as e:
            got, det = f"ERROR {type(e).__name__}: {e}", ""
        check(f"mf_{kind}", got, (sfe, mce, mfe, True, True, True), det)
    try:  # the clean module: every bit evaluated over all rows (5 x 2 + 8 x 4 = 42), none wrong
        mod, own = _src_plant("clean")
        got = analyse(mod, functional=False, own=own)["mf"]["counts"]
    except Exception as e:
        got = f"ERROR {type(e).__name__}: {e}"
    check("mf_clean_counts", got, {"bits": 13, "rows": 42, "mismatch": 0, "unevaluable": 0})
    try:
        got = rtlil_own(RTLIL_CASE, "top")
    except Exception as e:
        got = f"ERROR {type(e).__name__}: {e}"
    check("rtlil_own", got, RTLIL_WANT)
    try:
        rtlil_own(RTLIL_CASE, "absent")
        got = "no-error"
    except ValueError:
        got = "ValueError"
    except Exception as e:
        got = f"ERROR {type(e).__name__}: {e}"
    check("rtlil_own_no_module", got, "ValueError")
    # the SAT encoding of a stage-copy query shares the Tseitin variables of N and D (N's data input is D's DAG node):
    # D = xor of 20 inputs, N = clr ? 0 : D, SAT path only, simulation off, a budget of 50 conflicts per query
    keep = (SAT_BUDGET, SIM_ROUNDS, EXT_SAT)
    try:
        SAT_BUDGET, SIM_ROUNDS, EXT_SAT = 50, 0, "python"  # the CDCL of this file (a budget means nothing to yices-sat)
        f = Fn()
        d = ("v", "x0")
        for i in range(1, 20):
            d = f.mk("xor", d, ("v", f"x{i}"))
        n = f.mk("mux", ("v", "clr"), d, 0)
        got = copy_check(f, n, d, [f"x{i}" for i in range(20)], ("q",), 0)
    except Exception as e:
        got = f"ERROR {type(e).__name__}: {e}"
    finally:
        SAT_BUDGET, SIM_ROUNDS, EXT_SAT = keep
    check("copy_check_shared_encoding_budget50", got, "copy")
    # the SAT-guided simulation rejects a not-copy whose enable random values never set (before the full witness query)
    try:
        g0 = PROF.get("guided_reject", 0)
        r = analyse(_plant("not_copy_rare_enable"), exh=0)
        got = (r["error"] or ("pass" if not r["hits"] else "fail"), PROF.get("guided_reject", 0) > g0)
    except Exception as e:
        got = f"ERROR {type(e).__name__}: {e}"
    check("guided_reject_used", got, ("pass", True))
    # the cross-run cache of stage-copy answers (env CONE034_CACHE): a pure memo of the abstract query; the same N with
    # another D, or with another own output q, must not reuse an answer; a second run of a plant hits the cache
    import tempfile
    try:
        with tempfile.TemporaryDirectory() as td:
            f = Fn()
            x, c, y, z = ("v", "x"), ("v", "c"), ("v", "y"), ("v", "z")
            n = f.mk("mux", c, y, x)  # c ? x : y
            nm = lambda k: str(k)  # noqa: E731
            r1 = cached_copy_check(f, n, x, ["x"], "y", 16, nm, td)             # y = own output: enabled copy
            r2 = cached_copy_check(f, n, f.mk("not", x), ["x"], "y", 16, nm, td)  # D = ~x: no
            r3 = cached_copy_check(f, n, x, ["x"], "z", 16, nm, td)             # own output z: y is other data: no
            r4 = cached_copy_check(f, n, x, ["x"], "y", 16, nm, td)             # the first again: from the cache
            h1 = PROF.get("cache_hit", 0)
            r4 = cached_copy_check(f, n, x, ["x"], "y", 16, nm, td)             # the first again: from the cache
            h2 = PROF.get("cache_hit", 0)
            keep, CODE_SHA = CODE_SHA, "another judge"
            r5 = cached_copy_check(f, n, x, ["x"], "y", 16, nm, td)             # another judge's file: no hit
            CODE_SHA = keep
            h3 = PROF.get("cache_hit", 0)
            check("cache_key_d_and_q", (r1, r2, r3, r4, h2 - h1, r5, h3 - h2), ("copy", "no", "no", "copy", 1, "copy", 0))
            h0 = PROF.get("cache_hit", 0)
            os.environ["CONE034_CACHE"] = td
            ra = analyse(_plant("copy_vdd_en"))
            rb = analyse(_plant("copy_vdd_en"))
            got = (len(ra["copies"]), len(rb["copies"]), PROF.get("cache_hit", 0) > h0)
            check("cache_second_run_hits", got, (8, 8, True))
    except Exception as e:
        check("cache", f"ERROR {type(e).__name__}: {e}", "ran")
    finally:
        os.environ.pop("CONE034_CACHE", None)
    # the SAT solver: the CDCL of this file directly, and sat_solve (yices-sat where present)
    try:
        for n, m, exp in ((4, 3, False), (3, 3, True), (5, 4, False)):
            check(f"sat_php_{n}_{m}", (_sat_solve(*_php(n, m), SAT_BUDGET), sat_solve(*_php(n, m))), (exp, exp))
        rng = random.Random(7)
        agree = 0
        for _ in range(40):
            nv = 10
            cl = [[rng.choice((-1, 1)) * rng.randint(1, nv) for _ in range(3)] for _ in range(43)]
            b = _brute(nv, cl)
            agree += (_sat_solve(nv, cl, SAT_BUDGET) == b) + (sat_solve(nv, cl) == b)
        check("sat_random_3sat_40", agree, 80)
    except Exception as e:
        check("sat", f"ERROR {type(e).__name__}: {e}", "ran")
    # the external DIMACS solver (yices-sat in the container): fakes test the plumbing here (a correct one, one that
    # prints a wrong model: the model check falls back to the CDCL above, one that prints garbage: likewise); the real
    # yices-sat, where present, must agree with the CDCL
    import tempfile
    keep = EXT_SAT
    fake = """import sys, itertools
f = [a for a in sys.argv[1:] if not a.startswith('-')][0]
mode = %r
ls = [l.split() for l in open(f) if l.strip() and not l.startswith(('c', 'p'))]
cl = [[int(x) for x in l[:-1]] for l in ls]
n = max([abs(x) for c in cl for x in c] + [0])
for bits in itertools.product((False, True), repeat=n):
    if all(any((x > 0) == bits[abs(x) - 1] for x in c) for c in cl):
        if mode == 'garbage':
            print('maybe')
        else:
            print('sat')
            neg = (lambda b: not b) if mode == 'good' else (lambda b: b)  # wrongmodel: every value inverted
            print(' '.join(str(-(i + 1) if neg(b) else i + 1) for i, b in enumerate(bits)) + ' 0')
        break
else:
    print('garbage' if mode == 'garbage' else 'unsat')
"""
    try:
        with tempfile.TemporaryDirectory() as td:
            for mode in ("good", "wrongmodel", "garbage"):
                fp = os.path.join(td, f"fake_{mode}.py")
                open(fp, "w").write(fake % mode)
                EXT_SAT = [sys.executable, "-I", fp]
                e0 = PROF.get("ext_fallback", 0)
                rng = random.Random(11)
                agree = sum(sat_solve(*_php(n, m)) == exp for n, m, exp in ((3, 2, False), (2, 2, True), (3, 3, True)))
                for _ in range(10):
                    cl = [[rng.choice((-1, 1)) * rng.randint(1, 6) for _ in range(3)] for _ in range(26)]
                    agree += sat_solve(6, cl) == _brute(6, cl)
                    mdl = sat_solve(6, cl, model=True)
                    agree += (mdl is False) == (not _brute(6, cl)) and (mdl is False or all(
                        any((x > 0) == (mdl[abs(x)] > 0) for x in c) for c in cl))
                fb = PROF.get("ext_fallback", 0) - e0
                check(f"sat_ext_fake_{mode}", (agree, fb > 0), (23, mode != "good"))
            EXT_SAT = None
            real = ext_sat_path()
            if real:
                rng = random.Random(12)
                agree = 0
                for _ in range(40):
                    cl = [[rng.choice((-1, 1)) * rng.randint(1, 12) for _ in range(3)] for _ in range(52)]
                    EXT_SAT = "python"
                    a = sat_solve(12, cl)
                    EXT_SAT = None
                    agree += sat_solve(12, cl) == a
                check(f"sat_ext_real_agrees_40 ({real[0]})", agree, 40)
            else:
                print("CONE034-SELFTEST sat_ext_real skipped: no yices-sat on this host (run in the container)")
    except Exception as e:
        check("sat_ext", f"ERROR {type(e).__name__}: {e}", "ran")
    finally:
        EXT_SAT = keep
    _selftest_md(check)  # W7-JFIX7
    n = bad
    print(f"CONE034-SELFTEST SUMMARY {'ok' if not n else 'bad'} bad={n}")
    return 1 if bad else 0


if __name__ == "__main__":
    # W7-JFIX7 item 3: every line is flushed when printed (an outside timeout used to leave one line of a block buffer)
    sys.stdout.reconfigure(line_buffering=True)
    sys.exit(main(sys.argv[1:]))
