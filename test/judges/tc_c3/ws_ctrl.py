#!/usr/bin/env python3
"""W11-JUDGE-C3 WS2812 peer: the controller the bench runs against the chip's forwarding pixel
(docs/plans/w11/judge-c3/PROFILE.md 3.6). cocotb 2.0 coroutine on test/host/tb_host.v (unchanged), pad_mode 0.

spec_ref: Worldsemi WS2812B data sheet (docs/plans/w11/judge-c3/raw/ws2812b-excerpt.txt): a bit is a high of T0H or
T1H and a low of T0L or T1L (L80-L84), 24 bits per pixel in the order G7..G0 R7..R0 B7..B0 (L113-L114), a low above
50 us resets (L85; the rows use 300 us, also a reset under the V5 sheet, raw/ws2812b-v5-excerpt.txt L35, L89).

Pad: DIN = ui_in[0] (tb_host h_lo[0], 0 from time 0). Open loop: the controller never reads the chip. Its first rise
is ws_spec.PHASE_NS (7 ns) after peer time 0, so that DIN edges do not fall on the chip's clock edges in the rows
whose times are multiples of 25 ns. Its own output is checked in every run (ws_bus harness, ws_judge rc)."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ws_spec as ws  # noqa: E402


class WsCtrl:
    def __init__(self, dut, row):
        self.dut, self.row = dut, row
        self.done, self.err, self.bits, self.t_first = False, None, 0, None

    def din(self, v):
        self.dut.h_lo.value = 1 if v else 0

    async def run(self, origin_ps, start_ps):
        from cocotb.triggers import Timer
        from hostdrv import now_ps, timer_ps
        try:
            dt = origin_ps + start_ps + ws.PHASE_NS * 1000 - now_ps()
            if dt > 0:
                await timer_ps(dt)
            self.t_first = (now_ps() - origin_ps) // 1000
            t0h, t0l, t1h, t1l = self.row["t"]
            frames = self.row["frames"]
            for fi, f in enumerate(frames):
                for j, b in enumerate(f["bits"]):
                    self.din(1)
                    await Timer(t1h if b else t0h, "ns")
                    self.din(0)
                    self.bits += 1
                    if j < len(f["bits"]) - 1:
                        await Timer(t1l if b else t0l, "ns")
                await Timer((self.row["gap_us"] if fi < len(frames) - 1 else ws.DONE_US) * 1000, "ns")
            self.done = True
        except Exception as e:  # noqa: BLE001 - recorded; rc of the judge reads it
            import traceback
            self.err = f"{type(e).__name__}: {e} | {traceback.format_exc()[-600:]}"
        return True

    def report(self):
        return {"done": self.done, "error": self.err, "bits": self.bits, "t_first_ns": self.t_first}
