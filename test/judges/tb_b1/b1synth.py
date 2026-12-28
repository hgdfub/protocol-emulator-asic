"""Synthetic runs for the calibration of the tier-B judge-b1 (b1calib.py; docs/plans/w11/judge-b1/PROFILE.md): a chip
that does what PROFILE.md says, with one switch per case that moves one thing across a threshold. Each builder
returns (check_lines for the spec check, view lines for sigrok, end_ns). Standard library only.
  spi(row, s_ns, tv, toff, oe_on, move {(j, k): t}, flip (j, k), silent, drop (j, k) = sample edge k of transfer j
      and its shift edge removed)
  i2s(row, tv, delay {i: ns after rising edge i}, period/hi (fixed clock), rate, flip word index, drop rising edge
      index, tail, close)
  dmx(row, break_ns, mab, tb, stop, flip (j, i), tb_slot {(j, i): tb}, shift (j, i, k, ns), gaps {(j, i): ns}, b2b)
vcd_text(lines, end) -> a 1 ns VCD of the named lines."""
import math

import b1rows
import b1wave as W


def _mk(events, v0):
    out = [(0, v0)]
    for t, v in sorted(events):
        if out[-1][1] != v:
            if t == out[-1][0]:
                out[-1] = (t, v)
                if len(out) > 1 and out[-2][1] == v:
                    out.pop()
            else:
                out.append((t, v))
    return out


# ---------------------------------------------------------------- SPI (PROFILE 2.2, 2.3)
def spi(row, s_ns=600_000, tv=75, toff=75, oe_on=None, move=None, flip=None, silent=False, drop=None):
    m = b1rows.spi_master(row, s_ns)
    exp = b1rows.spi_expected(row, 8)["miso"]
    out, oe = [], []
    sck = list(m["sck"])
    for j, tr in enumerate(m["transfers"]):
        if silent:
            break
        on = tr["f"] + (tv if oe_on is None else oe_on)
        oe += [(on, 1), (tr["r"] + toff, 0)]
        k = 0
        for b, by in enumerate(tr["bytes"]):
            for i in range(8):
                k += 1
                bit = exp[j][b] >> (7 - i) & 1
                if flip == (j, k):
                    bit ^= 1
                t = on if (row["mode"] == 0 and k == 1) else by["shifts"][i] + tv
                out.append(((move or {}).get((j, k), t), bit))
                if drop == (j, k):
                    sh = by["shifts"][i] if by["shifts"][i] is not None else by["samples"][i] + m["P"] // 2
                    sck = [x for x in sck if x[0] not in (by["samples"][i], sh)]
    lines = {"sck": W.norm(sck), "cs": m["cs"], "out": _mk(out, 0), "oe": _mk(oe, 0)}
    view = {"spi_sck": lines["sck"], "spi_mosi": m["mosi"], "spi_cs": m["cs"],
            "spi_miso": W.gate(lines["out"], lines["oe"], 0)}
    return lines, view, s_ns + row["end_ns"]


# ---------------------------------------------------------------- I2S (PROFILE 3.2)
def i2s(row, t_oe=1000, t0=3000, tv=25, delay=None, period=None, hi=None, rate=1.0, flip=None, drop=None, tail=2,
        close=True):
    nco = row["nco_per"]
    words = list(row["samples"]) + ([0] if row["underrun"] == 1 else []) + [0] * tail
    if flip is not None:
        words[flip] ^= 0x0100
    bits = [(0, 0)]                                # rising edge 0 latches WS = 0 (the boundary), SD = 0
    for w, val in enumerate(words):
        for i in range(16):
            ws_next = (w % 2) if i < 15 else ((w + 1) % 2)
            bits.append((ws_next, val >> (15 - i) & 1))
    if not close:
        bits[-1] = (bits[-2][0], bits[-1][1])
    n = len(bits)
    rises, falls = [], []
    for k in range(n + 1):
        if period:
            rises.append(t0 + k * period)
            falls.append(t0 + k * period + (hi if hi is not None else period // 2))
        else:
            rises.append(t0 + round(math.ceil(2 * k * nco / 256) * 25 * rate))
            falls.append(t0 + round(math.ceil((2 * k + 1) * nco / 256) * 25 * rate))
    keep = [k for k in range(n) if k != drop]
    sck = [(t_oe, 0)] + [(rises[k], 1) for k in keep] + [(falls[k], 0) for k in keep]
    ws, sd = [(t_oe, bits[0][0])], [(t_oe, bits[0][1])]
    for k in range(1, n):
        t = rises[k - 1] + (delay or {}).get(k - 1, falls[k - 1] + tv - rises[k - 1])
        ws.append((t, bits[k][0]))
        sd.append((t, bits[k][1]))
    lines = {"sck": _mk(sck, 0), "ws": _mk(ws, 0), "sd": _mk(sd, 0)}
    for i in range(3):
        lines[f"oe{i}"] = _mk([(t_oe, 1)], 0)
    view = {"i2s_sck": lines["sck"], "i2s_ws": lines["ws"], "i2s_sd": lines["sd"]}
    return lines, view, rises[n] + 5000


# ---------------------------------------------------------------- DMX (PROFILE 4.2)
def dmx(row, t_oe=2000, brk=10000, break_ns=100_000, mab=16_000, tb=4000, stop=2, flip=None, tb_slot=None,
        shift=None, gaps=None, b2b=None):
    pk = b1rows.dmx_packets(row)
    ev, starts, t = [], [], brk
    for j, slots in enumerate(pk):
        if j:
            t = max(t + 20_000, starts[-1] + (b2b or 1_300_000))
        starts.append(t)
        ev += [(t, 0), (t + break_ns, 1)]
        t += break_ns + mab
        for i, v in enumerate(slots):
            t += (gaps or {}).get((j, i), 0)
            b = (tb_slot or {}).get((j, i), tb)
            if flip == (j, i):
                v ^= 0x10
            lv = [0] + [v >> k & 1 for k in range(8)] + [1]
            for k, x in enumerate(lv):
                dt = shift[3] if shift and shift[:3] == (j, i, k) else 0
                ev.append((round(t + k * b) + dt, x))
            t = round(t + (9 + stop) * b)
    out = _mk(ev, 1)
    lines = {"out": out, "oe": _mk([(t_oe, 1)], 0)}
    return lines, {"dmx": W.gate(out, lines["oe"], 1)}, t + 200_000


# ---------------------------------------------------------------- VCD
def vcd_text(lines, end):
    names = [k for k in lines]
    ids = {n: chr(33 + i) for i, n in enumerate(names)}
    out = ["$timescale 1ns $end", "$scope module judge $end"]
    out += [f"$var wire 1 {ids[n]} {n} $end" for n in names]
    out += ["$upscope $end", "$enddefinitions $end"]
    ev = {}
    for n in names:
        for t, v in lines[n]:
            ev.setdefault(t, []).append(f"{v}{ids[n]}")
    for t in sorted(ev):
        out.append(f"#{t}")
        out += (["$dumpvars"] + ev[t] + ["$end"]) if t == 0 else ev[t]
    if max(ev) < end:
        out.append(f"#{end}")
    return "\n".join(out) + "\n"
