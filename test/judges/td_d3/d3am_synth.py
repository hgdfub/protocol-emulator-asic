#!/usr/bin/env python3
"""W11-JUDGE-D3 AM2302: synthetic runs written from the PROFILE (docs/plans/w11/judge-d3/PROFILE.md §3): the
reference sensor (d3am_ref, with its knobs) against the reading host (d3am_host) in the offline simulator, given as the
pad view, the result and the plan a bench run gives the judge. No chip, no firmware."""
import d3am_host
import d3am_ref
import d3am_spec as sp
import d3sim
import d3util as cu

LINES = {"sda": ("od", 4)}
START_NS = 200_000
TAIL_NS = cu.END_AFTER * cu.CLK_NS
PLAN = {"plan": "synth"}


def _result(sim, prep, end, pops, left, ref=None):
    peer = dict(prep)
    peer["error"] = sim.errors[0] if sim.errors else None
    r = {"complete": True, "error": None, "peer": peer, "pops": pops,
         "drives": [list(x) for x in sim.bus.log if x[0] <= end],
         "finish": {"flags": 0, "chip_stat": 0, "hif_err": 0, "cores": {}, "tx_left": left},
         "padmon": {"errors": []}, "s_r": START_NS // cu.CLK_NS,
         "info": {"end_cycle": (prep["t_end"] - START_NS) // cu.CLK_NS, "fixed": dict(cu.PLAN_FIXED)}}
    if ref is not None:
        r["ref"] = ref
    return r


def run(row, knobs=None, t_max=4 * 10**9):
    """-> (pad wave, result, plan, info)"""
    sim = d3sim.Sim(LINES)
    ioc, iop = sim.io("chip"), sim.io("peer")
    crep, prep = {}, {}
    sim.add("sensor", d3am_ref.run(ioc, sp.tx_words(row), crep, knobs), ioc)
    sim.add("reading host", d3am_host.run(iop, row, prep), iop, START_NS + sp.PEER_T0_CYCLES * cu.CLK_NS)
    sim.run(t_max)
    if prep.get("t_end") is None:
        raise RuntimeError(f"the reading host did not end within {t_max} ns: {sim.errors}")
    end = prep["t_end"] + TAIL_NS
    sim.bus.log = [x for x in sim.bus.log if x[0] <= end]
    res = _result(sim, prep, end, list(crep["words"]), crep["left"],
                  ref={"words": list(crep["words"]), "left": crep["left"]})
    return sim.pad_wave(end), res, dict(PLAN), {"t_end": prep["t_end"], "errors": sim.errors}


def duration_cycles(row):
    _, res, _, info = run(row)
    if info["errors"] or not res["peer"]["done"]:
        raise RuntimeError(f"reference run of {row['key']}: {info['errors']} {res['peer'].get('gave_up')}")
    return (info["t_end"] - START_NS + cu.CLK_NS - 1) // cu.CLK_NS


def silent(row):
    """a chip that never pulls anything -> (pad wave, result, plan)"""
    sim = d3sim.Sim(LINES)
    iop, prep = sim.io("peer"), {}
    sim.add("reading host", d3am_host.run(iop, row, prep), iop, START_NS + sp.PEER_T0_CYCLES * cu.CLK_NS)
    sim.run(4 * 10**9)
    end = prep["t_end"] + TAIL_NS
    return sim.pad_wave(end), _result(sim, prep, end, [], len(sp.tx_words(row))), dict(PLAN)
