#!/usr/bin/env python3
"""W11-JUDGE-C4 SWD: synthetic pad views written from PROFILE.md §3 (the host of §3.6 and an ideal target of
§3.3-§3.4, swd_spec.DpWire, fed with the actual line) for the judge's calibration and offline tests. Not a model of
the chip. Standard library plus vcd1. Cycle indices in the fault keys count from 0.

synth(row, fault=None) -> (pw, result, plan). fault keys (each one departure from the ideal):
  delay_ns       the target's output delay after an SWCLK rise (ideal 100 ns)
  delay_cycle, delay_ns_at   only the change launched at the rise of that cycle gets delay_ns_at
  flip           cycle index: the target's bit of that cycle is inverted
  silent         "all": the target never drives; a step index: no answer to that step's request
  release_late   N: every release comes N cycles late (the last bit stays)
  start_early    N: every answer starts N cycles early (with its first bit)
  no_store, no_sticky, answer_errors, no_recover   swd_spec.Dp / DpWire faults
  host_flip      cycle index: the host's bit inverted (the target follows the line)
  drop_cycle     cycle index: that SWCLK pulse is not given
  host_late      (cycle, ns): the host sets SWDIO for that cycle ns after the fall
  host_holds     cycle index: the host's drive record says it drives 1 in a cycle it must have released
  rx_words       replace the popped RX words
  quiet          pad name driven 1 at 1 us
  as_refdev      the target's drive is the bench's (uio_in_1, result["refdev"]) and the chip is silent: what the
                 bench step hostcal records
  model          a class used in place of the ideal device (c4cov.py: the wrong chips of the coverage table)
  pulse          (cycle, off_ns, len_ns, value) or a list of them: the pad is driven with value for len_ns from
                 off_ns after the SWCLK rise of that cycle (cycle -1: after peer time 0; off_ns may be negative),
                 whatever the target does there: a drive pulse between two clock edges (fix 1, PROFILE §3.10 drv)
  gap            (cycle, off_ns, len_ns) or a list of them: the pad is released for len_ns from off_ns after the
                 SWCLK rise of that cycle, then driven as before"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(1, os.path.join(HERE, ".."))
import c4util as cu  # noqa: E402
import swd_spec as sp  # noqa: E402
import vcd1  # noqa: E402
from jtag_synth import PEER0, base_channels, base_result, ch_list, edits, overlay  # noqa: E402

RX_FORMAT = {"wr": {"mask": 0xFFFC, "match": 0x8000, "a_shift": 0}, "data": "lo_hi"}


def encode(writes):
    out = []
    for a, d in writes:
        out += [0x8000 | a, d & 0xFFFF, d >> 16]
    return out


def synth(row, fault=None):
    fz = dict(fault or {})
    exp = sp.expect(row)
    cyc = exp["cyc"]
    n, per = len(cyc), row["swclk_ns"]
    half = per // 2
    d = fz.get("delay_ns", 100)
    dp = fz.get("model", sp.DpWire)(fz)
    host = [c["host"] for c in cyc]
    if fz.get("host_flip") is not None and host[fz["host_flip"]] is not None:
        host[fz["host_flip"]] ^= 1
    # the target, fed with the line as it is before each rise
    ideal, drive_prev = [], None
    for i in range(n):
        if fz.get("drop_cycle") == i:
            ideal.append(drive_prev)
            continue
        lvl = host[i] if host[i] is not None else (drive_prev if drive_prev is not None else sp.PULL)
        drive_prev = dp.rise(lvl)
        ideal.append(drive_prev)
    final = list(ideal)
    for i, v in enumerate(ideal):
        prev = ideal[i - 1] if i else None
        if v is not None and prev is None:
            for q in range(max(0, i - fz.get("start_early", 0)), i):
                final[q] = v
        if v is None and prev is not None:
            for q in range(i, min(n, i + fz.get("release_late", 0))):
                if ideal[q] is None:
                    final[q] = prev
        if v is not None and fz.get("flip") == i:
            final[i] = v ^ 1
    sil = fz.get("silent")
    if sil == "all":
        final = [None] * n
    elif sil is not None:
        st = next(s for s in exp["steps"] if s["i"] == sil)
        for q in range(st["s"], st["s"] + st["n"]):
            final[q] = None
    clk, drive, state = [], [], None
    for i in range(n):
        t_rise = PEER0 + i * per + half
        if fz.get("drop_cycle") != i:
            clk += [(t_rise, 1), (PEER0 + (i + 1) * per, 0)]
        if final[i] != state:
            dk = fz.get("delay_ns_at", d) if fz.get("delay_cycle") == i else d
            drive.append((t_rise + dk, final[i]))
            state = final[i]
    for c, off, k, v in edits(fz, "pulse"):
        t0 = PEER0 + (c * per + half if c >= 0 else 0) + off
        drive = overlay(drive, t0, t0 + k, v)
    for c, off, k in edits(fz, "gap"):
        t0 = PEER0 + (c * per + half if c >= 0 else 0) + off
        drive = overlay(drive, t0, t0 + k, None)
    # the host's drive record
    hrec, state = [], None
    for i in range(n):
        v = host[i]
        if fz.get("host_holds") == i and v is None:
            v = 1
        if v != state:
            t = PEER0 + i * per + (fz["host_late"][1] if fz.get("host_late") and fz["host_late"][0] == i else 0)
            hrec.append([t, v])
            state = v
    if state is not None:
        hrec.append([PEER0 + n * per, None])
    ch = base_channels()
    ch["ui_in_3"] = ch_list(clk, 0)
    ch["uio_in_0"] = [(0, 1)]                 # the TDO pad's pull level (dflt), not part of this protocol
    host_lvl = [(t, sp.PULL if v is None else v) for t, v in hrec]
    refdev = None
    if fz.get("as_refdev"):
        ev = sorted([(t, "h", v) for t, v in hrec] + [(t, "r", v) for t, v in drive])
        cur, lv = {"h": None, "r": None}, []
        for t, who, v in ev:
            cur[who] = v
            lv.append((t, cur["h"] if cur["h"] is not None else (cur["r"] if cur["r"] is not None else sp.PULL)))
        ch["uio_in_1"] = ch_list(lv, sp.PULL)
        refdev = {"drive": [[t, v] for t, v in drive], "writes": [list(w) for w in dp.writes], "error": None}
        pops = []
    else:
        ch["uio_in_1"] = ch_list(host_lvl, sp.PULL)
        ch["uio_oe_1"] = ch_list([(t, 0 if v is None else 1) for t, v in drive], 0)
        out_ev, last = [], 0
        for t, v in drive:
            last = last if v is None else v
            out_ev.append((t, last))
        ch["uio_out_1"] = ch_list(out_ev, 0)
        pops = encode(dp.writes)
    line = cu.combine([ch["uio_oe_1"], ch["uio_out_1"], ch["uio_in_1"]], lambda e, o, x: o if e else x)
    line_at_fall = [cu.before(line, t) for t in cu.edges(ch["ui_in_3"], 0)]
    if fz.get("quiet"):
        ch[fz["quiet"]] = [(0, 0), (1000, 1)]
    pw = vcd1.Wave(ch, PEER0 + n * per + 4000 * 25)
    result = base_result(fz.get("rx_words", pops), {"cycles": n, "drive": hrec, "line": line_at_fall})
    result["refdev"] = refdev
    return pw, result, {"plan": "synth", "rx_format": RX_FORMAT, "actions": []}
