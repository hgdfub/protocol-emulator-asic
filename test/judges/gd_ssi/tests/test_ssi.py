#!/usr/bin/env python3
"""Offline tests of the G-D SSI judge (W11-J, role 卯; docs/plans/w11/judge-ssi/PROFILE.md). Pure Python, no sigrok,
no simulator. Expected values are written here from PROFILE.md (SICK 8027422 figure 2: 25 falling and 25 rising
edges per 24-bit frame, bit k driven in [R_k, R_k + T/2), taken at F_{k+1}, DATA low after the LSB in
(F25, R25 + T/2), rise at F25 + tm with 15 us <= tm <= 25 us, idle high), with this file's own waveform builder,
not from the modules under test.
One PASS/FAIL line per test, then "SSI-OFFLINE SUMMARY pass=N fail=M impl=DIR"; exit 1 on any failure.
  SSI_IMPL=DIR  import the modules from DIR (default: test/judges/gd_ssi); tests/stubs = the red run
Run locally only through tools/hostguard/hostguard.sh python3 -I."""
import json
import os
import sys
import tempfile
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)
REPO = os.path.abspath(os.path.join(PKG, "..", "..", ".."))
IMPL = os.path.abspath(os.environ.get("SSI_IMPL", PKG))
sys.path.insert(0, IMPL)
sys.path.insert(1, os.path.join(REPO, "test", "judges"))
import vcd1  # noqa: E402  (W3, unchanged)
import ssirows  # noqa: E402
import ssicheck  # noqa: E402
import ssiplan  # noqa: E402
import ssisigrok  # noqa: E402
import ssisynth  # noqa: E402
import abdiff  # noqa: E402
import ssijudge  # noqa: E402

ROWS_JSON = os.path.join(REPO, "docs", "plans", "w11", "judge-ssi", "lists", "rows.json")
RESULTS = []
T, H = 2000, 1000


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


# ---------------------------------------------------------------- this file's own waveform builder (PROFILE §1)
def sched(first, positions, pause=26000, s=0):
    frames, f1 = [], s + first
    for _ in positions:
        F = [f1 + k * T for k in range(25)]
        R = [x + H for x in F]
        frames.append((F, R))
        f1 = R[-1] + pause
    return frames


def clock(frames, drop_pulse=None):
    ch = [(0, 1)]
    for j, (F, R) in enumerate(frames):
        for k, (f, r) in enumerate(zip(F, R)):
            if drop_pulse == (j, k):
                continue
            ch += [(f, 0), (r, 1)]
    return ch


class Data:
    def __init__(self):
        self.ch = [(0, 0)]

    def put(self, t, v):
        if self.ch[-1][1] == v:
            return
        if t <= self.ch[-1][0]:
            raise ValueError(f"builder: change at {t} not after {self.ch[-1][0]}")
        self.ch.append((t, v))


def bits(p):
    return [(p >> (23 - i)) & 1 for i in range(24)]


def data(frames, positions, s=0, up=200, tv=100, tm=20000, drop=None, bit_at=None, shift_bits=0, flip=None,
         no_low=False):
    """DATA change list: power-up rise at s + up; bit k at R_k + tv (bit_at: {(j, k): absolute time} overrides,
    k 1-based); shift_bits = 1 puts bit k at R_{k+1}; after the LSB a fall at R25 + tv (drop: {j: time});
    rise at F25 + tm (tm: int or {j: tm})"""
    d = Data()
    d.put(s + up, 1)
    for j, ((F, R), p) in enumerate(zip(frames, positions)):
        b = bits(p)
        if flip is not None and flip[0] == j:
            b[flip[1] - 1] ^= 1
        for k in range(1, 25):
            if k - shift_bits < 1:
                continue
            bk = b[k - shift_bits - 1]
            t = (bit_at or {}).get((j, k), R[k - 1] + tv)
            d.put(t, bk)
        if not no_low:
            d.put((drop or {}).get(j, R[24] + tv) if not shift_bits else R[24] + tv + 25, 0)
            tmj = tm.get(j, 20000) if isinstance(tm, dict) else tm
            d.put(F[24] + tmj, 1)
    return d.ch


def run_check(frames, positions, dch, end=None, s=0):
    clk = clock(frames)
    end = end if end is not None else frames[-1][1][-1] + 60000
    return ssicheck.check(clk, dch, end, positions, s)


