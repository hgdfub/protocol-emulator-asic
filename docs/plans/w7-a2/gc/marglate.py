#!/usr/bin/env python3
"""W7-A2 late-sampler marginal hosts (ruling W7-16; derivation docs/plans/w7-a2/README.md §6, committed before any
run). Pure Python except the CLI's file reads; tested offline by tests/test_gc.py.

  late_in   t_io = 20 ns; every bit r sampled L = d_sck + 2T + t_io - eps after its own rising edge     wanted: pass
  late_out  t_io = 20 ns; every bit r sampled L = d_sck + 3T + t_io + eps after its own rising edge     wanted: fail
eps = 1 ns. Expressed as the 'early' sampler of test/host/delays.frame_events (bit r at the preceding rise + offset,
bit 0 at the CS_n fall + offset) with offset = D T + L (t_CSS = D = 8: the preceding rise + D T = the own rise). The
other parameters are the good host's. Guards (seed refused, never shifted): a host sample within 0.2 ns of a MISO
change at the host (the chip's rising clock edges + t_io), and a frame whose last sample is not before its CS_n rise.
W7-A1c: T = the run's clock period (delays.T_PS after delays.use_period), read at each call; the host's t_CSH is 4 T
and the frame keeps CS_n low until the first step after a later sample (test/host/delays.frame_events), so late_out
(L > 4 T) runs with t_CSH = 5 T, the frame W7-A2 ran both rows with (its t_CSH was 5 T).

CLI: marglate.py --h0 H0.txt late_in=RES late_out=RES -> 'GCLATE SUMMARY ... verdict=OK|FAIL'; exit 0 only on OK.
The rule is test/host/hostmarg.py's: complete runs of the H0 list, layer on, one seed, parameters equal to params()
of that seed (at the run's T: the params' t_ps, one A.2.2 period, equal to applied.clk_ps where present; named in
the summary line); late_in passes every H0 test, late_out fails at least one."""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", "..", ".."))
sys.path.insert(0, os.path.join(REPO, "test", "host"))
import delays  # noqa: E402

D = delays.D_SPI
EPS = 1000
T_IO_GOOD = delays.T_IO_PS
NAMES = ("late_in", "late_out")
WANTED = {"late_in": "pass", "late_out": "fail"}


def late(name, d):
    T = delays.T_PS
    if name == "late_in":
        return d["d_sck_ps"] + 2 * T + T_IO_GOOD - EPS       # isa:10084-10085: the next launch is > 2 T after the edge
    if name == "late_out":
        return d["d_sck_ps"] + 3 * T + T_IO_GOOD + EPS       # ... and <= 3 T (nominal row)
    raise ValueError(f"unknown late row {name!r} (one of {NAMES})")


def _near(x, y):
    T = delays.T_PS
    r = (x - y) % T
    return min(r, T - r) < delays.GUARD_PS


