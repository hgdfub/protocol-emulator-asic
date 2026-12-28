#!/usr/bin/env python3
"""Firmware mutants of fw/usb/usb_device.s through the USB matrix (author's minimum examples, the matrix's
"应红" row: docs/plans/2026-11-14-w3-judge-calibration.md section 5). Each mutant is one textual edit of the
source, found exactly once; the mutant runs the full matrix (run_matrix.py) and is KILLED when every run of
each of its target cases is FAIL. Other red cells are listed too. Never edits fw/usb/usb_device.s itself.

usage: mutants_fw.py --out DIR [--fw fw/usb/usb_device.s] [--only M1,M3a]
Exit 0 iff every mutant is killed.
"""
import argparse
import json
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parent.parent

MUTANTS = [
    ("M1", "ACK changed to NAK", ["U-03", "U-04"],
     "ack:    LDI  OSR, #PID_ACK", "ack:    LDI  OSR, #PID_NAK"),
    ("M2", "address compare removed", ["U-08a", "U-08b"],
     "        JMP  XNEY, idle                ; not (ADDR = Y, ENDP = 0), or not a token for us",
     "        NOP                            ; MUTANT M2: address compare removed"),
    ("M3a", "reply despite a CRC error (data packet: the CRC_OK test after the data packet removed)",
     ["U-05a", "U-05b"],
     "        EVTS EV0                       ; packet ready: the engine pushed the status word at the close\n"
     "        JMP  !CRCOK, idle              ; invalid data: no handshake",
     "        EVTS EV0                       ; packet ready: the engine pushed the status word at the close\n"
     "        NOP                            ; MUTANT M3a: CRC_OK not tested"),
    ("M3b", "reply despite a CRC error (token: the CRC_OK test at tok removed)", ["U-06a", "U-06b"],
     "tok:    JMP  !CRCOK, idle", "tok:    NOP                 ; MUTANT M3b"),
    ("M4", "an ACK sent after the device's own DATA", ["U-09"],
     "        LDI  TR, #TR_HSK", "        JMP  ack                       ; MUTANT M4: own ACK after the DATA"),
    ("M5", "a reply after a keep-alive", ["U-10"],
     "        JMP  wj                        ; keep-alive: ignored (it sets BARE_EOP only)",
     "        JMP  nak                       ; MUTANT M5: NAK after a keep-alive"),
]


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--fw", default=str(REPO / "fw" / "usb" / "usb_device.s"))
    ap.add_argument("--only", default="")
    a = ap.parse_args(argv)
    out = pathlib.Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    src = pathlib.Path(a.fw).read_text()
    only = set(a.only.split(",")) if a.only else None
    lines, killed, total = [], 0, 0
    for mid, desc, targets, old, new in MUTANTS:
        if only and mid not in only:
            continue
        total += 1
        n = src.count(old)
        if n != 1:
            lines.append(f"{mid} MUTANT-ERROR: edit pattern found {n} times")
            continue
        d = out / mid
        d.mkdir(parents=True, exist_ok=True)
        (d / "usb_device.s").write_text(src.replace(old, new))
        r = subprocess.run([sys.executable, str(HERE / "run_matrix.py"), "--fw", str(d / "usb_device.s"),
                            "--out", str(d / "matrix")], capture_output=True, text=True)
        (d / "run_matrix.out").write_text(r.stdout + r.stderr)
        try:
            res = json.loads((d / "matrix" / "results.json").read_text())
        except (OSError, ValueError) as e:
            lines.append(f"{mid} ERROR: no results ({e}); run_matrix rc={r.returncode}: {r.stderr[-400:]}")
            continue
        tgt = [x for x in res if x["case"] in targets]
        red_t = [x for x in tgt if x["pass"] == "FAIL"]
        others = sorted({x["case"] for x in res if x["case"] not in targets and x["pass"] == "FAIL"})
        ok = bool(tgt) and len(red_t) == len(tgt)
        killed += ok
        def judges(x):
            return ",".join(j for j, v in x["judges"].items() if v[0] == "FAIL")
        by_case = {}
        for x in tgt:
            by_case.setdefault(x["case"], []).append(f"{x['run'].split('_', 1)[1]}:{x['pass']}({judges(x)})")
        lines.append(f"{mid} {'KILLED' if ok else 'SURVIVED'}: {desc}; targets {targets}: "
                     f"{len(red_t)}/{len(tgt)} runs red; other red cases: {others or 'none'}")
        for c, v in by_case.items():
            lines.append(f"    {c}: " + " ".join(v))
    lines.append(f"firmware mutants: {killed}/{total} killed")
    text = "\n".join(lines) + "\n"
    print(text, end="")
    (out / "mutants.txt").write_text(text)
    return 0 if killed == total else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
