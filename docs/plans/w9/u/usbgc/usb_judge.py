#!/usr/bin/env python3
"""W9-U: judge one USB run on the RTL with the W3 USB judges, unchanged (role 乙; README.md here).

Input: the run's plan (usb_prep.py), the simulation's result.json (usb_tests.py) and the pin dump (tb_host +dumpvcd).
The dump becomes the W3 pad view through test/host/adapter.py (W7-A1 §6: time 0 = edge 0; uio_in_j = the test
bench's pad level uio_ext, never the chip-side wire: V-13). The run directory is then laid out as a W3 model run
directory and judged by test/usb_model/run_matrix.judge_run, unchanged:
  pad.vcd    the adapter's pad view (in place of modelrun's pad.vcd)
  state.txt  the host_if reads after the run (usbplan.state_text: FLAGS ILL/UNDERRUN/OVERRUN, PC, EVT, and the RX
             FIFO words the host popped by XFER), in place of modelrun's state export
  meta.json  cases.script's metadata with the host packets' times moved by the run's shift (usbplan.shift_meta)
judge_run's columns (run_matrix docstring): run (ILL), stim, sig, crc, tx, ta, ka, nr, tr, rb. Added on the RTL:
  rc    the host finished (result.complete), no bench error, the adapter accepted the dump, no harness error; and
        (W9-U-HR) the premises of the CHIP_STAT expectations hold in the pin dump (hostread.premise_findings: one
        rst_n release, the reads after the scrub; ui_in[4] = 0 all run), no bench note, proto and run as planned
  rej   CHIP_STAT.OP_REJ = 0 and HIF_ERR = 0 after the run (isa A.9, A.10.1), from the raw words (W9-U-HR)
  ackp  (U-09 second run only) the host ACK is where W3 puts it: the device DATA's EOP is at the same ns as in the
        first run and the host ACK's first edge is HOST_ACK_AFTER host bits after it (+-1 ns rounding); n/a otherwise
  hr    (every case; default-deny since W9-U-HR, owner ruling W9-Q16 (a)) hostread.judge_reads: every read after the
        run (EVT, PC, FLAGS, CHIP_STAT, HIF_ERR as whole 16-bit words against their A.9 layouts; the popped RX FIFO
        words; the XFER pop frames' rx_avail) equals its spec value per case kind except the ruled OPEN bits, and
        every key of result.json is a known read, used, or on a reasoned ignore list (a missing read is a FAIL;
        the bench-derived ill/overrun/op_rej/drained never decide). (run_matrix's rb still checks U-03.)
The pin dump is RUNDIR/pins.vcd, or RUNDIR/pins.vcd.gz when pins.vcd is absent (run-usb.sh keeps the compressed dump
in every run directory, so a kept run can be judged again).
Verdict (W3's cell rule): PASS iff no column FAIL. --want red:J (calibration) is as wanted iff FAIL with J red and
rc PASS.

usage: usb_judge.py --dir RUNDIR [--want pass|red:J] [--no-sigrok]
Writes RUNDIR/verdict.json (with the device packets and the shift, read by a second run's usb_prep --ack-of),
judge.vcd, sigrok.tsv; prints one 'GC run=...' line; exit 0 iff as wanted."""
import argparse
import gzip
import json
import os
import pathlib
import sys
import time
import types

HERE = pathlib.Path(__file__).resolve().parent
REPO = pathlib.Path(os.environ.get("HOST_REPO", HERE.parents[4])).resolve()
for d in ("test/host", "test/proto_model", "test/judges", "test/usb_model"):   # usb_model first: test/proto_model
    sys.path.insert(0, str(REPO / d))                                        # has its own (UART) run_matrix.py
sys.path.insert(0, str(HERE))
import adapter  # noqa: E402
import hostread  # noqa: E402
import cases  # noqa: E402
import crccheck  # noqa: E402
import run_matrix as rm  # noqa: E402
import usbplan  # noqa: E402

if not hasattr(rm, "judge_run") or pathlib.Path(rm.__file__).resolve() != (REPO / "test/usb_model/run_matrix.py").resolve():
    raise ImportError(f"run_matrix is {rm.__file__}, not test/usb_model/run_matrix.py")
import vcd1  # noqa: E402

RA_NAMES = "run stim sig crc tx ta ka nr tr rb".split()


def write_pad(pw, path):
    text = vcd1.to_vcd_text(pw, module="pad")
    if not text.rstrip().endswith(f"#{pw.end_time}"):
        text += f"#{pw.end_time}\n"
    path.write_text(text)
    back = vcd1.parse_file(path)
    if back.end_time != pw.end_time:
        raise RuntimeError(f"{path} ends at {back.end_time} ns, the view at {pw.end_time} ns")


