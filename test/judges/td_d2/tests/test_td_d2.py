#!/usr/bin/env python3
"""Offline tests of the W11-JUDGE-D2 judges (test/judges/td_d2/; PROFILE: docs/plans/w11/judge-d2/PROFILE.md).
Expected values are written here by hand from the specifications (SD Physical Layer Simplified Specification 6.00;
C64 Programmer's Reference Guide chapter 6 and the KERNAL serial routines; excerpts in docs/plans/w11/judge-d2/raw/)
and from the sigrok 0.5.3 decoder sources (raw/sigrok-sdcard_sd-iec-0.5.3.txt), not from the implementation. The
threshold pairs (d2cases.py, shared with the calibration cal/run_cal.py) sit at the numbers of PROFILE §2.4 and
§3.4: green at the bound, red one step past. The sigrok column is not run here (no sigrok on this machine): the
calibration in the image runs it.
One PASS/FAIL line per test, then "TD-D2-OFFLINE SUMMARY pass=N fail=M"; exit 1 on any failure.
  TD_D2_IMPL=DIR   import the judge modules from DIR (default: test/judges/td_d2); tests/stubs = the red run
Standard library only; run locally through tools/hostguard/hostguard.sh python3 -I."""
import json
import os
import sys
import tempfile
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)
REPO = os.path.abspath(os.path.join(PKG, "..", "..", ".."))
IMPL = os.path.abspath(os.environ.get("TD_D2_IMPL", PKG))
sys.path.insert(0, IMPL)
sys.path.insert(1, os.path.join(REPO, "test", "judges"))
sys.path.insert(2, os.path.join(REPO, "test", "host"))
import d2util as cu  # noqa: E402
import d2perm as dp  # noqa: E402
import d2sim  # noqa: E402
import sd_spec as ss  # noqa: E402
import sd_judge as sj  # noqa: E402
import sd_synth as ssy  # noqa: E402
import iec_spec as cs  # noqa: E402
import iec_judge as cj  # noqa: E402
import iec_synth as csy  # noqa: E402
import vcd1  # noqa: E402
sys.path.insert(3, PKG)
import d2cases as dc  # noqa: E402  (the case table; it imports the modules under test through sys.path)

LISTS = os.path.join(REPO, "docs", "plans", "w11", "judge-d2", "lists")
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


def jinfo(mod, syn, row):
    pw, res, plan, _ = syn.run(row)
    return mod.judge(pw, row, res, plan, None)[1]


def fails(cols):
    return sorted(c for c, v in cols.items() if v[0] == "FAIL")


def bits_of(hexbytes):
    return [int(c) for byte in bytes.fromhex(hexbytes) for c in format(byte, "08b")]


def crc7_div(bits):
    """CRC7 by long division, written here: remainder of M(x) * x^7 by x^7 + x^3 + 1 (PLS L4688-L4697)"""
    m = 0
    for b in bits:
        m = (m << 1) | b
    m <<= 7
    for i in range(len(bits) + 6, 6, -1):
        if m >> i & 1:
            m ^= 0x89 << (i - 7)
    return m & 0x7F


D01 = "D01-nom init pat=AA"
C01 = "C01-listen bus a:28 a:62/r d:48 d:45 d:4C/e a:3F/i"
C02 = "C02-talk bus a:48 a:62/t a:5F/i say=4F,4B,0D"


# ------------------------------------------------------------------------------------------------ SD spec
@test
def t_sd_crc7_spec_examples():
    # PLS L4699-L4700: CMD0 with argument 0 -> 1001010; CMD17 with argument 0 -> 0101010; the response to CMD17
    # with card status 0x900 -> 0110011
    eq(ss.crc7(bits_of("4000000000")), 0b1001010, "CMD0")
    eq(ss.crc7(bits_of("5100000000")), 0b0101010, "CMD17")
    eq(ss.crc7(bits_of("1100000900")), 0b0110011, "response to CMD17")
    for m in ("4800000 1AA", "770000 0000", "6940FF8000", "6900FF8000", "03B3680500", "3F00FF8000"):
        b = bits_of(m.replace(" ", ""))
        eq(ss.crc7(b), crc7_div(b), f"crc7 of {m} against the long division")


@test
def t_sd_command_tokens():
    # the six bytes of well-known command tokens (start 0, transmission 1, index, argument, CRC7, end 1)
    for idx, arg, hexs in ((0, 0, "400000000095"), (8, 0x1AA, "48000001AA87"), (55, 0, "770000000065"),
                           (41, 0x40000000, "694000000077"), (2, 0, "42000000004D"), (3, 0, "430000000021")):
        eq(ss.cmd_token(idx, arg), bits_of(hexs), f"CMD{idx} token")
    t = ss.cmd_token(41, 0x40FF8000)
    eq((len(t), t[:8], t[47]), (48, [0, 1, 1, 0, 1, 0, 0, 1], 1), "ACMD41 framing")
    eq(ss.from_bits(t[40:47]), crc7_div(t[:40]), "ACMD41 CRC7")
    eq((ss.PRE_RISES, ss.TMO_RISES, ss.NRC, ss.SETUP_NS, ss.PERIOD[400], ss.PERIOD[100]), (74, 65, 8, 5, 2500, 10000),
       "constants of PROFILE §2.3, §2.4")
    eq((ss.BAND[400], ss.BAND[100]), ((2500, 2750), (9000, 10000)), "bands")
    eq(ss.ARG41, {1: 0x40FF8000, 0: 0x00FF8000}, "ACMD41 arguments")


@test
def t_sd_row_parse():
    r = ss.parse_row(D01)
    eq((r["key"], r["plan"], r["pat"], r["ver"], r["ccs"], r["busy"], r["ncr"], r["odly"], r["rca"], r["rate"],
        r["want"], r["budget"]), ("D01-nom", "init", 0xAA, 2, 1, 1, [5], 14, 0xB368, 400, "pass", None), "defaults")
    r = ss.parse_row("K init pat=96 busy=2 ncr=2,64,7,33 rca=FFFE odly=25 bad=crc:55:2 --want red:rx --budget 30000")
    eq((r["ncr"], r["rca"], r["odly"], r["busy"], r["want"], r["budget"]),
       ([2, 64, 7, 33], 0xFFFE, 25, 2, "red:rx", 30000), "switches")
    eq(r["bad"], [{"kind": "crc", "cmd": 55, "k": 2}], "bad switch")
    for bad in ("K init", "K init busy=1", "K init pat=AA ncr=1", "K init pat=AA ncr=65", "K init pat=AA odly=51",
                "K init pat=AA rate=200", "K init pat=AA ver=3", "K init pat=AA foo=1", "K init pat=AA bad=what:1",
                "K init pat=1AA", "K init pat=AA --budget 0"):
        raises(lambda b=bad: ss.parse_row(b), ValueError, bad)


@test
def t_sd_expect_nominal():
    e = ss.expect(ss.parse_row(D01))
    eq(e["cmds"], [(0, 0), (8, 0x1AA), (55, 0), (41, 0x40FF8000), (55, 0), (41, 0x40FF8000), (2, 0), (3, 0)], "cmds")
    eq((e["end"], e["missing"], len(e["items"]), [it[2] for it in e["items"]]), ("done", [], 7, ["ok"] * 7), "items")
    w = ss.rx_words(e, ss.REF_FORMAT)
    # PROFILE §2.6 example: R7, R1, R3 busy, R1, R3 ready with CCS, nine R2 words, three R6 words, done
    eq([x[0] for x in w[:20]], [0x0800, 0x0001, 0xAA13, 0x8000, 0x3700, 0x0001, 0x2083, 0x8000, 0x3F00, 0xFF80, 0x00FF,
                                0x8000, 0x3700, 0x0001, 0x2083, 0x8000, 0x3FC0, 0xFF80, 0x00FF, 0x8000], "first words")
    # R2: 00 111111, the default CID 1D4144533132384780123456780196, CRC7 of the 120 bits, 1
    cid = bits_of("1D4144533132384780123456780196")
    eq([x[0] for x in w[20:28]], [0x3F1D, 0x4144, 0x5331, 0x3238, 0x4780, 0x1234, 0x5678, 0x0196], "R2 words")
    eq(w[28], ((crc7_div(cid) << 1) | 1, 0x00FF), "R2 tail word and mask")
    # R6: 000011, RCA B368, status 0x0500, CRC7
    r6 = bits_of("03B3680500")
    eq([x[0] for x in w[30:33]], [0x03B3, 0x6805, (crc7_div(r6) << 1) | 1], "R6 words")
    eq((w[29][0], w[33][0], w[34], len(w)), (0x8000, 0x8000, (0x8010, 0xFFFF), 35), "verdicts, end record, length")
    eq([t["who"] for t in e["tokens"]], ["host", "host", "card", "host", "card", "host", "card", "host", "card",
                                         "host", "card", "host", "card", "host", "card"], "token owners")
    eq(sorted({len(t["bits"]) for t in e["tokens"]}), [48, 136], "token lengths")


@test
def t_sd_expect_branches():
    def ex(line):
        return ss.expect(ss.parse_row(line))
    e = ex("D07 init pat=A5 ver=1")                      # no response to CMD8: HCS = 0, CCS never set
    eq(e["cmds"], [(0, 0), (8, 0x1A5), (55, 0), (41, 0x00FF8000), (55, 0), (41, 0x00FF8000), (2, 0), (3, 0)], "v1")
    eq((e["missing"], e["items"][0], e["end"]), ([1], ("none",), "done"), "v1 none")
    eq([x[0] for x in ss.rx_words(e, ss.REF_FORMAT)[:9]],
       [0x8001, 0x3700, 0x0001, 0x2083, 0x8000, 0x3F00, 0xFF80, 0x00FF, 0x8000], "v1 words")
    eq(ss.from_bits(e["items"][4][1][8:40]), 0x80FF8000, "v1 OCR when ready")
    e = ex("D02 init pat=55 busy=0 ccs=0")
    eq(([c[0] for c in e["cmds"]], ss.from_bits(e["items"][2][1][8:40])), ([0, 8, 55, 41, 2, 3], 0x80FF8000), "ccs=0")
    eq(len(ex("D03 init pat=3C busy=3")["cmds"]), 12, "busy=3: four rounds")
    e = ex("D08 init pat=AA bad=pat:01")                 # R7 echoes AB with a right CRC7
    b = bits_of("08000001AB")
    eq((e["cmds"], e["end"], e["items"][0][2]), ([(0, 0), (8, 0x1AA)], "abort", "echo"), "pat")
    eq([x[0] for x in ss.rx_words(e, ss.REF_FORMAT)], [0x0800, 0x0001, 0xAB00 | (crc7_div(b) << 1) | 1, 0x8003, 0x8011],
       "pat words")
    e = ex("D09 init pat=5A bad=vca:2")
    eq((ss.from_bits(e["items"][0][1][8:40]), e["items"][0][2], e["end"]), (0x25A, "echo", "abort"), "vca")
    e = ex("D10 init pat=C3 bad=crc:8")                  # CRC7 field XOR 0x01
    b = bits_of("08000001C3")
    eq((ss.from_bits(e["items"][0][1][40:47]), e["items"][0][2], e["end"]), (crc7_div(b) ^ 1, "crc", "abort"), "crc8")
    e = ex("D11 init pat=0F busy=2 bad=crc:55:2")
    eq(([c[0] for c in e["cmds"]], [it[2] for it in e["items"]], e["end"]),
       ([0, 8, 55, 41, 55], ["ok", "ok", "ok", "crc"], "abort"), "crc55")
    e = ex("D12 init pat=F0 bad=bit:3:30")               # response bit 30 inverted: RCA bit 6
    eq((len(e["cmds"]), ss.from_bits(e["items"][-1][1][8:24]), e["items"][-1][2], e["end"]), (8, 0xB328, "crc", "abort"),
       "bit")
    e = ex("D13 init pat=11 bad=none:55")
    eq(([c[0] for c in e["cmds"]], e["missing"], e["items"][-1], e["end"]), ([0, 8, 55], [2], ("none",), "abort"),
       "none55")
    e = ex("D14 init pat=77 busy=2 bad=none:41:2")
    eq(([c[0] for c in e["cmds"]], e["missing"], e["end"]), ([0, 8, 55, 41, 55, 41], [5], "abort"), "none41")
    eq(([c[0] for c in ex("D15 init pat=E1 bad=none:2")["cmds"]], ex("D15 init pat=E1 bad=none:2")["missing"]),
       ([0, 8, 55, 41, 55, 41, 2], [6]), "none2")
    e = ex("D16 init pat=1E bad=none:3")
    eq((len(e["cmds"]), e["missing"], e["end"], len(ss.rx_words(e, ss.REF_FORMAT))), (8, [7], "abort", 32), "none3")
    e = ex("O03 sel pat=AA seq=sel")                     # CMD7 and CMD13 with the RCA of the R6
    eq(e["cmds"][-2:], [(7, 0xB3680000), (13, 0xB3680000)], "sel")


@test
def t_sd_rx_format():
    eq(ss.check_format(ss.REF_FORMAT), [], "reference format")
    f = {"ok": 1, "none": 0x4002, "crc": 3, "echo": 4, "done": 5, "abort": 6, "tail": "high"}
    eq(ss.check_format(f), [], "another format")
    e = ss.expect(ss.parse_row("D02 init pat=55 busy=0"))
    w = ss.rx_words(e, f)
    # 27 words: R7 + ok, R1 + ok, R3 + ok, nine R2 words + ok, R6 + ok, done; the R2 tail is word 20
    eq((len(w), w[3], w[-1], w[20][1], w[20][0] & 0x00FF), (27, (1, 0xFFFF), (5, 0xFFFF), 0xFF00, 0),
       "values and the high tail")
    for bad in (dict(f, none=2), dict(f, crc=1), dict(f, tail="mid"), dict(f, done=0x10000), {"ok": 1}, None):
        true(ss.check_format(bad), f"format {bad} accepted")


# ------------------------------------------------------------------------------------------------ SD judge
D_COMMANDS = {"D01-nom": 8, "D02-ready0": 6, "D03-busy3": 12, "D04-early": 8, "D05-late": 8, "D06-mix": 10,
              "D07-v1": 8, "D08-pat": 2, "D09-vca": 2, "D10-crc8": 2, "D11-crc55": 5, "D12-bit3": 8, "D13-none55": 3,
              "D14-none41": 6, "D15-none2": 7, "D16-none3": 8, "D17-rate100": 8, "D18-gl": 6}
D_R3 = {"D19-crcecho": 2, "D20-flip-ready": 5, "D21-flip-busy": 5}     # r3: rows added after the 18 (fix 2)


@test
def t_sd_rows_pass_and_content():
    rs = rows("sd.txt", ss)
    eq(list(rs)[:18], list(D_COMMANDS), "the 18 rows of PROFILE §2.8, r1's names in r1's order")
    eq(list(rs)[18:21], list(D_R3), "the rows r3 adds, after them")
    eq(list(rs)[21:], list(D_L2), "the rows of list repair 2, after those")
    for key, row in rs.items():
        pw, res, plan, info = ssy.run(row)
        cols, inf = sj.judge(pw, row, res, plan, None)
        eq(fails(cols), [], f"{key}: {[(c, v[1][:1]) for c, v in cols.items() if v[1]]}")
        eq(inf["commands"], dict(D_COMMANDS, **D_R3, **{k: v[1] for k, v in D_L2.items()})[key],
           f"{key} commands on the line")
    eq(jinfo(sj, ssy, rs["D04-early"])["gaps"], [2] * 7, "D04 gaps")
    eq(jinfo(sj, ssy, rs["D05-late"])["gaps"], [64] * 7, "D05 gaps")
    eq(jinfo(sj, ssy, rs["D06-mix"])["gaps"], [2, 64, 7, 33, 2, 64, 7, 33, 2], "D06 gaps")
    eq(jinfo(sj, ssy, rs["D17-rate100"])["period_min_ns"], 10000, "D17 period")
    d = ssy.duration_cycles(rs["D18-gl"])
    true(60000 < d < 100000, f"D18-gl reference duration {d} cycles (about 76,000; inside the 500,000 bound)")


def sd_sig_lines(bits, fields):
    out = [f"{100 + i}-{101 + i} sdcard_sd-1: {b}" for i, b in enumerate(bits)]
    return out + [f"1-2 sdcard_sd-1: {x}" for x in fields]


