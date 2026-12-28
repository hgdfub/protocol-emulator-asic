#!/usr/bin/env python3
"""Offline tests of the W11 tier-C judge c1 (role 辛): LIN slave publisher and 1-Wire slave
(test/judges/tc_c1/; PROFILE: docs/plans/w11/judge-c1/PROFILE.md). Expected values are written here from the
specifications (LIN 2.2A: raw/lin-2.2A-excerpt.txt; DS18B20 REV 042208: raw/ds18b20-excerpt.txt; AN126:
raw/an126-excerpt.txt), not from the implementation. Threshold pairs sit at the bounds of PROFILE §L4 and §W5 (green at
the bound, red one 25-ns cycle past it). The sigrok column is tested here on decoder-like rows from the synthetic run;
the third-party decoder itself runs in the calibration (cal.py, in the image).
One PASS/FAIL line per test, then "TC-C1-OFFLINE SUMMARY pass=N fail=M"; exit 1 on any failure.
  TC_C1_IMPL=DIR   import the judge modules from DIR (default: test/judges/tc_c1); tests/stubs = the red run
Standard library only; run locally through tools/hostguard/hostguard.sh python3 -I."""
import os
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)
REPO = os.path.abspath(os.path.join(PKG, "..", "..", ".."))
IMPL = os.path.abspath(os.environ.get("TC_C1_IMPL", PKG))
sys.path.insert(0, IMPL)
sys.path.insert(1, PKG)
sys.path.insert(2, os.path.join(REPO, "test", "judges"))
import lin_spec as ls  # noqa: E402
import lin_judge as lj  # noqa: E402
import ow_spec as os1  # noqa: E402
import ow_judge as oj  # noqa: E402
import synth as sy  # noqa: E402

LISTS = os.path.join(REPO, "docs", "plans", "w11", "judge-c1", "lists")
RESULTS = []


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


def rows(name):
    out = {}
    for line in open(os.path.join(LISTS, name)):
        t = line.split("#", 1)[0].strip()
        if t:
            out[t.split()[0]] = t
    return out


LIN = rows("lin.txt")
OW = rows("onewire.txt")
LCOLS = ("rc", "sig", "bits", "tim", "csum", "kauto", "rx", "hyg")
OCOLS = ("rc", "sig", "bits", "tim", "crc", "rx", "hyg")


def colours(cols):
    return {c: v[0] for c, v in cols.items()}


def lin_run(line, knobs=None):
    r = ls.parse_row(line)
    s = sy.lin_synth(r, knobs or {})
    cols, info = lj.judge(s["pw"], r, s["result"], s["plan"], s["sigrows"])
    return cols, info, s


def ow_run(line, knobs=None):
    r = os1.parse_row(line)
    s = sy.ow_synth(r, knobs or {})
    cols, info = oj.judge(s["pw"], r, s["result"], s["plan"], s["sigrows"])
    return cols, info, s


def want_cols(cols, want, what):
    got = colours(cols)
    for c, v in want.items():
        if got.get(c) != v:
            raise AssertionError(f"{what}: column {c} {got.get(c)} (want {v}); findings {cols.get(c)}")


# ================================================================ LIN: spec values
@test
def t_lin_pid_table():
    # LIN 2.2A Table 2.4 (raw/lin-2.2A-excerpt.txt L2124-2208)
    table = {0x00: 0x80, 0x01: 0xC1, 0x02: 0x42, 0x03: 0x03, 0x04: 0xC4, 0x10: 0x50, 0x15: 0x55, 0x22: 0xE2,
             0x2A: 0x6A, 0x30: 0xF0, 0x31: 0xB1, 0x3B: 0xFB, 0x3C: 0x3C, 0x3D: 0x7D, 0x3E: 0xFE, 0x3F: 0xBF}
    for i, p in table.items():
        eq(ls.pid(i), p, f"PID of 0x{i:02X}")
    eq(len({ls.pid(i) for i in range(64)}), 64, "64 distinct PIDs")
    true(all(ls.parity_ok(ls.pid(i)) for i in range(64)), "every table PID has correct parity")
    true(not ls.parity_ok(0xF0 ^ 0x80) and not ls.parity_ok(0xF0 ^ 0x40), "parity bit flipped")


@test
def t_lin_checksum():
    # Table 2.5 (L2225-2254): 4A 55 93 E5 -> E6 (four bytes, same calculation with or without the PID)
    eq(ls.sum_with_carry([0x4A, 0x55, 0x93, 0xE5]), 0x19, "sum with carry")
    eq(ls.frame_checksum(0x3C, [0x4A, 0x55, 0x93, 0xE5]), 0xE6, "classic (ID 0x3C) over the four bytes")
    eq(ls.frame_checksum(0x4A, [0x55, 0x93, 0xE5]), 0xE6, "enhanced with the PID first: same four bytes")
    # PROFILE §L6 values, by hand: F0+4A=13A->3B, +55=90 -> ~ = 6F
    eq(ls.frame_checksum(0xF0, [0x4A, 0x55]), 0x6F, "30: 4A 55")
    eq(ls.frame_checksum(0xF0, [0xFF, 0x7F]), 0x8F, "30: FF 7F")
    eq(ls.frame_checksum(0xB1, [0x01, 0x23, 0x45, 0x67, 0x89, 0xAB, 0xCD, 0xEF]), 0x8A, "31: 01..EF")
    eq(ls.frame_checksum(0xB1, [0x10, 0x32, 0x54, 0x76, 0x98, 0xBA, 0xDC, 0xFE]), 0x12, "31: 10..FE")
    eq(ls.frame_checksum(0x55, [0x00]), 0xAA, "15: 00")
    eq(ls.frame_checksum(0xE2, [0x12, 0x34]), 0xD6, "22: 12 34")
    eq(ls.frame_checksum(0x7D, [0x10, 0x06, 0x62, 0x01, 0x02, 0xFF, 0xFF, 0xFF]), 0x84, "3D classic")


