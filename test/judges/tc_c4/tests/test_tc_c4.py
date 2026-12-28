#!/usr/bin/env python3
"""Offline tests of the W11-JUDGE-C4 judges (test/judges/tc_c4/; PROFILE: docs/plans/w11/judge-c4/PROFILE.md).
Expected values are written here by hand from the specifications (TI SSYA002C and SN74LVTH18502A SCBS668C for JTAG,
Arm IHI 0031G for SWD; excerpts in docs/plans/w11/judge-c4/raw/) and from the sigrok 0.5.3 decoder sources
(raw/sigrok-jtag-swd-0.5.3.txt), not from the implementation. Calibration pairs sit at the thresholds of PROFILE
§2.4 T7 / §3.4: green at the bound, red one ns past.
One PASS/FAIL line per test, then "TC-C4-OFFLINE SUMMARY pass=N fail=M"; exit 1 on any failure.
  TC_C4_IMPL=DIR   import the judge modules from DIR (default: test/judges/tc_c4); tests/stubs = the red run
Standard library only; run locally through tools/hostguard/hostguard.sh python3 -I."""
import json
import os
import shutil
import sys
import tempfile
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)
REPO = os.path.abspath(os.path.join(PKG, "..", "..", ".."))
IMPL = os.path.abspath(os.environ.get("TC_C4_IMPL", PKG))
sys.path.insert(0, IMPL)
sys.path.insert(1, os.path.join(REPO, "test", "judges"))
sys.path.insert(2, os.path.join(REPO, "test", "host"))
import c4cov as cov  # noqa: E402
import c4pts as pt  # noqa: E402
import randrows as rr  # noqa: E402
import rejudge as rj  # noqa: E402
import c4util as cu  # noqa: E402
import jtag_spec as js  # noqa: E402
import jtag_bus as jb  # noqa: E402,F401
import jtag_judge as jj  # noqa: E402
import jtag_synth as jsy  # noqa: E402
import swd_spec as ss  # noqa: E402
import swd_bus as sb  # noqa: E402,F401
import swd_judge as sj  # noqa: E402
import swd_synth as ssy  # noqa: E402
sys.path.insert(3, HERE)
import srd_local as srd  # noqa: E402  (test tool: the kept decoder source, run locally)

LISTS = os.path.join(REPO, "docs", "plans", "w11", "judge-c4", "lists")
RESULTS = []
IDC = "10100101110000111001000000000001"          # 0xA5C39001, most significant bit first (PROFILE §2.1)
# 0x5A311001, bit 0 first (PROFILE §3.3)
DPIDR_LSB = [1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1, 1, 0, 0, 0, 1, 0, 1, 1, 0, 1, 0]


def test(fn):
    RESULTS.append(fn)
    return fn


def eq(got, want, what=""):
    if got != want:
        raise AssertionError(f"{what}: got {got!r}, expected {want!r}")


def true(c, what=""):
    if not c:
        raise AssertionError(what or "condition false")


def raises(fn, exc=ValueError, what=""):
    try:
        fn()
    except exc:
        return
    raise AssertionError(f"{what}: no {exc.__name__}")


def rows(name, spec):
    out = {}
    for line in open(os.path.join(LISTS, name)):
        t = line.split("#", 1)[0].strip()
        if t:
            r = spec.parse_row(t)
            out[r["key"]] = r
    return out


def jcols(row, fault=None):
    pw, res, plan = jsy.synth(row, fault)
    cols, info = jj.judge(pw, row, res, plan, None)
    return {c: v[1] for c, v in cols.items()}, info


def scols(row, fault=None):
    pw, res, plan = ssy.synth(row, fault)
    cols, info = sj.judge(pw, row, res, plan, None)
    return {c: v[1] for c, v in cols.items()}, info


def flat(colsout):
    return {c: v[1] for c, v in colsout.items()}


def only(cols, col, what):
    bad = sorted(c for c, f in cols.items() if f)
    if bad != [col]:
        raise AssertionError(f"{what}: FAIL columns {bad}, expected only {col}: "
                             f"{ {c: cols[c][:1] for c in bad} }")


def has(cols, col, what):
    if not cols[col] or cols["rc"]:
        raise AssertionError(f"{what}: column {col} = {cols[col][:1]}, rc = {cols['rc'][:1]} "
                             f"(expected {col} FAIL with rc PASS)")


def clean(cols, what):
    bad = {c: f[:1] for c, f in cols.items() if f}
    if bad:
        raise AssertionError(f"{what}: findings {bad}")


R1_JTAG = """
J01-id tap rst rti:1 dr:32=00000000
J02-pwr tap rti:2 dr:32=FFFFFFFF
J03-ir tap rst rti:1 ir:4=F dr:8=A5 ir:4=E dr:32=00000000
J04-unk tap rst rti:1 ir:4=0 dr:5=1B ir:4=5 dr:5=0E ir:4=8 dr:3=5 ir:4=E dr:32=00000000
J05-pause tap rst rti:1 dr:32=00000000:p=13,3 ir:4=F:p=2,1 dr:9=155:p=4,2 ir:4=E:pe=2 dr:32=00000000:pe=1
J06-walk tap rst rti:3 w:10110 w:111 rti:1 dr:16=0000 ir:4=F:e=sel dr:4=9:e=sel ir:4=E:e=sel dr:32=00000000 w:111 rst:7 rti:1 dr:32=00000000
J07-rst tap rst rti:1 ir:4=F dr:4=3 w:1000 rst rti:1 dr:32=00000000 ir:4=F w:100010 rst rti:1 dr:32=00000000
J08-stop tap rst rti:1 ir:4=F dr:12=ABC:sl=5,50000:sh=9,20000 ir:4=E dr:32=00000000:sl=17,30000
J09-fast tap rst rti:1 ir:4=F dr:8=A5 ir:4=E dr:32=00000000:p=16,1 ir:4=3 dr:6=2D --tck 500
J10-gl tap rst rti:1 ir:4=F dr:6=2D ir:4=E dr:32=00000000
J11-ab-a tap rst rti:1 ir:4=F dr:8=5A --ab A
J12-ab-b tap rst rti:1 ir:4=F dr:8=7A --ab B
J13-opt-thru tap rst rti:1 ir:8=AF dr:6=15 ir:4=E dr:40=5AC3F00F12
J14-opt-irrst tap rst rti:1 ir:4=F w:11000/00001 w:1/1 rst rti:1 dr:32=00000000
J15-opt-2m5 tap rst rti:1 ir:4=F dr:8=A5 ir:4=E dr:32=00000000:p=16,1 ir:4=3 dr:6=2D --tck 400
J16-opt-3m3 tap rst rti:1 ir:4=F dr:8=A5 ir:4=E dr:32=00000000:p=16,1 ir:4=3 dr:6=2D --tck 300
"""
R1_SWD = """
S01-id dp lr rd:DPIDR
S02-ctrl dp lr rd:DPIDR rd:CTRLSTAT wr:CTRLSTAT=50000000 rd:CTRLSTAT wr:CTRLSTAT=10000000 rd:CTRLSTAT
S03-sel dp lr rd:DPIDR wr:CTRLSTAT=40000000 rd:CTRLSTAT wr:SELECT=010000F0 rd:CTRLSTAT rd:DPIDR
S04-wderr dp lr rd:DPIDR wr:CTRLSTAT=50000000:dpar rd:CTRLSTAT wr:SELECT=00000000 rd:DPIDR wr:ABORT=00000008 rd:CTRLSTAT wr:SELECT=00000000
S05-abort dp lr rd:DPIDR wr:SELECT=00000000:dpar wr:ABORT=00000004 wr:CTRLSTAT=50000000 rd:CTRLSTAT wr:ABORT=0000001C rd:CTRLSTAT
S06-par dp lr rd:DPIDR rd:CTRLSTAT:par lr rd:DPIDR rd:CTRLSTAT
S07-stop dp lr rd:DPIDR wr:CTRLSTAT=50000000:stop lr rd:DPIDR rd:CTRLSTAT
S08-park dp lr rd:DPIDR rd:DPIDR:park lr rd:DPIDR
S09-min dp lr:50:2 rd:DPIDR:i=0 rd:CTRLSTAT:i=0 wr:CTRLSTAT=10000000:i=0 rd:CTRLSTAT:i=0 rd:DPIDR
S10-gl dp lr rd:DPIDR wr:CTRLSTAT=50000000 rd:CTRLSTAT
S11-keep dp lr rd:DPIDR wr:CTRLSTAT=50000000 idle:200 lr rd:DPIDR rd:CTRLSTAT
S12-fast dp lr rd:DPIDR rd:CTRLSTAT wr:CTRLSTAT=50000000 rd:CTRLSTAT wr:SELECT=00000000 rd:CTRLSTAT:par lr rd:DPIDR --swclk 500
S13-ab-a dp lr rd:DPIDR --ab A
S14-ab-b dp lr rd:DPIDR:park --ab B
S15-opt-2m5 dp lr rd:DPIDR rd:CTRLSTAT wr:CTRLSTAT=50000000 rd:CTRLSTAT wr:SELECT=00000000 rd:CTRLSTAT:par lr rd:DPIDR --swclk 400
S16-opt-3m3 dp lr rd:DPIDR rd:CTRLSTAT wr:CTRLSTAT=50000000 rd:CTRLSTAT wr:SELECT=00000000 rd:CTRLSTAT:par lr rd:DPIDR --swclk 300
"""


def r1_lines(names, text):
    """the rows of r1 are in the lists word for word (fix 1 adds rows, it changes none)"""
    have = {}
    for name in names:
        for line in open(os.path.join(LISTS, name)):
            t = line.split("#", 1)[0].split()
            if t:
                have[t[0]] = " ".join(t)
    for line in text.strip().split("\n"):
        eq(have.get(line.split()[0]), line, f"r1 row {line.split()[0]}")


J01 = "J01-id tap rst rti:1 dr:32=00000000"
J03 = "J03-ir tap rst rti:1 ir:4=F dr:8=A5 ir:4=E dr:32=00000000"
S01 = "S01-id dp lr rd:DPIDR"
S02S = "S02 dp lr rd:DPIDR rd:CTRLSTAT wr:CTRLSTAT=50000000 rd:CTRLSTAT"


# ------------------------------------------------------------------------------------------------ JTAG spec
@test
def t_jtag_state_table():
    # SN74LVTH18502A Figure 1 (re-read from the page image): next state for TMS = 0 / 1
    fig = {"TEST-LOGIC-RESET": ("RUN-TEST/IDLE", "TEST-LOGIC-RESET"),
           "RUN-TEST/IDLE": ("RUN-TEST/IDLE", "SELECT-DR-SCAN"),
           "SELECT-DR-SCAN": ("CAPTURE-DR", "SELECT-IR-SCAN"), "SELECT-IR-SCAN": ("CAPTURE-IR", "TEST-LOGIC-RESET")}
    for x in ("DR", "IR"):
        fig.update({f"CAPTURE-{x}": (f"SHIFT-{x}", f"EXIT1-{x}"), f"SHIFT-{x}": (f"SHIFT-{x}", f"EXIT1-{x}"),
                    f"EXIT1-{x}": (f"PAUSE-{x}", f"UPDATE-{x}"), f"PAUSE-{x}": (f"PAUSE-{x}", f"EXIT2-{x}"),
                    f"EXIT2-{x}": (f"SHIFT-{x}", f"UPDATE-{x}"), f"UPDATE-{x}": ("RUN-TEST/IDLE", "SELECT-DR-SCAN")})
    eq({k: tuple(v) for k, v in js.NEXT.items()}, fig, "state table")
    eq(len(js.NEXT), 16, "16 states")
    # five TCK with TMS = 1 reach Test-Logic-Reset from every state (LVTH L46-L47)
    for s0 in js.NEXT:
        s = s0
        for _ in range(5):
            s = js.NEXT[s][1]
        eq(s, "TEST-LOGIC-RESET", f"five TMS = 1 from {s0}")
    eq((js.IDCODE, js.SETUP_MIN), (0xA5C39001, 4), "constants")
    eq(js.IDCODE & 1, 1, "IDCODE bit 0")


@test
def t_jtag_j01_expect():
    r = js.parse_row(J01)
    eq((r["key"], r["plan"], r["tck_ns"], r["want"], r["ab"]), ("J01-id", "tap", 1000, "pass", None), "row fields")
    eq(len(r["cyc"]), 43, "TCK cycles: 5 + 1 + 3 + 32 + 2")
    eq([c["tms"] for c in r["cyc"]], [1] * 5 + [0] + [1, 0, 0] + [0] * 31 + [1] + [1, 0], "TMS")
    e = js.expect(r)
    eq([c["after"] for c in e["cyc"]][:9],
       ["TEST-LOGIC-RESET"] * 5 + ["RUN-TEST/IDLE", "SELECT-DR-SCAN", "CAPTURE-DR", "SHIFT-DR"], "states")
    eq([c["after"] for c in e["cyc"]][-3:], ["EXIT1-DR", "UPDATE-DR", "RUN-TEST/IDLE"], "last states")
    eq([i for i, c in enumerate(e["cyc"]) if c["shift"]], list(range(9, 41)), "shifting rises")
    eq([e["cyc"][i]["tdo"] for i in range(9, 41)], [int(b) for b in reversed(IDC)], "IDCODE, bit 0 first")
    eq([c["oe"] for c in e["cyc"]], [0] * 9 + [1] * 32 + [0, 0], "TDO enabled at the shifting rises only")
    eq(e["rx"], [], "no IR record")
    eq(e["sig_tdo"], [f"DR TDO: {IDC} (0xa5c39001), 32 bits"], "sigrok TDO text")
    eq(e["sig_tdi"], ["DR TDI: " + "0" * 32 + " (0x0), 32 bits"], "sigrok TDI text")
    # the decoder starts in Run-Test/Idle (SRD jtag L096) and prints the state before every rise but the first
    eq(e["sig_states"], ["SELECT-DR-SCAN", "SELECT-IR-SCAN"] + ["TEST-LOGIC-RESET"] * 3 + ["RUN-TEST/IDLE",
       "SELECT-DR-SCAN", "CAPTURE-DR"] + ["SHIFT-DR"] * 32 + ["EXIT1-DR", "UPDATE-DR"], "sigrok states")


@test
def t_jtag_j03_expect():
    e = js.expect(js.parse_row(J03))
    eq(e["rx"], [0xF, 0xE], "IR records")
    eq(e["sig_tdo"], ["IR TDO: 0001 (0x1), 4 bits", "DR TDO: 01001010 (0x4a), 8 bits",
                      "IR TDO: 0001 (0x1), 4 bits", f"DR TDO: {IDC} (0xa5c39001), 32 bits"], "sigrok TDO")
    eq(e["sig_tdi"][:3], ["IR TDI: 1111 (0xf), 4 bits", "DR TDI: 10100101 (0xa5), 8 bits",
                          "IR TDI: 1110 (0xe), 4 bits"], "sigrok TDI")
    eq([s["reg"] for s in e["scans"]], ["IR", "DR", "IR", "DR"], "scans")
    eq(e["scans"][1]["tdo"], [0, 1, 0, 1, 0, 0, 1, 0], "bypass: 0, then TDI one TCK late")
    # power-up without reset: IDCODE is the instruction (J02); TDI ones do not show
    e2 = js.expect(js.parse_row("J02-pwr tap rti:2 dr:32=FFFFFFFF"))
    eq(e2["sig_tdo"], [f"DR TDO: {IDC} (0xa5c39001), 32 bits"], "J02")
    eq(e2["cyc"][0]["before"], "TEST-LOGIC-RESET", "power-up state")


@test
def t_jtag_unknown_and_pause():
    e = js.expect(js.parse_row("J04 tap rst rti:1 ir:4=0 dr:5=1B ir:4=5 dr:5=0E ir:4=8 dr:3=5 ir:4=E dr:32=00000000"))
    eq(e["rx"], [0, 5, 8, 0xE], "IR records")
    eq([s["tdo"] for s in e["scans"] if s["reg"] == "DR"][:3],
       [[0, 1, 1, 0, 1], [0, 0, 1, 1, 1], [0, 1, 0]], "unknown codes select bypass")
    e = js.expect(js.parse_row("J05 tap rst rti:1 dr:32=00000000:p=13,3 ir:4=F:p=2,1 dr:9=155:p=4,2 ir:4=E:pe=2 "
                               "dr:32=00000000:pe=1"))
    # sigrok collects one more sample at the rise that leaves Exit1 (the released line, 1) and drops only the last
    eq(e["sig_tdo"], ["DR TDO: 101001011100001110011000000000001 (0x14b873001), 33 bits",
                      "IR TDO: 00101 (0x5), 5 bits", "DR TDO: 0101011010 (0x15a), 10 bits",
                      "IR TDO: 0001 (0x1), 4 bits", f"DR TDO: {IDC} (0xa5c39001), 32 bits"], "sigrok TDO with pauses")
    eq(e["sig_tdi"][1:4], ["IR TDI: 11011 (0x1b), 5 bits", "DR TDI: 1010100101 (0x2a5), 10 bits",
                           "IR TDI: 1110 (0xe), 4 bits"], "sigrok TDI with pauses")
    eq(e["rx"], [0xF, 0xE], "IR records")
    eq(e["scans"][0]["tdo"], [int(b) for b in reversed(IDC)], "the paused scan loses no bit")
    eq(e["scans"][2]["tdo"], [0, 1, 0, 1, 0, 1, 0, 1, 0], "bypass through a pause")


