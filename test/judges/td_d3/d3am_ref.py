#!/usr/bin/env python3
"""W11-JUDGE-D3 AM2302: the reference sensor (docs/plans/w11/judge-d3/PROFILE.md §3.4), an agent of d3sim (the
source "chip") and of d3bench (peer calibration: the source "ref"). A behavioural model of A1-A9 with the typical
times of Table 6, blind to any firmware; the knobs make it wrong in one way at a time (d3enum, the calibration).
Knobs added after the first blind round, each for one context (ctx: "first" the first start of the run, "answer"
the start after an answer, "short" the start after a start that was too short): th_ctx / max_ctx (a threshold or a
longest start of its own in that context), deaf (not looking for so many us after the end pull or after a short
start; a low still there afterwards is measured from then), spur (after so many us of idle line in that context
it falls into a response), and the fault short:acc (the low times of short starts add up).
Knobs added after the second blind round, each for one thing before a start signal (d3enum.BEFORE: "first", "idle"
an idle line of 3.2 ms or more, "s50" / "s200" / "s400" a short start under 100 us, under 300 us, longer, "answer";
"any" for all of them): ans_bef (a start whose low is in the band (lo, hi) us is answered there), no_bef (a start
in the band is not answered there), deaf_bef (not looking for so many us after that event), acc_under (the lows
of short starts under so many us add up) and acc_keep (a longer short start between them does not clear the sum)."""
import d3am_spec as sp

L = "sda"
DEF = {"tgo": sp.TGO[1], "trel": sp.TREL[1], "treh": sp.TREH[1], "tlow": sp.TLOW[1], "th0": sp.TH0[1],
       "th1": sp.TH1[1], "ten": sp.TEN[1], "th_start": 600 * sp.US, "max_start": None, "faults": (), "bflip": None,
       "th_ctx": None, "max_ctx": None, "deaf": None, "spur": None,
       "ans_bef": None, "no_bef": None, "deaf_bef": None, "acc_under": None, "acc_keep": False}


