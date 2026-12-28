#!/usr/bin/env python3
"""M1 (b): SymbiYosys BMC miter between the SRAM stand-in and the IHP behavioural model (m1_miter.sv),
product copy of the M1 part of probe/hardcaml-spike/scripts/run_formal.py. Contract (hw/README.md
section 7):
  usage: run_m1_formal.py GEN_DIR MODELS_DIR OUT_DIR [JOB...]
    GEN_DIR    output of `gen.exe test GEN_DIR`; MODELS_DIR the IHP models (test/models); OUT_DIR gets
               <job>.sby and SBY's own directory <job>/
  Every job has a required outcome: PASS (bmc / cover reached, SBY status PASS, rc 0) or FAIL with a
  counterexample trace whose every failed assertion carries the tag @M1-EQ on its source line (a
  negative control must be red for the right reason). One line "OK|WRONG <job> ..." per job, then
  "FORMAL SUMMARY ok=N wrong=M"; exit 0 iff wrong = 0, else 1; usage error 2.
The IHP models are read with -DFUNCTIONAL (behavioural branch) and -DSYNTHESIS (skips the simulation-only
A_DLY $stop check, which yosys cannot model; A_DLY's negative control is in M1 (a)). prep -flatten: the
model clocks its array from CLK_MUX = A_BIST_EN ? A_BIST_CLK : A_CLK, which SBY's async2sync flow rejects
unless the tied-off A_BIST_EN folds it (spike receipt P11).
Depth 8 (spike argument, review m10): the stand-in has no state beyond mem and dout; a difference on a
defined value shows within 4 steps of the write; bounded, not a proof of unbounded equivalence."""
import glob
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
MITER = os.path.join(HERE, "m1_miter.sv")
TAG = "M1-EQ"


def job(name, geom, standin, macro, mode, want, depth=8, defines=()):
    return dict(name=name, geom=geom, standin=standin, macro=macro, mode=mode, want=want, depth=depth,
                defines=list(defines))


JOBS = [
    job("m1_bmc_prog_good", "prog", "standin_prog_good", "macro_prog_good", "bmc", "PASS"),
    job("m1_cover_prog", "prog", "standin_prog_good", "macro_prog_good", "cover", "PASS", defines=["M1_COVER"]),
    job("m1_bmc_rec_good", "rec", "standin_rec_good", "macro_rec_good", "bmc", "PASS"),
    job("m1_cover_rec", "rec", "standin_rec_good", "macro_rec_good", "cover", "PASS", defines=["M1_COVER"]),
    job("m1_neg_prog_comb_read", "prog", "standin_prog_comb_read", "macro_prog_good", "bmc", "FAIL"),
    job("m1_neg_prog_ren_no_hold", "prog", "standin_prog_ren_no_hold", "macro_prog_good", "bmc", "FAIL"),
    job("m1_neg_prog_no_write_through", "prog", "standin_prog_no_write_through", "macro_prog_good", "bmc", "FAIL"),
    job("m1_neg_prog_macro_bm0", "prog", "standin_prog_good", "macro_prog_bm0", "bmc", "FAIL"),
    job("m1_neg_rec_ren_no_hold", "rec", "standin_rec_ren_no_hold", "macro_rec_good", "bmc", "FAIL"),
    job("m1_neg_rec_macro_bm0", "rec", "standin_rec_good", "macro_rec_bm0", "bmc", "FAIL"),
]

LOC = re.compile(r"([A-Za-z0-9_]+\.s?v):(\d+)\.\d+-\d+\.\d+")


def models(models_dir, geom):
    w = "256x16" if geom == "prog" else "512x16"
    return [os.path.join(models_dir, "RM_IHPSG13_1P_core_behavioral_bm_bist.v"),
            os.path.join(models_dir, f"RM_IHPSG13_1P_{w}_c2_bm_bist.v")]


