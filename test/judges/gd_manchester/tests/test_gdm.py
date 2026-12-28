#!/usr/bin/env python3
"""Offline tests of the house Manchester judge, peer model and synthetic calibration waves (W11-J, role 辰).

Expected values are written here from docs/plans/w11/manchester/PROTOCOL.md r1 and the judge profile
docs/plans/w11/judge-manchester/PROFILE.md r1 (d1183f29e), never from the implementation:
  - IEEE 802.3 convention: 1 = low then high, 0 = high then low (PROTOCOL §1);
  - frame = preamble 1 0 1 0 1 0 1 1, data LSB first, even parity bit = XOR of the data bits (PROTOCOL §2);
  - T = 10,000 ns; frame end F_end = parity mid-bit edge + T/2; reply start F_end + 2T, first reply edge at
    F_end + 2.5T, tolerance +-200 ns (PROTOCOL §4); every reply edge on that grid +-200 ns (PROFILE P1);
  - peer timing P5, rate rows P6, cut frames P7; rows and expected outcomes PROFILE §5.
One PASS/FAIL line per test, then "GDM-OFFLINE SUMMARY pass=N fail=M"; exit 1 on any failure.
  MAN_IMPL=DIR  import the modules from DIR (default: test/judges/gd_manchester); tests/stubs = the red run
Run locally only through tools/hostguard/hostguard.sh python3 -I."""
import os
import sys
import traceback
from fractions import Fraction

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)
REPO = os.path.abspath(os.path.join(PKG, "..", "..", ".."))
IMPL = os.path.abspath(os.environ.get("MAN_IMPL", PKG))
sys.path.insert(0, IMPL)
sys.path.insert(1, os.path.join(REPO, "test", "judges"))

T = 10000
TOL = 200
PRE = [1, 0, 1, 0, 1, 0, 1, 1]
RESULTS = []


def test(fn):
    RESULTS.append(fn)
    return fn


def eq(got, want, what=""):
    if got != want:
        raise AssertionError(f"{what}: got {got!r}, expected {want!r}")


def ok(cond, what):
    if not cond:
        raise AssertionError(what)


def lsb(d):
    return [(d >> k) & 1 for k in range(8)]


def bits_of(d, flip=False):
    p = sum(lsb(d)) & 1
    return PRE + lsb(d) + [p ^ int(flip)]


def ref_edges(bits, start, half=5000):
    """changes of a Manchester line, IEEE 802.3, idle low, written out by hand from PROTOCOL §1-§2"""
    lv = []
    for b in bits:
        lv += [0, 1] if b else [1, 0]
    out, prev = [], 0
    for j, v in enumerate(lv):
        if v != prev:
            out.append((start + j * half, v))
            prev = v
    if prev == 1:
        out.append((start + len(lv) * half, 0))
    return out


# ---------------------------------------------------------------- the peer's frame (mcode)
@test
def frame_bits_layout():
    import mcode
    eq(mcode.frame_bits(0xA5), PRE + [1, 0, 1, 0, 0, 1, 0, 1] + [0], "0xA5")
    eq(mcode.frame_bits(0x01), PRE + [1, 0, 0, 0, 0, 0, 0, 0] + [1], "0x01 odd count -> parity 1")
    eq(mcode.frame_bits(0x96, flip_parity=True)[-1], 1, "0x96 parity flipped")
    eq(mcode.frame_bits(0xFF), PRE + [1] * 8 + [0], "0xFF")
    for d in range(256):
        b = mcode.frame_bits(d)
        eq(len(b), 17, "length")
        eq(sum(b[8:17]) % 2, 0, f"even parity over data+parity {d:#x}")
    eq(mcode.reply_bits(0xA5), bits_of(0x5A), "reply = inverse")


@test
def halves_convention():
    import mcode
    eq(mcode.halves([1, 0, 1, 1]), [0, 1, 1, 0, 0, 1, 0, 1], "IEEE 802.3: 1 = low/high")


