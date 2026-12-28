#!/usr/bin/env python3
"""Tier-B B2 judge of one RTL run (W11-JUDGE-B2, role 己; docs/plans/w11/judge-b2/PROFILE.md §0.2, §1-§5).

Chain: the pin dump (tb_host +dumpvcd, thinned by vcdthin.py) -> the pad view (test/host/adapter.pad_wave: time 0 =
edge 0) -> judge views -> sigrok ir_nec / wiegand / graycode (b2sig, column sig) and the spec-derived checks
(b2check, column spec; contract for pulse capture) -> verdict.json and one GC line. Columns (PASS iff none FAILs):
  rc    the host finished, no bench error, the plan is valid (b2plan), the adapter accepted the dump, the pin log has
        its start mark, the row is known, every bench host action (push, pop, X read) happened, on time
  rej   CHIP_STAT[0] OP_REJ = 0 and HIF_ERR = 0 after the run
  ill   FLAGS[4] ILL = 0
  ovr   FLAGS[3] OVERRUN = the row's overrun
  stim  harness self-check: the input pads equal the row's snapped stimulus, the other inputs constant 0
  pads  uo_out_0..6 constant, every uio_oe 0 (uio_oe_0 0 -> 1 once on nec_tx)
  sig   third-party decode (not for pulse capture)
  spec  PROFILE §1-§4 (contract: §5 for pulse capture); for nec_rx, wiegand and pulse also: the bench's final drain
        emptied the RX FIFO (finish.drained, PROFILE §0.3)
--want red:J (calibration, stub lists) is as wanted iff FAIL with J red and rc, stim PASS.

usage: b2judge.py --dir RUNDIR --rows ROWS.json [--want pass|red:J] [--no-sigrok]
RUNDIR holds plan.json, result.json, pins.vcd or pins.vcd.gz, pins.txt; writes verdict.json, judge.vcd, sigrok.tsv;
exit 0 iff as wanted."""
import argparse
import gzip
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.environ.get("HOST_REPO", os.path.join(HERE, "..", "..", "..")))
for _d in (HERE, os.path.join(REPO, "test", "judges"), os.path.join(REPO, "test", "host")):
    if _d not in sys.path:
        sys.path.insert(0, _d)
import vcd1  # noqa: E402  (W3, unchanged)
import b2prof as P  # noqa: E402
import b2rows  # noqa: E402
import b2plan  # noqa: E402
import b2check  # noqa: E402

LATE_CYCLES = 80          # a bench host action may start up to 2 us after its planned cycle


def columns(proto):
    return ("rc", "rej", "ill", "ovr", "stim", "pads") + (("contract",) if proto == "pulse" else ("sig", "spec"))


ALL = ("rc", "rej", "ill", "ovr", "stim", "pads", "sig", "spec", "contract")


def verdict(cols, want):
    """(verdict, as_wanted, failing columns sorted); want = 'pass' or 'red:J'"""
    fails = sorted(j for j, (s, _) in cols.items() if s == "FAIL")
    v = "FAIL" if fails else "PASS"
    if want == "pass":
        return v, v == "PASS", fails
    if not want.startswith("red:") or want[4:] not in ALL:
        raise ValueError(f"want {want!r}: pass or red:<one of {', '.join(ALL)}>")
    j = want[4:]
    return v, v == "FAIL" and j in fails and "rc" not in fails and "stim" not in fails, fails


def col(findings):
    return ("FAIL" if findings else "PASS", list(findings))


