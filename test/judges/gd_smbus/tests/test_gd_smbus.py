#!/usr/bin/env python3
"""Offline tests of the W11-J SMBus+PEC judge (test/judges/gd_smbus/; PROFILE: docs/plans/w11/judge-smbus/PROFILE.md).
Expected values are written here from SMBus 3.3.1 (docs/plans/w11/judge-smbus/raw/smbus-3.3.1-excerpt-judge.txt) and
the CRC catalogue line (raw/crc-catalogue.txt), not from the implementation. Calibration pairs sit at the thresholds
of PROFILE §6 (red one 25-ns cycle past the bound, green at it).
One PASS/FAIL line per test, then "GD-SMBUS-OFFLINE SUMMARY pass=N fail=M"; exit 1 on any failure.
  GD_SMBUS_IMPL=DIR   import the judge modules from DIR (default: test/judges/gd_smbus); tests/stubs = the red run
Standard library only; run locally through tools/hostguard/hostguard.sh python3 -I."""
import os
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)
REPO = os.path.abspath(os.path.join(PKG, "..", "..", ".."))
IMPL = os.path.abspath(os.environ.get("GD_SMBUS_IMPL", PKG))
sys.path.insert(0, IMPL)
sys.path.insert(1, os.path.join(REPO, "test", "judges"))
import smbus_spec as sp  # noqa: E402
import smbus_bus as sb  # noqa: E402
import smbus_judge as sj  # noqa: E402
import smbus_synth as sy  # noqa: E402
import abdiff  # noqa: E402

ROWS = os.path.join(REPO, "docs", "plans", "w11", "judge-smbus", "lists", "smbus.txt")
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


def rows():
    out = {}
    for line in open(ROWS):
        t = line.split("#", 1)[0].strip()
        if t:
            r = sp.parse_row(t)
            out[r["key"]] = r
    return out


def row(line):
    return sp.parse_row(line)


def cols_of(line, knobs=None):
    """judge columns of a synthetic run of row line with the synthetic target's knobs"""
    r = row(line)
    s = sy.synth(r, knobs or {})
    cols, info = sj.judge(s["pw"], r, s["result"], s["plan"], s["rows"])
    return cols, info, s


def red(cols, col, what=""):
    true(cols[col][0] == "FAIL", f"{what}: column {col} not red: {cols[col]}")


def green(cols, col=None, what=""):
    names = [col] if col else list(cols)
    for c in names:
        true(cols[c][0] == "PASS", f"{what}: column {c} red: {cols[c][1][:3]}")


# ---------------------------------------------------------------- PEC (SMBus §6.4, L2077-2097; catalogue CRC-8/SMBUS)
def longdiv(data):
    """remainder of M(x)·x^8 divided by C(x) = x^8 + x^2 + x + 1 (0x107), bits MSB first: written here independently
    of smbus_spec (polynomial long division on one integer)"""
    m = 0
    for b in data:
        m = (m << 8) | b
    m <<= 8
    for i in range(8 * len(data) + 7, 7, -1):
        if m >> i & 1:
            m ^= 0x107 << (i - 8)
    return m


@test
def t_crc_check():
    eq(sp.crc8(b"123456789"), 0xF4, "catalogue check value CRC-8/SMBUS")


@test
def t_crc_worked_example():
    eq(longdiv([0x54, 0x21, 0x5A]), 0xB5, "hand long division (PROFILE §4)")
    eq(sp.crc8([0x54, 0x21, 0x5A]), 0xB5, "Write Byte 0x2A cmd 0x21 data 0x5A")
    eq(sp.crc8([0x54, 0x21, 0x5A, 0xB5]), 0, "residue with the PEC appended")


@test
def t_crc_examples():
    for msg, pec in (([0x54, 0x10, 0x96], 0x33), ([0x54, 0xA2, 0x34, 0x12], 0xE9), ([0x54, 0x23, 0x55, 0xC3], 0x50),
                     ([0x54, 0xA4, 0x55, 0x78, 0x56], 0x99)):
        eq(sp.crc8(msg), pec, f"{msg}")
        eq(longdiv(msg), pec, f"long division {msg}")
    for n in range(0, 256, 17):
        eq(sp.crc8([n, 0xFF - n, 0x3C]), longdiv([n, 0xFF - n, 0x3C]), f"sweep {n}")


@test
def t_command_size():
    eq([sp.is_word(c) for c in (0x00, 0x7F, 0x80, 0xFF, 0x21, 0xA2)], [False, False, True, True, False, True],
       "c[7] selects word (PROFILE §1)")


