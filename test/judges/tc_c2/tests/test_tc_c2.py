#!/usr/bin/env python3
"""Offline tests of the W11-JUDGE-C2 judges (test/judges/tc_c2/; PROFILE: docs/plans/w11/judge-c2/PROFILE.md).
Expected values are written here from the specifications (IBM PS/2 HITR 1988, raw/ibm-hitr-excerpt.txt; DP83848C
SNLS266E, raw/dp83848-excerpt.txt; the sigrok 0.5.3 decoder sources, raw/sigrok-ps2-mdio-0.5.3.txt), not from the
implementation. Calibration pairs sit at the thresholds of PROFILE §2.4 / §3.4: green at the bound, red one ns past.
One PASS/FAIL line per test, then "TC-C2-OFFLINE SUMMARY pass=N fail=M"; exit 1 on any failure.
  TC_C2_IMPL=DIR   import the judge modules from DIR (default: test/judges/tc_c2); tests/stubs = the red run
Standard library only; run locally through tools/hostguard/hostguard.sh python3 -I."""
import json
import os
import sys
import tempfile
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)
REPO = os.path.abspath(os.path.join(PKG, "..", "..", ".."))
IMPL = os.path.abspath(os.environ.get("TC_C2_IMPL", PKG))
sys.path.insert(0, IMPL)
sys.path.insert(1, os.path.join(REPO, "test", "judges"))
sys.path.insert(2, os.path.join(REPO, "test", "host"))
import c2util as cu  # noqa: E402
import ps2_spec as ps  # noqa: E402
import ps2_bus as pb  # noqa: E402
import ps2_judge as pj  # noqa: E402
import ps2_synth as psy  # noqa: E402
import mdio_spec as ms  # noqa: E402
import mdio_bus as mb  # noqa: E402
import mdio_judge as mj  # noqa: E402
import mdio_synth as msy  # noqa: E402

LISTS = os.path.join(REPO, "docs", "plans", "w11", "judge-c2", "lists")
RESULTS = []
US = 1000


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


def ps2_cols(row, fault=None):
    pw, res, plan = psy.synth(row, fault)
    cols, info = pj.judge(pw, row, res, plan, None)
    return {c: v[1] for c, v in cols.items()}, info


def mdio_cols(row, fault=None):
    pw, res, plan = msy.synth(row, fault)
    cols, info = mj.judge(pw, row, res, plan, None)
    return {c: v[1] for c, v in cols.items()}, info


def only(cols, col, what):
    """the findings are in column col (non-empty) and in no column outside col and `also`"""
    bad = {c: f for c, f in cols.items() if f and c != col}
    true(cols.get(col), f"{what}: column {col} has no finding ({cols})")
    eq(bad, {}, f"{what}: findings outside {col}")


def clean(cols, what):
    eq({c: f for c, f in cols.items() if f}, {}, what)


# ================================================================ PS/2: spec
@test
def t_ps2_parity_and_frame():
    # odd parity (IBM Fig. 7): data bits + parity bit hold an odd number of 1s
    eq([ps.parity(b) for b in (0x00, 0x01, 0xAA, 0xFF, 0xED, 0xFE)], [1, 0, 1, 1, 1, 0], "parity")
    # 0xED LSB first 1,0,1,1,0,1,1,1 (six 1s) -> parity 1; start 0, stop 1
    eq(ps.frame_bits(0xED), [0, 1, 0, 1, 1, 0, 1, 1, 1, 1, 1], "frame ED")
    eq(ps.frame_bits(0xED, par_ok=False)[9], 0, "inverted parity")


