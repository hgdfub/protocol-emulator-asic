"""W7-A1 SPI peer of the cocotb host bench (role 乙; docs/plans/w7-a1/README.md §4; WP5b-2 "cocotbext-spi 显式传
cs_name", J2 of docs/plans/2026-09-29-p0-4-judge-deps-receipt.md:27,34): a slave built on cocotbext-spi@67857d0c of
the judge image (SpiBus, SpiConfig, SpiSlaveBase; unmodified). The bus is bound with an explicit cs_name: at that
commit SpiBus(cs_name=None) binds no chip select (spi.py SpiBus.__init__: cs is optional and only bound when named).

Lines (tb_host.v, pad_mode 1, pads of test/proto_model/spicases.py): spi_sclk = uio[3], spi_mosi = uio[1], spi_cs =
uio[0] (the levels at the pads), spi_miso = the slave's drive of uio[2] (the bench's ext_val bit 2).

WordSlave: one CS_n frame of len(miso_words) words of 8 bits, mode 1 (CPOL 0, CPHA 1): SpiSlaveBase._shift sets MISO
bit k at the first SCK edge of bit k and samples MOSI at the second, which is the mode 1 timing; in CPHA 0 the same
routine presents bit k only after the second edge of bit k (no bit before the first edge), so the tests use mode 1.
received collects the MOSI words; errors collects any frame error (raised by the library or by the checks here)."""
from cocotb.triggers import First
from cocotbext.spi import SpiBus, SpiConfig
from cocotbext.spi.spi import SpiSlaveBase

MODE = 1
CONFIG = dict(word_width=8, sclk_freq=None, cpol=False, cpha=True, msb_first=True, cs_active_low=True,
              data_output_idle=1)


class WordSlave(SpiSlaveBase):
    def __init__(self, bus, config, miso_words):
        self._config = config
        self.miso_words = list(miso_words)
        self.received = []
        self.frames = 0
        self.errors = []
        super().__init__(bus)

    async def _transaction(self, frame_start, frame_end):
        await frame_start
        self.idle.clear()
        try:
            if int(self._sclk.value) != int(self._config.cpol):
                raise ValueError("SCK not at CPOL at the CS_n fall")
            for w in self.miso_words:
                self.received.append(int(await self._shift(self._config.word_width, tx_word=w)))
            if await First(frame_end, self._sclk.value_change) != frame_end:
                raise ValueError(f"more than {len(self.miso_words)} words clocked in one frame")
        except Exception as e:  # noqa: BLE001 - recorded and checked by the test (a1.t_rx_spi), never dropped
            self.errors.append(f"{type(e).__name__}: {e}")
            await frame_end
        self.frames += 1
        self.idle.set()


def make_bus(dut, cs_name):
    kw = {} if cs_name is None else {"cs_name": cs_name}
    return SpiBus.from_prefix(dut, "spi", **kw)


async def start(dut, miso_words, cs_name):
    bus = make_bus(dut, cs_name)
    return WordSlave(bus, SpiConfig(**CONFIG), miso_words)


async def bus_has_cs(dut, cs_name):
    return getattr(make_bus(dut, cs_name), "cs", None) is not None
