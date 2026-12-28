#!/usr/bin/env python3
"""N1: UART transmit bit period and single-edge jitter (W3 WP8b step B5; new check N1 of the sub-plan 4.1).
spec_ref: isa.md §10.4.2-10.4.3 (isa:8803-8852, frozen at A1); design v1:271; calibration rule v1:214
Rule (BRIEF-CH2-WP8B-A.txt N1, with rulings N1-1 and N1-2 of wp8b-a-rulings.txt):
  - Scope: each "continuous" segment of cfg.uart.segments on uart_tx. A run with no such segment is red.
  - Continuous phase: the segment is back-to-back frames: it begins with a start bit, and every next start bit
    is b bit times after the previous one (b = 1 + n + p + s), within half a bit; a later start (an idle gap)
    or an edge inside the stop bits is red.
  - m: the number of bit periods from the first to the last edge, known from the data (each edge's bit index is
    its frame's index * b plus its offset in the frame rounded to bits). T_bar = (t_last - t_first) / m;
    |T_bar / T_nominal - 1| <= x_tx (cfg uart.x_tx_pct, in %); T_nominal = 1e9 / baud.
  - Length (ruling N1-2, isa l.8838): m * N >= 1024 * N_3M cycles with the nominal N = T_nominal / clk and
    N_3M = (1e9 / 3e6) / clk.
  - Jitter (ruling N1-1): least-squares line through all (bit index, edge time) pairs of the segment (slope and
    intercept fitted); every edge within 1 cycle of it: |residual| <= clk_ns.
findings(wave, cfg) -> list of strings, each starting with "N1 <aspect>:"; empty = green.
Standard library only; ledger class spec-derived (test/ledger.yaml id wp8b-n1-uart-tx-period).
"""
import uartline


def _segment(ch, seg, u, clk):
    T = 1e9 / u["baud"]
    n, p, s = u["data_bits"], (0 if u["parity"] == "none" else 1), u["stop_bits"]
    b = 1 + n + p + s
    last_data = 1 + n + p              # the stop bits start at this cell
    where = f"segment {seg['start_ns']}-{seg['end_ns']} ns"
    ed = uartline.edges(ch, seg["start_ns"], seg["end_ns"])
    if not ed:
        return [f"N1 segment: {where} has no edges"]
    if ed[0][1] != 0:
        return [f"N1 continuity: {where} does not begin with a start bit (first edge at {ed[0][0]} rises)"]
    pts, out = [], []
    frame, t_s = 0, ed[0][0]
    for t, v in ed:
        off = (t - t_s) / T
        if off < last_data + 0.5:
            pts.append((frame * b + round(off), t))
            continue
        if off < b - 0.5:
            out.append(f"N1 continuity: {where}: an edge at {t} ns inside the stop bits of the frame at {t_s} ns")
            return out
        if off <= b + 0.5 and v == 0:
            frame, t_s = frame + 1, t
            pts.append((frame * b, t))
            continue
        out.append(f"N1 continuity: {where}: the frame after {t_s} ns starts {off:.2f} bit times after it "
                   f"(back to back: {b}); not continuous-phase")
        return out
    k0, t0 = pts[0]
    k1, t1 = pts[-1]
    m = k1 - k0
    if m <= 0:
        return [f"N1 segment: {where} has fewer than two bit boundaries"]
    tbar = (t1 - t0) / m
    err = tbar / T - 1
    lim = u["x_tx_pct"] / 100
    if abs(err) > lim:
        out.append(f"N1 period: {where}: T_bar {tbar:.4f} ns over {m} bits, error {err * 1e6:+.1f} ppm "
                   f"(limit {lim * 1e6:.1f} ppm)")
    n_nom, n_3m = T / clk, (1e9 / 3e6) / clk
    if m * n_nom < 1024 * n_3m:
        out.append(f"N1 length: {where}: m * N = {m * n_nom:.1f} cycles < 1024 * N_3M = {1024 * n_3m:.1f}")
    # least squares t = a + slope * k over all edges
    nn = len(pts)
    sk = sum(k for k, _ in pts)
    st = sum(t for _, t in pts)
    skk = sum(k * k for k, _ in pts)
    skt = sum(k * t for k, t in pts)
    den = nn * skk - sk * sk
    if den == 0:
        return out + [f"N1 segment: {where}: too few edges for the jitter line"]
    slope = (nn * skt - sk * st) / den
    icpt = (st - slope * sk) / nn
    worst = max(pts, key=lambda kt: abs(kt[1] - (icpt + slope * kt[0])))
    res = worst[1] - (icpt + slope * worst[0])
    if abs(res) > clk:
        out.append(f"N1 jitter: {where}: the edge at {worst[1]} ns is {res:+.2f} ns from the least-squares line "
                   f"(limit {clk} ns = 1 cycle)")
    return out


def findings(wave, cfg):
    u, clk = cfg["uart"], cfg["clk_ns"]
    segs = [s for s in u.get("segments", []) if s.get("line") == "uart_tx" and s.get("kind") == "continuous"]
    if not segs:
        return ["N1 segment: no declared continuous segment on uart_tx"]
    ch = wave.changes("uart_tx")
    out = []
    for s in segs:
        out += _segment(ch, s, u, clk)
    return out
