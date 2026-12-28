#!/usr/bin/env python3
"""W11-JUDGE-C2 bench step hostcal (role 壬): one run of a lists/hostcal-ps2.txt row (the silent stub chip, the PS/2
host against the bench-side reference device ps2_host.RefDevice) -> 'C2HOST ok|wrong KEY: ...'; exit 1 on wrong.
The check is ps2_host.hostcal_check: every tx step sampled by the reference device as PROFILE §2.6 defines the
host's frame (:par, :frmN: DATA low from the 10th fall whatever the parity bit, released after the (10+N)-th fall).
usage: hostcal_check.py --dir RUNDIR --row 'ROW LINE'"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "..", "..", "test", "judges", "tc_c2"))
import ps2_host  # noqa: E402
import ps2_spec as sp  # noqa: E402


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True)
    ap.add_argument("--row", required=True)
    a = ap.parse_args(argv)
    row = sp.parse_row(a.row)
    try:
        res = json.load(open(os.path.join(a.dir, "result.json")))
        f = ([] if res.get("complete") else [f"run not complete: {res.get('error')}"]) + ps2_host.hostcal_check(res, row)
        frames = (res.get("refdev") or {}).get("frames", [])
    except (OSError, ValueError) as e:
        f, frames = [f"result.json: {type(e).__name__}: {e}"], []
    lcs = ",".join(str(x.get("lc")) for x in frames) or "-"
    print(f"C2HOST {'ok' if not f else 'wrong'} {row['key']}: lc={lcs}" + (f" first={f[0]}" if f else ""))
    return 0 if not f else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
