#!/usr/bin/env python3
"""UART judge actual deviation (W3 plan WP5b-0 item 7; isa.md §10.5, frozen at A1): measured from the waveform of
the line the judge drives, the deviation delta = T_nominal / T_measured - 1 (a rate deviation; +2 % = faster)
must satisfy declared <= |delta| <= 2.25 %, declared = the protocol gate's tolerance (2 %, design v1 §7 G-C).

Measurement, frame by frame (frame format from the case: data bits, parity, stop bits): a frame starts at a
falling edge from idle; every edge up to the start of its stop bit lies a whole number k of bit times after the
start edge, k <= 1 + data + parity <= 11, and with |delta| <= 2.25 % it is off k by at most 0.25 bit, so k =
round(offset / T_nominal) is unambiguous. T_measured = sum of the offsets / sum of their k. Idle gaps between
frames never enter (an earlier version measured edge-to-edge intervals and let a 11.5-bit gap pass as 11 bits).
The next frame starts at the first falling edge at least (frame + stop - 0.5) bit times after the start edge.
The bound is judged frame by frame ("at every rate and in both directions", isa.md §10.5): a run with a +2 %
segment and a -2 % segment passes, a run whose second segment is at -1.96 % fails (channel-2 cases 7/g05, 7/r07;
the first version judged the run average). delta returned = the run average, for the receipt.
W3 WP8b B5 (brief 7w, 7c; ruling 7w-1):
  segment_findings(changes, uart): the same rule per segment of cfg.uart.segments on uart_rx (C7): the frames
    that start inside [start_ns, end_ns) are measured; frames without an internal edge (a break, a short low:
    the line stays low past the last data or parity bit) are skipped by measure(); every segment must hold at
    least one measured frame, and every measured frame must satisfy declared <= |delta| <= 2.25 %.
  decode_bit_findings(uart): rule 7c, cfg only (tx runs): decode_bit_ns must hold "plus" and "minus"; with
    delta = T_nominal / bit_ns - 1: +2.00 % <= delta(plus) <= +2.25 % and -2.25 % <= delta(minus) <= -2.00 %
    (isa:8853-8858).
Standard library only.
"""
from dataclasses import dataclass

@dataclass
class Result:
    bit_ns: float
    intervals: int
    bits: int
    delta: float
    rate_bps: float
    frame_deltas: list


def measure(changes, baud, data_bits=8, parity="none", stop_bits=1):
    t_nom = 1e9 / baud
    frame = 1 + data_bits + (0 if parity == "none" else 1)
    edges = [(t, v) for i, (t, v) in enumerate(changes) if i > 0 and v != changes[i - 1][1]]
    total_t, total_k, n, frames = 0.0, 0, 0, 0
    frame_deltas = []
    i = 0
    while i < len(edges):
        t0, v0 = edges[i]
        if v0 != 0:
            i += 1
            continue
        frames += 1
        j = i + 1
        f_t, f_k = 0.0, 0
        while j < len(edges) and edges[j][0] - t0 <= (frame + 0.5) * t_nom:
            off = edges[j][0] - t0
            f_t += off
            f_k += round(off / t_nom)
            n += 1
            j += 1
        if f_k:
            total_t += f_t
            total_k += f_k
            frame_deltas.append(t_nom / (f_t / f_k) - 1)
        nxt = t0 + (frame + stop_bits - 0.5) * t_nom
        while j < len(edges) and not (edges[j][1] == 0 and edges[j][0] >= nxt):
            j += 1
        i = j
    if n == 0 or total_k == 0:
        raise ValueError("no measurable bit edges on the line")
    bit = total_t / total_k
    return Result(bit_ns=bit, intervals=n, bits=total_k, delta=t_nom / bit - 1, rate_bps=1e9 / bit,
                  frame_deltas=frame_deltas)


def check(changes, baud, declared_pct=2.0, upper_pct=2.25, **frame):
    r = measure(changes, baud, **frame)
    ok = all(declared_pct <= abs(d) * 100 <= upper_pct for d in r.frame_deltas)
    return ok, r.delta


def _slice(changes, t0, t1):
    """The line inside [t0, t1): its level just before t0 as the first entry, then the changes at t0 <= t < t1
    (a start edge exactly at start_ns belongs to the segment)."""
    lv = changes[0][1]
    for t, v in changes:
        if t < t0:
            lv = v
    out = [(0, lv)]
    for t, v in changes:
        if t0 <= t < t1 and t > 0:
            out.append((t, v))
    return out


def segment_findings(changes, uart, line="uart_rx", upper_pct=2.25):
    segs = [s for s in uart.get("segments", []) if s.get("line") == line]
    if not segs:
        return [f"no {line} segment in the cfg"]
    out = []
    for s in segs:
        where = f"segment {s['start_ns']}-{s['end_ns']} ns"
        part = _slice(changes, s["start_ns"], s["end_ns"])
        try:
            r = measure(part, uart["baud"], data_bits=uart["data_bits"], parity=uart["parity"],
                        stop_bits=uart["stop_bits"])
        except ValueError:
            out.append(f"{where}: no frame with an internal edge to measure (ruling 7w-1: every segment needs a good frame)")
            continue
        bad = [d for d in r.frame_deltas if not (uart["declared_tolerance_pct"] <= abs(d) * 100 <= upper_pct)]
        if bad:
            out.append(f"{where}: {len(bad)} of {len(r.frame_deltas)} frames outside "
                       f"[{uart['declared_tolerance_pct']}, {upper_pct}] %, first {bad[0] * 100:+.4f} %")
    return out


def decode_bit_findings(uart, lo_pct=2.0, hi_pct=2.25):
    d = uart.get("decode_bit_ns")
    if not isinstance(d, dict) or "plus" not in d or "minus" not in d:
        return ["7c: decode_bit_ns must hold both plus and minus"]
    t_nom = 1e9 / uart["baud"]
    out = []
    for key, sign in (("plus", 1), ("minus", -1)):
        delta = (t_nom / d[key] - 1) * 100
        if not (lo_pct <= sign * delta <= hi_pct):
            out.append(f"7c: decode_bit_ns {key} = {d[key]} ns gives {delta:+.4f} %, outside "
                       f"{'+' if sign > 0 else '-'}[{lo_pct}, {hi_pct}] %")
    return out