def params(name, d):
    T = delays.T_PS
    L = late(name, d)
    ev = delays.frame_events(16, "early", D * T + L)
    if max(t for t, k, _, _ in ev if k == "sample") >= min(t for t, k, v, _ in ev if k == "cs" and v == 1):
        raise ValueError(f"{name}: L = {L} ps: the last bit would be sampled at or after the CS_n rise")
    if _near(d["phase_ps"] + L, T // 2 + T_IO_GOOD):
        raise ValueError(f"{name}: a host sample {(d['phase_ps'] + L) % T} ps into the period is within "
                         f"{delays.GUARD_PS} ps of a MISO change (seed refused)")
    p = delays.params("good", d, "on")
    p.update({"setting": name, "sample": "early", "sample_offset_ps": D * T + L})
    return p


def describe(p, seed):
    ns = lambda x: f"{x / 1000:.1f}"  # noqa: E731
    return (f"HOSTDELAY seed={seed} setting={p['setting']} (W7-A2 late sampler, wanted {WANTED[p['setting']]}) "
            f"layer={p['layer']} d_sck_ns={ns(p['d_sck_ps'])} d_cs_ns={ns(p['d_cs_ps'])} d_mosi_ns={ns(p['d_mosi_ps'])} "
            f"t_io_ns={ns(p['t_io_ps'])} phase_ns={ns(p['phase_ps'])} sampler=(every bit "
            f"{ns(p['sample_offset_ps'] - D * p['t_ps'])}ns after its own rise) D_spi={p['d_spi']} T_ns={ns(p['t_ps'])}")


def read_h0(path):
    names = []
    with open(path) as f:
        for line in f:
            t = line.split("#", 1)[0].split()
            if t:
                names.append(t[0])
    return names


def run_period(res, why):
    """W7-A1c: the run's T from the files (params t_ps; applied clk_ps where present); None and a reason if not one
    A.2.2 period"""
    ts = set()
    for k, r in res.items():
        p = r.get("params")
        t = p.get("t_ps") if isinstance(p, dict) else None
        ts.add(t if isinstance(t, int) and not isinstance(t, bool) else None)
        a = r.get("applied")
        if isinstance(a, dict) and "clk_ps" in a and a["clk_ps"] != t:
            why.append(f"{k}:host T {t} ps is not the measured clock {a['clk_ps']} ps")
    if len(ts) != 1 or next(iter(ts)) not in delays.PERIODS_PS:
        why.append(f"host periods {sorted(map(str, ts))} are not one A.2.2 period")
        return None
    return next(iter(ts))


def verdict(h0_path, paths):
    why, parts, res = [], {}, {}
    names = read_h0(h0_path)
    n = len(names)
    for k in paths:
        if k not in NAMES:
            why.append(f"{k}:unknown row")
    for k in NAMES:
        if k not in paths:
            why.append(f"{k}:missing")
            continue
        try:
            with open(paths[k]) as f:
                res[k] = json.load(f)
        except (OSError, ValueError) as e:
            why.append(f"{k}:unreadable {e}")
    seeds = {r.get("seed") for r in res.values()}
    if len(seeds) != 1:
        why.append(f"seeds {sorted(map(str, seeds))}")
    T = run_period(res, why)
    for k, r in res.items():
        if r.get("setting") != k:
            why.append(f"{k}:file says setting {r.get('setting')}")
        if r.get("layer") != "on":
            why.append(f"{k}:layer {r.get('layer')}")
        if r.get("complete") is not True:
            why.append(f"{k}:incomplete")
        tests = r.get("tests", {})
        if sorted(tests) != sorted(names):
            why.append(f"{k}:tests {sorted(tests)} != H0 list")
        seed = r.get("seed")
        if not isinstance(seed, int) or isinstance(seed, bool):
            why.append(f"{k}:seed {seed!r} not an integer")
            want = None
        else:
            try:
                if T is None:
                    raise ValueError("no run period")
                delays.use_period(T)
                want = params(k, delays.draw(seed))
            except ValueError as e:
                why.append(f"{k}:no parameters for seed {seed}: {e}")
                want = None
        if want is not None and r.get("params") != want:
            diff = sorted(x for x in set(want) | set(r.get("params", {})) if want.get(x) != r.get("params", {}).get(x))
            why.append(f"{k}:params differ in {diff}")
        failed = [t for t in names if not tests.get(t, {}).get("pass")]
        if WANTED[k] == "pass":
            parts[k] = f"pass({n - len(failed)}/{n})"
            if failed:
                why.append(f"{k}:must pass, failed {','.join(failed)}")
        else:
            parts[k] = f"fail({len(failed)}/{n})"
            if not failed:
                why.append(f"{k}:must fail, passed all")
    seed = next(iter(seeds)) if len(seeds) == 1 else "?"
    ok = not why
    line = (f"GCLATE SUMMARY seed={seed} T_ns={T / 1000 if T else '-'} N={n} " + " ".join(f"{k}={parts.get(k, 'missing')}" for k in NAMES)
            + f" verdict={'OK' if ok else 'FAIL'}" + ("" if ok else " why=" + ";".join(why)))
    return ok, line


def main(argv):
    if len(argv) < 2 or argv[0] != "--h0":
        print(__doc__)
        return 2
    paths = {}
    for a in argv[2:]:
        if "=" not in a:
            print(f"bad argument {a!r}")
            return 2
        k, v = a.split("=", 1)
        paths[k] = v
    ok, line = verdict(argv[1], paths)
    print(line)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