@test
def edges_nominal():
    import mcode
    eq(mcode.frame_edges([1, 0, 1, 1], 0), [(5000, 1), (15000, 0), (25000, 1), (30000, 0), (35000, 1), (40000, 0)],
       "prefix 1011")
    for d in (0x00, 0xFF, 0xA5, 0x3C, 0x96):
        eq(mcode.frame_edges(bits_of(d), 7000), ref_edges(bits_of(d), 7000), f"frame {d:#x}")
    e = mcode.frame_edges(bits_of(0x33)[:12], 0)
    eq(e[-1], (115000, 0), "cut after 12 bits, last bit 0: last change is its mid-bit edge (P7)")
    e = mcode.frame_edges(bits_of(0x5A)[:5], 0)
    eq(e[-1], (50000, 0), "cut after 5 bits, last bit 1: return to idle at the end of bit 5 (P7)")


@test
def edges_rate():
    import mcode
    for pct, sign in ((2, 1), (-2, -1)):
        tb = Fraction(10 ** 9, 100000) / Fraction(100 + pct, 100)
        bits = bits_of(0xC5)
        e = mcode.frame_edges(bits, 1000, pct)
        ref = ref_edges(bits, 0, 1)            # half-bit indices instead of times
        eq(len(e), len(ref), f"{pct}: edge count")
        for (t, v), (j, rv) in zip(e, ref):
            exact = 1000 + j * tb / 2
            eq(v, rv, f"{pct}: level")
            ok(isinstance(t, int), f"{pct}: whole ns")
            if sign > 0:
                ok(exact <= t < exact + 1, f"+2 %: edge {t} not rounded up from {float(exact)}")
            else:
                ok(exact - 1 < t <= exact, f"-2 %: edge {t} not rounded down from {float(exact)}")
    eq(mcode.bit_ns(0), 10000, "nominal bit")


@test
def facts_and_spacing():
    import mcode
    f = mcode.frame_facts({"data": 0xA5, "flip": False, "cut": None, "rate": 0, "gap": "slot"}, 100000)
    eq(f["parity_start"], 100000 + 16 * T, "parity start")
    eq(f["parity_mid"], 100000 + 16 * T + 5000, "parity mid")
    eq(f["f_end"], 100000 + 17 * T, "F_end = parity mid + T/2")
    eq(f["end"], 100000 + 17 * T, "end")
    eq(f["kind"], "valid", "kind")
    spec2 = {"data": 0x0F, "flip": False, "cut": None, "rate": 0, "gap": "slot"}
    eq(mcode.next_start(f, spec2), f["f_end"] + 21 * T + TOL, "slot after a complete frame (P5)")
    spec3 = dict(spec2, gap="min")
    eq(mcode.next_start(f, spec3, e1=f["f_end"] + 25100), f["f_end"] + 25100 + 185000, "min spacing: e1 + 18.5T")
    eq(mcode.next_start(f, spec3), f["f_end"] + 21 * T + TOL, "min spacing without a reply: slot")
    c = mcode.frame_facts({"data": 0x5A, "flip": False, "cut": 5, "rate": 0, "gap": "slot"}, 0)
    eq(c["kind"], "cut", "cut kind")
    eq(c["end"], 50000, "cut end")
    eq(c["f_end"], None, "no F_end for a cut frame")
    eq(mcode.next_start(c, spec2), 50000 + 4 * T, "after a cut frame: end + 4T (P5)")
    eq(mcode.first_start(13000), 13000 * 25 + 10 * T, "first frame 10T after START (P5)")
    m = mcode.frame_facts({"data": 0x3A, "flip": False, "cut": None, "rate": -2, "gap": "slot"}, 0)
    eq(m["f_end"], m["parity_mid"] + 5000, "F_end with the nominal T/2 at -2 %")


