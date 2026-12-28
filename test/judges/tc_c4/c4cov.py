#!/usr/bin/env python3
"""W11-JUDGE-C4 coverage of the contract by the mandatory rows (fix 1, 2026-12-22; the table is
docs/plans/w11/judge-c4/COVERAGE.md, written by `c4cov.py --md REPO`).

A class is one of the cases into which a rule of PROFILE §2 / §3 divides what the peer can send. Each class has a
wrong chip: the ideal device of the specification model (jtag_spec.Tap, swd_spec.DpWire) with exactly that class
handled wrongly (MTap, MWire below; never a model of the firmware). A class is covered when a mandatory row puts it
on the wire so that the wrong chip is red there: the judge (every column but sig, which needs sigrok) on the
synthetic pad view of the wrong chip gives FAIL in a column of the chip with rc PASS.

classes() -> [{id, proto, rule, text, muts, rows}]: muts = the wrong chips (tuples; kinds below); rows = the mandatory
  rows the table names for the class: every wrong chip of the class must be red on each of them.
kill(proto, mut, row) -> the FAIL columns of the judge for the wrong chip on that row ([] = not seen; rc there
  raises).
INEXPRESSIBLE: the classes the row grammar cannot put on the wire (PROFILE §5).
Standard library only. usage: c4cov.py --md REPO | --check REPO | --find REPO"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(1, os.path.join(HERE, ".."))
import jtag_judge as jj  # noqa: E402
import jtag_spec as js  # noqa: E402
import jtag_synth as jsy  # noqa: E402
import swd_judge as sj  # noqa: E402
import swd_spec as ss  # noqa: E402
import swd_synth as ssy  # noqa: E402

OLD_J = 12                       # the mandatory rows of r1: J01-J12, S01-S14 (the first lines of the lists)
OLD_S = 14
FAST = 500                       # ns: the limit rate of PROFILE §1 (2 MHz)


class MTap(js.Tap):
    """jtag_spec.Tap with one class handled wrongly. mut:
    ("pwr",)             BYPASS is the instruction at power-up
    ("code", X, P)       instruction code X is decoded wrongly (IDCODE for a bypass code, bypass for 1110) when
                         Update-IR is entered from P (EXIT1-IR or EXIT2-IR)
    ("edge", S, T)       in state S a rise with TMS = T goes where TMS = 1 - T goes
    ("noreset", S)       five rises with TMS = 1 that begin in state S reach Test-Logic-Reset, but the instruction
                         is still the one before the entry when the TAP leaves it
    ("cap1", R)          Capture left with TMS = 1 does not load the register R (IR, BYP, IDC)
    ("upd_dr", I)        Update-DR makes I the instruction
    ("norecap", R)       only the first Capture-DR loads R (BYP, IDC); later scans go on with what was shifted
    ("one_norelease",)   after a scan of one bit TDO stays enabled until Update
    ("exit2_shift",)     the rise that enters Shift from Exit2 shifts
    ("pe_norx",)         no IR record when Update-IR is entered from Exit2-IR
    ("stop", S, P)       a stopped TCK (P = lo: low before the rise that leaves S; hi: high after the rise that
                         enters S) makes the TAP fall back to Test-Logic-Reset
    ("miss", S, P)       after such a stop the TAP misses the next TCK rise
    ("fast", M)          M, only at the limit rate (TCK period <= 500 ns)
    ("h1",)              the wrong chip H1 of the blind round: bit 3 of the instruction code is ignored (0110 selects
                         IDCODE)"""

    def __init__(self, fz):
        super().__init__(fz)
        self.row, self.i, self.hist, self.pre = fz["row"], 0, [], js.INS_IDCODE
        m = fz["mut"]
        if m[0] == "fast":
            m = m[1] if self.row["tck_ns"] <= FAST else ("none",)
        self.mut = m
        self.idr, self.stay, self.stuck, self.norx = None, 0, False, False
        if m[0] == "pwr":
            self.ins = js.INS_BYPASS

    def rise(self, tms, tdi):
        m, k = self.mut, self.mut[0]
        cyc = self.row["cyc"]
        c, prev = cyc[self.i], (cyc[self.i - 1] if self.i else None)
        self.i += 1
        if k in ("stop", "miss") and self.state == m[1] and ((m[2] == "lo" and c["lo"]) or
                                                             (m[2] == "hi" and prev and prev["hi"])):
            if k == "miss":
                return {"before": self.state, "after": self.state, "shift": False, "tdo": None, "update_ir": None}
            self.state, self.ins = js.TLR, js.INS_IDCODE
        if k == "noreset" and not tms and self.state == js.TLR and len(self.hist) >= 5 and self.hist[-5] == m[1]:
            self.ins = self.pre
        self.hist = self.hist + [self.state] if tms else []
        if k == "edge" and self.state == m[1] and tms == m[2]:
            tms ^= 1
        before, ins0, sh0, n0 = self.state, self.ins, self.sh, self.n
        ev = super().rise(tms, tdi)
        if k == "h1" and ev["update_ir"] is not None:
            self.ins = js.INS_IDCODE if ev["update_ir"] & 7 == 6 else js.INS_BYPASS
        if k == "code" and ev["update_ir"] == m[1] and before == m[2]:
            self.ins = js.INS_BYPASS if m[1] == js.INS_IDCODE else js.INS_IDCODE
        if self.state == js.TLR and before != js.TLR:
            self.pre = ins0
        if k == "cap1" and tms and before.startswith("CAPTURE-"):
            reg = "IR" if before == "CAPTURE-IR" else ("IDC" if ins0 == js.INS_IDCODE else "BYP")
            if reg == m[1]:
                self.sh, self.n = (sh0 & 1, 1) if reg == "BYP" else (sh0, n0)
                if reg == "IR" and n0 != js.IR_LEN:
                    self.sh, self.n = 0, js.IR_LEN
        if k == "upd_dr" and self.state == "UPDATE-DR":
            self.ins = m[1]
        if k == "norecap" and before == "CAPTURE-DR":
            if m[1] == "BYP" and ins0 != js.INS_IDCODE:
                self.sh, self.n = sh0 & 1, 1
            if m[1] == "IDC" and ins0 == js.INS_IDCODE and self.idr is not None:
                self.sh = self.idr
        if k == "norecap" and m[1] == "IDC" and ins0 == js.INS_IDCODE and before in ("CAPTURE-DR", "SHIFT-DR"):
            self.idr = self.sh
        if k == "exit2_shift" and before.startswith("EXIT2-") and self.state.startswith("SHIFT-"):
            self.sh = (self.sh >> 1) | ((tdi & 1) << (self.n - 1))
        if k == "pe_norx" and before == "EXIT2-IR" and ev["update_ir"] is not None:
            ev["update_ir"] = None
        if before.startswith("SHIFT-"):
            self.stay += 1
            if not self.state.startswith("SHIFT-"):
                self.stuck = self.stay == 1
        elif self.state.startswith("SHIFT-"):
            self.stay, self.stuck = 0, False
        if self.state.startswith("UPDATE-"):
            self.stuck = False
        return ev

    def drive(self):
        v = super().drive()
        if v is None and self.mut[0] == "one_norelease" and self.stuck:
            return self.sh & 1
        return v


class MDp(ss.Dp):
    def __init__(self, fz, mut):
        super().__init__(fz)
        self.mut, self.last = mut, None

    def ack(self, rnw, a):
        r = super().ack(rnw, a)
        m = self.mut
        if m[0] == "ack" and m[1:] == (rnw, a, self.wderr):
            r = "FAULT" if r == "OK" else "OK"
        if m[0] == "fault_zero" and r == "FAULT" and a == 1:
            self.req = 0
        self.last = r
        return r

    def read(self, a):
        v = super().read(a)
        m = self.mut
        if m[0] == "cs_val" and a == 1 and (self.req, self.wderr) == m[1:]:
            v ^= ss.WDATAERR
        if m[0] == "idr_clears" and a == 0:
            self.wderr = 0
        return v

    def write(self, a, data, parity_ok):
        m, k = self.mut, self.mut[0]
        if k == "dpar" and not parity_ok and a == m[1] and ss.parity32(data) == m[2] and (a != 0 or self.wderr == m[3]):
            parity_ok = True
        if not parity_ok:
            return super().write(a, data, parity_ok)
        if a == 0 and k == "ab1" and self.wderr and (data & 0x1C) == m[1]:
            self.wderr = 1 if data & ss.WDERRCLR else 0
            return True
        if a == 0 and k == "h3" and data & 0x18:
            self.wderr = 0
            return True
        if a == 0 and k == "ab0" and not self.wderr and (data & 0x1C) == m[1]:
            self.wderr = 1
            return True
        old = self.req
        r = super().write(a, data, parity_ok)
        if a == 1 and k == "cs_tr":
            bit = 1 << m[1]
            if bool(old & bit) == bool(m[2]) and bool(data & bit) == bool(m[3]):
                self.req ^= bit
        if a == 0 and k == "ab_req":
            self.req = 0
        if a == 2 and k == "sel_store":
            self.req = data & ss.CS_REQ
        return r


class MWire(ss.DpWire):
    """swd_spec.DpWire with one class handled wrongly. mut:
    ("noerr", RNW, A, F)   a request of that kind whose faults are exactly the set F (of par, stop, park) is taken
                           as a valid request (not the first request after a line reset)
    ("noerr_rst", F)       the same for a DPIDR read that is the first request after a line reset
    ("stuck", RNW, A)      a line reset does not end the protocol-error state that a wrong request of that kind began
    ("rxbit", B)           data bit B of an accepted write is 0 in the write record
    ("idle_wrap", B)       after 2**B idle cycles in a row the target takes no request until the next line reset
    ("ack", RNW, A, W)     the ACK of that request kind is the other one (OK / FAULT) while WDATAERR = W
    ("ab1", V)             ABORT written with bits 4-2 = V while WDATAERR = 1: the flag is cleared for a V without
                           WDERRCLR, kept for a V with it
    ("ab0", V)             ABORT written with bits 4-2 = V while WDATAERR = 0 sets the flag
    ("dpar", A, P, W)      a write to A whose data has parity P and whose parity bit is wrong is taken as a good
                           write (for ABORT: while WDATAERR = W)
    ("cs_val", REQ, W)     the CTRL/STAT read is wrong in bit 7 while the stored bits are REQ and WDATAERR = W
    ("cs_tr", BIT, O, N)   a CTRL/STAT write that takes BIT from O to N stores the other value
    ("fault_zero",)        a CTRL/STAT write answered FAULT clears the stored bits
    ("ab_req",)            an ABORT write clears the stored CTRL/STAT bits
    ("sel_store",)         a SELECT write stores its bits 30 and 28 as CTRL/STAT's
    ("idr_clears",)        a DPIDR read clears WDATAERR
    ("lr_wderr", E) / ("lr_req", E)   a line reset clears WDATAERR / the stored bits (E = 1: in the protocol-error
                           state, 0: while waiting for a request)
    ("lr_min", T)          a line reset needs T cycles high, not 50
    ("lr_wrap", B)         the count of cycles high wraps at 2**B
    ("no_recover",)        a line reset does not end the protocol-error state
    ("i0", K)              the Start bit is missed when it is the first bit after K (read, write, fault, disc = a
                           discarded write)
    ("fast", M)            M, only at the limit rate (SWCLK period <= 500 ns)
    the wrong chips of the blind round (docs/plans/w11/blind-c4/STATUS.txt), as the tester describes them:
    ("h2",)                the request parity is checked only on a CTRL/STAT read, Stop only on a CTRL/STAT write,
                           Park only on a DPIDR read
    ("h3",)                ABORT clears WDATAERR on bit 3 or bit 4
    ("h4",)                every line reset clears WDATAERR"""

    def __init__(self, fz):
        super().__init__(fz)
        m = fz["mut"]
        if m[0] == "fast":
            m = m[1] if fz["row"]["swclk_ns"] <= FAST else ("none",)
        self.mut = m
        self.dp = MDp(self.f, m)
        self.blind, self.err0, self.fresh, self.ekind, self.zeros, self.dead = False, False, False, None, 0, False

    def rise(self, level):
        m, k = self.mut, self.mut[0]
        if self.state != "out":
            if level and not self.ones:
                self.err0 = self.err             # the state in which a run of cycles high begins
            if k == "lr_wrap" and level and self.ones + 1 == 1 << m[1]:
                self.ones = -1
            if not level and self.ones >= ss.LR_MIN:
                if (k == "lr_min" and self.ones < m[1]) or k == "no_recover" or (k == "stuck" and self.ekind == m[1:3]):
                    self.ones = 0                # the line reset is not taken
                else:
                    self.fresh, self.dead, self.zeros = True, False, 0
                    if k == "h4":
                        self.dp.wderr = 0
                    elif k in ("lr_wderr", "lr_req") and int(self.err0) == m[1]:
                        if k == "lr_wderr":
                            self.dp.wderr = 0
                        else:
                            self.dp.req = 0
        if self.blind:
            self.blind = False
            if self.state == "idle":
                level = 0
        if k == "idle_wrap" and self.state == "idle" and not self.err:
            self.zeros = 0 if level else self.zeros + 1
            self.dead = self.dead or self.zeros >= 1 << m[1]
            if self.dead:                        # no request is taken; the cycles high are still counted
                self.ones = self.ones + 1 if level else 0
                return None
        if self.state == "req" and len(self.req) == 7 and not self.err:
            _, apndp, rnw, a2, a3, par, stop = self.req
            good = (apndp + rnw + a2 + a3) & 1
            f = frozenset(n for n, bad in (("par", par != good), ("stop", stop != 0), ("park", level != 1)) if bad)
            kind = (rnw, a2 | (a3 << 1))
            if f:
                self.ekind = kind                # the request that begins a protocol-error state
            take = False
            if k == "noerr":
                take = kind == m[1:3] and f == m[3] and not self.fresh
            elif k == "noerr_rst":
                take = kind == (1, 0) and f == m[1] and self.fresh
            elif k == "h2":
                take = {(1, 1): "par", (0, 1): "stop", (1, 0): "park"}.get(kind) not in f
            if not apndp and f and take:
                self.req[5], self.req[6], level = good, 0, 1
        st0, nw = self.state, len(self.writes)
        r = super().rise(level)
        if st0 == "req" and self.state != "req":
            self.fresh = False                   # the first request after a line reset is over
        if k == "rxbit" and len(self.writes) > nw:
            a_, d_ = self.writes[-1]
            self.writes[-1] = (a_, d_ & ~(1 << m[1]))
        if k == "i0" and self.state == "idle" and st0 != "idle":
            was = None
            if st0 == "skip":
                was = "fault" if self.dp.last == "FAULT" else "read"
            elif st0 == "wdata":
                was = "write" if len(self.writes) > nw else "disc"
            self.blind = was == m[1]
        return r


def _row(spec, line):
    return spec.parse_row(line)


def lists(repo):
    """the mandatory rows, in list order: {"jtag": [row], "swd": [row]}"""
    out = {}
    for proto, spec, name in (("jtag", js, "jtag.txt"), ("swd", ss, "swd.txt")):
        out[proto] = []
        for line in open(os.path.join(repo, "docs", "plans", "w11", "judge-c4", "lists", name)):
            t = line.split("#", 1)[0].strip()
            if t:
                out[proto].append(_row(spec, t))
    return out


def kill(proto, mut, row):
    """-> the FAIL columns of the chip for the wrong chip mut on row (rc FAIL: RuntimeError, the peer is not the
    chip's)"""
    syn, mod, model = (jsy, jj, MTap) if proto == "jtag" else (ssy, sj, MWire)
    pw, res, plan = syn.synth(row, {"model": model, "mut": mut, "row": row})
    cols, _ = mod.judge(pw, row, res, plan, None)
    fails = sorted(c for c, v in cols.items() if v[0] == "FAIL")
    if "rc" in fails or "hyg" in fails:
        raise RuntimeError(f"{row['key']} with {mut}: {fails}: {cols['rc'][1][:1]} {cols['hyg'][1][:1]}")
    return fails


def killed(c, row):
    """every wrong chip of the class is red on the row"""
    return all(kill(c["proto"], m, row) for m in c["muts"])


ST = list(js.NEXT)
SHORT = {s: s.title().replace("Run-Test/Idle", "Run-Test/Idle") for s in ST}
# ---- the rows the table names (found with --find, then written here; --check and the offline test prove each)
EDGE_ROW = {}
for _e in (("TEST-LOGIC-RESET", 0), ("RUN-TEST/IDLE", 1), ("SELECT-DR-SCAN", 0), ("CAPTURE-DR", 0),
           ("SHIFT-DR", 0), ("SHIFT-DR", 1),):
    EDGE_ROW[_e] = "J01-id"
for _e in (("TEST-LOGIC-RESET", 1), ("SELECT-IR-SCAN", 1), ("CAPTURE-DR", 1), ("UPDATE-DR", 1), ("UPDATE-IR", 1),):
    EDGE_ROW[_e] = "J06-walk"
for _e in (("RUN-TEST/IDLE", 0),):
    EDGE_ROW[_e] = "J02-pwr"
for _e in (("SELECT-DR-SCAN", 1), ("SELECT-IR-SCAN", 0), ("EXIT1-DR", 1), ("UPDATE-DR", 0), ("CAPTURE-IR", 0),
           ("SHIFT-IR", 0), ("SHIFT-IR", 1), ("EXIT1-IR", 1), ("UPDATE-IR", 0),):
    EDGE_ROW[_e] = "J03-ir"
for _e in (("EXIT1-DR", 0), ("PAUSE-DR", 0), ("PAUSE-DR", 1), ("EXIT2-DR", 0), ("EXIT2-DR", 1), ("EXIT1-IR", 0),
           ("PAUSE-IR", 0), ("PAUSE-IR", 1), ("EXIT2-IR", 0), ("EXIT2-IR", 1),):
    EDGE_ROW[_e] = "J05-pause"
for _e in (("CAPTURE-IR", 1),):
    EDGE_ROW[_e] = "J22-cap1"
FAST_EDGE_ROW = {}
for _e in (("TEST-LOGIC-RESET", 0), ("RUN-TEST/IDLE", 1), ("SELECT-DR-SCAN", 0), ("SELECT-DR-SCAN", 1),
           ("SELECT-IR-SCAN", 0), ("CAPTURE-DR", 0), ("SHIFT-DR", 0), ("SHIFT-DR", 1), ("EXIT1-DR", 0),
           ("EXIT1-DR", 1), ("PAUSE-DR", 1), ("EXIT2-DR", 0), ("UPDATE-DR", 0), ("CAPTURE-IR", 0), ("SHIFT-IR", 0),
           ("SHIFT-IR", 1), ("EXIT1-IR", 1), ("UPDATE-IR", 0),):
    FAST_EDGE_ROW[_e] = "J09-fast"
for _e in (("TEST-LOGIC-RESET", 1), ("SELECT-IR-SCAN", 1), ("CAPTURE-DR", 1), ("UPDATE-DR", 1), ("UPDATE-IR", 1),):
    FAST_EDGE_ROW[_e] = "J26-fast-walk"
for _e in (("RUN-TEST/IDLE", 0), ("CAPTURE-IR", 1),):
    FAST_EDGE_ROW[_e] = "J27-fast-cap1"
for _e in (("PAUSE-DR", 0), ("EXIT2-DR", 1), ("EXIT1-IR", 0), ("PAUSE-IR", 0), ("PAUSE-IR", 1), ("EXIT2-IR", 0),
           ("EXIT2-IR", 1),):
    FAST_EDGE_ROW[_e] = "J25-fast-pause"
RESET_ROW = {"RUN-TEST/IDLE": "J19-rst-dr-a", "SELECT-DR-SCAN": "J19-rst-dr-a", "CAPTURE-DR": "J19-rst-dr-a",
             "SHIFT-DR": "J07-rst", "EXIT1-DR": "J19-rst-dr-a", "PAUSE-DR": "J07-rst", "EXIT2-DR": "J20-rst-dr-b",
             "UPDATE-DR": "J20-rst-dr-b", "SELECT-IR-SCAN": "J20-rst-dr-b", "SHIFT-IR": "J21-rst-ir",
             "EXIT1-IR": "J21-rst-ir", "PAUSE-IR": "J21-rst-ir", "EXIT2-IR": "J21-rst-ir", "UPDATE-IR": "J21-rst-ir"}
KINDS = [(1, 0, "idr", "DPIDR read"), (1, 1, "rcs", "CTRL/STAT read"), (0, 0, "wab", "ABORT write"),
         (0, 1, "wcs", "CTRL/STAT write"), (0, 2, "wse", "SELECT write")]
FSETS = [("par",), ("stop",), ("park",), ("par", "stop"), ("par", "park"), ("stop", "park"), ("par", "stop", "park")]
PE_OLD = {("rcs", ("par",)): "S06-par", ("wcs", ("stop",)): "S07-stop", ("idr", ("park",)): "S08-park"}
PE_N = {"idr": 17, "rcs": 18, "wab": 19, "wcs": 20, "wse": 21}


def classes():
    out = []

    def add(proto, cid, rule, text, mut, *rows):
        muts = mut if isinstance(mut, list) else [mut]
        out.append({"id": cid, "proto": proto, "rule": rule, "text": text, "muts": muts, "rows": list(rows)})

    # ------------------------------------------------------------------ JTAG (PROFILE §2)
    j = "jtag"
    add(j, "J-pwr", "§2.1 Reset: power-up", "a data scan with no reset before it reads IDCODE", ("pwr",), "J02-pwr")
    for s in ST:
        if s in RESET_ROW:
            add(j, f"J-rst-{s}", "§2.1 Reset: TMS = 1 for five rises from any state; T6 (IDCODE is the instruction "
                "again)", f"five rises with TMS = 1 that begin in {s}, BYPASS loaded before", ("noreset", s),
                RESET_ROW[s])
    for x in range(16):
        what = "selects IDCODE" if x == js.INS_IDCODE else "selects the bypass register"
        for pth, tag, row in (("EXIT1-IR", "", "J17-codes-a" if x <= 6 else "J18-codes-b" if x <= 13 else "J03-ir"),
                              ("EXIT2-IR", "p", "J29-codes-pe-a" if x <= 7 else "J05-pause" if x == 14 else
                               "J30-codes-pe-b")):
            add(j, f"J-code{tag}-{x:X}", "§2.1 Instructions; T6 (Update-IR, entered from Exit1-IR or from Exit2-IR)",
                f"code {x:04b} {what} in the data scan after it; Update-IR entered from {pth}", ("code", x, pth), row)
    for s in ST:
        for t in (0, 1):
            add(j, f"J-edge-{s}-{t}", "T1 / §2.3 at the nominal rate", f"{s} with TMS = {t} goes to {js.NEXT[s][t]}",
                ("edge", s, t), EDGE_ROW[(s, t)])
    for s in ST:
        for t in (0, 1):
            add(j, f"J-fast-edge-{s}-{t}", "T1 / §2.3 at the limit rate (2 MHz)",
                f"{s} with TMS = {t} goes to {js.NEXT[s][t]}", ("fast", ("edge", s, t)),
                FAST_EDGE_ROW[(s, t)])
    for s in ST:
        for p, txt in (("lo", "low before the rise that leaves"), ("hi", "high after the rise that enters")):
            add(j, f"J-stop-{s}-{p}", "T1: after any stop of TCK", f"TCK stands {txt} {s}",
                [("miss", s, p)] + ([("stop", s, p)] if s != js.TLR else []), "J24-stops")
    for r, txt, row in (("IR", "the instruction register (0001)", "J22-cap1"),
                        ("BYP", "the bypass register (0)", "J22-cap1"), ("IDC", "IDCODE", "J22-cap1")):
        add(j, f"J-cap1-{r}", "T2: the rise that leaves Capture loads", f"Capture left with TMS = 1 loads {txt}; "
            "the scan starts after Pause", ("cap1", r), row)
    add(j, "J-recap-BYP", "T2: every Capture-DR loads", "a second bypass scan starts with 0 again", ("norecap", "BYP"),
        "J23-keep")
    add(j, "J-recap-IDC", "T2: every Capture-DR loads", "a second IDCODE scan reads IDCODE again", ("norecap", "IDC"),
        "J23-keep")
    add(j, "J-exit2", "T3: the rise that enters Shift from Exit2 does not shift; T5", "a scan paused and resumed",
        ("exit2_shift",), "J05-pause")
    add(j, "J-one", "T4: enable and release around a scan of one bit", "a data scan of one bit, then Update",
        ("one_norelease",), "J23-keep")
    for i, txt in ((js.INS_IDCODE, "a bypass scan does not make IDCODE the instruction"),
                   (js.INS_BYPASS, "an IDCODE scan does not make BYPASS the instruction")):
        add(j, f"J-keep-{i:X}", "T6: the instruction selects the register of every later data scan", txt + ": two "
            "data scans after one instruction scan", ("upd_dr", i), "J23-keep")
    add(j, "J-rx-pe", "§2.5: one IR record per entry into Update-IR", "Update-IR entered from Exit2-IR", ("pe_norx",),
        "J05-pause")
    # ------------------------------------------------------------------ SWD (PROFILE §3)
    s_ = "swd"
    for rnw, a, tag, name in KINDS:
        for f in FSETS:
            row = PE_OLD.get((tag, f)) or (f"S{PE_N[tag] + (5 if len(f) > 1 else 0)}-pe{'2' if len(f) > 1 else ''}-{tag}")
            add(s_, f"S-pe-{tag}-{'+'.join(f)}", "§3.1 Protocol error; §3.4 (no answer, nothing driven)",
                f"{name} with wrong {', '.join(f)}", ("noerr", rnw, a, frozenset(f)), row)
    for f in FSETS:
        row = "S14-ab-b" if f == ("park",) else ("S45-pe-rst" if len(f) == 1 else "S46-pe2-rst")
        add(s_, f"S-pe-rst-{'+'.join(f)}", "§3.1 Protocol error; §3.4 (no answer, nothing driven)",
            f"DPIDR read with wrong {', '.join(f)} as the first request after a line reset", ("noerr_rst", frozenset(f)),
            row)
    for rnw, a, tag, name in KINDS:
        add(s_, f"S-lr-after-{tag}", "§3.1 Protocol error: the target answers again after a line reset",
            f"line reset after a wrong {name}", ("stuck", rnw, a),
            {"rcs": "S06-par", "wcs": "S07-stop", "idr": "S08-park"}.get(tag) or f"S{PE_N[tag]}-pe-{tag}")
    ack_row = {(1, 0, 0): "S01-id", (1, 0, 1): "S04-wderr", (1, 1, 0): "S02-ctrl", (1, 1, 1): "S04-wderr",
               (0, 0, 0): "S28-ab0-a", (0, 0, 1): "S04-wderr", (0, 1, 0): "S02-ctrl", (0, 1, 1): "S05-abort",
               (0, 2, 0): "S03-sel", (0, 2, 1): "S04-wderr"}
    for rnw, a, tag, name in KINDS:
        for wd in (0, 1):
            add(s_, f"S-ack-{tag}-{wd}", "§3.3 the ACK of each access (OK; FAULT for CTRL/STAT and SELECT writes "
                "while WDATAERR = 1)", f"{name} while WDATAERR = {wd}", ("ack", rnw, a, wd), ack_row[(rnw, a, wd)])
    ab1 = {0x00: "S41-dpar", 0x04: "S05-abort", 0x08: "S04-wderr", 0x0C: "S33-cs-10e", 0x10: "S27-ab1",
           0x14: "S27-ab1", 0x18: "S34-cs-40e", 0x1C: "S05-abort"}
    ab0 = {0x00: "S31-ab0-d", 0x04: "S28-ab0-a", 0x08: "S28-ab0-a", 0x0C: "S29-ab0-b", 0x10: "S29-ab0-b",
           0x14: "S30-ab0-c", 0x18: "S30-ab0-c", 0x1C: "S31-ab0-d"}
    for v in range(0, 0x20, 4):
        add(s_, f"S-ab1-{v:02X}", "§3.3 ABORT: WDERRCLR (bit 3) clears WDATAERR, bits 2 and 4 change nothing",
            f"ABORT = 0x{v:02X} while WDATAERR = 1: the flag is {'cleared' if v & 8 else 'kept'}", ("ab1", v), ab1[v])
    for v in range(0, 0x20, 4):
        add(s_, f"S-ab0-{v:02X}", "§3.3 ABORT: WDERRCLR (bit 3) clears WDATAERR, bits 2 and 4 change nothing",
            f"ABORT = 0x{v:02X} while WDATAERR = 0: the flag stays 0", ("ab0", v), ab0[v])
    dp_row = {(1, 0, None): "S04-wderr", (1, 1, None): "S41-dpar", (2, 0, None): "S05-abort", (2, 1, None): "S39-lr-err",
              (0, 0, 0): "S33-cs-10e", (0, 1, 0): "S34-cs-40e", (0, 0, 1): "S41-dpar", (0, 1, 1): "S41-dpar"}
    for (a, p, w), row in dp_row.items():
        reg = ("ABORT", "CTRL/STAT", "SELECT")[a]
        add(s_, f"S-dpar-{reg}-{p}" + ("" if w is None else f"-{w}"), "§3.3 WDATAERR: set by a write whose data "
            "parity bit is wrong; that write is discarded", f"{reg} write, data with {'an odd' if p else 'an even'} "
            f"number of 1s, parity bit wrong" + ("" if w is None else f", WDATAERR = {w} before"), ("dpar", a, p, w), row)
    cs_row = {(0, 0): "S02-ctrl", (0x10000000, 0): "S02-ctrl", (0x40000000, 0): "S03-sel", (0x50000000, 0): "S02-ctrl",
              (0, 1): "S04-wderr", (0x10000000, 1): "S33-cs-10e", (0x40000000, 1): "S34-cs-40e",
              (0x50000000, 1): "S32-cs-flt"}
    for (req, w), row in cs_row.items():
        add(s_, f"S-csval-{req >> 28:X}-{w}", "§3.3 CTRL/STAT read: bits 30, 28 as stored, 31, 29 their mirror, bit 7 "
            "= WDATAERR, every other bit 0", f"stored bits 0x{req:08X}, WDATAERR = {w}", ("cs_val", req, w), row)
    tr_row = {(30, 0, 0): "S09-min", (30, 0, 1): "S02-ctrl", (30, 1, 0): "S02-ctrl", (30, 1, 1): "S35-cs-bits",
              (28, 0, 0): "S03-sel", (28, 0, 1): "S02-ctrl", (28, 1, 0): "S35-cs-bits", (28, 1, 1): "S02-ctrl"}
    for (b, o, n), row in tr_row.items():
        add(s_, f"S-cstr-{b}-{o}{n}", "§3.3 CTRL/STAT write: bits 30 and 28 stored", f"bit {b} written {n} while it "
            f"is {o}", ("cs_tr", b, o, n), row)
    add(s_, "S-flt-store", "§3.3 CTRL/STAT write answered FAULT: nothing stored", "FAULT while bits 30, 28 are set",
        ("fault_zero",), "S32-cs-flt")
    add(s_, "S-ab-req", "§3.3 ABORT: changes nothing but WDATAERR", "an ABORT write while bits 30, 28 are set",
        ("ab_req",), "S36-cs-ab")
    add(s_, "S-sel-req", "§3.3 SELECT: no effect", "a SELECT write while bits 30, 28 are set", ("sel_store",),
        "S03-sel")
    add(s_, "S-idr-wderr", "§3.3 WDATAERR: cleared only by ABORT.WDERRCLR", "a DPIDR read while WDATAERR = 1",
        ("idr_clears",), "S39-lr-err")
    for e, txt in ((0, "while the target waits for a request"), (1, "in the protocol-error state")):
        add(s_, f"S-lr-wderr-{e}", "§3.3 a line reset changes none of the registers", f"line reset {txt}, WDATAERR "
            "= 1", ("lr_wderr", e), "S37-lr-wderr" if not e else "S39-lr-err")
        add(s_, f"S-lr-req-{e}", "§3.3 a line reset changes none of the registers", f"line reset {txt}, bits 30, 28 "
            "set", ("lr_req", e), "S11-keep" if not e else "S20-pe-wcs")
    add(s_, "S-lr-50", "§3.1 Line reset: at least 50 cycles high, at least 2 low", "50 cycles high and 2 low after a "
        "request without an answer", ("lr_min", 51), "S40-lr-min")
    add(s_, "S-lr-100", "§3.1 Line reset: at least 50 cycles high, at least 2 low", "100 cycles high (a count that "
        "wraps at 64 misses it)", ("lr_wrap", 6), "S38-lr-len")
    add(s_, "S-lr-150", "§3.1 Line reset: at least 50 cycles high, at least 2 low", "150 cycles high (a count that "
        "wraps at 128 misses it)", ("lr_wrap", 7), "S38-lr-len")
    for kk, txt, row in (("read", "an OK read", "S09-min"), ("write", "an OK write", "S09-min"),
                         ("fault", "a FAULT", "S42-i0"), ("disc", "a discarded write", "S42-i0")):
        add(s_, f"S-i0-{kk}", "§3.4 idle cycles: any number, none included; the turnaround cycle is not a Start bit",
            f"the next Start bit is the first host bit after {txt}", ("i0", kk), row)
    add(s_, "S-idle-many", "§3.4 idle cycles: any number, none included; the turnaround cycle is not a Start bit",
        "300 idle cycles before a request", [("idle_wrap", 6), ("idle_wrap", 7), ("idle_wrap", 8)], "S47-rx-bits")
    rx_old = {2: "S05-abort", 3: "S04-wderr", 4: "S03-sel", 5: "S03-sel", 6: "S03-sel", 7: "S03-sel", 24: "S03-sel",
              28: "S02-ctrl", 30: "S02-ctrl"}
    for b in range(2, 32):
        add(s_, f"S-rx-bit-{b}", "§3.5 the write record carries the 32 data bits", f"data bit {b} = 1 in an accepted "
            "write", ("rxbit", b), rx_old.get(b, "S47-rx-bits"))
    fast = [("S-fast-read", "OK read and its release", ("i0", "read"), "S44-fast-min"),
            ("S-fast-write", "OK write stored", ("cs_tr", 28, 0, 1), "S12-fast"),
            ("S-fast-fault", "FAULT", ("ack", 0, 1, 1), "S43-fast-flt"),
            ("S-fast-disc", "discarded write sets WDATAERR", ("dpar", 1, 0, None), "S43-fast-flt"),
            ("S-fast-abort", "ABORT clears WDATAERR", ("ab1", 0x08), "S43-fast-flt"),
            ("S-fast-par", "request parity", ("noerr", 1, 1, frozenset(("par",))), "S12-fast"),
            ("S-fast-stop", "Stop", ("noerr", 1, 0, frozenset(("stop",))), "S44-fast-min"),
            ("S-fast-park", "Park (with another fault: S22-S26)", ("noerr", 1, 0, frozenset(("stop", "park"))),
             "S22-pe2-idr"),
            ("S-fast-lr", "line reset of 50 cycles", ("lr_min", 51), "S44-fast-min")]
    for cid, txt, mut, row in fast:
        add(s_, cid, "§1 Rates: the limit rate (2 MHz)", txt + " at 2 MHz", ("fast", mut), row)
    return out


INEXPRESSIBLE = [      # (protocol, rule, class, why no row can show it); PROFILE §5 names each
    ("swd", "§3.3", "a request with APnDP = 1 (an access port)", "REG is DPIDR, CTRLSTAT, SELECT or ABORT"),
    ("swd", "§3.3", "a RDBUFF read (A[3:2] = 11)", "REG"),
    ("swd", "§3.3", "a RESEND read (A[3:2] = 10)", "REG"),
    ("swd", "§3.3", "a write with A[3:2] = 11", "REG"),
    ("swd", "§3.3", "ABORT written with bit 0 (DAPABORT) or bit 1 set", "the write mask of ABORT"),
    ("swd", "§3.3", "SELECT written with bits 3-0 (DPBANKSEL) not 0; CTRL/STAT written with a bit other than 30, 28",
     "the write masks of SELECT and CTRLSTAT"),
    ("swd", "§3.1", "a request before the first line reset", "the first step of a row is lr"),
    ("swd", "§3.1", "fewer than 50 cycles high, or fewer than 2 low after them", "lr:N:Z needs N >= 50 and Z >= 2"),
    ("swd", "§3.4, §3.8", "1 to 7 idle cycles before a Start bit", "idle counts are 0 or at least 8 (the third-party "
     "decoder)"),
    ("swd", "§3.4", "a valid request in the protocol-error state", "after a request without an answer only lr may "
     "follow"),
    ("swd", "§3.4", "a line reset that begins inside a transaction", "lr is a step of its own"),
    ("jtag", "T1, §2.6", "TMS or TDI changing anywhere but at a TCK fall; a TCK phase shorter than half the row's "
     "period", "the probe sets both lines at the fall and only lengthens a phase"),
]
OPTIONAL_ONLY = [      # expressible, but outside the mandatory scope of PROFILE §2.4 (Q-C4-7): optional rows
    ("jtag", "§2.4", "an instruction scan of more than 4 bits, an IDCODE scan of more than 32 bits", "J13-opt-thru"),
    ("jtag", "§2.1 Reset", "five rises with TMS = 1 from Shift-IR after fewer than 3 shifts (Update-IR sees a "
     "part-shifted register)", "J14-opt-irrst"),
    ("jtag", "§2.1 Reset", "five rises with TMS = 1 from Capture-IR (a 0-bit instruction scan: Update-IR sees 0001)",
     "J28-opt-rstcap"),
]
EVERY_ROW = [          # rules that do not divide the inputs: every row, or every scan / answer, shows them
    ("jtag", "§2.1 values; T2", "Capture-IR loads 0001, Capture-DR loads 0 or 0xA5C39001", "bits, sig: every scan of "
     "every row"),
    ("jtag", "T3, T4", "one shift per rise in Shift, TDO enabled for exactly the stay in Shift", "bits, sig, drv: every "
     "scan; drv over the whole dump (§2.9)"),
    ("jtag", "T7", "every TDO drive change while TCK is low, 4 ns before the next rise", "tim: every drive change of "
     "every row"),
    ("jtag", "§2.5", "one IR record per Update-IR, nothing else", "rx: every row (the popped words are compared whole)"),
    ("swd", "§3.3 DPIDR; §3.1 ACK, parity", "DPIDR = 0x5A311001; ACK and data parity as the table says", "bits, sig: "
     "every answer of every row"),
    ("swd", "§3.4 timing", "every SWDIO drive change while SWCLK is high", "tim: every drive change of every row"),
    ("swd", "§3.4 drive", "the target drives only its answers", "drv over the whole dump (§3.10)"),
    ("swd", "§3.5", "one write record per accepted write, nothing else", "rx: every row (the popped words are compared "
     "whole)"),
    ("both", "§1", "the other pads quiet; hygiene; one plan, no push", "drv, hyg: every row"),
]


def mut_text(m):
    if m[0] == "fast":
        return mut_text(m[1]) + " at 2 MHz only"

    def one(x):
        if isinstance(x, frozenset):
            return "+".join(sorted(x))
        return f"0x{x:X}" if isinstance(x, int) and x > 9 else str(x)
    a = ", ".join(one(x) for x in m[1:])
    return f"{m[0]}({a})" if a else m[0]


def render(ba, ls):
    """COVERAGE.md"""
    n = len(ba)
    nb = sum(1 for _, o, _ in ba if o is None)
    na = sum(1 for c, _, named in ba if named != c["rows"] or not named)
    rules = []
    for c, _, _ in ba:
        if (c["proto"], c["rule"]) not in rules:
            rules.append((c["proto"], c["rule"]))
    o = ["# W11-JUDGE-C4: coverage of the contract by the mandatory rows (fix 1, 2026-12-22)", "",
         "Written by `test/judges/tc_c4/c4cov.py --md` (do not edit by hand; the class table is `c4cov.classes()`). "
         "The contract is `PROFILE.md` §2 (JTAG TAP) and §3 (SWD target).", "",
         "", "",
         "A **class** is one of the cases into which a rule of the contract divides what the peer can send. For every "
         "class the table names a mandatory row that puts the class on the wire, and a **wrong chip**: the ideal "
         "device of the judge's specification model with exactly this class handled wrongly (`c4cov.MTap`, "
         "`c4cov.MWire`; written from the rule, not from any firmware). The last column is what the judge says about "
         "that wrong chip on the named row (the columns that are FAIL, without `sig`, which needs sigrok; `rc` and "
         "`hyg` stay PASS). `tests/test_tc_c4.py` (`t_coverage_*`) proves every line of the table in every offline "
         "run. \"Before\" is the first of the r1 rows (J01-J12, S01-S14) on which the same wrong chip is red; `-` "
         "means that the wrong chip passed every mandatory row before fix 1.", "",
         "## Totals", "",
         f"- Rules that divide the inputs: {len(rules)} ({sum(1 for p, _ in rules if p == 'jtag')} JTAG, "
         f"{sum(1 for p, _ in rules if p == 'swd')} SWD). Classes: {n} "
         f"({sum(1 for c, _, _ in ba if c['proto'] == 'jtag')} JTAG, {sum(1 for c, _, _ in ba if c['proto'] == 'swd')} "
         "SWD).",
         f"- Classes without a mandatory row before fix 1: {nb}. After: {na}.",
         f"- Classes the row grammar cannot express: {len(INEXPRESSIBLE)} (last table; PROFILE §5). Classes outside the "
         f"mandatory scope of PROFILE §2.4, with optional rows: {len(OPTIONAL_ONLY)}.",
         f"- Mandatory rows: {len(ls['jtag'])} JTAG ({OLD_J} of r1 + {len(ls['jtag']) - OLD_J}), {len(ls['swd'])} SWD "
         f"({OLD_S} of r1 + {len(ls['swd']) - OLD_S}).", ""]
    for proto, title in (("jtag", "JTAG TAP (PROFILE §2)"), ("swd", "SWD target (PROFILE §3)")):
        o += [f"## {title}", "", "| Rule | Class | Row | Before | Wrong chip: red columns on the row |", "|---|---|---|---|---|"]
        for c, old, named in ba:
            if c["proto"] != proto:
                continue
            by = {r["key"]: r for r in ls[proto]}
            shows = "; ".join(f"`{mut_text(m)}`: {', '.join(kill(proto, m, by[c['rows'][0]])) or 'NOT RED'}"
                              for m in c["muts"]) if c["rows"] else "NO ROW"
            o.append(f"| {c['rule']} | {c['text']} | {', '.join(c['rows']) or 'NONE'} | {old or '-'} | {shows} |")
        o.append("")
    o += ["## Rules that do not divide the inputs", "", "| Protocol | Rule | What must hold | Where it is judged |",
          "|---|---|---|---|"]
    o += [f"| {p} | {r} | {t} | {w} |" for p, r, t, w in EVERY_ROW]
    o += ["", "## Outside the mandatory scope (PROFILE §2.4, Q-C4-7): optional rows", "",
          "| Protocol | Rule | Class | Optional row |", "|---|---|---|---|"]
    o += [f"| {p} | {r} | {t} | {w} |" for p, r, t, w in OPTIONAL_ONLY]
    o += ["", "## Classes the row grammar cannot express (PROFILE §5)", "", "| Protocol | Rule | Class | Why |",
          "|---|---|---|---|"]
    o += [f"| {p} | {r} | {t} | {w} |" for p, r, t, w in INEXPRESSIBLE]
    o += ["", "## The wrong chips", "", "JTAG (`c4cov.MTap`):", "", "```"]
    o += [x[4:] if x.startswith("    ") else x for x in MTap.__doc__.split("\n")[1:]]
    o += ["```", "", "SWD (`c4cov.MWire`):", "", "```"]
    o += [x[4:] if x.startswith("    ") else x for x in MWire.__doc__.split("\n")[1:]]
    o += ["```"]
    return "\n".join(o)


def before_after(repo, only=None):
    """per class: (class, the first row of r1 on which the wrong chip is red, the rows the table names on which it
    is red)"""
    ls = lists(repo)
    res = []
    for c in classes():
        if only and only not in c["id"]:
            continue
        rows = ls[c["proto"]]
        old = rows[:OLD_J if c["proto"] == "jtag" else OLD_S]
        first_old = next((r["key"] for r in old if killed(c, r)), None)
        by_key = {r["key"]: r for r in rows}
        named = [k for k in c["rows"] if k in by_key and killed(c, by_key[k])]
        res.append((c, first_old, named))
    return res


def main(argv):
    if len(argv) != 3 or argv[1] not in ("--find", "--check", "--md"):
        sys.exit("usage: c4cov.py --find REPO | --check REPO | --md REPO")
    repo = argv[2]
    if argv[1] == "--find":
        ls = lists(repo)
        for c in classes():
            hits = [r["key"] for r in ls[c["proto"]] if killed(c, r)]
            print(c["id"], " ".join(hits) or "NONE")
        return
    ba = before_after(repo)
    if argv[1] == "--check":
        bad = 0
        for c, old, named in ba:
            ok = bool(c["rows"]) and named == c["rows"]
            bad += not ok
            print(f"COV {'ok' if ok else 'wrong'} {c['id']}: before={old or '-'} named={','.join(c['rows']) or '-'} "
                  f"red_on={','.join(named) or '-'}")
        rules = {(c["proto"], c["rule"]) for c, _, _ in ba}
        print(f"COVERAGE SUMMARY rules={len(rules)} classes={len(ba)} "
              f"without_row_before={sum(1 for _, o, _ in ba if o is None)} "
              f"without_row_after={sum(1 for c, _, n in ba if not n or n != c['rows'])} "
              f"inexpressible={len(INEXPRESSIBLE)} optional_only={len(OPTIONAL_ONLY)} wrong={bad}")
        sys.exit(1 if bad else 0)
    print(render(ba, lists(repo)))


if __name__ == "__main__":
    main(sys.argv)
