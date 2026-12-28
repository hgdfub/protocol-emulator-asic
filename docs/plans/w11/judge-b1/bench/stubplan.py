#!/usr/bin/env python3
"""Plan provider of the silent stub firmware (bench/b1_stub.s) for the W11-JUDGE-B1 tier-B bench (PROFILE.md 1.3,
1.5): writes OUT/plan.json (schema tb-b1-plan/1) for any row of lists/rows.json, with the protocol's output routing
(OSEL_UIO_A: SPI, DMX uio[0] = core 0 vpin 0; I2S uio[0..2] = vpins 0..2) and nothing else. In the image
protoemu-judge:w3 (pasm built by the runner; assembled with test/proto_model/uartcases.assemble, pasm --tw 8
--prog-depth 256 --r 0.8).
usage: stubplan.py --row ROW --out DIR"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get("HOST_REPO", os.path.abspath(os.path.join(HERE, "..", "..", "..", "..", "..")))
sys.path.insert(0, os.path.join(REPO, "test", "proto_model"))
sys.path.insert(0, os.path.join(REPO, "test", "judges", "tb_b1"))
import uartcases as uc  # noqa: E402  (W3, unchanged)
import b1plan  # noqa: E402
import b1rows  # noqa: E402

OSEL = {"spi": 0x0001, "i2s": 0x0321, "dmx": 0x0001}


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--row", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    rows = b1rows.load(os.path.join(HERE, "..", "lists", "rows.json"))
    if a.row not in rows:
        raise SystemExit(f"stubplan: unknown row {a.row}")
    proto = rows[a.row]["proto"]
    b = uc.assemble(os.path.join(HERE, "b1_stub.s"), a.out, "b1_stub")
    words = [int(x.split()[0], 16) for x in b["hex"].read_text().splitlines() if x.strip() and not x.startswith("#")]
    if len(words) != b["n"] or b["warnings"]:
        raise SystemExit(f"stubplan: {len(words)} words, assembler counted {b['n']}, warnings {b['warnings']}")
    plan = {"schema": "tb-b1-plan/1", "row": a.row, "proto": proto, "clk": 25, "words": words,
            "cfg_bursts": [[addr, [v]] for _, addr, v in b["recs"]], "chip_cfg": [[0x03, [OSEL[proto]]]],
            "regs": [], "prefill": [], "pushes": [], "reads": [[0x09, 1]],
            "note": "silent stub (bench/b1_stub.s): no output enabled, never reads a pin or a FIFO"}
    bad = b1plan.validate(plan, a.row, proto)
    if bad:
        raise SystemExit(f"stubplan: invalid plan: {bad}")
    with open(os.path.join(a.out, "plan.json"), "w") as f:
        json.dump(plan, f, indent=1)
    print(f"B1PLAN provider=stub row={a.row} proto={proto} words={len(words)} recs={len(b['recs'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