@test
def t_ps2_rows_expect():
    r = rows("ps2.txt", ps)
    eq(sorted(r), sorted(["P01-tx", "P02-cmd", "P03-par", "P04-frm", "P05-inh", "P06-rts", "P07-abort", "P08-fast",
                          "P09-slow", "P10-gl", "P11-frm2", "P12-ab-a", "P13-ab-b"]), "keys")
    e = ps.expect(r["P02-cmd"])
    eq(e["rx"], [("B", 0xED), ("B", 0x02)], "P02 rx")
    eq(e["tx_fifo"], [0xFA, 0xFA], "P02 tx")
    e = ps.expect(r["P03-par"])
    eq(e["rx"], [("BAD",), ("B", 0xF3)], "P03 rx")
    eq(e["tx_fifo"], [0xFA], "P03 tx (the Resend is the chip's own)")
    eq([(f["dir"], f["byte"], f["kind"]) for f in e["frames"]],
       [("H", 0xF3, "par"), ("D", 0xFE, "rs"), ("H", 0xF3, "ok"), ("D", 0xFA, "ok")], "P03 frames")
    e = ps.expect(r["P07-abort"])
    eq([(f["byte"], f["kind"]) for f in e["frames"]], [(0x12, "abort"), (0x12, "ok"), (0x34, "ok")], "P07 frames")
    eq(e["tx_fifo"], [0x12, 0x34], "P07 tx: the interrupted byte once")
    eq(ps.expect(r["P11-frm2"])["rx"], [("BAD",)], "P11 rx")
    eq(ps.expect(r["P11-frm2"])["tx_fifo"], [], "P11 tx")
    eq((r["P08-fast"]["half_us"], r["P09-slow"]["half_us"], r["P05-inh"]["inh0_us"]), (32, 48, 3000), "options")
    eq(r["P13-ab-b"]["ab"], "B", "ab")


@test
def t_ps2_row_errors():
    raises(lambda: ps.parse_row("x p tx:F3:par"), what="an error frame without rs")
    raises(lambda: ps.parse_row("x p tx:F3:par rx:FA"), what="rs must follow the error frame")
    raises(lambda: ps.parse_row("x p rx:AA --half 51"), what="half above 50 us")
    raises(lambda: ps.parse_row("x p rx:AA --half 29"), what="half below 30 us")
    raises(lambda: ps.parse_row("x p abort:3"), what="abort without the byte")
    raises(lambda: ps.parse_row("x p rs"), what="rs alone")
    raises(lambda: ps.parse_row("x p tx:1FF"), what="byte range")
    raises(lambda: ps.parse_row("x p tx:12:frm9 rs"), what="frmN range")


# ================================================================ PS/2: judge on synthetic runs
@test
def t_ps2_good_rows_clean():
    for k, row in rows("ps2.txt", ps).items():
        cols, info = ps2_cols(row)
        clean({c: f for c, f in cols.items() if c != "sig"}, f"row {k}")
        eq(info["nominal_bit_ns"], 2 * row["half_us"] * US, f"row {k} nominal bit")


@test
def t_ps2_seq_decode():
    r = rows("ps2.txt", ps)
    pw, res, plan = psy.synth(r["P04-frm"])
    eq(pb.decode(pb.view(pw))["frames"] and [pb.ftext(f) for f in pb.decode(pb.view(pw))["frames"]],
       ["H:F4:frm1", "D:FE", "H:F4", "D:FA"], "P04 own decode")
    pw, res, plan = psy.synth(r["P07-abort"])
    eq([pb.ftext(f) for f in pb.decode(pb.view(pw))["frames"]], ["D:abort4", "D:12", "D:34"], "P07 own decode")
    pw, res, plan = psy.synth(r["P11-frm2"])
    eq([pb.ftext(f) for f in pb.decode(pb.view(pw))["frames"]], ["H:5A:frm2", "D:FE"], "P11 own decode")


