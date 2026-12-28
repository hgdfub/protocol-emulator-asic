#!/usr/bin/env python3
"""W7-F3 round 4 wrapper of run_formal.py (role 壬; test/formal/README.md section 13; docs/plans/w7-f3/ROUND4.md).

Runs W7-F3 jobs exactly as run_formal.py does (its build_chip_view, run_job and result lines, unchanged), with two
additions; run_formal.py itself is not changed:
  1. Pin check. Each job's chip (ROOT/tt/src/protoemu_chip.v) must be the pin the job's binding is for: a job with the
     define F3_PIN_D014F5F1 (hif_mon.svh hm_rdbreq = _16420) needs chip sha256 3f32fd7a...681b (d014f5f1), every other
     job needs the current pin CURRENT: 6853e64e...3180 (4d5de8f5, round 5, ruling W7-141; round 4: cd8edb4b, now
     refused). A mismatch is a BUILD-ERROR of that job (WRONG), before SBY.
  2. Drain starts. A start (jobs.SNAPSHOTS) with the key "drain" is built from the host of the H3 drain bench
     (test/formal/f3_h3drain_tb.v, rounds 2-3): its frames start at the bench's cycles drain["fs"] (the bench's 14 cycles
     of CS_n high between frames, not the 12 of run_formal.schedule), and ui_in[0] (a recorded pin, M[0]; no assumption
     of the proofs constrains it) toggles at the clock edge after cycle t for every t in drain["fill"][0] ...
     drain["fill"][1] with t mod 32 = 0 (the bench's filler: one-word pin records until the BOOT tape holds 505 words)
     and after cycle drain["tog"] (the bench's TOG toggle, which overflows the tape). The driver text is run_formal's
     fdrv with ui_in[0] = lo0 in place of the constant 0; the start cycle, the driver window, the SIM check and the
     start simulation are run_formal's. The load comparison (run_load_compare.sh) reads the same view/fdrv.v.
  3. Plant key (round 5, docs/plans/w7-f3/ROUND5.md item 2): a job's plant (plants/<plant>.json) names its numbered nets
     for one chip only; the JSON must carry "chip_sha256" equal to the chip's sha256 and each anchor must occur exactly
     once in that chip. Otherwise the job is a BUILD-ERROR (WRONG), before SBY.
  4. Svh check (round 7, docs/plans/w7-f3/ROUND7.md item 2, blind case F3-14; --check-pin only): props/hif_mon.svh next to
     this script (the copy run_formal.py includes) must pass hif_classify.py's --rdb check against the chip (the
     hm_rdbreq wire of the chip's pin: the net's structure in the chip and the svh binding of that pin) and its hm_oth
     cross-check (hif_classify.oth_check, round 7 item 1). Otherwise every job that includes props/hif_mon.svh is BAD.
     The run mode does not repeat it: run --check-pin on the staged tree before a run (as run_r5a.sh does).
usage: f3_pinrun.py --root TREE --out OUT JOB...
       f3_pinrun.py --root TREE --check-pin JOB...   the pin, plant-key and svh checks only (no tool runs; usable on this
                                                     host)
Prints run_formal's FJOB lines, one "F3PIN job=<name> pin=<pin of the chip> required=<pin> ok|BAD" line per job (and
"F3PLANT job=<name> plant=<p> key=<pin of the plant> anchors=<n found once>/<n> ok|BAD" for a job with a plant; with
--check-pin "F3SVH <hif_classify BAD and SUMMARY lines>" once and "F3SVH job=<name> rdb=ok|BAD oth=ok|BAD" for a job
that includes props/hif_mon.svh), and
"FORMAL SUMMARY ok=N wrong=M" ("F3PIN SUMMARY ok=N bad=M" with --check-pin); exit 0 iff M = 0, 1 otherwise, 2 on a
usage error.
"""
import argparse
import contextlib
import hashlib
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import run_formal as R  # noqa: E402
import hif_classify as HC  # noqa: E402

