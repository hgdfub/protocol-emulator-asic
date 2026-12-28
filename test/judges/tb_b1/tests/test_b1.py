#!/usr/bin/env python3
"""Offline tests of the tier-B judge-b1 (W11-JUDGE-B1, role 戊; docs/plans/w11/judge-b1/PROFILE.md). Pure Python, no
sigrok, no simulator. Expected values come from PROFILE.md (Motorola S12SPIV2 4.3-4.4 and DP256 A-18/A-19; Philips
I2S figure 2 and table 1; E1.11 tables 5 and 6), with this file's own waveform builders, not from the modules under
test. One PASS/FAIL line per test, then "B1-OFFLINE SUMMARY pass=N fail=M impl=DIR"; exit 1 on any failure.
  B1_IMPL=DIR  import the modules from DIR first (default: test/judges/tb_b1); tests/stubs = the red run
Run locally only through tools/hostguard/hostguard.sh python3 -I."""
import json
import math
import os
import sys
import tempfile
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)
REPO = os.path.abspath(os.path.join(PKG, "..", "..", ".."))
IMPL = os.path.abspath(os.environ.get("B1_IMPL", PKG))
sys.path.insert(0, PKG)
sys.path.insert(0, IMPL)
import b1rows  # noqa: E402
import b1plan  # noqa: E402
import spicheck  # noqa: E402
import i2scheck  # noqa: E402
import dmxcheck  # noqa: E402
import b1sigrok  # noqa: E402
import b1judge  # noqa: E402

ROWS_JSON = os.path.join(REPO, "docs", "plans", "w11", "judge-b1", "lists", "rows.json")
ROWS = None
RESULTS = []
S = 600_000          # start mark used by the synthetic SPI runs (ns after edge 0)


def test(fn):
    RESULTS.append(fn)
    return fn


def eq(got, want, what=""):
    if got != want:
        raise AssertionError(f"{what}: got {got!r}, expected {want!r}")


def truthy(x, what=""):
    if not x:
        raise AssertionError(f"{what}: got {x!r}, expected something non-empty")


def raises(fn, exc=ValueError, what=""):
    try:
        fn()
    except exc:
        return
    raise AssertionError(f"{what}: no {exc.__name__}")


def rows():
    global ROWS
    if ROWS is None:
        ROWS = b1rows.load(ROWS_JSON)
    return ROWS


def mk(events, v0):
    """change list from (t, v) events (sorted, repeated values dropped)"""
    out = [(0, v0)]
    for t, v in sorted(events):
        if out[-1][1] != v:
            if t == out[-1][0]:
                out[-1] = (t, v)
                if len(out) > 1 and out[-2][1] == v:
                    out.pop()
            else:
                out.append((t, v))
    return out


# ---------------------------------------------------------------- SPI builder (PROFILE 2.3, 2.2)
def spi_master_ref(mode, P, transfers, s=S):
    """PROFILE 2.3 written out: [(sck, mosi, cs)], per transfer [(samples, shifts)]"""
    H = P // 2
    sck, mosi, cs, trs = [], [], [], []
    for at, mo in transfers:
        W = s + at
        cs.append((W, 0))
        if mode == 0:
            b = mo[0]
            mosi.append((W, b >> 7 & 1))
            smp = [W + k * P + H for k in range(1, 9)]
            shf = [W + (k + 1) * P for k in range(1, 9)]
            for k in range(8):
                sck += [(smp[k], 1), (shf[k], 0)]
                if k < 7:
                    mosi.append((shf[k], b >> (6 - k) & 1))
            mosi.append((W + 10 * P, 1))
            cs.append((W + 10 * P, 1))
            trs.append({"W": W, "r": W + 10 * P, "bytes": [(smp, [None] + shf[:7])]})
        else:
            by = []
            for i, b in enumerate(mo):
                Wb = W + i * (10 * P + H)
                shf = [Wb + k * P + H for k in range(1, 9)]
                smp = [Wb + (k + 1) * P for k in range(1, 9)]
                for k in range(8):
                    sck += [(shf[k], 0), (smp[k], 1)]
                    mosi.append((shf[k], b >> (7 - k) & 1))
                mosi.append((Wb + 10 * P + H, 1))
                by.append((smp, shf))
            r = W + len(mo) * (10 * P + H)
            cs.append((r, 1))
            trs.append({"W": W, "r": r, "bytes": by})
    cpol = 1 if mode == 3 else 0
    return mk(sck, cpol), mk(mosi, 1), mk(cs, 1), trs


