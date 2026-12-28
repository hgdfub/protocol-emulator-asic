#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""W6 plan §3 row 2d: the three numbers the pre-run R0 sets for the A3 round, and their use at A3 (W6-F1 item N12,
2026-12-01; algorithms approved by the owner 2026-12-01, v1:316, :324). Python standard library only.

  IR hint threshold     = R0 worst static IR drop x 3
  gds wall-clock budget = ceil(R0 gds wall clock x 1.5), at most 21600 s (6 h)
  pull-back size limit  = max(2 x R0 pull-back pack bytes, 20 MB), at most 100 MB   (MB = 10^6 bytes)

Worst static IR drop: the largest 'Worstcase IR drop: <v> V' over every net block ('Net : <name>') of the run's
irdrop.rpt (LibreLane 3.1.0.dev3 OpenROAD.IRDropReport, runs/wokwi/<n>-openroad-irdropreport/irdrop.rpt: one block per
VDD and per GND net). LibreLane's metric ir__drop__worst parses only the first block (VPWR); when --metrics is given
with --ir-rpt the two must agree on VPWR (else exit 1), when only --metrics is given the value is VPWR only and the
output says so.

usage:
  row2d.py ir    --ir-rpt FILE                     the IR capture: per-net worst drops and the worst
  row2d.py set   [--ir-rpt FILE] [--metrics FILE] --gds-wall-s S --pack-bytes B --out LIMITS.json
  row2d.py judge --limits LIMITS.json (--ir-rpt FILE | --metrics FILE) --gds-wall-s S --pack-bytes B
Summary lines:
  ROW2D IR worst_V=<v> net=<net> nets=<net:v,...>
  ROW2D SET ir_worst_V=<v> (<net>|VPWR only) ir_threshold_V=<v> gds_budget_s=<n> pull_limit_bytes=<n>
  ROW2D JUDGE ir=within|HINT gds_wall=within|OVER pack=within|OVER
