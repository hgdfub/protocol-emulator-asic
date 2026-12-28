#!/usr/bin/env python3
"""W7-A2: judge one G-C run on the RTL with the W3 judges, unchanged (role 乙; docs/plans/w7-a2/README.md §3).

Input: the run's plan (gc_prep.py), the simulation's result.json (gc_tests.py) and the pin dump (tb_host +dumpvcd).
The dump becomes the W3 pad view and judge view through test/host/adapter.py (W7-A1 §6: time 0 = edge 0); the cfg
is built as W3's run_case does (test/proto_model/run_matrix.py, run_spi.py, run_i2c.py) with the RTL run's facts in
place of the model run's: the receive stimulus moved by the run's shift (gcplan.shift_stim), the host OPs at their
RTL action cycles (check-6 events, gcplan.event_script -> views.events), the RX words the host popped (XFER), FLAGS
(OVERRUN, ILL) read through host_if. Every judge call is the W3 one.

Columns as W3 (run_matrix.JUDGES etc.) with the run-hygiene columns on the RTL:
  rc   the host finished (result.complete), no bench error, the adapter accepted the dump
  ill  FLAGS.ILL of core 0 = 0 (READ 0x09 after the run, isa A.9)
  rej  CHIP_STAT.OP_REJ = 0 and HIF_ERR = 0 after the run (A.9, A.10.1)
  mw   n/a: the RTL has no model notes (W3 ruling Q7 is about the model's notes)
  od   I2C: the pad monitor (test/host/padmon.py) saw no contention and no X; n/a for UART and SPI (no open-drain pad)
  fp   (SPI, I2C) n/a: the peer is live in the simulation (closed loop), no fixed-point replay
Verdict (W3's rule): PASS iff the set of FAIL columns equals the case's expected set and rc is PASS. A calibration
row (--want red:J) is as wanted iff the verdict is FAIL with J among the FAIL columns.

usage: gc_judge.py --dir RUNDIR [--want pass|red:J]   (RUNDIR holds plan.json, result.json, pins.vcd)
Writes RUNDIR/verdict.json, RUNDIR/judge.vcd, cfg.json, sigrok TSVs; prints one 'GC run=...' line; exit 0 iff as
wanted."""
import argparse
import json
import pathlib
import sys
import os
import time

HERE = pathlib.Path(__file__).resolve().parent
REPO = pathlib.Path(os.environ.get("HOST_REPO", HERE.parents[3])).resolve()
for d in ("test/proto_model", "test/judges", "fw/host", "test/host"):
    sys.path.insert(0, str(REPO / d))
sys.path.insert(0, str(HERE))
import gcplan  # noqa: E402
import adapter  # noqa: E402
import annot  # noqa: E402
import n9  # noqa: E402
import pads  # noqa: E402
import vcd1  # noqa: E402
import views  # noqa: E402
import run_matrix as rm  # noqa: E402
import uartcases as uc  # noqa: E402
import gc_prep  # noqa: E402


def na():
    return ("n/a", [])


def common(plan, res, ad_err):
    out = {}
    why = []
    if ad_err:
        why.append(f"adapter: {ad_err}")
    if not res.get("complete"):
        why.append(f"host not complete: {res.get('error')}")
    out["rc"] = rm.verdict(why)
    fin = (res.get("info") or {}).get("finish") or {}
    if not fin:
        out["ill"] = rm.verdict(["no FLAGS read"])
        out["rej"] = rm.verdict(["no CHIP_STAT / HIF_ERR read"])
    else:
        out["ill"] = rm.verdict([f"core 0 FLAGS 0x{fin['flags']:04X}: ILL = 1"] if fin["ill"] else [])
        r = []
        if fin["op_rej"]:
            r.append(f"CHIP_STAT 0x{fin['chip_stat']:04X}: OP_REJ = 1")
        if fin["hif_err"]:
            r.append(f"HIF_ERR 0x{fin['hif_err']:04X}")
        out["rej"] = rm.verdict(r)
    out["mw"] = na()
    return out


def events(plan, res):
    return views.events(gcplan.event_script(plan["clk"], [(c, k, a) for c, k, a in res.get("ops", [])]), plan["clk"])