# PROFILE §L6, written by hand: per row, the chip's bytes per frame slot (None = silent) and the RX records
LIN_EXP = {
    "L01-pub2": ([[0x4A, 0x55, 0x6F]], [("ok", 0xF0)]),
    "L02-pub8": ([[0x01, 0x23, 0x45, 0x67, 0x89, 0xAB, 0xCD, 0xEF, 0x8A]], [("ok", 0xB1)]),
    "L03-pub1": ([[0x00, 0xAA]], [("ok", 0x55)]),
    "L04-mix": ([None, None, [0x4A, 0x55, 0x6F], None, [0x10, 0x32, 0x54, 0x76, 0x98, 0xBA, 0xDC, 0xFE, 0x12]],
                [("ok", 0xF0), ("ok", 0xB1)]),
    "L05-par": ([None, None, [0x4A, 0x55, 0x6F]], [("ok", 0xF0)]),
    "L06-fbrk": ([None, [0x4A, 0x55, 0x6F]], [("ok", 0xF0)]),
    "L07-bsync": ([None, [0x4A, 0x55, 0x6F]], [("ok", 0xF0)]),
    "L08-col": ([[0x01, 0x23, 0x45, 0x67, 0x89, 0xAB, 0xCD, 0xEF, 0x8A],
                 [0x10, 0x32, 0x54, 0x76, 0x98, 0xBA, 0xDC, 0xFE, 0x12]], [("err", 0xB1), ("ok", 0xB1)]),
    "L09-diag": ([[0x10, 0x06, 0x62, 0x01, 0x02, 0xFF, 0xFF, 0xFF, 0x84]], [("ok", 0x7D)]),
    "L10-20k": ([[0x4A, 0x55, 0x6F], [0x01, 0x23, 0x45, 0x67, 0x89, 0xAB, 0xCD, 0xEF, 0x8A]],
                [("ok", 0xF0), ("ok", 0xB1)]),
    "L11-slowhdr": ([[0xFF, 0x7F, 0x8F], [0x4A, 0x55, 0x6F]], [("ok", 0xF0), ("ok", 0xF0)]),
    "L12-fasthdr": ([[0x4A, 0x55, 0x6F], None, [0xFF, 0x7F, 0x8F]], [("ok", 0xF0), ("ok", 0xF0)]),
}


@test
def t_lin_rows_expect():
    eq(sorted(LIN), sorted(LIN_EXP), "rows of lists/lin.txt")
    for k, line in LIN.items():
        e = ls.expect(ls.parse_row(line))
        eq(e["chip"], LIN_EXP[k][0], f"{k} chip bytes")
        eq(e["rx"], LIN_EXP[k][1], f"{k} RX records")
    e = ls.expect(ls.parse_row(LIN["L08-col"]))
    eq(e["col"], [(1, 1), None], "L08 collision at byte 1, data bit 1")
    eq([ls.parse_row(x)["gl"] for x in LIN.values()].count(True), 1, "one gate-level row")


@test
def t_lin_schedule():
    T = 1e9 / 19200
    r = ls.parse_row("K P --pub 30:2 f:30=4A,55 f:22")
    slots, end = ls.schedule(r, 100000)
    s = slots[0]
    eq(s["t_brk"], 100000, "first break")
    eq(s["pid"], 0xF0, "PID sent")
    true(abs(s["t_pid"] - (100000 + 24 * T)) <= 1, "PID start = break 13 + delimiter 1 + sync 10")
    true(abs(s["pid_end"] - (100000 + 34 * T)) <= 1, "header nominal 34 T (LIN L1309)")
    true(abs(slots[1]["t_brk"] - (s["pid_end"] + 14 * 3 * T + 22 * T)) <= 1, "next break: TResponse_Max(2) + 22 T")
    true(abs(end - (slots[1]["pid_end"] + 14 * 3 * T + 22 * T)) <= 1, "row end")
    # the master's pulls: break low 13 T then the sync byte 0x55: start bit and the 0 bits
    e = s["edges"]
    eq(e[0], (100000, 1), "break starts")
    true(abs(e[1][0] - (100000 + 13 * T)) <= 1 and e[1][1] == 0, "break ends after 13 T")
    true(abs(e[2][0] - (100000 + 14 * T)) <= 1 and e[2][1] == 1, "sync start bit after a 1 T delimiter")
    # L11: master 0.49 % slow, break 18, delimiter 4, 2 T between sync and PID: header 44 T_m
    r = ls.parse_row(LIN["L11-slowhdr"])
    s = ls.schedule(r, 0)[0][0]
    Tm = T / (1 - 0.0049)
    true(abs(s["pid_end"] - 44 * Tm) <= 1, "L11 header 44 T_m")
    true(44 * Tm <= 1.4 * 34 * T, "L11 header within THeader_Maximum (LIN L1329)")
    # fake break: a 0x00 byte (9 T low) then sync and PID
    s = ls.schedule(ls.parse_row("K P --pub 30:2 fb:30"), 0)[0][0]
    eq(s["edges"][0], (0, 1), "fake break low")
    true(abs(s["edges"][1][0] - 9 * T) <= 1, "9 T dominant, then the stop bit")
    true(abs(s["t_pid"] - 20 * T) <= 1, "PID after the 0x00 byte and the sync byte")


@test
def t_lin_bad_rows():
    raises(lambda: ls.parse_row("K P --pub 30:2 f:30=4A"), ValueError, "data count != N")
    raises(lambda: ls.parse_row("K P --pub 30:2 f:31=4A,55"), ValueError, "data for an ID not published")
    raises(lambda: ls.parse_row("K P --pub 30:2 m:30=4A,55"), ValueError, "master publishes the chip's ID")
    raises(lambda: ls.parse_row("K P --pub 30:2 p:30^01"), ValueError, "p: must touch only the parity bits")
    raises(lambda: ls.parse_row("K P --pub 31:8 col:31=01,23,45,67,89,AB,CD,EF@1.2"), ValueError,
           "collision on a 0 bit (0x23 bit 2 is 0)")
    raises(lambda: ls.parse_row("K P --brk 30 --pub 30:2 f:30=4A,55"), ValueError, "header > 1.4 x 34 T")
    raises(lambda: ls.parse_row("K P --mdev 5000 --pub 30:2 f:30=4A,55"), ValueError, "master deviation >= 0.5 %")
    raises(lambda: ls.parse_row("K P --baud 25000 --pub 30:2 f:30=4A,55"), ValueError, "rate above 20 kbit/s")


