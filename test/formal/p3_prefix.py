#!/usr/bin/env python3
"""P3 pad-model check of a simulated load prefix (W7-F2 round 3, role 壬; docs/plans/w7-f2/ROUND3.md item 4 (b)).

@ASSUME-PADMODEL of props/p3.svh says, for every uio pad u and every cycle: if uio_oe[u] = 1 then uio_in[u] =
uio_out[u] (a driven pad reads back what the chip drives). P3's cover @COVER-PADMODEL (the assume's antecedent) is
reached from the after-load start POSTLOAD_RUN; that start is the state after a simulated prefix from reset (the yosys
start simulation of the job, view/start_sim.vcd). This script checks that the whole prefix obeys the assume in every
cycle, so the start's prefix is a run the assume admits.

usage: p3_prefix.py LABEL START_SIM_VCD N [--plant-violation T] [--plant-x T]
  N   the start cycle of the job (result.json "yosys sim from reset N cycles"): every script cycle 0..N must be a step
  a step = a time stamp at which drv.t (the scripted host's cycle counter) takes a value; the values read at a step are
  the last values at or before that time stamp (the cycle's settled values)
  signals (full VCD names, scopes joined by '.'): drv.t = the variable ending in 'drv.t'; uio_oe, uio_out = the chip's
  ports (ending in 'chip.uio_oe', 'chip.uio_out', else the top's 'uio_oe', 'uio_out', which ftop connects to them);
  uio_in = the chip's port ('chip.uio_in'), else the driver's 'drv.uio_in' / top 'd_uio' in steps where the top's 'on'
  is 1 (ftop: chip uio_in = on ? d_uio : uio_in_f), else ERROR
  --plant-violation T   red check: at step T the bits uio_oe[0] = 1, uio_out[0] = 1, uio_in[0] = 0 (required BAD)
  --plant-x T           red check: at step T uio_oe[0] = x (required BAD: an x drive bit is not shown to obey)
A bit of uio_oe that is x/z, or a driven bit (oe = 1) whose uio_in or uio_out is x/z or unequal, is a violation.
Prints "P3PREFIX <label> steps=<n> t=0..<N> signals ... driven_bit_cycles=<d> violations=<v>" (first violations listed)
and "P3PREFIX OK|BAD <label>"; exit 0 OK, 1 BAD, 2 usage or parse error (missing signal, missing step).
"""
import argparse
import sys


def parse_vcd(path):
    """-> (names: id -> [full names], widths: id -> int, changes: [(time, id, value-string)])"""
    names, widths, changes, scope, t = {}, {}, [], [], 0
    with open(path) as fh:
        for line in fh:
            w = line.split()
            if not w:
                continue
            if w[0] == "$scope":
                scope.append(w[2])
            elif w[0] == "$upscope":
                scope.pop()
            elif w[0] == "$var":
                names.setdefault(w[3], []).append(".".join(scope + [w[4]]))
                widths[w[3]] = int(w[2])
            elif w[0].startswith("#"):
                t = int(w[0][1:])
            elif w[0][0] in "bB" and len(w) == 2:
                changes.append((t, w[1], w[0][1:].lower()))
            elif w[0][0] in "01xXzZ" and len(w[0]) > 1 and not w[0].startswith("$"):
                changes.append((t, w[0][1:], w[0][0].lower()))
    return names, widths, changes


def find(names, suffixes):
    for suf in suffixes:
        hit = sorted({i for i, ns in names.items() for n in ns if n == suf or n.endswith("." + suf)})
        if len(hit) == 1:
            return hit[0], suf
        if len(hit) > 1:
            raise ValueError(f"signal {suf}: {len(hit)} variables match")
    return None, None


def bits(v, w):
    """VCD value string -> list of w chars, LSB first ('0', '1', 'x', 'z'); VCD left-extends a short vector"""
    pad = v[0] if v[0] in "xz" else "0"
    v = (pad * (w - len(v)) + v)[-w:]
    return list(reversed(v))


