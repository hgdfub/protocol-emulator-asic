# Author-written I2C master with UM10204 Rev. 6 Table 10-legal timing for Standard mode (100 kHz) and Fast mode
# (400 kHz) (W3 plan W3-T10; A1 decision B(b) = EX1 F1 (b); ledger class author-check). It replaces the symmetric
# timing of PatchedI2cMaster (which inherits upstream's speed/2 clock, defect D2, and violates Table 10 at both
# rates) by explicit times, and keeps the D1 fix: SDA is sampled only after SCL is really high, so a device that
# stretches SCL and sets SDA late in the stretch is read correctly. The vendored upstream is not changed.
#
# Every time below is at or above its Table 10 minimum (test t14 checks it against test/judges/i2c_timing.LIMITS):
#   low/high: SCL low and high time (their sum is the nominal period, 2.5 us / 10 us);
#   hd_sta, su_sta, su_sto, buf: START hold, repeated-START set-up, STOP set-up, bus free time;
#   hd_dat: the master changes SDA this long after each SCL fall (data hold; also its data-valid time tVD;DAT,
#           at most 0.9 / 3.45 us), leaving low - hd_dat of data set-up before the SCL rise.
# A device that stretches SCL lengthens the low phase; tHIGH is then counted from the observed rise.
from cocotb.triggers import RisingEdge, Timer
from cocotb.utils import get_sim_time
from cocotbext.i2c import I2cMaster

NOMINAL = {"Sm": 100e3, "Fm": 400e3}
TIMING = {  # ns
    "Sm": dict(low=5300, high=4700, hd_sta=4500, su_sta=5000, su_sto=4500, buf=5000, hd_dat=500),
    "Fm": dict(low=1600, high=900, hd_sta=700, su_sta=700, su_sto=700, buf=1500, hd_dat=300),
}


class Table10I2cMaster(I2cMaster):
    def __init__(self, sda, sda_o, scl, scl_o, mode):
        if mode not in TIMING:
            raise ValueError(f"mode must be Sm or Fm (got {mode!r})")
        super().__init__(sda, sda_o, scl, scl_o, NOMINAL[mode])
        self.mode, self.t = mode, TIMING[mode]
        self._stop_ns = None

    async def _wait(self, ns):
        await Timer(ns, "ns")

    async def _scl_high(self):
        """Release SCL and return once it is really high (a device may stretch it)."""
        self._set_scl(1)
        while not int(self.scl.value):
            await RisingEdge(self.scl)

    async def _low_phase(self, sda):
        """From an SCL fall: change SDA after hd_dat, keep it for the rest of the low time, then release SCL."""
        await self._wait(self.t["hd_dat"])
        self._set_sda(sda)
        await self._wait(self.t["low"] - self.t["hd_dat"])
        await self._scl_high()

    async def send_start(self):
        if self.bus_active:  # repeated START: from an SCL fall, SDA high through an SCL high phase, then fall
            await self._low_phase(1)
            await self._wait(self.t["su_sta"])
        else:
            if self._stop_ns is not None:
                gap = get_sim_time("ns") - self._stop_ns
                if gap < self.t["buf"]:
                    await self._wait(int(self.t["buf"] - gap) + 1)
            self._set_sda(1)
            self._set_scl(1)
        self._set_sda(0)
        await self._wait(self.t["hd_sta"])
        self._set_scl(0)
        self.bus_active = True

    async def send_stop(self):
        if not self.bus_active:
            return
        await self._low_phase(0)
        await self._wait(self.t["su_sto"])
        self._set_sda(1)
        self._stop_ns = get_sim_time("ns")
        self.bus_active = False

    async def send_bit(self, b):
        if not self.bus_active:
            await self.send_start()
        await self._low_phase(1 if b else 0)
        await self._wait(self.t["high"])
        self._set_scl(0)

    async def recv_bit(self):
        if not self.bus_active:
            await self.send_start()
        await self._low_phase(1)
        b = bool(int(self.sda.value))  # sampled after SCL is really high (D1 fix)
        await self._wait(self.t["high"])
        self._set_scl(0)
        return b
