#!/usr/bin/env python3
"""b7stim.py (W11-DITTO B7 stage 1): the two bus stimuli of the pre-registered defect demonstration, made exactly as
the model run made them (docs/plans/2026-11-15-predefect-model-receipt.md section 3), at 40 MHz only.

  b7stim.py --master-fw fw/i2c/i2c_master.s --out DIR        (image protoemu-judge:w3; pasm and modelrun_cli built)

  defect   the vendored cocotbext-i2c I2cMaster (test/vendor/cocotbext-i2c, unmodified: its SCL runs at half the
           nominal frequency, docs/plans/2026-09-29-p0-4-i2c-defect-receipt.md), speed 400e3, writes 0x55 to the
           vendored I2cMemory at address 0x50 and sends STOP; START 30 us after time 0; the levels of the wired-AND
           bus (probe/judges/i2c-defect/i2c_bus.v) in Icarus. Function: test/predefect/run_predefect.py
           defect_stimulus.
  control  the same transfer by fw/i2c/i2c_master.s in DRIVE on the reference model with an ACKing I2C slave peer at
           0x50 (fixed point); the bus levels of the converged pass, used 20 us later (offset_ns 20000). Function:
           run_predefect.py control_stimulus.
No SHADOW run is made here: only the two stimulus functions of run_predefect.py are called (not shadow_run, not main).
Writes DIR/defect.json and DIR/control.json ({"kind", "period_ns", "offset_ns", "scl", "sda", "made_by"}) and prints
one 'B7STIM' line per stimulus with what the bus does (times in ns of the stimulus, before the offset)."""
import argparse
import json
import pathlib
import sys

sys.dont_write_bytecode = True     # no cache under the tree a tool is started from (after B9, ruling Q4)

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parents[4]
sys.path.insert(0, str(REPO / "test" / "predefect"))
import predefect as pd          # noqa: E402
import run_predefect as rp      # noqa: E402

CLK = 25


def norm(ch):
    """whole ns and ints; an entry at time 0 that repeats the initial level is dropped (the cocotb watcher of the
    defect stimulus reports the line's first resolution X -> 1 at time 0 after the initial [0, 1]; the model run's
    pad_events turned it into a pad event that changes nothing)"""
    out = [[0, int(ch[0][1])]]
    for t, v in ch[1:]:
        if int(t) != t:
            raise SystemExit(f"b7stim: bus change at {t} ns is not a whole ns")
        if int(t) == 0 and int(v) == out[0][1] and len(out) == 1:
            continue
        out.append([int(t), int(v)])
    return out


def describe(kind, scl, sda, off):
    t0 = pd.start_time(scl, sda)
    rise = pd.first_scl_rise_after_start(scl, sda)
    falls = [t for i, (t, v) in enumerate(scl) if i > 0 and t > t0 and v == 0]
    rises = [t for i, (t, v) in enumerate(scl) if i > 0 and t > t0 and v == 1]
    highs = sorted({f - r for r, f in zip(rises, falls[1:])})
    lows = sorted({r - f for f, r in zip(falls, rises)})
    print(f"B7STIM {kind}: offset_ns={off} scl_changes={len(scl) - 1} sda_changes={len(sda) - 1} start_ns={t0} "
          f"first_scl_fall_ns={falls[0]} first_scl_rise_ns={rise} scl_rises_after_start={len(rises)} "
          f"scl_high_ns={highs} scl_low_ns={lows} last_change_ns={max(scl[-1][0], sda[-1][0])}")


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--master-fw", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    out = pathlib.Path(a.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    drive = rp.uc.assemble(a.master_fw, out, "i2c_master")
    print(f"B7STIM program: {a.master_fw} assembled for DRIVE, {drive['count']['total_words']} words")
    rd = out / f"p{CLK}"
    rd.mkdir(parents=True, exist_ok=True)
    dscl, dsda = rp.defect_stimulus(rd / "cocotb")
    cscl, csda, csum, ctok = rp.control_stimulus(drive, CLK, rd / "drive")
    print(f"B7STIM control: DRIVE replay {csum}; peer tokens {ctok}")
    for kind, scl, sda, off, by in (
            ("defect", dscl, dsda, 0, "run_predefect.defect_stimulus: cocotbext-i2c I2cMaster speed 400e3 writes [0x55] to I2cMemory 0x50, STOP; start_ns 30000, tail_ns 20000"),
            ("control", cscl, csda, 20000, "run_predefect.control_stimulus: fw/i2c/i2c_master.s in DRIVE on the reference model, I2cSlavePeer 0x50 Fm, fixed point; clk 25 ns")):
        scl, sda = norm(scl), norm(sda)
        describe(kind, scl, sda, off)
        (out / f"{kind}.json").write_text(json.dumps(
            {"kind": kind, "period_ns": CLK, "offset_ns": off, "scl": scl, "sda": sda, "made_by": by}, indent=None) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
