#!/usr/bin/env python3
"""Covering arrays of the WP8b matrix (sub-plan docs/plans/2026-11-15-w3-wp8b-subplan.md section 3, "覆盖数组"):
G-C "门级" rule (design v1:276): every configuration value at least once and every pair of values of two factors
at least once (pairwise). Deterministic: the rows come from the formulas below, not from a search, and every
run of this file re-checks them.

W-01 / W-04 (UART transmit / receive, the same 20 rows): factors data bits 5-9 (5), parity none/odd/even (3),
  stop bits 1/2 (2), rate 9600/115200/1M/3M (4), clock 50/40 MHz (2). Lower bound 5 x 4 = 20 rows. Rows are
  indexed by (d, r) for d = 0..4 (data bits 5 + d) and r = 0..3 (rate), which covers data bits x rate exactly
  once; then parity = (d + 2r) mod 3, stop = (d + r) mod 2, clock = (d + r div 2) mod 2.
W-06 (receive error frames, 9 rows): factors rate 9600/115200/3M (3), parity (3), clock (2). Lower bound 9.
  Rows (r, p) for r, p = 0..2; clock = (r + p) mod 2.
W-10 (SPI divider and word gaps, 8 rows; added in step B8): factors SCK half period P 4.5/8 (2), SPI mode 0-3 (4),
  clock (2). Lower bound 2 x 4 = 8. Rows (p, m) for p = 0..1, m = 0..3; clock = (p + m) mod 2.

The sub-plan's step B0 names this file (test/proto_model/ca.py, name provisional) as a main-session product; it
did not exist when step B7 needed the arrays, so the B7 helper wrote it (reported in the B7 receipt).

usage: python3 ca.py        prints the arrays and the self-check; exit 0 iff all are pairwise complete
"""
import itertools
import sys

DATA_BITS = (5, 6, 7, 8, 9)
PARITY = ("none", "odd", "even")
STOP = (1, 2)
RATES = (9600, 115200, 1000000, 3000000)
CLOCKS = (20, 25)             # clock period in ns: 50 MHz, 40 MHz
W06_RATES = (9600, 115200, 3000000)

W01_FACTORS = (("data_bits", DATA_BITS), ("parity", PARITY), ("stop_bits", STOP), ("baud", RATES),
               ("clk_ns", CLOCKS))
W06_FACTORS = (("baud", W06_RATES), ("parity", PARITY), ("clk_ns", CLOCKS))
W10_P = (4.5, 8)
W10_FACTORS = (("P", W10_P), ("mode", (0, 1, 2, 3)), ("clk_ns", CLOCKS))


def w01_rows():
    rows = []
    for d in range(5):
        for r in range(4):
            rows.append({"data_bits": DATA_BITS[d], "parity": PARITY[(d + 2 * r) % 3], "stop_bits": STOP[(d + r) % 2],
                         "baud": RATES[r], "clk_ns": CLOCKS[(d + r // 2) % 2]})
    return rows


def w06_rows():
    return [{"baud": W06_RATES[r], "parity": PARITY[p], "clk_ns": CLOCKS[(r + p) % 2]}
            for r in range(3) for p in range(3)]


def w10_rows():
    return [{"P": W10_P[p], "mode": m, "clk_ns": CLOCKS[(p + m) % 2]} for p in range(2) for m in range(4)]


def missing_pairs(rows, factors):
    """Every (factor value, factor value) pair of two different factors that no row holds; also single values."""
    out = []
    for (fa, va), (fb, vb) in itertools.combinations(factors, 2):
        have = {(row[fa], row[fb]) for row in rows}
        out += [f"{fa}={a} with {fb}={b}" for a in va for b in vb if (a, b) not in have]
    for f, vals in factors:
        out += [f"{f}={v} never used" for v in vals if v not in {row[f] for row in rows}]
    return out


def selfcheck():
    res = {}
    for name, rows, factors, bound in (("W-01/W-04", w01_rows(), W01_FACTORS, 20), ("W-06", w06_rows(), W06_FACTORS, 9),
                                       ("W-10", w10_rows(), W10_FACTORS, 8)):
        res[name] = (len(rows), bound, missing_pairs(rows, factors))
    return res


def main():
    ok = True
    for name, rows in (("W-01/W-04", w01_rows()), ("W-06", w06_rows()), ("W-10", w10_rows())):
        print(f"{name}: {len(rows)} rows")
        for i, row in enumerate(rows):
            print(f"  {i:2d} " + " ".join(f"{k}={v}" for k, v in row.items()))
    for name, (n, bound, miss) in selfcheck().items():
        good = not miss and n == bound
        ok &= good
        print(f"selfcheck {name}: {n} rows (lower bound {bound}), missing pairs: {len(miss)} -> {'OK' if good else 'FAIL'}")
        for m in miss:
            print(f"  missing: {m}")
    # negative control: dropping any one row must leave a pair uncovered (the arrays are at their lower bound)
    for name, rows, factors in (("W-01/W-04", w01_rows(), W01_FACTORS), ("W-06", w06_rows(), W06_FACTORS),
                                ("W-10", w10_rows(), W10_FACTORS)):
        holes = [i for i in range(len(rows)) if not missing_pairs(rows[:i] + rows[i + 1:], factors)]
        neg = not holes
        ok &= neg
        print(f"negative control {name}: every one-row deletion uncovers a pair -> {'OK' if neg else 'FAIL ' + str(holes)}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
