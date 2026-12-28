"""One-edit mutants of a real final netlist for check_netlist_struct.py (docs/plans/w7-f7/CONTRACT.md section 5; W7-F7,
2026-12-15). Each mutant names the check that must go red.

usage: netlist_struct_mutants.py NETLIST.json --liberty LIB --rtl RTL.v --hif-classify HIF.py --engine-ml ENGINE.ml
                                 [--blackbox CELL ...] [--fsm REG ...] [--synth-log LOG] [--top T] [--inst core]
                                 [--write OUTDIR]
Runs the checker on every mutant in turn (the base inputs, with the one edit) and prints
`MUTANT <name> must-red <CHECK> got <checks with problems> RED|NOT-RED`, then `MUTANTS OK n/n` (exit 0: every mutant
is red on its named check) or `MUTANTS FAIL k/n` (exit 1); exit 2 if a mutant cannot be built (a name it needs is
absent: the mutant would be vacuous). With --write OUTDIR each mutant's edited files are also written to
OUTDIR/<name>/ (nl.json, and rtl.v or hif.py when the mutant edits them).
Mutants (the cell types and pins are the IHP sg13cmos5l ones the final netlist uses):
  t3_snap_into_wen        AND of a u_host_if$hif_snap flop's Q into core.prog_sram_0 A_WEN (T3)
  t3_err_into_boundary    OR of the u_host_if$hif_err flop's Q into the D of a u_boundary$core0_crc_r flop (T3)
  rc_uio_into_sync2       OR of uio_in[0] into the D of a chip_sync2 flop: a pad input into stage 2 (RC)
  pin034_stage_into_pad   OR of a u_boundary$chip_rbv1 flop's Q into the driver of uo_out[0] (PIN034)
  h2_new_register         a copy of the hif_err flop named u_host_if$hif_new, a register added to the RTL (H2)
  h2_err_as_frame_state   the hif_classify TABLE with hif_err in group F (H2)
  b1_renamed_away         every name on the Q of the core1_crc_r flops replaced by core1_crc_rgone[i] (B1)
  b1_added                a second name u_boundary$core0_zzz on the Q of a core0_hb flop (B1)
  t6p_recorder_clear_one  the clear of a u_recorder$rec_q flop tied to constant 1 (T6P)
W7-F7F (ruling W7-214, 2026-12-15), from the blind cases of docs/plans/w7-f7e:
  t3_qn_snap_into_boundary  a u_host_if$hif_snap flop made sg13cmos5l_dfrbp_1; its Q_N XORed into the D of a
                            u_boundary$core0_crc_r flop (T3; blind T3-qn2)
  a1_pop_now_into_wen     OR of the u_host_if$hif_pop_now flop's Q into core.prog_sram_0 A_WEN (T3; blind A1-popnow-wen)
  a1_pop_core_ungated     OR of a u_host_if$hif_pop_core flop's Q into the D of a u_boundary$core0_crc_r flop, without
                          the hif_pop_now gate (T3)
  a2_extra_fsm_loop_flop  nameless flops in a D loop with u_boundary$core0_rx_ph, one more than the FSM count allows:
                          1 when the synthesis log names the register (exact count), else up to w + 2^w + 1; the loop
                          partner is a named flop of the register (ATTR;
                          blind A2-loop1)
Only the Python standard library is used."""
import argparse
import json
import os
import re
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import check_netlist_struct as C  # noqa: E402
import check_reset_tree as CRT    # noqa: E402

AND2, OR2 = ("sg13cmos5l_and2_1", "A", "B", "X"), ("sg13cmos5l_or2_1", "A", "B", "X")
XOR2 = ("sg13cmos5l_xor2_1", "A", "B", "X")
QN_FLOP = "sg13cmos5l_dfrbp_1"   # D, CLK, RESET_B, Q, Q_N


class Vacuous(Exception):
    pass


