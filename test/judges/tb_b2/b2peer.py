"""Peers of the tier-B B2 benches (docs/plans/w11/judge-b2/PROFILE.md §0.1-§0.3, §2-§5), cocotb side.

Driver: the receive-side peer: plays the row's stimulus (b2rows.stimulus: changes of ui_in[0..1] at S + t, snapped to
S + 25 k + 10 ns, built from the spec timings of PROFILE §2-§5, the bad cases included as row events) on tb_host.h_lo,
each change at an absolute time (edge 0 + S + t, whole ns); a change it cannot make on time is its error.
The transmit side (nec_tx) has no driver: the LED pad is captured passively by the dump (pins.vcd) and the recorder.
restore_idle: after the host's reset writes h_lo = 0 (hostdrv.Host.reset), put the idle levels back at the next falling
clock edge while rst_n is still 0, so the inputs are idle from edge 0 on.
EdgeOrigin: gcrtl.Origin's attributes (t_ps, cyc of the last rise of tb_host.rs_sync_mon) from a value-change trigger
instead of a per-cycle coroutine (the per-cycle loggers cost ~2/3 of the simulation speed, SURVEY §1.4).
PinRec: value-change recorder of ui_in, uio_in, uo_out, uio_out, uio_oe, rst_n (cocotb ReadOnly after each change);
b2pins turns its events into the r4 pin log."""
import cocotb  # noqa: F401
from cocotb.triggers import FallingEdge, First, ReadOnly, RisingEdge, Timer

from hostdrv import now_ps

PAD_BIT = {f"ui_in_{k}": k for k in range(5)}


def _v(h):
    s = str(h.value)
    return int(s, 2) if s and set(s) <= {"0", "1"} else None


class Driver:
    def __init__(self, dut, level):
        self.dut, self.level = dut, level
        self.error, self.done, self.n = None, False, 0

    async def run(self, origin_ps, s_ns, changes):
        try:
            i = 0
            while i < len(changes):
                t = changes[i][0]
                lvl = self.level
                while i < len(changes) and changes[i][0] == t:
                    _, pad, v = changes[i]
                    b = PAD_BIT[pad]
                    lvl = (lvl & ~(1 << b)) | (v << b)
                    i += 1
                at = origin_ps + (s_ns + t) * 1000
                dt = at - now_ps()
                if dt <= 0:
                    raise RuntimeError(f"change at S + {t} ns ({at} ps) is due, the time is {now_ps()} ps")
                await Timer(dt, "ps")
                self.dut.h_lo.value = lvl
                self.level = lvl
                self.n += 1
            self.done = True
        except Exception as e:  # noqa: BLE001 - reported as the run's error
            self.error = f"{type(e).__name__}: {e}"


async def restore_idle(dut, idle, state):
    try:
        if idle == 0:
            state["raised_ps"] = 0
            return
        while True:
            await dut.h_lo.value_change
            if _v(dut.h_lo) != idle:
                break
        await FallingEdge(dut.clk)
        if str(dut.rst_n.value) != "0":
            raise RuntimeError(f"h_lo left its idle level at {now_ps()} ps outside the reset")
        dut.h_lo.value = idle
        state["raised_ps"] = now_ps()
    except Exception as e:  # noqa: BLE001
        state["error"] = f"{type(e).__name__}: {e}"


class EdgeOrigin:
    def __init__(self, dut):
        self.dut, self.t_ps, self.cyc = dut, None, None

    async def run(self):
        while True:
            await RisingEdge(self.dut.rs_sync_mon)
            await ReadOnly()
            self.t_ps, self.cyc = now_ps(), int(self.dut.cyc.value)


class PinRec:
    def __init__(self, dut):
        self.dut = dut
        self.sigs = (dut.ui_in, dut.uio_in, dut.uo_out, dut.uio_out, dut.uio_oe, dut.rst_n)
        self.events = []

    def _sample(self):
        self.events.append((now_ps(), tuple(_v(s) for s in self.sigs)))

    async def run(self):
        await ReadOnly()
        self._sample()
        while True:
            await First(*[s.value_change for s in self.sigs])
            await ReadOnly()
            self._sample()
