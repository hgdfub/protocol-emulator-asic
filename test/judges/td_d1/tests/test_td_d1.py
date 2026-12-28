#!/usr/bin/env python3
"""Offline tests of the W11-JUDGE-D1 judges (test/judges/td_d1/; PROFILE: docs/plans/w11/judge-d1/PROFILE.md).
Expected values are written here from the specifications (EM4205/EM4305 data sheet, raw/em4305-excerpt.txt; ATA5577C
data sheet, raw/ata5577c-excerpt.txt; the sigrok 0.5.3 decoder sources, raw/sigrok-em4305-t55xx-0.5.3.txt), not from
the implementation: command bit strings and decoder texts are literals worked out by hand, the EM4305 column parity
is an XOR of the four data bytes here against the implementation's per-bit sums, and waves of the monitor tests come
from the small builder of this file, not from d1_synth. Calibration pairs sit at the thresholds of PROFILE 1.4, 2.3,
3.3: green at the bound, red 2 ns past it (PROFILE 1.1: 1 ns of measuring tolerance).
One PASS/FAIL/SKIP line per test, then "TD-D1-OFFLINE SUMMARY pass=N fail=M skip=K"; exit 1 on any failure.
  TD_D1_IMPL=DIR  import the judge modules from DIR (default: test/judges/td_d1); tests/stubs = the red run
  TD_D1_SRD=DIR   the libsigrokdecode decoders directory (default /usr/share/libsigrokdecode/decoders): tests named
                  t_srd_* run the real em4305 / t55xx pd.py of 0.5.3 through tests/srdshim.py on synthetic waves;
                  without the directory they are SKIP lines (a skip is not a pass; the judge image has it)
Standard library only; run locally through tools/hostguard/hostguard.sh python3 -I."""
import os
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)
REPO = os.path.abspath(os.path.join(PKG, "..", "..", ".."))
IMPL = os.path.abspath(os.environ.get("TD_D1_IMPL", PKG))
sys.path.insert(0, IMPL)
sys.path.insert(1, os.path.join(REPO, "test", "judges"))
sys.path.insert(2, os.path.join(REPO, "test", "host"))
sys.path.insert(3, HERE)
import d1util as du  # noqa: E402
import d1mon as mon  # noqa: E402
import em_spec as es  # noqa: E402
import em_bus as eb  # noqa: E402
import t55_spec as ts  # noqa: E402
import t55_bus as tb  # noqa: E402
import d1judge as dj  # noqa: E402
import d1_synth as sy  # noqa: E402
import d1cover as dc  # noqa: E402
import randrows as rr  # noqa: E402
import srdshim  # noqa: E402

LISTS = os.path.join(REPO, "docs", "plans", "w11", "judge-d1", "lists")
COVERAGE = os.path.join(REPO, "docs", "plans", "w11", "judge-d1", "COVERAGE.md")
SRD = os.environ.get("TD_D1_SRD", "/usr/share/libsigrokdecode/decoders")
HAVE_SRD = all(os.path.exists(os.path.join(SRD, d, "pd.py")) for d in ("em4305", "t55xx"))
RESULTS = []
T = 8000                         # ns: the RF period at 125 kHz


class Skip(Exception):
    pass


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


def bits(s):
    return [int(c) for c in s if c in "01"]


def b32(v):
    return format(v, "032b")


def need_srd():
    if not HAVE_SRD:
        raise Skip(f"no decoders in {SRD}")


def srd_texts(proto, row, pw, end=None):
    """the real decoder's annotation texts on COIL of the wave (the judge's cut: from the first rise); end: the
    file stops there (the bench's dump), not at the end of the synthetic wave"""
    ch = pw.changes(mon.COIL)
    if end is not None:
        ch = [(t, v) for t, v in ch if t <= end]
    start = dj.sig_start(ch)
    cut = [(0, du.at(ch, start))] + [(t - start, v) for t, v in ch if t > start]
    pd = {"em4305": es, "t55xx": ts}[proto].sig_pd(row)
    name, _, opts = pd.partition(":")
    o = {}
    for kv in opts.split(":"):
        k, v = kv.split("=")
        if k != "data":
            o[k] = int(v) if v.isdigit() else v
    return [r[4] for r in srdshim.run(os.path.join(SRD, name, "pd.py"), cut,
                                      (pw.end_time if end is None else end) - start, 10**9, o)]


def run(proto, line, fault=None, shim=False):
    """(cols, info) of the judge on the synthetic run of a row line; sig from the real decoder when shim, else the
    expected texts are handed in (column sig is then green by construction and not asserted)"""
    sp = {"em4305": es, "t55xx": ts}[proto]
    row = sp.parse_row(line)
    pw, res, plan = sy.synth(proto, row, fault)
    if shim:
        need_srd()
        texts = srd_texts(proto, row, pw)
    else:
        texts = dj.sig_expected(proto, row, pw)
    return dj.judge(proto, pw, row, res, plan, texts)


