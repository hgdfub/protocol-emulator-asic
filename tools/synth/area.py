#!/usr/bin/env python3
"""Area-model figures for the W5 area trigger (W4-K step K1, 2026-11-21; W4 plan 定12 ⑥; design v1 §3.12; isa D.4 at
tag s13-w3c; batch W4-1 item 3). Arithmetic only: it states the figures both ways and decides nothing.

  placed = 1.1 × S + 19.05 × F                                       (design v1 §3.12 model)
  6x4:  den6 = 902,417 − 129,691 = 772,726 µm²;  D6 = placed / den6   (D.4 is computed against this)
  8x4:  den8 = core8 − 129,691; core8 = --core8 (measured design__core__area) or the derived 1,208,173 µm² (u09 §5.4)
  reference: the D.4 total at s13-w3c, shadow on core0: low 47.6 %, high 56.9 % of den6 (halo 49.6 %, 59.3 %)
  trigger figures (A1 item G: 30 % above the D.4 total of the synthesized configuration; the high end gives the
  "≈ 74 %" of isa D.4):
    6x4                        trigger_D = 1.3 × 56.9 %
    8x4 by area ratio (b41-3)  trigger_D_ratio = 1.3 × 56.9 % × den6 / den8
    8x4 literal 74 %           trigger_D_literal = 1.3 × 56.9 %
usage: area.py --S AREA --F FLOPS [--core8 MEASURED_CORE_AREA]
exit 0; 2 on a bad argument. K3 (2026-11-22, ruling 57, role 丁's AR15/AR16; stricter): a bad argument is also a
negative or non-finite S, a negative F, and a --core8 that is not finite or not larger than the macro area 129,691
(den8 <= 0). A refused call prints nothing on stdout (the reason goes to stderr).
"""
import argparse
import math
import sys

CORE6, MACROS, CORE8_DERIVED = 902417.0, 129691.0, 1208173.0
LOW, HIGH, HALO_LOW, HALO_HIGH = 0.476, 0.569, 0.496, 0.593


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--S", type=float, required=True)
    ap.add_argument("--F", type=int, required=True)
    ap.add_argument("--core8", type=float)
    a = ap.parse_args(argv)
    # K3 (AR15/AR16): refuse what the model cannot mean (argparse's error: usage on stderr, exit 2)
    if not math.isfinite(a.S) or a.S < 0:
        ap.error(f"--S {a.S}: the cell area must be a finite number >= 0")
    if a.F < 0:
        ap.error(f"--F {a.F}: the flip-flop count must be >= 0")
    if a.core8 is not None and (not math.isfinite(a.core8) or a.core8 <= MACROS):
        ap.error(f"--core8 {a.core8}: the 8x4 core area must be finite and larger than the macro area {MACROS:.0f}")
    placed = 1.1 * a.S + 19.05 * a.F
    den6 = CORE6 - MACROS
    core8 = a.core8 if a.core8 is not None else CORE8_DERIVED
    den8 = core8 - MACROS
    trig = 1.3 * HIGH
    print(f"AREA placed={placed:.1f} S={a.S:.4f} F={a.F} (placed = 1.1 S + 19.05 F)")
    print(f"AREA-6x4 den={den6:.0f} D={100 * placed / den6:.2f}% trigger_D={100 * trig:.2f}%")
    print(f"AREA-8x4 core={core8:.0f} ({'measured' if a.core8 is not None else 'derived'}) den={den8:.0f} "
          f"D={100 * placed / den8:.2f}% trigger_D_ratio={100 * trig * den6 / den8:.2f}% trigger_D_literal={100 * trig:.2f}%")
    print(f"AREA-REF D.4 s13-w3c total low={100 * LOW:.1f}% high={100 * HIGH:.1f}% placed_low={LOW * den6:.1f} "
          f"placed_high={HIGH * den6:.1f} placed/placed_high={placed / (HIGH * den6):.4f} placed/placed_low={placed / (LOW * den6):.4f}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except SystemExit:
        raise
