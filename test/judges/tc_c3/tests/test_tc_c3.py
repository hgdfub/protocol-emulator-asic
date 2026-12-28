#!/usr/bin/env python3
"""Offline tests of the W11-JUDGE-C3 judges (test/judges/tc_c3/; PROFILE: docs/plans/w11/judge-c3/PROFILE.md).
Expected values are written here from the specifications (Bosch CAN 2.0 Part A, raw/can20-excerpt.txt; Worldsemi
WS2812B, raw/ws2812b-excerpt.txt; the sigrok 0.5.3 decoder sources, raw/sigrok-can-ws281x-0.5.3.txt), not from the
implementation: the CRC is a polynomial long division on integers here (CAN L117-L130) against the implementation's
shift register (CAN L131-L142), the stuffing is a string scan here. Calibration pairs sit at the thresholds of
PROFILE 2.5 / 3.4: green at the bound, red 2 ns past it (PROFILE 1: 1 ns of measuring tolerance on every bound).
One PASS/FAIL line per test, then "TC-C3-OFFLINE SUMMARY pass=N fail=M"; exit 1 on any failure.
  TC_C3_IMPL=DIR   import the judge modules from DIR (default: test/judges/tc_c3); tests/stubs = the red run
Standard library only; run locally through tools/hostguard/hostguard.sh python3 -I."""
import json
import os
import sys
import tempfile
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)
REPO = os.path.abspath(os.path.join(PKG, "..", "..", ".."))
IMPL = os.path.abspath(os.environ.get("TC_C3_IMPL", PKG))
sys.path.insert(0, IMPL)
sys.path.insert(1, os.path.join(REPO, "test", "judges"))
sys.path.insert(2, os.path.join(REPO, "test", "host"))
import c3util as cu  # noqa: E402
import can_spec as cs  # noqa: E402
import can_bus as cb  # noqa: E402
import can_judge as cj  # noqa: E402
import can_synth as csy  # noqa: E402
import ws_spec as ws  # noqa: E402
import ws_bus as wb  # noqa: E402
import ws_judge as wj  # noqa: E402
import ws_synth as wsy  # noqa: E402

LISTS = os.path.join(REPO, "docs", "plans", "w11", "judge-c3", "lists")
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


def rows(name, spec):
    out = {}
    for line in open(os.path.join(LISTS, name)):
        t = line.split("#", 1)[0].strip()
        if t:
            r = spec.parse_row(t)
            out[r["key"]] = r
    return out


def fails(cols):
    return sorted(c for c, v in cols.items() if v[0] == "FAIL")


# ================================================================ CAN: reference arithmetic of the tests
def ref_bits(ident, data):
    """SOF, ID-10..0, RTR, r1, r0, DLC3..0, data MSB first (CAN L50-L108) as a string"""
    return "0" + format(ident, "011b") + "000" + format(len(data), "04b") + "".join(format(b, "08b") for b in data)


def ref_crc(bitstr):
    """remainder of bitstr * x^15 divided by x^15+x^14+x^10+x^8+x^7+x^4+x^3+1 (CAN L117-L130), integer long division"""
    g = 0xC599
    v = int(bitstr, 2) << 15
    for sh in range(v.bit_length() - 16, -1, -1):
        if v >> (sh + 15) & 1:
            v ^= g << sh
    return v


def ref_stuff(bitstr):
    """after five equal bits of the stream sent so far, a bit of the other value (CAN L261-L266); marks: 's' = stuff"""
    out, marks = "", ""
    for c in bitstr:
        out += c
        marks += "."
        if len(out) >= 5 and out[-5:] in ("00000", "11111"):
            out += "1" if c == "0" else "0"
            marks += "s"
    return out, marks


def ref_frame(ident, data):
    b = ref_bits(ident, data)
    crc = ref_crc(b)
    wire, marks = ref_stuff(b + format(crc, "015b"))
    return b, crc, wire, marks


FRAMES = [(0x123, [0xDE, 0xAD, 0xBE, 0xEF]), (0x456, [0x01]), (0x001, []), (0x7EF, [1, 2, 3, 4, 5, 6, 7, 8]),
          (0x2AA, [0x55]), (0x000, [0] * 8), (0x01F, [0xFF] * 8), (0x2E9, [0xA0]), (0x64C, [0x35, 0x0D, 0x43, 0x9E]),
          (0x555, [0xF0, 0xF0, 0xF8, 0x3E]), (0x322, [0xA5]), (0x100, [0x11, 0x22, 0x33, 0x44, 0x55, 0x66, 0x77, 0x88])]


@test
def t_can_crc_catalogue():
    # CRC-15/CAN of the catalogue of parametrised CRC algorithms: check value 0x059E for the ASCII bytes "123456789"
    bits = "".join(format(c, "08b") for c in b"123456789")
    eq(ref_crc(bits), 0x059E, "the tests' own long division")
    eq(cs.crc15([int(c) for c in bits]), 0x059E, "crc15 of '123456789'")


@test
def t_can_crc_frames():
    for ident, data in FRAMES:
        b = ref_bits(ident, data)
        eq(cs.crc15([int(c) for c in b]), ref_crc(b), f"crc15 of {ident:03X}")
    eq(cs.crc15([0] * 30), 0, "all-zero message")


@test
def t_can_body_bits_hand():
    # 0x123 = 001 0010 0011; two bytes DE AD; DLC 0010
    want = "0" + "00100100011" + "0" + "0" + "0" + "0010" + "11011110" + "10101101"
    eq("".join(map(str, cs.body_bits(0x123, [0xDE, 0xAD]))), want, "body bits of 123:DEAD")
    eq(len(cs.body_bits(0x7EF, [0] * 8)), 19 + 64, "length with 8 bytes")
    eq("".join(map(str, cs.body_bits(0x001, []))), "0" + "00000000001" + "000" + "0000", "body bits without data")


@test
def t_can_stuff_hand():
    w, s = cs.stuff([0, 0, 0, 0, 0, 1, 1, 1, 1, 0])
    eq(w, [0, 0, 0, 0, 0, 1, 1, 1, 1, 1, 0, 0], "the stuff bit counts in the next run")
    eq(s, [False] * 5 + [True] + [False] * 4 + [True, False], "stuff marks")
    w, s = cs.stuff([1, 0, 1, 0, 0, 0, 0])
    eq((w, any(s)), ([1, 0, 1, 0, 0, 0, 0], False), "four equal bits: no stuff bit")
    w, s = cs.stuff([1, 1, 1, 1, 1])
    eq((w, s), ([1, 1, 1, 1, 1, 0], [False] * 5 + [True]), "a stuff bit after the last bit when five are equal")
    w, s = cs.stuff([0] * 15)
    eq(sum(s), 3, "15 zeros: three stuff bits")


