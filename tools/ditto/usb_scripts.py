#!/usr/bin/env python3
"""Write the USB device case matrix of test/usb_model (cases.py: ValentyUSB host packets, usb_resample, the
firmware's host configuration) as tools/modelrun scripts for the tools/ditto runs (W3 WP8a). The case generation
is reused as is (cases.all_cases, cases.script, cases.source_for_clock, cases.parse_cfg); only the assembler call
of test/usb_model/run_matrix.py assemble() is repeated here, so that the judge stack (sigrok) is not imported.
The U-09 second run (host ACK placed after the device EOP found in a first run) is not generated.

usage: usb_scripts.py --out DIR [--fw fw/usb/usb_device.s] [--periods 20,25] [--rates -0.015,0,0.015]
                      [--cases U-01,U-03]
Needs $PASM or _build/default/tools/asm/pasm.exe. Writes DIR/build/p<period>/ (assembler output) and
DIR/<run>/{script.txt, usb_device.hex, meta.json}; prints one run name per line."""
import argparse
import json
import os
import pathlib
import subprocess
import sys

REPO = pathlib.Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO / "test" / "usb_model"))
import cases  # noqa: E402

PASM = os.environ.get("PASM", str(REPO / "_build/default/tools/asm/pasm.exe"))


def assemble(fw, out, period):
    d = out / "build" / f"p{period}"
    d.mkdir(parents=True, exist_ok=True)
    (d / "usb_device.s").write_text(cases.source_for_clock(fw.read_text(), period))
    r = subprocess.run([PASM, "--tw", "8", "--prog-depth", "256", "--r", "0.8", "usb_device.s"], cwd=d,
                       capture_output=True, text=True)
    (d / "pasm.out").write_text(r.stdout + r.stderr)
    if r.returncode != 0:
        raise RuntimeError(f"pasm failed at {period} ns:\n{r.stdout}{r.stderr}")
    words = [l for l in (d / "usb_device.hex").read_text().splitlines() if l.strip() and not l.startswith("#")]
    return {"hex": d / "usb_device.hex", "recs": cases.parse_cfg((d / "usb_device.cfg").read_text()), "n": len(words)}


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--fw", default=str(REPO / "fw/usb/usb_device.s"))
    ap.add_argument("--periods", default="20,25")
    ap.add_argument("--rates", default=",".join(str(r) for r in cases.RATES))
    ap.add_argument("--cases", default="")
    a = ap.parse_args(argv)
    out = pathlib.Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    periods = [int(p) for p in a.periods.split(",")]
    rates = [float(r) for r in a.rates.split(",")]
    want = set(a.cases.split(",")) if a.cases else None
    builds = {p: assemble(pathlib.Path(a.fw), out, p) for p in periods}
    for case in cases.all_cases():
        if want is not None and case.cid not in want:
            continue
        for p in periods:
            for rate in rates:
                name = f"{case.cid}_p{p}_r{rate * 100:+.1f}"
                rd = out / name
                rd.mkdir(parents=True, exist_ok=True)
                b = builds[p]
                (rd / "usb_device.hex").write_bytes(b["hex"].read_bytes())
                text, meta = cases.script(case, p, 1 + rate, "usb_device.hex", b["recs"], b["n"])
                (rd / "script.txt").write_text(text)
                meta["title"] = case.title
                (rd / "meta.json").write_text(json.dumps(meta, indent=1))
                print(name)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
