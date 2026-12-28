# cocotb smoke test on the Hardcaml-generated Verilog. Passes on the good counter
# (+1 per enabled cycle) and must fail on the mutant (+2), see selfcheck.sh.
import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, ReadOnly, RisingEdge


@cocotb.test()
async def counts_when_enabled(dut):
    cocotb.start_soon(Clock(dut.clock, 10, unit="ns").start())
    dut.rst_n.value = 0
    dut.clear.value = 0
    dut.enable.value = 0
    await ClockCycles(dut.clock, 2)
    await ReadOnly()
    assert int(dut.count.value) == 0, f"count in reset = {dut.count.value}"

    await RisingEdge(dut.clock)
    dut.rst_n.value = 1
    dut.enable.value = 1
    await RisingEdge(dut.clock)
    await ReadOnly()
    c0 = int(dut.count.value)
    for _ in range(5):
        await RisingEdge(dut.clock)
    await ReadOnly()
    c1 = int(dut.count.value)
    assert (c1 - c0) % 16 == 5, f"5 enabled cycles moved count from {c0} to {c1}"
