#!/usr/bin/env python3
"""W11-JUDGE-D3 AM2302: the peer, a reading host (docs/plans/w11/judge-d3/PROFILE.md §3.6). An agent of d3sim and
of d3bench. It sends the start signals of the row and listens; it does not judge. Blind to any firmware."""
import d3am_spec as sp

L = "sda"


def run(io, row, rep):
    rep.update(done=False, gave_up=None, t_end=None, steps=[], step=0)
    gap = row["sw"]["gap"] * sp.US
    t = io.now() + 1
    for i, st in enumerate(row["steps"]):
        rep["step"] = i
        if st["op"] == "idle":
            t = max(t, io.now()) + st["us"] * sp.US
            continue
        yield ("delay", max(1, t - io.now()))
        io.set(L, True)
        yield ("delay", st["us"] * sp.US)
        io.set(L, False)
        t_rel, n = io.now(), 0
        if not (yield ("level", lambda: io.get(L) == 0, sp.NO_RESP)):
            rep["steps"].append([i, "no response", 0])
            t = t_rel + gap
            continue
        while True:                            # the answer: to the end of its 42nd pull, or 300 us of high
            n += 1
            if not (yield ("level", lambda: io.get(L) == 1, sp.P_HELD)):
                rep["gave_up"] = f"step {i}: the line stays low for {sp.P_HELD // sp.US} us"
                rep["t_end"] = io.now()
                return
            t_rise = io.now()
            if n == sp.PULLS or not (yield ("level", lambda: io.get(L) == 0, sp.END_HIGH)):
                break
        rep["steps"].append([i, "answer", n])
        t = t_rise + gap
    rep["step"] = len(row["steps"])
    rep["done"] = True
    rep["t_end"] = io.now()