def ack_check(plan, dev, meta):
    """the ackp column (module doc)"""
    a = plan.get("ack")
    if not a:
        return ("n/a", [])
    f = []
    data = [p for p in dev if (p.get("name") or "").startswith("DATA")]
    if not data or data[0].get("eop") is None:
        return ("FAIL", ["no device DATA packet in the second run"])
    if data[0]["eop"] != a["first_eop_ns"]:
        f.append(f"device DATA EOP at {data[0]['eop']} ns, first run {a['first_eop_ns']} ns")
    h = [x for x in meta["host"] if x["name"] == "ACK"]
    want = a["first_eop_ns"] + usbplan.HOST_ACK_AFTER * usbplan.BIT_NS / plan["factor"]
    if len(h) != 1 or abs(h[0]["t0"] - want) > 1:
        f.append(f"host ACK at {[x['t0'] for x in h]} ns, wanted {want:.1f} ns")
    return ("FAIL" if f else "PASS", f)


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True)
    ap.add_argument("--want", default="pass")
    ap.add_argument("--no-sigrok", action="store_true")
    a = ap.parse_args(argv)
    rd = pathlib.Path(a.dir)
    t0 = time.time()
    plan = json.loads((rd / "plan.json").read_text())
    run = plan["run"]
    try:
        res = json.loads((rd / "result.json").read_text())
    except (OSError, ValueError) as e:
        res = {"complete": False, "error": f"no result.json: {e}"}
    rc, cols, info = [], {}, {}
    if not res.get("complete"):
        rc.append("host not complete: " + (str(res["error"]) if res.get("error") else
                  f"result.json says complete = {res.get('complete')!r} and gives no error text"))
    fin = (res.get("info") or {}).get("finish") or {}
    if res.get("complete"):
        r = []
        cs, he = fin.get("chip_stat"), fin.get("hif_err")     # the raw words (W9-U-HR: op_rej is derived)
        if not isinstance(cs, int) or not isinstance(he, int):
            r.append(f"CHIP_STAT {cs!r} or HIF_ERR {he!r} not read")
        else:
            if cs & 1:
                r.append(f"CHIP_STAT 0x{cs:04X}: OP_REJ = 1")
            if he:
                r.append(f"HIF_ERR 0x{he:04X}")
        cols["rej"] = rm.verdict(r)
        try:
            pins = rd / "pins.vcd"
            text = pins.read_text() if pins.exists() else gzip.decompress((rd / "pins.vcd.gz").read_bytes()).decode()
            rc += hostread.premise_findings(text, res, plan["clk"])
            pw, ainfo = adapter.pad_wave(text)
            write_pad(pw, rd / "pad.vcd")
            hi = res["info"]
            (rd / "state.txt").write_text(usbplan.state_text(
                {"flags": fin["flags"], "pc": hi["pc"], "evt": hi["evt"]}, res.get("pops", [])))
            meta = usbplan.shift_meta(plan["meta"], hi["shift_ns"])
            (rd / "meta.json").write_text(json.dumps(meta, indent=1))
            case = next(c for c in cases.all_cases() if c.cid == plan["cid"])
            crccheck._load()
            info["crc_selftest"] = crccheck.SELFTEST.strip().splitlines()[-1]
            fake = types.SimpleNamespace(returncode=0, stderr="")
            jr, extra = rm.judge_run(rd, case, meta, plan["clk"], fake, not a.no_sigrok)
            cols.update(jr)
            dev = extra[0] if extra else []
            cols["ackp"] = ack_check(plan, dev, meta)
            hrr = hostread.judge_reads(res, plan["cid"], bool(plan.get("ack")), run=run)
            cols["hr"] = rm.verdict(hrr["hr"])
            rc += hrr["rc"]
            info.update(extra[1] if extra else {})
            info["dev_packets"] = [{"name": p.get("name"), "t0": p["t0"], "se0": p.get("se0"), "eop": p.get("eop"),
                                    "end": p.get("end")} for p in dev]
            info.update({"shift_cycles": hi["shift_cycles"], "shift_ns": hi["shift_ns"], "s_r": hi["s_r"],
                         "c_last_r": hi["c_last_r"], "end": hi["end"], "adapter": ainfo if isinstance(ainfo, dict) else str(ainfo)})
        except Exception as e:  # noqa: BLE001 - the adapter or a judge harness error is a FAIL, never a pass
            import traceback
            rc.append(f"harness: {type(e).__name__}: {e}")
            info["traceback"] = traceback.format_exc()[-3000:]
    cols["rc"] = rm.verdict(rc)
    v, as_wanted, fails = usbplan.verdict(cols, a.want)
    first = next((f"{j}: {cols[j][1][0]}" for j in fails if cols[j][1]), "")
    out = {"run": run, "proto": "usb", "verdict": v, "want": a.want, "as_wanted": as_wanted, "fails": fails,
           "expect_fail": [], "judges": cols, "info": info, "mutant": plan.get("mutant", ""),
           "cycles": (res.get("info") or {}).get("end"), "judge_wall_s": round(time.time() - t0, 1)}
    (rd / "verdict.json").write_text(json.dumps(out, indent=1, default=str))
    meas = " ".join(f"{m['pkt']}:ta={m['turnaround_bits']}" for m in info.get("meas", []))
    line = (f"GC run={run} proto=usb verdict={v} want={a.want} as_wanted={'yes' if as_wanted else 'NO'} "
            f"fail={','.join(fails) or '-'}" + (f" mutant={plan['mutant']}" if plan.get("mutant") else "")
            + f" cycles={out['cycles']} shift={info.get('shift_cycles')} dev={','.join(info.get('dev', [])) or '-'}"
            + (f" {meas}" if meas else "") + (f" reason={first[:300]}" if first else ""))
    print(line, flush=True)
    return 0 if as_wanted else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