@test
def rows_table():
    import mcode
    want = {   # PROFILE §5: frames (data, flip, cut, rate, gap) -> replies, host words
        "M-V00": ([(0x00, 0, None, 0)], [0xFF], [0x0000]),
        "M-VFF": ([(0xFF, 0, None, 0)], [0x00], [0x00FF]),
        "M-VA5": ([(0xA5, 0, None, 0)], [0x5A], [0x00A5]),
        "M-V3C": ([(0x3C, 0, None, 0)], [0xC3], [0x003C]),
        "M-PAR": ([(0x96, 1, None, 0), (0x81, 0, None, 0)], [None, 0x7E], [0x0081]),
        "M-CUT5": ([(0x5A, 0, 5, 0), (0x42, 0, None, 0)], [None, 0xBD], [0x0042]),
        "M-CUT12": ([(0x33, 0, 12, 0), (0x24, 0, None, 0)], [None, 0xDB], [0x0024]),
        "M-RM2": ([(0x3A, 0, None, -2)], [0xC5], [0x003A]),
        "M-RP2": ([(0xC5, 0, None, 2)], [0x3A], [0x00C5]),
        "M-B2B": ([(0x12, 0, None, 0), (0xED, 0, None, 0), (0x7F, 0, None, 0)], [0xED, 0x12, 0x80],
                  [0x0012, 0x00ED, 0x007F]),
        "M-ABA": ([(0xA5, 0, None, 0), (0x0F, 0, None, 0)], [0x5A, 0xF0], [0x00A5, 0x000F]),
        "M-ABB": ([(0xA5, 1, None, 0), (0x0F, 0, None, 0)], [None, 0xF0], [0x000F]),
    }
    eq(sorted(mcode.ROWS), sorted(want), "row keys")
    for key, (frames, replies, words) in want.items():
        fr = mcode.row_frames(key)
        eq([(s["data"], int(s["flip"]), s["cut"], s["rate"]) for s in fr], frames, f"{key} frames")
        ex = [mcode.expect(s) for s in fr]
        eq([e["reply"] for e in ex], replies, f"{key} replies")
        eq([e["word"] for e in ex if e["word"] is not None], words, f"{key} host words")
    eq([s["gap"] for s in mcode.row_frames("M-B2B")[1:]], ["min", "min"], "back to back at the minimum spacing")
    eq([s["gap"] for s in mcode.row_frames("M-ABB")[1:]], ["slot"], "A/B second frame at the slot time")


@test
def ab_stimulus_diff():
    import mcode
    base = 400000
    a = mcode.schedule("M-ABA", base)
    b = mcode.schedule("M-ABB", base)
    ea = set(e for f in a for e in f["edges"])
    eb = set(e for f in b for e in f["edges"])
    diff = sorted(t for t, _ in ea ^ eb)
    ok(diff, "A and B differ")
    lo, hi = a[0]["parity_start"], a[0]["end"]
    ok(all(lo <= t <= hi for t in diff), f"A/B differences {diff} outside the first frame's parity bit [{lo}, {hi}]")
    eq([f["start"] for f in a], [f["start"] for f in b], "frame starts equal in A and B")
    eq(a[0]["parity_start"], base + 16 * T, "E = start of the parity bit")


@test
def end_bound():
    import mcode
    s = mcode.schedule("M-VA5", 0)
    ok(mcode.end_bound("M-VA5", 0) >= s[-1]["f_end"] + 2 * T + 17 * T + TOL + 30 * T, "tail >= 30T after the reply")
    s = mcode.schedule("M-B2B", 0)
    ok(mcode.end_bound("M-B2B", 0) >= s[-1]["f_end"] + 4 * T + 19 * T, "B2B bound covers late replies")


# ---------------------------------------------------------------- the independent decoder (mdecode)
def wave_changes(edges, v0=0):
    return [(0, v0)] + list(edges)


@test
def decode_all_bytes():
    import mdecode
    for d in range(256):
        g = mdecode.groups(wave_changes(ref_edges(bits_of(d), 7000)))
        eq(len(g), 1, f"{d:#x} one group")
        r = mdecode.decode(g[0], T)
        eq(r["bits"], bits_of(d), f"{d:#x} bits")
        eq(r["viol"], [], f"{d:#x} no violation")
        eq(r["start"], 7000, f"{d:#x} start")
        eq(mdecode.classify(r)[0], "valid", f"{d:#x} valid")
        eq(mdecode.data_of(r["bits"]), d, f"{d:#x} data")