@test
def t_jtag_walk_reset_optional():
    e = js.expect(js.parse_row("J06 tap rst rti:3 w:10110 w:111 rti:1 dr:16=0000 ir:4=F:e=sel dr:4=9:e=sel "
                               "ir:4=E:e=sel dr:32=00000000 w:111 rst:7 rti:1 dr:32=00000000"))
    eq(e["rx"], [0xF, 0xE], "IR records")
    eq(e["sig_tdo"], ["DR TDO:  (0x0), 0 bits", "DR TDO: 1001000000000001 (0x9001), 16 bits",
                      "IR TDO: 0001 (0x1), 4 bits", "DR TDO: 0010 (0x2), 4 bits", "IR TDO: 0001 (0x1), 4 bits",
                      f"DR TDO: {IDC} (0xa5c39001), 32 bits", f"DR TDO: {IDC} (0xa5c39001), 32 bits"], "sigrok TDO")
    st = [c["after"] for c in e["cyc"]]
    eq(st[8:16], ["SELECT-DR-SCAN", "CAPTURE-DR", "EXIT1-DR", "UPDATE-DR", "RUN-TEST/IDLE", "SELECT-DR-SCAN",
                  "SELECT-IR-SCAN", "TEST-LOGIC-RESET"], "0-bit scan and Select-IR -> reset")
    eq(sum(c["oe"] for c in e["cyc"][:17]), 0, "a 0-bit scan never enables TDO")
    e = js.expect(js.parse_row("J07 tap rst rti:1 ir:4=F dr:4=3 w:1000 rst rti:1 dr:32=00000000 ir:4=F w:100010 rst "
                               "rti:1 dr:32=00000000"))
    eq(e["rx"], [0xF, 0xF], "IR records")
    eq([t for t in e["sig_tdo"] if t.endswith("32 bits")], [f"DR TDO: {IDC} (0xa5c39001), 32 bits"] * 2,
       "IDCODE again after a reset out of Shift-DR and out of Pause-DR")
    # optional rows: the true shift registers
    e = js.expect(js.parse_row("J13 tap rst rti:1 ir:8=AF dr:6=15 ir:4=E dr:40=5AC3F00F12"))
    eq(e["rx"], [0xA, 0xE], "the instruction is the last 4 bits")
    eq(e["scans"][0]["tdo"], [1, 0, 0, 0, 1, 1, 1, 1], "IR 0001, then TDI 4 TCK late")
    eq(e["scans"][3]["tdo"], [int(b) for b in reversed(IDC)] + [0, 1, 0, 0, 1, 0, 0, 0], "IDCODE, then TDI 32 late")
    e = js.expect(js.parse_row("J14 tap rst rti:1 ir:4=F w:11000/00001 w:1/1 rst rti:1 dr:32=00000000"))
    eq(e["rx"], [0xF, 0xC], "reset out of Shift-IR: Update-IR sees 0001 shifted twice with TDI 1")
    eq(e["sig_tdo"][-1], f"DR TDO: {IDC} (0xa5c39001), 32 bits", "and IDCODE is the instruction")


@test
def t_jtag_row_errors_and_timeline():
    for bad in ("J tap", "J tap rst dr:32=0", "J tap rst rti:1 dr:0=0", "J tap rst rti:1 dr:4=1F",
                "J tap rst rti:1 xx:1", "J tap rst rti:1 dr:4=3 --tck 250", "J tap rst rti:1 dr:4=3 --tck 501",
                "J tap rst rti:1 dr:4=3:p=4,1", "J tap rst rti:1 dr:4=3 --bogus 1", "J tap rst rti:1 ir:4=F:e=sel rti:1",
                "J tap rst rti:1 w:10/1", "J tap rst rti:1 dr:4=3:sl=5,100", "J tap rst rti:1 dr:4=3 --ab C"):
        raises(lambda b=bad: js.parse_row(b), ValueError, bad)
    r = js.parse_row("J08 tap rst rti:1 ir:4=F dr:12=ABC:sl=5,50000:sh=9,20000 --tck 400 --want red:bits --ab B")
    eq((r["tck_ns"], r["want"], r["ab"]), (400, "red:bits", "B"), "options")
    tl = js.timeline(r)
    eq(tuple(tl[0]), (0, 200, 400), "first cycle: set at 0, rise after half a period, fall half a period later")
    eq(tuple(tl[1]), (400, 600, 800), "second cycle")
    k = 5 + 1 + 10 + 3 + 4            # 0-based index of data bit 5 of the dr scan
    eq(tl[k][1] - tl[k][0], 200 + 50000, "sl=5: TCK low 50 us longer before that rise")
    eq(tl[k + 4][2] - tl[k + 4][1], 200 + 20000, "sh=9: TCK high 20 us longer after that rise")
    e = js.expect(r)
    eq(e["scans"][1]["tdo"], [0] + [(0xABC >> i) & 1 for i in range(11)], "stops change nothing")


@test
def t_jtag_tap_model_reactive():
    # the bit-level model (bench reference device) gives what expect() gives, cycle by cycle
    for line in (J03, "J05 tap rst rti:1 dr:32=00000000:p=13,3 ir:4=F:p=2,1 dr:9=155:p=4,2 ir:4=E:pe=2",
                 "J14 tap rst rti:1 ir:4=F w:11000/00001 w:1/1 rst rti:1 dr:32=00000000"):
        r = js.parse_row(line)
        e = js.expect(r)
        tap = js.Tap()
        drive, rx = None, []
        for i, c in enumerate(r["cyc"]):
            # the line at this rise is what the TAP put out at the fall before
            eq(drive, e["cyc"][i]["tdo"] if e["cyc"][i]["oe"] else None, f"{r['key']} cycle {i} drive")
            ev = tap.rise(c["tms"], c["tdi"])
            if ev.get("update_ir") is not None:
                rx.append(ev["update_ir"])
            drive = tap.drive()
        eq(rx, e["rx"], f"{r['key']} IR records")
    t = js.Tap()
    eq((t.state, t.drive()), ("TEST-LOGIC-RESET", None), "power-up")


# ------------------------------------------------------------------------------------------------ JTAG judge
@test
def t_jtag_good_rows_clean():
    n = 0
    for name in ("jtag.txt", "jtag-opt.txt"):
        for k, r in rows(name, js).items():
            cols, info = jcols(r)
            clean(cols, f"{k} ideal TAP")
            eq(info["n_rises"], len(r["cyc"]), f"{k} rises")
            n += 1
    eq(n, 30 + len(FIX2_KEYS["jtag.txt"]),
       "rows in the two lists (16 of r1, 13 mandatory and 1 optional of fix 1, the mandatory rows of fix 2)")
    eq(list(rows("jtag.txt", js)), [f"J{i:02d}-{s}" for i, s in enumerate(
        ["id", "pwr", "ir", "unk", "pause", "walk", "rst", "stop", "fast", "gl", "ab-a", "ab-b"], 1)] +
       [f"J{i}-{s}" for i, s in enumerate(["codes-a", "codes-b", "rst-dr-a", "rst-dr-b", "rst-ir", "cap1", "keep",
                                           "stops", "fast-pause", "fast-walk", "fast-cap1"], 17)] +
       ["J29-codes-pe-a", "J30-codes-pe-b"] + FIX2_KEYS["jtag.txt"], "mandatory keys")
    eq(list(rows("jtag-opt.txt", js)), ["J13-opt-thru", "J14-opt-irrst", "J15-opt-2m5", "J16-opt-3m3",
                                        "J28-opt-rstcap"], "optional keys")
    r1_lines(("jtag.txt", "jtag-opt.txt"), R1_JTAG)
    eq({r["plan"] for r in rows("jtag.txt", js).values()}, {"tap"}, "one plan (PROFILE §1.2)")
    eq(rows("jtag.txt", js)["J09-fast"]["tck_ns"], 500, "limit row at 2 MHz")
    for name in ("jtag.txt", "jtag-opt.txt"):
        for k, r in rows(name, js).items():
            true(len(js.expect(r)["rx"]) <= 8, f"{k}: {len(js.expect(r)['rx'])} IR records (PROFILE §1.1)")
    eq(rows("jtag-opt.txt", js)["J16-opt-3m3"]["tck_ns"], 300, "optional row at 3.33 MHz")
    # the silent stub: every row of the mandatory list is red in column bits with rc green
    for k, r in rows("jtag.txt", js).items():
        c, _ = jcols(r, {"silent": True})
        true(c["bits"] and not c["rc"], f"{k} with a silent TAP")


@test
def t_jtag_cal_setup():
    # T7: a TDO change at least 4 ns before the next rise; at a fall or later
    for line, half in ((J01, 500), ("J09 tap rst rti:1 ir:4=F dr:8=A5 --tck 500", 250),
                       ("J16 tap rst rti:1 ir:4=F dr:8=A5 --tck 300", 150)):
        r = js.parse_row(line)
        clean(jcols(r, {"delay_ns": half - 4})[0], f"{r['key']} delay {half - 4}")
        only(jcols(r, {"delay_ns": half - 3})[0], "tim", f"{r['key']} delay {half - 3}")
        clean(jcols(r, {"delay_ns": 0})[0], f"{r['key']} delay 0 (at the fall)")
    r = js.parse_row(J01)
    c, _ = jcols(r, {"delay_ns": -1})
    true(c["tim"], "a change 1 ns before the fall (TCK still high) is a tim finding")
    _, info = jcols(r, {"delay_ns": 123})
    eq(info["tdo_delay_max_ns"], 123, "measured delay")
    # one late change only: the IDCODE bit that follows the rise of cycle 20 (bit 12 = 1 after bit 11 = 0)
    clean(jcols(r, {"delay_ns": 100, "delay_cycle": 20, "delay_ns_at": 496})[0], "one change 4 ns before")
    only(jcols(r, {"delay_ns": 100, "delay_cycle": 20, "delay_ns_at": 497})[0], "tim", "one change 3 ns before")


@test
def t_jtag_cal_bits_drv():
    r = js.parse_row(J03)
    c, _ = jcols(r, {"flip": 20})                # cycle 20 = the second data bit of the bypass scan
    has(c, "bits", "one TDO bit inverted")
    c, _ = jcols(r, {"oe_always": True})
    only(c, "drv", "TDO never released")
    c, _ = jcols(r, {"release_late": 1})
    has(c, "drv", "release one TCK late")
    c, _ = jcols(r, {"enable_early": 1})
    has(c, "drv", "enable one TCK early")
    c, _ = jcols(r, {"silent": True})
    true(c["bits"] and c["drv"] and not c["rc"], "a silent TAP: bits and drv red, rc green")
    c, _ = jcols(r, {"quiet": "uo_out_3"})
    only(c, "drv", "another pad driven")
    c, _ = jcols(r, {"quiet": "uio_oe_5"})
    only(c, "drv", "another pad enabled")
    c, _ = jcols(r, {"bypass_one": True})        # bypass captures 1 instead of 0
    has(c, "bits", "bypass capture 1")
    c, _ = jcols(r, {"no_ir_update": True})      # the bypass scan then reads the identification register
    has(c, "bits", "instruction not updated")


@test
def t_jtag_rc_rx_hyg():
    r = js.parse_row(J03)
    c, _ = jcols(r, {"tms_flip": 7})
    true(c["rc"], "the probe's TMS differs from the row: rc")
    c, _ = jcols(r, {"tdi_flip": 12})
    true(c["rc"], "the probe's TDI differs from the row: rc")
    c, _ = jcols(r, {"drop_rise": 9})
    true(c["rc"], "one TCK pulse missing: rc")
    c, _ = jcols(r, {"probe_late": (10, 7)})
    true(c["rc"], "the probe changes TDI 7 ns after the fall: rc")
    only(jcols(r, {"rx_words": [0x800F]})[0], "rx", "one IR record missing")
    only(jcols(r, {"rx_words": [0x800F, 0x800E, 0x800E]})[0], "rx", "one IR record too many")
    only(jcols(r, {"rx_words": [0x800F, 0x000E]})[0], "rx", "a word that is not an IR record")
    eq(jj.rx_decode([0x1234, 0x12F4], {"ir": {"mask": 0xFF00, "match": 0x1200, "shift": 4}}), ([3, 0xF], []),
       "rx_decode")
    raises(lambda: jj.rx_decode([1], {"ir": {"mask": 1}}), ValueError, "rx_format incomplete")
    pw, res, plan = jsy.synth(r)
    res["finish"]["flags"] = 0x10
    only(flat(jj.judge(pw, r, res, plan, None)[0]), "hyg", "FLAGS ILL")
    pw, res, plan = jsy.synth(r)
    res["finish"]["cores"] = {"1": 0x08}
    only(flat(jj.judge(pw, r, res, plan, None)[0]), "hyg", "core 1 OVERRUN")
    pw, res, plan = jsy.synth(r)
    plan["actions"] = [{"at": 100, "op": "push", "words": [1]}]
    only(flat(jj.judge(pw, r, res, plan, None)[0]), "hyg", "a push action (PROFILE §1.2)")
    pw, res, plan = jsy.synth(r)
    res["complete"] = False
    res["error"] = "x"
    true(jj.judge(pw, r, res, plan, None)[0]["rc"][1], "run not complete: rc")


def _jlines(states, tdi, tdo):
    out, n = [], 0
    for s in states:
        out.append(f"{n}-{n + 10} jtag-1: {s}")
        n += 10
    for a, b in zip(tdi, tdo):
        out += [f"{n}-{n + 1} jtag-1: 1", f"{n}-{n + 5} jtag-1: {a}", f"{n}-{n + 5} jtag-1: {b}"]
        n += 10
    return out


@test
def t_jtag_sig():
    r = js.parse_row(J03)
    e = js.expect(r)
    sig = jj.sig_parse(_jlines(e["sig_states"], e["sig_tdi"], e["sig_tdo"]))
    eq(sig["tdo"], e["sig_tdo"], "parsed TDO strings")
    eq(sig["tdi"], e["sig_tdi"], "parsed TDI strings")
    eq(sig["states"], e["sig_states"], "parsed states")
    pw, res, plan = jsy.synth(r)
    clean(flat(jj.judge(pw, r, res, plan, sig)[0]), "sigrok as expected")
    bad = dict(sig, tdo=[sig["tdo"][0], "DR TDO: 01001011 (0x4b), 8 bits"] + sig["tdo"][2:])
    only(flat(jj.judge(pw, r, res, plan, bad)[0]), "sig", "one TDO bit differs")
    bad = dict(sig, tdo=sig["tdo"][:-1])
    only(flat(jj.judge(pw, r, res, plan, bad)[0]), "sig", "one scan missing")
    bad = dict(sig, states=sig["states"][:-1] + ["PAUSE-DR"])
    only(flat(jj.judge(pw, r, res, plan, bad)[0]), "rc", "the probe's states differ (peer)")
    bad = dict(sig, tdi=["IR TDI: 1110 (0xe), 4 bits"] + sig["tdi"][1:])
    only(flat(jj.judge(pw, r, res, plan, bad)[0]), "rc", "the probe's TDI differs (peer)")
    raises(lambda: jj.sig_parse(["garbage"]), RuntimeError, "unexpected sigrok line")


# ------------------------------------------------------------------------------------------------ SWD spec
@test
def t_swd_request_bits_parity():
    # Start, APnDP, RnW, A[2], A[3], Parity, Stop, Park (ARM B4.2); Figure B4-8 shows the DPIDR read as 1 0 1 0 0 1 0 1
    eq(ss.req_bits(0, 1, 0), [1, 0, 1, 0, 0, 1, 0, 1], "read DPIDR")
    eq(ss.req_bits(0, 1, 1), [1, 0, 1, 1, 0, 0, 0, 1], "read CTRL/STAT")
    eq(ss.req_bits(0, 0, 1), [1, 0, 0, 1, 0, 1, 0, 1], "write CTRL/STAT")
    eq(ss.req_bits(0, 0, 2), [1, 0, 0, 0, 1, 1, 0, 1], "write SELECT")
    eq(ss.req_bits(0, 0, 0), [1, 0, 0, 0, 0, 0, 0, 1], "write ABORT")
    eq([ss.parity32(v) for v in (0x5A311001, 0xF0000000, 0x00000080, 0, 0xFFFFFFFF, 1)], [1, 0, 1, 0, 0, 1], "parity")
    eq(ss.DPIDR, 0x5A311001, "DPIDR")
    eq((ss.DPIDR & 1, (ss.DPIDR >> 12) & 15, (ss.DPIDR >> 16) & 1), (1, 1, 1), "RAO, VERSION 1, MIN")