@test
def t_can_frame_against_reference():
    for ident, data in FRAMES:
        b, crc, wire, marks = ref_frame(ident, data)
        f = cs.frame(ident, data)
        eq(f["crc"], crc, f"{ident:03X} crc")
        eq("".join(map(str, f["wire"])), wire, f"{ident:03X} wire bits")
        eq("".join("s" if x else "." for x in f["is_stuff"]), marks, f"{ident:03X} stuff marks")
        eq((f["id"], f["dlc"], f["data"]), (ident, len(data), data), "fields")


@test
def t_can_frame_special_cases():
    f = cs.frame(0x000, [0] * 8)
    # 15 zeros (SOF, ID, RTR, r1, r0): 3 stuff bits; DLC 1000; then 64 data zeros and the CRC: by the reference
    eq(sum(f["is_stuff"]), ref_frame(0x000, [0] * 8)[3].count("s"), "stuff bits of the all-zero frame")
    true(sum(f["is_stuff"]) >= 16, "at least 3 + 13 stuff bits in the all-zero frame")
    f = cs.frame(0x64C, [0x35, 0x0D, 0x43, 0x9E])
    eq(f["crc"] & 0x1F, 0, "64C:350D439E: the last five CRC bits are 0 (row C04)")
    eq((f["is_stuff"][-1], f["wire"][-1]), (True, 1), "a recessive stuff bit after the last CRC bit")
    f = cs.frame(0x2E9, [0xA0])
    b, crc, wire, marks = ref_frame(0x2E9, [0xA0])
    # the stuff bit right after the last data bit: mark 's' directly behind the 27th body bit
    pos, n = None, 0
    for i, m in enumerate(marks):
        if m == ".":
            n += 1
            if n == 27:
                pos = i
    eq(marks[pos + 1], "s", "2E9:A0: stuff bit right after the last data bit (row C03)")
    eq(f["is_stuff"][pos + 1], True, "2E9:A0: the same in the implementation")


@test
def t_can_parse_row():
    r = cs.parse_row("C05-nak can500 f:123:DEADBEEF:nak f:123:DEADBEEF")
    eq((r["key"], r["plan"], r["rate"], r["bit"], r["tq"], r["want"]), ("C05-nak", "can500", 500, 2000, 125, "pass"),
       "row head")
    eq([(f["id"], f["data"], f["ack"], f["eflag"], f["q"]) for f in r["frames"]],
       [(0x123, [0xDE, 0xAD, 0xBE, 0xEF], "nak", False, False), (0x123, [0xDE, 0xAD, 0xBE, 0xEF], "ack", False, False)],
       "frames")
    r = cs.parse_row("X can1000 f:001: f:456:01:nak:eflag f:7EF:0102:q:late --rate 1000 --want red:seq --ab B")
    eq((r["rate"], r["bit"], r["tq"], r["want"], r["ab"]), (1000, 1000, 125, "red:seq", "B"), "options")
    eq([(f["data"], f["ack"], f["eflag"], f["q"]) for f in r["frames"]],
       [([], "ack", False, False), ([1], "nak", True, False), ([1, 2], "late", False, True)], "frame options")
    r = cs.parse_row("Y can125 f:555:AA55:glitch --rate 125 --crc host")
    eq((r["bit"], r["tq"], r["crc_host"], r["frames"][0]["ack"]), (8000, 500, True, "glitch"), "125 kbit/s, --crc host")
    for bad in ("K can500", "K can500 f:7F0:00", "K can500 f:800:00", "K can500 f:123:0", "K can500 f:123:" + "00" * 9,
                "K can500 f:123:00:eflag", "K can500 f:123:00:q", "K can500 f:123:00:nak:late", "K can500 f:123:00:foo",
                "K can500 f:123:00 --rate 250", "K can500 g:123:00", "K can500 f:12:00", "K can500 f:123:00 --bogus"):
        raises(lambda b=bad: cs.parse_row(b), ValueError, bad)


@test
def t_can_expect():
    r = cs.parse_row("K can500 f:123:DEADBEEF:nak f:456:01 f:2AA:55:glitch f:001::late f:100:11:nak:eflag")
    e = cs.expect(r)
    eq(e["rx"], ["nak", "ok", "nak", "ok", "nak"], "records: OK when acknowledged, NAK when not")
    eq([f["acked"] for f in e["frames"]], [False, True, False, True, False], "who is acknowledged")
    eq([f["dom"] for f in e["frames"]], [6, 0, 6, 0, 7], "dominant bits of the error flag on the bus (CAN L184; 7 with eflag)")
    w = len(ref_frame(0x123, [0xDE, 0xAD, 0xBE, 0xEF])[2])
    # stuffed frame + CRC delimiter + ACK slot + flag 6 + error delimiter 8 + intermission 3
    eq(e["frames"][0]["len"], w + 2 + 6 + 8 + 3, "length of an unacknowledged sequence in bits")
    w = len(ref_frame(0x456, [1])[2])
    eq(e["frames"][1]["len"], w + 2 + 1 + 7 + 3, "length of an acknowledged sequence (ACK delimiter, EOF 7, intermission 3)")
    w4 = len(ref_frame(0x100, [0x11])[2])
    eq(e["frames"][4]["len"], w4 + 2 + 7 + 8 + 3, "with the receiver's flag superposed: 7 dominant bits")


@test
def t_can_push_times():
    r = cs.parse_row("K can500 f:123:DEAD f:456:01:q f:2AA:55 f:001::nak")
    e = cs.expect(r)
    p = cs.push_bits(r)
    eq(p[0], 0, "frame 1 at peer time 0")
    eq(p[1], 0, "a queued frame is pushed with the frame before it")
    eq(p[2], e["frames"][0]["len"] + e["frames"][1]["len"] + 60, "60 bit times after the sequences before it")
    eq(p[3], p[2] + e["frames"][2]["len"] + 60, "next frame")


