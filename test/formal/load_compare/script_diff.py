#!/usr/bin/env python3
"""Do two scripted hosts differ before a start cycle? (W7-M1d, main ruling W7-65 (7); test/formal/README.md section 2.5)

usage: script_diff.py LOAD_A LOAD_B N
  LOAD_A, LOAD_B  Icarus VCDs of tb_load.v (scope tb.drv: the script counter t and the pins the host drives, rst_n,
                  ui_in, uio_in)
  N               the start cycle of the job whose start is compared (its formal start is the state after script
                  cycles 0..N-1)
The other-script control of the load comparison (JOB:SIMJOB, required FAIL) is a control only if SIMJOB's script drives
the pins differently from JOB's own in some cycle before JOB's start: if the two agree in every cycle 0..N-1, JOB's
start is also reached by SIMJOB's load and OK would be the right answer. Pins are read at the time stamp at which drv.t
takes each value (the host's outputs are functions of t).
Prints "SCRIPTDIFF DIFFER first t=<k> <pin> a=<v> b=<v>" (exit 0) or "SCRIPTDIFF SAME cycles 0..N-1" (exit 1);
exit 2 ("SCRIPTDIFF ERROR <reason>") if a pin or drv.t is missing, a cycle 0..N-1 is missing from either file, or on a
usage error.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from compare_vcd import find, parse, runs, value  # noqa: E402

PINS = ("rst_n", "ui_in", "uio_in")


def pins(path, n):
    vars_, ch = parse(path)
    t = find(vars_, "drv", "t")
    if not t:
        raise ValueError(f"{path}: no drv.t")
    at = {}
    for tm, v in runs(ch, *t):
        at.setdefault(v, tm)
    out = {}
    for p in PINS:
        s = find(vars_, "drv", p)
        if not s:
            raise ValueError(f"{path}: no drv.{p}")
        for k in range(n):
            if k not in at:
                raise ValueError(f"{path}: script cycle {k} missing")
            out[(k, p)] = value(ch, s[0], s[1], at[k])
    return out


def main(argv):
    if len(argv) != 3:
        print(__doc__, file=sys.stderr)
        return 2
    try:
        n = int(argv[2])
        a, b = pins(argv[0], n), pins(argv[1], n)
    except (OSError, ValueError, StopIteration) as e:
        print(f"SCRIPTDIFF ERROR {e}")
        return 2
    for k in range(n):
        for p in PINS:
            if a[(k, p)] != b[(k, p)]:
                print(f"SCRIPTDIFF DIFFER first t={k} {p} a={a[(k, p)]} b={b[(k, p)]}")
                return 0
    print(f"SCRIPTDIFF SAME cycles 0..{n - 1} ({', '.join(PINS)})")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