@test
def t_sd_sig_parse_and_expect():
    # what sigrok-cli prints for a token (decoder source SRD sd L160-L330): the raw bits, then the fields
    cmd0 = "0100000000000000000000000000000000000000" + "1001010" + "1"
    r7 = "".join(str(b) for b in bits_of("08000001AA13"))
    r3 = "".join(str(b) for b in bits_of("3F00FF8000FF"))
    lines = (sd_sig_lines(cmd0, ["Start bit", "Transmission: host", "Command: GO_IDLE_STATE (0)", "Argument: 0x00000000",
                                 "CRC: 0x4a", "End bit"])
             + sd_sig_lines(r7, ["Start bit", "Transmission: card", "Command: SEND_IF_COND (8)", "Argument: 0x000001aa",
                                 "CRC: 0x9", "End bit"])
             + sd_sig_lines(r3, ["Start bit", "Transmission: card", "Reserved", "Argument", "Reserved", "End bit"]))
    got = sj.sig_parse(lines)
    eq(got, [{"who": "host", "bits": cmd0, "idx": 0, "arg": 0, "crc": 0x4A},
             {"who": "card", "bits": r7, "idx": 8, "arg": 0x1AA, "crc": 0x09},
             {"who": "card", "bits": r3, "idx": None, "arg": None, "crc": None}], "parsed tokens")
    raises(lambda: sj.sig_parse(["garbage"]), RuntimeError, "a foreign line")
    e = ss.expect(ss.parse_row("D02 init pat=AA busy=0"))
    want = sj.sig_expect(e)
    eq((len(want), want[0], want[2]["bits"], want[2]["crc"]), (11, got[0], r7, 0x09), "expected tokens of a row")
    eq((want[6]["idx"], want[8]["idx"], len(want[8]["bits"])), (None, None, 136), "R3 and R2 carry no index")
    eq(sj.sig_findings(want, e), [], "the expected tokens pass")
    bad = [dict(t) for t in want]
    bad[3]["bits"] = bad[3]["bits"][:20] + ("1" if bad[3]["bits"][20] == "0" else "0") + bad[3]["bits"][21:]
    true(sj.sig_findings(bad, e), "one bit of one token different passes")
    true(sj.sig_findings(want[:-1], e), "a missing token passes")
    eq((sj.PD, sj.ANN), ("sdcard_sd:cmd=cmd:clk=clk",
                         "sdcard_sd=bits:field-start:field-transmission:field-cmd:field-arg:field-crc:field-end"),
       "decoder options")


def hostcal_wave(info, lines):
    """the dump of a peer-calibration run: the chip silent, the outer level of each pad = the resolved line"""
    ch = {f"ui_in_{k}": [(0, 0)] for k in range(5)}
    ch.update({f"uo_out_{k}": [(0, 0)] for k in range(7)})
    for j in range(8):
        ch[f"uio_oe_{j}"], ch[f"uio_out_{j}"], ch[f"uio_in_{j}"] = [(0, 0)], [(0, 0)], [(0, 1)]
    for n, j in lines.items():
        ch[f"uio_in_{j}"] = list(info["lines"][n])
    return ch


def as_ref(res):
    res = json.loads(json.dumps(res))
    for d in res["drives"]:
        if d[1] == "chip":
            d[1] = "ref"
    res["pops"] = []
    return res


@test
def t_sd_hostcal_view():
    row = ss.parse_row("hc init pat=96 busy=2 ncr=2,64,7,33 odly=25")
    pw, res, plan, info = ssy.run(row)
    ch = hostcal_wave(info, {"clk": 0, "cmd": 1})
    res = as_ref(res)
    w2, r2, p2 = sj.hostcal_view(vcd1.Wave(ch, pw.end_time), res)
    cols, _ = sj.judge(w2, row, r2, p2, None)
    eq(fails(cols), [], f"the reference host through the calibration view: {[v[1][:1] for v in cols.values() if v[1]]}")
    ch2 = dict(ch)
    t0 = ch["uio_in_1"][5][0]
    ch2["uio_in_1"] = ch["uio_in_1"][:5] + [(t0 + 1, ch["uio_in_1"][5][1])] + ch["uio_in_1"][6:]
    w2, r2, p2 = sj.hostcal_view(vcd1.Wave(ch2, pw.end_time), res)
    eq(fails(sj.judge(w2, row, r2, p2, None)[0]), ["rc"], "a drive record that is not the dump: rc")
    res3 = dict(res)
    res3["ref"] = dict(res["ref"], done=False)
    w2, r2, p2 = sj.hostcal_view(vcd1.Wave(ch, pw.end_time), res3)
    true("rc" in fails(sj.judge(w2, row, r2, p2, None)[0]), "a reference host that did not end: rc")


# ------------------------------------------------------------------------------------------------ serial bus spec
@test
def t_iec_constants_and_rows():
    eq((cs.TAT_MAX, cs.TNE_MAX, cs.TS_MIN, cs.TV_MIN, cs.TF_MAX, cs.TR_MIN, cs.TBB_MIN, cs.TYE_MIN, cs.TEI_MIN,
        cs.TRY_MAX, cs.TTK_MIN, cs.TTK_MAX, cs.TFR_MIN),
       (1000000, 200000, 20000, 20000, 1000000, 20000, 100000, 200000, 60000, 60000, 20000, 100000, 60000),
       "PRG 'Serial bus timing' table, ns")
    eq((cs.NODEV_MIN, cs.NODEV_MAX, cs.IDLE_MAX), (1000000, 2000000, 1000000), "the profile's own bounds")
    eq(cs.BAND, {"nom": {"ts": (60000, 80000), "tv": (20000, 30000)},
                 "fast": {"ts": (20000, 25000), "tv": (20000, 25000)}}, "bands")
    eq((cs.MARK_OK, cs.MARK_EOI, cs.MARK_NODEV, cs.MARK_FRAME, cs.MARK_RTMO), (0x00, 0x40, 0x80, 0x03, 0x02), "marks")
    r = cs.parse_row(C01)
    eq([(s["byte"], sorted(s["tags"])) for s in r["steps"]],
       [(0x28, ["atn"]), (0x62, ["atn", "rel"]), (0x48, []), (0x45, []), (0x4C, ["eoi"]),
        (0x3F, ["atn", "idle", "rel"])], "steps")
    eq((r["dev"], r["say"], r["rate"], r["want"], r["budget"], r["t"]["tat"], r["t"]["tf"]),
       (8, [], "nom", "pass", None, 100, 20), "defaults")
    r = cs.parse_row("K bus-fast a:48 a:62/t a:5F/i say=4F,0D dev=30 tat=990 tne=190 rate=fast noack=2 mute "
                     "--want red:rx --budget 30000")
    eq((r["dev"], r["say"], r["t"]["tat"], r["t"]["tne"], r["rate"], r["noack"], r["mute"], r["want"], r["budget"],
        sorted(r["steps"][1]["tags"])), (30, [0x4F, 0x0D], 990, 190, "fast", 2, True, "red:rx", 30000,
                                         ["atn", "rel", "turn"]), "switches")
    eq(cs.parse_row("K bus a:28 dev=none")["dev"], None, "dev=none")
    for bad in ("K bus", "K bus d:41", "K bus a:28/e", "K bus a:28 d:41/r", "K bus a:28 dev=3", "K bus a:28 dev=31",
                "K bus a:28 rate=slow", "K bus a:28 zz=1", "K bus a:2", "K bus " + " ".join(["a:28"] * 9)):
        raises(lambda b=bad: cs.parse_row(b), ValueError, bad)


@test
def t_iec_expect():
    e = cs.expect(cs.parse_row(C01))
    bus = [(0x28, True, False), (0x62, True, False), (0x48, False, False), (0x45, False, False), (0x4C, False, True),
           (0x3F, True, False)]
    eq((e["bus"], e["by"], e["recv"], e["sent"], e["items"], e["groups"], e["nodev"], e["stuck"]),
       (bus, ["chip"] * 6, bus, [], [("mark", 0x00)], 2, False, None), "C01")
    e = cs.expect(cs.parse_row(C02))
    eq(e["bus"], [(0x48, True, False), (0x62, True, False), (0x4F, False, False), (0x4B, False, False),
                  (0x0D, False, True), (0x5F, True, False)], "C02 bus")
    eq((e["by"], e["recv"], e["sent"], e["groups"]),
       (["chip", "chip", "dev", "dev", "dev", "chip"], [(0x48, True, False), (0x62, True, False), (0x5F, True, False)],
        [(0x4F, False), (0x4B, False), (0x0D, True)], 2), "C02 sides")
    eq(e["items"], [("data", 0x4F, False), ("data", 0x4B, False), ("data", 0x0D, True), ("mark", 0x00)], "C02 items")
    e = cs.expect(cs.parse_row("C10 bus a:28 a:62/r d:41/e a:3F/i dev=none"))
    eq((e["bus"], e["items"], e["groups"], e["nodev"]), ([], [("mark", 0x80)], 1, True), "no device")
    e = cs.expect(cs.parse_row("C12 bus a:29 a:62/r a:3F/i a:28 a:61/r d:5A/e a:3F/i"))
    eq((len(e["recv"]), e["items"], e["groups"]), (7, [("mark", 0), ("mark", 0)], 4), "another device first")
    e = cs.expect(cs.parse_row("C06 bus a:5E a:6F/t a:5F/i a:3E/r d:7F/e a:3F/i dev=30 say=A7"))
    eq((e["sent"], e["items"], e["groups"], len(e["bus"])),
       ([(0xA7, True)], [("data", 0xA7, True), ("mark", 0), ("mark", 0)], 4, 7), "device 30")   # 5E 6F | 5F | 3E | 3F
    e = cs.expect(cs.parse_row("P01 bus a:28 a:62/r d:11 d:22/e a:3F/i noack=4"))
    eq(([b[0] for b in e["bus"]], e["items"], e["stuck"], len(e["recv"])),
       ([0x28, 0x62, 0x11, 0x22], [("mark", 0x03)], "frame", 3), "no data accepted for the fourth byte")
    e = cs.expect(cs.parse_row("P02 bus a:48 a:62/t a:5F/i mute"))
    eq((e["items"], e["sent"], [b[0] for b in e["bus"]]), ([("mark", 0x02), ("mark", 0x00)], [], [0x48, 0x62, 0x5F]),
       "a talker that sends nothing")
    raises(lambda: cs.expect(cs.parse_row("K bus a:49 a:62/t a:5F/i say=41")), ValueError, "turnaround, no talker")


@test
def t_iec_words_and_formats():
    r = cs.parse_row(C01)
    eq(cs.check_tx_format(cs.REF_TX), [], "reference tx_format")
    eq(cs.tx_words(r, cs.REF_TX), [0x0128, 0x0562, 0x0048, 0x0045, 0x024C, 0x153F], "C01 TX words")
    f = {"byte_shift": 8, "atn": 0, "eoi": 1, "rel": 2, "turn": 3, "idle": 4}
    eq(cs.check_tx_format(f), [], "another tx_format")
    eq(cs.tx_words(cs.parse_row(C02), f), [0x4801, 0x620D, 0x5F15], "C02 TX words, byte in the high half")
    for bad in (dict(f, atn=8), dict(f, eoi=0), dict(f, byte_shift=9), dict(f, idle=16), {"byte_shift": 0}, None):
        true(cs.check_tx_format(bad), f"tx_format {bad} accepted")
    eq(cs.check_rx_format(cs.REF_RX), [], "reference rx_format")
    e = cs.expect(cs.parse_row(C02))
    eq(cs.rx_items([0x004F, 0x004B, 0x000D, 0x8040, 0x8000], cs.REF_RX),
       ([("data", 0x4F), ("data", 0x4B), ("data", 0x0D), ("mark", 0x40), ("mark", 0x00)], []), "RX items")
    eq(cs.rx_expect(e, cs.REF_RX), [("data", 0x4F), ("data", 0x4B), ("data", 0x0D), ("mark", 0x40), ("mark", 0x00)],
       "expected, EOI mark after")
    g = {"data": {"mask": 0x00FF, "match": 0x0001, "shift": 8}, "mark": {"mask": 0x00FF, "match": 0x0002, "shift": 8},
         "eoi_mark": "before"}
    eq(cs.check_rx_format(g), [], "another rx_format")
    eq(cs.rx_expect(e, g)[2:4], [("mark", 0x40), ("data", 0x0D)], "EOI mark before")
    eq(cs.rx_items([0x4F01, 0x4002, 0x0003], g)[0], [("data", 0x4F), ("mark", 0x40)], "items until a foreign word")
    true(cs.rx_items([0x0003], g)[1], "a word that is neither a data record nor a mark")
    for bad in (dict(g, eoi_mark="x"), dict(g, data={"mask": 0x01FF, "match": 1, "shift": 8}),
                dict(g, mark={"mask": 0x00FF, "match": 0x0001, "shift": 8}), {"data": {}}, None):
        true(cs.check_rx_format(bad), f"rx_format {bad} accepted")


@test
def t_iec_decoder_labels():
    # what the sigrok iec decoder prints as the second annotation of a byte (SRD iec, the gpib class): under ATN
    # the listen, talk and secondary addresses and the two universal commands; else printable ASCII, LF, CR
    for b, atn, want in ((0x28, True, "L8"), (0x29, True, "L9"), (0x3E, True, "LN"), (0x3F, True, "UNL"),
                         (0x48, True, "T8"), (0x5E, True, "TN"), (0x5F, True, "UNT"), (0x62, True, "R2"),
                         (0x6F, True, "R?"), (0xE2, True, "C2"), (0xF2, True, "O2"), (0x48, False, "H"),
                         (0x24, False, "$"), (0x0D, False, "CR"), (0x0A, False, "LF"), (0x00, False, " "),
                         (0xFF, False, " "), (0x7F, False, " "), (0xA7, False, " ")):
        eq(cs.gpib_label(b, atn), want, f"label of 0x{b:02X} atn={atn}")
    e = cs.expect(cs.parse_row(C01))
    want = [("28", "L8", " "), ("62", "R2", " "), ("48", "H", " "), ("45", "E", " "), ("4C", "L", "EOI"),
            ("3F", "UNL", " ")]
    eq(cj.sig_expect(e), want, "C01 as the decoder prints it")
    lines = []
    for k, (a, b, c) in enumerate(want):
        lines += [f"{k}00-{k}80 iec-1: {a}", f"{k}00-{k}80 iec-1: {b}", f"{k}00-{k}80 iec-1: {c}"]
    eq(cj.sig_parse(lines), want, "sigrok-cli lines back to bytes")
    eq(cj.sig_parse([x.rstrip() for x in lines]), want, "the same with trailing blanks stripped")
    raises(lambda: cj.sig_parse(lines[:4]), RuntimeError, "an incomplete byte")
    raises(lambda: cj.sig_parse(["garbage"]), RuntimeError, "a foreign line")
    eq(cj.sig_findings(want, e), [], "the expected bytes pass")
    true(cj.sig_findings(want[:4] + [("4C", "L", " ")] + want[5:], e), "a lost EOI passes")
    true(cj.sig_findings([("29", "L9", " ")] + want[1:], e), "one bit of one byte different passes")
    eq((cj.PD, cj.ANN), ("iec:data=data:clk=clk:atn=atn", "iec=items:gpib:eoi"), "decoder options")


# ------------------------------------------------------------------------------------------------ serial bus judge
C_BYTES = {"C01-listen": 6, "C02-talk": 6, "C03-both": 9, "C04-bytes": 8, "C05-talk6": 9, "C06-eoi1": 7,
           "C07-fastdev": 9, "C08-slow-l": 6, "C09-slow-t": 6, "C10-nodev-l": 0, "C11-nodev-t": 0, "C12-other": 7,
           "C13-fast": 9, "C14-gl": 4}