FMT_A = {"head": [[{"f": "id", "w": 11, "shl": 4}, {"f": "dlc", "w": 4}]],
         "data": {"per_word": 2, "word": [{"f": "d0", "w": 8, "shl": 8}, {"f": "d1", "w": 8}]}, "tail": []}
FMT_B = {"head": [[{"c": 0x8000}, {"f": "id", "w": 11, "rev": 1}], [{"f": "n", "w": 4, "mul": 8, "add": 19}]],
         "data": {"per_word": 1, "word": [{"f": "d0", "w": 8, "inv": 1}, {"f": "last", "w": 1, "shl": 15},
                                          {"f": "k", "w": 3, "shl": 8}]},
         "tail": [[{"c": 0xFFFF}]]}


@test
def t_can_tx_words():
    eq(cs.tx_words(FMT_A, 0x123, [0xDE, 0xAD, 0xBE, 0xEF]), [0x1234, 0xDEAD, 0xBEEF], "format A")
    eq(cs.tx_words(FMT_A, 0x456, [0x01]), [0x4561, 0x0100], "format A, odd byte count: the missing byte is 0")
    eq(cs.tx_words(FMT_A, 0x001, []), [0x0010], "format A, no data: no data word")
    # 0x123 reversed in 11 bits: 001 0010 0011 -> 110 0010 0100 = 0x624; n*8+19 = 35 in 4 bits = 3
    eq(cs.tx_words(FMT_B, 0x123, [0xDE, 0xAD]), [0x8624, 0x0003, 0x0021, 0x8152, 0xFFFF], "format B")
    fmt = {"head": [[{"f": "b0", "w": 8, "shl": 8}, {"f": "b7", "w": 8}]], "data": None, "tail": []}
    eq(cs.tx_words(fmt, 0x100, [1, 2, 3, 4, 5, 6, 7, 8]), [0x0108], "b0 .. b7")
    eq(cs.tx_words(fmt, 0x100, [9]), [0x0900], "bytes beyond the length are 0")
    fmt = {"head": [[{"f": "crc", "w": 15}]], "data": None, "tail": []}
    eq(cs.tx_words(fmt, 0x123, [0xDE, 0xAD]), [ref_crc(ref_bits(0x123, [0xDE, 0xAD]))], "the declared fallback field crc")
    eq((cs.fmt_uses_crc(fmt), cs.fmt_uses_crc(FMT_A), cs.fmt_uses_crc(FMT_B)), (True, False, False), "fmt_uses_crc")
    fmt = {"head": [], "data": {"per_word": 1, "word": [{"f": "crc", "w": 15}]}, "tail": []}
    eq(cs.fmt_uses_crc(fmt), True, "crc in a data word")


@test
def t_can_fmt_findings():
    eq(cs.fmt_findings(FMT_A), [], "format A is well formed")
    eq(cs.fmt_findings(FMT_B), [], "format B is well formed")
    bad = [None, {}, {"head": [], "data": None}, {"head": [[{"f": "id", "w": 11, "shl": 6}]], "data": None, "tail": []},
           {"head": [[{"f": "zz", "w": 4}]], "data": None, "tail": []},
           {"head": [[{"f": "d0", "w": 8}]], "data": None, "tail": []},
           {"head": [], "data": {"per_word": 3, "word": [{"f": "d0", "w": 8}]}, "tail": []},
           {"head": [[{"c": 0x10000}]], "data": None, "tail": []},
           {"head": [[{"f": "id", "w": 0}]], "data": None, "tail": []},
           {"head": [[{"c": 1}]] * 17, "data": None, "tail": []},
           {"head": [[{"f": "id", "w": 11, "bogus": 1}]], "data": None, "tail": []}]
    for b in bad:
        true(cs.fmt_findings(b), f"malformed tx_format accepted: {b!r}")


def ref_sig(ident, data, acked):
    """sigrok can 0.5.3 annotation texts of one frame in emission order (SRD can L417-L483, L180-L245), fields and
    stuff bits (class bit not requested); under the chip's error flag the ACK delimiter is 0 and the EOF is not 7 ones"""
    b, crc, wire, marks = ref_frame(ident, data)
    n = len(data)
    last = 18 + 8 * n
    out, bitnum = [], -1
    for c, m in zip(wire, marks):
        if m == "s":
            out.append(c)
            continue
        bitnum += 1
        if bitnum == 0:
            out.append("Start of frame")
        elif bitnum == 11:
            out.append(f"Identifier: {ident} (0x{ident:x})")
        elif bitnum == 13:
            out.append("Identifier extension bit: standard frame")
        elif bitnum == 14:
            out += ["Reserved bit 0: 0", "Remote transmission request: data frame"]
        elif bitnum == 18:
            out.append(f"Data length code: {n}")
        if bitnum == last and n:
            out += [f"Data byte {i}: 0x{v:02x}" for i, v in enumerate(data)]
        if bitnum == last + 15:
            out.append(f"CRC-15 sequence: 0x{crc:04x}")
    out.append("CRC delimiter: 1")
    if acked:
        out += ["ACK slot: ACK", "ACK delimiter: 1", "End of frame"]
    else:
        out += ["ACK slot: NACK", "ACK delimiter: 0", "ACK delimiter must be a recessive bit", "End of frame",
                "End of frame (EOF) must be 7 recessive bits"]
    return out


@test
def t_can_sig_expected_texts():
    r = cs.parse_row("K can500 f:456:01 f:64C:350D439E:nak f:001::late f:000:0000000000000000:glitch")
    e = cs.expect(r)
    eq(e["frames"][0]["sig"], ref_sig(0x456, [1], True), "acknowledged frame")
    eq(e["frames"][1]["sig"], ref_sig(0x64C, [0x35, 0x0D, 0x43, 0x9E], False), "unacknowledged frame with the tail stuff bit")
    eq(e["frames"][2]["sig"], ref_sig(0x001, [], True), "no data, late ACK")
    eq(e["frames"][3]["sig"], ref_sig(0x000, [0] * 8, False), "glitch = not acknowledged")
    eq(e["frames"][3]["sig"].count("1"), sum(cs.frame(0x000, [0] * 8)["is_stuff"]) - e["frames"][3]["sig"].count("0"),
       "one text per stuff bit")
    want = [t for f in e["frames"] for t in f["sig"]]
    eq(cj.sig_findings(list(want), e), [], "the expected texts pass")
    w2 = list(want)
    w2[w2.index("Data byte 0: 0x01")] = "Data byte 0: 0x03"
    true(cj.sig_findings(w2, e), "one data byte wrong must be found")
    true(cj.sig_findings(want[:-1], e), "a missing annotation must be found")
    true(cj.sig_findings(want + ["Start of frame"], e), "an extra annotation must be found")
    eq(cj.sig_parse(["100-200 can-1: Start of frame", "300-400 can-1: 1", "500-900 can-1: Identifier: 1 (0x1)"]),
       ["Start of frame", "1", "Identifier: 1 (0x1)"], "sig_parse keeps the emission order")
    raises(lambda: cj.sig_parse(["garbage"]), RuntimeError, "unexpected sigrok line")


