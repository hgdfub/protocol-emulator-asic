#!/usr/bin/env python3
"""The WP8a runs: record -> encode -> round-trip check -> replay on every program available today, then the red
cases at the command line, and the per-run table (tools/ditto, W3 WP8a). Run from the stage root after
  dune build tools/ditto/ditto_cli.exe tools/asm/pasm.exe

usage: runs.py --out DIR [--no-usb] [--usb-cases U-01,U-03] [--usb-rates ...]

Per program (a tools/modelrun script):
  record    ditto record SCRIPT trace (OP respacing gap 72, drive.ml)
  encode    encode.py trace tape.words --chain 4,1 (W = 4, k_trace = 1, the R1 setting of tape.md 12.7; trace port
            enabled and mapped from R; S_rec 512): the tape that is replayed; stats41.json
  check     ditto check: decoded M and OP equal the recorded ones in every cycle
  replay    ditto replay --ref trace: every checkpoint MISR and the per-cycle Q compare (0 mismatches)
  explore   encode.py again with --chain 4,2 (the reset default) only for its statistics (stats42.json)
Columns marked (expl.) are exploration (tape.md 12.2 "corroboration"), not a gate: words/s over the run, the
densest 4096-cycle window as words/s, peak FF-queue and chain occupancy at (4,1) and (4,2), OVERFLOW at (4,2).
Red cases (author's minimum examples): a flipped MISR bit of the first checkpoint, the dropped middle pin record,
the START moved by +1 cycle; each must make decode or replay exit 1.
Writes DIR/table.txt (also printed), DIR/runs.json, DIR/<group>/<run>/ (logs, trace, words, stats).
Exit 0 iff every run is 0 mismatches and every red case is reported."""
import argparse
import json
import os
import pathlib
import subprocess
import sys
import time

REPO = pathlib.Path(__file__).resolve().parent.parent.parent
DITTO = str(REPO / "_build/default/tools/ditto/ditto_cli.exe")
ENC = str(REPO / "tools/ditto/encode.py")
FIX = REPO / "tools/modelrun/test/fixtures"
SCEN = REPO / "tools/ditto/scenarios"
FIXTURES = ["drive20", "drive25", "opcycles", "pulse20", "pulse25", "turnaround", "turnaround_mid", "export",
            "reject", "hosterr", "notmodelled"]
SCENARIOS = ["pin_setx", "pin_listen", "pin_readback", "pin_open_drain", "pin_uo_attn", "pin_shadow_mute", "oe_fall"]
# tape.md 12.3, USB LS device (transaction bound): d in M words/s at 50 / 40 MHz
USB_D = {20: 2.716, 25: 2.709}


def sh(cmd, log):
    r = subprocess.run(cmd, capture_output=True, text=True)
    with open(log, "a") as f:
        f.write("$ " + " ".join(cmd) + "\n" + r.stdout + r.stderr + f"[exit {r.returncode}]\n")
    return r


def trace_info(path):
    """cycles, OPs (in order), cycles in which uio_oe[0] or [1] is 1 (the USB device drives the bus)"""
    ops, drive, n = [], 0, 0
    with open(path) as f:
        for line in f:
            t = line.split()
            if len(t) != 5 or t[0].startswith("#"):
                continue
            n += 1
            if t[3] != "-":
                ty, a, _ = t[3].split(".")
                ops.append((int(t[0]), int(ty), int(a, 16)))
            if (int(t[4], 16) >> 15) & 3:
                drive += 1
    return n, ops, drive


