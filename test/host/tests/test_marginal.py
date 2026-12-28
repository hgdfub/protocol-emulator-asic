#!/usr/bin/env python3
"""Offline tests of the W7-A1 marginal hosts (docs/plans/w7-a1/README.md §5, committed 5a6c1f09 before any run): the
four proposed rows of README §5.4 (marginal.py), the 'before' sampler of the frame schedule (delays.frame_events),
and the verdict (hostmarg.py). The expected values are written here from README §5.2-§5.4 (not taken from
marginal.py). One PASS/FAIL line per test, then "HOSTMARG-OFFLINE SUMMARY pass=N fail=M"; exit 1 on any failure.
Every loop is bounded by a fixed count.
  HOST_IMPL=DIR   import delays, marginal and hostmarg from DIR (default test/host)
Run locally only through tools/hostguard/hostguard.sh."""
import json
import os
import sys
import tempfile
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.environ.get("HOST_IMPL", os.path.dirname(HERE))))
RESULTS = []
T = 25000
EPS = 1000


def test(fn):
    RESULTS.append(fn)
    return fn


def eq(got, want, what=""):
    if got != want:
        raise AssertionError(f"{what}: got {got!r}, expected {want!r}")


def mods():
    import delays
    import hostmarg
    import marginal
    return delays, marginal, hostmarg


SEED_D = {"d_sck_ps": 17500, "d_cs_ps": 10600, "d_mosi_ps": 14700, "phase_ps": 18500}    # seed 20261206 (P1 §4.2)


@test
def seed_20261206_rows():
    """README §5.4 table, seed 20261206: t_io 88.4 / 133.5 ns; e 86.5 / e0 68.4; e 113.5 / e0 0"""
    delays, marginal, _ = mods()
    d = delays.draw(20261206)
    eq(d, SEED_D, "the P1 draw of seed 20261206")
    want = {"tio_in": (88400, "edge", 0, 0), "tio_out": (133500, "edge", 0, 0),
            "early_in": (20000, "before", 86500, 68400), "early_out": (20000, "before", 113500, 0)}
    eq(tuple(marginal.NAMES), tuple(want), "row names")
    for name, w in want.items():
        p = marginal.params(name, d)
        eq((p["t_io_ps"], p["sample"], p["sample_offset_ps"], p["sample_offset0_ps"]), w, name)
        eq((p["d_sck_ps"], p["d_cs_ps"], p["d_mosi_ps"], p["phase_ps"], p["d_spi"], p["t_ps"], p["layer"],
            p["setting"]), (17500, 10600, 14700, 18500, 8, T, "on", name), name + " (the rest as the good host)")


@test
def formulas_over_seeds():
    """README §5.2 (a)-(c) for 300 seeds: inside rows strictly inside both bounds by EPS, outside rows past (c) by EPS"""
    delays, marginal, _ = mods()
    n = 0
    for seed in range(300):
        d = delays.draw(seed)
        a = 5 * T - d["d_sck_ps"]
        b = 4 * T - d["d_cs_ps"]
        c = 6 * T - d["d_sck_ps"]
        try:
            rows = {k: marginal.params(k, d) for k in marginal.NAMES}
        except ValueError:
            continue                 # a seed refused by the race guard (checked in its own test)
        n += 1
        eq(rows["tio_in"]["t_io_ps"], min(a, b) - EPS, f"seed {seed} tio_in")
        eq(rows["tio_out"]["t_io_ps"], c + EPS, f"seed {seed} tio_out")
        eq(rows["early_in"]["sample_offset_ps"], a - 20000 - EPS, f"seed {seed} early_in e")
        eq(rows["early_in"]["sample_offset0_ps"], b - 20000 - EPS, f"seed {seed} early_in e0")
        eq(rows["early_out"]["sample_offset_ps"], c - 20000 + EPS, f"seed {seed} early_out e")
        eq(rows["early_out"]["sample_offset0_ps"], 0, f"seed {seed} early_out e0")
    if n < 200:
        raise AssertionError(f"only {n} of 300 seeds accepted by the race guard")