RXF = {"ok": {"mask": 0xFF00, "match": 0x0100}, "nak": {"mask": 0xFF00, "match": 0x0200}}


@test
def t_can_rx_decode():
    eq(cj.rx_decode([0x0100, 0x0255, 0x01FF], RXF), (["ok", "nak", "ok"], []), "classes")
    recs, f = cj.rx_decode([0x0100, 0x0300], RXF)
    true(f, "a word of neither class is a finding")
    recs, f = cj.rx_decode([0x0100], {"ok": {"mask": 0, "match": 0}, "nak": {"mask": 0, "match": 0}})
    true(f, "a word matching both classes is a finding")
    raises(lambda: cj.rx_decode([1], {"ok": {"mask": 1}}), ValueError, "rx_format without nak")


def can_run(row, fault=None, texts=None):
    pw, res, plan = csy.synth(row, fault)
    cols, info = cj.judge(pw, row, res, plan, texts)
    return cols, info


def can_ok(row, fault, what):
    cols, _ = can_run(row, fault)
    eq(fails(cols), [], f"{row['key']} {what}: {[(c, v[1][:1]) for c, v in cols.items() if v[0] == 'FAIL']}")


def can_red(row, fault, col, what):
    cols, _ = can_run(row, fault)
    true(cols[col][0] == "FAIL", f"{row['key']} {what}: column {col} not red (fails {fails(cols)})")
    eq(cols["rc"][0], "PASS", f"{row['key']} {what}: rc must stay green ({cols['rc'][1][:1]})")
    return cols


@test
def t_can_rows_good():
    rs = rows("can.txt", cs)
    true(len(rs) >= 18, f"lists/can.txt has {len(rs)} rows")
    for r in rs.values():
        can_ok(r, None, "ideal run")
    gl = [k for k in rs if k.endswith("-gl")]
    eq(len(gl), 1, "one gate-level row")
    plans = sorted({r["plan"] for r in rs.values()})
    eq(plans, ["can1000", "can125", "can500"], "plans of the list")
    for p in plans:
        true(sum(1 for r in rs.values() if r["plan"] == p) >= 2, f"plan {p} serves at least two rows")
    for r in rs.values():
        eq({"can500": 500, "can1000": 1000, "can125": 125}[r["plan"]], r["rate"], f"{r['key']}: plan and rate")
        true(len(cs.push_bits(r)) == len(r["frames"]), "push times")


@test
def t_can_rows_info():
    r = cs.parse_row("K can500 f:123:DEADBEEF f:456:01:q f:2AA:55:nak f:001::q")
    cols, info = can_run(r)
    eq(fails(cols), [], "ideal run")
    eq(info["frames"], 4, "frames decoded")
    eq(info["gap_bits"][0], 11.0, "a queued frame of the ideal transmitter starts 11 bit times after the ACK slot")
    eq(info["gap_bits"][2], 11.0, "and 11 bit times after the bus went recessive behind an error flag")
    eq(info["crc_by"], "chip", "crc_by")


ROW_A = "K can500 f:123:DEADBEEF f:456:01:q"
ROW_N = "K can500 f:123:DEADBEEF:nak f:456:01:q"


@test
def t_can_cal_content():
    r = cs.parse_row(ROW_A)
    w = cs.frame(0x123, [0xDE, 0xAD, 0xBE, 0xEF])
    k = next(i for i in range(25, len(w["wire"])) if not w["is_stuff"][i] and not w["is_stuff"][i - 1])
    can_red(r, {"flip": (0, k)}, "seq", "one data bit inverted")
    can_red(r, {"crc_xor": (0, 0x0001)}, "seq", "last CRC bit wrong")
    can_red(r, {"crc_xor": (0, 0x4000)}, "seq", "first CRC bit wrong")
    can_red(r, {"drop_stuff": (0, 0)}, "seq", "first stuff bit missing")
    can_red(r, {"add_stuff": (0, 20)}, "seq", "an extra stuff bit")
    r4 = cs.parse_row("K can500 f:64C:350D439E f:456:01:q")
    n = sum(cs.frame(0x64C, [0x35, 0x0D, 0x43, 0x9E])["is_stuff"])
    can_ok(r4, None, "tail stuff bit present")
    can_red(r4, {"drop_stuff": (0, n - 1)}, "seq", "the stuff bit after the last CRC bit missing")
    can_red(r, {"drop_frame": 1}, "seq", "second frame missing")
    can_red(r, {"extra_frame": True}, "seq", "a frame the row does not have")
    cols = can_red(r, {"rx_words": [0x0100]}, "rx", "a record missing")
    eq(fails(cols), ["rx"], "only rx")
    can_red(r, {"rx_words": [0x0100, 0x0200]}, "rx", "NAK reported for an acknowledged frame")
    can_red(r, {"rx_words": [0x0100, 0x0100, 0x0100]}, "rx", "a record too many")


