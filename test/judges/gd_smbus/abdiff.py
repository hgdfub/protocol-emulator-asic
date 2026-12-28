#!/usr/bin/env python3
"""W11-J SMBus+PEC: the A/B stimulus difference for the autonomy receipt (GD-FROZEN §3.3 receipt rule (2): "B and A
differ in their stimulus only by the declared perturbation"; PROFILE.md §10). Role 寅. Standard library plus vcd1.

diff(pw_a, pw_b, plan_a, plan_b) -> dict:
  plan_bits  the bits in which the peers' planned bytes differ: [(message, byte, bit)] (bit 0 = LSB = the last bit
             on the wire); the declared perturbation is exactly [(m, last byte, 0)] of the one message (the PEC)
  E          the first time a peer input (the bench level uio_in_2, uio_in_3) differs between A and B
  R          the first time the chip's drive of uio[2] or uio[3] (pull = uio_oe and not uio_out) differs
  before_r   the intervals [t0, t1) before R (cut at R) in which a peer input differs: [{"pad", "t0", "t1"}]
  after_r    the same from R on (the chip reacted: the peer's later times may follow the chip; recorded only)
  verdict    "ok" iff plan_bits is one bit, the PEC's bit 0, E exists, R exists, E < R, and before_r is exactly one
             interval on uio_in_3 (SMBDAT) starting at E; else "wrong" with the reasons
  silent_chip=True (the bench's own stimulus check: silent stub chip, bench-side reference target answering A and B
             alike, smbus_master.RefTarget): "ok" iff plan_bits is the PEC's bit 0, R does not exist (the chip's
             drives are equal) and the peer inputs differ in exactly one interval, on uio_in_3 from E
CLI: abdiff.py --a RUNDIR_A --b RUNDIR_B [--silent-chip]  (each with pins.vcd(.gz) and result.json of the bench)
prints 'ABDIFF ...' lines and exits 0 iff ok."""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, HERE)
for _d in ("test/judges", "test/host"):
    sys.path.insert(1, os.path.join(REPO, _d))

PEER = ("uio_in_2", "uio_in_3")


def _val(ch, t):
    v = ch[0][1]
    for tc, vc in ch:
        if tc <= t:
            v = vc
        else:
            break
    return v


def _pull(pw, j):
    oe, out = pw.changes(f"uio_oe_{j}"), pw.changes(f"uio_out_{j}")
    times = sorted({t for t, _ in oe} | {t for t, _ in out})
    return [(t, 1 if (_val(oe, t) and not _val(out, t)) else 0) for t in times]


def _diff_intervals(a, b, end):
    times = sorted({t for t, _ in a} | {t for t, _ in b} | {end})
    out, s = [], None
    for t in times:
        if t > end:
            break
        d = _val(a, t) != _val(b, t) if t < end else False
        if d and s is None:
            s = t
        elif not d and s is not None:
            out.append((s, t))
            s = None
    return out


def diff(pw_a, pw_b, plan_a, plan_b, silent_chip=False):
    why = []
    pb = []
    if len(plan_a) != len(plan_b):
        why.append(f"{len(plan_a)} planned messages in A, {len(plan_b)} in B")
    for i, (ma, mb) in enumerate(zip(plan_a, plan_b)):
        if len(ma) != len(mb):
            why.append(f"message {i}: {len(ma)} planned bytes in A, {len(mb)} in B")
        for k, (x, y) in enumerate(zip(ma, mb)):
            for j in range(8):
                if (x ^ y) >> j & 1:
                    pb.append((i, k, j))
    if len(pb) != 1 or pb[0][1] != len(plan_a[pb[0][0]]) - 1 or pb[0][2] != 0:
        why.append(f"planned bits differ at {pb}, exactly the PEC's bit 0 expected")
    end = min(pw_a.end_time, pw_b.end_time)
    chip = [(_pull(pw_a, j), _pull(pw_b, j)) for j in (2, 3)]
    r_cands = [iv[0][0] for a, b in chip for iv in [_diff_intervals(a, b, end)] if iv]
    R = min(r_cands) if r_cands else None
    ivs = {p: _diff_intervals(pw_a.changes(p), pw_b.changes(p), end) for p in PEER}
    allv = sorted((t0, p) for p in PEER for t0, _ in ivs[p])
    E = allv[0][0] if allv else None
    before, after = [], []
    for p in PEER:
        for t0, t1 in ivs[p]:
            if R is None or t0 < R:
                before.append({"pad": p, "t0": t0, "t1": t1 if R is None else min(t1, R)})
            if R is not None and t1 > R:
                after.append({"pad": p, "t0": max(t0, R), "t1": t1})
    before.sort(key=lambda x: x["t0"])
    if E is None:
        why.append("no peer input differs (the declared bit was never sent)")
    if silent_chip:
        if R is not None:
            why.append(f"the chip's drive differs from R = {R} ns (a silent chip expected)")
    elif R is None:
        why.append("the chip's drive never differs (no reaction)")
    if E is not None and R is not None and not E < R:
        why.append(f"E = {E} ns is not before R = {R} ns")
    if [(x["pad"], x["t0"]) for x in before] != [("uio_in_3", E)]:
        why.append(f"peer input differences before R: {before}, one SMBDAT interval from E expected")
    return {"plan_bits": pb, "E": E, "R": R, "before_r": before, "after_r": after,
            "verdict": "ok" if not why else "wrong", "why": why}


def main(argv):
    import argparse
    import adapter
    import smbus_judge
    ap = argparse.ArgumentParser()
    ap.add_argument("--a", required=True)
    ap.add_argument("--b", required=True)
    ap.add_argument("--silent-chip", action="store_true")
    a = ap.parse_args(argv)
    pws, plans = [], []
    for d in (a.a, a.b):
        pw, _ = adapter.pad_wave(smbus_judge.read_dump(d))
        pws.append(pw)
        plans.append(json.load(open(os.path.join(d, "result.json")))["peer"]["plan"])
    r = diff(pws[0], pws[1], plans[0], plans[1], silent_chip=a.silent_chip)
    print(f"ABDIFF plan bits={len(r['plan_bits'])} at {r['plan_bits']} (message, byte, bit; bit 0 = last on the wire)")
    print(f"ABDIFF planned A {[[f'{b:02X}' for b in m] for m in plans[0]]}")
    print(f"ABDIFF planned B {[[f'{b:02X}' for b in m] for m in plans[1]]}")
    print(f"ABDIFF pins E={r['E']} ns R={r['R']} ns (after edge 0); before R: "
          + (", ".join(f"{x['pad']} {x['t0']}..{x['t1']}" for x in r["before_r"]) or "none"))
    print("ABDIFF after R (recorded): " + (", ".join(f"{x['pad']} {x['t0']}..{x['t1']}" for x in r["after_r"])
                                          or "none"))
    print(f"ABDIFF mode={'silent-chip' if a.silent_chip else 'chip'} verdict={r['verdict']}" + (f" why={'; '.join(r['why'])}" if r["why"] else ""))
    return 0 if r["verdict"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
