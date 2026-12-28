#!/usr/bin/env python3
"""N2: UART second stop bit (J6) (W3 WP8b step B5; new check N2 of the sub-plan 4.1; sub-plan 7 Q4: an author
check instead of pinning sigrok master).
spec_ref: none in the ledger (author-check: the rule is the author's reading; rule sources isa:6759-6760, design
v1:663, w3-plan:387)
Rule (BRIEF-CH2-WP8B-A.txt N2 with ruling N2-1): for every frame on uart_tx with stop_bits = 2 (start edge s, bit
time T = 1e9 / baud, n data bits, p parity bits), the line is high over [s + (1+n+p)*T + 1 cycle,
s + (1+n+p+2)*T - 1 cycle]: the 1-cycle allowance applies at both ends. Read here as: no change of the line
strictly inside that interval and the line high there; a rise exactly at its start or a fall exactly at its end
is inside the allowance. Only after it may the next falling edge (the next frame's start) come.
Frames are found as a receiver finds them (uartline.frame_starts). A format with stop_bits = 1 has nothing to
judge (empty result).
findings(wave, cfg) -> list of strings starting with "N2:"; empty = green.
Standard library only; ledger class author-check (test/ledger.yaml id wp8b-n2-uart-stop2).
"""
import uartline


def findings(wave, cfg):
    u, clk = cfg["uart"], cfg["clk_ns"]
    if u["stop_bits"] != 2:
        return []
    T = 1e9 / u["baud"]
    cells = uartline.data_cells(u["data_bits"], u["parity"])
    ch = wave.changes("uart_tx")
    ed = uartline.edges(ch)
    out = []
    for s in uartline.frame_starts(ch, u["data_bits"], u["parity"], T):
        a = s + cells * T + clk
        b = s + (cells + 2) * T - clk
        inside = [(t, v) for t, v in ed if a < t < b]
        mid = uartline.level_at(ch, (a + b) / 2)
        if inside or mid != 1:
            what = f"a change at {inside[0][0]} ns ({'fall' if inside[0][1] == 0 else 'rise'})" if inside \
                else f"the line low at {round((a + b) / 2)} ns"
            out.append(f"N2: frame at {s} ns: the two stop bits must keep the line high over [{a:.0f}, {b:.0f}] ns; "
                       f"{what}")
    return out
