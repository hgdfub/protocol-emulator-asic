# cocotb module (run by run_predefect.py in protoemu-judge:w3): the defect stimulus of W3-P. The vendored
# cocotbext-i2c I2cMaster (test/vendor/cocotbext-i2c, unmodified, with its defect D2: SCL at half the nominal
# frequency) writes to the vendored I2cMemory on the wired-AND bus probe/judges/i2c-defect/i2c_bus.v; the bus
# levels of SCL and SDA are recorded (whole ns) and become the pad stimulus of the SHADOW run.
# Job ($PD_JOB): {"speed": Hz, "addr": a, "data": [bytes], "start_ns": n, "tail_ns": n, "out": path}.
# Result: {"scl": [[t, level]], "sda": [[t, level]]}. (The I2cMemory only ACKs here: it takes the written byte as
# its address pointer.)
import json
import os

import cocotb
from cocotb.triggers import FallingEdge, First, RisingEdge, Timer
from cocotb.utils import get_sim_time
from cocotbext.i2c import I2cMaster, I2cMemory

JOB = json.loads(open(os.environ["PD_JOB"]).read())


def _ns(ps):
    if ps % 1000:
        raise AssertionError(f"bus change at {ps} ps: not a whole ns")
    return int(ps // 1000)


async def _watch(sig, ev):
    while True:
        await First(RisingEdge(sig), FallingEdge(sig))
        ev.append([_ns(get_sim_time("ps")), int(sig.value)])


@cocotb.test()
async def predefect_master(dut):
    for s in (dut.sda_o_m, dut.scl_o_m, dut.sda_o_s, dut.scl_o_s):
        s.value = 1
    ev = {"scl": [[0, 1]], "sda": [[0, 1]]}
    cocotb.start_soon(_watch(dut.scl, ev["scl"]))
    cocotb.start_soon(_watch(dut.sda, ev["sda"]))
    I2cMemory(dut.sda, dut.sda_o_s, dut.scl, dut.scl_o_s, JOB["addr"], 256)
    m = I2cMaster(dut.sda, dut.sda_o_m, dut.scl, dut.scl_o_m, JOB["speed"])
    await Timer(JOB["start_ns"], "ns")
    await m.write(JOB["addr"], bytes(JOB["data"]))
    await m.send_stop()
    await Timer(JOB["tail_ns"], "ns")
    with open(JOB["out"], "w") as f:
        json.dump(ev, f)
