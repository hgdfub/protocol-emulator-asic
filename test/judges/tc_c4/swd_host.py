#!/usr/bin/env python3
"""W11-JUDGE-C4 SWD peer: the debug host the bench runs against the chip's SW-DP (PROFILE.md §3.6), and the
bench-side reference target of the peer calibration (§4). cocotb 2.0 coroutines on test/host/tb_host.v (unchanged),
pad_mode 0.

spec_ref (docs/plans/w11/judge-c4/raw/arm-ihi0031g-excerpt.txt): Arm IHI 0031G B4.2 (request, turnaround, ACK, data
phases; the host does not drive the line in the turnaround and target phases, ARM L255-L311), B4.2.5 (after a
request without an answer the host backs off, L580-L581), B4.3.3 (line reset: at least 50 cycles high, then at
least 2 idle cycles, L777-L779), B4.3.1 (the line is driven high and low or released, L758).

Pads: SWCLK = ui_in[3] (tb_host h_lo[3]); SWDIO = uio[1], push-pull pad model with the pull-up level 1 (dflt bit 1
= 1); the host drives through ext_en[1] / ext_val_r[1] (c4bench.PadShim source 'host') and releases at falls.

SwdHost: from peer time 0 the cycles of swd_spec.expect(row): for each cycle SWDIO set or released (at the fall that
ends the cycle before; at peer time 0 for the first), half a period later SWCLK up, half a period later SWCLK down.
The script is fixed by the row (the expected answers decide when the host drives); the host never reads the chip to
decide anything. It records every change of its drive (ns from edge 0) and the line (tb_host.spi_mosi = uio_in[1])
at each fall, for the record only. After the last cycle it releases SWDIO and leaves SWCLK low.

RefTarget (bench step hostcal; the chip runs the silent stub): swd_spec.DpWire clocked by the line as a device sees
it at each SWCLK rise, driving the SWDIO pad (PadShim source 'ref') 100 ns after the rise. It records every change
of its drive and the writes it accepted."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import c4bench  # noqa: E402
import swd_spec as sp  # noqa: E402

SWDIO_J = 1
SWCLK_BIT = 3
REF_DELAY_NS = 100


class SwdHost:
    def __init__(self, dut, shim, row):
        self.dut, self.shim, self.row = dut, shim, row
        self.cyc = sp.expect(row)["cyc"]
        self.drive, self.line, self.cycles, self.done, self.err = [], [], 0, False, None
        self.state, self.t0_ns = None, None

    def clk(self, v):
        self.dut.h_lo.value = (1 << SWCLK_BIT) if v else 0

    def swdio(self, v, origin_ps):
        if v != self.state:
            t = c4bench.ns_since(origin_ps)
            self.shim.set("host", SWDIO_J, v, t)
            self.drive.append([t, v])
            self.state = v

    async def run(self, origin_ps, start_ps):
        from cocotb.triggers import Timer
        from hostdrv import now_ps, timer_ps
        half = self.row["swclk_ns"] // 2
        try:
            dt = origin_ps + start_ps - now_ps()
            if dt < 0:
                raise RuntimeError(f"the host was started {-dt} ps after peer time 0")
            if dt > 0:
                await timer_ps(dt)
            self.t0_ns = c4bench.ns_since(origin_ps)
            for c in self.cyc:
                self.swdio(c["host"], origin_ps)
                await Timer(half, "ns")
                self.clk(1)
                await Timer(half, "ns")
                self.line.append(c4bench.level(self.dut.spi_mosi))
                self.clk(0)
                self.cycles += 1
            self.swdio(None, origin_ps)
            self.done = True
        except Exception as e:  # noqa: BLE001 - recorded; rc of the judge reads it
            import traceback
            self.err = f"{type(e).__name__}: {e} | {traceback.format_exc()[-600:]}"
        return True

    def report(self):
        return {"done": self.done, "error": self.err or (self.shim.errors or [None])[0], "cycles": self.cycles,
                "drive": self.drive, "line": self.line, "t0_ns": self.t0_ns}


class RefTarget:
    def __init__(self, dut, shim, origin):
        self.dut, self.shim, self.o = dut, shim, origin
        self.dp = sp.DpWire()
        self.drive, self.err = [], None
        self.state = None

    async def run(self):
        from cocotb.triggers import Timer
        prev = 0
        try:
            while True:
                await self.dut.ui_lo.value_change
                clk = (int(self.dut.ui_lo.value) >> SWCLK_BIT) & 1
                if clk == prev:
                    continue
                prev = clk
                if not clk:
                    continue
                lvl = c4bench.level(self.dut.spi_mosi)    # a rise: the target takes the line
                if lvl not in (0, 1):
                    raise ValueError(f"SWDIO is {lvl!r} at an SWCLK rise")
                nxt = self.dp.rise(lvl)
                if nxt != self.state:
                    await Timer(REF_DELAY_NS, "ns")
                    self.state = nxt
                    t = c4bench.ns_since(self.o.t_ps)
                    self.shim.set("ref", SWDIO_J, nxt, t)
                    self.drive.append([t, nxt])
        except Exception as e:  # noqa: BLE001 - recorded; hostcal_view reads it
            self.err = f"{type(e).__name__}: {e}"

    def report(self):
        return {"drive": self.drive, "writes": [list(w) for w in self.dp.writes],
                "error": self.err or (self.shim.errors or [None])[0]}
