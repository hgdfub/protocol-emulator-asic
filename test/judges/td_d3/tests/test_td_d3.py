#!/usr/bin/env python3
"""Offline tests of the W11-JUDGE-D3 judges (test/judges/td_d3/; PROFILE: docs/plans/w11/judge-d3/PROFILE.md).
Expected values are written here by hand from the specifications (UM0470 rev 4; the Aosong AM2302 manual; excerpts
in docs/plans/w11/judge-d3/raw/) and from the PROFILE's tables, not from the implementation. The threshold pairs
(d3cases.py, shared with the calibration cal/run_cal.py) sit at the numbers of PROFILE §2.3 and §3.3: green at the
bound, red one step past. The sigrok column is not run here (no sigrok on this machine): the calibration in the
image runs it.
One PASS/FAIL line per test, then "TD-D3-OFFLINE SUMMARY pass=N fail=M"; exit 1 on any failure.
  TD_D3_IMPL=DIR   import the modules under test from DIR (default: test/judges/td_d3); tests/stubs = the red run
Standard library only; run locally through tools/hostguard/hostguard.sh python3 -I."""
import hashlib
import json
import os
import re
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)
REPO = os.path.abspath(os.path.join(PKG, "..", "..", ".."))
IMPL = os.path.abspath(os.environ.get("TD_D3_IMPL", PKG))
sys.path.insert(0, IMPL)
sys.path.insert(1, PKG)
sys.path.insert(2, os.path.join(REPO, "test", "judges"))
sys.path.insert(3, os.path.join(REPO, "test", "host"))
import d3swim_spec as ws  # noqa: E402
import d3swim_judge as wj  # noqa: E402
import d3swim_synth as wsy  # noqa: E402
import d3am_spec as ms  # noqa: E402
import d3am_judge as mj  # noqa: E402
import d3am_synth as msy  # noqa: E402
import d3randrows  # noqa: E402
import d3enum  # noqa: E402
import d3cover  # noqa: E402
import d3cases as dc  # noqa: E402
import d3util as cu  # noqa: E402
import vcd1  # noqa: E402

DOC = os.path.join(REPO, "docs", "plans", "w11", "judge-d3")
LISTS = os.path.join(DOC, "lists")
MODS = {"swim": (ws, wsy, wj), "am230x": (ms, msy, mj)}
RESULTS = []
SAMPLE_SEED, SAMPLE_N = "sample-1", 40


def test(fn):
    RESULTS.append(fn)
    return fn


def eq(got, want, what=""):
    if got != want:
        raise AssertionError(f"{what}: got {got!r}, expected {want!r}")


def true(c, what=""):
    if not c:
        raise AssertionError(what or "condition false")


def raises(fn, what=""):
    try:
        fn()
    except ValueError:
        return
    raise AssertionError(f"{what}: no error raised")


def fails(cols):
    return sorted(c for c, v in cols.items() if v[0] != "PASS")


def lines(name):
    out = []
    for ln in open(os.path.join(LISTS, name)):
        ln = ln.split("#")[0].strip()
        if ln:
            out.append(ln)
    return out


def run(proto, line, knobs=None):
    spec, synth, jm = MODS[proto]
    row = spec.parse_row(line)
    pw, res, plan, info = synth.run(row, knobs)
    cols, inf = jm.judge(pw, row, res, plan, None)
    return row, pw, res, plan, cols, inf


# ---------------------------------------------------------------- SWIM: the specification model
@test
def t_swim_parity_numbers_of_the_profile():
    # PROFILE §2.4: command 001 has pb = 1, 010 has pb = 1, 000 has pb = 0; byte 0xA0 has pb = 0, 0x80 has pb = 1
    eq(ws.frame_bits("cmd", 1), [0, 0, 0, 1, 1], "ROTF")
    eq(ws.frame_bits("cmd", 2), [0, 0, 1, 0, 1], "WOTF")
    eq(ws.frame_bits("cmd", 0), [0, 0, 0, 0, 0], "SRST")
    eq(ws.frame_bits("byte", 0xA0), [0, 1, 0, 1, 0, 0, 0, 0, 0, 0], "0xA0")
    eq(ws.frame_bits("byte", 0x80), [0, 1, 0, 0, 0, 0, 0, 0, 0, 1], "0x80")
    eq(ws.frame_bits("byte", 0x80, True), [0, 1, 0, 0, 0, 0, 0, 0, 0, 0], "0x80 with a wrong pb")
    # a read data frame of byte 0x80 is 1, 1,0,0,0,0,0,0,0, 1 on the wire
    eq(ws.data_bits(0x80), [1, 1, 0, 0, 0, 0, 0, 0, 0, 1], "data frame 0x80")
    eq(ws.data_bits(0xFF), [1, 1, 1, 1, 1, 1, 1, 1, 1, 0], "data frame 0xFF")


@test
def t_swim_frames_of_a_command():
    row = ws.parse_row("K dev ent w:007F80:A0 r:123456:255 srst")
    eq(ws.frames(row["steps"][1]), [("cmd", 2), ("byte", 1), ("byte", 0x00), ("byte", 0x7F), ("byte", 0x80),
                                    ("byte", 0xA0)], "WOTF")
    eq(ws.frames(row["steps"][2]), [("cmd", 1), ("byte", 255), ("byte", 0x12), ("byte", 0x34), ("byte", 0x56)], "ROTF")
    eq(ws.frames(row["steps"][3]), [("cmd", 0)], "SRST")
    eq(ws.parse_row("K dev ent w:000000:*4")["steps"][1]["data"], [11, 48, 85, 122], "the *N fill: 37 i + 11")


@test
def t_swim_memory_default_and_service():
    # PROFILE §2.6: byte at A = (A xor A>>8 xor A>>16 xor 0x5A) & 0xFF
    eq([ws.mem_default(a) for a in (0, 0x007F80, 0xFFFFFF, 0x123456, 0x000300)], [0x5A, 0xA5, 0xA5, 0x2A, 0x59],
       "default memory")
    m = ws.Memory({0x10: 0x77})
    seq = [("cmd", 2), ("byte", 2), ("byte", 0xFF), ("byte", 0xFF), ("byte", 0xFF), ("byte", 0x11), ("byte", 0x22),
           ("cmd", 1), ("byte", 3), ("byte", 0xFF), ("byte", 0xFF), ("byte", 0xFF), ("need", None), ("need", None),
           ("need", None), ("cmd", 1), ("byte", 2), ("byte", 0), ("byte", 0), ("byte", 0x10), ("need", None),
           ("cmd", 0), ("cmd", 1), ("byte", 1), ("byte", 0), ("byte", 0), ("byte", 0x10), ("need", None)]
    got = [m.feed(c, v) for c, v in seq]
    # the write at 0xFFFFFF wraps to 0x000000; the read of 3 from 0xFFFFFF gives 0x11, 0x22, default(1) = 0x5B
    eq([x for x in got if x is not None], [0x11, 0x22, 0x5B, 0x77, 0x77], "answers")
    eq(m.errors, [], "no service error")
    for bad, what in (([("need", None)], "a need without a read"),
                      ([("cmd", 1), ("byte", 1), ("byte", 0), ("byte", 0), ("byte", 0), ("need", None),
                        ("need", None)], "a need beyond N"),
                      ([("cmd", 1), ("byte", 0), ("byte", 0), ("byte", 0), ("byte", 0)], "N = 0"),
                      ([("cmd", 5)], "command code 5"), ([("byte", 1)], "a byte where none is due")):
        m = ws.Memory()
        for c, v in bad:
            m.feed(c, v)
        true(len(m.errors) == 1, f"{what}: errors {m.errors}")


