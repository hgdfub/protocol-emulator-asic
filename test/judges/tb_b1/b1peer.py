"""The SPI master on the pads (docs/plans/w11/judge-b1/PROFILE.md 2.3): cocotbext-spi SpiMaster (pinned 67857d0c,
test/ledger.yaml entry cocotbext-spi, unmodified) inside the cocotb simulation of test/host/tb_host.v.

SCK, MOSI, CS_n are bits 0, 1, 2 of tb_host h_lo (ui_in[4:0], no delay; ui_in[4:3] stay 0) through one shadow word:
each bit object writes the whole word when its bit changes and, for SCK, fires its own value_change trigger (the
master awaits SCK changes only). MISO is a read-only view of uio_in[0] (the pad: the chip's level while its output
is enabled, else tb_host's default 0). The host's reset writes h_lo = 0 while rst_n = 0 (test/host/hostdrv.Host.reset);
restore_idle() puts the shadow back at the next falling clock edge, still in reset (as the SSI bench's
clock_idle_high), so the lines idle from edge 0 on. One write_nowait(mosi, burst=True) per transfer at its time W."""
import types


class _Shadow:
    def __init__(self, dut):
        self.dut, self.v = dut, 0

    def set_bit(self, i, b):
        nv = (self.v & ~(1 << i)) | (int(bool(b)) << i)
        if nv == self.v:
            return False
        self.v = nv
        self.dut.h_lo.value = nv
        return True


class _OutBit:
    def __init__(self, sh, i, name):
        from cocotb.triggers import Event
        self.sh, self.i, self._path, self._ev = sh, i, name, Event()

    @property
    def value(self):
        return (self.sh.v >> self.i) & 1

    @value.setter
    def value(self, b):
        from cocotb.triggers import Event
        if self.sh.set_bit(self.i, b):
            ev, self._ev = self._ev, Event()
            ev.set()

    @property
    def value_change(self):
        return self._ev.wait()


class _InBit:
    """read-only one-bit view of a vector handle (bit i); X or Z raises"""

    def __init__(self, handle, i):
        self.h, self.i, self._path = handle, i, f"{handle._path}[{i}]"

    @property
    def value(self):
        s = str(self.h.value)
        c = s[len(s) - 1 - self.i]
        if c not in "01":
            raise ValueError(f"{self._path} is {c!r} when the master samples it")
        return int(c)


class SpiPeer:
    def __init__(self, dut, mode, sck_hz):
        from cocotbext.spi import SpiBus, SpiConfig, SpiMaster
        self.sh = _Shadow(dut)
        ent = types.SimpleNamespace(sclk=_OutBit(self.sh, 0, "sck"), mosi=_OutBit(self.sh, 1, "mosi"),
                                    cs=_OutBit(self.sh, 2, "cs_n"), miso=_InBit(dut.uio_in, 0))
        bus = SpiBus(ent, sclk_name="sclk", mosi_name="mosi", miso_name="miso", cs_name="cs")
        cp = mode == 3
        cfg = SpiConfig(word_width=8, sclk_freq=sck_hz, cpol=cp, cpha=cp, msb_first=True, frame_spacing_ns=0,
                        data_output_idle=1, cs_active_low=True)
        self.m = SpiMaster(bus, cfg)
        self.idle = self.sh.v
        self.rx, self.writes_ps, self.error, self.done = [], [], None, False

    async def restore_idle(self, dut, state):
        from cocotb.triggers import FallingEdge
        from hostdrv import now_ps
        try:
            while True:
                await dut.h_lo.value_change
                if int(dut.h_lo.value) != self.sh.v:
                    break
            await FallingEdge(dut.clk)
            if str(dut.rst_n.value) != "0":
                raise RuntimeError(f"h_lo changed at {now_ps()} ps outside the reset")
            dut.h_lo.value = self.sh.v
            state["raised_ps"] = now_ps()
        except Exception as e:  # noqa: BLE001 - reported as the run's error
            state["error"] = f"{type(e).__name__}: {e}"

    async def run(self, origin_ps, transfers_ns):
        """transfers_ns: [(W ns after edge 0, [mosi bytes])]; keeps the received bytes per transfer"""
        from hostdrv import now_ps, timer_ps
        try:
            for w, mosi in transfers_ns:
                dt = origin_ps + w * 1000 - now_ps()
                if dt < 0:
                    raise RuntimeError(f"transfer at {w} ns: the write time is {-dt} ps in the past")
                if dt:
                    await timer_ps(dt)
                self.writes_ps.append(now_ps() - origin_ps)
                self.m.write_nowait(list(mosi), burst=True)
                got = []
                while len(got) < len(mosi):
                    got += list(await self.m.read(1))
                self.rx.append(got)
            self.done = True
        except Exception as e:  # noqa: BLE001 - reported by the bench as the run's error
            self.error = f"{type(e).__name__}: {e}"
