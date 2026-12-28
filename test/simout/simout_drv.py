"""cocotb test module of W9-S12 cut C (role 乙): test/rec/rec_driver.py's host driver, unchanged, plus background
schedules (docs/plans/w9/s12/G-CHECKS.md §8). Use with COCOTB_TEST_MODULES=simout_drv and test/simout on PYTHONPATH.

A step {"op": "mark_cycle", "name": "at:<X>"} idles so that the next step's first falling edge is in sim cycle R + X
(R = rst_n release + 2): a frame step after it starts in R + X. A step {"op": "mark_cycle", "name": "bg:<id>"} records the cycle mark as rec_driver does and starts the schedule
spec["bg"][<id>] = [[dt, port, bit, level], ...] (port ui = ui_in[4:0], uio = uio_in, ena = the TT ena input; dt >= 1)
beside the steps that follow: each event is applied at the falling edge of cycle (mark + dt), as the driver applies
pads. Every applied event is appended to REC_OUT/bg.txt as 'cycle port bit level'. Other steps go to
rec_driver.run_step. result.json, frames.json and driver-error.txt are written as rec_driver.record writes them."""
import json
import os

import cocotb
from cocotb.triggers import FallingEdge

import rec_driver as rd


async def _bg(h, base, evs, path):
    for dt, port, bit, lvl in sorted(evs, key=lambda e: e[0]):
        if dt < 1:
            raise rd.Fail(f"bg event dt {dt} < 1")
        c = base + dt
        while h.cyc() < c:
            await FallingEdge(h.dut.clk)
        if port == "ena":
            h.dut.ena.value = lvl & 1
        elif port == "ui":
            h.ui = (h.ui & ~(1 << bit)) | ((lvl & 1) << bit)
            h.put()
        elif port == "uio":
            h.uio = (h.uio & ~(1 << bit)) | ((lvl & 1) << bit)
            h.put()
        else:
            raise rd.Fail(f"bg port {port!r}")
        with open(path, "a") as f:
            f.write(f"{h.cyc()} {port} {bit} {lvl & 1}\n")


async def run_step(h, s):
    if s["op"] == "mark_cycle" and s.get("name", "").startswith("at:"):
        # exact timing (G-CHECKS §9): idle so that the next step's first falling edge is in sim cycle R + X, R = the
        # rst_n release r + 2 (tape §4.2, content.reset_R); the mark records the cycle reached (R + X - 1)
        x = int(s["name"][3:])
        target = h.marks["rst_release"] + 2 + x
        if target <= h.cyc():
            raise rd.Fail(f"{s['name']}: cycle R + {x} = {target} is not after the current cycle {h.cyc()}")
        await h.until(target)
        h.marks[s["name"]] = h.cyc()
        return
    if s["op"] == "mark_cycle" and s.get("name", "").startswith("bg:"):
        h.marks[s["name"]] = h.cyc()
        evs = h.spec.get("bg", {}).get(s["name"][3:])
        if evs is None:
            raise rd.Fail(f"no schedule {s['name'][3:]!r} in the spec's bg")
        cocotb.start_soon(_bg(h, h.cyc(), evs, os.path.join(os.environ["REC_OUT"], "bg.txt")))
        return
    await rd.run_step(h, s)


@cocotb.test(timeout_time=int(os.environ.get("REC_TIMEOUT_MS", "3600000")), timeout_unit="ms")
async def record(dut):
    with open(os.environ["REC_SPEC"]) as f:
        spec = json.load(f)
    out = os.environ["REC_OUT"]
    h = rd.Host(dut, spec)
    dut.drv_direct.value = 1
    h.put()
    err = None
    try:
        for i, s in enumerate(spec["steps"]):
            await run_step(h, s)
    except rd.Fail as e:
        err = f"step {i} ({spec['steps'][i]['op']}): {e}"
    await FallingEdge(dut.clk)
    dut.fin.value = 1
    await FallingEdge(dut.clk)
    await FallingEdge(dut.clk)
    with open(os.path.join(out, "frames.json"), "w") as f:
        json.dump(h.log, f)
    if err:
        with open(os.path.join(out, "driver-error.txt"), "w") as f:
            f.write(err + "\n")
        raise AssertionError("RECDRIVER FAIL " + err)
    with open(os.path.join(out, "result.json"), "w") as f:
        json.dump({"driver_version": rd.DRIVER_VERSION + "+simout-bg", "saved": h.saved, "marks": h.marks,
                   "end_cycle": h.cyc(), "frames": len(h.log)}, f, indent=1)
    dut._log.info("RECDRIVER OK %s: %d frames, %d cycles", spec["name"], len(h.log), h.cyc())
