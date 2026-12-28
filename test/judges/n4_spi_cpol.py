#!/usr/bin/env python3
"""N4: SPI CPOL (W3 WP8b step B5; new check N4 of the sub-plan 4.1).
spec_ref: none in the ledger (author-check; rule sources design v1:272 "CPOL 检查", v1:664 (neither third-party
judge sees CPOL), isa:9376-9378)
Rule (BRIEF-CH2-WP8B-A.txt N4 with rulings N4-1 and N4-2):
  - whenever spi_cs_n = 1, spi_sck equals cpol;
  - CS-low intervals are closed (N4-2): an SCK edge in the same ns as the CS fall or rise belongs to the
    interval, and one at the fall is "the first edge after the fall";
  - the first SCK edge after each fall of spi_cs_n leaves the cpol level;
  - word gaps (N4-1): inside a CS-low interval, any interval without an SCK edge that is longer than the half
    period is a word gap; it must fall at a word boundary (a multiple of 2 * word_bits edges since the CS fall)
    and SCK must equal cpol throughout it. The intervals from the CS fall to the first edge and from the last edge
    to the CS rise are judged the same way.
  READING (to confirm, README-B5.txt): the gap threshold is ceil(half_period_cycles) cycles, not the fractional
  half_period_cycles itself: with P = 4.5 the NCO's half periods are 4 or 5 cycles (isa 10.10 "tick intervals
  are floor(P) or ceil(P)"), and a literal 4.5-cycle threshold would make every 5-cycle half period a word gap
  inside a word.
findings(wave, cfg) -> list of strings starting with "N4"; empty = green.
Standard library only; ledger class author-check (test/ledger.yaml id wp8b-n4-spi-cpol).
"""
import math


def _level(ch, t):
    v = ch[0][1]
    for tc, vc in ch:
        if tc <= t:
            v = vc
        else:
            break
    return v


def cs_intervals(cs, end):
    iv, t0 = [], (0 if cs[0][1] == 0 else None)       # CS_n may be low from time 0
    for i in range(1, len(cs)):
        t, v = cs[i]
        if v == cs[i - 1][1]:
            continue
        if v == 0 and t0 is None:
            t0 = t
        elif v == 1 and t0 is not None:
            iv.append((t0, t))
            t0 = None
    if t0 is not None:
        iv.append((t0, end))
    return iv


def findings(wave, cfg):
    s, clk = cfg["spi"], cfg["clk_ns"]
    cpol, w2 = s["cpol"], 2 * s["word_bits"]
    gap = math.ceil(s["half_period_cycles"]) * clk
    sck, cs = wave.changes("spi_sck"), wave.changes("spi_cs_n")
    out = []
    times = sorted({t for t, _ in sck} | {t for t, _ in cs})
    for t in times:
        if _level(cs, t) == 1 and _level(sck, t) != cpol:
            out.append(f"N4 idle: SCK is {_level(sck, t)} at {t} ns while CS_n is high (cpol {cpol})")
            break
    sck_edges = [t for i, (t, v) in enumerate(sck) if i > 0 and v != sck[i - 1][1]]
    for t0, t1 in cs_intervals(cs, wave.end_time):
        e = [t for t in sck_edges if t0 <= t <= t1]
        if e:
            before = _level(sck, e[0] - 1) if e[0] > 0 else sck[0][1]
            if before != cpol:
                out.append(f"N4 first edge: the first SCK edge after the CS fall at {t0} ns starts from {before}, "
                           f"not cpol {cpol}")
        pts = [t0] + e + [t1]
        for i in range(len(pts) - 1):
            a, b = pts[i], pts[i + 1]
            if b - a <= gap:
                continue
            count = i                      # edges since the CS fall before this interval
            lvl = _level(sck, a)
            if count % w2:
                out.append(f"N4 word gap: {b - a} ns without an SCK edge after {count} edges of the CS-low interval "
                           f"at {t0} ns: not at a word boundary ({w2} edges per word)")
            if lvl != cpol:
                out.append(f"N4 word gap: SCK is {lvl} in the gap {a}-{b} ns of the CS-low interval at {t0} ns "
                           f"(cpol {cpol})")
    return out