@test
def t_iec_rows_pass_and_content():
    rs = rows("iec.txt", cs)
    eq(list(rs), list(C_BYTES) + list(C_L2), "the 14 rows of PROFILE §3.9, then the rows of list repair 2")
    for key, row in rs.items():
        pw, res, plan, info = csy.run(row)
        cols, inf = cj.judge(pw, row, res, plan, None)
        eq(fails(cols), [], f"{key}: {[(c, v[1][:1]) for c, v in cols.items() if v[1]]}")
        eq(inf["bus_bytes"], dict(C_BYTES, **{k: v[1] for k, v in C_L2.items()})[key], f"{key} bytes on the bus")
        true(len(row["steps"]) <= 8, f"{key}: more than 8 TX words")
    inf = jinfo(cj, csy, rs["C13-fast"])
    eq((inf["times_ns"]["T_S"], inf["times_ns"]["T_V"]), ([20000, 20000], [20000, 20000]), "C13 bit times")
    inf = jinfo(cj, csy, rs["C01-listen"])
    eq((inf["times_ns"]["T_S"], inf["times_ns"]["T_V"]), ([70000, 70000], [20000, 20000]), "C01 bit times")
    d = csy.duration_cycles(rs["C14-gl"])
    true(200000 < d < 300000, f"C14-gl reference duration {d} cycles (about 260,000; inside the 500,000 bound)")


@test
def t_iec_hostcal_view():
    row = cs.parse_row("hc bus a:28 a:6F/r d:24/e a:3F/i a:48 a:6F/t a:5F/i say=00,FF")
    pw, res, plan, info = csy.run(row)
    ch = hostcal_wave(info, {"atn": 4, "clk": 5, "data": 6})
    res = as_ref(res)
    w2, r2, p2 = cj.hostcal_view(vcd1.Wave(ch, pw.end_time), res)
    cols, _ = cj.judge(w2, row, r2, p2, None)
    eq(fails(cols), [], f"the reference controller through the calibration view: "
                        f"{[v[1][:1] for v in cols.values() if v[1]]}")
    ch2 = dict(ch)
    t0 = ch["uio_in_6"][7][0]
    ch2["uio_in_6"] = ch["uio_in_6"][:7] + [(t0 + 1, ch["uio_in_6"][7][1])] + ch["uio_in_6"][8:]
    w2, r2, p2 = cj.hostcal_view(vcd1.Wave(ch2, pw.end_time), res)
    eq(fails(cj.judge(w2, row, r2, p2, None)[0]), ["rc"], "a drive record that is not the dump: rc")


# ------------------------------------------------------------------------------------------------ PROFILE r2 (fix 1)
# Written before the fix, from PROFILE r2 §3.5 (C2, C3, C10) and its sources (PRG "Serial bus timing" T2 and note 1,
# Figure 6-4 panel 1; KERNAL serial4.0 L36-L50, L171-L184): red on the judge and the device model of 31361fa30.
R2_BOTH = "K bus a:28 a:6F/r d:24/e a:3F/i a:48 a:6F/t a:5F/i say=00,FF"
R2_C08 = "K bus a:28 a:62/r d:48 d:45 d:4C/e a:3F/i tat=990 th=3000 tf=990 tye=600 tei=400"
R2_TALK = "K bus a:48 a:62/t a:5F/i say=4F tat=990"


def r2_run(line, knobs):
    row = cs.parse_row(line)
    pw, res, plan, info = csy.run(row, knobs)
    cols, inf = cj.judge(pw, row, res, plan, None)
    return row, pw, res, cols, inf


def r2_groups(v):
    """per ATN group of the run: (ATN fall, ATN rise, the device's last DATA pull before that rise)"""
    out = []
    for t0, t1 in cu.intervals(v["chip_atn"], v["end"]):
        out.append((t0, t1, [x for x in cu.edges(v["dev_data"], 1) if x < t1][-1]))
    return out


@test
def t_iec_r2_idle_is_an_instant_inside_the_bound():
    # C10: an instant T, not before the ATN rise and at most 1000 us after the data accepted of the IDLE byte, at
    # which the chip pulls none of the three lines. What the chip pulls after T is the next byte's (C1-C9).
    # The controller here goes on at the device's answer: 1000 us after the data accepted of UNLISTEN (0x3F) it
    # holds DATA low for bits 4 and 5 of TALK (0x48 = 0100 1000, bit 0 first), under the next ATN.
    row, pw, res, cols, inf = r2_run(R2_BOTH, {"go_fall": True, "idle": 310000})
    v = cj.view(pw)
    g = r2_groups(v)
    eq(len(g), 4, "ATN groups of the row")
    t_ack = g[1][2]                                      # data accepted of 0x3F, the only byte of group 2
    eq(g[1][1] - t_ack, 20000, "T_R of the IDLE byte (the reference controller's 20 us)")
    t_idle = t_ack + 330000                              # ATN released at 20 us, CLK at 20 + 310 us
    eq([cu.at(v["chip_" + n], t_idle) for n in ("atn", "clk", "data")], [0, 0, 0], "all three released at 330 us")
    eq((cu.at(v["chip_clk"], t_idle - 1), g[2][0] - t_idle), (1, 1), "CLK held until then; the next ATN fall 1 ns on")
    eq([cu.at(v["chip_" + n], t_ack + 1000000) for n in ("atn", "data")], [1, 1],
       "1000 us after data accepted: the next command under ATN, the chip pulls DATA (a 0 bit)")
    eq(fails(cols), [], f"the judge: {[(c, x[1][:1]) for c, x in cols.items() if x[1]]}")
    eq(inf["times_ns"]["T_idle"], [330000, 330000], "T_idle: data accepted to the idle instant, both IDLE bytes")
    # DATA held by the chip from the ATN rise on: the idle instant is its release
    for hold, red in ((999999, []), (1000000, []), (1000001, ["tim"]), (1500000, ["tim"])):
        row, pw, res, cols, inf = r2_run(R2_BOTH, {"idle_hold": hold})
        eq((fails(cols), inf["times_ns"]["T_idle"]), (red, [hold, hold]), f"DATA released {hold} ns after data accepted")
        if red:
            true(all(x.startswith("C10: T_idle = ") for x in cols["tim"][1]) and len(cols["tim"][1]) == 2,
                 f"the two IDLE bytes, by name: {cols['tim'][1]}")
    # CLK never released after an IDLE byte: no idle instant before the next ATN fall; the walk goes on from there
    row, pw, res, cols, inf = r2_run(R2_BOTH, {"idle_keep": True})
    eq(fails(cols), ["drv", "tim"], "CLK kept: tim (C10) and drv (CLK pulled at the end)")
    true(cols["tim"][1][0].startswith("C10: ") and "next ATN" in cols["tim"][1][0], cols["tim"][1][0])


@test
def t_iec_r2_answer_to_atn():
    # C2: the device's answer to ATN is a DATA pull that begins after the ATN fall, or, where its pull is older
    # than the ATN fall, the DATA line still low 1000 us after the ATN fall. C3: ready to send not before it.
    # R2_BOTH: at the ATN fall of UNLISTEN (group 2) the listener holds DATA low since data accepted of 0x24.
    row, pw, res, cols, inf = r2_run(R2_BOTH, None)
    v = cj.view(pw)
    g = r2_groups(v)
    eq([cu.at(v["dev_data"], t0) for t0, _, _ in g], [0, 1, 0, 0], "only the ATN fall of group 2 finds DATA low")
    eq((fails(cols), inf["times_ns"]["T_rts(stale)"]), ([], [1000001, 1000001]), "the C64's habit: 1 ms, then on")
    for wait, red in ((999999, []), (999998, ["tim"])):
        row, pw, res, cols, inf = r2_run(R2_BOTH, {"atn_wait": wait})
        eq((fails(cols), inf["times_ns"]["T_rts(stale)"]), (red, [wait + 1, wait + 1]), f"ready to send {wait + 1} ns")
    eq(cols["tim"][1], ["C3: ready to send 999999 ns after the ATN fall at " + str(r2_groups(cj.view(pw))[1][0])
                        + " ns; the device's DATA pull is older than that fall (data accepted of the byte before) "
                        "and is no answer to ATN before 1000000 ns (C2)"], "the finding names the rule")
    # the controller of the firmware's RTL run 1: on as soon as the DATA line is low, 110 us after the ATN fall
    row, pw, res, cols, inf = r2_run(R2_BOTH, {"go_low": 110000})
    eq((fails(cols), len(cols["tim"][1]), cols["tim"][1][0][:50]),
       (["tim"], 1, "C3: ready to send 110000 ns after the ATN fall at "), "run 1 on a default device: C3, once")
    # a DATA pull that begins after the ATN fall is the answer at once (r1 Q-D2-9 unchanged)
    row, pw, res, cols, inf = r2_run(R2_BOTH, {"go_fall": True})
    eq((fails(cols), inf["times_ns"]["T_rts(answer)"]), ([], [1, 1]), "on 1 ns after the device's DATA fall")


@test
def t_iec_r2_device_and_early_ready_to_send():
    # §3.6 r2: a ready to send that came before the device's answer is not lost: when the device answers and finds
    # CLK released after the controller has held it low since the ATN fall, it goes on (it reads the level of
    # CLK). The row completes and C3 is what is red.
    row, pw, res, cols, inf = r2_run(R2_C08, {"go_low": 110000})          # the line and the controller of run 1
    eq((res["complete"], res["peer"]["error"], len(res["peer"]["recv"])), (True, None, 6), "the row completes")
    eq(res["peer"]["recv"][-1], [0x3F, 1, 0], "UNLISTEN received under ATN")
    eq((fails(cols), len(cols["tim"][1]), cols["tim"][1][0][:50]),
       (["tim"], 1, "C3: ready to send 110000 ns after the ATN fall at "), "red in tim only, C3 by name")
    eq(res["pops"], [0x8000], "the controller's own record: ok")
    row, pw, res, cols, inf = r2_run(R2_C08, {"go_fall": True})
    eq((fails(cols), inf["times_ns"]["T_rts(stale)"], inf["times_ns"]["T_rts(answer)"]),
       ([], [1000001, 1000001], [1, 1]), "the earliest controller r2 allows, on the slow device: green")
    # ready to send in the very time step of the answer (990 us after both ATN falls): not before it
    row, pw, res, cols, inf = r2_run(R2_TALK, {"rts_at": 990000})
    eq((res["complete"], fails(cols), inf["times_ns"]["T_rts(answer)"]), (True, [], [0, 0]), "at the answer: green")
    # 1 ns before a DATA fall: C3; the controller then takes the still high DATA line for ready for data
    row, pw, res, cols, inf = r2_run(R2_TALK, {"rts_at": 989999})
    true("tim" in fails(cols) and cols["tim"][1][0].startswith("C3: ready to send at "), f"{cols['tim']}")
    true("before the device answered ATN" in cols["tim"][1][0], cols["tim"][1][0])


@test
def t_iec_r2_ref_switch_and_list():
    # the row switch ref=KNOB:US of the reference controller (§3.8 r2) and lists/hostcal-iec-ref.txt (§4 r2)
    r = cs.parse_row(R2_BOTH + " ref=go_low:110,idle:310")
    eq((r["ref"], cs.parse_row(R2_BOTH)["ref"]), ({"go_low": 110, "idle": 310}, {}), "ref switch")
    for bad in ("ref=go_low", "ref=go_low:0", "ref=tne:40", "ref=go_low:1x", "ref=", "ref=go_low:110,"):
        raises(lambda b=bad: cs.parse_row(R2_BOTH + " " + b), ValueError, bad)
    eq(csy.duration_cycles(r), csy.duration_cycles(cs.parse_row(R2_BOTH)), "D is the default controller's")
    a = csy.run(r)[3]["lines"]
    b = csy.run(cs.parse_row(R2_BOTH), {"go_low": 110000, "idle": 310000})[3]["lines"]
    true(a == b and a != csy.run(cs.parse_row(R2_BOTH))[3]["lines"], "the switch drives the knobs")
    base = "docs/plans/w11/judge-d2/plans/stub-park.json"
    hr = rows("hostcal-iec-ref.txt", cs)
    eq(sorted(hr), ["hr-C03-fall-go", "hr-C08-stale-go"], "the rows of the list")
    main = rows("iec.txt", cs)
    want = {"hr-C08-stale-go": ("C08-slow-l", {"go_low": 110}, "red:tim", ["tim"]),
            "hr-C03-fall-go": ("C03-both", {"go_fall": 1, "idle": 310}, "pass", [])}
    for k, r in hr.items():
        src, ref, w, red = want[k]
        items = r["line"].split()[2:]
        n = len(main[src]["line"].split()[2:])
        eq((items[:n], r["plan"], r["ref"], r["want"]), (main[src]["line"].split()[2:], base, ref, w), k)
        pw, res, plan, info = csy.run(r)                 # the bench step's view, offline (as t_iec_hostcal_view)
        w2, r2, p2 = cj.hostcal_view(vcd1.Wave(hostcal_wave(info, {"atn": 4, "clk": 5, "data": 6}), pw.end_time),
                                     as_ref(res))
        cols, _ = cj.judge(w2, r, r2, p2, None)
        eq((fails(cols), cu.verdict(cols, r["want"])[1]), (red, True), f"{k} through the calibration view")


@test
def t_iec_r2_over_budget_says_where():
    # a row that does not finish is red in rx at its budget; the finding says where the bus stood
    row = cs.parse_row(R2_BOTH)
    pw, res, plan = csy.silent(row)
    cols, _ = cj.judge(pw, row, res, plan, None)
    f = [x for x in cols["rx"][1] if x.startswith("not finished inside the row's budget")]
    eq(len(f), 1, f"one budget finding: {cols['rx'][1]}")
    true("ATN high, CLK high, DATA high" in f[0] and "the device has received 0 of 7 bytes" in f[0]
         and "no change on the three lines" in f[0], f[0])
    pw, res, plan, info = csy.run(row)                   # a run cut at the ATN release of the last byte: the chip
    v = cj.view(pw)                                      # still holds CLK, the device its data accepted
    t_cut = cu.edges(v["chip_atn"], 0)[-1]
    ch = {n: [x for x in pw.changes(n) if x[0] <= t_cut] for n in pw.names()}
    res2 = dict(res, over_budget=True, budget=4321)
    cols, _ = cj.judge(vcd1.Wave(ch, t_cut), row, res2, plan, None)
    f = [x for x in cols["rx"][1] if x.startswith("not finished inside the row's budget (4321 cycles after START)")]
    eq(len(f), 1, f"one budget finding: {cols['rx'][1]}")
    true("ATN high, CLK low (the chip pulls), DATA low (the device pulls)" in f[0]
         and "the last change: ATN released by the chip" in f[0] and "received 7 of 7 bytes" in f[0], f[0])


# ------------------------------------------------------------------------------------------------ r3 (fix 2)
@test
def t_r3_perm_engine():
    # the entry types on a line that is pulled 100-200 and 300-400 (written by hand from d2perm's definitions)
    ch = [(0, 0), (100, 1), (200, 0), (300, 1), (400, 0)]
    def run(typ, t0, t1, kw=None):
        tab = {"p": {"from": "a", "to": "b", "lines": {"x": (typ, "drv", "rule R")}},
               "rest": {"from": "a", "to": "b", "lines": {"x": ("A", None, "not judged")}}}
        ph = [(0, t0, "rest", {}), (t0, t1, "p", kw or {}), (t1, 500, "rest", {})]
        return dp.check({"x": ch}, 500, ph, tab, {"x": "line x"}).get("drv", [])
    for typ, t0, t1, bad in (("P", 100, 200, 0), ("P", 100, 201, 1), ("P", 99, 200, 1), ("R", 200, 300, 0),
                             ("R", 200, 301, 1), ("R", 199, 300, 1), ("R", 0, 100, 0), ("U", 50, 200, 0),
                             ("U", 50, 201, 1), ("U", 100, 150, 0), ("U", 220, 290, 0), ("U!", 50, 200, 0),
                             ("U!", 220, 290, 1), ("U!", 50, 100, 1), ("F", 150, 300, 0), ("F", 150, 301, 1),
                             ("F", 220, 290, 0), ("F!", 150, 300, 0), ("F!", 150, 200, 0), ("F!", 150, 199, 1),
                             ("F!", 220, 290, 0), ("F", 50, 150, 1), ("A", 0, 500, 0), ("U", 50, 350, 1)):
        eq(len(run(typ, t0, t1)), bad, f"{typ} over [{t0}, {t1})")
    eq((len(run("G", 100, 200, {"atn": True})), len(run("G", 100, 200, {"atn": False})),
        len(run("G", 200, 300, {"atn": False})), len(run("G", 200, 300, {"atn": True}))), (0, 1, 0, 1), "G")
    true("line x" in run("R", 150, 300)[0] and "rule R" in run("R", 150, 300)[0] and "'p'" in run("R", 150, 300)[0],
         "a finding names the line, the phase and the rule")
    tab = {"p": {"from": "a", "to": "b", "lines": {"x": ("R", "drv", "r")}}}
    raises(lambda: dp.check({"x": ch}, 500, [(0, 500, "q", {})], tab, {"x": "x"}), dp.PermError, "unknown phase")
    raises(lambda: dp.check({"x": ch}, 500, [(0, 400, "p", {})], tab, {"x": "x"}), dp.PermError, "end not covered")
    raises(lambda: dp.check({"x": ch}, 500, [(0, 100, "p", {}), (150, 500, "p", {})], tab, {"x": "x"}), dp.PermError,
           "a hole between two phases")
    raises(lambda: dp.check({"y": ch}, 500, [(0, 500, "p", {})], tab, {"y": "y"}), dp.PermError, "line without entry")
    m = dp.Marks()
    m.mark(0, "a")
    m.mark(50, "b")
    m.mark(40, "c")                                    # earlier than the mark before it: starts where that one starts
    eq([(a, b, n) for a, b, n, _ in m.phases(90)], [(0, 50, "a"), (50, 50, "b"), (50, 90, "c")], "marks")