@test
def t_lin_sig_tokens():
    # the lin decoder's view of a frame (lin/pd.py handle_checksum), PROFILE §L7 sig
    eq(ls.sig_tokens("f", 0xF0, [0x4A, 0x55, 0x6F], False),
       ["BRK", "SYNC", "ID:30:ok", "D:4A", "D:55", "C:6F"], "good frame")
    eq(ls.sig_tokens("f", 0xF0, [0x4A, 0x55, 0x6E], False),
       ["BRK", "SYNC", "ID:30:ok", "D:4A", "D:55", "C!:6E", "E:CSUM"], "bad checksum")
    eq(ls.sig_tokens("p", 0x70, [], False), ["BRK", "SYNC", "ID:30:bad", "E:PAR"], "parity error, no response")
    eq(ls.sig_tokens("bs", 0xF0, [], False), ["BRK", "SYNC", "E:SYNC", "ID:30:ok"], "bad sync")
    eq(ls.sig_tokens("fb", 0xF0, [], False), ["ERR", "ERR"], "fake break: sync and PID in the error state")
    eq(ls.sig_tokens("f", 0xF0, [0x4A, 0x55, 0x6F], True)[:3], ["BRK", "ERR", "SYNC"],
       "after a fake break the break's 0x00 byte is one more error")
    eq(ls.sig_tokens("f", 0xF0, [0x4A], False), ["BRK", "SYNC", "ID:30:ok"], "one response byte: no data shown")
    e = ls.expect(ls.parse_row(LIN["L08-col"]))
    alts = e["tokens"][0]
    true(len(alts) >= 2, "collision frame: one alternative per abort point")
    true(["BRK", "SYNC", "ID:31:ok", "D:01", "C!:FD", "E:CSUM"] in alts, "abort right after the forced bit: 0xFD")
    true(["BRK", "SYNC", "ID:31:ok", "D:01", "C!:21", "E:CSUM"] in alts, "abort at the end of byte 1: 0x21")


# ================================================================ LIN: judge on synthetic runs
@test
def t_lin_green_all_rows():
    for k, line in LIN.items():
        cols, _, _ = lin_run(line)
        want_cols(cols, {c: "PASS" for c in LCOLS}, f"{k} green")
        eq(sorted(cols), sorted(LCOLS), f"{k} columns")


L1 = "K P --pub 30:2 f:30=4A,55"
TB = 1e9 / 19200


@test
def t_lin_response_space():
    # LIN L1156-1159: non-negative; synth knob 'space' = ns from the end of the PID stop bit to the chip's start
    want_cols(lin_run(L1, {"space": {0: 0}})[0], {"tim": "PASS", "bits": "PASS"}, "space 0")
    want_cols(lin_run(L1, {"space": {0: -25}})[0], {"tim": "FAIL"}, "space -25 ns")


@test
def t_lin_kauto():
    # project rule: first start fall <= PID start + 16 T_m, i.e. space <= 6 T
    lim = int(6 * TB)
    want_cols(lin_run(L1, {"space": {0: lim}})[0], {"kauto": "PASS", "tim": "PASS"}, "space 6 T")
    want_cols(lin_run(L1, {"space": {0: lim + 25}})[0], {"kauto": "FAIL", "tim": "PASS"}, "space 6 T + 25 ns")


@test
def t_lin_tresponse():
    # LIN L1310, L1330: (last start + 10 T) - PID end <= 1.4 x 10 x (N+1) T = 42 T for N = 2; space 0, two gaps of 6 T
    g = 6 * TB
    want_cols(lin_run(L1, {"space": {0: 0}, "gap": {(0, 1): g, (0, 2): g}})[0], {"tim": "PASS"}, "42 T")
    want_cols(lin_run(L1, {"space": {0: 0}, "gap": {(0, 1): g, (0, 2): g + 25}})[0], {"tim": "FAIL"}, "42 T + 25 ns")


@test
def t_lin_rate():
    # LIN L4679-4680 Param 2: +-1.5 % (plus 50 ns); the chip's cells scaled
    want_cols(lin_run(L1, {"scale": 1.0149})[0], {"tim": "PASS", "bits": "PASS"}, "+1.49 %")
    want_cols(lin_run(L1, {"scale": 0.9851})[0], {"tim": "PASS", "bits": "PASS"}, "-1.49 %")
    want_cols(lin_run(L1, {"scale": 1.0165})[0], {"tim": "FAIL"}, "+1.65 %")
    want_cols(lin_run(L1, {"scale": 0.9835})[0], {"tim": "FAIL"}, "-1.65 %")


@test
def t_lin_stop_bit():
    # the next start bit at least 10 T (1 - 1.5 %) - 50 ns after the previous one
    want_cols(lin_run(L1, {"gap": {(0, 1): -0.015 * 10 * TB}})[0], {"tim": "PASS"}, "stop 1.5 % short")
    want_cols(lin_run(L1, {"gap": {(0, 1): -0.015 * 10 * TB - 75}})[0], {"tim": "FAIL"}, "stop too short")
    want_cols(lin_run(L1, {"gap": {(0, 1): -0.4 * TB}})[0], {"bits": "FAIL"}, "stop bit cut into its sample window")


@test
def t_lin_bits():
    want_cols(lin_run(L1, {"flip": {(0, 0, 3)}})[0], {"bits": "FAIL", "csum": "FAIL", "sig": "FAIL"},
              "data bit 3 of byte 0 flipped")
    want_cols(lin_run(L1, {"flip": {(0, 2, 1)}})[0], {"bits": "FAIL", "csum": "FAIL"}, "checksum bit flipped")
    want_cols(lin_run(L1, {"silent": True})[0], {"bits": "FAIL", "sig": "FAIL", "rc": "PASS"}, "silent chip")
    want_cols(lin_run(L1, {"drop_last": {0}})[0], {"bits": "FAIL"}, "checksum byte missing")


@test
def t_lin_silence():
    want_cols(lin_run(LIN["L05-par"], {"answer": {0}})[0], {"bits": "FAIL", "rc": "PASS"}, "answers a parity error")
    want_cols(lin_run(LIN["L06-fbrk"], {"answer": {0}})[0], {"bits": "FAIL"}, "answers a fake break")
    want_cols(lin_run(LIN["L04-mix"], {"answer": {1}})[0], {"bits": "FAIL"}, "answers into the master's frame")
    want_cols(lin_run(L1, {"extra_pull": [(50000, 2000)]})[0], {"bits": "FAIL"}, "a pull before the first header")
    want_cols(lin_run(L1, {"extra_pull": [("pid", -20 * TB, 2000)]})[0], {"bits": "FAIL"}, "a pull in the break")
    want_cols(lin_run(L1, {"extra_pull": [("end", 2 * TB, 300)]})[0], {"bits": "FAIL"}, "a glitch after the checksum")


@test
def t_lin_collision():
    c = LIN["L08-col"]
    want_cols(lin_run(c)[0], {k: "PASS" for k in LCOLS}, "abort right after the forced bit")
    want_cols(lin_run(c, {"abort": "byte"})[0], {k: "PASS" for k in LCOLS}, "abort at the end of byte J")
    want_cols(lin_run(c, {"abort": "none"})[0], {"bits": "FAIL"}, "no abort: bytes after J")
    want_cols(lin_run(c, {"abort": "late"})[0], {"bits": "FAIL"}, "one more byte after J")
    want_cols(lin_run(c, {"rx_err_as_ok": True})[0], {"rx": "FAIL"}, "OK reported for the aborted frame")