# ---------------------------------------------------------------- rows and expectations (PROFILE §3, §5, §9)
@test
def t_parse_row():
    r = row("R05 R05p wb:2A:21:5A:pec^80 idle:20000 rb:2A:23=C3 --addr 2A --want red:seq")
    eq(r["key"], "R05")
    eq(r["plan"], "R05p")
    eq(r["addr"], 0x2A)
    eq(r["want"], "red:seq")
    eq(r["ab"], None)
    eq(r["ref_target"], False)
    eq([t["kind"] for t in r["txns"]], ["wb", "idle", "rb"])
    eq((r["txns"][0]["addr"], r["txns"][0]["cmd"], r["txns"][0]["data"], r["txns"][0]["pec_xor"]),
       (0x2A, 0x21, [0x5A], 0x80))
    eq(r["txns"][1]["ns"], 20000)
    eq(r["txns"][2]["data"], [0xC3])
    raises(lambda: row("K P wb:2A:A1:5A"), what="byte write with a word command")
    raises(lambda: row("K P ww:2A:21:5A:00"), what="word write with a byte command")
    raises(lambda: row("K P rb:2A:23=C3,00"), what="byte read with two data bytes")
    raises(lambda: row("K P wb:80:21:5A"), what="address over 7 bits")
    raises(lambda: row("K P xx:2A"), what="unknown transaction")
    raises(lambda: row("K P rb:2A:23=C3 --ab B"), what="ab B needs exactly one write")
    raises(lambda: row("K P wb:2A:21:5A --want maybe"), what="bad want")


@test
def t_rowlist():
    rs = rows()
    eq(sorted(rs), sorted(["R01-wb", "R02-ww", "R03-rb", "R04-rw", "R05-wbbad", "R06-wwbad", "R07-addr", "R08-addr5b",
                           "R09-mix", "ab-a", "ab-b", "R10-rcv", "R11-rcvnp", "R12-wbnp", "R13-wwnp", "R14-rbnp",
                           "R15-rwnp", "R16-srw", "R17-mixnp"]), "row keys (r1 R01-R09, ab; r2 R10-R17)")
    eq(rs["ab-a"]["plan"], rs["ab-b"]["plan"], "the A/B pair shares one plan")
    eq((rs["ab-a"]["ab"], rs["ab-b"]["ab"]), ("A", "B"))
    eq(rs["R08-addr5b"]["addr"], 0x5B)
    true(all(r["want"] == "pass" for r in rs.values()), "every row wants pass")


EXP_TOKENS = {
    "R01-wb": "S AW:2A A DW:21 A DW:5A A DW:B5 A P",
    "R03-rb": "S AW:2A A DW:23 A Sr AR:2A A DR:C3 A DR:50 N P",
    "R04-rw": "S AW:2A A DW:A4 A Sr AR:2A A DR:78 A DR:56 A DR:99 N P",
    "R05-wbbad": "S AW:2A A DW:21 A DW:5A A DW:35 N P S AW:2A A DW:21 A DW:5A A DW:B5 A P",
    "R07-addr": "S AW:2B N P S AW:2A A DW:21 A DW:5A A DW:B5 A P",
    "ab-a": "S AW:2A A DW:10 A DW:96 A DW:33 A P",
    "ab-b": "S AW:2A A DW:10 A DW:96 A DW:32 N P",
    # r2, from SMBus 3.3.1 Fig. 23-26, 29, 31 and PROFILE r2 §3, §3.2; PECs by hand long division (t_crc_r2)
    "R10-rcv": "S AR:2A A DR:C3 A DR:0A N P",
    "R11-rcvnp": "S AR:2A A DR:3C N P",
    "R12-wbnp": "S AW:2A A DW:21 A DW:5A A P",
    "R13-wwnp": "S AW:2A A DW:A2 A DW:34 A DW:12 A P",
    "R14-rbnp": "S AW:2A A DW:23 A Sr AR:2A A DR:C3 N P",
    "R15-rwnp": "S AW:2A A DW:A4 A Sr AR:2A A DR:78 A DR:56 N P",
    "R16-srw": "S AW:2A A DW:21 A Sr AW:2A A P S AW:2A A DW:21 A DW:5A A DW:B5 A P",
    "R17-mixnp": "S AW:2A A DW:07 A DW:00 A P S AR:2A A DR:5A A DR:CC N P S AR:2B N P "
                 "S AW:2A A DW:A5 A DW:00 A DW:FF A DW:DF A P S AW:2A A DW:06 A Sr AR:2A A DR:FF N P "
                 "S AR:2A A DR:A5 N P",
}
EXP_RX = {
    "R01-wb": "21 5A OK", "R02-ww": "A2 34 12 OK", "R03-rb": "23 OK", "R04-rw": "A4 OK",
    "R05-wbbad": "21 5A BAD 21 5A OK", "R06-wwbad": "A2 34 12 BAD", "R07-addr": "21 5A OK",
    "R08-addr5b": "A2 34 12 OK", "R09-mix": "A5 00 FF OK 85 OK 06 OK 07 00 OK", "ab-a": "10 96 OK", "ab-b": "10 96 BAD",
    # r2 (PROFILE r2 §5): Receive Byte gives only the end record; a write without PEC ends OK; R16: the records of
    # the write after Sr are not judged (rx_gap 0), the Write Byte after it is
    "R10-rcv": "OK", "R11-rcvnp": "OK", "R12-wbnp": "21 5A OK", "R13-wwnp": "A2 34 12 OK", "R14-rbnp": "23 OK",
    "R15-rwnp": "A4 OK", "R16-srw": "21 5A OK", "R17-mixnp": "07 00 OK OK A5 00 FF OK 06 OK OK",
}
EXP_RX_GAP = {"R16-srw": 0}


