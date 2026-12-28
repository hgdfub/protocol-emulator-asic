#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Final-netlist structural script (W7-F7, role 乙, 2026-12-15; plan S8, design v1:248, :252; ruling W7-197).
The contract, written and committed before this code, is docs/plans/w7-f7/CONTRACT.md; section numbers below are its.

Checks, on a yosys write_json gate netlist of the Tiny Tapeout top (the harden run's final netlist, read as the rtree
step of env/harden/harden-job.sh reads it), with the pin's chip Verilog for register names:
  ATTR    every flip-flop attributed to RTL register bits (names on its Q net resolved through the RTL's assigns with
          constant folding; mux data candidates; RTL-equal registers; FSM registers; contract section 3)
  B1      every register of the bit engine is in the B1 set or one of the exceptions 1-6 (isa 3.15.4, 6.4.3)
  H2      every host_if register is in frame state F, pin-only P or other O, the same groups as
          test/formal/hif_classify.py (isa A.3.1, A.11 H2; ruling W7-188)
  T3      boundary storage is reached only from M, OP, rst_sync, clk and itself (tape 3.2 T3; isa A.11 T3); every
          output of a flop is its source; hif_pop_now / hif_pop_core only through their OP-bus gate (contract A5)
  RC      ui_in/uio_in reach only synchronizer stage 1 (tape 3.2 T3, R-c)
  T6P     the T6' set is cleared by rst_sync and has the R+C synchronous clear in its D cone (tape 3.2 T6')
  PIN034  no readback stage in the pad cone (isa 9.9)
usage: check_netlist_struct.py NETLIST.json --liberty LIB --rtl CHIP.v --hif-classify HIF.py --engine-ml ENGINE.ml
                               [--top T] [--inst core] [--blackbox TYPE]... [--fsm REG]... [--synth-log LOG]
       check_netlist_struct.py --selftest