@test
def t_lin_rx():
    want_cols(lin_run(L1, {"rx": []})[0], {"rx": "FAIL"}, "no record")
    want_cols(lin_run(L1, {"rx": [("ok", 0xB1)]})[0], {"rx": "FAIL"}, "wrong PID")
    want_cols(lin_run(L1, {"rx": [("ok", 0xF0), ("ok", 0xF0)]})[0], {"rx": "FAIL"}, "one record too many")
    want_cols(lin_run(L1, {"rx_words": [0xFFFF]})[0], {"rx": "FAIL"}, "a word of no class")
    want_cols(lin_run(LIN["L05-par"], {"rx": [("ok", 0x70), ("ok", 0xF0)]})[0], {"rx": "FAIL"},
              "a record for the parity-error header")


@test
def t_lin_hyg_rc():
    want_cols(lin_run(L1, {"finish": {"flags": 1 << 4}})[0], {"hyg": "FAIL"}, "ILL")
    want_cols(lin_run(L1, {"finish": {"flags": 1 << 3}})[0], {"hyg": "FAIL"}, "OVERRUN")
    want_cols(lin_run(L1, {"finish": {"chip_stat": 1}})[0], {"hyg": "FAIL"}, "OP_REJ")
    want_cols(lin_run(L1, {"drive1": (60000, 100)})[0], {"hyg": "FAIL"}, "the chip drives 1 on the open-drain pad")
    want_cols(lin_run(L1, {"complete": False})[0], {"rc": "FAIL"}, "run not complete")
    want_cols(lin_run(L1, {"peer_error": "x"})[0], {"rc": "FAIL"}, "peer error")
    want_cols(lin_run(L1, {"ext_shift": (3, 25)})[0], {"rc": "FAIL"}, "a master edge 25 ns off the schedule")
    want_cols(lin_run(L1, {"peer_plan": ["f:31"]})[0], {"rc": "FAIL"}, "the peer's plan is not the row's")


@test
def t_lin_sig_column():
    want_cols(lin_run(L1, {"sig_drop": "C:6F"})[0], {"sig": "FAIL", "csum": "PASS"}, "checksum annotation missing")
    want_cols(lin_run(L1, {"sig_add": ("lin", "error", "Checksum invalid")})[0], {"sig": "FAIL"}, "error row")
    want_cols(lin_run(L1, {"sig_csum": 0x6E})[0], {"csum": "FAIL", "sig": "FAIL"}, "decoded checksum wrong")


@test
def t_lin_verdict():
    eq(lj.verdict({"rc": ("PASS", []), "bits": ("FAIL", ["x"])}, "red:bits")[1], True, "red:bits as wanted")
    eq(lj.verdict({"rc": ("FAIL", ["x"]), "bits": ("FAIL", ["x"])}, "red:bits")[1], False, "rc red")
    eq(lj.verdict({"rc": ("PASS", []), "bits": ("PASS", [])}, "pass")[:2], ("PASS", True), "pass")


@test
def t_lin_sigrok_parse():
    # one sigrok-cli run (-A lin) prints no class: the parser tells the classes apart by the texts (lin/pd.py)
    lines = ["100-200 lin-1: Break condition", "300-400 lin-1: Sync", "500-600 lin-1: ID: 30 Parity: 3 (ok)",
             "700-800 lin-1: Data: 0x4A", "900-1000 lin-1: Checksum: 0x6F"]
    eq([t for t, *_ in lj.tokens(lj.sigrok_parse(lines))], ["BRK", "SYNC", "ID:30:ok", "D:4A", "C:6F"], "tokens")
    bad = ["100-200 lin-1: Break condition", "300-400 lin-1: Sync", "300-400 lin-1: Sync is not 0x55",
           "500-600 lin-1: P != 3", "500-600 lin-1: ID: 30 Parity: 1 (bad)", "700-800 lin-1: Data: 0x4A",
           "900-1000 lin-1: Checksum: 0x6E", "900-1000 lin-1: Checksum invalid", "1100-1200 lin-1: Error"]
    eq([t for t, *_ in lj.tokens(lj.sigrok_parse(bad))],
       ["BRK", "SYNC", "E:SYNC", "ID:30:bad", "E:PAR", "D:4A", "C!:6E", "E:CSUM", "ERR"], "error classes")
    raises(lambda: lj.sigrok_parse(["garbage"]), RuntimeError, "unparsable line")
    raises(lambda: lj.sigrok_parse(["1-2 lin-1: Something new"]), RuntimeError, "a text of no known class")


# ================================================================ 1-Wire: spec values
@test
def t_ow_crc():
    # DS L425-447: x^8 + x^5 + x^4 + 1, LSB first, register initialised to 0; catalogue CRC-8/MAXIM-DOW check 0xA1
    eq(os1.crc8(b"123456789"), 0xA1, "check value")
    eq(os1.crc8([0x28, 0xA5, 0x3C, 0x96, 0x0F, 0x01, 0x00]), 0x7F, "ROM CRC")
    eq(os1.crc8([0x50, 0x05, 0x4B, 0x46, 0x7F, 0xFF, 0x0C, 0x10]), 0x1C, "scratchpad CRC")
    eq(os1.crc8([0x28, 0xA5, 0x3C, 0x96, 0x0F, 0x01, 0x00, 0x7F]), 0, "the CRC shifted in leaves 0 (DS L446-447)")


@test
def t_ow_profiles():
    # DS AC table L1164-1184 (us): tSLOT 60-120, tREC >= 1, tLOW0 60-120, tLOW1 1-15, tRSTL >= 480, tRSTH >= 480
    for name in ("nom", "fast", "slow"):
        p = os1.PROFILES[name]
        true(480 <= p["rstl"] <= 960 and p["rsth"] >= 480, f"{name} reset")
        true(1 <= p["low1"] < 15 and 60 <= p["low0"] <= 120, f"{name} write lows")
        true(p["slot"] - p["low0"] >= 1, f"{name} recovery after a write 0")
        true(1 <= p["rlow"] and p["rsample"] <= 15, f"{name} read low and sample")
        true(60 + 1 <= p["slot"] <= 120 + 1000, f"{name} slot")
    eq((os1.PROFILES["nom"]["low1"], os1.PROFILES["nom"]["low0"], os1.PROFILES["nom"]["slot"]), (6, 60, 70),
       "AN126 Table 2 (AN L78-109): A 6, C 60, A+B 70")
    eq((os1.PROFILES["fast"]["low1"], os1.PROFILES["fast"]["slot"], os1.PROFILES["fast"]["rlow"]), (1, 61, 1), "fast")
    eq((os1.PROFILES["slow"]["rstl"], os1.PROFILES["slow"]["low0"]), (960, 119), "slow (tLOW0 119: the decoder calls a low of 120 us an error, onewire_link/pd.py SLOT max)")


