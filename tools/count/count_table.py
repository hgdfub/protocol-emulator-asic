#!/usr/bin/env python3
"""W2 instruction-count table and the mechanical decision rules R1-R4.

The rules were fixed before any count draft existed: docs/specs/2026-09-29-count-decision-rules.md (ca802d8).
Input: one pasm JSON count row per line (`pasm --tw 8 --prog-depth 256 --r 0.8 FILE.s`), one row per draft
file in tools/asm/test/fixtures/count/. File names give the table row: c1_* = C1 (USB, one core), c2_* = C2
(USB split, one file per core; both cores required), c3_* .. c7_* = C3 .. C7. Several files with the same
prefix are variants of one row; the largest base variant decides. A file whose name contains "_callret" is the
CALL/RET rewrite of C1 that R1/R3 refer to; it may use reserved rows, no base draft may.

Output (stdout): a Markdown table and four verdict lines
  R1 CALL/RET: ENABLE | KEEP RESERVED
  R2 DJNZ.Y/TR2: CONSIDER | KEEP RESERVED
  R3 USB split: REQUIRED | NOT REQUIRED | UNDECIDED
  R4 2x64x16: FEASIBLE | EXCLUDED <rows above 102>
Exit 0 on a complete, valid table; 2 on missing rows or invalid input (message on stderr).
"""
import json
import math
import sys

DEPTH, R = 256, 0.8
BUDGET = math.floor(DEPTH * R)            # 204: G1's USB budget, also R1's test for C3-C7
BUDGET_64 = math.floor(128 * R)           # 102: R4's screen for the 2x64x16 candidate
ROWS = {"c1": "C1", "c2": "C2", "c3": "C3", "c4": "C4", "c5": "C5", "c6": "C6", "c7": "C7"}


def fail(msg):
    print(f"count_table: {msg}", file=sys.stderr)
    sys.exit(2)


def load(path):
    rows = []
    with open(path) as f:
        for n, line in enumerate(f, 1):
            if line.strip():
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError as e:
                    fail(f"line {n}: not JSON ({e})")
    return rows


def main(argv):
    if len(argv) != 2:
        fail("usage: count_table.py ROWS.jsonl")
    base = {rid: [] for rid in ROWS.values()}
    callret = []
    for r in load(argv[1]):
        name = r.get("program", "")
        if (r.get("tw"), r.get("prog_depth"), r.get("r")) != (8, DEPTH, R):
            fail(f"{name}: assembled with tw/prog_depth/r = {r.get('tw')}/{r.get('prog_depth')}/{r.get('r')}, "
                 f"expected 8/{DEPTH}/{R}")
        rid = ROWS.get(name[:2])
        if rid is None or name[2:3] != "_":
            fail(f"{name}: not a count-draft name (c1_ .. c7_)")
        if "_callret" in name:
            if rid != "C1":
                fail(f"{name}: a CALL/RET variant is only defined for C1")
            callret.append(r)
            continue
        if r.get("reserved_rows_used", 0) != 0:
            fail(f"{name}: a base draft uses reserved rows ({r['reserved_rows_used']})")
        base[rid].append(r)

    missing = [rid for rid, rs in base.items() if not rs]
    if missing:
        fail("missing rows: " + ", ".join(missing))
    c2 = {"rx": [r for r in base["C2"] if "_rx" in r["program"]],
          "tx": [r for r in base["C2"] if "_tx" in r["program"]]}
    if not c2["rx"] or not c2["tx"]:
        fail("C2 needs a receive-core file (c2_*_rx*) and a transmit-core file (c2_*_tx*)")

    def largest(rs):
        return max(rs, key=lambda r: r["total_words"])

    decide = {rid: largest(rs) for rid, rs in base.items() if rid != "C2"}
    c2_cores = [largest(c2["rx"]), largest(c2["tx"])]

    print("| Row | Program | Words | Headroom vs 204 | Headroom vs 102 | Macro expansions |")
    print("|---|---|---|---|---|---|")
    for rid in ROWS.values():
        shown = c2_cores if rid == "C2" else [decide[rid]]
        for r in shown:
            w = r["total_words"]
            print(f"| {rid} | {r['program']} | {w} | {BUDGET - w} | {BUDGET_64 - w} | {r.get('macro_expansions', 0)} |")
        variants = [r for r in base[rid] if r not in shown]
        for r in variants:
            print(f"| {rid} (variant, not deciding) | {r['program']} | {r['total_words']} | | | |")
    for r in callret:
        print(f"| C1 (CALL/RET rewrite) | {r['program']} | {r['total_words']} | {BUDGET - r['total_words']} | | |")
    print()

    c1 = decide["C1"]["total_words"]
    others_over = [decide[rid]["program"] for rid in ("C3", "C4", "C5", "C6", "C7")
                   if decide[rid]["total_words"] > BUDGET]
    c1_over = c1 > BUDGET
    r1 = "ENABLE" if (c1_over or others_over) else "KEEP RESERVED"
    r2 = "CONSIDER" if (c1_over or others_over) else "KEEP RESERVED"
    if not c1_over:
        r3 = "NOT REQUIRED"
    elif callret:
        r3 = "REQUIRED" if min(r["total_words"] for r in callret) > BUDGET else "NOT REQUIRED"
    else:
        r3 = "UNDECIDED (needs a CALL/RET rewrite of C1)"
    screen = c2_cores + [decide[rid] for rid in ("C3", "C4", "C5", "C6", "C7")]
    above = [r["program"] for r in screen if r["total_words"] > BUDGET_64]
    r4 = "FEASIBLE" if not above else "EXCLUDED " + ", ".join(above)

    print(f"R1 CALL/RET: {r1}" + (f" (over {BUDGET}: " + ", ".join(([decide['C1']['program']] if c1_over else []) + others_over) + ")" if r1 == "ENABLE" else ""))
    print(f"R2 DJNZ.Y/TR2: {r2}")
    print(f"R3 USB split: {r3}")
    print(f"R4 2x64x16: {r4}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
