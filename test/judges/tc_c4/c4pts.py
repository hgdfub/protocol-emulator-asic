#!/usr/bin/env python3
"""W11-JUDGE-C4 fix 2 (2026-12-23): the points of the two specification models at which a chip can err, and the
wrong chips generated from them (the second part of docs/plans/w11/judge-c4/COVERAGE.md is printed from here).

A point is a place of the specification model (jtag_spec.Tap, swd_spec.DpWire): the state, how it was entered, the
input values of one clock cycle and what the registers hold. A generated chip is the model with ONE action replaced
at ONE point by a wrong behaviour of a fixed dictionary (BEHAVIOURS: stuck at 0, stuck at 1, takes the input, keeps
the stale value, one clock early, one clock late, a count plus one, a count minus one, and the other values the
model has at the point). No chip is written by hand: jtag_chips() and swd_chips() build them from the reachable
points (PTap, PWire below are the model with a place for each replacement; never a model of the firmware).
Every chip is taken at the two clock rates apart (wrong only at 1 MHz and slower, wrong only at the limit rate).
For every chip Check.classify() gives
  red         at both rates a mandatory row (the first in list order) on which the judge (every column but sig) is
              FAIL with rc and hyg PASS, and the columns
  rate        red at one rate only: the point is not walked at the other (point x rate not established)
  equivalent  no input tells it from the right chip: prove_equiv (a search over every reachable state of the product
              of the right chip and the wrong chip, sequences of any length) or same_result (the wrong operation
              gives the right result for every register content the point allows, all of them tried)
  limit       no row of the mandatory scope may show it: the rule of PROFILE that excludes it is printed, or (JTAG)
              prove_equiv with scope finds no input sequence inside the mandatory scope that tells it from the right
              chip
  position    (run()) JTAG: a chip wrong at one position of a scan on an edge off the straight scan (off_scan)
              that no row shows, while the same wrong behaviour at the same edge is red at both rates at other
              positions: point x position not established (the reduction is in REDUCTIONS, the chips are counted).
              SWD (repair 3 of 2026-12-23): a generated chip that is red on the rows at both rates, at a point
              where the third blind round ran real chips that pass every mandatory row (MEASURED): the idle count
              there is not a point of the table, point x idle count not established
  UNCOVERED   none of these: a hole in the lists (the offline test fails)
JTAG point = (how the state was entered, state, TMS, TDI, instruction class I / B) and, inside a scan, the content
  (bits shifted since Capture for the instruction and identification registers, the stored bit for bypass).
SWD point = one of the pairs the full product is reduced to (REDUCTIONS): (what the target finished last, idle
  gap) x (first cycle high, 50-cycle line reset, request kind, framing fault); request x flags; stored bits x
  written bits; ...
Standard library only. usage: c4pts.py --check REPO | --summary REPO | --md REPO"""
import copy
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(1, os.path.join(HERE, ".."))
import c4cov as cov  # noqa: E402
import jtag_judge as jj  # noqa: E402
import jtag_spec as js  # noqa: E402
import jtag_synth as jsy  # noqa: E402
import swd_judge as sj  # noqa: E402
import swd_spec as ss  # noqa: E402
import swd_synth as ssy  # noqa: E402

OLD_J, OLD_S = 25, 45            # the mandatory rows of fix 1 (the first lines of the two lists)
FAST = 500                       # ns: the limit rate (PROFILE §1)
PWR = "POWER-UP"
TLR, RTI = js.TLR, js.RTI
ST = list(js.NEXT)
CONTENT = ("SHIFT", "EXIT1", "PAUSE", "EXIT2")       # the states in which a scan's register is live
LEN = {"IR": js.IR_LEN, "BYP": 1, "IDC": 32}
CAPV = {"IR": js.IR_CAPTURE, "BYP": 0, "IDC": js.IDCODE}
RATES = ("slow", "fast")
RATE_TXT = {"slow": "1 MHz", "fast": "2 MHz"}

BEHAVIOURS = ("stuck at 0", "stuck at 1", "takes the input", "keeps the stale value", "one clock early",
              "one clock late", "count plus one", "count minus one", "other state", "other value",
              "record extra or missing")

REDUCTIONS = (
    "JTAG, history: a point holds how the state was entered one rise back, not the whole walk. The model itself "
    "holds no more: its next state, register operation and TDO enable are functions of the state alone "
    "(jtag_spec.NEXT, Tap.rise); the one thing a longer history decides, the reset at the end of a run of TMS = 1, "
    "is a family of its own (tlr, by the state the run began in).",
    "JTAG, register content: for the instruction and identification registers the content of a point is the count "
    "of bits shifted since Capture (0-4, 0-32); the TDI bits shifted in before are not part of the point. For a "
    "chip that is red only with certain earlier bits the rows carry them (the script confirms each chip on its "
    "row); bypass has its one bit in the point.",
    "JTAG, position in a scan: a wrong next state is generated with all 15 states at every point without the "
    "position, and with the position (bits shifted so far) only as the inverted TMS decision in the Shift states; "
    "register operations are generated at every position.",
    "JTAG, position x edge off the straight scan: on the straight scan (Capture, Shift, Shift, ...) every position "
    "of every edge has its chips and each must be red. In Exit1, Pause and Exit2 and on the way back from Exit2 "
    "into Shift the product edge x TMS x TDI x position (up to 32) is not walked in full: there a chip wrong at one "
    "position that no row shows is counted as 'position not established' when the same wrong behaviour at the "
    "same edge is red at both rates at other positions (checked chip by chip, never assumed; the totals say how "
    "many positions are shown). The specification model has no position counter: the position stands for the "
    "register content there.",
    "JTAG, instruction codes: the decode of each of the 16 codes (any entry, any instruction before) and of each "
    "entry (Exit1-IR, Exit2-IR) x instruction before x class of the new code are two families, not their product "
    "(Tap.rise writes the instruction from the four bits alone). The edge out of Update-IR (TMS = 0 to "
    "Run-Test/Idle, TMS = 1 to Select-DR-Scan) x code is not a point either: a chip that is slow in Update-IR for "
    "one code is in no line of the table (the third blind round's L1).",
    "SWD: the full product state x event x stored bits x flag is cut into pairs: (origin, idle gap) x (first cycle "
    "high seen, line reset of 50 taken, request of each kind answered, each one framing fault refused); request "
    "kind x flag (answer, its timing); request kind x set of framing faults (refused, and the line reset after "
    "it taken); stored bits x flag (value read); value written (stored, ignored); event x stored bit, event x "
    "flag (kept). The model holds nothing else: after a finished transfer, a line reset or an error DpWire is in "
    "one of two states (waiting, protocol error) and Dp holds the two stored bits and the flag.",
    "SWD, origin: 13 origins (power-up; line reset; read of DPIDR, of CTRL/STAT; accepted write to ABORT, CTRL/STAT, "
    "SELECT; discarded write to each; FAULT of a CTRL/STAT and of a SELECT write; protocol error) x 2 gaps (the "
    "shortest the row grammar has, more) for the first cycle high and for the 50-cycle line reset; 'more' is one "
    "count, the default 8 idle cycles (chips named '..., idle]'): longer gaps are not points (the third blind "
    "round's L3: a chip that misses the line reset after 13 idle cycles and takes it after 8). The request "
    "kinds and the single framing faults are paired with 5 classes of origin (line reset, read, accepted write, "
    "discarded write, FAULT), not with the 13: at a Start bit DpWire holds nothing of what came before (shown by "
    "the offline test t_points_space: one wire state at every Start bit of every mandatory row). The three "
    "framing faults after a protocol error and the kinds of request before it are the stuck family (kind x fault "
    "set), not origins of their own.",
    "SWD, record bits: each data bit of a write record inverted when written as 0 and as 1 (64 chips), not per "
    "register; the header per register.",
    "Rate: every generated chip is taken as wrong only below the limit rate and as wrong only at it; a row at "
    "1.25 MHz or slower counts as 1 MHz.",
)

FAULT_MODEL = (
    "The lists are built for this fault model: ONE wrong behaviour of the dictionary (stuck at 0, stuck at 1, takes "
    "the input, keeps the stale value, one clock early, one clock late, a count plus one, a count minus one, another "
    "state or value of the model) at ONE point of the specification model, at one of the two clock rates. Outside "
    "it: two or more wrong behaviours together (they can mask each other); state the model does not have (extra "
    "counters, wider registers, a memory of more than one step back other than the families named in COVERAGE.md); "
    "counts beyond the longest row (a wrong behaviour that needs more cycles, records or transfers than a row "
    "holds); behaviour the specification leaves unpredictable or undefined (the limits of COVERAGE.md). Inside it "
    "and not established, each chip counted in COVERAGE.md: a point at the clock rate at which no mandatory row "
    "walks it (point x rate), and single positions of a JTAG scan on the edges off the straight scan (point x "
    "position). A generated chip is called equivalent only when a search over the product of the right chip and "
    "the wrong chip finds no input sequence of any length that tells them apart. Measured by the third blind "
    "round on wrong programs of the tester's own (2026-12-23; COVERAGE.md, the third blind round): of the "
    "variants that are not equivalent to the right chip the lists show 307 of 319 (JTAG) and 298 of 321 (SWD); "
    "the 14 that pass every row without being a limit are wrong at one rate only, each together with one more "
    "condition that is not a point of the table (the edge out of Update-IR for one instruction code; the idle "
    "count after an ABORT write; the idle count before a line reset in the protocol-error state)."
)

