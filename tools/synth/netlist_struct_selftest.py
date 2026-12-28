"""Self-test of check_netlist_struct.py (docs/plans/w7-f7/CONTRACT.md section 5; W7-F7, 2026-12-15).

Builds from the checker's own tables a small liberty, a flat RTL in the generator's always-block form and a matching
yosys JSON gate netlist (one flop per register bit, the product's register names and the tables' widths), checks that
the good case passes, and plants one fault per case; each case names the exact set of checks that must report
problems (no more, no fewer). Run: check_netlist_struct.py --selftest (exit 0 all cases as expected, 1 otherwise).
W7-F7F (ruling W7-214, contract A5): flops with Q_N, the OP bus formed as hw/README.md 23.4 forms it, cases for the
hif_pop_now / hif_pop_core gate, and LOG_CASES run through the command line with a synthesis-log excerpt (FSM count).
Only the Python standard library is used."""
import contextlib
import copy
import io
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import check_netlist_struct as C  # noqa: E402
import check_reset_tree as CRT    # noqa: E402

LIB = """library (st) {
  cell (BUF) { pin (A) { direction : input; } pin (X) { direction : output; function : "A"; } }
  cell (INV) { pin (A) { direction : input; } pin (Y) { direction : output; function : "!A"; } }
  cell (AND2) { pin (A) { direction : input; } pin (B) { direction : input; } pin (X) { direction : output; function : "A&B"; } }
  cell (OR2) { pin (A) { direction : input; } pin (B) { direction : input; } pin (X) { direction : output; function : "A|B"; } }
  cell (XOR2) { pin (A) { direction : input; } pin (B) { direction : input; } pin (X) { direction : output; function : "A^B"; } }
  cell (TIEHI) { pin (L_HI) { direction : output; function : "1"; } }
  cell (TIELO) { pin (L_LO) { direction : output; function : "0"; } }
  cell (DFRBP) { pin (CLK) { direction : input; } pin (D) { direction : input; } pin (RESET_B) { direction : input; }
    pin (Q) { direction : output; function : "IQ"; } ff (IQ,IQN) { clear : "!RESET_B"; clocked_on : "CLK"; next_state : "D"; } }
  cell (DFSBP) { pin (CLK) { direction : input; } pin (D) { direction : input; } pin (SET_B) { direction : input; }
    pin (Q) { direction : output; function : "IQ"; } ff (IQ,IQN) { preset : "!SET_B"; clocked_on : "CLK"; next_state : "D"; } }
  cell (DLHQ) { pin (GATE) { direction : input; } pin (D) { direction : input; }
    pin (Q) { direction : output; function : "IQ"; } latch (IQ,IQN) { enable : "GATE"; data_in : "D"; } }
  cell (DFRBPN) { pin (CLK) { direction : input; } pin (D) { direction : input; } pin (RESET_B) { direction : input; }
    pin (Q) { direction : output; function : "IQ"; } pin (Q_N) { direction : output; function : "IQN"; }
    ff (IQ,IQN) { clear : "!RESET_B"; clocked_on : "CLK"; next_state : "D"; } }
  cell (SDFBBPN) { pin (CLK) { direction : input; } pin (D) { direction : input; } pin (SCD) { direction : input; }
    pin (SCE) { direction : input; } pin (RESET_B) { direction : input; } pin (SET_B) { direction : input; }
    pin (Q) { direction : output; function : "IQ"; } pin (Q_N) { direction : output; function : "IQN"; }
    ff (IQ,IQN) { clear : "!RESET_B"; preset : "!SET_B"; clocked_on : "CLK"; next_state : "(SCE&SCD)|(!SCE&D)"; } }
}
"""
MACRO = "RM_SELFTEST_SRAM"
MACRO_PINS = {"A_CLK": "input", "A_MEN": "input", "A_WEN": "input", "A_REN": "input", "A_ADDR": "input",
              "A_DIN": "input", "A_DOUT": "output"}
OUT = {"A": "X", "B": "X"}


def registers():
    """name -> width: every register the checker's tables name"""
    regs = {"u_reset_sync$rs_meta": 1, C.RST_SYNC_REG: 1, "chip_sync1": 13, "chip_sync2": 13}
    for n in range(C.N_CORES):
        p = f"u_boundary$core{n}_"
        for s, w in C.B1_SET.items():
            regs[p + s] = w
        for names in C.EXC.values():
            for s, w in names.items():
                regs[p + s] = w
        if n == 0:
            for s, w in C.EXC6.items():
                regs[p + s] = w
        for s in C.NOT_ENGINE:
            regs[p + s] = 4 if s == "out" else 1
        regs[p + "cfg_0x00"] = 8
    for s in C.H2_GROUP:
        regs["u_host_if$" + s] = 1
    # the OP registers with the product's widths (hw/README.md 23.3, 23.4): the bus is formed from their bits (W7-F7F)
    regs.update({"u_host_if$hif_op_type": 3, "u_host_if$hif_op_addr": 10, "u_host_if$hif_op_data": 16,
                 "u_host_if$hif_pop_core": 2})
    for r in C.T6P_NAMED:
        regs.setdefault(r, 1)
    for r in C.STAGES:
        regs[r] = 8
    regs["u_boundary$chip_osel_uio_0"] = 1
    regs["u_boundary$chip_osel_uo_0"] = 1
    return regs


