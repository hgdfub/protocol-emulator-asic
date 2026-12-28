#!/usr/bin/env python3
"""Pad-view checks (W3 plan WP5b-0 items 5 and 6). Standard library only.

open-drain (design v1 Appendix B "开漏推高"): an open-drain pad uio_j is never driven high: uio_oe_j = 1 and
  uio_out_j = 1 in the same cycle is a violation. Reported once per interval, at its first cycle.
toggle (isa.md §10.10, frozen at A1, S21): observed pads are uo_out_0..6 (value) and every uio_j as the pair
  (uio_oe_j, uio_out_j); an edge is a cycle whose value or pair differs from the previous cycle; consecutive
  edges of one pad must be >= 2 cycles apart. Closed exemption list. An exempt edge is not judged itself, but it
  is still the previous edge for the next one ("Every pad value is held for at least 2 cycles", isa.md:9440;
  "An edge before the window is counted", :9451). Reading adopted 2026-11-14 from channel-2 case 6/r10; the
  first version dropped exempt edges altogether (recorded in the TDD receipt; to the owner in the §13 batch):
    - chip reset: every cycle in a rst_n-low interval [first, last] and the 2 cycles after it;
    - LISTEN_PORT (ui_in[4] changing at the port in cycle p): cycles p+2 and p+3;
    - CORE_RESET, VPIN_OD, XBAR, LISTEN_CTL, MODE in cycle h: cycles h+1 and h+2, all pads (ruling 6w-1: their
      "pads" field is informative);
    - CHIP_RESET as an event exempts nothing: a chip reset is judged through rst_n_low only (ruling 6w-2,
      docs/plans/w3-cal-ch2/wp8b-a-rulings.txt; W3 WP8b B5; the first version gave it an OP window);
    - CLEAR_LATCH in cycle h: cycles h+1 and h+2, only for the pads listed (those selecting ATTN).
  Every exempt edge is reported (isa.md §10.10 "each reported by the script"): toggle_report() returns the
  violations and the exemptions; the CLI prints one "exempt:" line per exempt edge (W3 WP8b B5, brief 6w).
  Not covered: the k_trace = 0 simulation-only exclusion of isa.md §10.10 (no such runs in W3); uo_out_7 (MISO of
  the host link) is not in the model's pad view (ruling 6w-3).

CLI: pads.py toggle|open-drain CASE.vcd CASE.cfg.json  (contract C1-C3 of docs/plans/w3-cal-ch2/BRIEF-CH2.txt)
  First runs the check on a built-in known-bad input (negative control, design v1 §6.2): if that is not red,
  exit 3. Then prints one line per violation and PASS or FAIL. Exit 0 pass, 1 violations, 2 usage or input error.
"""
import bisect
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import vcd1  # noqa: E402

OPS_ALL_PADS = {"CORE_RESET", "VPIN_OD", "XBAR", "LISTEN_CTL", "MODE"}
OPS = OPS_ALL_PADS | {"LISTEN_PORT", "CLEAR_LATCH", "CHIP_RESET"}