# The third blind round's corrections of labels (docs/plans/w11/blind-c4r3/STATUS.txt): generated chips that are
# red on the rows, at points where real chips of the tester's own pass every mandatory row.
MEASURED = {
    ("swd", ("lrmin", "err", "idle")):
        "point x idle count not established: the generated chip is red on the rows (8 idle cycles before the line "
        "reset), but real chips at this point pass every mandatory row (the third blind round's L3: at 2 MHz a "
        "50-cycle line reset in the protocol-error state is taken after 8 idle cycles and missed after 13); the "
        "idle count before a line reset is not a point of the table",
}


def head(s):
    return s.split("-")[0]


def right_op(s):
    h = head(s)
    return "cap" if h == "CAPTURE" else "shift" if h == "SHIFT" else "hold"


ALT_OPS = {"cap": ("hold", "holdown", "capshift", "zero", "ones"), "shift": ("hold", "cap", "zero", "ones"),
           "hold": ("shift", "cap", "zero", "ones")}


def apply_op(op, v, n, tdi, capv):
    """one register operation on the value v of an n-bit register (hold and holdown: see PTap)"""
    if op == "shift":
        return (v >> 1) | ((tdi & 1) << (n - 1))
    if op == "cap":
        return capv
    if op == "capshift":
        return (capv >> 1) | ((tdi & 1) << (n - 1))
    if op == "zero":
        return 0
    if op == "ones":
        return (1 << n) - 1
    return v & ((1 << n) - 1)


# ====================================================================================================== JTAG
class PTap(js.Tap):
    """jtag_spec.Tap, the three registers kept apart (the right chip is the same either way), with one generated
    fault. mut (P = (entered from, state, TMS, TDI, instruction class); CON = the content inside a scan or None):
    ("next", P, CON, X)     at P the controller goes to state X
    ("reg", P, CON, OP)     at P the register does OP instead of what the state asks: hold (nothing; at a Capture:
                            the one shared shift register keeps what it held), holdown (at a Capture: the register
                            keeps its own last content), capshift (Capture and one shift at once), shift (takes
                            TDI), cap (loads the capture value), zero, ones (all bits 0 / 1)
    ("ins", P, None, "flip")  after the rise at P the other register class is selected (IDCODE <-> bypass)
    ("rec", P, None, None)  at P an IR record is written where none is due, or none where one is due
    ("dec", X)              the code X at Update-IR selects the wrong class
    ("decE", E, R, C)       Update-IR entered from E while class R was current, the new code of class C: wrong class
    ("recval", X, M)        the IR record of code X has the bits M inverted
    ("tlr", S0)             Test-Logic-Reset entered at the end of a run of TMS = 1 that began in S0, a bypass
                            instruction current: IDCODE does not become current
    ("oe", A, None)         A = (entered from, state, class): TDO's enable is the opposite there (driving outside
                            Shift, released in Shift)
    ("val", A, CON)         in the Shift state A with content CON the driven bit is inverted
    ("pwr_state", X)        the state at power-up is X; ("pwr_ins",) a bypass instruction is current at power-up
    ("slow", M) / ("fast", M)   M, only below the limit rate / only at it (TCK period <= 500 ns)
    the second blind round's chips (docs/plans/w11/blind-c4r2/STATUS.txt), as the tester describes them:
    ("t_count5",)           IDCODE becomes current on the fifth rise with TMS = 1 in a row, not on the entry
    ("t_or", STATES, TMS, REG, MODE)  at a rise in one of STATES (TMS as given, None = any) register REG takes
                            TDI = 1 at its far end (MODE or), or becomes TDI (MODE set)
    ("t_cap1byp",)          Capture-DR left with TMS = 1 does not load the bypass bit, kept in a place of its own"""

    def __init__(self, fz=None):
        fz = fz or {}
        super().__init__(fz)
        m = fz.get("mut") or ("none",)
        row = fz.get("row")
        if m[0] in RATES:
            m = m[1] if row and (row["tck_ns"] <= FAST) == (m[0] == "fast") else ("none",)
        self.m, self.k, self.log = m, m[0], fz.get("log")
        self.prev, self.cnt, self.run, self.s0 = PWR, 0, 0, TLR
        self.reg, self.own = "BYP", {"IR": 0, "BYP": 0, "IDC": 0}
        if self.k == "pwr_state":
            self.state = m[1]
        elif self.k == "pwr_ins":
            self.ins = js.INS_BYPASS

    def clone(self, mut=None):
        c = copy.copy(self)
        c.own = dict(self.own)
        if mut is not None:
            c.m, c.k = mut, mut[0]
        return c

    def cls(self):
        return "I" if self.ins == js.INS_IDCODE else "B"

    def content(self):
        if head(self.state) not in CONTENT:
            return None
        return f"b{self.sh & 1}" if self.reg == "BYP" else self.cnt

    def rise(self, tms, tdi):
        m, k, S = self.m, self.k, self.state
        R, con = self.cls(), self.content()
        P = (self.prev, S, tms, tdi, R)
        if self.log is not None:
            self.log.append(("P", P))
            if con is not None:
                self.log.append(("Pc", P, con))
        hit = k in ("next", "reg", "ins", "rec") and m[1] == P and (m[2] is None or m[2] == con)
        ev = {"before": S, "shift": head(S) == "SHIFT", "tdo": (self.sh & 1) if head(S) == "SHIFT" else None,
              "update_ir": None}
        # ---- the register (by the state before the rise; T2, T3)
        op = right_op(S)
        if k == "reg" and hit:
            op = m[3]
        if k == "t_cap1byp" and S == "CAPTURE-DR" and tms and R == "B":
            op = "holdown"
        if head(S) == "CAPTURE":
            reg = "IR" if S.endswith("IR") else ("IDC" if R == "I" else "BYP")
            n = LEN[reg]
            self.sh = self.own[reg] if op == "holdown" else apply_op(op, self.sh, n, tdi, CAPV[reg])
            self.n, self.reg, self.cnt = n, reg, 0
        else:
            self.sh = apply_op(op, self.sh, self.n, tdi, CAPV[self.reg])
            if head(S) == "SHIFT":
                self.cnt += 1
        if k == "t_or" and S in m[1] and (m[2] is None or m[2] == tms) and self.reg == m[3]:
            if m[4] == "set":
                self.sh = tdi & 1
            elif tdi:
                self.sh |= 1 << (self.n - 1)
        self.own[self.reg] = self.sh
        # ---- the controller (T1)
        nxt = js.NEXT[S][1 if tms else 0]
        if k == "next" and hit:
            nxt = m[3]
        if tms:
            if not self.run:
                self.s0 = S
            self.run += 1
        else:
            self.run = 0
        self.prev, self.state = S, nxt
        # ---- the instruction and the IR record (T6, §2.5)
        rec = None
        if nxt == "UPDATE-IR":
            x = self.sh & 15
            xc = "I" if x == js.INS_IDCODE else "B"
            rec = x
            if self.log is not None:
                self.log += [("D", x), ("DE", S, R, xc)]
            self.ins = x
            if (k == "dec" and m[1] == x) or (k == "decE" and m[1:] == (S, R, xc)):
                self.ins = js.INS_BYPASS if x == js.INS_IDCODE else js.INS_IDCODE
            if k == "recval" and m[1] == x:
                rec ^= m[2]
        elif nxt == TLR:
            keep = False
            if S == "SELECT-IR-SCAN" and R == "B":
                if self.log is not None:
                    self.log.append(("T", self.s0))
                keep = k == "tlr" and m[1] == self.s0
            if not (keep or k == "t_count5"):
                self.ins = js.INS_IDCODE
        if k == "t_count5" and tms and self.run == 5:
            self.ins = js.INS_IDCODE
        if k == "ins" and hit:
            self.ins = js.INS_BYPASS if self.ins == js.INS_IDCODE else js.INS_IDCODE
        if k == "rec" and hit:
            rec = None if rec is not None else (self.sh & 15)
        ev["after"], ev["update_ir"] = nxt, rec
        if self.log is not None:
            a = (S, nxt, self.cls())
            self.log.append(("A", a))
            if head(nxt) == "SHIFT":
                self.log.append(("Ac", a, self.content()))
        return ev

    def drive(self):
        st = self.state
        v = (self.sh & 1) if head(st) == "SHIFT" else None
        if self.k in ("oe", "val") and self.m[1] == (self.prev, st, self.cls()):
            if self.k == "oe":
                v = (self.sh & 1) if v is None else None
            elif v is not None and self.m[2] == self.content():
                v ^= 1
        return v


OFF_SCAN = ("EXIT1", "PAUSE", "EXIT2")


def off_scan(m):
    """a chip wrong at one position (count of bits shifted) of a scan on an edge off the straight scan: in Exit1,
    Pause or Exit2, or on the way back from Exit2 into Shift"""
    return (m[0] in ("reg", "next") and isinstance(m[2], int)
            and (head(m[1][1]) in OFF_SCAN or head(m[1][0]) in OFF_SCAN))


