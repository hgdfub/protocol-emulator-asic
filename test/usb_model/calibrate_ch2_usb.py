#!/usr/bin/env python3
"""Calibration of the W3-U USB judges on channel 2's batch-2 cases (judge calibration design §5; brief
docs/plans/w3-cal-ch2/BRIEF-CH2-B2-USB.txt). Main-session runner: it composes the judges exactly as
run_matrix.judge_run does for a model run, applied to the independent author's judge-view VCDs:

  check 11 (device-packet validity): crccheck.check on every device packet; usb_line.tx_findings (bit period, EOP);
           sigrokrun.judge (decode, warnings, PID sequence and payload against the case's expected replies); and the
           decoder validity of each device packet (SYNC, PID check field, stuffing, an EOP, one driver);
  check 12 (transcript): checks.transcript_findings (host packets matched in order with the case's "expected"
           entries) and checks.no_response_findings (18 bits after every NONE host packet and after every device
           packet), plus a finding when the number of host packets on the bus differs from the expected list.
A case whose VCD is refused by vcd1 (parse or validate_view) is RED, marked "input error", as in calibrate_ch2.py.
Prints one line per case: check, case, label, verdict, AGREE/DISAGREE, reasons; then a summary. Exit 0 only if every
case agrees. Needs sigrok-cli (run it in protoemu-judge).

usage: calibrate_ch2_usb.py CASES_DIR [11] [12]
"""
import csv
import json
import pathlib
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "judges"))
import checks  # noqa: E402
import crccheck  # noqa: E402
import linedec  # noqa: E402
import sigrokrun  # noqa: E402
import usb_line  # noqa: E402
import vcd1  # noqa: E402

NO_RESPONSE_BITS = 18


def expect_of(resp):
    if isinstance(resp, dict):
        return resp["pid"], [int(b, 16) for b in resp.get("payload", [])]
    return resp, []


def judge(k, base, cfg):
    bit = cfg["usb"]["bit_ns"]
    try:
        view = vcd1.parse_file(base.with_suffix(".vcd"))
        vcd1.validate_view(view, {"clk_ns": cfg["clk_ns"], "view": "judge"})
    except (vcd1.VcdError, ValueError) as e:
        return ["input error: " + str(e)]
    pk = linedec.packets(view, bit)
    dev = [p for p in pk if p["driver"] == "d"]
    hostp = [p for p in pk if p["driver"] == "h"]
    exp = cfg["usb"]["expected"]
    if k == 11:
        f = []
        for p in dev:
            f += crccheck.check(p)
            if not (p.get("sync_ok") and p.get("pid_ok") and not p["stuff_err"] and p["eop"] is not None
                    and not p["mixed"]):
                f.append(f"device packet at {p['t0']} ns not valid (sync {p.get('sync_ok')}, pid {p.get('pid_ok')}, "
                         f"stuff error {bool(p['stuff_err'])}, eop {p['eop']}, mixed {p['mixed']})")
        if dev:
            f += usb_line.tx_findings(view, bit, cfg["clk_ns"])
        expected_dev = [expect_of(e["response"]) for e in exp if expect_of(e["response"])[0] != "NONE"]
        with tempfile.TemporaryDirectory() as d:
            j = pathlib.Path(d) / "judge.vcd"
            text = vcd1.to_vcd_text(view)
            if not text.rstrip().endswith(f"#{view.end_time}") and f"\n#{view.end_time}\n" not in text:
                text += f"#{view.end_time}\n"
            j.write_text(text)
            f += sigrokrun.judge(view, sigrokrun.rows(j), expected_dev)
        return f
    tr = []
    if len(hostp) != len(exp):
        tr.append(f"host packets on the bus: {len(hostp)}, expected entries: {len(exp)}")
    host = []
    for i, e in enumerate(exp):
        m = hostp[i] if i < len(hostp) else None
        name, payload = expect_of(e["response"])
        host.append({"name": (m.get("name") if m else None) or e.get("host_packet", "?"),
                     "t0": m["t0"] if m else e["host_eop_ns"], "eop_end": e["host_eop_ns"],
                     "expect": name, "payload": payload})
    devl = [{"name": p.get("name") or "?", "t0": p["t0"], "payload": p.get("payload", []),
             "valid": bool(p.get("sync_ok") and p.get("pid_ok") and not p["stuff_err"] and p["eop"] is not None
                           and not p["mixed"])} for p in dev]
    tr += checks.transcript_findings(host, devl, bit, NO_RESPONSE_BITS)
    windows = [(h["eop_end"], f"after host {h['name']}") for h in host if h["expect"] == "NONE"]
    windows += [(p["end"], f"after the device's {p.get('name')} at {p['t0']} ns") for p in dev if p["end"]]
    return tr + checks.no_response_findings(view, windows, bit, NO_RESPONSE_BITS)


def main(argv):
    root = pathlib.Path(argv[1])
    ks = [int(a) for a in argv[2:]] or [11, 12]
    agree = disagree = 0
    for k in ks:
        with open(root / str(k) / "labels.tsv", newline="") as fh:
            rows = list(csv.DictReader(fh, delimiter="\t"))
        for r in rows:
            base = root / str(k) / r["case"]
            cfg = json.loads(base.with_suffix(".cfg.json").read_text())
            f = judge(k, base, cfg)
            v = "RED" if f else "GREEN"
            ok = v == r["expected"]
            agree += ok
            disagree += not ok
            print(f"{k}\t{r['case']}\t{r['expected']}\t{v}\t{'AGREE' if ok else 'DISAGREE'}\t{'; '.join(f)[:400]}")
    print(f"summary: {agree} agree, {disagree} disagree")
    return 0 if disagree == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