class Design:
    """the good design; the fault functions edit it before netlist() / rtl() are taken"""

    def __init__(self):
        self.regs = registers()
        self.extra_rtl = {}            # register -> width, in the RTL only
        self.nb = 2
        self.cells, self.names = {}, {}
        self.ports = {"clk": ("input", 1), "rst_n": ("input", 1), "ena": ("input", 1), "ui_in": ("input", 8),
                      "uio_in": ("input", 8), "uo_out": ("output", 8), "uio_out": ("output", 8), "uio_oe": ("output", 8)}
        self.pbits = {p: [self.new() for _ in range(w)] for p, (d, w) in self.ports.items() if d == "input"}
        self.q, self.flop = {}, {}     # (reg, i) -> Q bit / flop cell
        self.k = 0
        hi = self.gate("TIEHI", {}, "L_HI")
        clk, rst = self.pbits["clk"][0], self.pbits["rst_n"][0]
        # reset synchroniser (check_reset_tree R2 shape)
        mq = self.new()
        self.cells["rsm"] = {"type": "DFRBP", "connections": {"CLK": [clk], "D": [hi], "RESET_B": [rst], "Q": [mq]}}
        self.names["core.u_reset_sync$rs_meta"] = [mq]
        self.rsq = self.new()
        self.cells["rss"] = {"type": "DFRBP", "connections": {"CLK": [clk], "D": [mq], "RESET_B": [rst], "Q": [self.rsq]}}
        self.names["core." + C.RST_SYNC_REG] = [self.rsq]
        self.q[("u_reset_sync$rs_meta", 0)], self.q[(C.RST_SYNC_REG, 0)] = mq, self.rsq
        self.flop[("u_reset_sync$rs_meta", 0)], self.flop[(C.RST_SYNC_REG, 0)] = "rsm", "rss"
        for r, w in self.regs.items():
            if r.startswith("u_reset_sync$"):
                continue
            qs = [self.new() for _ in range(w)]
            self.names["core." + r] = qs
            for i in range(w):
                self.q[(r, i)] = qs[i]
                f = f"ff{self.k}"
                self.k += 1
                self.cells[f] = {"type": "DFRBP", "connections": {"CLK": [clk], "D": [None], "RESET_B": [self.rsq], "Q": [qs[i]]}}
                self.flop[(r, i)] = f
        # boundary macros, fed by a boundary register, clocked by clk
        self.dout = []
        for m in C.BOUNDARY_MACROS:
            d = self.new()
            self.dout.append(d)
            con = {p: [self.q[("u_boundary$core0_out", 0)]] for p, dr in MACRO_PINS.items() if dr == "input"}
            con["A_CLK"], con["A_DOUT"] = [clk], [d]
            self.cells["core." + m] = {"type": MACRO, "port_directions": dict(MACRO_PINS), "connections": con}
        # D logic: D = AND(rst_sync, x)
        src = [self.q[("chip_sync2", i)] for i in range(13)]
        # the OP bus of hw/README.md 23.4: op_valid = pop_now | op_valid; op_type[2] = pop_now | op_type[2];
        # op_addr[9:8] = (pop_now ? pop_core : 0) | op_addr[9:8]; op_data = op_data
        pn = self.q[("u_host_if$hif_pop_now", 0)]
        opv = self.gate("OR2", {"A": pn, "B": self.q[("u_host_if$hif_op_valid", 0)]})
        opt2 = self.gate("OR2", {"A": pn, "B": self.q[("u_host_if$hif_op_type", 2)]})
        opa = [self.gate("OR2", {"A": self.gate("AND2", {"A": pn, "B": self.q[("u_host_if$hif_pop_core", i)]}),
                                 "B": self.q[("u_host_if$hif_op_addr", 8 + i)]}) for i in (0, 1)]
        src += [opv, opt2] + opa + [self.q[("u_host_if$hif_op_data", 0)]] + self.dout
        bnd = [(r, i) for r in self.regs for i in range(self.regs[r]) if C.block_of(r) == "u_boundary"]
        feed = {}
        for j, s in enumerate(src):
            feed[bnd[j]] = s
        inputs = [(p, k) for p in ("ui_in", "uio_in") for k in range(8)]
        stage1 = [("chip_sync1", i) for i in range(13)] + [("u_host_if$hif_sck1", 0), ("u_host_if$hif_cs1_cpl", 0),
                                                           ("u_host_if$hif_mosi1", 0)]
        for (r, i), f in self.flop.items():
            if r.startswith("u_reset_sync$"):
                continue
            if (r, i) in stage1:
                p, k = inputs[stage1.index((r, i))]
                x = self.pbits[p][k]
            elif r == "chip_sync2":
                x = self.q[("chip_sync1", i)]
            elif (r, i) in feed:
                x = self.gate("XOR2", {"A": self.q[(r, i)], "B": feed[(r, i)]})
            else:
                x = self.gate("INV", {"A": self.q[(r, i)]}, "Y")
            self.set_d(r, i, self.gate("AND2", {"A": self.rsq, "B": x}))
        # pads
        self.pad = {}
        for k in range(8):
            self.pad[("uo_out", k)] = self.gate("OR2", {"A": self.q[("u_boundary$core0_out", k % 4)], "B": self.q[("chip_sync2", k)]})
            self.pad[("uio_out", k)] = self.gate("OR2", {"A": self.q[("u_boundary$chip_osel_uio_0", 0)], "B": self.q[("chip_sync2", k + 5)]})
            self.pad[("uio_oe", k)] = self.gate("BUF", {"A": self.q[("u_boundary$chip_osel_uo_0", 0)]})
        self.fsm = []

    def new(self):
        self.nb += 1
        return self.nb

    def gate(self, t, ins, out="X"):
        o = self.new()
        c = {p: [b] for p, b in ins.items()}
        c[out] = [o]
        self.cells[f"g{o}"] = {"type": t, "connections": c}
        return o

    def set_d(self, r, i, b):
        self.cells[self.flop[(r, i)]]["connections"]["D"] = [b]

    def d(self, r, i):
        return self.cells[self.flop[(r, i)]]["connections"]["D"][0]

    def d_cell(self, r, i):
        """the cell that drives the D of r[i]"""
        b = self.d(r, i)
        return next(cn for cn, c in self.cells.items() if any(v == [b] for p, v in c["connections"].items() if p in ("X", "Y")))

    def add_flop(self, name, d, names=True):
        """a new flop with D = AND(rst_sync, d); its Q named `name` (None: nameless)"""
        q = self.new()
        f = f"ff{self.k}"
        self.k += 1
        self.cells[f] = {"type": "DFRBP", "connections": {"CLK": self.pbits["clk"], "D": [self.gate("AND2", {"A": self.rsq, "B": d})],
                                                          "RESET_B": [self.rsq], "Q": [q]}}
        if name:
            self.names[name] = [q]
        return f, q

    def netlist(self):
        ports = {}
        for p, (d, w) in self.ports.items():
            ports[p] = {"direction": d, "bits": self.pbits[p] if d == "input" else [self.pad[(p, k)] for k in range(w)]}
        nn = {n: {"hide_name": 0, "bits": b, "attributes": {}} for n, b in self.names.items()}
        return {"modules": {"tt_um_hgdfub_protoemu": {"ports": ports, "cells": copy.deepcopy(self.cells), "netnames": nn},
                            MACRO: {"ports": {p: {"direction": d, "bits": [2]} for p, d in MACRO_PINS.items()}, "cells": {},
                                    "netnames": {}}}}

    def rtl(self):
        L = ["module protoemu_chip (clk, rst_n, ui_in, uio_in, uo_out, uio_out, uio_oe);",
             "    input clk;", "    input rst_n;", "    input [7:0] ui_in;", "    input [7:0] uio_in;",
             "    output [7:0] uo_out;", "    output [7:0] uio_out;", "    output [7:0] uio_oe;",
             "    wire gnd;", "    wire vdd;", "    assign gnd = 1'b0;", "    assign vdd = 1'b1;"]
        k = 0
        regs = dict(self.regs)
        regs.update(self.extra_rtl)
        for r, w in regs.items():
            rng = f"[{w - 1}:0] " if w > 1 else ""
            L.append(f"    reg {rng}{r};")
            if r.startswith("u_reset_sync$"):
                d = "vdd" if r.endswith("rs_meta") else "u_reset_sync$rs_meta"
                L += ["    always @(posedge clk or negedge rst_n) begin", "        if (rst_n == 0)",
                      f"            {r} <= gnd;", "        else", f"            {r} <= {d};", "    end"]
                continue
            L += [f"    wire {rng}_z{k};", f"    assign _z{k} = {w}'b0;", f"    wire {rng}_d{k};",
                  f"    assign _d{k} = ~ {r};",
                  f"    always @(posedge clk or negedge {C.RST_SYNC_REG}) begin", f"        if ({C.RST_SYNC_REG} == 0)",
                  f"            {r} <= _z{k};", "        else", f"            {r} <= _d{k};", "    end"]
            k += 1
        L += ["    wire [8:0] _sa;", "    assign _sa = u_boundary$core0_cfg_0x00 + 9'd0;", "endmodule", ""]
        return "\n".join(L)