@test
def t_swim_word_formats():
    alt = {"cmd": {"mask": 0xC000, "match": 0x4000}, "byte": {"mask": 0xC000, "match": 0x8000},
           "need": {"mask": 0xC000, "match": 0xC000}}
    eq(ws.check_rx_format(alt), [], "a valid format")
    eq(ws.check_rx_format(ws.REF_RX), [], "the reference format")
    eq([ws.classify(w, alt) for w in (0x4002, 0x80A5, 0xC000, 0x0001)],
       [("cmd", 2), ("byte", 0xA5), ("need", None), None], "classes")
    for bad, what in (({"cmd": {"mask": 0xC001, "match": 0x4000}, "byte": alt["byte"], "need": alt["need"]},
                       "cmd mask over bits 2..0"),
                      ({"cmd": alt["cmd"], "byte": {"mask": 0xC080, "match": 0x8000}, "need": alt["need"]},
                       "byte mask over bits 7..0"),
                      ({"cmd": alt["cmd"], "byte": {"mask": 0x8000, "match": 0x0000}, "need": alt["need"]},
                       "a word of two classes"),
                      ({"cmd": alt["cmd"], "byte": alt["byte"]}, "a class missing"),
                      ({"cmd": alt["cmd"], "byte": alt["byte"], "need": {"mask": 0, "match": 0}}, "an empty mask")):
        true(ws.check_rx_format(bad), what)
    eq(ws.check_tx_format({"byte": "low"}), [], "tx low")
    eq(ws.check_tx_format({"byte": "high"}), [], "tx high")
    true(ws.check_tx_format({"byte": "both"}), "tx invalid")
    svc = ws.Service(alt, {"byte": "high"}, {0x20: 0xAB})
    out = [svc.word(w) for w in (0x4001, 0x8001, 0x8000, 0x8000, 0x8020, 0xC000, 0xC000, 0x1234)]
    eq(out, [[], [], [], [], [], [0xAB00], [], []], "the service on plan formats")
    eq(len(svc.errors), 2, "a need beyond N and a word of no class")
    eq(svc.pushes, [0xAB00], "pushes")


@test
def t_swim_grammar_refuses_rows_outside_the_contract():
    good = ["K dev ent srst", "K dev srst idle:300 rst ent r:000000:1", "K dev ent r:000000:4/c1 rst srst",
            "K dev ent r:000000:4/n0/c1 srst", "K dev ent w:000000:11,22/p5 r:000000:2/a1 srst arb=1",
            "K dev ent srst per=2200 t1=925 t0=1200", "K dev ent srst lead=300 gap=0 mem=FFFFFF:01,02",
            "K dev ent w:000000:*255 r:000000:255", "K dev ent srst/b0.4 srst --want red:seq --budget 30000",
            # r4: the whole window of W11; a break of a given length, also in the place of a byte's header
            "K dev ent r:000000:2/a0 srst arb=250", "K dev ent srst/b0.1.8500 srst", "K dev ent w:000000:11/b1.0 srst",
            "K dev ent w:000000:11/b5.9.30000 srst", "K dev ent r:000000:1/b4.0.8500 srst"]
    for ln in good:
        true(ws.parse_row(ln)["steps"], ln)
    bad = ["K dev ent srst t1=926", "K dev ent srst t0=1199", "K dev ent srst t0=2501", "K dev ent srst lead=299",
           "K dev ent r:000000:0", "K dev ent r:000000:256", "K dev ent w:000000:*256", "K dev r:000000:1",
           "K dev ent r:000000:4/c1 idle:100 srst", "K dev ent r:000000:4/a1 rst", "K dev ent r:000000:4/c4 srst",
           "K dev ent r:000000:4/c1", "K dev ent srst per=2750 t1=250 t0=1300", "K dev ent srst per=2200 t1=925 t0=2100",
           "K dev ent ent", "K dev ent srst arb=251", "K dev ent srst arb=0", "K dev ent w:000000:11/p6",
           "K dev ent srst/b0.5", "K dev ent srst/b0.0", "K dev ent w:000000:11/b5.10", "K dev ent w:000000:11/b6.0",
           "K dev ent srst/b0.1.8499", "K dev ent srst/b0.1.30001", "K dev ent srst/b0.1.",
           "K dev ent r:00000:1", "K dev ent rst:8000", "K dev ent srst foo=1", "K dev"]
    for ln in bad:
        raises(lambda ln=ln: ws.parse_row(ln), ln)
    row = ws.parse_row("K dev ent srst mem=FFFFFF:01,02 mem=000010:7F")
    eq(row["mem"], {0xFFFFFF: 1, 0: 2, 0x10: 0x7F}, "mem= wraps at 2^24")
    eq([ws.parse_row(f"K dev ent srst/b0.{x} srst")["steps"][1]["mods"]["b"] for x in ("3", "3.8500")],
       [(0, 3, 16000), (0, 3, 8500)], "a break without a length is 16,000 ns, as before r4")
    eq(ws.ARB_WIN, 250, "W11's window")


@test
def t_swim_expected_rx_stream():
    exp = [("cmd", 1), ("byte", 2), ("byte", 0), ("byte", 3), ("byte", 0), ("needs", 2, 2)]
    r = ws.REF_RX

    def words(seq):
        return [ws.rx_word(c, v, r) for c, v in seq]
    base = [("cmd", 1), ("byte", 2), ("byte", 0), ("byte", 3), ("byte", 0)]
    eq(ws.rx_findings(words(base + [("need", None)] * 2), exp, r), [], "the right words")
    for seq, what in ((base + [("need", None)], "a need too few"), (base + [("need", None)] * 3, "a need too many"),
                      (base[:4] + [("byte", 1)] + [("need", None)] * 2, "a wrong byte"),
                      (base[1:] + [("need", None)] * 2, "the command word missing"),
                      (base + [("need", None)] * 2 + [("cmd", 0)], "a word too many")):
        true(ws.rx_findings(words(seq), exp, r), what)
    true(ws.rx_findings([0x7777], [("cmd", 0)], r), "a word of no class")
    cancelled = base + [("need", None)] * 3
    eq(ws.rx_findings(words(cancelled), exp[:5] + [("needs", 2, 3)], r), [], "one more need in a cancelled read")


# ---------------------------------------------------------------- AM2302: the specification model
@test
def t_am_checksum_and_bits_of_the_manual():
    eq(ms.checksum(0x0292, 0x010D), 0xA2, "the manual's example (AM L200-L203)")
    eq(ms.checksum(0x03E7, 0x8190), 0xFB, "0x1FB passes eight bits")
    eq(ms.checksum(0xFFFF, 0xFFFF), 0xFC, "0x3FC")
    eq([ms.checksum(h, t) for h, t in ((1, 2), (0x100, 0x200), (0xFFFE, 3), (0x8000, 0x8000))], [3, 3, 0, 0], "M12")
    eq("".join(str(b) for b in ms.bits40(0x0292, 0x010D)), "0000001010010010" "0000000100001101" "10100010",
       "40 bits, most significant first")
    row = ms.parse_row("K sensor rd:0292:010D short:400 rd:02A3:8011/s800 gap=100")
    eq(ms.tx_words(row), [0x0292, 0x010D, 0x02A3, 0x8011], "TX words before START")
    eq(ms.rx_words(row), [0xA2, 0x36], "RX words: the checksums")
    eq(ms.TABLE["TH0"], (22000, 26000, 30000), "Table 6, TH0 in ns")
    eq(ms.TABLE["Tgo"], (20000, 30000, 200000), "Table 6, Tgo in ns")


@test
def t_am_grammar():
    for ln in ("K sensor rd:0000:0000", "K sensor rd:FFFF:FFFF/s20000 idle:5 short:50 gap=100",
               "K sensor rd:0001:0002 rd:0001:0002 rd:0001:0002 rd:0001:0002 gap=5000 --want red:seq --budget 9"):
        true(ms.parse_row(ln)["steps"], ln)
    for ln in ("K sensor rd:0000:0000/s799", "K sensor rd:0000:0000/s20001", "K sensor short:401", "K sensor short:49",
               "K sensor rd:000:0000", "K sensor rd:0000:0000 gap=99", "K sensor rd:0000:0000 gap=5001", "K sensor",
               "K sensor rd:0:0 rd:0:0", "K sensor rd:0001:0002 rd:0001:0002 rd:0001:0002 rd:0001:0002 rd:0001:0002"):
        raises(lambda ln=ln: ms.parse_row(ln), ln)


# ---------------------------------------------------------------- the lists
def profile_rows(prefix):
    """the rows of the PROFILE's tables: {key: steps and switches}, W and R expanded"""
    out = {}
    for ln in open(os.path.join(DOC, "PROFILE.md")):
        m = re.match(r"\| (%s\d\d-\w+)[^|]*\| `([^`]+)` \|" % prefix, ln)
        if m:
            out[m.group(1)] = " ".join({"W": "w:00C3A5:5A,A5,0F", "R": "r:00C3A5:3"}.get(t, t)
                                       for t in m.group(2).split())
    return out


@test
def t_lists_are_the_rows_of_the_profile():
    for name, prefix, plan, n in (("swim.txt", "S", "dev", 41), ("am230x.txt", "M", "sensor", 21)):
        rows = lines(name)
        eq(len(rows), n, f"{name}: number of mandatory rows")
        got = {ln.split()[0]: " ".join(ln.split()[2:]) for ln in rows}
        eq(len(got), n, f"{name}: keys are unique")
        true(all(ln.split()[1] == plan for ln in rows), f"{name}: every row with plan {plan}")
        spec = ws if prefix == "S" else ms
        true(all(len(spec.parse_row(ln)["steps"]) >= 1 and spec.parse_row(ln)["want"] == "pass" for ln in rows),
             f"{name}: every row is inside the grammar")
        eq(got, profile_rows(prefix), f"{name} against the tables of the PROFILE")