ROM = [0x28, 0xA5, 0x3C, 0x96, 0x0F, 0x01, 0x00, 0x7F]
SP = [0x50, 0x05, 0x4B, 0x46, 0x7F, 0xFF, 0x0C, 0x10, 0x1C]


def bits_of(bs):
    return [(b >> i) & 1 for b in bs for i in range(8)]


# PROFILE §W7, by hand: the chip's bits sent in read slots (in order, all transactions), presence count, RX records
OW_EXP = {
    "W01-rom": (bits_of(ROM), 1, [("reset", None), ("byte", 0x33)]),
    "W02-skip": (bits_of(SP), 1, [("reset", None), ("byte", 0xCC), ("byte", 0xBE)]),
    "W03-match": (bits_of(SP), 1, [("reset", None), ("byte", 0x55), ("byte", 0xBE)]),
    "W04-nomatch": (bits_of(ROM), 2, [("reset", None), ("byte", 0x55), ("reset", None), ("byte", 0x33)]),
    "W05-order": (bits_of(ROM), 3, [("reset", None), ("byte", 0xBE), ("reset", None), ("reset", None),
                                    ("byte", 0x33)]),
    "W06-rstmid": (bits_of(SP[:2]) + bits_of(ROM), 2, [("reset", None), ("byte", 0xCC), ("byte", 0xBE),
                                                       ("reset", None), ("byte", 0x33)]),
    "W07-romfn": (bits_of(ROM) + bits_of(SP), 1, [("reset", None), ("byte", 0x33), ("byte", 0xBE)]),
    "W08-fast": (bits_of(SP) + bits_of(ROM), 2, [("reset", None), ("byte", 0xCC), ("byte", 0xBE), ("reset", None),
                                                 ("byte", 0x33)]),
    "W09-slow": (bits_of(SP), 1, [("reset", None), ("byte", 0x55), ("byte", 0xBE)]),
    # fix 1: as W06 with 18 read slots: scratchpad bits 0-17, then the reset comes where bit 18 (a 0) is due
    "W10-rstmid0": (bits_of(SP)[:18] + bits_of(ROM), 2, [("reset", None), ("byte", 0xCC), ("byte", 0xBE),
                                                         ("reset", None), ("byte", 0x33)]),
}


@test
def t_ow_rows_expect():
    eq(sorted(OW), sorted(OW_EXP), "rows of lists/onewire.txt")
    for k, line in OW.items():
        e = os1.expect(os1.parse_row(line))
        sent = [s["bit"] for s in e["slots"] if s["kind"] == "r" and s["send"]]
        eq(sent, OW_EXP[k][0], f"{k} bits the chip sends")
        eq(sum(1 for s in e["slots"] if s["kind"] == "rst"), OW_EXP[k][1], f"{k} resets")
        eq(e["rx"], OW_EXP[k][2], f"{k} RX records")
    # W04: after the mismatching Match ROM no read slot carries a chip bit until the reset
    e = os1.expect(os1.parse_row(OW["W04-nomatch"]))
    first_rst2 = [i for i, s in enumerate(e["slots"]) if s["kind"] == "rst"][1]
    true(not any(s.get("send") for s in e["slots"][:first_rst2]), "W04 silent before the second reset")
    eq([ls.parse_row(x)["gl"] for x in LIN.values()].count(True) + [os1.parse_row(x)["gl"] for x in OW.values()]
       .count(True), 2, "one gate-level row per protocol")


@test
def t_ow_schedule():
    r = os1.parse_row("K P rst w:33 r:2")
    sl, end = os1.schedule(r, 100000)
    eq(sl[0]["kind"], "rst", "reset first")
    eq((sl[0]["t_fall"], sl[0]["t_rise"]), (100000, 580000), "reset low 480 us")
    eq(sl[1]["t_fall"], 580000 + 481000, "first slot 481 us after the release")
    eq(sl[1]["kind"], "w1", "0x33 bit 0 = 1")
    eq(sl[1]["t_rise"] - sl[1]["t_fall"], 6000, "write 1 low 6 us")
    eq(sl[3]["kind"], "w0", "0x33 bit 2 = 0")
    eq(sl[3]["t_rise"] - sl[3]["t_fall"], 60000, "write 0 low 60 us")
    eq(sl[2]["t_fall"] - sl[1]["t_fall"], 70000, "slot 70 us")
    eq(sl[9]["kind"], "r", "read slot after the byte")
    eq(sl[9]["t_rise"] - sl[9]["t_fall"], 6000, "read low 6 us")
    eq(end, sl[10]["t_fall"] + 70000, "end after the last slot")
    raises(lambda: os1.parse_row("K P --tim turbo rst"), ValueError, "unknown profile")
    raises(lambda: os1.parse_row("K P --rom 28A53C960F010000 rst"), ValueError, "ROM with a wrong CRC")


@test
def t_ow_sig_texts():
    e = os1.expect(os1.parse_row(OW["W01-rom"]))
    eq(e["texts"], ["Reset/presence: true", "ROM command: 0x33 'Read ROM'", "ROM: 0x7f00010f963ca528"], "W01")
    e = os1.expect(os1.parse_row(OW["W05-order"]))
    eq(e["texts"][:4], ["Reset/presence: true", "ROM command: 0xbe 'unrecognized'", "ROM error data: 0xff",
                        "ROM error data: 0xff"], "W05 BE as ROM command")
    e = os1.expect(os1.parse_row(OW["W02-skip"]))
    eq(e["texts"][1:4], ["ROM command: 0xcc 'Skip ROM'", "Data: 0xbe", "Data: 0x50"], "W02")


# ================================================================ 1-Wire: judge on synthetic runs
@test
def t_ow_green_all_rows():
    for k, line in OW.items():
        cols, _, _ = ow_run(line)
        want_cols(cols, {c: "PASS" for c in OCOLS}, f"{k} green")
        eq(sorted(cols), sorted(OCOLS), f"{k} columns")


W1 = "K P rst w:33 r:64"


@test
def t_ow_presence():
    # DS L874-876, tPDHIGH 15-60 us, tPDLOW 60-240 us
    want_cols(ow_run(W1, {"pd_high": 15000})[0], {"tim": "PASS"}, "presence after 15 us")
    want_cols(ow_run(W1, {"pd_high": 14975})[0], {"tim": "FAIL"}, "presence after 14.975 us")
    want_cols(ow_run(W1, {"pd_high": 60000 - 25})[0], {"tim": "PASS"}, "presence after 59.975 us")
    want_cols(ow_run(W1, {"pd_high": 60025})[0], {"tim": "FAIL"}, "presence after 60.025 us")
    want_cols(ow_run(W1, {"pd_low": 60000})[0], {"tim": "PASS"}, "presence 60 us")
    want_cols(ow_run(W1, {"pd_low": 59975})[0], {"tim": "FAIL"}, "presence 59.975 us")
    want_cols(ow_run(W1, {"pd_low": 240000})[0], {"tim": "PASS"}, "presence 240 us")
    want_cols(ow_run(W1, {"pd_low": 240025})[0], {"tim": "FAIL"}, "presence 240.025 us")
    want_cols(ow_run(W1, {"no_presence": {0}})[0], {"bits": "FAIL"}, "no presence")


