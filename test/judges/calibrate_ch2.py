#!/usr/bin/env python3
"""Calibration run: every channel-2 case through the WP5b-0 checks (judge calibration design
docs/plans/2026-11-14-w3-judge-calibration.md §1, §4). Prints one line per case: check, case, label, verdict, and
AGREE or DISAGREE with the reason the check gave; then a summary. Exit 0 only if every case agrees.
A check that refuses its input (VcdError / ValueError) is a RED verdict, marked "input error".

usage: calibrate_ch2.py CASES_DIR [CHECK ...]
"""
import csv
import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import annot  # noqa: E402
import i2c_timing  # noqa: E402
import pads  # noqa: E402
import uart_dev  # noqa: E402
import usb_line  # noqa: E402
import usb_resample  # noqa: E402
import vcd1  # noqa: E402


def verdict(k, base, cfg):
    """Return (RED|GREEN, reason)."""
    if k == 9:
        f = annot.compare_files(base.with_suffix(".tsv"), base.with_suffix(".expected.txt"), cfg["payload_classes"])
        return ("RED", "; ".join(f)) if f else ("GREEN", "")
    w = vcd1.parse_file(base.with_suffix(".vcd"))
    if k == 1:
        vcd1.validate_view(w, cfg)
        if cfg["view"] == "pad":
            f = pads.toggle_violations(w, cfg["clk_ns"], cfg.get("events", []), cfg.get("rst_n_low", []))
            f += pads.open_drain_violations(w, cfg["clk_ns"], cfg.get("open_drain", []))
        else:
            f = pads.judge_open_drain_violations(w, [l for l in cfg.get("open_drain", []) if l in w.names()])
        return ("RED", f"planted error kept: {f}") if f else ("GREEN", "valid")
    if k in (2, 3, 4):
        bit = cfg["usb"]["bit_ns"]
        f = {2: lambda: usb_line.tx_findings(w, bit, cfg["clk_ns"]), 3: lambda: usb_line.turnaround_findings(w, bit),
             4: lambda: usb_line.keepalive_findings(w)}[k]()
        return ("RED", "; ".join(f)) if f else ("GREEN", "")
    if k == 5:
        f = pads.open_drain_violations(w, cfg["clk_ns"], cfg.get("open_drain", []))
        return ("RED", str(f)) if f else ("GREEN", "")
    if k == 6:
        f = pads.toggle_violations(w, cfg["clk_ns"], cfg.get("events", []), cfg.get("rst_n_low", []))
        return ("RED", str(f)) if f else ("GREEN", "")
    if k == 7:
        u = cfg["uart"]
        ok, d = uart_dev.check(w.changes("uart_rx"), u["baud"], declared_pct=u["declared_tolerance_pct"],
                               data_bits=u["data_bits"], parity=u["parity"], stop_bits=u["stop_bits"])
        return ("GREEN" if ok else "RED"), f"delta {d * 100:+.4f} %"
    if k == 8:
        c = cfg["i2c"]
        f, _ = i2c_timing.check(w, mode=c["mode"], role=c["role"], configured_tlow_ns=c["configured_tlow_ns"])
        return ("RED", "; ".join(f)) if f else ("GREEN", "")
    if k == 10:
        req = usb_resample.NOMINAL_NS / cfg["usb"]["bit_ns"]
        ok, got = usb_resample.check(w, req)
        return ("GREEN" if ok else "RED"), f"requested {req:.5f} measured {got:.5f}"
    raise ValueError(f"unknown check {k}")


def main(argv):
    root = pathlib.Path(argv[1])
    checks = [int(a) for a in argv[2:]] or list(range(1, 11))
    agree = disagree = 0
    for k in checks:
        with open(root / str(k) / "labels.tsv", newline="") as fh:
            rows = list(csv.DictReader(fh, delimiter="\t"))
        for r in rows:
            base = root / str(k) / r["case"]
            cfg = json.loads(base.with_suffix(".cfg.json").read_text())
            try:
                v, why = verdict(k, base, cfg)
            except (vcd1.VcdError, ValueError, KeyError) as e:
                v, why = "RED", f"input error: {e}"
            ok = v == r["expected"]
            agree += ok
            disagree += not ok
            print(f"{k}\t{r['case']}\t{r['expected']}\t{v}\t{'AGREE' if ok else 'DISAGREE'}\t{why[:160]}")
    print(f"summary: {agree} agree, {disagree} disagree")
    return 0 if disagree == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
