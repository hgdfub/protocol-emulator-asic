"""W7-A1 I2C peer of the cocotb host bench (role 乙; docs/plans/w7-a1/README.md §4; WP5b-2 "cocotbext-i2c 存储器从机的
延展子类", w3-progress:58): StretchingI2cMemory, a subclass of cocotbext-i2c's I2cMemory (vendored, test/vendor/
cocotbext-i2c, unmodified) that stretches the clock: I2cDevice._run holds SCL low (scl_o = 0) around every
handle_write and handle_read (vendored i2c_device.py, the "_set_scl(0) ... _set_scl(1)" pairs), so a handler that
waits stretch_ns holds SCL low for at least stretch_ns after the ACK clock of each written data byte and before each
read byte. The bench lines (tb_host.v, pad_mode 2): i2c_scl / i2c_sda = the wired-AND levels the chip also sees;
i2c_scl_o / i2c_sda_o = this peer's drives (0 pulls low). An SCL-low watcher records every low interval so a test can
check that the stretch happened (and its red case, stretch 0, that it did not)."""
import cocotb
from cocotb.triggers import FallingEdge, RisingEdge, Timer
from cocotbext.i2c import I2cMemory

try:
    from cocotb.simtime import get_sim_time
except ImportError:  # pragma: no cover
    from cocotb.utils import get_sim_time


def _now_ns():
    try:
        return get_sim_time(unit="ns")
    except TypeError:  # pragma: no cover
        return get_sim_time(units="ns")


class StretchingI2cMemory(I2cMemory):
    def __init__(self, *args, stretch_ns=0, **kwargs):
        self.stretch_ns = stretch_ns
        self.stretches = 0
        super().__init__(*args, **kwargs)

    async def _stretch(self):
        if self.stretch_ns > 0:
            self.stretches += 1
            await Timer(self.stretch_ns, "ns")

    async def handle_write(self, data):
        await self._stretch()
        await super().handle_write(data)

    async def handle_read(self):
        # The vendored I2cDevice._run calls handle_read for the second and later read bytes at the RISING edge of the
        # ACK clock (its _recv_bit returns there), then releases SCL and _send_bit reads scl in the same delta: after a
        # stretch the line still reads 0 there, so the library put bit 7 on SDA during the ACK clock's high phase and
        # every read bit one clock early (run w7a1-red1: 0x5A read as 0xB5). So, when called with SCL high (the
        # library's own pull not yet seen), release SCL after the stretch and return only once the line is high again:
        # _send_bit then waits for the ACK clock's fall, as without a stretch. Called with SCL low (after the address
        # ACK), nothing changes.
        called_high = int(self.scl.value) == 1
        await self._stretch()
        if called_high and self.stretch_ns > 0:
            self._set_scl(1)
            await RisingEdge(self.scl)
        return await super().handle_read()


class Peer:
    def __init__(self, dut, addr, stretch_ns):
        self.dut = dut
        self.mem = StretchingI2cMemory(sda=dut.i2c_sda, sda_o=dut.i2c_sda_o, scl=dut.i2c_scl, scl_o=dut.i2c_scl_o,
                                       addr=addr, size=256, stretch_ns=stretch_ns)
        self.lows = []                       # (fall ns, rise ns) of every SCL low interval
        self._task = cocotb.start_soon(self._watch())

    async def _watch(self):
        while True:
            await FallingEdge(self.dut.i2c_scl)
            t0 = _now_ns()
            await RisingEdge(self.dut.i2c_scl)
            self.lows.append((t0, _now_ns()))

    def max_scl_low_ns(self):
        return max((b - a for a, b in self.lows), default=None)

    def mem_bytes(self, a, n):
        return bytes(self.mem.read_mem(a, n))


async def start(dut, addr, stretch_ns):
    return Peer(dut, addr, stretch_ns)
