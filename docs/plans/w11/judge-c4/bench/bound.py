#!/usr/bin/env python3
"""W11-JUDGE-C4: the cycle bound (+maxcyc) of one row. usage: bound.py jtag|swd 'ROW LINE' -> one integer.
400,000 cycles for bring-up, loading (up to three cores), START and the final reads (the W11-J SMBus base), plus
the row's own time at 40 MHz: the 2,000 cycles before peer time 0 and
jtag  the row's TCK cycles with their stops (jtag_spec.timeline)
swd   the row's SWCLK cycles (swd_spec.expect)"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "..", "..", "test", "judges", "tc_c4"))


def bound(proto, line):
    if proto == "jtag":
        import jtag_spec as sp
        ns = sp.timeline(sp.parse_row(line))[-1][2]
    elif proto == "swd":
        import swd_spec as sp
        r = sp.parse_row(line)
        ns = len(sp.expect(r)["cyc"]) * r["swclk_ns"]
    else:
        raise ValueError(f"protocol {proto!r}")
    return 400000 + 2000 + ns // 25 + 1


if __name__ == "__main__":
    print(bound(sys.argv[1], sys.argv[2]))