def rx_text(recs):
    return " ".join(f"{r[1]:02X}" if r[0] == "B" else r[0] for r in recs)


@test
def t_expect_tokens():
    rs = rows()
    for k, want in EXP_TOKENS.items():
        eq(" ".join(sp.expect(rs[k])["tokens"]), want, k)


@test
def t_expect_rx():
    rs = rows()
    for k, want in EXP_RX.items():
        eq(rx_text(sp.expect(rs[k])["rx"]), want, k)
        eq(sp.expect(rs[k]).get("rx_gap"), EXP_RX_GAP.get(k), f"{k} rx_gap")


@test
def t_expect_chip_bits():
    rs = rows()
    m = sp.expect(rs["R01-wb"])["msgs"][0]
    eq(m["chip_bits"], [[0] * 8 + [1] + [0] * 8 + [1] + [0] * 8 + [1] + [0] * 8 + [1]], "R01: ACK at every 9th clock")
    m = sp.expect(rs["R03-rb"])["msgs"][0]
    seg2 = [0] * 8 + [1] + [0, 0, 1, 1, 1, 1, 0, 0] + [0] + [1, 0, 1, 0, 1, 1, 1, 1] + [0]
    eq(m["chip_bits"], [[0] * 8 + [1] + [0] * 8 + [1], seg2], "R03: data C3 and PEC 50 driven as pulls on 0 bits")
    m = sp.expect(rs["R07-addr"])["msgs"][0]
    eq(m["chip_bits"], [[0] * 9], "R07: other address, the chip stays released, the peer stops")
    eq(sp.expect(rs["ab-b"])["msgs"][0]["chip_bits"][0][-1], 0, "ab-b: NACK on the bad PEC")


@test
def t_r1_unchanged():
    # every r1 row's expectation and peer bytes as the r1 implementation (06a875152) gave them (tests/r1-expect.json)
    import json
    fx = json.load(open(os.path.join(HERE, "r1-expect.json")))["rows"]
    rs = rows()
    eq(len(fx), 11, "r1 rows in the fixture")
    for k, f in fx.items():
        r = rs[k]
        eq(r["line"], f["line"], f"{k} row line unchanged")
        e = sp.expect(r)
        eq(e["tokens"], f["tokens"], f"{k} tokens")
        eq([list(x) for x in e["rx"]], f["rx"], f"{k} rx")
        eq(e.get("rx_gap"), None, f"{k} rx_gap")
        eq([m["chip_bits"] for m in e["msgs"]], f["chip_bits"], f"{k} chip bits")
        eq([m["master"] for m in sp.messages(r)], f["master"], f"{k} peer bytes")
        eq([m.get("read", []) for m in sp.messages(r)], f["read"], f"{k} read bytes")


@test
def t_parse_r2():
    r = row("K P wb:2A:21:5A:nopec ww:2A:A2:34:12:nopec rb:2A:23=C3:nopec rw:2A:A4=78,56:nopec rcv:2A=C3 "
            "rcv:2A=3C:nopec srw:2A:21")
    eq([t["kind"] for t in r["txns"]], ["wb", "ww", "rb", "rw", "rcv", "rcv", "srw"])
    eq([t["has_pec"] for t in r["txns"]], [False, False, False, False, True, False, None], "PEC present per message")
    eq((r["txns"][4]["addr"], r["txns"][4]["data"]), (0x2A, [0xC3]))
    eq((r["txns"][6]["addr"], r["txns"][6]["cmd"]), (0x2A, 0x21))
    eq(row("K P wb:2A:21:5A")["txns"][0]["has_pec"], True, "r1 syntax: with PEC")
    raises(lambda: row("K P wb:2A:21:5A:pec^80:nopec"), what="a PEC XOR without a PEC")
    raises(lambda: row("K P wb:2A:21:5A:nopec:pec^80"), what="a PEC XOR without a PEC (other order)")
    raises(lambda: row("K P rcv:2A=C3,00"), what="Receive Byte returns one byte")
    raises(lambda: row("K P rcv:2A"), what="Receive Byte needs its data byte")
    raises(lambda: row("K P rcv:2A=C3:pec"), what="unknown flag")
    raises(lambda: row("K P srw:2A:21:5A"), what="srw has no data bytes")
    raises(lambda: row("K P srw:2A:21:nopec"), what="srw has no PEC flag")
    raises(lambda: row("K P srw:2A:21 srw:2A:22"), what="at most one srw per row")
    raises(lambda: row("K P wb:2A:10:96:nopec --ab B"), what="the A/B write has a PEC")


@test
def t_crc_r2():
    for msg, pec in (([0x55, 0xC3], 0x0A), ([0x55, 0x5A], 0xCC), ([0x54, 0xA5, 0x00, 0xFF], 0xDF)):
        eq(longdiv(msg), pec, f"long division {msg}")
        eq(sp.crc8(msg), pec, f"{msg}")


