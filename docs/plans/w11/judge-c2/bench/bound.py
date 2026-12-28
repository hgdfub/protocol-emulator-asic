#!/usr/bin/env python3
"""W11-JUDGE-C2: the cycle bound (+maxcyc) of one row (role 壬). usage: bound.py ps2|mdio 'ROW LINE' -> one integer.
400,000 cycles for bring-up, START and the final reads (the W11-J SMBus base), plus the row's own time at 40 MHz:
ps2  60,000 per frame step (one frame + the inhibit around it is about 1.1 ms at a 40-us half period, PROFILE §2.6),
     the --inh0, idle and inhibit times, and one patience (--wait, else 25 ms) for the step the peer stops at
mdio 64 MDC periods + the pauses + the 2-us gap per frame, and the idle times (PROFILE §3.6)"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "..", "..", "test", "judges", "tc_c2"))


def bound(proto, line):
    if proto == "ps2":
        import ps2_spec as sp
        r = sp.parse_row(line)
        n = sum(1 for s in r["steps"] if s["k"] in ("tx", "rx", "rs", "abort"))
        us = r["inh0_us"] + sum(s["us"] for s in r["steps"] if s["k"] in ("idle", "inhibit"))
        return 400000 + 60000 * n + 40 * us + 40 * (r["wait_us"] or 25000)
    if proto == "mdio":
        import mdio_spec as sp
        r = sp.parse_row(line)
        ns = 0
        for f in r["frames"]:
            ns += f["ns"] if f["kind"] == "idle" else sp.NBITS * r["mdc_ns"] + sum(f["pauses"].values()) + sp.GAP
        return 400000 + ns // 25
    raise ValueError(f"protocol {proto!r}")


if __name__ == "__main__":
    print(bound(sys.argv[1], sys.argv[2]))
