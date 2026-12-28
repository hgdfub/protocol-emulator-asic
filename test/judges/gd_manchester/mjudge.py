#!/usr/bin/env python3
"""House Manchester judge for one bench run (W11-J, role 辰; PROFILE.md r1 §6; PROTOCOL.md r1 binding).

Input: RUNDIR/plan.json (docs/plans/w11/judge-manchester/bench/mprep.py), RUNDIR/result.json (bench/mtests.py) and the
pin dump RUNDIR/pins.vcd (or pins.vcd.gz) of test/host/tb_host.v. The dump becomes the pad view through
test/host/adapter.py (time 0 = edge 0; ui_in_k = the bench's pad level). Columns (verdict PASS iff no FAIL):
  rc     the host finished (result complete, no error), plan and result agree, the adapter accepted the dump, no
         harness error; ui_in[0], [2], [3], [4] held at 0 by the bench
  stim, pads, reply, rtime, rdata, ook   mcheck.judge_lines (ook: sigrok ook on TX, ooksig.py; n/a with --no-sigrok)
  host   mcheck.host_check: the popped RX FIFO words and FLAGS, CHIP_STAT, HIF_ERR after the run (PROFILE P3)
  peer   mcheck.peer_check: the peer's own record of TX against the independent decode
--want red:COL (calibration) is as wanted iff FAIL with COL red and rc PASS.
Prints a MANFRAME line per decoded frame (start time: receipt rule (5)), a MANRATE line (each reply's decoded bit
time: receipt rule (3)) and one 'GC run=...' line; writes RUNDIR/verdict.json, tx.vcd, ook.tsv; exit 0 iff as
wanted.

usage: mjudge.py --dir RUNDIR [--want pass|red:COL] [--no-sigrok]"""
import argparse
import gzip
import json
import os
import pathlib
import sys
import time
from fractions import Fraction

HERE = pathlib.Path(__file__).resolve().parent
REPO = pathlib.Path(os.environ.get("HOST_REPO", HERE.parents[2])).resolve()
sys.path.insert(0, str(HERE))
sys.path.insert(1, str(REPO / "test" / "judges"))
sys.path.insert(2, str(REPO / "test" / "host"))
import mcheck  # noqa: E402
import mcode  # noqa: E402


def jnum(x):
    if isinstance(x, Fraction):
        return int(x) if x.denominator == 1 else round(float(x), 3)
    if isinstance(x, dict):
        return {k: jnum(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [jnum(v) for v in x]
    return x


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True)
    ap.add_argument("--want", default="pass")
    ap.add_argument("--no-sigrok", action="store_true")
    a = ap.parse_args(argv)
    rd = pathlib.Path(a.dir)
    t0 = time.time()
    plan = json.loads((rd / "plan.json").read_text())
    key = plan["run"]
    try:
        res = json.loads((rd / "result.json").read_text())
    except (OSError, ValueError) as e:
        res = {"complete": False, "error": f"no result.json: {e}"}
    rc, cols, info = [], {}, {}
    if not res.get("complete"):
        rc.append("host not complete: " + (str(res["error"]) if res.get("error") else
                  f"result.json says complete = {res.get('complete')!r} and gives no error text"))
    if res.get("run") not in (None, key):
        rc.append(f"result.json is of run {res.get('run')!r}, plan of {key!r}")
    if res.get("complete"):
        try:
            import adapter
            pins = rd / "pins.vcd"
            text = pins.read_text() if pins.exists() else gzip.decompress((rd / "pins.vcd.gz").read_bytes()).decode()
            pw, ainfo = adapter.pad_wave(text)
            info["adapter"] = ainfo
            rows = None
            if not a.no_sigrok:
                import ooksig
                ooksig.write_tx_vcd(pw.changes(mcheck.TX), pw.end_time, rd / "tx.vcd")
                rows = ooksig.rows(rd / "tx.vcd")
                (rd / "ook.tsv").write_text(ooksig.tsv(rows))
            peer = res["peer"]
            lc, li = mcheck.judge_lines(pw, key, peer["sent"], rows)
            cols.update(lc)
            rc += li["bench"]
            cols["host"] = mcheck.host_check(li["rx"], res.get("pops", []), res["info"]["finish"])
            cols["peer"] = mcheck.peer_check(li["tx"], peer["rx"])
            info["rx"] = [{k: v for k, v in f.items()} for f in li["rx"]]
            info["tx"] = [{k: v for k, v in f.items() if k not in ("roles", "changes")} for f in li["tx"]]
            info.update({"s_r": res["info"].get("s_r"), "base": res["info"].get("base"),
                         "end": res["info"].get("end"), "e1s": peer.get("e1s")})
        except Exception as e:  # noqa: BLE001 - the adapter or a judge harness error is a FAIL, never a pass
            import traceback
            rc.append(f"harness: {type(e).__name__}: {e}")
            info["traceback"] = traceback.format_exc()[-3000:]
    cols["rc"] = mcheck.col(rc)
    v, as_wanted, fails = mcheck.verdict(cols, a.want)
    first = next((f"{j}: {cols[j][1][0]}" for j in fails if cols[j][1]), "")
    out = {"run": key, "proto": "manchester", "verdict": v, "want": a.want, "as_wanted": as_wanted, "fails": fails,
           "expect_fail": [], "judges": cols, "info": jnum(info), "judge_wall_s": round(time.time() - t0, 1)}
    (rd / "verdict.json").write_text(json.dumps(out, indent=1, default=str))
    for k, f in enumerate(info.get("rx", [])):
        print(f"MANFRAME run={key} line=rx k={k + 1} start_ns={jnum(f['start'])} first_edge_ns={f['first_edge']} "
              f"kind={f['kind']} detail={f['detail']!r} bit_ns={jnum(f['bit_ns'])} f_end_ns={jnum(f['f_end'])}")
    for k, f in enumerate(info.get("tx", [])):
        print(f"MANFRAME run={key} line=tx k={k + 1} start_ns={jnum(f['start'])} first_edge_ns={f['first_edge']} "
              f"reply_to={None if f['reply_to'] is None else f['reply_to'] + 1} bits={''.join(map(str, f['bits']))} "
              f"dev_first_ns={jnum(f.get('dev_first'))} max_dev_ns={jnum(f.get('max_dev'))} bit_ns={jnum(f['bit_ns'])}")
    rates = [f["bit_ns"] for f in info.get("tx", []) if f.get("bit_ns") is not None and not f["viol"]]
    if rates:
        print(f"MANRATE run={key} tx_bit_ns={','.join(str(jnum(r)) for r in rates)} nominal_bit_ns={mcode.T_NS} "
              f"(declared bit_time_ns {mcode.T_NS})")
    rx = ",".join(f"{f['kind']}" + (f":{f['data']:02X}" if f.get("data") is not None else "")
                  for f in info.get("rx", []))
    tx = ",".join(f"{''.join(map(str, f['bits']))[8:16][::-1]}@{jnum(f.get('dev_first'))}" for f in info.get("tx", []))
    line = (f"GC run={key} proto=manchester verdict={v} want={a.want} as_wanted={'yes' if as_wanted else 'NO'} "
            f"fail={','.join(fails) or '-'} rx={rx or '-'} tx={tx or '-'}" + (f" reason={first[:300]}" if first else ""))
    print(line, flush=True)
    return 0 if as_wanted else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
