#!/usr/bin/env python3
"""W11-JUDGE-C3: the cycle bound (+maxcyc) of one row. usage: bound.py can|ws2812 'ROW LINE' -> one integer.
400,000 cycles for bring-up, START and the final reads (the W11-J SMBus base), plus the row's own time at 40 MHz:
can     every frame's sequence, 60 bit times per push, two patiences of 300 bit times and 100 bit times of margin
        (PROFILE 2.6, 2.7)
ws2812  the controller's bits and gaps and the 350 us behind the last fall (PROFILE 3.6)"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "..", "..", "test", "judges", "tc_c3"))


def bound(proto, line):
    if proto == "can":
        import can_spec as sp
        r = sp.parse_row(line)
        e = sp.expect(r)["frames"]
        bits = sum(f["len"] for f in e) + sp.SPACING_BITS * len(e) + 2 * sp.PATIENCE_BITS + 100
        return 400000 + bits * r["bit"] // 25
    if proto == "ws2812":
        import ws_spec as sp
        r = sp.parse_row(line)
        t0h, t0l, t1h, t1l = r["t"]
        ns = 0
        for f in r["frames"]:
            ns += sum((t1h + t1l) if b else (t0h + t0l) for b in f["bits"]) + r["gap_us"] * 1000
        return 400000 + (ns + sp.DONE_US * 1000) // 25
    raise ValueError(f"protocol {proto!r}")


if __name__ == "__main__":
    print(bound(sys.argv[1], sys.argv[2]))
