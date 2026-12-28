#!/usr/bin/env python3
"""W7-A5: the STREAM tape of one bench run, taken from the trace-port pads exactly as test/rec/verdict.py takes it
(its own analyse(): capture, deframe, decode), written even when the verdict fails, so a calibration mutant whose
tape the bench's white-box checks refuse (merge off: keys M and X1) can still be replayed against the chip's pads
(docs/plans/w7-a5/DESIGN.md §5). Never a record; never a verdict.

  tapeonly.py --bench BENCH --run RUNDIR --spec SPEC --out TAPE
Prints 'TAPEONLY <tag> words=N e=E cfg0=0x.. fails=<verdict.py failure keys, or none>' and exits 0 when a tape was
written, else 'TAPEONLY <tag> NONE <why>' and exit 1."""
import argparse
import os
import sys


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--bench", required=True)
    ap.add_argument("--run", required=True)
    ap.add_argument("--spec", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    sys.path.insert(0, os.path.abspath(a.bench))
    import verdict  # noqa: E402
    ns = argparse.Namespace(run=a.run, spec=a.spec, tag=None, pins=None, W=None, k=None, chip=None, wrap=None,
                            bench=None, commit=None, ditto=None, records=None, tools=None)
    try:
        run, tag, spec, ctx = verdict.analyse(ns)
    except Exception as e:  # noqa: BLE001
        print(f"TAPEONLY {os.path.basename(a.run)} NONE analyse: {type(e).__name__}: {e}")
        return 1
    tapes = [t for t in (ctx or {}).get("tapes", []) if t["mode"] == "STREAM"]
    if len(tapes) != 1:
        print(f"TAPEONLY {tag} NONE {len(tapes)} STREAM tapes; verdict fails: {' | '.join(run.fails)[:400]}")
        return 1
    verdict.write_words(a.out, tapes[0]["words"])
    keys = sorted(set(f.split(":", 1)[0] for f in run.fails)) or ["none"]
    print(f"TAPEONLY {tag} words={len(tapes[0]['words'])} e={tapes[0]['tape'].e} cfg0=0x{spec['cfg0']:04X} "
          f"fails={','.join(keys)}")
    for f in run.fails:
        print(f"  fail: {f[:300]}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