J = R.J
PINS = {"3f32fd7aa7fc397bc78b071aaf461c84e052059a526a992c698093f89252681b": "d014f5f1",
        "1072d2afa8d96923f4b7325fc5cd56f23340548d2cd8260176768f92a103c3da": "cd8edb4b",
        "6853e64e6d43a7af9088a9bb7543fa224fdadc7c8b9cd171074c0d433d7b3180": "4d5de8f5"}
OLD_DEFINE = "F3_PIN_D014F5F1"
CURRENT = "4d5de8f5"  # the pin of every job without OLD_DEFINE (round 5; cd8edb4b is named only to say BAD)
CUR = {"snap": None}
_SCHEDULE = R.schedule
_FDRV = R.fdrv_text
UI_CONST = "    ui_in = {sck, csn, mosi, 5'b00000};"
UI_DRAIN = "    ui_in = {sck, csn, mosi, 4'b0000, lo0};"


def schedule(frames, first):
    snap = CUR["snap"]
    if not snap or "drain" not in snap:
        return _SCHEDULE(frames, first)
    fs = snap["drain"]["fs"]
    if len(fs) != len(frames):
        raise ValueError(f"drain start: {len(fs)} frame starts for {len(frames)} frames")
    plan = []
    for s, f in zip(fs, frames):
        nb = 8 * len(f)
        plan.append(dict(start=s, end=s + 8 + 8 * nb + 4, nbits=nb, bits="".join(f"{b:08b}" for b in f),
                         last_rise=s + 8 + 8 * (nb - 1) + 4))
    for a, b in zip(plan, plan[1:]):
        if b["start"] < a["end"] + 8:
            raise ValueError(f"drain start: frame at {b['start']} begins less than 8 cycles after the end {a['end']}")
    return plan


def fdrv_text(plan, stop, mod="fdrv"):
    text = _FDRV(plan, stop, mod)
    snap = CUR["snap"]
    if not snap or "drain" not in snap:
        return text
    lo, hi = snap["drain"]["fill"]
    tog = snap["drain"]["tog"]
    if text.count(UI_CONST) != 1 or text.count("  reg sck, csn, mosi;\n") != 1:
        raise ValueError("drain start: run_formal's driver text has changed (ui_in line or reg line not found once)")
    lo0 = (f"  // W7-F3 round 4 (f3_pinrun.py): ui_in[0] of the H3 drain bench, toggled at the edge after cycle t for t in\n"
           f"  // {lo} ... {hi} with t mod 32 = 0 (filler) and after t = {tog} (the overflowing toggle)\n"
           f"  reg lo0 = 1'b0;\n"
           f"  always @(posedge clk)\n"
           f"    if ((t >= 16'd{lo} && t <= 16'd{hi} && t[4:0] == 5'd0) || t == 16'd{tog}) lo0 <= ~lo0;\n")
    text = text.replace("  reg sck, csn, mosi;\n", lo0 + "  reg sck, csn, mosi;\n").replace(UI_CONST, UI_DRAIN)
    return text


def required_pin(j):
    return "d014f5f1" if OLD_DEFINE in j["defines"] else CURRENT


def plant_key(name, j, sha, chip_text):
    """Item 3 of the docstring: (good, why); prints one F3PLANT line for a job with a plant."""
    if not j["plant"]:
        return True, ""
    pl = json.load(open(os.path.join(HERE, "plants", j["plant"] + ".json")))
    key = pl.get("chip_sha256")
    edits = pl.get("edits", [])
    once = sum(1 for e in edits if chip_text.count(e["anchor"]) == 1)
    good = key == sha and once == len(edits) and bool(edits)
    kp = PINS.get(key, "unknown:" + str(key)) if key else "none"
    print(f"F3PLANT job={name} plant={j['plant']} key={kp} anchors={once}/{len(edits)} {'ok' if good else 'BAD'}",
          flush=True)
    why = "" if good else (f"plant {j['plant']} is keyed on {kp}, the chip is {PINS.get(sha, sha)}" if key != sha
                           else f"plant {j['plant']}: {len(edits) - once} anchor(s) not found exactly once in the chip")
    return good, why


