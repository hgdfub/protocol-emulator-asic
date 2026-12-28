#!/usr/bin/env python3
"""W11-JUDGE-D3: the cycle bound (+maxcyc) of one row. usage: bound.py swim|am230x 'ROW LINE' -> two integers
"BOUND D": 400,000 cycles for bring-up, loading (up to three cores), START and the final reads (the base of judge
d2's bound), plus the row's budget B = 2 x D + 20,000 (D: the row's duration with the reference device, d3swim_synth
/ d3am_synth; a row with --budget N: min(B, N)), plus 60,000 (the quiet time of 20,000 cycles, the last poll and
the drain)."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "..", "..", "test", "judges", "td_d3"))
sys.path.insert(1, os.path.join(HERE, "..", "..", "..", "..", "..", "test", "judges"))


def bound(proto, line):
    if proto == "swim":
        import d3swim_spec as sp
        import d3swim_synth as syn
    elif proto == "am230x":
        import d3am_spec as sp
        import d3am_synth as syn
    else:
        raise ValueError(f"protocol {proto!r}")
    row = sp.parse_row(line)
    d = syn.duration_cycles(row)
    b = 2 * d + 20000
    if row.get("budget"):
        b = min(b, row["budget"])
    return 400000 + b + 60000, d


if __name__ == "__main__":
    print(*bound(sys.argv[1], sys.argv[2]))
