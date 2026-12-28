#!/usr/bin/env python3
"""Calibration of the house Manchester judge on synthetic pad views (W11-J, role 辰; synth.CASES).

Each case is a synthetic pad view (synth.py: the bench's peer, an ideal chip written from PROTOCOL.md r1 §4 and
PROFILE.md r1 P1, and one stated bad input or threshold) judged by mcheck.judge_lines; it is as wanted iff
must_red <= red columns <= must_red | may_red. With --sigrok (in protoemu-judge:w3) sigrok ook runs on each case's TX
line and the ook column is judged; on the good cases ook must give the independent decoder's bits (the ook column
PASS). Without --sigrok the ook column is n/a.

usage: cal.py [--sigrok] [--out DIR] [--only NAME]
Prints one 'CAL case=...' line per case, then 'GDM-CAL SUMMARY cases=N ok=K wrong=M sigrok=yes|no
good_ook_equal=G/H'; exit 1 if any case is not as wanted."""
import argparse
import json
import os
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import mcheck  # noqa: E402
import synth  # noqa: E402


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--sigrok", action="store_true")
    ap.add_argument("--out", default="")
    ap.add_argument("--only", default="")
    a = ap.parse_args(argv)
    out = pathlib.Path(a.out) if a.out else None
    if out:
        out.mkdir(parents=True, exist_ok=True)
    ok = wrong = good = good_eq = 0
    for name, key, tw, must, may in synth.CASES:
        if a.only and name != a.only:
            continue
        try:
            w, sent = synth.wave(key, tweak=tw)
            rows = None
            if a.sigrok:
                import ooksig
                d = out if out else pathlib.Path(os.environ.get("TMPDIR", "/tmp"))
                vcd = d / f"{name}.tx.vcd"
                ooksig.write_tx_vcd(w.changes("uo_out_6"), w.end_time, vcd)
                rows = ooksig.rows(vcd)
                if out:
                    (out / f"{name}.ook.tsv").write_text(ooksig.tsv(rows))
                else:
                    vcd.unlink()
            cols, info = mcheck.judge_lines(w, key, sent, rows)
            red = {c for c, v in cols.items() if v[0] == "FAIL"}
            aw = must <= red <= (must | may)
            err = ""
        except Exception as e:  # noqa: BLE001 - a harness error is a wrong case, never a pass
            cols, red, aw, err = {}, set(), False, f"{type(e).__name__}: {e}"
        if name.startswith("good-"):
            good += 1
            if a.sigrok and cols.get("ook", ["?"])[0] == "PASS":
                good_eq += 1
        ok += aw
        wrong += not aw
        first = next((f"{c}: {cols[c][1][0]}" for c in sorted(red) if cols[c][1]), "")
        print(f"CAL case={name} row={key} must={','.join(sorted(must)) or '-'} may={','.join(sorted(may)) or '-'} "
              f"red={','.join(sorted(red)) or '-'} ook={cols.get('ook', ['?'])[0]} as_wanted={'yes' if aw else 'NO'}"
              + (f" error={err[:300]}" if err else "") + (f" first={first[:240]}" if first else ""), flush=True)
        if out and cols:
            (out / f"{name}.cols.json").write_text(json.dumps(cols, indent=1, default=str))
    print(f"GDM-CAL SUMMARY cases={ok + wrong} ok={ok} wrong={wrong} sigrok={'yes' if a.sigrok else 'no'} "
          f"good_ook_equal={good_eq if a.sigrok else '-'}/{good}")
    return 0 if wrong == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