@test
def t_stub_lists():
    """PROFILE §4.3: the stub lists are the mandatory rows with the stub plan and --want red:seq; a row is cut with
    --budget only where its run with a chip that pulls nothing is the run of S01-gl, which is there in full"""
    stub = "docs/plans/w11/judge-d3/plans/stub-park.json"
    plan = json.load(open(os.path.join(REPO, stub)))
    eq((plan["words"], plan["cfg_bursts"], plan["chip_cfg"], plan["regs"], plan["prefill"]), ([0x6500], [], [], [], []),
       "the stub plan: one PARK word")
    eq(ws.check_rx_format(plan["rx_format"]) + ws.check_tx_format(plan["tx_format"]), [], "its formats")
    for proto, name, sname in (("swim", "swim.txt", "stub-swim.txt"), ("am230x", "am230x.txt", "stub-am230x.txt")):
        spec, synth, _ = MODS[proto]
        rows, srows = lines(name), lines(sname)
        eq(len(srows), len(rows), f"{sname}: rows")
        base, cut = None, 0
        for ln, sl in zip(rows, srows):
            t, st = ln.split(), sl.split()
            row = spec.parse_row(sl)
            eq((st[0], st[1], row["want"]), (t[0], stub, "red:seq"), f"{sname}: {st[0]}")
            eq([x for x in st[2:] if x not in ("--want", "red:seq", "--budget", "5000")], t[2:], f"{st[0]}: the steps")
            ch = synth.silent(spec.parse_row(ln))[0]
            wave = {n: ch.changes(n) for n in ch.names()}
            true(sum(len(v) for v in wave.values()) > 10, f"{st[0]}: the peer acts")
            if base is None:
                base = (wave, ch.end_time)
                eq(row.get("budget"), None, f"{st[0]}: the first row runs in full")
            elif row.get("budget"):
                cut += 1
                eq(row["budget"], 5000, f"{st[0]}: budget")
                true((wave, ch.end_time) == base, f"{st[0]} is cut, and its silent run is not that of the first row")
            else:
                true(proto == "am230x" or (wave, ch.end_time) != base, f"{st[0]}: runs in full")
        eq(cut, {"swim": 36, "am230x": 0}[proto], f"{sname}: rows cut")


@test
def t_gate_level_rows_fit_500000_cycles():
    for proto, name, key in (("swim", "swim.txt", "S01-gl"), ("am230x", "am230x.txt", "M01-gl")):
        spec, synth, _ = MODS[proto]
        ln = next(x for x in lines(name) if x.split()[0] == key)
        d = synth.duration_cycles(spec.parse_row(ln))
        true(100_000 < d and 2 * d + 20_000 <= 1_000_000 and d <= 500_000, f"{key}: D = {d} cycles")


# ---------------------------------------------------------------- the reference device and the silent chip, row by row
def row_test(proto, ln):
    def t():
        row, pw, res, plan, cols, inf = run(proto, ln)
        eq(fails(cols), [], f"reference device: {[cols[c][1][:1] for c in fails(cols)]}")
        true(res["peer"]["done"] is True and res["peer"]["gave_up"] is None, "the peer finished its script")
        n = inf["counts"]
        if proto == "swim":
            # commands whose command frame is sent whole (a break /b0.J stops it before its acknowledge)
            cmds = sum(1 for s in row["steps"] if s["op"] in ("srst", "r", "w")
                       and (s["mods"]["b"] is None or s["mods"]["b"][0] != 0))
            true(n["frames"] >= cmds - 1 and n["sync"] >= 1 and len(res["pops"]) >= 1, f"counts {n}")
            eq(inf["times_ns"]["SYNC"], [16000, 16000], "SYNC measured")
        else:
            reads = [s for s in row["steps"] if s["op"] == "rd"]
            eq(n["answers"], len(reads), "answers")
            eq(res["pops"], [ms.checksum(s["h"], s["t"]) for s in reads], "RX words")
            eq(inf["times_ns"]["TLOW"], [50000, 50000], "TLOW measured")
    t.__name__ = "t_reference_" + ln.split()[0].replace("-", "_")
    return t


def silent_test(proto, ln):
    def t():
        spec, synth, jm = MODS[proto]
        row = spec.parse_row(ln)
        pw, res, plan = synth.silent(row)
        cols, inf = jm.judge(pw, row, res, plan, None)
        true("seq" in fails(cols) and "rc" not in fails(cols) and "drv" not in fails(cols),
             f"silent chip: red {fails(cols)}")
        if proto == "swim":
            # the debug host gives up 1 ms after its entry sequence: the row does not run to its budget
            true(res["peer"]["done"] is False and "synchronisation" in res["peer"]["gave_up"], "the reason")
            # 240,640 cycles of entry sequence and 40,000 of waiting, after whatever the row sends in OFF
            true(res["info"]["end_cycle"] < 2 * synth.duration_cycles(row) + 20000, "ends inside the budget")
            if row["steps"][0]["op"] == "ent" and row["steps"][0]["v"] == "ok":
                eq(res["info"]["end_cycle"], 2000 + 240640 + 40000, "the peer's end: 1 ms after the entry")
    t.__name__ = "t_silent_" + ln.split()[0].replace("-", "_")
    return t


for _proto, _name in (("swim", "swim.txt"), ("am230x", "am230x.txt")):
    for _ln in lines(_name):
        test(row_test(_proto, _ln))
        test(silent_test(_proto, _ln))


# ---------------------------------------------------------------- the case table (threshold pairs)
def case_test(case):
    name, proto, ln, knobs, red, meas = case

    def t():
        row, pw, res, plan, cols, inf = run(proto, ln, knobs)
        if red is None:
            eq(fails(cols), [], f"green at the bound: {[cols[c][1][:1] for c in fails(cols)]}")
            true(inf["counts"] and res["peer"]["done"] is True, "the row ran")
            if meas and meas[0]:
                a = inf["times_ns"][meas[0]]
                true(a[0] <= meas[1] <= a[1] and (meas[1] in a), f"{meas[0]} measured {a}, the knob is {meas[1]}")
        else:
            true(red in fails(cols) and "rc" not in fails(cols), f"red in {red}: {fails(cols)}")
    t.__name__ = "t_case_" + name.replace("-", "_")
    return t


for _proto in ("swim", "am230x"):
    for _case in dc.CASES[_proto]:
        test(case_test(_case))


# ---------------------------------------------------------------- columns that the cases do not reach
def edited(pw, **ch):
    c = {n: pw.changes(n) for n in pw.names()}
    c.update(ch)
    return vcd1.Wave(c, pw.end_time)


def with_pull(pw, pad, t, ns):
    """the pad wave with one more pull of the chip: [t, t + ns)"""
    ch = sorted(pw.changes(f"uio_oe_{pad}") + [(t, 1), (t + ns, 0)])
    return edited(pw, **{f"uio_oe_{pad}": ch})