@test
def t_ps2_cal_phase():
    r = rows("ps2.txt", ps)
    row50 = ps.parse_row("c p rx:AA tx:12 rx:FA --half 50")
    clean(ps2_cols(row50, {"half_ns": 50000})[0], "T3/T4 50 us")
    only(ps2_cols(row50, {"half_ns": 50001})[0], "tim", "T3/T4 50.001 us")
    clean(ps2_cols(r["P08-fast"], {"half_ns": 30000})[0], "30 us at target 32")
    only(ps2_cols(r["P08-fast"], {"half_ns": 29999})[0], "tim", "29.999 us")
    clean(ps2_cols(r["P01-tx"], {"half_ns": 42000})[0], "target 40 + 2")
    only(ps2_cols(r["P01-tx"], {"half_ns": 42001})[0], "tim", "target 40 + 2.001")


@test
def t_ps2_cal_t1_t2():
    r = rows("ps2.txt", ps)["P01-tx"]
    for v, ok in ((5000, True), (4999, False), (25000, True), (25001, False)):
        c = ps2_cols(r, {"t1_ns": v})[0]
        clean(c, f"T1 {v}") if ok else only(c, "tim", f"T1 {v}")
    for v, ok in ((5000, True), (4999, False), (35000, True), (35001, False)):
        c = ps2_cols(r, {"t2_ns": v})[0]
        clean(c, f"T2 {v}") if ok else only(c, "tim", f"T2 {v}")


@test
def t_ps2_cal_t5():
    row = ps.parse_row("c p rx:AA rx:55")
    clean(ps2_cols(row, {"gap_ns": 50000})[0], "T5 50 us")
    only(ps2_cols(row, {"gap_ns": 49999})[0], "tim", "T5 49.999 us")


@test
def t_ps2_cal_line_control():
    r = rows("ps2.txt", ps)["P10-gl"]
    for f, ok in (({"lc_start_ns": 5000}, True), ({"lc_start_ns": 4999}, False), ({"lc_start_ns": 35000}, True),
                  ({"lc_start_ns": 35001}, False), ({"lc_rel_ns": 5000}, True), ({"lc_rel_ns": 4999}, False),
                  ({"lc_rel_ns": 50000}, True), ({"lc_rel_ns": 50001}, False)):
        c = ps2_cols(r, f)[0]
        clean(c, f"line control {f}") if ok else only(c, "tim", f"line control {f}")
    c = ps2_cols(r, {"no_lc": True})[0]
    true(c["seq"], f"no line-control bit: seq ({c})")


@test
def t_ps2_cal_rts_resend_abort():
    r = rows("ps2.txt", ps)
    clean(ps2_cols(r["P10-gl"], {"rts_ns": 10_000_000})[0], "first clock 10 ms after RTS")
    only(ps2_cols(r["P10-gl"], {"rts_ns": 10_000_001})[0], "tim", "10 ms + 1 ns")
    # ideal synth: Resend start - line-control rise = 10 + 20 + 100 + 30 us, of which the host holds 100 us
    clean(ps2_cols(r["P03-par"], {"resend_ns": 20_000_000 - 60_000})[0], "Resend at 20 ms")
    only(ps2_cols(r["P03-par"], {"resend_ns": 20_000_000 - 60_000 + 1})[0], "tim", "Resend at 20 ms + 1 ns")
    clean(ps2_cols(r["P07-abort"], {"abort_rel_ns": 100_000})[0], "abort release 100 us")
    c = ps2_cols(r["P07-abort"], {"abort_rel_ns": 100_001})[0]
    only(c, "drv", "abort release 100.001 us")


@test
def t_ps2_cal_drive_seq_rx():
    r = rows("ps2.txt", ps)
    only(ps2_cols(r["P02-cmd"], {"pull_in_inh": True})[0], "drv", "a chip pull during the host's inhibit")
    true(ps2_cols(r["P01-tx"], {"extra_clock": True})[0]["drv"], "a clock without a frame")
    c = ps2_cols(r["P01-tx"], {"flip": (1, 3)})[0]
    true(c["seq"], f"one device bit flipped: seq ({c})")
    only(ps2_cols(r["P01-tx"], {"quiet": "uo_out_4"})[0], "drv", "uo_out_4 not quiet")
    only(ps2_cols(r["P01-tx"], {"quiet": "uio_oe_5"})[0], "drv", "uio_oe_5 not quiet")
    only(ps2_cols(r["P02-cmd"], {"rx_words": [0xED]})[0], "rx", "an RX record missing")
    only(ps2_cols(r["P03-par"], {"rx_words": [0xF3, 0xF3]})[0], "rx", "BAD reported as a byte")
    only(ps2_cols(r["P02-cmd"], {"rx_words": [0xED, 0x4002]})[0], "rx", "a word of no class")


