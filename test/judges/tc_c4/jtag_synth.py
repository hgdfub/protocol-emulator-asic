#!/usr/bin/env python3
"""W11-JUDGE-C4 JTAG: synthetic pad views written from PROFILE.md §2 (the probe of §2.6 and an ideal TAP of
§2.3-§2.4, jtag_spec.Tap, fed with the probe's actual lines) for the judge's calibration and offline tests. Not a
model of the chip. Standard library plus vcd1.

synth(row, fault=None) -> (pw, result, plan). fault keys (each one departure from the ideal):
  delay_ns       the TAP's output delay after a TCK fall (ideal 100 ns; negative = before the fall)
  delay_cycle, delay_ns_at   only the change launched at the fall of that cycle gets delay_ns_at
  flip           cycle index: the TDO bit shown at that rise is inverted
  oe_always      TDO is never released (the value stays)
  release_late   N: the release comes N TCK falls late
  enable_early   N: the enable comes N TCK falls early (with the pull level)
  silent         the TAP never drives
  bypass_one, no_ir_update   jtag_spec.Tap's faults
  tms_flip, tdi_flip   cycle index: the probe's level inverted for that cycle (the TAP follows the pins)
  drop_rise      cycle index: that TCK pulse is not given
  probe_late     (cycle, ns): the probe sets TMS and TDI of that cycle ns after the fall
  rx_words       replace the popped RX words
  quiet          pad name driven 1 at 1 us
  as_refdev      the TAP's drive is the bench's (uio_in_0, result["refdev"]) and the chip is silent: what the bench
                 step hostcal records
  model          a class used in place of the ideal device (c4cov.py: the wrong chips of the coverage table)
  pulse          (cycle, off_ns, len_ns, value) or a list of them: the pad is driven with value for len_ns from
                 off_ns after the TCK fall of that cycle (cycle -1: after peer time 0; off_ns may be negative),
                 whatever the TAP does there: a drive pulse between two clock edges (fix 1, PROFILE §2.9 drv)
  gap            (cycle, off_ns, len_ns) or a list of them: the pad is released for len_ns from off_ns after the
                 TCK fall of that cycle, then driven as before"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(1, os.path.join(HERE, ".."))
import c4util as cu  # noqa: E402
import jtag_spec as sp  # noqa: E402
import vcd1  # noqa: E402

S_R = 1450                       # the stub plan's START cycle (c2 measured it for a one-word program)
PEER0 = (S_R + 2000) * 25        # PROFILE §1: peer time 0
RX_FORMAT = {"ir": {"mask": 0xFFF0, "match": 0x8000, "shift": 0}}


def ch_list(ev, init):
    """a change list from events [(t, v)] (the later of two at one time wins; repeated values dropped)"""
    out = [(0, init)]
    for t, v in sorted(ev, key=lambda x: x[0]):
        if out[-1][0] == t and len(out) > 1:
            out.pop()
        if v != out[-1][1]:
            out.append((t, v))
    return out


def overlay(drive, t0, t1, v):
    """the drive change list [(t, state)] (state None = released; released before the first entry) with state v
    forced on [t0, t1) and the state the list gives at t1 from t1 on"""
    after = None
    for t, x in drive:
        if t <= t1:
            after = x
    seq = [(t, x) for t, x in drive if t < t0] + [(t0, v), (t1, after)] + [(t, x) for t, x in drive if t > t1]
    out, state = [], None
    for t, x in seq:
        if x != state:
            out.append((t, x))
            state = x
    return out


def edits(fz, key):
    """the fault's pulse / gap entries as a list of tuples"""
    e = fz.get(key)
    if not e:
        return []
    return [tuple(e)] if not isinstance(e[0], (list, tuple)) else [tuple(x) for x in e]


def base_channels():
    ch = {f"ui_in_{k}": [(0, 0)] for k in range(5)}
    for j in range(8):
        ch[f"uio_in_{j}"] = [(0, 0)]
        ch[f"uio_oe_{j}"] = [(0, 0)]
        ch[f"uio_out_{j}"] = [(0, 0)]
    for k in range(7):
        ch[f"uo_out_{k}"] = [(0, 0)]
    return ch


def base_result(pops, peer):
    return {"complete": True, "error": None, "s_r": S_R, "peer": dict({"done": True, "error": None}, **peer),
            "pops": pops, "finish": {"flags": 0, "chip_stat": 0, "hif_err": 0, "cores": {}},
            "padmon": {"errors": []}, "refdev": None}