def hif_text(edit=None):
    t = {n: (g, n.upper()) for n, g in C.H2_GROUP.items()}
    if edit:
        t.update(edit)
    return "TABLE = " + repr(t) + "\n"


def engine_text(move=None):
    cl = [("B1", list(C.B1_SET))] + [(c, list(C.EXC[c])) for c in "1234"]
    if move:
        s, frm, to = move
        cl = [(c, [x for x in v if x != s] + ([s] if c == to else [])) for c, v in cl]
    body = "\n  ; ".join(f'( "{c}", [ ' + "; ".join(f'"{x}"' for x in v) + " ] )" for c, v in cl)
    return "(* selftest *)\nlet classes =\n  [ " + body + "\n  ]\n;;\n"


# ---------------------------------------------------------------- planted faults

def f_t3_snap_wen(d):
    m = d.cells["core.prog_sram_0"]["connections"]
    m["A_WEN"] = [d.gate("AND2", {"A": m["A_WEN"][0], "B": d.q[("u_host_if$hif_snap", 0)]})]


def f_t3_err_to_boundary(d):
    r, i = "u_boundary$core1_crc_r", 3
    d.set_d(r, i, d.gate("OR2", {"A": d.d(r, i), "B": d.q[("u_host_if$hif_err", 0)]}))


