#!/usr/bin/env python3
"""Offline tests of the W9-U USB family of the RTL G-C bench (role 乙; docs/plans/w9/u/usbgc/README.md): the pure
planning module usbplan.py. Expected values are written here from the spec and the W3 USB matrix
(test/usb_model/cases.py, run_matrix.py; isa §6.14.2 table: NCO_PER 0x002155 / 0x001AAB, H = 3·NCO_PER − 4·256 =
0x005FFF / 0x004C01; design v1:214 USB rate +1.6 % red), not from usbplan.py.
One PASS/FAIL line per test, then "USBPLAN-OFFLINE SUMMARY pass=N fail=M"; exit 1 on any failure.
  USB_IMPL=DIR   import usbplan from DIR (default: the usbgc directory); tests/stubs = the red run
Run locally only through tools/hostguard/hostguard.sh python3 -I."""
import os
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
UG = os.path.dirname(HERE)
REPO = os.path.abspath(os.path.join(UG, "..", "..", "..", "..", ".."))
IMPL = os.path.abspath(os.environ.get("USB_IMPL", UG))
sys.path.insert(0, IMPL)
for d in ("test/usb_model", "test/judges"):
    sys.path.insert(1, os.path.join(REPO, d))
import cases  # noqa: E402  (W3, unchanged)

RESULTS = []
BIT = 1e9 / 1.5e6
RECS = [("VPIN_IN", 0x10, 0x0065), ("BE_PINS", 0x11, 0x0034), ("NCO_PER_L", 0x02, 0x2155), ("NCO_PER_H", 0x03, 0),
        ("NCO_H_L", 0x04, 0x5FFF), ("NCO_H_H", 0x05, 0), ("PKT_CFG", 0x20, 22)]


def test(fn):
    RESULTS.append(fn)
    return fn


def eq(got, want, what=""):
    if got != want:
        raise AssertionError(f"{what}: got {got!r}, expected {want!r}")


def raises(fn, exc=ValueError, what=""):
    try:
        fn()
    except exc:
        return
    raise AssertionError(f"{what}: no {exc.__name__}")


def case(cid):
    return next(c for c in cases.all_cases() if c.cid == cid)


# ---------------------------------------------------------------- run names (W3 run_matrix tags)
@test
def run_names():
    import usbplan
    eq(usbplan.tag("U-01", 20, -0.015), "U-01_p20_r-1.5", "tag")
    eq(usbplan.tag("U-05a", 25, 0.0), "U-05a_p25_r+0.0", "tag 0")
    eq(usbplan.parse_run("U-09_p25_r+1.5_ack"), {"cid": "U-09", "period": 25, "rate": 0.015, "ack": True}, "ack")
    eq(usbplan.parse_run("U-07b_p20_r-1.5"), {"cid": "U-07b", "period": 20, "rate": -0.015, "ack": False}, "plain")
    for bad in ("U-01_p30_r+0.0", "U-01_p20_r+2.0", "U-1_p20_r+0.0", "U-01_p20", "W-01_p20_r+0.0", "U-01_p20_r+0.0_x"):
        raises(lambda b=bad: usbplan.parse_run(b), ValueError, bad)


@test
def matrix_rows_are_w3s_90():
    import usbplan
    rows = usbplan.matrix_rows()
    eq(len(rows), 90, "rows (14 cases x 2 clocks x 3 rates + 6 U-09 second runs, W3 receipt)")
    keys = [k for k, _, _ in rows]
    eq(len(set(keys)), 90, "unique keys")
    acks = [(k, r, o) for k, r, o in rows if r.endswith("_ack")]
    eq(len(acks), 6, "ack rows")
    for k, r, o in acks:
        eq(o, ["--ack-of", r[:-4]], f"{k} options")
        if keys.index(r[:-4]) > keys.index(k):
            raise AssertionError(f"{k} listed before its first run")
    for k, r, o in rows:
        eq(k, r, "a matrix row's key is its W3 run name")
    want = {f"{c.cid}_p{p}_r{x * 100:+.1f}" for c in cases.all_cases() for p in (20, 25) for x in (-0.015, 0.0, 0.015)}
    eq({r for _, r, _ in rows if not r.endswith("_ack")}, want, "the W3 run tags")


# ---------------------------------------------------------------- the W3 script carried onto host_if actions
@test
def translate_w3_script():
    import usbplan
    text, meta = cases.script(case("U-01"), 20, 1.0, "usb_device.hex", RECS, 106)
    t = usbplan.translate(text)
    s_m = 256 + 106 + 1 + len(RECS) + 2           # cases.script: load, one wcfg per record, OSEL, Y, START
    eq(t["s_m"], s_m, "START cycle")
    eq(t["period"], 20, "period")
    eq(t["cfg"], [[0, a, v] for _, a, v in RECS] + [[3, 0x03, 0x0021]], "configuration in order")
    eq(t["regs"], [[0, 1, 5]], "Y = 5")
    eq(t["n_cycles"], meta["cycles"], "run length")
    eq([c for c, _, _ in t["ops"]], [s_m + 10 + k for k in range(7)], "op cycles (START + 10 ...)")
    eq(t["ops"][-1], [s_m + 16, "wevt", [0x20, 0]], "EV5 set")
    eq(t["ops"][0], [s_m + 10, "push", [0, 72]], "bit count word 8 + 8 * 8")
    eq(t["pads"]["uio_in_0"][:2], [[0, 0], [20000, 1]], "D+ at time 0 and the first K")
    raises(lambda: usbplan.translate(text + "op 9999 stop 0\n"), ValueError, "an unknown OP")
    raises(lambda: usbplan.translate(text.replace("period 20", "period 30")), ValueError, "a bad period")