def spi_chip(row, tv=75, toff=75, oe_on=None, move=None, flip=None, silent=False, oe_extra=None):
    """a slave per PROFILE 2.2: OE on oe_on after CS_n falls (default tv), bit k tv after its shift edge (mode 0 bit 1
    at the OE turn-on), OE off toff after CS_n rises; move {(j, k): t} puts bit k (1..8n) of transfer j at t"""
    mode, P = row["mode"], round(1e9 / row["sck_hz"] / 2) * 2
    trl = [(x["at_ns"], x["mosi"]) for x in row["transfers"]]
    sck, mosi, cs, trs = spi_master_ref(mode, P, trl)
    out, oe = [], []
    for j, (x, tr) in enumerate(zip(row["transfers"], trs)):
        if silent:
            break
        miso = list(x["miso"]) + [0xFF] * (len(x["mosi"]) - len(x["miso"]))
        on = tr["W"] + (tv if oe_on is None else oe_on)
        oe += [(on, 1), (tr["r"] + toff, 0)]
        k = 0
        for b, (smp, shf) in enumerate(tr["bytes"]):
            for i in range(8):
                k += 1
                bit = miso[b] >> (7 - i) & 1
                if flip == (j, k):
                    bit ^= 1
                t = on if (mode == 0 and k == 1) else shf[i] + tv
                out.append(((move or {}).get((j, k), t), bit))
    if oe_extra:
        oe += [(oe_extra[0], 1), (oe_extra[1], 0)]
    return {"sck": sck, "mosi": mosi, "cs": cs, "out": mk(out, 0), "oe": mk(oe, 0)}, trs


def spi_find(row, lines, end=None):
    return spicheck.check(lines, row, end or S + row["end_ns"])["findings"]


@test
def t_rows_json():
    r = rows()
    eq(len(r), 20, "rows")
    for pr in ("spi", "i2s", "dmx"):
        rr = [x for x in r.values() if x["proto"] == pr]
        truthy([x for x in rr if x["kind"] == "limit"], f"{pr} limit row")
        eq(len([x for x in rr if x["gl"]]), 1, f"{pr} gl rows")
        truthy([x for x in rr if x["kind"] in ("bad-input", "host-underrun")] if pr != "dmx" else [1], f"{pr} bad")
    eq([k for k, x in r.items() if x["gl"]], ["SPI-LIM-M3", "I2S-LIMIT", "DMX-01"], "gl rows")
    for k, x in r.items():
        if x["gl"]:
            truthy(600_000 + x["end_ns"] <= 500_000 * 25, f"{k} within 500k cycles")
    eq(r["SPI-LIM-M3"]["sck_hz"] <= 40e6 / 12, True, "limit SCK")
    eq(r["I2S-LIMIT"]["nco_per"], 0x400, "I2S limit P = 4")
    eq(len(r["DMX-04"]["packets"][0]["slots"]), 513, "DMX limit 513 slots")


@test
def t_spi_period():
    eq(b1rows.spi_period_ns(1_000_000), 1000, "1 MHz")
    eq(b1rows.spi_period_ns(3_333_333), 300, "f_clk/12")


@test
def t_spi_schedule_matches_profile():
    for rid in ("SPI-M0-01", "SPI-M3-02", "SPI-LIM-M0", "SPI-LIM-M3"):
        row = rows()[rid]
        P = b1rows.spi_period_ns(row["sck_hz"])
        sck, mosi, cs, _ = spi_master_ref(row["mode"], P, [(x["at_ns"], x["mosi"]) for x in row["transfers"]])
        m = b1rows.spi_master(row, S)
        eq(m["sck"], sck, f"{rid} SCK")
        eq(m["mosi"], mosi, f"{rid} MOSI")
        eq(m["cs"], cs, f"{rid} CS_n")


@test
def t_spi_expected():
    r = rows()
    eq(b1rows.spi_expected(r["SPI-UNDER"], 8)["miso"], [[0x55, 0x66, 0xFF, 0xFF]], "underrun MISO")
    eq(b1rows.spi_expected(r["SPI-OVER"], 8)["rx"], list(range(1, 9)), "overrun RX (depth 8)")
    eq(b1rows.spi_expected(r["SPI-M0-01"], 8)["rx"], [0xA5, 0x100, 0x3C, 0x100, 0x96, 0x100], "RX with markers")
    eq(b1rows.spi_expected(r["SPI-M3-02"], 8)["rx"],
       [0x80, 0x100, 0x00, 0xFF, 0x55, 0xAA, 0x0F, 0xF0, 0x81, 0x100], "RX 1 + 7 bytes")