IR_COL = ("CAPTURE-IR", "SHIFT-IR", "PAUSE-IR")      # the instruction-column states a run of TMS = 1 can begin in


def allowed(S, t, reg, con):
    """the mandatory scope of PROFILE §2.4 and §2.8: instruction scans of exactly 4 bits (Update-IR only with 4 bits
    shifted: a run of TMS = 1 from Shift-IR or Pause-IR to Test-Logic-Reset is in it when the scan has its 4 bits,
    row J21-rst-ir; one from Capture-IR is a 0-bit scan and is not, row J28-opt-rstcap), IDCODE scans of at most 32"""
    h = head(S)
    if reg == "BYP" or reg is None or h not in ("SHIFT", "EXIT1", "EXIT2"):
        return True
    top = 4 if reg == "IR" else 32
    if h == "SHIFT":
        return t == 1 or con < top - 1
    if t == 1:
        return reg != "IR" or con == 4
    return h == "EXIT1" or con < top


def tap_allowed(tap, t):
    """allowed() for the right chip tap (a PTap) and the next TMS"""
    return allowed(tap.state, t, tap.reg, tap.cnt)


def in_scope(row):
    """-> the cycles (from 1) of a JTAG row that leave the mandatory scope, and the count of IR records"""
    tap, bad, recs = PTap({}), [], 0
    for i, c in enumerate(row["cyc"]):
        if not tap_allowed(tap, c["tms"]):
            bad.append(i + 1)
        if tap.rise(c["tms"], c["tdi"])["update_ir"] is not None:
            recs += 1
    return bad, recs


def jtag_space():
    """the points of the model in the mandatory scope, by a search from power-up:
    -> (points {(P, CON)}, afters {((entered from, state, class), CON in Shift or None)})"""
    start = (PWR, TLR, "I", None, None)
    seen, todo, pts, aft = {start}, [start], set(), set()
    while todo:
        prev, S, R, reg, con = todo.pop()
        h = head(S)
        for t in (0, 1):
            if not allowed(S, t, reg, con):
                continue
            nxt = js.NEXT[S][t]
            nh = head(nxt)
            for d in (0, 1):
                pts.add(((prev, S, t, d, R), con))
                if h == "CAPTURE":
                    reg2 = "IR" if S.endswith("IR") else ("IDC" if R == "I" else "BYP")
                    con2 = "b0" if reg2 == "BYP" else 0
                elif h == "SHIFT":
                    reg2, con2 = reg, (f"b{d}" if reg == "BYP" else con + 1)
                else:
                    reg2, con2 = reg, con
                if nh not in CONTENT:
                    reg2 = con2 = None
                for R2 in (("I",) if nxt == TLR else ("I", "B") if nxt == "UPDATE-IR" else (R,)):
                    aft.add(((S, nxt, R2), con2 if nh == "SHIFT" else None))
                    node = (S, nxt, R2, reg2, con2)
                    if node not in seen:
                        seen.add(node)
                        todo.append(node)
    return pts, aft


RUN_START = (RTI, "CAPTURE-DR", "SHIFT-DR", "PAUSE-DR") + IR_COL      # the states entered with TMS = 0


def jtag_chips():
    pts, aft = jtag_space()
    out = []
    for P in sorted({p for p, _ in pts}):
        S, t = P[1], P[2]
        good = js.NEXT[S][t]
        out += [("next", P, None, X) for X in ST if X != good]
        out += [("ins", P, None, "flip"), ("rec", P, None, None)]
        if head(S) not in CONTENT:
            out += [("reg", P, None, op) for op in ALT_OPS[right_op(S)]]
    for P, con in sorted(pts, key=repr):
        S, t = P[1], P[2]
        if con is None:
            continue
        out += [("reg", P, con, op) for op in ALT_OPS[right_op(S)]]
        if head(S) == "SHIFT":
            out.append(("next", P, con, js.NEXT[S][1 - t]))
    out += [("dec", x) for x in range(16)]
    out += [("decE", E, R, C) for E in ("EXIT1-IR", "EXIT2-IR") for R in "IB" for C in "IB"]
    out += [("recval", x, M) for x in range(16) for M in (1, 2, 4, 8)]
    out += [("tlr", s0) for s0 in RUN_START]
    for a, con in sorted(aft, key=repr):
        out.append(("oe", a, None) if con is None else ("val", a, con))
    out += [("oe", a, None) for a in sorted({a for a, con in aft if con is not None})]
    out += [("pwr_state", X) for X in ST if X != TLR] + [("pwr_ins",)]
    return out


def jtag_key(m):
    k = m[0]
    if k in ("next", "reg", "ins", "rec"):
        return ("P", m[1]) if m[2] is None else ("Pc", m[1], m[2])
    return {"dec": lambda: ("D", m[1]), "decE": lambda: ("DE",) + m[1:], "recval": lambda: ("D", m[1]),
            "tlr": lambda: ("T", m[1]), "oe": lambda: ("A", m[1]),
            "val": lambda: ("Ac", m[1], m[2])}.get(k, lambda: ("PWR",))()


def jtag_behaviour(m):
    k = m[0]
    if k == "next":
        S, t, X = m[1][1], m[1][2], m[3]
        good = js.NEXT[S][t]
        if X == S:
            return "one clock late"
        if X == js.NEXT[S][1 - t]:
            return "takes the input"                 # the other value of TMS
        return "one clock early" if X in (js.NEXT[good][0], js.NEXT[good][1]) else "other state"
    if k == "reg":
        return {"hold": "keeps the stale value", "holdown": "keeps the stale value", "shift": "takes the input",
                "capshift": "one clock early", "zero": "stuck at 0", "ones": "stuck at 1", "cap": "other value"}[m[3]]
    if k == "oe":
        return "one clock late" if "SHIFT" in (head(m[1][0]), head(m[1][1])) else "one clock early"
    return {"ins": "other value", "dec": "other value", "decE": "other value", "recval": "other value",
            "tlr": "keeps the stale value", "rec": "record extra or missing", "pwr_state": "other state",
            "pwr_ins": "other value", "val": "other value"}[k]


def _bit(sel):
    return {"IR": 1, "BYP": 2, "IDC": 4}[sel]


def prove_equiv(m, scope=False):
    """-> the number of product states searched when the generated chip m (kinds next, reg, ins) gives the right
    chip's pins and records for EVERY input sequence of any length, else 0. With scope: for every input sequence
    that stays inside the mandatory scope (allowed(): the product state then also holds the count of bits the right
    chip has shifted since Capture, and a rise the scope excludes is not taken). A search over all reachable states of
    the product (right chip's state, wrong chip's state, how the wrong chip entered it, which register contents and
    whether the instruction may differ, the register in use) with every TMS, TDI and instruction class at every
    rise; register contents and scan lengths are not looked at (any content may be there; a chip wrong only with a
    certain content may or may not act at its point). It fails as soon as something that may differ is read (a
    register shifted out or recorded, the instruction used by Capture-DR) or the two differ in what they do
    (register operation, entry into Update-IR or Test-Logic-Reset, TDO enable): never 'equivalent' for a chip that
    can be told apart."""
    k = m[0]
    if k not in ("next", "reg", "ins"):
        return 0
    pp, pS, pt, pd, pR = m[1]
    alt, anycon = m[3], m[2] is not None
    start = (TLR, TLR, PWR, 0, "BYP", None)
    seen, todo = {start}, [start]
    while todo:
        Ss, Sm, pm, tn0, sel0, con0 = todo.pop()
        for t in (0, 1):
            if scope and not allowed(Ss, t, sel0 if head(Ss) in CONTENT else None, con0):
                continue
            for d in (0, 1):
                for R in "IB":
                    may = (pm, Sm, t, d) == (pp, pS, pt, pd)
                    if not may:
                        fires = (False,)
                    elif tn0 & 8:
                        fires = (False, True)
                    elif R != pR:
                        fires = (False,)
                    else:
                        fires = (False, True) if anycon else (True,)
                    for f in fires:
                        tn, sel = tn0, sel0
                        ns, nm = js.NEXT[Ss][t], js.NEXT[Sm][t]
                        if f and k == "next":
                            nm = alt
                        o_s, o_m = right_op(Ss), right_op(Sm)
                        if Ss != Sm:
                            if o_s != "hold" or o_m != "hold":
                                return 0
                        else:
                            if o_s == "cap":
                                if Ss.endswith("IR"):
                                    sel = "IR"
                                else:
                                    if tn & 8:
                                        return 0
                                    sel = "IDC" if R == "I" else "BYP"
                                tn &= ~_bit(sel)
                            if f and k == "reg":
                                tn |= _bit(sel)
                            elif o_s == "shift" and tn & _bit(sel):
                                return 0
                        a_s = "upd" if ns == "UPDATE-IR" else "tlr" if ns == TLR else None
                        a_m = "upd" if nm == "UPDATE-IR" else "tlr" if nm == TLR else None
                        if a_s != a_m:
                            return 0
                        if a_s == "upd":
                            if tn & _bit(sel):
                                return 0
                            tn &= ~8
                        elif a_s == "tlr":
                            tn &= ~8
                        if f and k == "ins":
                            tn |= 8
                        d_s, d_m = head(ns) == "SHIFT", head(nm) == "SHIFT"
                        if d_s != d_m or (d_s and tn & _bit(sel)):
                            return 0
                        con = None
                        if scope and head(ns) in CONTENT and sel != "BYP":
                            con = 0 if head(Ss) == "CAPTURE" else con0 + 1 if head(Ss) == "SHIFT" else con0
                        node = (ns, nm, Sm, tn, sel, con)
                        if node not in seen:
                            seen.add(node)
                            todo.append(node)
    return len(seen)


