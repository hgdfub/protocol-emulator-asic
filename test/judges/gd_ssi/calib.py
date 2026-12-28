#!/usr/bin/env python3
"""Calibration of the G-D SSI judge on synthetic judge views (docs/plans/w11/judge-ssi/PROFILE.md §6): every case of
ssisynth is written as a VCD file, read back with test/judges/vcd1.py, judged by ssicheck and decoded by sigrok spi
(ssisigrok). A case is as wanted iff ssicheck is red/green as the case wants and sigrok's words are as the case
says ("equal": the expected words and no warning row; "differs": other words; None: recorded only).
In the image protoemu-judge:w3 (sigrok-cli). usage: calib.py --out DIR  -> DIR/<case>.vcd, DIR/<case>.sigrok.tsv;
prints 'SSICAL case=... want=... got=... sig_want=... sig=... words=... as_wanted=yes|NO' per case and
'SSICAL SUMMARY cases=N ok=K wrong=M'; exit 0 iff M = 0."""
import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(1, os.path.join(HERE, ".."))
import vcd1  # noqa: E402  (W3, unchanged)
import ssicheck  # noqa: E402
import ssiprofile as P  # noqa: E402
import ssisigrok  # noqa: E402
import ssisynth  # noqa: E402


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    os.makedirs(a.out, exist_ok=True)
    ok = wrong = 0
    for name in ssisynth.names():
        c = ssisynth.build(name)
        path = os.path.join(a.out, f"{name}.vcd")
        with open(path, "w") as f:
            f.write(ssisynth.vcd_text(c))
        w = vcd1.parse_file(path)
        r = ssicheck.check(w.changes(P.VIEW_CLK), w.changes(P.VIEW_DATA), w.end_time, c["positions"], c["s_ns"])
        got = "red" if r["findings"] else "green"
        rs = ssisigrok.rows(path)
        with open(os.path.join(a.out, f"{name}.sigrok.tsv"), "w") as f:
            f.write(ssisigrok.tsv(rs))
        exp = [P.word(p) for p in c["positions"]]
        sf = ssisigrok.judge(rs, exp)
        sig = "equal" if not sf else "differs"
        aw = got == c["want"] and (c["sig"] is None or c["sig"] == sig)
        ok, wrong = (ok + 1, wrong) if aw else (ok, wrong + 1)
        words = ",".join(f"{x:07X}" for x in ssisigrok.words(rs)) or "-"
        print(f"SSICAL case={name} want={c['want']} got={got} sig_want={c['sig']} sig={sig} words={words} "
              f"T={r['T']} as_wanted={'yes' if aw else 'NO'}"
              + (f" finding={r['findings'][0][:200]}" if r["findings"] else "")
              + (f" sigrok={sf[0][:120]}" if sf else ""), flush=True)
    print(f"SSICAL SUMMARY cases={ok + wrong} ok={ok} wrong={wrong}")
    return 0 if wrong == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