@test
def t_messages_r2():
    m = sp.messages(row("K P rcv:2A=C3"))[0]
    eq((m["master"], m["read"], m["segs"]), ([0x55], [0xC3, 0x0A], [{"send": [0x55], "read": 2}]), "rcv with PEC")
    m = sp.messages(row("K P rcv:2A=3C:nopec"))[0]
    eq((m["master"], m["read"], m["segs"]), ([0x55], [0x3C], [{"send": [0x55], "read": 1}]), "rcv without PEC")
    m = sp.messages(row("K P wb:2A:21:5A:nopec"))[0]
    eq((m["master"], m["segs"]), ([0x54, 0x21, 0x5A], [{"send": [0x54, 0x21, 0x5A], "read": 0}]), "wb no PEC")
    m = sp.messages(row("K P rb:2A:23=C3:nopec"))[0]
    eq((m["master"], m["read"], m["segs"]), ([0x54, 0x23, 0x55], [0xC3],
       [{"send": [0x54, 0x23], "read": 0}, {"send": [0x55], "read": 1}]), "rb no PEC")
    m = sp.messages(row("K P srw:2A:21"))[0]
    eq((m["master"], m["segs"]), ([0x54, 0x21, 0x54], [{"send": [0x54, 0x21], "read": 0},
                                                       {"send": [0x54], "read": 0}]), "srw")
    m = sp.messages(row("K P wb:2A:21:5A"))[0]
    eq(m["segs"], [{"send": [0x54, 0x21, 0x5A, 0xB5], "read": 0}], "r1 wb: one segment with the PEC")


@test
def t_expect_chip_bits_r2():
    rs = rows()
    inv = lambda b: [1 - ((b >> (7 - i)) & 1) for i in range(8)]   # noqa: E731
    m = sp.expect(rs["R10-rcv"])["msgs"][0]
    eq(m["chip_bits"], [[0] * 8 + [1] + inv(0xC3) + [0] + inv(0x0A) + [0]], "R10: ACK, data C3, PEC 0A")
    m = sp.expect(rs["R11-rcvnp"])["msgs"][0]
    eq(m["chip_bits"], [[0] * 8 + [1] + inv(0x3C) + [0]], "R11: ACK, data 3C, then released")
    m = sp.expect(rs["R14-rbnp"])["msgs"][0]
    eq(m["chip_bits"], [[0] * 8 + [1] + [0] * 8 + [1], [0] * 8 + [1] + inv(0xC3) + [0]], "R14")
    m = sp.expect(rs["R16-srw"])["msgs"][0]
    eq(m["chip_bits"], [[0] * 8 + [1] + [0] * 8 + [1], [0] * 8 + [1]], "R16: the address after Sr is ACKed")
    m = sp.expect(rs["R17-mixnp"])["msgs"][2]
    eq(m["chip_bits"], [[0] * 9], "R17: Receive Byte to 0x2B, the chip stays released")


@test
def t_ab_master_bytes():
    rs = rows()
    a = sp.messages(rs["ab-a"])[0]["master"]
    b = sp.messages(rs["ab-b"])[0]["master"]
    eq(a, [0x54, 0x10, 0x96, 0x33], "A sends the right PEC")
    eq(b, [0x54, 0x10, 0x96, 0x32], "B: PEC bit 0 flipped")
    diff = [(i, j) for i, (x, y) in enumerate(zip(a, b)) for j in range(8) if (x ^ y) >> j & 1]
    eq(diff, [(3, 0)], "exactly one bit differs: PEC bit 0")


# ---------------------------------------------------------------- the whole judge on spec-correct synthetic runs
@test
def t_green_all_rows():
    rs = rows()
    eq(len(rs), 19, "rows of lists/smbus.txt (r1 11, r2 8)")
    for k, r in rs.items():
        eq(len(sp.expect(r)["msgs"]), sum(1 for t in r["txns"] if t["kind"] != "idle"), f"{k} messages")
        s = sy.synth(r, {})
        cols, info = sj.judge(s["pw"], r, s["result"], s["plan"], s["rows"])
        for c, (v, f) in cols.items():
            true(v == "PASS", f"{k} column {c}: {f[:3]}")
        eq(sj.verdict(cols, "pass")[0:2], ("PASS", True), k)


@test
def t_info_bit_rate_and_starts():
    cols, info, s = cols_of("K P wb:2A:21:5A idle:20000 rb:2A:23=C3")
    eq(info["nominal_bit_ns"], 10000, "decoded nominal bit time (receipt rule (3))")
    eq(info["starts_ns"], s["info"]["starts_ns"], "message start times (receipt rule (5))")
    eq(len(info["starts_ns"]), 2)
    eq(info["srs_ns"], s["info"]["srs_ns"])


# ---------------------------------------------------------------- calibration pairs (PROFILE §6), synthetic
ACK0 = (0, 0, 0, 8)          # message 0, segment 0, byte 0 (address), clock 8 = its ACK


@test
def t_cal_ack_late():
    cols, _, _ = cols_of("K P wb:2A:21:5A", {"clock": {ACK0: {"delay": 4450}}})
    green(cols, "tim", "ACK valid 4450 ns after the fall")
    cols, _, _ = cols_of("K P wb:2A:21:5A", {"clock": {ACK0: {"delay": 4475}}})
    red(cols, "tim", "ACK valid 4475 ns after the fall (one cycle past tLOW,MIN - tSU:DAT)")