@test
def t_ps2_rc_and_hyg():
    row = rows("ps2.txt", ps)["P02-cmd"]
    pw, res, plan = psy.synth(row)
    res["peer"]["sent"] = res["peer"]["sent"][:1]
    cols, _ = pj.judge(pw, row, res, plan, None)
    eq(cols["rc"][0], "FAIL", "the peer's frames differ from the row")
    pw, res, plan = psy.synth(row)
    res["finish"]["flags"] = 0x10
    eq(pj.judge(pw, row, res, plan, None)[0]["hyg"][0], "FAIL", "FLAGS ILL")
    pw, res, plan = psy.synth(row)
    res["complete"] = False
    eq(pj.judge(pw, row, res, plan, None)[0]["rc"][0], "FAIL", "run not complete")


@test
def t_ps2_rc_stopped():
    # the peer's patience ran out (a silent chip): rc stays green when the frames sent are the row's first ones
    row = rows("ps2.txt", ps)["P02-cmd"]
    pw, res, plan = psy.synth(row)
    res["peer"]["sent"] = res["peer"]["sent"][:1]
    res["peer"]["stopped"] = "no device frame within 500 us"
    cols, _ = pj.judge(pw, row, res, plan, None)
    eq(cols["rc"][0], "PASS", "stopped after the first tx")
    res["peer"]["sent"] = [{"byte": 0x02, "err": "ok", "frm": 0}]
    eq(pj.judge(pw, row, res, plan, None)[0]["rc"][0], "FAIL", "stopped, but not the row's first frame")


# ================================================================ PS/2: sigrok text handling (third-party output)
def _sig_lines(frames):
    """sigrok-cli ps2 0.5.3 lines as SRD ps2 L104-L113 emits them for frames (byte, parity ok, 11 bit values)"""
    out, t = [], 1000
    for b, pok, bits in frames:
        for i, v in enumerate(bits):
            out.append(f"{t + i * 80}-{t + i * 80 + 80} ps2-1: {v}")
        out.append(f"{t}-{t + 80} ps2-1: Start bit")
        out.append(f"{t + 80}-{t + 720} ps2-1: Data: {b:02x}")
        out.append(f"{t + 720}-{t + 800} ps2-1: {'Parity OK' if pok else 'Parity error'}")
        out.append(f"{t + 800}-{t + 880} ps2-1: Stop bit")
        t += 5000
    return out


@test
def t_ps2_sig_parse_findings():
    row = rows("ps2.txt", ps)["P03-par"]
    exp = ps.expect(row)
    h_bad = ps.frame_bits(0xF3, par_ok=False)[:10] + [0]
    good = [(0xF3, False, h_bad), (0xFE, True, ps.frame_bits(0xFE)), (0xF3, True, ps.frame_bits(0xF3)[:10] + [0]),
            (0xFA, True, ps.frame_bits(0xFA))]
    eq(pj.sig_findings(pj.sig_parse(_sig_lines(good)), exp), [], "P03 sigrok content")
    bad = list(good)
    bad[3] = (0xFB, True, ps.frame_bits(0xFB))
    eq(len(pj.sig_findings(pj.sig_parse(_sig_lines(bad)), exp)), 1, "one byte wrong")
    bad = list(good)
    bad[1] = (0xFE, True, ps.frame_bits(0xFE)[:10] + [0])
    eq(len(pj.sig_findings(pj.sig_parse(_sig_lines(bad)), exp)), 1, "device stop bit 0")
    eq(len(pj.sig_findings(pj.sig_parse(_sig_lines(good[:3])), exp)), 1, "a frame missing")
    raises(lambda: pj.sig_parse(["1-2 ps2-1: Data: 12"]), RuntimeError, "bits missing")
    raises(lambda: pj.sig_parse(["garbage"]), RuntimeError, "unparsable line")