class M:
    def __init__(self, nl, top, inst):
        self.nl, self.m, self.inst = nl, nl["modules"][top], inst
        bits = [b for c in self.m["cells"].values() for v in c["connections"].values() for b in v if not isinstance(b, str)]
        bits += [b for p in self.m["ports"].values() for b in p["bits"] if not isinstance(b, str)]
        # netnames too (W7-F7F): a netname may hold a bit no cell or port uses; a new bit must not take its names
        bits += [b for nn in self.m.get("netnames", {}).values() for b in nn.get("bits", []) if not isinstance(b, str)]
        self.nb = max(bits)
        self.k = 0

    def new(self):
        self.nb += 1
        return self.nb

    def gate(self, kind, a, b):
        t, pa, pb, po = kind
        o = self.new()
        self.k += 1
        self.m["cells"][f"w7f7_mut_{self.k}"] = {"type": t, "connections": {pa: [a], pb: [b], po: [o]}}
        return o

    def flop_of_q(self, bit, pin="Q"):
        for cn, c in self.m["cells"].items():
            if c["connections"].get(pin) == [bit]:
                return cn
        raise Vacuous(f"no cell with {pin} = bit {bit}")

    def flop(self, reg, i=0):
        """the flop of reg[i] as the checker attributes it in the unedited netlist (exactly that bit, one register)"""
        fl = [f for f, st in self.attr.items() if st == frozenset([(reg, i)])]
        if not fl:
            fl = [f for f, st in self.attr.items() if (reg, i) in st and {r for r, _ in st} == {reg}]
        if not fl:
            raise Vacuous(f"no flop attributed to {reg}[{i}]")
        f = sorted(fl)[0]
        return f, self.m["cells"][f]["connections"]["Q"][0]

    def driver_of(self, bit):
        for cn, c in self.m["cells"].items():
            for p, v in c["connections"].items():
                if v == [bit] and p in ("X", "Y", "Q", "L_HI", "L_LO"):
                    return cn, p
        raise Vacuous(f"no driver found for bit {bit}")


def mut_t3_snap_into_wen(m, ctx):
    _, q = m.flop("u_host_if$hif_snap", 0)
    c = m.m["cells"].get(m.inst + ".prog_sram_0")
    if c is None:
        raise Vacuous("no prog_sram_0")
    c["connections"]["A_WEN"] = [m.gate(AND2, c["connections"]["A_WEN"][0], q)]


def mut_t3_err_into_boundary(m, ctx):
    _, q = m.flop("u_host_if$hif_err", 0)
    f, _ = m.flop("u_boundary$core0_crc_r", 3)
    c = m.m["cells"][f]["connections"]
    c["D"] = [m.gate(OR2, c["D"][0], q)]


def mut_rc_uio_into_sync2(m, ctx):
    f, _ = m.flop("chip_sync2", 0)
    c = m.m["cells"][f]["connections"]
    c["D"] = [m.gate(OR2, c["D"][0], m.m["ports"]["uio_in"]["bits"][0])]


def mut_pin034_stage_into_pad(m, ctx):
    _, q = m.flop("u_boundary$chip_rbv1", 0)
    pad = m.m["ports"]["uo_out"]["bits"][0]
    cn, p = m.driver_of(pad)
    nb = m.new()
    m.m["cells"][cn]["connections"][p] = [nb]
    t, pa, pb, po = OR2
    m.k += 1
    m.m["cells"][f"w7f7_mut_{m.k}"] = {"type": t, "connections": {pa: [nb], pb: [q], po: [pad]}}


def mut_h2_new_register(m, ctx):
    f, _ = m.flop("u_host_if$hif_err", 0)
    c = json.loads(json.dumps(m.m["cells"][f]))
    q = m.new()
    c["connections"]["Q"] = [q]
    for p in list(c["connections"]):
        if p not in ("Q", "D", "CLK", "RESET_B", "SET_B"):
            del c["connections"][p]
    m.m["cells"]["w7f7_mut_hif_new"] = c
    m.m["netnames"][m.inst + ".u_host_if$hif_new"] = {"hide_name": 0, "bits": [q], "attributes": {}}
    rtl = C.Rtl(ctx["rtl"])
    a = rtl.always["u_host_if$hif_err"]
    add = (f"    reg u_host_if$hif_new;\n    always @(posedge {a['clk']} or negedge {a['rst']}) begin\n"
           f"        if ({a['rst']} == 0)\n            u_host_if$hif_new <= {a['z']};\n        else\n"
           f"            u_host_if$hif_new <= u_host_if$hif_new;\n    end\n")
    i = ctx["rtl"].rfind("endmodule")
    ctx["rtl"] = ctx["rtl"][:i] + add + ctx["rtl"][i:]


def mut_h2_err_as_frame_state(m, ctx):
    t, n = re.subn(r'("hif_err"\s*:\s*\(\s*)"O"', r'\1"F"', ctx["hif"])
    if n != 1:
        raise Vacuous("hif_err row not found in the TABLE")
    ctx["hif"] = t