@test
def actions_group_pushes():
    import usbplan
    ops = [[10, "push", [0, w]] for w in range(9)] + [[19, "wevt", [0x20, 0]], [20, "push", [0, 0xAAAA]]]
    eq(usbplan.rtl_actions(ops), [["push", list(range(8))], ["push", [8]], ["wevt", 0x20, 0], ["push", [0xAAAA]]],
       "XFER of at most 8 words, order kept")
    eq(usbplan.rtl_actions([]), [], "no ops")
    raises(lambda: usbplan.rtl_actions([[10, "push", [1, 5]]]), ValueError, "push to core 1")


@test
def line_events_equal_w3_pads():
    import usbplan
    c = case("U-03")
    for p, f in ((20, 0.985), (25, 1.015)):
        text, _ = cases.script(c, p, f, "usb_device.hex", RECS, 106)
        ev = usbplan.line_events(usbplan.translate(text)["pads"])
        sched = cases.host_schedule(c, f)
        pe, _ = cases.pad_events(sched, f)
        eq(ev[0], [0, 0, 1], "idle J at 0")
        times = sorted({t for pad in ("uio_in_0", "uio_in_1") for t, _ in pe[pad]})
        eq([e[0] for e in ev], times, "one event per change time")
        for t, dp, dm in ev:
            lv = {pad: [v for tt, v in pe[pad] if tt <= t][-1] for pad in ("uio_in_0", "uio_in_1")}
            eq((dp, dm), (lv["uio_in_0"], lv["uio_in_1"]), f"levels at {t}")


@test
def shift_rule():
    import usbplan
    eq(usbplan.shift_cycles(5000, 6000, 367, 383), max(5000 - 367, 6000 - 383) + 8, "the later of START and the last op")
    eq(usbplan.shift_cycles(5000, 5000, 367, 367), 5000 - 367 + 8, "no ops")
    raises(lambda: usbplan.shift_cycles(300, 300, 367, 367), ValueError, "RTL before the model")
    m = {"host": [{"name": "IN", "t0": 20000, "eop_end": 42667, "end": 43333, "expect": "DATA1"}], "cycles": 8800}
    s = usbplan.shift_meta(m, 92000)
    eq(s["host"][0]["t0"], 112000, "t0 moved")
    eq(s["host"][0]["eop_end"], 134667, "eop moved")
    eq(s["host"][0]["end"], 135333, "end moved")
    eq(m["host"][0]["t0"], 20000, "input not changed")
    raises(lambda: usbplan.shift_meta(m, 92000.5), ValueError, "half ns")


# ---------------------------------------------------------------- the v1:214 rate edge (device NCO)
@test
def nco_codes_spec():
    import usbplan
    eq(usbplan.nco_codes(20, 0.0), (0x2155, 0x5FFF), "50 MHz isa §6.14.2")
    eq(usbplan.nco_codes(25, 0.0), (0x1AAB, 0x4C01), "40 MHz isa §6.14.2")
    for clk in (20, 25):
        for dev, red in ((0.016, True), (-0.016, True), (0.014, False), (-0.014, False)):
            per, h = usbplan.nco_codes(clk, dev)
            eq(h, 3 * per - 1024, "H = 3 NCO_PER - 4 * 256")
            got = BIT / (per / 256 * clk) - 1
            if abs(got - dev) > 0.0002:
                raise AssertionError(f"clk {clk} dev {dev}: per {per} gives {got:+.5f}")
            eq(abs(got) > 0.015, red, f"clk {clk} dev {dev} outside +/-1.5 %")


@test
def nco_records_replaced():
    import usbplan
    out = usbplan.with_nco(RECS, 0x20CF, 0x6159)
    d = {n: v for n, _, v in out}
    eq((d["NCO_PER_L"], d["NCO_PER_H"], d["NCO_H_L"], d["NCO_H_H"]), (0x20CF, 0, 0x6159, 0), "NCO records")
    eq([(n, a) for n, a, _ in out], [(n, a) for n, a, _ in RECS], "names, addresses and order kept")
    eq({n: v for n, _, v in out if not n.startswith("NCO_")}, {n: v for n, _, v in RECS if not n.startswith("NCO_")},
       "other records kept")
    eq(usbplan.with_nco(RECS, 0x012345, 0x0)[2:4], [("NCO_PER_L", 0x02, 0x2345), ("NCO_PER_H", 0x03, 0x01)], "24 bit")
    raises(lambda: usbplan.with_nco(RECS[:2], 1, 1), ValueError, "records missing")


