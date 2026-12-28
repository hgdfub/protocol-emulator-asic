#!/usr/bin/env python3
"""Offline tests of the tier-B B2 judges (W11-JUDGE-B2, role 己; docs/plans/w11/judge-b2/PROFILE.md). Pure Python, no
sigrok, no simulator. Expected values are written here by hand from PROFILE.md and its sources (NEC: [V] Vishay 80071,
[R] Renesas AN-1184; Wiegand: [F] Farpointe 01546-002 quoting SIA AC-01; quadrature: [H] HCTL-2032; pulse capture:
INTERFACE.md), with this file's own waveform builders, not from the modules under test.
One PASS/FAIL line per test, then "B2-OFFLINE SUMMARY pass=N fail=M impl=DIR"; exit 1 on any failure.
  B2_IMPL=DIR  import the modules from DIR (default: test/judges/tb_b2); tests/stubs = the red run
Run locally only through tools/hostguard/hostguard.sh python3 -I."""
import gzip
import json
import math
import os
import sys
import tempfile
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)
REPO = os.path.abspath(os.path.join(PKG, "..", "..", ".."))
IMPL = os.path.abspath(os.environ.get("B2_IMPL", PKG))
os.environ.setdefault("HOST_REPO", REPO)
sys.path.insert(0, IMPL)
sys.path.insert(1, os.path.join(REPO, "test", "judges"))
sys.path.insert(2, os.path.join(REPO, "test", "host"))
sys.path.insert(3, os.path.join(REPO, "tools", "gd", "tests", "cal"))
import vcd1  # noqa: E402  (W3, unchanged)
import b2rows  # noqa: E402
import b2plan  # noqa: E402
import b2check  # noqa: E402
import b2sig  # noqa: E402
import b2pins  # noqa: E402
import vcdthin  # noqa: E402
import b2judge  # noqa: E402

ROWS_JSON = os.path.join(REPO, "docs", "plans", "w11", "judge-b2", "lists", "rows.json")
RESULTS = []
CP, CH = 26325, 8775          # this file's carrier: 1053 and 351 cycles (38 kHz, duty 1/3; [V] V4)


def test(fn):
    RESULTS.append(fn)
    return fn


def eq(got, want, what=""):
    if got != want:
        raise AssertionError(f"{what}: got {got!r}, expected {want!r}")


def truthy(x, what=""):
    if not x:
        raise AssertionError(f"{what}: got {x!r}, expected something non-empty")


def falsy(x, what=""):
    if x:
        raise AssertionError(f"{what}: got {x!r}, expected nothing")


def raises(fn, exc=ValueError, what=""):
    try:
        fn()
    except exc:
        return
    raise AssertionError(f"{what}: no {exc.__name__}")


def rows():
    return b2rows.load(ROWS_JSON)


# ---------------------------------------------------------------- this file's own builders
def burst(t, length, cp=CP, ch=CH):
    """carrier pulses from t: one pulse per carrier period that starts inside the burst window"""
    out = []
    for i in range(math.ceil(length / cp)):
        out += [(t + i * cp, 1), (t + i * cp + ch, 0)]
    return out


def nec_tx_led(t0, kind, w0=0, w1=0, leader=9000000, space=None, bitd=None, burst_len=560000, cp=CP, ch=CH):
    """LED changes of one NEC transmission starting at t0 ([V] V2-V6, [R] R1-R5)"""
    ev = burst(t0, leader, cp, ch)
    if kind == "R":
        return ev + burst(t0 + (space or 11250000), burst_len, cp, ch)
    b = t0 + (space or 13500000)
    bits = [(w0 >> i) & 1 for i in range(16)] + [(w1 >> i) & 1 for i in range(16)]
    for i, x in enumerate(bits):
        ev += burst(b, burst_len, cp, ch)
        d = (bitd or {}).get(i, 2250000 if x else 1125000)
        b += d
    return ev + burst(b, burst_len, cp, ch)


def wave(ch, end, extra=None):
    """a pad wave: every pad of the adapter's view, 0 unless given"""
    names = ([f"ui_in_{k}" for k in range(5)] + [f"uio_in_{j}" for j in range(8)] + [f"uo_out_{k}" for k in range(7)]
             + [f"uio_out_{j}" for j in range(8)] + [f"uio_oe_{j}" for j in range(8)])
    out = {}
    for n in names:
        lst = [(0, 0)]
        for t, v in sorted((extra or {}).get(n, [])):
            if t == 0:
                lst = [(0, v)]
            elif lst[-1][1] != v:
                lst.append((t, v))
        out[n] = lst
    for n, lst in ch.items():
        out[n] = lst
    return vcd1.Wave(out, end)


def led_wave(led, end, oe_at=50000):
    return wave({"uio_out_0": norm([(0, 0)] + [(t, v) for t, v in led]), "uio_oe_0": [(0, 0), (oe_at, 1)]}, end)


def norm(ch):
    out = []
    for t, v in sorted(ch):
        if not out or out[-1][1] != v:
            out.append((t, v))
    return out