def f_t3_ui_to_boundary(d):
    r, i = "u_boundary$core0_hb", 0
    d.set_d(r, i, d.gate("OR2", {"A": d.d(r, i), "B": d.pbits["ui_in"][2]}))


def f_rc_uio_to_sync2(d):
    d.set_d("chip_sync2", 0, d.gate("OR2", {"A": d.d("chip_sync2", 0), "B": d.pbits["uio_in"][3]}))


def f_rc_uio_to_sck_s(d):
    r = "u_host_if$hif_sck_s"
    d.set_d(r, 0, d.gate("OR2", {"A": d.d(r, 0), "B": d.pbits["uio_in"][5]}))


def f_rc_ui_to_pad(d):
    d.pad[("uo_out", 1)] = d.gate("OR2", {"A": d.pad[("uo_out", 1)], "B": d.pbits["ui_in"][2]})


def f_pin034_stage_to_pad(d):
    d.pad[("uo_out", 0)] = d.gate("OR2", {"A": d.pad[("uo_out", 0)], "B": d.q[("u_boundary$chip_rbv1", 0)]})


def f_pin034_stage_copy(d):
    d.extra_rtl["u_boundary$chip_rbcopy"] = 1
    f, q = d.add_flop("core.u_boundary$chip_rbcopy", d.q[("chip_sync2", 0)])
    d.cells[f]["connections"]["D"] = [d.d("u_boundary$chip_rbe2", 0)]
    d.pad[("uio_out", 2)] = d.gate("OR2", {"A": d.pad[("uio_out", 2)], "B": q})


def f_h2_new_register(d):
    d.extra_rtl["u_host_if$hif_new"] = 1
    d.add_flop("core.u_host_if$hif_new", d.q[("u_host_if$hif_err", 0)])


def f_h2_new_register_rtl_only(d):
    """a host_if register in the RTL that no flop carries (only 4.2 (a) sees it)"""
    d.extra_rtl["u_host_if$hif_new2"] = 1


def f_b1_added_rtl_only(d):
    """a core register outside the table, in the RTL only (only 4.1 (a) sees it)"""
    d.extra_rtl["u_boundary$core2_zzz"] = 2


def f_b1_removed(d):
    r = "u_boundary$core1_crc_r"
    del d.names["core." + r]
    d.names["core.u_boundary$core1_crc_rgone"] = [d.q[(r, i)] for i in range(16)]


def f_b1_deleted(d):
    r = "u_boundary$core2_pidreg"
    for i in range(8):
        del d.cells[d.flop[(r, i)]]
    del d.names["core." + r]
    for c in d.cells.values():
        for p, bits in c["connections"].items():
            c["connections"][p] = ["0" if b in [d.q[(r, i)] for i in range(8)] else b for b in bits]


def f_b1_added_rtl(d):
    d.extra_rtl["u_boundary$core0_zzz"] = 1
    d.add_flop("core.u_boundary$core0_zzz", d.q[("chip_sync2", 1)])


def f_b1_added_name(d):
    """a second name, an unknown core0_ register, on the Q of a core0 flop (contract 4.1 (c))"""
    d.names["core.u_boundary$core0_zzz"] = [d.q[("u_boundary$core0_hb", 5)]]


def f_attr_unknown_name(d):
    """a new flop whose only name is an unknown core1_ register: unattributed, so 4.1 (c) does not see it"""
    d.add_flop("core.u_boundary$core1_extra", d.q[("chip_sync2", 1)])


def f_t6p_clear_const(d):
    d.cells[d.flop[("u_recorder$rec_q", 0)]]["connections"]["RESET_B"] = ["1"]


def f_t6p_no_rc(d):
    r = "u_trace$trc_k"
    d.set_d(r, 0, d.gate("INV", {"A": d.q[(r, 0)]}, "Y"))


def f_attr_nameless(d):
    d.add_flop(None, d.q[("u_recorder$rec_q", 0)])


def f_attr_latch(d):
    d.cells["lat"] = {"type": "DLHQ", "connections": {"GATE": [d.rsq], "D": [d.rsq], "Q": [d.new()]}}


def f_attr_unmapped(d):
    d.cells["ym"] = {"type": "$and", "connections": {"A": [d.rsq], "B": [d.rsq], "Y": [d.new()]}}