exit 0 = OK, 1 = FAIL, 2 = usage or unreadable input. Standard library only (plus check_reset_tree.py next to it)."""
import argparse
import ast
import gzip
import collections
import json
import os
import re
import sys
import tempfile
import threading

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import check_reset_tree as CRT  # noqa: E402

CHECKS = ["ATTR", "B1", "H2", "T3", "RC", "T6P", "PIN034"]


class InputError(Exception):
    """unreadable or unparsable input: exit 2"""


# ---------------------------------------------------------------- tables (contract section 4)

B1_SET = {"nrzi_st": 1, "stuff_cnt": 4, "crc_r": 16, "tx_ph": 3, "slot_cnt": 4, "crc_p": 1, "end_p": 1, "rxbit": 1,
          "txcls": 2, "sync_z": 2, "pidreg": 8, "rx_bits": 7, "hb": 16, "crc_bb": 1, "stf_pend": 1, "stf_stk": 1,
          "acc_l": 1}
EXC = {"1": {"txhold_valid": 1, "txhold_value": 1, "txhold_idle": 1, "txhold_f": 1},
       "2": {"req_crc_init": 1, "req_be_reset": 1, "req_pkt_tx_start": 1, "req_pkt_tx_end": 1, "req_outcrc": 5},
       "3": {"crc_ok": 1, "stuff_err": 1, "pkt_eop": 1, "bare_eop": 1},
       "4": {"se0_cnt": 6, "eopq": 1, "rx_ph": 2, "last_jk": 1}}
EXC6 = {"learn_lvl": 1, "learn_valid": 1, "learn_req": 1}   # core0 only
NOT_ENGINE = (["acc", "tickp", "t", "ps", "tout", "rxf_count", "rxf_rd", "txf_count", "txf_rd", "overrun", "underrun",
               "bitc", "ill", "isr", "isr_cnt", "oe", "osr", "osr_cnt", "out", "pc", "ran", "run", "stalling", "step",
               "tr", "x", "y", "mode", "init_hold", "init_hold_o", "init_hold_p", "init_hold_tr0", "init_hold_v"]
              + [f"{f}_mem_{i}" for f in ("rxf", "txf") for i in range(8)]
              + [f"shd_{v}_{s}" for v in range(4) for s in ("a", "k", "y")])
N_CORES = 3
CFG_RE = re.compile(r"cfg_0x[0-9a-f]{2}(_cpl)?")

H2_F = ["hif_bitc", "hif_bytec", "hif_par", "hif_sh", "hif_misosh", "hif_busyf", "hif_cmd", "hif_ign", "hif_ref",
        "hif_addr", "hif_past", "hif_hi", "hif_hold", "hif_snap", "hif_rxl", "hif_txl"]
H2_P = ["hif_cs1_cpl", "hif_cs_s_cpl", "hif_cs_p_cpl", "hif_sck1", "hif_sck_s", "hif_sck_p", "hif_mosi1", "hif_mosi_s",
        "hif_mosi_p"]
H2_O = ["hif_pop_pend", "hif_pop_cnt", "hif_pop_core", "hif_err", "hif_crc_cpl", "hif_rec_cfg0_cpl", "hif_rec_cfg1",
        "hif_o7_idx", "hif_o7_out", "hif_op_valid", "hif_op_type", "hif_op_addr", "hif_op_data", "hif_pop_now",
        "hif_act_arm", "hif_act_mark", "hif_act_reccfg", "hif_act_recclose"]
H2_GROUP = {**{n: "F" for n in H2_F}, **{n: "P" for n in H2_P}, **{n: "O" for n in H2_O}}

OP_REGS = ["u_host_if$hif_op_valid", "u_host_if$hif_op_type", "u_host_if$hif_op_addr", "u_host_if$hif_op_data",
           "u_host_if$hif_pop_now", "u_host_if$hif_pop_core"]   # the OP bus of hw/README.md 23.4 (amendment A1)
OP_FREE = OP_REGS[:4]   # allowed at every boundary sink
# amendment A5 (W7-F7F): hif_pop_now and hif_pop_core only through their OP-bus gate of hw/README.md 23.4:
# op_valid = pop_now | op_valid, op_type[2] = pop_now | op_type[2], op_addr[9:8] = (pop_now ? pop_core : 0) | op_addr[9:8]
OP_GATED = {"u_host_if$hif_pop_now": [("u_host_if$hif_op_valid", None), ("u_host_if$hif_op_type", 2),
                                      ("u_host_if$hif_pop_core", None)],
            "u_host_if$hif_pop_core": [("u_host_if$hif_pop_now", None)]}
M_REG = "chip_sync2"
RST_SYNC_REG = "u_reset_sync$rs_sync"
STAGE1 = ["chip_sync1", "u_host_if$hif_sck1", "u_host_if$hif_cs1_cpl", "u_host_if$hif_mosi1"]
HIF_SYNC = ["u_host_if$hif_sck1", "u_host_if$hif_sck_s", "u_host_if$hif_cs1_cpl", "u_host_if$hif_cs_s_cpl",
            "u_host_if$hif_mosi1", "u_host_if$hif_mosi_s"]
T6P_NAMED = (["chip_sync1", "chip_sync2"] + HIF_SYNC + ["u_host_if$hif_rec_cfg0_cpl", "u_host_if$hif_rec_cfg1"]
             + ["u_recorder$" + n for n in ["rec_prev_m", "rec_hist2", "rec_ivl", "rec_p_sched_cpl", "rec_arm_cnt",
                                            "rec_close_left", "rec_q"] + [f"rec_ffq_{i}" for i in range(12)]
                + ["rec_wp", "rec_rp", "rec_count", "rec_wcnt_q", "rec_state_q", "rec_ovf_q", "rec_nwv", "rec_misr"]]
             + ["u_trace$" + n for n in ["trc_word", "trc_left", "trc_div", "trc_w", "trc_k"]])
T6P_COMPLETE = ["chip_sync1", "chip_sync2"] + HIF_SYNC
STAGES = ["u_boundary$chip_rbv1", "u_boundary$chip_rbv2", "u_boundary$chip_rbe1", "u_boundary$chip_rbe2"]
PAD_MUST = [("u_boundary$core0_out", False), ("chip_sync2", False), ("u_boundary$chip_osel_uio_", True),
            ("u_boundary$chip_osel_uo_", True)]
PADS = ["uo_out", "uio_out", "uio_oe"]
BOUNDARY_MACROS = ["prog_sram_0", "prog_sram_1", "prog_sram_2"]
OTHER_MACROS = ["rec_sram"]


def block_of(reg):
    for p in ("u_boundary$", "u_host_if$", "u_recorder$", "u_trace$", "u_reset_sync$"):
        if reg.startswith(p):
            return p[:-1]
    if reg in ("chip_sync1", "chip_sync2"):
        return "sync"
    return None


def b1_class(reg):
    """class of a u_boundary$core<n>_ register: 'B1', '1'..'6', 'NE' (not the engine), None if not a core register,
    '?' if a core register the table does not name"""
    m = re.fullmatch(r"u_boundary\$core(\d)_(\w+)", reg)
    if not m:
        return None
    n, s = int(m.group(1)), m.group(2)
    if n >= N_CORES:
        return "?"
    if s in B1_SET:
        return "B1"
    for c, names in EXC.items():
        if s in names:
            return c
    if CFG_RE.fullmatch(s):
        return "5"
    if s in EXC6:
        return "6" if n == 0 else "?"
    if s in NOT_ENGINE:
        return "NE"
    return "?"


# ---------------------------------------------------------------- RTL (contract 3.1)

ID = r"[A-Za-z_][A-Za-z0-9_$]*"
TOK = re.compile(rf"\s*(\d+'[sS]?[bhdoBHDO][0-9a-fA-F_xzXZ]+|{ID}|\d+|==|!=|<=|>=|<<|>>|&&|\|\||[~&|^?:\[\]{{}}(),<>+\-*!])")
C0, C1 = ("c", 0), ("c", 1)
OPQ = ("op", None)


def tokens(s):
    out, i = [], 0
    s = s.strip()
    while i < len(s):
        m = TOK.match(s, i)
        if not m:
            raise InputError(f"RTL: cannot tokenize {s[i:i + 30]!r}")
        out.append(m.group(1))
        i = m.end()
    return out


class Parser:
    PREC = [["||"], ["&&"], ["|"], ["^"], ["&"], ["==", "!="], ["<", ">", "<=", ">="], ["<<", ">>"], ["+", "-"], ["*"]]

    def __init__(self, toks):
        self.t, self.i = toks, 0

    def peek(self):
        return self.t[self.i] if self.i < len(self.t) else None

    def eat(self, x=None):
        if self.i >= len(self.t):
            raise InputError("RTL: unexpected end of expression")
        v = self.t[self.i]
        if x is not None and v != x:
            raise InputError(f"RTL: expected {x!r}, got {v!r}")
        self.i += 1
        return v

    def parse(self):
        e = self.expr()
        if self.i != len(self.t):
            raise InputError(f"RTL: trailing tokens {self.t[self.i:self.i + 3]}")
        return e

    def expr(self):
        c = self.binop(0)
        if self.peek() == "?":
            self.eat("?")
            a = self.expr()
            self.eat(":")
            b = self.expr()
            return ("mux", c, a, b)
        return c

    def binop(self, lvl):
        if lvl == len(self.PREC):
            return self.unary()
        a = self.binop(lvl + 1)
        while self.peek() in self.PREC[lvl]:
            op = self.eat()
            a = ("bin", op, a, self.binop(lvl + 1))
        return a

    def unary(self):
        if self.peek() in ("~", "!", "-", "&", "|", "^"):
            op = self.eat()
            return ("un", op, self.unary())
        return self.primary()

    def primary(self):
        t = self.peek()
        if t == "(":
            self.eat("(")
            e = self.expr()
            self.eat(")")
            return self.post(e)
        if t == "{":
            self.eat("{")
            items = [self.expr()]
            if self.peek() == "{":
                raise InputError("RTL: replication not supported")
            while self.peek() == ",":
                self.eat(",")
                items.append(self.expr())
            self.eat("}")
            return self.post(("cat", items))
        if t is not None and "'" in t:
            self.eat()
            w, rest = t.split("'")
            rest = rest.lstrip("sS")
            base, dig = rest[0].lower(), rest[1:].replace("_", "")
            if not w:
                raise InputError(f"RTL: unsized literal {t}")
            if any(ch in "xzXZ" for ch in dig):
                return ("x", int(w))
            return ("const", int(w), int(dig, {"b": 2, "h": 16, "d": 10, "o": 8}[base]))
        if t is not None and re.fullmatch(r"\d+", t):
            self.eat()
            return ("const", 32, int(t))
        if t is not None and re.fullmatch(ID, t):
            self.eat()
            return self.post(("id", t))
        raise InputError(f"RTL: unexpected token {t!r}")

    def post(self, e):
        while self.peek() == "[":
            self.eat("[")
            hi = int(self.eat())
            lo = hi
            if self.peek() == ":":
                self.eat(":")
                lo = int(self.eat())
            self.eat("]")
            e = ("sel", e, hi, lo)
        return e


def inv(t):
    if t[0] == "c":
        return ("c", 1 - t[1])
    if t[0] == "l":
        return ("l", t[1], t[2], not t[3])
    return t   # an inverted mux carries the same data candidates (copies up to polarity)


def cands(t):
    if t[0] == "c":
        return frozenset()
    if t[0] == "l":
        return frozenset([(t[1], t[2])])
    return t[1]


ALWAYS = re.compile(
    r"always @\(posedge (\S+) or negedge (\S+)\) begin if \((\S+) == 0\) (\S+) <= (\S+); else "
    r"(?:if \((\S+)\) \4 <= (\S+); else )?(?:if \((\S+)\) )?\4 <= (\S+); end")


class Rtl:
    def __init__(self, text):
        body = re.sub(r"/\*.*?\*/", " ", text, flags=re.S)
        body = re.sub(r"\(\*.*?\*\)", " ", body, flags=re.S)
        body = re.sub(r"//[^\n]*", "", body)
        self.decl = {}
        for m in re.finditer(rf"^\s*(wire|reg|input|output)\s+(?:\[(\d+):(\d+)\]\s+)?({ID})\s*;", body, re.M):
            k, n = m.group(1), m.group(4)
            w = int(m.group(2)) - int(m.group(3)) + 1 if m.group(2) else 1
            lo = int(m.group(3)) if m.group(3) else 0
            if n in self.decl:
                if self.decl[n][0] in ("input", "output") and k == "wire":
                    continue
                raise InputError(f"RTL: {n} declared twice")
            self.decl[n] = (k, w, lo)
        if not self.decl:
            raise InputError("RTL: no declarations")
        self.regs = {n for n, d in self.decl.items() if d[0] == "reg"}
        self.assign_text = {}
        for m in re.finditer(rf"^\s*assign\s+({ID})\s*=\s*(.*?);", body, re.M | re.S):
            if m.group(1) in self.assign_text:
                raise InputError(f"RTL: two assigns to {m.group(1)}")
            self.assign_text[m.group(1)] = " ".join(m.group(2).split())
        self.inst_out = set()
        for m in re.finditer(r"^\s*(RM_IHPSG13_\w+)\s+(\w+)\s*\((.*?)\);", body, re.M | re.S):
            for pm in re.finditer(rf"\.(\w+)\s*\(\s*({ID})\s*\)", m.group(3)):
                if pm.group(1).startswith("A_DOUT"):
                    self.inst_out.add(pm.group(2))
        self.always = {}
        for m in re.finditer(r"^\s*always\b.*?^\s*end\s*$", body, re.M | re.S):
            blk = " ".join(m.group(0).split())
            a = ALWAYS.fullmatch(blk)
            if not a or a.group(2) != a.group(3):
                raise InputError(f"RTL: always block of another form: {blk[:160]}")
            r = a.group(4)
            if r not in self.regs or r in self.always:
                raise InputError(f"RTL: always block for {r} (not a reg, or twice)")
            self.always[r] = {"clk": a.group(1), "rst": a.group(2), "z": a.group(5), "c": a.group(6),
                              "z2": a.group(7), "e": a.group(8), "d": a.group(9)}
        missing = sorted(self.regs - set(self.always))
        if missing:
            raise InputError(f"RTL: reg without an always block: {missing[:3]}")
        for r in self.regs:
            if block_of(r) is None:
                raise InputError(f"RTL: register {r} has no known block prefix")
        self.ast, self.memo, self.sup = {}, {}, {}

    def name_terms(self, n):
        if n in self.memo:
            r = self.memo[n]
            if r is None:
                raise InputError(f"RTL: combinational loop through {n}")
            return r
        if n not in self.decl:
            raise InputError(f"RTL: undeclared {n}")
        k, w, lo = self.decl[n]
        if n in self.regs or k == "input" or n in self.inst_out or n not in self.assign_text:
            r = [("l", n, lo + i, False) for i in range(w)]
        else:
            self.memo[n] = None
            if n not in self.ast:
                self.ast[n] = Parser(tokens(self.assign_text[n])).parse()
            r = self.ev(self.ast[n], w)
        self.memo[n] = r
        return r

    def expr_terms(self, text, w):
        return self.ev(Parser(tokens(text)).parse(), w)

    def ev(self, e, w=None):
        k = e[0]
        if k == "id":
            r = self.name_terms(e[1])
        elif k == "sel":
            base = self.ev(e[1])
            off = self.decl[e[1][1]][2] if e[1][0] == "id" else 0
            if not (0 <= e[3] - off <= e[2] - off < len(base)):
                raise InputError(f"RTL: select out of range {e}")
            r = base[e[3] - off:e[2] - off + 1]
        elif k == "cat":
            r = []
            for x in reversed(e[1]):
                r += self.ev(x)
        elif k == "const":
            r = [("c", (e[2] >> i) & 1) for i in range(e[1])]
        elif k == "x":
            r = [OPQ] * e[1]
        elif k == "un":
            a = self.ev(e[2])
            op = e[1]
            if op == "~":
                r = [inv(t) for t in a]
            elif op in ("!", "|"):
                r = [self.red_or(a, op == "!")]
            elif op == "&":
                r = [inv(self.red_or([inv(t) for t in a], False))]
            elif op == "-" and all(t[0] == "c" for t in a):
                v = (-self.val(a)) % (1 << len(a))
                r = [("c", (v >> i) & 1) for i in range(len(a))]
            else:
                r = [OPQ] * (len(a) if op == "-" else 1)
        elif k == "bin":
            r = self.binop(e[1], self.ev(e[2]), self.ev(e[3]))
        elif k == "mux":
            c = self.ev(e[1])
            c = c[0] if len(c) == 1 else self.red_or(c, False)
            a, b = self.ev(e[2]), self.ev(e[3])
            n = max(len(a), len(b))
            a = a + [C0] * (n - len(a))
            b = b + [C0] * (n - len(b))
            r = (a if c[1] else b) if c[0] == "c" else [self.mux1(c, x, y) for x, y in zip(a, b)]
        else:
            raise InputError(f"RTL: expression kind {k}")
        if w is not None:
            r = r[:w] + [C0] * (w - len(r))
        return r

    @staticmethod
    def val(a):
        return sum(t[1] << i for i, t in enumerate(a))

    @staticmethod
    def red_or(a, neg):
        if any(t == C1 for t in a):
            return C0 if neg else C1
        nz = [t for t in a if t != C0]
        if not nz:
            return C1 if neg else C0
        if len(nz) == 1:
            return inv(nz[0]) if neg else (nz[0] if nz[0][0] != "op" else OPQ)
        return OPQ

    @staticmethod
    def mux1(c, x, y):
        if x == y and x[0] != "op":
            return x
        if x == C1 and y == C0:
            return c
        if x == C0 and y == C1:
            return inv(c)
        cx, cy = cands(x), cands(y)
        if cx is None or cy is None:
            return OPQ
        return ("op", cx | cy)

    @staticmethod
    def bit2(op, x, y):
        for p, q in ((x, y), (y, x)):
            if p[0] == "c":
                if op == "&":
                    return C0 if p[1] == 0 else (q if q[0] != "op" else OPQ)
                if op == "|":
                    return C1 if p[1] == 1 else (q if q[0] != "op" else OPQ)
                return (q if p[1] == 0 else inv(q)) if q[0] != "op" else OPQ
        if x[0] == "l" and y[0] == "l" and x[1:3] == y[1:3]:
            if x[3] == y[3]:
                return C0 if op == "^" else x
            return {"&": C0, "|": C1, "^": C1}[op]
        return OPQ

    def binop(self, op, a, b):
        n = max(len(a), len(b))
        a = a + [C0] * (n - len(a))
        b = b + [C0] * (n - len(b))
        if op in ("&", "|", "^"):
            return [self.bit2(op, x, y) for x, y in zip(a, b)]
        if op in ("&&", "||"):
            return [self.bit2("&" if op == "&&" else "|", self.red_or(a, False), self.red_or(b, False))]
        if op in ("==", "!="):
            if all(t[0] == "c" for t in a + b):
                return [("c", int((self.val(a) == self.val(b)) == (op == "==")))]
            if all(t[0] != "op" for t in a + b):
                diffs = [self.bit2("^", x, y) for x, y in zip(a, b)]
                ne = self.red_or(diffs, False)
                if ne[0] != "op":
                    return [ne if op == "!=" else inv(ne)]
            return [OPQ]
        if op in ("<", ">", "<=", ">="):
            if all(t[0] == "c" for t in a + b):
                va, vb = self.val(a), self.val(b)
                return [("c", int({"<": va < vb, ">": va > vb, "<=": va <= vb, ">=": va >= vb}[op]))]
            # amendment A3: x < 2^k (x <= 2^k-1) is NOR of x[n-1:k]; x >= 2^k (x > 2^k-1) is their OR (either side)
            x, c, o = (a, b, op) if all(t[0] == "c" for t in b) else (b, a, {"<": ">", ">": "<", "<=": ">=", ">=": "<="}[op])
            if all(t[0] == "c" for t in c):
                v = self.val(c) + (1 if o in ("<=", ">") else 0)
                if v > 0 and v & (v - 1) == 0 and v.bit_length() - 1 < n:
                    hi = self.red_or(x[v.bit_length() - 1:], False)
                    if hi[0] != "op":
                        return [inv(hi) if o in ("<", "<=") else hi]
            return [OPQ]
        if op in ("+", "-", "<<", ">>") and all(t == C0 for t in b):
            return a
        if op == "+" and all(t == C0 for t in a):
            return b
        if op in ("+", "-", "*", "<<", ">>"):
            if all(t[0] == "c" for t in a + b):
                f = {"+": lambda x, y: x + y, "-": lambda x, y: x - y, "*": lambda x, y: x * y,
                     "<<": lambda x, y: x << y, ">>": lambda x, y: x >> y}[op]
                v = f(self.val(a), self.val(b)) % (1 << n)
                return [("c", (v >> i) & 1) for i in range(n)]
            return [OPQ] * n
        raise InputError(f"RTL: operator {op}")

    def support(self, n):
        """word-level registers reachable backwards from name n through assigns"""
        if n in self.sup:
            return self.sup[n]
        self.sup[n] = frozenset()
        if n in self.regs:
            s = frozenset([n])
        elif n in self.assign_text:
            s = set()
            for x in set(re.findall(ID, self.assign_text[n])):
                if x in self.decl:
                    s |= self.support(x)
            s = frozenset(s)
        else:
            s = frozenset()
        self.sup[n] = s
        return s

    def signatures(self):
        """register bit -> (Z, C, Z2, E, D) terms, or None if any is opaque (contract 3.1, RTL-equivalent bits)"""
        out = {}
        for r, a in self.always.items():
            _, w, lo = self.decl[r]
            parts = []
            for key in ("z", "c", "z2", "e", "d"):
                if a[key] is None:
                    parts.append([C1] * w)
                    continue
                t = self.expr_terms(a[key], w if key in ("z", "z2", "d") else None)
                parts.append(t if key in ("z", "z2", "d") else t * w if len(t) == 1 else None)
            if any(p is None for p in parts):
                continue
            for i in range(w):
                sig = (a["clk"], a["rst"]) + tuple(p[i] for p in parts)
                if any(t[0] == "op" for t in sig[2:]):
                    continue
                if any(t[0] == "l" and (t[1], t[2]) == (r, lo + i) for t in sig[2:]):
                    sig = sig + (("self",),)   # a self-reference makes the bit unique to itself
                    continue
                out[(r, lo + i)] = sig
        return out


# ---------------------------------------------------------------- netlist (contract section 2)

class Netlist:
    def __init__(self, nl, lib, top, blackboxes, inst):
        mods = nl.get("modules", {})
        if top not in mods:
            raise InputError(f"top module {top!r} not in the netlist")
        m = mods[top]
        self.lib, self.inst = lib, inst
        self.ports = m.get("ports", {})
        self.problems = []
        cells = {}
        for n, c in m.get("cells", {}).items():
            if c.get("type") == "$scopeinfo" and not c.get("connections"):
                continue
            cells[n] = c
        self.cells = cells
        self.driver, self.sinks, self.outsinks = {}, collections.defaultdict(list), collections.defaultdict(list)
        self.kind, self.dirs = {}, {}
        for pname, p in self.ports.items():
            for k, b in enumerate(p.get("bits", [])):
                if isinstance(b, str):
                    continue
                if p["direction"] == "input":
                    self.driver[b] = ("port", pname, k)
                elif p["direction"] == "output":
                    self.outsinks[b].append((pname, k))
        for cn, c in sorted(cells.items()):
            t = c.get("type")
            if t in lib.cells:
                lc = lib.cells[t]
                dirs = lc.pins
                self.kind[cn] = {"ff": "flop", "latch": "latch"}.get(lc.seq, "comb")
            elif t in blackboxes:
                dirs = c.get("port_directions") or {p: v["direction"] for p, v in mods.get(t, {}).get("ports", {}).items()}
                self.kind[cn] = "macro"
            else:
                what = "unmapped yosys cell" if str(t).startswith("$") else "unknown cell type"
                self.problems.append(f"ATTR {cn}: {what} {t}")
                self.kind[cn] = "unknown"
                dirs = {}
            self.dirs[cn] = dirs
            if self.kind[cn] == "latch":
                self.problems.append(f"ATTR {cn}: {t} is a latch")
            for pin, bits in c.get("connections", {}).items():
                d = dirs.get(pin)
                for b in bits:
                    if isinstance(b, str):
                        continue
                    if d == "output":
                        if b in self.driver:
                            self.problems.append(f"ATTR bit {b}: driven twice ({self.desc(self.driver[b])} and {cn}.{pin})")
                        self.driver[b] = ("cell", cn, pin)
                    elif d == "input":
                        self.sinks[b].append((cn, pin))
                    elif self.kind[cn] != "unknown":
                        self.problems.append(f"ATTR {cn}: pin {pin} of {t} has direction {d!r}")
        self.names = collections.defaultdict(list)
        for nm, nn in m.get("netnames", {}).items():
            if nn.get("hide_name") or nm.startswith("$"):
                continue
            bits = nn.get("bits", [])
            off, upto = nn.get("offset", 0), nn.get("upto", 0)
            for k, b in enumerate(bits):
                if isinstance(b, str):
                    continue
                if len(bits) == 1 and "offset" not in nn:
                    self.names[b].append((nm, None))
                else:
                    self.names[b].append((nm, (off + len(bits) - 1 - k) if upto else off + k))
        self.flops = sorted(cn for cn, k in self.kind.items() if k == "flop")
        self.macros = sorted(cn for cn, k in self.kind.items() if k == "macro")

    def desc(self, d):
        if d[0] == "port":
            return f"port {d[1]}[{d[2]}]"
        if d[0] == "cell":
            return f"{d[1]}.{d[2]}"
        return str(d)

    def conn(self, cn, pin):
        bits = self.cells[cn]["connections"].get(pin)
        return bits[0] if bits else None

    def q_pin(self, cn):
        lc = self.lib.cells[self.cells[cn]["type"]]
        return next((p for p, f in lc.functions.items() if lc.pins.get(p) == "output" and f.replace(" ", "") == "IQ"), None)

    def out_bits(self, cn):
        """every output bit of a cell (a flop's Q, Q_N, ...: amendment A5, every output of a flop is its source)"""
        return self.comb_out_bits(cn)

    def comb_out_bits(self, cn):
        return [b for p, bits in self.cells[cn]["connections"].items() if self.dirs[cn].get(p) == "output"
                for b in bits if not isinstance(b, str)]

    def comb_in_bits(self, cn):
        return [b for p, bits in self.cells[cn]["connections"].items() if self.dirs[cn].get(p) == "input" for b in bits]

    def const_of(self, cn):
        lc = self.lib.cells.get(self.cells[cn]["type"])
        return lc.const if lc is not None else None

    def fanin(self, bits):
        """sources of the combinational fan-in of bits: ('flop', cn) ('macro', cn, pin) ('port', p, k) ('const', v)
        ('undriven', bit) ('unknown', cn)"""
        out, seen, stack = set(), set(), list(bits)
        while stack:
            b = stack.pop()
            if isinstance(b, str):
                out.add(("const", b))
                continue
            if b in seen:
                continue
            seen.add(b)
            d = self.driver.get(b)
            if d is None:
                out.add(("undriven", b))
            elif d[0] == "port":
                out.add(d)
            else:
                cn = d[1]
                k = self.kind[cn]
                if k == "flop":
                    out.add(("flop", cn))
                elif k == "macro":
                    out.add(("macro", cn, d[2]))
                elif k == "comb":
                    c = self.const_of(cn)
                    if c is not None:
                        out.add(("const", c))
                    else:
                        stack.extend(self.comb_in_bits(cn))
                else:
                    out.add(("unknown", cn))
        return out

    def fanout(self, bits):
        """sinks of the combinational fan-out: ('pin', cn, pin) for flop/macro/unknown inputs, ('out', p, k)"""
        out, seen, stack = set(), set(), list(bits)
        while stack:
            b = stack.pop()
            if b in seen or isinstance(b, str):
                continue
            seen.add(b)
            for pk in self.outsinks.get(b, []):
                out.add(("out",) + pk)
            for cn, pin in self.sinks.get(b, []):
                if self.kind[cn] == "comb":
                    stack.extend(self.comb_out_bits(cn))
                else:
                    out.add(("pin", cn, pin))
        return out

    def root_bi(self, bit):
        """through buffers and inverters (one input, one output, function A or !A): the OP-bus gate of A5"""
        for _ in range(100000):
            if isinstance(bit, str):
                return ("const", bit)
            d = self.driver.get(bit)
            if d is None or d[0] != "cell" or self.kind.get(d[1]) != "comb":
                return d
            lc = self.lib.cells[self.cells[d[1]]["type"]]
            ins = [p for p, dd in lc.pins.items() if dd == "input"]
            outs = [p for p, dd in lc.pins.items() if dd == "output"]
            if len(ins) != 1 or len(outs) != 1:
                return d
            f = lc.functions.get(outs[0], "").replace(" ", "")
            if f not in (ins[0], "!" + ins[0], "(" + ins[0] + ")", "!(" + ins[0] + ")", "(!" + ins[0] + ")", ins[0] + "'"):
                return d
            bit = self.cells[d[1]]["connections"][ins[0]][0]
        return ("loop",)

    def root(self, bit):
        """through buffers only (as check_reset_tree)"""
        for _ in range(100000):
            if isinstance(bit, str):
                return ("const", bit)
            d = self.driver.get(bit)
            if d is None:
                return ("undriven",)
            if d[0] == "cell":
                lc = self.lib.cells.get(self.cells[d[1]]["type"])
                if lc is not None and lc.const is not None:
                    return ("const", lc.const)
                if lc is not None and lc.is_buffer:
                    inp = next(p for p, dd in lc.pins.items() if dd == "input")
                    bit = self.cells[d[1]]["connections"][inp][0]
                    continue
            return d
        return ("loop",)


# ---------------------------------------------------------------- attribution (contract section 3)

class Attribution:
    def __init__(self, nlst, rtl, fsm, fsm_bits=None):
        self.n, self.rtl, self.fsm = nlst, rtl, set(fsm)
        fsm_bits = fsm_bits or {}
        self.problems, self.report = [], []
        self.sets = {}      # flop -> frozenset of (reg, bit|None)
        self.rule = {}      # flop -> rule name
        pref = nlst.inst + "."
        nameless = []
        for f in nlst.flops:
            q = nlst.q_pin(f)
            qb = nlst.conn(f, q) if q else None
            if qb is None or isinstance(qb, str):
                self.problems.append(f"ATTR {f}: no Q connection")
                continue
            exact, cand, fsmr, shown = set(), set(), set(), []
            for nm, idx in nlst.names.get(qb, []):
                shown.append(nm)
                if not nm.startswith(pref):
                    continue
                base = nm[len(pref):]
                mm = re.fullmatch(r"(.*)\[(\d+)\]", base)
                if idx is None and base not in rtl.decl and mm and mm.group(1) in rtl.decl:
                    base, idx = mm.group(1), int(mm.group(2))
                if base not in rtl.decl:
                    continue
                _, w, lo = rtl.decl[base]
                if idx is None:
                    idx = lo
                if not (lo <= idx < lo + w):
                    if base in self.fsm:
                        fsmr.add(base)
                    continue
                t = rtl.name_terms(base)[idx - lo]
                if t[0] == "l" and t[1] in rtl.regs:
                    exact.add((t[1], t[2]))
                elif t[0] == "op" and t[1]:
                    cand |= {x for x in t[1] if x[0] in rtl.regs}
                elif t[0] == "op":
                    sup = rtl.support(base)
                    if len(sup) == 1 and next(iter(sup)) in self.fsm:
                        fsmr.add(next(iter(sup)))
            if exact:
                self.sets[f], self.rule[f] = frozenset(exact), "exact" if len(exact) == 1 else "merged"
            elif cand:
                self.sets[f], self.rule[f] = frozenset(cand), "candidate"
            elif fsmr:
                self.sets[f], self.rule[f] = frozenset((r, None) for r in fsmr), "fsm"
            elif not any(nm.startswith(pref) for nm in shown):
                nameless.append(f)   # amendment A2: no name under the instance prefix
            else:
                self.problems.append(f"ATTR {f} (Q names {', '.join(sorted(shown)[:4])}): cannot assign")
        # RTL-equivalent bits (contract 3.1)
        sigs = rtl.signatures()
        groups = collections.defaultdict(set)
        for b, s in sigs.items():
            groups[s].add(b)
        self.equiv = {}
        for g in groups.values():
            if len(g) > 1:
                for b in g:
                    self.equiv[b] = frozenset(g)
        for f, s in list(self.sets.items()):
            ext = set(s)
            for b in s:
                ext |= self.equiv.get(b, set())
            self.sets[f] = frozenset(ext)
        covered = set()
        for s in self.sets.values():
            covered |= s
        self.fsm_regs_with_flop = {r for s in self.sets.values() for r, i in s if r in self.fsm}
        # FSM association rule (contract 3.4 as amended, A2): a nameless flop belongs to the FSM register R iff R is
        # the only FSM register with (a flop of R in the nameless flop's D fan-in) and (the nameless flop in the D
        # fan-in of a flop of R); the number of flops of each FSM register is bounded after this block (A5)
        if nameless:
            fsm_flops = {r: [g for g in nlst.flops if any(x == r for x, _ in self.sets.get(g, ()))] for r in self.fsm}
            reads = {}   # FSM register -> flops in the D fan-in of its flops

            def dsrc(g):
                return {s[1] for s in nlst.fanin([nlst.conn(g, "D")]) if s[0] == "flop"}
            for r, fl in fsm_flops.items():
                acc = set()
                for g in fl:
                    acc |= dsrc(g)
                reads[r] = acc
            for f in nameless:
                if not self.fsm:
                    self.problems.append(f"ATTR {f}: nameless flop and no FSM register given (--fsm, --synth-log)")
                    continue
                mine = dsrc(f)
                hit = sorted(r for r in self.fsm if f in reads[r] and any(g in mine for g in fsm_flops[r]))
                if len(hit) != 1:
                    self.problems.append(f"ATTR {f}: nameless flop: FSM registers in a loop with it: {hit or 'none'} (want exactly one)")
                    continue
                self.sets[f], self.rule[f] = frozenset([(hit[0], None)]), "nameless"
        # amendment A5: every FSM register, nameless flops or not: at most N + K flops when the synthesis log names it
        # (N its encoded state bits, K the bits of its original register yosys kept), else at most w + 2^w
        self.fsm_bound = {}
        for r in sorted(self.fsm):
            k = sum(1 for g in nlst.flops if any(x == r for x, _ in self.sets.get(g, ())))
            w = rtl.decl[r][1]
            if r in fsm_bits:
                nk = fsm_bits[r]
                if nk is None or nk[0] is None:
                    self.problems.append(f"ATTR FSM register {r}: the synthesis log extracts it but gives no number of state bits")
                    continue
                bound, how = nk[0] + nk[1], f"{nk[0]} encoded state bits + {nk[1]} kept bits (synthesis log)"
            else:
                bound, how = w + 2 ** w, f"its {w} bits + 2^{w} one-hot states (no synthesis log for it)"
            self.fsm_bound[r] = (k, bound)
            if k > bound:
                self.problems.append(f"ATTR FSM register {r}: {k} flops, more than {bound} = {how}")
        U = sum(1 for r in self.fsm for i in range(rtl.decl[r][2], rtl.decl[r][2] + rtl.decl[r][1]) if (r, i) not in covered)
        self.covered = covered
        cnt = collections.Counter(self.rule.values())
        self.report.append(f"flops {len(nlst.flops)}: " + ", ".join(f"{k} {v}" for k, v in sorted(cnt.items()))
                           + f"; nameless {len(nameless)}; FSM registers {len(self.fsm)} ({U} bits without a flop)"
                           + "; FSM flops/bound " + " ".join(f"{r.split('$')[-1]}:{k}/{b}" for r, (k, b) in sorted(self.fsm_bound.items()))
                           + f"; RTL-equivalent bit groups {sum(1 for g in groups.values() if len(g) > 1)}")
        for f in nlst.flops:
            if self.rule.get(f) == "merged":
                self.report.append(f"MERGED {f}: {sorted(self.sets[f])}")
        self.missing = collections.defaultdict(list)
        for r in sorted(rtl.regs):
            _, w, lo = rtl.decl[r]
            for i in range(lo, lo + w):
                if not self.has_flop(r, i):
                    self.missing[r].append(i)
        for r, l in self.missing.items():
            self.report.append(f"MISSING {r}[{','.join(map(str, l))}] (of {rtl.decl[r][1]} bits)")

    def regs(self, f):
        return {r for r, _ in self.sets.get(f, ())}

    def flops_of(self, pred):
        return [f for f in self.n.flops if any(pred(r) for r in self.regs(f))]

    def has_flop(self, r, i):
        """(r, i) has a flop: by rules 1-2 (its own or an RTL-equivalent's); an FSM register's bits: any flop of r"""
        if r in self.fsm:
            return any(x == r for f in self.n.flops for x, _ in self.sets.get(f, ()))
        return (r, i) in self.covered


# ---------------------------------------------------------------- checks (contract section 4)

def read_hif_table(path):
    try:
        src = open(path).read()
        tree = ast.parse(src)
    except (OSError, SyntaxError, ValueError) as e:
        raise InputError(f"cannot read {path}: {e}")
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "TABLE" for t in node.targets):
            try:
                table = ast.literal_eval(node.value)
            except ValueError as e:
                raise InputError(f"{path}: TABLE is not a literal: {e}")
            if not isinstance(table, dict) or not all(isinstance(v, tuple) and v for v in table.values()):
                raise InputError(f"{path}: TABLE has another shape")
            return {k: v[0] for k, v in table.items()}
    raise InputError(f"{path}: no TABLE assignment")