@test
def t_can_cal_timing_grid():
    r = cs.parse_row(ROW_A)
    w = cs.frame(0x123, [0xDE, 0xAD, 0xBE, 0xEF])["wire"]
    fall = next(i for i in range(8, len(w)) if w[i - 1] == 1 and w[i] == 0)
    rise = next(i for i in range(8, len(w)) if w[i - 1] == 0 and w[i] == 1)
    for k, name in ((fall, "falling"), (rise, "rising")):
        can_ok(r, {"edge": (0, k, 125)}, f"{name} edge 1 tq late")
        can_ok(r, {"edge": (0, k, -125)}, f"{name} edge 1 tq early")
        can_ok(r, {"edge": (0, k, 126)}, f"{name} edge 1 tq + 1 ns late (the measuring tolerance)")
        eq(fails(can_red(r, {"edge": (0, k, 127)}, "tim", f"{name} edge 127 ns late")), ["tim"], "only tim")
        can_red(r, {"edge": (0, k, -127)}, "tim", f"{name} edge 127 ns early")
    # the bit-time pairs on rows without a queued frame: the spacing T6 counts nominal bit times on the receiver's grid
    rt = cs.parse_row("K can500 f:123:DEADBEEF f:456:01:nak")
    can_ok(rt, {"bit_ns": 2010}, "bit time +0.5 %")
    can_ok(rt, {"bit_ns": 1990}, "bit time -0.5 %")
    eq(fails(can_red(rt, {"bit_ns": 2011}, "tim", "bit time 2011 ns")), ["tim"], "only tim")
    can_red(rt, {"bit_ns": 1989}, "tim", "bit time 1989 ns")
    r1 = cs.parse_row("K can1000 f:123:DEADBEEF f:456:01 --rate 1000")
    can_ok(r1, {"bit_ns": 1005}, "1 Mbit/s, +0.5 %")
    can_red(r1, {"bit_ns": 1006}, "tim", "1 Mbit/s, 1006 ns")
    r2 = cs.parse_row("K can125 f:123:DEADBEEF --rate 125")
    can_ok(r2, {"edge": (0, fall, 500)}, "125 kbit/s: the quantum is 500 ns")
    can_red(r2, {"edge": (0, fall, 502)}, "tim", "125 kbit/s: 502 ns")


@test
def t_can_cal_ack_and_flag():
    ra, rn = cs.parse_row(ROW_A), cs.parse_row(ROW_N)
    can_ok(rn, None, "error flag at the next bit")
    can_red(rn, {"no_flag": 0}, "seq", "no error flag after a missing ACK")
    can_red(ra, {"flag_after_ack": 0}, "seq", "error flag after a good ACK")
    for d in (125, -125):
        can_ok(rn, {"flag_start": d}, f"flag start {d} ns from the boundary")
        can_ok(rn, {"flag_len": d}, f"flag length 6 bits {d:+d} ns")
    for d in (127, -127):
        can_red(rn, {"flag_start": d}, "tim", f"flag start {d} ns from the boundary")
        can_red(rn, {"flag_len": d}, "tim", f"flag length 6 bits {d:+d} ns")
    can_red(rn, {"flag_start": 2000}, "tim", "flag one bit late")
    can_red(rn, {"flag_len": -2000}, "tim", "flag of 5 bits")
    can_red(rn, {"flag_len": 2000}, "tim", "flag of 7 bits")
    can_red(ra, {"ack_pull": 0}, "drv", "the chip pulls in the ACK slot")
    # the chip's ACK sample point: anywhere from 5/9 to 24/25 of the slot gives the same answer (CAN L421-L443)
    rl = cs.parse_row("K can500 f:123:DEADBEEF:late f:456:01:q")
    rg = cs.parse_row("K can500 f:123:DEADBEEF:glitch f:456:01:q")
    for sp in (5 / 9, 0.75, 24 / 25):
        can_ok(rl, {"sample": sp}, f"late ACK, chip samples at {sp:.3f}")
        can_ok(rg, {"sample": sp}, f"glitch, chip samples at {sp:.3f}")
    can_red(rl, {"sample": 0.25}, "seq", "late ACK missed by a chip that samples at 25 %")
    can_red(rg, {"sample": 0.30}, "seq", "glitch taken for an ACK by a chip that samples at 30 %")


@test
def t_can_cal_spacing():
    ra, rn = cs.parse_row(ROW_A), cs.parse_row(ROW_N)
    can_ok(ra, {"gap": (1, -125)}, "next SOF 11 bits - 1 tq after the ACK slot")
    eq(fails(can_red(ra, {"gap": (1, -127)}, "tim", "next SOF 127 ns early")), ["tim"], "only tim")
    can_ok(rn, {"gap": (1, -125)}, "next SOF 11 bits - 1 tq after the flag")
    can_red(rn, {"gap": (1, -127)}, "tim", "next SOF 127 ns early after the flag")
    can_ok(ra, {"gap": (1, 40000)}, "a later start is not red")
    re_ = cs.parse_row("K can500 f:123:DEADBEEF:nak:eflag f:456:01:q")
    can_ok(re_, None, "receiver's flag superposed: 11 bits after the bus is recessive")
    can_red(re_, {"gap": (1, -2000)}, "tim", "counting from the chip's own flag end, not from the bus")
    cols = can_red(ra, {"gap": (1, -8000)}, "tim", "SOF 7 bit times after the ACK slot")
    true(cols["seq"][0] == "FAIL", "a frame started in the END OF FRAME is not received")


@test
def t_can_cal_harness_and_pads():
    ra = cs.parse_row(ROW_A)
    cols, _ = can_run(ra, {"peer_shift": (0, 125)})
    eq(fails(cols), [], "the receiver's ACK 1 tq off its place")
    cols, _ = can_run(ra, {"peer_shift": (0, 127)})
    true(cols["rc"][0] == "FAIL", "the receiver's ACK 127 ns off its place is a harness failure")
    cols, _ = can_run(ra, {"peer_no_ack": 0})
    true(cols["rc"][0] == "FAIL", "a receiver that does not acknowledge a good frame is a harness failure")
    cols, _ = can_run(ra, {"result": {"complete": False, "error": "x"}})
    true(cols["rc"][0] == "FAIL", "host run not complete")
    cols, _ = can_run(ra, {"result": {"tx_words": [[1], [2]]}})
    true(cols["rc"][0] == "FAIL", "the bench's words are not the row's through tx_format")
    can_red(ra, {"drive1": True}, "drv", "the chip drives 1 on the open-drain bus")
    can_red(ra, {"quiet": "uo_out_3"}, "drv", "another pad moves")
    can_red(ra, {"quiet": "uio_oe_5"}, "drv", "another pad driven")
    can_red(ra, {"result": {"finish": {"flags": 0x10, "chip_stat": 0, "hif_err": 0}}}, "hyg", "FLAGS ILL")
    can_red(ra, {"result": {"finish": {"flags": 0x08, "chip_stat": 0, "hif_err": 0}}}, "hyg", "FLAGS OVERRUN")
    can_red(ra, {"result": {"short": [[1, 2]]}}, "seq", "words of a frame not taken by the TX FIFO")