def mut_b1_renamed_away(m, ctx):
    """every name on the Q of each flop of core1_crc_r (its own and the RTL aliases) is taken off that bit and the flop
    gets the name core1_crc_rgone[i]"""
    qs = {}
    for i in range(16):
        _, q = m.flop("u_boundary$core1_crc_r", i)
        qs[q] = i
    for nn in m.m["netnames"].values():
        nn["bits"] = [m.new() if b in qs else b for b in nn["bits"]]
    for q, i in qs.items():
        m.m["netnames"][f"{m.inst}.u_boundary$core1_crc_rgone[{i}]"] = {"hide_name": 0, "bits": [q], "attributes": {}}


def mut_b1_added(m, ctx):
    _, q = m.flop("u_boundary$core0_hb", 5)
    m.m["netnames"][m.inst + ".u_boundary$core0_zzz"] = {"hide_name": 0, "bits": [q], "attributes": {}}


def mut_t6p_recorder_clear_one(m, ctx):
    f, _ = m.flop("u_recorder$rec_q", 0)
    c = m.m["cells"][f]["connections"]
    if "RESET_B" not in c:
        raise Vacuous(f"{f} has no RESET_B")
    c["RESET_B"] = ["1"]


def mut_t3_qn_snap_into_boundary(m, ctx):
    f, _ = m.flop("u_host_if$hif_snap", 1)
    c = m.m["cells"][f]
    qn = m.new()
    c["type"] = QN_FLOP
    c["connections"]["Q_N"] = [qn]
    g, _ = m.flop("u_boundary$core0_crc_r", 4)
    d = m.m["cells"][g]["connections"]
    d["D"] = [m.gate(XOR2, d["D"][0], qn)]


def mut_a1_pop_now_into_wen(m, ctx):
    _, q = m.flop("u_host_if$hif_pop_now", 0)
    c = m.m["cells"].get(m.inst + ".prog_sram_0")
    if c is None:
        raise Vacuous("no prog_sram_0")
    c["connections"]["A_WEN"] = [m.gate(OR2, c["connections"]["A_WEN"][0], q)]


def mut_a1_pop_core_ungated(m, ctx):
    _, q = m.flop("u_host_if$hif_pop_core", 0)
    f, _ = m.flop("u_boundary$core0_crc_r", 5)
    c = m.m["cells"][f]["connections"]
    c["D"] = [m.gate(OR2, c["D"][0], q)]


def mut_a2_extra_fsm_loop_flop(m, ctx):
    r = "u_boundary$core0_rx_ph"
    fl = sorted(f for f, st in m.attr.items() if st and {x for x, _ in st} == {r})
    if r not in ctx["fsm"] or not fl:
        raise Vacuous(f"{r} is not an FSM register with flops here")
    w = C.Rtl(ctx["rtl"]).decl[r][1]
    add = 1 if r in ctx["log_fsm"] else w + 2 ** w - len(fl) + 1
    # the loop partner is a flop of r with a name under the instance (as blind A2-loop1: core0_rx_ph[1]'s flop), so
    # the loop rule attaches the new flops to r and only the count can refuse them
    named = {b for nm, nn in m.m["netnames"].items() if nm.startswith(m.inst + ".") for b in nn.get("bits", [])}
    fl = [f for f in fl if m.m["cells"][f]["connections"].get("Q", [None])[0] in named]
    if not fl:
        raise Vacuous(f"no named flop of {r}")
    f0 = fl[0]
    for _ in range(add):
        c = json.loads(json.dumps(m.m["cells"][f0]))
        q = m.new()
        c["connections"] = {"CLK": c["connections"]["CLK"], "RESET_B": c["connections"]["RESET_B"],
                            "D": m.m["cells"][f0]["connections"]["Q"], "Q": [q]}
        m.k += 1
        m.m["cells"][f"w7f7_mut_{m.k}"] = c
        d = m.m["cells"][f0]["connections"]
        d["D"] = [m.gate(XOR2, d["D"][0], q)]