@test
def t_r3_perm_tables_complete():
    import re
    for sp_, lines in ((cs, ("atn", "clk", "data")), (ss, ("clk", "cmd", "level"))):
        eq(tuple(sp_.PERM_LINES), lines, "the lines of the table")
        eq(dp.check_table(sp_.PERM, sp_.PERM_LINES), [], "every phase has an entry for every line")
        for name, ph in sp_.PERM.items():
            for ln in lines:
                typ, col, why = ph["lines"][ln]
                if typ == "A":
                    true(col is None and (len(why) > 20 or why == "as ATN"),
                         f"{name}/{ln}: an entry that is not judged says why")
                else:
                    true(col in ("drv", "tim"), f"{name}/{ln}: column {col!r}")
                    true(re.search(r"\b(C\d+|X\d|H\d+|N\d)\b|by construction|as ATN|nothing is pulled after", why),
                         f"{name}/{ln}: a judged entry names its rule: {why!r}")
    # the phases the serial-bus specification has: bus free, the ATN wait (with and without a device), each step
    # of a byte sent, the turnaround, each step of a byte received, the release after IDLE, the end; and those of
    # the optional rows and of a run the walk cannot follow
    eq(sorted(cs.PERM), sorted(["bus-free", "atn-lead", "atn-wait", "nodev-wait", "nodev-rel", "rts-wait", "byte",
                                "ack-wait", "ack-hold", "turn-ack", "talk-hold", "turn-clk", "listen-wait",
                                "listen-byte", "listen-ack", "idle-release", "frame-wait", "frame-end", "end", "tail",
                                "lost"]), "serial bus phases")
    eq(sorted(ss.PERM), sorted(["power", "init-clocks", "command", "turn", "window", "gap", "end"]), "SD phases")
    # must-not entries of the findings: the listener's CLK (F1), CLK and DATA without a device (F2), CMD after the
    # end (ES42)
    eq([cs.PERM[p]["lines"]["clk"][0] for p in ("listen-wait", "listen-byte", "listen-ack")], ["R"] * 3, "F1")
    eq((cs.PERM["nodev-wait"]["lines"]["clk"][0], cs.PERM["nodev-rel"]["lines"]["clk"][0],
        cs.PERM["nodev-wait"]["lines"]["data"][0], cs.PERM["nodev-rel"]["lines"]["data"][0]),
       ("U!", "F!", "F", "R"), "F2")
    eq([cs.PERM["end"]["lines"][x][0] for x in ("atn", "clk", "data")], ["R"] * 3, "the end of a serial-bus run")
    eq((ss.PERM["end"]["lines"]["level"][0], ss.PERM["window"]["lines"]["cmd"][0],
        ss.PERM["init-clocks"]["lines"]["level"][0]), ("R", "R", "A"), "SD: H11 whole interval, H6, H2 at the rises")
    eq([ss.PERM[p]["lines"]["clk"][0] for p in ss.PERM], ["A"] + ["R"] * 6, "SD: H1 from the first rise on")


@test
def t_r3_phases_cover_every_run():
    # every row of the lists: the phases tile the run from 0 to its end, are phases of the table, and the rows
    # together visit every phase of the table but "lost" (a silent chip visits that one)
    seen = {"sd": set(), "iec": set()}
    for name, spec, mod, syn in (("sd", ss, sj, ssy), ("iec", cs, cj, csy)):
        for lst in (f"{name}.txt", f"{name}-opt.txt"):
            for key, row in rows(lst, spec).items():
                pw, res, plan, _ = syn.run(row)
                cols, info = mod.judge(pw, row, res, plan, None)
                ph = info["phases"]
                eq((ph[0][0], ph[-1][1]), (0, pw.end_time), f"{key}: from 0 to the end")
                true(all(a[1] == b[0] and a[0] <= a[1] for a, b in zip(ph, ph[1:])), f"{key}: no hole")
                true(all(p[2] in spec.PERM for p in ph), f"{key}: phases of the table")
                seen[name] |= {p[2] for p in ph if p[1] > p[0]}
                if lst == f"{name}.txt":
                    eq(fails(cols), [], f"{key}: green with the reference master")
    row = cs.parse_row(C01)
    pw, res, plan = csy.silent(row)
    _, info = cj.judge(pw, row, res, plan, None)
    eq([p[2] for p in info["phases"]], ["bus-free", "lost"], "a silent chip: bus-free, then lost")
    eq(sorted(set(cs.PERM) - seen["iec"]), ["atn-lead", "lost", "tail"], "serial bus: the phases no row visits")
    # atn-lead: a controller that pulls CLK 5 us after ATN; tail: a row whose last byte leaves the chip the talker
    pw, res, plan, _ = csy.run(row, {"clk_lead": 5000})
    cols, info = cj.judge(pw, row, res, plan, None)
    eq((fails(cols), [p[1] - p[0] for p in info["phases"] if p[2] == "atn-lead"]), ([], [5000, 0]),
       "atn-lead: 5 us at the first ATN pull; none at the second, where the talker holds CLK already")
    row2 = cs.parse_row("K bus a:28 a:6F")
    pw, res, plan, _ = csy.run(row2)
    _, info = cj.judge(pw, row2, res, plan, None)
    eq(info["phases"][-1][2], "tail", "a row without IDLE at its end")
    eq(sorted(set(ss.PERM) - seen["sd"]), [], "SD: every phase is visited by a row")
    row = ss.parse_row(D01)
    pw, res, plan = ssy.silent(row)
    _, info = sj.judge(pw, row, res, plan, None)
    eq([p[2] for p in info["phases"]], ["power"], "SD, a silent chip: no clock, one phase")


@test
def t_r3_plan_values_fixed():
    # §1.4: the bench's poll gap and quiet time are the profile's; the plan's own are recorded and not used
    eq(cu.plan_values({"plan": "x"}), ({"poll_gap": 1000, "end_after": 20000}, {}), "a plan that sets neither")
    eq(cu.plan_values({"poll_gap": 1000, "end_after": 20000}), ({"poll_gap": 1000, "end_after": 20000}, {}), "same")
    eq(cu.plan_values({"poll_gap": 5, "end_after": 3000}),
       ({"poll_gap": 1000, "end_after": 20000}, {"poll_gap": 5, "end_after": 3000}), "other values are ignored")
    # the judge's floor, on the bench's own record: s_r + end_cycle = the pop that completed the stream; the dump
    # must reach 20000 cycles (500,000 ns) past it. S41 of the blind round: a plan with end_after 3000.
    res = {"complete": True, "over_budget": False, "s_r": 25406, "info": {"end_cycle": 27141}}
    t0 = (25406 + 27141) * 25
    eq(cu.tail_findings(res, {"end_after": 20000}, t0 + 500_000), [], "20000 cycles: at the floor")
    f = cu.tail_findings(res, {"end_after": 3000}, t0 + 499_975)
    true(len(f) == 2 and "19999 cycles" in f[0] and "20000" in f[0] and "end_after" in f[1],
         f"one cycle under the floor, and the plan's own value: {f}")
    true(cu.tail_findings(res, {"end_after": 3000}, t0 + 3300 * 25), "the run of S41: 3300 cycles")
    true(cu.tail_findings(res, {"end_after": 20000, "poll_gap": 90000}, t0 + 600_000),
         "a poll gap of the plan's, in a result that does not say the bench used the profile's")
    eq(cu.tail_findings(dict(res, info={"end_cycle": 27141, "fixed": {"poll_gap": 1000, "end_after": 20000}}),
                        {"end_after": 3000, "poll_gap": 90000}, t0 + 600_000), [], "the r3 bench ignored them")
    true(cu.tail_findings({"complete": True}, {}, 10**9), "a complete result without the record of its end")
    eq(cu.tail_findings(dict(res, over_budget=True), {}, t0), [], "a run cut at its budget has no quiet time (rx)")
    eq(cu.tail_findings(dict(res, complete=False), {}, t0), [], "an incomplete run is rc's")
    # the serial-bus twin: the same floor in the serial-bus judge's main_findings, and a chip that pulls a line
    # after its end record is seen by the phase "end" wherever in the quiet time it does so
    row = cs.parse_row(C01)
    res = {"complete": True, "s_r": 17766, "info": {"end_cycle": 100000}}
    t0 = (17766 + 100000) * 25
    eq(cj.main_findings("/nonexistent", row, res, {"end_after": 20000}, t0 + 500_000, False), [], "serial bus: floor")
    true(cj.main_findings("/nonexistent", row, res, {"end_after": 3000}, t0 + 75_000, False), "serial bus: 3000")
    eq(cj.main_findings("/nonexistent", row, res, {"end_after": 3000}, t0 + 75_000, True), [], "peer calibration")
    true(sj.main_findings("/nonexistent", ss.parse_row(D01), res, {"end_after": 3000}, t0 + 75_000, False), "SD: 3000")
    pw, res, plan, info = csy.run(row)
    v = cj.view(pw)
    for dt in (1000, 100_000, 199_000):                  # a 500 ns CLK pull anywhere after the last idle instant
        ch = {n: list(pw.changes(n)) for n in pw.names()}
        t = info["t_end"] + dt
        ch["uio_oe_5"] = cu.norm([x for x in ch["uio_oe_5"] if x[0] < t] + [(t, 1), (t + 500, 0)])
        cols, _ = cj.judge(vcd1.Wave(ch, pw.end_time), row, res, plan, None)
        eq(fails(cols), ["drv"], f"a CLK pull {dt} ns after the end")
    true(v["end"] - info["t_end"] >= 200_000, "the synthetic run has a tail")


@test
def t_r3_card_state_machine_is_one():
    # F4. The card answers by its own state (PLS Table 4-35); the expected stream follows the card.
    def ex(line):
        e = ss.expect(ss.parse_row(line))
        return ([c[0] for c in e["cmds"]], ["none" if it[0] == "none" else it[2] for it in e["items"]], e["end"],
                len(ss.rx_words(e, ss.REF_FORMAT)))
    # the busy bit of the first R3 inverted on the line. busy=1: the card is not ready, the chip reads ready and
    # sends CMD2: illegal in the idle state: no response: none, abort (3 x 4 words, none, abort = 14)
    eq(ex("K init pat=AA busy=1 bad=bit:41:39"), ([0, 8, 55, 41, 2], ["ok", "ok", "ok", "none"], "abort", 14), "S13")
    # busy=0: the card is ready, the chip reads busy and repeats CMD55: illegal in the ready state: no response
    eq(ex("K init pat=AA busy=0 bad=bit:41:39"), ([0, 8, 55, 41, 55], ["ok", "ok", "ok", "none"], "abort", 14), "S46")
    eq(ex("K init pat=AA busy=2 bad=bit:41:39:2"),
       ([0, 8, 55, 41, 55, 41, 2], ["ok"] * 5 + ["none"], "abort", 22), "second round")
    # the state machine itself, command by command (None = no response)
    row = ss.parse_row("K init pat=AA busy=1")
    st = ss.card_new()
    def r(idx, arg=0):
        x = ss.card_respond(row, st, idx, arg)
        return None if x is None else len(x)
    eq((r(2), r(3), r(41, 0x40FF8000), st["state"]), (None, None, None, 0), "idle: CMD2, CMD3, CMD41 without CMD55")
    eq((r(8, 0x1AA), r(55), r(41, 0x40FF8000), st["state"]), (48, 48, 48, 0), "CMD8, CMD55, ACMD41 busy: idle")
    eq((r(2), r(55), r(41, 0x40FF8000), st["state"]), (None, 48, 48, 1), "CMD2 in idle: none; then ready")
    eq((r(8, 0x1AA), r(55), r(41, 0x40FF8000), r(3), st["state"]), (None, None, None, None, 1),
       "ready: CMD8, CMD55, CMD41, CMD3 are illegal")
    eq((r(2), st["state"], r(2), r(55), r(3), st["state"]), (136, 2, None, None, 48, 3), "ident, then stand-by")
    eq((r(55, 0xB3680000), r(0), st["state"], r(55)), (48, None, 0, 48), "stand-by: CMD55 with the RCA; CMD0: idle")
    # the card on the bench and the expected stream: the reference host meets what expect() says, on every row
    for line in ("K init pat=AA busy=1 bad=bit:41:39", "K init pat=AA busy=0 bad=bit:41:39",
                 "K init pat=3C busy=3 bad=bit:41:39:2", "K init pat=A5 ver=1 busy=0 bad=bit:41:39"):
        row = ss.parse_row(line)
        pw, res, plan, _ = ssy.run(row)
        cols, _ = sj.judge(pw, row, res, plan, None)
        eq(fails(cols), [], line)
        eq(len(res["pops"]), len(ss.rx_words(ss.expect(row), ss.REF_FORMAT)), f"{line}: the count the bench waits for")


@test
def t_r3_ok_record_after_the_idle_instant():
    # Q1, C10 "then push the record ok": the pop frame that took the record must not have ended before the idle
    # instant. A pop log made by hand: 25 ns cycles, frames of 1000 cycles.
    row = cs.parse_row(C01)
    pw, res, plan, info = csy.run(row)
    cols, jinfo_ = cj.judge(pw, row, res, plan, None)
    eq(fails(cols), [], "no pop log: nothing to check")
    t_id = [p[0] for p in jinfo_["phases"] if p[2] == "end"][0]
    c_id = t_id // 25
    def judged(c0, end_cycle):
        r = dict(res, s_r=0, poplog=[[c0, 1, 1], [c0 + 50000, 0, 0]], info={"end_cycle": end_cycle})
        return [x for x in cj.judge(pw, row, r, plan, None)[0]["tim"][1] if x.startswith("C10: the record")]
    eq(len(judged(c_id - 5000, c_id - 4000)), 1, "the frame ended 4000 cycles before the idle instant")
    eq(len(judged(c_id - 1001, c_id - 1)), 1, "ended one cycle before it")
    eq(judged(c_id - 1000, c_id + 1), [], "ended after it: the record may have been pushed in between")
    eq(judged(c_id + 10, c_id + 1010), [], "began after it")
    r = dict(res, s_r=0, poplog=[[c_id - 9000, 1, 1], [c_id - 5000, 0, 0]], info={})
    eq(len([x for x in cj.judge(pw, row, r, plan, None)[0]["tim"][1] if x.startswith("C10: the record")]), 1,
       "no end_cycle: the next frame began before the idle instant")


@test
def t_r3_coverage_file_is_current():
    import d2cover
    t = d2cover.text()
    true(t.startswith("# W11-JUDGE-D2 coverage") and "## Part 1: drive permission" in t, "the script prints the file")
    eq(open(os.path.join(REPO, "docs/plans/w11/judge-d2/COVERAGE.md")).read() == t, True,
       "docs/plans/w11/judge-d2/COVERAGE.md is what d2cover.py prints (run d2cover.py --write)")
    for name in list(cs.PERM) + list(ss.PERM):
        true(f"| `{name}` |" in t, f"phase {name} is in the file")


