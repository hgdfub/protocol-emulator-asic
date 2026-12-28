#!/usr/bin/env python3
"""W11-JUDGE-C4 JTAG peer: the probe the bench runs against the chip's TAP (PROFILE.md §2.6), and the bench-side
reference TAP of the peer calibration (§4). cocotb 2.0 coroutines on test/host/tb_host.v (unchanged), pad_mode 0.

spec_ref: TI SSYA002C p. 3-5 (TMS and TDI are sampled on the rising edge of TCK, TDO changes on the falling edge,
SSYA L11-L14); TI SN74LVTH18502A SCBS668C (TMS / TDI setup 3.5 ns and hold 1.5 ns, LVTH L258-L266: the probe gives
half a period each; TCK may stop at either level, L251).

Pads: TCK = ui_in[0], TMS = ui_in[1], TDI = ui_in[2] (tb_host h_lo[2:0]); TDO = uio[0], push-pull pad model with the
pull level 1 (dflt bit 0 = 1); the probe never drives it.

JtagProbe: from peer time 0 the row's TCK cycles (jtag_spec.timeline): TMS and TDI set at the fall that ends the
cycle before (at peer time 0 for the first), TCK up, TCK down. It checks nothing and never reads the chip to decide
anything; it samples TDO (tb_host.spi_cs = uio_in[0], the line) at each rise for the record only.

RefTap (bench step hostcal; the chip runs the silent stub): jtag_spec.Tap clocked by the probe's lines as a device
sees them (ui_lo at each TCK rise), driving the TDO pad through ext_en[0] / ext_val_r[0] 100 ns after each TCK
fall. It records every change of its drive (ns from edge 0) and its instruction register at each Update-IR."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import c4bench  # noqa: E402
import jtag_spec as sp  # noqa: E402

TDO_J = 0
REF_DELAY_NS = 100


class JtagProbe:
    def __init__(self, dut, row):
        self.dut, self.row = dut, row
        self.tdo, self.cycles, self.done, self.err = [], 0, False, None
        self.t0_ns = None

    def lines(self, tck, tms, tdi):
        self.dut.h_lo.value = (tck & 1) | ((tms & 1) << 1) | ((tdi & 1) << 2)

    async def run(self, origin_ps, start_ps):
        from cocotb.triggers import Timer
        from hostdrv import now_ps, timer_ps
        try:
            dt = origin_ps + start_ps - now_ps()
            if dt < 0:
                raise RuntimeError(f"the probe was started {-dt} ps after peer time 0")
            if dt > 0:
                await timer_ps(dt)
            self.t0_ns = c4bench.ns_since(origin_ps)
            tms = tdi = 0
            for c, (t_set, t_rise, t_fall) in zip(self.row["cyc"], sp.timeline(self.row)):
                tms, tdi = c["tms"], c["tdi"]
                self.lines(0, tms, tdi)
                await Timer(t_rise - t_set, "ns")
                self.tdo.append(c4bench.level(self.dut.spi_cs))
                self.lines(1, tms, tdi)
                await Timer(t_fall - t_rise, "ns")
                self.cycles += 1
            self.lines(0, tms, tdi)
            self.done = True
        except Exception as e:  # noqa: BLE001 - recorded; rc of the judge reads it
            import traceback
            self.err = f"{type(e).__name__}: {e} | {traceback.format_exc()[-600:]}"
        return True

    def report(self):
        return {"done": self.done, "error": self.err, "cycles": self.cycles, "tdo": self.tdo, "t0_ns": self.t0_ns}


class RefTap:
    def __init__(self, dut, shim, origin):
        self.dut, self.shim, self.o = dut, shim, origin
        self.tap = sp.Tap()
        self.drive, self.rx, self.err = [], [], None
        self.state = None

    async def run(self):
        from cocotb.triggers import Timer
        prev = 0
        try:
            while True:
                await self.dut.ui_lo.value_change
                v = int(self.dut.ui_lo.value)
                tck = v & 1
                if tck == prev:
                    continue
                prev = tck
                if tck:                                   # a rise: the TAP takes TMS and TDI
                    ev = self.tap.rise((v >> 1) & 1, (v >> 2) & 1)
                    if ev["update_ir"] is not None:
                        self.rx.append(ev["update_ir"])
                    continue
                nxt = self.tap.drive()                    # a fall: TDO changes
                if nxt != self.state:
                    await Timer(REF_DELAY_NS, "ns")
                    self.state = nxt
                    t = c4bench.ns_since(self.o.t_ps)
                    self.shim.set("ref", TDO_J, nxt, t)
                    self.drive.append([t, nxt])
        except Exception as e:  # noqa: BLE001 - recorded; hostcal_view reads it
            self.err = f"{type(e).__name__}: {e}"

    def report(self):
        return {"drive": self.drive, "rx": self.rx, "error": self.err or (self.shim.errors or [None])[0]}
