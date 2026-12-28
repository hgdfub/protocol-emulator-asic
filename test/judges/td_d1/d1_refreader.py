#!/usr/bin/env python3
"""W11-JUDGE-D1 bench peers (docs/plans/w11/judge-d1/PROFILE.md 1.5, section 4). cocotb 2.0 coroutines on
test/host/tb_host.v (unchanged), pad_mode 0.

The tag side of both protocols is passive: nothing answers the chip. RunEnd is the bench's clock of a row: done at
the end of the run (d1util.timeline: the last command's planned end + TAIL periods after peer time 0). The pad itself
is recorded by d1mon.Live in the bench's pin log loop.

RefReader (bench step hostcal; the chip runs the silent stub): the ideal reader of d1_synth (written from PROFILE
1.2-3.3) drives the row's gated carrier on ui_in[0] (tb_host h_lo[0], 0 from time 0), where the bench monitor then
listens; row option --bad NAME makes it misbehave (d1_synth.bad). Its first edge is PHASE_NS (7 ns) after the planned
time, so that its edges do not fall on the chip's clock edges; behind its script the carrier runs on to the end of
the simulation, as a reader's field does."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import d1util as du  # noqa: E402
import d1_synth as sy  # noqa: E402

PHASE_NS = 7


class RunEnd:
    def __init__(self, sp, row):
        self.sp, self.row = sp, row
        self.done, self.err, self.t_peer0, self.ended_early = False, None, None, None
        self.run_end_ns = sp.timeline(row)["run_end"] * row["per"] * du.CLK_NS

    def end(self, why):
        """the bench ends the run before its planned end (PROFILE 1.5: no field at the first push time)"""
        self.ended_early = why
        self.done = True

    async def run(self, origin_ps, start_ps):
        from hostdrv import now_ps, timer_ps
        try:
            dt = origin_ps + start_ps - now_ps()
            if dt > 0:
                await timer_ps(dt)
            self.t_peer0 = (now_ps() - origin_ps) // 1000
            await timer_ps(self.run_end_ns * 1000)
            self.done = True
        except Exception as e:  # noqa: BLE001 - recorded; rc of the judge reads it
            import traceback
            self.err = f"{type(e).__name__}: {e} | {traceback.format_exc()[-600:]}"
        return True

    def report(self):
        return {"done": self.done, "error": self.err, "t_peer0_ns": self.t_peer0, "run_end_ns": self.run_end_ns,
                "ended_early": self.ended_early}


class RefReader:
    def __init__(self, dut, proto, row):
        self.dut, self.proto, self.row = dut, proto, row
        self.done, self.err, self.edges, self.t_first = False, None, 0, None
        fault = sy.bad(proto, row, row["bad"]) if row["bad"] else None
        self.ch, self.end_ns, self.cont = sy.edges(proto, row, fault)
        self.T = (fault or {}).get("T", row["per"] * du.CLK_NS)

    def pad(self, v):
        self.dut.h_lo.value = 1 if v else 0

    async def run(self, origin_ps, start_ps):
        from cocotb.triggers import Timer
        from hostdrv import now_ps, timer_ps
        try:
            t0 = origin_ps + start_ps + PHASE_NS * 1000
            for t, v in self.ch:
                dt = t0 + t * 1000 - now_ps()
                if dt > 0:
                    await timer_ps(dt)
                if self.t_first is None:
                    self.t_first = (now_ps() - origin_ps) // 1000
                self.pad(v)
                self.edges += 1
            self.done = True
            if self.cont:                         # the field stays on: the carrier runs to the end of the simulation
                await timer_ps(t0 + (self.ch[-1][0] + self.T // 2) * 1000 - now_ps())
                while True:
                    self.pad(1)
                    await Timer(self.T // 2, "ns")
                    self.pad(0)
                    await Timer(self.T // 2, "ns")
        except Exception as e:  # noqa: BLE001
            import traceback
            self.err = f"{type(e).__name__}: {e} | {traceback.format_exc()[-600:]}"
        return True

    def report(self):
        return {"done": self.done, "error": self.err, "edges": self.edges, "t_first_ns": self.t_first,
                "bad": self.row["bad"], "script_end_ns": self.end_ns}
