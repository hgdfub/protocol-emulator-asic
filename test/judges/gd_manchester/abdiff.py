#!/usr/bin/env python3
"""A/B stimulus diff of two pin logs (W11-J, role 辰): the evidence for G-D receipt rule (2), "B and A differ only
by the declared peer perturbation" (docs/plans/w9/gd/GD-FROZEN.md §3.3; PROTOCOL.md r1 §5: B = A with the first
frame's parity bit flipped, every host action and every other peer bit identical).

Pin log: the W6-C5 / r4 format of tools/gd/tests/cal/calplan.py (n UI UIO UO UIOO UIOE RSTN, change-only, 'start N',
'end N'), read with calplan.read_pinlog. Compared over the common samples [0, min(end_A, end_B)): every input bit
of the pads, i.e. ui_in[0..7] (host pins ui_in[5..7] included), uio_in[0..7] and rst_n. Outputs are the chip's
reaction and are not compared. diff_pinlogs(a, b, lo, hi) -> (ok, findings, report): ok iff the only input that
differs is ui_in[1] and all its differing samples lie in [lo, hi].

CLI: abdiff.py A/pins.txt B/pins.txt --lo-ns LO --hi-ns HI [--until-ns U] [--clk 25]
  LO, HI: ns after edge 0 (the first frame's parity bit start and end); converted to samples with the logs' 'off'
  (cycle = sample + off; a pad change at t ns shows in the first sample at or after t, samples half a clock after
  each rising edge), widened by one sample on each side.
  U: compare only up to this time (the run's end, before the host's result reads: with a working firmware B's RX
  FIFO holds one word less, so the host's reads of the results may differ; they are not stimulus).
Prints 'ABDIFF ...' report lines and 'ABDIFF verdict=OK|FAIL ...'; exit 0 iff OK."""
import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
FIELDS = ("ui", "uio", "uo", "uioo", "uioe", "rstn")
INPUTS = [("ui", k, f"ui_in[{k}]") for k in range(8)] + [("uio", j, f"uio_in[{j}]") for j in range(8)] + \
         [("rstn", 0, "rst_n")]


def _bit(vals, field, k):
    v = vals[FIELDS.index(field)]
    return None if v is None else (v >> k) & 1


def diff_spans(a, b, field, k):
    """[(first, last)] sample spans in [0, min end) where bit k of field differs between a and b"""
    end = min(a["end"], b["end"])
    times = sorted({n for n, _ in a["rows"]} | {n for n, _ in b["rows"]} | {0})
    ia = ib = 0
    va = vb = None
    spans = []
    for j, n in enumerate(times):
        if n >= end:
            break
        while ia < len(a["rows"]) and a["rows"][ia][0] <= n:
            va = _bit(a["rows"][ia][1], field, k)
            ia += 1
        while ib < len(b["rows"]) and b["rows"][ib][0] <= n:
            vb = _bit(b["rows"][ib][1], field, k)
            ib += 1
        nxt = min(times[j + 1] if j + 1 < len(times) else end, end)
        if va != vb:
            if spans and spans[-1][1] == n - 1:
                spans[-1] = (spans[-1][0], nxt - 1)
            else:
                spans.append((n, nxt - 1))
    return spans


def diff_pinlogs(a, b, lo, hi):
    f, rep = [], []
    for field, k, name in INPUTS:
        sp = diff_spans(a, b, field, k)
        if not sp:
            continue
        rep.append(f"ABDIFF input={name} differs in samples {sp[:6]}" + (" ..." if len(sp) > 6 else ""))
        if name != "ui_in[1]":
            f.append(f"{name} differs between A and B at sample {sp[0][0]}")
        elif sp[0][0] < lo or sp[-1][1] > hi:
            f.append(f"ui_in[1] differs at samples {sp[0][0]}..{sp[-1][1]}, outside the declared window {lo}..{hi}")
    if not rep:
        f.append("A and B have identical inputs: no perturbation")
    return not f, f, rep


def sample_of(t_ns, off, clk):
    """the first sample (taken half a clock after each rising edge, cycle = sample + off) at or after t_ns"""
    return math.ceil((t_ns - clk / 2) / clk) - off


def main(argv):
    sys.path.insert(0, os.path.join(REPO, "tools", "gd", "tests", "cal"))
    import calplan
    ap = argparse.ArgumentParser()
    ap.add_argument("a")
    ap.add_argument("b")
    ap.add_argument("--lo-ns", type=int, required=True)
    ap.add_argument("--hi-ns", type=int, required=True)
    ap.add_argument("--until-ns", type=int)
    ap.add_argument("--clk", type=int, default=25)
    x = ap.parse_args(argv)
    try:
        a, b = calplan.read_pinlog(x.a), calplan.read_pinlog(x.b)
        offa, offb = a["meta"]["off"], b["meta"]["off"]
        if offa != offb:
            raise ValueError(f"sample offsets differ: A off={offa}, B off={offb}")
        lo, hi = sample_of(x.lo_ns, offa, x.clk) - 1, sample_of(x.hi_ns, offa, x.clk) + 1
        if x.until_ns is not None:
            u = sample_of(x.until_ns, offa, x.clk)
            if u > min(a["end"], b["end"]):
                raise ValueError(f"--until-ns {x.until_ns} (sample {u}) is past the logs' ends {a['end']}, {b['end']}")
            a, b = dict(a, end=u), dict(b, end=u)
        ok, f, rep = diff_pinlogs(a, b, lo, hi)
    except Exception as e:  # noqa: BLE001 - an unreadable input is a FAIL, never a pass
        print(f"ABDIFF verdict=FAIL error={type(e).__name__}: {e}")
        return 1
    for r in rep:
        print(r)
    print(f"ABDIFF window samples={lo}..{hi} (ns {x.lo_ns}..{x.hi_ns}, off={offa}) compared=0..{min(a['end'], b['end']) - 1} "
          f"start_A={a['start']} "
          f"start_B={b['start']} end_A={a['end']} end_B={b['end']}")
    print(f"ABDIFF verdict={'OK' if ok else 'FAIL'}" + (f" findings={'; '.join(f)}" if f else ""))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