@test
def t_swim_cancelled_frame_is_held_to_the_earliest_begin():
    """blind round 1, F1: W9's earliest begin (2,612.5 ns after the fall of the acknowledge bit before it) holds
    for the header of a data frame that ends in arbitration too. Edited dumps of a good run: the debug host
    cancels 2,600 ns after its acknowledge of byte 0; one pull of 200 ns is added as the chip's next header."""
    row, pw, res, plan, cols, _ = run("swim", "K dev ent r:000300:4/c1 srst")
    eq(fails(cols), [], "the base run")
    H = cu.intervals(wj.view(pw)["host"], pw.end_time)
    i = next(j for j in range(1, len(H)) if H[j][0] - H[j - 1][0] == ws.CANCEL_HOST and H[j - 1][1] - H[j - 1][0] < 1000)
    ack, hdr = H[i - 1][0], H[i][0]

    def judged(t):
        c, inf = wj.judge(with_pull(pw, 3, t, 200), row, res, plan, None)
        return fails(c), inf["counts"]["arb"], c
    for d in (2500, 2350):
        f, arb, c = judged(ack + d)
        true("tim" in f and "rc" not in f, f"a header {d} ns after the acknowledge's fall, then the cancel: {f}")
        true("W9" in " ".join(c["tim"][1]) and arb == 1, f"{d}: the finding names W9: {c['tim'][1][:1]}")
    # the twins keep their outcomes
    eq(judged(hdr + 100)[:2], ([], 1), "a header 100 ns after the debug host's (2,700 ns after the acknowledge)")
    eq(judged(ack + 2625)[:2], ([], 1), "a header 2,625 ns after the acknowledge, 25 ns after the debug host's")
    f, arb, _ = judged(hdr + 275)
    true("drv" in f and arb == 0, f"a header 275 ns after the debug host's: {f}")
    # the same early begin without a cancel
    # (on the bench only a repeated byte can come that early: every other byte waits for the answer to its need)
    f = fails(run("swim", "K dev ent r:000300:4/n1", {"data_start": 2500})[4])
    true("tim" in f, f"a repeated data frame 2,500 ns after the negative acknowledge's fall, no cancel: {f}")
    # before the first byte the chip's own acknowledge counts: the debug host cancels 2,900 ns after its fall
    row, pw, res, plan, cols, _ = run("swim", "K dev ent r:000300:4/c0 srst")
    eq(fails(cols), [], "the base run, /c0")
    v = wj.view(pw)
    H, C = cu.intervals(v["host"], pw.end_time), cu.intervals(v["chip"], pw.end_time)
    hdr = next(h[0] for h in H if any(h[0] - c[0] == ws.CANCEL_CHIP for c in C))
    ack = hdr - ws.CANCEL_CHIP
    f = fails(wj.judge(with_pull(pw, 3, ack + 2600, 200), row, res, plan, None)[0])
    true("tim" in f, f"/c0: a header 2,600 ns after the chip's own acknowledge: {f}")
    eq(fails(wj.judge(with_pull(pw, 3, ack + 2650, 200), row, res, plan, None)[0]), [], "/c0: 2,650 ns after it")


# ---------------------------------------------------------------- the first blind round: nine wrong programs
def row_of(key):
    return next(x for n in ("swim.txt", "am230x.txt") for x in lines(n) if x.split()[0] == key)


# (what the program does wrong, protocol, the mandatory row that must be red, the reference device's knobs, a red column)
BLIND1 = [
    ("SE1 arbitration looked for until 225 ns after its own header fall", "swim", "S28-arb250", {"arb_watch": 225}, "drv"),
    ("SE2 no reset seen in the place of the pb bit of a byte", "swim", "S32-brkbyte",
     {"rst_pos": {("byte", 9): 10**12}}, "seq"),
    ("SE2 no reset seen in the place of the pb bit of a command", "swim", "S31-brkcmd",
     {"rst_pos": {("cmd", 4): 10**12}}, "rx"),
    ("SE3 the debug host's acknowledge read with a threshold of 1,500 ns", "swim", "S30-nak1200", {"th_hack": 1500}, "seq"),
    ("SE4 the repeated byte 750 ns after the end of the negative acknowledge", "swim", "S30-nak1200",
     {"start_rise": 750}, "tim"),
    ("SE5 a write right after a cancelled read is handled as a read", "swim", "S35-pairs1",
     {"faults": ("after:cancelK:w:opkept",)}, "seq"),
    ("SE6 not looking for 1.7 us after its synchronisation frame", "swim", "S30-nak1200",
     {"deaf_after": {"sync-entry": 1700, "sync-reset": 1700}}, "seq"),
    ("AE1 two short starts of 400 us count as one of 800 us", "am230x", "M13-shorts", {"faults": ("short:acc",)}, "drv"),
    ("AE2 not looking for 350 us after the end pull", "am230x", "M14-s800", {"deaf": {"answer": 350}}, "seq"),
    ("AE3 after 3.2 ms of idle line it falls into the answer", "am230x", "M15-idle", {"spur": {"first": 3200}}, "drv"),
]
# the tester's rows of the round (DISPATCH-fix1): inputs, shown here on the same wrong devices
TESTER = {"SE2": "T dev ent r:000300:4/c1 w:000300:99 r:000300:1 w:000020:AA,BB/b6.9 r:000020:2 srst/b0.4 srst",
          "SE5": "T dev ent r:000300:4/c1 w:000300:99 r:000300:1 w:000020:AA,BB/b6.9 r:000020:2 srst/b0.4 srst",
          "SE3": "T dev ent rst r:000200:3/n1 r:000200:1/n0 lead=300 per=2200 t1=925 t0=1200",
          "SE4": "T dev ent rst r:000200:3/n1 r:000200:1/n0 lead=300 per=2200 t1=925 t0=1200",
          "SE6": "T dev ent rst r:000200:3/n1 r:000200:1/n0 lead=300 per=2200 t1=925 t0=1200",
          "AE1": "T sensor short:400 short:400 rd:0123:8456/s800 gap=100",
          "AE2": "T sensor rd:0000:0000/s800 rd:0000:0001/s800 gap=100",
          "AE3": "T sensor idle:4000 rd:0000:0000/s800"}
OLD_ROWS = {"swim": 27, "am230x": 12}


def blind1_test(what, proto, key, knobs, col):
    def t():
        ln = row_of(key)
        f = fails(run(proto, ln, knobs)[4])
        true(col in f and "rc" not in f, f"{what}: on {key} red in {f}, wanted {col}")
        eq(fails(run(proto, ln)[4]), [], f"{key}: the right reference device")
        # the hole: no row of the list as it was before the round turns this device red
        name = "swim.txt" if proto == "swim" else "am230x.txt"
        old = [x.split()[0] for x in lines(name)[:OLD_ROWS[proto]] if fails(run(proto, x, knobs)[4])]
        eq(old, [], f"{what}: rows of the old list that are red")
        tr = TESTER.get(what[:3])
        if tr and not (what.startswith("SE2") and "command" in what):
            true(fails(run(proto, tr, knobs)[4]) and not fails(run(proto, tr)[4]), f"{what}: the tester's row")
    t.__name__ = "t_blind1_" + what[:3] + "_" + key.replace("-", "_")
    return t


for _b in BLIND1:
    test(blind1_test(*_b))


@test
def t_swim_arbitration_window_both_ends():
    """SE1 / W11: the debug host's header 1, 100 and 250 ns after the chip's own header fall, for a chip's header of
    150, 200 and 250 ns: the model's outcome is the same (the frame stops), wherever in the window the fall is"""
    for arb in (1, 100, 249, 250):
        ln = f"K dev ent r:000300:4/a1 w:000300:99 r:000300:2/a0 r:000301:2 arb={arb}"
        for t1 in (150, 200, 250):
            row, pw, res, plan, cols, inf = run("swim", ln, {"t1": t1})
            eq((fails(cols), inf["counts"]["arb"]), ([], 2), f"arb={arb}, the chip's T1 = {t1}")
        for kn, what in (({"arb_watch": arb - 1}, "a chip that looks until 1 ns before the fall"),
                         ({"faults": ("arbitration:omitted",)}, "a chip that does not look")):
            if arb > 200 or "omitted" in str(kn):
                f = fails(run("swim", ln, kn)[4])
                true("drv" in f or "seq" in f, f"arb={arb}: {what}: {f}")
    f = fails(run("swim", row_of("S29-arb1"), {"arb_edge": True})[4])
    true(f, f"arb=1: a chip that sees the debug host's header only as a fall after its own release: {f}")


@test
def t_swim_break_forms_on_the_wire():
    """r4 grammar: /bF.J.NS puts a reset of NS where bit J of frame F would begin; J = 0 in the place of the header"""
    for ln, ns, nframes in (("K dev ent w:000020:AA,BB/b5.0.8500 srst", 8500, 5), ("K dev ent srst/b0.4 srst", 16000, 0),
                            ("K dev ent w:000020:AA,BB/b6.9.30000 srst", 30000, 6)):
        row, pw, res, plan, cols, inf = run("swim", ln)
        eq(fails(cols), [], ln)
        H = cu.intervals(wj.view(pw)["host"], pw.end_time)
        longs = [(a, b) for a, b in H if 5000 < b - a < 100000]
        true(len(longs) >= 2 and longs[1][1] - longs[1][0] == ns, f"{ln}: the reset is {ns} ns: {[b - a for a, b in longs]}")
        eq(inf["counts"]["frames"], nframes + 1, f"{ln}: frames acknowledged before the reset, and the SRST after it")