def _contents(S, R, con):
    """every value the register can hold at a point inside a scan -> (register, [values]); the identification
    register with the two extreme histories (the operations move single bits: equal for both = equal for all)"""
    if con in ("b0", "b1"):
        return "BYP", [int(con[1])]
    if S.endswith("-IR"):
        return "IR", [((js.IR_CAPTURE >> con) | (h << (4 - con))) & 15 for h in range(1 << con)]
    return "IDC", [((js.IDCODE >> con) | (h << (32 - con))) & 0xFFFFFFFF for h in (0, (1 << con) - 1)]


def same_result(m):
    """a reason when the wrong register operation of m gives the right result at its point for every content the
    point allows (all tried): the generated chip is the right chip"""
    if m[0] != "reg":
        return None
    (_, S, t, d, R), con, op = m[1], m[2], m[3]
    good = right_op(S)
    if head(S) == "CAPTURE":
        if op in ("hold", "holdown"):
            return None                              # what was there before can be anything
        reg = "IR" if S.endswith("IR") else ("IDC" if R == "I" else "BYP")
        vals = [0]
    elif con is None:
        return None
    else:
        reg, vals = _contents(S, R, con)
    n, cv = LEN[reg], CAPV[reg]
    if all(apply_op(op, v, n, d, cv) == apply_op(good, v, n, d, cv) for v in vals):
        return f"the wrong operation gives the right result for every content the point allows ({len(vals)} tried)"
    return None


def jtag_limit(m):
    k = m[0]
    if k == "reg" and m[2] is not None and m[2] not in ("b0", "b1") and m[1][1].endswith("-DR"):
        (_, S, t, d, R), con, op = m[1], m[2], m[3]
        r = 32 - con - (1 if head(S) == "SHIFT" else 0)     # the bits that can still come out within 32
        _, vals = _contents(S, R, con)
        if all((apply_op(op, v, 32, d, js.IDCODE) ^ apply_op(right_op(S), v, 32, d, js.IDCODE)) & ((1 << r) - 1) == 0
               for v in vals):
            return ("the bits that differ are shifted out after the 32nd: an IDCODE scan of the mandatory scope "
                    "ends there (PROFILE §2.4; the true shift register is the optional row J13-opt-thru)")
    if k == "tlr" and m[1] == "CAPTURE-IR":
        return ("a run of TMS = 1 from Capture-IR to Test-Logic-Reset passes Update-IR after a 0-bit instruction "
                "scan: outside the mandatory scope (PROFILE §2.4, §2.8; optional row J28-opt-rstcap)")
    return None


# ====================================================================================================== SWD
ORGS = ("pwr", "lr", "rd0", "rd1", "wr0", "wr1", "wr2", "dis0", "dis1", "dis2", "flt1", "flt2", "err")
OCS = ("lr", "rd", "wr", "dis", "flt")               # those a request can follow
KINDS = ((1, 0), (1, 1), (0, 0), (0, 1), (0, 2))
FSETS = [frozenset(x) for x in (("par",), ("stop",), ("park",), ("par", "stop"), ("par", "park"), ("stop", "park"),
                                ("par", "stop", "park"))]
B30, B28 = 0x40000000, 0x10000000
QVALS = (0, B28, B30, B30 | B28)
QEV = ("rd0", "rd1", "wr0", "wr2", "dis0", "dis1", "dis2", "flt1", "flt2", "lr0", "lr1", "err")
WCLR_EV = ("rd0", "rd1", "flt1", "flt2", "lr0", "lr1", "err")
WSET_EV = ("rd0", "rd1", "wr1", "wr2", "lr0", "lr1", "err")
REC_EXTRA = ("rd0", "rd1", "flt1", "flt2", "dis0", "dis1", "dis2", "lr0", "lr1", "err")
REC_MISS = ("wr0", "wr1", "wr2")