GOOD = [0x5A3C96]


# ---------------------------------------------------------------- ssirows
@test
def rows_load():
    r = ssirows.load(ROWS_JSON)
    eq(sorted(r), ["SSI-01", "SSI-02", "SSI-03", "SSI-04", "SSI-05", "SSI-06", "SSI-AB-A", "SSI-AB-B"], "row ids")
    eq(r["SSI-02"]["positions"], [0x123456, 0xEDCBA9, 0x555555], "SSI-02 positions")
    eq(r["SSI-02"]["pause_ns"], 26000, "SSI-02 pause")
    eq(r["SSI-AB-B"]["first_ns"], 22000, "B first")
    eq(r["SSI-01"]["end_ns"], 129000, "end")


@test
def rows_frames():
    r = ssirows.load(ROWS_JSON)
    fr = ssirows.frames(r["SSI-02"], 1000)
    eq(len(fr), 3, "frames")
    eq(fr[0]["F"], [21000 + 2000 * k for k in range(25)], "frame 1 falls")
    eq(fr[0]["R"], [22000 + 2000 * k for k in range(25)], "frame 1 rises")
    eq(fr[1]["F"][0], 70000 + 26000, "frame 2 F1 = R25 + Tp")
    eq(fr[2]["F"][0], 96000 + 49000 + 26000, "frame 3 F1")


@test
def rows_clock_and_words():
    r = ssirows.load(ROWS_JSON)
    ch = ssirows.clock_changes(r["SSI-01"], 0)
    eq(ch[0], (0, 1), "idle high at 0")
    eq(len(ch), 51, "1 + 50 edges")
    eq(ch[1], (20000, 0), "F1")
    eq(ch[-1], (69000, 1), "R25")
    eq(ssirows.expected_words(r["SSI-01"]), [0x15A3C96], "word with the idle bit first")
    eq(ssirows.expected_words(r["SSI-06"]), [0x1FFFFFF], "all one")


@test
def rows_validation():
    base = {"what": "x", "positions": ["5A3C96", "000001"], "first_ns": 20000, "pause_ns": 26000, "end_ns": 200000}
    ok = dict(base)
    ssirows.validate_row("X", ok)
    raises(lambda: ssirows.validate_row("X", dict(base, pause_ns=25000)), what="pause below 26 us")
    raises(lambda: ssirows.validate_row("X", dict(base, positions=["1000000"])), what="position over 24 bits")
    raises(lambda: ssirows.validate_row("X", dict(base, end_ns=150000)), what="end before R25 + 30 us")
    raises(lambda: ssirows.validate_row("X", dict(base, first_ns=1000)), what="first F1 within one period of S")


# ---------------------------------------------------------------- ssicheck: green cases
def green(name, frames, positions, dch, **kw):
    r = run_check(frames, positions, dch, **kw)
    eq(r["findings"], [], name)
    return r


@test
def check_good_single():
    fr = sched(20000, GOOD)
    r = green("good single", fr, GOOD, data(fr, GOOD))
    eq(r["T"], 2000, "nominal clock")
    eq([f["F1"] for f in r["frames"]], [20000], "frame start")
    eq([f["value"] for f in r["frames"]], [0x5A3C96], "value")
    eq([f["tm"] for f in r["frames"]], [20000], "tm")


@test
def check_good_variants():
    for p in ([0x800000], [0x000000], [0xFFFFFF], [0x7FFFFF], [0x123456, 0xEDCBA9, 0x555555]):
        fr = sched(20000, p)
        green(f"good {p}", fr, p, data(fr, p))


@test
def check_tv_edge_green():
    fr = sched(20000, GOOD)
    green("tv = T/2 - 25 ns", fr, GOOD, data(fr, GOOD, tv=975))
    green("tv = 0", fr, GOOD, data(fr, GOOD, tv=0, up=200))


@test
def check_tm_edges_green():
    fr = sched(20000, GOOD)
    green("tm 15 us", fr, GOOD, data(fr, GOOD, tm=15000))
    green("tm 25 us", fr, GOOD, data(fr, GOOD, tm=25000))


@test
def check_drop_window_green():
    p = [0xEDCBA9]                       # LSB 1: the fall after the LSB is visible
    fr = sched(20000, p)
    F, R = fr[0]
    green("drop F25 + 25", fr, p, data(fr, p, drop={0: F[24] + 25}))
    green("drop R25 + T/2 - 25", fr, p, data(fr, p, drop={0: R[24] + 975}))


