#!/usr/bin/env python3
"""W11-JUDGE-D3 SWIM: synthetic runs written from the PROFILE (docs/plans/w11/judge-d3/PROFILE.md §2): the reference
device (d3swim_ref, with its knobs) against the debug host (d3swim_host) in the offline simulator (d3sim), given as the
pad view, the result and the plan a bench run gives the judge. No chip, no firmware."""
import d3sim
import d3util as cu
import d3swim_host
import d3swim_ref
import d3swim_spec as sp

LINES = {"swim": ("od", 3)}
START_NS = 200_000                       # stands for START (edge 0 is time 0)
TAIL_NS = cu.END_AFTER * cu.CLK_NS
PLAN = {"plan": "synth", "rx_format": dict(sp.REF_RX), "tx_format": dict(sp.REF_TX)}


def _result(sim, prep, end, t_end, pops, left, pushes, ref=None, over=None):
    peer = dict(prep)
    peer["error"] = sim.errors[0] if sim.errors else None
    r = {"complete": True, "error": None, "peer": peer, "pops": pops,
         "drives": [list(x) for x in sim.bus.log if x[0] <= end], "pushes": pushes,
         "finish": {"flags": 0, "chip_stat": 0, "hif_err": 0, "cores": {}, "tx_left": left},
         "padmon": {"errors": []}, "s_r": START_NS // cu.CLK_NS,
         "info": {"end_cycle": (t_end - START_NS) // cu.CLK_NS, "fixed": dict(cu.PLAN_FIXED)}}
    if ref is not None:
        r["ref"] = ref
    if over:
        r["over_budget"], r["budget"] = True, over
    return r


def run(row, knobs=None, rt=100_000, t_max=4 * 10**9):
    """-> (pad wave, result, plan, info)"""
    sim = d3sim.Sim(LINES)
    ioc, iop = sim.io("chip"), sim.io("peer")
    link, crep, prep = d3swim_ref.Link(row["mem"], rt), {}, {}
    sim.add("device", d3swim_ref.run(ioc, link, crep, knobs), ioc)
    sim.add("debug host", d3swim_host.run(iop, row, prep), iop, START_NS + sp.PEER_T0_CYCLES * cu.CLK_NS)
    t = sim.run(t_max)
    t_end = prep.get("t_end")
    if t_end is None:
        raise RuntimeError(f"the debug host did not end within {t_max} ns: {sim.errors}")
    end = t_end + TAIL_NS
    sim.bus.log = [x for x in sim.bus.log if x[0] <= end]
    used = crep.get("used", 0)
    left = sum(1 for a in link.answers[used:] if a[0] <= end)
    res = _result(sim, prep, end, t_end, list(link.words),
                  left, [sp.tx_word(a[1], sp.REF_TX) for a in link.answers if a[0] <= end],
                  ref={"words": list(link.words), "answers": [a[1] for a in link.answers], "left": left,
                       "active": crep.get("active"), "sent": crep.get("sent")})
    return sim.pad_wave(end), res, dict(PLAN), {"t_end": t_end, "errors": sim.errors, "t": t,
                                                "line": list(sim.bus.changes["swim"])}


def duration_cycles(row):
    """the row's reference duration D in chip cycles after START (PROFILE §1, run length)"""
    _, res, _, info = run(row)
    if info["errors"] or not res["peer"]["done"]:
        raise RuntimeError(f"reference run of {row['key']}: {info['errors']} {res['peer'].get('gave_up')}")
    return (info["t_end"] - START_NS + cu.CLK_NS - 1) // cu.CLK_NS


def silent(row):
    """a chip that never pulls anything, with the debug host on the bench -> (pad wave, result, plan)"""
    sim = d3sim.Sim(LINES)
    iop, prep = sim.io("peer"), {}
    sim.add("debug host", d3swim_host.run(iop, row, prep), iop, START_NS + sp.PEER_T0_CYCLES * cu.CLK_NS)
    sim.run(4 * 10**9)
    end = prep["t_end"] + TAIL_NS
    return sim.pad_wave(end), _result(sim, prep, end, prep["t_end"], [], 0, []), dict(PLAN)