@test
def t_cal_setup_stretched():
    # the chip stretches the ACK's low period to 6000 ns and sets the ACK 250 ns / 225 ns before its release
    st = {"stretch": (1000, 6000)}
    cols, _, _ = cols_of("K P wb:2A:21:5A", {"clock": {ACK0: dict(st, delay=5750)}})
    green(cols, "tim", "ACK 250 ns before the chip's release")
    cols, _, _ = cols_of("K P wb:2A:21:5A", {"clock": {ACK0: dict(st, delay=5775)}})
    red(cols, "tim", "ACK 225 ns before the chip's release")


@test
def t_cal_hold():
    cols, _, _ = cols_of("K P wb:2A:21:5A", {"clock": {ACK0: {"delay": 300}}})
    green(cols, "tim", "ACK pull 300 ns after the fall")
    cols, _, _ = cols_of("K P wb:2A:21:5A", {"clock": {ACK0: {"delay": 275}}})
    red(cols, "tim", "ACK pull 275 ns after the fall")
    # the release after the ACK is the change of the next clock (cmd bit 7)
    cols, _, _ = cols_of("K P wb:2A:21:5A", {"clock": {(0, 0, 1, 0): {"delay": 275}}})
    red(cols, "tim", "ACK release 275 ns after the 9th fall")


@test
def t_cal_change_while_high():
    cols, _, _ = cols_of("K P wb:2A:21:5A", {"clock": {ACK0: {"high_toggle": 2000}}})
    red(cols, "tim", "the chip changes SMBDAT while SMBCLK is high")


@test
def t_cal_nack_where_ack_due():
    cols, _, _ = cols_of("K P wb:2A:21:5A", {"clock": {(0, 0, 1, 8): {"flip": True}}})
    red(cols, "bits", "NACK on the command byte")
    red(cols, "seq", "NACK on the command byte")
    green(cols, "rc", "harness")
    cols, _, _ = cols_of("K P wb:2A:21:5A", {"clock": {ACK0: {"flip": True}}})
    red(cols, "bits", "NACK on the own address")


@test
def t_cal_pec_one_bit_wrong():
    cols, _, _ = cols_of("K P rb:2A:23=C3", {"read_pec_xor": 0x01})
    red(cols, "pec", "read PEC 0x51 instead of 0x50")
    cols, _, _ = cols_of("K P rb:2A:23=C3", {"read_pec_xor": 0x80})
    red(cols, "pec", "read PEC 0xD0 instead of 0x50")
    cols, _, _ = cols_of("K P rw:2A:A4=78,56", {})
    green(cols, "pec")


@test
def t_cal_bad_pec_acked():
    # the peer sends a wrong PEC and the chip ACKs it: the PEC check and the expected bits are red
    cols, _, _ = cols_of("K P wb:2A:21:5A:pec^01", {"clock": {(0, 0, 3, 8): {"flip": True}}})
    red(cols, "pec", "ACK on a wrong PEC")
    red(cols, "bits", "ACK on a wrong PEC")
    cols, _, _ = cols_of("K P wb:2A:21:5A:pec^01", {})
    green(cols, None, "NACK on a wrong PEC is the expected answer")


@test
def t_cal_stretch_start():
    cols, _, _ = cols_of("K P wb:2A:21:5A", {"clock": {ACK0: {"stretch": (4450, 6000), "delay": 1000}}})
    green(cols, "tim", "stretch from 4450 ns after the fall")
    cols, _, _ = cols_of("K P wb:2A:21:5A", {"clock": {ACK0: {"stretch": (4475, 6000), "delay": 1000}}})
    red(cols, "tim", "stretch from 4475 ns after the fall")
    cols, _, _ = cols_of("K P wb:2A:21:5A", {"scl_pull_high": (0, 0, 2, 3, 1000)})
    red(cols, "tim", "the chip pulls SMBCLK during a high phase")


@test
def t_cal_text():
    # tLOW:TEXT 25 ms per message: two stretches of 12.5 ms beyond the peer's 5300 ns low time
    ext = 12_500_000
    k = {"clock": {(0, 0, 1, 3): {"stretch": (1000, 5300 + ext)}, (0, 0, 2, 3): {"stretch": (1000, 5300 + ext)}}}
    cols, _, _ = cols_of("K P wb:2A:21:5A", k)
    green(cols, "tim", "25 ms of extension")
    k["clock"][(0, 0, 2, 3)] = {"stretch": (1000, 5300 + ext + 25)}
    cols, _, _ = cols_of("K P wb:2A:21:5A", k)
    red(cols, "tim", "25 ms + 25 ns of extension")


@test
def t_cal_idle_drive():
    cols, _, s = cols_of("K P wb:2A:21:5A idle:50000 wb:2A:21:5A", {"idle_pull": (0, 10000, 3000)})
    red(cols, "bits", "the chip pulls SMBDAT on the free bus between messages")
    cols, _, s = cols_of("K P wb:2A:21:5A", {"idle_pull": (-1, 10000, 3000)})
    red(cols, "bits", "the chip pulls SMBDAT before the first START")