class PWire(ss.DpWire):
    """swd_spec.DpWire (the same decisions, written out so that each can be replaced) with one generated fault.
    ORG = what the target finished last (pwr power-up, lr line reset, rd0 / rd1 DPIDR / CTRL/STAT read, wrA / disA
    accepted / discarded write to A, flt1 / flt2 FAULT, err protocol error); G = min (the next cycle high comes with
    the fewest cycles low the row grammar has: none, two after a line reset) or idle (more). mut:
    ("start", ORG, G)       the first cycle high after (ORG, G) is not seen (the turnaround cycle does not count)
    ("lrmin", ORG, G)       a line reset whose cycles high begin at (ORG, G) needs 51 of them (the turnaround cycle
                            not counted); ("lr49", ORG, G) 49 are enough
    ("noerr_k", RNW, A, F)  a request of that kind with exactly the faults F is answered as if it were right
    ("noerr_o", OC, F1) / ("noerr_w", W, F1)   any request with the one fault F1 after an origin of class OC (lr,
                            rd, wr, dis, flt) / while WDATAERR = W
    ("silent", RNW, A, OC)  a right request of that kind after an origin of class OC gets no answer (taken as a
                            protocol error)
    ("ack", RNW, A, W, ALT) the answer of that kind while WDATAERR = W is the other ACK (flip) or none; ("ackt", RNW,
                            A, W, early | late) it begins one cycle early / late; ("rel", RNW, A, W) the line is
                            released one cycle late after it
    ("csval", Q, W, B) / ("idval", W, B)   bit B of the CTRL/STAT / DPIDR value read is inverted in that state
    ("cs_val", D, X)        an accepted CTRL/STAT write of D stores X
    ("cs_ign", D)           an accepted CTRL/STAT write of D stores nothing (the bits stay as they were)
    ("cs_dis", B, O, N)     a discarded CTRL/STAT write still takes bit B from O to N
    ("dis", A, P, W, ALT)   a write to A with data parity P and a wrong parity bit while WDATAERR = W is taken as a
                            good write (good) or sets no flag (noflag)
    ("ab", V, W)            an accepted ABORT with bits 4-2 = V while WDATAERR = W leaves the flag the wrong way
    ("qchg", E, B) / ("qset", E, B)   event E clears / sets stored bit B; ("wclr", E) / ("wset", E) the flag
                            (E: rd0 rd1 wr0 wr1 wr2 disA flt1 flt2, lr0 / lr1 a line reset while waiting / in the
                            protocol-error state, err a request without an answer)
    ("rec", E)              a write record where none is due / none where one is due; ("recA", A) the wrong header;
    ("recbit", B, V)        data bit B of the record inverted when it was written as V
    ("stuck", RNW, A, F)    the line reset after a request of that kind with the faults F is not taken
    ("pwr_q", Q) / ("pwr_w",)   the stored bits / the flag at power-up
    ("slow", M) / ("fast", M)   M, only below the limit rate / only at it (SWCLK period <= 500 ns)
    the second blind round's chips (docs/plans/w11/blind-c4r2/STATUS.txt), as the tester describes them:
    ("t_lridle", N)         a line reset sent while the target waits for a request after a transaction needs N
    ("t_cs0",)              an accepted CTRL/STAT write of 00000000 stores nothing"""

    wasin = False

    def __init__(self, fz=None):
        fz = fz or {}
        super().__init__(fz)
        m = fz.get("mut") or ("none",)
        row = fz.get("row")
        if m[0] in RATES:
            m = m[1] if row and (row["swclk_ns"] <= FAST) == (m[0] == "fast") else ("none",)
        self.m, self.k, self.log = m, m[0], fz.get("log")
        self.org, self.gap, self.seen1 = "pwr", 0, False
        self.runpt, self.runskip, self.reqpt, self.oorg = None, 0, None, None
        self.ek, self.erq, self.cur, self.last, self.reld = None, False, None, None, False
        if self.k == "pwr_q":
            self.dp.req = m[1]
        elif self.k == "pwr_w":
            self.dp.wderr = 1

    def note(self, *key):
        if self.log is not None:
            self.log.append(key)

    def gc(self):
        return "min" if self.gap == (2 if self.org == "lr" else 0) else "idle"

    def done(self, org):
        """a transaction, a line reset or a protocol error is over: the origin of what comes next; the events"""
        m, k, dp = self.m, self.k, self.dp
        self.org, self.gap, self.seen1 = org, 0, False
        e = org
        if org == "lr":
            e = "lr1" if self.wasin else "lr0"
        for b in (B30, B28):
            self.note("qchg" if dp.req & b else "qset", e, b)
        self.note("wclr" if dp.wderr else "wset", e)
        self.note("rec", e)
        if k in ("qchg", "qset") and m[1] == e:
            dp.req = (dp.req & ~m[2]) if k == "qchg" else (dp.req | m[2])
        if k in ("wclr", "wset") and m[1] == e:
            dp.wderr = 0 if k == "wclr" else 1
        if k == "rec" and m[1] == e and e not in REC_MISS:
            self.writes.append((1, 0))

    def refuse(self, rnw, a, fs, real):
        self.err = True
        if real:
            self.ek, self.erq = (rnw, a, fs), True
            self.done("err")
        else:
            self.erq = False
        return None

    def rise(self, level):
        m, k, dp = self.m, self.k, self.dp
        if self.state == "out":                      # the target drives: the line is its own
            self.ones = 0
            if self.out:
                self.last = self.out.pop(0)
                return self.last
            if k == "rel" and m[1:] == self.cur and not self.reld:
                self.reld = True
                return self.last
            self.state, self.skip, self.reld = "skip", 1, False
            if self.after == "idle":
                self.done(self.oorg)
            return None
        waiting = self.state == "idle" and not self.err
        pt = (self.org, self.gc())
        if level and waiting and not self.seen1:
            self.seen1 = True
            self.note("start", *pt)
            if k == "start" and m[1:] == pt:
                level = 0
        if level:
            if not self.ones:
                self.runpt = pt if self.state in ("idle", "skip") else None
                self.runskip = 1 if self.state == "skip" else 0
            self.ones += 1
        else:
            n = self.ones - self.runskip
            take = self.ones >= ss.LR_MIN and not self.f.get("no_recover")
            inerr = self.err and self.erq
            if self.ones >= ss.LR_MIN and n < ss.LR_MIN + 1 and self.runpt:
                self.note("lrmin", *self.runpt)
                if k == "lrmin" and m[1:] == self.runpt:
                    take = False
            if self.ones >= ss.LR_MIN and inerr:
                self.note("stuck", *self.ek)
                if k == "stuck" and m[1:] == self.ek:
                    take = False
            if k == "t_lridle" and self.runpt and self.runpt[0] not in ("pwr", "err") and self.ones < m[1]:
                take = False
            if k == "lr49" and self.runpt == m[1:] and n == ss.LR_MIN - 1 and self.ones < ss.LR_MIN:
                take = True
            if take:
                self.err, self.wasin = False, inerr
                self.state, self.req = "idle", []
                self.done("lr")
            self.ones = 0
            if self.state == "idle":
                self.gap += 1
        if self.state == "skip":
            self.skip -= 1
            if self.skip <= 0:
                self.state, self.req = self.after, []
            return None
        if self.state == "wdata":
            self.req.append(level)
            if len(self.req) == 33:
                self.wdone()
            return None
        if self.err:
            return None
        if self.state == "idle":
            if level:
                self.state, self.req, self.reqpt = "req", [1], pt
            return None
        self.req.append(level)                       # state 'req'
        if len(self.req) < 8:
            return None
        _, apndp, rnw, a2, a3, par, stop, park = self.req
        a = a2 | (a3 << 1)
        fs = frozenset(n for n, bad in (("par", par != ((apndp + rnw + a2 + a3) & 1)), ("stop", stop != 0),
                                        ("park", park != 1)) if bad)
        org, w, q = self.reqpt[0].rstrip("012"), dp.wderr, dp.req      # the class of the origin
        real = not apndp and (rnw, a) in KINDS
        self.state, self.req = "idle", []
        ok = not fs
        if fs and real:
            one = next(iter(fs)) if len(fs) == 1 else None
            self.note("noerr_k", rnw, a, fs)
            if one:
                self.note("noerr_o", org, one)
                self.note("noerr_w", w, one)
            ok = (k == "noerr_k" and m[1:] == (rnw, a, fs)) or (
                one is not None and ((k == "noerr_o" and m[1:] == (org, one)) or (k == "noerr_w" and m[1:] == (w, one))))
        elif real:
            self.note("silent", rnw, a, org)
            self.note("ack", rnw, a, w)
            if (k == "silent" and m[1:] == (rnw, a, org)) or (k == "ack" and m[1:] == (rnw, a, w, "none")):
                ok = False
        if not ok or not real:
            return self.refuse(rnw, a, fs, real)
        self.rnw, self.a, self.cur = rnw, a, (rnw, a, w)
        ack = dp.ack(rnw, a)
        if k == "ack" and m[1:] == (rnw, a, w, "flip"):
            ack = "OK" if ack == "FAULT" else "FAULT"
        self.after = "idle"
        if ack == "FAULT":
            self.out, self.oorg = [0, 0, 1], f"flt{a}"
        elif rnw:
            v = dp.read(a)
            self.note("csval" if a else "idval", *((q, w) if a else (w,)))
            if (k == "csval" and a and m[1:3] == (q, w)) or (k == "idval" and not a and m[1] == w):
                v ^= 1 << m[-1]
            self.out, self.oorg = [1, 0, 0] + [(v >> i) & 1 for i in range(32)] + [ss.parity32(v)], f"rd{a}"
        else:
            self.out, self.after = [1, 0, 0], "wdata"
        self.state = "out"
        if k == "ackt" and m[1:4] == self.cur:
            if m[4] == "late":
                self.out.insert(0, None)
            else:
                self.last = self.out.pop(0)
                return self.last
        return None

    def wdone(self):
        """the 33rd bit of a write's data phase"""
        m, k, dp, a = self.m, self.k, self.dp, self.a
        data = sum(b << i for i, b in enumerate(self.req[:32]))
        par = ss.parity32(data)
        good = self.req[32] == par
        w, q = dp.wderr, dp.req
        self.state, self.req = "idle", []
        if not good:
            self.note("dis", a, par, w)
            alt = m[4] if k == "dis" and m[1:4] == (a, par, w) else None
            if a == 1:
                for b in (30, 28):
                    o, n = (q >> b) & 1, (data >> b) & 1
                    if o != n:
                        self.note("cs_dis", b, o, n)
                        if k == "cs_dis" and m[1:] == (b, o, n):
                            dp.req ^= 1 << b
            if alt != "good":
                if alt != "noflag":
                    dp.wderr = 1
                return self.done(f"dis{a}")
        rec = (a, data)
        if a == 0:
            v = data & 0x1C
            self.note("ab", v, w)
            dp.wderr = (0 if data & ss.WDERRCLR else w) ^ (1 if k == "ab" and m[1:] == (v, w) else 0)
        elif a == 1:
            dn = data & ss.CS_REQ
            self.note("cs_val", dn)
            if dn != q:
                self.note("cs_ign", dn)
            dp.req = dn
            if k == "cs_val" and m[1] == dn:
                dp.req = m[2]
            elif k == "cs_ign" and m[1] == dn:
                dp.req = q
            if k == "t_cs0" and data == 0:
                dp.req = q
        self.note("recA", a)
        for b in range(32):
            self.note("recbit", b, (data >> b) & 1)
        if k == "recbit" and (data >> m[1]) & 1 == m[2]:
            rec = (a, data ^ (1 << m[1]))
        if k == "recA" and m[1] == a:
            rec = ((a + 1) % 3, data)
        if not (k == "rec" and m[1] == f"wr{a}"):
            self.writes.append(rec)
        return self.done(f"wr{a}")


def swd_chips():
    out = []
    for org in ORGS:
        for g in ("min", "idle"):
            if (org, g) == ("pwr", "idle"):
                continue                             # nothing is clocked before the first step of a row
            out += [(kk, org, g) for kk in (("start", "lrmin", "lr49") if org != "err" else ("lrmin", "lr49"))]
    out += [("noerr_k", r, a, f) for r, a in KINDS for f in FSETS]
    out += [("noerr_o", o, f) for o in OCS for f in ("par", "stop", "park")]
    out += [("noerr_w", w, f) for w in (0, 1) for f in ("par", "stop", "park")]
    out += [("silent", r, a, o) for r, a in KINDS for o in OCS]
    for r, a in KINDS:
        for w in (0, 1):
            out += [("ack", r, a, w, "flip"), ("ack", r, a, w, "none"), ("ackt", r, a, w, "early"),
                    ("ackt", r, a, w, "late"), ("rel", r, a, w)]
    out += [("csval", q, w, b) for q in QVALS for w in (0, 1) for b in (31, 30, 29, 28, 7, 0)]
    out += [("idval", w, b) for w in (0, 1) for b in (0, 31)]
    out += [("cs_val", d, x) for d in QVALS for x in QVALS if x != d] + [("cs_ign", d) for d in QVALS]
    out += [("cs_dis", b, o, 1 - o) for b in (30, 28) for o in (0, 1)]
    for a in (0, 1, 2):
        for p in (0, 1):
            for w in ((0, 1) if a == 0 else (0,)):   # with the flag set a CTRL/STAT or SELECT write is FAULT
                out += [("dis", a, p, w, "good")] + ([("dis", a, p, w, "noflag")] if w == 0 else [])
    out += [("ab", v, w) for v in range(0, 0x20, 4) for w in (0, 1)]
    out += [(kk, e, b) for kk in ("qchg", "qset") for e in QEV for b in (B30, B28)]
    out += [("wclr", e) for e in WCLR_EV] + [("wset", e) for e in WSET_EV]
    out += [("rec", e) for e in REC_EXTRA + REC_MISS] + [("recA", a) for a in (0, 1, 2)]
    out += [("recbit", b, v) for b in range(32) for v in (0, 1)]
    out += [("stuck", r, a, f) for r, a in KINDS for f in FSETS]
    out += [("pwr_q", q) for q in QVALS[1:]] + [("pwr_w",)]
    return out


