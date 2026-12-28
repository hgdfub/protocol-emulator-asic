#!/usr/bin/env python3
"""Run the USB case matrix on the reference model and judge every run (W3-U U2/U3).

usage: run_matrix.py --fw FILE.s --out DIR [--cases U-01,U-03] [--periods 20,25] [--rates -0.015,0,0.015]
                     [--no-sigrok]
Needs (from the repository root): _build/default/tools/asm/pasm.exe and _build/default/tools/modelrun/
modelrun_cli.exe (or $PASM, $MODELRUN), sigrok-cli, python3. Prints the result table; writes DIR/summary.txt,
DIR/findings.txt, DIR/results.json and per run DIR/runs/<run>/ (script, VCDs, state, sigrok TSV, result).
Exit 0 iff every judge of every run is PASS or n/a. Table: P = PASS, FAIL, - = n/a, x = not judged (the model
run failed).

Per clock the firmware is assembled once (cases.source_for_clock: 40 MHz values of the header); per case, clock
and host rate one model run (U-09: two, the second with the host ACK HOST_ACK_AFTER bits after the device EOP
found in the first). The judge view is vcd1.judge_view on pads uio_0 (D+) and uio_1 (D-): the chip's drive where
uio_oe is 1, else the test-bench pad level uio_in_j (never the v_* wires: V-13).

Judges (each PASS, FAIL or n/a = nothing to judge in this run):
  run  modelrun exit 0 and core0 not trapped (ILL = 0)
  stim harness self-check: sigrok decodes every scripted host packet as scripted, planted errors included
       (sigrokrun.stim_findings), and each host packet's rate read back by usb_resample.measure is within
       0.05 % of the requested factor (usb_resample.check tolerance, WP5b-0 item 10), and (V-13) each host
       packet's first edge in the judge view is at exactly the scripted time
  sig  sigrok usb_signalling + usb_packet (sigrokrun.judge): device packets and payload as expected, no warning
  crc  independent CRC5/CRC16 + SYNC/PID/stuff of every device packet (crccheck.check); n/a without device packets
  tx   usb_line.tx_findings (item 2: rate +/-1.5 %, single-edge jitter <= 1 cycle, EOP = 2 bits SE0 + 1 bit J)
  ta   usb_line.turnaround_findings (item 3: [2, 7.44) bits at the pins); n/a without device packets
  ka   usb_line.keepalive_findings (item 4); n/a unless the case sends a keep-alive
  nr   checks.no_response_findings: 18 bits after every host packet that must get no reply and after every
       device packet's release
  tr   checks.transcript_findings (expected reply per host packet; host packets as measured on the judge view)
  rb   host read-back: core0 RX FIFO words (final state export, the words a host POP returns, in order) equal the
       expected marker, payload and status words, and EV0 = 1; n/a unless the case defines one
"""
import argparse
import json
import os
import pathlib
import subprocess
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parent.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(REPO / "test" / "judges"))
import cases  # noqa: E402
import checks  # noqa: E402
import crccheck  # noqa: E402
import linedec  # noqa: E402
import sigrokrun  # noqa: E402
import usb_line  # noqa: E402
import vcd1  # noqa: E402

JUDGES = ["run", "stim", "sig", "crc", "tx", "ta", "ka", "nr", "tr", "rb"]
PASM = os.environ.get("PASM", str(REPO / "_build/default/tools/asm/pasm.exe"))
MODELRUN = os.environ.get("MODELRUN", str(REPO / "_build/default/tools/modelrun/modelrun_cli.exe"))


def assemble(fw, out, period):
    d = out / "build" / f"p{period}"
    d.mkdir(parents=True, exist_ok=True)
    (d / "usb_device.s").write_text(cases.source_for_clock(fw.read_text(), period))
    r = subprocess.run([PASM, "--tw", "8", "--prog-depth", "256", "--r", "0.8", "usb_device.s"], cwd=d,
                       capture_output=True, text=True)
    (d / "pasm.out").write_text(r.stdout + r.stderr)
    if r.returncode != 0:
        raise RuntimeError(f"pasm failed at {period} ns:\n{r.stdout}{r.stderr}")
    count = json.loads(r.stdout.strip().splitlines()[-1])
    words = [l for l in (d / "usb_device.hex").read_text().splitlines() if l.strip() and not l.startswith("#")]
    recs = cases.parse_cfg((d / "usb_device.cfg").read_text())
    return {"dir": d, "hex": d / "usb_device.hex", "recs": recs, "n": len(words), "count": count}


