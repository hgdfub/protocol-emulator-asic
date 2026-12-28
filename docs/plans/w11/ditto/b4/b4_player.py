"""b4_player.py (W11-DITTO B4): a cocotb module for the frozen record bench (top tb_host of test/rec/tb_rec.v, built
by test/rec/Makefile with COCOTB_TEST_MODULES=b4_player). It gives the chip's ports ui_in, uio_in and rst_n the
levels of an input table (b4plan.py: B4_TABLE = path of NAME.table.gz), one row per simulated cycle, through the
bench's direct drive (drv_direct = 1), and nothing else: it does not look at the chip's outputs. The bench writes
its pin log and probe log as in every record run (+pins=, +probe=).

Why not the bench's own driver test/rec/rec_driver.py: it runs its steps one after another and cannot send a host
frame while the peer's line changes; the recorded session has XFER frames during the UART traffic.

Timing, as rec_driver.py drives: a value written at the falling clock edge inside cycle c is the level of cycle c
in the pin log (the log line of rising edge c); row 0 is written at time 0."""
import os

import cocotb
from cocotb.triggers import FallingEdge

import b4plan


def ival(v):
    if isinstance(v, int):
        return v
    if hasattr(v, "is_resolvable") and not v.is_resolvable:
        raise AssertionError(f"B4PLAYER FAIL X/Z value {v}")
    return v.to_unsigned() if hasattr(v, "to_unsigned") else int(v)


@cocotb.test(timeout_time=int(os.environ.get("REC_TIMEOUT_MS", "3600000")), timeout_unit="ms")
async def play(dut):
    ui, uio, rstn = b4plan.read_table(os.environ["B4_TABLE"])
    n = len(ui)
    dut.drv_direct.value = 1
    dut.rst_n.value = rstn[0]
    dut.d_ui.value = ui[0]
    dut.d_uio.value = uio[0]
    last = 0
    while True:
        await FallingEdge(dut.clk)
        c = ival(dut.cyc.value)
        if c < last or c > last + 1:
            raise AssertionError(f"B4PLAYER FAIL cycle {c} after cycle {last}")
        last = c
        if c >= n:
            break
        dut.rst_n.value = rstn[c]
        dut.d_ui.value = ui[c]
        dut.d_uio.value = uio[c]
    dut.fin.value = 1
    await FallingEdge(dut.clk)
    await FallingEdge(dut.clk)
    dut._log.info("B4PLAYER OK %d cycles played", n)
