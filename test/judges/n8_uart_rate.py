#!/usr/bin/env python3
"""N8: UART sustained and burst (W3 WP8b step B5; new check N8 of the sub-plan 4.1).
spec_ref: isa.md §10.7.1 link load and §10.7.3 sustained-row rule (isa:9188-9226, :9238-9275, frozen at A1);
design v1:271 "突发与持续速率分开测"
Rule (BRIEF-CH2-WP8B-A.txt N8 with rulings N8-1, N8-2):
  - load U = (baud / b) * (8*D*(c + 2*n) + G) / (q * n * f_clk), D = 8, c = 2, n = fifo_depth, G = 12,
    b = 1 + data_bits + p + stop_bits, f_clk = 1e9 / clk_ns; q: tx 2 for data_bits <= 8, otherwise 1; rx 1;
  - the row is sustained if U <= 0.9, otherwise burst; claimed_class must equal this;
  - a "sustained" segment: at least 64 frames (N8-1: fewer is red); tx: consecutive frame starts b*T apart
    +- 1 cycle (T = 1e9 / baud); rx: overrun = 0;
  - a "burst" segment: tx: at least fifo_depth * q characters back to back (N8-2); rx: at least fifo_depth
    frames with overrun = 0;
  - read here: a run needs at least one segment of its claimed class (else there is nothing that shows the
    claim: red). Segments are those of cfg.uart.segments with kind sustained or burst on the direction's line
    (uart_tx for tx, uart_rx for rx); frames on uart_rx are found with the segment's bit_ns.
findings(wave, cfg) -> list of strings starting with "N8 <aspect>:"; load(...) gives U.
Standard library only; ledger class spec-derived (test/ledger.yaml id wp8b-n8-uart-rate).
"""
import uartline

D, C_BYTES, G = 8, 2, 12


def load(baud, frame_bits, q, depth, clk_ns):
    f_clk = 1e9 / clk_ns
    return (baud / frame_bits) * (8 * D * (C_BYTES + 2 * depth) + G) / (q * depth * f_clk)


def findings(wave, cfg):
    u, clk = cfg["uart"], cfg["clk_ns"]
    n, parity, stop = u["data_bits"], u["parity"], u["stop_bits"]
    direction, depth = u["direction"], u["fifo_depth"]
    b = 1 + n + (0 if parity == "none" else 1) + stop
    q = (2 if n <= 8 else 1) if direction == "tx" else 1
    U = load(u["baud"], b, q, depth, clk)
    cls = "sustained" if U <= 0.9 else "burst"
    out = []
    if u["claimed_class"] != cls:
        out.append(f"N8 class: U = {U * 100:.2f} % gives {cls}, claimed {u['claimed_class']}")
    line = "uart_tx" if direction == "tx" else "uart_rx"
    segs = [s for s in u.get("segments", []) if s.get("kind") in ("sustained", "burst") and s.get("line") == line]
    if not [s for s in segs if s["kind"] == u["claimed_class"]]:
        out.append(f"N8 segment: no {u['claimed_class']} segment on {line}")
    ch = wave.changes(line)
    T_nom = 1e9 / u["baud"]
    for s in segs:
        T = T_nom if direction == "tx" else s.get("bit_ns", T_nom)
        st = uartline.frame_starts(ch, n, parity, T, s["start_ns"], s["end_ns"])
        where = f"{s['kind']} segment {s['start_ns']}-{s['end_ns']} ns"
        if direction == "tx":
            gaps = [(a, c) for a, c in zip(st, st[1:]) if abs((c - a) - b * T) > clk]
            run, best = 1, 1 if st else 0
            for a, c in zip(st, st[1:]):
                run = run + 1 if abs((c - a) - b * T) <= clk else 1
                best = max(best, run)
            if s["kind"] == "sustained":
                if len(st) < 64:
                    out.append(f"N8 sustained: {where}: {len(st)} frames, at least 64 required")
                if gaps:
                    a, c = gaps[0]
                    out.append(f"N8 sustained: {where}: frames at {a} and {c} ns are {c - a} ns apart, "
                               f"not b*T = {b * T:.1f} +- {clk} ns")
            else:
                if best < depth * q:
                    out.append(f"N8 burst: {where}: {best} characters back to back, at least {depth * q} required")
        else:
            if s["kind"] == "sustained":
                if len(st) < 64:
                    out.append(f"N8 sustained: {where}: {len(st)} frames, at least 64 required")
                if u.get("overrun", 0) != 0:
                    out.append(f"N8 sustained: {where}: overrun = 1")
            else:
                if len(st) < depth:
                    out.append(f"N8 burst: {where}: {len(st)} frames, at least {depth} required")
                if u.get("overrun", 0) != 0:
                    out.append(f"N8 burst: {where}: overrun = 1")
    return out