@test
def t_ps2_sig_segments():
    row = rows("ps2.txt", ps)["P07-abort"]
    pw, _, _ = psy.synth(row)
    bw = pb.view(pw)
    segs = pj.sig_segments(bw)
    eq(len(segs), 3, "three segments with chip clocks (aborted, 12, 34)")
    hp = pb.decode(bw)["host_pulls"]
    for (a, b), (h0, _) in zip(segs, hp):
        true(a < h0 < b, "each segment ends just after the host's next CLK fall")


# ================================================================ MDIO: spec
@test
def t_mdio_frame_bits():
    fr = ms.parse_frame("rd:11:02")
    eq(ms.frame_bits(fr), [1] * 32 + [0, 1, 1, 0] + [1, 0, 0, 0, 1] + [0, 0, 0, 1, 0] + [None] * 18, "rd 11:02")
    fr = ms.parse_frame("wr:01:00=8001")
    eq(ms.frame_bits(fr)[32:], [0, 1, 0, 1] + [0, 0, 0, 0, 1] + [0] * 5 + [1, 0] + [1] + [0] * 14 + [1], "wr")
    eq(ms.frame_bits(ms.parse_frame("c45:11:01"))[32:36], [0, 0, 1, 1], "c45 ST 00 op 11")
    eq(len(ms.frame_bits(fr)), 64, "64 bits")


@test
def t_mdio_rows_expect():
    r = rows("mdio.txt", ms)
    eq(len(r), 12, "rows")
    e = ms.expect(r["M03-wr"])
    eq([f["answer"] for f in e["frames"]], [None, 0x2100, None, 0x0C00], "M03 answers (bits 6-0 read 0)")
    eq(e["rx"], [("W", 0), ("D", 0x2100), ("R", 0), ("W", 0), ("D", 0x0C7F), ("R", 0)], "M03 rx (raw data)")
    e = ms.expect(r["M04-ro"])
    eq([f["answer"] for f in e["frames"]], [None, None, 0xA5C3, 0x7809], "M04 read-only")
    e = ms.expect(r["M05-addr"])
    eq([f["answer"] for f in e["frames"]], [None, None, 0x3100, None], "M05 other PHYADs")
    eq(e["rx"], [("R", 0)], "M05 rx")
    e = ms.expect(r["M08-inv"])
    eq([f["sig"] for f in e["frames"]],
       ["ADDR: UKWN READ:  FFFF PRTAD: 17 DEVAD: 01 ERROR", "READ:  7809 PHYAD: 17 REGAD: 01",
        "READ:  FFFF PHYAD: 17 REGAD: 02 ERROR", "WRITE: FFFF PHYAD: 17 REGAD: 00 ERROR",
        "READ:  3100 PHYAD: 17 REGAD: 00"], "M08 sigrok texts")
    eq(e["rx"], [("R", 1), ("R", 0)], "M08 rx")
    e = ms.expect(r["M09-pha"])
    eq([f["answer"] for f in e["frames"]], [None, 0xA5C3, None, 0x3100], "M09 PHYAD 0E")
    eq(e["frames"][2]["sig"], "WRITE: 0000 PHYAD: 30 REGAD: 00", "decimal PHYAD in sigrok text")
    eq(r["M07-aper"]["frames"][2]["pauses"], {48: 50000}, "pause")
    eq(r["M06-fast"]["mdc_ns"], 400, "M06 2.5 MHz")