@test
def t_ow_read0():
    # DS L967-986: pull before the master releases, valid 15 us after the fall, released by 60 us
    want_cols(ow_run(W1, {"r0_start": 6000 - 25})[0], {"tim": "PASS"}, "pull 25 ns before the release")
    want_cols(ow_run(W1, {"r0_start": 6000})[0], {"tim": "FAIL"}, "pull at the release (the bus rises)")
    want_cols(ow_run(W1, {"r0_end": 15000})[0], {"tim": "PASS"}, "held to 15 us")
    want_cols(ow_run(W1, {"r0_end": 14975})[0], {"tim": "FAIL"}, "released at 14.975 us")
    want_cols(ow_run(W1, {"r0_end": 60000})[0], {"tim": "PASS"}, "released at 60 us")
    want_cols(ow_run(W1, {"r0_end": 60025})[0], {"tim": "FAIL"}, "released at 60.025 us")


@test
def t_ow_bits():
    want_cols(ow_run(W1, {"flip_bit": {3}})[0], {"bits": "FAIL", "sig": "FAIL", "crc": "FAIL"}, "ROM bit 3 flipped")
    want_cols(ow_run(W1, {"flip_bit": {60}})[0], {"bits": "FAIL", "crc": "FAIL"}, "CRC bit flipped")
    want_cols(ow_run(W1, {"silent": True})[0], {"bits": "FAIL", "sig": "FAIL", "rc": "PASS"}, "silent chip")
    want_cols(ow_run(W1, {"write_pull": {2}})[0], {"bits": "FAIL"}, "a pull in a write slot")
    want_cols(ow_run(W1, {"extra_pull": [(50000, 5000)]})[0], {"bits": "FAIL"}, "a pull before the first reset")
    want_cols(ow_run(OW["W04-nomatch"], {"answer_after_mismatch": True})[0], {"bits": "FAIL"},
              "answers after a mismatching Match ROM")
    want_cols(ow_run(OW["W05-order"], {"answer_after_mismatch": True})[0], {"bits": "FAIL"},
              "answers 0xBE without a ROM command")
    want_cols(ow_run(OW["W06-rstmid"], {"resume_after_reset": True})[0], {"bits": "FAIL"},
              "sends the rest of the scratchpad after the reset")


@test
def t_ow_rx_hyg_rc():
    want_cols(ow_run(W1, {"rx": [("reset", None)]})[0], {"rx": "FAIL"}, "ROM command missing")
    want_cols(ow_run(W1, {"rx": [("byte", 0x33)]})[0], {"rx": "FAIL"}, "RST missing")
    want_cols(ow_run(OW["W04-nomatch"], {"rx": [("reset", None), ("byte", 0x55), ("byte", 0xBE), ("reset", None),
                                                ("byte", 0x33)]})[0], {"rx": "FAIL"}, "BE recorded after a mismatch")
    want_cols(ow_run(W1, {"rx_words": [0xFFFF]})[0], {"rx": "FAIL"}, "a word of no class")
    want_cols(ow_run(W1, {"finish": {"hif_err": 2}})[0], {"hyg": "FAIL"}, "HIF_ERR")
    want_cols(ow_run(W1, {"drive1": (700000, 100)})[0], {"hyg": "FAIL"}, "drives 1")
    want_cols(ow_run(W1, {"complete": False})[0], {"rc": "FAIL"}, "not complete")
    want_cols(ow_run(W1, {"ext_shift": (2, 25)})[0], {"rc": "FAIL"}, "a master edge off the schedule")


@test
def t_ow_sig_crc_columns():
    want_cols(ow_run(W1, {"sig_text": {2: "ROM: 0x7f00010f963ca529"}})[0], {"sig": "FAIL", "crc": "FAIL"},
              "decoded ROM differs, CRC wrong")
    want_cols(ow_run(W1, {"sig_add": ("onewire_link", "warnings", "Slot too short")})[0], {"sig": "FAIL"},
              "a warning row")
    rows = oj.sigrok_parse(["5-9 onewire_network-1: Reset/presence: true", "7-8 onewire_link-1: Slot too short"])
    eq([(r[2], r[3], r[4]) for r in rows], [("onewire_network", "text", "Reset/presence: true"),
                                            ("onewire_link", "warnings", "Slot too short")], "parse")
    raises(lambda: oj.sigrok_parse(["5-9 uart-1: 0x55"]), RuntimeError, "a line of another decoder")


@test
def t_silent_every_row_red():
    # the silent stub firmware (lists/stub-*.txt): every functional row red in bits with rc green (want red:bits)
    for k, line in LIN.items():
        cols, _, _ = lin_run(line, {"silent": True, "rx": []})
        want_cols(cols, {"bits": "FAIL", "rc": "PASS"}, f"{k} silent")
        eq(lj.verdict(cols, "red:bits")[:2], ("FAIL", True), f"{k} silent: {colours(cols)}")
    for k, line in OW.items():
        cols, _, _ = ow_run(line, {"silent": True, "rx": []})
        want_cols(cols, {"bits": "FAIL", "rc": "PASS"}, f"{k} silent")
        eq(oj.verdict(cols, "red:bits")[:2], ("FAIL", True), f"{k} silent: {colours(cols)}")


# ================================================================ 1-Wire: a reset that cuts a transmission (fix 1)
# PROFILE §W5 "Reset low" and "Read cut by a reset" (blind round finding F1, docs/plans/w11/blind-c1/STATUS.txt).
# From the data sheet: the master may reset at any time while the chip sends (DS L600-604, L663); a read slot and a
# reset both begin with the master pulling the bus low (DS L862-865, L872-873, L974-976); "After the master initiates
# the read time slot, the DS18B20 will begin transmitting a 1 or 0" and releases a 0 "by the end of the time slot" (DS
# L976-979), the data valid for 15 us after the fall (DS L984). So a chip with a 0 to send may answer the fall that
# turns out to be a reset with one read-0 pull, judged as a read 0 of the row's profile: start before a read slot's
# master would release (6 / 1 / 10 us for nom / fast / slow), release 15-60 us after the fall. Nothing else may be
# pulled under a reset low; the presence pulse answers the rising edge (DS L874-876).
# Slots of WB, by hand: 0 the first reset, 1-16 the bits of 0xCC 0xBE, 17-34 eighteen read slots (scratchpad bits
# 0-17), 35 the second reset, 36-43 0x33, 44-51 eight read slots. Scratchpad byte 2 = 0x4B = 0100 1011: bits 16 and 17
# are 1, bit 18 is 0: WB's reset cuts the read where a 0 is due, W06's (16 read slots, its reset is slot 33) where a
# 1 is due.
WB = "K P rst w:CC,BE r:18 rst w:33 r:8"
WB_RST = 35
OGREEN = {c: "PASS" for c in OCOLS}


