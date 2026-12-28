#!/usr/bin/env python3
"""W11-JUDGE-D2 SD host: synthetic runs written from the PROFILE (docs/plans/w11/judge-d2/PROFILE.md §4): the
reference host (sd_ref, with its knobs) against the card model (sd_card) in the offline simulator (d2sim), given as
the pad view, the result and the plan a bench run gives the judge. Used by the offline tests, the calibration and
the row durations. No chip, no firmware. Standard library plus test/judges/vcd1.py."""
import d2sim
import sd_card
import sd_ref
import sd_spec as sp

LINES = {"clk": ("pp", 0, 0), "cmd": ("pp", 1, 1)}
TAIL_NS = 50_000


def run(row, knobs=None, t_max=4 * 10**9):
    """-> (pad wave, result, plan, info)"""
    sim = d2sim.Sim(LINES)
    ioh, ioc = sim.io("chip"), sim.io("peer")
    hrep, crep = {}, {}
    sim.add("host", sd_ref.run(ioh, row, hrep, knobs), ioh)
    sim.add("card", sd_card.run(ioc, row, crep), ioc)
    t = sim.run(t_max)
    end = (hrep.get("t_end") or t) + TAIL_NS
    peer = dict(crep)
    peer["error"] = sim.errors[0] if sim.errors else None
    result = {"complete": bool(hrep.get("done")), "error": None if hrep.get("done") else "the reference host did not end",
              "peer": peer, "pops": list(hrep.get("rx") or []), "drives": [list(x) for x in sim.bus.log],
              "finish": {"flags": 0, "chip_stat": 0, "hif_err": 0, "cores": {}}, "padmon": {"errors": []},
              "ref": {k: v for k, v in hrep.items()}}
    return sim.pad_wave(end), result, {"plan": "synth", "rx_format": dict(sp.REF_FORMAT)}, \
        {"t_end": hrep.get("t_end"), "errors": sim.errors, "lines": {n: list(c) for n, c in sim.bus.changes.items()}}


def duration_cycles(row, start_ns=2000):
    """the row's reference duration D in chip cycles after START (PROFILE §1 run length)"""
    _, _, _, info = run(row)
    if info["errors"] or info["t_end"] is None:
        raise RuntimeError(f"reference run of {row['key']}: {info}")
    return (info["t_end"] - start_ns + 24) // 25


def silent(row, ns=3_000_000):
    """a chip that never drives anything, with the card model on the bench -> (pad wave, result, plan)"""
    sim = d2sim.Sim(LINES)
    ioc = sim.io("peer")
    crep = {}
    sim.add("card", sd_card.run(ioc, row, crep), ioc)
    sim.run(ns)
    peer = dict(crep)
    peer["error"] = sim.errors[0] if sim.errors else None
    result = {"complete": True, "error": None, "peer": peer, "pops": [], "drives": [list(x) for x in sim.bus.log],
              "finish": {"flags": 0, "chip_stat": 0, "hif_err": 0, "cores": {}}, "padmon": {"errors": []},
              "over_budget": True, "budget": ns // 25}
    return sim.pad_wave(ns), result, {"plan": "synth", "rx_format": dict(sp.REF_FORMAT)}
