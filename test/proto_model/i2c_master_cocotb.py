# cocotb module (run by cocotb_job.py in protoemu-judge:w3): Table10I2cMaster (probe/judges/i2c-defect/
# table10_master.py; Table 10 timing, W3-T10) on the bus of i2c_bus.v, against a REPLAY of the chip's pull-downs
# of the previous fixed-point pass (sda_o_s / scl_o_s = NOT pull at the recorded times). For the chip as I2C
# slave (R7, R8, W-17..W-21). The master's own drive is the next pass's external level of the chip's pads.
# Job ($PM_JOB): {"mode": "Sm"|"Fm", "start_ns": n, "end_ns": n,
#   "steps": [{"op": "write", "addr": a, "data": [bytes]} | {"op": "read", "addr": a, "n": k} | {"op": "stop"}
#             | {"op": "idle", "ns": t}],
#   "chip_scl": [[t_ns, pull]], "chip_sda": [[t_ns, pull]], "out": path}
# Result: {"scl": [[t, level]], "sda": [[t, level]] (the master's drive: 1 released, 0 pulled; whole ns),
#          "read": [[bytes] per read step], "done": bool (all steps finished before end_ns), "bus_scl", "bus_sda"}.
# The master's own verdicts are only recorded (EX1 F6 not done, i2c-table10-receipt:3).
import json
import os

import cocotb
from cocotb.triggers import FallingEdge, First, RisingEdge, Timer
from cocotb.utils import get_sim_time

from table10_master import Table10I2cMaster

JOB = json.loads(open(os.environ["PM_JOB"]).read())


def _ns(ps):
    if ps % 1000:
        raise AssertionError(f"change at {ps} ps: not a whole ns")
    return int(ps // 1000)


async def _watch(sig, ev):
    while True:
        await First(RisingEdge(sig), FallingEdge(sig))
        ev.append([_ns(get_sim_time("ps")), int(sig.value)])


async def _replay(sig, changes):
    for t, pull in changes:
        now = _ns(get_sim_time("ps"))
        if t > now:
            await Timer(t - now, "ns")
        sig.value = 0 if pull else 1


async def _steps(m, read):
    await Timer(JOB["start_ns"], "ns")
    for s in JOB["steps"]:
        if s["op"] == "write":
            await m.write(s["addr"], bytes(s["data"]))
        elif s["op"] == "read":
            got = await m.read(s["addr"], s["n"])
            read.append(list(got))
        elif s["op"] == "stop":
            await m.send_stop()
        elif s["op"] == "idle":
            await Timer(s["ns"], "ns")
        else:
            raise ValueError(f"step {s}")


@cocotb.test()
async def table10_master_replay(dut):
    for s in (dut.sda_o_m, dut.scl_o_m, dut.sda_o_s, dut.scl_o_s):
        s.value = 1
    ev = {"scl": [[0, 1]], "sda": [[0, 1]], "bus_scl": [[0, 1]], "bus_sda": [[0, 1]]}
    for name, sig in (("scl", dut.scl_o_m), ("sda", dut.sda_o_m), ("bus_scl", dut.scl), ("bus_sda", dut.sda)):
        cocotb.start_soon(_watch(sig, ev[name]))
    cocotb.start_soon(_replay(dut.scl_o_s, [c for c in JOB["chip_scl"] if c[0] > 0]))
    cocotb.start_soon(_replay(dut.sda_o_s, [c for c in JOB["chip_sda"] if c[0] > 0]))
    m = Table10I2cMaster(dut.sda, dut.sda_o_m, dut.scl, dut.scl_o_m, JOB["mode"])
    read = []
    task = cocotb.start_soon(_steps(m, read))
    while not task.done() and _ns(get_sim_time("ps")) + 1000 <= JOB["end_ns"]:
        await Timer(1000, "ns")                    # poll: the transfer ends, or the run's end comes
    done = task.done()
    if not done:
        task.cancel()
    with open(JOB["out"], "w") as f:
        json.dump(dict(ev, read=read, done=done), f)
