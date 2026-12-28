"""I2C cases W-11..W-21 (and the Q10 case) of the WP8b matrix on the reference model (W3 WP8b step B9): the case list,
the host configuration of fw/i2c, the host's command words and pops, and the peers (sub-plan
docs/plans/2026-11-15-w3-wp8b-subplan.md section 3 rows W-11..W-21, section 2 rows R5-R8, section 7 Q5, Q10;
judged by run_i2c.py).

Chip set-up (core 0; one role per run):
  - pins (C3/C4 headers, TT recommendation isa 9.11): SCL = vp0 on uio[2], SDA = vp1 on uio[3], open-drain
    (VPIN_OD = 0x3, .config); chip OSEL_UIO_A (0x03) = 0x2100 ([11:8] = 1 core 0 vp0, [15:12] = 2 vp1);
    VPIN_IN = 0x0087 (.config); the model's open-drain loop on both pads (modelrun `od uio_in_2 uio_in_3`).
  - master (fw/i2c/i2c_master.s = C3): NCO_PER = round(256 f tLOW / 3), NCO_H = round(256 (f tHIGH - 4)) (C3
    header); design points (ruling Q5): Fm tLOW/tHIGH = 1.5/1.0 us, Sm 5.0/5.0 us; T_CFG = k_T = 5, TR =
    floor(30 ms f / 32) = 46875 (50 MHz) / 37500 (40 MHz) (C3 header, isa 10.9.3); SHIFT_CTL 0x0390 (.config).
  - slave (fw/i2c/i2c_slave.s = C4): T_CFG = k_T = 0, TR = D cycles (C4 header rules: 300 ns <= D,
    tr + tSU;DAT <= D + 1 cycle): Fm D = 20 / 16, Sm D = 63 / 50 cycles at 50 / 40 MHz; Y = own address << 1;
    SHIFT_CTL 0x0388 (.config); NCO_PER = NCO_H = 0xFFFFFF (ticks unused; see host_config).
  - both: VPIN_OD, VPIN_IN and SHIFT_CTL are written by the harness too (the stubs have no .config records).
  - peers: master cases: peers.I2cSlavePeer (address 0x2A; data hold hd_ns = 300 ns, Q10: 850 / 3400 ns), fixed
    point; slave cases: i2cmaster.Table10MasterPeer (Table10I2cMaster in iverilog, Fm low/high 1.6/0.9 us, Sm
    5.3/4.7 us), fixed point. A replay that does not converge is a failure (N9 (b)).
  - host: the commands of each transfer go into the TX FIFO before START when they fit; W-14 (errors) and W-19
    (late replies) are reactive (below). rx_words = the POP log, then the RX FIFO at the end (C10).
Ruling Q14 (B11 closure, 2026-11-15) adds two master rows, Fm and Sm at both clocks:
  - W-13b: read 2 bytes (0xAA, 0x55; the last one NACKed by the master, no STOP), repeated START, write 1 byte (0x55,
    STOP): the read's last byte followed by an Sr (W-13 has the write first).
  - W-14c: write 3 bytes (0x55, 0xAA, 0x00) whose last command carries STOP; the peer NACKs that byte (peer ack(3) =
    False, as W-14 (b)): result words, 0x401, STOP; the host pushes the resync word; then a good 2-byte write.
Command words (C3 header): address byte ((a << 1 | rw) << 8) | 0x80 | START; write byte (d << 8) | 0x80 [| STOP];
read byte 0xFF00 | RD (master ACK) or 0xFF80 | RD [| STOP] (last byte: NACK); resync 0x0000.
"""
import math
import pathlib
import sys
from dataclasses import dataclass, field

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent.parent / "fw" / "host"))
import pm  # noqa: E402
import uartcases as uc  # noqa: E402  (Counter, wait_until, CFG_ADDR)
import words as hw  # noqa: E402  (fw/host/words.py: the driver's word functions, step B10)

