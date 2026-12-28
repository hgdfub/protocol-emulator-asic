#!/usr/bin/env python3
"""W11-JUDGE-C3 bench step hostcal: one run of a lists/hostcal-can.txt row (the silent stub chip; the CAN receiver
can_peer.CanRx against the bench-side reference transmitter can_peer.RefTx) -> 'C3HOST ok|wrong KEY: ...'; exit 1 on
wrong. The check (PROFILE section 4):
  1 the outer level of the bus pad in the dump is low exactly while the reference transmitter or the receiver pulls
    (their own records), and the stub chip never drives the pad;
  2 a copy of the pad view in which the reference transmitter's pulls are the chip's (uio_oe_0 = 1, uio_out_0 = 0)
    and only the receiver's pulls stay outside goes through the whole CAN judge (can_judge.judge, sigrok included),
    with the reference transmitter's records as the RX words: the verdict must be the row's (--want; default pass).
usage: hostcal_check.py --dir RUNDIR --row 'ROW LINE' [--no-sigrok]"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", "..", "..", ".."))
sys.path[:0] = [os.path.join(REPO, "test", "judges", "tc_c3"), os.path.join(REPO, "test", "judges"),
                os.path.join(REPO, "test", "host")]
import c3util as cu  # noqa: E402
import can_bus as cb  # noqa: E402
import can_judge as cj  # noqa: E402
import can_spec as cs  # noqa: E402
import vcd1  # noqa: E402


def merged(iv):
    out = []
    for a, b in sorted(iv):
        if out and a <= out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return [tuple(x) for x in out]


def level(pulls, idle):
    ch = [(0, idle)]
    for a, b in merged(pulls):
        ch += [(a, 1 - idle), (b, idle)]
    return ch


def check(d, row, sigrok=True):
    import adapter
    res = json.load(open(os.path.join(d, "result.json")))
    plan = json.load(open(os.path.join(d, "plan.json")))
    f = [] if res.get("complete") else [f"run not complete: {res.get('error')}"]
    ref, peer = res.get("refdev") or {}, res.get("peer") or {}
    if ref.get("error") or not ref.get("done"):
        f.append(f"reference transmitter: done={ref.get('done')} {ref.get('error')}")
    pw, _ = adapter.pad_wave(cu.read_dump(d))
    tx = [(a, b) for a, b in ref.get("pulls", [])]
    rx = [(a, b) for a, b, _ in peer.get("pulls", [])]
    low = cu.intervals(pw.changes("uio_in_0"), pw.end_time, 0)
    if low != merged(tx + rx):
        f.append(f"bus pad low {low[:4]}..., the recorded pulls give {merged(tx + rx)[:4]}...")
    if len(pw.changes("uio_oe_0")) != 1 or pw.changes("uio_oe_0")[0][1] != 0:
        f.append("the stub chip drives the bus pad")
    ch = {n: pw.changes(n) for n in pw.names()}
    ch["uio_in_0"] = level(rx, 1)
    ch["uio_oe_0"] = level(tx, 0)
    ch["uio_out_0"] = [(0, 0)]
    pw2 = vcd1.Wave(ch, pw.end_time)
    fmt = plan["rx_format"]
    res2 = dict(res)
    res2["pops"] = [fmt["ok"]["match"] if r == "ok" else fmt["nak"]["match"] for r in ref.get("records", [])]
    res2["tx_words"] = [cs.tx_words(plan["tx_format"], x["id"], x["data"]) for x in row["frames"]]
    res2["short"] = []
    texts = cj.sig_run(cb.view(pw2), d, row) if sigrok else None
    cols, info = cj.judge(pw2, row, res2, plan, texts)
    v, ok, fails = cu.verdict(cols, row["want"])
    if not ok:
        first = next((cols[c][1][0] for c in fails), "")
        f.append(f"judge on the moved dump: verdict {v} fails {fails}, the row wants {row['want']}: {first[:300]}")
    return f, info, fails, ref.get("records", [])


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True)
    ap.add_argument("--row", required=True)
    ap.add_argument("--no-sigrok", action="store_true")
    a = ap.parse_args(argv)
    row = cs.parse_row(a.row)
    try:
        f, info, fails, recs = check(a.dir, row, not a.no_sigrok)
    except Exception as e:  # noqa: BLE001 - a check that cannot run is wrong
        import traceback
        f, info, fails, recs = [f"{type(e).__name__}: {e} | {traceback.format_exc()[-400:]}"], {}, [], []
    print(f"C3HOST {'ok' if not f else 'wrong'} {row['key']}: want={row['want']} fails={','.join(fails) or '-'} "
          f"frames={info.get('frames')} acks={info.get('acks')} records={','.join(recs) or '-'} "
          f"gap_bits={info.get('gap_bits')}" + (f" first={f[0]}" if f else ""))
    return 0 if not f else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