# ---------------------------------------------------------------- U-09 second run, state, verdict
@test
def ack_placement():
    import usbplan
    eq(usbplan.ack_t0_model(150000, 92000, 1.015), 150000 - 92000 + 4.0 * BIT / 1.015, "4 bits after the EOP")
    raises(lambda: usbplan.ack_t0_model(150000, 92000.5, 1.0), ValueError, "half-ns shift")


@test
def state_roundtrip():
    import usbplan
    import run_matrix as rm
    import pathlib
    import tempfile
    reads = {"flags": (1 << 4) | (1 << 3), "pc": 0x2A, "evt": 0x01}
    pops = [0x00E1, 0x2301, 0xFFFF, 0x4800]
    with tempfile.TemporaryDirectory() as td:
        p = pathlib.Path(td) / "state.txt"
        p.write_text(usbplan.state_text(reads, pops))
        st = rm.parse_state(p)
    eq(st["core0.ILL"], 1, "ILL")
    eq(st["core0.OVERRUN"], 1, "OVERRUN")
    eq(st["core0.UNDERRUN"], 0, "UNDERRUN 0 is the int 0, not the string '0'")
    eq(st["core0.PC"], 0x2A, "PC")
    eq(st["EVT"], 1, "EVT")
    eq(st["core0.RXF.COUNT"], 4, "count")
    eq([st[f"core0.RXF.{k}"] for k in range(4)], pops, "words")
    with tempfile.TemporaryDirectory() as td:
        p = pathlib.Path(td) / "state.txt"
        p.write_text(usbplan.state_text({"flags": 0, "pc": 0, "evt": 0}, []))
        st = rm.parse_state(p)
    eq((st["core0.ILL"], st["core0.RXF.COUNT"], st["EVT"]), (0, 0, 0), "all zero")


@test
def verdict_rule():
    import usbplan
    P, F, N = ("PASS", []), ("FAIL", ["x"]), ("n/a", [])
    eq(usbplan.verdict({"rc": P, "tx": P, "ka": N}, "pass"), ("PASS", True, []), "green")
    eq(usbplan.verdict({"rc": P, "tx": F, "ka": N}, "pass"), ("FAIL", False, ["tx"]), "one red")
    eq(usbplan.verdict({"rc": F, "tx": P}, "pass"), ("FAIL", False, ["rc"]), "rc red")
    eq(usbplan.verdict({"rc": P, "tx": F, "tr": F}, "red:tx"), ("FAIL", True, ["tr", "tx"]), "wanted red")
    eq(usbplan.verdict({"rc": P, "tr": F}, "red:tx"), ("FAIL", False, ["tr"]), "red, but not the wanted judge")
    eq(usbplan.verdict({"rc": F, "tx": F}, "red:tx"), ("FAIL", False, ["rc", "tx"]), "red with rc red is not wanted")
    eq(usbplan.verdict({"rc": P, "tx": P}, "red:tx"), ("PASS", False, []), "green when red is wanted")
    raises(lambda: usbplan.verdict({"rc": P}, "blue"), ValueError, "bad want")
    raises(lambda: usbplan.verdict({"tx": P}, "pass"), ValueError, "no rc column")



# ---------------------------------------------------------------- host reads after the run (rework 2, W9-UD F1-F3)
# Expected values written here from isa.md, not from a run: status word §6.13.5 (L5591-5605: [7:0] last byte if valid
# and n odd, [11:8] n, [13:12] PID[3:2], [14] CRC_OK, [15] STUFF_ERR); payload words §6.13.5 (bytes 2k in [7:0], 2k+1
# in [15:8]) and §6.13.4 L5536 (the CRC never enters the FIFO; 8 bytes = 4 words); FIFO_DEPTH 8 (L551, L1046); a push
# into a full RX FIFO is dropped and sets OVERRUN (L5614); event flags §6.14.4 table (L5873-5880); FLAGS read map
# A.9 (L10715: [2] UNDERRUN, [3] OVERRUN, [4] ILL).
@test
def host_status_word():
    import usbplan
    eq(usbplan.status_word(8, data1=False, crc_ok=True, stuff=False), 0x4800, "U-03: 8 bytes, DATA0, valid")
    eq(usbplan.status_word(8, data1=False, crc_ok=False, stuff=False), 0x0800, "CRC16 error")
    eq(usbplan.status_word(4, data1=False, crc_ok=False, stuff=True), 0x8400, "stuff error, 4 bytes")
    eq(usbplan.status_word(3, data1=True, crc_ok=True, stuff=False, last=0x3C), 0x633C, "DATA1, odd n: last byte")
    eq(usbplan.status_word(3, data1=True, crc_ok=False, stuff=False, last=0x3C), 0x2300, "odd n, invalid: no byte")