@test
def decode_rate_estimate():
    import mdecode
    for pct in (2, -2):
        tb = 10 ** 6 / (100 + pct)
        lv = []
        for b in bits_of(0x3A):
            lv += [0, 1] if b else [1, 0]
        ch, prev = [(0, 0)], 0
        for j, v in enumerate(lv + [0]):
            if v != prev:
                ch.append((round(3000 + j * tb / 2), v))
                prev = v
        g = mdecode.groups(ch)
        r = mdecode.decode(g[0], mdecode.est_bit(g[0]))
        eq(r["bits"], bits_of(0x3A), f"{pct} % bits")
        eq(r["viol"], [], f"{pct} % no violation")


@test
def decode_violations():
    import mdecode
    bits = bits_of(0xA5)
    lv = []
    for b in bits:
        lv += [0, 1] if b else [1, 0]
    lv2 = list(lv)
    lv2[2 * 10 + 1] = lv2[2 * 10]          # bit 11 without its mid-bit transition
    ch, prev = [(0, 0)], 0
    for j, v in enumerate(lv2 + [0]):
        if v != prev:
            ch.append((j * 5000 + 1000, v))
            prev = v
    g = mdecode.groups(ch)
    eq(len(g), 1, "one group despite the violation")
    r = mdecode.decode(g[0], T)
    ok(r["viol"], "missing mid-bit transition is a violation")
    ok(any("11" in v for v in r["viol"]), f"violation names bit 11: {r['viol']}")
    eq(mdecode.classify(r)[0], "violation", "kind")
    # convention inverted: halves swapped
    lv3 = []
    for b in bits:
        lv3 += [1, 0] if b else [0, 1]
    ch, prev = [(0, 0)], 0
    for j, v in enumerate(lv3 + [0]):
        if v != prev:
            ch.append((j * 5000 + 1000, v))
            prev = v
    r = mdecode.decode(mdecode.groups(ch)[0], T)
    ok(mdecode.classify(r)[0] != "valid", "inverted convention is not a valid frame")
    # a 100 ns glitch in the middle of a half bit
    e = ref_edges(bits, 1000)
    e2 = sorted(e + [(1000 + 3 * 5000 + 2500, 1), (1000 + 3 * 5000 + 2600, 0)])
    r = mdecode.decode(mdecode.groups(wave_changes(e2))[0], T)
    ok(r["viol"], "a glitch off the half-bit grid is a violation")


@test
def decode_cut_and_parity():
    import mdecode
    for n, d in ((5, 0x5A), (12, 0x33)):
        r = mdecode.decode(mdecode.groups(wave_changes(ref_edges(bits_of(d)[:n], 0)))[0], T)
        eq(r["n"], n, f"cut {n} bits")
        eq(mdecode.classify(r), ("cut", n), f"cut {n} kind")
    r = mdecode.decode(mdecode.groups(wave_changes(ref_edges(bits_of(0x96, True), 0)))[0], T)
    eq(mdecode.classify(r)[0], "parity", "parity wrong")
    r = mdecode.decode(mdecode.groups(wave_changes(ref_edges([1, 0, 1, 0, 1, 0, 1, 0] + lsb(3) + [0], 0)))[0], T)
    eq(mdecode.classify(r)[0], "preamble", "wrong preamble")


@test
def grouping():
    import mdecode
    e = ref_edges(bits_of(0x00), 0) + ref_edges(bits_of(0x01), 170000 + 31000)
    eq(len(mdecode.groups(wave_changes(e))), 2, "gap of 31,000 ns splits")
    e = ref_edges(bits_of(0x5A)[:5], 0) + ref_edges(bits_of(0x42), 50000 + 40000)
    eq(len(mdecode.groups(wave_changes(e))), 2, "cut frame and the next frame 4T later split")