@test
def t_swd_s01_expect():
    r = ss.parse_row(S01)
    eq((r["key"], r["plan"], r["swclk_ns"], r["want"]), ("S01-id", "dp", 1000, "pass"), "row fields")
    e = ss.expect(r)
    cyc = e["cyc"]
    eq(len(cyc), 56 + 8 + 46 + 8 + 8, "cycles: line reset, read, idle, final idle")
    host = [c["host"] for c in cyc]
    eq(host[:64], [1] * 56 + [0] * 8, "line reset: 56 high, 8 low")
    eq(host[64:72], [1, 0, 1, 0, 0, 1, 0, 1], "request")
    eq(host[72:110], [None] * 38, "the host releases for 38 cycles (Trn, ACK, data, parity, Trn)")
    eq(host[110:], [0] * 16, "idle")
    chip = [c["chip"] for c in cyc]
    eq(chip[:72], [None] * 72, "the target drives nothing before the ACK")
    eq(chip[72:75], [1, 0, 0], "ACK OK on the wire")
    eq(chip[75:107], DPIDR_LSB, "DPIDR, bit 0 first")
    eq(chip[107], 1, "parity of 0x5A311001 (9 ones)")
    eq(chip[108:], [None] * 18, "released from rise(s+44)")
    eq(e["sig"], ["LINERESET", "IDCODE", "OK", "0x5a311001"], "sigrok texts")
    eq(e["rx"], [], "no write record")


@test
def t_swd_registers_and_sticky():
    e = ss.expect(ss.parse_row("S02 dp lr rd:DPIDR rd:CTRLSTAT wr:CTRLSTAT=50000000 rd:CTRLSTAT wr:CTRLSTAT=10000000 "
                               "rd:CTRLSTAT"))
    eq(e["answers"], [None, ("OK", 0x5A311001), ("OK", 0), ("OK", None), ("OK", 0xF0000000), ("OK", None),
                      ("OK", 0x30000000)], "power-up bits: acknowledge tied to request (B2.3.4)")
    eq(e["rx"], [(1, 0x50000000), (1, 0x10000000)], "write records")
    eq(e["sig"], ["LINERESET", "IDCODE", "OK", "0x5a311001", "R CTRL/STAT", "OK", "0x00000000", "W CTRL/STAT", "OK",
                  "0x50000000", "R CTRL/STAT", "OK", "0xf0000000", "W CTRL/STAT", "OK", "0x10000000", "R CTRL/STAT",
                  "OK", "0x30000000"], "sigrok texts")
    e = ss.expect(ss.parse_row("S04 dp lr rd:DPIDR wr:CTRLSTAT=50000000:dpar rd:CTRLSTAT wr:SELECT=00000000 rd:DPIDR "
                               "wr:ABORT=00000008 rd:CTRLSTAT wr:SELECT=00000000"))
    eq(e["answers"][2:], [("OK", None), ("OK", 0x00000080), ("FAULT", None), ("OK", 0x5A311001), ("OK", None),
                          ("OK", 0), ("OK", None)], "WDATAERR: set, FAULT, cleared by ABORT.WDERRCLR")
    eq(e["rx"], [(0, 0x00000008), (2, 0)], "a discarded write leaves no record; a FAULTed one neither")
    eq(e["sig"][4:12], ["W CTRL/STAT", "OK", "0x50000000", "01", "R CTRL/STAT", "OK", "0x00000080", "W SELECT"],
       "sigrok: the parity annotation only for the wrong data parity (computed 0, got 1)")
    eq(e["sig"][12], "FAULT", "sigrok FAULT")
    e = ss.expect(ss.parse_row("S05 dp lr rd:DPIDR wr:SELECT=00000000:dpar wr:ABORT=00000004 wr:CTRLSTAT=50000000 "
                               "rd:CTRLSTAT wr:ABORT=0000001C rd:CTRLSTAT"))
    eq(e["answers"][2:], [("OK", None), ("OK", None), ("FAULT", None), ("OK", 0x80), ("OK", None), ("OK", 0)],
       "STKERRCLR alone does not clear WDATAERR; bit 3 does")
    eq(e["rx"], [(0, 4), (0, 0x1C)], "ABORT writes")
    e = ss.expect(ss.parse_row("S11 dp lr rd:DPIDR wr:CTRLSTAT=50000000 idle:200 lr rd:DPIDR rd:CTRLSTAT"))
    eq(e["answers"][-1], ("OK", 0xF0000000), "a line reset does not clear CTRL/STAT (B4.3.3)")


@test
def t_swd_protocol_errors_and_cycles():
    e = ss.expect(ss.parse_row("S06 dp lr rd:DPIDR rd:CTRLSTAT:par lr rd:DPIDR rd:CTRLSTAT"))
    eq(e["answers"], [None, ("OK", 0x5A311001), (None, None), None, ("OK", 0x5A311001), ("OK", 0)], "answers")
    cyc = e["cyc"]
    s = 64 + 54                      # the wrong request's Start cycle (0-based)
    eq([c["host"] for c in cyc[s:s + 8]], [1, 0, 1, 1, 0, 1, 0, 1], "parity bit inverted")
    eq([c["host"] for c in cyc[s + 8:s + 45]], [None] * 37, "the host does not drive for 37 cycles")
    eq([c["chip"] for c in cyc[s:s + 53]], [None] * 53, "the target drives nothing")
    eq([c["host"] for c in cyc[s + 45:s + 53]], [0] * 8, "idle")
    eq([c["host"] for c in cyc[s + 53:s + 53 + 64]], [1] * 56 + [0] * 8, "then the line reset")
    eq(e["sig"], ["LINERESET", "IDCODE", "OK", "0x5a311001", "R CTRL/STAT", "NOREPLY", "LINERESET", "IDCODE", "OK",
                  "0x5a311001", "R CTRL/STAT", "OK", "0x00000000"], "sigrok: the decoder ignores the request parity")
    e = ss.expect(ss.parse_row("S07 dp lr rd:DPIDR wr:CTRLSTAT=50000000:stop lr rd:DPIDR rd:CTRLSTAT"))
    eq([c["host"] for c in e["cyc"][118:126]], [1, 0, 0, 1, 0, 1, 1, 1], "Stop = 1")
    eq(e["sig"], ["LINERESET", "IDCODE", "OK", "0x5a311001", "LINERESET", "IDCODE", "OK", "0x5a311001",
                  "R CTRL/STAT", "OK", "0x00000000"], "sigrok shows nothing for a request with Stop = 1")
    eq(e["rx"], [], "no record")
    e = ss.expect(ss.parse_row("S14 dp lr rd:DPIDR:park"))
    eq([c["host"] for c in e["cyc"][64:72]], [1, 0, 1, 0, 0, 1, 0, 0], "Park = 0")
    eq([c["chip"] for c in e["cyc"]], [None] * len(e["cyc"]), "no answer at all")
    eq(e["sig"], ["LINERESET"], "sigrok")
    # write: ACK, turnaround, data from cycle s+13, parity in cycle s+45; FAULT: 13 cycles
    e = ss.expect(ss.parse_row("Sx dp lr rd:DPIDR wr:CTRLSTAT=50000000:i=0 rd:CTRLSTAT"))
    cyc, s = e["cyc"], 118
    eq([c["chip"] for c in cyc[s + 8:s + 11]], [1, 0, 0], "ACK")
    eq([c["host"] for c in cyc[s + 8:s + 13]], [None] * 5, "host released: Trn, ACK, Trn")
    eq([c["host"] for c in cyc[s + 13:s + 45]], [(0x50000000 >> i) & 1 for i in range(32)], "WDATA, bit 0 first")
    eq(cyc[s + 45]["host"], 0, "data parity (2 ones)")
    eq([c["host"] for c in cyc[s + 46:s + 54]], [1, 0, 1, 1, 0, 0, 0, 1], ":i=0: the next request follows at once")
    e = ss.expect(ss.parse_row("Sy dp lr:50:2 rd:DPIDR:i=0 rd:CTRLSTAT:i=0 rd:DPIDR"))
    eq([c["host"] for c in e["cyc"][:60]], [1] * 50 + [0, 0] + [1, 0, 1, 0, 0, 1, 0, 1], "shortest line reset")
    eq([c["host"] for c in e["cyc"][52 + 46:52 + 54]], [1, 0, 1, 1, 0, 0, 0, 1], "a read is 46 cycles")
    e = ss.expect(ss.parse_row("Sz dp lr rd:DPIDR wr:SELECT=00000000:dpar wr:SELECT=00000010:i=0 rd:DPIDR"))
    s = 64 + 54 + 54
    eq([c["chip"] for c in e["cyc"][s + 8:s + 11]], [0, 0, 1], "FAULT on the wire")
    eq([c["host"] for c in e["cyc"][s + 8:s + 13]], [None] * 5, "host released through cycle s+12")
    eq([c["host"] for c in e["cyc"][s + 13:s + 21]], [1, 0, 1, 0, 0, 1, 0, 1], "FAULT: the next request from cycle s+13")


@test
def t_swd_row_errors():
    for bad in ("S dp", "S dp lr rd:XYZ", "S dp lr wr:DPIDR=00000000", "S dp lr rd:ABORT", "S dp lr wr:CTRLSTAT=1",
                "S dp lr wr:CTRLSTAT=00000001", "S dp lr wr:CTRLSTAT=50000000:bogus", "S dp lr rd:DPIDR:i=3",
                "S dp lr:49:2 rd:DPIDR", "S dp lr:50:1 rd:DPIDR", "S dp lr rd:DPIDR --swclk 250",
                "S dp lr rd:DPIDR:i=0 idle:5", "S dp lr rd:DPIDR --swclk 333", "S dp lr rd:DPIDR:dpar",
                "S dp lr wr:SELECT=00000001", "S dp lr wr:ABORT=00000001", "S dp lr rd:DPIDR:par rd:DPIDR",
                "S dp rd:DPIDR", "S dp lr rd:DPIDR --frob"):
        raises(lambda b=bad: ss.parse_row(b), ValueError, bad)
    r = ss.parse_row("S12 dp lr rd:DPIDR --swclk 500 --want red:bits --ab A")
    eq((r["swclk_ns"], r["want"], r["ab"]), (500, "red:bits", "A"), "options")
    eq(len(ss.expect(ss.parse_row("S dp lr rd:DPIDR idle:5"))["cyc"]), 126 + 5, "idle:5 after 8 idle cycles is 13")


@test
def t_swd_wire_model_reactive():
    # the bit-level target (bench reference device) fed with the host's bits gives what expect() gives
    for line in ("S04 dp lr rd:DPIDR wr:CTRLSTAT=50000000:dpar rd:CTRLSTAT wr:SELECT=00000000 rd:DPIDR "
                 "wr:ABORT=00000008 rd:CTRLSTAT wr:SELECT=00000000",
                 "S09 dp lr:50:2 rd:DPIDR:i=0 rd:CTRLSTAT:i=0 wr:CTRLSTAT=10000000:i=0 rd:CTRLSTAT:i=0 rd:DPIDR",
                 "S06 dp lr rd:DPIDR rd:CTRLSTAT:par lr rd:DPIDR rd:CTRLSTAT",
                 "S07 dp lr rd:DPIDR wr:CTRLSTAT=50000000:stop lr rd:DPIDR rd:CTRLSTAT",
                 "S08 dp lr rd:DPIDR rd:DPIDR:park lr rd:DPIDR",
                 "Sz dp lr rd:DPIDR wr:SELECT=00000000:dpar wr:SELECT=00000010:i=0 rd:DPIDR"):
        r = ss.parse_row(line)
        e = ss.expect(r)
        true(len(e["cyc"]) > 100 and any(c["chip"] is not None for c in e["cyc"]), f"{r['key']}: cycles expected")
        dp = ss.DpWire()
        drive, got = None, []
        for i, c in enumerate(e["cyc"]):
            # at rise(n) the target samples the line as it was before the rise: the host's bit, its own drive,
            # or the pull-up
            lvl = c["host"] if c["host"] is not None else (drive if drive is not None else 1)
            drive = dp.rise(lvl)
            got.append(drive)
        eq(got, [c["chip"] for c in e["cyc"]], f"{r['key']} target drive per cycle")
        eq(dp.writes, e["rx"], f"{r['key']} write records")


# ------------------------------------------------------------------------------------------------ SWD judge
@test
def t_swd_good_rows_clean():
    n = 0
    for name in ("swd.txt", "swd-opt.txt"):
        for k, r in rows(name, ss).items():
            cols, info = scols(r)
            clean(cols, f"{k} ideal target")
            eq(info["n_rises"], len(ss.expect(r)["cyc"]), f"{k} rises")
            n += 1
    eq(n, 47 + len(FIX2_KEYS["swd.txt"]),
       "rows in the two lists (16 of r1, 31 mandatory of fix 1, the mandatory rows of fix 2)")
    eq(list(rows("swd.txt", ss)), [f"S{i:02d}-{s}" for i, s in enumerate(
        ["id", "ctrl", "sel", "wderr", "abort", "par", "stop", "park", "min", "gl", "keep", "fast", "ab-a", "ab-b"], 1)] +
       [f"S{i}-{s}" for i, s in enumerate(
           ["pe-idr", "pe-rcs", "pe-wab", "pe-wcs", "pe-wse", "pe2-idr", "pe2-rcs", "pe2-wab", "pe2-wcs", "pe2-wse",
            "ab1", "ab0-a", "ab0-b", "ab0-c", "ab0-d", "cs-flt", "cs-10e", "cs-40e", "cs-bits", "cs-ab", "lr-wderr",
            "lr-len", "lr-err", "lr-min", "dpar", "i0", "fast-flt", "fast-min", "pe-rst", "pe2-rst", "rx-bits"],
           17)] + FIX2_KEYS["swd.txt"], "mandatory keys")
    eq(list(rows("swd-opt.txt", ss)), ["S15-opt-2m5", "S16-opt-3m3"], "optional keys")
    r1_lines(("swd.txt", "swd-opt.txt"), R1_SWD)
    # no row gives more than 8 RX words (PROFILE §1.1: a plan without timed pops works with a FIFO of 8)
    for name in ("swd.txt", "swd-opt.txt"):
        for k, r in rows(name, ss).items():
            true(3 * len(ss.expect(r)["rx"]) <= 8, f"{k}: {len(ss.expect(r)['rx'])} write records")
    eq({r["plan"] for r in rows("swd.txt", ss).values()}, {"dp"}, "one plan (PROFILE §1.2)")
    eq(rows("swd.txt", ss)["S12-fast"]["swclk_ns"], 500, "limit row at 2 MHz")
    # the silent stub: every row but S14-ab-b (one wrong request: silence is right) is red in bits with rc green
    for k, r in rows("swd.txt", ss).items():
        c, _ = scols(r, {"silent": "all"})
        if k == "S14-ab-b":
            clean(c, f"{k} with a silent target")
        else:
            true(c["bits"] and not c["rc"], f"{k} with a silent target")


@test
def t_swd_cal_timing():
    # §3.4: every change of the target's drive while SWCLK is high: at or after a rise, before the next fall
    for line, half in ((S01, 500), ("S12 dp lr rd:DPIDR wr:CTRLSTAT=50000000 rd:CTRLSTAT --swclk 500", 250),
                       ("S16 dp lr rd:DPIDR wr:CTRLSTAT=50000000 rd:CTRLSTAT --swclk 300", 150)):
        r = ss.parse_row(line)
        clean(scols(r, {"delay_ns": half - 1})[0], f"{r['key']} delay {half - 1}")
        c, _ = scols(r, {"delay_ns": half})
        true(c["tim"] and not c["rc"], f"{r['key']} delay {half}: tim")
        clean(scols(r, {"delay_ns": 0})[0], f"{r['key']} delay 0 (at the rise)")
    r = ss.parse_row(S01)
    _, info = scols(r, {"delay_ns": 77})
    eq(info["swdio_delay_max_ns"], 77, "measured delay")
    # one late change only: DPIDR bit 12 = 1 after bit 11 = 0, launched at the rise of cycle 75 + 12
    clean(scols(r, {"delay_ns": 100, "delay_cycle": 87, "delay_ns_at": 499})[0], "one change 1 ns before the fall")
    c, _ = scols(r, {"delay_ns": 100, "delay_cycle": 87, "delay_ns_at": 500})
    true(c["tim"] and not c["rc"], "one change at the fall: tim")


