#!/usr/bin/env python3
"""W9-U report (not a gate; the gate is docs/plans/w7-a2/gc/gcsum.py): from a fetched run's out/usb, one TSV row per
listed row and a per-case table with the measured turnaround range per clock. Standard library only.

usage: usbsum.py --out OUTDIR --lists L1,L2 --bm-run NAME --tsv FILE
  OUTDIR  the fetched out/usb (runs/KEY/verdict.json); L1,L2 the usbgc list files
Prints the per-case table, the turnaround and EOP ranges (reply packets of green matrix rows), and the calibration
rows; writes the TSV."""
import argparse
import json
import os
import sys


def rows_of(path):
    out = []
    for line in open(path):
        t = line.split("#", 1)[0].split()
        if t:
            out.append((t[0], t[1], " ".join(t[2:])))
    return out


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--lists", required=True)
    ap.add_argument("--bm-run", required=True)
    ap.add_argument("--tsv", required=True)
    a = ap.parse_args(argv)
    tsv = ["list\tkey\trun\tmutant\tverdict\twant\tas_wanted\tred_judges\tdevice_packets\tturnaround_bits\tfirst_reason\tbm_run"]
    per_case, ta, se0, jj, cal = {}, {20: [], 25: []}, {20: [], 25: []}, {20: [], 25: []}, []
    missing = 0
    for lp in a.lists.split(","):
        ln = os.path.splitext(os.path.basename(lp))[0]
        for key, run, opts in rows_of(lp):
            p = os.path.join(a.out, "runs", key, "verdict.json")
            try:
                v = json.load(open(p))
            except (OSError, ValueError):
                missing += 1
                tsv.append(f"{ln}\t{key}\t{run}\t-\tSKIP\t-\tno\t-\t-\t-\tno verdict\t{a.bm_run}")
                continue
            info = v.get("info") or {}
            meas = info.get("meas", [])
            first = next((f"{j}: {v['judges'][j][1][0]}" for j in v.get("fails", [])
                          if v["judges"].get(j) and v["judges"][j][1]), "-")
            tas = ",".join(str(m["turnaround_bits"]) for m in meas) or "-"
            tsv.append(f"{ln}\t{key}\t{run}\t{v.get('mutant') or '-'}\t{v['verdict']}\t{v['want']}\t"
                       f"{'yes' if v['as_wanted'] else 'NO'}\t{','.join(v.get('fails', [])) or '-'}\t"
                       f"{','.join(info.get('dev', [])) or '-'}\t{tas}\t{first.replace(chr(9), ' ')[:300]}\t{a.bm_run}")
            if ln == "usb":
                cid = run.split("_")[0]
                clk = int(run.split("_p")[1][:2])
                c = per_case.setdefault((cid, clk), [0, 0])
                c[0] += 1
                c[1] += bool(v["as_wanted"])
                if v["as_wanted"]:
                    for m in meas:
                        if m["turnaround_bits"] is not None:
                            ta[clk].append(m["turnaround_bits"])
                        if m["se0_bits"] is not None:
                            se0[clk].append(m["se0_bits"])
                        if m["j_bits"] is not None:
                            jj[clk].append(m["j_bits"])
            else:
                cal.append(f"  {key}: {v['verdict']} want={v['want']} as_wanted={'yes' if v['as_wanted'] else 'NO'} "
                           f"red={','.join(v.get('fails', [])) or '-'} | {first[:160]}")
    with open(a.tsv, "w") as f:
        f.write("\n".join(tsv) + "\n")
    print("per case (matrix rows as wanted / rows), 50 MHz (p20) | 40 MHz (p25):")
    for cid in sorted({c for c, _ in per_case}):
        p20, p25 = per_case.get((cid, 20), [0, 0]), per_case.get((cid, 25), [0, 0])
        print(f"  {cid:6} {p20[1]}/{p20[0]} | {p25[1]}/{p25[0]}")
    for clk in (20, 25):
        if ta[clk]:
            print(f"turnaround p{clk}: {min(ta[clk])}..{max(ta[clk])} bits over {len(ta[clk])} replies; "
                  f"EOP SE0 {min(se0[clk])}..{max(se0[clk])}, J {min(jj[clk])}..{max(jj[clk])} bits")
    print("calibration rows:")
    print("\n".join(cal))
    print(f"USBSUM rows={len(tsv) - 1} missing={missing}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