@test
def t_can_own():
    ra = cs.parse_row(ROW_A)
    fmt = {"head": [[{"f": "id", "w": 11}], [{"f": "crc", "w": 15}]], "data": {"per_word": 1, "word": [{"f": "d0", "w": 8}]},
           "tail": []}
    cols = can_red(ra, {"tx_format": fmt}, "own", "the host computes the CRC")
    eq(fails(cols), ["own"], "only own")
    rh = cs.parse_row(ROW_A + " --crc host")
    cols, info = can_run(rh, {"tx_format": fmt})
    eq((fails(cols), info["crc_by"]), ([], "host"), "--crc host: allowed and labelled")
    cols, info = can_run(rh)
    eq((fails(cols), info["crc_by"]), ([], "chip"), "--crc host with a plan that does not use it")
    cols, _ = can_run(ra, {"tx_format": {"head": [[{"f": "zz", "w": 3}]], "data": None, "tail": []}})
    true(cols["own"][0] == "FAIL", "malformed tx_format")


@test
def t_can_stub_rows_red():
    rs = rows("stub-can.txt", cs)
    eq(len(rs), len(rows("can.txt", cs)), "one stub row per row")
    for r in rs.values():
        cols, _ = can_run(r, {"silent": True})
        v, ok, fl = cu.verdict(cols, r["want"])
        true(ok and v == "FAIL", f"{r['key']}: silent chip must be red as wanted ({r['want']}; fails {fl})")


@test
def t_can_judge_main():
    r = cs.parse_row("C01-nom can500 f:123:DEADBEEF f:456:01")
    with tempfile.TemporaryDirectory() as d:
        rc = cj.main(["--dir", d, "--row", r["line"], "--no-sigrok"])
        v = json.load(open(os.path.join(d, "verdict.json")))
        eq((rc, v["verdict"], v["fails"], v["proto"], v["run"]), (1, "FAIL", ["rc"], "can", "C01-nom"), "no run")


# ================================================================ WS2812
@test
def t_ws_parse_row():
    r = ws.parse_row("W01-nom ws x:112233.445566.778899")
    eq((r["key"], r["plan"], r["t"], r["gap_us"], r["want"]), ("W01-nom", "ws", (400, 850, 800, 450), 300, "pass"), "head")
    eq(len(r["frames"]), 1, "one frame")
    g = "0001000100100010001100110100010001010101011001100111011110001000" + "10011001"
    eq("".join(map(str, r["frames"][0]["bits"])), g, "bits high bit first, as on the wire (WSB L113-L114)")
    r = ws.parse_row("W11 ws x:112233.445566/30 x:778899 --t 250,1000,650,600 --gap 400 --ab A --want red:rx")
    eq((len(r["frames"][0]["bits"]), len(r["frames"][1]["bits"]), r["t"], r["gap_us"], r["ab"], r["want"]),
       (30, 24, (250, 1000, 650, 600), 400, "A", "red:rx"), "options")
    for bad in ("K ws", "K ws x:1122", "K ws x:112233/0", "K ws x:112233/25", "K ws y:112233", "K ws x:112233 --t 1,2,3",
                "K ws x:112233 --gap 0", "K ws x:112233 --bogus", "K ws x:11223g"):
        raises(lambda b=bad: ws.parse_row(b), ValueError, bad)


@test
def t_ws_expect():
    e = ws.expect(ws.parse_row("K ws x:112233.445566/30 x:778899.AABBCC"))
    eq(e["rx"], [0x112233, 0x778899], "own colours")
    eq([f["fwd"] for f in e["frames"]], [[0, 1, 0, 0, 0, 1], [int(c) for c in format(0xAABBCC, "024b")]],
       "forwarded: the bits after the 24th")
    e = ws.expect(ws.parse_row("K ws x:112233/10 x:445566.778899"))
    eq(e["rx"], [0x445566], "no record for a frame that ends before its 24th bit")
    eq([f["fwd"] for f in e["frames"]], [[], [int(c) for c in format(0x778899, "024b")]], "nothing forwarded of a short frame")
    e = ws.expect(ws.parse_row("K ws x:112233"))
    eq((e["rx"], e["frames"][0]["fwd"]), ([0x112233], []), "a single pixel: nothing forwarded")


def ref_ws_sig(frames):
    """sigrok rgb_led_ws281x 0.5.3 annotation texts in emission order (SRD ws L086-L133): a bit is emitted at the next
    rise, '#rrggbb' after every 24th; the last bit of a frame at the RESET, behind the '#rrggbb' it completes"""
    out = []
    for bits in frames:
        if not bits:
            continue
        acc = []
        for i, b in enumerate(bits):
            lastbit = i == len(bits) - 1
            acc.append(b)
            rgb = None
            if len(acc) == 24:
                v = int("".join(map(str, acc)), 2)
                rgb = "#%06x" % (((v & 0xFF0000) >> 8) | ((v & 0x00FF00) << 8) | (v & 0xFF))
                acc = []
            if lastbit:
                out += ([rgb] if rgb else []) + [str(b), "RESET"]
            else:
                out += [str(b)] + ([rgb] if rgb else [])
    return out


@test
def t_ws_sig_texts():
    r = ws.parse_row("K ws x:112233.445566 x:A5C3F0 x:112233.445566/30")
    e = ws.expect(r)
    eq(e["din_sig"], ref_ws_sig([f["bits"] for f in r["frames"]]), "DIN texts")
    eq(e["dout_sig"], ref_ws_sig([f["fwd"] for f in e["frames"]]), "DOUT texts")
    true("#221133" in e["din_sig"] and "#554466" in e["dout_sig"], "GRB 112233 is shown as #221133")
    eq(e["dout_sig"][-2:], ["1", "RESET"], "six forwarded bits 010001: no colour, the last bit, RESET")
    eq(wj.sig_findings(list(e["din_sig"]), list(e["dout_sig"]), e), ([], []), "expected texts pass")
    a, b = wj.sig_findings(e["din_sig"][:-1], e["dout_sig"], e)
    true(a and not b, "DIN text missing: harness finding")
    d2 = list(e["dout_sig"])
    d2[3] = "1" if d2[3] == "0" else "0"
    a, b = wj.sig_findings(e["din_sig"], d2, e)
    true(b and not a, "one DOUT bit wrong: sig finding")
    eq(wj.sig_parse(["1-2 rgb_led_ws281x-1: 0", "3-4 rgb_led_ws281x-1: #221133", "5-9 rgb_led_ws281x-1: RESET"]),
       ["0", "#221133", "RESET"], "sig_parse")