@test
def t_host_chunks():
    r = rows()
    c = b1rows.host_chunks(r["DMX-01"])
    eq(c["pre"], [9, 0, 1, 2, 4, 8, 16, 32], "DMX-01 pre")
    eq(c["timed"], [[0, [64, 128]]], "DMX-01 rest at S + 0")
    c = b1rows.host_chunks(r["DMX-06"])
    eq((c["pre"], c["timed"]), ([5, 0, 0x11], [[300000, [0x22, 0x33, 0x44]]]), "DMX-06 split")
    c = b1rows.host_chunks(r["DMX-02"])
    eq(c["timed"][-1], [1400000, [4, 0, 0xFF, 0, 0xFF]], "DMX-02 second packet")
    c = b1rows.host_chunks(r["SPI-M0-01"])
    eq((c["pre"], c["marker"]), ([0x5A], [[1, [0xC3]], [2, [0x69]]]), "SPI chunks after markers")
    c = b1rows.host_chunks(r["I2S-01"])
    eq(len(c["pre"]), 8, "I2S prefill")
    eq(c["timed"], [[0, r["I2S-01"]["samples"][8:]]], "I2S stream")
    eq(b1rows.host_chunks(r["SPI-OVER"], 7)["timed"], [[0, [0xA8]]], "prefill room 7")


@test
def t_row_validation():
    import copy
    base = json.load(open(ROWS_JSON))["rows"]

    def bad(rid, **kw):
        x = copy.deepcopy(base[rid])
        for k, v in kw.items():
            x[k] = v
        raises(lambda: b1rows.validate_row(rid, x), ValueError, f"{rid} {kw}")
    bad("SPI-M0-01", mode=1)
    bad("SPI-M0-01", sck_hz=4_000_000)
    bad("SPI-M0-01", transfers=[{"at_ns": 20000, "mosi": ["01", "02"], "miso": ["03"]}])
    bad("SPI-M0-01", transfers=[{"at_ns": 20000, "mosi": ["01"], "miso": ["03"]},
                                {"at_ns": 100000, "mosi": ["01"], "miso": ["03"]}])
    bad("SPI-M3-01", transfers=[{"at_ns": 20000, "mosi": ["01"], "miso": ["03", "04"]}])
    bad("SPI-M3-01", end_ns=50000)
    bad("I2S-01", nco_per=0x0D10)
    bad("I2S-01", nco_per=0x3FF)
    bad("I2S-03", samples=["A55A"])
    bad("DMX-01", packets=[{"slots": ["00"] * 514, "at_ns": None, "split": None}])
    bad("DMX-02", packets=[{"slots": ["00"], "at_ns": None, "split": None}, {"slots": ["00"], "at_ns": 1000000,
                                                                                "split": None}])
    bad("DMX-01", extra=1)
    bad("DMX-01", end_ns=700010)


def good_plan(rid="SPI-M0-01", proto="spi"):
    return {"schema": "tb-b1-plan/1", "row": rid, "proto": proto, "clk": 25, "words": [0x1234], "cfg_bursts": [],
            "chip_cfg": [[3, [0x0001]]], "regs": [[4, 0xFFFF]], "prefill": [], "pushes": [], "reads": [[0x09, 1]]}


@test
def t_plan_schema():
    eq(b1plan.validate(good_plan(), "SPI-M0-01", "spi"), [], "good plan")
    p = good_plan("I2S-01", "i2s")
    p["chip_cfg"] = [[3, [0x0321]]]
    eq(b1plan.validate(p, "I2S-01", "i2s"), [], "good I2S plan")
    for key, val in (("chip_cfg", [[3, [0x0011]]]), ("chip_cfg", [[2, [0]]]), ("chip_cfg", [[3, [1, 2]]]),
                     ("prefill", [0] * 9), ("row", "SPI-M0-02"), ("proto", "dmx"), ("clk", 20), ("words", []),
                     ("pushes", [[10, [1]], [5, [2]]]), ("pushes", [[10, [1] * 9]]), ("regs", [[5, 0]]),
                     ("reads", [[0x09, 0]]), ("schema", "gd-ssi-plan/1"), ("extra", 1)):
        p = good_plan()
        p[key] = val
        truthy(b1plan.validate(p, "SPI-M0-01", "spi"), f"plan with {key} = {val}")
    p = good_plan()
    del p["reads"]
    truthy(b1plan.validate(p, "SPI-M0-01", "spi"), "missing key")


