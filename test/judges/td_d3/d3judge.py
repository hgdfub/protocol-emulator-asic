#!/usr/bin/env python3
"""W11-JUDGE-D3: the command line shared by d3swim_judge.py and d3am_judge.py (the form of judge d2's): reads the run
directory, calls the protocol's judge, writes verdict.json and prints one GC run= line."""
import argparse
import json
import os

import d3util as cu


def main(argv, mod, spec):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True)
    ap.add_argument("--row", required=True)
    ap.add_argument("--want", default=None)
    ap.add_argument("--no-sigrok", action="store_true", help="offline only: column sig is reported as not run (FAIL)")
    ap.add_argument("--hostcal", action="store_true")
    a = ap.parse_args(argv)
    row = spec.parse_row(a.row)
    want = a.want or row["want"]
    d = a.dir
    cols, info = None, {}
    try:
        result = json.load(open(os.path.join(d, "result.json")))
    except Exception as e:  # noqa: BLE001 - the run left no result: rc FAIL
        result = None
        cols = {c: ("PASS", []) for c in mod.COLS}
        cols["rc"] = ("FAIL", [f"result.json: {type(e).__name__}: {e}"])
    if result is not None:
        try:
            import adapter
            plan = json.load(open(os.path.join(d, "plan.json")))
            pw, pinfo = adapter.pad_wave(cu.read_dump(d))
            tail = [] if a.hostcal else cu.tail_findings(result, plan, pw.end_time)
            if a.hostcal:
                pw, result, plan = mod.hostcal_view(pw, result)
            vv = mod.view(pw)
            with open(os.path.join(d, "judge.vcd"), "w") as f:
                f.write(cu.vcd_text({n: vv[n] for n in ("line", "chip", "host")}, vv["end"]))

            def sig(line, end, tag):
                got = mod.sig_decode(line, end, d, tag)
                cu.write_json(os.path.join(d, f"sigrok-{tag}.json"), got)
                return got
            cols, info = mod.judge(pw, row, result, plan, None if a.no_sigrok else sig)
            info.pop("sig", None)
            if a.no_sigrok:
                cols["sig"] = ("FAIL", ["sigrok not run (--no-sigrok)"])
            if tail:
                cols["hyg"] = ("FAIL", list(cols["hyg"][1]) + tail)
            info["origin_ps"] = pinfo.get("origin_ps")
        except Exception as e:  # noqa: BLE001 - a judge that cannot run is a FAIL of the run, never a pass
            import traceback
            cols = {c: ("PASS", []) for c in mod.COLS}
            cols["rc"] = ("FAIL", [f"judge: {type(e).__name__}: {e}", traceback.format_exc()[-1500:]])
    v, ok, fails = cu.verdict(cols, want)
    out = {"run": row["key"], "proto": mod.PROTO, "row": row["line"], "verdict": v, "want": want, "as_wanted": ok,
           "fails": fails, "judges": cols, "info": info, "hostcal": bool(a.hostcal)}
    cu.write_json(os.path.join(d, "verdict.json"), out)
    first = next((cols[c][1][0] for c in fails), "")
    print(f"GC run={row['key']} proto={mod.PROTO} verdict={v} want={want} as_wanted={'yes' if ok else 'NO'} "
          f"fails={','.join(fails) or '-'} {mod.gc_extra(info)}" + (" hostcal=1" if a.hostcal else "")
          + (f" first={first[:200]}" if first else ""))
    return 0 if ok else 1
