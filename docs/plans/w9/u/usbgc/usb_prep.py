#!/usr/bin/env python3
"""W9-U: the plan of one USB run on the RTL (role 乙; README.md here). Image protoemu-judge:w3 (pasm built by the
runner). The W3 run (test/usb_model/cases.py, run_matrix.assemble and cases.script, unchanged) is built as on the
model and read back into host_if actions and pad events (usbplan.translate).

usage: usb_prep.py --run RUN --out DIR [--mut-fw ID] [--nco-dev FRACTION] [--ack-of DIR1]
  RUN           a W3 run name (usbplan.parse_run), e.g. U-01_p20_r+0.0 or U-09_p25_r-1.5_ack
  --mut-fw ID   a firmware mutant of test/usb_model/mutants_fw.py (its textual edit, found exactly once)
  --nco-dev X   the device's NCO set for a bit rate 1.5 Mbit/s x (1 + X) (v1:214 rate edge; usbplan.nco_codes)
  --ack-of DIR1 (a *_ack run) the first run's directory: its verdict.json gives the device DATA's EOP and the shift;
                the host ACK goes HOST_ACK_AFTER bits after that EOP (run_matrix.main), and the second run must get
                the same shift (checked in the simulation)
Writes DIR/plan.json; prints 'USBPREP ok RUN ...' or 'USBPREP error RUN ...' (exit 1)."""
import argparse
import json
import os
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
REPO = pathlib.Path(os.environ.get("HOST_REPO", HERE.parents[4])).resolve()
for d in ("test/usb_model", "test/judges"):
    sys.path.insert(0, str(REPO / d))
sys.path.insert(0, str(HERE))
import cases  # noqa: E402
import mutants_fw  # noqa: E402
import run_matrix as rm  # noqa: E402
import usbplan  # noqa: E402

FW = REPO / "fw" / "usb" / "usb_device.s"
OSEL = [0x03, [0x0021]]             # cases.script: chip OSEL_UIO_A
Y_ADDR = [1, cases.ADDR]            # cases.script: Y = device address


def bursts(recs):
    out = []
    for _, a, v in recs:
        if out and out[-1][0] + len(out[-1][1]) == a:
            out[-1][1].append(v)
        else:
            out.append([a, [v]])
    return out


def fw_source(mid):
    text = FW.read_text()
    if not mid:
        return text, ""
    row = next((m for m in mutants_fw.MUTANTS if m[0] == mid), None)
    if row is None:
        raise KeyError(f"no mutant {mid} in test/usb_model/mutants_fw.py")
    _, desc, _, old, new = row
    if text.count(old) != 1:
        raise ValueError(f"mutant {mid}: edit found {text.count(old)} times in {FW}")
    return text.replace(old, new), f"fw:{mid}"


def first_data(dir1):
    v = json.loads((pathlib.Path(dir1) / "verdict.json").read_text())
    info = v.get("info") or {}
    pk = [p for p in info.get("dev_packets", []) if (p.get("name") or "").startswith("DATA")]
    if not pk or pk[0].get("eop") is None:
        raise ValueError("run 1 has no device DATA packet: the host ACK cannot be placed")
    if info.get("shift_cycles") is None:
        raise ValueError("run 1 has no shift")
    return pk[0]["eop"], info["shift_cycles"], info["shift_ns"]


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--mut-fw", default="")
    ap.add_argument("--nco-dev", type=float, default=None)
    ap.add_argument("--ack-of", default="")
    a = ap.parse_args(argv)
    out = pathlib.Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    try:
        r = usbplan.parse_run(a.run)
        if r["ack"] != bool(a.ack_of):
            raise ValueError("a *_ack run needs --ack-of, and only it")
        case = next(c for c in cases.all_cases() if c.cid == r["cid"])
        if r["ack"] and not case.host_ack:
            raise ValueError(f"{r['cid']} has no second run")
        period, factor = r["period"], 1 + r["rate"]
        src, mut = fw_source(a.mut_fw)
        d = out / "fwsrc"
        d.mkdir(parents=True, exist_ok=True)
        (d / "usb_device.s").write_text(src)
        build = rm.assemble(d / "usb_device.s", out, period)       # 40 MHz values substituted there (cases)
        words = [int(x.split()[0], 16) for x in build["hex"].read_text().splitlines()
                 if x.strip() and not x.startswith("#")]
        if len(words) != build["n"]:
            raise ValueError(f"hex has {len(words)} words, assembler counted {build['n']}")
        recs = list(build["recs"])
        nco = None
        if a.nco_dev is not None:
            nco = usbplan.nco_codes(period, a.nco_dev)
            recs = usbplan.with_nco(recs, *nco)
            mut = (mut + " " if mut else "") + f"nco:{a.nco_dev * 100:+.1f}%:0x{nco[0]:06X}/0x{nco[1]:06X}"
        extra, ack = None, None
        if r["ack"]:
            eop, d1, d1_ns = first_data(a.ack_of)
            t_ack = usbplan.ack_t0_model(eop, d1_ns, factor)
            extra = (cases.Pkt("ACK", cases.handshake(cases.PID.ACK), "NONE"), t_ack)
            ack = {"first_eop_ns": eop, "first_shift_cycles": d1, "t0_model_ns": t_ack}
        text, meta = cases.script(case, period, factor, build["hex"].name, recs, build["n"], extra=extra)
        (out / "script.txt").write_text(text)
        t = usbplan.translate(text)
        want_cfg = [[0, a_, v] for _, a_, v in recs] + [[3, OSEL[0], OSEL[1][0]]]
        if t["cfg"] != want_cfg or t["regs"] != [[0] + Y_ADDR]:
            raise ValueError(f"script configuration {t['cfg']} {t['regs']} is not the records + OSEL + Y")
        c_last_m = t["ops"][-1][0] if t["ops"] else t["s_m"]
        p = {"run": a.run, "proto": "usb", "cid": r["cid"], "clk": period, "rate": r["rate"], "factor": factor,
             "mutant": mut, "nco": nco, "words": words, "count": build["count"], "recs": recs,
             "cfg_bursts": bursts(recs), "chip_cfg": [OSEL], "regs": [Y_ADDR], "s_m": t["s_m"], "c_last_m": c_last_m,
             "ops": t["ops"], "actions": usbplan.rtl_actions(t["ops"]), "events": usbplan.line_events(t["pads"]),
             "n_cycles": t["n_cycles"], "meta": meta, "ack": ack,
             "expect_shift": ack["first_shift_cycles"] if ack else None, "bound": usbplan.bound_cycles(t["n_cycles"])}
        (out / "plan.json").write_text(json.dumps(p, indent=1, default=str))
        print(f"USBPREP ok {a.run} clk={period} factor={factor} words={len(words)} ops={len(t['ops'])} "
              f"events={len(p['events'])} n_cycles={t['n_cycles']} bound={p['bound']}" + (f" mutant={mut}" if mut else "")
              + (f" ack_t0_model={ack['t0_model_ns']:.1f}" if ack else ""))
        return 0
    except Exception as e:  # noqa: BLE001 - reported as the run's prep failure
        import traceback
        traceback.print_exc()
        print(f"USBPREP error {a.run} {type(e).__name__}: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