# ------------------------------------------------------------------- r3 stage 2: random rows, the enumeration
@test
def t_r3_new_rows_and_old_rows_unchanged():
    import hashlib
    old = {"sd.txt": (19, "85e4bb08fb30fbb02bc84edc11d67fff7046890301d96629d85792657d7c58a2"), "iec.txt": (15, "fb03c0694f958a032f43c80007aff7247bc96674535bc1ff3af65dabf7c7dd1e")}
    for name, (n, sha) in old.items():
        head = "".join(open(os.path.join(LISTS, name)).readlines()[:n])
        eq(hashlib.sha256(head.encode()).hexdigest(), sha, f"lists/{name}: the lines of fix 1 are unchanged")
    rs = rows("sd.txt", ss)
    exp = ss.expect(rs["D19-crcecho"])                     # an R7 with a wrong CRC7 and a wrong echo: `crc`
    eq((exp["items"][0][2], ss.from_bits(exp["items"][0][1][28:40]) == 0x113, exp["end"], [c for c, _ in exp["cmds"]]),
       ("crc", False, "abort", [0, 8]), "D19: CRC7 and echo both wrong, the record is crc (H9), then abort")
    exp = ss.expect(rs["D20-flip-ready"])                  # the card is busy, the chip reads ready: CMD2 unanswered
    eq(([c for c, _ in exp["cmds"]], exp["items"][-1], exp["end"], exp["items"][2][1][8]),
       ([0, 8, 55, 41, 2], ("none",), "abort", 1), "D20")
    exp = ss.expect(rs["D21-flip-busy"])                   # the card is ready, the chip reads busy: CMD55 unanswered
    eq(([c for c, _ in exp["cmds"]], exp["items"][-1], exp["end"], exp["items"][2][1][8]),
       ([0, 8, 55, 41, 55], ("none",), "abort", 0), "D21")
    for key, why in (("D19-crcecho", {"echo_first": True}), ("D20-flip-ready", {"extra_round": 1}),
                     ("D21-flip-busy", {"stop_after": 1})):
        pw, res, plan, _ = ssy.run(rs[key], why)           # the wrong host each row is for
        cols, _ = sj.judge(pw, rs[key], res, plan, None)
        true(fails(cols), f"{key}: the wrong host {why} is green")


def _rr():
    import randrows
    return randrows


@test
def t_r3_randrows_same_seed_same_bytes():
    rr = _rr()
    for proto in ("sd", "iec"):
        a, b = rr.text(proto, "5EED01", 10), rr.text(proto, "5eed01", 10)
        eq(a == b and len(a.splitlines()) == 12, True, f"{proto}: the same seed gives the same bytes (10 rows, 2 "
                                                         "head lines)")
        true(rr.text(proto, "5EED02", 10) != a, f"{proto}: another seed gives other rows")
        true(rr.text(proto, "5EED01", 6).splitlines()[2:] == a.splitlines()[2:8], f"{proto}: a prefix is stable")
        with tempfile.TemporaryDirectory() as d:
            f = os.path.join(d, f"rand-{proto}.txt")
            rr.main(["--proto", proto, "--seed", "5EED01", "--n", "10", "--out", f])
            eq(open(f).read() == a, True, f"{proto}: the command line writes the same bytes")
    raises(lambda: rr.rows("sd", "xyz", 1), ValueError, "a seed that is not hex")
    raises(lambda: rr.rows("spi", "01", 1), ValueError, "an unknown protocol")


@test
def t_r3_randrows_legal_model_green_stub_red():
    rr = _rr()
    for proto, spec, syn, mod in (("sd", ss, ssy, sj), ("iec", cs, csy, cj)):
        keys = set()
        eq(len(rr.rows(proto, "A11CE", 16)), 16, f"{proto}: 16 rows asked for")
        for line, d in rr.rows(proto, "A11CE", 16):
            row = spec.parse_row(line)                     # the list parser takes it
            true(row["want"] == "pass" and row["key"] not in keys and "--" not in line, f"{line}: a plain row")
            keys.add(row["key"])
            pw, res, plan, _ = syn.run(row)                # the specification model's chip: green
            cols, _ = mod.judge(pw, row, res, plan, None)
            eq(fails(cols), [], f"the reference master on {line}")
            pw, res, plan = syn.silent(row)                # the silent stub: red
            cols, _ = mod.judge(pw, row, res, plan, None)
            true("rx" in fails(cols), f"the silent stub on {line}: {fails(cols)}")
            true(d <= rr.MAX_CYCLES[proto], f"{line}: D {d}")


@test
def t_r3_randrows_only_what_the_sources_define():
    rr = _rr()
    times = {n: (lo, hi) for n, lo, hi in rr.IEC_T}
    eq((len(rr.rows("sd", "0DD", 150)), len(rr.rows("iec", "0DD", 150)), sorted(times) == sorted(cs.DEV_T)),
       (150, 150, True), "150 rows of each protocol; a range for every device time")
    for line, _ in rr.rows("sd", "0DD", 150):
        row = ss.parse_row(line)
        true(row["seq"] == "id" and all(2 <= g <= 64 for g in row["ncr"]) and 0 <= row["odly"] <= 50, line)
        true(len(row["bad"]) <= 1, line)
        for b in row["bad"]:
            ok = (b["kind"] == "none" and b["cmd"] in (55, 41, 2, 3)) or (b["kind"] == "crc" and b["cmd"] in (8, 55, 3)) \
                or b["kind"] in ("pat", "vca") \
                or (b["kind"] == "bit" and b["cmd"] in (8, 55, 3) and 1 <= b["n"] <= 39) \
                or (b["kind"] == "bit" and b["cmd"] == 41 and b["n"] == 39)
            true(ok, f"{line}: a response fault the sources do not define the answer to")
            true(b["kind"] not in ("pat", "vca") or (row["ver"] == 2 and b["x"] != {"pat": 0, "vca": 1}[b["kind"]]), line)
    for line, _ in rr.rows("iec", "0DD", 150):
        row = cs.parse_row(line)
        exp = cs.expect(row)
        true(exp["stuck"] is None and not row["mute"] and row["noack"] is None and not row["ref"], line)
        true(1 <= len(row["steps"]) <= 8 and "idle" in row["steps"][-1]["tags"], line)
        for n, (lo, hi) in times.items():
            true(lo <= row["t"][n] <= hi or row["t"][n] == cs.DEV_T[n], f"{line}: {n}")
        data = [i for i, st in enumerate(row["steps"]) if "atn" not in st["tags"]]
        for i in data:                                     # EOI on the last data byte of a block and only there
            last = i + 1 >= len(row["steps"]) or "atn" in row["steps"][i + 1]["tags"]
            eq("eoi" in row["steps"][i]["tags"], last, f"{line}: EOI at step {i}")


@test
def t_r3_randrows_length_bound_and_reach():
    rr = _rr()
    for proto in ("sd", "iec"):
        m = {"sd": 60_000, "iec": 300_000}[proto]
        rs = rr.rows(proto, "B0", 12, m)
        true(len(rs) == 12 and all(d <= m for _, d in rs), f"{proto}: --max-cycles {m}")
        raises(lambda: rr.rows(proto, "B0", 2, 100), ValueError, f"{proto}: a bound no row can meet")
    import d2enum
    for proto, need in (("sd", {(8, "ok"), (8, "none"), (8, "crc"), (8, "echo"), (8, "crc+echo"), (55, "ok"),
                                (55, "none"), (55, "crc"), (41, "busy"), (41, "ready"), (41, "none"),
                                (41, "reads-ready"), (41, "reads-busy"), (2, "ok"), (2, "none"), (3, "ok"),
                                (3, "none"), (3, "crc")}),):
        got = set()
        for line, _ in rr.rows(proto, *d2enum.SPACE[proto]):
            got |= {x[:2] for x in d2enum.sd_states(ss.parse_row(line))[1]}
        eq(sorted(need - got), [], "every state and event of the SD model is reached by the search space")
    got = set()
    for line, _ in rr.rows("iec", *d2enum.SPACE["iec"]):
        row = cs.parse_row(line)
        got |= {"no device"} if row["dev"] is None else {x["cls"].split(" (")[0] for x in d2enum.iec_steps(row)}
        if row["dev"] is not None and row["say"] and any("turn" in x["tags"] for x in row["steps"]):
            got.add("talker")
    eq(sorted({"no device", "ATN", "ATN+REL", "ATN+TURN", "ATN+IDLE", "data", "data+EOI", "talker"} - got), [],
       "every kind of step of the serial-bus model is reached by the search space")


def _enum(name):
    import d2enum
    return d2enum, d2enum.result(name)


def _outcome(res, key):
    return next((o, d) for k, o, d in res["points"] if k == key)


@test
def t_r3_enumeration_no_point_uncovered():
    for name in ("iec", "sd"):
        en, res = _enum(name)
        c = en.counts(res)
        tot = {o: sum(c.get(k, {}).get(o, 0) for k in en.KINDS) for o in en.OUTC}
        true(sum(tot.values()) > 400 and tot["red"] > 300, f"{name}: {tot}")
        bad = [(k, d) for k, o, d in res["points"] if o == "UNCOVERED"]
        eq(bad[:3], [], f"{name}: {len(bad)} points UNCOVERED")
        for k, o, d in res["points"]:
            true(o in en.OUTC and (o != "limit" or len(d) > 40), f"{name}: {k}: {o}")
            if o == "red":
                true(d[0] in res["rows"], f"{name}: {k}: red on {d[0]}, not a mandatory row")
            if k[0] == "bound" and "failing" in k:
                true(o in ("red", "limit"), f"{name}: a failing value that is {o}: {k}")
            if k[0] in ("value", "decide", "store"):
                true(o == "red", f"{name}: {k}: {o} ({d})")


@test
def t_r3_enumeration_the_testers_cases():
    en, res = _enum("iec")
    for key, col in ((("line", "nodev-wait", "no device", "clk", "rel"), "tim"),       # I22, EI76, EI102
                     (("line", "nodev-wait", "no device", "data", "pull"), "drv"),     # EI101
                     (("line", "nodev-wait", "no device", "data", "pulse"), "drv"),
                     (("line", "listen-ack", "received byte (first of its turn)", "clk", "pull"), "drv"),  # I23
                     (("line", "listen-byte", "received byte (first of its turn)", "clk", "pulse"), "drv"),  # EI104
                     (("line", "end", "-", "clk", "pull"), "drv")):
        o, d = _outcome(res, key)
        true(o == "red" and col in d[1].split(","), f"{key}: {o} {d}")
    en, res = _enum("sd")
    for key, col in ((("decide", "CMD8", "crc+echo", "the echo checked before the CRC7"), "rx"),   # S32 to S34
                     (("decide", "CMD41", "reads-ready", "one more round after ready"), "frame"),  # F4, busy = 1
                     (("decide", "CMD41", "reads-busy", "leaves the loop on busy"), "frame"),      # F4, busy = 0
                     (("line", "end", "CMD3/ok", "cmd", "0"), "drv")):                              # ES42
        o, d = _outcome(res, key)
        true(o == "red" and col in d[1].split(","), f"{key}: {o} {d}")


@test
def t_r3_enumeration_goes_red_when_a_row_is_missing():
    import d2enum
    with tempfile.TemporaryDirectory() as d:
        f = os.path.join(d, "sd-short.txt")
        with open(f, "w") as fh:
            fh.write("D01-nom init pat=AA\n")
        res = d2enum.enumerate_proto("sd", lists=[f], space=("d2e0", 24))
        un = [k for k, o, _ in res["points"] if o == "UNCOVERED"]
        true(any(k[0] == "decide" and k[1] == "CMD8" and k[2] == "crc" for k in un),
             f"with D01 alone the CRC decision of CMD8 has no red row: {len(un)} uncovered")
        eq(d2enum.main.__module__, "d2enum", "the script")
        f2 = os.path.join(d, "iec-short.txt")
        with open(f2, "w") as fh:
            fh.write("C01-listen bus a:28 a:62/r d:48 d:45 d:4C/e a:3F/i\n")
        res = d2enum.enumerate_proto("iec", lists=[f2], space=("d2e0", 24))
        un = [k for k, o, _ in res["points"] if o == "UNCOVERED"]
        true(any(k[0] == "line" and k[1] == "nodev-wait" for k in un) and any(k[0] == "line" and "listen" in k[1]
                                                                             for k in un),
             f"with C01 alone the no-device and the listener phases have no red row: {len(un)} uncovered")


@test
def t_r3_equivalent_is_the_result_of_a_search():
    import d2enum
    P = d2enum.Proto("iec")
    row = cs.parse_row(C01)
    g = P.base(row)
    t0, t1, _ = next(p for p in g["info"]["phases"] if p[2] == "atn-wait")
    same = P.run(row, {"kind": "line", "line": "clk", "how": "pull", "t0": t0, "t1": t1, "bit": 40000})
    eq((same["cols"], same["log"] == g["log"], same["pops"] == g["pops"]), ([], True, True),
       "CLK held pulled where the model chip pulls it: the same drives, event for event")
    diff = P.run(row, {"kind": "line", "line": "clk", "how": "rel", "t0": t0, "t1": t1, "bit": 40000})
    true(diff["log"] != g["log"] and diff["cols"], "CLK held released there: other drives, and red")
    a = d2enum.norm([[5, "chip", "clk", True], [5, "chip", "data", True], [9, "chip", "data", True]])
    b = d2enum.norm([[5, "chip", "data", True], [5, "chip", "clk", True]])
    eq(a, b, "the order inside a time step and a drive that changes nothing do not count")
    true(d2enum.norm([[5, "chip", "clk", True]]) != d2enum.norm([[6, "chip", "clk", True]]), "a time does")


# ------------------------------------------------------------------------------------------------ shared
@test
def t_sim_lines_and_waits():
    sim = d2sim.Sim({"p": ("pp", 1, 1), "o": ("od", 5)})
    a, b = sim.io("chip"), sim.io("peer")
    log = []

    def chip():
        yield ("delay", 10)
        a.set("p", 0)
        a.set("o", True)
        yield ("delay", 10)
        a.set("p", None)                         # released: the peer's value shows, then the pull level
        yield ("delay", 30)
        a.set("o", False)

    def peer():
        ok = yield ("edge", "p", 0, None)
        log.append(("fall", b.now(), ok, b.get("p"), b.was("p")))
        yield ("delay", 5)
        b.set("p", 0)
        b.set("o", True)
        ok = yield ("edge", "o", 1, 20)          # the chip still pulls: time-out
        log.append(("tmo", b.now(), ok, b.get("o")))
        yield ("delay", 1)
        b.set("p", None)
        b.set("o", False)
        ok = yield ("level", lambda: b.get("o") == 1, None)
        log.append(("high", b.now(), ok))

    sim.add("chip", chip(), a)
    sim.add("peer", peer(), b)
    sim.run(1000)
    eq(sim.errors, [], "errors")
    eq(log, [("fall", 10, True, 0, 1), ("tmo", 35, False, 0), ("high", 50, True)], "what the peer saw")
    eq(sim.bus.changes["p"], [(0, 1), (10, 0), (36, 1)], "push-pull line: chip, then peer, then the pull level")
    eq(sim.bus.changes["o"], [(0, 1), (10, 0), (50, 1)], "open-drain line: low while either pulls")
    sim = d2sim.Sim({"p": ("pp", 1, 1)})
    b = sim.io("peer")

    def hasty():
        yield ("edge", "p", 0, 5)
        b.set("p", 0)                            # in the time step of its trigger: not allowed
    sim.add("peer", hasty(), b)
    sim.run(100)
    true(sim.errors, "a drive in the time step of the trigger is an error")


