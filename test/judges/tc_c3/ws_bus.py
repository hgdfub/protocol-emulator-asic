#!/usr/bin/env python3
"""W11-JUDGE-C3 WS2812 forwarding pixel: the line view and the spec-derived checks (docs/plans/w11/judge-c3/PROFILE.md
3.4, 3.6, 3.9). Written from the Worldsemi WS2812B data sheet (raw/ws2812b-excerpt.txt, 'WSB Lnn'); no firmware was
read. Standard library plus test/judges/vcd1.py.

View: din = ui_in[0] (the controller), dout = uo_out[4] (the chip).
check(): every DOUT pulse is put to the DIN bit whose rise is the last one at or before the pulse's rise (within that
bit's period); then
  seq    P3 (no pulse in a frame's first 24 bits), P9 (one pulse per forwarded bit, none elsewhere), the value of each
         pulse by the B windows = the bit
  tim    P4 (0 < DOUT rise - DIN rise <= 300 ns), P5 (high time in the window of the bit's value), P7 (low to the
         next forwarded pulse in the window)
  shape  P6 (project rule: high time within 75 ns of typical)
  drv    every other pad quiet
  harness  the controller's own output: every DIN pulse where and as long as the row says, from peer time 0 + 7 ns
Bounds carry the 1-ns measuring tolerance of PROFILE 1 (cu.TOL); the controller check is exact."""
import bisect
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(1, os.path.join(HERE, ".."))
import c3util as cu  # noqa: E402
import ws_spec as ws  # noqa: E402
import vcd1  # noqa: E402

DIN, DOUT = "ui_in_0", "uo_out_4"
QUIET_UO = (0, 1, 2, 3, 5, 6)
PEER_START_CYCLES = 2000      # PROFILE 1
CLK_NS = 25


def view(pw):
    return vcd1.Wave({"din": pw.changes(DIN), "dout": pw.changes(DOUT)}, pw.end_time)


def din_plan(row, t0):
    """the controller's pulses the row asks for, first rise at t0: [(frame, bit number from 1, value, rise, fall)]"""
    t0h, t0l, t1h, t1l = row["t"]
    out, t = [], t0
    for fi, f in enumerate(row["frames"]):
        for j, b in enumerate(f["bits"]):
            hi, lo = (t1h, t1l) if b else (t0h, t0l)
            out.append((fi, j + 1, b, t, t + hi))
            t += hi + (row["gap_us"] * 1000 if j == len(f["bits"]) - 1 else lo)
    return out


def check(bw, pw, row, result):
    tol = cu.TOL
    end = bw.end_time
    din = cu.intervals(bw.changes("din"), end, 1)
    dout = cu.intervals(bw.changes("dout"), end, 1)
    seq, tim, shape, har = [], [], [], []
    t0h, t0l, t1h, t1l = row["t"]
    # ---- the controller (harness)
    s_r = (result or {}).get("s_r")
    if not isinstance(s_r, int):
        har.append("result.json has no START cycle (s_r)")
        t0 = din[0][0] if din else 0
    else:
        t0 = (s_r + PEER_START_CYCLES) * CLK_NS + ws.PHASE_NS
    plan = din_plan(row, t0)
    if bw.changes("din")[0][1] != 0:
        har.append("DIN is high at edge 0")
    if len(din) != len(plan):
        har.append(f"the controller gave {len(din)} DIN pulses, the row has {len(plan)} bits")
    else:
        for (fi, j, b, r, f), (gr, gf) in zip(plan, din):
            if (gr, gf) != (r, f):
                har.append(f"frame {fi} bit {j}: DIN high {gr}..{gf} ns, the row asks for {r}..{f} ns")
                break
    # ---- DOUT pulses to DIN bits
    rises = [p[3] for p in plan]
    per_bit = {}
    for ro, fo in dout:
        k = bisect.bisect_right(rises, ro) - 1
        if k < 0:
            seq.append(f"DOUT pulse at {ro} ns before the first DIN bit (P9)")
            continue
        fi, j, b, r, f = plan[k]
        last = j == len(row["frames"][fi]["bits"])
        if last and ro >= r + (t1h + t1l if b else t0h + t0l):
            seq.append(f"DOUT pulse at {ro} ns, {ro - r} ns after the last DIN bit of frame {fi}: outside any bit (P9)")
            continue
        per_bit.setdefault(k, []).append((ro, fo))
    delays, highs = [], {0: [], 1: []}
    single = {}
    for k, (fi, j, b, r, f) in enumerate(plan):
        ps = per_bit.get(k, [])
        if j <= ws.OWN_BITS:
            if ps:
                seq.append(f"frame {fi} bit {j}: DOUT pulse at {ps[0][0]} ns; the first 24 bits are the chip's own and "
                           f"are not passed on (P3)")
            continue
        if not ps:
            seq.append(f"frame {fi} bit {j}: not forwarded, no DOUT pulse (P9)")
            continue
        if len(ps) > 1:
            seq.append(f"frame {fi} bit {j}: {len(ps)} DOUT pulses at {[p[0] for p in ps][:4]} ns (P9)")
            continue
        ro, fo = ps[0]
        single[k] = (ro, fo)
        d, h = ro - r, fo - ro
        if not (d > 0 and d <= ws.TPLZ_NS + tol):
            tim.append(f"frame {fi} bit {j}: DOUT rises {d} ns after DIN; more than 0 and at most {ws.TPLZ_NS} ns (P4)")
        in0, in1 = (cu.within(h, *ws.WIN_H[v]) for v in (0, 1))
        val = 0 if in0 else 1 if in1 else (1 if h >= 600 else 0)
        if val != b:
            seq.append(f"frame {fi} bit {j}: a {b} forwarded as a {val} (DOUT high {h} ns)")
            continue
        if not (in0 or in1):
            tim.append(f"frame {fi} bit {j}: DOUT high {h} ns, outside {ws.WIN_H[b][0]}..{ws.WIN_H[b][1]} ns for a {b} (P5)")
        if abs(h - ws.NOM_H[b]) > ws.SHAPE_NS + tol:
            shape.append(f"frame {fi} bit {j}: DOUT high {h} ns for a {b}; reshaped means {ws.NOM_H[b] - ws.SHAPE_NS}.."
                         f"{ws.NOM_H[b] + ws.SHAPE_NS} ns (P6)")
        delays.append(d)
        highs[b].append(h)
    for k, (ro, fo) in single.items():
        fi, j, b, r, f = plan[k]
        if k + 1 in single and plan[k + 1][0] == fi:
            low = single[k + 1][0] - fo
            if not cu.within(low, *ws.WIN_L[b]):
                tim.append(f"frame {fi} bit {j}: DOUT low {low} ns behind a {b}; {ws.WIN_L[b][0]}..{ws.WIN_L[b][1]} ns (P7)")
    drv = cu.quiet_findings(pw, range(8), QUIET_UO)
    info = {"fwd_bits": len(delays), "fwd_expected": sum(1 for p in plan if p[1] > ws.OWN_BITS),
            "delay_ns": [min(delays), max(delays)] if delays else None,
            "high0_ns": [min(highs[0]), max(highs[0])] if highs[0] else None,
            "high1_ns": [min(highs[1]), max(highs[1])] if highs[1] else None, "dout_pulses": len(dout)}
    for lst in (seq, tim, shape, har):
        del lst[12:]
    return {"seq": seq, "tim": tim, "shape": shape, "drv": drv, "harness": har, "info": info}