def read_engine_classes(path):
    try:
        src = open(path).read()
    except OSError as e:
        raise InputError(f"cannot read {path}: {e}")
    src = re.sub(r"\(\*.*?\*\)", " ", src, flags=re.S)
    m = re.search(r"let\s+classes\s*=\s*\[(.*?)\]\s*;;", src, re.S)
    if not m:
        raise InputError(f"{path}: no `let classes = [...] ;;`")
    out = {}
    for tag, body in re.findall(r'"(\w+)"\s*,\s*\[([^\]]*)\]', m.group(1)):
        out[tag] = re.findall(r'"(\w+)"', body)
    if not out:
        raise InputError(f"{path}: classes list empty")
    return out


def check_b1(a, rtl, engine):
    P, R = [], []
    core_regs = [r for r in sorted(rtl.regs) if re.match(r"u_boundary\$core\d+_", r)]
    for r in core_regs:
        if b1_class(r) == "?":
            P.append(f"B1 {r}: cannot assign (not in the B1 set, 1-6 or the closed not-the-engine list)")
    for n in range(N_CORES):
        want = dict(B1_SET)
        for c in "1234":
            want.update(EXC[c])
        if n == 0:
            want.update(EXC6)
        for s, w in want.items():
            r = f"u_boundary$core{n}_{s}"
            if r not in rtl.regs:
                P.append(f"B1 {r}: absent from the RTL")
            elif rtl.decl[r][1] != w:
                P.append(f"B1 {r}: width {rtl.decl[r][1]}, the spec says {w}")
    eng = {c: set(v) for c, v in engine.items()}
    spec = {"B1": set(B1_SET), **{c: set(EXC[c]) for c in "1234"}}
    if eng != spec:
        diff = {c: (sorted(eng.get(c, set()) - spec.get(c, set())), sorted(spec.get(c, set()) - eng.get(c, set())))
                for c in set(eng) | set(spec) if eng.get(c) != spec.get(c)}
        P.append(f"B1 engine.ml classes differ from the spec table (extra, missing): {diff}")
    pref = a.n.inst + "."
    for f in a.n.flops:
        regs = a.regs(f)
        cl = {b1_class(r) for r in regs}
        if not regs or cl == {None}:
            continue
        if len(cl) != 1 or "?" in cl:
            P.append(f"B1 {f} ambiguous or unassigned: registers {sorted(regs)} classes {sorted(map(str, cl))}")
        q = a.n.conn(f, a.n.q_pin(f))
        for nm, _ in a.n.names.get(q, []):
            base = re.sub(r"\[\d+\]$", "", nm[len(pref):]) if nm.startswith(pref) else None
            if base and re.match(r"u_boundary\$core\d+_", base) and b1_class(base) == "?":
                P.append(f"B1 {f}: carries the name {nm}, a core register the table does not name")
    for n in range(N_CORES):
        for s, w in B1_SET.items():
            r = f"u_boundary$core{n}_{s}"
            if r not in rtl.regs:
                continue
            _, rw, lo = rtl.decl[r]
            for i in range(lo, lo + rw):
                if not a.has_flop(r, i):
                    P.append(f"B1 {r}[{i}] has no flop")
    for s in B1_SET:
        r = f"u_boundary$core0_{s}"
        if not a.flops_of(lambda x, r=r: x == r):
            P.append(f"B1 non-vacuity: no flop of {r}")
    cnt = collections.Counter()
    for f in a.n.flops:
        cl = {b1_class(r) for r in a.regs(f)} - {None}
        if len(cl) == 1:
            cnt[next(iter(cl))] += 1
    R.append("B1 flops per class: " + ", ".join(f"{k} {v}" for k, v in sorted(cnt.items())))
    return P, R


