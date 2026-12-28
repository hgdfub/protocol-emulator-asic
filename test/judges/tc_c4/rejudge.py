#!/usr/bin/env python3
"""W11-JUDGE-C4 fix 2 (2026-12-23): judge kept run directories again, without a simulation (the second blind
tester's Q1; bench step rejudge:PATH of docs/plans/w11/judge-c4/bench/run-c4.sh).

A kept run directory holds verdict.json (with the row and the proto), result.json, plan.json and pins.vcd.gz, as
the bench keeps them under out/c4/{runs,opt,hostcal}/KEY. Each is copied to a work directory, judged with the row of
its kept verdict, and the new verdict is compared with the kept one: 'C4REJ same|changed|unusable KEY ...' per
directory and 'C4REJ SUMMARY dirs=N same=S changed=C unusable=U'; exit 1 when a verdict changed or nothing was
judged. With --no-sigrok the column sig is left out of the comparison on both sides.
usage: rejudge.py [--no-sigrok] --work DIR PATH...   (PATH: a run directory or a directory of run directories)"""
import contextlib
import gzip
import io
import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(1, os.path.join(HERE, ".."))

NEED = ("verdict.json", "result.json", "plan.json", "pins.vcd.gz")


def run_dirs(path):
    out = []
    for root, dirs, files in os.walk(path):
        dirs.sort()
        if "verdict.json" in files:
            out.append(root)
            dirs[:] = []
    return out


def rejudge(d, work, no_sigrok):
    """-> (same | changed | unusable, text)"""
    key = os.path.basename(os.path.normpath(d))
    miss = [f for f in NEED if not os.path.isfile(os.path.join(d, f))]
    if miss:
        return "unusable", f"{key}: no {' '.join(miss)}"
    kept = json.load(open(os.path.join(d, "verdict.json")))
    line, proto = kept.get("row"), kept.get("proto")
    if not isinstance(line, str) or proto not in ("jtag", "swd"):
        return "unusable", f"{key}: the kept verdict has no row or proto"
    w = os.path.join(work, f"{len(os.listdir(work)):04d}-{key}")
    os.makedirs(w)
    for f in ("result.json", "plan.json"):
        shutil.copy(os.path.join(d, f), w)
    with gzip.open(os.path.join(d, "pins.vcd.gz"), "rb") as src, open(os.path.join(w, "pins.vcd"), "wb") as dst:
        shutil.copyfileobj(src, dst)
    mod = __import__(f"{proto}_judge")
    argv = ["--dir", w, "--row", line, "--want", kept.get("want") or "pass"]
    if no_sigrok:
        argv.append("--no-sigrok")
    if f"{os.sep}hostcal{os.sep}" in os.path.abspath(d) + os.sep:
        argv.append("--hostcal")
    with contextlib.redirect_stdout(io.StringIO()):
        try:
            mod.main(argv)
        except SystemExit:
            pass
    try:
        now = json.load(open(os.path.join(w, "verdict.json")))
    except (OSError, ValueError) as e:
        return "changed", f"{key}: no new verdict ({type(e).__name__})"
    skip = {"sig"} if no_sigrok else set()
    a, b = sorted(set(kept.get("fails") or []) - skip), sorted(set(now.get("fails") or []) - skip)
    shutil.rmtree(w)
    if a == b:
        return "same", f"{key}: fails={','.join(a) or '-'}"
    return "changed", f"{key}: kept fails={','.join(a) or '-'} now fails={','.join(b) or '-'}"


def main(argv):
    no_sigrok = "--no-sigrok" in argv
    args = [a for a in argv[1:] if a != "--no-sigrok"]
    if len(args) < 3 or args[0] != "--work":
        sys.exit(__doc__.split("usage: ")[1])
    work = args[1]
    os.makedirs(work, exist_ok=True)
    n = {"same": 0, "changed": 0, "unusable": 0}
    dirs = [d for p in args[2:] for d in run_dirs(p)]
    for d in dirs:
        st, txt = rejudge(d, work, no_sigrok)
        n[st] += 1
        print(f"C4REJ {st} {txt}", flush=True)
    print(f"C4REJ SUMMARY dirs={len(dirs)} same={n['same']} changed={n['changed']} unusable={n['unusable']}")
    sys.exit(1 if n["changed"] or not n["same"] else 0)


if __name__ == "__main__":
    main(sys.argv)