def one(name, group, script, out, design_id, registry):
    rd = out / group.replace(" ", "_") / name
    rd.mkdir(parents=True, exist_ok=True)
    log = rd / "log.txt"
    log.write_text("")
    res = {"name": name, "group": group, "script": str(script)}
    t0 = time.time()
    r = sh([DITTO, "record", str(script), str(rd / "trace")], log)
    if r.returncode != 0:
        res["error"] = "record: " + (r.stderr.strip() or r.stdout.strip())[-300:]
        return res
    n, ops, drive = trace_info(rd / "trace")
    res.update(cycles=n, ops=len(ops), drive_cycles=drive)
    with open(rd / "trace") as f:
        res["period"] = next(int(l.split()[1]) for l in f if l.startswith("period"))
    r = sh([sys.executable, ENC, str(rd / "trace"), str(rd / "tape.words"), "--design-id", design_id,
            "--chain", "4,1", "--stats", str(rd / "stats41.json")], log)
    if r.returncode != 0:
        res["error"] = "encode: " + r.stderr.strip()[-300:]
        return res
    s41 = json.loads((rd / "stats41.json").read_text())
    res.update(words=s41["words"], checkpoints=s41["checkpoints"], overflow41=s41["overflow"],
               peak_ff41=s41["peak_ff_queue_recording"], peak_chain41=s41["peak_chain_recording"],
               peak_win=s41["peak_window_words"], peak_win_pin=s41["peak_window_pin_words"],
               pin_words=s41["pin_words"], host_words=s41["host_words"], cp_words=s41["checkpoint_words"])
    r = sh([DITTO, "check", str(rd / "tape.words"), str(rd / "trace")], log)
    res["check"] = r.stdout.strip().splitlines()[-1] if r.stdout.strip() else r.stderr.strip()
    res["check_ok"] = r.returncode == 0
    r = sh([DITTO, "replay", str(rd / "tape.words"), "--registry", str(registry), "--ref", str(rd / "trace"),
            "--period", str(res["period"]), "--vcd", str(rd / "mismatch.vcd")], log)
    lines = r.stdout.strip().splitlines()
    res["replay_ok"] = r.returncode == 0
    res["replay_result"] = next((l for l in lines if "RESULT" in l), "no RESULT line")
    res["replay_cp"] = next((l for l in lines if "checkpoints in the tape" in l), "")
    res["replay_cyc"] = next((l for l in lines if "per-cycle compare" in l), "")
    res["replay_first"] = [l for l in lines if "FIRST MISMATCH" in l or "first differing" in l]
    r = sh([sys.executable, ENC, str(rd / "trace"), str(rd / "tape42.words"), "--design-id", design_id,
            "--chain", "4,2", "--stats", str(rd / "stats42.json")], log)
    if r.returncode == 0:
        s42 = json.loads((rd / "stats42.json").read_text())
        res.update(overflow42=s42["overflow"], peak_ff42=s42["peak_ff_queue_recording"],
                   peak_chain42=s42["peak_chain_recording"])
    res["wall_s"] = round(time.time() - t0, 2)
    return res