def _actions(kind, got, planned, s_r, fs):
    """got = [[at_ns, c0, c1, ...]], planned = [at_ns]: every planned action done once, in order, on time"""
    if not isinstance(got, list) or [g[0] for g in got] != list(planned):
        fs.append(f"{kind}: done at {[g[0] for g in got] if isinstance(got, list) else got}, planned {list(planned)}")
        return
    for g in got:
        due = s_r + -(-g[0] // P.CLK_NS)
        if g[1] > due + LATE_CYCLES:
            fs.append(f"{kind} at S + {g[0]} ns started at cycle {g[1]}, due {due} (+{LATE_CYCLES} allowed)")


def _pins_start(rd, s_r):
    p = os.path.join(rd, "pins.txt")
    if not os.path.exists(p):
        return ["pins.txt missing"]
    off = start = None
    with open(p) as f:
        for line in f:
            if line.startswith("# cal: off="):
                off = int(line.split("off=")[1].split()[0])
            elif line.startswith("start "):
                start = int(line.split()[1])
    if off is None or start is None or s_r is None or start != s_r - off:
        return [f"pins.txt: start mark {start}, off {off}, s_r {s_r}"]
    return []


def _read_dump(rd):
    for name, op in (("pins.vcd", open), ("pins.vcd.gz", gzip.open)):
        p = os.path.join(rd, name)
        if os.path.exists(p):
            with op(p, "rt") as f:
                return f.read()
    raise FileNotFoundError("no pins.vcd or pins.vcd.gz")


def judge_dir(rd, rows_path, want, use_sigrok=True):
    import adapter                     # test/host (W7-A1, unchanged)
    t0 = time.time()
    rc, info = [], {}
    cols = {}
    res, plan, row, rid, proto = {}, None, None, None, None
    try:
        with open(os.path.join(rd, "result.json")) as f:
            res = json.load(f)
        rid = res.get("row")
        rows = b2rows.load(rows_path)
        row = rows.get(rid)
        if row is None:
            rc.append(f"row {rid!r} unknown")
        else:
            proto = row["proto"]
        with open(os.path.join(rd, "plan.json")) as f:
            plan = json.load(f)
        rc += [f"plan: {x}" for x in b2plan.validate(plan, rid, row)]
    except Exception as e:  # noqa: BLE001 - a harness error is a FAIL, never a pass
        rc.append(f"harness: {type(e).__name__}: {e}")
    if not res.get("complete") or res.get("error"):
        rc.append(f"bench: complete={res.get('complete')} error={str(res.get('error'))[:300]}")
    inf = res.get("info") or {}
    s_r = res.get("s_r")
    names = columns(proto or "nec_rx")
    if row is not None and s_r is not None:
        s_ns = s_r * P.CLK_NS
        try:
            rc += _pins_start(rd, s_r)
            if inf.get("late"):
                rc.append(f"late actions {inf['late']}")
            if res.get("complete"):
                if proto == "nec_tx":
                    _actions("push", inf.get("pushes"), [a for a, _ in b2rows.nec_tx_pushes(row)], s_r, rc)
                    for g, (_, ws) in zip(inf.get("pushes") or [], b2rows.nec_tx_pushes(row)):
                        if g[3:5] != [len(ws), len(ws)]:
                            rc.append(f"push at S + {g[0]} ns: {g[4]} of {len(ws)} words accepted")
                elif proto == "quad":
                    _actions("X read", inf.get("xreads"), [p["t"] for p in b2rows.quad_plan(row)["reads"]], s_r, rc)
                else:
                    _actions("pop", inf.get("pops"), b2rows.pops(row), s_r, rc)
            w, ainfo = adapter.pad_wave(_read_dump(rd))
            info["adapter"] = ainfo
            fin = inf.get("finish") or {}
            cols["rej"] = col([] if fin.get("op_rej") == 0 and fin.get("hif_err") == 0 else
                              [f"OP_REJ {fin.get('op_rej')} HIF_ERR {fin.get('hif_err')}"])
            cols["ill"] = col([] if fin.get("ill") == 0 else [f"ILL {fin.get('ill')} (FLAGS {fin.get('flags')})"])
            cols["ovr"] = col([] if fin.get("overrun") == int(row["overrun"]) else
                              [f"OVERRUN {fin.get('overrun')}, the row expects {int(row['overrun'])}"])
            cols["stim"] = col(b2check.stim(w, row, s_ns))
            cols["pads"] = col(b2check.pads(w, proto))
            recs = list(inf.get("records") or [])
            info["records"] = [f"{x:04X}" for x in recs]
            if proto == "nec_tx":
                r = b2check.nec_tx(w, row)
                info["tx"] = b2check._fmt_tx(r["tx"])
                info["starts"] = r["starts"]
                cols["spec"] = col(r["findings"])
            elif proto == "nec_rx":
                cols["spec"] = col(b2check.records(recs, b2rows.nec_rx_expected(row)) + b2check.drained(fin, proto))
            elif proto == "wiegand":
                cols["spec"] = col(b2check.records(recs, b2rows.wg_expected(row)) + b2check.drained(fin, proto))
            elif proto == "quad":
                reads = [{"t0_ns": g[1] * P.CLK_NS, "t1_ns": g[2] * P.CLK_NS, "x": g[3]} for g in inf.get("xreads") or []]
                info["x"] = [f"{r['x']:04X}" for r in reads]
                cols["spec"] = col(b2check.quad(reads, w, row, s_ns))
            else:
                depth = inf.get("param")
                depth = depth & 0xF if isinstance(depth, int) else None
                info["fifo_depth"] = depth
                cols["contract"] = col(b2check.pulse(recs, row, depth) + b2check.drained(fin, proto))
            pads = ["ui_in_0", "ui_in_1"] if proto in ("wiegand", "quad") else ["ui_in_0"]
            pads = [P.LED_PAD, P.LED_OE] if proto == "nec_tx" else pads
            with open(os.path.join(rd, "judge.vcd"), "w") as f:
                f.write(vcd1.to_vcd_text(vcd1.Wave({p: w.changes(p) for p in pads}, w.end_time), module="judge"))
            if proto != "pulse":
                if use_sigrok:
                    import b2sig
                    mids = [(g[1] + g[2]) * P.CLK_NS // 2 for g in inf.get("xreads") or []]
                    fs, text, _, sinfo = b2sig.judge(w, row, s_ns, rd, mids)
                    info.update(sinfo)
                    with open(os.path.join(rd, "sigrok.tsv"), "w") as f:
                        f.write(text)
                    cols["sig"] = col(fs)
                else:
                    cols["sig"] = ("FAIL", ["sigrok not run (--no-sigrok)"])
            info["s_ns"] = s_ns
        except Exception as e:  # noqa: BLE001 - an adapter or harness error is a FAIL, never a pass
            import traceback
            rc.append(f"harness: {type(e).__name__}: {e}")
            info["traceback"] = traceback.format_exc()[-3000:]
    elif row is not None:
        rc.append("no start mark s_r")
    cols["rc"] = col(rc)
    for j in names:
        cols.setdefault(j, ("FAIL", ["not judged (rc)"]))
    v, as_wanted, fails = verdict(cols, want)
    first = next((f"{j}: {cols[j][1][0]}" for j in fails if cols[j][1]), "")
    key = os.path.basename(os.path.normpath(rd))
    out = {"run": rid, "key": key, "proto": proto, "verdict": v, "want": want, "as_wanted": as_wanted, "fails": fails,
           "judges": cols, "info": info, "judge_wall_s": round(time.time() - t0, 1)}
    with open(os.path.join(rd, "verdict.json"), "w") as f:
        json.dump(out, f, indent=1, default=str)
    chk = {"nec_tx": f"tx={info.get('tx', '-')}", "quad": f"x={','.join(info.get('x', [])) or '-'}"}.get(
        proto, f"records={','.join(info.get('records', [])) or '-'}")
    line = (f"GC run={rid} key={key} proto={proto} verdict={v} want={want} as_wanted={'yes' if as_wanted else 'NO'} "
            f"fail={','.join(fails) or '-'} check={chk}" + (f" reason={first[:300]}" if first else ""))
    print(line, flush=True)
    return out


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True)
    ap.add_argument("--rows", required=True)
    ap.add_argument("--want", default="pass")
    ap.add_argument("--no-sigrok", action="store_true")
    a = ap.parse_args(argv)
    out = judge_dir(a.dir, a.rows, a.want, not a.no_sigrok)
    return 0 if out["as_wanted"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