@test
def t_swd_cal_bits_drv():
    r = ss.parse_row(S02S)
    has(scols(r, {"flip": 80})[0], "bits", "one data bit inverted")
    has(scols(r, {"flip": 72})[0], "bits", "ACK bit 0 inverted")
    c, _ = scols(r, {"silent": 1})
    true(c["bits"] and c["drv"] and not c["rc"], "no answer to the DPIDR read: bits and drv")
    has(scols(r, {"release_late": 1})[0], "drv", "release one cycle late after a read")
    has(scols(r, {"start_early": 1})[0], "drv", "ACK one cycle early (in the turnaround)")
    only(scols(r, {"quiet": "uo_out_0"})[0], "drv", "another pad driven")
    has(scols(r, {"no_store": True})[0], "bits", "CTRL/STAT not stored")
    r2 = ss.parse_row("S06 dp lr rd:DPIDR rd:CTRLSTAT:par lr rd:DPIDR rd:CTRLSTAT")
    has(scols(r2, {"answer_errors": True})[0], "drv", "an answer to a request with a wrong parity")
    r3 = ss.parse_row("S04 dp lr rd:DPIDR wr:CTRLSTAT=50000000:dpar rd:CTRLSTAT wr:SELECT=00000000 rd:DPIDR")
    has(scols(r3, {"no_sticky": True})[0], "bits", "WDATAERR not kept: OK where FAULT is due")
    r4 = ss.parse_row("S08 dp lr rd:DPIDR rd:DPIDR:park lr rd:DPIDR")
    has(scols(r4, {"no_recover": True})[0], "bits", "no answer after the line reset")


@test
def t_swd_rc_rx_hyg():
    r = ss.parse_row(S02S)
    true(scols(r, {"host_flip": 66})[0]["rc"], "the host's bit differs from the row: rc")
    true(scols(r, {"drop_cycle": 70})[0]["rc"], "one SWCLK pulse missing: rc")
    true(scols(r, {"host_late": (70, 9)})[0]["rc"], "the host changes SWDIO 9 ns after the fall: rc")
    true(scols(r, {"host_holds": 75})[0]["rc"], "the host's drive record: still driving in the ACK: rc")
    only(scols(r, {"rx_words": []})[0], "rx", "the write record missing")
    only(scols(r, {"rx_words": [0x8001, 0x0000, 0x5000, 0x8001]})[0], "rx", "a header without data")
    only(scols(r, {"rx_words": [0x8001, 0x5000, 0x0000]})[0], "rx", "halves swapped")
    fmt = {"wr": {"mask": 0xF000, "match": 0x8000, "a_shift": 0}, "data": "lo_hi"}
    eq(sj.rx_decode([0x8001, 0x0000, 0x5000, 0x8002, 0x00F0, 0x0100], fmt), ([(1, 0x50000000), (2, 0x010000F0)], []),
       "rx_decode lo_hi")
    eq(sj.rx_decode([0x8000, 0x1234, 0x5678], dict(fmt, data="hi_lo")), ([(0, 0x12345678)], []), "rx_decode hi_lo")
    raises(lambda: sj.rx_decode([1], {"wr": {"mask": 1}}), ValueError, "rx_format incomplete")
    pw, res, plan = ssy.synth(r)
    res["finish"]["hif_err"] = 2
    only(flat(sj.judge(pw, r, res, plan, None)[0]), "hyg", "HIF_ERR")
    pw, res, plan = ssy.synth(r)
    plan["actions"] = [{"at": 5, "op": "push", "words": [0]}]
    only(flat(sj.judge(pw, r, res, plan, None)[0]), "hyg", "a push action")
    pw, res, plan = ssy.synth(r)
    res["peer"]["done"] = False
    true(sj.judge(pw, r, res, plan, None)[0]["rc"][1], "peer not done: rc")


@test
def t_swd_sig():
    r = ss.parse_row(S02S)
    e = ss.expect(r)
    lines = [f"{10 * i}-{10 * i + 5} swd-1: {t}" for i, t in enumerate(e["sig"])]
    texts = sj.sig_parse(lines)
    eq(texts, e["sig"], "parsed texts")
    pw, res, plan = ssy.synth(r)
    # repair 3 (K3): the judge takes the decoder's texts of the run and its texts of the correct wire of the row
    clean(flat(sj.judge(pw, r, res, plan, texts, e["sig"])[0]), "sigrok as on the correct wire")
    bad = list(texts)
    bad[3] = "0x5a311003"
    only(flat(sj.judge(pw, r, res, plan, bad, e["sig"])[0]), "sig", "one data bit differs")
    only(flat(sj.judge(pw, r, res, plan, texts[:-2], e["sig"])[0]), "sig", "an answer missing")
    raises(lambda: sj.sig_parse(["12 swd: x"]), RuntimeError, "unexpected sigrok line")