MUTANTS = [("t3_snap_into_wen", mut_t3_snap_into_wen, "T3"), ("t3_err_into_boundary", mut_t3_err_into_boundary, "T3"),
           ("rc_uio_into_sync2", mut_rc_uio_into_sync2, "RC"),
           ("pin034_stage_into_pad", mut_pin034_stage_into_pad, "PIN034"),
           ("h2_new_register", mut_h2_new_register, "H2"), ("h2_err_as_frame_state", mut_h2_err_as_frame_state, "H2"),
           ("b1_renamed_away", mut_b1_renamed_away, "B1"), ("b1_added", mut_b1_added, "B1"),
           ("t6p_recorder_clear_one", mut_t6p_recorder_clear_one, "T6P"),
           ("t3_qn_snap_into_boundary", mut_t3_qn_snap_into_boundary, "T3"),
           ("a1_pop_now_into_wen", mut_a1_pop_now_into_wen, "T3"), ("a1_pop_core_ungated", mut_a1_pop_core_ungated, "T3"),
           ("a2_extra_fsm_loop_flop", mut_a2_extra_fsm_loop_flop, "ATTR")]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("netlist")
    for k in ("--liberty", "--rtl", "--hif-classify", "--engine-ml"):
        ap.add_argument(k, required=True)
    ap.add_argument("--top", default="tt_um_hgdfub_protoemu")
    ap.add_argument("--inst", default="core")
    ap.add_argument("--blackbox", action="append", default=[])
    ap.add_argument("--fsm", action="append", default=[])
    ap.add_argument("--synth-log")
    ap.add_argument("--write")
    ap.add_argument("--only", action="append", default=[])
    a = ap.parse_args(argv)
    try:
        raw = open(a.netlist).read()
        lib = CRT.load_liberty(open(a.liberty).read())
        rtl0, hif0 = open(a.rtl).read(), open(a.hif_classify).read()
        engine = C.read_engine_classes(a.engine_ml)
        fsm_bits = C.fsm_counts_from_log(a.synth_log, a.inst) if a.synth_log else {}
        log_fsm = set(fsm_bits)
        fsm = set(a.fsm) | log_fsm
    except (OSError, ValueError, C.InputError) as e:
        print(f"netlist_struct_mutants: cannot read input: {e}")
        return 2
    def base_attr():
        nl = json.loads(raw)
        return C.Attribution(C.Netlist(nl, lib, a.top, set(a.blackbox), a.inst), C.Rtl(rtl0), fsm).sets
    try:
        attr = C.big_stack(base_attr)
    except C.InputError as e:
        print(f"netlist_struct_mutants: cannot read input: {e}")
        return 2
    red, n = 0, 0
    for name, fn, must in MUTANTS:
        if a.only and name not in a.only:
            continue
        n += 1
        nl = json.loads(raw)
        m = M(nl, a.top, a.inst)
        m.attr = attr
        ctx = {"rtl": rtl0, "hif": hif0, "fsm": fsm, "log_fsm": log_fsm}
        try:
            fn(m, ctx)
        except Vacuous as e:
            print(f"MUTANT {name}: cannot build ({e})")
            return 2
        if a.write:
            d = os.path.join(a.write, name)
            os.makedirs(d, exist_ok=True)
            json.dump(nl, open(os.path.join(d, "nl.json"), "w"))
            if ctx["rtl"] != rtl0:
                open(os.path.join(d, "rtl.v"), "w").write(ctx["rtl"])
            if ctx["hif"] != hif0:
                open(os.path.join(d, "hif.py"), "w").write(ctx["hif"])
        fd, hp = tempfile.mkstemp(suffix=".py")
        try:
            os.write(fd, ctx["hif"].encode())
            os.close(fd)
            hif = C.read_hif_table(hp)
        finally:
            os.unlink(hp)
        try:
            probs, _ = C.big_stack(lambda: C.run(nl, lib, ctx["rtl"], hif, engine, a.top, a.inst, a.blackbox, fsm,
                                                 fsm_bits))
        except C.InputError as e:
            print(f"MUTANT {name}: checker input error {e}  NOT-RED")
            continue
        got = sorted(c for c, p in probs.items() if p)
        ok = must in got
        red += ok
        first = probs[must][0] if probs[must] else ""
        print(f"MUTANT {name} must-red {must} got {got or 'none'} {'RED' if ok else 'NOT-RED'}  [{first[:200]}]")
    print(f"MUTANTS {'OK' if red == n and n else 'FAIL'} {red}/{n}")
    return 0 if red == n and n else 1


if __name__ == "__main__":
    sys.exit(main())