def swd_key(m):
    k = m[0]
    if k in ("ack", "ackt"):
        return ("ack",) + m[1:4]
    if k == "rel":
        return ("ack",) + m[1:]
    if k in ("cs_val", "dis", "csval", "idval"):
        return m[:-1]
    if k == "lr49":
        return ("lr49!",)                            # no row may have it (see swd_limit)
    if k in ("pwr_q", "pwr_w"):
        return ("PWR",)
    return m


def swd_behaviour(m):
    k = m[0]
    if k in ("ack", "ackt"):
        return {"flip": "other value", "none": "stuck at 1", "early": "one clock early", "late": "one clock late"}[m[4]]
    if k == "cs_val":
        return "stuck at 0" if m[2] == 0 else "stuck at 1" if m[2] == (B30 | B28) else "other value"
    if k == "dis":
        return "takes the input" if m[4] == "good" else "keeps the stale value"
    if k == "ab":
        return "keeps the stale value" if m[1] & 8 else "takes the input"
    return {"start": "one clock late", "lrmin": "count plus one", "lr49": "count minus one",
            "noerr_k": "takes the input", "noerr_o": "takes the input", "noerr_w": "takes the input",
            "silent": "stuck at 1", "rel": "one clock late", "csval": "other value", "idval": "other value",
            "cs_ign": "keeps the stale value", "cs_dis": "takes the input", "qchg": "stuck at 0",
            "qset": "stuck at 1", "wclr": "stuck at 0", "wset": "stuck at 1", "rec": "record extra or missing",
            "recA": "other value", "recbit": "other value", "stuck": "keeps the stale value", "pwr_q": "other value",
            "pwr_w": "other value"}[k]


def swd_limit(m):
    k = m[0]
    if k == "lr49":
        return ("line resets shorter than 50 cycles are not tested: the specification does not say they must be "
                "ignored (PROFILE §5)")
    if k == "lrmin" and m[1:] == ("err", "min"):
        return ("after a request without an answer the released line reads 1 for 37 cycles and the row grammar lets "
                "only a line reset follow (swd_spec.parse_row; PROFILE §3.9): with no idle cycle between (`:i=0`, "
                "the gap of this chip) that line reset is 87 cycles high at the target, the bound of 50 is not on "
                "the wire; with idle cycles between, a 50-cycle line reset is on the wire as 50 (the chip "
                "lrmin[err, idle])")
    if k == "silent" and m[3] == "lr" and m[1:3] != (1, 0):
        return ("the first request after a line reset is a DPIDR read in every row: anything else there is "
                "UNPREDICTABLE in the specification (PROFILE §3.1, §5)")
    if k == "recbit" and m[1] in (0, 1) and m[2] == 1:
        return "no register of the rows can be written with bit 0 or bit 1 set (PROFILE §3.3; the write masks)"
    return None


# ====================================================================================================== both
T_CHIPS = (                                          # the second blind round's chips that passed every row of fix 1
    ("M-pwr-state-RTI", "F2", "jtag", ("pwr_state", RTI)),
    ("M-pwr-state-UDR", "F2", "jtag", ("pwr_state", "UPDATE-DR")),
    ("M-reset-count5", "F3", "jtag", ("t_count5",)),
    ("M-byp-cap-or", "F1", "jtag", ("t_or", ("CAPTURE-DR",), 0, "BYP", "or")),
    ("M-byp-cap-set", "F1", "jtag", ("t_or", ("CAPTURE-DR",), 0, "BYP", "set")),
    ("M-byp-cap1-or", "F1", "jtag", ("t_or", ("CAPTURE-DR",), 1, "BYP", "or")),
    ("M-byp-res-or", "F1", "jtag", ("t_or", ("EXIT2-DR",), 0, "BYP", "or")),
    ("M-byp-pause-or", "F1", "jtag", ("t_or", ("EXIT1-DR", "PAUSE-DR"), None, "BYP", "or")),
    ("M-ir-cap-or", "F1", "jtag", ("t_or", ("CAPTURE-IR",), 0, "IR", "or")),
    ("M-ir-res-or", "F1", "jtag", ("t_or", ("EXIT2-IR",), 0, "IR", "or")),
    ("M-ir-pause-or", "F1", "jtag", ("t_or", ("EXIT1-IR", "PAUSE-IR"), None, "IR", "or")),
    ("A-cap1-BYP", "F5", "jtag", ("t_cap1byp",)),
    ("M-lr-idle-51", "F4", "swd", ("t_lridle", 51)),
    ("M-lr-idle-52", "F4", "swd", ("t_lridle", 52)),
    ("M-lr-idle-54", "F4", "swd", ("t_lridle", 54)),
    ("M-lr-idle-56", "F4", "swd", ("t_lridle", 56)),
    ("M-cs-zero-ignored", "N1", "swd", ("t_cs0",)),
)


def chips(proto):
    return jtag_chips() if proto == "jtag" else swd_chips()


def key_of(proto, m):
    if m[0] in RATES:
        return key_of(proto, m[1])
    return jtag_key(m) if proto == "jtag" else swd_key(m)


def behaviour(proto, m):
    return jtag_behaviour(m) if proto == "jtag" else swd_behaviour(m)


def feed(proto, row, mut=None, log=None):
    """the model chip mut on the row, without a judge -> (its drive after every clock rise, its records: JTAG the
    IR record of every rise or None, SWD the write records)"""
    fz = {"mut": mut, "row": row, "log": log}
    if log is not None:
        log.append(("PWR",))
    if proto == "jtag":
        tap = PTap(fz)
        drv, rx = [], []
        for c in row["cyc"]:
            rx.append(tap.rise(c["tms"], c["tdi"])["update_ir"])
            drv.append(tap.drive())
        return tuple(drv), tuple(rx)
    dp = PWire(fz)
    drv, prev = [], None
    for c in ss.expect(row)["cyc"]:
        lvl = c["host"] if c["host"] is not None else (prev if prev is not None else ss.PULL)
        prev = dp.rise(lvl)
        drv.append(prev)
    return tuple(drv), tuple(dp.writes)


class RTap:
    """a chip that gives back what feed() recorded (for the judge: jtag_synth asks rise and drive only)"""

    def __init__(self, fz):
        self.o, self.i = fz["out"], -1

    def rise(self, tms, tdi):
        self.i += 1
        return {"update_ir": self.o[1][self.i]}

    def drive(self):
        return self.o[0][self.i]


class RWire:
    def __init__(self, fz):
        self.o, self.i, self.writes = fz["out"], -1, list(fz["out"][1])

    def rise(self, level):
        self.i += 1
        return self.o[0][self.i]


def _judge(proto, row, fz):
    syn, mod = (jsy, jj) if proto == "jtag" else (ssy, sj)
    pw, res, plan = syn.synth(row, fz)
    cols, _ = mod.judge(pw, row, res, plan, None)
    fails = sorted(c for c, v in cols.items() if v[0] == "FAIL")
    if "rc" in fails or "hyg" in fails:
        raise RuntimeError(f"{row['key']} with {fz.get('mut')}: {fails}: {cols['rc'][1][:1]} {cols['hyg'][1][:1]}")
    return fails


def kill(proto, mut, row):
    """-> the FAIL columns of the judge for the generated chip mut on the row ([] = not seen)"""
    return _judge(proto, row, {"model": PTap if proto == "jtag" else PWire, "mut": mut, "row": row})


def is_fast(proto, row):
    return row["tck_ns" if proto == "jtag" else "swclk_ns"] <= FAST


def shape(row):
    """the row without its key and its rate: two rows of one shape give a chip the same cycles"""
    t = row["line"].split()[1:]
    for opt in ("--tck", "--swclk"):
        if opt in t:
            i = t.index(opt)
            del t[i:i + 2]
    return " ".join(t)


def index(proto, row):
    """the trigger keys the right chip passes on the row"""
    log = []
    feed(proto, row, None, log)
    return set(log)


