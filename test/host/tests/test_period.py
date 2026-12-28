#!/usr/bin/env python3
"""W7-A1c offline tests (role 乙; docs/plans/w7-a1c/README.md): the cocotb host runs its link at the run's chip clock
(ruling W7-28; isa 10.7.1 at w7 396bf117: the G-C host at D = 8, SCK = f_clk/D, G = t_CSH + t_CSW = 12 cycles,
isa:9484-9489, :9507; A.2.2 table with a 50 MHz and a 40 MHz column, isa:10067-10077; A.2.4, isa:10121-10135).
Expected values are written here from those lines, not taken from the implementation.

  delays   T = the run's clock period (20 ns or 25 ns); the per-seed draw and the A.2.4 settings at that T
           (bad_setup t_io = (D - 2) T + 10 ns, bad_early 2 T - 10 ns after the preceding rise); the A.2.2 frame at
           the minimum CS_n timing: t_CSS = 8 T, rises 8 T apart, t_CSH = 4 T with SCK low at the CS_n rise,
           t_CSW = 8 T, and the next frame's CS_n fall at the end of t_CSW (G = 12 T, a k-byte frame every
           64 k + 12 cycles); a period other than 20 / 25 ns, or a host whose T is not the measured clock, refused
  hostcal  'refuse T != the run's clock period' (the clock the bench measured in the simulation), D_spi != 8,
           the A.2.4 delays at that T, the measured SCK period (8 T) and frame gap (12 T)
One PASS/FAIL line per test, then "HOST-A1C SUMMARY pass=N fail=M"; exit 1 on any failure. Every loop is bounded.
  HOST_IMPL=DIR   import delays and hostcal from DIR (default test/host)
Run locally only through tools/hostguard/hostguard.sh."""
import contextlib
import io
import json
import os
import sys
import tempfile
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.environ.get("HOST_IMPL", os.path.dirname(HERE))))
import delays  # noqa: E402
import hostcal  # noqa: E402

SEED = 20261206
H0 = ["status_byte", "refused_busy", "design_id"]
CHIP = {"design_id": "0x25F40EC8", "view": "docs/plans/w6-f3pre/P/protoemu_chip.v",
        "view_sha256": "748143bac9a76057481cc7e4c78d000dc291d865780a8805a327e05bba135622"}
RESULTS = []


def test(fn):
    RESULTS.append(fn)
    return fn


def eq(got, want, what=""):
    if got != want:
        raise AssertionError(f"{what}: got {got!r}, expected {want!r}")


def at(t_ps):
    delays.use_period(t_ps)
    return t_ps


# ---------------------------------------------------------------- delays at the run's clock
@test
def use_period_accepts_the_two_clocks_only():
    """A.2.2 has a 50 MHz (T = 20 ns) and a 40 MHz (T = 25 ns) column; any other period, or a non-integer, is refused"""
    for t in (20000, 25000):
        at(t)
        eq(delays.T_PS, t, "T_PS after use_period")
    for bad in (22000, 0, -20000, "20000", 20000.0, True, None):
        try:
            delays.use_period(bad)
        except (ValueError, TypeError):
            continue
        raise AssertionError(f"period {bad!r} accepted")
    at(25000)


