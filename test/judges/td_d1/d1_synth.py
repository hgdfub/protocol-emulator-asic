#!/usr/bin/env python3
"""W11-JUDGE-D1 ideal reader: the gated carrier a correct reader drives for a row, written from PROFILE.md 1.2-1.5,
2.2-2.3, 3.2-3.3 (docs/plans/w11/judge-d1/PROFILE.md), with switches for wrong behaviour. Two users: synth() makes a
whole synthetic run (pad wave, result, plan) for the offline tests and the calibration (cal/run_cal.py); the bench's
reference reader (d1_refreader.py, step hostcal) plays edges() on a pad. No firmware was read. Standard library,
vcd1, d1util, the two spec modules.

The script is a list of items [kind, value, label, extra]: kind 'on' = value RF periods of carrier (the first high
of the item is longer by extra ns), kind 'off' = value ns added to the low behind the last period. Labels:
  ('pu',)                      the field before the first command
  EM4305  ('ffs', k)  ('one', k, i)  ('zon', k, i)  ('zst', k, i)     first field stop; a 1; a 0's field and stop
  T55xx   ('sgap', k)  ('bit', k, i)  ('wgap', k, i)                   start gap; a bit's field; its write gap
  ('pause', k)                 the field between command k and the next
  ('tail',)                    the field behind the last command, to the end of the run
Time line (periods from peer time 0, d1util.timeline): the field comes on at 8; command k starts 50 periods before
its planned start when it is the first or a spaced one, and exactly its predecessor's pause behind it when queued.

fault (all optional): silent | bits {k: [bits]} | tim {name: periods} | item [(label, 'on'|'off_ns'|'extra'|'del',
value)] | pu periods | pause {k: periods} | drop_cmd k | T ns | half (period index, ns) | lowhalf (period index, ns) |
late_on | high0 | tail_stop ns | off_end | last_burst periods | pad name | pops [words] | rx_avail n | flags v |
hif_err v | short [[k, n]] | incomplete | peer_error text | mon 'drop'|'shift' | tx 'alter' | src 'raw' | plan_fmt F"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(1, os.path.join(HERE, ".."))
import vcd1  # noqa: E402
import d1util as du  # noqa: E402
import d1mon as mon  # noqa: E402
import em_spec  # noqa: E402
import t55_spec  # noqa: E402

SPEC = {"em4305": em_spec, "t55xx": t55_spec}
T_ON = 8                         # periods after peer time 0 at which the ideal reader turns the field on
EARLY = 50                       # periods before the planned start at which it starts a first or spaced command
S_R = 1450                       # START cycle of a synthetic run
PADS = ([f"ui_in_{k}" for k in range(5)] + [f"uio_in_{j}" for j in range(8)] + [f"uo_out_{k}" for k in range(7)]
        + [f"uio_out_{j}" for j in range(8)] + [f"uio_oe_{j}" for j in range(8)])
PLAN_FMT = {"head": [[{"f": "n", "w": 7}, {"f": "per", "w": 9, "shl": 7}], [{"f": "pause", "w": 16}]],
            "data": {"src": "wire", "per_word": 16, "word": [{"f": "d", "w": 16}]}, "tail": []}


def _cmd_items(proto, row, k, bits, tim):
    T = row["per"] * du.CLK_NS
    g = lambda n: tim.get(n, row[n])  # noqa: E731
    out = []
    if proto == "em4305":
        out.append(["off", g("ffs") * T, ("ffs", k), 0])
        for i, b in enumerate(bits):
            if b:
                out.append(["on", tim.get("one", em_spec.ONE), ("one", k, i), 0])
            else:
                out += [["on", g("on0"), ("zon", k, i), 0], ["off", g("stop") * T, ("zst", k, i), 0]]
    else:
        out.append(["off", g("sgap") * T, ("sgap", k), 0])
        for i, b in enumerate(bits):
            out += [["on", g("d1") if b else g("d0"), ("bit", k, i), 0], ["off", g("wgap") * T, ("wgap", k, i), 0]]
    return out


def script(proto, row, fault=None):
    """-> (items, run_end, t_on): the ideal reader's script; the end of the run and the time the field comes on,
    periods from peer time 0"""
    fault = fault or {}
    sp = SPEC[proto]
    tl = sp.timeline(row)
    per = row["per"]
    tim = fault.get("tim", {})
    t_on = tl["push"][0] + 20 if fault.get("late_on") else T_ON
    first = tl["start"][0] - EARLY
    items = [["on", fault.get("pu", first - t_on), ("pu",), 0]]
    pos = first                                        # periods from peer time 0, as planned (faults may move it)
    cmds = [c for k, c in enumerate(row["cmds"]) if k != fault.get("drop_cmd")]
    for k, c in enumerate(cmds):
        bits = fault.get("bits", {}).get(k, sp.wire_bits(c))
        items += _cmd_items(proto, row, k, bits, tim)
        pos += sp.length(c, row)
        if k + 1 < len(cmds):
            if cmds[k + 1]["q"]:
                n = sp.pause(c, per)
            else:
                n = tl["start"][k + 1] - EARLY - pos
            n = fault.get("pause", {}).get(k, n)
            items.append(["on", n, ("pause", k), 0])
            pos += n
    items.append(["on", max(20, tl["run_end"] - pos), ("tail",), 0])
    for label, kind, value in fault.get("item", []):
        hit = [it for it in items if it[2] == tuple(label)]
        if len(hit) != 1:
            raise ValueError(f"fault item {label!r}: {len(hit)} items of that label")
        it = hit[0]
        if kind == "del":
            items.remove(it)
        elif kind == "extra":
            it[3] = value
        elif kind == "on" and it[0] == "on":
            it[1] = value
        elif kind == "off_ns" and it[0] == "off":
            it[1] = value
        else:
            raise ValueError(f"fault item {label!r}: {kind} on an {it[0]} item")
    if "tail_stop" in fault:
        n = items[-1][1]
        items[-1][1] = n // 2
        items += [["off", fault["tail_stop"], ("stray",), 0], ["on", n - n // 2, ("tail2",), 0]]
    if "last_burst" in fault:
        while items[-1][0] == "on":
            items.pop()
        items.append(["on", fault["last_burst"], ("tail",), 0])
    return items, tl["run_end"], t_on


def edges(proto, row, fault=None, after=0):
    """-> (changes [(ns from peer time 0, value)] of the ideal reader's COIL, starting with its first rise; the end
    of the run in ns from peer time 0; cont: the carrier goes on behind the last listed period, as a reader's does:
    False only for the faults last_burst and off_end). The carrier is listed up to the end of the run + after ns."""
    fault = fault or {}
    items, run_end, t_on = script(proto, row, fault)
    T = fault.get("T", row["per"] * du.CLK_NS)
    half = T // 2
    ch = []
    t = t_on * row["per"] * du.CLK_NS
    n = 0
    hk, hd = fault.get("half", (None, 0))
    lk, ld = fault.get("lowhalf", (None, 0))
    for kind, value, _, extra in items:
        if kind == "off":
            t += value
            continue
        for j in range(value):
            hi = half + (extra if j == 0 else 0) + (hd if n == hk else 0)
            ch += [(t, 1), (t + hi, 0)]
            t += hi + half + (ld if n == lk else 0)
            n += 1
    end = max(t, run_end * row["per"] * du.CLK_NS)
    if "last_burst" in fault:
        return ch, t, False
    if fault.get("off_end"):
        return ch, t + 3 * T, False
    while t < end + after:
        ch += [(t, 1), (t + half, 0)]
        t += T
    return ch, end, True


def live_record(ch, end, T):
    """what the bench monitor would have recorded of the change list ch (d1mon.Live, times in ns)"""
    rises = [t for i, (t, v) in enumerate(ch) if i > 0 and v == 1]
    stops, fall = [], None
    for i, (t, v) in enumerate(ch):
        if i == 0:
            continue
        if v == 0:
            fall = t
        elif fall is not None and t - fall > T:
            stops.append([fall, t])
    return {"pad": mon.COIL, "edges": len(ch) - 1, "first_rise": rises[0] if rises else None, "stops": stops}


def synth(proto, row, fault=None):
    """-> (pad wave, result, plan) of a synthetic run of the row (as the bench and the adapter would give them)"""
    fault = fault or {}
    sp = SPEC[proto]
    T = row["per"] * du.CLK_NS
    t0 = (S_R + du.FIRST_START_CYCLES) * du.CLK_NS
    if fault.get("silent"):                       # ended_early: the bench ends such a run at the first push time
        n = sp.pu(row["per"]) + du.FIRST_PUSH if fault.get("ended_early") else sp.timeline(row)["run_end"]
        coil, end = [(0, 0)], t0 + n * T + 4000 * du.CLK_NS + (200 * du.CLK_NS if fault.get("ended_early") else 0)
    else:
        after = 4000 * du.CLK_NS                      # the plan's end_after: the carrier runs on to the end of the dump
        e, end, cont = edges(proto, row, fault, after)
        end = t0 + end + (after if cont else 0)
        coil = [(0, 0)] + [(t0 + t, v) for t, v in e if t0 + t < end]
        if fault.get("high0"):
            coil = [(0, 1), (coil[1][0] - T // 2, 0)] + coil[1:]
    ch = {n: [(0, 0)] for n in PADS}
    ch[mon.COIL] = coil
    if "pad" in fault:
        ch[fault["pad"]] = [(0, 0), (t0 + 1000, 1), (t0 + 3000, 0)]
    pw = vcd1.Wave(ch, end)
    plan = {"plan": "synth", "clk": du.CLK_NS, "words": [0x6500], "cfg_bursts": [], "chip_cfg": [], "regs": [],
            "prefill": [], "actions": [], "end_after": 4000, "final_reads": [],
            "tx_format": {"head": PLAN_FMT["head"], "data": dict(PLAN_FMT["data"], src=fault.get("src", "wire")),
                          "tail": []}}
    tx = [sp.tx_words(plan["tx_format"], row, c) for c in row["cmds"]]
    if fault.get("tx") == "alter":
        tx[0] = [tx[0][0] ^ 1] + tx[0][1:]
    if "plan_fmt" in fault:
        plan["tx_format"] = fault["plan_fmt"]
    rec = live_record(coil, end, T)
    if fault.get("mon") == "drop" and rec["stops"]:
        rec["stops"] = rec["stops"][:-1]
    elif fault.get("mon") == "drop":
        rec["edges"] += 1
    if fault.get("mon") == "shift":
        rec["stops"] = [[a + 2 * du.CLK_NS, b] for a, b in rec["stops"]]
        rec["first_rise"] = (rec["first_rise"] or 0) + 2 * du.CLK_NS
    res = {"run": row["key"], "proto": proto, "row": row["line"], "complete": not fault.get("incomplete"),
           "error": "synthetic: not complete" if fault.get("incomplete") else None, "s_r": S_R,
           "pops": list(fault.get("pops", [])), "tx_words": tx, "short": fault.get("short", []),
           "finish": {"flags": fault.get("flags", 0), "chip_stat": 0, "hif_err": fault.get("hif_err", 0)},
           "padmon": {"checks": 1, "errors": []},
           "peer": {"done": True, "error": fault.get("peer_error"), "mon": rec},
           "counts": {"rx_avail": fault.get("rx_avail", 0), "tx_free": 8},
           "ended_early": du.NO_FIELD if fault.get("ended_early") else None}
    return pw, res, plan


# the named faults of the bench-side reference reader (row option --bad, lists/hostcal-*.txt; PROFILE 4)
BAD = {"em4305": ("ffs54", "stop13", "stop24", "on17", "bitflip", "parity", "pause-1", "pu-1", "half27"),
       "t55xx": ("sgap7", "sgap51", "wgap21", "d0-33", "wgap12", "bitflip", "pause-1", "pu-1", "half27")}


def bad(proto, row, name):
    """the fault of a name: a first field stop of 54 periods, the first 0's stop (behind the start bit) 13 or 24
    periods, every 0's field-on part 17, the middle bit flipped, the command parity bit flipped, the pause behind
    the first command one period short, the power-up time one period short, one carrier high 27 ns long; T55xx:
    start gap 7 or 51, the second write gap 21, the first 0's field-on time 33, every write gap 12"""
    if name not in BAD[proto]:
        raise ValueError(f"--bad {name}: one of {', '.join(BAD[proto])}")
    T = row["per"] * du.CLK_NS
    sp = SPEC[proto]
    bits = sp.wire_bits(row["cmds"][0])
    zero = next((i for i, b in enumerate(bits) if b == 0 and i > 0), None)
    if name == "bitflip":
        i = len(bits) // 2
        return {"bits": {0: bits[:i] + [1 - bits[i]] + bits[i + 1:]}}
    if name == "parity":
        return {"bits": {0: bits[:4] + [1 - bits[4]] + bits[5:]}}
    if name == "pause-1":
        return {"item": [(("pause", 0), "on", sp.pause(row["cmds"][0], row["per"]) - 1)]}
    if name == "pu-1":
        return {"pu": sp.pu(row["per"]) - 1}
    if name == "half27":
        return {"half": (200, 27)}
    return {"ffs54": {"tim": {"ffs": 54}}, "stop13": {"item": [(("zst", 0, zero), "off_ns", 13 * T)]},
            "stop24": {"item": [(("zst", 0, zero), "off_ns", 24 * T)]}, "on17": {"tim": {"on0": 17}},
            "sgap7": {"tim": {"sgap": 7}}, "sgap51": {"tim": {"sgap": 51}},
            "wgap21": {"item": [(("wgap", 0, 1), "off_ns", 21 * T)]}, "d0-33": {"item": [(("bit", 0, zero), "on", 33)]},
            "wgap12": {"tim": {"wgap": 12}}}[name]