class Check:
    """the generated chips of one protocol against a list of rows"""

    def __init__(self, proto, rows):
        self.proto, self.rows = proto, rows
        self.idx = [index(proto, r) for r in rows]
        self.shape = [shape(r) for r in rows]
        self.right = {}
        for r, s in zip(rows, self.shape):
            if s not in self.right:
                self.right[s] = feed(proto, r)
        self.eq, self.vc, self.judged = {}, {}, 0

    def verdict(self, row, out):
        key = (row["key"], out)
        if key not in self.vc:
            self.judged += 1
            self.vc[key] = _judge(self.proto, row, {"model": RTap if self.proto == "jtag" else RWire, "out": out})
        return self.vc[key]

    def reds(self, m):
        """-> {rate: (row key, columns)}: the first row in list order at each rate on which the chip is red"""
        key, res, seen = key_of(self.proto, m), {}, {}
        for r, ix, s in zip(self.rows, self.idx, self.shape):
            rate = "fast" if is_fast(self.proto, r) else "slow"
            if rate in res or key not in ix:
                continue
            if s not in seen:
                out = feed(self.proto, r, m)
                seen[s] = None if out == self.right[s] else out
            if seen[s] is None:
                continue
            f = self.verdict(r, seen[s])
            if f:
                res[rate] = (r["key"], ",".join(f))
                if len(res) == 2:
                    break
        return res

    def classify(self, m):
        """-> (status, {rate: (row key, columns)}, reason or None)"""
        proto = self.proto
        if proto == "jtag" and m[0] in ("next", "reg", "ins"):
            why = same_result(m)
            if not why:
                pk = (m[0], m[1], m[3], m[2] is not None)
                if pk not in self.eq:
                    self.eq[pk] = prove_equiv(m)
                if self.eq[pk]:
                    why = (f"no input sequence of any length tells it from the right chip (all {self.eq[pk]} "
                           "reachable states of the product searched)")
            if why:
                if self.reds(m):
                    raise RuntimeError(f"{text(m)}: shown equivalent and red on a row")
                return ("equivalent", {}, why)
        res = self.reds(m)
        if len(res) == 2:
            return ("red", res, None)
        lim = (jtag_limit if proto == "jtag" else swd_limit)(m)
        if lim and not res:
            return ("limit", res, lim)
        if proto == "jtag" and m[0] in ("next", "reg", "ins"):
            pk = (m[0], m[1], m[3], m[2] is not None, "scope")
            if pk not in self.eq:
                self.eq[pk] = prove_equiv(m, True)
            if self.eq[pk]:
                if res:
                    raise RuntimeError(f"{text(m)}: shown equal inside the mandatory scope and red on a row")
                return ("limit", res, "no input sequence inside the mandatory scope (PROFILE §2.4, §2.8: instruction "
                        "scans of exactly 4 bits, IDCODE scans of at most 32 bits) tells it from the right chip "
                        f"(all {self.eq[pk]} reachable states of the product searched); only an optional row could")
        if res:
            miss = "fast" if "slow" in res else "slow"
            return ("rate", res, f"point x rate not established: no mandatory row walks the point at {RATE_TXT[miss]}")
        return ("UNCOVERED", res, "no mandatory row shows it")


def text(m):
    if m[0] in RATES:
        return text(m[1]) + " @" + RATE_TXT[m[0]].replace(" ", "")

    def one(x):
        if isinstance(x, frozenset):
            return "+".join(sorted(x))
        if isinstance(x, tuple):
            return "(" + " ".join(one(y) for y in x) + ")"
        return f"0x{x:X}" if isinstance(x, int) and x > 99 else str(x)
    return f"{m[0]}[" + ", ".join(one(x) for x in m[1:]) + "]"


def run(repo, lists=None):
    """every generated chip of both protocols -> [(proto, chip, status, {rate: (row, columns)}, reason, old)]:
    old = red at both rates on rows fix 1 already had"""
    ls = lists or cov.lists(repo)
    out = []
    for proto, n_old in (("jtag", OLD_J), ("swd", OLD_S)):
        ck = Check(proto, ls[proto])
        oldkeys = {r["key"] for r in ls[proto][:n_old]}
        for m in chips(proto):
            st, res, why = ck.classify(m)
            out.append((proto, m, st, res, why, st == "red" and all(v[0] in oldkeys for v in res.values())))
    return positions(out)


def positions(out):
    """the status 'position' for the results [(proto, chip, status, ...)]: an UNCOVERED chip off the straight scan
    whose wrong behaviour at the same edge is red at both rates with another count of bits shifted"""
    red = {(x[1][0], x[1][1], x[1][3]) for x in out if x[2] == "red" and x[0] == "jtag" and off_scan(x[1])}
    for i, x in enumerate(out):
        if x[2] == "UNCOVERED" and x[0] == "jtag" and off_scan(x[1]) and (x[1][0], x[1][1], x[1][3]) in red:
            out[i] = x[:2] + ("position", x[3], "point x position not established: no mandatory row passes this "
                              "edge off the straight scan with this count of bits shifted; the same wrong "
                              "behaviour at the same edge is red at both rates with other counts") + x[5:]
        if (x[0], x[1]) in MEASURED:
            if x[2] != "red":
                raise RuntimeError(f"{text(x[1])}: a measured label for a chip that is {x[2]}, not red")
            out[i] = x[:2] + ("position", x[3], MEASURED[(x[0], x[1])], False)
    return out


def testers(repo, lists=None):
    """the second blind round's chips -> [(name, finding, proto, passes every row of fix 1, {rate: (row, columns)})]"""
    ls = lists or cov.lists(repo)
    out = []
    for name, find, proto, m in T_CHIPS:
        n_old = OLD_J if proto == "jtag" else OLD_S
        old = all(not kill(proto, m, r) for r in ls[proto][:n_old])
        res = {}
        for r in ls[proto][n_old:]:
            rate = "fast" if is_fast(proto, r) else "slow"
            if rate not in res:
                f = kill(proto, m, r)
                if f:
                    res[rate] = (r["key"], ",".join(f))
        out.append((name, find, proto, old, res))
    return out


def n_points(proto):
    return len({key_of(proto, m) for m in chips(proto)})


STATUSES = ("red", "rate", "position", "equivalent", "limit", "UNCOVERED")


def counts(rows):
    return {s: sum(1 for x in rows if x[2] == s) for s in STATUSES}


def summary(res):
    out = []
    for proto in ("jtag", "swd"):
        r = [x for x in res if x[0] == proto]
        n = counts(r)
        out.append(f"POINTS SUMMARY proto={proto} points={n_points(proto)} chips={len(r)} red={n['red']} "
                   f"rate={n['rate']} position={n['position']} equivalent={n['equivalent']} limit={n['limit']} "
                   f"uncovered={n['UNCOVERED']} "
                   f"red_on_rows_of_fix1={sum(1 for x in r if x[5])}")
        for b in BEHAVIOURS:
            rb = [x for x in r if behaviour(proto, x[1]) == b]
            if rb:
                nb = counts(rb)
                out.append(f"POINTS BEHAVIOUR proto={proto} '{b}' chips={len(rb)} " +
                           " ".join(f"{s.lower()}={nb[s]}" for s in STATUSES))
    return out


def _show(res):
    return " ".join(f"{RATE_TXT[r].replace(' ', '')}:{res[r][0]}({res[r][1]})" for r in RATES if r in res)


def render(res, tst, ls):
    """the second part of COVERAGE.md"""
    o = ["", "## Fix 2: the points of the specification models and the generated wrong chips", "",
         "Printed by `test/judges/tc_c4/c4pts.py --md` (pinned by the offline test `t_points_md`); every line of "
         "`c4pts.py --check` names the chip, its status and the row and columns. A point, a generated chip and the "
         "six statuses are defined at the head of `c4pts.py`.", "", "### The fault model", "", FAULT_MODEL, "",
         "### Totals", "", "| protocol | points | generated chips | red at both rates | red at one rate only | "
         "position or idle count not established | equivalent | limit | uncovered | red on rows of fix 1 alone |",
         "|---|---|---|---|---|---|---|---|---|---|"]
    for proto in ("jtag", "swd"):
        r = [x for x in res if x[0] == proto]
        n = counts(r)
        o.append(f"| {proto} | {n_points(proto)} | {len(r)} | {n['red']} | {n['rate']} | {n['position']} | "
                 f"{n['equivalent']} | {n['limit']} | {n['UNCOVERED']} | {sum(1 for x in r if x[5])} |")
    off = [x for x in res if x[0] == "jtag" and off_scan(x[1])]
    n = counts(off)
    o += ["", f"Of the {len(off)} JTAG chips that are wrong at one position of a scan on an edge off the straight "
          f"scan, {n['red']} are red at both rates, {n['rate']} at one rate, {n['equivalent']} are equivalent, "
          f"{n['limit']} are limits and {n['position']} are 'position not established'."]
    o += ["", "### By wrong behaviour (the dictionary)", "",
          "| protocol | behaviour | chips | red | one rate only | position | equivalent | limit | uncovered |",
          "|---|---|---|---|---|---|---|---|---|"]
    for proto in ("jtag", "swd"):
        for b in BEHAVIOURS:
            rb = [x for x in res if x[0] == proto and behaviour(proto, x[1]) == b]
            if rb:
                n = counts(rb)
                o.append(f"| {proto} | {b} | {len(rb)} | " + " | ".join(str(n[s]) for s in STATUSES) + " |")
    o += ["", "### By family", "", "| protocol | family | chips | red | one rate only | position | equivalent | "
          "limit | uncovered |", "|---|---|---|---|---|---|---|---|---|"]
    for proto in ("jtag", "swd"):
        fams = []
        for x in res:
            if x[0] == proto and x[1][0] not in fams:
                fams.append(x[1][0])
        for f in fams:
            n = counts([x for x in res if x[0] == proto and x[1][0] == f])
            o.append(f"| {proto} | {f} | {sum(n.values())} | " + " | ".join(str(n[s]) for s in STATUSES) + " |")
    o += ["", "### How the product was reduced", ""] + [f"- {x}" for x in REDUCTIONS]
    o += ["", "### Rows of fix 2: the chips first red on each", "",
          "These rows were added after the last blind measurement (the second round): no tester has tried them.", "",
          "| row | rate | cycles | generated chips first red on it at its rate |", "|---|---|---|---|"]
    for proto, n_old in (("jtag", OLD_J), ("swd", OLD_S)):
        for r in ls[proto][n_old:]:
            rate = "fast" if is_fast(proto, r) else "slow"
            n = sum(1 for x in res if x[0] == proto and x[3].get(rate, ("",))[0] == r["key"])
            cyc = len(r["cyc"]) if proto == "jtag" else len(ss.expect(r)["cyc"])
            o.append(f"| {r['key']} | {RATE_TXT[rate]} | {cyc} | {n} |")
    for st, title in (("equivalent", "Equivalent chips (no input tells them from the right chip)"),
                      ("limit", "Limits (no mandatory row may show them)"),
                      ("rate", "Point x rate not established (red at one rate only)"),
                      ("position", "Point x position not established (JTAG, edges off the straight scan); point "
                       "x idle count not established (SWD, measured)"),
                      ("UNCOVERED", "Uncovered")):
        o += ["", f"### {title}", ""]
        grp = {}
        for x in res:
            if x[2] == st:
                grp.setdefault((x[0], x[1][0], re.sub(r"\d+ (reachable|tried)", r"N \1", x[4])), []).append(x)
        if not grp:
            o.append("None.")
        for (proto, fam, why), xs in grp.items():
            ex = "; ".join(text(x[1]) for x in xs[:2])
            o.append(f"- {proto} `{fam}`: {len(xs)} chips. {why}. For example: {ex}.")
    o += ["", THIRD_ROUND]
    o += ["", "### The second blind round's own chips (not generated)", "",
          "Round one (`docs/plans/w11/blind-c4/STATUS.txt`): 130 of the tester's 136 cases were red on the lists of "
          "r1 (JTAG 67 of 69, SWD 63 of 67); the six that were not are the findings H1-H5, closed by fix 1 (rows for "
          "H1-H4, the interval rule of the drv columns for H5; the first part of this page).", "",
          "Round two (`docs/plans/w11/blind-c4r2/STATUS.txt`): the tester ran 104 wrong chips of the tester's own "
          "on the lists of fix 1; 87 were red on a mandatory row (those rows and the judge's columns are unchanged, "
          "word for word), 17 passed every row (findings F1-F5 and the note N1). The 17, written here as the tester "
          "describes them (`c4pts.T_CHIPS`: the specification model with the wrong behaviour described, not the "
          "tester's code), on the lists as they are now. M-stay-UDR-0, which the tester withdrew as equivalent, is "
          "equivalent by the search too (offline test `t_points_equiv`).", "",
          "| chip | finding | passes every row of fix 1 | red now on |", "|---|---|---|---|"]
    for name, find, proto, old, rr in tst:
        o.append(f"| {name} | {find} | {'yes' if old else 'NO'} | {_show(rr) or 'NOT RED'} |")
    return "\n".join(o)