def rst_pull(line, slot, pulls, more=None):
    k = {"rst_pulls": {slot: pulls}}
    k.update(more or {})
    return ow_run(line, k)[0]


@test
def t_ow_cut_expect():
    # the slave model's pending bit at each reset: None when the chip is not sending
    def cuts(line):
        e = os1.expect(os1.parse_row(line))
        return [s["cut"] for s in e["slots"] if s["kind"] == "rst"]
    eq(cuts(WB), [None, 0], "WB: the second reset comes where scratchpad bit 18 (0) is due")
    eq(cuts(OW["W06-rstmid"]), [None, 1], "W06: bit 16 (1) is due")
    eq(cuts(OW["W10-rstmid0"]), [None, 0], "W10: bit 18 (0) is due")
    eq(cuts("K P rst w:CC,BE r:17 rst"), [None, 1], "bit 17 (1) is due")
    eq(cuts("K P rst w:CC,BE rst"), [None, 0], "Read Scratchpad, no bit read yet: bit 0 of 0x50 (0) is due")
    eq(cuts("K P rst w:33 r:3 rst"), [None, 1], "Read ROM cut where bit 3 of 0x28 (1) is due")
    eq(cuts("K P rst w:33 r:4 rst"), [None, 0], "Read ROM cut where bit 4 of 0x28 (0) is due")
    eq(cuts("K P rst w:33 r:64 rst"), [None, None], "the whole ROM was read: the chip listens for a function command")
    eq(cuts("K P rst w:CC,BE r:72 rst"), [None, None], "the whole scratchpad was read")
    eq(cuts(OW["W05-order"]), [None, None, None], "W05: the chip waits for a reset, then has just been reset")
    eq(cuts(OW["W04-nomatch"]), [None, None], "W04: the chip waits for a reset")
    eq(cuts("K P rst w:CC rst"), [None, None], "the chip listens for a function command")


@test
def t_ow_cut_read0_green():
    # the tester's row shape: the chip answers the reset's fall like a read slot's (synth default 0.5-30 us)
    want_cols(ow_run(WB)[0], OGREEN, "read-0 answer to the reset's fall")
    want_cols(ow_run(WB, {"no_cut_pull": True})[0], OGREEN, "no pull under the reset (nothing asks for one)")
    want_cols(rst_pull(WB, WB_RST, [(0, 30000)]), OGREEN, "pull at the fall itself")
    want_cols(rst_pull(WB, WB_RST, [(6000 - 25, 30000)]), OGREEN, "start 25 ns before a read slot's release (6 us)")
    want_cols(rst_pull(WB, WB_RST, [(100, 15000)]), OGREEN, "released at 15 us")
    want_cols(rst_pull(WB, WB_RST, [(100, 60000)]), OGREEN, "released at 60 us")
    f, s = WB.replace("K P", "K P --tim fast"), WB.replace("K P", "K P --tim slow")
    want_cols(ow_run(f)[0], OGREEN, "fast profile")
    want_cols(rst_pull(f, WB_RST, [(1000 - 25, 30000)]), OGREEN, "fast: start 25 ns before 1 us")
    want_cols(rst_pull(s, WB_RST, [(10000 - 25, 30000)]), OGREEN, "slow: start 25 ns before 10 us")
    want_cols(ow_run("K P rst w:33 r:4 rst w:CC,BE r:72")[0], OGREEN, "Read ROM cut at a 0 bit")
    want_cols(ow_run("K P rst w:CC,BE rst w:33 r:64")[0], OGREEN, "Read Scratchpad cut before its first bit (a 0)")
    want_cols(ow_run("K P rst w:CC,BE r:18 idle:300 rst w:33 r:8")[0], OGREEN, "idle bus before the cutting reset")
    cols, info, _ = ow_run(WB)
    t = (sy.S_R + os1.FIRST_RESET_CYCLES) * 25 + (480 + 481) * 1000 + 34 * 70000   # the second reset's fall, by hand
    eq(info.get("cut_read0_ns"), [[t + 500, t + 30000]], "the verdict records the answer it accepted")


@test
def t_ow_cut_read0_late():
    # the answer must start before a read slot's master would release: later it is no answer to the fall
    want_cols(rst_pull(WB, WB_RST, [(6000, 36000)]), {"bits": "FAIL", "rc": "PASS"}, "nom: start at 6 us")
    want_cols(rst_pull(WB, WB_RST, [(200000, 230000)]), {"bits": "FAIL", "rc": "PASS"}, "a pull 200 us into the reset")
    want_cols(rst_pull(WB.replace("K P", "K P --tim fast"), WB_RST, [(1000, 31000)]), {"bits": "FAIL", "rc": "PASS"},
              "fast: start at 1 us")
    want_cols(rst_pull(WB.replace("K P", "K P --tim slow"), WB_RST, [(10000, 40000)]), {"bits": "FAIL", "rc": "PASS"},
              "slow: start at 10 us")


@test
def t_ow_cut_read0_length():
    # a read-0 pull: released by the end of a minimum slot (60 us), the data held 15 us (the bounds of t_ow_read0)
    want_cols(rst_pull(WB, WB_RST, [(100, 60025)]), {"tim": "FAIL", "rc": "PASS"}, "released at 60.025 us")
    want_cols(rst_pull(WB, WB_RST, [(100, 240000)]), {"tim": "FAIL", "rc": "PASS"}, "a 240 us pull from the fall")
    want_cols(rst_pull(WB, WB_RST, [(100, 480000)]), {"tim": "FAIL", "rc": "PASS"}, "held for the whole reset low")
    want_cols(rst_pull(WB, WB_RST, [(100, 14975)]), {"tim": "FAIL", "rc": "PASS"}, "released at 14.975 us")