@test
def t_structure_tables_have_a_row_in_every_cell():
    """PROFILE §4.2 (r4): every pair (ending, next step) the grammar allows and every context of a start signal"""
    pt = d3enum.pair_table()
    eq(len(pt), len(ws.ENDS) * len(ws.NEXT), "the pair table is the full cross product")
    eq([(e, n) for e, n, key, legal in pt if legal and key is None], [], "pairs without a mandatory row")
    eq([(e, n) for e, n, key, legal in pt if not legal], [("arb0", "rst"), ("arbK", "rst")], "pairs outside the grammar")
    for e, n in (("arb0", "rst"), ("arbK", "rst")):
        raises(lambda: ws.parse_row("K dev ent r:000000:4/a%d rst srst" % (0 if e == "arb0" else 1)), f"{e} then rst")
    eq(ws.pairs(ws.parse_row("K dev ent r:000000:4/c1 w:000000:11 idle:5 srst/b0.2 rst r:000000:2/a0 srst")),
       [("entry", "r"), ("cancelK", "w"), ("w", "srst"), ("brk-cmd", "rst"), ("rst", "r"), ("arb0", "srst")], "pairs of a row")
    eq(ws.pairs(ws.parse_row("K dev srst idle:300 rst idle:2000 ent:43 srst ent r:000000:1 rst rst")),
       [("entry", "r"), ("r", "rst"), ("rst", "rst")], "what a row sends in OFF gives no pair")
    eq(next(key for e, n, key, legal in pt if (e, n) == ("srst", "rst")), "S30-nak1200", "the first row with (srst, rst)")
    ct = dict(d3enum.context_table())
    eq(sorted(ct), sorted(ms.CONTEXTS), "contexts")
    for ctx in ms.CONTEXTS:
        true({"short400", "s800", "idle"} <= set(ct[ctx]), f"{ctx}: {sorted(ct[ctx])}")
        true(ct[ctx]["idle"][0] >= 7000, f"{ctx}: the longest idle line {ct[ctx]['idle']}")
    eq((ct["answer"]["s800"][0], ct["answer"]["short400"][0], ct["short"]["s800"][0]), (100, 100, 300),
       "the shortest idle line before a start of 800 us and of 400 us")
    eq([(c, s["op"], i) for c, s, i in ms.contexts(ms.parse_row("K sensor short:400 idle:50 rd:0001:0002 rd:0001:0002 gap=100"))],
       [("first", "short", 0), ("short", "rd", 350), ("answer", "rd", 100)], "contexts of a row")


@test
def t_drive_high_and_other_pads_are_red_in_drv():
    for proto, pad, ln in (("swim", 3, dc.S_BASE), ("am230x", 4, dc.M_BASE)):
        row, pw, res, plan, cols, _ = run(proto, ln)
        eq(fails(cols), [], "the base run")
        jm = MODS[proto][2]
        t = pw.end_time - 1000
        hi = edited(pw, **{f"uio_oe_{pad}": pw.changes(f"uio_oe_{pad}") + [(t, 1), (t + 100, 0)],
                           f"uio_out_{pad}": [(0, 0), (t, 1), (t + 100, 0)]})
        true("drv" in fails(jm.judge(hi, row, res, plan, None)[0]), f"{proto}: driven high for 100 ns")
        for nm in ("uo_out_0", "uio_oe_7", f"uio_oe_{7 - pad}"):
            other = edited(pw, **{nm: [(0, 0), (5000, 1), (5025, 0)]})
            true("drv" in fails(jm.judge(other, row, res, plan, None)[0]), f"{proto}: {nm} is 1 for one cycle")


@test
def t_hygiene_and_run_checks():
    for proto, ln in (("swim", dc.S_BASE), ("am230x", dc.M_BASE)):
        row, pw, res, plan, cols, _ = run(proto, ln)
        jm = MODS[proto][2]
        for key, val, what in (("flags", 0x10, "ILL"), ("flags", 0x08, "OVERRUN"), ("chip_stat", 1, "OP_REJ"),
                               ("hif_err", 2, "HIF_ERR")):
            r2 = dict(res, finish=dict(res["finish"], **{key: val}))
            eq(fails(jm.judge(pw, row, r2, plan, None)[0]), ["hyg"], what)
        r2 = dict(res, finish=dict(res["finish"], tx_left=3))
        eq(fails(jm.judge(pw, row, r2, plan, None)[0]), ["rx"], "TX words left over")
        last = max(i for i, x in enumerate(res["drives"]) if x[1] == "peer")
        r2 = dict(res, drives=res["drives"][:last] + res["drives"][last + 1:])     # one pull of the peer unrecorded
        eq(fails(jm.judge(pw, row, r2, plan, None)[0]), ["rc"], "the bench's record differs from the dump")
        r2 = dict(res, complete=False, error="boom")
        true("rc" in fails(jm.judge(pw, row, r2, plan, None)[0]), "run not complete")
        # a row cut at its budget: the peer has not ended; red in seq, and rc stays PASS (a stub row is red:seq)
        cut = dict(res, over_budget=True, budget=1, peer=dict(res["peer"], done=False, t_end=None))
        f = fails(jm.judge(pw, row, cut, plan, None)[0])
        true("seq" in f and "rc" not in f, f"over budget: {f}")
        true("rc" in fails(jm.judge(pw, row, dict(cut, over_budget=False), plan, None)[0]),
             "a peer without an end in a run that was not cut")
        eq(fails(jm.judge(pw, row, res, dict(plan, actions=[{"op": "push", "at": 5}]), None)[0]), ["hyg"],
           "a plan with a timed action")
        # PROFILE §1.3: the quiet time after the peer's end is measured in the dump
        eq(cu.tail_findings(res, plan, pw.end_time), [], "tail of 20,000 cycles")
        true(cu.tail_findings(res, plan, pw.end_time - 26), "tail one cycle short")
        true(cu.tail_findings(dict(res, info=dict(res["info"], fixed={"poll_gap": 1, "end_after": 1})), plan,
                              pw.end_time), "a bench that did not use the fixed values")


@test
def t_verdict_rules():
    ok = {"rc": ("PASS", []), "seq": ("PASS", []), "sig": ("PASS", [])}
    eq(cu.verdict(ok, "pass")[:2], ("PASS", True), "all pass")
    red = dict(ok, seq=("FAIL", ["x"]))
    eq(cu.verdict(red, "pass")[:2], ("FAIL", False), "red when pass is wanted")
    eq(cu.verdict(red, "red:seq")[:2], ("FAIL", True), "red:seq")
    eq(cu.verdict(red, "red:tim")[1], False, "red in another column")
    eq(cu.verdict(dict(red, rc=("FAIL", ["x"])), "red:seq")[1], False, "a red row needs rc PASS")
    eq(cu.verdict(ok, "red:seq")[1], False, "green where red is wanted")


@test
def t_swim_plan_formats_are_honoured():
    row, pw, res, plan, cols, _ = run("swim", "K dev ent w:000010:11,22 r:000010:2/c1 srst")
    eq(fails(cols), [], "the base run")
    alt = {"cmd": {"mask": 0xC000, "match": 0x4000}, "byte": {"mask": 0xC000, "match": 0x8000},
           "need": {"mask": 0xC000, "match": 0xC000}}
    pops = [ws.rx_word(*ws.classify(w, ws.REF_RX), alt) for w in res["pops"]]
    r2 = dict(res, pops=pops, pushes=[w << 8 for w in res["pushes"]])
    p2 = {"plan": "alt", "rx_format": alt, "tx_format": {"byte": "high"}}
    eq(fails(wj.judge(pw, row, r2, p2, None)[0]), [], "another valid format")
    eq(fails(wj.judge(pw, row, res, p2, None)[0]), ["rc", "rx"], "words of the wrong format")
    eq(fails(wj.judge(pw, row, dict(r2, pushes=res["pushes"]), p2, None)[0]), ["rc"], "the service's pushes")
    eq(fails(wj.judge(pw, row, res, dict(plan, tx_format={"byte": "mid"}), None)[0]), ["rx"], "an invalid tx_format")
    eq(fails(wj.judge(pw, row, dict(res, pops=res["pops"][:-1]), plan, None)[0]), ["rx"], "the last word lost")
    # the read is cancelled after its first byte: its second need is allowed and not demanded (rx), but the
    # service pushed an answer to it: the pushes are no longer those of the words (rc)
    eq(fails(wj.judge(pw, row, dict(res, pops=res["pops"][:-2] + res["pops"][-1:]), plan, None)[0]), ["rc"],
       "the need of the cancelled byte lost")
    eq(fails(wj.judge(pw, row, dict(res, pops=res["pops"][:-3] + res["pops"][-1:]), plan, None)[0]), ["rc", "rx"],
       "both needs lost")