THIRD_ROUND = """### The third blind round: the measured strength of the lists (2026-12-23)

Round three (`docs/plans/w11/blind-c4r3/STATUS.txt`; judge and lists of fix 2 at 248e4d236). The lists were measured and are closed: no row was added after it, and none is changed by repair 3. A wrong chip of that round is the frozen firmware with one slip (a real program variant), run over ALL mandatory rows; the numbers are the tester's.

| protocol | real variants tried | red on a mandatory row | pass every row | of those: equivalent | limit | escape | red of those not equivalent | red of those neither equivalent nor a limit |
|---|---|---|---|---|---|---|---|---|
| jtag | 368 | 307 | 61 | 49 | 6 | 6 | 307 of 319 | 307 of 313 |
| swd | 376 | 298 | 78 | 55 | 15 | 8 | 298 of 321 | 298 of 306 |

Model chips (JTAG, wrong at one position of a pause, as edited dumps): 236 tried, 188 red, 48 pass: 24 take Exit2-DR to Update-DR as Shift after K bits (not in the table: a wrong next state with a position is generated in the Shift states only), 5 are 'position not established', 3 are limits (a part-shifted instruction register), 16 need a bit counter in bypass (outside the model). Two slips in one chip: no masking pair found (JTAG 7,438 + 11 of 7,438 + 12 red, SWD 6,000 + 10 of 6,000 + 12; the pairs alive are right programs or two limits).

The escapes: wrong chips that pass every mandatory row and are neither equivalent nor a limit. All 14 are wrong at 2 MHz only, each with one more condition that is not a point of the table.

- **L1** (JTAG, 6 variants: J-CSL-3, -5, -8, -9, -A, -C). Update-IR takes longer for one instruction code; at 2 MHz the next rise is missed, and it shows only when Update-IR is left with TMS = 1 (to Select-DR-Scan). Codes 5, 8, 9, A, C are the table's `dec` points 'red at one rate only': that label is right (no mandatory row walks them at 2 MHz). Code 3 is walked at 2 MHz (J09-fast), but there Update-IR is left with TMS = 0: the edge out of Update-IR x code is not a point of the table, so this chip is in no line of it (the generated chip `dec[3]`, a wrong decode at every rate and edge, is red and stays so). Shown by the tester's row KJ-codes-fast.
- **L2** (SWD, 3 variants: S-SLD-p092-12, -18, S-GSL-081-EV0). The path after an ABORT write that clears WDATAERR is too slow at 2 MHz; it shows only when the next request follows with no idle cycle. These are the table's 13 `ab` points 'red at one rate only': the label is right; the cause is the idle count after the write together with the rate, not the rate alone. Shown by the tester's row KS-ab-fast.
- **L3** (SWD, 5 variants: S-SLD-i000-18, S-ESL-002-18, S-GSL-000-EV0, -EV1, -EV2). In the protocol-error state every 0 on the line costs the chip more time: at 2 MHz a 50-cycle line reset is taken after 8 idle cycles (row S44-fast-min) and missed after 13. The table of fix 2 called the generated chip `lrmin[err, idle]` (the gap 'more' of the reductions) red at both rates: for the point that label did not hold, the idle count before a line reset is not a point of the table. The chip is now counted as 'idle count not established' (above). Shown by the tester's rows KS-lr50-err-fast and KS-lr50-err-wderr-fast.

Limits and wording the round checked:

- **L4** (no chip of the fault model). Chips that take 49, 48 or about 8 cycles high as a line reset pass every mandatory row and every row of the tester's own: no legal row sends fewer than 50 (the limit `lr49`). The limit `lrmin[err, min]` said the line reset after a lost request is 87 cycles high at the target: true only with no idle cycle after the request (`:i=0`); with the default 8 idle cycles a 50-cycle line reset is on the wire as 50. The wording is corrected (Limits, above).
- Not in the table, a limit of the row grammar (SWD, 8 variants): a chip without the protocol-error state, or one whose count of cycles high is not restarted by a 0, falls silent after a request without an answer all the same, because the grammar lets only a line reset follow such a request (PROFILE §3.9). No legal row can show them.
- The other limits among the passing variants: JTAG 5 that differ after the 32nd bit only and 1 that needs a 0-bit instruction scan; SWD 4 `lr49` and 3 that need writes outside the write masks.

The testers' rows (`docs/plans/w11/judge-c4/testers/rows-jtag.txt`, `rows-swd.txt`: KJ-codes-fast, KS-ab-fast, KS-lr50-err-fast, KS-lr50-err-wderr-fast) show the 14 escapes. They are the tester's rows, not rows of the mandatory lists and not part of the gate; main runs them on the frozen firmware (bench step `opt:testers/rows-jtag.txt opt:testers/rows-swd.txt`) and publishes them with the lists.

Random held-out rows (`randrows.py`, 20 rows of one seed per protocol) on the three strongest escapes of each protocol: J-CSL-5 red on 2 rows, J-CSL-C on 1, J-CSL-3 and the three SWD chips on none. `randrows.py --ext 1` (repair 3) draws the shapes of L1 and L3 (a scan ended with e=sel at 2 MHz; a lost request, 13 or more idle cycles and a 50-cycle line reset at 2 MHz); no tester has measured those rows."""


def check_lines(res, tst):
    """the lines of --check: one per generated chip, one per chip of the second blind round, the summary"""
    out = [f"PT {st} {proto} {text(m)} [{behaviour(proto, m)}]: " + " ".join(x for x in (_show(rr), why) if x)
           for proto, m, st, rr, why, old in res]
    out += [f"TESTER {name} {find} {proto} passes_fix1_rows={'yes' if old else 'NO'} red_now={_show(rr) or 'NO'}"
            for name, find, proto, old, rr in tst]
    return out + summary(res)


def main(argv):
    if len(argv) != 3 or argv[1] not in ("--check", "--summary", "--md"):
        sys.exit("usage: c4pts.py --check REPO | --summary REPO | --md REPO")
    ls = cov.lists(argv[2])
    res = run(argv[2], ls)
    if argv[1] == "--md":
        print(render(res, testers(argv[2], ls), ls))
        return
    for line in check_lines(res, testers(argv[2], ls)) if argv[1] == "--check" else summary(res):
        print(line)
    sys.exit(1 if any(x[2] == "UNCOVERED" for x in res) else 0)


if __name__ == "__main__":
    main(sys.argv)