# ------------------------------------------------------------------------------------------------ fix 1: drv over the interval
@test
def t_jtag_drv_interval():
    # T4 speaks of every moment ("stays released in every other state"), not of the TCK rises: a drive pulse or
    # a release that begins and ends between two clock edges is a drv finding (blind round, H5: case JE42)
    r = js.parse_row(J03)
    # cycles of J03: 0-4 reset, 5 Run-Test/Idle, 9 the entry into Shift-IR, 10-13 the 4 instruction bits (13
    # enters Exit1-IR), 14 Update-IR, 15 Run-Test/Idle, 18 the entry into Shift-DR, 19-26 the 8 bypass bits
    eq([c["after"] for c in js.expect(r)["cyc"]][5:19],
       ["RUN-TEST/IDLE", "SELECT-DR-SCAN", "SELECT-IR-SCAN", "CAPTURE-IR", "SHIFT-IR", "SHIFT-IR", "SHIFT-IR",
        "SHIFT-IR", "EXIT1-IR", "UPDATE-IR", "RUN-TEST/IDLE", "SELECT-DR-SCAN", "CAPTURE-DR", "SHIFT-DR"], "states")
    # JE42: TDO enabled for 200 ns inside the TCK-low phase in Run-Test/Idle, released 200 ns before the rise
    only(jcols(r, {"pulse": (5, 100, 200, 1)})[0], "drv", "a 200 ns drive pulse in Run-Test/Idle")
    only(jcols(r, {"pulse": (5, 100, 200, 0)})[0], "drv", "the same pulse with the level 0")
    only(jcols(r, {"pulse": (5, 0, 1, 1)})[0], "drv", "a 1 ns pulse at the TCK fall")
    only(jcols(r, {"pulse": (5, 495, 1, 1)})[0], "drv", "a 1 ns pulse 5 ns before the next rise")
    for cyc, st in ((2, "Test-Logic-Reset"), (6, "Select-DR-Scan"), (7, "Select-IR-Scan"), (8, "Capture-IR"),
                    (14, "Update-IR"), (15, "Run-Test/Idle"), (16, "Select-DR-Scan"), (17, "Capture-DR"),
                    (27, "Update-DR")):
        only(jcols(r, {"pulse": (cyc, 100, 200, 1)})[0], "drv", f"a drive pulse in {st}")
    only(jcols(r, {"pulse": (-1, -20000, 25, 1)})[0], "drv", "a drive pulse before peer time 0")
    only(jcols(r, {"pulse": (75, 3000, 25, 1)})[0], "drv", "a drive pulse after the last TCK cycle")
    # in the half period of the release (Exit1-IR, TCK low; the release comes 100 ns after the fall): driven again
    only(jcols(r, {"pulse": (13, 200, 100, 1)})[0], "drv", "driven again after the release")
    # released between two shifting rises and driven again before the setup bound: the level at every rise,
    # the enable at every rise and the place of every change (T7) are right
    only(jcols(r, {"gap": (20, 200, 100)})[0], "drv", "released for 100 ns inside a data scan")
    only(jcols(r, {"gap": (10, 150, 1)})[0], "drv", "released for 1 ns inside an instruction scan")
    # enabled, released and enabled again in the half period after the entry into Shift-IR
    only(jcols(r, {"gap": (9, 150, 100)})[0], "drv", "two enables after one entry into Shift")
    # a pulse while TCK is high is also a T7 finding
    c, _ = jcols(r, {"pulse": (5, -300, 100, 1)})
    true(c["drv"] and c["tim"] and not c["rc"], "a drive pulse while TCK is high: drv and tim")
    # the stopped clock (J08: TCK low 50 us longer before the rise of data bit 5): released for 10 us in the stop
    r8 = rows("jtag.txt", js)["J08-stop"]
    only(jcols(r8, {"gap": (22, 20000, 10000)})[0], "drv", "released for 10 us while TCK stands low in Shift-DR")
    # the finding names the interval and the state
    msg = jcols(r, {"pulse": (5, 100, 200, 1)})[0]["drv"][0]
    t0 = jsy.PEER0 + js.timeline(r)[5][2] + 100
    true(str(t0) in msg and str(t0 + 200) in msg and "RUN-TEST/IDLE" in msg and "T4" in msg, f"message: {msg}")
    # what T4 with T7 allows stays clean: enable, change and release at the fall itself and 4 ns before the rise
    for d in (0, 1, 250, 496):
        clean(jcols(r, {"delay_ns": d})[0], f"every drive change {d} ns after its TCK fall")
    for k, row in rows("jtag.txt", js).items():
        clean(jcols(row, {"delay_ns": 0})[0], f"{k}: every drive change at its TCK fall")
        clean(jcols(row, {"delay_ns": row["tck_ns"] // 2 - 4})[0], f"{k}: every drive change 4 ns before the rise")


@test
def t_swd_drv_interval():
    # §3.4 "drive nothing" speaks of every moment, not of the SWCLK falls (blind round, H5: case SE50)
    r = ss.parse_row("S06 dp lr rd:DPIDR rd:CTRLSTAT:par lr rd:DPIDR rd:CTRLSTAT")
    cyc = ss.expect(r)["cyc"]
    # cycles (from 0): 0-63 line reset, 64-71 the DPIDR request, 72-107 its answer, 108-109 turnaround, 110-117
    # idle, 118-125 the request with the wrong parity, 126-162 no answer, 163-170 idle, 171-234 line reset
    eq([i for i, c in enumerate(cyc) if c["chip"] is not None][:37], list(range(72, 108)) + [243], "answer cycles")
    eq((cyc[118]["what"], cyc[126]["what"], cyc[162]["what"], cyc[163]["what"]),
       ("rd CTRLSTAT request", "rd CTRLSTAT: no answer", "rd CTRLSTAT: no answer", "idle"), "the refused request")
    # SE50: SWDIO driven to 1 for 125 ns inside the SWCLK-high phase of the ACK[0] slot of the refused request
    only(scols(r, {"pulse": (126, 100, 125, 1)})[0], "drv", "a 125 ns drive pulse in the ACK slot of a refused request")
    only(scols(r, {"pulse": (126, 100, 125, 0)})[0], "drv", "the same pulse with the level 0")
    only(scols(r, {"pulse": (126, 0, 1, 1)})[0], "drv", "a 1 ns pulse at the rise")
    only(scols(r, {"pulse": (127, 100, 125, 1)})[0], "drv", "a pulse in the ACK[1] slot")
    only(scols(r, {"pulse": (140, 100, 125, 1)})[0], "drv", "a pulse in a data slot of the refused request")
    only(scols(r, {"pulse": (162, 100, 125, 1)})[0], "drv", "a pulse in the last cycle the host leaves undriven")
    # after a read the target releases at rise(s+44) (cycle 108); cycle 109 is the host's turnaround
    only(scols(r, {"pulse": (109, 100, 100, 1)})[0], "drv", "a drive pulse in the turnaround cycle after a read")
    only(scols(r, {"pulse": (108, 200, 100, 1)})[0], "drv", "driven again after the release")
    # released inside the answer and driven again before the fall: the bit at every fall, the enable at every
    # fall and the place of every change are right
    only(scols(r, {"gap": (80, 200, 100)})[0], "drv", "released for 100 ns inside the read data")
    only(scols(r, {"gap": (73, 150, 1)})[0], "drv", "released for 1 ns inside the ACK")
    only(scols(r, {"gap": (72, 150, 100)})[0], "drv", "two drive starts in the half period of rise(s+8)")
    # a pulse while SWCLK is low is also a timing finding
    c, _ = scols(r, {"pulse": (126, 600, 100, 1)})
    true(c["drv"] and c["tim"] and not c["rc"], "a drive pulse while SWCLK is low: drv and tim")
    c, _ = scols(r, {"pulse": (-1, -20000, 25, 1)})
    true(c["drv"] and not c["rc"], "a drive pulse before peer time 0")
    c, _ = scols(r, {"pulse": (len(cyc) - 1, 3000, 25, 1)})
    true(c["drv"] and not c["rc"], "a drive pulse after the last SWCLK cycle")
    # a write: ACK in cycles s+8 .. s+10, release at rise(s+11); cycle s+12 is still undriven by the host
    r2 = ss.parse_row(S02S)
    c2 = ss.expect(r2)["cyc"]
    eq(([c["chip"] for c in c2[180:183]], [c["host"] for c in c2[183:186]]), ([1, 0, 0], [None, None, 0]),
       "the write's ACK and turnaround")
    only(scols(r2, {"pulse": (184, 100, 100, 1)})[0], "drv", "a drive pulse in the turnaround cycle before WDATA")
    only(scols(r2, {"pulse": (183, 250, 100, 0)})[0], "drv", "driven again after the release of the ACK")
    msg = scols(r, {"pulse": (126, 100, 125, 1)})[0]["drv"][0]
    t0 = ssy.PEER0 + 126 * 1000 + 500 + 100
    true(str(t0) in msg and str(t0 + 125) in msg and "no answer" in msg and "3.4" in msg, f"message: {msg}")
    # what §3.4 allows stays clean: start, change and release at the rise itself and 1 ns before the fall
    for d in (0, 1, 250, 499):
        clean(scols(r, {"delay_ns": d})[0], f"every drive change {d} ns after its SWCLK rise")
    for k, row in rows("swd.txt", ss).items():
        clean(scols(row, {"delay_ns": 0})[0], f"{k}: every drive change at its SWCLK rise")
        clean(scols(row, {"delay_ns": row["swclk_ns"] // 2 - 1})[0], f"{k}: every drive change 1 ns before the fall")



# ------------------------------------------------------------------------------------------------ fix 1: coverage
@test
def t_jtag_stop_steps():
    # sl=K,NS / sh=K,NS on rst, rti and w count the cycles of the step (PROFILE §2.8, fix 1)
    r = js.parse_row("J tap rst:sh=5,7000 rti:1:sl=1,10000 w:1100/0001:sh=2,300:sl=4,200 rti:2")
    eq([(c["lo"], c["hi"]) for c in r["cyc"]],
       [(0, 0)] * 4 + [(0, 7000), (10000, 0), (0, 0), (0, 300), (0, 0), (200, 0), (0, 0), (0, 0)], "stops per cycle")
    eq([(c["tms"], c["tdi"]) for c in r["cyc"]][5:10], [(0, 0), (1, 0), (1, 0), (0, 0), (0, 1)], "the lines")
    tl = js.timeline(r)
    eq((tl[4][2] - tl[4][1], tl[5][1] - tl[5][0], tl[6][1] - tl[6][0]), (500 + 7000, 500 + 10000, 500), "the phases")
    eq(js.parse_row("J tap rst:3:sl=3,40 rti:1")["cyc"][2]["lo"], 40, "rst:N with a stop")
    eq(js.expect(r)["cyc"][9]["after"], "SHIFT-IR", "the walk is the one without the stops")
    for bad in ("J tap rst:sl=6,100 rti:1", "J tap rst rti:2:sh=3,100", "J tap rst rti:1 w:10/01:sl=3,5 rti:1",
                "J tap rst rti:1:sl=0,5", "J tap rst rti:1:sl=1", "J tap rst rti:1:p=1,1"):
        raises(lambda b=bad: js.parse_row(b), ValueError, bad)
    # the row with a stop in every state: both phases in each of the 16 states
    r = rows("jtag.txt", js)["J24-stops"]
    e = js.expect(r)
    lo = {e["cyc"][i]["before"] for i, c in enumerate(r["cyc"]) if c["lo"]}
    hi = {e["cyc"][i]["after"] for i, c in enumerate(r["cyc"]) if c["hi"]}
    eq((len(lo), len(hi)), (16, 16), "J24-stops: states with TCK standing low / high")
    eq(e["rx"], [0xF, 0xE], "J24-stops: the stops change nothing")


@test
def t_coverage_classes():
    # COVERAGE.md: every class of the contract has a mandatory row on which the wrong chip of that class is red
    cl = cov.classes()
    ls = cov.lists(REPO)
    eq((len(cl), len({c["id"] for c in cl})), (305, 305), "classes, distinct ids")
    eq((sum(1 for c in cl if c["proto"] == "jtag"), sum(1 for c in cl if c["proto"] == "swd")), (153, 152), "per protocol")
    for c in cl:
        by = {r["key"]: r for r in ls[c["proto"]]}
        true(c["rows"] and c["muts"], f"{c['id']}: a row and a wrong chip")
        for k in c["rows"]:
            true(k in by, f"{c['id']}: {k} is not a mandatory row")
            for m in c["muts"]:
                f = cov.kill(c["proto"], m, by[k])
                true(f and set(f) <= {"bits", "drv", "tim", "rx"}, f"{c['id']}: the wrong chip {m} on {k}: {f}")
    # classes the rules give: 16 instruction codes by each of the 2 ways into Update-IR, 32 edges at each rate, 2
    # stop phases in 16 states, 5 request kinds times 7 fault sets and 7 more in the reset state, 8 ABORT values
    # times 2 flag states, the data bits 2 to 31 of the write record
    n = lambda pre: sum(1 for c in cl if c["id"].startswith(pre))  # noqa: E731
    eq((n("J-code-"), n("J-codep-"), n("J-edge-"), n("J-fast-edge-"), n("J-stop-"), n("J-rst-"), n("S-pe-"),
        n("S-pe-rst-"), n("S-ab1-"), n("S-ab0-"), n("S-ack-"), n("S-dpar-"), n("S-csval-"), n("S-cstr-"),
        n("S-rx-bit-"), n("S-lr-after-")), (16, 16, 32, 32, 32, 14, 42, 7, 8, 8, 10, 8, 8, 8, 30, 5), "classes")
    # the ideal device is no wrong chip: the mutant machinery itself changes nothing
    for proto, spec in (("jtag", js), ("swd", ss)):
        for r in ls[proto]:
            eq(cov.kill(proto, ("none",), r), [], f"{r['key']}: the ideal device through the wrong-chip classes")
    true(len(cov.INEXPRESSIBLE) == 12, "the classes the grammar cannot express are listed")
    # the committed table is the one the class table gives
    # (fix 2: the file goes on with a second part, pinned by t_points_md; this part is everything before it)
    md = open(os.path.join(REPO, "docs", "plans", "w11", "judge-c4", "COVERAGE.md")).read().split(PT_MARK)[0]
    eq(md, cov.render(cov.before_after(REPO), ls) + "\n", "COVERAGE.md is c4cov.py --md")


@test
def t_coverage_blind_holes():
    # the four list holes of the blind round (docs/plans/w11/blind-c4/STATUS.txt H1-H4): each wrong chip, as the
    # tester describes it, passes every r1 row (the hole) and is red on a row of fix 1
    ls = cov.lists(REPO)
    for name, proto, mut, new in (
            ("H1 0110 selects IDCODE", "jtag", ("h1",), ["J17-codes-a", "J29-codes-pe-a"]),
            ("H2 12 request checks missing", "swd", ("h2",),
             ["S17-pe-idr", "S18-pe-rcs", "S19-pe-wab", "S20-pe-wcs", "S21-pe-wse"]),
            ("H3 ABORT clears on bit 4", "swd", ("h3",), ["S27-ab1", "S29-ab0-b"][:1]),
            ("H4 a line reset clears WDATAERR", "swd", ("h4",), ["S37-lr-wderr", "S39-lr-err"])):
        by = {r["key"]: r for r in ls[proto]}
        r1 = ls[proto][:12 if proto == "jtag" else 14]
        eq(len(r1), 12 if proto == "jtag" else 14, f"{name}: r1 rows")
        eq([r["key"] for r in r1 if cov.kill(proto, mut, r)], [], f"{name}: red r1 rows")
        for k in new:
            f = cov.kill(proto, mut, by[k])
            true("bits" in f, f"{name}: {k}: {f}")
    # H2 chip: the three checks it has are the ones r1 asked for; each of the other 12 is seen on its own row
    by = {r["key"]: r for r in ls["swd"]}
    for k in ("S06-par", "S07-stop", "S08-park", "S12-fast", "S14-ab-b"):
        eq(cov.kill("swd", ("h2",), by[k]), [], f"H2 chip on {k}")



# ------------------------------------------------------------------------------------------------ shared
@test
def t_hostcal_views():
    # the peer calibration rebuilds the pad view from the reference device's drive record (PROFILE §4)
    r = js.parse_row("Jh tap rst rti:1 ir:4=F dr:8=A5")
    pw, res, plan = jsy.synth(r, {"as_refdev": True})
    eq(pw.changes("uio_oe_0"), [(0, 0)], "the stub chip drives nothing")
    pw2, res2, plan2 = jj.hostcal_view(pw, res)
    clean(flat(jj.judge(pw2, r, res2, plan2, None)[0]), "JTAG reference device")
    res["refdev"]["drive"] = res["refdev"]["drive"][:-1]
    raises(lambda: jj.hostcal_view(pw, res), ValueError, "the record and the dump disagree")
    r = ss.parse_row(S02S)
    pw, res, plan = ssy.synth(r, {"as_refdev": True})
    eq(pw.changes("uio_oe_1"), [(0, 0)], "the stub chip drives nothing")
    pw2, res2, plan2 = sj.hostcal_view(pw, res)
    clean(flat(sj.judge(pw2, r, res2, plan2, None)[0]), "SWD reference target")
    res["refdev"]["error"] = "contention"
    raises(lambda: sj.hostcal_view(pw, res), ValueError, "a reference device error")


@test
def t_lists():
    # every line of every list parses; the stub lists want bits red on every functional row; the peer calibration
    # lists hold every mandatory and optional row, with the stub plan
    stub = "docs/plans/w11/judge-c4/plans/stub-park.json"
    for proto, spec in (("jtag", js), ("swd", ss)):
        man, opt = rows(f"{proto}.txt", spec), rows(f"{proto}-opt.txt", spec)
        st, hc = rows(f"stub-{proto}.txt", spec), rows(f"hostcal-{proto}.txt", spec)
        true(len(man) >= 12 and len(opt) >= 2, f"{proto}: rows in the lists")
        for k, r in man.items():
            s_ = st["st-" + k]
            eq(s_["steps"], r["steps"], f"stub row of {k}: the same steps")
            eq(s_.get("tck_ns", s_.get("swclk_ns")), r.get("tck_ns", r.get("swclk_ns")), f"stub row of {k}: period")
            eq((s_["plan"], s_["want"]), (stub, "pass" if k == "S14-ab-b" else "red:bits"), f"stub row of {k}")
        for k, r in dict(man, **opt).items():
            h = hc["hc-" + k]
            eq((h["steps"], h["plan"], h["want"]), (r["steps"], stub, "pass"), f"peer calibration row of {k}")
        eq(len(hc), len(man) + len(opt), f"{proto}: peer calibration rows")
        extra = sorted(set(st) - {"st-" + k for k in man})
        eq(extra, ["st2-J01-id"] if proto == "jtag" else [], f"{proto}: other stub rows")
        # the optional rows are functional rows too: each one with the stub plan, bits red
        so = rows(f"stub-{proto}-opt.txt", spec)
        eq(sorted(so), sorted("st-" + k for k in opt), f"{proto}: stub rows of the optional list")
        for k, r in opt.items():
            s_ = so["st-" + k]
            eq((s_["steps"], s_.get("tck_ns", s_.get("swclk_ns")), s_["plan"], s_["want"]),
               (r["steps"], r.get("tck_ns", r.get("swclk_ns")), stub, "red:bits"), f"stub row of {k}")
    # the runner's self-test list of step opt: one stub row and one row whose plan file does not exist
    sf = rows("selftest-swd.txt", ss)
    eq(sorted(sf), ["st-S15-opt-2m5", "xx-noplan"], "self-test rows")
    eq((sf["st-S15-opt-2m5"]["plan"], sf["st-S15-opt-2m5"]["want"]), (stub, "red:bits"), "self-test stub row")
    true(not os.path.exists(os.path.join(LISTS, "..", "..", "..", "..", "..", sf["xx-noplan"]["plan"])),
         "the self-test's missing plan is missing")
    eq(rows("stub-jtag.txt", js)["st2-J01-id"]["plan"], "docs/plans/w11/judge-c4/plans/stub-park-2core.json",
       "the two-core stub row")
    # the two-core stub plan leaves end_after out (the bench's default, PROFILE §1.1); the one-core plan gives it
    eq(["end_after" in json.load(open(os.path.join(LISTS, "..", "plans", n))) for n in
        ("stub-park.json", "stub-park-2core.json")], [True, False], "end_after in the stub plans")
    for name in ("stub-park.json", "stub-park-2core.json"):
        p = json.load(open(os.path.join(LISTS, "..", "plans", name)))
        eq(p["words"], [0x6500], f"{name}: one PARK word")
        eq((p["actions"], p["cfg_bursts"], p["chip_cfg"], p["clk"]), ([], [], [], 25), f"{name}: no configuration")
        true(jj.rx_decode([], p["rx_format"]) == ([], []) and sj.rx_decode([], p["rx_format"]) == ([], []),
             f"{name}: rx_format usable by both judges")
    eq(json.load(open(os.path.join(LISTS, "..", "plans", "stub-park-2core.json")))["cores"],
       [{"core": 1, "words": [0x6500, 0x6500], "cfg_bursts": [], "regs": []}], "the second core")


@test
def t_verdict_and_main():
    eq(cu.verdict({"rc": ("PASS", []), "bits": ("FAIL", ["x"])}, "red:bits"), ("FAIL", True, ["bits"]), "red:bits")
    eq(cu.verdict({"rc": ("FAIL", ["x"]), "bits": ("FAIL", ["x"])}, "red:bits")[1], False, "rc must be green")
    eq(cu.verdict({"rc": ("PASS", [])}, "pass"), ("PASS", True, []), "pass")
    raises(lambda: cu.verdict({"rc": ("PASS", [])}, "maybe"), ValueError, "want")
    eq(cu.last_le([10, 20, 30], 20), 20, "last_le")
    eq(cu.first_gt([10, 20, 30], 20), 30, "first_gt")
    eq((cu.last_le([10], 5), cu.first_gt([10], 10)), (None, None), "none")
    with tempfile.TemporaryDirectory() as d:
        for mod, line, proto in ((jj, J03, "jtag"), (sj, S01, "swd")):
            # no dump in the directory: rc FAIL, never a pass
            json.dump({"complete": True}, open(os.path.join(d, "result.json"), "w"))
            json.dump({"plan": "x"}, open(os.path.join(d, "plan.json"), "w"))
            rc = mod.main(["--dir", d, "--row", line, "--no-sigrok"])
            v = json.load(open(os.path.join(d, "verdict.json")))
            eq((rc, v["verdict"], v["as_wanted"], v["fails"], v["proto"]), (1, "FAIL", False, ["rc"], proto),
               f"{proto} main without a dump")
            os.remove(os.path.join(d, "result.json"))
            rc = mod.main(["--dir", d, "--row", line, "--no-sigrok"])
            eq((rc, json.load(open(os.path.join(d, "verdict.json")))["fails"]), (1, ["rc"]), f"{proto} no result.json")


# ------------------------------------------------------------------------------------------------------- fix 2
# The points of the specification models and the generated wrong chips (c4pts.py), the rows of fix 2, the random
# held-out rows (randrows.py), the judge-only tool (rejudge.py).
PT_MARK = "\n## Fix 2: the points of the specification models and the generated wrong chips\n"
FIX1_SHA = {"jtag.txt": (25, "81c5d9918de2051e63c75ee3831778414a626c122c9b3560da5892c8f5f5776e"),
            "swd.txt": (45, "db674e0d1c7eb7092340f8bfeb5104665d863ab025fd2cba088b753a10191dbf")}
FIX2_KEYS = {"jtag.txt": [f"J{31 + 2 * i + j}-walk{i + 1}{'-fast' * j}" for i in range(12) for j in (0, 1)],
             "swd.txt": [f"S{48 + 2 * i + j}-pts{i + 1}{'-fast' * j}" for i in range(10) for j in (0, 1)]}
# per protocol: points, generated chips, red at both rates, red at one rate only, position (SWD: idle count) not
# established, equivalent, limit. Repair 3 (2026-12-23): the SWD chip lrmin[err, idle] moved from red (341) to
# 'idle count not established' (1), the third blind round's L3 (c4pts.MEASURED); nothing else moved.
PT_PIN = {"jtag": (1436, 9285, 7510, 86, 333, 1251, 105), "swd": (364, 487, 340, 114, 1, 0, 32)}
_PT = {}


def pt_run():
    if "res" not in _PT:
        ls = cov.lists(REPO)
        _PT["ls"], _PT["res"], _PT["tst"] = ls, pt.run(REPO, ls), pt.testers(REPO, ls)
    return _PT["ls"], _PT["res"], _PT["tst"]


@test
def t_points_models():
    # the models the wrong chips are generated from are the specification models: without a fault they give the
    # same drive after every clock rise and the same records, on every row of the four lists
    n = 0
    for name, spec, proto in (("jtag.txt", js, "jtag"), ("jtag-opt.txt", js, "jtag"), ("swd.txt", ss, "swd"),
                              ("swd-opt.txt", ss, "swd")):
        for k, r in rows(name, spec).items():
            drv, rec = pt.feed(proto, r)
            if proto == "jtag":
                tap, d0, r0 = js.Tap(), [], []
                for c in r["cyc"]:
                    r0.append(tap.rise(c["tms"], c["tdi"])["update_ir"])
                    d0.append(tap.drive())
            else:
                dp, d0, prev = ss.DpWire(), [], None
                for c in ss.expect(r)["cyc"]:
                    prev = dp.rise(c["host"] if c["host"] is not None else (prev if prev is not None else ss.PULL))
                    d0.append(prev)
                r0 = list(dp.writes)
            true(len(d0) > 0, k)
            eq((list(drv), list(rec)), (d0, r0), f"{k}: the point model without a fault")
            eq(pt.kill(proto, ("none",), r), [], f"{k}: the point model without a fault through the judge")
            n += 1
    true(n >= 77, "rows of the four lists")
    eq([x for x in pt.feed("jtag", js.parse_row(J03))[1] if x is not None], [0xF, 0xE], "J03: the IR records")


@test
def t_points_space():
    # the enumeration against what PROFILE §2.2-§2.4 gives by hand
    pts, aft = pt.jtag_space()
    eq(len({(p[1], p[2], p[3]) for p, _ in pts}), 64, "every state with each TMS and each TDI is a point")
    eq(sorted((p[1], p[2], p[3]) for p, _ in pts if p[0] == pt.PWR),
       [(js.TLR, t, d) for t in (0, 1) for d in (0, 1)], "power-up: Test-Logic-Reset with each TMS and TDI")
    eq(sorted({c for p, c in pts if p[1] == "SHIFT-IR"}), [0, 1, 2, 3], "instruction scans of exactly 4 bits")
    eq({c for p, c in pts if p[1] in ("EXIT1-IR", "EXIT2-IR") and p[2] == 1}, {4}, "Update-IR only after 4 bits")
    eq(sorted({c for p, c in pts if p[1] == "SHIFT-DR" and p[4] == "I"}), list(range(32)), "IDCODE: 32 positions")
    eq({p[2] for p, c in pts if p[1] == "SHIFT-DR" and p[4] == "I" and c == 31}, {1}, "the 32nd bit ends the scan")
    eq(sorted({c for p, c in pts if p[1] == "SHIFT-DR" and p[4] == "B"}), ["b0", "b1"], "bypass: its one bit")
    eq(({p[4] for p, _ in pts if p[1] == js.TLR}, {p[4] for p, _ in pts if p[1] == "CAPTURE-DR"}),
       ({"I"}, {"I", "B"}), "IDCODE is current in Test-Logic-Reset; both classes reach Capture-DR")
    man, opt = rows("jtag.txt", js), rows("jtag-opt.txt", js)
    keys = {pt.key_of("jtag", m) for m in pt.chips("jtag")}
    for k, r in man.items():
        bad, recs = pt.in_scope(r)
        eq((bad, recs <= 8), ([], True), f"{k}: inside the mandatory scope")
        log = []
        pt.feed("jtag", r, None, log)
        true(log and all(x in keys for x in log if x[0] in ("P", "Pc")), f"{k}: every point walked is enumerated")
    for k in ("J13-opt-thru", "J14-opt-irrst", "J28-opt-rstcap"):
        true(pt.in_scope(opt[k])[0], f"{k}: outside the mandatory scope")
    ch = pt.chips("swd")
    eq((sum(1 for m in ch if m[0] == "lrmin"), sum(1 for m in ch if m[0] == "silent")), (25, 25),
       "13 origins x 2 gaps without (power-up, idle); 5 request kinds x 5 classes of origin")
    # the reduction of origins to classes for the request kinds: at a Start bit the wire model holds nothing of
    # what came before (the same state at every Start bit of every mandatory row; the stored bits are in Dp)
    at_start = set()
    for k, r in rows("swd.txt", ss).items():
        dp, prev = ss.DpWire(), None
        for c in ss.expect(r)["cyc"]:
            lvl = c["host"] if c["host"] is not None else (prev if prev is not None else ss.PULL)
            if c["what"].startswith("Start") or (lvl and dp.state == "idle" and not dp.err and c["host"] == 1
                                                 and "reset" not in c["what"]):
                at_start.add((dp.state, dp.err, tuple(dp.req), tuple(dp.out)))
            prev = dp.rise(lvl)
    eq(at_start, {("idle", False, (), ())}, "the wire model at every Start bit")
    true(("cs_ign", 0) in ch and ("cs_val", 0x50000000, 0) in ch, "a CTRL/STAT write of 0 ignored (N1) is generated")
    eq((pt.n_points("jtag"), len(pt.chips("jtag")), pt.n_points("swd"), len(ch)),
       PT_PIN["jtag"][:2] + PT_PIN["swd"][:2], "points and generated chips")
    eq(len(set(pt.chips("jtag"))) + len(set(ch)), PT_PIN["jtag"][1] + PT_PIN["swd"][1], "no chip twice")


@test
def t_points_equiv():
    # 'equivalent' is a search result; the cases below are known by hand from the state diagram
    u, rti = "UPDATE-DR", pt.RTI
    for prev in ("EXIT1-DR", "EXIT2-DR"):
        for d in (0, 1):
            for c in "IB":
                true(pt.prove_equiv(("next", (prev, u, 0, d, c), None, u)) > 0,
                     "staying in Update-DR on TMS = 0 is Run-Test/Idle by another name (the tester's withdrawn chip)")
    eq(pt.prove_equiv(("next", (js.TLR, rti, 1, 0, "I"), None, rti)), 0, "staying in Run-Test/Idle on TMS = 1")
    true(pt.prove_equiv(("reg", (pt.PWR, js.TLR, 1, 0, "I"), None, "shift")) > 0, "a shift in Test-Logic-Reset")
    eq(pt.prove_equiv(("reg", ("SELECT-DR-SCAN", "CAPTURE-DR", 0, 0, "I"), None, "hold")), 0, "no capture")
    true(pt.prove_equiv(("ins", ("SELECT-IR-SCAN", "CAPTURE-IR", 0, 0, "I"), None, "flip")) > 0,
         "the instruction flipped inside an instruction scan: Update-IR writes it again")
    eq(pt.prove_equiv(("ins", (rti, "SELECT-DR-SCAN", 0, 0, "I"), None, "flip")), 0, "flipped before Capture-DR")
    cap = ("SELECT-DR-SCAN", "CAPTURE-DR", 0, 0, "B")
    true(pt.same_result(("reg", cap, None, "capshift")) and pt.same_result(("reg", cap, None, "zero")),
         "bypass captures 0: capture and shift of TDI = 0, or all zeros, is the same")
    eq((pt.same_result(("reg", cap[:3] + (1, "B"), None, "capshift")), pt.same_result(("reg", cap, None, "ones")),
        pt.same_result(("reg", cap, None, "hold"))), (None, None, None), "TDI = 1, all ones, no capture: not the same")
    sh = ("CAPTURE-IR", "SHIFT-IR", 0, 0, "I")
    true(pt.same_result(("reg", sh, 0, "zero")), "0001 shifted once with TDI = 0 is 0000")
    eq((pt.same_result(("reg", sh[:3] + (1, "I"), 0, "zero")),
        pt.same_result(("reg", ("SHIFT-IR", "SHIFT-IR", 0, 0, "I"), 1, "zero"))), (None, None),
       "TDI = 1, or an earlier TDI bit that may be 1")
    true(pt.jtag_limit(("reg", ("SHIFT-DR", "SHIFT-DR", 1, 0, "I"), 31, "hold")), "after the 32nd bit")
    eq(pt.jtag_limit(("reg", ("SHIFT-DR", "SHIFT-DR", 0, 0, "I"), 5, "hold")), None, "the 6th bit")
    true(pt.jtag_limit(("tlr", "CAPTURE-IR")), "a reset out of Capture-IR is a 0-bit instruction scan (J28, optional)")
    eq([pt.jtag_limit(("tlr", s_)) for s_ in (rti, "SHIFT-IR", "PAUSE-IR")], [None] * 3,
       "a reset from Run-Test/Idle, and from the instruction column after the 4 bits (J21-rst-ir)")
    true(pt.swd_limit(("lr49", "rd0", "idle")) and pt.swd_limit(("silent", 1, 1, "lr")) and
         pt.swd_limit(("recbit", 0, 1)), "49 cycles; no DPIDR read after a line reset; bit 0 written as 1")
    eq((pt.swd_limit(("silent", 1, 0, "lr")), pt.swd_limit(("lrmin", "rd0", "min")), pt.swd_limit(("recbit", 2, 1))),
       (None, None, None), "not limits")
    # the search against trials: a chip shown equivalent gives the right chip's pins and records on random walks
    seed, n = 12345, 0
    for i, m in enumerate(pt.chips("jtag")):
        if i % 5 or m[0] not in ("next", "reg", "ins") or not (pt.same_result(m) or pt.prove_equiv(m)):
            continue
        n += 1
        for _ in range(3):
            a, b = pt.PTap({}), pt.PTap({"mut": m})
            for _ in range(150):
                seed = (seed * 1103515245 + 12345) & 0x7FFFFFFF
                t, d = (seed >> 16) & 1, (seed >> 17) & 1
                ea, eb = a.rise(t, d), b.rise(t, d)
                eq((eb["update_ir"], b.drive()), (ea["update_ir"], a.drive()), f"{m} on a random walk")
    true(n > 100, f"equivalent chips tried: {n}")
    # the search inside the mandatory scope: from Capture-IR, or from the first Shift-IR rise, with TMS = 1 to
    # Pause-IR and not to Exit1-IR differs only when Update-IR follows at once (a scan of 0 bits or of 1 bit)
    for P in (("SELECT-IR-SCAN", "CAPTURE-IR", 1, 0, "I"), ("CAPTURE-IR", "SHIFT-IR", 1, 1, "B")):
        m = ("next", P, None, "PAUSE-IR")
        true(pt.prove_equiv(m) == 0 and pt.prove_equiv(m, True) > 0, f"{m}: equal inside the scope only")
    eq(pt.prove_equiv(("next", ("CAPTURE-IR", "SHIFT-IR", 1, 1, "B"), None, "EXIT2-IR"), True), 0, "to Exit2-IR")
    eq(pt.prove_equiv(("reg", ("PAUSE-IR", "PAUSE-IR", 0, 0, "I"), 0, "shift"), True), 0, "a shift in Pause-IR")
    n = 0
    for m in pt.chips("jtag"):
        if m[0] not in ("next", "reg", "ins"):
            continue
        a, b = pt.prove_equiv(m), pt.prove_equiv(m, True)
        true(b or not a, f"{m}: equal for every input, so inside the scope too")
        if a or not b:
            continue
        n += 1
        for _ in range(40):
            x, y = pt.PTap({}), pt.PTap({"mut": m})
            for _ in range(150):
                seed = (seed * 1103515245 + 12345) & 0x7FFFFFFF
                t, d = (seed >> 16) & 1, (seed >> 17) & 1
                if not pt.tap_allowed(x, t):
                    t = 1 - t
                true(pt.tap_allowed(x, t), "a rise inside the scope from every state")
                ea, eb = x.rise(t, d), y.rise(t, d)
                eq((eb["update_ir"], y.drive()), (ea["update_ir"], x.drive()), f"{m} on a walk inside the scope")
    eq(n, 8, "chips equal to the right chip inside the mandatory scope only")


@test
def t_points_chips():
    # every generated chip is red on a mandatory row, shown equivalent, or a stated limit; none is left over
    ls, res, tst = pt_run()
    unc = [pt.text(x[1]) for x in res if x[2] == "UNCOVERED"]
    eq((len(unc), unc[:3]), (0, []), "generated chips that no mandatory row shows")
    for proto in ("jtag", "swd"):
        r = [x for x in res if x[0] == proto]
        eq((pt.n_points(proto), len(r)) + tuple(sum(1 for x in r if x[2] == s) for s in
                                                ("red", "rate", "position", "equivalent", "limit")),
           PT_PIN[proto], f"{proto}: points, chips, red at both rates, at one rate only, position, equivalent, limit")
    for x in res:
        for rate, (rk, cols) in x[3].items():
            true(cols and set(cols.split(",")) <= {"bits", "drv", "tim", "rx"}, f"{pt.text(x[1])} on {rk}: {cols}")
        true(len(x[3]) == 2 if x[2] == "red" else bool(x[4]), f"{pt.text(x[1])}: a row at both rates or a reason")
    # 'position not established' is only for a chip wrong at one count of bits shifted on an edge off the straight
    # scan (Exit1, Pause, Exit2, the way back from Exit2 into Shift), and only when the same wrong behaviour at the
    # same edge is red at both rates with another count; on the straight scan every position must be red
    red = {(x[1][0], x[1][1], x[1][3]) for x in res if x[0] == "jtag" and x[2] == "red" and pt.off_scan(x[1])}
    # (repair 3) SWD: only the chips of c4pts.MEASURED, each red on the rows at both rates (the label says that
    # the third round's real chips at that point pass, not that the generated chip does)
    eq(sorted((x[0], x[1]) for x in res if x[2] == "position" and x[0] != "jtag"), sorted(pt.MEASURED),
       "position / idle count not established outside JTAG: the measured labels, each once")
    eq(sorted(pt.MEASURED), [("swd", ("lrmin", "err", "idle"))], "the measured labels: L3")
    for x in res:
        if x[2] == "position" and x[0] != "jtag":
            eq((len(x[3]), x[4]), (2, pt.MEASURED[(x[0], x[1])]), f"{pt.text(x[1])}: red at both rates, the reason")
        elif x[2] == "position":
            m = x[1]
            true(x[0] == "jtag" and m[0] in ("reg", "next") and isinstance(m[2], int) and
                 (m[1][1].split("-")[0] in ("EXIT1", "PAUSE", "EXIT2") or m[1][0].startswith("EXIT2")),
                 f"{pt.text(m)}: not a position off the straight scan")
            true((m[0], m[1], m[3]) in red, f"{pt.text(m)}: the edge is not shown at any position")
    eq((pt.off_scan(("reg", ("SHIFT-DR", "SHIFT-DR", 0, 0, "I"), 7, "hold")),
        pt.off_scan(("reg", ("CAPTURE-IR", "SHIFT-IR", 0, 0, "I"), 0, "hold")),
        pt.off_scan(("reg", ("EXIT1-DR", "PAUSE-DR", 0, 0, "I"), None, "shift")),
        pt.off_scan(("reg", ("EXIT1-DR", "PAUSE-DR", 0, 0, "B"), "b1", "shift")),
        pt.off_scan(("reg", ("EXIT2-DR", "SHIFT-DR", 0, 0, "I"), 7, "hold")),
        pt.off_scan(("next", ("SHIFT-DR", "EXIT1-DR", 0, 0, "I"), 7, "PAUSE-DR"))),
       (False, False, False, False, True, True), "the straight scan, a chip without a position, off the scan")
    # the judge on the wrong chip itself (not on its recorded pins), and the rate: every 41st red chip
    by = {p: {r["key"]: r for r in ls[p]} for p in ls}
    n = 0
    for i, x in enumerate(res):
        if i % 41 or x[2] != "red":
            continue
        for rate, (rk, cols) in x[3].items():
            other = "fast" if rate == "slow" else "slow"
            eq(",".join(pt.kill(x[0], (rate, x[1]), by[x[0]][rk])), cols, f"{pt.text(x[1])} on {rk}")
            eq(pt.kill(x[0], (other, x[1]), by[x[0]][rk]), [], f"{pt.text(x[1])} wrong only at the other rate, {rk}")
            n += 1
    true(n > 100, f"red chips judged directly: {n}")
    # no row of fix 2 is idle: each is the first red row of some generated chip at its rate
    for proto, n_old in (("jtag", pt.OLD_J), ("swd", pt.OLD_S)):
        true(len(ls[proto]) > n_old, f"{proto}: rows of fix 2")
        for r in ls[proto][n_old:]:
            rate = "fast" if pt.is_fast(proto, r) else "slow"
            true(any(x[0] == proto and x[3].get(rate, ("",))[0] == r["key"] for x in res),
                 f"{r['key']}: no generated chip is first red on it")
    # the second blind round's own chips: each passes every row of fix 1 and is red on a row of fix 2 at both rates
    eq([t[0] for t in tst], [t[0] for t in pt.T_CHIPS], "the tester's chips")
    eq(len(tst), 17, "17 of them")
    for name, find, proto, old, rr in tst:
        true(old, f"{name}: passes every row of fix 1 (as the tester found)")
        true(len(rr) == 2, f"{name}: red on a row of fix 2 at both rates: {rr}")


@test
def t_points_md():
    ls, res, tst = pt_run()
    md = open(os.path.join(REPO, "docs", "plans", "w11", "judge-c4", "COVERAGE.md")).read()
    true(PT_MARK in md and pt.FAULT_MODEL in md and all(x in md for x in pt.REDUCTIONS), "fault model, reductions")
    eq(md, cov.render(cov.before_after(REPO), ls) + "\n" + pt.render(res, tst, ls) + "\n",
       "COVERAGE.md is c4cov.py --md, then c4pts.py --md")
    prof = open(os.path.join(REPO, "docs", "plans", "w11", "judge-c4", "PROFILE.md")).read()
    true(" ".join(pt.FAULT_MODEL.split()) in " ".join(prof.split()), "PROFILE §5 states the fault model")


@test
def t_points_rows():
    # the rows of fix 1 are the first rows of the lists, word for word; the rows of fix 2 follow, each at both rates
    import hashlib
    for name, spec, proto in (("jtag.txt", js, "jtag"), ("swd.txt", ss, "swd")):
        n_old, sha = FIX1_SHA[name]
        lines = [x.split("#", 1)[0].strip() for x in open(os.path.join(LISTS, name))]
        lines = [" ".join(x.split()) for x in lines if x]
        eq(hashlib.sha256("\n".join(lines[:n_old]).encode()).hexdigest(), sha, f"{name}: the rows of fix 1")
        eq([x.split()[0] for x in lines[n_old:]], FIX2_KEYS[name], f"{name}: the rows of fix 2")
        true(len(lines) > n_old, f"{name}: rows of fix 2")
        shapes = {}
        for r in list(rows(name, spec).values())[n_old:]:
            shapes.setdefault(pt.shape(r), set()).add(r.get("tck_ns", r.get("swclk_ns")))
            eq(r["plan"], "tap" if proto == "jtag" else "dp", f"{r['key']}: the one plan")
        eq(len(shapes), len(FIX2_KEYS[name]) // 2, f"{name}: the rows of fix 2 are pairs, no two pairs the same")
        for s_, v in shapes.items():
            eq(v, {1000, 500}, f"a row of fix 2 at 1 MHz and at 2 MHz: {s_[:60]}")


@test
def t_randrows():
    # random held-out rows: the same seed gives the same bytes, another seed other rows; every row is legal (the
    # list parser takes it, the mandatory scope holds, the right chip is clean, the silent stub is red)
    for proto in ("jtag", "swd"):
        a = rr.text(proto, "C0FFEE", 5)
        eq(rr.text(proto, "c0ffee", 5), a, f"{proto}: the same seed, the same bytes")
        true(a.count("\n") == 12 and a != rr.text(proto, "c0ffef", 5), f"{proto}: another seed, other rows")
        eq(rr.rows(proto, "abc", 3), rr.rows(proto, "abc", 5)[:3], f"{proto}: the first rows do not depend on N")
        eq(len(set(rr.rows(proto, "abc", 5))), 5, f"{proto}: five different rows")
        st = [x for x in rr.text(proto, "abc", 3, None, "some/stub.json").split("\n") if x and x[0] != "#"]
        true(len(st) == 3 and all(x.startswith("st-Rabc-") and x.split()[1] == "some/stub.json" and
                                  x.endswith(" --want red:bits") for x in st), f"{proto}: the stub rows")
    raises(lambda: rr.rows("jtag", "xyz", 1), ValueError, "a seed that is not hex")
    raises(lambda: rr.rows("i2c", "1", 1), ValueError, "a protocol that is not here")
    raises(lambda: rr.rows("swd", "1", 1, 100), ValueError, "too few cycles")
    states, rates = set(), set()
    for seed in ("1", "beef"):
        for line in rr.rows("jtag", seed, 14):
            r = js.parse_row(line)
            bad, recs = pt.in_scope(r)
            eq((bad, recs <= 8, len(r["cyc"]) <= 300), ([], True, True), f"{line[:50]}: scope, records, cycles")
            cols, _ = jcols(r)
            clean(cols, f"{r['key']} ideal TAP")
            c, _ = jcols(r, {"silent": True})
            true(c["bits"] and not c["rc"], f"{r['key']} with a silent TAP")
            tap = js.Tap()
            for cy in r["cyc"]:
                tap.rise(cy["tms"], cy["tdi"])
                states.add(tap.state)
            rates.add(r["tck_ns"])
    eq((len(states), rates), (16, {1000, 500}), "JTAG: every state is reached, both rates are drawn")
    kinds, rates = set(), set()
    for seed in ("1", "beef"):
        for line in rr.rows("swd", seed, 14):
            r = ss.parse_row(line)
            e = ss.expect(r)
            true(len(e["cyc"]) <= 700 and 3 * len(e["rx"]) <= 8, f"{r['key']}: cycles, RX words")
            st = r["steps"]
            eq((st[0]["k"], st[1]["k"]), ("lr", "rd"), f"{r['key']}: a line reset, then a read")
            for i, s_ in enumerate(st):
                if s_["k"] == "lr":
                    kinds.add("lr")
                    continue
                true(s_["k"] in ("rd", "wr") and i > 0, f"{r['key']}: step {s_['tok']}")
                bad = [f for f in ("par", "stop", "park") if s_[f]]
                p = st[i - 1]
                if p["k"] == "lr":
                    eq((s_["k"], s_["reg"], bad), ("rd", "DPIDR", []), f"{r['key']}: after a line reset a DPIDR read")
                else:
                    true(not (p["par"] or p["stop"] or p["park"]), f"{r['key']}: {s_['tok']} after no answer")
                if s_["k"] == "wr":
                    true(not s_["data"] & ~{"ABORT": 0x1C, "CTRLSTAT": 0x50000000, "SELECT": 0xFFFFFFF0}[s_["reg"]],
                         f"{r['key']}: {s_['tok']} writes other bits")
                    kinds.update(["dpar"] if s_["dpar"] else [])
                kinds.update([(s_["k"], s_["reg"])] + bad)
            kinds.update("FAULT" for a_ in e["answers"] if a_ and a_[0] == "FAULT")
            cols, _ = scols(r)
            clean(cols, f"{r['key']} ideal target")
            c, _ = scols(r, {"silent": True})
            true(c["bits"] and not c["rc"], f"{r['key']} with a silent target")
            rates.add(r["swclk_ns"])
    eq(sorted(map(str, kinds)), sorted(map(str, [
        "lr", ("rd", "DPIDR"), ("rd", "CTRLSTAT"), ("wr", "ABORT"), ("wr", "CTRLSTAT"), ("wr", "SELECT"), "par",
        "stop", "park", "dpar", "FAULT"])), "SWD: every request kind, fault kind and answer is drawn")
    eq(rates, {1000, 500}, "SWD: both rates are drawn")


@test
def t_rejudge():
    # the judge-only tool on run directories the bench kept (job r3): the same verdicts again; a kept verdict that
    # says otherwise is reported; a directory without a dump is not judged
    base = os.path.join(REPO, "docs", "plans", "w11", "judge-c4", "raw", "bm", "r3-9665d42be", "out", "c4")
    with tempfile.TemporaryDirectory() as w:
        work = os.path.join(w, "work")
        os.makedirs(work)
        for sub in (("runs", "st-J03-ir"), ("runs", "st-S02-ctrl"), ("hostcal", "hc-J24-stops"),
                    ("hostcal", "hc-S38-lr-len")):
            eq(rj.rejudge(os.path.join(base, *sub), work, True)[0], "same", "/".join(sub))
        eq(os.listdir(work), [], "the work directory is left empty")
        d = os.path.join(w, "kept", "st-J03-ir")
        shutil.copytree(os.path.join(base, "runs", "st-J03-ir"), d)
        v = json.load(open(os.path.join(d, "verdict.json")))
        true("bits" in v["fails"], "the kept stub row is red in bits")
        v["fails"] = []
        json.dump(v, open(os.path.join(d, "verdict.json"), "w"))
        eq(rj.rejudge(d, work, True)[0], "changed", "a kept verdict that is not the judge's")
        eq(rj.run_dirs(os.path.join(w, "kept")), [d], "run directories found")
        os.remove(os.path.join(d, "pins.vcd.gz"))
        eq(rj.rejudge(d, work, True)[0], "unusable", "no dump")
    true(len(rj.run_dirs(base)) > 100, "the kept directories of job r3")


# ------------------------------------------------------------------------------------------------------- repair 3
# 2026-12-23, after the third blind round (docs/plans/w11/blind-c4r3/STATUS.txt): K3 (column sig of the SWD judge:
# the expectation is the decoder on the correct wire of the row, not a prediction of the decoder), K1 (the row
# parser's refusal names the rule it enforces), G1 (the generator's draw is total; --ext), the labels and the
# testers' rows. The decoder here is the kept source of libsigrokdecode 0.5.3 run by tests/srd_local.py.
TESTERS = os.path.join(REPO, "docs", "plans", "w11", "judge-c4", "testers")
K3_RED = ["D-R1-s012", "D-v-i8", "D-v-i10", "D-v-i0", "D-v-more", "D-v-fast", "D-R2a-s011", "D-R99-s020",
          "D-Rbeef-s004"]                             # raw/d-console.txt of the round: fails=sig on the right chip
LIST_SHA = {"jtag.txt": "392ae30e43983dec3b20dd5fa329ef7a014cb2399cc64a03a5852a4746c283b8",
            "swd.txt": "ab78cc61a35cbad75b6ae2264141467f3f3e81eb4e63ed66e8834778203d46c3"}
# randrows.text(proto, seed, 20) of the generator of fix 2 (248e4d236), sha256: the third round's files
# docs/plans/w11/blind-c4r3/raw/randrows/PROTO-SEED.txt (jtag 2a: the 19 rows it gave with --n 19)
RR_PIN = {
    "jtag": {"1": "cfa5ce5842cf7cfeea861eeeb8dab683efda4160ca7de99b388304906584968a",
             "1234": "f9df677da2f4ffb4e1f90adba793a42613d91ff186655bbaeb628e927886f421",
             "3c4": "2ee2581fb1bea9e519ba4535f80999359bfe9ca23bc5bbb1bb03611089759e9e",
             "5eed": "e53f26cd7c2e9f6c470cb2d6b9f45f60fb60dee128f23d19a34ef5316b1a6723",
             "7": "ec51b91430a87b98f78c947f87429f29b230edbfff33ecc490215af3422eeaec",
             "99": "275a79b588972d34f12d6985f5e050326e424fd7b965b64f15fbf4b620890e0b",
             "abcdef": "aff2597c5d21406d361ea27d71abb3612c003a43442b59a3600323043b13ce36",
             "beef": "b0f738d1e07c9ede8955dff3883715cf56a09938c425e3ca57b5ca34700f06a8",
             "c0de": "4680e14859fdac2c7d5b01f88f0b71870daa9600f58edab0b8e44c730d5f566c"},
    "swd": {"1": "1d07fd9cedd971ce6f843e8a710605062eb2a1c015d739652305295c738f97fa",
            "1234": "2826ab4acd39be17f5753ffeae30c8a96d4b705a8e5acbaccc74d8569874cf18",
            "2a": "ac4a071a36563c0ce7fcb9acb2930aa49b9abd8fa2b8276382f19972c8d19573",
            "3c4": "ddf59a13cf4244c37ca78f43335fc02290c41f3e176eed8c5f9fb1329ed28bf8",
            "5eed": "89ff71f4c7a4e7634e1a07404f4021ff74216733320f9399b23abb6fa533e161",
            "7": "fba754b70efb91d993657d221537e9e5a09ea164de533403f9f2e5c1d7804a9d",
            "99": "a269877242ec293139feebef7a09cb8f7b1a4313a81da792a5a61a47289291c4",
            "abcdef": "8f9cc4e8dcf02fdc449dcd57223b3e52b0f18fa8550d24a68aa198b5aefe6cd1",
            "beef": "345c2b5eab8bfdaa8bd80fa58a9205f8fe0be9480001c7733af53659d72f88fe",
            "c0de": "7b7db893be4ce00a557c78b632b73606fc85349e4a1ca131df669585f0227010"}}
RR_2A_19 = "030ac02d853e5da1864ffc0a09681d1b924d87096bf6f5c37afcd99f1312d64d"


def trows(name, spec):
    out = {}
    for line in open(os.path.join(TESTERS, name)):
        t = line.split("#", 1)[0].strip()
        if t:
            r = spec.parse_row(t)
            out[r["key"]] = r
    return out


def edge_samples(clk, line):
    """what a decoder that waits for clock edges sees: (the clock after the edge, the line at the edge's time)"""
    return [(v, cu.at(line, t)) for t, v in clk[1:]]


def sdecode(row, fault=None):
    """a synthetic run of the row -> (pw, res, plan, the decoder's texts of its wire)"""
    pw, res, plan = ssy.synth(row, fault)
    bw = sb.view(pw)
    return pw, res, plan, srd.swd_texts(bw.changes("swclk"), bw.changes("swdio"))


def sref(row):
    ch, end = sj.ref_wire(row)
    true(end > ch["swclk"][-1][0], f"{row['key']}: the reference wire ends after its last clock edge")
    return srd.swd_texts(ch["swclk"], ch["swdio"])


@test
def t_sig_decoder_source():
    # the test tool runs the kept decoder source: what it prints is written here by hand from that source
    # (swd L051: a request is the last 8 bits 1 a r A A p 0 1; L256-L283 the ACK texts; L297 the data; L303 the
    # parity text; L159 the line reset; jtag L207-L220 the bit strings)
    r = ss.parse_row(S01)
    _, _, _, tx = sdecode(r)
    eq(tx, ["LINERESET", "IDCODE", "OK", "0x5a311001"], "S01 on the ideal wire")
    _, _, _, tx = sdecode(r, {"silent": "all"})
    eq(tx, ["LINERESET", "IDCODE", "NOREPLY"], "S01 with a target that never drives")
    _, _, _, tx = sdecode(ss.parse_row("S dp lr rd:DPIDR wr:CTRLSTAT=50000000:dpar rd:CTRLSTAT wr:SELECT=00000000"))
    eq(tx, ["LINERESET", "IDCODE", "OK", "0x5a311001", "W CTRL/STAT", "OK", "0x50000000", "01", "R CTRL/STAT", "OK",
            "0x00000080", "W SELECT", "FAULT"], "a discarded write, the flag, FAULT")
    rj_ = js.parse_row(J03)
    pw, _, _ = jsy.synth(rj_)
    bw = jb.view(pw)
    sig = jj.sig_parse([f"0-1 jtag-1: {t}" for t in srd.jtag_lines(*(bw.changes(n) for n in ("tdi", "tdo", "tck",
                                                                                           "tms")))])
    eq(sig["tdo"], ["IR TDO: 0001 (0x1), 4 bits", "DR TDO: 01001010 (0x4a), 8 bits", "IR TDO: 0001 (0x1), 4 bits",
                    f"DR TDO: {IDC} (0xa5c39001), 32 bits"], "J03 on the ideal wire")
    eq(sig["tdi"][:2], ["IR TDI: 1111 (0xf), 4 bits", "DR TDI: 10100101 (0xa5), 8 bits"], "J03 TDI")
    # K3, from the decoder's rule: after a read the decoder skips one rise and takes the next (the released
    # line, 1) as a bit; with no idle cycle the request follows at once, and when its parity bit is 0 and its
    # Stop bit is 1 the eight bits 1 1 0 r A p=0 s=1 end in 0 1: a request one bit early, APnDP = 1, RnW = 0,
    # A = (r, A2). rd:CTRLSTAT:stop -> 'W APc', then the Park bit and two released cycles as the ACK: NOREPLY.
    d = trows("k3-swd.txt", ss)
    _, _, _, tx = sdecode(d["D-R1-s012"])
    eq(tx[-5:], ["R CTRL/STAT", "OK", "0x00000080", "W APc", "NOREPLY"], "R1-s012: the request read one bit early")
    _, _, _, tx = sdecode(d["D-R99-s020"])
    # wr:ABORT:stop:park -> 'W AP0'; the decoder skips one cycle as its turnaround (the Park cycle, 0: SRD swd
    # L196), then the released line three times: NOREPLY
    eq(tx[-2:], ["W AP0", "NOREPLY"], "wr:ABORT:stop:park after a read with no idle cycle, read one bit early")
    _, _, _, tx = sdecode(d["D-v-dpidr"])
    eq(tx[-3:], ["R CTRL/STAT", "OK", "0x00000080"], "rd:DPIDR:stop has parity 1: nothing is shown for it")


@test
def t_sig_ref_wire():
    # the correct wire of a row, by hand for S01 (PROFILE §3.4, §3.6): 126 cycles of 1000 ns from time 0; the host
    # sets its bit at the fall before the cycle, the target changes after the rise
    r = ss.parse_row(S01)
    ch, end = sj.ref_wire(r)
    clk, line = ch["swclk"], ch["swdio"]
    eq(clk[:4] + clk[-2:], [(0, 0), (500, 1), (1000, 0), (1500, 1), (125500, 1), (126000, 0)], "SWCLK")
    true(end > 126000, "an end after the last fall")
    falls = [t for t, v in clk[1:] if v == 0]
    rises = [t for t, v in clk[1:] if v == 1]
    at_fall = [1] * 56 + [0] * 8 + [1, 0, 1, 0, 0, 1, 0, 1] + [1, 0, 0] + DPIDR_LSB + [1] + [1, 1] + [0] * 16
    eq([cu.before(line, t) for t in falls], at_fall, "the line before every fall: host bits, the answer, pull-up")
    # before a rise: the host's bit of the cycle, or what the target still drives from the cycle before, or 1
    at_rise = ([1] * 56 + [0] * 8 + [1, 0, 1, 0, 0, 1, 0, 1] + [1] + [1, 0] + [0] + DPIDR_LSB[:31] + [DPIDR_LSB[31]]
               + [1, 1] + [0] * 16)
    eq([cu.before(line, t) for t in rises], at_rise, "the line before every rise")
    true(all(500 <= (t % 1000) < 1000 or t % 1000 == 0 for t, _ in line[1:]), "changes at falls or after rises")
    r5 = ss.parse_row(S01 + " --swclk 500")
    eq(sj.ref_wire(r5)[0]["swclk"][1:3], [(250, 1), (500, 0)], "the row's period")
    # the same samples at every clock edge as the synthetic ideal run (another derivation: the bit-level target
    # fed with the line), for every row of the lists, of the testers' files and of the generator
    todo = list(rows("swd.txt", ss).values()) + list(rows("swd-opt.txt", ss).values())
    todo += list(trows("k3-swd.txt", ss).values()) + list(trows("rows-swd.txt", ss).values())
    todo += [ss.parse_row(x) for x in rr.rows("swd", "7", 6) + rr.rows("swd", "5eed", 6, None, 1)]
    for row in todo:
        pw, _, _ = ssy.synth(row)
        bw = sb.view(pw)
        ch, _ = sj.ref_wire(row)
        eq(edge_samples(ch["swclk"], ch["swdio"]), edge_samples(bw.changes("swclk"), bw.changes("swdio")),
           f"{row['key']}: the reference wire and the ideal run at every clock edge")
    eq(len(todo), 65 + 2 + 44 + 3 + 12, "rows compared")


@test
def t_sig_ref_column():
    # column sig = the decoder on the run's wire against the decoder on the correct wire of the row
    d = trows("k3-swd.txt", ss)
    eq(len(d), 44, "the third round's set d")
    plain_differs = []
    for k, row in d.items():
        pw, res, plan, tx = sdecode(row)
        if tx != ss.expect(row)["sig"]:
            plain_differs.append(k)
        ref = sref(row)
        clean(flat(sj.judge(pw, row, res, plan, tx, ref)[0]), f"{k}: a right chip on a legal row")
        for half_delay in (0, row["swclk_ns"] // 2 - 1):          # the first and the last instant of the window
            pw2, res2, plan2, tx2 = sdecode(row, {"delay_ns": half_delay})
            clean(flat(sj.judge(pw2, row, res2, plan2, tx2, ref)[0]), f"{k}: target delay {half_delay} ns")
    eq(sorted(plain_differs), sorted(K3_RED), "the rows on which the decoder does not read the plain request list")
    # a wrong wire stays red in sig: one target bit inverted, a target that never drives, one clock pulse missing
    for k in K3_RED + ["D-v-dpidr", "D-R7-s012"]:
        row = d[k]
        e = ss.expect(row)
        ref = sref(row)
        first = next(i for i, c in enumerate(e["cyc"]) if c["chip"] is not None)
        last = max(i for i, c in enumerate(e["cyc"]) if c["chip"] is not None)
        for fz in ({"flip": first + 5}, {"flip": last - 1}, {"silent": "all"}):
            pw, res, plan, tx = sdecode(row, fz)
            c = flat(sj.judge(pw, row, res, plan, tx, ref)[0])
            true(c["sig"] and c["bits"] and not c["rc"], f"{k} {fz}: sig {c['sig'][:1]} bits {c['bits'][:1]}")
        pw, res, plan, tx = sdecode(row, {"drop_cycle": first - 4})
        c = flat(sj.judge(pw, row, res, plan, tx, ref)[0])
        true(c["sig"] and c["rc"], f"{k}: a clock pulse missing inside the first request: sig and rc")
    # every row of the two lists: the decoder reads the correct wire as the plain request list (the calibration's
    # content check, as before), and the column is clean on the ideal run
    for name in ("swd.txt", "swd-opt.txt"):
        for k, row in rows(name, ss).items():
            pw, res, plan, tx = sdecode(row)
            ref = sref(row)
            eq(ref, ss.expect(row)["sig"], f"{k}: the decoder on the correct wire = the request list")
            clean(flat(sj.judge(pw, row, res, plan, tx, ref)[0]), f"{k} ideal target, sig included")
    # the testers' own rows are legal and clean on the ideal device (they are not rows of the lists)
    for k, row in trows("rows-swd.txt", ss).items():
        pw, res, plan, tx = sdecode(row)
        clean(flat(sj.judge(pw, row, res, plan, tx, sref(row))[0]), f"{k} ideal target")
    r = ss.parse_row(S02S)
    pw, res, plan, tx = sdecode(r)
    raises(lambda: sj.judge(pw, r, res, plan, tx), ValueError, "the run's texts without the correct wire's")
    eq(sj.judge(pw, r, res, plan, None)[0]["sig"], ("PASS", []), "no decoder run: the column is empty (main: FAIL)")
    f = sj.sig_findings(["LINERESET", "IDCODE", "OK", "0x5a311003"], ["LINERESET", "IDCODE", "OK", "0x5a311001"])
    true(len(f) == 1 and "annotation 3" in f[0] and "0x5a311003" in f[0] and "0x5a311001" in f[0], f"finding {f}")


@test
def t_sig_main_end_to_end():
    # the whole judge on kept run directories with the test tool in sigrok-cli's place: the kept verdicts again,
    # column sig included; then the verdict file names the correct wire's reading
    base = os.path.join(REPO, "docs", "plans", "w11", "judge-c4", "raw", "bm", "r3-9665d42be", "out", "c4")
    keep = cu.sigrok_lines
    cu.sigrok_lines = srd.sigrok_lines
    try:
        with tempfile.TemporaryDirectory() as w:
            work = os.path.join(w, "work")
            os.makedirs(work)
            for sub in (("runs", "st-J03-ir"), ("runs", "st-S02-ctrl"), ("hostcal", "hc-J24-stops"),
                        ("hostcal", "hc-S38-lr-len")):
                st, txt = rj.rejudge(os.path.join(base, *sub), work, False)
                eq(st, "same", f"{'/'.join(sub)} with the decoder: {txt}")
            d = os.path.join(w, "one")
            os.makedirs(d)
            src = os.path.join(base, "hostcal", "hc-S38-lr-len")
            for f in ("result.json", "plan.json"):
                shutil.copy(os.path.join(src, f), d)
            import gzip
            with gzip.open(os.path.join(src, "pins.vcd.gz"), "rb") as a, open(os.path.join(d, "pins.vcd"), "wb") as b:
                shutil.copyfileobj(a, b)
            row = json.load(open(os.path.join(src, "verdict.json")))["row"]
            eq(sj.main(["--dir", d, "--row", row, "--hostcal"]), 0, "hc-S38-lr-len judged with the decoder")
            v = json.load(open(os.path.join(d, "verdict.json")))
            eq((v["verdict"], v["fails"]), ("PASS", []), "verdict")
            ref = srd.swd_texts(*(sj.ref_wire(ss.parse_row(row))[0][n] for n in ("swclk", "swdio")))
            eq(v["info"]["sig_ref"], ref, "the verdict keeps the decoder's texts of the correct wire")
            eq(json.load(open(os.path.join(d, "sigrok.json"))), ref, "and the run's texts are the same here")
            eq(v["info"]["sig_plain"], True, "and says that they are the plain request list")
            eq(sorted(x for x in os.listdir(d) if x.endswith(".vcd")), ["judge.vcd", "pins.vcd"], "no decoder file left")
    finally:
        cu.sigrok_lines = keep


@test
def t_k1_select_dr_rule():
    # K1 of the third round: a step that is not a scan cannot begin in Select-DR-Scan, however the state was
    # reached (e=sel, or the last cycle of a w: step); the refusal says so. The same cycles cut elsewhere are a row.
    for bad in ("K tap rst rti:1 w:1 w:00", "K tap rst rti:1 w:1 rti:1", "K tap rst rti:1 w:1 rst",
                "K tap rst rti:1 ir:4=F:e=sel w:00", "K tap rst rti:1 ir:4=F:e=sel rti:1"):
        try:
            js.parse_row(bad)
        except ValueError as e:
            true("begins in Select-DR-Scan" in str(e) and "only a scan step (ir, dr) may begin there" in str(e),
                 f"{bad}: the message names the rule: {e}")
            true("can follow e=sel" not in str(e), f"{bad}: not the old words: {e}")
        else:
            raise AssertionError(f"{bad}: not refused")
    raises(lambda: js.parse_row("K tap rst rti:1 w:1 w:0011 rti:1 dr:8=A5"), ValueError, "the cut that is refused")
    good = js.parse_row("K tap rst rti:1 w:10011 rti:1 dr:8=A5")
    eq([c["tms"] for c in good["cyc"][:11]], [1] * 5 + [0] + [1, 0, 0, 1, 1], "the same cycles in one w: step")
    b = js.parse_row("K tap rst rti:1 w:1 dr:8=A5")
    eq([c["tms"] for c in b["cyc"][:9]], [1] * 5 + [0] + [1] + [0, 0], "a scan step may begin there after a w: step")
    raises(lambda: js.parse_row("K tap rst rti:1 w:1"), ValueError, "a row cannot end in Select-DR-Scan")
    prof = " ".join(open(os.path.join(REPO, "docs", "plans", "w11", "judge-c4", "PROFILE.md")).read().split())
    true("Only a scan step (`ir:`, `dr:`) may begin in Select-DR-Scan" in prof, "PROFILE §2.8 states the rule")


@test
def t_randrows_total():
    # G1 of the third round: the draw is total; the seeds that gave rows before give the same bytes
    import hashlib
    for proto in ("jtag", "swd"):
        for seed, sha in RR_PIN[proto].items():
            eq(hashlib.sha256(rr.text(proto, seed, 20).encode()).hexdigest(), sha, f"{proto} seed {seed}, 20 rows")
        eq(rr.text(proto, "7", 20, None, None, 0), rr.text(proto, "7", 20), f"{proto}: --ext 0 is the default")
    eq(hashlib.sha256(rr.text("jtag", "2a", 19).encode()).hexdigest(), RR_2A_19, "jtag seed 2a, its first 19 rows")
    for seed, i in (("2a", 19), ("14", 4), ("19", 19), ("29", 6)):
        got = rr.rows("jtag", seed, 20)
        eq(len(got), 20, f"jtag seed {seed}: 20 rows")
        r = js.parse_row(got[i])
        eq(r["key"], f"R{seed}-j{i + 1:03d}", "the row that could not be drawn")
        bad, recs = pt.in_scope(r)
        eq((bad, recs <= 8, len(r["cyc"]) <= 300), ([], True, True), f"{r['key']}: scope, records, cycles")
        true(any(c["before"] == "SHIFT-DR" for c in js.expect(r)["cyc"]), f"{r['key']}: a data bit is shifted")
        clean(jcols(r)[0], f"{r['key']} ideal TAP")
        eq(got, rr.rows("jtag", seed, 20), f"seed {seed}: the same rows again")
    for seed in [f"{x:x}" for x in range(0x2b, 0x2b + 24)]:
        for proto in ("jtag", "swd"):
            eq(len(rr.rows(proto, seed, 20)), 20, f"{proto} seed {seed}")


@test
def t_randrows_ext():
    # --ext 1: the draws the third round found out of reach (e=sel; idle:N; a request without an answer, 13 or
    # more idle cycles, a 50-cycle line reset; with --max-cycles rows as long as the lists' walks). Other keys,
    # legal rows, the same checks as the rows of --ext 0.
    esel = {1000: 0, 500: 0}
    long_ = 0
    for seed in ("1", "beef", "2a"):
        lines = rr.rows("jtag", seed, 14, 620, 1)
        eq(len(lines), 14, f"jtag ext seed {seed}")
        eq(lines, rr.rows("jtag", seed, 14, 620, 1), "the same seed, the same rows")
        for line in lines:
            r = js.parse_row(line)
            true(r["key"].startswith(f"R{seed}-jx"), f"{r['key']}: the key of an ext row")
            bad, recs = pt.in_scope(r)
            eq((bad, recs <= 8, len(r["cyc"]) <= 620), ([], True, True), f"{line[:50]}: scope, records, cycles")
            clean(jcols(r)[0], f"{r['key']} ideal TAP")
            c, _ = jcols(r, {"silent": True})
            true(c["bits"] and not c["rc"], f"{r['key']} with a silent TAP")
            esel[r["tck_ns"]] += sum(1 for s_ in r["steps"] if s_.startswith("ir:") and ":e=sel" in s_)
            long_ += len(r["cyc"]) > 300
            pw, _, _ = jsy.synth(r)
            bw = jb.view(pw)
            sig = jj.sig_parse([f"0-1 jtag-1: {t}" for t in srd.jtag_lines(*(bw.changes(n) for n in (
                "tdi", "tdo", "tck", "tms")))])
            e = js.expect(r)
            eq((sig["tdo"], sig["tdi"], sig["states"]), (e["sig_tdo"], e["sig_tdi"], e["sig_states"]),
               f"{r['key']}: the jtag decoder on the ideal wire = jtag_spec.expect")
    true(esel[1000] >= 3 and esel[500] >= 3, f"ir:...:e=sel (Update-IR left with TMS = 1) at both rates: {esel}")
    true(long_ >= 8, f"rows over 300 cycles with --max-cycles 620: {long_}")
    idle_steps = err_idle_lr50 = 0
    for seed in ("1", "beef", "2a", "c0de"):
        lines = rr.rows("swd", seed, 14, None, 1)
        eq(len(lines), 14, f"swd ext seed {seed}")
        for line in lines:
            r = ss.parse_row(line)
            true(r["key"].startswith(f"R{seed}-sx"), f"{r['key']}: the key of an ext row")
            e = ss.expect(r)
            true(len(e["cyc"]) <= 700 and 3 * len(e["rx"]) <= 8, f"{r['key']}: cycles, RX words")
            st = r["steps"]
            eq((st[0]["k"], st[1]["k"]), ("lr", "rd"), f"{r['key']}: a line reset, then a read")
            err, gap = False, 0
            for i, s_ in enumerate(st):
                if s_["k"] == "idle":
                    idle_steps += 1
                    gap += s_["n"]
                    continue
                if s_["k"] == "lr":
                    if err and gap >= 13 and s_["n"] == 50 and r["swclk_ns"] == 500:
                        err_idle_lr50 += 1
                    err = False
                    continue
                true(not err, f"{r['key']}: {s_['tok']} after a request without an answer")
                p = next(x for x in reversed(st[:i]) if x["k"] != "idle")
                if p["k"] == "lr":
                    eq((s_["k"], s_["reg"], s_["par"] or s_["stop"] or s_["park"]), ("rd", "DPIDR", False),
                       f"{r['key']}: after a line reset a DPIDR read")
                err, gap = s_["par"] or s_["stop"] or s_["park"], s_["i"]
            pw, res, plan, tx = sdecode(r)
            clean(flat(sj.judge(pw, r, res, plan, tx, sref(r))[0]), f"{r['key']} ideal target, sig included")
            c, _ = scols(r, {"silent": True})
            true(c["bits"] and not c["rc"], f"{r['key']} with a silent target")
    true(idle_steps >= 5, f"idle:N steps: {idle_steps}")
    true(err_idle_lr50 >= 2, f"no answer, 13 or more idle cycles, lr:50 at 2 MHz: {err_idle_lr50}")
    # the generator rows of --ext 0 through the two decoders (the third round did not measure JTAG)
    for line in rr.rows("jtag", "7", 10):
        r = js.parse_row(line)
        pw, _, _ = jsy.synth(r)
        bw = jb.view(pw)
        sig = jj.sig_parse([f"0-1 jtag-1: {t}" for t in srd.jtag_lines(*(bw.changes(n) for n in ("tdi", "tdo", "tck",
                                                                                               "tms")))])
        e = js.expect(r)
        eq((sig["tdo"], sig["tdi"], sig["states"]), (e["sig_tdo"], e["sig_tdi"], e["sig_states"]), r["key"])
    for line in rr.rows("swd", "1", 20):
        r = ss.parse_row(line)
        pw, res, plan, tx = sdecode(r)
        clean(flat(sj.judge(pw, r, res, plan, tx, sref(r))[0]), f"{r['key']} (R1-s012 is among them)")
    raises(lambda: rr.rows("swd", "1", 1, None, 2), ValueError, "an --ext level that is not defined")


@test
def t_testers_rows():
    # the third round's four rows: a file of their own beside the lists, word for word, legal, in the mandatory
    # scope, clean on the ideal device, not rows of a list; the mandatory lists are the files of fix 2, byte for byte
    import hashlib
    for name, sha in LIST_SHA.items():
        eq(hashlib.sha256(open(os.path.join(LISTS, name), "rb").read()).hexdigest(), sha, f"lists/{name} of fix 2")
    # the tester's lines are kept in raw/fix3/blind-c4r3-rows.txt (the bench stages only this package); where the
    # tester's STATUS is at hand, the kept lines are its lines
    kept = [x for x in open(os.path.join(REPO, "docs", "plans", "w11", "judge-c4", "raw", "fix3",
                                         "blind-c4r3-rows.txt")).read().split("\n") if x and not x.startswith("#")]
    want = [" ".join(x.split()) for x in kept]
    eq(len(want), 4, "four rows in the tester's STATUS")
    src = os.path.join(REPO, "docs", "plans", "w11", "blind-c4r3", "STATUS.txt")
    if os.path.isfile(src):
        eq([x for x in open(src).read().split("\n") if x.strip().startswith(("KJ-", "KS-"))], kept,
           "the kept lines = the lines of the tester's STATUS")
    j, s = trows("rows-jtag.txt", js), trows("rows-swd.txt", ss)
    eq([r["line"] for r in list(j.values()) + list(s.values())], want, "the tester's rows, word for word")
    eq((list(j), list(s)), (["KJ-codes-fast"], ["KS-ab-fast", "KS-lr50-err-fast", "KS-lr50-err-wderr-fast"]), "keys")
    r = j["KJ-codes-fast"]
    eq((pt.in_scope(r)[0], r["tck_ns"]), ([], 500), "KJ-codes-fast: in the mandatory scope, at 2 MHz")
    clean(jcols(r)[0], "KJ-codes-fast ideal TAP")
    eq(js.expect(r)["rx"], [3, 5, 8, 9, 0xA, 0xC, 0xE], "its IR records")
    listed = set(rows("jtag.txt", js)) | set(rows("swd.txt", ss)) | set(rows("jtag-opt.txt", js)) | \
        set(rows("swd-opt.txt", ss))
    true(not (set(j) | set(s) | set(trows("k3-swd.txt", ss))) & listed, "no tester's row is a row of a list")
    for k, r in s.items():
        clean(scols(r)[0], f"{k} ideal target")
        eq(r["swclk_ns"], 500, f"{k} at 2 MHz")


def main():
    npass = nfail = 0
    for fn in RESULTS:
        try:
            fn()
            print(f"PASS {fn.__name__}")
            npass += 1
        except Exception as e:  # noqa: BLE001 - every failure is reported and counted
            print(f"FAIL {fn.__name__}: {type(e).__name__}: {e}"[:700])
            tb = traceback.format_exc().strip().splitlines()
            print("     " + " | ".join(tb[-3:])[:400])
            nfail += 1
    print(f"TC-C4-OFFLINE SUMMARY pass={npass} fail={nfail}")
    return 0 if nfail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