@test
def t_swim_answers_that_could_not_be_pushed():
    """an answer the bench could not push (TX FIFO full, or the `need` came after the last poll) is in
    info.svc_unpushed: the run's record is whole (rc PASS) and the chip is red in rx"""
    row, pw, res, plan, cols, _ = run("swim", "K dev ent r:000010:2")
    eq(fails(cols), [], "the base run")
    true(len(res["pushes"]) >= 2, "the row has pushes")
    info = dict(res.get("info") or {})
    cut = dict(res, pushes=res["pushes"][:-1], info=dict(info, svc_unpushed=res["pushes"][-1:]))
    eq(fails(wj.judge(pw, row, cut, plan, None)[0]), ["rx"], "one answer not pushed, recorded")
    eq(fails(wj.judge(pw, row, dict(cut, info=info), plan, None)[0]), ["rc"], "one answer not pushed, no record")
    bad = dict(cut, info=dict(info, svc_unpushed=[res["pushes"][-1] ^ 1]))
    eq(fails(wj.judge(pw, row, bad, plan, None)[0]), ["rc", "rx"], "the record names another word")
    full = dict(res, info=dict(info, svc_unpushed=[]))
    eq(fails(wj.judge(pw, row, full, plan, None)[0]), [], "an empty record")


@test
def t_swim_decoder_input_is_a_session_file():
    """sigrok swim 0.5.3 reads its sample rate in start() (SRD swim L116); sigrok-cli knows the rate that early only
    for a session file (the build-machine smoke run of b467a5a8: with the VCD input the decoder ends with
    AttributeError). The wire goes to it as an srzip file of 1 GHz samples."""
    import shutil
    import tempfile
    import zipfile
    d = tempfile.mkdtemp(prefix="td-d3-sr-")
    try:
        seen = []

        def runner(path, pd, ann):
            z = zipfile.ZipFile(path)
            n = len([x for x in z.namelist() if x.startswith("logic-1-")])
            parts = [z.read(f"logic-1-{k}") for k in range(1, n + 1)]
            seen.append((os.path.basename(path), pd, ann, z.read("version"), z.read("metadata").decode(), parts,
                         sorted(z.namelist())))
            return ["0-10 swim-1: x", "10-20 swim-1: y z"]
        line = [(0, 1), (5, 0), (9_000_000, 1), (9_000_007, 0), (9_000_010, 1)]
        got = wj.sig_decode(line, 9_000_020, d, "t", runner)
        eq(got, {"all": ["x", "y z"], "target": ["x", "y z"]}, "the texts")
        eq(len(seen), 2, "two decoder runs")
        name, pd, ann, ver, meta, parts, names = seen[0]
        true(name.endswith(".sr"), name)
        eq((pd, ann, seen[1][1], seen[1][2]),
           ("swim:swim=swim", None, "swim:swim=swim", "swim=start-target:byte-read:data-read"), "decoder runs")
        eq(ver, b"2", "version")
        eq(meta, "[global]\nsigrok version=0.5.2\n\n[device 1]\ncapturefile=logic-1\ntotal probes=1\n"
                 "samplerate=1 GHz\ntotal analog=0\nprobe1=swim\nunitsize=1\n", "metadata")
        eq(names, ["logic-1-1", "logic-1-2", "logic-1-3", "metadata", "version"], "files")
        eq([len(x) for x in parts], [4194304, 4194304, 9_000_020 - 8388608], "chunks")
        data = b"".join(parts)
        eq(data[:7], bytes([1, 1, 1, 1, 1, 0, 0]), "the first samples")
        eq(data[8_999_998:9_000_012], bytes([0, 0, 1, 1, 1, 1, 1, 1, 1, 0, 0, 0, 1, 1]), "the samples at the edges")
        eq((data.count(1), data.count(0)), (5 + 7 + 10, 9_000_020 - 22), "sample counts")
        eq(os.listdir(d), [], "the file is removed")
        # the command line: a session file is given with -i alone; a VCD with -I vcd after the sample-rate check
        calls = []

        class R:
            returncode, stderr = 0, ""

            def __init__(self, out):
                self.stdout = out

        def fake(args, **kw):
            calls.append(list(args))
            return R("Samplerate: 1000000000\n" if "--show" in args else "1-2 swim-1: a\n\n")
        real = cu.subprocess.run
        cu.subprocess.run = fake
        try:
            eq(cu.sigrok_lines("w.sr", "swim:swim=swim", "swim=byte-read"), ["1-2 swim-1: a"], "lines")
            eq(calls, [["sigrok-cli", "-i", "w.sr", "-P", "swim:swim=swim", "--protocol-decoder-samplenum", "-A",
                        "swim=byte-read"]], "session file")
            del calls[:]
            cu.sigrok_lines("w.vcd", "am230x:sda=sda")
            eq(calls, [["sigrok-cli", "-I", "vcd", "-i", "w.vcd", "--show"],
                       ["sigrok-cli", "-I", "vcd", "-i", "w.vcd", "-P", "am230x:sda=sda",
                        "--protocol-decoder-samplenum"]], "VCD file")
        finally:
            cu.subprocess.run = real
    finally:
        shutil.rmtree(d, ignore_errors=True)


@test
def t_reference_wire_and_decoder_column():
    calls = []

    def same(line, end, tag):
        calls.append(tag)
        return {"all": ["a", "b"], "target": ["b"]}

    def differs(line, end, tag):
        calls.append(tag)
        return {"all": ["a", tag], "target": []}

    def broken(line, end, tag):
        raise RuntimeError("no decoder")
    spec, synth, jm = MODS["swim"]
    row = spec.parse_row(dc.S_BASE)
    pw, res, plan, _ = synth.run(row)
    eq(fails(jm.judge(pw, row, res, plan, differs)[0]), [], "a legal chip: the reference wire is the line itself")
    eq(calls, ["line"], "one decoder run")
    del calls[:]
    pw, res, plan, _ = synth.run(row, {"t0": 1300})          # an illegal 0: the reference wire has the nominal 0
    eq(fails(jm.judge(pw, row, res, plan, same)[0]), ["tim"], "equal decodes: sig is not red")
    eq(calls, ["line", "ref"], "two decoder runs")
    eq(fails(jm.judge(pw, row, res, plan, differs)[0]), ["sig", "tim"], "different decodes: sig red")
    eq(fails(jm.judge(pw, row, res, plan, broken)[0]), ["rc", "sig", "tim"], "a decoder that does not run")
    pw, res, plan, _ = synth.run(row, {"faults": ("ack-byte:omitted",)})
    cols = jm.judge(pw, row, res, plan, same)[0]
    true("sig" in fails(cols) and "seq" in fails(cols) and "reference wire" in cols["sig"][1][0], "lost: no reference")
    spec, synth, jm = MODS["am230x"]
    row = spec.parse_row(dc.M_BASE)
    pw, res, plan, _ = synth.run(row, {"th0": 45000})
    eq(fails(jm.judge(pw, row, res, plan, differs)[0]), ["sig", "tim"], "AM2302: an illegal high")
    pw, res, plan, _ = synth.run(row)
    eq(fails(jm.judge(pw, row, res, plan, differs)[0]), [], "AM2302: a legal chip")


@test
def t_peer_calibration_view():
    for proto, ln in (("swim", "K dev ent r:000300:4/a1 w:000300:99 r:000300:2/c0 rst srst"),
                      ("am230x", "K sensor rd:0292:010D short:400 rd:02A3:8011 gap=100")):
        spec, synth, jm = MODS[proto]
        row = spec.parse_row(ln)
        pw, res, plan, _ = synth.run(row)
        pad = jm.PAD
        # what the bench records in the peer calibration: a silent chip, the reference device as the source "ref"
        drives = [[t, "ref" if s == "chip" else s, n, v] for t, s, n, v in res["drives"]]
        line = jm.view(pw)["line"]
        raw = edited(pw, **{f"uio_oe_{pad}": [(0, 0)], f"uio_out_{pad}": [(0, 0)], f"uio_in_{pad}": line})
        r1 = dict(res, drives=drives, pops=[])
        pw2, res2, plan2 = jm.hostcal_view(raw, r1)
        cols, inf = jm.judge(pw2, row, res2, plan2, None)
        eq(fails(cols), [], f"{proto}: the reference device's record judged: {[cols[c][1][:1] for c in fails(cols)]}")
        true(sum(inf["counts"].values()) >= 3, "the exchange was walked")
        r1 = dict(res, drives=drives[:-1], pops=[])
        pw2, res2, plan2 = jm.hostcal_view(raw, r1)
        true("rc" in fails(jm.judge(pw2, row, res2, plan2, None)[0]), f"{proto}: a drive record that is not the dump")


# ---------------------------------------------------------------- coverage, random rows
_ENUM = {}


def enum():
    if not _ENUM:
        for p in ("swim", "am230x"):
            _ENUM[p] = d3enum.enumerate_proto(p)
    return _ENUM


