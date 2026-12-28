#!/usr/bin/env python3
"""Plan provider of the silent stub firmware (bench/b2_stub.s) for the W11-JUDGE-B2 benches (PROFILE.md §0.4, §6):
writes OUT/plan.json (schema tb-b2-plan/1) for any row of lists/rows.json. In the image protoemu-judge:w3 (pasm built
by the runner; assembled with test/proto_model/uartcases.assemble). nec_tx: OSEL_UIO_A = 1 (vp0 of core 0 on uio[0],
which the stub never drives); every other OSEL 0.
usage: stubplan.py --row ROW --out DIR"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get("HOST_REPO", os.path.abspath(os.path.join(HERE, "..", "..", "..", "..", "..")))
sys.path.insert(0, os.path.join(REPO, "test", "proto_model"))
sys.path.insert(0, os.path.join(REPO, "test", "judges", "tb_b2"))
import uartcases as uc  # noqa: E402  (W3, unchanged)
import b2plan  # noqa: E402
import b2rows  # noqa: E402


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--row", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    rows = b2rows.load(os.path.join(HERE, "..", "lists", "rows.json"))
    if a.row not in rows:
        raise SystemExit(f"stubplan: unknown row {a.row}")
    row = rows[a.row]
    b = uc.assemble(os.path.join(HERE, "b2_stub.s"), a.out, "b2_stub")
    words = [int(x.split()[0], 16) for x in b["hex"].read_text().splitlines() if x.strip() and not x.startswith("#")]
    if len(words) != b["n"] or b["warnings"]:
        raise SystemExit(f"stubplan: {len(words)} words, assembler counted {b['n']}, warnings {b['warnings']}")
    plan = {"schema": "tb-b2-plan/1", "row": a.row, "proto": row["proto"], "clk": 25, "words": words,
            "cfg_bursts": [[addr, [v]] for _, addr, v in b["recs"]],
            "chip_cfg": [[0x03, [0x0001]]] if row["proto"] == "nec_tx" else [], "regs": [], "prefill": [],
            "reads": [[0x09, 1]], "note": "silent stub (bench/b2_stub.s): never drives or reads anything"}
    bad = b2plan.validate(plan, a.row, row)
    if bad:
        raise SystemExit(f"stubplan: invalid plan: {bad}")
    with open(os.path.join(a.out, "plan.json"), "w") as f:
        json.dump(plan, f, indent=1)
    print(f"B2PLAN provider=stub row={a.row} words={len(words)} recs={len(b['recs'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
