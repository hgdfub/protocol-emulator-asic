#!/usr/bin/env python3
"""W11-JUDGE-D1 bench step hostcal: one run of a lists/hostcal-*.txt row (the silent stub chip; the bench-side
reference reader d1_refreader.RefReader on ui_in[0], where the bench monitor listens) -> 'D1HOST ok|wrong KEY: ...';
exit 1 on wrong. The check (PROFILE section 4):
  1 the stub chip never drives COIL (uo_out_4 stays 0 in the dump), and the reference reader finished its script;
  2 a copy of the pad view in which the reference reader's wave (ui_in_0) is the chip's COIL (uo_out_4) goes through
    the whole judge (d1judge.judge, the third-party decoder included), with the words the bench would have pushed as
    the run's: the verdict must be the row's (--want; default pass). The bench monitor's own record of the pad
    (taken during the simulation) is compared with the dump inside the judge (column rc).
usage: hostcal_check.py --proto em4305|t55xx --dir RUNDIR --row 'ROW LINE' [--no-sigrok]"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", "..", "..", ".."))
sys.path[:0] = [os.path.join(REPO, "test", "judges", "td_d1"), os.path.join(REPO, "test", "judges"),
                os.path.join(REPO, "test", "host")]
import d1util as du  # noqa: E402
import d1mon as mon  # noqa: E402
import d1judge as dj  # noqa: E402
import vcd1  # noqa: E402

REF_PAD = "ui_in_0"


def check(proto, d, row, sigrok=True):
    import adapter
    sp = dj.SPEC[proto]
    res = json.load(open(os.path.join(d, "result.json")))
    plan = json.load(open(os.path.join(d, "plan.json")))
    f = [] if res.get("complete") else [f"run not complete: {res.get('error')}"]
    ref = res.get("refdev") or {}
    if ref.get("error") or not ref.get("done"):
        f.append(f"reference reader: done={ref.get('done')} {ref.get('error')}")
    pw, _ = adapter.pad_wave(du.read_dump(d))
    if len(pw.changes(mon.COIL)) != 1 or pw.changes(mon.COIL)[0][1] != 0:
        f.append("the stub chip drives COIL")
    ch = {n: pw.changes(n) for n in pw.names()}
    ch[mon.COIL] = pw.changes(REF_PAD)
    ch[REF_PAD] = [(0, 0)]
    pw2 = vcd1.Wave(ch, pw.end_time)
    res2 = dict(res)
    res2["tx_words"] = [sp.tx_words(plan["tx_format"], row, c) for c in row["cmds"]]
    res2["short"] = []
    texts = dj.sig_run(proto, pw2, d, row) if sigrok and row["sig"] else None
    cols, info = dj.judge(proto, pw2, row, res2, plan, texts)
    v, ok, fails = du.verdict(cols, row["want"])
    if not ok:
        first = next((cols[c][1][0] for c in fails), "")
        f.append(f"judge on the moved dump: verdict {v} fails {fails}, the row wants {row['want']}: {first[:300]}")
    du.write_json(os.path.join(d, "hostcal.json"), {"row": row["line"], "verdict": v, "fails": fails, "judges": cols,
                                                     "info": info, "findings": f})
    return f, info, fails, len(pw2.changes(mon.COIL)) - 1


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--proto", required=True)
    ap.add_argument("--dir", required=True)
    ap.add_argument("--row", required=True)
    ap.add_argument("--no-sigrok", action="store_true")
    a = ap.parse_args(argv)
    row = dj.SPEC[a.proto].parse_row(a.row)
    try:
        f, info, fails, n = check(a.proto, a.dir, row, not a.no_sigrok)
    except Exception as e:  # noqa: BLE001 - a check that cannot run is wrong
        import traceback
        f, info, fails, n = [f"{type(e).__name__}: {e} | {traceback.format_exc()[-400:]}"], {}, [], None
    print(f"D1HOST {'ok' if not f else 'wrong'} {row['key']}: proto={a.proto} want={row['want']} "
          f"fails={','.join(fails) or '-'} bad={row['bad'] or '-'} cmds={info.get('cmds')}/{info.get('expected')} "
          f"sig={info.get('sig')} edges={n} pu={info.get('pu')} pause={','.join(info.get('pause') or []) or '-'}"
          + (f" first={f[0]}" if f else ""))
    return 0 if not f else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