def check_h2(a, rtl, hif):
    P, R = [], []
    regs = {r[len("u_host_if$"):] for r in rtl.regs if r.startswith("u_host_if$")}
    for r in sorted(regs - set(H2_GROUP)):
        P.append(f"H2 u_host_if${r}: cannot assign (not in F, P or O)")
    for r in sorted(set(H2_GROUP) - regs):
        P.append(f"H2 u_host_if${r}: in the table, absent from the RTL")
    if hif != H2_GROUP:
        d = sorted((k, hif.get(k), H2_GROUP.get(k)) for k in set(hif) | set(H2_GROUP) if hif.get(k) != H2_GROUP.get(k))
        P.append(f"H2 hif_classify TABLE differs from the spec groups (name, hif_classify, spec): {d}")
    for f in a.n.flops:
        rs = a.regs(f)
        h = [r for r in rs if r.startswith("u_host_if$")]
        if not h:
            continue
        g = {H2_GROUP.get(r[len("u_host_if$"):], "?") for r in h}
        if len(h) != len(rs) or len(g) != 1 or "?" in g:
            P.append(f"H2 {f} ambiguous: registers {sorted(rs)} groups {sorted(g)}")
    for name in sorted(H2_GROUP):
        r = "u_host_if$" + name
        if r not in rtl.regs:
            continue
        _, w, lo = rtl.decl[r]
        miss = [i for i in range(lo, lo + w) if not a.has_flop(r, i)]
        if miss:
            P.append(f"H2 {r}{miss} has no flop (the netlist's groups would differ from the RTL classification)")
    for g in "FPO":
        names = [n for n in H2_GROUP if H2_GROUP[n] == g]
        nf = len(a.flops_of(lambda r, names=names: r.startswith("u_host_if$") and r[10:] in names))
        R.append(f"H2 GROUP {g} {len(names)} registers {nf} flops")
    return P, R