def _sampler(wave, name, clk_ns):
    ch = wave.changes(name)
    for t, _ in ch:
        if t % clk_ns:
            raise ValueError(f"{name}: change at {t} ns is not on a cycle boundary (clk {clk_ns} ns)")
    cycles = [t // clk_ns for t, _ in ch]
    vals = [v for _, v in ch]
    return lambda c: vals[bisect.bisect_right(cycles, c) - 1]


def _n_cycles(wave, clk_ns):
    return wave.end_time // clk_ns + 1


def open_drain_violations(wave, clk_ns, od_pads):
    out = []
    for pad in od_pads:
        j = pad.split("_")[-1]
        oe, o = _sampler(wave, f"uio_oe_{j}", clk_ns), _sampler(wave, f"uio_out_{j}", clk_ns)
        inside = False
        for c in range(_n_cycles(wave, clk_ns)):
            bad = oe(c) == 1 and o(c) == 1
            if bad and not inside:
                out.append((pad, c))
            inside = bad
    return out


def judge_open_drain_violations(wave, lines):
    """Judge view: an open-drain line the chip drives high (<line>__oe = 1 and <line>__out = 1)."""
    out = []
    for line in lines:
        times = sorted({t for s in ("__oe", "__out") for t, _ in wave.changes(line + s)})
        inside = False
        for t in times:
            bad = wave.value_at(line + "__oe", t) == 1 and wave.value_at(line + "__out", t) == 1
            if bad and not inside:
                out.append((line, t))
            inside = bad
    return out


def _pads(wave, clk_ns):
    names = set(wave.names())
    pads = {}
    for k in range(7):
        if f"uo_out_{k}" in names:
            s = _sampler(wave, f"uo_out_{k}", clk_ns)
            pads[f"uo_out_{k}"] = s
    for j in range(8):
        if f"uio_oe_{j}" in names and f"uio_out_{j}" in names:
            oe, o = _sampler(wave, f"uio_oe_{j}", clk_ns), _sampler(wave, f"uio_out_{j}", clk_ns)
            pads[f"uio_{j}"] = (lambda oe, o: lambda c: (oe(c), o(c)))(oe, o)
    if not pads:
        raise ValueError("pad view has no uo_out or uio pads")
    return pads


def _exempt(events, rst_low):
    """-> (every: {cycle: reason}, per_pad: {pad: {cycle: reason}})."""
    every, per_pad = {}, {}
    for first, last in rst_low:
        for c in range(first, last + 3):
            every.setdefault(c, f"rst_n low {first}-{last}")
    for e in events:
        op, c = e.get("op"), e.get("cycle")
        if op not in OPS or not isinstance(c, int):
            raise ValueError(f"unknown or malformed event {e!r}")
        if op == "CHIP_RESET":
            continue                                  # ruling 6w-2: judged through rst_n_low
        why = f"{op} at cycle {c}"
        if op == "LISTEN_PORT":
            for x in (c + 2, c + 3):
                every.setdefault(x, why)
        elif op == "CLEAR_LATCH":
            for p in e.get("pads", []):
                for x in (c + 1, c + 2):
                    per_pad.setdefault(p, {}).setdefault(x, why)
        else:
            for x in (c + 1, c + 2):
                every.setdefault(x, why)
    return every, per_pad


def toggle_report(wave, clk_ns, events, rst_low):
    """-> (violations [(pad, cycle, gap)], exemptions [(pad, cycle, reason)])."""
    every, per_pad = _exempt(events, rst_low)
    out, ex = [], []
    n = _n_cycles(wave, clk_ns)
    for pad, s in _pads(wave, clk_ns).items():
        skip = dict(every)
        skip.update(per_pad.get(pad, {}))
        last = None
        prev = s(0)
        for c in range(1, n):
            cur = s(c)
            if cur != prev:
                if c in skip:
                    ex.append((pad, c, skip[c]))
                elif last is not None and c - last < 2:
                    out.append((pad, c, c - last))
                last = c
                prev = cur
    return sorted(out, key=lambda v: (v[1], v[0])), sorted(ex, key=lambda v: (v[1], v[0]))


def toggle_violations(wave, clk_ns, events, rst_low):
    return toggle_report(wave, clk_ns, events, rst_low)[0]


def _neg_control(check):
    clk = 20
    if check == "toggle":
        w = vcd1.Wave({"uo_out_0": [(0, 0), (3 * clk, 1), (4 * clk, 0)]}, 10 * clk)
        return bool(toggle_violations(w, clk, [], []))
    w = vcd1.Wave({"uio_in_0": [(0, 1)], "uio_out_0": [(0, 1)], "uio_oe_0": [(0, 0), (2 * clk, 1)]}, 5 * clk)
    return bool(open_drain_violations(w, clk, ["uio_0"]))


def main(argv):
    if len(argv) != 4 or argv[1] not in ("toggle", "open-drain"):
        print("usage: pads.py toggle|open-drain CASE.vcd CASE.cfg.json", file=sys.stderr)
        return 2
    check = argv[1]
    if not _neg_control(check):
        print(f"{check}: negative control NOT red: the check is broken", file=sys.stderr)
        return 3
    print(f"{check}: negative control red (as required)")
    try:
        cfg = json.loads(pathlib.Path(argv[3]).read_text())
        if cfg.get("view") != "pad" or not isinstance(cfg.get("clk_ns"), int):
            raise ValueError("cfg must have view = pad and an integer clk_ns")
        w = vcd1.parse_file(argv[2])
        if check == "toggle":
            v, ex = toggle_report(w, cfg["clk_ns"], cfg.get("events", []), cfg.get("rst_n_low", []))
            lines = [f"exempt: {p} edge at cycle {c} ({why})" for p, c, why in ex]
            lines += [f"{p}: edge at cycle {c}, {g} cycle(s) after the previous counted edge" for p, c, g in v]
        else:
            v = open_drain_violations(w, cfg["clk_ns"], cfg.get("open_drain", []))
            lines = [f"{p}: driven high (oe = 1, out = 1) from cycle {c}" for p, c in v]
    except (ValueError, OSError, vcd1.VcdError) as e:
        print(f"{check}: input error: {e}", file=sys.stderr)
        return 2
    for line in lines:
        print(line)
    print(f"{check}: {'FAIL' if v else 'PASS'} ({len(v)} violation(s))")
    return 1 if v else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
