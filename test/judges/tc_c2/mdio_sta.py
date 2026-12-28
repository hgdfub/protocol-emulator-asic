#!/usr/bin/env python3
"""W11-JUDGE-C2 MDIO peer: the station management entity (STA) the bench runs against the chip's clause-22 PHY
(role 壬; PROFILE.md §3.6). cocotb 2.0 coroutine on test/host/tb_host.v (unchanged), pad_mode 0.

spec_ref: DP83848C SNLS266E §6.4.3.2 Table 6-4 (frame: 32 preamble ones, ST 01, op 10 read / 01 write, PHYAD,
REGAD, TA: on a read the STA drives neither TA bit, on a write it drives 10; idle = released, pulled up), T2.3.2 /
T2.3.3 (setup and hold 10 ns: the STA changes MDIO at MDC falls, half a period from each rise); IEEE 802.3
interpretation 2-07/02 (MDC may be held low for any time: the row's :pK=NS pauses).

Pads: MDC = ui_in[0] (tb_host h_lo[0]); MDIO = uio[2], push-pull pad model (od_mask bit 2 = 0, dflt bit 2 = 1 = the
pull-up level); the STA drives through ext_en[2] / ext_val_r[2] and releases (ext_en[2] = 0) at the fall after
REGAD's last bit on a read or an invalid frame, at the fall after the last data bit on a write. It never reads the
chip to decide anything; it samples MDIO (tb_host.i2c_scl = uio_in[2], the line the chip sees) at each rise for the
record only."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mdio_spec as sp  # noqa: E402

MDIO_J = 2


class MdioSta:
    def __init__(self, dut, row):
        self.dut, self.row = dut, row
        self.sent, self.done, self.err = [], False, None
        self.half = row["mdc_ns"] // 2

    def mdc(self, v):
        self.dut.h_lo.value = 1 if v else 0

    def drive(self, v):
        if v is None:
            self.dut.ext_en.value = 0
            self.dut.ext_val_r.value = 0
        else:
            self.dut.ext_val_r.value = (1 << MDIO_J) if v else 0
            self.dut.ext_en.value = 1 << MDIO_J

    async def frame(self, fr):
        from cocotb.triggers import ReadOnly, Timer
        from hostdrv import now_ps
        bits = sp.frame_bits(fr)
        rec = {"kind": fr["kind"], "pa": fr["pa"], "ra": fr["ra"], "data": fr["data"], "t_ns": now_ps() // 1000,
               "line": []}
        self.drive(bits[0])
        await Timer(self.half, "ns")
        for k in range(sp.NBITS):
            self.mdc(1)
            await ReadOnly()
            s = str(self.dut.i2c_scl.value)
            rec["line"].append(int(s) if s in ("0", "1") else s)
            await Timer(self.half, "ns")
            self.mdc(0)
            if k + 1 < sp.NBITS:
                self.drive(bits[k + 1])
                await Timer(fr["pauses"].get(k + 1, self.half), "ns")
        self.drive(None)
        if fr["kind"] == "rd":
            v = 0
            for b in rec["line"][sp.R_D15 - 1:sp.R_D0]:
                v = (v << 1) | (b if b in (0, 1) else 1)
            rec["read"] = v
        self.sent.append(rec)

    async def run(self, origin_ps, start_ps):
        from cocotb.triggers import Timer
        from hostdrv import now_ps, timer_ps
        try:
            dt = origin_ps + start_ps - now_ps()
            if dt > 0:
                await timer_ps(dt)
            for fr in self.row["frames"]:
                if fr["kind"] == "idle":
                    await Timer(fr["ns"], "ns")
                    continue
                await self.frame(fr)
                await Timer(sp.GAP, "ns")
            self.done = True
        except Exception as e:  # noqa: BLE001 - recorded; rc of the judge reads it
            import traceback
            self.err = f"{type(e).__name__}: {e} | {traceback.format_exc()[-600:]}"
        return True

    def report(self):
        return {"done": self.done, "error": self.err, "sent": self.sent}