@test
def host_reads_table():
    import usbplan
    E = lambda *b: sum(1 << x for x in b)  # noqa: E731
    ok, bad, stf = 0x4800, 0x0800, 0x8400
    w_out = [0x2301, 0xFFFF, 0x7F80, 0xFE00]          # cases.P_OUT  01 23 FF FF 80 7F 00 FE
    w_set = [0x0680, 0x0100, 0x0000, 0x0008]          # cases.P_SETUP 80 06 00 01 00 00 08 00
    w_set2 = [0x0500, 0x0005, 0x0000, 0x0000]         # cases.P_SETUP2 00 05 05 00 00 00 00 00
    want = {
        ("U-01", False): (E(2), [], 0), ("U-02", False): (E(), [], 0),
        ("U-03", False): (E(0, 4), [0x00E1] + w_out + [ok], 0),
        ("U-04", False): (E(0), ([0x002D] + w_set + [ok] + [0x002D] + w_set2 + [ok])[:8], 1),
        ("U-05a", False): (E(0, 4), [0x00E1] + w_out + [bad], 0),
        ("U-05b", False): (E(0), [0x002D] + w_set + [bad], 0),
        ("U-06a", False): (E(5), [], 0), ("U-06b", False): (E(), [], 0),
        ("U-07a", False): (E(0, 4), [0x00E1, stf], 0), ("U-07b", False): (E(0), [0x002D, stf], 0),
        ("U-08a", False): (E(5), [], 0), ("U-08b", False): (E(), [], 0),
        ("U-09", False): (E(2), [], 0), ("U-09", True): (E(1), [], 0), ("U-10", False): (E(), [], 0)}
    for (cid, ack), (evt, rxf, ovr) in want.items():
        x = usbplan.expected_host_reads(cid, ack)
        eq((x["evt"], x["rxf"], x["overrun"], x["underrun"], x["ill"]), (evt, rxf, ovr, 0, 0), f"{cid} ack={ack}")
        if not x.get("cite"):
            raise AssertionError(f"{cid}: no spec citation")
    raises(lambda: usbplan.expected_host_reads("U-99", False), KeyError, "unknown case")
    raises(lambda: usbplan.expected_host_reads("U-01", True), KeyError, "ack run only for U-09")


@test
def host_read_findings():
    import usbplan
    x = usbplan.expected_host_reads("U-03", False)
    good = list(x["rxf"])
    eq(usbplan.host_read_findings(x, flags=0x0001, evt=0x11, pops=good), [], "match; FLAGS bit 0 (TOUT) not compared")
    f = usbplan.host_read_findings(x, flags=0, evt=0x10, pops=good)
    eq(len(f), 1, "EVT"); eq("EVT 0x10" in f[0] and "0x11" in f[0], True, f"EVT text {f}")
    f = usbplan.host_read_findings(x, flags=0x08, evt=0x11, pops=good)
    eq(len(f), 1, "OVERRUN"); eq("OVERRUN 1" in f[0], True, f"OVERRUN text {f}")
    eq(len(usbplan.host_read_findings(x, flags=0x04, evt=0x11, pops=good)), 1, "UNDERRUN")
    eq(len(usbplan.host_read_findings(x, flags=0x10, evt=0x11, pops=good)), 1, "ILL")
    f = usbplan.host_read_findings(x, flags=0, evt=0x11, pops=good[:-1])
    eq(len(f), 1, "RX FIFO"); eq("RX FIFO" in f[0] and "expected" in f[0], True, f"RX FIFO text {f}")
    eq(len(usbplan.host_read_findings(x, flags=0, evt=0x11, pops=good + [0])), 1, "extra word")
    u4 = usbplan.expected_host_reads("U-04", False)
    eq(usbplan.host_read_findings(u4, flags=0x08, evt=0x01, pops=list(u4["rxf"])), [], "U-04 with OVERRUN")
    eq(len(usbplan.host_read_findings(u4, flags=0x00, evt=0x01, pops=list(u4["rxf"]))), 1, "U-04 without OVERRUN")


# rework 3 (W9-UD round 2, F4): CHIP_STAT[3] ATTN (isa A.9 L10724) must read 0 after every USB run: ATTN has no source
# other than the divergence latch (§2.19 L1528; §8.9.5 L7548 ATTN = latch kind != empty; §6.14.4 L5850 "ATTN stays
# divergence-only"), and a USB run in DRIVE with the USB firmware (no ASSERT or FAIL) and ILL = 0 latches nothing.
@test
def host_attn():
    import usbplan
    for cid, ack in (("U-01", False), ("U-03", False), ("U-04", False), ("U-09", True), ("U-10", False)):
        eq(usbplan.expected_host_reads(cid, ack)["attn"], 0, f"{cid} attn")
    x = usbplan.expected_host_reads("U-03", False)
    eq(usbplan.attn_findings(x, 0x0000), [], "ATTN 0")
    eq(usbplan.attn_findings(x, 0x0001), [], "OP_REJ alone is column rej's, not ATTN")
    eq(usbplan.attn_findings(x, 0x0004), [], "LISTEN alone is not ATTN")
    f = usbplan.attn_findings(x, 0x0008)
    eq(len(f), 1, "ATTN 1"); eq("ATTN 1" in f[0] and "CHIP_STAT 0x0008" in f[0], True, f"text {f}")
    eq(len(usbplan.attn_findings(x, 0x000F)), 1, "ATTN with other bits")


