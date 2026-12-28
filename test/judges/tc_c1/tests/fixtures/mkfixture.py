#!/usr/bin/env python3
"""W11 tier-C judge c1, fix 1: make an offline fixture of one real 1-Wire run for tests/test_tc_c1.py.

A fixture is what ow_judge.judge reads of a run, and nothing else: the pad view of the line pad uio[1] (the change
lists uio_in_1, uio_oe_1, uio_out_1 that test/host/adapter.pad_wave gives for the run's pin dump, ns from edge 0, and
the dump's end), the result fields the judge reads (complete, error, s_r, pops, finish, padmon, peer), the plan's
rx_format (that one key; the rest of the plan is the firmware author's and is not read) and the decoder rows of the
run's sigrok.tsv (the third-party decoder ran in the judge image). The pin dump itself is too big to commit.

  mkfixture.py RUNDIR ROW_LINE OUT.json NOTE
RUNDIR: pins.vcd(.gz), result.json, plan.json, sigrok.tsv. Standard library plus test/host/adapter.py and
test/judges/tc_c1/c1_common.py; run locally through tools/hostguard/hostguard.sh /usr/bin/python3 -I."""
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.abspath(os.path.join(HERE, "..", ".."))
REPO = os.path.abspath(os.path.join(PKG, "..", "..", ".."))
for _p in (PKG, os.path.join(REPO, "test", "host"), os.path.join(REPO, "test", "judges")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import c1_common as cm  # noqa: E402
import adapter  # noqa: E402

RESULT_KEYS = ("complete", "error", "s_r", "pops", "finish", "padmon", "peer")
LINE_J = 1


def sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def main():
    if len(sys.argv) != 5:
        print(__doc__, file=sys.stderr)
        return 2
    d, row, out, note = sys.argv[1:]
    dump = next(os.path.join(d, n) for n in ("pins.vcd", "pins.vcd.gz") if os.path.exists(os.path.join(d, n)))
    pw, meta = adapter.pad_wave(cm.read_dump(d))
    result = json.load(open(os.path.join(d, "result.json")))
    rx_format = json.load(open(os.path.join(d, "plan.json")))["rx_format"]
    rows = []
    with open(os.path.join(d, "sigrok.tsv")) as f:
        head = f.readline().rstrip("\n").split("\t")
        if head != ["start_ns", "end_ns", "decoder", "class", "text"]:
            raise SystemExit(f"sigrok.tsv header {head}")
        for line in f:
            a, b, dec, cls, text = line.rstrip("\n").split("\t")
            rows.append([int(a), int(b), dec, cls, text])
    fx = {"what": note, "row": row, "end_ns": pw.end_time,
          "source": {os.path.basename(dump) + "_sha256": sha(dump),
                     "result.json_sha256": sha(os.path.join(d, "result.json")),
                     "sigrok.tsv_sha256": sha(os.path.join(d, "sigrok.tsv")), "origin_ps": meta["origin_ps"]},
          "line": {n: [list(x) for x in pw.changes(n)] for n in (f"uio_in_{LINE_J}", f"uio_oe_{LINE_J}",
                                                                f"uio_out_{LINE_J}")},
          "result": {k: result.get(k) for k in RESULT_KEYS}, "rx_format": rx_format, "sigrok": rows}
    with open(out, "w") as f:
        json.dump(fx, f, indent=None, separators=(",", ":"), sort_keys=True)
        f.write("\n")
    n = {k: len(v) for k, v in fx["line"].items()}
    print(f"MKFIXTURE {out}: row {row!r} end_ns={fx['end_ns']} changes={n} sigrok_rows={len(rows)} "
          f"pops={fx['result']['pops']} rx_format={rx_format} "
          f"dump_sha256={fx['source'][os.path.basename(dump) + '_sha256']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
