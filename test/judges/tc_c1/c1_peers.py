#!/usr/bin/env python3
"""W11 tier-C judge c1 (role 辛): the bench's peers (cocotb), blind to the firmware.

- LinMaster: the LIN master task of PROFILE §L3 (lin_spec.schedule): breaks, sync, PIDs and the master's own
  responses at fixed times; the switches of the row (parity error p:, fake break fb:, bad sync bs:, rate --mdev,
  header --brk/--del/--ibs) are in the schedule. For col: frames it watches the bus for the chip's start bits and pulls
  the bus dominant over 1/16..15/16 of bit K of byte J (timed from that byte's start-bit fall at the nominal T), the
  only time it reacts to the chip (a collision of another node, LIN L1812-1814).
- OwMaster: the 1-Wire master of PROFILE §W3 (ow_spec.schedule): reset pulses and slots at fixed times; it never
  reads the chip to decide (GD-FROZEN §3.1).
Both pull through tb_host's peer_pull_r (bit j = 1 pulls pad uio[j] low; od_mask bit j = 1). All times are integer ns
from edge 0 (gcrtl.Origin), as the judge reads them."""
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import lin_spec as ls  # noqa: E402
import ow_spec as osp  # noqa: E402


class Shim:
    """peer_pull_r bit j (the other bits kept)"""

    def __init__(self, dut, j):
        self.dut, self.j, self.v = dut, j, 0

    def set(self, pull):
        self.v = 1 if pull else 0
        cur = self.dut.peer_pull_r.value
        try:
            cur = int(cur)
        except ValueError:
            cur = 0
        self.dut.peer_pull_r.value = (cur & ~(1 << self.j)) | (self.v << self.j)


class _Base:
    def __init__(self, dut, row, j):
        self.dut, self.row, self.j = dut, row, j
        self.shim = Shim(dut, j)
        self.done, self.err, self.origin_ps = False, None, None

    async def until(self, t_ns):
        from hostdrv import now_ps, timer_ps
        dt = self.origin_ps + int(t_ns) * 1000 - now_ps()
        if dt < 0:
            raise RuntimeError(f"peer late by {-dt} ps for t={t_ns} ns")
        if dt:
            await timer_ps(dt)

    def now_ns(self):
        from hostdrv import now_ps
        return (now_ps() - self.origin_ps) // 1000

    def bus(self):
        s = str(self.dut.uio_in.value)
        b = s[len(s) - 1 - self.j] if len(s) > self.j else "x"
        return int(b) if b in "01" else None


class LinMaster(_Base):
    def __init__(self, dut, row, j=0):
        super().__init__(dut, row, j)
        self.planned = [f["tok"] for f in row["frames"]]
        self.col, self.notes = [], []

    async def run(self, origin_ps, start_ps):
        self.origin_ps = origin_ps
        try:
            t0 = start_ps // 1000
            if start_ps % 1000:
                raise RuntimeError(f"start {start_ps} ps is not a whole ns")
            slots, end = ls.schedule(self.row, t0)
            exp = ls.expect(self.row)
            for i, s in enumerate(slots):
                for t, p in s["edges"]:
                    await self.until(t)
                    self.shim.set(p)
                if exp["col"][i] is not None:
                    await self.collide(i, s, exp["col"][i])
            await self.until(end)
            self.done = True
        except Exception as e:  # noqa: BLE001 - recorded; the judge's rc column reads it
            self.err = f"{type(e).__name__}: {e}"
        return True

    async def wait_fall(self, t_min, deadline):
        """the time (ns) of the first bus fall at or after t_min, None if none before deadline"""
        from cocotb.triggers import First, ReadOnly
        from hostdrv import timer_ps
        await self.until(t_min)
        await ReadOnly()
        prev = self.bus()
        while True:
            now = self.now_ns()
            if now >= deadline:
                return None
            await First(self.dut.uio_in.value_change, timer_ps((deadline - now) * 1000))
            await ReadOnly()
            b = self.bus()
            if prev == 1 and b == 0:
                return self.now_ns()
            prev = b

    async def collide(self, i, s, colp):
        from cocotb.triggers import Timer
        j_byte, k = colp
        T = ls.T_ns(self.row["baud"])
        deadline = s["next"] - 2 * round(T)
        t_min, start = s["pid_end"], None
        for _ in range(j_byte + 1):
            start = await self.wait_fall(t_min, deadline)
            if start is None:
                self.notes.append(f"slot {i}: no chip start bit for byte {j_byte}: no collision pull")
                return
            t_min = math.ceil(start + 9.5 * T)
        on = round(start + (k + 1) * T + T / 16)
        off = round(start + (k + 1) * T + 15 * T / 16)
        await Timer(1, "ps")                              # leave the read-only phase
        await self.until(on)
        self.shim.set(1)
        await self.until(off)
        self.shim.set(0)
        self.col.append([i, on, off])

    def report(self):
        return {"done": self.done, "error": self.err, "plan": self.planned, "col": self.col, "notes": self.notes}


class OwMaster(_Base):
    def __init__(self, dut, row, j=1):
        super().__init__(dut, row, j)
        self.planned = list(row["toks"])

    async def run(self, origin_ps, start_ps):
        self.origin_ps = origin_ps
        try:
            if start_ps % 1000:
                raise RuntimeError(f"start {start_ps} ps is not a whole ns")
            slots, end = osp.schedule(self.row, start_ps // 1000)
            for s in slots:
                await self.until(s["t_fall"])
                self.shim.set(1)
                await self.until(s["t_rise"])
                self.shim.set(0)
            await self.until(end)
            self.done = True
        except Exception as e:  # noqa: BLE001 - recorded; the judge's rc column reads it
            self.err = f"{type(e).__name__}: {e}"
        return True

    def report(self):
        return {"done": self.done, "error": self.err, "plan": self.planned}