# ---------------------------------------------------------------- W9-U-HR: host reads, default-deny (W9-Q16 (a))
# Contract of hostread.py (docs/plans/w9/u/DISPATCH-HR.md, DESIGN-REVIEW-20261217.md §2), written here before it:
#   REGS[name] = {"width": W, "src": path in result.json, "fields": [{"name", "lo", "hi", "kind": EXPECT|OPEN,
#                 "value": int or a key of usbplan.expected_host_reads, "cites": [(isa line, quoted phrase)], "why"}]}
#   layout_problems(regs, isa_lines) -> [] iff every bit of every register is disposed exactly once, every field has
#                 a kind, an EXPECT a value, every field a cite whose phrase is on its isa.md line
#   judge_reads(res, cid, ack) -> {"hr": findings, "rc": findings} (closure walk + full-word compares)
#   premise_findings(vcd_text, res, clk_ns) -> findings (BUSY and LISTEN premises from the pin dump)
# The OPEN set below is the ruling's (review §2: only FLAGS 0, 1, 5-8 and PC[PCW-1:0]; PCW = 8, isa L543); every
# other bit of every read must red when flipped. The derived fields never decide.
OPEN_RULED = {("info", "pc"): set(range(8)), ("info", "finish", "flags"): {0, 1, 5, 6, 7, 8}}
REG_PATHS = [("info", "evt"), ("info", "pc"), ("info", "finish", "flags"), ("info", "finish", "chip_stat"),
             ("info", "finish", "hif_err")]
DERIVED = {"ill": 1, "overrun": None, "op_rej": 1, "drained": False}   # None: flip the expected value
KINDS = [("U-01", False), ("U-02", False), ("U-03", False), ("U-04", False), ("U-05a", False), ("U-05b", False),
         ("U-06a", False), ("U-06b", False), ("U-07a", False), ("U-07b", False), ("U-08a", False), ("U-08b", False),
         ("U-09", False), ("U-09", True), ("U-10", False)]


def isa_lines():
    with open(os.path.join(REPO, "docs", "specs", "isa.md"), encoding="utf-8") as f:
        return f.read().split("\n")


def make_result(cid, ack):
    """a good result.json of case cid as usb_tests.py writes it (keys and shape: usb_tests.py, gcrtl.Run.finish and
    .pop), every read at its spec value from usbplan.expected_host_reads; OPEN bits 0, PC 0x02"""
    import usbplan
    x = usbplan.expected_host_reads(cid, ack)
    n = len(x["rxf"])
    frames = [[31280, n, min(8, n)]] + ([[32444, 0, 0]] if n else [])   # A.6.8: CNT rx_avail, eff_rx = min(n_rx, it)
    return {"run": "R", "proto": "usb", "seed": 20261206, "params": {"setting": "good"}, "complete": True,
            "error": None,
            "info": {"shift_cycles": 17497, "shift_ns": 349940, "s_r": 17866, "c_last_r": 17866, "end": 30284,
                     "evt": x["evt"], "pc": 2,
                     "finish": {"flags": x["overrun"] << 3, "ill": 0, "overrun": x["overrun"], "chip_stat": 0,
                                "op_rej": 0, "hif_err": 0, "drained": True},
                     "stim_events": 208},
            "origin_ps": 330000, "origin_tb_cyc": 17, "s_r": 17866, "pushes": [], "pops": list(x["rxf"]),
            "poplog": frames, "notes": [], "frames": 22, "wall_s": 30.3}


def at(d, path):
    for k in path[:-1]:
        d = d[k]
    return d


def sweep(judge):
    """judge(res, cid, ack) -> findings (empty = PASS). Every single-bit flip of every read, of every RX FIFO word and
    of every pop frame's rx_avail, over the 15 case kinds, and every derived field alone -> (misses, false_reds):
    misses = flips that should red and did not, false_reds = OPEN-bit or derived-field flips that red, and good
    results that red; as sorted lists of (what, bit, kinds)"""
    import copy
    miss, false = {}, {}
    for cid, ack in KINDS:
        kind = cid + ("ack" if ack else "")
        good = make_result(cid, ack)
        if judge(copy.deepcopy(good), cid, ack):
            false.setdefault(("good result", -1), []).append(kind)
        for path in REG_PATHS:
            for b in range(16):
                r = copy.deepcopy(good)
                at(r, path)[path[-1]] ^= 1 << b
                red = bool(judge(r, cid, ack))
                want = b not in OPEN_RULED.get(path, ())
                if red != want:
                    (miss if want else false).setdefault((".".join(path[1:]), b), []).append(kind)
        for k in range(len(good["pops"])):
            for b in range(16):
                r = copy.deepcopy(good)
                r["pops"][k] ^= 1 << b
                if not judge(r, cid, ack):
                    miss.setdefault((f"pops[{k}]", b), []).append(kind)
        for k in range(len(good["poplog"])):
            for b in range(4):
                r = copy.deepcopy(good)
                r["poplog"][k][1] ^= 1 << b
                if not judge(r, cid, ack):
                    miss.setdefault((f"poplog[{k}].rx_avail", b), []).append(kind)
        for key, v in DERIVED.items():
            r = copy.deepcopy(good)
            r["info"]["finish"][key] = (1 - good["info"]["finish"][key]) if v is None else v
            if judge(r, cid, ack):
                false.setdefault((f"finish.{key} (derived)", -1), []).append(kind)
    fmt = lambda m: sorted((w, b, ",".join(ks)) for (w, b), ks in m.items())  # noqa: E731
    return fmt(miss), fmt(false)