def _fsm_loop(d, regs):
    """a nameless flop in a loop with the flops of each register in regs (yosys's one-hot re-encoding)"""
    x = d.q[(regs[0], 0)]
    for r in regs[1:]:
        x = d.gate("OR2", {"A": x, "B": d.q[(r, 0)]})
    f, q = d.add_flop(None, x)
    for r in regs:
        d.set_d(r, 0, d.gate("OR2", {"A": d.d(r, 0), "B": q}))
    return f


def f_fsm_good(d):
    d.fsm = ["u_boundary$core0_tx_ph"]
    _fsm_loop(d, ["u_boundary$core0_tx_ph"])


def f_fsm_two(d):
    d.fsm = ["u_boundary$core0_tx_ph", "u_boundary$core0_rx_ph"]
    _fsm_loop(d, ["u_boundary$core0_tx_ph", "u_boundary$core0_rx_ph"])


def f_fsm_not_given(d):
    _fsm_loop(d, ["u_boundary$core0_tx_ph"])


def f_fsm_too_many(d):
    d.fsm = ["u_boundary$core0_rx_ph"]
    for _ in range(5):   # 2 bits + 4 states = 6 flops allowed; 2 + 5 = 7
        _fsm_loop(d, ["u_boundary$core0_rx_ph"])


def f_rtl_no_mosi_p_flop(d):
    """the hif_o7 case of the committed view: an RTL register with no flop in the netlist"""
    r = "u_host_if$hif_mosi_p"
    del d.cells[d.flop[(r, 0)]]
    del d.names["core." + r]


# ---- W7-F7F (ruling W7-214, 2026-12-15): blind cases T3-qn, T3-qn2, A1-popnow-wen, A2-loop1, A2-cap3, T3-zconst

def _with_qn(d, r, i, scan=False):
    """the flop of r[i] becomes a type with a Q_N output (DFRBPN; with scan=True SDFBBPN, SET_B tied high and SCE,
    SCD tied low, as the blind case T3-qn); returns the new Q_N bit"""
    c = d.cells[d.flop[(r, i)]]
    qn = d.new()
    c["connections"]["Q_N"] = [qn]
    c["type"] = "DFRBPN"
    if scan:
        c["type"] = "SDFBBPN"
        c["connections"]["SET_B"] = [d.gate("TIEHI", {}, "L_HI")]
        lo = d.gate("TIELO", {}, "L_LO")
        c["connections"]["SCE"], c["connections"]["SCD"] = [lo], [lo]
    return qn


def f_t3_qn_scan(d):
    """blind T3-qn: hif_snap's flop (a scan type with Q_N) reaches a boundary flop's D through Q_N"""
    qn = _with_qn(d, "u_host_if$hif_snap", 0, scan=True)
    r, i = "u_boundary$core0_x", 0
    d.set_d(r, i, d.gate("XOR2", {"A": d.d(r, i), "B": qn}))


def f_t3_qn_plain(d):
    """blind T3-qn2: the same through the Q_N of a plain flop with Q_N"""
    qn = _with_qn(d, "u_host_if$hif_snap", 0)
    r, i = "u_boundary$core0_y", 0
    d.set_d(r, i, d.gate("XOR2", {"A": d.d(r, i), "B": qn}))


def f_qn_unused(d):
    """green control (blind G-qnunused): a recorder flop with an unread Q_N"""
    _with_qn(d, "u_recorder$rec_q", 0)


def f_pin034_stage_qn(d):
    """blind PIN-qn: a readback stage's Q_N into a pad driver"""
    qn = _with_qn(d, "u_boundary$chip_rbv2", 3)
    d.pad[("uo_out", 1)] = d.gate("OR2", {"A": d.pad[("uo_out", 1)], "B": qn})


def f_a1_popnow_wen(d):
    """blind A1-popnow-wen: hif_pop_now ORed into a program SRAM's write enable"""
    m = d.cells["core.prog_sram_0"]["connections"]
    m["A_WEN"] = [d.gate("OR2", {"A": m["A_WEN"][0], "B": d.q[("u_host_if$hif_pop_now", 0)]})]


def f_a1_popcore_ungated(d):
    """hif_pop_core ORed into the OP address without the hif_pop_now gate (a stale core index on every OP)"""
    r, i = "u_boundary$core1_x", 0
    d.set_d(r, i, d.gate("OR2", {"A": d.d(r, i), "B": d.q[("u_host_if$hif_pop_core", 1)]}))


def f_a1_popnow_other_partner(d):
    """hif_pop_now gated only with hif_op_data[0], which is not one of its 23.4 partners"""
    r, i = "u_boundary$core2_x", 0
    g = d.gate("AND2", {"A": d.q[("u_host_if$hif_pop_now", 0)], "B": d.q[("u_host_if$hif_op_data", 0)]})
    d.set_d(r, i, d.gate("XOR2", {"A": d.d(r, i), "B": g}))