def sby_text(j, gen, models_dir):
    aw = 8 if j["geom"] == "prog" else 9
    design = [os.path.join(gen, "m1", j["standin"] + ".v"), os.path.join(gen, "m1", j["macro"] + ".v")]
    mods = models(models_dir, j["geom"])
    for f in design + mods:
        if not os.path.exists(f):
            raise FileNotFoundError(f)
    d = " ".join(f"-D{x}" for x in j["defines"])
    script = ["read_verilog -formal -DFUNCTIONAL -DSYNTHESIS " + " ".join(os.path.basename(m) for m in mods)]
    script += [f"read_verilog -formal {os.path.basename(f)}" for f in design]
    script.append(f"read_verilog -formal -sv {d} {os.path.basename(MITER)}".replace("  ", " "))
    script.append(f"chparam -set AW {aw} m1_miter")
    script.append("prep -flatten -top m1_miter")
    opts = [f"mode {j['mode']}", f"depth {j['depth']}"]
    files = design + [MITER] + mods
    return ("[options]\n" + "\n".join(opts) + "\n\n[engines]\nsmtbmc yices\n\n[script]\n" + "\n".join(script)
            + "\n\n[files]\n" + "\n".join(os.path.abspath(f) for f in files) + "\n")


def failed_locations(stdout):
    locs = set()
    for line in stdout.splitlines():
        if "Assert failed" in line or "failed assertion" in line:
            locs.update((m.group(1), int(m.group(2))) for m in LOC.finditer(line))
    return locs


def source_line(base, lineno):
    if base != os.path.basename(MITER):
        return ""
    lines = open(MITER).read().splitlines()
    return lines[lineno - 1] if 0 < lineno <= len(lines) else ""


def main(argv):
    if len(argv) < 3:
        print("usage: run_m1_formal.py GEN_DIR MODELS_DIR OUT_DIR [JOB...]", file=sys.stderr)
        return 2
    gen, models_dir, out = argv[:3]
    selected = argv[3:]
    unknown = set(selected) - {j["name"] for j in JOBS}
    if unknown:
        print(f"unknown jobs: {sorted(unknown)}", file=sys.stderr)
        return 2
    os.makedirs(out, exist_ok=True)
    ok = bad = 0
    for j in JOBS:
        if selected and j["name"] not in selected:
            continue
        path = os.path.join(out, j["name"] + ".sby")
        try:
            text = sby_text(j, gen, models_dir)
        except FileNotFoundError as e:
            print(f"WRONG {j['name']}: missing {e}", flush=True)
            bad += 1
            continue
        with open(path, "w") as fh:
            fh.write(text)
        t0 = time.time()
        r = subprocess.run(["sby", "-f", path], capture_output=True, text=True, timeout=3600)
        dt = time.time() - t0
        wdir = os.path.join(out, j["name"])
        status = open(f"{wdir}/status").read().split()[0] if os.path.exists(f"{wdir}/status") else "NOSTATUS"
        traces = sorted(glob.glob(f"{wdir}/engine_*/*.vcd"))
        with open(os.path.join(out, j["name"] + "-stdout.txt"), "w") as fh:
            fh.write(r.stdout + r.stderr)
        locs = failed_locations(r.stdout)
        untagged = sorted(f"{b}:{n}" for b, n in locs if f"@{TAG}" not in source_line(b, n))
        reached = [l for l in r.stdout.splitlines() if "reached cover" in l]
        if j["want"] == "PASS":
            good = status == "PASS" and r.returncode == 0 and (j["mode"] != "cover" or len(reached) >= 4)
        else:
            good = status == "FAIL" and len(traces) > 0 and len(locs) > 0 and not untagged
        ok += good
        bad += not good
        extra = ""
        if j["want"] == "FAIL":
            extra += f" | tag @{TAG}: failed at {' '.join(sorted(f'{b}:{n}' for b, n in locs)) or '-'}"
            if untagged:
                extra += f" (NOT tagged: {' '.join(untagged)})"
        if j["mode"] == "cover":
            extra += f" | {len(reached)} cover lines"
        print(f"{'OK   ' if good else 'WRONG'} {j['name']:30s} mode={j['mode']:5s} depth={j['depth']} status={status} "
              f"required={j['want']} rc={r.returncode} traces={len(traces)} t={dt:.1f}s{extra}", flush=True)
    print(f"FORMAL SUMMARY ok={ok} wrong={bad}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