@test
def t_cal_silent_chip():
    cols, _, _ = cols_of("K P wb:2A:21:5A", {"silent": True})
    red(cols, "seq")
    red(cols, "bits")
    red(cols, "rx")
    green(cols, "rc")
    eq(sj.verdict(cols, "red:seq")[0:2], ("FAIL", True), "the stub rows' want")


# ---------------------------------------------------------------- payload, hygiene, harness
FMT = {"byte": {"mask": 0xFF00, "match": 0x0000, "shift": 0}, "end_ok": {"mask": 0xFFFF, "match": 0x8000},
       "end_bad": {"mask": 0xFFFF, "match": 0x8001}}


@test
def t_cal_release_before_stop():
    # PROFILE r2 §3: from the last clock's fall to the Sr / STOP the chip starts no SMBDAT pull
    for line in ("K P rb:2A:23=C3:nopec", "K P rcv:2A=3C:nopec", "K P wb:2A:21:5A", "K P wb:2B:21:5A wb:2A:21:5A"):
        cols, _, _ = cols_of(line)
        green(cols, None, f"{line}: the spec target releases")
    cols, _, _ = cols_of("K P rb:2A:23=C3:nopec", {"after_last_pull": (0, 1, 300, 25)})
    red(cols, "bits", "a 25-ns pull 300 ns after the peer's NACK (Read Byte without PEC)")
    cols, _, _ = cols_of("K P rcv:2A=3C:nopec", {"after_last_pull": (0, 0, 300, 25)})
    red(cols, "bits", "a 25-ns pull after the peer's NACK (Receive Byte without PEC)")
    cols, _, _ = cols_of("K P rcv:2A=3C:nopec", {"after_last_pull": (0, 0, 0, 25)})
    red(cols, "bits", "a 25-ns pull starting at the fall of the NACK clock itself")
    cols, _, _ = cols_of("K P rcv:2A=3C:nopec", {"after_last_pull": (0, 0, 5275, 25)})
    red(cols, "bits", "a 25-ns pull ending at the rise before the STOP")
    cols, _, _ = cols_of("K P wb:2B:21:5A wb:2A:21:5A", {"after_last_pull": (0, 0, 1000, 25)})
    red(cols, "bits", "a pull after the chip's own NACK of another address")
    cols, _, _ = cols_of("K P wb:2A:21:5A", {"after_last_pull": (0, 0, 2000, 25)})
    red(cols, "bits", "a second pull after the release of the PEC's ACK")
    cols, _, _ = cols_of("K P rb:2A:23=C3", {"after_last_pull": (0, 0, 2000, 25)})
    red(cols, "bits", "a pull before the repeated START")
    cols, _, _ = cols_of("K P wb:2A:21:5A", {"chip_delay": 300})
    green(cols, None, "the release of the PEC's ACK 300 ns after the last fall is a change, not a pull")


@test
def t_cal_rcv():
    cols, _, _ = cols_of("K P rcv:2A=C3", {"clock": {ACK0: {"flip": True}}})
    red(cols, "bits", "Receive Byte: own address NACKed")
    red(cols, "seq", "Receive Byte: own address NACKed")
    green(cols, "rc")
    cols, _, _ = cols_of("K P rcv:2A=C3", {"read_pec_xor": 0x01})
    red(cols, "pec", "Receive Byte PEC 0x0B instead of 0x0A")
    cols, _, _ = cols_of("K P rcv:2A=C3", {"read_pec_xor": 0x80})
    red(cols, "pec", "Receive Byte PEC 0x8A instead of 0x0A")
    cols, _, _ = cols_of("K P rcv:2A=C3", {})
    green(cols, None, "Receive Byte with PEC")


@test
def t_cal_nopec():
    cols, _, _ = cols_of("K P wb:2A:21:5A:nopec", {"rx_words": [0x21, 0x5A, 0x8001]})
    red(cols, "rx", "a write without PEC reported BAD")
    cols, _, _ = cols_of("K P wb:2A:21:5A:nopec", {"clock": {(0, 0, 2, 8): {"flip": True}}})
    red(cols, "bits", "the last data byte of a write without PEC NACKed")
    cols, _, _ = cols_of("K P rw:2A:A4=78,56:nopec", {"clock": {(0, 1, 2, 3): {"flip": True}}})
    red(cols, "bits", "a data bit of a read without PEC wrong")
    red(cols, "seq", "a data bit of a read without PEC wrong")


