#!/usr/bin/env python3
"""b7build.py (W11-DITTO B7 stage 2): the SHADOW build of fw/i2c/i2c_master.s, made mechanically as the model
receipt made it (docs/plans/2026-11-15-predefect-model-receipt.md; test/predefect/predefect.py shadow_source and
test/proto_model/uartcases.py assemble, both used here unchanged): the firmware source plus one line,
`INIT vp1, LOW`, before the START's `SETV vp1=0`. Needs pasm (build machine).

  b7build.py --master-fw fw/i2c/i2c_master.s --out DIR [--receipt-hex FILE]

Writes DIR/build/i2c_master_shadow/i2c_master_shadow.{s,hex,cfg,lst}; prints the diff of the two sources (lines
'B7BUILD DIFF ...') and one line
  B7BUILD words=N drive_words=M wrap=0xSS,0xEE added_lines=A removed_lines=R listing=OK|<what is wrong>
          cfg_in_receipt=yes|no receipt_image=equal|different|not-given hex_sha256=...
Exit 0 iff the diff is the one added INIT line, the listing has INIT at 0x0E, `bit: WAIT TICK` at 0x14 and
`INB vp1, ss vp0.OUT=0` at 0x1C (the receipt's check_listing), and every register the build's .cfg names is written
with that value by the receipt's configuration. --receipt-hex: the image of the receipt's own run, compared for
information."""
import argparse
import difflib
import hashlib
import os
import pathlib
import sys

sys.dont_write_bytecode = True     # no cache under the tree a tool is started from (after B9, ruling Q4)

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", "..", "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "test", "predefect"))


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--master-fw", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--receipt-hex")
    a = ap.parse_args(argv)
    import run_predefect as rp
    import predefect as pd
    import uartcases as uc
    out = pathlib.Path(a.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    src = pathlib.Path(a.master_fw).read_text()
    shadow_src = out / "i2c_master_shadow.s"
    shadow_src.write_text(pd.shadow_source(src))
    added, removed = [], []
    for line in difflib.unified_diff(src.splitlines(), shadow_src.read_text().splitlines(), a.master_fw, "i2c_master_shadow.s", lineterm="", n=1):
        print("B7BUILD DIFF " + line)
        if line.startswith("+") and not line.startswith("+++"):
            added.append(line[1:])
        elif line.startswith("-") and not line.startswith("---"):
            removed.append(line[1:])
    drive = uc.assemble(a.master_fw, out, "i2c_master")
    shadow = uc.assemble(shadow_src, out, "i2c_master_shadow")
    bad = rp.check_listing(shadow)
    ws, we = shadow["wrap"]
    plan = set()
    for line in rp.config_lines(shadow, 25, True, 0):
        t = line.split("#")[0].split()
        if t[2] == "wcfg" and t[3] == "0":
            plan.add((int(t[4], 16), int(t[5], 16)))
    cfg_ok = all((addr, v) in plan for _name, addr, v in shadow["recs"])
    hexw = lambda text: [int(l.split("#")[0], 16) for l in text.splitlines() if l.split("#")[0].strip()]      # noqa: E731
    words = hexw(shadow["hex"].read_text())
    rec = "not-given"
    if a.receipt_hex:
        rw = hexw(pathlib.Path(a.receipt_hex).read_text())
        rec = "equal" if rw == words else "different"
    one = added == [pd.INIT_LINE] and not removed
    print("B7BUILD words=%d drive_words=%d wrap=0x%02X,0x%02X added_lines=%d removed_lines=%d listing=%s cfg_in_receipt=%s "
          "receipt_image=%s hex_sha256=%s cfg=%s"
          % (len(words), drive["n"], ws or 0, we if we is not None else 255, len(added), len(removed), "OK" if not bad else "; ".join(bad),
             "yes" if cfg_ok else "no", rec, hashlib.sha256(shadow["hex"].read_bytes()).hexdigest(),
             ",".join("%s:0x%02X=0x%04X" % r for r in shadow["recs"])))
    return 0 if one and not bad and cfg_ok and len(words) == drive["n"] + 1 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