def miso_phase(t_io):
    return (T // 2 + t_io) % T          # MISO changes at the chip's rising clock edges (12.5 ns + k T) + t_io


@test
def race_guard():
    """no sample within 0.2 ns of a MISO change at the host (P1 §3.1 guard): a draw that would put one there is
    refused with ValueError, never silently shifted"""
    delays, marginal, _ = mods()
    # tio_in of this draw: t_io = min(125 - 15, 100 - 10) - 1 = 89 ns -> MISO changes at (12.5 + 89) mod 25 = 1.5 ns;
    # host samples at the phase: put the phase at 1.6 ns (0.1 ns away)
    bad = {"d_sck_ps": 15000, "d_cs_ps": 10000, "d_mosi_ps": 15000, "phase_ps": 1600}
    try:
        marginal.params("tio_in", bad)
    except ValueError:
        pass
    else:
        raise AssertionError("tio_in with a sample 0.1 ns from a MISO change was accepted")
    ok = dict(bad, phase_ps=10000)
    p = marginal.params("tio_in", ok)
    eq(miso_phase(p["t_io_ps"]), 1500, "MISO phase of the accepted draw")


@test
def before_sampler_schedule():
    """frame_events with the 'before' sampler: bit 0 at 8 T - e0, bit r at (8 + 8 r) T - e; pins unchanged"""
    delays, _, _ = mods()
    e, e0 = 86500, 68400
    ev = delays.frame_events(16, "before", e, sample_offset0_ps=e0)
    smp = [(t, b) for t, kind, v, b in ev if kind == "sample"]
    eq(smp[0], (8 * T - e0, 0), "bit 0")
    for r in range(1, 16):
        eq((r, (8 + 8 * r) * T - e) in [(b, t) for t, b in smp], True, f"bit {r}")
    pins = [(t, k, v) for t, k, v, b in ev if k in ("cs", "sck")]
    pins_edge = [(t, k, v) for t, k, v, b in delays.frame_events(16, "edge", 0) if k in ("cs", "sck")]
    eq(pins, pins_edge, "pin events")
    eq([t for t, _ in smp] == sorted(t for t, _ in smp), True, "samples sorted")


@test
def before_sampler_refuses_bad_offsets():
    """an offset that would sample bit r before bit r - 1's sample, or bit 0 before the CS_n fall, is refused"""
    delays, _, _ = mods()
    for e, e0 in ((8 * T, 0), (0, 8 * T + 1), (-1, 0)):
        try:
            delays.frame_events(8, "before", e, sample_offset0_ps=e0)
        except ValueError:
            continue
        raise AssertionError(f"before sampler with e={e} e0={e0} accepted")


def res(name, seed, p, tests, complete=True):
    return {"setting": name, "layer": "on", "seed": seed, "params": p, "complete": complete,
            "tests": {k: {"pass": v, "reason": "" if v else "x"} for k, v in tests.items()}}


H0N = ["status_byte", "refused_busy", "design_id"]


def run_verdict(files, seed=20261206):
    _, marginal, hostmarg = mods()
    with tempfile.TemporaryDirectory() as td:
        h0 = os.path.join(td, "H0.txt")
        with open(h0, "w") as f:
            f.write("\n".join(H0N) + "\n")
        paths = {}
        for name, obj in files.items():
            pth = os.path.join(td, name + ".json")
            with open(pth, "w") as f:
                json.dump(obj, f)
            paths[name] = pth
        return hostmarg.verdict(h0, paths)


def good_files(seed=20261206):
    delays, marginal, _ = mods()
    d = delays.draw(seed)
    allp = {k: True for k in H0N}
    onef = dict(allp, design_id=False)
    return {n: res(n, seed, marginal.params(n, d), allp if n.endswith("_in") else onef) for n in marginal.NAMES}


@test
def verdict_ok():
    ok, line = run_verdict(good_files())
    eq(ok, True, line)
    for w in ("HOSTMARG SUMMARY", "tio_in=pass(3/3)", "tio_out=fail(1/3:design_id)", "early_in=pass(3/3)",
              "early_out=fail(1/3:design_id)", "verdict=OK"):
        if w not in line:
            raise AssertionError(f"{w!r} not in {line!r}")


@test
def verdict_red_cases():
    """inside row failing, outside row passing, incomplete run, missing row, wrong parameters, other seed: FAIL"""
    cases = []
    f = good_files()
    f["tio_in"]["tests"]["refused_busy"] = {"pass": False, "reason": "x"}
    cases.append(("inside fails", f))
    f = good_files()
    f["early_out"]["tests"]["design_id"] = {"pass": True, "reason": ""}
    cases.append(("outside passes", f))
    f = good_files()
    f["tio_out"]["complete"] = False
    cases.append(("incomplete", f))
    f = good_files()
    del f["early_in"]
    cases.append(("missing row", f))
    f = good_files()
    f["tio_in"]["params"]["t_io_ps"] += 100
    cases.append(("t_io off by 0.1 ns", f))
    f = good_files()
    f["early_in"]["params"]["sample_offset0_ps"] = 0
    cases.append(("e0 dropped", f))
    f = good_files()
    f["tio_out"]["seed"] = 1
    cases.append(("other seed", f))
    f = good_files()
    f["tio_in"]["tests"].pop("design_id")
    cases.append(("test missing", f))
    for what, files in cases:
        ok, line = run_verdict(files)
        if ok or "verdict=FAIL" not in line:
            raise AssertionError(f"{what}: {line}")


def main():
    npass = nfail = 0
    for fn in RESULTS:
        try:
            fn()
            print(f"PASS {fn.__name__}")
            npass += 1
        except Exception:  # noqa: BLE001 - every failure is reported
            print(f"FAIL {fn.__name__}\n{traceback.format_exc(limit=3)}")
            nfail += 1
    print(f"HOSTMARG-OFFLINE SUMMARY pass={npass} fail={nfail}")
    return 1 if nfail else 0


if __name__ == "__main__":
    sys.exit(main())