@test
def t_mdio_row_errors():
    raises(lambda: ms.parse_row("x p wr:11:00=8000"), what="BMCR reset bit")
    raises(lambda: ms.parse_row("x p wr:11:00=0200"), what="BMCR restart AN bit")
    raises(lambda: ms.parse_row("x p rd:11:05"), what="REGAD outside the set at the chip's PHYAD")
    raises(lambda: ms.parse_row("x p rd:11:02 --mdc 398"), what="MDC above 2.5 MHz")
    raises(lambda: ms.parse_row("x p rd:00:02"), what="PHYAD 0")
    raises(lambda: ms.parse_row("x p rd:11:02:p70=10"), what="pause index")
    raises(lambda: ms.parse_row("x p wr:11:00"), what="write without data")
    true(ms.parse_row("x p rd:12:05")["frames"][0]["ra"] == 5, "REGAD 5 at another PHYAD is fine")


# ================================================================ MDIO: judge on synthetic runs
@test
def t_mdio_good_rows_clean():
    for k, row in rows("mdio.txt", ms).items():
        cols, info = mdio_cols(row)
        clean({c: f for c, f in cols.items() if c != "sig"}, f"row {k}")
        cols, info = mdio_cols(row, {"od": True})
        clean({c: f for c, f in cols.items() if c != "sig"}, f"row {k} open drain")
        eq(info["mdc_ns"], row["mdc_ns"], f"row {k} MDC")


@test
def t_mdio_cal_delay():
    r = rows("mdio.txt", ms)
    for row in (r["M01-id"], r["M06-fast"]):
        clean(mdio_cols(row, {"delay_ns": 300})[0], "300 ns")
        only(mdio_cols(row, {"delay_ns": 301, "release_ns": 300})[0], "tim", "301 ns")
    clean(mdio_cols(r["M01-id"], {"delay_rise": 55, "delay_ns_at": 300})[0], "one bit at 300 ns")
    only(mdio_cols(r["M01-id"], {"delay_rise": 55, "delay_ns_at": 301})[0], "tim", "one bit at 301 ns")
    clean(mdio_cols(r["M01-id"], {"release_ns": 300})[0], "release 300 ns")
    c = mdio_cols(r["M01-id"], {"release_ns": 301})[0]
    true(c["drv"] and c["tim"], f"release 301 ns: drv and tim ({c})")
    eq({k: v for k, v in c.items() if v and k not in ("drv", "tim")}, {}, "release 301 ns: nothing else")


@test
def t_mdio_cal_drive_bits():
    r = rows("mdio.txt", ms)
    c = mdio_cols(r["M01-id"], {"start_rise": 46})[0]
    true(c["drv"] and c["bits"], f"drive from TA1 (before its rise): drv and bits ({c})")
    only(mdio_cols(r["M01-id"], {"flip": (1, 60)})[0], "bits", "one data bit")
    only(mdio_cols(r["M01-id"], {"flip": (0, 48)})[0], "bits", "TA2 driven 1")
    only(mdio_cols(r["M05-addr"], {"answer_all": True})[0], "drv", "answers another PHYAD")
    only(mdio_cols(r["M08-inv"], {"answer_all": True})[0], "drv", "answers invalid frames")
    only(mdio_cols(r["M01-id"], {"silent": 1})[0], "bits", "a read not answered")
    only(mdio_cols(r["M01-id"], {"sta_flip": (0, 40)})[0], "rc", "the STA's PHYAD bit")
    only(mdio_cols(r["M01-id"], {"quiet": "uo_out_6"})[0], "drv", "uo_out_6 not quiet")
    only(mdio_cols(r["M01-id"], {"quiet": "uio_oe_1"})[0], "drv", "uio_oe_1 not quiet")


