#!/usr/bin/env python3
"""The per-cycle reference of R1's pad compare (tape §13.3 L1649-1650; docs/plans/w6-c2/README.md §2 PADS): from a
W6-C5 bench run directory (pins.txt or pins.txt.gz: the pads of every simulated cycle; probe.txt: the uo_out select
codes of the chip, chip_cycle K lines), the boundary-driven pads Q[22:0] of tape §6.2 for every tape cycle c = n - R:
uo_out[6:0] with bit j forced to 0 while select j is 15-19 (tape §2.1: the boundary drives 0 there), uio_out,
uio_oe. R as test/rec/verdict.py takes it: the last resolvable K line gives R = n - chip_cycle(n).
Reads test/rec (capture.py, xcheck.py) without changing it.

usage: refpads.py RUNDIR OUT     writes OUT ("refpads 1 R=<sim R>", change lines "C HEX", "end N"; .gz if OUT ends
                                 with .gz); prints "REFPADS <OUT> R=<R> cycles=<N> changes=<k>"; exit 1 on a bad run."""
import gzip
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "test", "rec"))
import capture  # noqa: E402
import xcheck  # noqa: E402

OSEL = [f"o{j}" for j in range(7)]
PAD_MASK = (1 << 23) - 1


def refpads(rundir):
    pp = os.path.join(rundir, "pins.txt")
    if not os.path.exists(pp):
        pp += ".gz"
    pins = capture.read_pins(pp)
    ch, ks, _ = capture.read_probe(os.path.join(rundir, "probe.txt"))
    ks_ok = [(c, x) for c, x in ks if x >= 0]
    if not ks_ok:
        raise ValueError("no resolvable chip_cycle K line in the probe")
    R = ks_ok[-1][0] - ks_ok[-1][1]
    n = pins.n
    sel = [capture.expand(ch[o], n) for o in OSEL]
    out = []
    for s in range(R, n):
        if pins.uo[s] < 0 or pins.uioo[s] < 0 or pins.uioe[s] < 0 or any(x[s] < 0 for x in sel):
            raise ValueError(f"unresolvable pad or select (X/Z) in sim cycle {s}")
        q = xcheck.q_of(pins.uo[s], pins.uioo[s], pins.uioe[s], [x[s] for x in sel], [0, 0, 0]) & PAD_MASK
        out.append(q)
    return R, out


def write(path, R, qs):
    op = gzip.open(path, "wt") if path.endswith(".gz") else open(path, "w")
    k, prev = 0, None
    with op as f:
        f.write(f"refpads 1 R={R}\n")
        for c, q in enumerate(qs):
            if q != prev:
                f.write(f"{c} {q:06X}\n")
                prev, k = q, k + 1
        f.write(f"end {len(qs)}\n")
    return k


def main(argv):
    if len(argv) != 2:
        print(__doc__)
        return 2
    try:
        R, qs = refpads(argv[0])
    except (ValueError, OSError, KeyError) as e:
        print(f"REFPADS FAIL {argv[0]}: {e}")
        return 1
    k = write(argv[1], R, qs)
    print(f"REFPADS {argv[1]} R={R} cycles={len(qs)} changes={k}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