def judge_uart(plan, res, pw, view, rd, case, res_cols):
    clk = case.clk
    jpath = rd / "judge.vcd"
    rm.write_view(view, jpath)
    build = {"recs": plan["recs"], "wrap": plan["wrap"]}
    u = {"baud": case.baud, "data_bits": case.n, "parity": case.parity, "stop_bits": case.stop,
         "declared_tolerance_pct": 2.0, "direction": case.direction}
    info = {}
    rx_words = None
    stim = None
    if case.direction == "tx":
        bp, bm = uc.decoder_baud(case.baud, +1), uc.decoder_baud(case.baud, -1)
        u.update({"x_tx_pct": uc.X_TX_PCT[clk], "decode_bit_ns": {"plus": 1e9 / bp, "minus": 1e9 / bm},
                  "fifo_depth": uc.FIFO_DEPTH})
        segs = []
        t0 = rm.first_start(view.changes("uart_tx"))
        if case.seg_kind and t0 is not None:
            segs.append({"line": "uart_tx", "kind": case.seg_kind, "start_ns": int(t0), "end_ns": int(view.end_time),
                         "sign": "0", "bit_ns": 1e9 / case.baud})
        u["segments"] = segs
        if case.n8:
            u["claimed_class"] = case.seg_kind
        info["decoder_baud"] = {"nominal": case.baud, "plus": bp, "minus": bm}
        starts = rm.uartline.frame_starts(view.changes("uart_tx"), case.n, case.parity, 1e9 / case.baud)
        T = 1e9 / case.baud
        fb = uc.frame_bits(case.n, case.parity, case.stop)
        idle = [round((b - a - fb * T) / T, 2) for a, b in zip(starts, starts[1:])]
        info.update({"frames_on_line": len(starts), "first_start_ns": t0,
                     "idle_bits_between_frames": [x for x in idle if x > 0.5]})
    else:
        stim = gcplan.shift_stim(plan["stim"], res["info"]["shift_ns"])
        kind = case.rx.get("kind", "stimulus")
        u["segments"] = [{"line": "uart_rx", "kind": kind, "start_ns": int(s["start_ns"]), "end_ns": int(s["end_ns"]),
                          "sign": s["sign"], "bit_ns": s["bit_ns"]} for s in stim["segments"]]
        frames = [{k: f[k] for k in ("start_ns", "data", "parity_bit", "stop_bit")} for f in stim["frames"]]
        if case.ov:
            frames = frames[:8] + frames[12:]
        u["frames"] = frames
        u["overrun"] = res["info"]["finish"]["overrun"]
        if case.n8:
            u["claimed_class"] = kind
            u["fifo_depth"] = uc.FIFO_DEPTH
        rx_words = list(res["pops"])
        dec = []
        for w in rx_words:
            try:
                d = uc.hw.uart_rx_decode(w, case.n, case.parity)
                dec.append(f"{d['data']:02X}" + "".join(f"/{k}" for k in ("pe", "fe", "brk") if d[k]))
            except ValueError as e:
                dec.append(f"invalid({e})")
        info.update({"rx_decoded": dec, "pops": len(rx_words), "overrun": u["overrun"],
                     "frames_sent": len(stim["frames"]), "shift_ns": res["info"]["shift_ns"]})
    c = views.cfg(clk, "uart", events=events(plan, res), uart=u, rx_words=rx_words)
    (rd / "cfg.json").write_text(views.dump(c))
    res_cols["od"] = na()
    try:
        vcd1.validate_view(vcd1.parse_file(str(jpath)), c)
        res_cols["v1"] = rm.verdict([])
    except vcd1.VcdError as e:
        res_cols["v1"] = rm.verdict([str(e)])
    res_cols["c6"] = rm.verdict([f"{p} cycle {cy}: {g} cycles after the previous edge"
                                 for p, cy, g in pads.toggle_violations(pw, clk, c["events"], [])][:5])
    res_cols["n9d"] = rm.verdict(n9.outer_side_findings(pw, view, uc.PINS))
    if case.direction == "tx":
        exp = list(case.chars)
        for col, b in (("s0", case.baud), ("sp", info["decoder_baud"]["plus"]), ("sm", info["decoder_baud"]["minus"])):
            rows = rm.sigrok_rows(jpath, "tx", b, case.n, case.parity)
            (rd / f"sigrok_{col}.tsv").write_text(rm.tsv(rows))
            res_cols[col] = rm.verdict(annot.compare_text(rm.tsv(rows), exp, ["tx-data"])[:8])
        res_cols["7c"] = rm.verdict(rm.uart_dev.decode_bit_findings(c["uart"]))
        res_cols["n1"] = rm.verdict(rm.n1.findings(view, c) if case.n1 else [], case.n1)
        res_cols["n2"] = rm.verdict(rm.n2.findings(view, c) if case.stop == 2 else [], case.stop == 2)
        res_cols["n8"] = rm.verdict(rm.n8.findings(view, c) if case.n8 else [], case.n8)
        for j in ("c7", "n9a", "n3", "ov"):
            res_cols[j] = rm.verdict([], False)
        if case.cid == "W-03b":
            long_ = [x for x in info["idle_bits_between_frames"] if x >= rm.IDLE_MIN_BITS]
            res_cols["pre"] = rm.verdict([] if len(long_) == 2 else
                                         [f"idle gaps on uart_tx (bits): {info['idle_bits_between_frames']}; the case "
                                          f"needs two >= {rm.IDLE_MIN_BITS}"])
        else:
            res_cols["pre"] = rm.verdict([], False)
    else:
        res_cols["c7"] = rm.verdict(rm.uart_dev.segment_findings(view.changes("uart_rx"), c["uart"]))
        n3_f = rm.n3.findings(c)
        info["ex2_exemption"] = rm.ex2_exemption_state(n3_f)
        fa, recorded, allrows, info["ex2"] = rm.rx_n9a(case, stim, view.changes("uart_rx"), uc.ex2_chip(case, build),
                                                       n9.sigrok_uart_rows, jpath, exemption_off=info["ex2_exemption"])
        (rd / "sigrok_stim.tsv").write_text(rm.tsv(allrows))
        res_cols["n9a"] = rm.verdict(fa[:8])
        info["n9a_recorded"] = recorded
        res_cols["n3"] = rm.verdict(n3_f[:8])
        res_cols["n8"] = rm.verdict(rm.n8.findings(view, c) if case.n8 else [], case.n8)
        res_cols["ov"] = rm.verdict([] if u["overrun"] == 1 else ["OVERRUN = 0 at the end; W-07 expects 1"], case.ov)
        for j in ("s0", "sp", "sm", "7c", "n1", "n2", "pre"):
            res_cols[j] = rm.verdict([], False)
    return info


