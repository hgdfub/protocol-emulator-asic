"""Table10I2cMaster as the fixed-point peer of a chip that is an I2C slave (W3 WP8b step B4 ②, R7/R8). The image
only (cocotb, iverilog): every pass runs i2c_master_cocotb.py with the chip's pull-downs of the previous pass
replayed on the bus, and the master's drive becomes the external level of the chip's SCL and SDA pads.

Table10MasterPeer(scl_j, sda_j, mode, steps, start_ns, end_ns, work_dir).stimulus(prev_run):
  prev_run None: the chip has not been seen, so the replay holds nothing (the chip released): the master runs
  against an absent slave. Then pm.pull_trace of the chip's pads in prev_run. The result's "read" bytes and
  "done" of the last pass are kept in .last (recorded, not judged: EX1 F6).
"""
import pathlib

import cocotb_job
import pm


def _norm(changes):
    """[(t, level)] with whole-ns ints, no repeats, first at 0."""
    out = []
    for t, v in changes:
        t, v = int(t), int(v)
        if out and out[-1][0] == t:
            out[-1] = (t, v)
            continue
        if not out or out[-1][1] != v:
            out.append((t, v))
    if not out or out[0][0] != 0:
        out.insert(0, (0, 1))
    return out


class Table10MasterPeer:
    def __init__(self, scl_j, sda_j, mode, steps, start_ns, end_ns, work_dir):
        self.scl_j, self.sda_j, self.mode, self.steps = scl_j, sda_j, mode, list(steps)
        self.start_ns, self.end_ns = start_ns, end_ns
        self.work, self.n = pathlib.Path(work_dir), 0
        self.last = None

    def stimulus(self, prev):
        self.n += 1
        if prev is None or prev.wave is None:
            chip_scl, chip_sda = [(0, 0)], [(0, 0)]
        else:
            chip_scl, chip_sda = pm.pull_trace(prev.wave, self.scl_j), pm.pull_trace(prev.wave, self.sda_j)
        job = {"mode": self.mode, "start_ns": self.start_ns, "end_ns": self.end_ns, "steps": self.steps,
               "chip_scl": [list(c) for c in chip_scl], "chip_sda": [list(c) for c in chip_sda]}
        res = cocotb_job.run("i2c_master_cocotb", job, self.work / f"pass{self.n:02d}")
        self.last = res
        ev = pm.events_to_pads(_norm(res["scl"]), f"uio_in_{self.scl_j}")
        ev += pm.events_to_pads(_norm(res["sda"]), f"uio_in_{self.sda_j}")
        return ev