def f_a1_popnow_type_bit0(d):
    """hif_pop_now gated only with hif_op_type[0]: 23.4 ORs it into op_type[2], not into bit 0"""
    r, i = "u_boundary$core1_y", 0
    g = d.gate("AND2", {"A": d.q[("u_host_if$hif_pop_now", 0)], "B": d.q[("u_host_if$hif_op_type", 0)]})
    d.set_d(r, i, d.gate("XOR2", {"A": d.d(r, i), "B": g}))


def f_a1_partner_behind_gate(d):
    """hif_pop_now gated with AND(op_valid, op_data[1]): the partner's root is a gate, not op_valid (fail closed)"""
    r, i = "u_boundary$core0_t", 0
    p = d.gate("AND2", {"A": d.q[("u_host_if$hif_op_valid", 0)], "B": d.q[("u_host_if$hif_op_data", 1)]})
    g = d.gate("AND2", {"A": d.q[("u_host_if$hif_pop_now", 0)], "B": p})
    d.set_d(r, i, d.gate("XOR2", {"A": d.d(r, i), "B": g}))


def f_t6p_rst_sync_qn(d):
    """green control: a T6' flop's synchronous clear taken from rst_sync's Q_N through an inverter"""
    c = d.cells["rss"]
    qn = d.new()
    c["type"], c["connections"]["Q_N"] = "DFRBPN", [qn]
    r = "u_trace$trc_w"
    old = d.cells[d.d_cell(r, 0)]["connections"]["B"][0]
    d.set_d(r, 0, d.gate("AND2", {"A": d.gate("INV", {"A": qn}, "Y"), "B": old}))


def f_a1_gated_through_buffers(d):
    """green control: hif_pop_core[1] gated by hif_pop_now through a buffer and two inverters"""
    pn = d.gate("INV", {"A": d.gate("INV", {"A": d.gate("BUF", {"A": d.q[("u_host_if$hif_pop_now", 0)]})}, "Y")}, "Y")
    g = d.gate("AND2", {"A": d.q[("u_host_if$hif_pop_core", 1)], "B": pn})
    r, i = "u_boundary$core2_y", 0
    d.set_d(r, i, d.gate("XOR2", {"A": d.d(r, i), "B": g}))


CASES = [
    # name, fault, hif edit, engine move, expected checks with problems
    ("good", None, None, None, set()),
    ("t3_snap_into_wen", f_t3_snap_wen, None, None, {"T3"}),
    ("t3_o_register_into_boundary", f_t3_err_to_boundary, None, None, {"T3"}),
    ("t3_ui_into_boundary", f_t3_ui_to_boundary, None, None, {"T3", "RC"}),
    ("rc_uio_into_stage2_sync2", f_rc_uio_to_sync2, None, None, {"RC"}),
    ("rc_uio_into_stage2_sck_s", f_rc_uio_to_sck_s, None, None, {"RC"}),
    ("rc_ui_into_pad", f_rc_ui_to_pad, None, None, {"RC"}),
    ("pin034_stage_into_pad", f_pin034_stage_to_pad, None, None, {"PIN034"}),
    ("pin034_stage_copy_into_pad", f_pin034_stage_copy, None, None, {"PIN034"}),
    ("h2_new_register", f_h2_new_register, None, None, {"H2"}),
    ("h2_new_register_rtl_only", f_h2_new_register_rtl_only, None, None, {"H2"}),
    ("h2_o_register_as_frame_state", None, {"hif_err": ("F", "HIF_ERR")}, None, {"H2"}),
    ("h2_register_without_flop", f_rtl_no_mosi_p_flop, None, None, {"H2"}),
    ("b1_register_renamed_away", f_b1_removed, None, None, {"ATTR", "B1"}),
    ("b1_register_flops_deleted", f_b1_deleted, None, None, {"B1"}),
    ("b1_register_added_rtl", f_b1_added_rtl, None, None, {"B1"}),
    ("b1_register_added_rtl_only", f_b1_added_rtl_only, None, None, {"B1"}),
    ("b1_unknown_core_name_on_flop", f_b1_added_name, None, None, {"B1"}),
    ("attr_new_flop_unknown_name", f_attr_unknown_name, None, None, {"ATTR"}),
    ("b1_engine_class_moved", None, None, ("crc_r", "B1", "1"), {"B1"}),
    ("t6p_recorder_clear_const", f_t6p_clear_const, None, None, {"T6P"}),
    ("t6p_trace_without_rc", f_t6p_no_rc, None, None, {"T6P"}),
    ("attr_nameless_no_fsm", f_attr_nameless, None, None, {"ATTR"}),
    ("attr_latch", f_attr_latch, None, None, {"ATTR"}),
    ("attr_unmapped_cell", f_attr_unmapped, None, None, {"ATTR"}),
    ("fsm_nameless_in_loop", f_fsm_good, None, None, set()),
    # an unattributed flop that reaches boundary sinks is also a T3 problem (fail closed, contract 4.3)
    ("fsm_nameless_two_registers", f_fsm_two, None, None, {"ATTR", "T3"}),
    ("fsm_nameless_not_given", f_fsm_not_given, None, None, {"ATTR", "T3"}),
    ("fsm_too_many_flops", f_fsm_too_many, None, None, {"ATTR"}),
    # W7-F7F: every output of a flop is that flop's source (blind T3-qn, T3-qn2; PIN-qn, G-qnunused)
    ("t3_host_if_through_qn_scan_flop", f_t3_qn_scan, None, None, {"T3"}),
    ("t3_host_if_through_qn_plain_flop", f_t3_qn_plain, None, None, {"T3"}),
    ("pin034_stage_qn_into_pad", f_pin034_stage_qn, None, None, {"PIN034"}),
    ("qn_unused", f_qn_unused, None, None, set()),
    # W7-F7F: A1 restricted to the OP-bus formation of hw/README.md 23.4 (blind A1-popnow-wen)
    ("a1_pop_now_into_wen", f_a1_popnow_wen, None, None, {"T3"}),
    ("a1_pop_core_without_pop_now_gate", f_a1_popcore_ungated, None, None, {"T3"}),
    ("a1_pop_now_with_another_partner", f_a1_popnow_other_partner, None, None, {"T3"}),
    ("a1_pop_core_gated_through_buffers", f_a1_gated_through_buffers, None, None, set()),
    ("a1_pop_now_with_op_type_bit0", f_a1_popnow_type_bit0, None, None, {"T3"}),
    ("a1_pop_now_partner_behind_a_gate", f_a1_partner_behind_gate, None, None, {"T3"}),
    ("t6p_rst_sync_through_qn", f_t6p_rst_sync_qn, None, None, set()),
]


