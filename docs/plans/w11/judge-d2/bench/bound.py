#!/usr/bin/env python3
"""W11-JUDGE-D2: the cycle bound (+maxcyc) of one row. usage: bound.py sdhost|iec 'ROW LINE' -> two integers
"BOUND D": 400,000 cycles for bring-up, loading (up to three cores), START and the final reads (the W11-J SMBus
base), plus the row's budget B = 2 x D + 20,000 (D: the row's duration with the reference master, sd_synth /
iec_synth; a row with --budget N: min(B, N)), plus 260,000 (the largest end_after and the drain)."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "..", "..", "test", "judges", "td_d2"))


def bound(proto, line):
    if proto == "sdhost":
        import sd_spec as sp
        import sd_synth as syn
    elif proto == "iec":
        import iec_spec as sp
        import iec_synth as syn
    else:
        raise ValueError(f"protocol {proto!r}")
    row = sp.parse_row(line)
    sp.expect(row)
    d = syn.duration_cycles(row)
    b = 2 * d + 20000
    if row.get("budget"):
        b = min(b, row["budget"])
    return 400000 + b + 260000, d


if __name__ == "__main__":
    print(*bound(sys.argv[1], sys.argv[2]))
