# cocotb module (run by cocotb_job.py in protoemu-judge:w3): UART frames from cocotbext-uart 0.1.4 UartSource on
# the line sda (= sda_o_m AND sda_o_s, sda_o_s held at 1) of probe/judges/i2c-defect/i2c_bus.v.
# Job ($PM_JOB): {"segments": [{"baud": float, "bits": n, "stop_bits": 1|2, "values": [ints], "lead_ns": n,
#                 "tail_ns": n}], "out": path}.
# Each segment: idle lead_ns, a FRESH UartSource with that format (B1 P9: its setters recurse), write the values
# (a list of ints: values wider than 8 bits stay, P6), wait until it is idle, idle tail_ns, cancel its task.
# Result: {"line": [[t_ns, level]] of the whole run from 0 (whole ns), "segments": [{"start_ns", "end_ns"}],
#          "vcd": a 1-bit VCD text of the line, wire uart_line}.
import json
import os

import cocotb
from cocotb.triggers import FallingEdge, First, RisingEdge, Timer
from cocotb.utils import get_sim_time
from cocotbext.uart import UartSource

JOB = json.loads(open(os.environ["PM_JOB"]).read())


async def _watch(sig, ev, t0):
    while True:
        await First(RisingEdge(sig), FallingEdge(sig))
        ev.append((get_sim_time("ps") - t0, int(sig.value)))


def _cancel(src):
    """Cancel the source's background task (_run_cr, cocotbext-uart 0.1.4 uart.py:62-68)."""
    task = getattr(src, "_run_cr", None)
    if task is not None and not task.done():
        task.cancel()


def _ns(ps):
    if ps % 1000:
        raise AssertionError(f"line change at {ps} ps: not a whole ns")
    return int(ps // 1000)


@cocotb.test()
async def uart_segments(dut):
    for s in (dut.sda_o_m, dut.scl_o_m, dut.sda_o_s, dut.scl_o_s):
        s.value = 1
    await Timer(1, "ns")
    t0 = get_sim_time("ps") - 1000           # line time 0 = simulation time 0
    ev = []
    w = cocotb.start_soon(_watch(dut.sda, ev, t0))
    segs = []
    for seg in JOB["segments"]:
        await Timer(seg["lead_ns"], "ns")
        start = _ns(get_sim_time("ps") - t0)
        src = UartSource(dut.sda_o_m, baud=seg["baud"], bits=seg["bits"], stop_bits=seg["stop_bits"])
        await src.write(list(seg["values"]))
        await src.wait()
        await Timer(seg["tail_ns"], "ns")
        _cancel(src)
        segs.append({"start_ns": start, "end_ns": _ns(get_sim_time("ps") - t0)})
    w.cancel()
    line = [[0, 1]] + [[_ns(t), v] for t, v in ev]
    end = segs[-1]["end_ns"] if segs else 0
    vcd = ["$timescale 1ns $end", "$scope module uart $end", "$var wire 1 ! uart_line $end", "$upscope $end",
           "$enddefinitions $end", "#0", "$dumpvars", "1!", "$end"]
    last = 1
    for t, v in line[1:]:
        if v != last:
            vcd += [f"#{t}", f"{v}!"]
            last = v
    vcd.append(f"#{end}")
    with open(JOB["out"], "w") as f:
        json.dump({"line": line, "segments": segs, "vcd": "\n".join(vcd) + "\n"}, f)
