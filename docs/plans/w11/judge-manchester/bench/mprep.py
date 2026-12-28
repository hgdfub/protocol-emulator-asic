#!/usr/bin/env python3
"""W11-J Manchester bench: the plan of one row (role 辰; PROFILE.md r1 §4, §5). In the image protoemu-judge:w3
(the runner builds pasm first). Reads the firmware plan (schema gd-manchester-fwplan/1, written by the firmware
author), assembles its source and writes DIR/plan.json for mtests.py (gcrtl.Run.load's keys plus the row's frames).

usage: mprep.py --row KEY --fwplan PATH --out DIR
  KEY     a row of test/judges/gd_manchester/mcode.py ROWS (PROFILE §5)
  PATH    the firmware plan, repo-relative or absolute
Prints 'MANPREP ok KEY ...' or 'MANPREP error KEY ...' (exit 1)."""
import argparse
import hashlib
import json
import os
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
REPO = pathlib.Path(os.environ.get("HOST_REPO", HERE.parents[4])).resolve()
sys.path.insert(0, str(REPO / "test" / "judges" / "gd_manchester"))
import mcode  # noqa: E402
from mplan import check_fwplan  # noqa: E402

WRAP_ADDR = 0x10                                   # per-core WRAP (tools/gd/tests/cal/cal_prep.fw_recs)
PASM_OPTS = ["--tw", "8", "--prog-depth", "256", "--r", "0.8"]   # test/proto_model/uartcases.assemble's options


def sha(p):
    return hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()


def assemble(src, d):
    """pasm with uartcases.assemble's options -> (words, .config records [(name, addr, value)], (wrap_target,
    wrap)); assembler warnings are an error (PROFILE §4)"""
    d.mkdir(parents=True, exist_ok=True)
    name = src.stem
    (d / f"{name}.s").write_text(src.read_text())
    pasm = os.environ.get("PASM", str(REPO / "_build" / "default" / "tools" / "asm" / "pasm.exe"))
    r = subprocess.run([pasm] + PASM_OPTS + [f"{name}.s"], cwd=d, capture_output=True, text=True, timeout=120)
    (d / "pasm.out").write_text(r.stdout + r.stderr)
    if r.returncode != 0:
        raise RuntimeError(f"pasm {src} failed: {r.stdout[-500:]}{r.stderr[-500:]}")
    if r.stderr.strip():
        raise RuntimeError(f"pasm {src}: warnings: {r.stderr.strip()[:500]}")
    count = json.loads(r.stdout.strip().splitlines()[-1])
    words = [int(x.split()[0], 16) for x in (d / f"{name}.hex").read_text().splitlines()
             if x.strip() and not x.startswith("#")]
    recs, ws, we = [], None, None
    for line in (d / f"{name}.cfg").read_text().splitlines():
        f = line.split()
        if not f:
            continue
        if f[0] == "config" and len(f) == 4:
            recs.append((f[1], int(f[2], 16), int(f[3], 16)))
        elif f[0] == "wrap_target":
            ws = int(f[1], 16)
        elif f[0] == "wrap":
            we = int(f[1], 16)
        else:
            raise ValueError(f"{src}: .cfg record not handled: {line!r}")
    if not 0 < len(words) <= 256:
        raise ValueError(f"{src}: {len(words)} words")
    return words, recs, (ws, we), count


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--row", required=True)
    ap.add_argument("--fwplan", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    out = pathlib.Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    try:
        frames = mcode.row_frames(a.row)
        fpp = pathlib.Path(a.fwplan)
        fpp = fpp if fpp.is_absolute() else REPO / fpp
        fp = json.loads(fpp.read_text())
        cfg, chip, regs, pre = check_fwplan(fp)
        src = REPO / fp["source"]
        words, recs, (ws, we), count = assemble(src, out / "build")
        recs = list(recs)
        if ws is not None or we is not None:
            recs.append(("WRAP", WRAP_ADDR, ((we if we is not None else 255) << 8) | (ws or 0)))
        recs += [("cfg", a_, v) for a_, v in cfg]
        p = {"run": a.row, "proto": "manchester", "clk": mcode.CLK_NS, "words": words, "count": count, "recs": recs,
             "cfg_bursts": [[a_, [v]] for _, a_, v in recs], "chip_cfg": [[a_, [v]] for a_, v in chip],
             "regs": [[i, v] for i, v in regs], "prefill": pre, "frames": frames,
             "fwplan": str(a.fwplan), "fwplan_sha256": sha(fpp), "source": fp["source"], "source_sha256": sha(src),
             "bound_rel_ns": mcode.end_bound(a.row, 0)}
        # +maxcyc: bring-up and load (about 13,000 cycles, docs/plans/w11/sv/SURVEY.md §1.4) + lead + the row + reads
        p["bound"] = 60000 + (p["bound_rel_ns"] + mcode.LEAD_T * mcode.T_NS) // mcode.CLK_NS + 40000
        (out / "plan.json").write_text(json.dumps(p, indent=1))
        print(f"MANPREP ok {a.row} words={len(words)} recs={len(recs)} chip_cfg={len(chip)} regs={len(regs)} "
              f"prefill={len(pre)} frames={len(frames)} bound={p['bound']} source={fp['source']} "
              f"source_sha256={p['source_sha256'][:16]}")
        return 0
    except Exception as e:  # noqa: BLE001 - reported as the row's prep failure
        import traceback
        traceback.print_exc()
        print(f"MANPREP error {a.row} {type(e).__name__}: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