def wave(segs, t_on=1000, period=T):
    """the test's own gated carrier: segs = [(periods of field, ns of stop behind it)]; (change list, end)"""
    ch, t = [(0, 0)], t_on
    for on, off in segs:
        for _ in range(on):
            ch += [(t, 1), (t + period // 2, 0)]
            t += period
        t += off
    return ch, t


def em_segs(bitlists, ffs=55, on0=18, stop=14, lead=420, pause=400, tail=400):
    out, on = [], lead
    for bl in bitlists:
        out.append((on, ffs * T))
        on = 0
        for b in bl:
            if b:
                on += 32
            else:
                out.append((on + on0, stop * T))
                on = 0
        on += pause
    out.append((on - pause + tail, 0))
    return out


def t55_segs(bitlists, sgap=15, wgap=10, d0=24, d1=56, lead=400, pause=800, tail=120):
    out, on = [], lead
    for bl in bitlists:
        out.append((on, sgap * T))
        for b in bl:
            out.append((d1 if b else d0, wgap * T))
        on = pause
    out.append((tail, 0))
    return out


# hand-derived command bit strings (PROFILE 2.2; EM L585-L603, L609-L615)
EM_READ5 = "0 1001 1010 00 0"
EM_READ1 = "0 1001 1000 00 1"
EM_WRITE3 = "0 0101 1100 00 0  11110111 1  01111101 0  10110101 1  01111011 0  01000100 0"
EM_LOGIN = "0 0011  00011110 0  01101010 0  00101100 1  01001000 0  00010000 0"
EM_DISABLE = "0 1010" + "  11111111 0" * 4 + "  00000000 0"
EM_CFG = "0 0101 0010 00 1  11110001 1  00000000 0  01000000 1  00000000 0  10110001 0"
EM_WRITE3_FIELDS = ["Logic zero", "Command", "Address", "Data", "Write word", "Row parity OK", "Addr: 3", "Zero bits",
                    "Row parity OK", "Data: F7", "Row parity OK", "Data: 7D", "Row parity OK", "Data: B5",
                    "Row parity OK", "Data: 7B", "Row parity OK", "Column parity OK", "Stop bit"]
EM_LOGIN_FIELDS = ["Logic zero", "Command", "Password", "Login", "Row parity OK", "Data: 1E", "Row parity OK",
                   "Data: 6A", "Row parity OK", "Data: 2C", "Row parity OK", "Data: 48", "Row parity OK",
                   "Column parity OK", "Stop bit", "Login password: 482C6A1E"]
EM_CFG_FIELDS = ["Logic zero", "Command", "Address", "Data", "Write word", "Row parity OK", "Addr: 4", "Zero bits",
                 "Row parity OK", "Data: F1", "Row parity OK", "Data: 0", "Row parity OK", "Data: 40", "Row parity OK",
                 "Data: 0", "Row parity OK", "Column parity OK", "Stop bit", "Data rate: Unused", "Encoder: Bi-phase",
                 "Zero bits", "Delayed on: No delay", "Last default read word: 1", "Read login: 0", "Zero bits",
                 "Write login: 0", "Zero bits", "Disable: 0", "Reader talk first: 0", "Zero bits", "Pigeon mode: 0",
                 "Reserved"]
# PROFILE 3.2; ATA L1000-L1021
T55_WRITE = "10 0 " + b32(0xDEADBEEF) + " 011"
T55_PWRITE = "10 " + b32(0x12345678) + " 0 " + b32(0xCAFEF00D) + " 101"
T55_AOR = "10 " + b32(0x0F0F0F0F)
T55_PREAD = "11 " + b32(0x89ABCDEF) + " 0 010"
T55_CFG_FIELDS = ["Opcode: 10", "Lock: 1", "Data: 148040", "Addr: 0", "Safer Key: 0", "Data Bit Rate: RF/64",
                  "Modulation: Manchester", "PSK-CF: RF/2", "AOR: 0", "Max-Block: 2", "PWD: 0",
                  "ST-sequence terminator: 0", "POR delay: 0"]


# ================================================================ d1util
@test
def t_util_verdict():
    cols = {"rc": ("PASS", []), "seq": ("FAIL", ["x"]), "rx": ("FAIL", ["y"])}
    eq(du.verdict(cols, "pass"), ("FAIL", False, ["rx", "seq"]), "want pass")
    eq(du.verdict(cols, "red:seq"), ("FAIL", True, ["rx", "seq"]), "want red:seq")
    eq(du.verdict(cols, "red:tim")[1], False, "want red:tim")
    cols["rc"] = ("FAIL", ["h"])
    eq(du.verdict(cols, "red:seq")[1], False, "rc must be green for a wanted red")


@test
def t_util_vcd_text_cut():
    ch = {"a": [(0, 1), (100, 0), (200, 1), (900, 0)]}
    txt = du.vcd_text(ch, 300, 80)
    true("#220" in txt, "closing timestamp at end - start")
    true("#20" in txt and "#120" in txt, "changes shifted by -start")


@test
def t_util_tx_words():
    fmt = {"head": [[{"c": 0x8000}, {"f": "n", "w": 7}], [{"f": "ffs", "w": 8, "shl": 8}, {"f": "stop", "w": 8}]],
           "data": {"src": "wire", "per_word": 5, "word": [{"f": "d", "w": 5, "shl": 11}, {"f": "cnt", "w": 3},
                                                             {"f": "last", "w": 1, "shl": 3}]},
           "tail": [[{"f": "pause", "w": 16}]]}
    env = {"ffs": 55, "stop": 14, "pause": 1770}
    got = du.tx_words(fmt, env, bits("010011010000"), ("n", "nw", "ffs", "stop", "pause"), ("wire",))
    # 12 bits in chunks of 5: 01001 10100 00(000); cnt 5, 5, 2; last in the third
    eq(got, [0x8000 | 12, 55 << 8 | 14, 0b01001 << 11 | 5, 0b10100 << 11 | 5, 0b00000 << 11 | 2 | 8, 1770], "words")
    w = [{"f": "d", "w": 8, "rev": 1, "inv": 1}, {"f": "left", "w": 8, "shl": 8}]
    fmt2 = {"head": [], "data": {"src": "wire", "per_word": 8, "word": w}, "tail": []}
    # 1100 0001 0101 -> chunk 0 = 0xC1: reversed 0x83, inverted 0x7C, 4 bits left; chunk 1 = 0101 padded = 0x50
    eq(du.tx_words(fmt2, {}, bits("110000010101"), ("n", "nw"), ("wire",)), [4 << 8 | 0x7C, 0xF5], "rev, inv, left")
    raises(lambda: du.tx_words({"head": [], "tail": []}, {}, [1], ("n",), ("wire",)), what="no data key")
    raises(lambda: du.tx_words(dict(fmt2, data=dict(fmt2["data"], src="raw")), {}, [1], ("n",), ("wire",)),
           what="src raw where the protocol has none")
    raises(lambda: du.tx_words(dict(fmt2, data=dict(fmt2["data"], per_word=17)), {}, [1], ("n",), ("wire",)),
           what="per_word 17")
    raises(lambda: du.tx_words(dict(fmt2, head=[[{"f": "d", "w": 8}]]), {}, [1], ("n",), ("wire",)),
           what="d in a head word")
    raises(lambda: du.tx_words(dict(fmt2, head=[[{"f": "n", "w": 9, "shl": 8}]]), {}, [1], ("n",), ("wire",)),
           what="w + shl > 16")
    one = {"head": [], "data": {"src": "wire", "per_word": 1, "word": [{"f": "d", "w": 1}]}, "tail": []}
    eq(len(du.tx_words(one, {}, [1] * 80, ("n",), ("wire",))), 80, "80 words are allowed")
    raises(lambda: du.tx_words(one, {}, [1] * 81, ("n",), ("wire",)), what="81 words")


@test
def t_util_timeline():
    # PROFILE 1.5: first push PU + 40; start = push + 100; a queued command starts end + pause + 100; a spaced one is
    # pushed at end + pause + 150
    tl = du.timeline(413, [439, 439, 100], [1770, 330, 330], [False, False, True], 340)
    eq(tl["push"], [453, 992 + 1770 + 150, None], "push")
    eq(tl["start"], [553, 3012, 3451 + 330 + 100], "start")
    eq(tl["end"], [992, 3451, 3981], "end")
    eq(tl["run_end"], 4321, "run end")


# ================================================================ EM4305: rows, bits, numbers
@test
def t_em_bits_literal():
    c = lambda s: es.parse_row("k p " + s)["cmds"][0]  # noqa: E731
    eq(es.wire_bits(c("read:5")), bits(EM_READ5), "read:5")
    eq(es.wire_bits(c("read:1")), bits(EM_READ1), "read:1")
    eq(es.wire_bits(c("write:3:DEADBEEF")), bits(EM_WRITE3), "write:3:DEADBEEF")
    eq(es.wire_bits(c("login:12345678")), bits(EM_LOGIN), "login:12345678")
    eq(es.wire_bits(c("disable")), bits(EM_DISABLE), "disable (EM L667-L671: all parity bits 0)")
    eq(es.wire_bits(c("write:4:0002008F")), bits(EM_CFG), "write:4:0002008F")
    eq(es.wire_bits(c("protect:00007FFF"))[:5], bits("0 1100"), "protect code and parity")
    eq([len(es.wire_bits(c(x))) for x in ("read:0", "login:00000000", "protect:00000000", "disable",
                                          "write:0:00000000")], [12, 50, 50, 50, 57], "lengths (EM L606-L607)")


@test
def t_em_parity_definition():
    # EM L597-L603: even row parity per byte, column parity over the four bytes; here by bytes, D0 first
    for word in (0x00000000, 0xFFFFFFFF, 0x12345678, 0xDEADBEEF, 0x80000001, 0x0F1E2D3C, 0xA5A5A5A5, 0x00007FFF):
        got = es.wire_bits({"name": "login", "addr": None, "data": word, "q": False})[5:]
        by = [word >> 8 * i & 0xFF for i in range(4)]
        want = []
        for b in by:
            want += [b >> k & 1 for k in range(8)] + [bin(b).count("1") & 1]
        col = by[0] ^ by[1] ^ by[2] ^ by[3]
        want += [col >> k & 1 for k in range(8)] + [0]
        eq(got, want, f"data structure of {word:08X}")
    for a in range(16):
        got = es.wire_bits({"name": "read", "addr": a, "data": None, "q": False})[5:]
        eq(got, [a & 1, a >> 1 & 1, a >> 2 & 1, a >> 3 & 1, 0, 0, bin(a).count("1") & 1], f"address {a}")


@test
def t_em_raw_bits():
    c = lambda s: es.parse_row("k p " + s)["cmds"][0]  # noqa: E731
    eq(es.raw_bits(c("read:5")), bits("100 1010"), "read:5")
    eq(es.raw_bits(c("write:3:80000001")), bits("010 1100 1" + "0" * 30 + "1"), "write")
    eq(es.raw_bits(c("login:00000003")), bits("001 11" + "0" * 30), "login")


@test
def t_em_numbers():
    # PROFILE 2.3 E1, E6 (typical times EM L126-L131, a bit = 32 periods)
    eq([es.pu(320), es.pu(400), es.pu(268)], [413, 413, 493], "power-up periods")
    c = lambda n: {"name": n, "addr": 0, "data": 0, "q": False}  # noqa: E731
    eq([es.pause(c(n), 320) for n in ("login", "disable", "write", "read", "protect")],
       [330, 330, 1609, 1770, 1961], "pauses at 125 kHz")
    eq([es.pause(c(n), 268) for n in ("login", "write", "read", "protect")], [344, 1872, 1784, 2292],
       "pauses at 149.25 kHz")
    eq([es.pause(c(n), 400) for n in ("login", "write")], [330, 1609], "pauses at 100 kHz count 8-us ticks")


@test
def t_em_timeline():
    r = es.parse_row("E19-gl em125 read:6")
    tl = es.timeline(r)
    eq((tl["start"], tl["end"], tl["run_end"]), ([553], [992], 1332), "E19: 55 + 12 x 32 periods from 553")
    eq(du.FIRST_START_CYCLES + tl["run_end"] * r["per"], 428240, "E19 cycles from START (PROFILE 2.6)")
    tl = es.timeline(es.parse_row("k em125 write:4:0002008F read:4:q"))
    eq((tl["push"], tl["start"], tl["end"], tl["run_end"]), ([453, None], [553, 4141], [2432, 4580], 4920), "queued")
    tl = es.timeline(es.parse_row("k em125 read:1 read:14"))
    eq((tl["push"], tl["start"], tl["end"], tl["run_end"]), ([453, 2912], [553, 3012], [992, 3451], 3791), "spaced")
    r = es.parse_row("k em125s23 write:0:00000000 --tim 55,18,23")
    eq(es.length(r["cmds"][0], r), 55 + 2 * 32 + 55 * 41, "a zero with a stop of 23 is 41 periods (PROFILE 2.3)")


@test
def t_em_rows():
    rs = rows("em4305.txt", es)
    eq(len(rs), 34, "19 rows of the first FINAL, 13 of fix 1 and 2 of list repair 2")
    eq(sorted(k for k in rs if k.endswith("-gl")), ["E19-gl"], "the gate-level row")
    eq(rs["E18-run10"]["sig"], False, "E18 has --sig no")
    eq((rs["E13-s23"]["ffs"], rs["E13-s23"]["on0"], rs["E13-s23"]["stop"]), (55, 18, 23), "E13 timing")
    eq((rs["E15-f100"]["per"], rs["E16-f149"]["per"], rs["E01-read"]["per"]), (400, 268, 320), "carriers")
    eq([c["q"] for c in rs["E08-wr-rd"]["cmds"]], [False, True], "queued flag")
    true(all(r["want"] == "pass" for r in rs.values()), "every row expects PASS")
    raises(lambda: es.parse_row("k p read:16"), what="address 16")
    raises(lambda: es.parse_row("k p write:3:DEADBEE"), what="7 hex digits")
    raises(lambda: es.parse_row("k p read:1:q"), what="first command queued")
    raises(lambda: es.parse_row("k p read:1 --per 321"), what="odd period")
    raises(lambda: es.parse_row("k p read:1 --per 266"), what="151 kHz")
    raises(lambda: es.parse_row("k p login:FFFFFFFF"), what="10 ones in a row need --sig no (PROFILE 2.5)")
    raises(lambda: es.parse_row("k p login:0000007F"), what="9 ones in a row need --sig no")
    eq(es.parse_row("k p login:0000003F")["sig"], True, "8 ones in a row are decodable: 274 periods")
    raises(lambda: es.parse_row("k p"), what="no command")
    raises(lambda: es.parse_row("k p read:1 --want maybe"), what="want")


@test
def t_em_sig_texts_literal():
    r = es.parse_row("k p write:3:DEADBEEF")
    eq(es.sig_texts(r), ["First field stop"] + [str(b) for b in bits(EM_WRITE3)] + ["Write mode exit"]
       + EM_WRITE3_FIELDS, "write (SRD em L267-L305)")
    r = es.parse_row("k p login:12345678 read:5:q")
    eq(es.sig_texts(r), ["First field stop"] + [str(b) for b in bits(EM_LOGIN)] + ["Write mode exit"]
       + EM_LOGIN_FIELDS + ["First field stop"] + [str(b) for b in bits(EM_READ5)] + ["Write mode exit"],
       "login, then a read: bits only (12 bits have no fields)")
    r = es.parse_row("k p read:1")
    eq(es.sig_texts(r), ["First field stop"] + [str(b) for b in bits(EM_READ1)[:11]] + ["Write mode exit"],
       "the last 1 has no field stop: the decoder does not see it")
    r = es.parse_row("k p write:4:0002008F")
    eq(es.sig_texts(r)[59:], EM_CFG_FIELDS, "configuration word (SRD em L97-L133)")


@test
def t_em_sig_pd():
    eq(es.sig_pd(es.parse_row("k p read:1")),
       "em4305:data=coil:coilfreq=125000:first_field_stop=55:w_gap=14:w_one_max=32:w_zero_on_min=14:"
       "w_zero_off_max=24:em4100_decode=off", "PROFILE 2.5")
    true(":coilfreq=100000:" in es.sig_pd(es.parse_row("k p read:1 --per 400")), "100 kHz")
    true(":coilfreq=149253:" in es.sig_pd(es.parse_row("k p read:1 --per 268")), "149.25 kHz: floor(1e9 / 6700)")


@test
def t_em_tx_words():
    r = es.parse_row("k p write:3:DEADBEEF --tim 55,18,23")
    head = [[{"f": "cc", "w": 3, "shl": 13}, {"f": "has_addr", "w": 1, "shl": 12}, {"f": "has_data", "w": 1, "shl": 11},
             {"f": "addr", "w": 4}], [{"f": "pause", "w": 16}], [{"f": "per", "w": 9, "shl": 7}, {"f": "stop", "w": 7}]]
    word = [{"f": "d", "w": 16}]
    wire = {"head": head, "data": {"src": "wire", "per_word": 16, "word": word}, "tail": []}
    raw = {"head": head, "data": {"src": "raw", "per_word": 16, "word": word}, "tail": [[{"f": "n", "w": 8}]]}
    h = [0b010 << 13 | 1 << 12 | 1 << 11 | 3, 1609, 320 << 7 | 23]
    s = "".join(str(b) for b in bits(EM_WRITE3)) + "0" * 7
    eq(es.tx_words(wire, r, r["cmds"][0]), h + [int(s[i:i + 16], 2) for i in range(0, 64, 16)], "wire: 57 bits")
    s = "010" + "1100" + b32(0xDEADBEEF)[::-1] + "0" * 9
    eq(es.tx_words(raw, r, r["cmds"][0]), h + [int(s[i:i + 16], 2) for i in range(0, 48, 16)] + [39], "raw: 39 bits")
    raises(lambda: es.tx_words(dict(wire, head=[[{"f": "sgap", "w": 8}]]), r, r["cmds"][0]), what="a T55xx field")


# ================================================================ T55xx: rows, bits, numbers
@test
def t_t55_bits_literal():
    c = lambda s: ts.parse_row("k p " + s)["cmds"][0]  # noqa: E731
    eq(ts.wire_bits(c("write:0:0:DEADBEEF:3")), bits(T55_WRITE), "standard write")
    eq(ts.wire_bits(c("pwrite:0:12345678:0:CAFEF00D:5")), bits(T55_PWRITE), "protected write")
    eq(ts.wire_bits(c("aor:0:0F0F0F0F")), bits(T55_AOR), "AOR wake-up")
    eq(ts.wire_bits(c("pread:1:89ABCDEF:2")), bits(T55_PREAD), "direct access with password")
    eq(ts.wire_bits(c("read:0:5")), bits("10 0 101"), "direct access")
    eq(ts.wire_bits(c("read:1:2")), bits("11 0 010"), "direct access, page 1")
    eq(ts.wire_bits(c("page:1")), bits("11"), "page 1 regular read")
    eq(ts.wire_bits(c("reset")), bits("00"), "reset")
    eq(ts.wire_bits(c("write:1:1:00000001:7")), bits("11 1 " + "0" * 31 + "1 111"), "page 1, lock, block 7")
    eq([len(ts.wire_bits(c(x))) for x in ("write:0:0:00000000:0", "pwrite:0:00000000:0:00000000:0",
                                          "aor:0:00000000", "pread:0:00000000:0", "read:0:0", "page:0", "reset")],
       [38, 70, 34, 38, 6, 2, 2], "bit counts (ATA L1391-L1403)")


@test
def t_t55_numbers():
    eq([ts.pu(320), ts.pu(400), ts.pu(268)], [375, 375, 448], "3 ms (ATA L929)")
    c = lambda s: ts.parse_row("k p " + s)["cmds"][0]  # noqa: E731
    eq([ts.pause(c(x), 320) for x in ("write:0:0:00000000:0", "pwrite:0:00000000:0:00000000:0", "reset", "read:0:0",
                                      "pread:0:00000000:0", "aor:0:00000000", "page:0")],
       [750, 750, 375, 65, 65, 65, 65], "pauses (PROFILE 3.3 T5)")
    eq([ts.pause(c("write:0:0:00000000:0"), 268), ts.pause(c("reset"), 268)], [896, 448], "at 149.25 kHz")


@test
def t_t55_timeline():
    r = ts.parse_row("T19-gl t55 read:1:2")
    tl = ts.timeline(r)
    eq((tl["start"], tl["end"], tl["run_end"]), ([515], [830], 930), "T19: 15 + 3 x 66 + 3 x 34 from 515")
    eq(du.FIRST_START_CYCLES + tl["run_end"] * r["per"], 299600, "T19 cycles from START (PROFILE 3.6)")
    tl = ts.timeline(ts.parse_row("k t55 write:0:0:A5A5A5A5:1 read:0:1:q"))
    eq((tl["start"], tl["end"], tl["run_end"]), ([515, 3248], [2398, 3531], 3631), "queued behind a write")
    r = ts.parse_row("k t55max write:1:0:F0E1D2C3:1 --tim 50,20,32,64")
    eq(ts.length(r["cmds"][0], r), 50 + 19 * 84 + 19 * 52, "slowest timing: 19 ones, 19 zeros")


@test
def t_t55_rows():
    rs = rows("t55xx.txt", ts)
    eq(len(rs), 32, "19 rows of the first FINAL, 9 of fix 1 and 4 of list repair 2")
    eq(sorted(k for k in rs if k.endswith("-gl")), ["T19-gl"], "the gate-level row")
    eq((rs["T13-min"]["sgap"], rs["T13-min"]["wgap"], rs["T13-min"]["d0"], rs["T13-min"]["d1"]), (8, 8, 16, 48), "T13")
    eq((rs["T15-max"]["sgap"], rs["T15-max"]["wgap"], rs["T15-max"]["d0"], rs["T15-max"]["d1"]), (50, 20, 32, 64), "T15")
    eq((rs["T01-write"]["sgap"], rs["T01-write"]["wgap"], rs["T01-write"]["d0"], rs["T01-write"]["d1"]),
       (15, 10, 24, 56), "nominal (ATA L1058-L1073 typ)")
    eq((rs["T17-f100"]["per"], rs["T18-f149"]["per"]), (400, 268), "carriers")
    true(all(r["want"] == "pass" for r in rs.values()), "every row expects PASS")
    raises(lambda: ts.parse_row("k p write:2:0:00000000:0"), what="page 2")
    raises(lambda: ts.parse_row("k p write:0:0:00000000:8"), what="block 8")
    raises(lambda: ts.parse_row("k p write:0:0:0000000:1"), what="7 hex digits")
    raises(lambda: ts.parse_row("k p page:0:q"), what="first command queued")
    raises(lambda: ts.parse_row("k p reset:1"), what="reset has no value")
    raises(lambda: ts.parse_row("k p"), what="no command")


@test
def t_t55_sig_texts_literal():
    def per_bit(s):
        out = []
        for b in bits(s):
            out += ["Write gap", str(b), "Bit"]
        return out
    r = ts.parse_row("k p write:0:0:DEADBEEF:3")
    eq(ts.sig_texts(r), ["Start gap"] + per_bit(T55_WRITE) + ["Write mode exit", "Opcode: 10", "Lock: 0",
                                                              "Data: DEADBEEF", "Addr: 3"], "write (SRD t55 L220-L233)")
    r = ts.parse_row("k p pwrite:0:12345678:0:CAFEF00D:5")
    eq(ts.sig_texts(r)[-6:], ["Write mode exit", "Opcode: 10", "Password: 12345678", "Lock: 0", "Data: CAFEF00D",
                              "Addr: 5"], "protected write (SRD t55 L191-L207)")
    r = ts.parse_row("k p pread:1:89ABCDEF:2")
    eq(ts.sig_texts(r)[-5:], ["Write mode exit", "Opcode: 11", "Lock: 1", "Data: 13579BDE", "Addr: 2"],
       "38 bits are read as a write: lock = the password's first bit, data = its other 31 bits and the 0")
    r = ts.parse_row("k p write:0:1:00148040:0")
    eq(ts.sig_texts(r)[-14:], ["Write mode exit"] + T55_CFG_FIELDS, "block 0: the configuration (SRD t55 L101-L140)")
    r = ts.parse_row("k p write:0:0:CAFEF00D:7")
    eq(ts.sig_texts(r)[-5:], ["Opcode: 10", "Lock: 0", "Data: CAFEF00D", "Addr: 7", "Password: CAFEF00D"], "block 7")
    r = ts.parse_row("k p read:0:5 page:1:q reset:q")
    eq(ts.sig_texts(r), ["Start gap"] + per_bit("100101") + ["Write mode exit", "Start gap"] + per_bit("11")
       + ["Write mode exit", "Opcode: 11", "Start gap"] + per_bit("00") + ["Write mode exit", "Opcode: 00"],
       "6 bits have no fields; 2 bits the opcode")
    eq(ts.sig_texts(r, tight=(1,)), ["Start gap"] + per_bit("100101") + ["Write mode exit", "Start gap"]
       + per_bit("11") + ["Write gap", "Write mode exit", "Opcode: 11", "Start gap"] + per_bit("00")
       + ["Write mode exit", "Opcode: 00"], "a pause of exactly 65 periods: the next gap is printed first")


@test
def t_t55_sig_pd_and_tx():
    r = ts.parse_row("k p read:0:5 --tim 8,8,16,48")
    eq(ts.sig_pd(r), "t55xx:data=coil:coilfreq=125000:start_gap=8:w_gap=8:w_one_min=47:w_one_max=64:w_zero_min=15:"
       "w_zero_max=32:em4100_decode=off", "PROFILE 3.5")
    fmt = {"head": [[{"f": "sgap", "w": 8, "shl": 8}, {"f": "wgap", "w": 8}], [{"f": "d0", "w": 8, "shl": 8},
                                                                             {"f": "d1", "w": 8}]],
           "data": {"src": "wire", "per_word": 4, "word": [{"f": "d", "w": 4, "shl": 12}, {"f": "cnt", "w": 3}]},
           "tail": [[{"f": "pause", "w": 12}, {"f": "n", "w": 4, "shl": 12}]]}
    eq(ts.tx_words(fmt, r, r["cmds"][0]), [8 << 8 | 8, 16 << 8 | 48, 0b1001 << 12 | 4, 0b0100 << 12 | 2,
                                          6 << 12 | 65], "words of read:0:5")
    raises(lambda: ts.tx_words(dict(fmt, data=dict(fmt["data"], src="raw")), r, r["cmds"][0]), what="no raw source")
    raises(lambda: ts.tx_words(dict(fmt, head=[[{"f": "ffs", "w": 8}]]), r, r["cmds"][0]), what="an EM4305 field")


# ================================================================ the monitor (PROFILE 1.3, 1.4)
@test
def t_mon_measure():
    ch, end = wave([(100, 3 * T), (5, 14 * T + 2), (40, 0)])
    m = mon.measure(ch, end, T)
    eq(m["on_at"], 1000, "the first rise")
    eq([mon.D(b, T) for b in m["bursts"]], [100 * T, 5 * T, 40 * T], "field-on times: first rise to last fall + T/2")
    eq([mon.S(s, T) for s in m["stops"]], [3 * T, 14 * T + 2], "stops: the low less T/2")
    eq((m["open_low"], m["car"]), (None, []), "field on at the end, carrier clean")
    m = mon.measure(ch + [], end + 2 * T, T)
    true(m["open_low"] is not None, "a low longer than T at the end: the field is off")
    eq(mon.measure([(0, 0)], 10**6, T)["on_at"], None, "no field at all")
    eq(mon.measure([(0, 0)], 10**6, T)["bursts"], [], "no burst")
    # a low of exactly T is not a stop (PROFILE 1.3: longer than T), and then a carrier fault
    ch2, end2 = wave([(10, T // 2), (10, 0)])
    m = mon.measure(ch2, end2, T)
    eq((len(m["stops"]), len(m["car"]) > 0), (0, True), "a low of T")
    ch2, end2 = wave([(10, T // 2 + 1), (10, 0)])
    eq(len(mon.measure(ch2, end2, T)["stops"]), 1, "a low of T + 1 ns is a stop of half a period")


@test
def t_mon_carrier():
    def moved(k, d):
        ch, end = wave([(60, 0)])
        return [(t + (d if i > k else 0), v) for i, (t, v) in enumerate(ch)], end + d
    for d, n in ((25, 0), (-25, 0), (26, 0), (27, 1), (-27, 1)):
        ch, end = moved(21, d)                        # one high longer or shorter (C1: T/2 +- 25 ns, 1 ns tolerance)
        eq(len(mon.measure(ch, end, T)["car"]), n, f"a high off by {d} ns")
        ch, end = moved(22, d)                        # one low
        eq(len(mon.measure(ch, end, T)["car"]), n, f"a low off by {d} ns")
    for per, n in ((6700, 0), (10000, 0), (6650, 1), (10050, 1)):
        ch, end = wave([(50, 0)], period=per)
        got = mon.measure(ch, end, per)["car"]
        eq(min(len(got), 1), n, f"a carrier period of {per} ns (C2: 6,666.7 to 10,000 ns)")


@test
def t_em_parse():
    ch, end = wave(em_segs([bits(EM_READ5), bits(EM_WRITE3), bits(EM_READ1)]))
    cmds = eb.parse(mon.measure(ch, end, T), T)
    eq(len(cmds), 3, "three commands")
    eq([(c["name"], c["addr"], c["data"], c["complete"], c["errors"]) for c in cmds],
       [("read", 5, None, True, []), ("write", 3, 0xDEADBEEF, True, []), ("read", 1, None, True, [])], "decoded")
    eq(cmds[0]["bits"], bits(EM_READ5), "bits of the read")
    eq(cmds[2]["bits"], bits(EM_READ1), "the last 1 is counted by time (32 periods of field)")
    eq((cmds[0]["trail"], cmds[2]["trail"]), (0, 1), "ones without a stop at the end")
    eq((cmds[0]["pause_ns"], cmds[1]["pause_ns"], cmds[2]["pause_ns"]), (400 * T, 400 * T, None),
       "the pause runs from the end of the last bit to the next first field stop")
    ch, end = wave(em_segs([bits(EM_READ1), bits(EM_READ5)], pause=1770))
    cmds = eb.parse(mon.measure(ch, end, T), T)
    eq(cmds[0]["pause_ns"], 1770 * T, "behind a last 1 the pause starts 32 periods after the last stop")
    bad = bits(EM_WRITE3)
    bad[20] ^= 1
    ch, end = wave(em_segs([bad]))
    c = eb.parse(mon.measure(ch, end, T), T)[0]
    true(c["complete"] and c["errors"], "a flipped data bit: row or column parity error named")
    ch, end = wave(em_segs([bits("0 1111 0000 0000")]))
    c = eb.parse(mon.measure(ch, end, T), T)[0]
    true(c["name"] is None and c["errors"], "111 is no command code")
    ch, end = wave(em_segs([bits(EM_LOGIN)[:30]], tail=20))
    c = eb.parse(mon.measure(ch, end, T), T)[0]
    eq(c["complete"], False, "a command cut after 30 bits")


@test
def t_t55_parse():
    ch, end = wave(t55_segs([bits(T55_WRITE), bits("100101"), bits("00")]))
    cmds = tb.parse(mon.measure(ch, end, T), T)
    eq([c["bits"] for c in cmds], [bits(T55_WRITE), bits("100101"), bits("00")], "bits by the gap separation")
    eq([c["complete"] for c in cmds], [True, True, True], "closed by more than 64 periods of field")
    eq([c["pause_ns"] for c in cmds], [800 * T, 800 * T, None], "pauses")
    ch, end = wave(t55_segs([bits("11")], d1=40))
    c = tb.parse(mon.measure(ch, end, T), T)[0]
    eq(c["bits"], [None, None], "40 periods are neither a 0 (16-32) nor a 1 (48-64)")
    ch, end = wave(t55_segs([bits("10"), bits("11")], pause=64))
    eq(len(tb.parse(mon.measure(ch, end, T), T)), 1, "64 periods of field do not end a command (ATA L909-L911)")
    ch, end = wave(t55_segs([bits("10"), bits("11")], pause=65))
    cmds = tb.parse(mon.measure(ch, end, T), T)
    eq((len(cmds), cmds[0]["tight"]), (2, True), "65 periods do; the decoder then closes the command at the next gap")
    ch, end = wave(t55_segs([bits("10"), bits("11")], pause=66))
    eq(tb.parse(mon.measure(ch, end, T), T)[0]["tight"], False, "66 periods")
    ch, end = wave(t55_segs([bits("10")], tail=30))
    eq(tb.parse(mon.measure(ch, end, T), T)[0]["complete"], False, "the run ends 30 periods behind the last gap")


# ================================================================ the judges on synthetic runs
@test
def t_em_good_rows():
    for key, r in rows("em4305.txt", es).items():
        cols, info = run("em4305", r["line"])
        eq(fails(cols), [], f"{key}: {[cols[c][1][:1] for c in fails(cols)]}")
        eq((info["cmds"], info["par"]), (len(r["cmds"]), "host"), f"{key}: commands found, parity source")


@test
def t_t55_good_rows():
    for key, r in rows("t55xx.txt", ts).items():
        cols, info = run("t55xx", r["line"])
        eq(fails(cols), [], f"{key}: {[cols[c][1][:1] for c in fails(cols)]}")
        eq(info["cmds"], len(r["cmds"]), f"{key}: commands found")


@test
def t_stub_rows_red():
    for name, proto, sp, n in (("stub-em4305.txt", "em4305", es, 34), ("stub-t55xx.txt", "t55xx", ts, 32)):
        rs = rows(name, sp)
        eq(len(rs), n, f"{name}: every row of the list")
        eq([k[3:] for k in rs], list(rows(name[5:], sp)), f"{name}: the rows of {name[5:]}, in order")
        for key, r in rs.items():
            m = rows(name[5:], sp)[key[3:]]
            eq((r["cmds"], r["per"], r["sig"]), (m["cmds"], m["per"], m["sig"]), f"{key}: the commands of the row")
        for key, r in rs.items():
            pw, res, plan = sy.synth(proto, r, {"silent": True})
            cols, _ = dj.judge(proto, pw, r, res, plan, [])
            eq(du.verdict(cols, r["want"])[:2], ("FAIL", True), f"{key}: red as wanted")
            true("seq" in fails(cols) and cols["rc"][0] == "PASS", f"{key}: {fails(cols)}")
            true("sig" in fails(cols) or not r["sig"], f"{key}: sig green on a silent pad")


@test
def t_ended_early():
    """PROFILE 1.5: a run without field when the first command's words are due is ended there by the bench; the
    judge must call it red in seq with rc green, on the short dump, and never pass a run that was ended early"""
    for proto, sp, line in (("em4305", es, "st em125 write:3:DEADBEEF read:1:q"),
                            ("t55xx", ts, "st t55 write:0:0:DEADBEEF:3 read:0:1:q")):
        r = sp.parse_row(line + " --want red:seq")
        pw, res, plan = sy.synth(proto, r, {"silent": True, "ended_early": True})
        T = r["per"] * du.CLK_NS
        t_push = (sy.S_R + du.FIRST_START_CYCLES) * du.CLK_NS + (sp.pu(r["per"]) + du.FIRST_PUSH) * T
        true(t_push < pw.end_time < t_push + 5000 * du.CLK_NS, f"{proto}: the dump ends behind the first push time")
        true(isinstance(res.get("ended_early"), str) and res["ended_early"], f"{proto}: the result says so")
        cols, _ = dj.judge(proto, pw, r, res, plan, [])
        eq(du.verdict(cols, r["want"])[:2], ("FAIL", True), f"{proto}: red as wanted")
        true(any("ended" in x for x in cols["seq"][1]), f"{proto}: seq names the early end: {cols['seq'][1]}")
        good = sp.parse_row(line)
        pw, res, plan = sy.synth(proto, good)
        res["ended_early"] = "no field at the first command's push"
        cols, _ = dj.judge(proto, pw, good, res, plan, sp.sig_texts(good))
        eq(fails(cols), ["seq"], f"{proto}: a run that was ended early is never a pass")


def pairs(proto, cases):
    for name, line, good, bad, col in cases:
        c, _ = run(proto, line, good)
        eq(fails(c), [], f"{name} at the bound: {[c[x][1][:1] for x in fails(c)]}")
        c, _ = run(proto, line, bad)
        true(col in fails(c), f"{name} 2 ns past the bound: {col} not red ({fails(c)})")


@test
def t_em_tim_pairs():
    W = "k em125 write:3:DEADBEEF"
    Q = "k em125 login:12345678 read:5:q"
    it = lambda *a: {"item": [a]}  # noqa: E731
    pairs("em4305", [
        ("E1 power-up 413", W, {"pu": 413}, {"pu": 413, "item": [(("pu",), "extra", -2)]}, "tim"),
        ("E2 first field stop 55", W, it(("ffs", 0), "off_ns", 55 * T - 1), it(("ffs", 0), "off_ns", 55 * T - 2), "tim"),
        ("E4 stop 14", W, it(("zst", 0, 9), "off_ns", 14 * T - 1), it(("zst", 0, 9), "off_ns", 14 * T - 2), "tim"),
        ("E4 stop 23", "k em125s23 write:3:DEADBEEF --tim 55,18,23", it(("zst", 0, 9), "off_ns", 23 * T + 1),
         it(("zst", 0, 9), "off_ns", 23 * T + 2), "tim"),
        ("E3 r 16", "k em125 write:3:DEADBEEF --tim 55,16,14", it(("zon", 0, 0), "extra", -1),
         it(("zon", 0, 0), "extra", -2), "tim"),
        ("E6 pause 330 behind a login", Q, None, it(("pause", 0), "extra", -2), "tim"),
        ("E6 pause 1770 behind a read that ends in a 1", "k em125 read:1 read:2:q", None,
         it(("pause", 0), "extra", -2), "tim"),
        ("E6 pause 1609 behind a write", "k em125 write:4:0002008F read:4:q", None, it(("pause", 0), "extra", -2), "tim"),
        ("E6 pause 1961 behind a protect", "k em125 protect:00000001 read:15:q", None,
         it(("pause", 0), "extra", -2), "tim"),
    ])
    c, _ = run("em4305", "k em125 write:3:DEADBEEF --tim 55,31,14")
    eq(fails(c), [], "a stop that begins 31 periods into the bit is inside MOD_ON")
    c, _ = run("em4305", "k em125 write:3:DEADBEEF --tim 55,32,14")
    true("tim" in fails(c), "a stop that begins 32 periods into the bit is too late (E3)")


@test
def t_em_set_pairs():
    W = "k em125 write:3:DEADBEEF"
    it = lambda *a: {"item": [a]}  # noqa: E731
    pairs("em4305", [
        ("first field stop 55 + 0.5", W, it(("ffs", 0), "off_ns", 55 * T + T // 2 + 1),
         it(("ffs", 0), "off_ns", 55 * T + T // 2 + 2), "set"),
        ("stop 14 + 0.5", W, it(("zst", 0, 9), "off_ns", 14 * T + T // 2 + 1),
         it(("zst", 0, 9), "off_ns", 14 * T + T // 2 + 2), "set"),
        ("stop 23 - 0.5", "k em125s23 write:3:DEADBEEF --tim 55,18,23", it(("zst", 0, 9), "off_ns", 22 * T + T // 2 - 1),
         it(("zst", 0, 9), "off_ns", 22 * T + T // 2 - 2), "set"),
    ])
    for on, n in ((18, 0), (17, 1), (19, 1)):
        c, _ = run("em4305", W, {"item": [(("zon", 0, 7), "on", on)]})
        eq(fails(c), ["set"] * n, f"a zero whose field-on part is {on} periods where the row says 18")
    c, _ = run("em4305", W, {"item": [(("one", 0, 2), "on", 33)]})
    eq(fails(c), ["set"], "a 1 of 33 periods shifts the next stop by one period")
    c, _ = run("em4305", W, {"tim": {"stop": 16}})
    eq(fails(c), ["set"], "stops of 16 where the row says 14: inside the data-sheet window, not the row's value")


@test
def t_em_seq_cases():
    W = "k em125 write:3:DEADBEEF"
    good = bits(EM_WRITE3)
    for i in (0, 4, 9, 11, 20, 47, 50, 56):
        b = list(good)
        b[i] ^= 1
        c, _ = run("em4305", W, {"bits": {0: b}})
        true("seq" in fails(c), f"bit {i} flipped: seq not red ({fails(c)})")
    c, _ = run("em4305", W, {"bits": {0: good[:56]}})
    true("seq" in fails(c), "a bit missing")
    c, _ = run("em4305", W, {"bits": {0: good + [0]}})
    true("seq" in fails(c), "a bit added")
    c, _ = run("em4305", "k em125 read:5 read:6:q", {"drop_cmd": 1})
    true("seq" in fails(c), "the second command never sent")
    c, _ = run("em4305", W, {"tail_stop": 14 * T})
    true("seq" in fails(c), "a field stop behind the last command")
    c, _ = run("em4305", W, {"off_end": True})
    true("seq" in fails(c), "the field goes off at the end")
    c, _ = run("em4305", W, {"short": [[0, 2]]})
    true("seq" in fails(c), "two words of the command were not taken")
    c, i = run("em4305", "k em125 read:1")
    eq((fails(c), i["cmds"]), ([], 1), "a read that ends in a 1")
    c, _ = run("em4305", "k em125 read:1", {"last_burst": 20})
    true("seq" in fails(c), "the run ends before the last 1 is over")


@test
def t_t55_tim_pairs():
    W = "k t55 write:0:0:DEADBEEF:3"
    MIN = "k t55min write:0:1:0F1E2D3C:6 --tim 8,8,16,48"
    MAX = "k t55max write:1:0:F0E1D2C3:1 --tim 50,20,32,64"
    it = lambda *a: {"item": [a]}  # noqa: E731
    # bit 0 of both commands is a 1; bit 1 of MIN and bit 2 of MAX are 0
    pairs("t55xx", [
        ("T1 power-up 375", W, {"pu": 375}, {"pu": 375, "item": [(("pu",), "extra", -2)]}, "tim"),
        ("T2 start gap 8", MIN, it(("sgap", 0), "off_ns", 8 * T - 1), it(("sgap", 0), "off_ns", 8 * T - 2), "tim"),
        ("T2 start gap 50", MAX, it(("sgap", 0), "off_ns", 50 * T + 1), it(("sgap", 0), "off_ns", 50 * T + 2), "tim"),
        ("T4 write gap 8", MIN, it(("wgap", 0, 5), "off_ns", 8 * T - 1), it(("wgap", 0, 5), "off_ns", 8 * T - 2), "tim"),
        ("T4 write gap 20", MAX, it(("wgap", 0, 5), "off_ns", 20 * T + 1), it(("wgap", 0, 5), "off_ns", 20 * T + 2), "tim"),
        ("T4 the gap behind the last bit", MAX, it(("wgap", 0, 37), "off_ns", 20 * T + 1),
         it(("wgap", 0, 37), "off_ns", 20 * T + 2), "tim"),
        ("T3 d0 16", MIN, it(("bit", 0, 1), "extra", -1), it(("bit", 0, 1), "extra", -2), "tim"),
        ("T3 d0 32", MAX, it(("bit", 0, 2), "extra", 1), it(("bit", 0, 2), "extra", 2), "tim"),
        ("T3 d1 48", MIN, it(("bit", 0, 0), "extra", -1), it(("bit", 0, 0), "extra", -2), "tim"),
        ("T3 d1 64: more ends the command", MAX, it(("bit", 0, 0), "extra", 1), it(("bit", 0, 0), "extra", 2), "seq"),
        ("T5 pause 750 behind a write", "k t55 write:0:0:A5A5A5A5:1 read:0:1:q", None,
         it(("pause", 0), "extra", -2), "tim"),
        ("T5 pause 375 behind a reset", "k t55 reset read:0:1:q", None, it(("pause", 0), "extra", -2), "tim"),
    ])
    c, _ = run("t55xx", "k t55 page:0 page:1:q")
    eq(fails(c), [], "65 periods between two page reads")
    c, _ = run("t55xx", "k t55 page:0 page:1:q", {"pause": {0: 64}})
    true("seq" in fails(c), "64 periods do not end the first command: one command of other bits")


@test
def t_t55_set_and_seq():
    W = "k t55 write:0:0:DEADBEEF:3"
    it = lambda *a: {"item": [a]}  # noqa: E731
    pairs("t55xx", [
        ("start gap 15 + 0.5", W, it(("sgap", 0), "off_ns", 15 * T + T // 2 + 1),
         it(("sgap", 0), "off_ns", 15 * T + T // 2 + 2), "set"),
        ("write gap 10 - 0.5", W, it(("wgap", 0, 3), "off_ns", 9 * T + T // 2 - 1),
         it(("wgap", 0, 3), "off_ns", 9 * T + T // 2 - 2), "set"),
    ])
    for tim, n in (({"d0": 25}, 1), ({"d1": 55}, 1), ({"wgap": 12}, 1), ({"sgap": 17}, 1), ({}, 0)):
        c, _ = run("t55xx", W, {"tim": tim})
        eq(fails(c), ["set"] * n, f"timing {tim} where the row says 15,10,24,56: inside the windows")
    good = bits(T55_WRITE)
    for i in (0, 1, 2, 17, 34, 37):
        b = list(good)
        b[i] ^= 1
        c, _ = run("t55xx", W, {"bits": {0: b}})
        true("seq" in fails(c), f"bit {i} flipped: seq not red ({fails(c)})")
    c, _ = run("t55xx", W, {"bits": {0: good[:37]}})
    true("seq" in fails(c), "a bit missing")
    c, _ = run("t55xx", W, {"item": [(("wgap", 0, 37), "del", 0)]})
    true("seq" in fails(c), "no write gap behind the last bit")
    c, _ = run("t55xx", W, {"tail_stop": 10 * T})
    true("seq" in fails(c), "a gap behind the last command")
    c, _ = run("t55xx", W, {"item": [(("bit", 0, 5), "on", 40)]})
    true("seq" in fails(c) and "tim" in fails(c), "a gap separation of 40 periods is no bit")


@test
def t_common_columns():
    for proto, line in (("em4305", "k em125 write:3:DEADBEEF"), ("t55xx", "k t55 write:0:0:DEADBEEF:3")):
        for fault, col in (({"half": (300, 27)}, "car"), ({"lowhalf": (300, 27)}, "car"), ({"T": 6620}, "car"),
                           ({"late_on": True}, "car"), ({"high0": True}, "car"),
                           ({"pad": "uo_out_5"}, "drv"), ({"pad": "uio_oe_3"}, "drv"), ({"pad": "uo_out_0"}, "drv"),
                           ({"pops": [0x1234]}, "rx"), ({"rx_avail": 1}, "rx"),
                           ({"flags": 0x10}, "hyg"), ({"flags": 0x08}, "hyg"), ({"hif_err": 1}, "hyg"),
                           ({"incomplete": True}, "rc"), ({"mon": "drop"}, "rc"), ({"mon": "shift"}, "rc"),
                           ({"tx": "alter"}, "rc"), ({"peer_error": "x"}, "rc")):
            c, _ = run(proto, line, fault)
            true(col in fails(c), f"{proto} {fault}: {col} not red ({fails(c)})")
        c, _ = run(proto, line, {"half": (300, 25)})
        eq(fails(c), [], f"{proto}: one high 25 ns longer is inside C1")
        c, _ = run(proto, line, {"pad": "uio_out_3"})
        eq(fails(c), [], f"{proto}: uio_out may move while its output enable is 0")
    c, i = run("em4305", "k em125 write:3:DEADBEEF", {"src": "raw"})
    eq((fails(c), i["par"]), ([], "chip"), "a plan with src raw: par=chip")
    c, i = run("em4305", "k em125 login:FFFFFFFF --sig no")
    eq((fails(c), i["sig"]), ([], "na"), "--sig no: column sig not run, said so")
    c, _ = run("em4305", "k em125 write:3:DEADBEEF", {"plan_fmt": {"head": [], "tail": []}})
    true("rc" in fails(c), "a plan whose tx_format is not well formed")


@test
def t_sig_compare():
    r = es.parse_row("k em125 write:3:DEADBEEF")
    pw, res, plan = sy.synth("em4305", r)
    want = es.sig_texts(r)
    for texts, n in ((want, 0), (want[:-1], 1), (want + ["0"], 1), ([], 1),
                     (want[:30] + ["1" if want[30] == "0" else "0"] + want[31:], 1)):
        c, _ = dj.judge("em4305", pw, r, res, plan, texts)
        eq(fails(c), ["sig"] * n, f"{len(texts)} texts")
    c, _ = dj.judge("em4305", pw, r, res, plan, None)
    eq(fails(c), ["sig"], "sigrok not run is not a pass")


@test
def t_sig_tool_failure():
    """a decoder run that fails (sigrok-cli error, no output it can parse) is a red sig column with the reason,
    and the other columns are still judged"""
    r = es.parse_row("k em125 write:3:DEADBEEF")
    pw, res, plan = sy.synth("em4305", r)

    def boom(*a):
        raise RuntimeError("sigrok-cli -P em4305: rc=1 no samples")
    texts = dj.sig_texts_or_error("em4305", pw, ".", r, boom)
    true(isinstance(texts, list) and len(texts) == 1 and texts[0].startswith("sigrok failed: RuntimeError"),
         f"a failed decoder run: {texts!r}")
    c, _ = dj.judge("em4305", pw, r, res, plan, texts)
    eq(fails(c), ["sig"], "a failed decoder run")
    eq(dj.sig_texts_or_error("em4305", pw, ".", r, lambda *a: ["First field stop"]), ["First field stop"], "a run")


# ================================================================ the real decoders through the shim
@test
def t_srd_em_rows():
    need_srd()
    for key, r in rows("em4305.txt", es).items():
        cols, info = run("em4305", r["line"], shim=True)
        eq(fails(cols), [], f"{key}: {[cols[c][1][:1] for c in fails(cols)]}")
        eq(info["sig"], "ok" if r["sig"] else "na", f"{key}: sig")


@test
def t_srd_t55_rows():
    need_srd()
    for key, r in rows("t55xx.txt", ts).items():
        cols, _ = run("t55xx", r["line"], shim=True)
        eq(fails(cols), [], f"{key}: {[cols[c][1][:1] for c in fails(cols)]}")


@test
def t_srd_em_wrong():
    need_srd()
    W = "k em125 write:3:DEADBEEF"
    b = bits(EM_WRITE3)
    b[20] ^= 1
    for name, fault in (("one data bit", {"bits": {0: b}}), ("a first field stop of 54", {"tim": {"ffs": 54}}),
                        ("one stop of 13", {"item": [(("zst", 0, 9), "off_ns", 13 * T)]}),
                        ("one stop of 24", {"item": [(("zst", 0, 16), "off_ns", 24 * T)]}),
                        ("one stop missing", {"item": [(("zst", 0, 9), "del", 0)]}),
                        ("a queued command 250 periods behind a login", None)):
        if fault is None:
            c, _ = run("em4305", "k em125 login:12345678 read:5:q", {"pause": {0: 250}}, shim=True)
        else:
            c, _ = run("em4305", W, fault, shim=True)
        true("sig" in fails(c), f"{name}: sig not red ({fails(c)})")
    c, _ = run("em4305", "k em125s23 write:3:DEADBEEF --tim 55,18,23", shim=True)
    eq(fails(c), [], "stops of 23")
    c, _ = run("em4305", "k em125 login:0000003F", shim=True)
    eq(fails(c), [], "8 ones in a row")
    c, i = run("em4305", "k em125 login:0000007F --sig no", shim=True)
    eq((fails(c), i["sig"]), ([], "na"), "9 ones in a row: outside the decoder, --sig no")
    r = es.parse_row("k em125 login:0000007F --sig no")
    pw, _, _ = sy.synth("em4305", r)
    true(srd_texts("em4305", r, pw) != es.sig_texts_bits([es.wire_bits(r["cmds"][0])]),
         "the decoder does close a command with 9 ones in a row early (PROFILE 2.5)")


@test
def t_srd_t55_wrong():
    need_srd()
    W = "k t55 write:0:0:DEADBEEF:3"
    b = bits(T55_WRITE)
    b[17] ^= 1
    for name, fault in (("one bit", {"bits": {0: b}}), ("a start gap of 7", {"tim": {"sgap": 7}}),
                        ("one write gap of 7", {"item": [(("wgap", 0, 9), "off_ns", 7 * T)]}),
                        ("a 0 of 15", {"item": [(("bit", 0, 2), "on", 15)]}),
                        ("a 0 of 33", {"item": [(("bit", 0, 2), "on", 33)]}),
                        ("a 1 of 47", {"item": [(("bit", 0, 0), "on", 47)]}),
                        ("a 1 of 65", {"item": [(("bit", 0, 0), "on", 65)]}),
                        ("no gap behind the last bit", {"item": [(("wgap", 0, 37), "del", 0)]})):
        c, _ = run("t55xx", W, fault, shim=True)
        true("sig" in fails(c), f"{name}: sig not red ({fails(c)})")
    for line in ("k t55min write:0:1:0F1E2D3C:6 --tim 8,8,16,48", "k t55max write:1:0:F0E1D2C3:1 --tim 50,20,32,64",
                 "k t55 page:0 page:1:q", "k t55f149 page:0 page:1:q --per 268", "k t55f100 page:0 reset:q --per 400"):
        c, _ = run("t55xx", line, shim=True)
        eq(fails(c), [], f"{line}: {[c[x][1][:1] for x in fails(c)]}")
    c, _ = run("t55xx", "k t55 page:0 page:1:q", {"pause": {0: 66}}, shim=True)
    eq(fails(c), [], "a pause of 66 periods: the decoder closes the command inside the pause")


# ================================================================ fix 1: the lists against wrong chips; the coverage table
# The pause a command leaves behind it, periods (PROFILE 2.3 E6: EM L1001-L1012 at min(T, 8 us); 3.3 T5: ATA
# L1112-L1118, L2064-L2071), per carrier; EM4305 Read Word by its last bit (the address parity).
EM_PAUSE = {320: {"login": 330, "disable": 330, "write": 1609, "read0": 1770, "read1": 1770, "protect": 1961},
            400: {"login": 330, "disable": 330, "write": 1609, "read0": 1770, "read1": 1770, "protect": 1961},
            268: {"login": 344, "disable": 344, "write": 1872, "read0": 1784, "read1": 1784, "protect": 2292}}
T55_PAUSE = {320: {"write": 750, "pwrite": 750, "reset": 375, "aor": 65, "pread": 65, "read": 65, "page": 65},
             400: {"write": 750, "pwrite": 750, "reset": 375, "aor": 65, "pread": 65, "read": 65, "page": 65},
             268: {"write": 896, "pwrite": 896, "reset": 448, "aor": 65, "pread": 65, "read": 65, "page": 65}}
EM_READ_ENDS_1 = (1, 2, 4, 7, 8, 11, 13, 14)        # odd address parity: the command ends in a 1 (PROFILE 2.2)
OLD_ROWS = {"em4305.txt": "54703d12e20375511399792faebd1403c6bee76f1090d7e04e7498fcf85bad1f",
            "t55xx.txt": "95e05816e0de5ee85348d1bb7d8ff93fda489eb7408aeffec9e5cc5c52115068"}
NOMINAL = {"em4305": {"em125": 320, "em100": 400, "em149": 268}, "t55xx": {"t55": 320, "t55f100": 400, "t55f149": 268}}
EDGE = {"em4305": ("em125s23",), "t55xx": ("t55min", "t55max")}


def kind_of(proto, c):
    if proto == "em4305" and c["name"] == "read":
        return "read1" if c["addr"] in EM_READ_ENDS_1 else "read0"
    return c["name"]


def red_rows(proto, name, sp, fault_of, col):
    """the rows of a mandatory list that are red in col on the chip fault_of(row) (None: the row does not ask the
    chip for the wrong thing)"""
    out = []
    for key, r in rows(name, sp).items():
        fault = fault_of(r)
        if fault:
            cols, _ = run(proto, r["line"], fault)
            if set(col.split("|")) & set(fails(cols)):
                out.append(key)
    return out


def queued_links(proto, r, table, pick=None):
    """{k: the pause bound behind command k} for the commands followed by a queued one"""
    c = r["cmds"]
    return {k: table[r["per"]][kind_of(proto, c[k])] for k in range(len(c) - 1)
            if c[k + 1]["q"] and (pick is None or kind_of(proto, c[k]) == pick)}


@test
def t_f1_pause_per_command_and_carrier():
    """F1 a-e as ruled (size B): a chip whose own pause behind ONE command at ONE nominal plan is one period short
    is red on a mandatory row (and the list is green on the right chip: t_em_good_rows, t_t55_good_rows)"""
    miss = []
    for proto, name, sp, table in (("em4305", "em4305.txt", es, EM_PAUSE), ("t55xx", "t55xx.txt", ts, T55_PAUSE)):
        for plan, per in NOMINAL[proto].items():
            for kind in table[per]:
                def fault_of(r):
                    if r["plan"] != plan:
                        return None
                    ks = queued_links(proto, r, table, kind)
                    return {"pause": {k: n - 1 for k, n in ks.items()}} if ks else None
                # T55xx, 64 periods behind a short command: the next start gap is read as one more write gap (seq)
                if not red_rows(proto, name, sp, fault_of, "seq" if table[per][kind] == 65 else "tim"):
                    miss.append(f"{plan}/{kind}")
    eq(miss, [], "pauses that no mandatory row has on the air as the chip's own work")


@test
def t_f1_narrow_field_and_time():
    """the flows of F1 a-c: one plan whose pause field is too narrow for its own largest pause (the tester's real
    chip: 8 bits in t55f149; 9 bits in em149), and a chip that keeps every pause as a time (20 % short at 100 kHz)"""
    miss = []
    for proto, name, sp, table in (("em4305", "em4305.txt", es, EM_PAUSE), ("t55xx", "t55xx.txt", ts, T55_PAUSE)):
        for plan in list(NOMINAL[proto]) + list(EDGE[proto]):
            for width in range(6, 12):
                def fault_of(r):
                    if r["plan"] != plan:
                        return None
                    m = {k: n % (1 << width) for k, n in queued_links(proto, r, table).items() if n >= (1 << width)}
                    return {"pause": m} if m else None
                big = max(table[NOMINAL[proto].get(plan, 320)].values())
                if big >= (1 << width) and not red_rows(proto, name, sp, fault_of, "tim"):
                    miss.append(f"{plan}: a pause field of {width} bits")
        plan = [p for p, per in NOMINAL[proto].items() if per == 400][0]

        def fault_of(r):
            if r["plan"] != plan:
                return None
            ks = queued_links(proto, r, table)
            return {"pause": {k: -(-n * 8000 // 10000) for k, n in ks.items()}} if ks else None
        if not red_rows(proto, name, sp, fault_of, "tim"):
            miss.append(f"{plan}: the pause kept as time")
    eq(miss, [], "flow faults of one plan that pass every mandatory row")


@test
def t_f1_entry_states_and_runs():
    """the start of a command entered from each state (behind power-up, behind a queued pause, behind a spaced
    pause) at each plan the lists can ask; a run of ones of every legal length (1 to 16; EM4305)"""
    miss = []
    for proto, name, sp, lab in (("em4305", "em4305.txt", es, "ffs"), ("t55xx", "t55xx.txt", ts, "sgap")):
        for plan in list(NOMINAL[proto]) + list(EDGE[proto]):
            for state in ("first", "queued", "spaced"):
                def fault_of(r):
                    if r["plan"] != plan:
                        return None
                    ks = [k for k, c in enumerate(r["cmds"]) if (k == 0) == (state == "first")
                          and (k == 0 or c["q"] == (state == "queued"))]
                    T_ = r["per"] * 25
                    return {"item": [((lab, k), "off_ns", (r[lab] + 1) * T_) for k in ks]} if ks else None
                if not red_rows(proto, name, sp, fault_of, "set"):
                    miss.append(f"{plan}/{state}")
    for n in range(1, 17):
        def fault_of(r):
            for k, c in enumerate(r["cmds"]):
                b = es.wire_bits(c)
                for i in range(len(b) - n):
                    if all(b[i:i + n]) and not b[i + n] and (i == 0 or not b[i - 1]):
                        return {"item": [(("one", k, i + n - 1), "on", 31)]}
            return None
        if not red_rows("em4305", "em4305.txt", es, fault_of, "set"):
            miss.append(f"a run of {n} ones")
    eq(miss, [], "entry states and runs that no mandatory row has")


@test
def t_q1_c1_relaxes_no_other_bound():
    """Q1 of the blind round (PROFILE 1.4, decided from the sources): C1's 25 ns is the tolerance of column car and
    of nothing else. The data sheets count field clocks and give no tolerance of an edge; every other bound is judged
    as measured (1 ns). The tester's two cases, with this file's own wave builder."""
    r = es.parse_row("k em125 read:5")
    ch, end = wave(em_segs([bits(EM_READ5)]))
    m = mon.measure(ch, end, T)
    eq((m["car"], eb.check(m, r)["tim"]), ([], []), "the right wave")
    for d, red in ((25, True), (-25, False)):
        dch = [(t + d if v == 0 and i else t, v) for i, (t, v) in enumerate(ch)]       # every high d ns longer
        m = mon.measure(dch, end, T)
        eq(m["car"], [], f"every high {d:+d} ns, the period kept: inside C1")
        eq([mon.S(x, T) for x in m["stops"]][0], 55 * T - d, "the first field stop is measured from the last fall")
        tim = eb.check(m, r)["tim"]
        eq(bool(tim), red, f"every high {d:+d} ns on a row that sits on E2's lower bound: {tim[:1]}")
        true(not red or "E2" in tim[0], "E2 is the bound that is missed (55 periods less 25 ns)")
    for per, n in ((10000, 1), (8000, 0)):
        c2, e2 = wave([(60, 0)], period=per)
        c2 = [(t + (25 if i > 21 else 0), v) for i, (t, v) in enumerate(c2)]              # one high 25 ns long
        got = mon.measure(c2, e2 + 25, per)["car"]
        eq(min(len(got), 1), n, f"one half period 25 ns long at a period of {per} ns: C2 is judged per period")
        true(n == 0 or "C2" in got[0], f"{got[:1]}")


RAW_HEAD = [[{"f": "cc", "w": 3, "shl": 13}, {"f": "has_addr", "w": 1, "shl": 12}, {"f": "has_data", "w": 1, "shl": 11},
             {"f": "addr", "w": 4}], [{"f": "pause", "w": 16}], [{"f": "n", "w": 8, "shl": 8}, {"f": "nw", "w": 8}]]


def raw_plan(head, per_word=8, tail=()):
    return {"tx_format": {"head": head, "data": {"src": "raw", "per_word": per_word,
                                                 "word": [{"f": "d", "w": per_word}, {"f": "last", "w": 1, "shl": 15}]},
                          "tail": list(tail)}}


def run_plan(line, plan):
    """the judge on the synthetic run of an EM4305 row whose words went through another plan"""
    row = es.parse_row(line)
    pw, res, _ = sy.synth("em4305", row)
    res = dict(res, tx_words=[es.tx_words(plan["tx_format"], row, c) for c in row["cmds"]])
    return dj.judge("em4305", pw, row, res, plan, dj.sig_expected("em4305", row, pw))


@test
def t_par_label():
    """par= says who makes the EM4305 parity (PROFILE 2.4). A src: raw plan whose pushed words carry a bit that
    follows a parity bit of 2.2 over commands in which everything else varies hands that parity over: par=chip?
    (the blind round's note: head part cc * 2 + 6, bit 3 = the command parity)"""
    line = "k em125raw login:12345678 read:5:q"
    r = es.parse_row(line)
    honest = raw_plan(RAW_HEAD)
    eq(es.host_parity(honest["tx_format"], r), [], "an honest raw plan: no pushed bit follows a parity bit")
    cols, info = run_plan(line, honest)
    eq((fails(cols), info["par"]), ([], "chip"), "honest raw plan")
    for per_word in (1, 3, 5, 16):
        eq(es.host_parity(raw_plan(RAW_HEAD, per_word)["tx_format"], r), [], f"honest, {per_word} raw bits per word")
    trick = raw_plan(RAW_HEAD + [[{"f": "cc", "mul": 2, "add": 6, "w": 4}]])
    w = [es.tx_words(trick["tx_format"], r, es.parse_row(f"k p {c}")["cmds"][0])[3] >> 3 & 1
         for c in ("login:00000000", "write:0:00000000", "read:0", "protect:00000000", "disable")]
    eq(w, [1, 1, 1, 0, 0], "the tester's part: bit 3 is the command parity of the five codes (PROFILE 2.2)")
    got = es.host_parity(trick["tx_format"], r)
    true(len(got) == 1 and got[0].startswith("command parity") and "head[3] bit 3" in got[0], f"{got}")
    cols, info = run_plan(line, trick)
    eq((fails(cols), info["par"], info.get("par_hint")), ([], "chip?", got), "the label says so; no column changes")
    inv = raw_plan(RAW_HEAD, tail=[[{"f": "cc", "mul": 2, "add": 6, "w": 4, "inv": 1, "shl": 9}]])
    true("tail[0] bit 12" in es.host_parity(inv["tx_format"], r)[0], "inverted, in a tail word")
    cols, info = run_plan("k em125 read:5", {"tx_format": {"head": [[{"f": "cc", "w": 3}]],
                                                             "data": {"src": "wire", "per_word": 8,
                                                                      "word": [{"f": "d", "w": 8}]}, "tail": []}})
    eq((fails(cols), info["par"], es.host_parity({"head": [], "data": None, "tail": []}, r)), ([], "host", []),
       "src: wire: the host hands every bit, parity included")


@test
def t_cover_old_rows():
    import hashlib
    for name, sp, proto in (("em4305.txt", es, "em4305"), ("t55xx.txt", ts, "t55xx")):
        lines = [r["line"] for r in rows(name, sp).values()]
        true(len(lines) > 19, f"{name}: rows behind the first 19")
        for what, ls in (("the list", lines[:19]), ("d1cover.BASE", dc.BASE.get(proto, []))):
            eq(hashlib.sha256(("\n".join(ls) + "\n").encode()).hexdigest(), OLD_ROWS[name],
               f"{name}: {what}: the 19 rows of commit ddd0f5dd0, same lines, same order")


@test
def t_cover_points():
    for proto, name, npause, nbits in (("em4305", "em4305.txt", 24, 2 * (12 + 57 + 50 + 50 + 50)),
                                       ("t55xx", "t55xx.txt", 35, 2 * (38 + 70 + 34 + 38 + 6 + 2 + 2))):
        now = dc.evaluate(proto, dc.read_rows(proto))
        old = dc.evaluate(proto, dc.read_rows(proto, dc.BASE[proto]), False)
        ids = [p["id"] for p in now]
        eq(len(set(ids)), len(ids), f"{proto}: point names are unique")
        eq(sum(1 for i in ids if i.startswith("pause/") and i.endswith(":-1")), npause,
           f"{proto}: a pause place per plan and command")
        true(nbits * 0.7 < sum(1 for i in ids if i.startswith("bit/")) <= nbits, f"{proto}: a point per bit and value")
        # the dictionary is fixed per kind of place: every counted place has the same behaviours
        for fam, want in (("pause", {"-1", "+1", "narrow"}), ("pu", {"-1", "+1", "narrow"}), ("first", {"-1", "+1", "narrow"}),
                          ("nmax", {"-1", "+1", "narrow"}), ("count", {"-1", "+1", "narrow"})):
            places = {}
            for p in now:
                if p["fam"] == fam:
                    places.setdefault(p["place"], set()).add(p["beh"])
            true(places and all(b - {"time"} == want for b in places.values()), f"{proto}: behaviours of {fam}: {places}")
            for pl, b in places.items():
                if fam in ("pause", "pu") and pl.split("/")[1] in ("em100", "t55f100"):
                    true("time" in b, f"{pl}: kept as time is a behaviour at 100 kHz")
        eq([p["id"] for p in now if p["status"] == "OPEN"], [], f"{proto}: uncovered points that no reduction takes")
        keys = set(rows(name, {"em4305": es, "t55xx": ts}[proto]))
        for p in now:
            if p["status"] == "row":
                true(p["row"] in keys and p["cols"], f"{p['id']}: {p['row']} {p['cols']}")
            elif p["status"] == "equivalent":
                true(p["searched"] > 0 and p["witness"] is None and p["fn"] is not None,
                     f"{p['id']}: equivalent is the result of a search, never a label")
            elif p["status"] == "reduced":
                true(p["red"] in ("R1", "R6", "R7") and p["red"] in dc.RED and p["witness"] and p["cols"],
                     f"{p['id']}: a reduced point is uncovered: it names its reduction and a witness row")
            elif p["status"] == "bench":
                true(p["fam"] == "pu" and p["bench"] and p["row"] is None,
                     f"{p['id']}: only the PU constant is 'not showable on this bench', and it names no row as its own")
            else:
                true(p["status"] == "limit" and p["limit"] and p["fn"] is None, f"{p['id']}: {p['status']}")
        was = {p["id"] for p in old if p["status"] != "row"}
        f1 = {"em4305": ["pause/em149/write:-1", "pause/em149/read0:-1", "pause/em149/protect:narrow",
                         "pause/em100/login:-1", "pause/em100/write:time", "pause/em125/disable:-1",
                         "pause/em125/read0:-1"],
              "t55xx": ["pause/t55f149/reset:-1", "pause/t55f149/reset:narrow", "pause/t55f149/write:narrow",
                        "pause/t55f100/reset:-1", "pause/t55f100/write:time", "pause/t55/pwrite:-1", "pause/t55/aor:-1"]}[proto]
        eq([i for i in f1 if i not in was], [], f"{proto}: the parts of F1 are points without a row at ddd0f5dd0")
        eq([p["id"] for p in now if p["id"] in f1 and p["status"] != "row"], [], f"{proto}: and have a row now")
        eq(dc.row_rules(proto, dc.read_rows(proto)), [], f"{proto}: row length and queued-link rules")
    long_ = dc.read_rows("em4305", ["x em149 write:1:00000000 write:2:00000000:q read:3:q --per 268"])
    eq(len(dc.row_rules("em4305", long_)), 2, "a row over the cap with a queued link over the link cap is named twice")
    sh = dc.shown()
    eq(sorted({k for k, _, _ in sh}), sorted(dc.RED), "every reduction has its computation")
    eq([t for _, t, ok in sh if not ok], [], "computations behind the reductions that do not hold")


@test
def t_cover_search():
    """'equivalent' and 'uncovered' come from the search of the wrong chip against the right chip over the model's
    rows up to the bound, and the bench's end of the run is part of the model"""
    pts = {p["id"]: p for p in dc.points("em4305")}
    n, wit, red = dc.search("em4305", pts["pause/em125/login:+1"])
    eq((n, wit), (6, None), "a pause one period long: six rows of the search reach it (login, then each command queued)")
    n, wit, red = dc.search("em4305", pts["pause/em100/login:-1"])
    true(n == 1 and wit and wit.startswith("em100 login:") and ":q" in wit and "tim" in red, f"one short: {n} {wit} {red}")
    n, wit, red = dc.search("em4305", pts["stale/pause:larger"])
    true(wit and wit.count(":q") == 2 and "seq" in red, f"a stale longer pause needs three commands: {wit} {red}")
    r = es.parse_row("k em125 read:3 disable:q read:1:q")
    eq(dc.judge("em4305", r, {"pause": {1: 331}}), [], "one period late: inside the bench's patience")
    eq(dc.judge("em4305", r, {"pause": {1: 1770}}), ["seq", "sig"], "1,440 periods late: the bench's dump ends "
       "before the last command does (PROFILE 1.5: 100 periods of patience, 340 of tail); the decoder's texts end "
       "there too (list repair 2: the model has the decoder's end)")
    eq(dc.judge("em4305", r, None), [], "the right chip")


@test
def t_cover_wrong_there_only():
    """the wrong chip of a point leaves every row alone that does not reach the point (fault None), and on a row it
    reaches it differs from the right chip (the wave is another one)"""
    for proto in ("em4305", "t55xx"):
        rs = dc.read_rows(proto)
        n = 0
        for p in dc.points(proto):
            if p["fn"] is None:
                continue
            for r in rs:
                f = p["fn"](r)
                if p["plan"] and r["plan"] != p["plan"]:
                    eq(f, None, f"{p['id']} on {r['key']}: another plan's row")
                if f is not None and p["fam"] in ("pause", "pmax", "first", "bit", "run") and n % 7 == 0:
                    a, b = sy.edges(proto, r)[0], sy.edges(proto, r, f)[0]
                    true(a != b, f"{p['id']} on {r['key']}: the wrong chip's wave is the right chip's")
                n += f is not None
        true(n > 1000, f"{proto}: {n} (point, row) pairs")


RAND_PIN = {"em4305": "b0227d5c2e5b7259337e7d27437e851702bbf3bbf56432c0aa6e3d59d96ac2db",
            "t55xx": "d5eadd7b28e2fc76b44a37426ddf22d5639e9be82b407527440eb865c7326b30"}


@test
def t_rand_rows():
    """randrows.py: the same seed gives the same bytes (pinned: on every Python), every row is accepted by the list
    parser, is under the cap, green on the specification model and red on the silent stub"""
    import hashlib
    d = rr.Draw("x")
    eq([d.below(10) for _ in range(3)],
       [int.from_bytes(hashlib.sha256(b"x|%d" % i).digest()[:8], "big") % 10 for i in range(3)], "the random source")
    for proto, sp in (("em4305", es), ("t55xx", ts)):
        a = rr.generate(proto, "5eed01", 12, draw=1)
        eq(a, rr.generate(proto, "5EED01", 12, draw=1), "the same seed: the same bytes")
        eq(hashlib.sha256(a.encode()).hexdigest(), RAND_PIN[proto], f"{proto}: the bytes of seed 5eed01, n 12 "
           "(draw 1: the rows of fix 1 for an old seed)")
        true(a != rr.generate(proto, "5eed02", 12, draw=1), "another seed: other rows")
        lines = [x for x in a.splitlines() if x and not x.startswith("#")]
        eq(len(lines), 12, "n rows")
        rs = dc.read_rows(proto, lines)                 # the list parser and the contract's plan names
        eq(len({r["key"] for r in rs}), 12, "keys are unique")
        for r in rs:
            true(dc.cycles(proto, r) <= 2000000, f"{r['key']}: {dc.cycles(proto, r)} cycles")
            cols, info = run(proto, r["line"])
            eq((fails(cols), info["cmds"]), ([], len(r["cmds"])), f"{r['key']}: the right chip")
            st = sp.parse_row(f"st-{r['key']} docs/plans/w11/judge-d1/plans/stub-park.json "
                              f"{' '.join(r['line'].split()[2:])} --want red:seq")
            pw, res, plan = sy.synth(proto, st, {"silent": True})
            cols, _ = dj.judge(proto, pw, st, res, plan, [])
            eq(du.verdict(cols, st["want"])[:2], ("FAIL", True), f"{r['key']}: the silent stub is red")
        short = dc.read_rows(proto, [x for x in rr.generate(proto, "5eed01", 8, 800000, draw=1).splitlines() if x[:1] != "#"])
        true(len(short) == 8 and all(dc.cycles(proto, r) <= 800000 for r in short), "--max-cycles 800000")
    raises(lambda: rr.generate("em4305", "xyz", 3), what="a seed that is not hex")
    raises(lambda: rr.generate("em4305", "01", 0), what="n 0")
    raises(lambda: rr.generate("t55xx", "01", 3, 2000001, draw=1), what="over the cap of draw 1")
    raises(lambda: rr.generate("t55xx", "01", 3, dc.ROW_CAP + 1), what="over the cap of draw 2")
    raises(lambda: rr.generate("t55xx", "01", 3, draw=3), what="a draw that does not exist")
    raises(lambda: rr.generate("iso", "01", 3), what="another protocol")


@test
def t_srd_random_rows():
    """the real decoders on random rows of the generator (rows no list has): their texts = the expected texts"""
    need_srd()
    n = 0
    for proto in ("em4305", "t55xx"):
        for draw in (1, 2):
            for line in rr.generate(proto, "5eed03", 10, 1000000, draw=draw).splitlines():
                if line[:1] != "#":
                    cols, info = run(proto, line, shim="--sig no" not in line)
                    eq(fails(cols), [], f"{line}: {[cols[c][1][:1] for c in fails(cols)]}")
                    n += 1
    eq(n, 40, "ten rows per protocol and draw were decoded")


# ================================================================ list repair 2 (the second blind round: L1, L2, L3)
FIX1_ROWS = {"em4305.txt": (32, "af597d51f96b7eba90c1b30b1ac8296765d648a102cdbb3d02d285ebb14d47a5"),
             "t55xx.txt": (28, "0cff8157c27be9878f896334a0cc48f8a204494df7ba8fda5f78229194857ab0")}
REAL_ROWS = {"em4305.txt": "em125s23 disable --tim 55,18,23", "t55xx.txt": "t55min read:0:5 --tim 8,8,16,48"}
ALL_PLANS = {"em4305": ("em125", "em125s23", "em100", "em149"), "t55xx": ("t55", "t55min", "t55max", "t55f100", "t55f149")}
ALL_KINDS = {"em4305": ("login", "write", "read", "protect", "disable"),
             "t55xx": ("write", "pwrite", "aor", "pread", "read", "page", "reset")}
ROW_CAP = 2050000
# positions no row can have under the cap: the shortest EM4305 row of three commands at 100 kHz is 2,202,800 cycles,
# of four commands 2,068,012 (149.25 kHz) and more
NO_ROW_POS = {"em4305": [("em100", 3)] + [(p, n) for p in ("em125", "em125s23", "em100", "em149") for n in (4, 5)],
              "t55xx": []}


def first_fault(r, lab, ks, d):
    """the first field stop / start gap of the commands ks of a row d periods off"""
    return {"item": [((lab, k), "off_ns", (r[lab] + d) * r["per"] * 25) for k in ks]} if ks else None


@test
def t_f2_rows():
    """the rows of fix 1 keep their lines and places; the two rows the tester ran on real variants are in the lists
    exactly; at most three more per protocol; the lists of the new rows alone (for the bench) are the lists' tails"""
    import hashlib
    for name, sp in (("em4305.txt", es), ("t55xx.txt", ts)):
        rs = list(rows(name, sp).values())
        n, dig = FIX1_ROWS[name]
        eq(hashlib.sha256(("\n".join(r["line"] for r in rs[:n]) + "\n").encode()).hexdigest(), dig,
           f"{name}: the {n} rows of fix 1 (FINAL d2dcf4f71): same lines, same order")
        new = [r["line"] for r in rs[n:]]
        true(REAL_ROWS[name] in [x.split(" ", 1)[1] for x in new], f"{name}: the row of the real variant, as the tester ran it")
        true(1 <= len(new) <= 4, f"{name}: the row of the real variant and at most three more: {len(new)}")
        for r in rs[n:]:
            true(all(c.get("name") for c in r["cmds"]) and 0 < dc.cycles(name[:-4], r) <= ROW_CAP and r["want"] == "pass",
                 f"{r['key']}: a parsed row under the cap that expects PASS")
        eq([r["line"] for r in rows("fix2-" + name, sp).values()], new, f"fix2-{name}: the new rows alone, for the bench")
        st = [r["line"] for r in rows("stub-" + name, sp).values()]
        eq([r["line"] for r in rows("stub-fix2-" + name, sp).values()], st[n:], f"stub-fix2-{name}: their stub rows")


@test
def t_f2_first_stop_by_kind_and_position():
    """L1: the first field stop / start gap by command kind and by position in the run. The tester's five chips in
    the tester's words, then every plan x kind and every plan x position 2 to 5 (independent of d1cover)"""
    def chip(proto, plan, sel, d):
        lab = "ffs" if proto == "em4305" else "sgap"
        sp = es if proto == "em4305" else ts
        return lambda r: first_fault(r, lab, [k for k, c in enumerate(r["cmds"]) if sel(k, c, sp)], d) if r["plan"] == plan else None
    got = {}
    for cid, proto, plan, sel, d in (
            ("e40", "em4305", "em125s23", lambda k, c, sp: c["name"] == "disable", +1),
            ("t43", "t55xx", "t55min", lambda k, c, sp: len(sp.wire_bits(c)) == 6, +1),
            ("t44", "t55xx", "t55max", lambda k, c, sp: len(sp.wire_bits(c)) == 34, -1),
            ("t22", "t55xx", "t55min", lambda k, c, sp: k == 4, -1),
            ("e19", "em4305", "em100", lambda k, c, sp: k == 2, -1)):
        name, sp = (("em4305.txt", es) if proto == "em4305" else ("t55xx.txt", ts))
        got[cid] = red_rows(proto, name, sp, chip(proto, plan, sel, d), "set")
    true(got["e40"] and got["t43"] and got["t44"] and got["t22"], f"the tester's chips e40, t43, t44, t22 are red in set: {got}")
    eq(got["e19"], [], "e19 (em100, third command): no row, and none can be under the cap")
    r = es.parse_row("k em100 disable disable:q read:3:q --per 400")
    true(2000 + es.timeline(r)["run_end"] * 400 > ROW_CAP, "the shortest three-command row at 100 kHz is over the cap")
    for proto, name, sp in (("em4305", "em4305.txt", es), ("t55xx", "t55xx.txt", ts)):
        miss = []
        for plan in ALL_PLANS[proto]:
            for kind in ALL_KINDS[proto]:
                if not red_rows(proto, name, sp, chip(proto, plan, lambda k, c, sp, kind=kind: c["name"] == kind, +1), "set"):
                    miss.append(f"{plan}/{kind}")
        eq(miss, [], f"{proto}: plan x command kind without a row")
        miss = []
        for plan in ALL_PLANS[proto]:
            for n in (2, 3, 4, 5):
                if not red_rows(proto, name, sp, chip(proto, plan, lambda k, c, sp, n=n: k == n - 1, -1), "set|tim"):
                    miss.append((plan, n))
        eq(sorted(miss), sorted(NO_ROW_POS[proto]), f"{proto}: plan x position without a row = the positions no row can have")


@test
def t_f2_table():
    """the table set right: L1 (kind and position are places; the joint product is counted), L2 (the PU constant is
    not showable on this bench and is counted apart from red), L3 (a late chip is judged with the decoder's end)"""
    for proto in ("em4305", "t55xx"):
        rs = dc.read_rows(proto)
        now = dc.evaluate(proto, rs)
        by = {p["id"]: p for p in now}
        np_, nk = len(ALL_PLANS[proto]), len(ALL_KINDS[proto])
        eq(sum(1 for i in by if "/kind/" in i and i.endswith(":-1")), np_ * nk, f"{proto}: a place per plan and command kind")
        eq(sum(1 for i in by if "/pos/" in i and i.endswith(":-1")), np_ * 4, f"{proto}: a place per plan and position 2..5")
        eq([i for i, p in by.items() if "/kind/" in i and p["status"] != "row"], [], f"{proto}: every plan x kind has a row")
        unc = sorted({(i.split("/")[1], int(i.split("/")[3].split(":")[0])) for i, p in by.items()
                      if "/pos/" in i and p["status"] != "row"})
        eq(unc, sorted(NO_ROW_POS[proto]), f"{proto}: plan x position without a row")
        for i, p in by.items():
            if "/pos/" in i and p["status"] != "row":
                true(p["status"] == "reduced" and p["red"] == "R6" and p["witness"], f"{i}: uncovered, R6, with a witness row")
        cells = dc.cells(proto, rs)
        eq(len(cells), np_ * nk * 9, f"{proto}: the product plan x kind x (first; 2..5 queued or spaced)")
        eq(len({c[:4] for c in cells}), len(cells), "cells are unique")
        hit = {c[:4]: c[4] for c in cells if c[4]}
        true(0 < len(hit) < len(cells), f"{proto}: {len(hit)} of {len(cells)} cells have a row")
        real = {"em4305": ("em125s23", "disable", 1, "first"), "t55xx": ("t55min", "read", 1, "first")}[proto]
        old = {c[:4] for c in dc.cells(proto, rs[:dc.FIX1[proto]]) if c[4]}
        true(real in hit and real not in old, f"{proto}: the cell of the real variant {real} has a row now and had none")
        true(len(hit) > len(old), f"{proto}: cells with a row, before {len(old)} and now {len(hit)}")
        # L2
        pu = [p for p in now if p["fam"] == "pu"]
        true(len(pu) >= 3 * np_ and all(p["status"] == "bench" for p in pu), f"{proto}: every PU point is 'bench'")
        t = dc.totals(now)
        eq(t["bench"], len(pu), "counted apart")
        eq(t["row"] + t["equivalent"] + t["reduced"] + t["limit"] + t["bench"] + t["OPEN"], t["points"], "the counts add up")
        true(all("/pu/" not in "/" + p["id"] for p in now if p["status"] == "row"), "no PU point among the red")
    em = {p["id"]: p for p in dc.evaluate("em4305", dc.read_rows("em4305"))}
    for kind in ("read0", "read1"):
        p = em[f"pause/em149/{kind}:time"]
        true(p["status"] == "reduced" and p["red"] == "R7" and p["cols"] == ["sig"] and p["witness"].count(":q") == 1
             and len(p["witness"].split(" --")[0].split()) == 3, f"L3 {p['id']}: uncovered (R7), red in sig on a two-command row: "
             f"{p['status']} {p['red']} {p['cols']} {p['witness']}")
    for kind in ("login", "disable", "write", "protect"):
        eq(em[f"pause/em149/{kind}:time"]["status"], "equivalent", f"pause/em149/{kind}:time (50 or 51 periods late)")
    t5 = {p["id"]: p for p in dc.evaluate("t55xx", dc.read_rows("t55xx"))}
    for kind in ("aor", "pread", "read", "page"):
        eq(t5[f"pause/t55f149/{kind}:time"]["status"], "equivalent", f"pause/t55f149/{kind}:time (13 periods late)")
    true("R6" in dc.RED and "R7" in dc.RED, "the reductions are named")


LATE = (("em4305", "k em149 read:3 read:5:q --per 268", {"pause": {0: 2114}}, ["sig"], "330 late, two commands"),
        ("em4305", "k em149 read:1 read:5:q --per 268", {"pause": {0: 2114}}, ["sig"], "the same behind a read that ends in 1"),
        ("em4305", "k em149 read:3 read:5:q --per 268", {"pause": {0: 1834}}, [], "50 late: inside the patience"),
        ("em4305", "k em149 read:8 read:12:q read:14:q --per 268", {"pause": {0: 2114}}, [], "330 late, three commands (E32)"),
        ("em4305", "k em149 read:8 read:12:q read:14:q --per 268", {"pause": {0: 2114, 1: 2114}}, ["seq", "sig"],
         "both pauses of E32 late: the tester's chip q05"),
        ("t55xx", "k t55f149 page:0 page:1:q --per 268", {"pause": {0: 78}}, [], "13 late"),
        ("t55xx", "k t55f149 page:0 page:1:q --per 268", {"pause": {0: 365}}, ["seq", "sig"],
         "300 late: beyond the patience (the T55xx judge's own seq has the decoder's 64 periods)"))


@test
def t_f2_late_chip_model():
    """L3: a chip that is late is judged at the bench's end of the dump, with the decoders' own end rule (a command
    is closed only after 300 / 64 periods of field: SRD em L92, L352-L357, SRD t55 L96, L288-L293)"""
    for proto, line, fault, want, what in LATE:
        sp = es if proto == "em4305" else ts
        eq(dc.judge(proto, sp.parse_row(line), fault), want, f"{line} {fault}: {what}")
    r = es.parse_row("k em149 login:FFFFFFFF read:5:q --per 268 --sig no")
    eq(dc.judge("em4305", r, {"pause": {0: 674}}), [], "a row outside the decoder has no sig to be red in")


@test
def t_srd_late_chip():
    """the same cases through the real decoders on the wave cut at the bench's end of the dump: the decoder's
    texts differ from the expected ones exactly where the model says sig"""
    need_srd()
    for proto, line, fault, want, what in LATE:
        row = (es if proto == "em4305" else ts).parse_row(line)
        pw, res, plan = sy.synth(proto, row, fault)
        got = srd_texts(proto, row, pw, end=dc.bench_end(proto, row))
        eq(got != dj.sig_expected(proto, row, pw), "sig" in want, f"{line} {fault}: {what}: the real decoder")
        pw, res, plan = sy.synth(proto, row, None)
        eq(srd_texts(proto, row, pw, end=dc.bench_end(proto, row)), dj.sig_expected(proto, row, pw), f"{line}: the right chip")


RAND2_PIN = {"em4305": "8cdd1344f68319771e96f53cf923dd725ff730c941a27fc3ce95c682340b3f5f", "t55xx": "7eb03febe3a071235796f5a354bdbc9cf043bff3f566639bf97ea3a604f14162"}


@test
def t_rand_draw2():
    """randrows.py draw 2 (list repair 2; the default): up to five commands, sparse and dense words, a row over the
    cap is shortened from its end and not drawn again. Same seed same bytes (pinned); every row legal, under the
    lists' cap, green on the model and red on the silent stub; what draw 1 could not reach is reached"""
    import hashlib
    for proto, sp in (("em4305", es), ("t55xx", ts)):
        a = rr.generate(proto, "5eed01", 12)
        eq(a, rr.generate(proto, "5EED01", 12, draw=2), "draw 2 is the default; the same seed: the same bytes")
        eq(hashlib.sha256(a.encode()).hexdigest(), RAND2_PIN[proto], f"{proto}: the bytes of seed 5eed01, n 12, draw 2")
        true(a != rr.generate(proto, "5eed01", 12, draw=1), "draw 1 gives the rows of fix 1, not these")
        rs = dc.read_rows(proto, [x for x in a.splitlines() if x and not x.startswith("#")])
        eq(len({r["key"] for r in rs}), 12, "n rows, unique keys")
        for r in rs:
            true(dc.cycles(proto, r) <= ROW_CAP and not dc.row_rules(proto, [r]), f"{r['key']}: {dc.cycles(proto, r)} cycles")
            cols, info = run(proto, r["line"])
            eq((fails(cols), info["cmds"]), ([], len(r["cmds"])), f"{r['key']}: the right chip")
            st = sp.parse_row(f"st-{r['key']} docs/plans/w11/judge-d1/plans/stub-park.json "
                              f"{' '.join(r['line'].split()[2:])} --want red:seq")
            pw, res, plan = sy.synth(proto, st, {"silent": True})
            cols, _ = dj.judge(proto, pw, st, res, plan, [])
            eq(du.verdict(cols, st["want"])[:2], ("FAIL", True), f"{r['key']}: the silent stub is red")
        many = rr.draw_rows(proto, "f00d", 400)
        eq(len(many), 400, "draw_rows: the rows without the model's check")
        true(all(dc.cycles(proto, r) <= ROW_CAP and not dc.row_rules(proto, [r]) for r in many), "all under the caps")
        ncmd = {len(r["cmds"]) for r in many}
        eq(sorted(ncmd), [1, 2, 3, 4, 5] if proto == "t55xx" else [1, 2, 3], f"{proto}: commands per row "
           "(EM4305: no row of four commands fits under the cap)")
        own = {(r["plan"], r["cmds"][k]["name"]) for r in many for k in range(len(r["cmds"]) - 1) if r["cmds"][k + 1]["q"]}
        for pair in {"em4305": (("em100", "protect"), ("em125s23", "write")), "t55xx": (("t55max", "pwrite"),)}[proto]:
            true(pair in own, f"{proto}: the chip's own pause behind {pair[1]} at {pair[0]} is drawn")
        if proto == "em4305":
            def run_of_ones(r):
                best = 0
                for c in r["cmds"]:
                    n = 0
                    for b in es.wire_bits(c):
                        n = n + 1 if b else 0
                        best = max(best, n)
                return best
            true(max(run_of_ones(r) for r in many) >= 13, "a run of 13 or more ones is drawn")


@test
def t_cover_file():
    text = dc.render()
    true(len(text) > 5000 and "| R1 |" in text, "the table is rendered")
    true(os.path.exists(COVERAGE), "COVERAGE.md exists")
    eq(open(COVERAGE).read() == text, True, "COVERAGE.md is what d1cover.py --write writes now (run it and commit)")


def main():
    npass = nfail = nskip = 0
    for fn in RESULTS:
        try:
            fn()
            print(f"PASS {fn.__name__}")
            npass += 1
        except Skip as e:
            print(f"SKIP {fn.__name__}: {e}")
            nskip += 1
        except Exception as e:  # noqa: BLE001 - every failure is reported and counted
            print(f"FAIL {fn.__name__}: {type(e).__name__}: {e}"[:600])
            tb_ = traceback.format_exc().strip().splitlines()
            print("     " + " | ".join(tb_[-3:])[:400])
            nfail += 1
    print(f"TD-D1-OFFLINE SUMMARY pass={npass} fail={nfail} skip={nskip}")
    return 0 if nfail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