@test
def t_ow_cut_read0_two_pulls():
    want_cols(rst_pull(WB, WB_RST, [(100, 30000), (40000, 70000)]), {"bits": "FAIL", "rc": "PASS"}, "a second pull")
    want_cols(rst_pull(WB, WB_RST, [(100, 2000), (3000, 30000)]), {"bits": "FAIL", "rc": "PASS"},
              "two pulls, both begun before 6 us")
    want_cols(rst_pull(WB, WB_RST, [(100, 30000), (400000, 430000)]), {"bits": "FAIL", "rc": "PASS"},
              "the answer and a late pull")


@test
def t_ow_rst_pull_without_read():
    # a pull under a reset that does not cut a transmission at a 0 bit: the same pull that is legal in WB
    p = [(100, 30000)]
    bad = {"bits": "FAIL", "rc": "PASS"}
    want_cols(rst_pull(WB, 0, p), bad, "under the first reset")
    want_cols(rst_pull(OW["W06-rstmid"], 33, p), bad, "W06: the bit due is 1")
    want_cols(rst_pull("K P rst w:CC,BE r:17 rst w:33 r:8", 34, p), bad, "the bit due (17) is 1")
    want_cols(rst_pull(OW["W05-order"], 25, p), bad, "W05: the chip waits for a reset (0xBE without a ROM command)")
    want_cols(rst_pull(OW["W05-order"], 26, p), bad, "W05: a reset right after a reset")
    want_cols(rst_pull(OW["W04-nomatch"], 153, p), bad, "W04: the chip waits for a reset (mismatching Match ROM)")
    want_cols(rst_pull("K P rst w:33 r:64 rst w:33 r:8", 73, p), bad, "the whole ROM was read")
    want_cols(rst_pull("K P rst w:CC,BE r:72 rst w:33 r:8", 89, p), bad, "the whole scratchpad was read")
    want_cols(rst_pull("K P rst w:CC rst w:33 r:8", 9, p), bad, "the chip listens for a function command")
    want_cols(rst_pull("K P rst w:CC,BE r:18 rst rst w:33 r:8", 36, p), bad, "the reset after the cutting reset")


@test
def t_ow_presence_inside_reset():
    # the presence pulse answers the rising edge (DS L874-876): none may begin while the master holds the reset
    early = [(480000 - 50000, 480000 + 70000)]          # begins 50 us before the release, 120 us long
    bad = {"bits": "FAIL", "rc": "PASS"}
    want_cols(rst_pull(WB, 0, early, {"no_presence": {0}}), bad, "first reset: presence begun inside the low")
    want_cols(rst_pull(WB, WB_RST, early, {"no_presence": {WB_RST}}), bad, "cutting reset: presence begun inside")
    want_cols(rst_pull(WB, WB_RST, [(100, 30000)] + early, {"no_presence": {WB_RST}}), bad,
              "cutting reset: the read-0 answer, then a presence begun inside the low")
    want_cols(rst_pull(WB, WB_RST, [(100, 120100)]), {"tim": "FAIL", "rc": "PASS"},
              "a pull of presence length (120 us) at the reset's fall, then the true presence")
    want_cols(rst_pull(WB, WB_RST, [(480000 - 25, 480000 + 120000)], {"no_presence": {WB_RST}}), bad,
              "presence begun 25 ns before the release")


FIXTURES = os.path.join(HERE, "fixtures")


def fixture_run(name, edit=None):
    """a real run kept as a fixture (fixtures/mkfixture.py): the line pad's change lists, the result fields, the
    plan's rx_format and the decoder rows of the run; edit(pulls, t) -> the chip's pulls [(start, end)] rewritten"""
    import json
    import vcd1
    fx = json.load(open(os.path.join(FIXTURES, name)))
    line = {k: [tuple(x) for x in v] for k, v in fx["line"].items()}
    true(line["uio_out_1"] == [(0, 0)], "fixture: the chip never drives 1 (its pulls are the oe intervals)")
    if edit is not None:
        ch = line["uio_oe_1"]
        pulls = [(ch[k][0], ch[k + 1][0]) for k in range(1, len(ch) - 1, 2)]
        line["uio_oe_1"] = sy.to_changes(edit(pulls), 1)
    r = os1.parse_row(fx["row"])
    cols, info = oj.judge(vcd1.Wave(line, fx["end_ns"]), r, fx["result"], {"rx_format": fx["rx_format"]},
                          [tuple(x) for x in fx["sigrok"]])
    return cols, info


# the tester's run: START cycle 16370, so the second reset falls at (16370 + 2000) x 25 + 961,000 + 34 x 70,000 ns
G_RST2 = 3800250
G_PULL = (3800350, 3830375)                 # the finding's pull: 100 ns after that fall, 30.125 us long


@test
def t_ow_tester_wb2_green():
    # blind round F1: the tester's good run WB2-rstmid (case G-E-WB2) must be green; G-E-WB2c = that pull removed
    cols, info = fixture_run("G-E-WB2.json")
    want_cols(cols, OGREEN, "G-E-WB2 (the frozen firmware's run, as the tester's dump has it)")
    eq(info.get("cut_read0_ns"), [list(G_PULL)], "the accepted answer is the finding's pull")
    cols, _ = fixture_run("G-E-WB2.json", lambda p: [x for x in p if x != G_PULL])
    want_cols(cols, OGREEN, "G-E-WB2c (the pull under the reset removed)")
    eq(len(fixture_run("G-E-WB2.json", lambda p: p)[1]["starts_ns"]), 21, "edit hook: 20 answers and the cut read 0")


@test
def t_ow_tester_wb2_still_red():
    # the same real run with that one pull made wrong: each stays red
    def moved(new):
        return lambda p: [x for x in p if x != G_PULL] + new
    bad = {"bits": "FAIL", "rc": "PASS"}
    want_cols(fixture_run("G-E-WB2.json", moved([(G_RST2 + 6000, G_RST2 + 36000)]))[0], bad, "starts at 6 us")
    want_cols(fixture_run("G-E-WB2.json", moved([(G_PULL[0], G_RST2 + 60025)]))[0], {"tim": "FAIL", "rc": "PASS"},
              "released at 60.025 us")
    want_cols(fixture_run("G-E-WB2.json", moved([G_PULL, (G_RST2 + 100000, G_RST2 + 130000)]))[0], bad,
              "a second pull under the reset")
    want_cols(fixture_run("G-E-WB2.json", moved([G_PULL, (459250 + 100, 459250 + 30125)]))[0], bad,
              "the same pull under the first reset as well")
    want_cols(fixture_run("G-E-WB2.json", lambda p: [x for x in p if x[0] != 4310375] +
                          [(G_RST2 + 430000, G_RST2 + 580000)])[0], bad,
              "the second presence begun 50 us before the release")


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
    print(f"TC-C1-OFFLINE SUMMARY pass={npass} fail={nfail}")
    return 0 if nfail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
