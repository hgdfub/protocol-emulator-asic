#!/usr/bin/env python3
"""W11-J SMBus+PEC peer: the SMBus controller (master) the bench runs against the chip (role 寅; PROFILE.md §7).

spec_ref: SMBus 3.3.1 §6.5.4 Fig. 25-28 (Write Byte/Word with and without PEC), §6.5.5 Fig. 29-32 (Read Byte/Word),
§6.5.3 Fig. 23/24 (Receive Byte), PROFILE r2 §3.2 (write address after Sr),
§6.4 (PEC: smbus_spec.crc8), §5.2 L1546-1549 (the controller generates STOP after a NACK).

Base: Table10I2cMaster (probe/judges/i2c-defect/table10_master.py, unchanged; ledger table10-i2c-master,
author-check): explicit UM10204 Table 10 Standard-mode times (all inside SMBus Table 2, 100 kHz class) and SDA
sampled only after SCL is really high. Not the stock cocotbext-i2c I2cMaster (vendored, 3P): its defects D1 (SDA read
before SCL is high, wrong with a stretching target) and D2 (SCL at speed/2) are in test/ledger.yaml and
docs/plans/2026-09-29-p0-4-i2c-defect-receipt.md. This file adds only the SMBus messages on top (the bytes from
smbus_spec.messages: the row's PEC XOR and the A/B switch B = PEC bit 0 flipped are already in them) and a record.

Pads (tb_host pad_mode 0, test/host/tb_host.v unchanged): the open-drain lines uio[2] = SMBCLK and uio[3] = SMBDAT
are pulled by peer_pull_r[2], [3] (PadShim: the OR of every bench source's pulls); the lines read are tb_host.i2c_scl
and i2c_sda (= uio_in[2], [3], the wired-AND with the chip's pulls).

RefTarget (bench calibration only, --ref-target rows): a target on the bench side that plays smbus_spec.expect's
SMBDAT pulls clock by clock, 1,000 ns after each SCL fall; it lets the bench and sigrok see whole messages while the
chip stays silent. On an A/B row it plays the A twin's answers in both runs (it ACKs the PEC also in B), so that the
two runs' bus levels differ by the declared bit only (abdiff.py --silent-chip, the bench's stimulus check).
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import smbus_spec as sp  # noqa: E402


class PadShim:
    """peer_pull_r[j] = OR over the sources' pulls of pad j (1 = pull low)"""

    def __init__(self, dut):
        self.dut, self.pulls = dut, {}

    def set(self, src, j, pull):
        self.pulls[(src, j)] = 1 if pull else 0
        v = 0
        for (_, jj), p in self.pulls.items():
            v |= p << jj
        self.dut.peer_pull_r.value = v


class Line:
    """what Table10I2cMaster uses as sda_o / scl_o: value 1 releases, 0 pulls"""

    def __init__(self, shim, src, j):
        self.shim, self.src, self.j = shim, src, j

    def setimmediatevalue(self, v):
        self.shim.set(self.src, self.j, not v)

    @property
    def value(self):
        return 0 if self.shim.pulls.get((self.src, self.j)) else 1

    @value.setter
    def value(self, v):
        self.shim.set(self.src, self.j, not v)


def make_master(dut, shim):
    from table10_master import Table10I2cMaster

    class SmbusMaster(Table10I2cMaster):
        def __init__(self):
            super().__init__(dut.i2c_sda, Line(shim, "master", 3), dut.i2c_scl, Line(shim, "master", 2), "Sm")
            self.records, self.done, self.err = [], False, None
            self.planned = []

        async def message(self, m):
            from hostdrv import now_ps
            rec = {"kind": m["kind"], "addr": m["addr"], "t_start_ps": now_ps(), "acks": [], "read": [],
                   "stopped_after_nack": False}
            self.records.append(rec)
            segs = m["segs"]                                  # smbus_spec.messages: per START / Sr
            for j, sg in enumerate(segs):
                await self.send_start()                       # START, or a repeated START when the bus is active
                for b in sg["send"]:
                    nack = await self.send_byte(b)
                    rec["acks"].append(not nack)
                    if nack:
                        rec["stopped_after_nack"] = True
                        await self.send_stop()
                        return
                n = sg["read"]
                for k in range(n):
                    last = j == len(segs) - 1 and k == n - 1
                    rec["read"].append(await self.recv_byte(last))   # ACK all but the message's last byte, NACK it
            await self.send_stop()
            rec["t_stop_ps"] = now_ps()

        async def run(self, origin_ps, start_ps, row):
            from cocotb.triggers import Timer
            from hostdrv import now_ps, timer_ps
            msgs = sp.messages(row)
            self.planned = [m["master"] for m in msgs]
            try:
                dt = origin_ps + start_ps - now_ps()
                if dt > 0:
                    await timer_ps(dt)
                k = 0
                for x in row["txns"]:
                    if x["kind"] == "idle":
                        await Timer(x["ns"], "ns")
                        continue
                    await self.message(msgs[k])
                    k += 1
                self.done = True
            except Exception as e:  # noqa: BLE001 - recorded; rc of the judge reads it
                self.err = f"{type(e).__name__}: {e}"
            return True

        def report(self):
            return {"done": self.done, "error": self.err, "plan": self.planned,
                    "records": self.records}

    return SmbusMaster()


class RefTarget:
    """bench-side ideal target for the bench calibration (see the module doc)"""

    DELAY_PS = 1_000_000

    def __init__(self, dut, shim, row):
        self.dut, self.shim = dut, shim
        self.exp = sp.expect(dict(row, ab="A") if row.get("ab") else row)["msgs"]
        self.msg = -1
        self.seg = 0
        self.clk = 0
        self.gen = 0
        self.events = 0
        self.in_msg = False

    def _want(self):
        if not (0 <= self.msg < len(self.exp)):
            return 0
        segs = self.exp[self.msg]["chip_bits"]
        if self.seg >= len(segs) or self.clk >= len(segs[self.seg]):
            return 0
        return segs[self.seg][self.clk]

    async def _later(self, g, v):
        from hostdrv import timer_ps
        await timer_ps(self.DELAY_PS)
        if g == self.gen:
            self.shim.set("ref", 3, v)

    async def run(self):
        import cocotb
        from cocotb.triggers import First
        d = self.dut
        scl, sda = int(d.i2c_scl.value), int(d.i2c_sda.value)
        while True:
            await First(d.i2c_scl.value_change, d.i2c_sda.value_change)
            nscl, nsda = int(d.i2c_scl.value), int(d.i2c_sda.value)
            self.events += 1
            if nscl != scl:
                if nscl == 0:
                    self.gen += 1
                    cocotb.start_soon(self._later(self.gen, self._want()))
                else:
                    self.clk += 1
            elif nsda != sda and nscl == 1:
                if nsda == 0:
                    if self.in_msg:
                        self.seg += 1                          # repeated START
                    else:
                        self.msg += 1
                        self.seg = 0
                        self.in_msg = True
                    self.clk = 0
                else:
                    self.in_msg = False
                    self.gen += 1
                    self.shim.set("ref", 3, 0)
            scl, sda = nscl, nsda

    def report(self):
        return {"messages_seen": self.msg + 1, "events": self.events}