# ---------------------------------------------------------------- ssicheck: red cases (each at its threshold)
def red(name, frames, positions, dch, **kw):
    r = run_check(frames, positions, dch, **kw)
    truthy(r["findings"], name)
    return r


@test
def check_tv_late_red():
    fr = sched(20000, GOOD)
    F, R = fr[0]
    k = next(k for k in range(2, 24) if bits(GOOD[0])[k - 1] != bits(GOOD[0])[k - 2])   # a bit with a change
    red("DATA change half a period late", fr, GOOD, data(fr, GOOD, bit_at={(0, k): R[k - 1] + 1000}))
    red("DATA change before its rising edge", fr, GOOD, data(fr, GOOD, bit_at={(0, k): R[k - 1] - 25}))


@test
def check_msb_second_edge_red():
    fr = sched(20000, GOOD)
    red("MSB at the second rising edge", fr, GOOD, data(fr, GOOD, shift_bits=1))


@test
def check_tm_red():
    fr = sched(20000, GOOD)
    for tm in (14000, 26000, 14975, 25025):
        red(f"tm {tm}", fr, GOOD, data(fr, GOOD, tm=tm))


@test
def check_bit_flip_red():
    fr = sched(20000, GOOD)
    r = red("bit 12 flipped", fr, GOOD, data(fr, GOOD, flip=(0, 12)))
    eq(r["frames"][0]["value"], 0x5A3C96 ^ (1 << 12), "decoded value")


@test
def check_clock_missing_red():
    fr = sched(20000, GOOD)
    clk = clock(fr, drop_pulse=(0, 12))
    r = ssicheck.check(clk, data(fr, GOOD), fr[-1][1][-1] + 60000, GOOD, 0)
    truthy(r["findings"], "one clock missing")


@test
def check_latch_change_red():
    fr = sched(20000, GOOD)
    F, R = fr[0]
    dch = data(fr, GOOD)
    dch = sorted(dch + [(F[0] + 200, 0), (F[0] + 400, 1)])
    red("DATA change between F1 and R1", fr, GOOD, dch)


@test
def check_idle_glitch_red():
    p = [0x123456, 0x654321]
    fr = sched(20000, p)
    dch = data(fr, p)
    up0 = fr[0][0][24] + 20000
    red("glitch between frames", fr, p, sorted(dch + [(up0 + 2000, 0), (up0 + 2500, 1)]))
    end = fr[-1][1][-1] + 60000
    red("glitch after the last frame", fr, p, sorted(dch + [(end - 10000, 0), (end - 9000, 1)]), end=end)


@test
def check_double_change_red():
    fr = sched(20000, GOOD)
    F, R = fr[0]
    b = bits(GOOD[0])
    k = next(k for k in range(2, 24) if b[k - 1] == b[k - 2])                # a bit without a change
    lvl = b[k - 1]
    dch = sorted(data(fr, GOOD) + [(R[k - 1] + 100, 1 - lvl), (R[k - 1] + 200, lvl)])
    red("two changes in one bit window", fr, GOOD, dch)


@test
def check_low_at_f1_red():
    fr = sched(20000, GOOD)
    dch = [c for c in data(fr, GOOD) if c[0] != 200]          # no power-up rise: DATA 0 at F1
    d = Data()
    for t, v in dch:
        d.put(t, v) if t else None
    red("DATA low at F1", fr, GOOD, d.ch)


@test
def check_drop_window_red():
    p = [0xEDCBA9]
    fr = sched(20000, p)
    F, R = fr[0]
    red("drop at F25", fr, p, data(fr, p, drop={0: F[24]}))
    red("drop at R25 + T/2", fr, p, data(fr, p, drop={0: R[24] + 1000}))


@test
def check_no_low_red():
    p = [0xFFFFFF]
    fr = sched(20000, p)
    red("DATA never low after the LSB (silent stub, all-one row)", fr, p, data(fr, p, no_low=True))


@test
def check_power_up_twice_red():
    fr = sched(20000, GOOD)
    dch = data(fr, GOOD)
    dch = sorted(dch + [(1000, 0), (1200, 1)])
    red("two power-up rises", fr, GOOD, dch)