def judge_spi(plan, res, pw, view, rd, case, res_cols):
    import run_spi
    import spicases as sc
    import n4_spi_cpol as n4
    import n5_spi_sck as n5
    import n12_spi_keep as n12
    clk = case.clk
    jpath = rd / "judge.vcd"
    rm.write_view(view, jpath)
    rx_words = list(res["pops"])
    words = plan["tx_words"]
    push_cycles = [c for c, _ in res["pushes"]]
    requests = sc.requests(words, push_cycles, clk)
    spi = dict(case.spi)
    c12_err = None
    try:
        spi["transfers"] = views.spi_transfers(view.changes("spi_sck"), view.changes("spi_cs_n"), requests, case.w)
    except ValueError as e:
        c12_err = str(e)
        spi["transfers"] = []
    info = {"c12": spi["transfers"] if c12_err is None else c12_err, "requests": requests}
    c = views.cfg(clk, "spi", events=events(plan, res), spi=spi, rx_words=rx_words)
    (rd / "cfg.json").write_text(views.dump(c))
    res_cols["od"] = na()
    res_cols["fp"] = na()
    try:
        vcd1.validate_view(vcd1.parse_file(str(jpath)), c)
        res_cols["v1"] = rm.verdict([])
    except vcd1.VcdError as e:
        res_cols["v1"] = rm.verdict([str(e)])
    res_cols["c6"] = rm.verdict([f"{p} cycle {cy}: {g} cycles after the previous edge"
                                 for p, cy, g in pads.toggle_violations(pw, clk, c["events"], [])][:5])
    res_cols["n9d"] = rm.verdict(n9.outer_side_findings(pw, view, sc.PINS))
    rows = run_spi.sigrok_spi_rows(jpath, case.spi)
    text = run_spi.tsv(rows)
    (rd / "sigrok.tsv").write_text(text)
    mosi = sc.data_words(case.w) * 2
    peerw = sc.peer_words(case.w)
    res_cols["smo"] = rm.verdict(annot.compare_text(text, mosi, ["mosi-data"])[:8])
    res_cols["smi"] = rm.verdict(annot.compare_text(text, peerw, ["miso-data"])[:8])
    res_cols["n4"] = rm.verdict(n4.findings(view, c)[:8])
    f5, rec5 = n5.findings(view, c)
    res_cols["n5"] = rm.verdict(f5[:8])
    info["word_gaps"] = rec5[:20]
    res_cols["n9c"] = rm.verdict(n9.peer_spi_findings(view, case.spi, clk)[:8])
    res_cols["n12"] = rm.verdict([c12_err] if c12_err else n12.findings(view, c)[:8])
    rx = []
    try:
        rx_values = [sc.hw.spi_rx_decode(w, case.w) for w in rx_words]
    except ValueError as e:
        rx_values = None
        rx.append(f"RX word not a {case.w}-bit value: {e}")
    if rx_values is not None and rx_values != peerw:
        rx.append("RX words " + " ".join(f"{x:04X}" for x in rx_words) + ", expected the peer's "
                  + " ".join(f"{x:04X}" for x in peerw))
    res_cols["rx"] = rm.verdict(rx)
    info["rx_words"] = [f"0x{x:04X}" for x in rx_words]
    return info


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True)
    ap.add_argument("--want", default="pass")
    a = ap.parse_args(argv)
    rd = pathlib.Path(a.dir)
    t0 = time.time()
    plan = json.loads((rd / "plan.json").read_text())
    run = plan["run"]
    try:
        res = json.loads((rd / "result.json").read_text())
    except (OSError, ValueError) as e:
        res = {"complete": False, "error": f"no result.json: {e}"}
    proto, case = gc_prep.all_cases()[run]
    if plan.get("mutant", "").startswith("cfg:"):
        case.mut = {plan["mutant"][4:]: True}
    ad_err = None
    pw = view = None
    try:
        pw, ainfo = adapter.pad_wave((rd / "pins.vcd").read_text())
        pins = {"uart": uc.PINS}.get(proto)
        if proto == "spi":
            import spicases as sc
            pins = sc.PINS
        elif proto == "i2c":
            import i2ccases as ic
            pins = ic.PINS
        view = views.judge_view(pw, proto, pins)
    except Exception as e:  # noqa: BLE001 - the adapter refused the dump: rc FAIL
        ad_err = f"{type(e).__name__}: {e}"
    cols = common(plan, res, ad_err)
    info = {}
    if view is not None and res.get("complete"):
        try:
            if proto == "uart":
                info = judge_uart(plan, res, pw, view, rd, case, cols)
            elif proto == "spi":
                info = judge_spi(plan, res, pw, view, rd, case, cols)
            else:
                import gci2c
                info = gci2c.judge(plan, res, pw, view, rd, case, cols)
        except Exception as e:  # noqa: BLE001 - a judging harness error is a FAIL, never a pass
            import traceback
            cols["rc"] = rm.verdict([f"harness error: {type(e).__name__}: {e}"])
            info["traceback"] = traceback.format_exc()[-3000:]
    fails = sorted(j for j, v in cols.items() if v[0] == "FAIL")
    expect = set(plan.get("expect_fail", []))
    verdict = "PASS" if set(fails) == expect and cols["rc"][0] == "PASS" else "FAIL"
    if a.want == "pass":
        as_wanted = verdict == "PASS"
    elif a.want.startswith("red:"):
        as_wanted = verdict == "FAIL" and a.want[4:] in fails and cols["rc"][0] == "PASS"
    else:
        raise SystemExit(f"--want {a.want}")
    first = next((f"{j}: {v[1][0]}" for j, v in sorted(cols.items()) if v[0] == "FAIL" and v[1]), "")
    out = {"run": run, "proto": proto, "verdict": verdict, "want": a.want, "as_wanted": as_wanted, "fails": fails,
           "expect_fail": sorted(expect), "judges": cols, "info": info, "mutant": plan.get("mutant", ""),
           "cycles": (res.get("info") or {}).get("end"), "judge_wall_s": round(time.time() - t0, 1)}
    (rd / "verdict.json").write_text(json.dumps(out, indent=1, default=str))
    line = (f"GC run={run} proto={proto} verdict={verdict} want={a.want} as_wanted={'yes' if as_wanted else 'NO'} "
            f"fail={','.join(fails) or '-'} expect={','.join(sorted(expect)) or '-'}"
            + (f" mutant={plan['mutant']}" if plan.get("mutant") else "")
            + f" cycles={out['cycles']}" + (f" reason={first[:300]}" if first else ""))
    print(line, flush=True)
    return 0 if as_wanted else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
