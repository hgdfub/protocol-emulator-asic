#!/usr/bin/env python3
"""W11-JUDGE-D2 serial bus: synthetic runs written from the PROFILE (docs/plans/w11/judge-d2/PROFILE.md §4): the
reference controller (iec_ref, with its knobs) against the device model (iec_dev) in the offline simulator (d2sim),
given as the pad view, the result and the plan a bench run gives the judge. No chip, no firmware."""
import d2sim
import iec_dev
import iec_ref
import iec_spec as sp

LINES = {"atn": ("od", 4), "clk": ("od", 5), "data": ("od", 6)}
TAIL_NS = 200_000


def run(row, knobs=None, t_max=4 * 10**9):
    """-> (pad wave, result, plan, info)"""
    sim = d2sim.Sim(LINES)
    ioh = sim.io("chip")
    hrep, drep = {}, {}
    sim.add("controller", iec_ref.run(ioh, row, hrep, knobs), ioh)
    for name, gen, io in iec_dev.agents(lambda: sim.io("peer"), row, drep):
        sim.add(name, gen, io)
    t = sim.run(t_max)
    end = (hrep.get("t_end") or t) + TAIL_NS
    peer = dict(drep)
    peer["error"] = sim.errors[0] if sim.errors else None
    result = {"complete": bool(hrep.get("done")),
              "error": None if hrep.get("done") else "the reference controller did not end",
              "peer": peer, "pops": list(hrep.get("words") or []), "drives": [list(x) for x in sim.bus.log],
              "finish": {"flags": 0, "chip_stat": 0, "hif_err": 0, "cores": {}}, "padmon": {"errors": []},
              "ref": {k: v for k, v in hrep.items()}}
    return sim.pad_wave(end), result, {"plan": "synth", "rx_format": dict(sp.REF_RX), "tx_format": dict(sp.REF_TX)}, \
        {"t_end": hrep.get("t_end"), "errors": sim.errors, "lines": {n: list(c) for n, c in sim.bus.changes.items()}}


def duration_cycles(row, start_ns=2000):
    """the row's reference duration D in chip cycles after START (PROFILE §1 run length): always the default
    reference controller's, whatever the row's ref= switch says"""
    _, _, _, info = run(dict(row, ref={}))
    if info["errors"] or info["t_end"] is None:
        raise RuntimeError(f"reference run of {row['key']}: {info}")
    return (info["t_end"] - start_ns + 24) // 25


def silent(row, ns=3_000_000):
    """a chip that never pulls anything, with the device model on the bench -> (pad wave, result, plan)"""
    sim = d2sim.Sim(LINES)
    drep = {}
    for name, gen, io in iec_dev.agents(lambda: sim.io("peer"), row, drep):
        sim.add(name, gen, io)
    sim.run(ns)
    peer = dict(drep)
    peer["error"] = sim.errors[0] if sim.errors else None
    result = {"complete": True, "error": None, "peer": peer, "pops": [], "drives": [list(x) for x in sim.bus.log],
              "finish": {"flags": 0, "chip_stat": 0, "hif_err": 0, "cores": {}}, "padmon": {"errors": []},
              "over_budget": True, "budget": ns // 25}
    return sim.pad_wave(ns), result, {"plan": "synth", "rx_format": dict(sp.REF_RX), "tx_format": dict(sp.REF_TX)}
