#!/usr/bin/env python3
"""W11-JUDGE-D3 SWIM: the peer, a debug host (docs/plans/w11/judge-d3/PROFILE.md §2.7). An agent of d3sim (offline)
and of d3bench (on the pads of tb_host): it follows the row's script and reacts to the chip the way UM0470 lets a
debug host react. It does not judge: it reads a bit of the chip by its low time only, records what it read, and
ends the row early, with the reason, when a waiting time of §2.7 runs out. Blind to any firmware."""
import d3swim_spec as sp

L = "swim"


class GiveUp(Exception):
    pass


def _at(io, t):
    yield ("delay", max(1, t - io.now()))


def _low(io, tmo):
    """wait for the line to be low (at once if it is); False on the time-out"""
    if tmo < 1:
        tmo = 1
    return (yield ("level", lambda: io.get(L) == 0, tmo))


def _high(io, tmo, what):
    ok = yield ("level", lambda: io.get(L) == 1, tmo)
    if not ok:
        raise GiveUp(f"the line stays low for {tmo // 1000} us ({what})")


def _pull(io, ns):
    io.set(L, True)
    yield ("delay", ns)
    io.set(L, False)


def _bits(io, sw, bits, t_fall):
    """send bits, the first falling at t_fall; ends at the release of the last -> the fall of the last"""
    tf = t_fall
    for i, b in enumerate(bits):
        tf = t_fall + i * sw["per"]
        yield from _at(io, tf)
        yield from _pull(io, sw["t1"] if b else sw["t0"])
    return tf


def _sync(io, sw, what):
    """after the release of the entry sequence or of a reset: the chip's synchronisation frame -> the next instant
    at which a header may fall"""
    if not (yield from _low(io, sp.P_SYNC)):
        raise GiveUp(f"no synchronisation frame within {sp.P_SYNC // 1000} us after {what}")
    yield from _high(io, sp.P_HELD, "synchronisation frame")
    return io.now() + sw["lead"]


def _reset(io, sw, ns, t, active):
    yield from _at(io, t)
    yield from _pull(io, ns)
    if active:
        return (yield from _sync(io, sw, "the communication reset"))
    yield ("delay", sp.WATCH)
    return io.now()


def _ack(io, t_pb, what):
    """after the release of the pb bit -> (the chip's bit, its fall, its rise)"""
    if not (yield from _low(io, sp.P_ACK - (io.now() - t_pb))):
        raise GiveUp(f"no acknowledge bit within {sp.P_ACK // 1000} us after {what}")
    tf = io.now()
    yield from _high(io, sp.P_HELD, "acknowledge bit")
    return (1 if io.now() - tf < sp.ONE_MAX else 0), tf, io.now()


def _after(sw, tf, tr):
    """the next header after an acknowledge bit that fell at tf and rose at tr"""
    return max(tf + sw["per"] + sw["gap"], tr + sp.ARB_WIN)


def _command(io, sw, st, t, rep, name):
    """the frames of a command step, the first header at t -> ("ok" | "reset", next header instant, last ack)"""
    m = st["mods"]
    ack = None
    for f, (kind, val) in enumerate(sp.frames(st)):
        for attempt in range(sp.REPEATS + 1):
            bits = sp.frame_bits(kind, val, f in m["p"] and attempt == 0)
            if m["b"] is not None and m["b"][0] == f:
                j = m["b"][1]
                yield from _bits(io, sw, bits[:j], t)
                t = yield from _reset(io, sw, m["b"][2], t + j * sw["per"], True)
                return "reset", t, None
            t_pb = yield from _bits(io, sw, bits, t)
            a, tf, tr = yield from _ack(io, t_pb, f"frame {f} of {name}")
            ack = (tf, tr)
            t = _after(sw, tf, tr)
            if a:
                break
            rep["naks"] += 1
        else:
            raise GiveUp(f"frame {f} of {name} was refused {sp.REPEATS + 1} times")
    return "ok", t, ack


def _read(io, sw, st, ack, rep, name):
    """the data frames of a read after the acknowledge of @L -> (next header instant, forced: the instant is a
    cancel or an arbitration and is not moved)"""
    m = st["mods"]
    k, cancel, naked = 0, m["c"], set()
    last_f, last_r, chips = ack[0], ack[1], True
    while k < st["n"]:
        if cancel == k:
            t_c = last_f + (sp.CANCEL_CHIP if chips else sp.CANCEL_HOST)
            if not (yield from _low(io, t_c - 1 - io.now())):
                return t_c, True
            if t_c - io.now() <= sp.ARB_WIN:
                return t_c, True
            cancel = k + 1                     # the chip's frame began long before: take the byte, cancel after it
        else:
            if not (yield from _low(io, sp.P_DATA - (io.now() - last_f))):
                raise GiveUp(f"no data frame for byte {k} of {name} within {sp.P_DATA // 1000} us")
            if m["a"] == k:
                return io.now() + sw["arb"], True
        v = []
        for i in range(10):
            tf = io.now()
            yield from _high(io, sp.P_BIT, f"bit {i} of data byte {k}")
            tr = io.now()
            v.append(1 if tr - tf < sp.ONE_MAX else 0)
            if i < 9 and not (yield from _low(io, sp.P_BIT - (tr - tf))):
                raise GiveUp(f"the data frame of byte {k} of {name} ended after {i + 1} bits")
        nak = k in m["n"] and k not in naked
        last_f = max(tf + sw["per"], tr + sp.ARB_WIN)
        yield from _at(io, last_f)
        yield from _pull(io, sw["t0"] if nak else sw["t1"])
        last_r, chips = io.now(), False
        rep["read"].append([k, sum(b << (9 - i) for i, b in enumerate(v)), 0 if nak else 1])
        if nak:
            naked.add(k)
        else:
            k += 1
    return _after(sw, last_f, last_r), False


def _script(io, row, rep):
    sw = row["sw"]
    active = False
    t = io.now() + 1
    for i, st in enumerate(row["steps"]):
        op = st["op"]
        name = f"step {i} ({op})"
        rep["step"] = i
        if op == "idle":
            t = max(t, io.now()) + st["us"] * 1000
        elif op == "ent":
            yield from _at(io, t)
            yield from _pull(io, sp.ENT_LOW)
            for hi, lo in sp.ENTRY[st["v"]]:
                yield ("delay", hi)
                yield from _pull(io, lo)
            if st["v"] == "ok":
                t = yield from _sync(io, sw, "the entry sequence")
                active = True
            else:
                yield ("delay", sp.WATCH)
                t = io.now()
        elif op == "rst":
            t = yield from _reset(io, sw, st["ns"], t, active)
        elif not active:                       # a command in OFF: sent once; nothing must come
            yield from _bits(io, sw, sp.frame_bits("cmd", 0), t)
            yield ("delay", sp.WATCH)
            t = io.now()
        else:
            how, t, ack = yield from _command(io, sw, st, t, rep, name)
            if how == "ok" and op == "r":
                t, _ = yield from _read(io, sw, st, ack, rep, name)
    rep["step"] = len(row["steps"])


def run(io, row, rep):
    rep.update(done=False, gave_up=None, t_end=None, read=[], naks=0, step=0)
    try:
        yield from _script(io, row, rep)
        rep["done"] = True
    except GiveUp as e:
        rep["gave_up"] = f"step {rep['step']}: {e}"
    rep["t_end"] = io.now()