WRX = {"words": 2, "fields": [{"word": 0, "shift": 0, "bits": 16}, {"word": 1, "shift": 8, "bits": 8}]}


@test
def t_ws_rx_decode():
    eq(wj.rx_decode([0x1122, 0x33FF, 0xA5C3, 0xF000], WRX), ([0x112233, 0xA5C3F0], []), "two words per record")
    f1 = {"words": 3, "fields": [{"word": k, "shift": 0, "bits": 8, "rev": 1} for k in range(3)]}
    eq(wj.rx_decode([0x88, 0x44, 0xCC], f1), ([0x112233], []), "bit-reversed bytes")
    vals, f = wj.rx_decode([0x1122], WRX)
    true(f, "an incomplete record is a finding")
    for bad in ({}, {"words": 1, "fields": [{"word": 0, "shift": 0, "bits": 16}]},
                {"words": 4, "fields": [{"word": 0, "shift": 0, "bits": 24}]},
                {"words": 1, "fields": [{"word": 1, "shift": 0, "bits": 12}, {"word": 0, "shift": 0, "bits": 12}]},
                {"words": 2, "fields": [{"word": 0, "shift": 8, "bits": 12}, {"word": 1, "shift": 0, "bits": 12}]}):
        raises(lambda b=bad: wj.rx_decode([1, 2, 3, 4], b), ValueError, f"rx_format {bad}")


def ws_run(row, fault=None, din=None, dout=None):
    pw, res, plan = wsy.synth(row, fault)
    return wj.judge(pw, row, res, plan, din, dout)


def ws_ok(row, fault, what):
    cols, _ = ws_run(row, fault)
    eq(fails(cols), [], f"{row['key']} {what}: {[(c, v[1][:1]) for c, v in cols.items() if v[0] == 'FAIL']}")


def ws_red(row, fault, col, what, only=False):
    cols, _ = ws_run(row, fault)
    true(cols[col][0] == "FAIL", f"{row['key']} {what}: column {col} not red (fails {fails(cols)})")
    eq(cols["rc"][0], "PASS", f"{row['key']} {what}: rc must stay green ({cols['rc'][1][:1]})")
    if only:
        eq(fails(cols), [col], f"{row['key']} {what}: only {col}")
    return cols


@test
def t_ws_rows_good():
    rs = rows("ws2812.txt", ws)
    true(len(rs) >= 15, f"lists/ws2812.txt has {len(rs)} rows")
    for r in rs.values():
        ws_ok(r, None, "ideal pixel")
        eq(r["plan"], "ws", "one plan for all rows")
    eq(len([k for k in rs if k.endswith("-gl")]), 1, "one gate-level row")
    cols, info = ws_run(rs["W01-nom"])
    eq((info["fwd_bits"], info["delay_ns"], info["high0_ns"], info["high1_ns"]), (48, [200, 200], [400, 400], [800, 800]),
       "info of the ideal pixel")


WROW = "K ws x:112233.A5C3F0.0F3C5A x:445566.5A0FC3"


@test
def t_ws_cal_delay():
    r = ws.parse_row(WROW)
    ws_ok(r, {"delay": 300}, "DOUT rise 300 ns after the DIN rise")
    ws_ok(r, {"delay": 301}, "301 ns: inside the measuring tolerance")
    ws_red(r, {"delay": 302}, "tim", "302 ns", only=True)
    ws_ok(r, {"delay": 1}, "1 ns")
    ws_red(r, {"delay": 0}, "tim", "DOUT rise with the DIN rise (not after it)")
    ws_ok(r, {"delay_at": {(0, 30): 300}}, "one bit at 300 ns")
    ws_red(r, {"delay_at": {(0, 30): 302}}, "tim", "one bit at 302 ns")


@test
def t_ws_cal_windows():
    r = ws.parse_row(WROW)
    for v, lo, hi in ((0, 250, 550), (1, 650, 950)):
        k = f"high{v}"
        for x in (lo, hi):
            cols, _ = ws_run(r, {k: x})
            true(cols["tim"][0] == "PASS" and cols["seq"][0] == "PASS", f"{k} = {x} ns is inside the B window")
        ws_red(r, {k: lo - 2}, "tim", f"{k} = {lo - 2} ns")
        ws_red(r, {k: hi + 2}, "tim", f"{k} = {hi + 2} ns")
    for v, lo, hi in ((0, 325, 475), (1, 725, 875)):
        k = f"high{v}"
        ws_ok(r, {k: lo}, f"{k} = {lo}: reshaped")
        ws_ok(r, {k: hi}, f"{k} = {hi}: reshaped")
        ws_red(r, {k: lo - 2}, "shape", f"{k} = {lo - 2}", only=True)
        ws_red(r, {k: hi + 2}, "shape", f"{k} = {hi + 2}", only=True)


@test
def t_ws_cal_lows():
    # bits 25.. of frame 0 are A5C3F0 = 1010 0101 ...: bit 25 is 1, bit 26 is 0, bit 27 is 1
    r = ws.parse_row(WROW)
    # low after the 0 of bit 26 = 1250 - 400 + (d27 - d26)
    ws_ok(r, {"delay_at": {(0, 26): 200, (0, 27): 50}}, "low after a 0 = 700 ns")
    ws_red(r, {"delay_at": {(0, 26): 200, (0, 27): 48}}, "tim", "low after a 0 = 698 ns", only=True)
    ws_ok(r, {"delay_at": {(0, 26): 100, (0, 27): 250}}, "low after a 0 = 1000 ns")
    ws_red(r, {"delay_at": {(0, 26): 100, (0, 27): 252}}, "tim", "low after a 0 = 1002 ns", only=True)
    # low after the 1 of bit 25 = 1250 - 800 + (d26 - d25)
    ws_ok(r, {"delay_at": {(0, 25): 200, (0, 26): 50}}, "low after a 1 = 300 ns")
    ws_red(r, {"delay_at": {(0, 25): 200, (0, 26): 48}}, "tim", "low after a 1 = 298 ns", only=True)
    ws_ok(r, {"delay_at": {(0, 25): 100, (0, 26): 250}}, "low after a 1 = 600 ns")
    ws_red(r, {"delay_at": {(0, 25): 100, (0, 26): 252}}, "tim", "low after a 1 = 602 ns", only=True)