@test
def check_power_up_before_s_green():
    """PROFILE r2 P15: the bench start mark S (gcrtl s_r) lies after the chip's START, so DATA may take its idle
    level before S; only one change, 0 -> 1, between edge 0 and the first F1"""
    fr = sched(20000, GOOD, s=5000)
    green("power-up rise 1000 ns before S", fr, GOOD, data(fr, GOOD, s=5000, up=-1000), s=5000)
    green("power-up rise at 25 ns", fr, GOOD, data(fr, GOOD, s=5000, up=-4975), s=5000)
    dch = sorted(data(fr, GOOD, s=5000, up=-1000) + [(4500, 0), (4700, 1)])
    red("rise, fall, rise before S", fr, GOOD, dch, s=5000)


@test
def check_frame_count_red():
    p = [0x5A3C96, 0x000001]
    fr = sched(20000, p[:1])
    r = ssicheck.check(clock(fr), data(fr, p[:1]), fr[-1][1][-1] + 60000, p, 0)
    truthy(r["findings"], "two positions, one frame")


# ---------------------------------------------------------------- ssisynth (calibration catalogue) agrees
@test
def synth_catalogue():
    names = ssisynth.names()
    for need in ("good-single", "good-b2b", "tv-late", "tv-975", "msb-second", "tm-14", "tm-26", "tm-15", "tm-25",
                 "bit-flip", "clock-missing"):
        truthy(need in names, f"catalogue case {need}")
    for n in names:
        c = ssisynth.build(n)
        r = ssicheck.check(c["clk"], c["data"], c["end"], c["positions"], c["s_ns"])
        got = "red" if r["findings"] else "green"
        eq(got, c["want"], f"catalogue {n}")


@test
def synth_vcd_text():
    c = ssisynth.build("good-single")
    w = vcd1.parse_text(ssisynth.vcd_text(c))
    eq(sorted(w.names()), ["ssi_clk", "ssi_data"], "judge view names")
    eq(w.changes("ssi_clk"), c["clk"], "clock round trip")
    eq(w.end_time, c["end"], "end")


# ---------------------------------------------------------------- sigrok wrapper (pure part)
@test
def sigrok_pd_and_judge():
    eq(ssisigrok.PD, "spi:clk=ssi_clk:miso=ssi_data:cpol=1:cpha=0:bitorder=msb-first:wordsize=25", "decoder string")
    eq(ssisigrok.judge([(20000, 69000, "spi", "miso-data", "15A3C96")], [0x15A3C96]), [], "one word")
    truthy(ssisigrok.judge([(20000, 69000, "spi", "miso-data", "15A3C97")], [0x15A3C96]), "wrong word")
    truthy(ssisigrok.judge([], [0x15A3C96]), "missing word")
    truthy(ssisigrok.judge([(20000, 69000, "spi", "miso-data", "15A3C96"), (5, 5, "spi", "warning", "x")], [0x15A3C96]),
           "warning row")


# ---------------------------------------------------------------- plan schema (PROFILE §5)
def plan(**kw):
    p = {"schema": "gd-ssi-plan/1", "row": "SSI-01", "clk": 25, "words": [0x1234, 0x0000],
         "cfg_bursts": [[0x10, [0xFF00]]], "chip_cfg": [[0x01, [0x0020]]], "regs": [[1, 5]],
         "prefill": [0x5A3C, 0x0096], "pushes": [[100, [1, 2]], [900, [3]]], "reads": [[0x01, 1]]}
    p.update(kw)
    return p


@test
def plan_validation():
    eq(ssiplan.validate(plan(), "SSI-01"), [], "good plan")
    eq(ssiplan.validate(plan(note="x", chip_cfg=[]), "SSI-01"), [], "note, empty chip_cfg")
    for what, p in (("extra key", plan(extra=1)), ("row mismatch", plan(row="SSI-02")), ("clk", plan(clk=20)),
                    ("schema", plan(schema="x")), ("no words", plan(words=[])), ("257 words", plan(words=[0] * 257)),
                    ("word range", plan(words=[0x10000])),
                    ("OSEL_UO_A", plan(chip_cfg=[[0x00, [0x0001]]])),
                    ("OSEL_UO_B trace field", plan(chip_cfg=[[0x01, [0x0021]]])),
                    ("OSEL_UIO_A", plan(chip_cfg=[[0x03, [0x0001]]])),
                    ("burst reaching 0x02", plan(chip_cfg=[[0x01, [0x0020, 0x0001]]])),
                    ("prefill 9", plan(prefill=[0] * 9)), ("push 9 words", plan(pushes=[[10, [0] * 9]])),
                    ("pushes not ascending", plan(pushes=[[900, [1]], [100, [2]]])),
                    ("negative push", plan(pushes=[[-1, [1]]])), ("bad read", plan(reads=[[0x01]]))):
        truthy(ssiplan.validate(p, "SSI-01"), what)