def fsm_log(reg, w, states, kept, count=True):
    """a yosys synthesis-log excerpt for one extracted FSM (the lines the checker reads; format of yosys 0.4x fsm
    passes): FSM_EXTRACT with the next-state signal $0\\REG as a ctrl output, FSM_OPT removing it when unused
    (kept=False), FSM_INFO with the number of state bits (omitted with count=False)"""
    sig = f"$flatten\\core.$0\\{reg}[{w - 1}:0]$77"
    L = [f"Extracting FSM `\\core.{reg}' from module `\\tt_um_hgdfub_protoemu'.",
         f"  ctrl outputs: {{ \\core._5 \\core._6 {sig} }}",
         f"Optimizing FSM `$fsm$\\core.{reg}$88' from module `\\tt_um_hgdfub_protoemu'."]
    if not kept:
        L += [f"  Removing unused output signal {sig} [{i}]." for i in range(w)]
    L += ["", f"  Information on FSM $fsm$\\core.{reg}$88 (\\core.{reg}):", "",
          "  Number of input signals:    6"]
    if count:
        L += [f"  Number of state bits:       {states}"]
    L += ["  Number of output signals:   3", ""]
    return "\n".join(L) + "\n"


RX = "u_boundary$core0_rx_ph"   # 2 bits; its 2 flops in the design are its own (kept) bits


def f_fsm_loops(k, named_extra=0):
    def f(d):
        for _ in range(k):
            _fsm_loop(d, [RX])
        for j in range(named_extra):   # a flop named by an out-of-range bit of the FSM register (rule 3)
            d.add_flop(f"core.{RX}[{4 + j}]", d.q[(RX, 0)])
    return f


# cases run through the command line with --synth-log (exact FSM flop count, contract A5): name, fault, log, want
LOG_CASES = [
    ("fsm_log_kept_bits_exact", f_fsm_loops(1), fsm_log(RX, 2, 1, kept=True), set()),
    ("fsm_log_removed_bits_exact", f_fsm_loops(1), fsm_log(RX, 2, 3, kept=False), set()),
    ("fsm_log_one_extra_loop_flop", f_fsm_loops(2), fsm_log(RX, 2, 3, kept=False), {"ATTR"}),     # blind A2-loop1
    ("fsm_log_three_extra_loop_flops", f_fsm_loops(4), fsm_log(RX, 2, 1, kept=True), {"ATTR"}),   # blind A2-cap3
    ("fsm_log_extra_out_of_range_name", f_fsm_loops(1, 1), fsm_log(RX, 2, 3, kept=False), {"ATTR"}),
    ("fsm_log_without_state_count", f_fsm_loops(1), fsm_log(RX, 2, 3, kept=False, count=False), {"ATTR"}),
]


def run_cli(td, d, log_text, hif, eng):
    """the checker's command line on the design, with --synth-log; -> (checks with problem lines, first lines, rc)"""
    paths = {k: os.path.join(td, k) for k in ("nl.json", "lib", "rtl.v", "synth.log")}
    json.dump(d.netlist(), open(paths["nl.json"], "w"))
    open(paths["lib"], "w").write(LIB)
    open(paths["rtl.v"], "w").write(d.rtl())
    open(paths["synth.log"], "w").write(log_text)
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = C.main([paths["nl.json"], "--liberty", paths["lib"], "--rtl", paths["rtl.v"], "--hif-classify", hif,
                     "--engine-ml", eng, "--blackbox", MACRO, "--synth-log", paths["synth.log"]])
    lines = [ln[4:] for ln in buf.getvalue().splitlines() if ln.startswith("  - ")]
    if rc == 2:
        lines = [ln for ln in buf.getvalue().splitlines() if ln.startswith("check_netlist_struct")]
    return {ln.split()[0] for ln in lines if ln.split() and ln.split()[0] in C.CHECKS}, lines, rc