@test
def t_cal_srw():
    line = "K P srw:2A:21 wb:2A:21:5A"
    cols, _, _ = cols_of(line, {"clock": {(0, 1, 0, 8): {"flip": True}}})
    red(cols, "bits", "the address after Sr NACKed")
    red(cols, "seq", "the address after Sr NACKed")
    cols, _, _ = cols_of(line, {"rx_words": [0x21, 0x8000, 0x21, 0x5A, 0x8000]})
    green(cols, "rx", "records of the write after Sr are not judged")
    cols, _, _ = cols_of(line, {"rx_words": [0x21, 0x5A, 0x8001]})
    red(cols, "rx", "the judged Write Byte after it ends BAD")
    cols, _, _ = cols_of(line, {"rx_words": [0x5A, 0x8000]})
    red(cols, "rx", "a record of the judged message missing")
    cols, _, _ = cols_of(line, {"rx_words": [0x7777, 0x21, 0x5A, 0x8000]})
    red(cols, "rx", "a word of no rx_format class, also in the part not judged")
    line2 = "K P wb:2A:07:00 srw:2A:21 wb:2A:21:5A"
    cols, _, _ = cols_of(line2, {"rx_words": [0x07, 0x00, 0x8000, 0x8001, 0x21, 0x5A, 0x8000]})
    green(cols, "rx", "records before and after the write after Sr judged, between not")
    cols, _, _ = cols_of(line2, {"rx_words": [0x07, 0x00, 0x8001, 0x21, 0x5A, 0x8000]})
    red(cols, "rx", "the message before it ends BAD")
    cols, _, _ = cols_of(line2, {"rx_words": [0x07, 0x00, 0x8000]})
    red(cols, "rx", "prefix and suffix may not overlap")


@test
def t_rx_decode():
    recs, f = sj.rx_decode([0x0021, 0x005A, 0x8000, 0x8001], FMT)
    eq(f, [])
    eq(rx_text(recs), "21 5A OK BAD")
    recs, f = sj.rx_decode([0x1234], FMT)
    true(f, "a word of no class is a finding")
    fmt2 = dict(FMT, end_ok={"mask": 0x0000, "match": 0x0000})
    recs, f = sj.rx_decode([0x0021], fmt2)
    true(f, "a word of two classes is a finding")
    fmt3 = {"byte": {"mask": 0x8000, "match": 0x0000, "shift": 4}, "end_ok": {"mask": 0xC000, "match": 0x8000},
            "end_bad": {"mask": 0xC000, "match": 0xC000}}
    recs, f = sj.rx_decode([0x0A50, 0x8123, 0xC000], fmt3)
    eq((rx_text(recs), f), ("A5 OK BAD", []), "shift and masks")
    raises(lambda: sj.rx_decode([0], {"byte": FMT["byte"]}), what="rx_format without end classes")


@test
def t_rx_column():
    base = "K P wb:2A:21:5A"
    cols, _, _ = cols_of(base, {"rx_words": [0x0021, 0x005A, 0x8001]})
    red(cols, "rx", "BAD where OK is due")
    cols, _, _ = cols_of(base, {"rx_words": [0x0021, 0x005A]})
    red(cols, "rx", "end record missing")
    cols, _, _ = cols_of(base, {"rx_words": [0x0021, 0x005A, 0x00B5, 0x8000]})
    red(cols, "rx", "PEC byte reported")
    cols, _, _ = cols_of(base, {"rx_words": [0x0021, 0x005A, 0x8000]})
    green(cols, "rx")


@test
def t_hyg():
    base = "K P wb:2A:21:5A"
    for fin, what in (({"flags": 1 << 4}, "ILL"), ({"flags": 1 << 3}, "OVERRUN"), ({"chip_stat": 1}, "OP_REJ"),
                      ({"hif_err": 1}, "HIF_ERR")):
        cols, _, _ = cols_of(base, {"finish": fin})
        red(cols, "hyg", what)
    cols, _, _ = cols_of(base, {"padmon": ["t=1ps contention: the chip drives 1 push-pull on open-drain pad uio[3]"]})
    red(cols, "hyg", "pad contention")
    cols, _, _ = cols_of(base, {"finish": {"flags": (1 << 2) | 1}})
    green(cols, "hyg", "UNDERRUN and TOUT are not judged")


@test
def t_rc_harness():
    base = "K P wb:2A:21:5A"
    cols, _, _ = cols_of(base, {"complete": False})
    red(cols, "rc", "host not complete")
    cols, _, _ = cols_of(base, {"peer_error": "Timeout"})
    red(cols, "rc", "peer error")
    cols, _, _ = cols_of(base, {"master": {"low": 4675}})
    red(cols, "rc", "peer tLOW 4675 ns < 4.7 us (Table 2)")
    cols, _, _ = cols_of("K P wb:2A:21:5A wb:2A:21:5A", {"master": {"buf": 4675}})
    red(cols, "rc", "peer tBUF 4675 ns")
    cols, _, _ = cols_of(base, {"peer_plan": [[0x54, 0x21, 0x5A, 0xB4]]})
    red(cols, "rc", "the peer's plan is not the row's")
    cols, _, _ = cols_of("K P wb:2A:21:5A wb:2A:21:5A", {"master": {"buf": 4700}})
    green(cols, "rc", "peer tBUF 4700 ns")


@test
def t_verdict():
    p = {"rc": ("PASS", []), "seq": ("PASS", []), "bits": ("FAIL", ["x"])}
    eq(sj.verdict(p, "pass"), ("FAIL", False, ["bits"]))
    eq(sj.verdict(p, "red:bits"), ("FAIL", True, ["bits"]))
    eq(sj.verdict(p, "red:seq"), ("FAIL", False, ["bits"]))
    q = dict(p, rc=("FAIL", ["y"]))
    eq(sj.verdict(q, "red:bits"), ("FAIL", False, ["bits", "rc"]), "red:J needs rc green")
    raises(lambda: sj.verdict({"seq": ("PASS", [])}, "pass"), what="no rc column")