@test
def t_mdio_rx():
    r = rows("mdio.txt", ms)
    clean(mdio_cols(r["M03-wr"])[0], "M03 good")
    only(mdio_cols(r["M03-wr"], {"rx_words": [0x8100, 0x2100, 0x8200]})[0], "rx", "records missing")
    only(mdio_cols(r["M01-id"], {"rx_words": [0x8202, 0x8203, 0x8203]})[0], "rx", "one record too many")
    only(mdio_cols(r["M01-id"], {"rx_words": [0x8202, 0x0203]})[0], "rx", "a word that is no header")
    only(mdio_cols(r["M08-inv"], {"rx_words": [0x8301, 0x8201, 0x8200]})[0], "rx", "a record for the c45 frame")
    recs, f = mj.rx_decode([0x8100, 0x1234, 0x8203], msy.RX_FORMAT)
    eq((recs, f), ([("W", 0), ("D", 0x1234), ("R", 3)], []), "rx_decode")


@test
def t_mdio_sig():
    exp = ms.expect(rows("mdio.txt", ms)["M01-id"])
    lines = ["100-200 mdio-1: READ:  A5C3 PHYAD: 17 REGAD: 02", "300-400 mdio-1: READ:  5A3C PHYAD: 17 REGAD: 03"]
    eq(mj.sig_findings(mj.sig_parse(lines), exp), [], "good")
    eq(len(mj.sig_findings(mj.sig_parse(lines[:1]), exp)), 1, "missing frame")
    eq(len(mj.sig_findings(mj.sig_parse([lines[0], lines[1].replace("5A3C", "5A3D")]), exp)), 1, "one bit")
    eq(len(mj.sig_findings(mj.sig_parse([lines[0], lines[1] + " ERROR"]), exp)), 1, "TA error")
    raises(lambda: mj.sig_parse(["x"]), RuntimeError, "unparsable")


# ================================================================ common
@test
def t_verdict_and_main():
    ok = {"rc": ("PASS", []), "sig": ("PASS", []), "rx": ("PASS", [])}
    eq(cu.verdict(ok, "pass"), ("PASS", True, []), "pass")
    bad = dict(ok, rx=("FAIL", ["x"]))
    eq(cu.verdict(bad, "pass"), ("FAIL", False, ["rx"]), "fail")
    eq(cu.verdict(bad, "red:rx"), ("FAIL", True, ["rx"]), "red:rx")
    eq(cu.verdict(dict(bad, rc=("FAIL", ["y"])), "red:rx"), ("FAIL", False, ["rc", "rx"]), "red needs rc PASS")
    raises(lambda: cu.verdict(ok, "maybe"), ValueError, "want")
    with tempfile.TemporaryDirectory() as d:
        rc = pj.main(["--dir", d, "--row", "P01-tx P01-tx rx:AA"])
        v = json.load(open(os.path.join(d, "verdict.json")))
        eq((rc, v["verdict"], v["fails"]), (1, "FAIL", ["rc"]), "PS/2 judge with no run")
        rc = mj.main(["--dir", d, "--row", "M01-id M01-id rd:11:02"])
        v = json.load(open(os.path.join(d, "verdict.json")))
        eq((rc, v["verdict"], v["fails"]), (1, "FAIL", ["rc"]), "MDIO judge with no run")


@test
def t_vcd_text_cut():
    ch = {"clk": [(0, 1), (100, 0), (200, 1), (900, 0)], "data": [(0, 1), (50, 0)]}
    txt = cu.vcd_text(ch, 300, 80)
    true("#220" in txt, "closing timestamp at end - start")
    true("#20" in txt and "#120" in txt, "changes shifted by -start")


def main():
    npass = nfail = 0
    for fn in RESULTS:
        try:
            fn()
            print(f"PASS {fn.__name__}")
            npass += 1
        except Exception as e:  # noqa: BLE001 - every failure is reported and counted
            print(f"FAIL {fn.__name__}: {type(e).__name__}: {e}")
            tb = traceback.format_exc().strip().splitlines()
            print("     " + " | ".join(tb[-3:])[:400])
            nfail += 1
    print(f"TC-C2-OFFLINE SUMMARY pass={npass} fail={nfail}")
    return 0 if nfail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
