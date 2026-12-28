# Author-written patch for the cocotbext-i2c master (W2 WP2 negative control; ledger class
# author-check). The vendored upstream under test/vendor/cocotbext-i2c is left untouched.
#
# Upstream recv_bit (i2c_master.py L120-L134 @ a1a4d5da) reads SDA at L126, before it releases
# SCL at L127 and before any clock stretching by the device has ended. This subclass releases
# SCL first, waits until SCL is really high, then samples SDA; the bit timing is otherwise the
# same as upstream (so SCL still runs at speed/2, defect D2 is not changed here). The only other
# difference from upstream is that send_start() is awaited (upstream L109/L122 omit the await, D3).
from cocotb.triggers import RisingEdge
from cocotbext.i2c import I2cMaster


class PatchedI2cMaster(I2cMaster):
    async def recv_bit(self):
        if not self.bus_active:
            await self.send_start()

        self._set_sda(1)
        await self._half_bit_t
        self._set_scl(1)
        while not int(self.scl.value):
            await RisingEdge(self.scl)
        b = bool(int(self.sda.value))
        await self._bit_t
        self._set_scl(0)
        await self._half_bit_t

        return b