@test
def t_sigrok_parse():
    rows_ = sj.sigrok_parse({
        "start": ["100-200 i2c-1: Start"], "repeat-start": [], "stop": ["900-950 i2c-1: Stop"],
        "address-write": ["300-380 i2c-1: Address write: 2A", "300-380 i2c-1: Write"],
        "address-read": [], "data-write": ["400-480 i2c-1: Data write: 21"], "data-read": [],
        "ack": ["390-399 i2c-1: ACK", "490-499 i2c-1: ACK"], "nack": [], "warnings": []})
    toks, warn = sj.tokens(rows_)
    eq([t for t, _ in toks], ["S", "AW:2A", "A", "DW:21", "A", "P"])
    eq(warn, [])
    raises(lambda: sj.sigrok_parse({"start": ["garbage"]}), RuntimeError)
    rows_ = sj.sigrok_parse({"warnings": ["5-6 i2c-1: Warning: odd"]})
    eq(len(sj.tokens(rows_)[1]), 1, "a warning row")


# ---------------------------------------------------------------- A/B stimulus difference (receipt rule (2))
@test
def t_judge_vcd_end():
    # sigrok's VCD input makes samples only up to the last timestamp of the file: the judge VCD must carry the run's
    # end time after the last change, or the last STOP is never decoded (build-machine run 2026-12-21, cal step)
    s = sy.synth(row("K P wb:2A:21:5A"), {})
    bw = sb.view(s["pw"])
    text = sj.judge_vcd_text(bw)
    stamps = [int(x[1:]) for x in text.splitlines() if x.startswith("#")]
    eq(stamps[-1], s["pw"].end_time, "the last timestamp is the run end")
    true(stamps[-2] < stamps[-1], "the end comes after the last change")
    true(stamps[-2] == s["info"]["stops_ns"][-1], "the last change is the last STOP")
    names = [x.split()[4] for x in text.splitlines() if x.startswith("$var")]
    true({"i2c_scl", "i2c_sda"} <= set(names), "sigrok channel names")


@test
def t_abdiff():
    rs = rows()
    a = sy.synth(rs["ab-a"], {})
    b = sy.synth(rs["ab-b"], {})
    d = abdiff.diff(a["pw"], b["pw"], a["result"]["peer"]["plan"], b["result"]["peer"]["plan"])
    eq(d["plan_bits"], [(0, 3, 0)], "planned stimulus: message 0, byte 3 (PEC), bit 0")
    eq([(x["pad"], x["t0"]) for x in d["before_r"]], [("uio_in_3", d["E"])], "one SMBDAT interval before R")
    true(d["E"] < d["R"], "E < R")
    eq(d["verdict"], "ok")
    # a B that also changes another bit is caught
    b2 = sy.synth(row("K P wb:2A:10:97 --ab B"), {})
    d2 = abdiff.diff(a["pw"], b2["pw"], a["result"]["peer"]["plan"], b2["result"]["peer"]["plan"])
    eq(d2["verdict"], "wrong", "two planned bits differ")


@test
def t_abdiff_silent_chip():
    # the bench's stimulus check (bench-side reference target, silent chip): the chip's drives equal in A and B, the
    # bus levels differ by the declared bit only. Here: B with the target's PEC answer flipped back to ACK.
    rs = rows()
    a = sy.synth(rs["ab-a"], {})
    b = sy.synth(rs["ab-b"], {"clock": {(0, 0, 3, 8): {"flip": True}}})
    pa, pb = a["result"]["peer"]["plan"], b["result"]["peer"]["plan"]
    d = abdiff.diff(a["pw"], b["pw"], pa, pb, silent_chip=True)
    eq(d["R"], None, "no chip drive difference")
    eq([(x["pad"], x["t0"]) for x in d["before_r"]], [("uio_in_3", d["E"])], "one SMBDAT interval")
    eq(d["verdict"], "ok", "silent chip, one bit")
    eq(abdiff.diff(a["pw"], b["pw"], pa, pb)["verdict"], "wrong", "without --silent-chip a reaction is due")
    # a chip that reacts is wrong in the silent-chip check
    b3 = sy.synth(rs["ab-b"], {})
    eq(abdiff.diff(a["pw"], b3["pw"], pa, b3["result"]["peer"]["plan"], silent_chip=True)["verdict"], "wrong",
       "the chip reacts")
    # a chip pull at a data bit of the PEC (a chip drive difference) is wrong too
    b4 = sy.synth(rs["ab-b"], {"clock": {(0, 0, 3, 8): {"flip": True}, (0, 0, 3, 3): {"flip": True}}})
    eq(abdiff.diff(a["pw"], b4["pw"], pa, b4["result"]["peer"]["plan"], silent_chip=True)["verdict"], "wrong",
       "a chip pull at a PEC data bit")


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
    print(f"GD-SMBUS-OFFLINE SUMMARY pass={npass} fail={nfail}")
    return 0 if nfail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