def rst_sync_flop(n):
    """the second stage of the reset synchroniser, located as check_reset_tree R2 (contract section 2)"""
    rst = n.ports.get("rst_n", {}).get("bits", [])
    if len(rst) != 1:
        return None
    lib = n.lib

    def clear_root(f):
        lc = lib.cells[n.cells[f]["type"]]
        return n.root(n.conn(f, lc.clear[0])) if lc.clear else None
    by_rst = [f for f in n.flops if clear_root(f) == ("port", "rst_n", 0)]
    first = [f for f in by_rst if n.root(n.conn(f, "D")) == ("const", "1")]
    for f in first:
        q = n.q_pin(f)
        second = [g for g in by_rst if g != f and n.root(n.conn(g, "D")) == ("cell", f, q)]
        if len(first) == 1 and len(second) == 1:
            return second[0]
    return None


def check_t3(a, rtl, rs):
    P, R = [], []
    n = a.n
    pref = n.inst + "."
    bmac = [n.inst + "." + m for m in BOUNDARY_MACROS]

    def is_bnd(f):
        return any(block_of(r) == "u_boundary" for r in a.regs(f))

    bflops = [f for f in n.flops if is_bnd(f)]
    bset = set(bflops)
    sinks = set()
    for f in bflops:
        for p, d in n.dirs[f].items():
            if d == "input":
                sinks.add((f, p))
    for m in bmac:
        if m not in n.cells:
            P.append(f"T3 boundary macro {m} absent")
            continue
        for p, d in n.dirs[m].items():
            if d == "input":
                sinks.add((m, p))
    allowed_regs = set(OP_FREE) | {M_REG, RST_SYNC_REG}

    def src_ok(s, pin):
        if s[0] == "flop":
            rs_ = a.regs(s[1])
            if s[1] in bset or s[1] == rs:
                return True
            return bool(rs_) and rs_ <= allowed_regs
        if s[0] == "macro":
            return s[1] in bmac
        if s[0] == "const":
            return s[1] in ("0", "1")
        if s[0] == "port":
            return s[1] == "clk" and pin in ("CLK", "A_CLK")
        return False

    # forward from every source that is not allowed somewhere; checked per sink pin
    srcs = set()
    for f in n.flops:
        srcs.add(("flop", f))
    for m in n.macros:
        for p, d in n.dirs[m].items():
            if d == "output":
                srcs.add(("macro", m, p))
    for pname, p in n.ports.items():
        if p["direction"] == "input":
            for k in range(len(p["bits"])):
                srcs.add(("port", pname, k))
    hits = collections.defaultdict(list)
    ungated = collections.defaultdict(list)

    def gated_walk(f, partners):
        """boundary sinks reached from flop f's outputs by a path with no cell where another input pin's root through
        buffers and inverters is an output of a partner flop (amendment A5)"""
        pq = {("cell", g, p) for g in partners for p, d in n.dirs[g].items() if d == "output"}
        out, seen, stack = set(), set(), list(n.out_bits(f))
        while stack:
            b = stack.pop()
            if b in seen or isinstance(b, str):
                continue
            seen.add(b)
            for cn, pin in n.sinks.get(b, []):
                if n.kind[cn] != "comb":
                    if (cn, pin) in sinks:
                        out.add(f"{cn}.{pin}")
                    continue
                if any(n.root_bi(x) in pq for p, d in n.dirs[cn].items() if d == "input" and p != pin
                       for x in n.cells[cn]["connections"].get(p, [])):
                    continue
                stack.extend(n.comb_out_bits(cn))
        return out
    for s in sorted(srcs):
        if s[0] != "flop" or s[1] in bset or s[1] == rs:
            continue
        regs = a.regs(s[1])
        g = regs & set(OP_GATED)
        if len(g) == 1 and regs <= allowed_regs | g:
            spec = OP_GATED[next(iter(g))]
            partners = [x for x in n.flops if any(r == pr and (pi is None or i == pi) for r, i in a.sets.get(x, ())
                                                  for pr, pi in spec)]
            for where in sorted(gated_walk(s[1], partners)):
                ungated[s].append(where)
            srcs = srcs - {s}
    for s in sorted(srcs):
        if s[0] == "flop" and (s[1] in bset or s[1] == rs or (a.regs(s[1]) and a.regs(s[1]) <= allowed_regs)):
            continue
        if s[0] == "macro" and s[1] in bmac:
            continue
        if s[0] == "flop":
            bits = n.out_bits(s[1])
        elif s[0] == "macro":
            bits = n.cells[s[1]]["connections"][s[2]]
        else:
            bits = [n.ports[s[1]]["bits"][s[2]]]
        for sk in n.fanout(bits):
            if sk[0] == "pin" and (sk[1], sk[2]) in sinks and not src_ok(s, sk[2]):
                hits[s].append(f"{sk[1]}.{sk[2]}")
    # undriven, unknown cells and x/z constants in the boundary sinks' fan-in (only 0 and 1 are allowed constants;
    # each sink once: amendment A5)
    und = set()
    for (cn, p) in sorted(sinks):
        for s in n.fanin(n.cells[cn]["connections"].get(p, [])):
            if s[0] in ("undriven", "unknown") or (s[0] == "const" and s[1] not in ("0", "1")):
                und.add((s, f"{cn}.{p}"))
    for s, where in sorted(und, key=str):
        hits[s].append(where)

    def name(s):
        if s[0] == "flop":
            return f"flop {s[1]} {sorted(a.regs(s[1]))[:3] or '(unattributed)'}"
        return " ".join(map(str, s))
    for s, where in sorted(hits.items(), key=lambda kv: str(kv[0])):
        P.append(f"T3 {name(s)} reaches boundary sinks {len(where)}: {', '.join(sorted(where)[:4])}")
    for s, where in sorted(ungated.items(), key=lambda kv: str(kv[0])):
        want = " or ".join(f"{r[len('u_host_if$'):]}{'' if i is None else f'[{i}]'}" for r, i in
                           OP_GATED[next(iter(a.regs(s[1]) & set(OP_GATED)))])
        P.append(f"T3 {name(s)} reaches boundary sinks {len(where)} not through a gate with {want} (its OP-bus gate, "
                 f"hw/README.md 23.4; amendment A5): {', '.join(sorted(where)[:4])}")
    # non-vacuity (b)
    def reaches(bits):
        return any(sk[0] == "pin" and (sk[1], sk[2]) in sinks for sk in n.fanout(bits))
    m_flops = a.flops_of(lambda r: r == M_REG)
    m_bits = {i for f in m_flops for r, i in a.sets[f] if r == M_REG and reaches(n.out_bits(f))}
    want = set(range(rtl.decl[M_REG][2], rtl.decl[M_REG][2] + rtl.decl[M_REG][1])) if M_REG in rtl.decl else set()
    if not want or m_bits != want:
        P.append(f"T3 non-vacuity: chip_sync2 bits reaching boundary sinks {sorted(m_bits)}, want {sorted(want)}")
    for r in OP_REGS:
        fl = a.flops_of(lambda x, r=r: x == r)
        if not any(reaches(n.out_bits(f)) for f in fl):
            P.append(f"T3 non-vacuity: no flop of {r} reaches a boundary sink")
    if rs is None or not reaches(n.out_bits(rs)):
        P.append("T3 non-vacuity: rst_sync not found or reaches no boundary sink")
    clk = n.ports.get("clk", {}).get("bits", [])
    if not clk or not reaches(clk):
        P.append("T3 non-vacuity: clk reaches no boundary sink")
    R.append(f"T3 boundary flops {len(bflops)}, boundary macros {sum(1 for m in bmac if m in n.cells)}, sinks {len(sinks)}; "
             f"chip_sync2 bits in {len(m_bits)}")
    return P, R