def new_judge(res, cid, ack):
    import hostread
    return hostread.judge_reads(res, cid, ack)["hr"]


@test
def hr_layout_complete():
    import hostread
    eq(hostread.layout_problems(hostread.REGS, isa_lines()), [], "problems")
    for name, w in (("EVT", 16), ("PC", 16), ("FLAGS", 16), ("CHIP_STAT", 16), ("HIF_ERR", 16), ("RXW", 16),
                    ("XCNT", 4)):
        eq(hostread.REGS[name]["width"], w, f"{name} width")


def file_line(path, ln):
    """line ln (1-based) of the repository file path, or None when the file or the line does not exist"""
    full = os.path.join(REPO, path)
    if os.path.isabs(path) or not os.path.isfile(full):
        return None
    with open(full, encoding="utf-8", errors="replace") as fh:
        lines = fh.read().split("\n")
    return lines[ln - 1] if isinstance(ln, int) and 1 <= ln <= len(lines) else None


@test
def hr_cites_in_isa():
    """each cite is either (isa line, phrase): the quoted phrase is on that line of docs/specs/isa.md, or a non-spec
    reference (repository path, line, phrase): the file exists, the line exists and holds the phrase, and the path is
    not isa.md (checked here directly, not through layout_problems)"""
    import hostread
    lines = isa_lines()
    n = 0
    for name, reg in hostread.REGS.items():
        for f in reg["fields"]:
            eq(any(len(c) == 2 for c in f["cites"]), True, f"{name}.{f['name']} has an isa cite")
            for c in f["cites"]:
                n += 1
                if len(c) == 2:
                    ln, phrase = c
                    eq(phrase in lines[ln - 1], True, f"{name}.{f['name']} L{ln} {phrase!r}")
                else:
                    path, ln, phrase = c
                    eq(path != "docs/specs/isa.md", True, f"{name}.{f['name']}: a non-spec reference names isa.md")
                    got = file_line(path, ln)
                    eq(got is not None, True, f"{name}.{f['name']}: {path}:{ln} does not exist")
                    eq(phrase in got, True, f"{name}.{f['name']}: {path}:{ln} {phrase!r}")
    eq(n >= 30, True, f"{n} cites")


# W9-Q18 (a), 2026-12-17: the OPEN bits stay OPEN; their reason is that the spec defines them by the firmware path
# (§2.9.2; PC: the state table row), the host protocol (§6.14.4) does not use them, and the lockstep S11 pk-u
# compares them every cycle against the independent reference model. So each OPEN field cites its definition line
# in isa.md and the two non-spec references below, and its reason names the ruling.
OPEN_DEF = {"TOUT": 1019, "BITC": 1011, "CRC_OK": 1013, "STUFF_ERR": 1014, "PKT_EOP": 1015, "BARE_EOP": 1016, "PC": 628}
LOCKSTEP_REFS = {("tools/lockstep/src/names.ml", 9), ("docs/plans/w7-s11/raw/l3-20261216035536.txt", 41)}


@test
def hr_open_reasons():
    import hostread
    seen = set()
    for name, reg in hostread.REGS.items():
        for f in reg["fields"]:
            if f["kind"] != "OPEN":
                continue
            seen.add(f["name"])
            isa = {c[0] for c in f["cites"] if len(c) == 2}
            refs = {(c[0], c[1]) for c in f["cites"] if len(c) == 3}
            eq(OPEN_DEF.get(f["name"]) in isa, True, f"{name}.{f['name']}: definition line {OPEN_DEF.get(f['name'])}")
            eq(5848 in isa, True, f"{name}.{f['name']}: host protocol line 5848")
            eq(LOCKSTEP_REFS <= refs, True, f"{name}.{f['name']}: lockstep references {sorted(refs)}")
            eq("W9-Q18 (a)" in f["why"] and "lockstep" in f["why"], True, f"{name}.{f['name']} why: {f['why']!r}")
    eq(seen, set(OPEN_DEF), "OPEN fields")


@test
def hr_open_set():
    """OPEN bits are exactly the ruling's: FLAGS 0, 1, 5-8 and PC[7:0]; every other read bit EXPECT"""
    import hostread
    src = {"EVT": ("info", "evt"), "PC": ("info", "pc"), "FLAGS": ("info", "finish", "flags"),
           "CHIP_STAT": ("info", "finish", "chip_stat"), "HIF_ERR": ("info", "finish", "hif_err")}
    for name, reg in hostread.REGS.items():
        opn = set()
        for f in reg["fields"]:
            if f["kind"] == "OPEN":
                opn |= set(range(f["lo"], f["hi"] + 1))
        eq(opn, OPEN_RULED.get(src.get(name), set()), f"{name} OPEN bits")


