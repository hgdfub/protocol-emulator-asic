"""W7-A1 pad monitor of the cocotb host bench (role 乙; docs/plans/w7-a1/README.md §4; K3-16 = WP5b-2 "开漏断言不设
RESOLVE_X", w3-closeout:34; design v1 appendix B "开漏推高": a testbench asserts !(od && oe && out)).

The monitor watches the uio pads of tb_host.v on every value change of uio_oe, uio_out, uio_in (the level the chip
sees) and uio_ext (the outer level), after ReadOnly, and records an error for:
  - X or Z on uio_oe, uio_out, uio_in or uio_ext of an open-drain pad (od_mask bit set): never resolved to 0 or 1;
  - contention on an open-drain pad: uio_oe = 1 and uio_out = 1 (the chip drives 1 push-pull on a wired-AND line);
  - contention on a push-pull pad the bench drives (ext_en bit set): uio_oe = 1 at the same time.
It reads bit characters of the LogicArray string; it never converts a value with X to an integer, and the run
refuses COCOTB_RESOLVE_X in the environment (check_env). Every wait is a value change: no polling loop; the task ends
with the cocotb test."""
import os

from cocotb.triggers import First, ReadOnly


class PadError(Exception):
    pass


def check_env():
    """the monitor's premise: X is never resolved (cocotb's COCOTB_RESOLVE_X, or the 1.x RESOLVE_X spelling)"""
    for k in ("COCOTB_RESOLVE_X", "RESOLVE_X"):
        if os.environ.get(k) is not None:
            raise PadError(f"{k}={os.environ[k]!r} is set: an X on a pad would be resolved, not reported")


def bits(v, width=8):
    """the bit characters of a LogicArray / handle value, index 0 = bit 0 ('0', '1', 'x', 'z', ...)"""
    s = str(v).lower()
    if len(s) != width:
        raise PadError(f"value {s!r} is not {width} bits")
    return s[::-1]


class PadMonitor:
    def __init__(self, dut, od_mask, pp_mask=0, name="pads"):
        check_env()
        self.dut, self.od, self.pp, self.name = dut, od_mask, pp_mask, name
        self.errors = []
        self.checks = 0

    def check_now(self, t_ps):
        d = self.dut
        oe, out, lvl, ext = (bits(x.value) for x in (d.uio_oe, d.uio_out, d.uio_in, d.uio_ext))
        self.checks += 1
        for j in range(8):
            if self.od >> j & 1:
                for nm, b in (("uio_oe", oe[j]), ("uio_out", out[j]), ("uio_in", lvl[j]), ("uio_ext", ext[j])):
                    if b not in "01":
                        self.errors.append(f"t={t_ps}ps {nm}[{j}]={b!r} on open-drain pad uio[{j}] (X/Z is an error)")
                if oe[j] == "1" and out[j] == "1":
                    self.errors.append(f"t={t_ps}ps contention: the chip drives 1 push-pull on open-drain pad uio[{j}]")
            elif self.pp >> j & 1 and oe[j] == "1":
                self.errors.append(f"t={t_ps}ps contention: chip and bench both drive push-pull pad uio[{j}]")
        del self.errors[64:]

    async def run(self, now_ps):
        d = self.dut
        await ReadOnly()
        self.check_now(now_ps())
        while True:
            await First(d.uio_oe.value_change, d.uio_out.value_change, d.uio_in.value_change, d.uio_ext.value_change)
            await ReadOnly()
            self.check_now(now_ps())

    def verdict(self):
        return (f"PADMON {self.name} od_mask=0x{self.od:02X} pp_mask=0x{self.pp:02X} checks={self.checks} "
                f"errors={len(self.errors)}" + (f" first={self.errors[0]}" if self.errors else ""))