judge never fails the gate (row 2d: IR above the threshold is a hint that is reported; a gds wall clock above the
budget re-prices the machine-time account; a pack above the limit means: pull back only the row-8 small files).
exit 0 done; 1 inputs disagree (set); 2 unreadable or malformed inputs, usage."""
import argparse
import json
import math
import re
import sys

IR_FACTOR = 3
GDS_FACTOR = 1.5
GDS_CAP_S = 6 * 3600
MB = 1000 * 1000
PULL_FLOOR = 20 * MB
PULL_CAP = 100 * MB
FORMAT = "protoemu-row2d-v1"

NET_RX = re.compile(r"^\s*Net\s*:\s*(\S+)\s*$", re.M)
WORST_RX = re.compile(r"^\s*Worstcase IR drop\s*:\s*([0-9.eE+-]+)\s*V\s*$", re.M)


class Row2dError(Exception):
    pass


def fmt(v):
    return f"{v:.6g}"


def parse_irdrop(text):
    """{net: worst IR drop in V} from an irdrop.rpt (or a log holding its blocks)."""
    heads = list(NET_RX.finditer(text))
    if not heads:
        raise Row2dError("no 'Net : <name>' block in the IR report")
    out = {}
    for i, h in enumerate(heads):
        end = heads[i + 1].start() if i + 1 < len(heads) else len(text)
        ws = WORST_RX.findall(text, h.end(), end)
        if len(ws) != 1:
            raise Row2dError(f"net {h.group(1)}: {len(ws)} 'Worstcase IR drop' lines in its block, want 1")
        if h.group(1) in out:
            raise Row2dError(f"net {h.group(1)} reported twice")
        try:
            v = float(ws[0])
        except ValueError:
            raise Row2dError(f"net {h.group(1)}: worst IR drop {ws[0]!r} is not a number")
        if not math.isfinite(v) or v < 0:
            raise Row2dError(f"net {h.group(1)}: worst IR drop {ws[0]} is not a finite non-negative number")
        out[h.group(1)] = v
    return out


def worst_ir(nets):
    return max(nets.values())


def _positive(v, what, allow_zero=False):
    if not isinstance(v, (int, float)) or not math.isfinite(v) or v < 0 or (v == 0 and not allow_zero):
        raise Row2dError(f"{what} must be a {'non-negative' if allow_zero else 'positive'} number (got {v!r})")


def ir_threshold(worst_v):
    _positive(worst_v, "R0 worst IR drop", allow_zero=True)
    return IR_FACTOR * worst_v


def gds_budget_s(r0_wall_s):
    _positive(r0_wall_s, "R0 gds wall clock")
    return min(math.ceil(GDS_FACTOR * r0_wall_s), GDS_CAP_S)


def pull_limit_bytes(r0_pack_bytes):
    _positive(r0_pack_bytes, "R0 pack size")
    return min(max(2 * int(r0_pack_bytes), PULL_FLOOR), PULL_CAP)


def _ir_inputs(rpt, metrics):
    """(worst V, net or 'VPWR only', per-net dict or None); raises Row2dError, or ValueError on disagreement."""
    nets = None
    if rpt:
        with open(rpt, encoding="utf-8", errors="replace") as f:
            nets = parse_irdrop(f.read())
    m = None
    if metrics:
        with open(metrics, encoding="utf-8") as f:
            mj = json.load(f)
        if "ir__drop__worst" not in mj:
            raise Row2dError(f"{metrics} has no ir__drop__worst")
        m = float(mj["ir__drop__worst"])
    if nets is None and m is None:
        raise Row2dError("give --ir-rpt or --metrics")
    if nets is not None and m is not None:
        first = next(iter(nets.items()))
        if abs(first[1] - m) > 1e-12:
            raise ValueError(f"IR report and metrics disagree: report {first[0]} {fmt(first[1])} V, "
                             f"metrics ir__drop__worst {fmt(m)} V")
    if nets is not None:
        w = worst_ir(nets)
        net = max(nets, key=lambda k: nets[k])
        return w, net, nets
    return m, "VPWR only", None


def main(argv):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_ir = sub.add_parser("ir")
    p_ir.add_argument("--ir-rpt", required=True)
    for name in ("set", "judge"):
        p = sub.add_parser(name)
        p.add_argument("--ir-rpt")
        p.add_argument("--metrics")
        p.add_argument("--gds-wall-s", type=float, required=True)
        p.add_argument("--pack-bytes", type=int, required=True)
        if name == "set":
            p.add_argument("--out", required=True)
        else:
            p.add_argument("--limits", required=True)
    a = ap.parse_args(argv)
    try:
        if a.cmd == "ir":
            with open(a.ir_rpt, encoding="utf-8", errors="replace") as f:
                nets = parse_irdrop(f.read())
            w = worst_ir(nets)
            net = max(nets, key=lambda k: nets[k])
            print(f"ROW2D IR worst_V={fmt(w)} net={net} nets=" + ",".join(f"{k}:{fmt(nets[k])}" for k in sorted(nets)))
            return 0
        w, net, nets = _ir_inputs(a.ir_rpt, a.metrics)
        if a.cmd == "set":
            lim = {"format": FORMAT,
                   "algorithms": "W6 plan §3 row 2d: IR x3; gds wall x1.5 <= 21600 s; pull max(2 x pack, 20 MB) <= 100 MB",
                   "ir_threshold_V": ir_threshold(w), "gds_budget_s": gds_budget_s(a.gds_wall_s),
                   "pull_limit_bytes": pull_limit_bytes(a.pack_bytes),
                   "r0": {"ir_worst_V": w, "ir_worst_net": net, "ir_per_net_V": nets,
                          "gds_wall_s": a.gds_wall_s, "pack_bytes": a.pack_bytes,
                          "ir_rpt": a.ir_rpt, "metrics": a.metrics}}
            with open(a.out, "w", encoding="utf-8") as f:
                json.dump(lim, f, indent=2, sort_keys=True)
                f.write("\n")
            print(f"ROW2D SET ir_worst_V={fmt(w)} ({net}) ir_threshold_V={fmt(lim['ir_threshold_V'])} "
                  f"gds_budget_s={lim['gds_budget_s']} pull_limit_bytes={lim['pull_limit_bytes']}")
            return 0
        with open(a.limits, encoding="utf-8") as f:
            lim = json.load(f)
        if lim.get("format") != FORMAT:
            raise Row2dError(f"{a.limits}: format {lim.get('format')!r}, want {FORMAT}")
        ir_hint = w > lim["ir_threshold_V"]
        gds_over = a.gds_wall_s > lim["gds_budget_s"]
        pack_over = a.pack_bytes > lim["pull_limit_bytes"]
        print(f"{'IR HINT' if ir_hint else 'IR within'}: worst static IR drop {fmt(w)} V ({net}) vs threshold "
              f"{fmt(lim['ir_threshold_V'])} V" + (" (hint only, reported; not a gate failure)" if ir_hint else ""))
        print(f"gds wall clock {a.gds_wall_s:g} s vs budget {lim['gds_budget_s']} s"
              + (": OVER (not a gate failure; re-price the machine-time account)" if gds_over else ": within"))
        print(f"pull-back pack {a.pack_bytes} bytes vs limit {lim['pull_limit_bytes']} bytes"
              + (": OVER, pull back only the small files of §3 row 8" if pack_over else ": within"))
        print(f"ROW2D JUDGE ir={'HINT' if ir_hint else 'within'} gds_wall={'OVER' if gds_over else 'within'} "
              f"pack={'OVER' if pack_over else 'within'}")
        return 0
    except ValueError as e:
        if isinstance(e, json.JSONDecodeError):
            print(f"row2d: {e}")
            return 2
        print(f"ROW2D refused: {e}")
        return 1
    except (OSError, Row2dError, KeyError) as e:
        print(f"row2d: {e}")
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
