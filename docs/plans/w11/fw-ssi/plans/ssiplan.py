#!/usr/bin/env python3
"""W11-F SSI firmware plan provider (role 午, 2026-12-21), schema gd-ssi-plan/1 of docs/plans/w11/judge-ssi/PROFILE.md §5.

usage (from the repository root): python3 docs/plans/w11/fw-ssi/plans/ssiplan.py --row ROW --out DIR
Writes DIR/plan.json and prints nothing. Inputs, all read from the repository:
  fw/ssi/ssi_encoder.hex, fw/ssi/ssi_encoder.cfg  the assembled image of fw/ssi/ssi_encoder.s (tools/asm pasm output,
                                                  committed; docs/plans/w11/fw-ssi/modelcheck.py checks that it equals
                                                  a fresh assembly of the source)
  docs/plans/w11/judge-ssi/lists/rows.json         the row's positions (24-bit hex, one per read, in order)
Host plan, the same for every row (firmware header fw/ssi/ssi_encoder.s): program of core 0, its .config records,
chip OSEL_UO_B = 0x0040 (DATA = core 0 vp1 on uo_out[4]), no register writes, every position prefilled before START as
two words (p[23:12], p[11:0]), no pushes after START, no reads.
"""
import argparse
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[5]
HEX = ROOT / "fw" / "ssi" / "ssi_encoder.hex"
CFG = ROOT / "fw" / "ssi" / "ssi_encoder.cfg"
ROWS = ROOT / "docs" / "plans" / "w11" / "judge-ssi" / "lists" / "rows.json"
OSEL_UO_B = 0x01
DATA_SEL = 0x0040  # field [9:5] = 2: core 0 vp1 (isa §2.15.4: code 1 + 4n + i)
FIFO_PREFILL_MAX = 8  # PROFILE §5: 0-8 prefill words


def image(hex_path=HEX, cfg_path=CFG):
    """(words, cfg_bursts) of an assembled image: the .hex words and the .config records in source order."""
    words = [int(l, 16) for l in hex_path.read_text().split()]
    if not 1 <= len(words) <= 256 or any(not 0 <= w <= 0xFFFF for w in words):
        raise ValueError(f"{hex_path}: {len(words)} words, or a word out of range")
    bursts = []
    for line in cfg_path.read_text().splitlines():
        f = line.split()
        if not f:
            continue
        if f[0] != "config" or len(f) != 4:
            raise ValueError(f"{cfg_path}: record not handled by this provider: {line!r}")
        bursts.append([int(f[2], 16), [int(f[3], 16)]])
    return words, bursts


def position_words(p):
    if not 0 <= p <= 0xFFFFFF:
        raise ValueError(f"position {p:#x} is not 24 bits")
    return [(p >> 12) & 0xFFF, p & 0xFFF]


def plan(row, words, bursts, rows_path=ROWS):
    rows = json.loads(rows_path.read_text())
    if rows.get("format") != "gd-ssi-rows/1":
        raise ValueError(f"{rows_path}: format {rows.get('format')!r}")
    if row not in rows["rows"]:
        raise ValueError(f"row {row!r} not in {rows_path}")
    pos = [int(h, 16) for h in rows["rows"][row]["positions"]]
    prefill = [w for p in pos for w in position_words(p)]
    if len(prefill) > FIFO_PREFILL_MAX:
        raise ValueError(f"row {row}: {len(pos)} positions need {len(prefill)} prefill words (> {FIFO_PREFILL_MAX})")
    return {
        "schema": "gd-ssi-plan/1",
        "row": row,
        "clk": 25,
        "words": words,
        "cfg_bursts": bursts,
        "chip_cfg": [[OSEL_UO_B, [DATA_SEL]]],
        "regs": [],
        "prefill": prefill,
        "pushes": [],
        "reads": [],
        "note": "fw/ssi/ssi_encoder.s (W11-F SSI firmware): positions " + ",".join(f"{p:06X}" for p in pos)
                + " prefilled as (p[23:12], p[11:0]) pairs",
    }


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--row", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    words, bursts = image()
    p = plan(a.row, words, bursts)
    out = pathlib.Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "plan.json").write_text(json.dumps(p, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