@test
def hr_layout_planted():
    """the completeness check reds on planted tables: an undisposed bit, a bit disposed twice, an OPEN without cite,
    a cite whose phrase is not on its line, an EXPECT without a value"""
    import copy
    import hostread
    lines = isa_lines()

    def planted(edit):
        r = copy.deepcopy(hostread.REGS)
        edit(r)
        return " | ".join(hostread.layout_problems(r, lines))

    def field(r, reg, name):
        return next(f for f in r[reg]["fields"] if f["name"] == name)
    p = planted(lambda r: r["CHIP_STAT"]["fields"].remove(field(r, "CHIP_STAT", "BUSY")))
    eq("CHIP_STAT" in p and "bit 1" in p, True, f"undisposed bit: {p!r}")
    p = planted(lambda r: r["FLAGS"]["fields"].append(dict(field(r, "FLAGS", "OVERRUN"), name="DUP")))
    eq("FLAGS" in p and "bit 3" in p, True, f"bit twice: {p!r}")
    p = planted(lambda r: field(r, "FLAGS", "TOUT").update(cites=[]))
    eq("TOUT" in p and "cite" in p, True, f"OPEN without cite: {p!r}")
    p = planted(lambda r: field(r, "CHIP_STAT", "ATTN").update(cites=[(10724, "ATTN is a FIFO flag")]))
    eq("ATTN" in p and "L10724" in p, True, f"cite phrase not on its line: {p!r}")
    p = planted(lambda r: field(r, "HIF_ERR", "PROG_REF").update(value=None))
    eq("PROG_REF" in p, True, f"EXPECT without value: {p!r}")
    p = planted(lambda r: field(r, "FLAGS", "BITC")["cites"].append(("tools/lockstep/src/no_such.ml", 9, "BITC")))
    eq("BITC" in p and "no_such.ml" in p, True, f"non-spec reference to a missing file: {p!r}")
    p = planted(lambda r: field(r, "FLAGS", "TOUT")["cites"].append(("tools/lockstep/src/names.ml", 99999, "TOUT")))
    eq("TOUT" in p and "99999" in p, True, f"non-spec reference past the end of its file: {p!r}")
    p = planted(lambda r: field(r, "PC", "PC")["cites"].append(("tools/lockstep/src/names.ml", 9, "no such phrase")))
    eq("PC" in p and "no such phrase" in p, True, f"non-spec reference whose phrase is not on its line: {p!r}")


@test
def hr_sweep():
    """review §4: every non-OPEN bit of every read reds, every OPEN bit and every derived field does not, over the 15
    case kinds; the 15 good results pass"""
    miss, false = sweep(new_judge)
    eq(miss, [], "misses")
    eq(false, [], "false reds")


@test
def hr_closure():
    """read-set closure: an unknown key, a missing read, a read of the wrong type -> hr FAIL; bench notes -> rc"""
    import hostread
    r = make_result("U-03", False)
    eq(hostread.judge_reads(r, "U-03", False), {"hr": [], "rc": []}, "good")
    for edit, what in ((lambda r: r["info"]["finish"].update(rec_stat=0), "rec_stat"),
                       (lambda r: r["info"].update(div_a=0), "div_a"),
                       (lambda r: r.update(extra_reads=[1]), "extra_reads"),
                       (lambda r: r["info"].pop("pc"), "pc"),
                       (lambda r: r["info"]["finish"].pop("chip_stat"), "chip_stat"),
                       (lambda r: r.pop("poplog"), "poplog"),
                       (lambda r: r["info"].update(evt="0x11"), "evt"),
                       (lambda r: r["info"]["finish"].update(flags=True), "flags"),
                       (lambda r: r["pops"].append(0x10000), "pops")):
        r = make_result("U-03", False)
        edit(r)
        hr = " | ".join(hostread.judge_reads(r, "U-03", False)["hr"])
        eq(what in hr, True, f"{what}: {hr!r}")
    r = make_result("U-03", False)
    r["notes"] = ["TX FIFO not empty"]
    eq(bool(hostread.judge_reads(r, "U-03", False)["rc"]), True, "notes")