@test
def t_spi_good_rows():
    for rid, row in rows().items():
        if row["proto"] != "spi":
            continue
        lines, _ = spi_chip(row)
        r = spicheck.check(lines, row, S + row["end_ns"])
        eq(r["findings"], [], f"{rid} good slave")
        eq([t["miso"] for t in r["transfers"]], b1rows.spi_expected(row, 8)["miso"], f"{rid} MISO bytes")
    row = rows()["SPI-LIM-M0"]
    lines, _ = spi_chip(row, tv=125, toff=150)
    eq(spi_find(row, lines), [], "limit: bit 125 ns after the shift edge, OE off H after CS_n rise")


@test
def t_spi_thresholds():
    row = rows()["SPI-M3-01"]
    _, trs = spi_chip(row)
    smp, shf = trs[0]["bytes"][1]
    # S5 set-up: a change at s - 25 passes, at s - 24 fails
    s3 = smp[2]
    lines, _ = spi_chip(row, move={(0, 11): s3 - 25})
    eq(spi_find(row, lines), [], "change 25 ns before the sample edge")
    lines, _ = spi_chip(row, move={(0, 11): s3 - 24})
    truthy(spi_find(row, lines), "change 24 ns before the sample edge")
    lines, _ = spi_chip(row, move={(0, 11): s3})
    truthy(spi_find(row, lines), "change at the sample edge")
    # S6 hold: a change at the shift edge passes, 1 ns before it fails
    lines, _ = spi_chip(row, move={(0, 11): shf[2]})
    eq(spi_find(row, lines), [], "change at the shift edge")
    lines, _ = spi_chip(row, move={(0, 12): shf[3] - 1})
    truthy(spi_find(row, lines), "change 1 ns before the shift edge")
    # value
    lines, _ = spi_chip(row, flip=(0, 20))
    truthy(spi_find(row, lines), "one MISO bit wrong")