@test
def p20_draw_and_settings():
    """at T = 20 ns: delays 10-20 ns, |SCK - MOSI| <= 5 ns, phase in [0, T); no pad edge within 0.2 ns of a rising
    clock edge (T/2 + k T) and no sample within 0.2 ns of a MISO change (T/2 + t_io + k T); good t_io 20 ns, edge
    sampler; bad_setup t_io = 6 T + 10 ns = 130 ns; bad_early 2 T - 10 ns = 30 ns after the preceding rise; t_ps 20000"""
    T = at(20000)
    want = {"good": (20000, "edge", 0), "bad_setup": (130000, "edge", 0), "bad_early": (20000, "early", 30000)}
    n = 0
    for seed in range(300):
        d = delays.draw(seed)
        n += 1
        for k in ("d_sck_ps", "d_cs_ps", "d_mosi_ps"):
            if not 10000 <= d[k] <= 20000:
                raise AssertionError(f"seed {seed}: {k} = {d[k]}")
            r = (d["phase_ps"] + d[k] - T // 2) % T
            if min(r, T - r) < 200:
                raise AssertionError(f"seed {seed}: {k} edge {r} ps from a rising clock edge at T = 20 ns")
        if abs(d["d_sck_ps"] - d["d_mosi_ps"]) > 5000 or not 0 <= d["phase_ps"] < T:
            raise AssertionError(f"seed {seed}: {d}")
        for st, w in want.items():
            p = delays.params(st, d, "on")
            eq((p["t_io_ps"], p["sample"], p["sample_offset_ps"]), w, f"seed {seed} {st}")
            eq((p["t_ps"], p["d_spi"]), (20000, 8), f"seed {seed} {st} T, D_spi")
            r = (d["phase_ps"] + p["sample_offset_ps"] - (T // 2 + p["t_io_ps"])) % T
            if min(r, T - r) < 200:
                raise AssertionError(f"seed {seed} {st}: sample {r} ps from a MISO change at T = 20 ns")
        eq(delays.draw(seed), d, f"seed {seed} reproducible")
    at(25000)


@test
def p25_draw_unchanged():
    """at T = 25 ns the draw of seed 20261206 is the W7-P1 one (d_sck 17.5, d_cs 10.6, d_mosi 14.7, phase 18.5 ns)
    and the A.2.4 settings are those of the 40 MHz runs (bad_setup 160 ns, bad_early 40 ns)"""
    at(25000)
    d = delays.draw(SEED)
    eq(d, {"d_sck_ps": 17500, "d_cs_ps": 10600, "d_mosi_ps": 14700, "phase_ps": 18500}, "draw")
    eq(delays.params("bad_setup", d, "on")["t_io_ps"], 160000, "bad_setup")
    eq(delays.params("bad_early", d, "on")["sample_offset_ps"], 40000, "bad_early")
    eq(delays.params("good", d, "on")["t_ps"], 25000, "T")


def frame_checks(T, nbits):
    ev = delays.frame_events(nbits, "edge", 0)
    rises = [t for t, k, v, _ in ev if k == "sck" and v == 1]
    falls = [t for t, k, v, _ in ev if k == "sck" and v == 0]
    cs = [(t, v) for t, k, v, _ in ev if k == "cs"]
    end = [t for t, k, _, _ in ev if k == "end"]
    last = (8 + 8 * (nbits - 1)) * T
    eq(rises, [(8 + 8 * r) * T for r in range(nbits)], f"T={T} rises (t_CSS = 8 T, D = 8)")
    eq(falls[:-1], [(12 + 8 * r) * T for r in range(nbits - 1)], f"T={T} SCK falls (50 % duty)")
    if not (last + 2 * T <= falls[-1] < last + 4 * T):
        raise AssertionError(f"T={T}: last SCK fall at {falls[-1] - last} ps after the last rise: high >= 2 T and "
                             f"low before the CS_n rise at 4 T")
    eq(cs, [(0, 0), (last + 4 * T, 1)], f"T={T} CS_n (t_CSH = 4 T)")
    eq(end, [last + 12 * T], f"T={T} end of t_CSW (G = t_CSH + t_CSW = 12 T)")
    return ev, end[0]


@test
def frame_at_minimum_cs_timing():
    """isa 10.7.1: the G-C host runs consecutive frames at the minimum CS_n timing, G = t_CSH + t_CSW = 12 cycles
    (A.2.2: t_CSH >= 4 T with SCK low at the CS_n edge, t_CSW >= 8 T); a k-byte frame spans 64 k cycles from the CS_n
    fall to its last SCK edge, so a frame of k bytes starts every 64 k + 12 cycles"""
    for T in (20000, 25000):
        at(T)
        for nbytes in (2, 18):
            _, end = frame_checks(T, 8 * nbytes)
            eq(end, (64 * nbytes + 12) * T, f"T={T} {nbytes}-byte frame period")
    at(25000)


@test
def next_frame_starts_at_the_end_of_t_csw():
    """the host's next CS_n fall is the first host grid point (phase + k T) at or after now: a frame that starts
    when the previous one ends (on the grid) starts at once, so back-to-back frames are G = 12 T apart"""
    for T in (20000, 25000):
        at(T)
        ph = 7300
        eq(delays.next_start(ph + 40 * T, ph), ph + 40 * T, f"T={T} on the grid")
        eq(delays.next_start(ph + 40 * T + 1, ph), ph + 41 * T, f"T={T} 1 ps after")
        eq(delays.next_start(ph + 40 * T - 1, ph), ph + 40 * T, f"T={T} 1 ps before")
        _, end = frame_checks(T, 16)
        t0 = delays.next_start(5 * T + ph, ph)
        eq(delays.next_start(t0 + end, ph) - t0, (64 * 2 + 12) * T, f"T={T} NOP frame to NOP frame")
    at(25000)


@test
def late_sampler_keeps_cs_low_until_its_last_sample():
    """a host does not release CS_n before its last sample: a sampler later than 4 T after the last rise stretches
    t_CSH to the first host step after that sample (SCK still falls before the CS_n rise); earlier samplers keep
    t_CSH = 4 T"""
    for T in (20000, 25000):
        at(T)
        for late, csh in ((4 * T - 1000, 4), (4 * T + 1000, 5), (5 * T - 1500, 5)):
            ev = delays.frame_events(16, "early", 8 * T + late)
            last = (8 + 8 * 15) * T
            smp = [t for t, k, _, _ in ev if k == "sample"]
            cs_up = [t for t, k, v, _ in ev if k == "cs" and v == 1]
            falls = [t for t, k, v, _ in ev if k == "sck" and v == 0]
            eq(smp[-1], last + late, f"T={T} L={late} last sample")
            eq(cs_up, [last + csh * T], f"T={T} L={late} CS_n rise")
            if not falls[-1] < cs_up[0] or not falls[-1] >= last + 2 * T:
                raise AssertionError(f"T={T} L={late}: last SCK fall {falls[-1] - last} ps after the last rise")
    at(25000)


@test
def host_period_must_be_the_measured_clock():
    """the host refuses parameters whose T is not the chip clock the bench measured (and D_spi != 8)"""
    at(20000)
    p = delays.params("good", delays.draw(SEED), "on")
    delays.check_period(p, 20000)
    for clk, q in ((25000, p), (20000, dict(p, t_ps=25000)), (20000, dict(p, d_spi=10)), (22000, dict(p, t_ps=22000))):
        try:
            delays.check_period(q, clk)
        except ValueError:
            continue
        raise AssertionError(f"host T={q['t_ps']} D={q['d_spi']} accepted on a {clk} ps clock")
    at(25000)


# ---------------------------------------------------------------- hostcal at the run's clock
def applied(st, p, T):
    """what the in-simulation measurement reports when the bench applies A.2.4 at T (written here from the table):
    the chip clock period T, the SCK period 8 T, the frame gap (last SCK rise to the next CS_n fall, host side) 12 T"""
    off = -p["d_sck_ps"] if st != "bad_early" else (2 * T - 10000) - 8 * T - p["d_sck_ps"]
    return {"d_cs_fall": p["d_cs_ps"], "d_cs_rise": p["d_cs_ps"], "d_sck_rise": p["d_sck_ps"],
            "d_sck_fall": p["d_sck_ps"], "d_mosi_rise": p["d_mosi_ps"], "d_mosi_fall": p["d_mosi_ps"],
            "t_io": p["t_io_ps"], "sample_minus_pad_rise_ps": [off] * 16,
            "clk_ps": T, "sck_period_ps": 8 * T, "gap_ps": 12 * T}


def run_set(clk, host_t=None, fails=None, edit=None):
    """a result set of a run on a clk ps clock whose host ran at host_t (default clk); edit(files) changes it"""
    host_t = host_t or clk
    at(host_t)
    files = {}
    for st in ("good", "bad_setup", "bad_early"):
        p = delays.params(st, delays.draw(SEED), "on")
        a = applied(st, p, host_t)
        a["clk_ps"] = clk
        out = (fails or {"good": {}, "bad_setup": {"status_byte": False}, "bad_early": {"design_id": False}})[st]
        files[st] = {"setting": st, "layer": "on", "seed": SEED, "params": p, "complete": True, "chip": dict(CHIP),
                     "applied": a, "tests": {t: {"pass": out.get(t, True), "reason": ""} for t in H0}}
    at(25000)
    if edit:
        edit(files)
    with tempfile.TemporaryDirectory() as td:
        h0 = os.path.join(td, "H0.txt")
        with open(h0, "w") as f:
            f.write("\n".join(H0) + "\n")
        args = ["--h0", h0]
        for st, obj in files.items():
            pth = os.path.join(td, st + ".json")
            with open(pth, "w") as f:
                json.dump(obj, f)
            args.append(f"{st}={pth}")
        out = io.StringIO()
        try:
            with contextlib.redirect_stdout(out):
                rc = hostcal.main(args)
        except Exception as e:  # noqa: BLE001 - a crash is a failure of the check, reported by the caller
            return None, f"crash {type(e).__name__}: {e}"
    return rc, out.getvalue()


def must_ok(what, rc, out):
    if rc != 0 or "verdict=OK" not in out:
        raise AssertionError(f"{what}: rc={rc} {out.strip()[:400]!r}")


def must_fail(what, rc, out, words=()):
    lines = [l for l in out.splitlines() if l.startswith("HOSTCAL SUMMARY")]
    if rc != 1 or len(lines) != 1 or "verdict=FAIL" not in lines[0]:
        raise AssertionError(f"{what}: rc={rc} {out.strip()[:400]!r}")
    for w in words:
        if w not in lines[0]:
            raise AssertionError(f"{what}: {w!r} not named in {lines[0][:400]!r}")


@test
def hostcal_p20_run_with_p20_host_ok():
    """a run on a 20 ns clock whose host ran at T = 20 ns (bad_setup 130 ns, bad_early 30 ns): OK, and the summary
    line names the clock"""
    rc, out = run_set(20000)
    must_ok("p20 host on a p20 run", rc, out)
    if "T_ns=20.0" not in out:
        raise AssertionError(f"the clock is not in the summary line: {out.strip()[:300]!r}")


@test
def hostcal_p25_run_with_p25_host_ok():
    rc, out = run_set(25000)
    must_ok("p25 host on a p25 run", rc, out)
    if "T_ns=25.0" not in out:
        raise AssertionError(f"the clock is not in the summary line: {out.strip()[:300]!r}")


@test
def hostcal_p25_host_on_a_p20_run_fails():
    """the W7-28 defect: the host clocked host_if at T = 25 ns on a run whose chip clock is 20 ns: FAIL naming T"""
    rc, out = run_set(20000, host_t=25000)
    must_fail("T = 25 ns host on a p20 run", rc, out, words=("t_ps=25000", "clock 20000"))


@test
def hostcal_p20_host_on_a_p25_run_fails():
    rc, out = run_set(25000, host_t=20000)
    must_fail("T = 20 ns host on a p25 run", rc, out, words=("t_ps=20000", "clock 25000"))


@test
def hostcal_clock_measurements_checked():
    """the measured clock is one of the two A.2.2 periods and the same in the three files; the measured SCK period
    is 8 T and the frame gap 12 T; each of these measurements is required"""
    def setk(st, k, v):
        def f(files):
            files[st]["applied"][k] = v
        return f

    def drop(st, k):
        def f(files):
            del files[st]["applied"][k]
        return f
    cases = [("clock 22 ns", setk("good", "clk_ps", 22000), ()),
             ("clock differs in one file", setk("bad_early", "clk_ps", 25000), ()),
             ("SCK period 10 T (D_spi = 10)", setk("good", "sck_period_ps", 200000), ("sck_period",)),
             ("frame gap 13 T", setk("bad_setup", "gap_ps", 13 * 20000), ("gap",)),
             ("frame gap 14 T (the W7-A2 host)", setk("good", "gap_ps", 14 * 20000), ("gap",)),
             ("no clock measured", drop("good", "clk_ps"), ()),
             ("no gap measured", drop("bad_early", "gap_ps"), ()),
             ("clock not an integer", setk("good", "clk_ps", "20000"), ())]
    for what, ed, words in cases:
        rc, out = run_set(20000, edit=ed)
        must_fail(what, rc, out, words)


@test
def hostcal_a24_table_at_the_run_clock():
    """bad_setup with the 40 MHz t_io (160 ns) on a p20 run, bad_early with the 40 MHz offset (40 ns), D_spi = 10:
    FAIL (the table is evaluated at the run's T)"""
    def tio(files):
        files["bad_setup"]["params"]["t_io_ps"] = 160000
        files["bad_setup"]["applied"]["t_io"] = 160000

    def early(files):
        files["bad_early"]["params"]["sample_offset_ps"] = 40000
        files["bad_early"]["applied"]["sample_minus_pad_rise_ps"] = [40000 - 8 * 20000 - 17500] * 16

    def dspi(files):
        files["good"]["params"]["d_spi"] = 10
    for what, ed in (("bad_setup 160 ns at 20 ns", tio), ("bad_early 40 ns at 20 ns", early), ("D_spi 10", dspi)):
        rc, out = run_set(20000, edit=ed)
        must_fail(what, rc, out)


# ---------------------------------------------------------------- marginal rows and hostmarg at the run's clock
@test
def marginal_rows_at_p20():
    """W7-A1 README §5.4 formulas at T = 20 ns for seed 20261207 (d_sck 15.1, d_cs 17.0 ns): tio_in
    min(5 T - d_sck, 4 T - d_cs) - 1 ns = 62.0 ns; tio_out 6 T - d_sck + 1 ns = 105.9 ns; early_in e = 5 T - d_sck -
    20 - 1 = 63.9 ns, e0 = 4 T - d_cs - 20 - 1 = 42.0 ns; early_out e = 6 T - d_sck - 20 + 1 = 85.9 ns. Seed 20261206
    at 20 ns is refused by the race guard for tio_in and early_in (a sample 0.1 ns from a MISO change)"""
    import marginal
    at(20000)
    d = delays.draw(20261207)
    eq((d["d_sck_ps"], d["d_cs_ps"]), (15100, 17000), "draw of seed 20261207 at 20 ns")
    want = {"tio_in": (62000, "edge", 0, 0), "tio_out": (105900, "edge", 0, 0),
            "early_in": (20000, "before", 63900, 42000), "early_out": (20000, "before", 85900, 0)}
    for name, w in want.items():
        p = marginal.params(name, d)
        eq((p["t_io_ps"], p["sample"], p["sample_offset_ps"], p["sample_offset0_ps"]), w, name)
        eq(p["t_ps"], 20000, name + " T")
    for name in ("tio_in", "early_in"):
        try:
            marginal.params(name, delays.draw(SEED))
        except ValueError:
            continue
        raise AssertionError(f"{name} at 20 ns with seed {SEED} accepted")
    at(25000)


def marg_files(T, seed, clk=None):
    import marginal
    at(T)
    d = delays.draw(seed)
    files = {}
    for n in marginal.NAMES:
        ok = n.endswith("_in")
        files[n] = {"setting": n, "layer": "on", "seed": seed, "params": marginal.params(n, d), "complete": True,
                    "applied": {"clk_ps": clk or T},
                    "tests": {t: {"pass": ok or t != "design_id", "reason": ""} for t in H0}}
    at(25000)
    return files


def hostmarg_run(files):
    import hostmarg
    with tempfile.TemporaryDirectory() as td:
        h0 = os.path.join(td, "H0.txt")
        with open(h0, "w") as f:
            f.write("\n".join(H0) + "\n")
        paths = {}
        for k, obj in files.items():
            paths[k] = os.path.join(td, k + ".json")
            with open(paths[k], "w") as f:
                json.dump(obj, f)
        return hostmarg.verdict(h0, paths)


@test
def hostmarg_at_the_run_clock():
    """HOSTMARG at T = 20 ns (seed 20261207): OK, the line names T; rows at 25 ns on a 20 ns measured clock, or rows
    at mixed periods: FAIL"""
    ok, line = hostmarg_run(marg_files(20000, 20261207))
    eq(ok, True, line)
    if "T_ns=20.0" not in line:
        raise AssertionError(f"T not named: {line}")
    ok, line = hostmarg_run(marg_files(25000, 20261206))
    eq(ok, True, line)
    ok, line = hostmarg_run(marg_files(25000, 20261206, clk=20000))
    eq(ok, False, "25 ns rows on a 20 ns clock: " + line)
    f = marg_files(20000, 20261207)
    f["tio_out"] = marg_files(25000, 20261207)["tio_out"]
    ok, line = hostmarg_run(f)
    eq(ok, False, "mixed periods: " + line)


def main():
    npass = nfail = 0
    for fn in RESULTS:
        try:
            fn()
            print(f"PASS {fn.__name__}")
            npass += 1
        except Exception:  # noqa: BLE001 - every failure is reported, none swallowed
            print(f"FAIL {fn.__name__}\n{traceback.format_exc(limit=2)}")
            nfail += 1
    print(f"HOST-A1C SUMMARY pass={npass} fail={nfail}")
    return 1 if nfail else 0


if __name__ == "__main__":
    sys.exit(main())