@test
def hr_pop_frames():
    """XFER pop frames (A.6.8: CNT rx_avail = the RX FIFO count, eff_rx = min(n_rx = 8, rx_avail)): U-04 8 words then
    an empty frame; U-02 one empty frame; inconsistent eff_rx or a pop count that is not the sum of eff_rx red"""
    import hostread
    for cid, frames in (("U-04", [[1, 8, 8], [2, 0, 0]]), ("U-02", [[1, 0, 0]]), ("U-03", [[1, 6, 6], [2, 0, 0]])):
        r = make_result(cid, False)
        r["poplog"] = frames
        eq(hostread.judge_reads(r, cid, False)["hr"], [], cid)
    r = make_result("U-02", False)
    r["poplog"] = [[1, 0, 0], [2, 0, 0]]
    eq(bool(hostread.judge_reads(r, "U-02", False)["hr"]), True, "an extra pop frame")
    r = make_result("U-04", False)
    r["poplog"][0][2] = 7
    eq(bool(hostread.judge_reads(r, "U-04", False)["hr"]), True, "eff_rx != min(8, rx_avail)")
    r = make_result("U-03", False)
    r["pops"] = r["pops"][:5]
    eq(bool(hostread.judge_reads(r, "U-03", False)["hr"]), True, "pops shorter than eff_rx")


@test
def hr_messages():
    """the finding texts of the reads W9-U compared before keep their wording (kept calibration verdicts stay
    comparable); the new fields name themselves"""
    import hostread

    def hr(cid, edit):
        r = make_result(cid, False)
        edit(r)
        return hostread.judge_reads(r, cid, False)["hr"]
    eq(hr("U-08a", lambda r: r["info"].update(evt=0)), ["EVT 0x00, expected 0x20 (EV5 IN ready clear)"], "EVT")
    eq(hr("U-04", lambda r: r["info"]["finish"].update(flags=0)), ["OVERRUN 0, expected 1 (FLAGS 0x0000)"], "OVR")
    eq(hr("U-03", lambda r: r["info"]["finish"].update(chip_stat=8)),
       ["ATTN 1, expected 0 (CHIP_STAT 0x0008; ATTN is divergence-only, isa L1528, L5850, L7548)"], "ATTN")
    eq(hr("U-02", lambda r: r.update(pops=[0x00E1], poplog=[[1, 1, 1], [2, 0, 0]])),
       ["RX FIFO 00E1, expected empty", "XFER pop frames (rx_avail/eff_rx) 1/1 0/0, expected 0/0"], "RX")
    m = " | ".join(hr("U-03", lambda r: r["info"]["finish"].update(chip_stat=2)))
    eq("BUSY 1, expected 0 (CHIP_STAT 0x0002" in m, True, m)
    m = " | ".join(hr("U-03", lambda r: r["info"].update(evt=0x111)))
    eq("EVT[15:8] 0x01, expected 0x00" in m and "()" not in m, True, m)
    m = " | ".join(hr("U-02", lambda r: r["info"]["finish"].update(flags=0x8000)))
    eq("FLAGS[15:9]" in m, True, m)


def vcd(rst=((0, 0), (300000, 1)), ui=((0, 0),)):
    out = ["$timescale", "\t1ps", "$end", "$scope module tb_host $end", "$var reg 1 \" rst_n $end",
           "$var wire 5 # ui_lo [4:0] $end", "$upscope $end", "$enddefinitions $end"]
    ev = sorted([(t, f"{v}\"") for t, v in rst] + [(t, f"b{v:b} #") for t, v in ui])
    for t, c in ev:
        out += [f"#{t}", c]
    out.append("#700000000")
    return "\n".join(out) + "\n"


@test
def hr_premises():
    """BUSY = 0 needs one rst_n rise and the run end >= R + 256 (isa L1649 scrub R ... R+SCRUB_CYCLES-1, L1647 R at the
    2nd edge sampling rst_n = 1); LISTEN = 0 needs ui_in[4] = 0 all run (L1312); a failed premise is a finding"""
    import hostread
    r = make_result("U-03", False)     # origin 330 ns, end 30284 cycles at 20 ns: far past the scrub
    eq(hostread.premise_findings(vcd(), r, 20.0), [], "good")
    eq(bool(hostread.premise_findings(vcd(rst=((0, 0), (300000, 1), (400000, 0), (500000, 1))), r, 20.0)), True,
       "second reset")
    eq(bool(hostread.premise_findings(vcd(rst=((0, 0),)), r, 20.0)), True, "no release")
    eq(bool(hostread.premise_findings(vcd(ui=((0, 0), (900000, 0x10), (950000, 0))), r, 20.0)), True, "ui_in[4] 1")
    eq(bool(hostread.premise_findings(vcd(ui=((0, 0x0F),)), r, 20.0)), False, "ui_in[3:0] do not matter")
    r["info"]["end"] = 200         # 330 ns + 200 cycles < 300 ns + (256 + 3) cycles
    eq(bool(hostread.premise_findings(vcd(), r, 20.0)), True, "reads during the scrub")

def main():
    npass = nfail = 0
    for fn in RESULTS:
        try:
            fn()
            print(f"PASS {fn.__name__}")
            npass += 1
        except Exception as e:  # noqa: BLE001 - every exception is a failing test
            print(f"FAIL {fn.__name__}: {type(e).__name__}: {e}")
            tb = traceback.format_exc().strip().splitlines()
            print("    " + " | ".join(tb[-3:])[:400])
            nfail += 1
    print(f"USBPLAN-OFFLINE SUMMARY pass={npass} fail={nfail} impl={IMPL}")
    return 1 if nfail else 0


if __name__ == "__main__":
    sys.exit(main())
