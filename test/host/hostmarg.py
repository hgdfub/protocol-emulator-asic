#!/usr/bin/env python3
"""W7-A1 verdict of the marginal-host runs (docs/plans/w7-a1/README.md §5.4: the PROPOSED rows; evidence for the
proposal, not a criterion until the main session or the owner picks the values).

  python3 test/host/hostmarg.py --h0 test/host/H0.txt tio_in=RES tio_out=RES early_in=RES early_out=RES

RES is the result.json of one H0 run (host_tests.py). Prints
  HOSTMARG SUMMARY seed=S N=n tio_in=pass(k/n) tio_out=fail(k/n:names) early_in=... early_out=... verdict=OK|FAIL
(with " why=..." on FAIL); exit 0 only on verdict=OK, 1 on FAIL, 2 on a usage error.
verdict=OK only if: the four rows are all there, each run is complete and ran exactly the H0 list, layer on, one seed,
parameters equal to marginal.params of that seed at the run's T (W7-A1c: T = the params' t_ps, one of the A.2.2
periods 20 / 25 ns and the same in the four files, and equal to the measured clock applied.clk_ps where the file has
it; the summary line names it) (README §5.4 formulas, tested offline against values written from the
README); each '_in' row passes every H0 test; each '_out' row fails at least one."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import delays  # noqa: E402
import hostcal  # noqa: E402
import marginal  # noqa: E402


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
    why = []
    names = hostcal.read_h0(h0_path)
    n = len(names)
    res = {}
    for k in paths:
        if k not in marginal.NAMES:
            why.append(f"{k}:unknown row")
    for k in marginal.NAMES:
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
    parts = {}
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
        try:
            if T is None:
                raise ValueError("no run period")
            delays.use_period(T)
            want = marginal.params(k, delays.draw(int(r.get("seed"))))
        except (TypeError, ValueError) as e:
            why.append(f"{k}:no parameters for seed {r.get('seed')}: {e}")
            want = None
        if want is not None and r.get("params") != want:
            diff = sorted(x for x in set(want) | set(r.get("params", {})) if want.get(x) != r.get("params", {}).get(x))
            why.append(f"{k}:params differ in {diff}")
        failed = [t for t in names if not tests.get(t, {}).get("pass")]
        if k.endswith("_in"):
            parts[k] = f"pass({n - len(failed)}/{n})"
            if failed:
                why.append(f"{k}:must pass, failed {','.join(failed)}")
        else:
            parts[k] = f"fail({len(failed)}/{n}" + (f":{','.join(failed)})" if failed else ")")
            if not failed:
                why.append(f"{k}:must fail, passed all")
    seed = next(iter(seeds)) if len(seeds) == 1 else "?"
    ok = not why
    line = (f"HOSTMARG SUMMARY seed={seed} T_ns={T / 1000 if T else '-'} N={n} " + " ".join(f"{k}={parts.get(k, 'missing')}" for k in marginal.NAMES)
            + f" verdict={'OK' if ok else 'FAIL'}" + ("" if ok else " why=" + ";".join(why)))
    return ok, line


def main(argv):
    if len(argv) < 3 or argv[0] != "--h0":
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