CORE = 0
SCL_J, SDA_J = 2, 3
PINS = {"i2c_scl": "uio_2", "i2c_sda": "uio_3"}
OSEL_UIO_A = 0x2100
FIFO_DEPTH = 8
ADDR = 0x2A
OTHER = 0x51
F_START, F_STOP, F_RD = 0x01, 0x02, 0x04
DESIGN = {"Fm": (1500, 1000), "Sm": (5000, 5000)}          # master tLOW, tHIGH ns (ruling Q5)
TABLE10_LOW = {"Fm": 1600, "Sm": 5300}                      # Table10I2cMaster's configured low (slave cases)
SPEED = {"Fm": 400000, "Sm": 100000}
SLAVE_D = {("Fm", 20): 20, ("Fm", 25): 16, ("Sm", 20): 63, ("Sm", 25): 50}
K_T = 5
C_F = 4
HD_LATE = {"Fm": 850, "Sm": 3400}                           # ruling Q10


def tr_timeout(clk):
    return int(30e-3 * (1e9 / clk) // (2 ** K_T))


def master_nco(mode, clk):
    tlow, thigh = DESIGN[mode]
    f = 1e9 / clk
    return round(256 * f * tlow * 1e-9 / 3), round(256 * (f * thigh * 1e-9 - 4))


# command and result words through the driver (fw/host/words.py, step B10)
c_addr, c_wr, c_rd = hw.i2c_addr, hw.i2c_wr, hw.i2c_rd
ERR_NACK, ERR_TMO, RESYNC = hw.I2C_ERR_NACK, hw.I2C_ERR_TMO, hw.I2C_RESYNC


def w_echo(byte, nack=0):
    return hw.i2c_result(byte, nack)


def tok_hex(prefix, v):
    return f"{prefix}:{v:02X}"


@dataclass
class Case:
    cid: str
    run: str
    role: str                         # master | slave
    mode: str                         # Fm | Sm
    clk: int
    plan: dict = field(default_factory=dict)
    mut: dict = field(default_factory=dict)
    note: str = ""


def write_xfer(a, data, stop=True):
    cmds = hw.i2c_write(a, data, stop)
    seq = ["S", tok_hex("AW", a), "A"] + [x for d in data for x in (tok_hex("DW", d), "A")] + (["P"] if stop else [])
    rx = [w_echo(a << 1)] + [w_echo(d) for d in data]
    return cmds, seq, rx


def read_xfer(a, data, start_tok="S"):
    n = len(data)
    cmds = hw.i2c_read(a, n)
    seq = [start_tok, tok_hex("AR", a), "A"] + [x for i, d in enumerate(data)
                                                  for x in (tok_hex("DR", d), "N" if i == n - 1 else "A")] + ["P"]
    rx = [w_echo((a << 1) | 1)] + [w_echo(d, 1 if i == n - 1 else 0) for i, d in enumerate(data)]
    return cmds, seq, rx


def all_cases():
    cases = []
    modes = [(m, c) for m in ("Fm", "Sm") for c in (20, 25)]
    data4, rd4 = [0x55, 0xAA, 0x00, 0xFF], [0xAA, 0x55, 0xFF, 0x00]
    for m, c in modes:
        cmds, seq, rx = write_xfer(ADDR, data4)
        cases.append(Case("W-11", f"W-11.{m}.p{c}", "master", m, c,
                          {"cmds": cmds, "seq": seq, "rx": rx, "peer": {"received": data4}}))
    for m, c in modes:
        cmds, seq, rx = read_xfer(ADDR, rd4)
        cases.append(Case("W-12", f"W-12.{m}.p{c}", "master", m, c,
                          {"cmds": cmds, "seq": seq, "rx": rx, "peer": {"read_data": rd4}}))
    for m, c in modes:
        cmds, seq, rx = read_xfer(ADDR, rd4)
        cases.append(Case("Q10", f"Q10.{m}.p{c}", "master", m, c,
                          {"cmds": cmds, "seq": seq, "rx": rx, "peer": {"read_data": rd4, "hd_ns": HD_LATE[m]}},
                          note=f"master read, the peer changes SDA {HD_LATE[m]} ns after each SCL fall (ruling Q10)"))
    for m, c in modes:
        w_cmds, w_seq, w_rx = write_xfer(ADDR, [0x55], stop=False)
        r_cmds, r_seq, r_rx = read_xfer(ADDR, [0xAA, 0x55], start_tok="Sr")
        cases.append(Case("W-13", f"W-13.{m}.p{c}", "master", m, c,
                          {"cmds": w_cmds + r_cmds, "seq": w_seq + r_seq, "rx": w_rx + r_rx,
                           "peer": {"read_data": [0xAA, 0x55]}}))
    for m, c in modes:
        # W-13b (ruling Q14): read 2 bytes, the last NACKed without STOP, then Sr and a 1-byte write with STOP
        r_cmds = [c_addr(ADDR, 1), c_rd(), c_rd(last=True)]
        r_seq = ["S", tok_hex("AR", ADDR), "A", "DR:AA", "A", "DR:55", "N"]
        r_rx = [w_echo((ADDR << 1) | 1), w_echo(0xAA, 0), w_echo(0x55, 1)]
        w_cmds, w_seq, w_rx = write_xfer(ADDR, [0x55])
        cases.append(Case("W-13b", f"W-13b.{m}.p{c}", "master", m, c,
                          {"cmds": r_cmds + w_cmds, "seq": r_seq + ["Sr"] + w_seq[1:], "rx": r_rx + w_rx,
                           "peer": {"read_data": [0xAA, 0x55], "received": [0x55]}},
                          note="read 2 bytes (last NACKed, no STOP), Sr, write 1 byte with STOP (ruling Q14)"))
    for m, c in modes:
        # (a) address NACK (other address); resync; good 2-byte write; (b) 3rd data byte NACKed (peer ack(3) =
        # False); resync; good 2-byte write. The host pushes a resync word once it sees the error word.
        a_cmds = [c_addr(OTHER, 0), c_wr(0x55, True)]
        g_cmds, g_seq, g_rx = write_xfer(ADDR, [0x55, 0xAA])
        b_cmds = write_xfer(ADDR, data4)[0]
        steps = [{"cmds": a_cmds, "rx": [w_echo(OTHER << 1, 1), ERR_NACK], "resync": True},
                 {"cmds": g_cmds, "rx": g_rx, "resync": False},
                 {"cmds": b_cmds, "rx": [w_echo(ADDR << 1), w_echo(0x55), w_echo(0xAA), w_echo(0x00, 1), ERR_NACK],
                  "resync": True},
                 {"cmds": g_cmds, "rx": g_rx, "resync": False}]
        seq = (["S", tok_hex("AW", OTHER), "N", "P"] + g_seq
               + ["S", tok_hex("AW", ADDR), "A", "DW:55", "A", "DW:AA", "A", "DW:00", "N", "P"] + g_seq)
        cases.append(Case("W-14", f"W-14.{m}.p{c}", "master", m, c,
                          {"steps": steps, "seq": seq, "rx": [w for s in steps for w in s["rx"]],
                           "peer": {"ack3": False, "received": [0x55, 0xAA, 0x55, 0xAA, 0x00, 0x55, 0xAA]}}))
    for m, c in modes:
        # W-14c (ruling Q14): the last write byte, whose command carries STOP, NACKed (peer ack(3) = False): its
        # result word, 0x401, STOP; resync; a good 2-byte write
        n_cmds = write_xfer(ADDR, [0x55, 0xAA, 0x00])[0]
        g_cmds, g_seq, g_rx = write_xfer(ADDR, [0x55, 0xAA])
        steps = [{"cmds": n_cmds, "rx": [w_echo(ADDR << 1), w_echo(0x55), w_echo(0xAA), w_echo(0x00, 1), ERR_NACK],
                  "resync": True},
                 {"cmds": g_cmds, "rx": g_rx, "resync": False}]
        seq = ["S", tok_hex("AW", ADDR), "A", "DW:55", "A", "DW:AA", "A", "DW:00", "N", "P"] + g_seq
        cases.append(Case("W-14c", f"W-14c.{m}.p{c}", "master", m, c,
                          {"steps": steps, "seq": seq, "rx": [w for st in steps for w in st["rx"]],
                           "peer": {"ack3": False, "received": [0x55, 0xAA, 0x00, 0x55, 0xAA]}},
                          note="the STOP byte NACKed: 0x401, STOP, resync, a good write (ruling Q14)"))
    for m, c in modes:
        cmds, seq, rx = write_xfer(ADDR, data4)
        # stretch: fall 9*1 + 3 + 1 = 13 ends data bit 3 of byte 1 (3 us); fall 9*2 + 8 = 26 begins the ACK bit of
        # byte 2 (1 ms); peers.I2cSlavePeer numbering (f = 9 m + i + 1 ends bit i of byte m)
        cases.append(Case("W-15", f"W-15.{m}.p{c}", "master", m, c,
                          {"cmds": cmds, "seq": seq, "rx": rx,
                           "peer": {"received": data4, "stretch": {13: 3000, 26: 1_000_000}}}))
    for c in (20, 25):
        for sub, expect in (("q-2", "complete"), ("q+2", "abort"), ("lt25ms", "complete"), ("ge35ms", "abort")):
            cmds, seq, rx = write_xfer(ADDR, [0x55, 0xAA])
            cases.append(Case("W-16", f"W-16.Fm.p{c}.{sub}", "master", "Fm", c,
                              {"cmds": cmds, "w16": sub, "expect": expect, "peer": {}},
                              note="stretch from the SCL fall before data bit 7 of byte 1 (0x55: SDA held low by the "
                                   "master, contract C9 note)"))
    # slave cases (Table10I2cMaster)
    for m, c in modes:
        cases.append(Case("W-17", f"W-17.{m}.p{c}", "slave", m, c,
                          {"steps": [{"op": "write", "addr": ADDR, "data": data4}, {"op": "stop"}], "own": ADDR,
                           "tx": [], "seq": write_xfer(ADDR, data4)[1],
                           "rx": [hw.i2c_s_marker(ADDR, 0)] + data4 + [hw.I2C_S_END]}))
    for c in (20, 25):
        # ruling Q13: the slave idles >= 4 ms (more than two tick intervals of the 0xFFFFFF NCO, 1.31 / 1.64 ms)
        # before the START, then is written 4 bytes as in W-17
        cases.append(Case("W-17b", f"W-17b.Fm.p{c}", "slave", "Fm", c,
                          {"steps": [{"op": "idle", "ns": 4_200_000}, {"op": "write", "addr": ADDR, "data": data4},
                                     {"op": "stop"}], "own": ADDR, "tx": [], "seq": write_xfer(ADDR, data4)[1],
                           "rx": [hw.i2c_s_marker(ADDR, 0)] + data4 + [hw.I2C_S_END], "idle_ns": 4_200_000},
                          note="4.2 ms idle before the START (ruling Q13)"))
    for m, c in modes:
        cases.append(Case("W-18", f"W-18.{m}.p{c}", "slave", m, c,
                          {"steps": [{"op": "read", "addr": ADDR, "n": 4}, {"op": "stop"}], "own": ADDR,
                           "tx": rd4, "seq": read_xfer(ADDR, rd4)[1],
                           "rx": [hw.i2c_s_marker(ADDR, 1)] + [hw.I2C_S_ACK] * 3 + [hw.I2C_S_NACK], "read": rd4}))
    for m, c in modes:
        cases.append(Case("W-19", f"W-19.{m}.p{c}", "slave", m, c,
                          {"steps": [{"op": "read", "addr": ADDR, "n": 4}, {"op": "stop"}], "own": ADDR,
                           "tx": [], "late_tx": rd4, "seq": read_xfer(ADDR, rd4)[1],
                           "rx": [hw.i2c_s_marker(ADDR, 1)] + [hw.I2C_S_ACK] * 3 + [hw.I2C_S_NACK], "read": rd4},
                          note="TX FIFO empty at the read: each reply byte pushed 20 us after its marker"))
    for i, (m, c) in enumerate(modes):
        own, other = (ADDR, OTHER) if i % 2 == 0 else (OTHER, ADDR)
        seq = ["S", tok_hex("AW", other), "N", "P"] + write_xfer(own, data4)[1]
        cases.append(Case("W-20", f"W-20.{m}.p{c}.own{own:02X}", "slave", m, c,
                          {"steps": [{"op": "write", "addr": other, "data": []}, {"op": "stop"},
                                     {"op": "write", "addr": own, "data": data4}, {"op": "stop"}], "own": own,
                           "tx": [], "seq": seq, "rx": [hw.i2c_s_marker(own, 0)] + data4 + [hw.I2C_S_END], "silent_first": True},
                          note=f"Y = 0x{own:02X} << 1 (rows alternate 0x2A / 0x51); the first transfer addresses "
                               f"0x{other:02X}"))
    for m, c in modes:
        seq = write_xfer(ADDR, [0x55], stop=False)[1] + read_xfer(ADDR, [0xAA, 0x55], start_tok="Sr")[1]
        cases.append(Case("W-21", f"W-21.{m}.p{c}", "slave", m, c,
                          {"steps": [{"op": "write", "addr": ADDR, "data": [0x55]}, {"op": "read", "addr": ADDR, "n": 2},
                                     {"op": "stop"}], "own": ADDR, "tx": [0xAA, 0x55], "seq": seq,
                           "rx": [hw.i2c_s_marker(ADDR, 0), 0x55, hw.I2C_S_END, hw.i2c_s_marker(ADDR, 1), hw.I2C_S_ACK,
                                  hw.I2C_S_NACK],
                           "read": [0xAA, 0x55]}))
    return cases


def host_config(case, build):
    if case.role == "master":
        per, h = master_nco(case.mode, case.clk)
        tr = tr_timeout(case.clk) + (1 if case.mut.get("tr_plus1") else 0)
        doc = [("VPIN_OD", 0x3), ("VPIN_IN", 0x0087), ("SHIFT_CTL", 0x0390), ("T_CFG", K_T),
               ("NCO_PER_L", per & 0xFFFF), ("NCO_PER_H", per >> 16), ("NCO_H_L", h & 0xFFFF), ("NCO_H_H", h >> 16),
               ("NCO_CTL", 0)]
        y = None
    else:
        tr = SLAVE_D[(case.mode, case.clk)]
        # the slave uses no ticks, but its INB and OUTB consume them (isa:2588): with the reset NCO (P = H = 1.0, a
        # tick every cycle) every INB consumed a merged tick, which the model reports as a tick overrun (B9 run 1).
        # The host sets the longest tick interval, 65536 cycles (isa 10.2 table: 1.31 / 1.64 ms).
        doc = [("VPIN_OD", 0x3), ("VPIN_IN", 0x0087), ("SHIFT_CTL", 0x0388), ("T_CFG", 0),
               ("NCO_PER_L", 0xFFFF), ("NCO_PER_H", 0xFF), ("NCO_H_L", 0xFFFF), ("NCO_H_H", 0xFF), ("NCO_CTL", 0)]
        y = case.plan["own"] << 1
    ws, we = build["wrap"]
    if ws is not None or we is not None:
        doc.append(("WRAP", ((we if we is not None else 255) << 8) | (ws or 0)))
    order, val = [], {}
    for name, addr, v in build["recs"]:
        if addr not in val:
            order.append((addr, name))
        val[addr] = v
    for name, v in doc:
        a = uc.CFG_ADDR[name]
        if a not in val:
            order.append((a, name))
        val[a] = v
    return [(name, a, val[a]) for a, name in order], tr, y


def setup_lines(case, build, prefill):
    lines = [f"# {case.run} ({case.cid}): I2C {case.role} {case.mode}, clk {case.clk} ns"
             + (f"; mutant {case.mut}" if case.mut else ""), f"period {case.clk}",
             f"load 256 {CORE} {build['hex'].name}", f"od uio_in_{SCL_J} uio_in_{SDA_J}"]
    c = 256 + build["n"] + 1
    recs, tr, y = host_config(case, build)
    for name, a, v in recs:
        lines.append(f"op {c} wcfg {CORE} 0x{a:02X} 0x{v:04X}    # {name}")
        c += 1
    lines.append(f"op {c} wcfg 3 0x03 0x{OSEL_UIO_A:04X}    # OSEL_UIO_A: uio[2] SCL vp0, uio[3] SDA vp1")
    lines.append(f"op {c + 1} wreg {CORE} 2 0x{tr:04X}    # TR")
    c += 2
    if y is not None:
        lines.append(f"op {c} wreg {CORE} 1 0x{y:04X}    # Y = own address << 1")
        c += 1
    for w in prefill:
        if case.role == "slave":
            w = hw.i2c_s_reply(w)                         # a reply byte (fw/host/words.py)
        lines.append(f"op {c} push {CORE} 0x{w:04X}    # prefill")
        c += 1
    lines.append(f"op {c} start {CORE}")
    return lines, c, tr