def svh_check(chip_text):
    """Item 4 of the docstring: (rdb ok, oth ok); prints hif_classify's BAD and SUMMARY lines, prefixed F3SVH."""
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        r = HC.rdb(chip_text)
        o = HC.oth_check(chip_text, open(HC.SVH).read())
    for ln in buf.getvalue().splitlines():
        if "BAD" in ln or "SUMMARY" in ln:
            print(f"F3SVH {ln}", flush=True)
    return r, o


def check_only(jobs, byname, pin, sha, chip_text):
    ok = bad = 0
    svh = None
    for name in jobs:
        j = byname[name]
        need = required_pin(j)
        good = pin == need
        print(f"F3PIN job={name} pin={pin} required={need} {'ok' if good else 'BAD'}", flush=True)
        good = plant_key(name, j, sha, chip_text)[0] and good
        if any(os.path.basename(pf) == "hif_mon.svh" for pf in j["props"]):
            svh = svh or svh_check(chip_text)
            print(f"F3SVH job={name} rdb={'ok' if svh[0] else 'BAD'} oth={'ok' if svh[1] else 'BAD'}", flush=True)
            good = good and all(svh)
        ok += good
        bad += not good
    print(f"F3PIN SUMMARY ok={ok} bad={bad} chip_sha256={sha}")
    return 1 if bad else 0


def main(argv):
    ap = argparse.ArgumentParser(prog="f3_pinrun.py")
    ap.add_argument("--root", default=".")
    ap.add_argument("--out")
    ap.add_argument("--check-pin", action="store_true")
    ap.add_argument("jobs", nargs="+")
    try:
        a = ap.parse_args(argv)
    except SystemExit:
        return 2
    byname = {j["name"]: j for j in J.JOBS}
    unknown = [n for n in a.jobs if n not in byname]
    if unknown or not (a.out or a.check_pin):
        print(f"f3_pinrun.py: usage error (unknown jobs {unknown}; --out required)", file=sys.stderr)
        return 2
    a.root = os.path.abspath(a.root)
    a.chip, a.standins, a.official, a.rtl = R.CHIP_FILE, None, None, None
    chip_bytes = open(os.path.join(a.root, a.chip), "rb").read()
    sha = hashlib.sha256(chip_bytes).hexdigest()
    pin = PINS.get(sha, "unknown:" + sha)
    if a.check_pin:
        return check_only(a.jobs, byname, pin, sha, chip_bytes.decode())
    a.out = os.path.abspath(a.out)
    os.makedirs(a.out, exist_ok=True)
    R.schedule, R.fdrv_text = schedule, fdrv_text
    ok = bad = 0
    standins = None
    for name in a.jobs:
        j = byname[name]
        need = required_pin(j)
        print(f"F3PIN job={name} pin={pin} required={need} {'ok' if pin == need else 'BAD'}", flush=True)
        try:
            if pin != need:
                raise ValueError(f"pin check: the chip is {pin}, the job's binding is for {need}")
            pgood, pwhy = plant_key(name, j, sha, chip_bytes.decode())
            if not pgood:
                raise ValueError(f"plant key: {pwhy}")
            CUR["snap"] = J.SNAPSHOTS.get(j["init"]) if j["init"] not in (None, "RESET", "FREE") else None
            if standins is None and j["view"] in ("chip", "m1", "core", "part"):
                standins = R.standins_dir(a)
            good = R.run_job(j, a, standins)
        except (OSError, ValueError, RuntimeError, KeyError) as e:
            print(f"FJOB {name} expect={j['expect']} got=BUILD-ERROR WRONG", flush=True)
            print(f"     {type(e).__name__}: {e}", flush=True)
            good = False
        finally:
            CUR["snap"] = None
        ok += good
        bad += not good
    print(f"FORMAL SUMMARY ok={ok} wrong={bad}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