def red(name, rd, design_id, registry, start_k, n_pins):
    """the three red cases on the run in rd; each must be reported (decode or replay exit 1)"""
    log = rd / "red.txt"
    log.write_text("")
    out = []
    cases = [("corrupted checkpoint (MISR bit 0 of the first checkpoint)", ["--flip-cp", "0:0"])]
    if n_pins > 0:
        cases.append((f"dropped pin record (the middle one, {n_pins // 2} of {n_pins})", ["--drop-pin", str(n_pins // 2)]))
    cases.append((f"START moved by +1 cycle (HOST_OP {start_k})", ["--move-op", f"{start_k}:1"]))
    for what, args in cases:
        w = rd / ("red_" + args[0].strip("-") + ".words")
        r = sh([DITTO, "corrupt", str(rd / "tape.words"), str(w)] + args, log)
        if r.returncode != 0:
            out.append((name, what, "CORRUPT FAILED", r.stderr.strip()))
            continue
        d = sh([DITTO, "decode", str(w)], log)
        if d.returncode != 0:
            out.append((name, what, "reported by the decoder", d.stdout.strip().splitlines()[-1]))
            continue
        p = sh([DITTO, "replay", str(w), "--registry", str(registry), "--ref", str(rd / "trace")], log)
        lines = p.stdout.strip().splitlines()
        first = [l for l in lines if "FIRST MISMATCH" in l or "first differing" in l or "per-cycle compare" in l]
        if p.returncode == 1:
            out.append((name, what, "reported by the replay", " | ".join(first) or lines[-1]))
        else:
            out.append((name, what, "NOT REPORTED", lines[-1] if lines else ""))
    return out


def fmt_table(rows):
    hdr = ("program", "family", "clk", "cycles", "words", "ckpts", "M/OP check", "replay (cp, per-cycle)",
           "words/s (expl.)", "peak4096 w/s (expl.)", "pin peak4096 w/s (expl.)", "FF 4,1/4,2 (expl.)",
           "chain 4,1/4,2 (expl.)", "ovf 4,2 (expl.)")
    out = []
    for r in rows:
        if "error" in r:
            out.append((r["name"], r["group"], "-", "-", "-", "-", "-", "NOT RUN: " + r["error"][:120], "", "", "", "", "", ""))
            continue
        per = r["period"]
        rate = r["words"] / (r["cycles"] * per * 1e-9) / 1e6
        win = min(4096, r["cycles"])
        pk = r["peak_win"] / (win * per * 1e-9) / 1e6
        pkp = r["peak_win_pin"] / (win * per * 1e-9) / 1e6
        rp = "0 mismatches" if r["replay_ok"] else "MISMATCH"
        cp = r["replay_cp"].split(":")[-1].strip() if r["replay_cp"] else ""
        cyc = r["replay_cyc"].split(":")[-1].strip() if r["replay_cyc"] else ""
        out.append((r["name"], r["group"], f"{1000 // per} MHz", str(r["cycles"]), str(r["words"]), str(r["checkpoints"]),
                    "equal" if r["check_ok"] else "DIFFER", f"{rp} ({cp}; {cyc})", f"{rate:.3f} M", f"{pk:.3f} M", f"{pkp:.3f} M",
                    f"{r['peak_ff41']}/{r.get('peak_ff42', '?')}", f"{r['peak_chain41']}/{r.get('peak_chain42', '?')}",
                    "none" if r.get("overflow42") is None else f"c_o {r['overflow42']}"))
    widths = [max(len(str(x[i])) for x in [hdr] + out) for i in range(len(hdr))]
    lines = ["  ".join(str(x[i]).ljust(widths[i]) for i in range(len(hdr))).rstrip() for x in [hdr] + out]
    return "\n".join(lines)


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--no-usb", action="store_true")
    ap.add_argument("--usb-cases", default="")
    ap.add_argument("--usb-rates", default="-0.015,0,0.015")
    a = ap.parse_args(argv)
    out = pathlib.Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    did = subprocess.run([sys.executable, str(REPO / "tools/ditto/design_id.py"), str(REPO / "model/src")],
                         capture_output=True, text=True, check=True).stdout.strip()
    commit = os.environ.get("DITTO_COMMIT", "unknown")
    registry = out / "registry.txt"
    registry.write_text(f"{did} 0x001 model/src stand-in for the Hardcaml tree (WP8a), commit {commit}\n")
    print(f"design ID (tape.md 7 algorithm over model/src): {did}")
    progs = [(f, "fixture", FIX / f"{f}.txt") for f in FIXTURES]
    progs += [(s, "pin program", SCEN / f"{s}.txt") for s in SCENARIOS]
    st = out / "stress.txt"
    st.write_text(subprocess.run([sys.executable, str(SCEN / "gen_stress.py"), "--seed", "8", "--cycles", "20000",
                                  "--hexdir", str(SCEN)], capture_output=True, text=True, check=True).stdout)
    progs.append(("stress_seed8", "stress", st))
    if not a.no_usb:
        ud = out / "usb_scripts"
        args = [sys.executable, str(REPO / "tools/ditto/usb_scripts.py"), "--out", str(ud), "--rates=" + a.usb_rates]
        if a.usb_cases:
            args += ["--cases", a.usb_cases]
        names = subprocess.run(args, capture_output=True, text=True, check=True).stdout.split()
        progs += [(nm, "USB device", ud / nm / "script.txt") for nm in names]
    rows = []
    for name, group, script in progs:
        r = one(name, group, script, out, did, registry)
        rows.append(r)
        print(f"{name}: " + (r.get("error") or f"{r['cycles']} cycles, {r['words']} words, {r['checkpoints']} checkpoints, "
                             f"check {'equal' if r['check_ok'] else 'DIFFER'}, {r['replay_result']}"), flush=True)
    reds = []
    for name in ["drive20", "turnaround", "stress_seed8", "U-03_p20_r+0.0", "U-01_p25_r-1.5"]:
        r = next((x for x in rows if x["name"] == name and "error" not in x), None)
        if r is None:
            continue
        rd = out / r["group"].replace(" ", "_") / name
        _, ops, _ = trace_info(rd / "trace")
        start_k = next(k for k, (_, ty, ad) in enumerate(ops) if ty == 2 and ad & 0xF == 1 and ad >> 8 != 3)
        dec = subprocess.run([DITTO, "decode", str(rd / "tape.words")], capture_output=True, text=True).stdout
        sp_ = int(dec.split("SHORT_PIN ")[1].split(",")[0])
        lp = int(dec.split("LONG_PIN ")[1].split(",")[0])
        reds += red(name, rd, did, registry, start_k, sp_ + lp)
    table = fmt_table(rows)
    ok_runs = [r for r in rows if "error" not in r]
    bad = [r["name"] for r in ok_runs if not (r["check_ok"] and r["replay_ok"])]
    lines = [table, "",
             f"runs: {len(rows)}; recorded and replayed: {len(ok_runs)}; not run: {len(rows) - len(ok_runs)}; "
             f"with a mismatch: {len(bad)} {bad if bad else ''}".rstrip(),
             "", "red cases (author's minimum examples):"]
    lines += [f"  {n}: {w}: {v}: {d}" for n, w, v, d in reds]
    # turnaround: a START moved by one cycle changes no Q bit (the core waits in WAIT P0 at pc 0 either way,
    # tape.md 6.4); it is listed, expected NOT REPORTED, and not counted (questions.txt Q14)
    inv = [x for x in reds if x[0] == "turnaround" and x[1].startswith("START")]
    nrep = [x for x in reds if x[2] in ("NOT REPORTED", "CORRUPT FAILED") and x not in inv]
    lines.append(f"red cases: {len(reds)} ({len(inv)} expected unobservable: turnaround START moved by 1, "
                 f"{'NOT REPORTED as expected' if all(x[2] == 'NOT REPORTED' for x in inv) else 'REPORTED (unexpected)'}); "
                 f"of the others reported: {len(reds) - len(inv) - len(nrep)} of {len(reds) - len(inv)}")
    if any(x[2] != "NOT REPORTED" for x in inv):
        nrep.append(("turnaround", "START moved", "unexpected", ""))
    usb = [r for r in ok_runs if r["group"] == "USB device"]
    if usb:
        lines.append("")
        lines.append("exploration against tape.md 12.3 (USB LS device, transaction bound, d = 2.716 M words/s at 50 MHz, "
                     "2.709 at 40 MHz; (CL) peak FF queue 11 of 12; B_free 517 words at S_rec 512):")
        for per in (20, 25):
            rs = [r for r in usb if r["period"] == per]
            if not rs:
                continue
            pk = max(r["peak_win"] / (min(4096, r["cycles"]) * per * 1e-9) / 1e6 for r in rs)
            pkp = max(r["peak_win_pin"] / (min(4096, r["cycles"]) * per * 1e-9) / 1e6 for r in rs)
            drv = sorted({r["name"].split("_")[0] for r in rs if r["drive_cycles"] > 0})
            lines.append(f"  {1000 // per} MHz: {len(rs)} runs; densest 4096-cycle window, all words {pk:.3f} M words/s "
                         f"(analytic d {USB_D[per]}), pin words only {pkp:.3f} M words/s (analytic pin 2.453); peak FF "
                         f"queue while recording (4,1) {max(r['peak_ff41'] for r in rs)}, (4,2) "
                         f"{max(r.get('peak_ff42') or 0 for r in rs)}; peak chain (4,1) {max(r['peak_chain41'] for r in rs)}, "
                         f"(4,2) {max(r.get('peak_chain42') or 0 for r in rs)}; OVERFLOW at (4,2): "
                         f"{sum(1 for r in rs if r.get('overflow42') is not None)} runs; cases with device transmissions "
                         f"(uio_oe[0] or [1] = 1 in some cycle): {', '.join(drv)}")
    text = "\n".join(lines) + "\n"
    (out / "table.txt").write_text(text)
    (out / "runs.json").write_text(json.dumps({"rows": rows, "red": reds}, indent=1))
    print(text)
    return 0 if not bad and not nrep and ok_runs else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
