"""The SSI master on the pads (docs/plans/w11/judge-ssi/PROFILE.md §3): cocotbext-spi SpiMaster (pinned 67857d0c,
test/ledger.yaml entry cocotbext-spi, unmodified) inside the cocotb simulation of test/host/tb_host.v.

SpiConfig: word_width 25, sclk_freq 500 kHz, cpol 1, cpha 0, msb_first, frame_spacing_ns 0; no chip select
(SpiBus cs_name None: the master has no CS line). SCLK = tb_host h_lo (ui_in[4:0]; the master writes 0 or 1, so
ui_in[4:1] stay 0); MISO = a one-bit view of uo_out[4]; MOSI = an object wired to nothing. At the pinned commit a
CPOL 1 / CPHA 0 word starts one period after write_nowait(), falls first, has 25 falls and 25 rises at 50 % duty and
its last rise T/2 after its last fall (SpiMaster._run, _SpiClock._run): the SSI frame of PROFILE P6. The master
samples MISO at every falling edge; the 25 samples of a frame are its rx word, expected (1 << 24) | p_j.
Schedule: frame j's write_nowait at F1_j - T (F1_j from ssirows.frames, ns after edge 0). The A/B perturbation is
the row: SSI-AB-B is SSI-AB-A with first_ns + T (abdiff.declared_shift checks that nothing else differs)."""
import types

T_NS = 2000


class _Bit:
    """read-only one-bit view of a vector handle (bit i, LSB = 0); X or Z raises"""

    def __init__(self, handle, i):
        self.h, self.i, self._path = handle, i, f"{handle._path}[{i}]"

    @property
    def value(self):
        s = str(self.h.value)
        c = s[len(s) - 1 - self.i]
        if c not in "01":
            raise ValueError(f"{self._path} is {c!r} when the master samples it")
        return int(c)


class _Nowhere:
    """MOSI: SSI has no data line from the master; the master's writes go nowhere"""
    _path = "mosi_unconnected"

    def __init__(self):
        self.value = 1


class SsiMaster:
    def __init__(self, dut, data_bit=4):
        from cocotbext.spi import SpiBus, SpiConfig, SpiMaster
        ent = types.SimpleNamespace(sclk=dut.h_lo, mosi=_Nowhere(), miso=_Bit(dut.uo_out, data_bit))
        bus = SpiBus(ent, sclk_name="sclk", mosi_name="mosi", miso_name="miso", cs_name=None)
        cfg = SpiConfig(word_width=25, sclk_freq=500e3, cpol=True, cpha=False, msb_first=True, frame_spacing_ns=0,
                        data_output_idle=1)
        self.m = SpiMaster(bus, cfg)
        self.rx, self.writes_ps, self.error, self.done = [], [], None, False

    async def run(self, origin_ps, f1_ns):
        """write one 25-bit word at F1 - T for every frame start F1 (ns after edge 0); keep each rx word"""
        from hostdrv import now_ps, timer_ps
        try:
            for f1 in f1_ns:
                dt = origin_ps + (f1 - T_NS) * 1000 - now_ps()
                if dt < 0:
                    raise RuntimeError(f"frame at F1 {f1} ns: the write time is {-dt} ps in the past")
                if dt:
                    await timer_ps(dt)
                self.writes_ps.append(now_ps() - origin_ps)
                self.m.write_nowait([0])
                w = await self.m.read(1)
                self.rx.append(int(w[0]))
            self.done = True
        except Exception as e:  # noqa: BLE001 - reported by the bench as the run's error
            self.error = f"{type(e).__name__}: {e}"