@test
def t_same_program_and_hyg():
    p = {"plan": "init100", "words": [1, 2, 3], "cores": [{"core": 1, "words": [7]}], "cfg_bursts": [[1, [2]]]}
    n = {"plan": "init", "words": [1, 2, 3], "cores": [{"core": 1, "words": [7]}], "cfg_bursts": [[1, [9]]]}
    eq(cu.same_program(p, n), [], "the same program at another rate")
    true(cu.same_program(dict(p, words=[1, 2, 4]), n), "another program word passes")
    true(cu.same_program(dict(p, cores=[]), n), "a missing core passes")
    true(cu.same_program(p, None), "no nominal plan passes")
    res = {"finish": {"flags": 0, "chip_stat": 0, "hif_err": 0, "cores": {}}, "padmon": {"errors": []}}
    eq(cu.hyg_findings(res, {"plan": "x"}), [], "clean")
    true(cu.hyg_findings(res, {"actions": [{"at": 5, "op": "pop"}]}), "a timed action passes")
    true(cu.hyg_findings(dict(res, finish=dict(res["finish"], flags=0x08)), {}), "OVERRUN passes")
    true(cu.hyg_findings(dict(res, finish=dict(res["finish"], cores={"1": 0x10})), {}), "ILL of core 1 passes")
    true(cu.hyg_findings(dict(res, padmon={"errors": ["x"]}), {}), "a pad monitor error passes")
    eq(cu.verdict({"rc": ("PASS", []), "rx": ("FAIL", ["x"])}, "red:rx"), ("FAIL", True, ["rx"]), "red:rx")
    eq(cu.verdict({"rc": ("FAIL", ["x"]), "rx": ("FAIL", ["x"])}, "red:rx")[1], False, "rc must be green")
    eq(cu.verdict({"rc": ("PASS", [])}, "pass"), ("PASS", True, []), "pass")
    raises(lambda: cu.verdict({"rc": ("PASS", [])}, "maybe"), ValueError, "want")
    eq(cu.bench_level([[5, "peer", "x", 0], [7, "ref", "x", 1], [9, "peer", "x", None], [12, "ref", "x", None]],
                      "x", "pp", 1), [(0, 1), (5, 0), (7, 1)], "push-pull: the reference master first")
    eq(cu.bench_level([[5, "peer", "x", True], [7, "ref", "x", True], [9, "peer", "x", False],
                       [12, "ref", "x", False]], "x", "od"), [(0, 1), (5, 0), (12, 1)], "open drain: either pulls")


@test
def t_lists_consistent():
    for name, spec, base in (("sd", ss, "docs/plans/w11/judge-d2/plans/stub-park.json"),
                             ("iec", cs, "docs/plans/w11/judge-d2/plans/stub-park.json")):
        main = rows(f"{name}.txt", spec)
        stub = rows(f"stub-{name}.txt", spec)
        hc = rows(f"hostcal-{name}.txt", spec)
        eq(sorted(stub), sorted("st-" + k for k in main), f"stub-{name}: every row of {name}.txt")
        for k, r in main.items():
            s = stub["st-" + k]
            a = r["line"].split()[2:]
            b = [x for x in s["line"].split()[2:]]
            eq(b[:len(a)], a, f"st-{k}: the row's own items")
            eq((s["plan"], s["want"], b[len(a):len(a) + 2]), (base, "red:rx", ["--want", "red:rx"]), f"st-{k}")
            true(s["budget"] is not None and 20000 <= s["budget"], f"st-{k}: --budget")
        true(len(hc) >= 8, f"hostcal-{name}: at least 8 rows")
        for k, r in hc.items():
            true(k.startswith("hc-") and k[3:] in main, f"{k}: not a row of {name}.txt")
            eq((r["line"].split()[2:], r["plan"], r["want"]), (main[k[3:]]["line"].split()[2:], base, "pass"), k)
    p = json.load(open(os.path.join(REPO, "docs/plans/w11/judge-d2/plans/stub-park.json")))
    eq((p["words"], p["cfg_bursts"], p["chip_cfg"], p["regs"]), ([0x6500], [], [], []), "the stub: one PARK word")
    eq((ss.check_format(p["rx_format"]), cs.check_rx_format(p["rx_format"]), cs.check_tx_format(p["tx_format"])),
       ([], [], []), "the stub plan's formats are valid for both protocols")


@test
def t_main_without_a_dump():
    with tempfile.TemporaryDirectory() as d:
        for mod, line, proto in ((sj, D01, "sdhost"), (cj, C01, "iec")):
            json.dump({"complete": True}, open(os.path.join(d, "result.json"), "w"))
            json.dump({"plan": "x"}, open(os.path.join(d, "plan.json"), "w"))
            rc = mod.main(["--dir", d, "--row", line, "--no-sigrok"])
            v = json.load(open(os.path.join(d, "verdict.json")))
            eq((rc, v["verdict"], v["as_wanted"], v["fails"], v["proto"]), (1, "FAIL", False, ["rc"], proto),
               f"{proto} main without a dump")
            os.remove(os.path.join(d, "result.json"))
            rc = mod.main(["--dir", d, "--row", line, "--no-sigrok"])
            eq((rc, json.load(open(os.path.join(d, "verdict.json")))["fails"]), (1, ["rc"]), f"{proto} no result.json")


# ------------------------------------------------------------- correction 1 of the drive-permission tables
# 2026-12-23: the frozen serial-bus firmware was red on C07-fastdev under the r3 table: phase turn-ack begins at
# the device's data accepted, which a device without delay gives 1 ns after the CLK pull that ends bit 7; the chip
# releases the DATA pull of that bit (a 0) two clock cycles after the CLK pull. C7 gives no time for that release,
# C11 gives a latest instant for the DATA pull of the turnaround, and the computer does the same (KRN L86-L89
# release DATA with the CLK pull, L135 pulls it again). The entry forbade more than its rule.
C07 = ("C07-fastdev bus a:28 a:6F/r d:24/e a:3F/i a:48 a:6F/t a:5F/i say=00,FF tat=0 th=0 tf=0 tye=200 tei=80 "
       "tdc=0 tda=80 tne=0 try=0 ts=20 tv=60 tbb=100 tfr=60")


def _turn_ack(knobs, line=C07):
    """-> (red columns, the tim findings, the chip's DATA pull before / at the start of turn-ack and its changes
    inside the phase relative to the start, the phase's length)"""
    row = cs.parse_row(line)
    pw, res, plan, _ = csy.run(row, knobs)
    cols, info = cj.judge(pw, row, res, plan, None)
    t0, t1 = next((p[0], p[1]) for p in info["phases"] if p[2] == "turn-ack")
    ch = cj.view(pw)["chip_data"]
    return (fails(cols), list(cols["tim"][1]), cu.at(ch, t0 - 1), cu.at(ch, t0),
            [(t - t0, v) for t, v in ch if t0 < t < t1], t1 - t0)


@test
def t_c1_the_lists_line_of_c07_is_the_twins():
    eq(rows("iec.txt", cs)["C07-fastdev"], cs.parse_row(C07), "the twin is built on the list's own line")


@test
def t_c1_c07_twin_of_the_kept_dump_is_green():
    # the kept dump: CLK pulled at 10115550 ns, the device's DATA pull at 10115551, the chip's DATA released at
    # 10115600 and pulled again at 10138300, ATN released at 10138325. The twin: the reference controller with the
    # release of bit 7 50 ns after the CLK pull
    red, first, before, at0, inside, length = _turn_ack({"d7_hold": 50})
    eq((before, at0, inside, length), (1, 1, [(49, 0), (20048, 1)], 20049),
       "the twin has the dump's order: the pull of bit 7 is on when the phase begins, ends 49 ns later, and DATA "
       "is pulled again 1 ns before the ATN release")
    eq((red, first), ([], []), "the twin of the frozen firmware's C07 run")


@test
def t_c1_a_pull_left_from_bit_7_may_end_at_any_time_before_the_take():
    for hold in (2, 50, 5000, 15000, 19000):
        red, first, before, at0, inside, _ = _turn_ack({"d7_hold": hold})
        eq((before, at0, [v for _, v in inside], red), (1, 1, [0, 1], []), f"released {hold} ns after the CLK pull")
    # the device of the other rows accepts 20 us after the CLK pull at the earliest: the release is then older
    # than the phase and nothing is left (the r3 entry was right there)
    red, first, before, at0, inside, _ = _turn_ack({"d7_hold": 50}, C02)
    eq((before, at0, [v for _, v in inside], red), (0, 0, [1], []), "C02: no pull left")


@test
def t_c1_turn_ack_wrong_chips_stay_red():
    def red_in(knobs, text, line=C07):
        red, first, before, at0, inside, _ = _turn_ack(knobs, line)
        true("tim" in red and any("'turn-ack'" in f and text in f for f in first),
             f"{knobs}: red {red}: {[f[:150] for f in first]}")
        return before, at0, [v for _, v in inside]
    # no pull by the ATN release, after the pull of bit 7 has ended
    eq(red_in({"d7_hold": 50, "late_data": 5}, "still released when the phase ends"), (1, 1, [0]), "no pull")
    eq(red_in({"d7_hold": 50, "late_data": 1}, "still released when the phase ends"), (1, 1, [0]), "1 ns late")
    # a second release after the chip has taken DATA (the pull of bit 7 ended, DATA taken, released, taken)
    eq(red_in({"d7_hold": 50, "turn_take": 5000, "turn_drop": (10000, 15000)}, "released again"),
       (1, 1, [0, 1, 0, 1]), "second release")
    eq(red_in({"d7_hold": 50, "turn_take": 5000, "turn_drop": (19000, 19990)}, "released again"),
       (1, 1, [0, 1, 0, 1]), "second release, late")
    # nothing left from bit 7: DATA taken, released, taken (red in r3 and still)
    eq(red_in({"turn_take": 5000, "turn_drop": (10000, 15000)}, "released again"), (0, 0, [1, 0, 1]), "C07")
    eq(red_in({"turn_take": 5000, "turn_drop": (10000, 15000)}, "released again", C02), (0, 0, [1, 0, 1]), "C02")
    eq(red_in({"turn_take": 1, "turn_drop": (10000, 15000)}, "released again"), (0, 0, [1, 0, 1]), "take at once")
    # never pulled at all
    red, first, _, _, _, _ = _turn_ack({"late_data": 20000})
    true("tim" in red, f"DATA pulled 20 us after the ATN release: {red}")


@test
def t_c1_data_pulled_with_the_atn_release_is_no_later_than_it():
    # C11: "pull DATA no later than it releases ATN": the same instant is in time, 1 ns after it is not
    for line in (C07, C02):
        red, first, before, at0, inside, _ = _turn_ack({"turn_take": 20000}, line)
        eq((inside, red), ([], []), "DATA pulled at the instant of the ATN release")
        red, first, _, _, inside, _ = _turn_ack({"late_data": 1}, line)
        true("tim" in red and inside == [], f"DATA pulled 1 ns after the ATN release: {red}")


@test
def t_c1_turn_ack_line_high_is_red():
    # the DATA line high at any instant between data accepted and ready for data (C11 speaks of the line): the
    # device lets go for 5 us while the chip has not yet pulled
    case = next(c for c in dc.CASES["iec"] if c[0] == "iec-turn-line-high")
    row, pw, res, plan = dc.build("iec", case)
    cols, info = cj.judge(pw, row, res, plan, None)
    t0, t1 = next((p[0], p[1]) for p in info["phases"] if p[2] == "turn-ack")
    hi = [t for t in cu.edges(cj.view(pw)["data"], 1) if t0 < t < t1]
    true(len(hi) == 1 and "tim" in fails(cols) and any("C11: DATA is high" in f for f in cols["tim"][1]),
         f"line high at {hi}: {fails(cols)} {cols['tim'][1][:1]}")


@test
def t_c1_turn_ack_entry():
    typ, col, why = cs.PERM["turn-ack"]["lines"]["data"]
    eq((typ, col), ("F<U!", "tim"), "the DATA entry of turn-ack (correction 2: FU! became F<U!)")
    true("C11" in why and "C7" in why and "KRN L86-L89" in why, "the entry cites its rules")
    eq(dp.counts(cs.PERM, cs.PERM_LINES).get("F<U!"), 1, "one entry of the type in the serial-bus table")
    eq(dp.counts(ss.PERM, ss.PERM_LINES).get("F<U!"), None, "none in the SD table")


def _starts(name, spec, mod, syn, row, knobs=None):
    """one reference run -> [(phase, the phase before it, t0, who has an edge at t0, {line: (type before, type)})]"""
    pw, res, plan, _ = syn.run(row, knobs) if knobs else syn.run(row)
    _, info = mod.judge(pw, row, res, plan, None)
    v = mod.view(pw)
    if name == "iec":
        chip = {t for k in ("chip_atn", "chip_clk", "chip_data") for t, _ in v[k]}
        peer = {t for k in ("dev_atn", "dev_clk", "dev_data") for t, _ in v[k]}
        atn = v["chip_atn"]
    else:
        chip, peer, atn = {t for t, _ in v["clk"]}, set(), None
    out = []
    for prev, cur in zip([None] + info["phases"], info["phases"]):
        t0, _, ph = cur
        who = "bench" if t0 == 0 else "chip" if t0 in chip else "peer" if t0 in peer else "none"
        types = {}
        for ln in spec.PERM_LINES:
            pair = []
            for p in (prev, cur):
                typ = spec.PERM[p[2]]["lines"][ln][0] if p else None
                if typ == "G":
                    typ = "P" if cu.at(atn, t0) else "R"
                pair.append(typ)
            types[ln] = tuple(pair)
        out.append((ph, prev[2] if prev else None, t0, who, types))
    return out


def _all_starts():
    out = []
    for name, spec, mod, syn in (("sd", ss, sj, ssy), ("iec", cs, cj, csy)):
        for lst in (f"{name}.txt", f"{name}-opt.txt"):
            for key, row in rows(lst, spec).items():
                out += [(name, key) + s for s in _starts(name, spec, mod, syn, row)]
    row = cs.parse_row(C07)
    for knobs in ({"d7_hold": 50}, {"go_fall": True}, {"clk_lead": 5000}):
        out += [("iec", "C07+" + str(knobs)) + s for s in _starts("iec", cs, cj, csy, row, knobs)]
    return out


@test
def t_c1_every_phase_says_what_begins_it_and_the_runs_agree():
    # the table says for every phase what begins it: an edge of the chip itself, an event of the peer, an instant
    # counted from an edge of the chip, time 0, or (tail, lost) whatever the walk found last. Every phase of every
    # reference run of the four lists begins that way: no phase begins at an event of the peer without the table
    # saying so
    for spec in (cs, ss):
        eq(dp.check_review(spec.PERM, spec.PERM_LINES), [], "every phase has its start and a statement per line")
    seen = {}
    for name, key, ph, prev, t0, who, types in _all_starts():
        spec = cs if name == "iec" else ss
        kinds = spec.PERM[ph]["start"][0]
        if "any" in kinds:
            continue
        ok = who in kinds or (who == "none" and "time" in kinds) or (who == "chip" and "time" in kinds)
        true(ok, f"{name} {key}: phase {ph!r} begins at {t0} ns with an edge of {who!r}; the table says {kinds}")
        seen.setdefault((name, ph), set()).add(who)
    peer = sorted(k for k, v in seen.items() if "peer" in v)
    eq(peer, [("iec", "ack-hold"), ("iec", "turn-ack")], "the phases that begin at an event of the peer")
    eq(sorted((n, p) for n, sp_ in (("iec", cs), ("sd", ss)) for p, e in sp_.PERM.items() if "peer" in e["start"][0]),
       peer, "and the table says the same")


@test
def t_c1_what_a_phase_inherits_at_a_peer_event_is_allowed():
    # a phase that begins at an event of the peer can begin at any instant of the phase before it: whatever the
    # entry of the phase before allows the chip still to do (a pull not yet released under F, a pull not yet made
    # under U) the entry of the new phase must allow too. Written by hand from the definitions of the types:
    for prev, nxt, ok in (("F", "F", True), ("F", "U!", False), ("F", "F<U!", True), ("F", "P", False),
                          ("F", "R", False), ("F", "A", True), ("P", "P", True), ("P", "R", False), ("P", "F", True),
                          ("P", "U!", True), ("R", "R", True), ("R", "P", False), ("R", "U", True),
                          ("U", "U", True), ("U", "F", False), ("U", "P", False), ("U", "F<U!", True),
                          ("A", "A", True), ("A", "P", False), ("A", "F", False), ("F!", "R", False)):
        eq(dp.inherits(prev, nxt), ok, f"{prev} then {nxt}")
    pairs = {}
    for name, key, ph, prev, t0, who, types in _all_starts():
        if who != "peer":
            continue
        for ln, (a, b) in types.items():
            true(dp.inherits(a, b), f"{name} {key}: {prev!r} ({a}) then {ph!r} ({b}) on {ln} at {t0} ns")
        pairs.setdefault((prev, ph), 0)
        pairs[(prev, ph)] += 1
    eq(sorted(pairs), [("ack-wait", "ack-hold"), ("ack-wait", "turn-ack")], "the pairs the runs have")
    true(min(pairs.values()) >= 10, f"each many times: {pairs}")