# ---------------------------------------------------------------- the line judge on synthetic pad waves
def judge(key, tweak=None, base=400000):
    import mcheck
    import synth
    w, sent = synth.wave(key, base=base, tweak=tweak or {})
    cols, info = mcheck.judge_lines(w, key, sent, ook_rows=None)
    return cols, info


def red(cols):
    return sorted(k for k, v in cols.items() if v[0] == "FAIL")


@test
def good_rows_green():
    import mcode
    for key in mcode.ROWS:
        cols, _ = judge(key)
        eq(red(cols), [], f"{key} ideal chip")
        eq(cols["ook"][0], "n/a", f"{key} ook without sigrok")


@test
def reply_time_threshold():
    for sh, want in ((200, []), (-200, []), (201, ["rtime"]), (-201, ["rtime"]), (225, ["rtime"]), (-225, ["rtime"])):
        cols, _ = judge("M-VA5", {"shift": sh})
        eq(red(cols), want, f"reply shifted {sh} ns")


@test
def reply_presence():
    cols, _ = judge("M-VA5", {"drop": [0]})
    eq(red(cols), ["reply"], "no reply")
    ok(any("no reply" in f for f in cols["reply"][1]), "finding says no reply")
    cols, _ = judge("M-PAR", {"reply_invalid": [0]})
    eq(red(cols), ["reply"], "reply to the parity-wrong frame")
    cols, _ = judge("M-CUT5", {"reply_invalid": [0]})
    eq(red(cols), ["reply"], "reply to the cut frame")
    cols, _ = judge("M-VA5", {"glitch": 300000})
    eq(red(cols), ["reply"], "TX activity outside replies")


@test
def reply_content():
    cols, _ = judge("M-VA5", {"flip": [10]})
    eq(red(cols), ["rdata"], "one reply bit flipped")
    cols, _ = judge("M-VA5", {"invert": True})
    ok("rdata" in red(cols), "inverted convention red by rdata")
    cols, _ = judge("M-VA5", {"nomid": 5})
    ok("rdata" in red(cols), "missing mid-bit transition red by rdata")
    cols, _ = judge("M-V00", {"drift_ns": 10100})
    eq(red(cols), ["rtime"], "reply bit time 1 % long drifts off the grid")


@test
def pads_and_stim():
    cols, _ = judge("M-VA5", {"pad": "uo_out_3"})
    eq(red(cols), ["pads"], "another uo_out pad toggles")
    cols, _ = judge("M-VA5", {"pad": "uio_oe_2"})
    eq(red(cols), ["pads"], "a uio pad driven")
    cols, _ = judge("M-VA5", {"rx_move": 1})
    eq(red(cols), ["stim"], "RX edge 1 ns from the peer's plan")


@test
def ook_expectation():
    import mcheck
    b = bits_of(0x00)          # parity 0: line ends low, no extra bit
    eq(mcheck.ook_expect(b), b[1:], "ook skips bit 1")
    b = bits_of(0x01)          # parity 1: line ends high, one extra bit 0 (invert=yes)
    eq(mcheck.ook_expect(b), b[1:] + [0], "extra bit after a frame that ends high")


@test
def ook_compare():
    import mcheck
    import synth
    w, sent = synth.wave("M-VA5", base=400000, tweak={})
    _, info = mcheck.judge_lines(w, "M-VA5", sent, ook_rows=None)
    tx = info["tx"][0]
    t = tx["start"]
    exp = mcheck.ook_expect(tx["bits"])
    rows = [(t + (k + 1) * T, t + (k + 2) * T, "ook", "1010", str(v)) for k, v in enumerate(exp)]
    rows.append((t + 30 * T, t + 30 * T, "ook", "frame", "T"))
    eq(mcheck.ook_findings(info["tx"], rows), [], "ook equal")
    bad = list(rows)
    bad[3] = bad[3][:4] + ("E",)
    ok(mcheck.ook_findings(info["tx"], bad), "an E bit is a finding")
    bad = rows + [(t, t, "ook", "info", "Not Manchester encoded or wrong preamble")]
    ok(mcheck.ook_findings(info["tx"], bad), "an info row is a finding")
    bad = list(rows)
    bad[5] = bad[5][:4] + (str(1 - exp[5]),)
    ok(mcheck.ook_findings(info["tx"], bad), "a different bit is a finding")
    ok(mcheck.ook_findings(info["tx"], rows[:-3] + rows[-1:]), "missing bits are a finding")