# ---------------------------------------------------------------- rows (PROFILE §1-§5)
@test
def rows_load():
    r = rows()
    eq(sorted(r), sorted(["NTX-01", "NTX-02", "NTX-03", "NTX-GL", "NRX-01", "NRX-02", "NRX-03", "NRX-BAD", "NRX-GL", "WG-01",
                          "WG-02", "WG-LIM", "WG-SLOW", "WG-GL", "QD-01", "QD-02", "QD-LIM", "QD-BAD", "PC-01", "PC-02",
                          "PC-OVR"]), "row ids")
    eq(sorted(k for k, v in r.items() if v["gl"]), ["NRX-GL", "NTX-GL", "PC-01", "QD-01", "WG-GL"], "gate-level rows")
    for k, v in r.items():
        if v["gl"]:
            truthy(v["end_ns"] <= 12500000, f"{k} <= 500,000 cycles")
            # r4: the schedule plus the load and finish of a firmware run (11,938 cycles measured on NRX-GL at
            # a58aeb9aa, main 2026-12-22; rounded up to 12,000) stays inside 500,000 cycles (tier-B PLAN TB-3)
            truthy(v["end_ns"] // 25 + 12000 <= 500000, f"{k}: schedule + 12,000 cycles of load and finish <= 500,000")
    eq(sorted(k for k, v in r.items() if v["label"] == "limit"), ["NRX-02", "NRX-03", "NTX-02", "QD-LIM", "WG-LIM"],
       "limit rows")


@test
def rows_bad_refused():
    r = json.load(open(ROWS_JSON))["rows"]
    x = json.loads(json.dumps(r["WG-01"]))
    x["frames"][0]["tpw_ns"] = 19000                                    # below SIA 20 us ([F] F2)
    raises(lambda: b2rows.validate_row("X", x), what="Tpw 19 us")
    x = json.loads(json.dumps(r["WG-01"]))
    x["tr_ns"] = [1000000, 7000000]                                     # not the computed window
    raises(lambda: b2rows.validate_row("X", x), what="TR window")
    x = json.loads(json.dumps(r["PC-01"]))
    x["end_ns"] = 260000                                                # last edge at 259.5 us
    raises(lambda: b2rows.validate_row("X", x), what="end before the last event + 20 us")
    x = json.loads(json.dumps(r["NRX-01"]))
    x["extra"] = 1
    raises(lambda: b2rows.validate_row("X", x), what="unknown key")


@test
def nec_words_and_records():
    # standard NEC: word 0 = addr + (~addr << 8), word 1 = cmd + (~cmd << 8) (IF; [V] V3, V5)
    eq(b2rows.nec_words(0x41, 0xA6), [0xBE41, 0x59A6], "0x41/0xA6")
    eq(b2rows.nec_words(0x00, 0x00), [0xFF00, 0xFF00], "0x00/0x00")
    eq(b2rows.nec_words(0xFF, 0xFF), [0x00FF, 0x00FF], "0xFF/0xFF")
    r = rows()
    eq(b2rows.nec_rx_expected(r["NRX-01"]), [0x0001, 0xBE41, 0x59A6, 0x0002], "NRX-01")
    eq(b2rows.nec_rx_expected(r["NRX-02"]), [0x0001, 0xFF00, 0xFF00], "NRX-02")
    eq(b2rows.nec_rx_expected(r["NRX-03"]), [0x0001, 0x00FF, 0x00FF], "NRX-03")
    eq(b2rows.nec_rx_expected(r["NRX-BAD"]), [0x0003, 0x0001, 0xED12, 0xCB34], "NRX-BAD")
    eq(b2rows.nec_rx_expected(r["NRX-GL"]), [0x0002], "NRX-GL")
    eq(b2rows.nec_tx_pushes(r["NTX-01"]), [(100000, [0x0000, 0x00FF, 0x00FF]), (108100000, [0x0001])], "NTX-01 pushes")
    eq(b2rows.nec_tx_pushes(r["NTX-02"]), [(100000, [0x0000, 0xFF00, 0xFF00]), (75000000, [0x0001])], "NTX-02 (r3)")
    two = dict(r["NTX-02"], cmds=[dict(r["NTX-02"]["cmds"][0]), dict(r["NTX-02"]["cmds"][1], at_ns=100000)])
    eq(b2rows.nec_tx_pushes(two), [(100000, [0x0000, 0xFF00, 0xFF00, 0x0001])], "two commands at one time: one XFER")
    eq(b2rows.nec_tx_expected(r["NTX-01"]), [("F", 0x00FF, 0x00FF), ("R",)], "NTX-01 expected")
    # r4 (Q-B2-7 (b)): NTX-03 queues a frame 0x5A/0x3C and a repeat in one XFER
    eq(b2rows.nec_tx_pushes(r["NTX-03"]), [(100000, [0x0000, 0xA55A, 0xC33C, 0x0001])], "NTX-03 one XFER")
    eq(b2rows.nec_tx_expected(r["NTX-03"]), [("F", 0xA55A, 0xC33C), ("R",)], "NTX-03 expected")


@test
def nec_rx_stimulus():
    r = rows()
    init, ch = b2rows.stimulus(r["NRX-GL"])
    eq(init, {"ui_in_0": 1}, "idle high")
    # r4: repeat code at 0.2 ms, scale 0.96: 8.64 ms burst, 2.16 ms space, 537.6 us burst ([R] R4 x 0.96); snapped
    eq(ch, [(200010, "ui_in_0", 0), (8840010, "ui_in_0", 1), (11000010, "ui_in_0", 0), (11537610, "ui_in_0", 1)],
       "NRX-GL edges")
    init, ch = b2rows.stimulus(r["NRX-02"])
    falls = [t for t, _, v in ch if v == 0]
    eq(len(falls), 34, "leader + 32 bits + final burst")
    # scale 0.92: leader start -> first data burst 13.5 ms * 0.92 = 12.42 ms; address 0x00 -> bit 0 is "0": 1.035 ms
    eq(falls[1] - falls[0], 12420000, "x0.92 leader distance")
    eq(falls[2] - falls[1], 1035000, "x0.92 zero bit")
    eq(falls[10] - falls[9], 2070000, "x0.92 one bit (bit 8 = ~0x00 bit 0)")
    init, ch = b2rows.stimulus(r["NRX-BAD"])
    falls = [t for t, _, v in ch if v == 0]
    # bad: leader, bits 0..2 of 0x12 (0, 1, 0), the burst that starts bit 3, a 6 ms space after it, one burst
    eq([falls[k + 1] - falls[k] for k in range(5)], [13500000, 1125000, 2250000, 1125000, 6560000], "bad frame")


@test
def wiegand_format():
    # [F] F6: b1 even parity over b2-b13, b2-b9 facility (MSB first), b10-b25 ID (MSB first), b26 odd over b14-b25.
    # facility 123 = 01111011, ID 4567 = 0001000111010111: b2-b13 hold 7 ones -> b1 = 1; b14-b25 hold 7 ones -> b26 = 0
    eq(b2rows.wiegand26(123, 4567), "10111101100010001110101110", "26-bit 123/4567")
    # facility 5 = 00000101, ID 300 = 0000000100101100: b2-b13 hold 2 ones -> b1 = 0; b14-b25 hold 4 ones -> b26 = 1
    # ("0" + "00000101" + "0000000100101100" + "1"; r1 of this line had the ID bits mis-joined, see raw/offline-green.txt)
    eq(b2rows.wiegand26(5, 300), "00000010100000001001011001", "26-bit 5/300")
    # records (IF): full 16-bit groups (first bit at [15]), the rest right-aligned, the count
    eq(b2rows.wg_words("10111101100010001110101110"), [0xBD88, 0x03AE, 26], "26 bits")
    eq(b2rows.wg_words("1"), [0x0001, 1], "1 bit")
    eq(b2rows.wg_words("1011001110001111"), [0xB38F, 0x0000, 16], "16 bits")
    eq(b2rows.wg_words("01101001110001011"), [0x69C5, 0x0001, 17], "17 bits")
    eq(b2rows.wg_words("0" * 26), [0x0000, 0x0000, 26], "26 zeros")
    eq(b2rows.wg_words("1" * 26), [0xFFFF, 0x03FF, 26], "26 ones")
    r = rows()
    eq(b2rows.wg_expected(r["WG-01"]), [0xBD88, 0x03AE, 26], "WG-01")
    # WG-02 third frame: bit 1 inverted (parity error, reported as received)
    eq(b2rows.wg_expected(r["WG-02"])[6:], [0x3D88, 0x03AE, 26], "WG-02 parity error frame")
    eq(len(b2rows.wg_expected(r["WG-LIM"])), 2 + 3 + 3 + 4 + 4, "WG-LIM words")
    # TR window WG-01: start-to-start 1.1 ms; last pulse at 0.5 + 25 * 1.1 = 28 ms, end 36 ms, 1 ms margin -> 7 ms
    eq(b2rows.wg_window(r["WG-01"]), (1100000, 7000000), "WG-01 TR window")
    eq(b2rows.wg_bitwidth(r["WG-SLOW"]), 32, "WG-SLOW sigrok bit width")


@test
def quad_expected_counts():
    r = rows()
    # [H] H1-H3: x4, A leading B counts up; X is 16 bits (IF): differences mod 2**16
    eq(b2rows.quad_expected(r["QD-01"]), [(1, 100), (2, 65536 - 40)], "QD-01")
    eq(b2rows.quad_expected(r["QD-02"]), [(1, 65536 - 3), (2, 0), (3, 5)], "QD-02")
    eq(b2rows.quad_expected(r["QD-LIM"]), [(1, 17500), (2, 17500), (3, 17500), (4, 65536 - 10000), (5, 17500),
                                           (6, 17500)], "QD-LIM")
    eq(b2rows.quad_expected(r["QD-BAD"]), [(1, 10), (3, 10)], "QD-BAD (the pair across the double step skipped)")
    init, ch = b2rows.stimulus(r["QD-01"])
    eq(init, {"ui_in_0": 0, "ui_in_1": 0}, "QD-01 init")
    # first up step from (0, 0): A rises ([H] H3: 00 -> 10); 10 us per transition, first at 20 + 30 us
    eq(ch[:3], [(50010, "ui_in_0", 1), (60010, "ui_in_1", 1), (70010, "ui_in_0", 0)], "QD-01 first steps")


@test
def pulse_expected_words():
    r = rows()
    # IF: one word per level from the first full low level, count = width / 2 cycles
    eq(b2rows.pulse_expected(r["PC-01"]), [200, 400, 80, 2000, 20, 40, 1000, 600, 150, 300], "PC-01")
    # 3.5 ms = 140000 cycles = 70000 counts -> wraps to 4464; the high 5 us before the first full low is not reported
    eq(b2rows.pulse_expected(r["PC-02"]), [65000, 4464, 40], "PC-02")
    eq(b2rows.pulse_expected(r["PC-OVR"], 8), [40, 60, 80, 100, 120, 140, 160, 180], "PC-OVR depth 8 (fix 1 levels)")
    eq(b2rows.snap(100), 110, "snap 100")
    eq(b2rows.snap(124), 110, "snap 124")
    eq(b2rows.snap(125), 135, "snap 125")


# ---------------------------------------------------------------- plan schema (PROFILE 0.4)
def good_plan(rid, proto):
    return {"schema": "tb-b2-plan/1", "row": rid, "proto": proto, "clk": 25, "words": [0x1234],
            "cfg_bursts": [[0x01, [0x0008]]], "chip_cfg": [[0x03, [0x0001]]] if proto == "nec_tx" else [],
            "regs": [[2, 100]], "prefill": [], "reads": [[0x02, 1]], "note": "test"}


@test
def plan_schema():
    r = rows()
    falsy(b2plan.validate(good_plan("NTX-01", "nec_tx"), "NTX-01", r["NTX-01"]), "good nec_tx plan")
    falsy(b2plan.validate(good_plan("QD-01", "quad"), "QD-01", r["QD-01"]), "good quad plan")
    p = good_plan("QD-01", "quad")
    p["pushes"] = []
    truthy(b2plan.validate(p, "QD-01", r["QD-01"]), "unknown key")
    truthy(b2plan.validate(good_plan("QD-01", "pulse"), "QD-01", r["QD-01"]), "proto differs from the row")
    truthy(b2plan.validate(good_plan("QD-02", "quad"), "QD-01", r["QD-01"]), "row differs")
    p = good_plan("NTX-01", "nec_tx")
    p["chip_cfg"] = []
    truthy(b2plan.validate(p, "NTX-01", r["NTX-01"]), "nec_tx without OSEL_UIO_A")
    p["chip_cfg"] = [[0x03, [0x0005]]]
    truthy(b2plan.validate(p, "NTX-01", r["NTX-01"]), "OSEL code of core 1")
    p = good_plan("QD-01", "quad")
    p["chip_cfg"] = [[0x00, [0x0001]]]
    truthy(b2plan.validate(p, "QD-01", r["QD-01"]), "an output on a receiver")
    p["chip_cfg"] = [[0x05, [0x0000]]]
    truthy(b2plan.validate(p, "QD-01", r["QD-01"]), "LISTEN_CTL refused")
    p = good_plan("QD-01", "quad")
    p["words"] = [0] * 257
    truthy(b2plan.validate(p, "QD-01", r["QD-01"]), "257 words")
    p = good_plan("QD-01", "quad")
    p["prefill"] = [0] * 9
    truthy(b2plan.validate(p, "QD-01", r["QD-01"]), "9 prefill words")
    p = good_plan("QD-01", "quad")
    p["regs"] = [[5, 0]]
    truthy(b2plan.validate(p, "QD-01", r["QD-01"]), "register index 5")


# ---------------------------------------------------------------- NEC transmitter checks (PROFILE §1)
def ntx01_led(repeat_at=108000000, **kw):
    t0 = 1000000
    return nec_tx_led(t0, "F", 0x00FF, 0x00FF, **kw) + nec_tx_led(t0 + repeat_at, "R")


@test
def nec_tx_good():
    r = rows()["NTX-01"]
    led = ntx01_led()
    res = b2check.nec_tx(led_wave(led, 125000000), r)
    falsy(res["findings"], "nominal frame + repeat")
    eq(res["tx"], [("F", 0x00FF, 0x00FF), ("R",)], "decoded")


@test
def nec_tx_thresholds():
    r = rows()["NTX-01"]
    cases = [("leader 8.6 ms", dict(leader=8600000), False), ("leader 8.5 ms", dict(leader=8500000), True),
             ("leader distance 14.1 ms", dict(space=14100000), False),
             ("leader distance 14.2 ms", dict(space=14200000), True),
             # word 0 = 0x00FF: bit 0 is a "1" (2.25 ms), bit 8 a "0" (1.125 ms)
             ("bit 8 at 1.18 ms", dict(bitd={8: 1180000}), False), ("bit 8 at 1.19 ms", dict(bitd={8: 1190000}), True),
             ("bit 0 at 2.36 ms", dict(bitd={0: 2360000}), False), ("bit 0 at 2.37 ms", dict(bitd={0: 2370000}), True),
             ("carrier 27.6 us", dict(cp=27600, ch=9200), True), ("carrier 26.0 us", dict(cp=26000, ch=8675), False),
             ("duty 1/2", dict(ch=13150), True), ("duty 1/4", dict(ch=6575), False),
             ("bursts 620 us (measured 614 us)", dict(burst_len=620000), True)]
    for name, kw, red in cases:
        t0 = 1000000
        led = nec_tx_led(t0, "F", 0x00FF, 0x00FF, **kw) + nec_tx_led(t0 + 108000000, "R")
        res = b2check.nec_tx(led_wave(led, 125000000), r)
        (truthy if red else falsy)(res["findings"], name)


@test
def nec_tx_wrong_output():
    r = rows()["NTX-01"]
    t0 = 1000000
    res = b2check.nec_tx(led_wave(nec_tx_led(t0, "F", 0x00FF, 0x01FF) + nec_tx_led(t0 + 108000000, "R"), 125000000), r)
    truthy(res["findings"], "one data bit wrong")
    res = b2check.nec_tx(led_wave(nec_tx_led(t0, "F", 0x00FF, 0x00FF), 125000000), r)
    truthy(res["findings"], "repeat missing")
    for at, red in ((113000000, False), (114000000, True), (102000000, True)):
        res = b2check.nec_tx(led_wave(ntx01_led(repeat_at=at), 125000000), r)
        (truthy if red else falsy)(res["findings"], f"repeat {at} ns after the frame (108 ms +- 5 %)")
    led = ntx01_led() + [(122000000, 1), (122008775, 0)]          # the repeat's burst ends at 120.81 ms
    res = b2check.nec_tx(led_wave(led, 125000000), r)
    truthy(res["findings"], "a stray pulse after the repeat")
    res = b2check.nec_tx(led_wave([], 125000000), r)
    truthy(res["findings"], "silent LED")
    w = wave({"uio_out_0": [(0, 0)] + ntx01_led(), "uio_oe_0": [(0, 0), (50000, 1), (60000000, 0), (60000100, 1)]},
             125000000)
    truthy(b2check.nec_tx(w, r)["findings"], "OE drops in the middle")
    w = wave({"uio_out_0": [(0, 0)] + ntx01_led(), "uio_oe_0": [(0, 0)]}, 125000000)
    truthy(b2check.nec_tx(w, r)["findings"], "OE never on: LED stays 0")


@test
def nec_tx_queued_space():
    # r4 N11 (Q-B2-7 (b)): queued commands are separate transmissions; the space from the last burst's end to the next
    # leader is at least 562.5 us - 5 % = 534.375 us (the shortest NEC space, [R] R1; N9 tolerance)
    r = rows()["NTX-03"]
    t0 = 1000000
    f = nec_tx_led(t0, "F", 0xA55A, 0xC33C)
    fend = max(t for t, _ in f)
    for space, red in ((534400, False), (534300, True), (2000000, False), (60000, True), (0, True)):
        led = norm(sorted([(0, 0)] + f + nec_tx_led(fend + space, "R")))
        res = b2check.nec_tx(led_wave(led, 126000000), r)
        (truthy if red else falsy)(res["findings"], f"space {space} ns between the frame and the queued repeat")
    res = b2check.nec_tx(led_wave(f + nec_tx_led(fend + 600000, "R"), 126000000), r)
    eq(res["tx"], [("F", 0xA55A, 0xC33C), ("R",)], "decoded")


@test
def quad_read_quiet_plan():
    # r4: the row's own schedule keeps every read's quiet window (no transition from 20 us before the read to the end
    # of its 30 us window), so a chip reading on time can never be red for it
    r = rows()
    eq(sorted(k for k, v in r.items() if v["proto"] == "quad"), ["QD-01", "QD-02", "QD-BAD", "QD-LIM"], "quad rows")
    for k, v in r.items():
        if v["proto"] != "quad":
            continue
        qp = b2rows.quad_plan(v)
        eq(len(qp["reads"]), sum(1 for it in v["script"] if it[0] == "read"), f"{k}: one planned read per script read")
        ts = [t for t, _, _ in qp["changes"]]
        truthy(ts, f"{k}: the plan moves A and B")
        for i, rd in enumerate(qp["reads"]):
            near = [t for t in ts if rd["t"] - 20000 <= t <= rd["t"] + 30000]
            falsy(near, f"{k} read {i} at {rd['t']} ns: transitions {near[:3]}")


# ---------------------------------------------------------------- receivers: records (PROFILE §2, §3, §5)
@test
def records_exact():
    falsy(b2check.records([1, 0xBE41, 0x59A6, 2], [1, 0xBE41, 0x59A6, 2]), "equal")
    truthy(b2check.records([1, 0xBE41, 0x59A6], [1, 0xBE41, 0x59A6, 2]), "one missing")
    truthy(b2check.records([1, 0xBE41, 0x59A6, 2, 2], [1, 0xBE41, 0x59A6, 2]), "one extra")
    truthy(b2check.records([1, 0xBE40, 0x59A6, 2], [1, 0xBE41, 0x59A6, 2]), "one bit")
    truthy(b2check.records([], [1]), "empty")


@test
def pulse_contract():
    r = rows()
    exp = [200, 400, 80, 2000, 20, 40, 1000, 600, 150, 300]
    falsy(b2check.pulse(exp, r["PC-01"], 8), "exact")
    falsy(b2check.pulse([x + 1 for x in exp], r["PC-01"], 8), "+1")
    falsy(b2check.pulse([x - 1 for x in exp], r["PC-01"], 8), "-1")
    truthy(b2check.pulse([exp[0] + 2] + exp[1:], r["PC-01"], 8), "+2 on one word")
    truthy(b2check.pulse(exp[:-1], r["PC-01"], 8), "one word missing")
    truthy(b2check.pulse([100] + exp, r["PC-01"], 8), "a partial first level reported")
    falsy(b2check.pulse([65000, 4465, 40], r["PC-02"], 8), "wrap +1")
    truthy(b2check.pulse([65000, 65535, 40], r["PC-02"], 8), "saturated instead of wrapped")
    ovr = [40, 60, 80, 100, 120, 140, 160, 180, 200, 220, 240, 260]      # fix 1: PC-OVR's levels 2, 3, .. 13 us
    falsy(b2check.pulse(ovr[:8], r["PC-OVR"], 8), "overrun: the first 8 kept")
    truthy(b2check.pulse(ovr, r["PC-OVR"], 8), "overrun: more than the FIFO held")
    truthy(b2check.pulse(ovr[:6], r["PC-OVR"], 8), "overrun: fewer than the FIFO held")


@test
def quad_reads():
    r = rows()["QD-01"]
    s = 100000
    init, ch = b2rows.stimulus(r)
    pads = {"ui_in_0": [(0, 0)], "ui_in_1": [(0, 0)]}
    for t, pad, v in ch:
        pads[pad].append((s + t, v))
    w = wave(pads, 2000000)
    reads = [p["t"] for p in b2rows.quad_plan(r)["reads"]]
    good = [{"t0_ns": s + t + 100, "t1_ns": s + t + 8000, "x": x} for t, x in zip(reads, [0x1234, 0x1298, 0x1270])]
    falsy(b2check.quad(good, w, r, s), "X differences +100, -40")
    bad = [dict(x) for x in good]
    bad[2]["x"] = 0x1271
    truthy(b2check.quad(bad, w, r, s), "-39")
    late = [dict(x) for x in good]
    late[1]["t1_ns"] = s + reads[1] + 31000                 # runs into the 40 down steps (start 30 us after the read)
    truthy(b2check.quad(late, w, r, s), "read frame not in a quiet window")
    truthy(b2check.quad(good[:2], w, r, s), "a read missing")
    wrap = [{"t0_ns": s + t + 100, "t1_ns": s + t + 8000, "x": x} for t, x in zip(reads, [0xFFF0, 0x0054, 0x002C])]
    falsy(b2check.quad(wrap, w, r, s), "wrap through 0xFFFF")


# ---------------------------------------------------------------- stim, pads (PROFILE 0.2)
@test
def stim_and_pads():
    r = rows()["PC-01"]
    s = 100000
    pc = b2rows.pad_changes(r, s)
    eq(pc["ui_in_0"][:3], [(0, 1), (s + 20010, 0), (s + 30010, 1)], "pad changes")
    w = wave(pc, 500000)
    falsy(b2check.stim(w, r, s), "equal")
    moved = dict(pc)
    moved["ui_in_0"] = [pc["ui_in_0"][0]] + [(pc["ui_in_0"][1][0] + 25, 0)] + pc["ui_in_0"][2:]
    truthy(b2check.stim(wave(moved, 500000), r, s), "one edge 25 ns late")
    other = dict(pc)
    other["ui_in_2"] = [(0, 0), (300000, 1)]
    truthy(b2check.stim(wave(other, 500000), r, s), "another input changes")
    falsy(b2check.pads(w, "pulse"), "quiet")
    truthy(b2check.pads(wave(dict(pc, uo_out_3=[(0, 0), (200000, 1)]), 500000), "pulse"), "uo_out_3 changes")
    truthy(b2check.pads(wave(dict(pc, uio_oe_0=[(0, 0), (200000, 1)]), 500000), "pulse"), "uio_oe_0 on a receiver")
    falsy(b2check.pads(wave({"uio_oe_0": [(0, 0), (200000, 1)]}, 500000), "nec_tx"), "uio_oe_0 rises on nec_tx")
    truthy(b2check.pads(wave({"uio_oe_1": [(0, 0), (200000, 1)]}, 500000), "nec_tx"), "uio_oe_1 on nec_tx")


# ---------------------------------------------------------------- sigrok output parsing (third-party, PROFILE §1-§4)
@test
def sigrok_nec_parse():
    lines = ["100-200 ir_nec-1: Leader code", "300-400 ir_nec-1: Address: 0x41", "400-500 ir_nec-1: Address#: 0xBE",
             "500-600 ir_nec-1: Command: 0xA6", "600-700 ir_nec-1: Command#: 0x59", "800-900 ir_nec-1: Repeat code"]
    rs = b2sig.parse(lines, "ir_nec", 1000000)
    eq(b2sig.nec_tx_list(rs), [("F", 0xBE41, 0x59A6), ("R",)], "frame + repeat")
    falsy(b2sig.nec_judge(rs, [("F", 0xBE41, 0x59A6), ("R",)]), "as expected")
    truthy(b2sig.nec_judge(rs, [("F", 0xBE41, 0x59A6)]), "an extra repeat")
    bad = lines[:2] + ["400-500 ir_nec-1: Address# error: 0x0141"]
    truthy(b2sig.nec_judge(b2sig.parse(bad, "ir_nec", 1000000), [("F", 0xBE41, 0x59A6)]), "warning row")
    eq(b2sig.nec_tx_list(b2sig.parse(lines[:4], "ir_nec", 1000000)), [("?", 0x41, 0xBE, 0xA6)],
       "frame cut after Command: the fields seen")


@test
def sigrok_wiegand_parse():
    rs = b2sig.parse(["10-20 wiegand-1: 26 bits 10111101100010001110101110", "30-40 wiegand-1: 1 bits 1"], "wiegand",
                     1000000)
    eq(b2sig.wg_frames(rs), ["10111101100010001110101110", "1"], "frames")
    truthy(b2sig.wg_judge(b2sig.parse(["10-20 wiegand-1: invalid"], "wiegand", 1000000), ["1"]), "invalid")


@test
def sigrok_graycode_counts():
    rs = b2sig.parse(["0-100 graycode-1: 0", "100-200 graycode-1: 1", "200-300 graycode-1: 2",
                      "300-400 graycode-1: 1"], "graycode", 1000000000)
    eq(b2sig.gray_count_at(rs, [50, 150, 350]), [0, 1, 1], "count at times (ns)")


# ---------------------------------------------------------------- pin log and dump thinning (PROFILE 0.6)
@test
def pinlog_from_events():
    import calplan as cp
    P = 25000
    ev = [(0, (0x01, 0, 0, 0, 0, 0)), (60000, (0x01, 0, 0, 0, 0, 1)), (75000, (0x00, 0, 0, 0, 0, 1)),
          (80000, (0x01, 0, 0, 0, 0, 1)), (80000, (0x00, 0, 0, 0, 0, 1)), (130000, (0x00, 0, 0x80, 1, 1, 1))]
    # sample n at (n + 1) * 25 ns sees every change at or before it: 60 ns -> n 2 (75 ns), 75 ns -> n 2 as well
    # (the later of the two wins), 80/80 -> n 3 (100 ns) = the same value as n 2 -> no line, 130 ns -> n 5 (150 ns)
    lines = b2pins.lines(ev, P, 8)
    eq(lines, [cp.pin_line(0, 1, 0, 0, 0, 0, 0), cp.pin_line(2, 0, 0, 0, 0, 0, 1), cp.pin_line(5, 0, 0, 0x80, 1, 1, 1)],
       "change lines")


@test
def vcd_thinning():
    src = ["$timescale 1ps $end", "$scope module tb_host $end", "$var reg 1 ! clk $end", "$var reg 1 \" rst_n $end",
           "$var wire 5 # ui_lo [4:0] $end", "$upscope $end", "$enddefinitions $end", "#0", "$dumpvars", "0!", "0\"",
           "b0 #", "$end"]
    t = 0
    for k in range(200):
        t = 12500 + 12500 * k
        src += [f"#{t}", f"{(k + 1) % 2}!"]
        if k == 5:
            src.append("1\"")
        if k == 150:
            src.append("b1 #")
    src.append("#3000000")
    d = tempfile.mkdtemp()
    a, b = os.path.join(d, "a.vcd"), os.path.join(d, "b.vcd")
    open(a, "w").write("\n".join(src) + "\n")
    n = vcdthin.thin(a, b, "clk", 1000)
    out = open(b).read().split()
    clk_after = [x for x in out if x.endswith("!") and x[0] in "01"]
    eq(len(clk_after), 1 + 80, "clk kept to 1 us (12.5 ns steps: 80 changes) plus the initial value")
    truthy("b1" in out, "other signals kept")
    eq(out[-1], "#3000000", "last time kept")
    eq(n["dropped"], 200 - 80, "dropped count")


# ---------------------------------------------------------------- the judge on a synthetic run directory (PROFILE §0.2)
def tb_vcd(pads, end_ns):
    """a tb_host-like dump: clock to edge 0 + 1 us, rst_n rises at 100 ns, rs_sync at the 2nd rising edge (137.5 ns =
    edge 0); pads = {pad: [(t ns after edge 0, v)]}; ui_in_k -> ui_lo[k]"""
    o = 137500
    ids = {"clk": "!", "rst_n": "\"", "ui_lo": "#", "uio_ext": "$", "uio_in": "%", "uo_out": "&", "uio_out": "'",
           "uio_oe": "(", "rs_sync_mon": ")"}
    width = {"clk": 1, "rst_n": 1, "ui_lo": 5, "uio_ext": 8, "uio_in": 8, "uo_out": 8, "uio_out": 8, "uio_oe": 8,
             "rs_sync_mon": 1}
    head = ["$timescale 1ps $end", "$scope module tb_host $end"]
    head += [f"$var wire {width[n]} {i} {n} $end" for n, i in ids.items()]
    head += ["$upscope $end", "$enddefinitions $end"]
    ev = {}
    for k in range(int((o + 1000000) / 12500) + 1):
        ev.setdefault(12500 * k, []).append(f"{k % 2}!")
    ev.setdefault(0, []).extend(["0\"", "0)"])
    ev.setdefault(100000, []).append("1\"")
    ev.setdefault(o, []).append("1)")
    cur = {"ui_lo": 0, "uio_ext": 0, "uio_in": 0, "uo_out": 0, "uio_out": 0, "uio_oe": 0}
    bus = {"ui_in": "ui_lo", "uio_out": "uio_out", "uio_oe": "uio_oe", "uo_out": "uo_out"}
    flat = []
    for pad, lst in pads.items():
        b, k = pad.rsplit("_", 1)
        for t, v in lst:
            flat.append((o + t * 1000 if t else 0, bus[b], int(k), v))
    for t, b, k, v in sorted(flat):
        cur[b] = (cur[b] & ~(1 << k)) | (v << k)
        ev.setdefault(t, []).append(f"b{cur[b]:b} {ids[b]}")
    for b in ("uio_ext", "uio_in"):
        ev.setdefault(0, []).append(f"b0 {ids[b]}")
    for b in ("ui_lo", "uo_out", "uio_out", "uio_oe"):
        if not any(x.endswith(" " + ids[b]) for x in ev[0]):
            ev[0].append(f"b0 {ids[b]}")
    ev.setdefault(o + end_ns * 1000, [])
    body = []
    for t in sorted(ev):
        body.append(f"#{t}")
        body += ev[t]
    return "\n".join(head + body) + "\n"


def pc01_dir(words, end_ns=400000, s_r=4000, finish=None, error=None, pad_override=None):
    r = rows()["PC-01"]
    s = s_r * 25
    d = tempfile.mkdtemp()
    pads = dict(b2rows.pad_changes(r, s))
    pads.update(pad_override or {})
    with gzip.open(os.path.join(d, "pins.vcd.gz"), "wt") as f:
        f.write(tb_vcd(pads, s + end_ns))
    plan = {"schema": "tb-b2-plan/1", "row": "PC-01", "proto": "pulse", "clk": 25, "words": [0x1234],
            "cfg_bursts": [], "chip_cfg": [], "regs": [], "prefill": [], "reads": []}
    json.dump(plan, open(os.path.join(d, "plan.json"), "w"))
    res = {"row": "PC-01", "proto": "pulse", "complete": error is None, "error": error, "s_r": s_r,
           "info": {"s_r": s_r, "s_ns": s, "records": words, "pops": [[180000, s_r + 7200, s_r + 7400, 6]],
                    "finish": finish or {"ill": 0, "overrun": 0, "op_rej": 0, "hif_err": 0, "flags": 0,
                                         "drained": True},        # fix 1: as gcrtl.Run.finish writes it
                    "param": 0x2988}}
    json.dump(res, open(os.path.join(d, "result.json"), "w"))
    open(os.path.join(d, "pins.txt"), "w").write(f"# n ui uio uo uioo uioe rstn\n# cal: off=0 s_r={s_r}\n"
                                                 f"start {s_r}\nend {s_r + 20000}\n")
    return d


@test
def judge_dir_pulse():
    good = [200, 400, 80, 2000, 20, 40, 1000, 600, 150, 300]
    out = b2judge.judge_dir(pc01_dir(good), ROWS_JSON, "pass", use_sigrok=False)
    eq((out["verdict"], out["as_wanted"], out["fails"]), ("PASS", True, []), "good run")
    out = b2judge.judge_dir(pc01_dir([]), ROWS_JSON, "red:contract", use_sigrok=False)
    eq((out["verdict"], out["as_wanted"], out["fails"]), ("FAIL", True, ["contract"]), "silent chip: red:contract")
    out = b2judge.judge_dir(pc01_dir(good, error="GcError: boom"), ROWS_JSON, "pass", use_sigrok=False)
    eq((out["verdict"], "rc" in out["fails"]), ("FAIL", True), "bench error")
    out = b2judge.judge_dir(pc01_dir(good, finish={"ill": 1, "overrun": 0, "op_rej": 0, "hif_err": 0, "flags": 16,
                                                   "drained": True}), ROWS_JSON, "pass", use_sigrok=False)
    eq(out["fails"], ["ill"], "ILL")
    out = b2judge.judge_dir(pc01_dir(good, finish={"ill": 0, "overrun": 1, "op_rej": 0, "hif_err": 0, "flags": 8,
                                                   "drained": True}), ROWS_JSON, "pass", use_sigrok=False)
    eq(out["fails"], ["ovr"], "OVERRUN on a row without")
    out = b2judge.judge_dir(pc01_dir(good, pad_override={"uo_out_2": [(0, 0), (150000, 1)]}), ROWS_JSON, "pass",
                            use_sigrok=False)
    eq(out["fails"], ["pads"], "a quiet pad moves")
    eq(b2judge.verdict({"rc": ("PASS", []), "spec": ("FAIL", ["x"])}, "red:spec"), ("FAIL", True, ["spec"]), "red:spec")
    eq(b2judge.verdict({"rc": ("FAIL", ["x"]), "spec": ("FAIL", ["x"])}, "red:spec"), ("FAIL", False, ["rc", "spec"]),
       "red:spec with rc red is not as wanted")


# ---------------------------------------------------------------- fix 1 (2026-12-22, after the blind round)
# N12, N13 (PROFILE §1): a burst holds the carrier cycles of its length and no high longer than a carrier high time.
# Expected values by hand from [V] V4 (22 pulses of 8.77 us at 26.3 us in a bit burst), [R] R1 (38 kHz, duty 1/4 or
# 1/3) and the tolerances of N1 (mean period +- 2 %, each period +- 5 %) and N2 (duty up to 1/3 + 0.03):
#   N12  L / (1.02 x 26315.79 ns) <= n <= L / (0.98 x 26315.79 ns) + 1   (n pulses span n - 1 periods and one high)
#   N13  every high <= (1/3 + 0.03) x 26315.79 ns x 1.05 = 10039.47 ns
F1_DATA = os.path.join(HERE, "data", "blind-f1")


def dump_wave(name):
    """the pad view (test/host/adapter.py, unchanged) of a pin dump kept under tests/data/blind-f1: T29, T102, T103,
    T104 = pins.vcd.gz of the blind round's F1 case directories (docs/plans/w11/blind-b2/raw/findings/
    case-dirs-1.tar.gz), T01 = the good NTX-GL base run of the same round (raw/base/base-run-dirs.tar.gz)"""
    import adapter
    with gzip.open(os.path.join(F1_DATA, name + ".pins.vcd.gz"), "rt") as f:
        return adapter.pad_wave(f.read())[0]


def tagged(findings, tag):
    return [x for x in findings if tag in x]


def nec_env(t0, kind, w0=0, w1=0):
    """[(start, length)] of the bursts of one transmission ([V] V2-V6, [R] R1-R5): leader 9 ms, bursts 560 us"""
    if kind == "R":
        return [(t0, 9000000), (t0 + 11250000, 560000)]
    out = [(t0, 9000000)]
    b = t0 + 13500000
    for i in range(32):
        out.append((b, 560000))
        b += 2250000 if ((w0, w1)[i // 16] >> (i % 16)) & 1 else 1125000
    return out + [(b, 560000)]


def ntx01_env():
    return nec_env(1000000, "F", 0x00FF, 0x00FF) + nec_env(109000000, "R")


def led_from(env, make=None):
    """LED changes of an envelope: burst k = make(k, start, length), or carrier (this file's burst) when it gives None"""
    led = []
    for k, (s, ln) in enumerate(env):
        led += (make(k, s, ln) if make else None) or burst(s, ln)
    return led


def solid(s, ln):
    return [(s, 1), (s + ln, 0)]


@test
def nec_tx_blind_f1_cases():
    # the blind round's F1: an LED that is on for the burst time without any carrier was judged PASS
    r = rows()
    res = b2check.nec_tx(dump_wave("T01"), r["NTX-GL"])
    falsy(res["findings"], "T01: the good base run of NTX-GL stays green")
    eq(res["tx"], [("R",)], "T01 decoded")
    # T29: leader and final burst solid; T102: the final burst; T103: the leader; T104 (NTX-02): all 34 + 2 bursts
    for cid, rid, n in (("T29", "NTX-GL", 2), ("T102", "NTX-GL", 1), ("T103", "NTX-GL", 1), ("T104", "NTX-02", 36)):
        res = b2check.nec_tx(dump_wave(cid), r[rid])
        truthy(res["findings"], f"{cid}: LED on without carrier")
        eq(len(tagged(res["findings"], "(N12)")), n, f"{cid}: bursts without the carrier cycles of their length")
        eq(len(tagged(res["findings"], "(N13)")), n, f"{cid}: bursts with a high longer than a carrier high time")
        eq(res["tx"], [("F", 0xFF00, 0xFF00), ("R",)] if cid == "T104" else [("R",)],
           f"{cid}: the envelope alone still reads as the row's commands")


@test
def nec_tx_no_carrier():
    r = rows()["NTX-01"]
    env = ntx01_env()
    eq(len(env), 36, "34 bursts of the frame, 2 of the repeat")
    falsy(b2check.nec_tx(led_wave(led_from(env), 125000000), r)["findings"], "every burst with carrier")
    res = b2check.nec_tx(led_wave(led_from(env, lambda k, s, ln: solid(s, ln)), 125000000), r)
    truthy(res["findings"], "every burst solid")
    eq(len(tagged(res["findings"], "(N12)")), 36, "every solid burst lacks its cycles")
    eq(res["tx"], [("F", 0x00FF, 0x00FF), ("R",)], "the envelope alone is the row's")
    # one solid burst among good ones: the frame's leader, a data burst, the frame's final burst, the repeat's two
    for k in (0, 6, 33, 34, 35):
        res = b2check.nec_tx(led_wave(led_from(env, lambda j, s, ln: solid(s, ln) if j == k else None), 125000000), r)
        eq(len(tagged(res["findings"], "(N12)")), 1, f"only burst {k} solid: its cycles")
        eq(len(tagged(res["findings"], "(N13)")), 1, f"only burst {k} solid: its high")
    # half the cycles: every second carrier pulse missing (the gaps stay below 2 periods: one burst, N3)
    res = b2check.nec_tx(led_wave(led_from(env, lambda j, s, ln: burst(s, ln, cp=2 * CP) if j == 0 else None),
                                  125000000), r)
    truthy(tagged(res["findings"], "(N12)"), "the leader with half its cycles")
    # half the cycles: the first half of a data burst with carrier (11 pulses), the second half solid
    half = burst(0, 280000)
    res = b2check.nec_tx(led_wave(led_from(env, lambda j, s, ln: [(s + t, v) for t, v in half[:-1]]
                                           + [(s + 560000, 0)] if j == 6 else None), 125000000), r)
    truthy(tagged(res["findings"], "(N12)"), "a data burst of 11 pulses, the last one 297 us long")
    truthy(tagged(res["findings"], "(N13)"), "its long pulse")


@test
def nec_tx_cycle_count_bounds():
    # N12 by hand: 561.4 us (the 22 pulses of [V] V4: 21 x 26.3 + 8.77): 561400 / 26842.1 = 20.9, / 25789.5 + 1 = 22.8
    eq(b2check.cycle_bounds(561400), (21, 22), "561.4 us")
    eq(b2check.cycle_bounds(9008800), (336, 350), "9008.8 us: / 26842.1 = 335.6, / 25789.5 + 1 = 350.3")
    eq(b2check.cycle_bounds(535075), (20, 21), "21 pulses, 535.075 us: 19.9 .. 21.7")
    eq(b2check.cycle_bounds(587725), (22, 23), "23 pulses, 587.725 us: 21.9 .. 23.8")
    eq(b2check.cycle_bounds(8775), (1, 1), "one carrier pulse alone: 0.33 .. 1.34")


@test
def nec_tx_long_pulse():
    r = rows()["NTX-01"]
    env = ntx01_env()

    def last_high(k, high):
        """burst k with its last pulse `high` ns long"""
        def make(j, s, ln):
            if j != k:
                return None
            b = burst(s, ln)
            return b[:-1] + [(b[-2][0] + high, 0)]
        return b2check.nec_tx(led_wave(led_from(env, make), 125000000), r)["findings"]
    # the leader's last pulse 100 us (burst 9.077 ms, mean duty 0.343: inside N2 and N4) and a data burst's 20 us
    truthy(tagged(last_high(0, 100000), "(N13)"), "the leader's last pulse 100 us")
    truthy(tagged(last_high(6, 20000), "(N13)"), "a data burst's last pulse 20 us")
    # the threshold: (1/3 + 0.03) x 26315.79 ns x 1.05 = 10039.47 ns
    falsy(last_high(6, 10039), "a last pulse of 10.039 us")
    truthy(tagged(last_high(6, 10040), "(N13)"), "a last pulse of 10.040 us")
    falsy(last_high(0, 10039), "the leader's last pulse 10.039 us")
    truthy(tagged(last_high(35, 10040), "(N13)"), "the repeat burst's last pulse 10.040 us")

    def mid_high(high):
        def make(j, s, ln):
            if j != 0:
                return None
            b = burst(s, ln)
            return b[:201] + [(b[200][0] + high, 0)] + b[202:]
        return b2check.nec_tx(led_wave(led_from(env, make), 125000000), r)["findings"]
    falsy(mid_high(10039), "pulse 100 of the leader 10.039 us")
    truthy(tagged(mid_high(10040), "(N13)"), "pulse 100 of the leader 10.040 us")


# PC-OVR (PROFILE §5 C4; the blind round's Q4): unequal levels tell "keeps the first FIFO_DEPTH widths" from "keeps
# the last". Levels 2, 3, .. 13 us = 80, 120, .. 520 cycles = 40, 60, .. 260 counts (C2: 2 cycles per count).
OVR_COUNTS = [40, 60, 80, 100, 120, 140, 160, 180, 200, 220, 240, 260]


@test
def pulse_overrun_first_not_last():
    r = rows()["PC-OVR"]
    counts = [w // 50 for w in r["levels_ns"]]                 # 25 ns per cycle, 2 cycles per count
    eq(counts, OVR_COUNTS, "the row's 12 widths in counts")
    for i in range(12):
        for j in range(i):
            truthy(abs(counts[i] - counts[j]) > 2, f"levels {j} and {i} differ by more than the two +-1 bands")
    eq(b2rows.pulse_expected(r, 8), OVR_COUNTS[:8], "expected at depth 8: the first 8 (C4)")
    eq(b2rows.pulse_expected(r, 6), OVR_COUNTS[:6], "expected at depth 6: the first 6 (C4)")
    falsy(b2check.pulse(OVR_COUNTS[:8], r, 8), "keeps the first 8")
    falsy(b2check.pulse([c + 1 for c in OVR_COUNTS[:8]], r, 8), "keeps the first 8, each + 1")
    falsy(b2check.pulse(OVR_COUNTS[:6], r, 6), "keeps the first 6 at depth 6")
    truthy(b2check.pulse(OVR_COUNTS[4:], r, 8), "keeps the last 8")
    truthy(b2check.pulse(OVR_COUNTS[6:], r, 6), "keeps the last 6 at depth 6")
    for k in range(1, 5):
        truthy(b2check.pulse(OVR_COUNTS[k:k + 8], r, 8), f"keeps 8 widths from level {k} on")
    truthy(b2check.pulse(OVR_COUNTS[:7] + [OVR_COUNTS[11]], r, 8), "the newest width in the last place")
    truthy(b2check.pulse(OVR_COUNTS[8:] + OVR_COUNTS[4:8], r, 8), "a ring that overwrote its oldest four")
    truthy(b2check.pulse([40] * 8, r, 8), "the equal widths of the r4 row")
    truthy(b2check.pulse(OVR_COUNTS[:8], r, 12), "a FIFO of depth 12 would not overrun on 12 levels")
    # the row file refuses an overrun row that cannot tell which widths were kept (the r4 row: 12 equal levels)
    raises(lambda: b2rows.validate_row("X", dict(r, levels_ns=[2000] * 12)), what="an overrun row of equal levels")
    raises(lambda: b2rows.validate_row("X", dict(r, levels_ns=[2000, 2100] + r["levels_ns"][2:])),
           what="two levels 2 counts apart")
    b2rows.validate_row("X", dict(r, levels_ns=[2000, 2150] + r["levels_ns"][2:]))       # 3 counts apart: accepted
    # 3,276,850 ns = 65,537 counts wraps to 1 (C3): 2 counts from 65,535 (3,276,750 ns) around the wrap
    raises(lambda: b2rows.validate_row("X", dict(r, levels_ns=[3276850, 3276750] + r["levels_ns"][2:], end_ns=7000000)),
           what="two levels 2 counts apart around the 16-bit wrap")


def run_dir(rid, words, finish, pops=()):
    """a synthetic run directory of a receive row: the row's own stimulus, the given RX words and finish"""
    r = rows()[rid]
    s_r = 4000
    s = s_r * 25
    d = tempfile.mkdtemp()
    with gzip.open(os.path.join(d, "pins.vcd.gz"), "wt") as f:
        f.write(tb_vcd(dict(b2rows.pad_changes(r, s)), s + r["end_ns"] + 40000))
    plan = {"schema": "tb-b2-plan/1", "row": rid, "proto": r["proto"], "clk": 25, "words": [0x1234],
            "cfg_bursts": [], "chip_cfg": [], "regs": [], "prefill": [], "reads": []}
    json.dump(plan, open(os.path.join(d, "plan.json"), "w"))
    res = {"row": rid, "proto": r["proto"], "complete": True, "error": None, "s_r": s_r,
           "info": {"s_r": s_r, "s_ns": s, "records": words, "pops": [list(p) for p in pops], "finish": finish,
                    "param": 0x2988}}                                    # PARAM [3:0] = 8 (FIFO_DEPTH)
    json.dump(res, open(os.path.join(d, "result.json"), "w"))
    open(os.path.join(d, "pins.txt"), "w").write(f"# n ui uio uo uioo uioe rstn\n# cal: off=0 s_r={s_r}\n"
                                                 f"start {s_r}\nend {s_r + 20000}\n")
    return d


def fin(**kw):
    """finish as gcrtl.Run.finish writes it for a clean end (docs/plans/w7-a2/gc/gcrtl.py, unchanged)"""
    out = {"flags": 0, "ill": 0, "overrun": 0, "chip_stat": 0, "op_rej": 0, "hif_err": 0, "drained": True}
    out.update(kw)
    return out


@test
def judge_dir_pulse_overrun():
    ovr = fin(flags=8, overrun=1)
    out = b2judge.judge_dir(run_dir("PC-OVR", OVR_COUNTS[:8], ovr), ROWS_JSON, "pass", use_sigrok=False)
    eq((out["verdict"], out["as_wanted"], out["fails"]), ("PASS", True, []), "a chip that keeps the first 8")
    out = b2judge.judge_dir(run_dir("PC-OVR", OVR_COUNTS[4:], ovr), ROWS_JSON, "pass", use_sigrok=False)
    eq((out["verdict"], out["fails"]), ("FAIL", ["contract"]), "a chip that keeps the last 8")
    out = b2judge.judge_dir(run_dir("PC-OVR", OVR_COUNTS[:8], fin()), ROWS_JSON, "pass", use_sigrok=False)
    eq(out["fails"], ["ovr"], "the first 8 without OVERRUN")


# finish.drained (PROFILE §0.3, §0.2; the blind round's P37): false = the bench's final drain popped 12 XFER frames and
# the RX FIFO was never empty, so the chip has more RX words than the list judged. Red where records are judged.
@test
def drained_rule():
    for proto in ("nec_rx", "wiegand", "pulse"):
        falsy(b2check.drained(fin(), proto), f"{proto}: drained")
        truthy(b2check.drained(fin(drained=False), proto), f"{proto}: not drained")
        truthy(b2check.drained({k: v for k, v in fin().items() if k != "drained"}, proto), f"{proto}: no drained field")
        truthy(b2check.drained(fin(drained=None), proto), f"{proto}: drained null")
    for proto in ("nec_tx", "quad"):
        falsy(b2check.drained(fin(drained=False), proto), f"{proto}: RX words are not judged (PROFILE 7.1)")


@test
def judge_dir_drained():
    good = [200, 400, 80, 2000, 20, 40, 1000, 600, 150, 300]
    pop = [[180000, 4000 + 7200, 4000 + 7400, 6]]
    out = b2judge.judge_dir(run_dir("PC-01", good, fin(), pop), ROWS_JSON, "pass", use_sigrok=False)
    eq((out["verdict"], out["fails"]), ("PASS", []), "PC-01 good words, drained")
    out = b2judge.judge_dir(run_dir("PC-01", good, fin(drained=False), pop), ROWS_JSON, "pass", use_sigrok=False)
    eq((out["verdict"], out["fails"]), ("FAIL", ["contract"]), "PC-01 good words, the RX FIFO not drained (P37)")
    out = b2judge.judge_dir(pc01_dir(good, finish=fin(drained=False)), ROWS_JSON, "red:contract", use_sigrok=False)
    eq((out["verdict"], out["as_wanted"], out["fails"]), ("FAIL", True, ["contract"]), "the same through pc01_dir")
    # the receivers with a third-party column: offline the decoder is not run, so `sig` is red in both runs
    # (WG-GL: facility 5, ID 300 = 0000001010000000 1001011001, 26 bits; NRX-GL: one repeat code)
    for rid, words in (("NRX-GL", [0x0002]), ("WG-GL", [0x0280, 0x0259, 26])):
        out = b2judge.judge_dir(run_dir(rid, words, fin()), ROWS_JSON, "pass", use_sigrok=False)
        eq(out["fails"], ["sig"], f"{rid}, drained: only the decoder column")
        out = b2judge.judge_dir(run_dir(rid, words, fin(drained=False)), ROWS_JSON, "pass", use_sigrok=False)
        eq(out["fails"], ["sig", "spec"], f"{rid}, the RX FIFO not drained")


def main():
    npass = nfail = 0
    for fn in RESULTS:
        try:
            fn()
            print(f"PASS {fn.__name__}", flush=True)
            npass += 1
        except Exception as e:  # noqa: BLE001 - every exception is a failing test
            tb = traceback.format_exc().strip().splitlines()
            print(f"FAIL {fn.__name__}: {type(e).__name__}: {str(e)[:400]}", flush=True)
            print("      " + " | ".join(x.strip() for x in tb[-4:]).replace(REPO, "<repo>")[:600], flush=True)
            nfail += 1
    print(f"B2-OFFLINE SUMMARY pass={npass} fail={nfail} impl={IMPL.replace(REPO, '<repo>')}")
    return 1 if nfail else 0


if __name__ == "__main__":
    sys.exit(main())