# ---------------------------------------------------------------- the second blind round (DISPATCH-fix2; PROFILE §8)
# (what the program does wrong, protocol, the mandatory row of r5 that must be red, the reference device's knobs)
BLIND2 = [
    ("sv01 looks for the debug host's header once, 1.7 us after its own", "swim", "S38-fast1", {"arb_sample": 1700}),
    ("sv01 the same at the other end of the arbitration window", "swim", "S39-fast250", {"arb_sample": 1700}),
    ("sv03 drops a frame when the next bit begins more than 2.7 us after a rise", "swim", "S40-slow250",
     {"gap_max": 2700}),
    ("sv05 not looking for 3.85 us after the debug host's acknowledge of a data byte", "swim", "S38-fast1",
     {"blind": {"cancelK": 3850}}),
    ("sv06 not looking for 0.9 us after its synchronisation frame, reset threshold 8 us", "swim", "S38-fast1",
     {"blind": {"entry-sync": 900, "reset-sync": 900}, "th_rst": 8000}),
    ("av01 start threshold of 300 us after 3.2 ms of idle line", "am230x", "M18-idleshort", {"ans_bef": {"idle": (300, 600)}}),
    ("av02 a start of 3.0 to 3.6 ms is not answered", "am230x", "M20-s3300", {"no_bef": {"any": (3000, 3600)}}),
    ("av03 a start of 150 to 250 us is answered", "am230x", "M16-short200", {"ans_bef": {"any": (150, 250)}}),
    ("av04 short starts under 300 us add up, threshold 450 us", "am230x", "M16-short200",
     {"acc_under": 300, "acc_keep": True, "th_start": 450_000}),
    ("av08 not looking for 550 us after a start under 100 us", "am230x", "M16-short200", {"deaf_bef": {"s50": 550}}),
]
# the tester's rows of the round (DISPATCH-fix2): inputs, shown here on the same wrong devices
TESTER2 = {"sv01": "T dev ent r:000300:4/a1 w:000300:99 r:000300:2/a0 r:000301:2 arb=1 per=2200 t1=200 t0=1200",
           "sv03": "T dev ent w:00C3A5:5A,A5,0F r:00C3A5:3 srst per=3000 t1=150 t0=2400",
           "sv05": "T dev ent r:000300:4/c1 srst r:000310:2/c1 rst:8500 r:000320:1 srst per=2200 t1=200 t0=1200",
           "sv06": "T dev ent rst:8500 srst rst rst:8500 r:000100:1 lead=300",
           "av01": "T sensor idle:3300 short:400 rd:0292:010D/s800 gap=100",
           "av02": "T sensor rd:0292:010D/s3300",
           "av03": "T sensor short:270 short:400 short:200 rd:0123:8456 gap=100",
           "av04": "T sensor short:270 short:400 short:200 rd:0123:8456 gap=100",
           "av08": "T sensor short:50 rd:03E7:8190/s800 gap=100"}
OLD2_ROWS = {"swim": 37, "am230x": 15}
R4_SHA = {"swim": "2957abb708413796", "am230x": "1436cb18b2708928"}


def blind2_test(what, proto, key, knobs):
    def t():
        ln = row_of(key)
        f = fails(run(proto, ln, knobs)[4])
        true(f and f != ["rc"], f"{what}: on {key} red in {f}")
        eq(fails(run(proto, ln)[4]), [], f"{key}: the right reference device")
        # the hole: no row of the lists as they were before the round (PROFILE r4) turns this device red
        name = "swim.txt" if proto == "swim" else "am230x.txt"
        old = [x.split()[0] for x in lines(name)[:OLD2_ROWS[proto]] if fails(run(proto, x, knobs)[4])]
        eq(old, [], f"{what}: rows of the lists of r4 that are red")
        tr = TESTER2[what[:4]]
        true(fails(run(proto, tr, knobs)[4]) and not fails(run(proto, tr)[4]), f"{what}: the tester's row")
    t.__name__ = "t_blind2_" + what[:4] + "_" + key.replace("-", "_")
    return t


for _b in BLIND2:
    test(blind2_test(*_b))


@test
def t_lists_of_r4_are_unchanged_line_for_line():
    """DISPATCH-fix2: the rows before the second blind round stay as they were (sha256 of the first 37 and 15 lines
    of the lists at commit 70d803e2d, taken with git show)"""
    for name, n, want in (("swim.txt", 37, R4_SHA["swim"]), ("am230x.txt", 15, R4_SHA["am230x"])):
        eq(hashlib.sha256("\n".join(lines(name)[:n]).encode()).hexdigest()[:16], want, f"{name}: the first {n} rows")
        true(len(lines(name)) > n, f"{name}: rows added after the second blind round")
        spec = ws if name == "swim.txt" else ms
        eq([(spec.parse_row(x)["key"], len(spec.parse_row(x)["steps"]) >= 2) for x in lines(name)[n:]],
           [(x.split()[0], True) for x in lines(name)[n:]], f"{name}: the rows added are inside the grammar of r4")


_CROSS = {}


def cross(p):
    if p not in _CROSS:
        _CROSS[p] = d3enum.crossing(p)
    return _CROSS[p]


@test
def t_crossing_swim_moments_and_openings():
    """PROFILE §8.2: every moment at which the debug host opens x what it opens with, and the longest wait x place"""
    cells = cross("swim")
    t1 = [c for c in cells if c["table"] == "moment x opening"]
    eq(len(t1), len(d3enum.MOMENTS) * len(d3enum.OPENINGS), "table 1 is the full cross product")
    eq((len(d3enum.MOMENTS), len(d3enum.OPENINGS)), (10, 5), "moments and openings")
    eq(sorted((c["row"], c["col"]) for c in t1 if c["na"]),
       sorted((m, o) for m in ("nack", "arb1", "arb250") for o in ("r8500", "r16000")), "cells outside the grammar")
    raises(lambda: ws.parse_row("K dev ent r:000000:4/a1 rst:8500 srst arb=1"), "a reset after an arbitration")
    t2 = [c for c in cells if c["table"] == "longest wait x place"]
    eq(len(t2), 11, "table 2: two places of a command, eight of a byte, the acknowledge of a data frame")
    live = [c for c in cells if not c["na"]]
    bad = [(c["row"], c["col"], k, t) for c in live for _, k, t in c["devices"] if k != "red"]
    eq(bad, [], "cells with a wrong device that no mandatory row turns red")
    true(all(len(c["devices"]) >= 1 for c in live), "every cell has a wrong device")
    eq([(c["row"], c["col"]) for c in t1 if not c["na"] and not c["struct"]], [], "cells no row has by its text")
    n = d3enum.crossing_counts(cells)
    eq((n["cells"], n["na"], n["live"], n["devices"]), (61, 6, 55, 55), "cells")
    eq((n["uncovered_before"], n["taken"], n["not_taken"], n["uncovered"], n["uncovered_old"]), (32, 32, 0, 0, 0),
       "uncovered before any new row, taken by the new rows, not taken, left")
    # the readings of a row
    got = d3enum.swim_openings(ws.parse_row(
        "K dev ent rst:8500 srst r:000000:2/c1 srst r:000000:2/a0 w:000000:01/p0 idle:5 rst:8500 rst "
        "lead=300 per=2200 t1=200 t0=1200 arb=1"))
    eq(sorted(got), sorted([("entry-sync", "r8500"), ("reset-sync", "h1200"), ("cmd-end", "h1200"), ("in-cmd", "h1200"),
                            ("cancelK", "h1200"), ("arb1", "h1200"), ("nack", "h1200"), ("reset-sync", "r16000")]),
       "a fast row: an idle step before a reset of 8,500 ns takes it off the earliest instant")
    got = d3enum.swim_openings(ws.parse_row("K dev ent srst w:000000:00 r:000000:1/c0 r:000000:1 rst "
                                            "per=3000 t1=150 t0=2500"))
    eq(sorted(got), sorted([("entry-sync", "h2500"), ("cmd-end", "h2500"), ("cmd-end", "slow"), ("in-cmd", "h2500"),
                            ("in-cmd", "slow"), ("cancel0", "h2500"), ("cancel0", "slow"), ("read-end", "r16000")]),
       "a slow row: SRST and a byte 00 have no 1 before their last bit")