@test
def host_words():
    import mcheck
    fin = {"flags": 0, "chip_stat": 0, "hif_err": 0}
    rx = [{"kind": "valid", "data": 0xA5}]
    eq(mcheck.host_check(rx, [0x00A5], fin)[0], "PASS", "one word")
    eq(mcheck.host_check(rx, [0xA5A5], fin)[0], "FAIL", "high byte not 0 (P3)")
    eq(mcheck.host_check(rx, [], fin)[0], "FAIL", "word missing")
    eq(mcheck.host_check(rx, [0x00A5, 0x00A5], fin)[0], "FAIL", "extra word")
    eq(mcheck.host_check([{"kind": "parity", "data": 0x96}, {"kind": "valid", "data": 0x81}], [0x0081], fin)[0], "PASS",
       "no word for the invalid frame")
    eq(mcheck.host_check(rx, [0x00A5], dict(fin, flags=1 << 3))[0], "FAIL", "OVERRUN")
    eq(mcheck.host_check(rx, [0x00A5], dict(fin, flags=1 << 4))[0], "FAIL", "ILL")
    eq(mcheck.host_check(rx, [0x00A5], dict(fin, chip_stat=1))[0], "FAIL", "OP_REJ")
    eq(mcheck.host_check(rx, [0x00A5], dict(fin, hif_err=2))[0], "FAIL", "HIF_ERR")


@test
def verdict_rule():
    import mcheck
    P, F = ["PASS", []], ["FAIL", ["x"]]
    eq(mcheck.verdict({"rc": P, "reply": P}, "pass"), ("PASS", True, []), "pass")
    eq(mcheck.verdict({"rc": P, "reply": F}, "pass"), ("FAIL", False, ["reply"]), "fail")
    eq(mcheck.verdict({"rc": P, "reply": F, "host": F}, "red:reply"), ("FAIL", True, ["host", "reply"]), "red:reply")
    eq(mcheck.verdict({"rc": F, "reply": F}, "red:reply")[1], False, "red with rc red is not as wanted")
    eq(mcheck.verdict({"rc": P, "ook": ["n/a", []]}, "pass")[0], "PASS", "n/a is not a FAIL")


# ---------------------------------------------------------------- the peer's receiver, the firmware plan, A/B diff
@test
def peer_receiver():
    import mcode
    ch = [(0, 0)] + ref_edges(bits_of(0x5A), 100000) + ref_edges(bits_of(0x81), 400000)
    r = mcode.peer_decode(ch)
    eq([x["t0"] for x in r], [105000, 405000], "first edges")
    eq([x["bits"] for x in r], ["".join(map(str, bits_of(0x5A))), "".join(map(str, bits_of(0x81)))], "bits")
    lv = []
    for b in bits_of(0x5A):
        lv += [0, 1] if b else [1, 0]
    lv[9] = lv[8]
    ch, prev = [(0, 0)], 0
    for j, v in enumerate(lv + [0]):
        if v != prev:
            ch.append((1000 + j * 5000, v))
            prev = v
    eq(mcode.peer_decode(ch)[0]["bits"][4], "X", "bit 5 without a mid-bit transition reads X")
    eq(mcode.peer_decode([(0, 0)]), [], "silent line")


def fwp(**kw):
    p = {"schema": "gd-manchester-fwplan/1", "source": "fw/manchester/x.s", "cfg": [[0x11, 0x0010]],
         "chip_cfg": [[0x02, 1]], "regs": [], "prefill": []}
    p.update(kw)
    return p