def run(io, tx, rep, knobs=None):
    """tx: the TX words pushed before START (consumed from the front)"""
    k = dict(DEF)
    k.update(knobs or {})
    bad = set(k) - set(DEF)
    if bad:
        raise ValueError(f"knobs {sorted(bad)}")
    F = set(k["faults"])
    tx = list(tx)
    rep.update(words=[], left=len(tx))
    th_start = 40 * sp.US if "short:forbidden" in F else 900 * sp.US if "start:above-max" in F else k["th_start"]
    acc, last, spur = 0, None, False
    ctx, lowsum, wake, spurred = "first", 0, False, False
    deaf, sp_idle = k["deaf"] or {}, k["spur"] or {}
    ANS, NO, DEAFB = k["ans_bef"] or {}, k["no_bef"] or {}, k["deaf_bef"] or {}
    prev, last_end, accsum = "first", 0, 0     # what came before the next start, and when it ended

    def pull(ns):
        io.set(L, True)
        yield ("delay", ns)
        io.set(L, False)

    while True:
        if "idle:forbidden-end" in F and last is not None and not spur:
            if not (yield ("edge", L, 0, 150 * sp.US)):
                spur = True
                yield ("delay", 1)
                yield from pull(50 * sp.US)
                continue
        elif wake and io.get(L) == 0:
            pass                               # the wrong device looks again: the line is low already
        elif ctx in sp_idle and not spurred:
            if not (yield ("edge", L, 0, sp_idle[ctx] * sp.US)):
                spurred = True                 # the wrong device: its idle timer ran over
                yield ("delay", 1)
                yield from pull(k["trel"])
                continue
        else:
            yield ("edge", L, 0, None)
        wake = False
        tf = io.now()
        if "idle:forbidden" in F and not spur:
            spur = True
            if not (yield ("edge", L, 1, 100 * sp.US)):
                yield ("delay", 1)
                yield from pull(20 * sp.US)    # inside the host's start signal: on the pad, not on the line
        yield ("level", lambda: io.get(L) == 1, None)
        dur = raw = io.now() - tf
        idle = tf - last_end
        bef = "idle" if idle >= 3200 * sp.US else prev
        ans, no = ANS.get(bef, ANS.get("any")), NO.get(bef, NO.get("any"))
        mx = (k["max_ctx"] or {}).get(ctx, k["max_start"])
        if mx is not None and dur > mx:
            continue                           # the wrong device: its timer has run over
        if "short:acc" in F:
            dur += lowsum                      # the wrong device: the low of the short start before is not forgotten
        if k["acc_under"] and raw < k["acc_under"] * sp.US:
            accsum += raw                      # the wrong device: short lows under this length add up
            dur = accsum
        elif not k["acc_keep"]:
            accsum = 0
        short = dur < (k["th_ctx"] or {}).get(ctx, th_start)
        if ans and ans[0] * sp.US <= raw < ans[1] * sp.US:
            short = False                      # the wrong device: a start of this length is answered here
        if no and no[0] * sp.US <= raw < no[1] * sp.US:
            short = True                       # the wrong device: a start of this length is not answered here
        last_end = io.now()
        if short:
            prev = "s50" if raw < 100 * sp.US else "s200" if raw < 300 * sp.US else "s400"
            if prev in DEAFB:
                yield ("delay", DEAFB[prev] * sp.US)
                wake = True
            if "short:state-kept" in F:
                del tx[:2]
                rep["left"] = len(tx)
            lowsum, ctx = dur, "short"
            if "short" in deaf:
                yield ("delay", deaf["short"] * sp.US)
                wake = True
            continue
        lowsum, ctx, accsum = 0, "answer", 0
        if "words:state-kept" in F and last is not None:
            h, t = last
        elif len(tx) >= 2:
            h, t = tx[0], tx[1]
            del tx[:2]
        else:
            continue
        last = (h, t)
        rep["left"] = len(tx)
        if "start:omitted" in F:
            continue
        if "words:inverted" in F:
            h, t = t, h
        b4 = [h >> 8, h & 0xFF, t >> 8, t & 0xFF]
        cs = sum(b4) & 0xFF
        if "checksum:omitted" in F:
            cs = 0
        elif "checksum:inverted" in F:
            cs ^= 0xFF
        elif "checksum:inverted-xor" in F:
            cs = b4[0] ^ b4[1] ^ b4[2] ^ b4[3]
        elif "checksum:omitted-byte" in F:
            cs = sum(b4[:3]) & 0xFF
        elif "checksum:state-kept" in F:
            cs = acc = (acc + cs) & 0xFF
        v = h << 24 | t << 8 | cs
        bits = [(v >> (39 - i)) & 1 for i in range(40)]
        if k["bflip"] is not None:
            bits[k["bflip"]] ^= 1
        if "bits:omitted" in F:
            bits = bits[:-1]
        if "bits:twice" in F:
            bits = bits + bits[-1:]
        yield ("delay", k["tgo"])
        yield from pull(k["trel"])
        yield ("delay", k["treh"])
        for b in bits:
            yield from pull(k["tlow"])
            yield ("delay", k["th1"] if b else k["th0"])
        if "end:omitted" not in F:
            yield from pull(k["ten"])
        if "end:twice" in F:
            yield ("delay", 26 * sp.US)
            yield from pull(k["ten"])
        if "rx:omitted" not in F:
            rep["words"].append(cs ^ 1 if "rx:inverted" in F else cs)
            if "rx:twice" in F:
                rep["words"].append(cs)
        if "ready:omitted" in F:
            yield ("delay", 200 * sp.US)
        prev, last_end = "answer", io.now()
        if "answer" in deaf:
            yield ("delay", deaf["answer"] * sp.US)
            wake = True
        if "answer" in DEAFB:
            yield ("delay", DEAFB["answer"] * sp.US)
            wake = True
