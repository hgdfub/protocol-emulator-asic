#!/usr/bin/env python3
"""W11-JUDGE-C3 WS2812: synthetic pad views written from PROFILE.md section 3 (the controller of 3.6 and an ideal
pixel of 3.4: DOUT rises 200 ns after DIN, regenerated highs of 400 / 800 ns) for the judge's calibration and offline
tests. Not a model of the chip. Standard library plus vcd1.

synth(row, fault=None) -> (pw, result, plan). fault keys (one departure from the ideal each; bits count from 1):
  delay NS             DOUT rise after the DIN rise (ideal 200)      delay_at {(frame, bit): NS}   for single bits
  high0 NS, high1 NS   the regenerated high times                    copy True    DOUT high = DIN high (a repeater)
  high_at {(frame, bit): NS}   the high time of single bits (one falling edge moved)
  flip (frame, bit)    that bit forwarded with the other value       drop (frame, bit)   no pulse for it
  extra (frame, bit)   a second pulse in that bit                    early (frame, bit <= 24)   a pulse in an own bit
  stray NS             a pulse NS after the last DIN fall of frame 0 (in the reset gap)
  no_reset True        the reset gap is not taken: later frames are forwarded whole and give no record
  din_shift (frame, bit, NS), din_gap NS    the controller's own timing off (harness)
  rx_words [...]       replace the popped RX words                   quiet NAME   pad NAME driven 1 at 1 us
  silent True          the chip does nothing (the stub)              result {...} keys of result.json replaced"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(1, os.path.join(HERE, ".."))
import ws_spec as ws  # noqa: E402
import vcd1  # noqa: E402

PEER0 = 60000
RX_FORMAT = {"words": 2, "fields": [{"word": 0, "shift": 0, "bits": 16}, {"word": 1, "shift": 8, "bits": 8}]}


def _ch(pulses):
    out = [(0, 0)]
    for a, b in sorted(pulses):
        if out[-1][0] == a and out[-1][1] == 0 and len(out) > 1:
            out.pop()
        else:
            out.append((a, 1))
        out.append((b, 0))
    return out


def synth(row, fault=None):
    fz = dict(fault or {})
    t0h, t0l, t1h, t1l = row["t"]
    gap = row["gap_us"] * 1000 + fz.get("din_gap", 0)
    din, dout, pops = [], [], []
    t = PEER0 + ws.PHASE_NS
    last_fall0 = None
    for fi, f in enumerate(row["frames"]):
        bits = f["bits"]
        cont = fz.get("no_reset") and fi > 0
        if len(bits) >= ws.OWN_BITS and not cont:
            own = 0
            for b in bits[:ws.OWN_BITS]:
                own = (own << 1) | b
            pops += [own >> 8, (own & 0xFF) << 8]
        for j, b in enumerate(bits, 1):
            hi, lo = (t1h, t1l) if b else (t0h, t0l)
            r = t
            ds = fz.get("din_shift")
            gr = r + (ds[2] if ds and ds[:2] == (fi, j) else 0)
            din.append((gr, r + hi))
            t = r + hi + (gap if j == len(bits) else lo)
            if fz.get("silent"):
                continue
            if fz.get("early") == (fi, j):
                dout.append((r + 200, r + 200 + ws.NOM_H[b]))
            if (j <= ws.OWN_BITS and not cont) or fz.get("drop") == (fi, j):
                continue
            v = 1 - b if fz.get("flip") == (fi, j) else b
            d = (fz.get("delay_at") or {}).get((fi, j), fz.get("delay", 200))
            h = hi if fz.get("copy") else fz.get(f"high{v}", ws.NOM_H[v])
            h = (fz.get("high_at") or {}).get((fi, j), h)
            dout.append((r + d, r + d + h))
            if fz.get("extra") == (fi, j):
                dout.append((r + d + h + 100, r + d + h + 150))
        if fi == 0:
            last_fall0 = din[-1][1]
    if fz.get("stray") is not None and not fz.get("silent"):
        dout.append((last_fall0 + fz["stray"], last_fall0 + fz["stray"] + 400))
    end = din[-1][1] + ws.DONE_US * 1000 + 100000
    ch = {"ui_in_0": _ch(din), "uo_out_4": _ch(dout)}
    for i in range(1, 5):
        ch[f"ui_in_{i}"] = [(0, 0)]
    for j in range(8):
        ch[f"uio_in_{j}"] = [(0, 0)]
        ch[f"uio_oe_{j}"] = [(0, 0)]
        ch[f"uio_out_{j}"] = [(0, 0)]
    for i in (0, 1, 2, 3, 5, 6):
        ch[f"uo_out_{i}"] = [(0, 0)]
    if fz.get("quiet"):
        ch[fz["quiet"]] = [(0, 0), (1000, 1)]
    pw = vcd1.Wave(ch, end)
    result = {"complete": True, "error": None, "peer": {"done": True, "error": None},
              "pops": fz.get("rx_words", [] if fz.get("silent") else pops),
              "finish": {"flags": 0, "chip_stat": 0, "hif_err": 0}, "padmon": {"errors": []}, "s_r": PEER0 // 25 - 2000}
    result.update(fz.get("result") or {})
    return pw, result, {"plan": "synth", "rx_format": RX_FORMAT}