@test
def fwplan_schema():
    import mplan
    cfg, chip, regs, pre = mplan.check_fwplan(fwp())
    eq((cfg, chip, regs, pre), ([[0x11, 0x0010]], [[0x02, 1]], [], []), "a good plan")
    bad = [fwp(schema="x"), fwp(extra=1), {k: v for k, v in fwp().items() if k != "regs"}, fwp(source="a.json"),
           fwp(chip_cfg=[]), fwp(chip_cfg=[[0x02, 5]]), fwp(chip_cfg=[[0x02, 1], [0x00, 0x21]]),
           fwp(chip_cfg=[[0x02, 1], [0x03, 0x0001]]), fwp(prefill=list(range(9))), fwp(cfg=[[0x11, 0x10000]]),
           fwp(cfg=[[0x11]]), fwp(regs=[[1, True]]), fwp(prefill=[-1])]
    for k, b in enumerate(bad):
        try:
            mplan.check_fwplan(b)
        except ValueError:
            continue
        raise AssertionError(f"bad plan {k} accepted: {b}")
    mplan.check_fwplan(fwp(chip_cfg=[[0x02, 4], [0x00, 0]]))


def pinlog(rows, end, start=10):
    return {"rows": rows, "end": end, "meta": {"off": 0}, "start": start}


@test
def ab_pinlog_diff():
    import abdiff
    a = pinlog([(0, [0, 0, 0, 0, 0, 0]), (50, [0x02, 0, 0, 0, 0, 1]), (60, [0, 0, 0, 0, 0, 1]),
                (100, [0x40, 0, 0, 0, 0, 1])], 200)
    b = pinlog([(0, [0, 0, 0, 0, 0, 0]), (50, [0x02, 0, 0, 0, 0, 1]), (58, [0, 0, 0, 0, 0, 1]),
                (100, [0x40, 0, 0, 0, 0, 1])], 210)
    ok_, f, _ = abdiff.diff_pinlogs(a, b, 55, 65)
    eq((ok_, f), (True, []), "only ui_in[1] differs, inside the window")
    ok_, f, _ = abdiff.diff_pinlogs(a, b, 59, 65)
    eq(ok_, False, "difference before the window")
    c = pinlog(a["rows"][:3] + [(101, [0x40, 0, 0, 0, 0, 1])], 200)
    eq(abdiff.diff_pinlogs(a, c, 0, 200)[0], False, "a host pin (ui_in[6]) differs")
    d = pinlog(a["rows"][:1] + [(50, [0x03, 0, 0, 0, 0, 1])] + a["rows"][2:], 200)
    eq(abdiff.diff_pinlogs(a, d, 0, 200)[0], False, "another input (ui_in[0]) differs")
    e = pinlog([(0, [0, 0, 0, 0, 0, 0]), (51, [0x02, 0, 0, 0, 0, 1])] + a["rows"][2:], 200)
    eq(abdiff.diff_pinlogs(a, e, 0, 200)[0], False, "rst_n differs")
    g = pinlog(a["rows"][:2] + [(55, [0x02, 0x10, 0, 0, 0, 1])] + a["rows"][2:], 200)
    eq(abdiff.diff_pinlogs(a, g, 0, 200)[0], False, "uio_in differs")
    h = pinlog(b["rows"][:3] + [(70, [0, 0, 0x40, 0, 0, 1])] + b["rows"][3:], 200)
    eq(abdiff.diff_pinlogs(a, h, 55, 65)[:2], (True, []), "an output difference is not a stimulus difference")
    eq(abdiff.diff_pinlogs(a, a, 0, 200)[0], False, "identical inputs: no perturbation")


def main():
    npass = nfail = 0
    for fn in RESULTS:
        try:
            fn()
            npass += 1
            print(f"PASS {fn.__name__}")
        except Exception as e:  # noqa: BLE001 - each test's failure is reported, never swallowed
            nfail += 1
            print(f"FAIL {fn.__name__}: {type(e).__name__}: {e}")
            if os.environ.get("GDM_TRACE"):
                traceback.print_exc()
    print(f"GDM-OFFLINE SUMMARY pass={npass} fail={nfail} impl={os.path.relpath(IMPL, REPO)}")
    return 0 if nfail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