def parse_state(path):
    st = {}
    for line in path.read_text().splitlines():
        if line.startswith("#") or not line.strip():
            continue
        k, v = line.split()
        st[k] = int(v, 16) if v.startswith("0x") else v
    return st


def model_run(rd, case, period, factor, build, extra=None):
    rd.mkdir(parents=True, exist_ok=True)
    (rd / build["hex"].name).write_bytes(build["hex"].read_bytes())
    text, meta = cases.script(case, period, factor, build["hex"].name, build["recs"], build["n"], extra=extra)
    (rd / "script.txt").write_text(text)
    (rd / "meta.json").write_text(json.dumps(meta, indent=1))
    t = time.time()
    r = subprocess.run([MODELRUN, "script.txt", "pad.vcd", "--export", "state.txt"], cwd=rd,
                       capture_output=True, text=True)
    meta["model_s"] = round(time.time() - t, 3)
    (rd / "modelrun.out").write_text(r.stdout + r.stderr)
    return r, meta


def verdict(f, applicable=True):
    if not applicable:
        return ("n/a", [])
    return ("FAIL" if f else "PASS", f)


def judge_run(rd, case, meta, period, r, use_sigrok, wrong_view=False):
    res = {}
    if r.returncode != 0:
        res["run"] = ("FAIL", [f"modelrun rc={r.returncode}: {r.stderr.strip()[-500:]}"])
        return res, None
    st = parse_state(rd / "state.txt")
    res["run"] = verdict([f"core0 trapped (ILL = 1, PC 0x{st['core0.PC']:02X})"] if st.get("core0.ILL") else [])
    pad = vcd1.parse_file(rd / "pad.vcd")
    if wrong_view:   # negative control of the V-13 guard only: the host side taken from V, not from the pads
        pad = vcd1.Wave({n: (pad.changes("v_" + n) if n.startswith("uio_in_") else pad.changes(n))
                         for n in pad.names()}, pad.end_time)
    view = vcd1.judge_view(pad, {"usb_dp": "uio_0", "usb_dm": "uio_1"}, [])
    vcd1.validate_view(view, {"clk_ns": period, "view": "judge"})
    jtext = vcd1.to_vcd_text(view)
    if not jtext.rstrip().endswith(f"#{view.end_time}") and f"\n#{view.end_time}\n" not in jtext:
        jtext += f"#{view.end_time}\n"   # vcd1.to_vcd_text writes change times only; the run lasts to end_time
    (rd / "judge.vcd").write_text(jtext)
    if vcd1.parse_file(rd / "judge.vcd").end_time != view.end_time:
        raise RuntimeError(f"{rd}/judge.vcd does not end at {view.end_time} ns")
    bit = cases.BIT_NS
    pk = linedec.packets(view, bit)
    dev = [p for p in pk if p["driver"] == "d"]
    hostp = [p for p in pk if p["driver"] == "h"]
    exp_host = meta["host"]
    # the host packets as measured at the pins, matched in order with the script
    tr = []
    if len(hostp) != len(exp_host):
        tr.append(f"host packets on the bus: {len(hostp)}, scripted: {len(exp_host)}")
    host = []
    for k, h in enumerate(exp_host):
        m = hostp[k] if k < len(hostp) else None
        host.append({"name": h["name"], "t0": m["t0"] if m else h["t0"],
                     "eop_end": (m["eop"] if m and m["eop"] is not None else h["eop_end"]),
                     "expect": h["expect"], "payload": h["payload"]})
    devl = [{"name": p.get("name") or "?", "t0": p["t0"], "payload": p.get("payload", []),
             "valid": bool(p.get("sync_ok") and p.get("pid_ok") and not p["stuff_err"] and p["eop"] is not None
                           and not p["mixed"])} for p in dev]
    tr += checks.transcript_findings(host, devl, bit, cases.NO_RESPONSE_BITS)
    res["tr"] = verdict(tr)
    windows = [(h["eop_end"], f"after host {h['name']}") for h in host if h["expect"] == "NONE"]
    windows += [(p["end"], f"after the device's {p.get('name')} at {p['t0']} ns") for p in dev if p["end"]]
    res["nr"] = verdict(checks.no_response_findings(view, windows, bit, cases.NO_RESPONSE_BITS))
    res["tx"] = verdict(usb_line.tx_findings(view, bit, period), bool(dev))
    res["ta"] = verdict(usb_line.turnaround_findings(view, bit), bool(dev))
    res["ka"] = verdict(usb_line.keepalive_findings(view), any(p["kind"] == "keepalive" for p in hostp))
    crc = []
    for p in dev:
        crc += crccheck.check(p)
    res["crc"] = verdict(crc, bool(dev))
    expected_dev = [(h["expect"], h["payload"]) for h in exp_host if h["expect"] != "NONE"]
    if use_sigrok:
        rs = sigrokrun.rows(rd / "judge.vcd")
        (rd / "sigrok.tsv").write_text(sigrokrun.tsv(rs))
        res["sig"] = verdict(sigrokrun.judge(view, rs, expected_dev))
        rate = [f"host {h['name']} at {h['t0']} ns: resampled rate factor {h['rate']}, requested {meta['factor']}"
                for h in exp_host if h["pid"] != "keep-alive"   # 2 edges, 2 bits apart: ns rounding alone is 0.075 %
                and abs(h["rate"] / meta["factor"] - 1) > 0.0005]   # usb_resample.check tolerance
        # V-13 guard: the host side of the judge view is the test-bench pad level, so each host packet's first
        # edge is at exactly the scripted ns (from the v_* wires it would be 1-2 cycles later, on the clock grid)
        v13 = [f"host {h['name']}: first edge in the judge view at {m['t0']} ns, scripted {h['t0']} ns"
               for h, m in zip(exp_host, hostp) if m["t0"] != h["t0"]]
        res["stim"] = verdict(sigrokrun.stim_findings(rs, exp_host, bit) + rate + v13)
    else:
        res["sig"] = res["stim"] = ("n/a", ["sigrok not run (--no-sigrok)"])
    if case.readback is not None:
        n = st.get("core0.RXF.COUNT", 0)
        got = [st.get(f"core0.RXF.{k}") for k in range(n)]
        rb = []
        if got != list(case.readback):
            rb.append("RX FIFO " + " ".join(f"{w:04X}" if isinstance(w, int) else str(w) for w in got)
                      + ", expected " + " ".join(f"{w:04X}" for w in case.readback))
        if not (st.get("EVT", 0) & 1):
            rb.append(f"EV0 (packet ready) not set: EVT = 0x{st.get('EVT', 0):02X}")
        res["rb"] = verdict(rb)
    else:
        res["rb"] = ("n/a", [])
    meas = []
    for p in dev:   # U-11 / U-13 numbers for the receipt (the judges above decide; these are only reported)
        before = [h["eop_end"] for h in host if h["eop_end"] < p["t0"]]
        meas.append({"pkt": p.get("name"), "t0": p["t0"],
                     "turnaround_bits": round((p["t0"] - before[-1]) / bit, 3) if before else None,
                     "se0_bits": round((p["eop"] - p["se0"]) / bit, 3) if p["eop"] and p["se0"] else None,
                     "j_bits": round((p["end"] - p["eop"]) / bit, 3) if p["end"] and p["eop"] else None})
    info = {"dev": [f"{p.get('name')}@{p['t0']}" for p in dev], "meas": meas, "EVT": st.get("EVT"),
            "UNDERRUN": st.get("core0.UNDERRUN"), "OVERRUN": st.get("core0.OVERRUN"), "PC": st.get("core0.PC"),
            "RXF": [st.get(f"core0.RXF.{k}") for k in range(st.get("core0.RXF.COUNT", 0))],
            "notes": [l for l in r.stderr.splitlines() if l.startswith("modelrun: note")][:20]}
    return res, (dev, info)


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--fw", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--cases", default="")
    ap.add_argument("--periods", default="20,25")
    ap.add_argument("--rates", default=",".join(str(r) for r in cases.RATES))
    ap.add_argument("--no-sigrok", action="store_true")
    ap.add_argument("--wrong-view-v", action="store_true",
                    help="negative control: build the judge view from the v_uio_in wires (V-13 says never)")
    a = ap.parse_args(argv)
    fw, out = pathlib.Path(a.fw), pathlib.Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    periods = [int(p) for p in a.periods.split(",")]
    rates = [float(r) for r in a.rates.split(",")]
    want = set(a.cases.split(",")) if a.cases else None
    builds = {p: assemble(fw, out, p) for p in periods}
    for p in periods:
        print(f"firmware {fw} at {p} ns: {builds[p]['count']['total_words']} words "
              f"(pasm count row: {json.dumps(builds[p]['count'], separators=(',', ':'))})")
    crccheck._load()
    print(f"usb-crc-check self-test (probe/judges/usb-crc/usbcrc_check.py): {crccheck.SELFTEST.strip().splitlines()[-1]}")
    results, t_all = [], time.time()
    for case in cases.all_cases():
        if want and case.cid not in want:
            continue
        for p in periods:
            for rate in rates:
                factor = 1 + rate
                tag = f"{case.cid}_p{p}_r{rate * 100:+.1f}"
                rd = out / "runs" / tag
                r, meta = model_run(rd, case, p, factor, builds[p])
                res, extra = judge_run(rd, case, meta, p, r, not a.no_sigrok, a.wrong_view_v)
                results.append({"run": tag, "case": case.cid, "period": p, "rate": rate, "pass": "",
                                "judges": res, "info": extra[1] if extra else None, "model_s": meta["model_s"]})
                if case.host_ack:
                    data = [d for d in (extra[0] if extra else []) if (d.get("name") or "").startswith("DATA")]
                    tag2 = tag + "_ack"
                    if not data or data[0]["eop"] is None:
                        results.append({"run": tag2, "case": case.cid, "period": p, "rate": rate, "pass": "",
                                        "judges": {"run": ("FAIL", ["run 1 has no device DATA packet: the host "
                                                                    "ACK cannot be placed"])},
                                        "info": None, "model_s": 0})
                        continue
                    ack = cases.Pkt("ACK", cases.handshake(cases.PID.ACK), "NONE")
                    t_ack = data[0]["eop"] + cases.HOST_ACK_AFTER * cases.BIT_NS / factor
                    rd2 = out / "runs" / tag2
                    r2, meta2 = model_run(rd2, case, p, factor, builds[p], extra=(ack, t_ack))
                    meta2["host_ack_t0"] = round(t_ack)
                    (rd2 / "meta.json").write_text(json.dumps(meta2, indent=1))
                    res2, extra2 = judge_run(rd2, case, meta2, p, r2, not a.no_sigrok, a.wrong_view_v)
                    results.append({"run": tag2, "case": case.cid, "period": p, "rate": rate, "pass": "",
                                    "judges": res2, "info": extra2[1] if extra2 else None,
                                    "model_s": meta2["model_s"]})
    lines, flines = [], []
    hdr = f"{'run':28} " + " ".join(f"{j:4}" for j in JUDGES) + "  cell"
    lines.append(hdr)
    counts = {j: {"PASS": 0, "FAIL": 0, "n/a": 0} for j in JUDGES}
    n_fail = 0
    for row in results:
        js = row["judges"]
        cells = []
        for j in JUDGES:
            if j in js:
                counts[j][js[j][0]] += 1
                cells.append({"PASS": "P", "FAIL": "FAIL", "n/a": "-"}[js[j][0]])
            else:
                cells.append("x")       # not judged: the model run failed
        ok = all(v[0] != "FAIL" for v in js.values())
        row["pass"] = "PASS" if ok else "FAIL"
        n_fail += not ok
        lines.append(f"{row['run']:28} " + " ".join(f"{c:4}" for c in cells) + f"  {row['pass']}")
        for j in JUDGES:
            if j in js and js[j][0] == "FAIL":
                for f in js[j][1]:
                    flines.append(f"{row['run']} {j}: {f}")
    lines.append("")
    lines.append("judge totals: " + "; ".join(f"{j} {c['PASS']} pass {c['FAIL']} fail {c['n/a']} n/a"
                                              for j, c in counts.items()))
    lines.append(f"runs: {len(results)}, cells PASS {len(results) - n_fail}, FAIL {n_fail}; "
                 f"wall {time.time() - t_all:.1f} s")
    text = "\n".join(lines) + "\n"
    print(text, end="")
    (out / "summary.txt").write_text(text)
    (out / "findings.txt").write_text("\n".join(flines) + ("\n" if flines else ""))
    (out / "results.json").write_text(json.dumps(results, indent=1, default=str))
    if flines:
        print("findings (first 60):")
        print("\n".join(flines[:60]))
    return 0 if n_fail == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
