#!/usr/bin/env python3
"""N5: SPI SCK <= clk/8 within a word (W3 WP8b step B5; new check N5 of the sub-plan 4.1).
spec_ref: isa.md §10.8.2 SCK <= f_clk/8 within a word (isa:9351-9353, :9376); design v1:272
Rule (BRIEF-CH2-WP8B-A.txt N5 with ruling N5-1):
  - words are counted by SCK edges from each fall of spi_cs_n, 2 * word_bits edges per word; the CS-low interval
    is closed (an SCK edge in the same ns as the CS fall or rise is counted);
  - inside a word, consecutive SCK edges are at least 4 cycles apart (4 * clk_ns);
  - the interval from the last edge of a word to the first edge of the next is a word gap: reported, not judged
    ("字间另测");
  - a CS-low interval whose edge count is not a multiple of 2 * word_bits leaves a partial word: red.
findings(wave, cfg) -> (findings, records): findings start with "N5 spacing:" or "N5 partial:"; records are the
word gaps ("word gap: ...").
Standard library only; ledger class spec-derived (test/ledger.yaml id wp8b-n5-spi-sck).
"""
from n4_spi_cpol import cs_intervals


def findings(wave, cfg):
    s, clk = cfg["spi"], cfg["clk_ns"]
    w2 = 2 * s["word_bits"]
    sck, cs = wave.changes("spi_sck"), wave.changes("spi_cs_n")
    edges = [t for i, (t, v) in enumerate(sck) if i > 0 and v != sck[i - 1][1]]
    out, rec = [], []
    for t0, t1 in cs_intervals(cs, wave.end_time):
        e = [t for t in edges if t0 <= t <= t1]
        if len(e) % w2:
            out.append(f"N5 partial: the CS-low interval at {t0} ns has {len(e)} SCK edges, not a multiple of {w2}")
        for k in range(1, len(e)):
            d = e[k] - e[k - 1]
            if k % w2 == 0:
                rec.append(f"word gap: {d} ns ({d / clk:.1f} cycles) before word {k // w2} of the CS-low interval at {t0} ns")
            elif d < 4 * clk:
                out.append(f"N5 spacing: SCK edges at {e[k - 1]} and {e[k]} ns inside a word are {d} ns apart "
                           f"(minimum 4 cycles = {4 * clk} ns)")
    return out, rec