@test
def t_spi_oe():
    row = rows()["SPI-M0-01"]
    P = 1000
    # mode 0: OE (and bit 1) must be on 25 ns before the first sample edge W + 1.5 P
    lines, _ = spi_chip(row, oe_on=int(1.5 * P) - 25)
    eq(spi_find(row, lines), [], "OE on 25 ns before the first sample edge")
    lines, _ = spi_chip(row, oe_on=int(1.5 * P) - 24)
    truthy(spi_find(row, lines), "OE on 24 ns before the first sample edge")
    lines, _ = spi_chip(row, toff=P // 2)
    eq(spi_find(row, lines), [], "OE off P/2 after CS_n rises")
    lines, _ = spi_chip(row, toff=P // 2 + 1)
    truthy(spi_find(row, lines), "OE off P/2 + 1 ns after CS_n rises")
    lines, _ = spi_chip(row, oe_extra=(S + 100_000, S + 101_000))
    truthy(spi_find(row, lines), "OE on while not selected")
    lines, _ = spi_chip(row, silent=True)
    truthy(spi_find(row, lines), "silent slave")


@test
def t_spi_missing_edge():
    row = rows()["SPI-M3-01"]
    lines, trs = spi_chip(row)
    smp, shf = trs[0]["bytes"][2]
    lines["sck"] = [x for x in lines["sck"] if x[0] not in (smp[4], shf[4])]
    truthy(spi_find(row, lines), "one SCK pulse missing")


# ---------------------------------------------------------------- I2S builder (PROFILE 3.2)
def i2s_bus(samples, nco=0x0D05, t0=3000, tv=25, close=True, tail=2, lead=1, delay=None, hi=None, ws0=1,
            wlen=None, period=None, t_oe=1000, extra=None, rate=1.0, ws_first=None):
    """BCLK low at OE on (t_oe), first rising edge t0; edge i (rise for even i) at t0 + ceil(i * nco / 256) cycles
    scaled by rate (or a fixed period with high time hi); WS and SD change tv after the falling edge (delay {i: ns
    after rising edge i} overrides); lead rising edges latch WS = ws0 before the first boundary; words: samples, then
    tail zero words; close: one more WS change after the last word"""
    words = list(samples) + [0] * tail
    bits = []                                  # per rising edge: (ws, sd) latched
    lens = [(wlen or {}).get(w, 16) for w in range(len(words))]
    for _ in range(lead):
        bits.append((ws0, 0))
    for w, val in enumerate(words):
        for i in range(lens[w]):
            bits.append((w % 2, val >> (lens[w] - 1 - i) & 1))
    # WS latched at a rising edge is the next word's channel one edge before its MSB: shift WS one edge earlier
    ws_at = [bits[i + 1][0] if i + 1 < len(bits) else bits[-1][0] for i in range(len(bits))]
    if close:
        ws_at[-1] = 1 - bits[-1][0]
        ws_at.append(ws_at[-1])
        bits.append((ws_at[-1], 0))
    sd_at = [b[1] for b in bits]
    n = len(bits)
    rises, falls = [], []
    for k in range(n + 1):
        if period:
            rises.append(t0 + k * period)
            falls.append(t0 + k * period + (hi if hi is not None else period // 2))
        else:
            rises.append(t0 + round(math.ceil(2 * k * nco / 256) * 25 * rate))
            falls.append(t0 + round(math.ceil((2 * k + 1) * nco / 256) * 25 * rate))
    sck = [(t_oe, 0)] + [(r, 1) for r in rises[:n]] + [(f, 0) for f in falls[:n]]
    ws, sd = [(t_oe, ws_first if ws_first is not None else ws_at[0])], [(t_oe, sd_at[0])]
    for k in range(1, n):
        t = falls[k - 1] + tv
        t = rises[k - 1] + (delay or {}).get(k - 1, t - rises[k - 1])
        ws.append((t, ws_at[k]))
        sd.append((t, sd_at[k]))
    lines = {"sck": mk(sck, 0), "ws": mk(ws, 0), "sd": mk(sd, 0)}
    for i in range(3):
        lines[f"oe{i}"] = mk([(t_oe, 1)], 0)
    if extra:
        name, t, v = extra
        lines[name] = mk(lines[name] + [(t, v)], 0)
    return lines, rises[:n], falls[:n], rises[n] + 5000


def i2s_find(row, lines, end):
    return i2scheck.check(lines, row, end)["findings"]


@test
def t_i2s_good_rows():
    for rid, row in rows().items():
        if row["proto"] != "i2s":
            continue
        s = i2scheck.expected(row)
        lines, _, _, end = i2s_bus(s, nco=row["nco_per"])
        r = i2scheck.check(lines, row, end)
        eq(r["findings"], [], f"{rid} good transmitter")
        eq([v for _, v in r["words"][:len(s)]], s, f"{rid} words")
        eq([c for c, _ in r["words"]][:4], [0, 1, 0, 1][:len(r["words"][:4])], f"{rid} channels")
    eq(i2scheck.expected(rows()["I2S-UNDER"])[-1], 0, "underrun row: zero right sample")


@test
def t_i2s_delay_hold():
    row = rows()["I2S-03"]
    s = i2scheck.expected(row)
    r2 = dict(row, fs_hz=62500)                       # 32 fs = 2 MHz: T = 500 ns
    lines, rises, falls, end = i2s_bus(s, period=500, hi=250, tv=150)
    eq(i2s_find(r2, lines, end), [], "fixed 500 ns: change 400 ns = 0.8 T after the rising edge")
    lines, rises, falls, end = i2s_bus(s, period=500, hi=250, tv=175)
    truthy(i2s_find(r2, lines, end), "fixed 500 ns: change 425 ns > 0.8 T after the rising edge")
    lines, rises, falls, end = i2s_bus(s, nco=0x0D05)
    k = next(i for i in range(20, len(rises) - 1) if any(rises[i] < t < rises[i + 1] for t, _ in lines["sd"][1:]))
    T = rises[k + 1] - rises[k]
    d = int(0.8 * T) // 25 * 25
    lines2, *_ = i2s_bus(s, nco=0x0D05, delay={k: d})
    eq(i2s_find(row, lines2, end), [], f"delay {d} ns <= 0.8 T ({T} ns)")
    lines2, *_ = i2s_bus(s, nco=0x0D05, delay={k: d + 25})
    truthy(i2s_find(row, lines2, end), f"delay {d + 25} ns > 0.8 T")
    lines2, *_ = i2s_bus(s, nco=0x0D05, delay={k: T})
    truthy(i2s_find(row, lines2, end), "change at the next rising edge (hold)")


@test
def t_i2s_rate_duty():
    row = rows()["I2S-03"]
    s = i2scheck.expected(row)
    lines, _, _, end = i2s_bus(s, nco=0x0D05, rate=1.0008)
    eq(i2s_find(row, lines, end), [], "rate +0.08 %")
    lines, _, _, end = i2s_bus(s, nco=0x0D05, rate=1.003)
    truthy(i2s_find(row, lines, end), "rate +0.3 %")
    r2 = dict(row, fs_hz=50000)
    lines, _, _, end = i2s_bus(s, period=625, hi=200, tv=250)
    truthy(i2s_find(r2, lines, end), "high 200 ns < 0.35 * 625 = 218.75 ns")
    lines, _, _, end = i2s_bus(s, period=625, hi=225, tv=250)
    eq(i2s_find(r2, lines, end), [], "high 225 ns, low 400 ns of 625 (>= 0.35 T)")
    lines, _, _, end = i2s_bus(s, period=625, hi=425, tv=25)
    truthy(i2s_find(r2, lines, end), "low 200 ns < 0.35 * 625")


@test
def t_i2s_words():
    row = rows()["I2S-02"]
    s = i2scheck.expected(row)
    lines, _, _, end = i2s_bus(s[:3] + [0x1234] + s[4:], nco=row["nco_per"])
    truthy(i2s_find(row, lines, end), "one sample wrong")
    lines, _, _, end = i2s_bus(s + [0, 0x0001], nco=row["nco_per"], tail=0)
    truthy(i2s_find(row, lines, end), "nonzero word after the samples")
    lines, _, _, end = i2s_bus(s, nco=row["nco_per"], tail=0, close=False)
    truthy(i2s_find(row, lines, end), "last sample not closed by a WS change")
    lines, _, _, end = i2s_bus([0] + s, nco=row["nco_per"])
    truthy(i2s_find(row, lines, end), "first word right (stream starts one word late)")
    lines, _, _, end = i2s_bus(s, nco=row["nco_per"], wlen={2: 17})
    truthy(i2s_find(row, lines, end), "a 17-bit word")
    lines, _, _, end = i2s_bus(s, nco=row["nco_per"])
    eq(i2s_find(row, lines, end), [], "WS = 0 at the first rising edge (previous WS taken as 1)")
    lines, _, _, end = i2s_bus(s, nco=row["nco_per"], lead=2, ws0=1, ws_first=1)
    eq(i2s_find(row, lines, end), [], "WS = 1 for one rising edge, then the change one edge before L0's MSB")
    lines, _, _, end = i2s_bus(s, nco=row["nco_per"], lead=0, ws_first=0)
    truthy(i2s_find(row, lines, end), "L0's MSB at the boundary edge (no WS lead, I3)")
    lines, _, _, end = i2s_bus(s, nco=row["nco_per"], extra=("oe2", 200_000, 0))
    truthy(i2s_find(row, lines, end), "SD output disabled during the run")
    silent = {k: [(0, 0)] for k in ("sck", "ws", "sd", "oe0", "oe1", "oe2")}
    truthy(i2s_find(row, silent, 300_000), "silent transmitter")


@test
def t_i2s_setup_before_first_edge():
    row = rows()["I2S-03"]
    s = i2scheck.expected(row)
    lines, rises, _, end = i2s_bus(s, nco=0x0D05, t0=3000, ws_first=0)
    T0 = rises[1] - rises[0]
    rest = lines["ws"][1:]
    eq(rest[0][0] > 3000, True, "builder: WS 0 from OE on to after the first rising edge")
    lines["ws"] = mk([(1000, 1), (3000 - math.ceil(0.2 * T0 / 25) * 25, 0)] + rest, 0)
    eq(i2s_find(row, lines, end), [], "WS 1 -> 0 change >= 0.2 T before the first rising edge")
    lines["ws"] = mk([(1000, 1), (3000 - 50, 0)] + rest, 0)
    truthy(i2s_find(row, lines, end), "WS 1 -> 0 change 50 ns before the first rising edge")


# ---------------------------------------------------------------- DMX builder (PROFILE 4.2)
def dmx_line(packets, t_oe=2000, brk=10000, break_ns=100000, mab=16000, tb=4000, gaps=None, b2b=None, flip=None,
             stop=2, tb_slot=None, low=None, oe_level0=False, oe_off=None):
    ev = []
    t = brk
    starts = []
    for j, slots in enumerate(packets):
        if j:
            t = max(t + 20000, starts[-1] + (b2b or 1300000))
        starts.append(t)
        ev += [(t, 0), (t + break_ns, 1)]
        t += break_ns + mab
        for i, v in enumerate(slots):
            t += (gaps or {}).get((j, i), 0)
            b = (tb_slot or {}).get((j, i), tb)
            if flip == (j, i):
                v ^= 0x10
            lv = [0] + [v >> k & 1 for k in range(8)] + [1]
            for k, x in enumerate(lv):
                ev.append((round(t + k * b), x))
            t = round(t + (9 + stop) * b)
    if low:
        ev += [(low[0], 0), (low[1], 1)]
    out = mk(ev + ([(t_oe - 1000, 0), (t_oe + 500, 1)] if oe_level0 else []), 1)
    oe = [(t_oe, 1)] + ([(oe_off[0], 0), (oe_off[1], 1)] if oe_off else [])
    return {"out": out, "oe": mk(oe, 0)}, t + 200000


def dmx_find(row, lines, end):
    return dmxcheck.check(lines, row, end)["findings"]


@test
def t_dmx_good_rows():
    for rid, row in rows().items():
        if row["proto"] != "dmx":
            continue
        pk = b1rows.dmx_packets(row)
        lines, end = dmx_line(pk, gaps={(0, 2): 250000} if rid == "DMX-06" else None)
        r = dmxcheck.check(lines, row, end)
        eq(r["findings"], [], f"{rid} good transmitter")
        eq([[s["value"] for s in p["slots"]] for p in r["packets"]], pk, f"{rid} slots")


@test
def t_dmx_thresholds():
    row = rows()["DMX-01"]
    pk = b1rows.dmx_packets(row)
    for kw, ok in ((dict(break_ns=92000), True), (dict(break_ns=91975), False), (dict(mab=12000), True),
                   (dict(mab=11975), False), (dict(tb=4080), True), (dict(tb=4100), False), (dict(tb=3920), True),
                   (dict(tb=3900), False), (dict(stop=1), False), (dict(flip=(0, 3)), False),
                   (dict(tb_slot={(0, 4): 4200}), False), (dict(low=(5000, 6000)), False),
                   (dict(oe_level0=True), False), (dict(oe_off=(300000, 300100)), False)):
        lines, end = dmx_line(pk, **kw)
        f = dmx_find(row, lines, end)
        if ok:
            eq(f, [], f"DMX {kw}")
        else:
            truthy(f, f"DMX {kw}")
    lines, end = dmx_line(pk + [[0]])
    truthy(dmx_find(row, lines, end), "an extra packet")
    lines, end = dmx_line([pk[0][:-1]])
    truthy(dmx_find(row, lines, end), "one slot missing")
    lines, end = dmx_line([pk[0] + [7]])
    truthy(dmx_find(row, lines, end), "one slot extra")
    silent = {"out": [(0, 0)], "oe": [(0, 0)]}
    truthy(dmx_find(row, silent, 700000), "silent transmitter")


@test
def t_dmx_break_to_break():
    row = rows()["DMX-02"]
    pk = b1rows.dmx_packets(row)
    lines, end = dmx_line(pk, b2b=1204000)
    eq(dmx_find(row, lines, end), [], "BREAK to BREAK 1204 us")
    lines, end = dmx_line(pk, b2b=1203975)
    truthy(dmx_find(row, lines, end), "BREAK to BREAK 1203.975 us")


# ---------------------------------------------------------------- sigrok judges on given annotation rows
@test
def t_sigrok_judges():
    rs = [(0, 1, "spi", "mosi-data", "A5"), (0, 1, "spi", "miso-data", "5A"), (5, 6, "spi", "mosi-data", "3C"),
          (5, 6, "spi", "miso-data", "C3")]
    eq(b1sigrok.spi_judge(rs, [0xA5, 0x3C], [0x5A, 0xC3]), [], "spi good")
    truthy(b1sigrok.spi_judge(rs, [0xA5, 0x3C], [0x5A, 0xC2]), "spi wrong byte")
    truthy(b1sigrok.spi_judge(rs + [(7, 7, "spi", "warnings", "CS# was deasserted during this data word!")],
                              [0xA5, 0x3C], [0x5A, 0xC3]), "spi warning")
    truthy(b1sigrok.spi_judge(rs[:2], [0xA5, 0x3C], [0x5A, 0xC3]), "spi missing byte")
    ir = [(0, 1, "i2s", "left", "Left channel: 00001234"), (2, 3, "i2s", "right", "Right channel: 0000edcc"),
          (4, 5, "i2s", "left", "Left channel: 00000000")]
    eq(b1sigrok.i2s_words(ir), [(0, 0x1234), (1, 0xEDCC), (0, 0)], "i2s parse")
    eq(b1sigrok.i2s_judge(ir, [0x1234, 0xEDCC]), [], "i2s good, zero after")
    truthy(b1sigrok.i2s_judge(ir, [0x1234, 0xEDCC, 0x1]), "i2s wrong value")
    truthy(b1sigrok.i2s_judge(ir[1:], [0xEDCC]), "i2s first word right")
    truthy(b1sigrok.i2s_judge(ir[:2], [0x1234, 0xEDCC, 0]), "i2s too few words")
    truthy(b1sigrok.i2s_judge(ir + [(6, 7, "i2s", "warnings", "Received 17-bit word, expected 16-bit word")],
                              [0x1234, 0xEDCC]), "i2s warning")
    dr = [(0, 1, "dmx512", "break", "Break"), (2, 3, "dmx512", "startcode", "Start code"),
          (2, 3, "dmx512", "data", "0 / 0x0"), (4, 5, "dmx512", "data", "171 / 0xab")]
    eq(b1sigrok.dmx_values(dr), [0, 0xAB], "dmx parse")
    eq(b1sigrok.dmx_judge(dr, [0, 0xAB]), [], "dmx good")
    truthy(b1sigrok.dmx_judge(dr, [0, 0xAC]), "dmx wrong slot")
    truthy(b1sigrok.dmx_judge(dr + [(6, 6, "dmx512", "error", "Invalid stop bit")], [0, 0xAB]), "dmx error row")
    truthy(b1sigrok.dmx_judge(dr + [(9, 9, "dmx512", "break", "Break")], [0, 0xAB]), "dmx two breaks")


# ---------------------------------------------------------------- verdict and judge chain without a run
@test
def t_verdict():
    cols = {c: ("PASS", []) for c in b1judge.COLUMNS["spi"]}
    eq(b1judge.verdict(cols, "pass"), ("PASS", True, []), "all pass")
    cols["spec"] = ("FAIL", ["x"])
    eq(b1judge.verdict(cols, "pass"), ("FAIL", False, ["spec"]), "spec red, want pass")
    eq(b1judge.verdict(cols, "red:spec"), ("FAIL", True, ["spec"]), "spec red, want red:spec")
    eq(b1judge.verdict(cols, "red:sig")[1], False, "want red:sig, sig green")
    cols["rc"] = ("FAIL", ["y"])
    eq(b1judge.verdict(cols, "red:spec")[1], False, "rc red is never as wanted")
    raises(lambda: b1judge.verdict(cols, "red:nope"), ValueError, "unknown column")


@test
def t_judge_dir_no_run():
    with tempfile.TemporaryDirectory() as d:
        json.dump({"row": "SPI-M0-01", "proto": "spi", "complete": False, "error": "boom"},
                  open(os.path.join(d, "result.json"), "w"))
        json.dump(good_plan(), open(os.path.join(d, "plan.json"), "w"))
        import io
        import contextlib
        with contextlib.redirect_stdout(io.StringIO()):
            out = b1judge.judge_dir(d, ROWS_JSON, "pass", use_sigrok=False)
        eq((out["verdict"], out["as_wanted"]), ("FAIL", False), "no run")
        truthy("rc" in out["fails"], "rc red")
        eq(sorted(out["judges"]), sorted(b1judge.COLUMNS["spi"]), "SPI columns")


def main():
    npass = nfail = 0
    for fn in RESULTS:
        try:
            fn()
            print(f"PASS {fn.__name__}")
            npass += 1
        except Exception as e:  # noqa: BLE001 - every exception is that test's failure
            print(f"FAIL {fn.__name__}: {type(e).__name__}: {e}")
            if os.environ.get("B1_TRACE"):
                traceback.print_exc()
            nfail += 1
    print(f"B1-OFFLINE SUMMARY pass={npass} fail={nfail} impl={os.path.relpath(IMPL, REPO)}")
    return 1 if nfail else 0


if __name__ == "__main__":
    sys.exit(main())
