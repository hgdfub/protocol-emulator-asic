#!/usr/bin/env python3
"""Plan provider of the silent stub firmware (bench/ssi_stub.s) for the W11-J SSI G-D bench (PROFILE.md §5): writes
OUT/plan.json (schema gd-ssi-plan/1) for any row of lists/rows.json. In the image protoemu-judge:w3 (pasm built by the
runner; assembled with test/proto_model/uartcases.assemble, pasm --tw 8 --prog-depth 256 --r 0.8).
usage: stubplan.py --row ROW --out DIR"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get("HOST_REPO", os.path.abspath(os.path.join(HERE, "..", "..", "..", "..", "..")))
sys.path.insert(0, os.path.join(REPO, "test", "proto_model"))
sys.path.insert(0, os.path.join(REPO, "test", "judges", "gd_ssi"))
import uartcases as uc  # noqa: E402  (W3, unchanged)
import ssiplan  # noqa: E402
import ssirows  # noqa: E402


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--row", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    rows = ssirows.load(os.path.join(HERE, "..", "lists", "rows.json"))
    if a.row not in rows:
        raise SystemExit(f"stubplan: unknown row {a.row}")
    b = uc.assemble(os.path.join(HERE, "ssi_stub.s"), a.out, "ssi_stub")
    words = [int(x.split()[0], 16) for x in b["hex"].read_text().splitlines() if x.strip() and not x.startswith("#")]
    if len(words) != b["n"] or b["warnings"]:
        raise SystemExit(f"stubplan: {len(words)} words, assembler counted {b['n']}, warnings {b['warnings']}")
    plan = {"schema": "gd-ssi-plan/1", "row": a.row, "clk": 25, "words": words,
            "cfg_bursts": [[addr, [v]] for _, addr, v in b["recs"]], "chip_cfg": [[0x01, [0x0020]]], "regs": [],
            "prefill": [], "pushes": [], "reads": [[0x01, 1]], "note": "silent stub (bench/ssi_stub.s): DATA high, never answers"}
    bad = ssiplan.validate(plan, a.row)
    if bad:
        raise SystemExit(f"stubplan: invalid plan: {bad}")
    with open(os.path.join(a.out, "plan.json"), "w") as f:
        json.dump(plan, f, indent=1)
    print(f"SSIPLAN provider=stub row={a.row} words={len(words)} recs={len(b['recs'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