# ---------------------------------------------------------------- A/B stimulus diff (receipt rule (2))
def pinlog(clk_changes_ns, off=10, end=6000, extra=None):
    """a calplan.read_pinlog dict: sample n = cycle n + off; ui bit 0 = CLOCK, everything else constant"""
    rows = []
    ui = {}
    for t, v in clk_changes_ns:
        n = t // 25 - off if t else 0
        ui[n] = v
    for n, v in (extra or {}).items():
        ui[n] = ui.get(n, 1) | v
    lvl = None
    for n in sorted(ui):
        val = ui[n]
        if val != lvl:
            rows.append((n, [val, 0, 0, 0, 0, 1]))
            lvl = val
    return {"rows": rows, "end": end, "meta": {"off": off, "s_r": 100}, "start": 100 - off}


@test
def ab_stimdiff():
    r = ssirows.load(ROWS_JSON)
    a_ch = ssirows.clock_changes(r["SSI-AB-A"], 2500)
    b_ch = ssirows.clock_changes(r["SSI-AB-B"], 2500)
    res = abdiff.stimdiff(pinlog(a_ch), pinlog(b_ch), a_ch, b_ch, r["SSI-AB-A"], r["SSI-AB-B"])
    eq(res["declared"], True, f"declared pair: {res.get('lines')}")
    other = abdiff.stimdiff(pinlog(a_ch), pinlog(b_ch, extra={300: 0b10}), a_ch, b_ch, r["SSI-AB-A"], r["SSI-AB-B"])
    eq(other["declared"], False, "another input differs too")
    raises(lambda: abdiff.declared_shift(r["SSI-AB-A"], r["SSI-02"]), what="rows differ in more than the first F1")
    c_ch = ssirows.clock_changes(r["SSI-AB-A"], 2525)
    bad = abdiff.stimdiff(pinlog(a_ch), pinlog(c_ch), a_ch, b_ch, r["SSI-AB-A"], r["SSI-AB-B"])
    eq(bad["declared"], False, "B's clock not on its schedule")


# ---------------------------------------------------------------- verdict rule
@test
def verdict_rule():
    P, F = ("PASS", []), ("FAIL", ["x"])
    cols = {c: P for c in ("rc", "rej", "ill", "stim", "pads", "sig", "ssi", "peer")}
    eq(ssijudge.verdict(cols, "pass"), ("PASS", True, []), "all pass")
    c2 = dict(cols, ssi=F, sig=F)
    eq(ssijudge.verdict(c2, "pass"), ("FAIL", False, ["sig", "ssi"]), "fails listed")
    eq(ssijudge.verdict(c2, "red:ssi"), ("FAIL", True, ["sig", "ssi"]), "red as wanted")
    eq(ssijudge.verdict(dict(c2, rc=F), "red:ssi")[1], False, "red with rc FAIL is not as wanted")
    eq(ssijudge.verdict(dict(c2, stim=F), "red:ssi")[1], False, "red with stim FAIL is not as wanted")
    eq(ssijudge.verdict(cols, "red:ssi")[1], False, "PASS when red wanted")
    raises(lambda: ssijudge.verdict(cols, "red:nope"), what="unknown column")


def main():
    npass = nfail = 0
    for fn in RESULTS:
        try:
            fn()
            print(f"PASS {fn.__name__}")
            npass += 1
        except Exception as e:  # noqa: BLE001 - every exception is a failing test
            print(f"FAIL {fn.__name__}: {type(e).__name__}: {e}")
            tb = traceback.format_exc().strip().splitlines()
            print("    " + " | ".join(tb[-3:])[:400])
            nfail += 1
    print(f"SSI-OFFLINE SUMMARY pass={npass} fail={nfail} impl={IMPL}")
    return 1 if nfail else 0


if __name__ == "__main__":
    sys.exit(main())