def synth(row, fault=None):
    fz = dict(fault or {})
    tl = sp.timeline(row)
    tap = fz.get("model", sp.Tap)(fz)
    d = fz.get("delay_ns", 100)
    tck, tms, tdi, rx = [], [], [], []
    ideal, falls, idx = [], [], []            # per given TCK pulse: the TAP's drive from its fall; the fall; cycle
    for i, c in enumerate(row["cyc"]):
        t_set, t_rise, t_fall = (PEER0 + x for x in tl[i])
        if fz.get("probe_late") and fz["probe_late"][0] == i:
            t_set += fz["probe_late"][1]
        m = c["tms"] ^ (1 if fz.get("tms_flip") == i else 0)
        di = c["tdi"] ^ (1 if fz.get("tdi_flip") == i else 0)
        tms.append((t_set, m))
        tdi.append((t_set, di))
        if fz.get("drop_rise") == i:
            continue
        tck += [(t_rise, 1), (t_fall, 0)]
        ev = tap.rise(m, di)
        if ev["update_ir"] is not None:
            rx.append(ev["update_ir"])
        ideal.append(tap.drive())
        falls.append(t_fall)
        idx.append(i)
    final = list(ideal)
    for k, v in enumerate(ideal):
        prev = ideal[k - 1] if k else None
        if v is not None and prev is None:
            for q in range(max(0, k - fz.get("enable_early", 0)), k):
                final[q] = sp.PULL
        if v is None and prev is not None:
            for q in range(k, min(len(ideal), k + fz.get("release_late", 0))):
                if ideal[q] is None:
                    final[q] = prev
        if v is not None and fz.get("flip") == idx[k] + 1:
            final[k] = v ^ 1
    if fz.get("silent"):
        final = [None] * len(ideal)
    drive, state = [], None
    for k, v in enumerate(final):
        dk = fz.get("delay_ns_at", d) if fz.get("delay_cycle") == idx[k] else d
        if v != state:
            drive.append((falls[k] + dk, v))
            state = v
    for c, off, n, v in edits(fz, "pulse"):
        t0 = PEER0 + (tl[c][2] if c >= 0 else 0) + off
        drive = overlay(drive, t0, t0 + n, v)
    for c, off, n in edits(fz, "gap"):
        t0 = PEER0 + (tl[c][2] if c >= 0 else 0) + off
        drive = overlay(drive, t0, t0 + n, None)
    oe = ch_list([(t, 0 if v is None else 1) for t, v in drive], 0)
    out_ev, last = [], 0
    for t, v in drive:
        if v is not None:
            last = v
        out_ev.append((t, last))
    out = ch_list(out_ev, 0)
    if fz.get("oe_always"):
        oe, out = [(0, 1)], ch_list(out_ev, sp.PULL)
    ch = base_channels()
    ch["ui_in_0"], ch["ui_in_1"], ch["ui_in_2"] = ch_list(tck, 0), ch_list(tms, 0), ch_list(tdi, 0)
    ch["uio_in_0"] = [(0, sp.PULL)]
    ch["uio_in_1"] = [(0, 1)]                 # the SWDIO pad's pull level (dflt), not part of this protocol
    refdev = None
    if fz.get("as_refdev"):
        ch["uio_in_0"] = ch_list([(t, sp.PULL if v is None else v) for t, v in drive], sp.PULL)
        refdev = {"drive": [[t, v] for t, v in drive], "rx": list(rx), "error": None}
        pops = []
    else:
        ch["uio_oe_0"], ch["uio_out_0"] = oe, out
        pops = [0x8000 | v for v in rx]
    if fz.get("quiet"):
        ch[fz["quiet"]] = [(0, 0), (1000, 1)]
    end = PEER0 + tl[-1][2] + 4000 * 25
    pw = vcd1.Wave(ch, end)
    line = cu.combine([ch["uio_oe_0"], ch["uio_out_0"], ch["uio_in_0"]], lambda e, o, x: o if e else x)
    seen = [cu.before(line, t) for t in cu.edges(ch["ui_in_0"], 1)]
    result = base_result(fz.get("rx_words", pops), {"cycles": len(row["cyc"]), "tdo": seen})
    result["refdev"] = refdev
    return pw, result, {"plan": "synth", "rx_format": RX_FORMAT, "actions": []}
