#!/usr/bin/env python3
"""W11-JUDGE-D1: the cycle bound (+maxcyc) of one row. usage: bound.py em4305|t55xx 'ROW LINE' -> one integer.
400,000 cycles for bring-up, START, end_after and the final reads (the W11-J SMBus base), plus the row's own time at
40 MHz: 2,000 cycles to peer time 0 and the run's end in RF periods (d1util.timeline, PROFILE 1.5) at the row's
clock cycles per period."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "..", "..", "test", "judges", "td_d1"))


def bound(proto, line):
    if proto == "em4305":
        import em_spec as sp
    elif proto == "t55xx":
        import t55_spec as sp
    else:
        raise ValueError(f"protocol {proto!r}")
    r = sp.parse_row(line)
    return 400000 + 2000 + sp.timeline(r)["run_end"] * r["per"]


if __name__ == "__main__":
    print(bound(sys.argv[1], sys.argv[2]))