def main(argv):
    ap = argparse.ArgumentParser(prog="p3_prefix.py")
    ap.add_argument("label")
    ap.add_argument("vcd")
    ap.add_argument("n", type=int)
    ap.add_argument("--plant-violation", type=int)
    ap.add_argument("--plant-x", type=int)
    try:
        a = ap.parse_args(argv)
    except SystemExit:
        return 2
    try:
        names, widths, changes = parse_vcd(a.vcd)
        it, _ = find(names, ["drv.t"])
        ioe, soe = find(names, ["chip.uio_oe", "uio_oe"])
        iout, sout = find(names, ["chip.uio_out", "uio_out"])
        iin, sin = find(names, ["chip.uio_in"])
        ion = idu = None
        if iin is None:
            ion, _ = find(names, ["ftop.on"])
            idu, sin = find(names, ["drv.uio_in", "d_uio"])
            if ion is None or idu is None:
                raise ValueError("no chip uio_in, and no top 'on' with the driver's uio_in")
        if None in (it, ioe, iout):
            raise ValueError(f"missing signal: drv.t {it}, uio_oe {ioe}, uio_out {iout}")
    except (OSError, ValueError) as e:
        print(f"P3PREFIX ERROR {a.label}: {e}")
        return 2
    want = {it, ioe, iout} | ({iin} if iin else {ion, idu})
    cur, steps = {}, {}
    k = 0
    changes.sort(key=lambda c: c[0])
    while k < len(changes):
        t0 = changes[k][0]
        tchanged = False
        while k < len(changes) and changes[k][0] == t0:
            _, i, v = changes[k]
            if i in want:
                cur[i] = v
                tchanged |= i == it
            k += 1
        if tchanged and all(x in cur for x in want):
            tv = cur[it]
            if any(c in "xz" for c in tv):
                continue
            tc = int(tv, 2)
            if tc in steps:
                print(f"P3PREFIX ERROR {a.label}: drv.t = {tc} taken at two steps")
                return 2
            steps[tc] = dict(cur)
    miss = [c for c in range(a.n + 1) if c not in steps]
    if miss:
        print(f"P3PREFIX ERROR {a.label}: script cycles without a step: {miss[:10]} ({len(miss)} of 0..{a.n})")
        return 2
    viol, driven, used_in = [], 0, set()
    for c in range(a.n + 1):
        s = steps[c]
        oe, out = bits(s[ioe], 8), bits(s[iout], 8)
        if iin:
            pin = bits(s[iin], 8)
            used_in.add(sin)
        else:
            if s[ion] != "1":
                print(f"P3PREFIX ERROR {a.label}: cycle {c}: no chip uio_in in the file and the driver is off")
                return 2
            pin = bits(s[idu], 8)
            used_in.add(sin + " (driver on)")
        if a.plant_violation == c:
            oe[0], out[0], pin[0] = "1", "1", "0"
        if a.plant_x == c:
            oe[0] = "x"
        for u in range(8):
            if oe[u] in "xz":
                viol.append(f"cycle {c} uio_oe[{u}] = {oe[u]}")
            elif oe[u] == "1":
                driven += 1
                if pin[u] in "xz" or out[u] in "xz" or pin[u] != out[u]:
                    viol.append(f"cycle {c} uio_oe[{u}] = 1, uio_in[{u}] = {pin[u]}, uio_out[{u}] = {out[u]}")
    for v in viol[:20]:
        print(f"P3PREFIX VIOLATION {a.label}: {v}")
    plant = "".join(f" plant-violation@{a.plant_violation}" if a.plant_violation is not None else "") + \
        "".join(f" plant-x@{a.plant_x}" if a.plant_x is not None else "")
    print(f"P3PREFIX {a.label} steps={a.n + 1} t=0..{a.n} signals drv.t,{soe},{sout},{'/'.join(sorted(used_in))}"
          f"{plant} driven_bit_cycles={driven} violations={len(viol)}")
    print(f"P3PREFIX {'OK' if not viol else 'BAD'} {a.label}")
    return 0 if not viol else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