def zconst_unit(lib, hif, eng):
    """blind T3-zconst: a boundary D on the JSON constant z is a T3 problem, and its sink is listed once"""
    d = Design()
    d.set_d("u_boundary$core0_osr", 0, "z")
    probs, _ = C.big_stack(lambda: C.run(d.netlist(), lib, d.rtl(), hif, eng, blackboxes=[MACRO], fsm=d.fsm))
    t3 = [p for p in probs["T3"] if "const" in p and "z" in p]
    lists = [p.split(": ", 1)[1].split(", ") for p in t3 if ": " in p]
    ok = len(t3) == 1 and all(len(x) == len(set(x)) for x in lists) and {c for c, p in probs.items() if p} == {"T3"}
    return ("t3_zconst_sink_listed_once", ok, "; ".join(t3)[:200] or "no T3 line for z")


def rtl_unit():
    """amendment A3 folding and the always-block form (fail closed on another form)"""
    out = []
    t = ("module m (a);\n input a;\n reg [8:0] u_boundary$chip_scrub_addr;\n wire w;\n wire v;\n"
         " assign w = u_boundary$chip_scrub_addr < 9'd256;\n assign v = 9'd255 < u_boundary$chip_scrub_addr;\n"
         " wire [8:0] _z;\n assign _z = 9'b0;\n"
         " always @(posedge a or negedge a) begin\n if (a == 0)\n u_boundary$chip_scrub_addr <= _z;\n else\n"
         " u_boundary$chip_scrub_addr <= _z;\n end\nendmodule\n")
    r = C.Rtl(t)
    w, v = r.name_terms("w"), r.name_terms("v")
    out.append(("rtl_fold_lt_pow2", w == [("l", "u_boundary$chip_scrub_addr", 8, True)], str(w)))
    out.append(("rtl_fold_gt_pow2_minus1", v == [("l", "u_boundary$chip_scrub_addr", 8, False)], str(v)))
    for nm, tt in (("rtl_other_always_form_refused", t.replace("if (a == 0)", "if (a == 1)")),
                   ("rtl_reset_not_the_sensitivity_refused", t.replace(" input a;", " input a;\n input b;").replace(
                       "if (a == 0)", "if (b == 0)"))):
        try:
            C.Rtl(tt)
            out.append((nm, False, "accepted"))
        except C.InputError as e:
            out.append((nm, True, str(e)[:80]))
    return out


def selftest():
    lib = CRT.load_liberty(LIB)
    bad = 0
    with tempfile.TemporaryDirectory() as td:
        for name, fault, hif_edit, move, want in CASES:
            d = Design()
            if fault:
                fault(d)
            hp, ep = os.path.join(td, "hif.py"), os.path.join(td, "engine.ml")
            open(hp, "w").write(hif_text(hif_edit))
            open(ep, "w").write(engine_text(move))
            hif, eng = C.read_hif_table(hp), C.read_engine_classes(ep)
            try:
                probs, report = C.big_stack(lambda: C.run(d.netlist(), lib, d.rtl(), hif, eng, blackboxes=[MACRO], fsm=d.fsm))
            except C.InputError as e:
                print(f"SELFTEST {name}: input error {e}  BAD")
                bad += 1
                continue
            got = {c for c, p in probs.items() if p}
            ok = got == want
            bad += not ok
            first = "; ".join(p for c in C.CHECKS for p in probs[c][:1])
            print(f"SELFTEST {name}: want {sorted(want) or 'none'} got {sorted(got) or 'none'}  {'ok' if ok else 'BAD'}"
                  + (f"  [{first[:220]}]" if first else ""))
            if not ok:
                for c in C.CHECKS:
                    for p in probs[c][:3]:
                        print(f"    {p[:200]}")
        hp, ep = os.path.join(td, "hif.py"), os.path.join(td, "engine.ml")
        open(hp, "w").write(hif_text())
        open(ep, "w").write(engine_text())
        for name, fault, log_text, want in LOG_CASES:
            d = Design()
            fault(d)
            got, lines, rc = run_cli(td, d, log_text, hp, ep)
            ok = got == want and rc == (1 if want else 0)
            bad += not ok
            print(f"SELFTEST {name}: want {sorted(want) or 'none'} got {sorted(got) or 'none'} rc {rc}  {'ok' if ok else 'BAD'}"
                  + (f"  [{lines[0][:220]}]" if lines else ""))
        units = rtl_unit() + [zconst_unit(lib, C.read_hif_table(hp), C.read_engine_classes(ep))]
    for name, ok, info in units:
        bad += not ok
        print(f"SELFTEST {name}: {'ok' if ok else 'BAD'}  [{info}]")
    n = len(CASES) + len(LOG_CASES) + len(units)
    print(f"SELFTEST {'OK' if not bad else 'FAIL'} {n - bad}/{n}")
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(selftest())
