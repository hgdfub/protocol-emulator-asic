#!/usr/bin/env python3
"""W11-JUDGE-C2 MDIO: synthetic pad views written from PROFILE.md §3 (the STA of §3.6 and an ideal PHY of §3.3-§3.4)
for the judge's calibration and offline tests (role 壬). Not a model of the chip. Standard library plus vcd1.

synth(row, fault=None) -> (pw, result, plan). fault keys (one departure from the ideal):
  delay_ns    the PHY's output delay after an MDC rise (ideal 100 ns); delay_rise: only at that rise index (1-64)
  start_rise  the rise after which the PHY starts driving (ideal 47 = TA1)
  release_ns  the release after rise 64 (ideal = delay_ns)
  flip        (frame index, rise index) the PHY's bit inverted
  od          True: open drain (drives 0 only, releases for 1)
  answer_all  True: the PHY also answers reads to other PHYADs and the invalid frames
  silent      frame index the PHY does not answer
  sta_flip    (frame index, rise index) the STA's bit inverted (harness)
  drop_rise   (frame index, rise index) that MDC pulse is not given (one edge pair missing)
  rx_words    replace the popped RX words
  quiet       pad name driven 1 at 1 us"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(1, os.path.join(HERE, ".."))
import mdio_spec as sp  # noqa: E402
import vcd1  # noqa: E402

PEER0 = 5000
RX_FORMAT = {"hdr": {"mask": 0xFC00, "match": 0x8000, "op_shift": 8, "reg_shift": 0}}


def _ch(ev, init):
    out = [(0, init)]
    for t, v in sorted(ev, key=lambda x: x[0]):
        if v == out[-1][1]:
            continue
        if out[-1][0] == t:
            out[-1] = (t, v)
            if len(out) > 1 and out[-2][1] == v:
                out.pop()
        else:
            out.append((t, v))
    return out


def synth(row, fault=None):
    fz = dict(fault or {})
    half = row["mdc_ns"] // 2
    exp = sp.expect(row)
    mdc, ext, oe, out = [], [], [], []
    t = PEER0
    sent, pops = [], []
    fi = 0
    for fr in row["frames"]:
        if fr["kind"] == "idle":
            t += fr["ns"]
            continue
        e = exp["frames"][fi]
        bits = list(e["bits"])
        if fz.get("sta_flip") and fz["sta_flip"][0] == fi:
            k = fz["sta_flip"][1] - 1
            bits[k] = 1 - (bits[k] if bits[k] is not None else 1)
        ext.append((t, bits[0]))
        rises, falls = [], []
        r = t + half
        for k in range(sp.NBITS):
            rises.append(r)
            fa = r + half
            falls.append(fa)
            if fz.get("drop_rise") != (fi, k + 1):
                mdc.append((r, 1))
                mdc.append((fa, 0))
            if k + 1 < sp.NBITS:
                nb = bits[k + 1]
                ext.append((fa, 1 if nb is None else nb))
            r = fa + e["pauses"].get(k + 1, half)
        ext.append((falls[-1], 1))
        answer = sp.chip_bits(e)
        if fz.get("answer_all") and not answer:
            answer = {sp.R_TA2: 0, **{sp.R_D15 + k: 0 for k in range(16)}}
        if fz.get("silent") == fi:
            answer = {}
        if answer:
            d = fz.get("delay_ns", 100)
            start = fz.get("start_rise", sp.R_TA1)
            for k in range(start, sp.R_D0 + 1):
                dk = fz.get("delay_ns_at", d) if fz.get("delay_rise") == k else d
                tc = rises[k - 1] + dk
                if k == sp.R_D0:
                    tc = rises[k - 1] + fz.get("release_ns", dk)
                    oe.append((tc, 0))
                    continue
                v = answer.get(k + 1, 0)
                if fz.get("flip") == (fi, k + 1):
                    v = 1 - v
                if fz.get("od"):
                    oe.append((tc, 1 if v == 0 else 0))
                    out.append((tc, 0))
                else:
                    oe.append((tc, 1))
                    out.append((tc, v))
        sent.append({"kind": e["kind"], "pa": e["pa"], "ra": e["ra"], "data": e["data"]})
        t = falls[-1] + sp.GAP
        fi += 1
    for rec in exp["rx"]:
        if rec[0] == "R":
            pops.append(0x8000 | (2 << 8) | rec[1])
        elif rec[0] == "W":
            pops.append(0x8000 | (1 << 8) | rec[1])
        else:
            pops.append(rec[1])
    end = t + 2000
    ch = {"ui_in_0": _ch(mdc, 0), "uio_in_2": _ch(ext, 1), "uio_oe_2": _ch(oe, 0), "uio_out_2": _ch(out, 0)}
    for k in range(1, 5):
        ch[f"ui_in_{k}"] = [(0, 0)]
    for j in (0, 1, 3, 4, 5, 6, 7):
        ch[f"uio_in_{j}"] = [(0, 0)]
        ch[f"uio_oe_{j}"] = [(0, 0)]
        ch[f"uio_out_{j}"] = [(0, 0)]
    for k in range(7):
        ch[f"uo_out_{k}"] = [(0, 0)]
    if fz.get("quiet"):
        ch[fz["quiet"]] = [(0, 0), (1000, 1)]
    pw = vcd1.Wave(ch, end)
    result = {"complete": True, "error": None, "peer": {"done": True, "error": None, "sent": sent},
              "pops": fz.get("rx_words", pops), "finish": {"flags": 0, "chip_stat": 0, "hif_err": 0},
              "padmon": {"errors": []}}
    return pw, result, {"plan": "synth", "rx_format": RX_FORMAT}
