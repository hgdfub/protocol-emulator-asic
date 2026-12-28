#!/usr/bin/env python3
"""W7-A1c offline tests of the G-C tools at the run's clock (role 乙; docs/plans/w7-a1c/README.md; ruling W7-28, isa
10.7.1 at w7 396bf117: the G-C host at D = 8, SCK = f_clk/D, G = 12 cycles): host waits in chip cycles, the START
action-cycle estimate with T = the clock period, the late rows of W7-A2 README §6 at T = 20 ns and at 25 ns with the
t_CSH = 4 T frame, and their verdict at the run's T. Expected values written here from those lines.
One PASS/FAIL line per test, then "GC-PERIOD SUMMARY pass=N fail=M"; exit 1 on any failure. Every loop is bounded.
  GC_IMPL=DIR    import gcplan and marglate from DIR (default: the gc directory)
  HOST_IMPL=DIR  import delays from DIR (default test/host)
Run locally only through tools/hostguard/hostguard.sh."""
import json
import os
import sys
import tempfile
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
GC = os.path.dirname(HERE)
REPO = os.path.abspath(os.path.join(GC, "..", "..", "..", ".."))
sys.path.insert(0, os.path.abspath(os.environ.get("GC_IMPL", GC)))
sys.path.insert(1, os.path.abspath(os.environ.get("HOST_IMPL", os.path.join(REPO, "test", "host"))))
RESULTS = []
SEED20 = 20261207        # the first seed from 20261206 up that every host row accepts at T = 20 ns (W7-A1c README)


def test(fn):
    RESULTS.append(fn)
    return fn


def eq(got, want, what=""):
    if got != want:
        raise AssertionError(f"{what}: got {got!r}, expected {want!r}")


@test
def host_waits_in_chip_cycles():
    """with the host's T equal to the clock period, n chip cycles are n host steps (W7-A2's host: 25 ns steps, so
    100 cycles at 20 ns were 80 steps)"""
    import gcplan
    eq(gcplan.host_steps(100, 20000, 20000), 100, "p20")
    eq(gcplan.host_steps(100, 25000, 25000), 100, "p25")
    eq(gcplan.host_steps(100, 20000, 25000), 80, "p20 cycles in 25 ns steps")
    eq(gcplan.host_steps(1, 20000, 25000), 1, "rounded up")


@test
def start_cycle_at_the_clock():
    """a START frame (24 bits) from cycle 100 on a 20 ns clock with a 20 ns host, d_sck 17.5 ns: last rise
    (8 + 23 * 8) * 20 ns = 3840 ns after the fall, at the pad 3857.5 ns; 2000 + 3857.5 = 5857.5 ns -> cycle 293
    (ceil) + 2 = 295, the same cycle count as at 25 ns"""
    import gcplan
    eq(gcplan.start_cycle(100, 24, 17500, 20000, t_host_ps=20000), 295)
    eq(gcplan.start_cycle(100, 24, 17500, 25000, t_host_ps=25000), 295)


@test
def late_rows_at_p20():
    """W7-A2 README §6 at T = 20 ns, seed 20261207 (d_sck 15.1 ns): late_in L = d_sck + 2 T + 20 - 1 = 74.1 ns,
    late_out L = d_sck + 3 T + 20 + 1 = 96.1 ns, as the 'early' sampler with offset 8 T + L; late_out keeps CS_n low
    to 5 T (its last sample at 96.1 ns is after 4 T), late_in has t_CSH = 4 T"""
    import delays
    import marglate
    delays.use_period(20000)
    try:
        d = delays.draw(SEED20)
        for name, L, csh in (("late_in", 74100, 4), ("late_out", 96100, 5)):
            p = marglate.params(name, d)
            eq((p["sample"], p["sample_offset_ps"], p["t_io_ps"], p["t_ps"]), ("early", 8 * 20000 + L, 20000, 20000),
               name)
            ev = delays.frame_events(16, p["sample"], p["sample_offset_ps"])
            last = (8 + 8 * 15) * 20000
            eq([t for t, k, v, _ in ev if k == "cs" and v == 1], [last + csh * 20000], name + " CS_n rise")
    finally:
        delays.use_period(25000)


@test
def late_rows_at_p25_with_the_g12_frame():
    """at 25 ns, seed 20261206: late_in 86.5 ns (t_CSH 4 T = 100 ns), late_out 113.5 ns accepted with t_CSH 5 T =
    125 ns (the W7-A2 frame); W7-A2's guard 'L >= t_CSH' would refuse late_out once t_CSH is 4 T"""
    import delays
    import marglate
    delays.use_period(25000)
    d = delays.draw(20261206)
    for name, L, csh in (("late_in", 86500, 4), ("late_out", 113500, 5)):
        p = marglate.params(name, d)
        eq(p["sample_offset_ps"], 8 * 25000 + L, name)
        ev = delays.frame_events(16, p["sample"], p["sample_offset_ps"])
        eq([t for t, k, v, _ in ev if k == "cs" and v == 1], [(8 + 8 * 15 + csh) * 25000], name + " CS_n rise")


def late_files(T, seed, clk=None):
    import delays
    import marglate
    delays.use_period(T)
    try:
        d = delays.draw(seed)
        return {k: {"setting": k, "layer": "on", "seed": seed, "complete": True, "params": marglate.params(k, d),
                    "applied": {"clk_ps": clk or T},
                    "tests": {n: {"pass": k == "late_in", "reason": ""} for n in ("a", "b")}}
                for k in marglate.NAMES}
    finally:
        delays.use_period(25000)


def late_verdict(files):
    import marglate
    d = tempfile.mkdtemp(prefix="gclate-a1c.")
    h0 = os.path.join(d, "H0.txt")
    with open(h0, "w") as f:
        f.write("a\nb\n")
    paths = {}
    for k, r in files.items():
        paths[k] = os.path.join(d, k + ".json")
        with open(paths[k], "w") as f:
            json.dump(r, f)
    return marglate.verdict(h0, paths)


@test
def late_verdict_at_the_run_clock():
    ok, line = late_verdict(late_files(20000, SEED20))
    eq(ok, True, line)
    if "T_ns=20.0" not in line:
        raise AssertionError(f"T not named: {line}")
    ok, line = late_verdict(late_files(25000, 20261206))
    eq(ok, True, line)
    ok, line = late_verdict(late_files(25000, 20261206, clk=20000))
    eq(ok, False, "25 ns rows on a 20 ns clock: " + line)


def main():
    npass = nfail = 0
    for fn in RESULTS:
        try:
            fn()
            print(f"PASS {fn.__name__}")
            npass += 1
        except Exception:  # noqa: BLE001 - every failure is reported
            print(f"FAIL {fn.__name__}\n{traceback.format_exc(limit=2)}")
            nfail += 1
    print(f"GC-PERIOD SUMMARY pass={npass} fail={nfail}")
    return 1 if nfail else 0


if __name__ == "__main__":
    sys.exit(main())