def check_rc(a, rtl):
    P, R = [], []
    n = a.n
    st1 = {f for f in n.flops if a.regs(f) and a.regs(f) <= set(STAGE1)}
    amb = [f for f in n.flops if a.regs(f) & set(STAGE1) and not a.regs(f) <= set(STAGE1)]
    for f in amb:
        P.append(f"RC {f} ambiguous: {sorted(a.regs(f))}")
    reached = collections.defaultdict(list)
    for pname in ("ui_in", "uio_in"):
        bits = n.ports.get(pname, {}).get("bits", [])
        if len(bits) != 8:
            P.append(f"RC port {pname} absent or not 8 bits")
        for k, b in enumerate(bits):
            st = []
            for sk in sorted(n.fanout([b])):
                if sk[0] == "pin" and sk[1] in st1 and sk[2] == "D":
                    st.append(sk[1])
                    reached[sk[1]].append(f"{pname}[{k}]")
                else:
                    P.append(f"RC {pname}[{k}] reaches {' '.join(map(str, sk[1:]))}")
            if len(st) != 1:
                P.append(f"RC {pname}[{k}] reaches {len(st)} stage-1 flops (want exactly 1): {st}")
    for f in sorted(st1):
        if len(reached.get(f, [])) != 1:
            P.append(f"RC stage-1 flop {f} {sorted(a.regs(f))}: D reached by {reached.get(f, [])} (want exactly one input bit)")
    want = sum(rtl.decl[r][1] for r in STAGE1 if r in rtl.decl)
    if len(st1) != 16 or want != 16:
        P.append(f"RC stage-1 flops {len(st1)}, RTL stage-1 bits {want} (want 16 and 16)")
    R.append(f"RC stage-1 flops {len(st1)}, input bits mapped {sum(len(v) for v in reached.values())}")
    return P, R