@test
def t_c1_coverage_prints_every_entry_looked_at():
    import d2cover
    part = "\n".join(d2cover.part1b())
    true(part.startswith("## Part 1b"), "the review has its part")
    n = {"iec": 0, "sd": 0}
    for name, spec in (("iec", cs), ("sd", ss)):
        for ph, e in spec.PERM.items():
            for ln in spec.PERM_LINES:
                verdict, why = e["review"][ln]
                true(verdict in ("holds", "corrected") and why.strip(), f"{name} {ph} {ln}")
                true(f"| `{ph}` | {spec.PERM_HEADS[ln]} |" in part, f"{name} {ph} {ln} is printed")
                n[name] += 1
    eq(n, {"iec": 63, "sd": 21}, "every entry of both tables")
    corrected = [(ph, ln) for spec in (cs, ss) for ph, e in spec.PERM.items() for ln in spec.PERM_LINES
                 if e["review"][ln][0] == "corrected"]
    eq(corrected, [("turn-ack", "data")], "the entries corrected")
    true("entries looked at: 84" in part and "corrected: 1" in part, "the counts are printed")


# ------------------------------------------------------------- correction 2 of the drive-permission table
# 2026-12-23, the second blind round's CHECK-1 (ruled in tier): the F entries for DATA and FU! let a pull that is on
# when the phase begins stay on for the whole phase; the PROFILE's own rules name a release (C1, C7, C8). The table
# is derived (STATUS section 8, PROFILE §1.3): a state left from the phase before is allowed only where a rule
# entitles the chip to still hold it, and it must have ended BEFORE the chip's next action that depends on the line
# it covers; a pull that begins at a phase's first instant is a pull of that phase.
def _eng(ch, typ, col="drv"):
    """one line x over the phase [100, 200) under an entry of type typ -> the findings"""
    tab = {"p": {"from": "a", "to": "b", "lines": {"x": (typ, col, "rule R")}},
           "rest": {"from": "a", "to": "b", "lines": {"x": ("A", None, "not judged")}}}
    ph = [(0, 100, "rest", {}), (100, 200, "p", {}), (200, 500, "rest", {})]
    return dp.check({"x": ch}, 500, ph, tab, {"x": "line x"}).get(col, [])


@test
def t_c2_engine_a_pull_at_the_first_instant_is_a_pull_of_the_phase():
    # F, F!, F<: only a pull that is on BEFORE the phase begins is left from the phase before; one that begins at
    # the phase's first instant is a new pull of this phase, which these types forbid
    for typ in ("F", "F!", "F<"):
        f = _eng([(0, 0), (100, 1), (150, 0)], typ)
        true(len(f) == 1 and "the first instant of the phase" in f[0] and "line x" in f[0] and "rule R" in f[0],
             f"{typ}: a pull that begins with the phase and ends in it: {f}")
        eq(_eng([(0, 0), (99, 1), (150, 0)], typ), [], f"{typ}: the same pull begun 1 ns before the phase")
        eq(_eng([(0, 0), (50, 1), (100, 0)], typ), [], f"{typ}: a left pull that ends with the phase's start")
        eq(_eng([(0, 0)], typ), [], f"{typ}: never pulled")
        f = _eng([(0, 0), (50, 1), (120, 0), (150, 1)], typ)
        true(len(f) == 1 and "pulled again at 150" in f[0], f"{typ}: a new pull inside: {f}")
        f = _eng([(0, 0), (150, 1)], typ)
        true(len(f) == 1 and "pulled at 150" in f[0], f"{typ}: nothing left, a pull inside: {f}")


@test
def t_c2_engine_left_state_ends_before_the_event():
    # F<: a pull left from the phase before must have ended BEFORE the event that ends this phase: a release at
    # that very instant is late (the chip's action at the event already needed the line). F lets it last (its end
    # is in a later phase's entry); F! asks for the release by the instant, the instant included
    eq(_eng([(0, 0), (50, 1), (199, 0)], "F<"), [], "F<: released 1 ns before the end")
    eq(_eng([(0, 0), (50, 1), (101, 0)], "F<"), [], "F<: released 1 ns after the start")
    for what, ch in (("kept through the phase", [(0, 0), (50, 1)]),
                     ("released at the very end", [(0, 0), (50, 1), (200, 0)]),
                     ("released 1 ns after the end", [(0, 0), (50, 1), (201, 0)])):
        f = _eng(ch, "F<")
        true(len(f) == 1 and "still pulled when the phase ends" in f[0], f"F<: {what}: {f}")
    eq(_eng([(0, 0), (50, 1)], "F"), [], "F: a left pull may last through the phase")
    eq(_eng([(0, 0), (50, 1), (200, 0)], "F"), [], "F: and end with it")
    eq(_eng([(0, 0), (50, 1), (200, 0)], "F!"), [], "F!: released at the very end is in time")
    f = _eng([(0, 0), (50, 1), (201, 0)], "F!")
    true(len(f) == 1 and "still pulled when the phase ends" in f[0], f"F!: 1 ns late: {f}")
    for typ in ("F", "F!", "F<", "F<U!"):
        true(typ in dp.TYPES and typ in dp.WORDS, f"the dictionary has {typ}")
    true("FU!" not in dp.TYPES, "FU! (correction 1) is replaced by F<U!")


@test
def t_c2_engine_turnaround_type():
    # F<U! over [100, 200): a pull left from the phase before MUST end (once); then, and where nothing is left: at
    # most one change, to pulled, and pulled when the phase ends (a pull exactly at the end is in time). Correction
    # 1's FU! with one difference: the left pull kept through the phase is red
    def n(ch):
        return _eng(ch, "F<U!", "tim")
    good = {"left pull ends, then pulled": [(0, 0), (50, 1), (120, 0), (180, 1)],
            "nothing left, pulled once": [(0, 0), (150, 1)],
            "left pull ends with the phase's start": [(0, 0), (50, 1), (100, 0), (150, 1)],
            "left pull ends, pulled exactly at the end": [(0, 0), (50, 1), (120, 0), (200, 1)],
            "left pull ends 1 ns before the end, pulled at the end": [(0, 0), (50, 1), (199, 0), (200, 1)],
            "nothing left, pulled exactly at the end": [(0, 0), (200, 1)],
            "pulled with the phase's start and kept (the pull of this phase)": [(0, 0), (100, 1)]}
    bad = {"left pull kept": ([(0, 0), (50, 1)], "from the phase before"),
           "left pull kept and released after the phase": ([(0, 0), (50, 1), (250, 0)], "from the phase before"),
           "left pull ends, never pulled": ([(0, 0), (50, 1), (120, 0)], "still released when the phase ends"),
           "left pull ends at the end": ([(0, 0), (50, 1), (200, 0)], "from the phase before"),
           "left pull ends, pulled 1 after the end": ([(0, 0), (50, 1), (120, 0), (201, 1)], "still released"),
           "left pull ends, pulled, released, pulled": ([(0, 0), (50, 1), (120, 0), (150, 1), (170, 0), (190, 1)],
                                                        "released again at 170"),
           "left pull ends, pulled, released": ([(0, 0), (50, 1), (120, 0), (150, 1), (170, 0)],
                                                "released again at 170"),
           "nothing left: pulled, released, pulled": ([(0, 0), (120, 1), (150, 0), (180, 1)],
                                                      "released again at 150"),
           "pulled with the phase's start, released, pulled": ([(0, 0), (100, 1), (150, 0), (180, 1)],
                                                               "is released at 150"),
           "never pulled": ([(0, 0)], "still released when the phase ends")}
    for what, ch in good.items():
        eq(n(ch), [], what)
    for what, (ch, text) in bad.items():
        f = n(ch)
        true(len(f) == 1 and text in f[0] and "line x" in f[0] and "rule R" in f[0], f"{what}: {f}")
    # U! itself is what it was: it forbids the release of a pull that was on before the phase
    eq(len(_eng([(0, 0), (50, 1), (120, 0), (180, 1)], "U!", "tim")), 1, "U!")


@test
def t_c2_table_entries():
    want = {("atn-lead", "data"): "F", ("atn-wait", "data"): "F<", ("nodev-wait", "data"): "F",
            ("nodev-rel", "atn"): "F!", ("nodev-rel", "clk"): "F!", ("ack-wait", "data"): "F",
            ("ack-hold", "data"): "F<", ("turn-ack", "data"): "F<U!", ("talk-hold", "data"): "R",
            ("frame-wait", "data"): "F<", ("frame-end", "atn"): "F!"}
    for (ph, ln), typ in want.items():
        eq(cs.PERM[ph]["lines"][ln][0], typ, f"{ph} / {ln}")
    left = sorted((ph, ln) for ph, e in cs.PERM.items() for ln in cs.PERM_LINES
                  if e["lines"][ln][0] in ("F", "F!", "F<", "F<U!", "U", "U!"))
    eq(left, sorted([k for k, v in want.items() if v != "R"] + [("nodev-wait", "clk")]),
       "the entries that let a state go on from the first instant: these and no other")
    eq(dp.counts(cs.PERM, cs.PERM_LINES), {"P": 13, "R": 20, "U!": 1, "F": 3, "F!": 3, "F<": 3, "F<U!": 1, "G": 4,
                                           "A": 15}, "the serial-bus table by type")
    eq(dp.counts(ss.PERM, ss.PERM_LINES), {"A": 13, "R": 8}, "the SD table by type (unchanged)")
    for (ph, ln), rule in ((("atn-wait", "data"), "C2"), (("ack-hold", "data"), "C8"), (("turn-ack", "data"), "C8"),
                           (("talk-hold", "data"), "C9"), (("frame-wait", "data"), "C8")):
        true(rule in cs.PERM[ph]["lines"][ln][2], f"{ph} / {ln} cites {rule}")
    true("ATN pull" in cs.PERM["ack-hold"]["to"], "ack-hold also ends at the ATN pull of the next group")


@test
def t_c2_every_entry_says_how_the_state_at_its_first_instant_ends():
    # for all 84 entries: by which event the state present at the phase's first instant must have ended, or why it
    # may last (a fixed dictionary of kinds, a text with the rule), and whether correction 2 changed the entry
    import d2cover
    n, changed = 0, []
    for name, spec in (("iec", cs), ("sd", ss)):
        eq(dp.check_review(spec.PERM, spec.PERM_LINES), [], f"{name}: every entry has its statements")
        for ph, e in spec.PERM.items():
            for ln in spec.PERM_LINES:
                kind, why, c2 = e["ends"][ln]
                typ = e["lines"][ln][0]
                true(kind in dp.ENDS and len(why) > 20, f"{name} {ph} {ln}: {kind!r}")
                true(kind in {"P": ("demanded",), "R": ("demanded",), "G": ("demanded",), "A": ("open",),
                              "F": ("later", "instant"), "F!": ("instant",), "F<": ("before",),
                              "F<U!": ("before",), "U!": ("before",)}[typ], f"{name} {ph} {ln}: {typ} says {kind}")
                if c2:
                    changed.append((ph, ln, c2))
                n += 1
    eq(n, 84, "every entry of both tables")
    eq(sorted(changed), sorted([("atn-wait", "data", "F -> F<"), ("ack-hold", "data", "F -> F<"),
                                ("frame-wait", "data", "F -> F<"), ("turn-ack", "data", "FU! -> F<U!"),
                                ("talk-hold", "data", "F -> R"), ("atn-lead", "data", "F tightened"),
                                ("nodev-wait", "data", "F tightened"), ("ack-wait", "data", "F tightened"),
                                ("nodev-rel", "atn", "F! tightened"), ("nodev-rel", "clk", "F! tightened"),
                                ("frame-end", "atn", "F! tightened")]), "the entries correction 2 changed")
    part = "\n".join(d2cover.part1b())
    true("must have ended" in part.splitlines()[[i for i, x in enumerate(part.splitlines())
                                                 if x.startswith("| Phase |")][0]], "the added column")
    true("Correction 2: entries with another type: 5; entries whose type was tightened: 6; unchanged: 73" in part,
         "the counts are printed")
    for ph, ln, c2 in changed:
        true(f"**{c2}**" in part, f"{ph} {ln}: {c2} is printed")


def _data_pull(case_name):
    """a case of d2cases -> (the judge's columns, the phases of the UNEDITED run, the chip's DATA pull of the
    edited run)"""
    case = next(c for c in dc.CASES["iec"] if c[0] == case_name)
    row, pw, res, plan = dc.build("iec", case)
    cols, _ = cj.judge(pw, row, res, plan, None)
    pw0, res0, plan0, _ = csy.run(row, case[2])
    _, info0 = cj.judge(pw0, row, res0, plan0, None)
    return cols, info0["phases"], cj.view(pw)["chip_data"], cj.view(pw)


@test
def t_c2_the_chip_that_never_releases_after_bit_7_is_red():
    # the tester's chip B-iec-69 on its six rows: after every byte whose bit 7 is 0 DATA stays pulled until the
    # chip's next CLK release or ATN release. The twin has that wave (checked here), and the judge says which phase
    for key in ("C14", "C01", "C02", "C04", "C12", "C03"):
        cols, ph, data, v = _data_pull(f"iec-c2-bit7-kept-{key}")
        ends = sorted(cu.edges(v["chip_clk"], 0) + cu.edges(v["chip_atn"], 0))
        kept = 0
        for t0, t1, name in ph:
            if name != "byte" or not cu.at(data, t1 - 1):
                continue
            nxt = cu.first_gt(ends, t1)
            eq([x for x in data if t1 <= x[0] < nxt], [], f"{key}: DATA pulled from {t1} to {nxt} ns without a break")
            kept += 1
        true(kept >= 2, f"{key}: {kept} bytes with a 0 in bit 7")
        f = cols["drv"][1]
        true(cols["drv"][0] == "FAIL" and any("still pulled when the phase ends" in x and ("'ack-hold'" in x)
                                              for x in f), f"{key}: {f[:2]}")
    # on a byte tagged TURN the pull runs into the turnaround's pull: the chip never released DATA (column tim)
    for name in ("iec-c2-turn-never-released-C07", "iec-c2-turn-never-released-C02", "iec-c2-bit7-kept-C14"):
        cols, ph, data, v = _data_pull(name)
        t0, t1 = next((p[0], p[1]) for p in ph if p[2] == "turn-ack")
        eq((cu.at(data, t0 - 1), [x for x in data if t0 <= x[0] <= t1]), (1, []), f"{name}: pulled through turn-ack")
        true(any("'turn-ack'" in x and "from the phase before" in x for x in cols["tim"][1]), f"{name}: {cols['tim']}")
    # C07: kept to the very instant of ready to send (red); released one clock cycle before it (green)
    cols, ph, data, v = _data_pull("iec-c2-bit7-kept-to-rts-C07")
    t0, t1 = next((p[0], p[1]) for p in ph if p[2] == "ack-hold")
    eq((cu.at(data, t1 - 1), cu.at(data, t1), t1 in cu.edges(v["chip_clk"], 0)), (1, 0, True),
       "the pull ends in the instant of the CLK release")
    true(any("'ack-hold'" in x and "still pulled when the phase ends" in x for x in cols["drv"][1]), str(cols["drv"]))
    cols, ph, data, v = _data_pull("iec-c2-bit7-ends-25-before-rts-C07")
    eq((cu.at(data, t1 - 26), cu.at(data, t1 - 25), fails(cols)), (1, 0, []), "one cycle before ready to send")
    # the optional row P01: the byte nobody accepts, the pull kept until the chip gives up
    cols, ph, data, v = _data_pull("iec-c2-frame-wait-bit7-kept")
    true(any("'frame-wait'" in x and "still pulled when the phase ends" in x for x in cols["drv"][1]), str(cols["drv"]))