@test
def t_ws_cal_content():
    r = ws.parse_row(WROW)
    ws_red(r, {"early": (0, 24)}, "seq", "a DOUT pulse in the 24th bit")
    ws_red(r, {"early": (1, 1)}, "seq", "a DOUT pulse in the first bit after the reset gap")
    ws_red(r, {"drop": (0, 25)}, "seq", "bit 25 not forwarded")
    ws_red(r, {"drop": (1, 48)}, "seq", "the last bit not forwarded")
    ws_red(r, {"extra": (0, 40)}, "seq", "two pulses in one bit")
    ws_red(r, {"flip": (0, 31)}, "seq", "a forwarded bit of the wrong value")
    ws_red(r, {"no_reset": True}, "seq", "no new colour after the reset gap: the second frame forwarded whole")
    ws_red(r, {"stray": 100000}, "seq", "a DOUT pulse in the reset gap")
    cols = ws_red(r, {"rx_words": [0x1122, 0x3300]}, "rx", "second record missing", only=True)
    ws_red(r, {"rx_words": [0x1122, 0x3300, 0x4455, 0x6700]}, "rx", "a colour bit wrong", only=True)
    ws_red(r, {"rx_words": [0x1122, 0x3300, 0x4455, 0x6600, 0, 0]}, "rx", "a record too many", only=True)
    r12 = ws.parse_row("K ws x:112233/10 x:445566.778899")
    ws_ok(r12, None, "short frame: no record")
    ws_red(r12, {"rx_words": [0x1122, 0x0000, 0x4455, 0x6600]}, "rx", "a record for a 10-bit frame")


@test
def t_ws_cal_repeater():
    # a pixel that copies DIN's widths instead of regenerating them (PROFILE P6)
    r = ws.parse_row("K ws x:112233.445566.778899 --t 250,1000,650,600")
    ws_ok(r, None, "regenerating pixel at the shortest DIN highs")
    ws_red(r, {"copy": True}, "shape", "copying pixel at the shortest DIN highs", only=True)
    r = ws.parse_row("K ws x:112233.445566.778899 --t 550,700,950,300")
    ws_red(r, {"copy": True}, "shape", "copying pixel at the longest DIN highs", only=True)
    r = ws.parse_row("K ws x:112233.445566.778899")
    ws_ok(r, {"copy": True}, "at typical DIN widths a copy is inside the 75 ns")


@test
def t_ws_cal_harness_and_pads():
    r = ws.parse_row(WROW)
    cols, _ = ws_run(r, {"din_shift": (0, 30, 2)})
    true(cols["rc"][0] == "FAIL", "a DIN edge 2 ns off the row's timing is a harness failure")
    cols, _ = ws_run(r, {"din_gap": -2})
    true(cols["rc"][0] == "FAIL", "a reset gap 2 ns short is a harness failure")
    cols, _ = ws_run(r, {"result": {"complete": False, "error": "x"}})
    true(cols["rc"][0] == "FAIL", "host run not complete")
    ws_red(r, {"quiet": "uo_out_2"}, "drv", "another output moves", only=True)
    ws_red(r, {"quiet": "uio_oe_3"}, "drv", "a uio pad driven", only=True)
    ws_red(r, {"result": {"finish": {"flags": 0, "chip_stat": 1, "hif_err": 0}}}, "hyg", "OP_REJ", only=True)
    e = ws.expect(r)
    cols, _ = ws_run(r, None, list(e["din_sig"]), list(e["dout_sig"]))
    eq(fails(cols), [], "with the expected sigrok texts")
    cols, _ = ws_run(r, None, e["din_sig"][:-2], list(e["dout_sig"]))
    eq(fails(cols), ["rc"], "sigrok on DIN differs: harness")
    cols, _ = ws_run(r, None, list(e["din_sig"]), e["dout_sig"][1:])
    eq(fails(cols), ["sig"], "sigrok on DOUT differs: sig")


@test
def t_ws_stub_rows_red():
    rs = rows("stub-ws2812.txt", ws)
    eq(len(rs), len(rows("ws2812.txt", ws)), "one stub row per row")
    for r in rs.values():
        cols, _ = ws_run(r, {"silent": True})
        v, ok, fl = cu.verdict(cols, r["want"])
        true(ok and v == "FAIL", f"{r['key']}: silent chip must be red as wanted ({r['want']}; fails {fl})")


@test
def t_ws_judge_main():
    r = ws.parse_row("W01-nom ws x:112233.445566.778899")
    with tempfile.TemporaryDirectory() as d:
        rc = wj.main(["--dir", d, "--row", r["line"], "--no-sigrok"])
        v = json.load(open(os.path.join(d, "verdict.json")))
        eq((rc, v["verdict"], v["fails"], v["proto"], v["run"]), (1, "FAIL", ["rc"], "ws2812", "W01-nom"), "no run")


# ================================================================ shared
@test
def t_util_vcd_text_cut():
    ch = {"a": [(0, 1), (100, 0), (200, 1), (900, 0)], "b": [(0, 1), (50, 0)]}
    txt = cu.vcd_text(ch, 300, 80)
    true("#220" in txt, "closing timestamp at end - start")
    true("#20" in txt and "#120" in txt, "changes shifted by -start")


@test
def t_util_verdict():
    cols = {"rc": ("PASS", []), "seq": ("FAIL", ["x"]), "rx": ("FAIL", ["y"])}
    eq(cu.verdict(cols, "pass"), ("FAIL", False, ["rx", "seq"]), "want pass")
    eq(cu.verdict(cols, "red:seq"), ("FAIL", True, ["rx", "seq"]), "want red:seq")
    eq(cu.verdict(cols, "red:tim")[1], False, "want red:tim")
    cols["rc"] = ("FAIL", ["h"])
    eq(cu.verdict(cols, "red:seq")[1], False, "rc must be green for a wanted red")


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
    print(f"TC-C3-OFFLINE SUMMARY pass={npass} fail={nfail}")
    return 0 if nfail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