def check_t6p(a, rtl, rs):
    P, R = [], []
    n = a.n
    for r in T6P_NAMED:
        if r not in rtl.regs:
            P.append(f"T6P {r}: absent from the RTL")
    for r in T6P_COMPLETE:
        if r in rtl.regs:
            _, w, lo = rtl.decl[r]
            miss = [i for i in range(lo, lo + w) if not a.has_flop(r, i)]
            if miss:
                P.append(f"T6P {r}{miss} has no flop")

    def in_s(r):
        return r in T6P_NAMED or r.startswith("u_recorder$") or r.startswith("u_trace$")
    S = a.flops_of(in_s)
    if rs is None:
        P.append("T6P rst_sync (the reset synchroniser's second stage) not found")
        rsq = None
    else:
        rsq = ("cell", rs, n.q_pin(rs))
    dsinks = set()
    if rs is not None:
        dsinks = {(sk[1], sk[2]) for sk in n.fanout(n.out_bits(rs)) if sk[0] == "pin"}
    for f in S:
        lc = n.lib.cells[n.cells[f]["type"]]
        if lc.clear is None or not lc.clear[1]:
            P.append(f"T6P {f} {sorted(a.regs(f))[:2]}: {lc.name} has no active-low clear")
            continue
        r = n.root(n.conn(f, lc.clear[0]))
        if rsq is None or r != rsq:
            P.append(f"T6P {f} {sorted(a.regs(f))[:2]}: clear driven by {r}, not rst_sync")
        if lc.preset is not None:
            pr = n.root(n.conn(f, lc.preset[0]))
            if pr != ("const", "1" if lc.preset[1] else "0"):
                P.append(f"T6P {f}: preset {lc.preset[0]} driven by {pr}")
        if rs is not None and (f, "D") not in dsinks:
            P.append(f"T6P {f} {sorted(a.regs(f))[:2]}: rst_sync is not in its D cone (no R+C synchronous clear)")
    for r in T6P_NAMED:
        if r in rtl.regs and not a.flops_of(lambda x, r=r: x == r):
            P.append(f"T6P non-vacuity: no flop of {r}")
    R.append(f"T6P set: {len(S)} flops")
    return P, R


def check_pin034(a, rtl):
    P, R = [], []
    n = a.n
    stage = set(a.flops_of(lambda r: r in STAGES))
    droots = {n.root(n.conn(f, "D")) for f in stage}
    copies = {f for f in n.flops if f not in stage and n.root(n.conn(f, "D")) in droots}
    for r in STAGES:
        if r not in rtl.regs or rtl.decl[r][1] != 8:
            P.append(f"PIN034 {r}: absent from the RTL or not 8 bits")
            continue
        _, w, lo = rtl.decl[r]
        miss = [i for i in range(lo, lo + w) if not a.has_flop(r, i)]
        if miss:
            P.append(f"PIN034 {r}{miss} has no flop")
    cone = set()
    for pname in PADS:
        bits = n.ports.get(pname, {}).get("bits", [])
        if len(bits) != 8:
            P.append(f"PIN034 port {pname} absent or not 8 bits")
        for k, b in enumerate(bits):
            srcs = n.fanin([b])
            cone |= srcs
            for s in sorted(srcs, key=str):
                if s[0] == "flop" and (s[1] in stage or s[1] in copies):
                    P.append(f"PIN034 {pname}[{k}] reached by {'stage' if s[1] in stage else 'stage copy'} {s[1]} {sorted(a.regs(s[1]))}")
                elif s[0] in ("undriven", "unknown") or (s[0] == "const" and s[1] not in ("0", "1")):
                    P.append(f"PIN034 {pname}[{k}] fan-in has {s} (fail closed)")
    cone_regs = {r for s in cone if s[0] == "flop" for r in a.regs(s[1])}
    for name, prefix in PAD_MUST:
        if not any((r.startswith(name) if prefix else r == name) for r in cone_regs):
            P.append(f"PIN034 non-vacuity: no flop of {name}{'*' if prefix else ''} in the pad cone")
    R.append(f"PIN034 stage flops {len(stage)}, structural copies {len(copies)}, pad-cone sources {len(cone)}")
    return P, R