@test
def t_c2_a_pull_that_begins_with_a_phase_is_red():
    # the tester's cases (atn-wait and ack-hold on C14, talk-hold on C01) and the same form in the other phases
    # whose entry lets a left pull go on (atn-lead, nodev-wait): DATA pulled from the phase's very first instant
    for name, phase, k, whole in (("iec-c2-atn-wait-pull-from-start", "atn-wait", 0, False),
                                  ("iec-c2-atn-wait-pull-whole", "atn-wait", 0, True),
                                  ("iec-c2-talk-hold-pull-whole", "talk-hold", 0, True),
                                  ("iec-c2-ack-hold-pull-whole", "ack-hold", 0, True),
                                  ("iec-c2-nodev-wait-pull-whole", "nodev-wait", 0, True),
                                  ("iec-c2-atn-lead-pull-whole", "atn-lead", 0, True)):
        cols, ph, data, v = _data_pull(name)
        t0, t1 = [(p[0], p[1]) for p in ph if p[2] == phase][k]
        end = t1 if whole else t1 - 25
        eq((cu.at(data, t0 - 1), cu.at(data, t0), [x for x in data if t0 < x[0] < end], cu.at(data, end)),
           (0, 1, [], 0), f"{name}: pulled from {t0} to {end} ns and not before")
        f = [x for x in cols["drv"][1] if f"'{phase}'" in x]
        true(cols["drv"][0] == "FAIL" and f, f"{name}: {cols['drv'][1][:2]}")
        true("pulled at" in f[0] if phase == "talk-hold" else "the first instant of the phase" in f[0], f"{name}: {f}")
    # a pull from before the ATN pull is left from bus-free and may end inside atn-wait (KRN L42-L43)
    cols, ph, data, v = _data_pull("iec-c2-data-left-from-bus-free")
    t0, t1 = next((p[0], p[1]) for p in ph if p[2] == "atn-wait")
    eq((cu.at(data, t0 - 1), cu.at(data, t0), cu.at(data, t1 - 1), fails(cols)), (1, 1, 0, []), "left and ended")


@test
def t_c2_inherits_with_the_new_types():
    for prev, nxt, ok in (("F", "F<", True), ("F", "F<U!", True), ("F", "R", False), ("F<", "R", False),
                          ("P", "F<U!", True), ("R", "F<U!", True), ("U", "F<U!", True), ("F", "F", True),
                          ("F<U!", "P", False), ("F<", "F", True)):
        eq(dp.inherits(prev, nxt), ok, f"{prev} then {nxt}")


# ------------------------------------------------------------------------------- list repair 2 (the last)
# 2026-12-23: the second blind round's LIST-1 and LIST-2. Three rows are mandatory as the tester ran them (each
# green on the frozen firmware in a real run, each red on a real one-word variant that passed every old row); the
# other escapes are faults at a later visit of a state (the third or fifth round, the ninth round, the second
# turn, the seventh byte): one row each where one row reaches it.
D_L2 = {"D22-vca9": ("init pat=A7 bad=vca:9", 2),
        "D23-busy12": ("init pat=AA busy=12", 30),
        "D24-rs5": ("init pat=DA ccs=0 busy=4 ncr=19,17 rca=5B84 cid=285490EDEC57A4B885CFEC4ECBB681 bad=bit:55:16:5",
                    11),
        "D25-none55-3": ("init pat=36 busy=3 bad=none:55:3", 7)}
C_L2 = {"C15-talk2": ("bus a:48 a:62/t a:5F/i a:48 a:63/t a:5F/i say=41,42 ts=20 tbb=100 tdc=0 tne=0 try=0", 10),
        "C16-tf999": ("bus a:28 a:62/r a:3F/i tf=999", 3),
        "C17-talk7": ("bus a:48 a:62/t a:5F/i say=01,02,04,08,10,20,C0", 10),
        "C18-talk2slow": ("bus a:48 a:62/t a:5F/i a:48 a:63/t a:5F/i say=41,42 try=60 tne=190", 10)}


@test
def t_l2_new_rows_appended_old_lines_unchanged():
    import hashlib
    old = {"sd.txt": (22, "ee5e9347615e4c9b94f8d3f7b9dc8d412e341f6425df59a381734a5514022450"),
           "iec.txt": (15, "fb03c0694f958a032f43c80007aff7247bc96674535bc1ff3af65dabf7c7dd1e"),
           "stub-sd.txt": (24, "e45bc3b3"), "stub-iec.txt": (17, "b758324f"),
           "sd-opt.txt": (4, "2dfea411"), "iec-opt.txt": (4, "3f9090e2"),
           "hostcal-sd.txt": (24, "cde7468d"), "hostcal-iec.txt": (17, "1a8a2d5e")}
    for name, (n, sha) in old.items():
        lines = open(os.path.join(LISTS, name)).readlines()
        got = hashlib.sha256("".join(lines[:n]).encode()).hexdigest()
        true(got.startswith(sha), f"lists/{name}: the {n} lines of FINAL c4bc27d11 are unchanged ({got[:8]})")
    for name, spec, new in (("sd.txt", ss, D_L2), ("iec.txt", cs, C_L2)):
        lines = [x.strip() for x in open(os.path.join(LISTS, name)).readlines()[old[name][0]:]]
        eq(lines, [f"{k} {v[0]}" for k, v in new.items()], f"lists/{name}: the rows of list repair 2, appended")
    eq(D_L2["D23-busy12"][0], rows("sd-opt.txt", ss)["O01-busy12"]["line"].split(None, 1)[1],
       "D23 is the optional row O01 made mandatory, its switches unchanged")


@test
def t_l2_short_lists_are_the_new_rows_alone():
    # lists/l2-sd.txt, l2-iec.txt: the rows of list repair 2 alone, the lines of sd.txt / iec.txt byte for byte (for
    # a real run that need not simulate the old rows again)
    for name, n, spec, new in (("sd", 22, ss, D_L2), ("iec", 15, cs, C_L2)):
        eq(list(rows(f"l2-{name}.txt", spec)), list(new), f"lists/l2-{name}.txt: the rows")
        eq(open(os.path.join(LISTS, f"l2-{name}.txt")).readlines(),
           open(os.path.join(LISTS, f"{name}.txt")).readlines()[n:], f"lists/l2-{name}.txt")


@test
def t_l2_what_the_new_rows_say():
    rs = rows("sd.txt", ss)
    exp = ss.expect(rs["D22-vca9"])                        # the R7 echoes voltage 1001: echo, abort (H9)
    eq(([c for c, _ in exp["cmds"]], exp["items"][0][2], exp["end"], ss.from_bits(exp["items"][0][1][28:40])),
       ([0, 8], "echo", "abort", 0x9A7), "D22")
    exp = ss.expect(rs["D23-busy12"])                      # 13 rounds, then CMD2 and CMD3
    eq(([c for c, _ in exp["cmds"]].count(41), exp["end"]), (13, "done"), "D23")
    exp = ss.expect(rs["D24-rs5"])                         # four busy rounds; the R1 of the fifth CMD55 with one bit
    eq(([c for c, _ in exp["cmds"]], exp["items"][-1][2], exp["end"]),                           # inverted: crc
       ([0, 8] + [55, 41] * 4 + [55], "crc", "abort"), "D24")
    exp = ss.expect(rs["D25-none55-3"])                    # the third CMD55 is not answered: none, abort
    eq(([c for c, _ in exp["cmds"]], exp["items"][-1], exp["end"]), ([0, 8, 55, 41, 55, 41, 55], ("none",), "abort"),
       "D25")
    rc = rows("iec.txt", cs)
    eq([(len(r["steps"]), len(r["say"])) for r in (rc["C15-talk2"], rc["C18-talk2slow"])], [(6, 2), (6, 2)],
       "two TALK turns of two bytes")
    for key in ("C15-talk2", "C18-talk2slow"):
        eq(cs.rx_expect(cs.expect(rc[key]), cs.REF_RX),
           [("data", 0x41), ("data", 0x42), ("mark", cs.MARK_EOI), ("mark", cs.MARK_OK)] * 2, f"{key}: RX stream")
    eq((rc["C16-tf999"]["t"]["tf"], rc["C18-talk2slow"]["t"]["try"], rc["C15-talk2"]["t"]["try"]), (999, 60, 0),
       "device times")
    eq(len([x for x in cs.rx_expect(cs.expect(rc["C17-talk7"]), cs.REF_RX) if x[0] == "data"]), 7, "C17: 7 bytes")


@test
def t_l2_each_new_row_is_red_on_the_chip_it_is_for():
    # the wrong masters, each the model's master on every old row that reaches the state (that is the escape) and
    # red on its new row
    def red(spec, syn, mod, row, knobs):
        pw, res, plan, _ = syn.run(row, knobs)
        cols, _ = mod.judge(pw, row, res, plan, None)
        return fails(cols)
    rs = rows("sd.txt", ss)
    for key, knobs, why in (("D22-vca9", {"mis": {(8, "echo"): ("ok", "ok")}}, "voltage 1001 taken for 0001"),
                            ("D23-busy12", {"stop_after": 8}, "the loop given up after 8 rounds"),
                            ("D24-rs5", {"mis": {(55, "crc"): ("ok", "ok")}}, "the CRC verdict of the fifth R1 lost"),
                            ("D25-none55-3", {"mis": {(55, "none"): ("none", "ok")}}, "goes on after the third "
                                                                                     "CMD55 without a response")):
        true(red(ss, ssy, sj, rs[key], knobs), f"{key}: green on the host with {why}")
    for key in list(rs)[:21]:                              # the loop counter of 8 on the old rows: the model host
        eq(red(ss, ssy, sj, rs[key], {"stop_after": 8}), [], f"{key}: at most 4 rounds")
    rc = rows("iec.txt", cs)
    old = list(rc)[:14]
    for knobs, kills, why in (({"eoi_stuck": True}, ("C15-talk2", "C18-talk2slow"), "the last-byte flag never cleared"),
                              ({"tf_wait": 996000}, ("C16-tf999",), "the wait for data accepted 996 us"),
                              ({"rx_max": 6}, ("C17-talk7",), "a receive counter of 6"),
                              ({"rtmo_later": 1}, ("C18-talk2slow",), "the EOI timer armed once")):
        for key in old:
            eq(red(cs, csy, cj, rc[key], knobs), [], f"{key}: the controller with {why} passes the old row")
        for key in kills:
            true(red(cs, csy, cj, rc[key], knobs), f"{key}: green on the controller with {why}")


@test
def t_l2_enumeration_has_the_later_visits():
    # the enumeration's fault model had one visit of each state; the later visits the second blind round found
    # are points of their own (kind "later"), each red on a mandatory row
    want = {"sd": {("later", "CMD8", "echo", "the voltage echo compared in its low 3 bits"): "D22-vca9",
                   ("later", "CMD8", "echo", "the voltage echo compared in its low 2 bits"): "D22-vca9",
                   ("later", "CMD41", "busy", "the loop given up after 8 rounds"): "D23-busy12",
                   ("later", "CMD41", "round 5", "CMD released one fall late in the window, this round only"):
                       "D23-busy12",
                   ("later", "CMD41", "round 5", "the argument's HCS bit lost, this round only"): "D23-busy12",
                   ("later", "CMD55", "crc", "taken as a good response from the third round on"): "D24-rs5",
                   ("later", "CMD55", "none", "goes on from the third round on"): "D25-none55-3"},
            "iec": {("later", "second TALK turn", "the last-byte flag never cleared"): "C15-talk2",
                    ("later", "second EOI response", "the wait for the byte not armed again"): "C18-talk2slow",
                    ("later", "seventh received byte", "a receive counter of 6"): "C17-talk7",
                    ("later", "data accepted after 996 us", "the wait for data accepted 996 us"): "C16-tf999"}}
    for name in ("sd", "iec"):
        en, res = _enum(name)
        got = {k: (o, d) for k, o, d in res["points"] if k[0] == "later"}
        eq(sorted(got), sorted(want[name]), f"{name}: the later-visit points")
        for k, row in want[name].items():
            o, d = got[k]
            true(o == "red" and d[0] == row, f"{name}: {k}: {o} {d}")
        true("later" in en.KINDS, "the kind is counted")


@test
def t_l2_randrows_generations():
    import hashlib
    rr = _rr()
    # generation 1 (the generator of FINAL c4bc27d11) is kept byte for byte: an old seed with --gen 1 gives the
    # old rows; the default is generation 2, in which the same seed gives other rows
    pins = {("sd", "5EED01", 10): "7045d109079fbe64a306d204409190bba8c4b03b695ff14252cb75e87859aeab",
            ("sd", "d2e0", 96): "2ce40fef3544eb0f9345ac7d126e4bf3eeb4a9100ddbedf04fa449e22d2d4dc0",
            ("iec", "5EED01", 10): "982a5f85cf76a1b3d2e91e5901014cf5cacca9f102d5b9546b15af669a13a5a0",
            ("iec", "d2e0", 96): "0cde8b8941638b2acd30d1ca43bb3c2a6bf77bf82d84ef5fbe953d67e0120e2c"}
    for (proto, seed, n), sha in pins.items():
        eq(hashlib.sha256(rr.text(proto, seed, n, gen=1).encode()).hexdigest(), sha, f"{proto} {seed} {n}, gen 1")
        t2 = rr.text(proto, seed, n)
        true("--gen 2" in t2.splitlines()[0] and t2 == rr.text(proto, seed, n, gen=2), f"{proto}: the default is 2")
        true(t2.splitlines()[2:] != rr.text(proto, seed, n, gen=1).splitlines()[2:], f"{proto}: other rows")
    f = os.path.join(REPO, "docs", "plans", "w11", "blind-d2r2", "raw", "randrows", "iec-c0de5.txt")
    if os.path.exists(f):                                  # a list the second tester drew and kept
        eq(rr.text("iec", "c0de5", 8, gen=1), open(f).read(), "the tester's kept list from generation 1")
    with tempfile.TemporaryDirectory() as d:
        out = os.path.join(d, "r.txt")
        rr.main(["--proto", "sd", "--seed", "5EED01", "--n", "10", "--gen", "1", "--out", out])
        eq(hashlib.sha256(open(out, "rb").read()).hexdigest(), pins[("sd", "5EED01", 10)], "--gen 1 on the command line")
    raises(lambda: rr.rows("sd", "01", 1, gen=3), ValueError, "an unknown generation")


@test
def t_l2_randrows_draw_what_the_three_rows_showed():
    rr = _rr()
    # 500 rows of a seed the judge author did not tune on (the tester's c0de5): generation 2 draws voltage 1001,
    # later rounds, two TALK turns of two or more bytes with a device, seven received bytes, T_F to 999 us
    sd = [ss.parse_row(line) for line, _ in rr.rows("sd", "c0de5", 500)]
    v9 = [r for r in sd if any(b["kind"] == "vca" and b["x"] == 9 for b in r["bad"])]
    late = [r for r in sd if any(b.get("k", 1) >= 5 for b in r["bad"])]
    nine = [r for r in sd if r["busy"] >= 8 and not r["bad"]]
    true(len(v9) >= 5 and len(late) >= 5 and len(nine) >= 5,
         f"voltage 9: {len(v9)}, a fault in round 5 or later: {len(late)}, nine rounds or more: {len(nine)}")
    iec = [cs.parse_row(line) for line, _ in rr.rows("iec", "c0de5", 500)]
    two = [r for r in iec if r["dev"] is not None and len(r["say"]) >= 2
           and len([x for x in cs.rx_expect(cs.expect(r), cs.REF_RX) if x == ("mark", cs.MARK_EOI)]) >= 2]
    seven = [r for r in iec if len([x for x in cs.rx_expect(cs.expect(r), cs.REF_RX) if x[0] == "data"]) >= 7]
    tf = [r["t"]["tf"] for r in iec]
    true(len(two) >= 25 and len(seven) >= 5 and max(tf) == 999 and len([x for x in tf if x > 990]) >= 10,
         f"two turns of two bytes or more: {len(two)}; seven bytes received: {len(seven)}; tf max {max(tf)}, "
         f"above 990: {len([x for x in tf if x > 990])}")
    t1 = [cs.parse_row(line)["t"]["tf"] for line, _ in rr.rows("iec", "c0de5", 500, gen=1)]
    true(max(t1) == 990, "generation 1 never drew tf above 990 (the tester's count)")


def case_test(proto, case):
    def t():
        row, pw, res, plan = dc.build(proto, case)
        mod = sj if proto == "sd" else cj
        cols, _ = mod.judge(pw, row, res, plan, None)
        bad = dc.check(proto, case, cols, False)
        true(not bad, f"red {fails(cols)}; {'; '.join(bad)}")
    t.__name__ = "t_case_" + case[0].replace("-", "_")
    return t


for _proto in ("sd", "iec"):
    for _case in dc.CASES[_proto]:
        test(case_test(_proto, _case))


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
    print(f"TD-D2-OFFLINE SUMMARY pass={npass} fail={nfail}")
    return 0 if nfail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