@test
def t_crossing_am_before_and_length():
    """PROFILE §8.3: what came before a start signal x the length of the start"""
    cells = cross("am230x")
    eq(len(cells), len(d3enum.BEFORE) * len(d3enum.CLASSES), "the full cross product")
    eq((len(d3enum.BEFORE), len(d3enum.CLASSES)), (6, 8), "what came before, lengths")
    nt = sorted((c["row"], c["col"]) for c in cells if any(k == "not-taken" for _, k, _ in c["devices"]))
    eq(nt, sorted(d3enum.AM_NOT_TAKEN), "the cells declared as not taken are the ones without a row")
    eq(len(nt), 17, "cells not taken")
    bad = [(c["row"], c["col"], k) for c in cells for _, k, _ in c["devices"] if k == "uncovered"]
    eq(bad, [], "cells with a wrong device that no mandatory row turns red")
    eq([(c["row"], c["col"]) for c in cells if (c["row"], c["col"]) not in d3enum.AM_NOT_TAKEN and not c["struct"]],
       [], "taken cells no row has by its text")
    true(all(not c["struct"] for c in cells if (c["row"], c["col"]) in d3enum.AM_NOT_TAKEN), "a cell not taken has a row")
    n = d3enum.crossing_counts(cells)
    eq((n["cells"], n["na"], n["devices"]), (48, 0, 53), "cells")
    eq((n["uncovered_before"], n["taken"], n["not_taken"], n["uncovered"], n["uncovered_old"]), (38, 21, 17, 0, 0),
       "uncovered before any new row, taken by the new rows, not taken, left")
    eq(sorted(d3enum.am_cross(ms.parse_row("K sensor idle:7000 short:400 short:50 rd:0001:0002/s800 rd:0001:0002/s3300 "
                                           "short:200 idle:3300 rd:0001:0002 gap=100"))),
       sorted([("idle", "s400"), ("s400", "s50"), ("s50", "v800"), ("answer", "v3300"), ("answer", "s200")]),
       "the cells of a row: a start of 1,000 us is no sample of the table")


@test
def t_coverage_every_wrong_device_is_red_on_a_mandatory_row():
    for p, pts in (("swim", ws.POINTS), ("am230x", ms.POINTS)):
        cells = enum()[p]
        eq(len({(c[0], c[3]) for c in cells}), len(pts) * 8, f"{p}: the cross product is complete")
        built = [c for c in cells if c[4] is not None]
        true(len(built) >= (100 if p == "swim" else 60), f"{p}: {len(built)} wrong devices")
        bad = [(c[0], c[3], c[4], c[5]) for c in built if c[5] != "red"]
        eq(bad, [], f"{p}: wrong devices that no mandatory row turns red")
        true(all(c[6] for c in cells), f"{p}: every cell without a wrong device says why")
        named = {c[6].split(":")[0] for c in built}
        true(len(named) >= (12 if p == "swim" else 4), f"{p}: first red rows {sorted(named)}")
        # r4: the points added after the first blind round, and what the old lists missed of them
        new = set(d3enum.new_points(p))
        eq(len(new), {"swim": 21, "am230x": 5}[p], f"{p}: new points")
        nb = [c for c in built if c[0] in new]
        late = [c for c in built if c[6].endswith("(new row)")]
        true(len(nb) >= (120 if p == "swim" else 15) and len(late) >= (60 if p == "swim" else 10),
             f"{p}: {len(nb)} new wrong devices, {len(late)} red only on a new row")
        true(all(c[0] in new for c in late), f"{p}: a device of the old table is red only on a new row")


@test
def t_coverage_file_is_current():
    want = d3cover.text(enum(), {p: cross(p) for p in ("swim", "am230x")})
    true(os.path.exists(d3cover.OUT), "COVERAGE.md exists")
    true(open(d3cover.OUT).read() == want and "uncovered** " not in want and len(want) > 5000,
         "COVERAGE.md is stale or has an uncovered cell: run d3cover.py --write")
    true("first blind round" in want and "nine wrong programs" in want and "**no row**" not in want,
         "the header on the first blind round; no empty cell in the structural tables")
    true("second blind round" in want and "nine of its 23 wrong programs" in want and "**in no row**" not in want
         and "## Part 4: the crossings" in want and want.count("**not taken**; in no row") == 17,
         "the header on the second blind round; part 4 with its 17 cells that are not taken")


@test
def t_random_rows_are_a_function_of_the_seed():
    for proto in ("swim", "am230x"):
        a, b = d3randrows.rows("7", proto, 12), d3randrows.rows("7", proto, 12)
        eq(a, b, f"{proto}: the same seed twice")
        eq(len(a), 12, "the number of rows")
        true(a != d3randrows.rows("8", proto, 12), f"{proto}: another seed")
        eq(a[:5], d3randrows.rows("7", proto, 5), "a prefix of a longer draw")
        true(all(x.endswith("--want pass") for x in a) and len({x.split()[0] for x in a}) == 12, "keys and want")
        for x in a:
            MODS[proto][0].parse_row(x)
    # pinned: the generator must not change under a seed that has been used (sha256 of 20 lines of seed "pin")
    eq({p: hashlib.sha256("\n".join(d3randrows.rows("pin", p, 20)).encode()).hexdigest()[:16]
        for p in ("swim", "am230x")}, PIN, "the pinned draw")


PIN = {"swim": "efd59e2cee8460e1", "am230x": "7ad2106452cae5eb"}


@test
def t_random_rows_second_generator():
    """--gen 2 (r4): its own stream, the forms added after the first blind round; the first generator is untouched"""
    seen = {"arb>100": 0, "break length": 0, "break at a header": 0, "idle 7 ms": 0, "two shorts": 0}
    for proto in ("swim", "am230x"):
        a = d3randrows.rows("7", proto, 30, gen=2)
        eq(a, d3randrows.rows("7", proto, 30, gen=2), f"{proto}: the same seed twice")
        true(a[:12] != d3randrows.rows("7", proto, 12), f"{proto}: not the first generator's lines")
        eq(d3randrows.rows("7", proto, 12, gen=1), d3randrows.rows("7", proto, 12), "gen 1 is the default")
        for x in a:
            row = MODS[proto][0].parse_row(x)
            t = x.split()
            seen["arb>100"] += any(w.startswith("arb=") and int(w[4:]) > 100 for w in t)
            seen["break length"] += bool(re.search(r"/b\d+\.\d+\.\d+", x))
            seen["break at a header"] += bool(re.search(r"/b\d+\.0\b", x))
            seen["idle 7 ms"] += "idle:7000" in t
            seen["two shorts"] += any(p.startswith("short") and q.startswith("short") for p, q in zip(t, t[1:]))
        for ln in a[:12]:
            row, pw, res, plan, cols, inf = run(proto, ln)
            eq(fails(cols), [], f"{ln}: {[cols[c][1][:1] for c in fails(cols)]}")
            true(res["peer"]["done"] is True, ln)
    true(all(v >= 2 for v in seen.values()), f"the new forms in 60 lines: {seen}")
    raises(lambda: d3randrows.rows("7", "swim", 1, gen=3), "an unknown generator")


@test
def t_random_rows_pass_on_the_reference_device():
    n = 0
    for proto in ("swim", "am230x"):
        for ln in d3randrows.rows(SAMPLE_SEED, proto, SAMPLE_N):
            row, pw, res, plan, cols, inf = run(proto, ln)
            eq(fails(cols), [], f"{ln}: {[cols[c][1][:1] for c in fails(cols)]}")
            true(res["peer"]["done"] is True, ln)
            n += 1
    eq(n, 2 * SAMPLE_N, "rows run")


@test
def t_random_rows_are_red_on_a_silent_chip():
    n = 0
    for proto in ("swim", "am230x"):
        spec, synth, jm = MODS[proto]
        for ln in d3randrows.rows(SAMPLE_SEED, proto, 12):
            n += 1
            row = spec.parse_row(ln)
            pw, res, plan = synth.silent(row)
            f = fails(jm.judge(pw, row, res, plan, None)[0])
            act = proto == "am230x" or any(s["op"] == "ent" and s["v"] == "ok" for s in row["steps"])
            true(("seq" in f) == act and "rc" not in f, f"{ln}: {f}")
    eq(n, 24, "rows run")


def main():
    npass = nfail = 0
    for fn in RESULTS:
        try:
            fn()
            print(f"PASS {fn.__name__}")
            npass += 1
        except Exception as e:  # noqa: BLE001 - every failure is reported and counted
            print(f"FAIL {fn.__name__}: {type(e).__name__}: {e}".replace(REPO, ".")[:700])
            tb = traceback.format_exc().strip().splitlines()
            print("     " + " | ".join(tb[-3:]).replace(REPO, ".")[:400])
            nfail += 1
    print(f"TD-D3-OFFLINE SUMMARY pass={npass} fail={nfail}")
    return 0 if nfail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