def run(netlist, lib, rtl_text, hif, engine, top="tt_um_hgdfub_protoemu", inst="core", blackboxes=(), fsm=(),
        fsm_bits=None):
    """-> (problems by check, report lines); fsm_bits: register -> (state bits, kept bits) from the synthesis log
    (fsm_counts_from_log), or None for a register the log extracts without a state-bit count"""
    rtl = Rtl(rtl_text)
    for r in fsm:
        if r not in rtl.regs:
            raise InputError(f"FSM register {r} is not a register of the RTL")
    n = Netlist(netlist, lib, top, set(blackboxes), inst)
    probs = {c: [] for c in CHECKS}
    report = []
    probs["ATTR"] += n.problems
    for m in n.macros:
        short = m[len(inst) + 1:] if m.startswith(inst + ".") else None
        if short not in BOUNDARY_MACROS + OTHER_MACROS:
            probs["ATTR"].append(f"ATTR macro instance {m}: not one of {BOUNDARY_MACROS + OTHER_MACROS}")
    a = Attribution(n, rtl, fsm, fsm_bits)
    probs["ATTR"] += a.problems
    report += a.report
    rs = rst_sync_flop(n)
    for c, fn in (("B1", lambda: check_b1(a, rtl, engine)), ("H2", lambda: check_h2(a, rtl, hif)),
                  ("T3", lambda: check_t3(a, rtl, rs)), ("RC", lambda: check_rc(a, rtl)),
                  ("T6P", lambda: check_t6p(a, rtl, rs)), ("PIN034", lambda: check_pin034(a, rtl))):
        p, r = fn()
        probs[c] += p
        report += r
    return probs, report


def big_stack(fn):
    out = {}

    def target():
        try:
            out["v"] = fn()
        except BaseException as e:   # re-raised in the caller's thread
            out["e"] = e
    threading.stack_size(512 * 1024 * 1024)
    sys.setrecursionlimit(1000000)
    t = threading.Thread(target=target)
    t.start()
    t.join()
    if "e" in out:
        raise out["e"]
    return out["v"]


def verdict(name, probs, report, out=print):
    for line in report:
        out(f"  {line}")
    total = []
    for c in CHECKS:
        ps = probs[c]
        attr_note = " (ATTR failed: this check saw only the attributed flops)" if c != "ATTR" and probs["ATTR"] and not ps else ""
        out(f"NLS {c} {'FAIL' if ps or attr_note else 'PASS'} {len(ps)} problem(s){attr_note}")
        total += ps
    if total or probs["ATTR"]:
        out(f"NETLIST STRUCT FAIL {name}: {len(total)} problem(s)")
        for p in total:
            out(f"  - {p}")
        return 1
    out(f"NETLIST STRUCT OK {name}")
    return 0


def fsm_from_log(path, inst):
    try:
        text = (gzip.open(path, "rt", errors="replace") if path.endswith(".gz") else open(path, errors="replace")).read()
    except OSError as e:
        raise InputError(f"cannot read {path}: {e}")
    regs = set()
    for m in re.finditer(r"Extracting FSM `\\(\S+)'", text):
        nm = m.group(1)
        if nm.startswith(inst + "."):
            regs.add(nm[len(inst) + 1:])
        else:
            raise InputError(f"{path}: FSM {nm} is not under the instance {inst}")
    return regs


def fsm_counts_from_log(path, inst):
    """amendment A5: per register the synthesis log extracts as an FSM, (N, K): N = "Number of state bits" of its
    FSM_INFO block (the encoded width after fsm_recode; None if absent), K = the bits of its next-state signal
    $0\\<inst>.R[..] that FSM_EXTRACT lists as a ctrl output and FSM_OPT does not remove as unused (yosys then keeps
    the original register beside the re-encoded one). The last block of a register counts."""
    try:
        text = (gzip.open(path, "rt", errors="replace") if path.endswith(".gz") else open(path, errors="replace")).read()
    except OSError as e:
        raise InputError(f"cannot read {path}: {e}")
    regs = fsm_from_log(path, inst)
    states, kept, removed = {}, {}, {}
    cur_x = cur_i = None
    sig2 = re.compile(r"\$0\\(\S+?)\[(\d+):(\d+)\]\$\d+(?: \[(\d+)(?::(\d+))?\])?")

    def bits(m):
        hi, lo = int(m.group(2)), int(m.group(3))
        if m.group(4) is None:
            return set(range(hi - lo + 1))
        a_, b_ = int(m.group(4)), int(m.group(5) if m.group(5) is not None else m.group(4))
        return set(range(min(a_, b_), max(a_, b_) + 1))
    for line in text.splitlines():
        m = re.match(r"Extracting FSM `\\(\S+)'", line)
        if m:
            cur_x = m.group(1)[len(inst) + 1:]
            kept[cur_x], removed[cur_x] = set(), set()
            continue
        m = re.search(r"Information on FSM \S+ \(\\(\S+)\):", line)
        if m:
            cur_i = m.group(1)[len(inst) + 1:]
            states[cur_i] = None
            continue
        m = re.match(r"\s*Number of state bits:\s*(\d+)", line)
        if m and cur_i is not None:
            states[cur_i] = int(m.group(1))
            continue
        if line.lstrip().startswith("ctrl outputs:") and cur_x is not None:
            for mm in sig2.finditer(line):
                if mm.group(1) in (cur_x, inst + "." + cur_x):
                    kept[cur_x] |= bits(mm)
            continue
        m = re.search(r"Removing unused output signal (.*)\.\s*$", line)
        if m:
            for mm in sig2.finditer(m.group(1)):
                r = mm.group(1)[len(inst) + 1:] if mm.group(1).startswith(inst + ".") else mm.group(1)
                if r in removed:
                    removed[r] |= bits(mm)
    return {r: (states.get(r), len(kept.get(r, set()) - removed.get(r, set()))) if states.get(r) is not None else None
            for r in regs}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("netlist", nargs="?")
    ap.add_argument("--liberty")
    ap.add_argument("--rtl")
    ap.add_argument("--hif-classify")
    ap.add_argument("--engine-ml")
    ap.add_argument("--top", default="tt_um_hgdfub_protoemu")
    ap.add_argument("--inst", default="core")
    ap.add_argument("--blackbox", action="append", default=[])
    ap.add_argument("--fsm", action="append", default=[])
    ap.add_argument("--synth-log")
    ap.add_argument("--selftest", action="store_true")
    try:
        a = ap.parse_args(argv)
    except SystemExit:
        print("check_netlist_struct: usage error")
        return 2
    if a.selftest:
        import netlist_struct_selftest as ST   # noqa: E402  (next to this file)
        return ST.selftest()
    if not (a.netlist and a.liberty and a.rtl and a.hif_classify and a.engine_ml):
        print("check_netlist_struct: usage error: NETLIST, --liberty, --rtl, --hif-classify and --engine-ml are required")
        return 2
    try:
        netlist = json.load(open(a.netlist))
        lib = CRT.load_liberty(open(a.liberty).read())
        if not lib.cells:
            raise InputError(f"no cells in liberty {a.liberty}")
        rtl_text = open(a.rtl).read()
        hif = read_hif_table(a.hif_classify)
        engine = read_engine_classes(a.engine_ml)
        fsm_bits = fsm_counts_from_log(a.synth_log, a.inst) if a.synth_log else {}
        fsm = set(a.fsm) | set(fsm_bits)
        print(f"  inputs: netlist {a.netlist}; rtl {a.rtl}; FSM registers {sorted(fsm) or 'none'}"
              + (f"; synthesis log {a.synth_log} (state bits, kept bits): "
                 + ", ".join(f"{r.split('$')[-1]}={v}" for r, v in sorted(fsm_bits.items())) if a.synth_log else ""))
        probs, report = big_stack(lambda: run(netlist, lib, rtl_text, hif, engine, a.top, a.inst, a.blackbox, fsm,
                                              fsm_bits))
    except (OSError, ValueError, InputError) as e:
        print(f"check_netlist_struct: cannot read input: {e}")
        return 2
    return verdict(a.netlist, probs, report)


if __name__ == "__main__":
    sys.exit(main())
