"""W7-P1 cocotb host (role 乙; docs/plans/w7-p1/README.md §2): drives the chip's host_if pins of tb_host.v through the
isa A.2.4 transport-delay layer (delays.py, tb_host.v) with the A.2.2 frame schedule at D_spi = 8, T = the run's chip
clock period (W7-A1c, ruling W7-28: use_clock() measures the simulated clock and sets delays.T_PS; a Host whose T is
not that clock is refused; was T = 25 ns whatever the clock), and
exposes xfer(bytes) -> bytes, the one-frame SPI exchange that fw/host/hostif.py takes (hostif.py:51-54), so the W3
frame layer runs unchanged.

hostif.py is synchronous; cocotb is not. The H0 tests run in a thread started with cocotb.bridge; inside it, Host.xfer
(and s_reset, s_frame, s_idle) block on the simulator through cocotb.resume. Everything else runs in the simulator's
own coroutine.

Every wait is bounded: a frame has a fixed length; the per-test cycle budget (cycle_limit) is checked after every
frame and idle and raises Bound when it is passed; the tb has +maxcyc; the cocotb test has a timeout."""
import cocotb
from cocotb.triggers import FallingEdge, ReadOnly, Timer

try:
    from cocotb.simtime import get_sim_time
except ImportError:  # pragma: no cover
    from cocotb.utils import get_sim_time  # type: ignore

import delays

CLK_PS = None       # the chip clock period measured in this simulation (use_clock)
try:
    from cocotb.task import bridge as _bridge, resume as _resume   # cocotb 2.0 (measured: cocotb/task.py in the image)
except ImportError:  # pragma: no cover - cocotb 1.x names
    _bridge, _resume = cocotb.external, cocotb.function


class Bound(Exception):
    """the per-test cycle budget was passed"""


class MisoX(Exception):
    """MISO was X or Z at the host's sample"""


def now_ps():
    try:
        return int(get_sim_time(unit="ps"))
    except TypeError:  # pragma: no cover - cocotb < 2.0 spelling
        return int(get_sim_time(units="ps"))


def timer_ps(n):
    try:
        return Timer(n, unit="ps")
    except TypeError:  # pragma: no cover
        return Timer(n, units="ps")


def ival(v):
    if isinstance(v, int):
        return v
    if hasattr(v, "is_resolvable") and not v.is_resolvable:
        raise MisoX(f"X/Z value {v}")
    return v.to_unsigned() if hasattr(v, "to_unsigned") else int(v)


async def use_clock(dut, n=4):
    """measure the chip clock period (n + 1 rising edges of dut.clk, all n intervals equal) and use it as the host's
    T (delays.use_period); -> the period in ps. Every Host is checked against it."""
    from cocotb.triggers import RisingEdge
    global CLK_PS
    ts = []
    for _ in range(n + 1):
        await RisingEdge(dut.clk)
        ts.append(now_ps())
    iv = {b - a for a, b in zip(ts, ts[1:])}
    if len(iv) != 1:
        raise RuntimeError(f"chip clock intervals {sorted(iv)} ps are not one period")
    clk = iv.pop()
    delays.use_period(clk)
    CLK_PS = clk
    return clk


class Host:
    def __init__(self, dut, p, seed):
        if CLK_PS is None:
            raise RuntimeError("the chip clock was not measured (await hostdrv.use_clock(dut) first)")
        delays.check_period(p, CLK_PS)            # W7-A1c: T = the run's clock period, D_spi = 8
        self.T = p["t_ps"]
        self.dut, self.p, self.seed = dut, p, seed
        self.frames = []           # write log: {"c0": first cycle, "mosi": hex, "miso": hex, "nbits", "cut"}
        self.cycle_limit = None
        self.rst_release = None
        self.samples = []          # (sim time ps, bit) of the last frame's samples
        self.s_reset = _resume(self.reset)
        self.s_frame = _resume(self.aframe)
        self.s_idle = _resume(self.idle)
        self._xfer = _resume(self.aframe)
        self.s_cyc = _resume(self.acyc)
        self.s_run = _resume(self._arun)          # W7-A1: run an async function from the H0/A1 thread
        self.s_until = _resume(self.until_cyc)

    async def _arun(self, fn, *args):
        return await fn(*args)

    async def until_cyc(self, c):
        """wait (host time) until the tb cycle counter reaches c (bounded by the per-test budget)"""
        while self.cyc() < c:
            if self.cycle_limit is not None and c > self.cycle_limit:
                raise Bound(f"wait for cycle {c} passes the cycle budget {self.cycle_limit}")
            await timer_ps(min(c - self.cyc(), 4096) * self.T)
        self.check_bound("until")

    # ---- setup and time ----
    def apply_params(self):
        d = self.dut
        d.d_sck_ps.value = self.p["d_sck_ps"]
        d.d_cs_ps.value = self.p["d_cs_ps"]
        d.d_mosi_ps.value = self.p["d_mosi_ps"]
        d.t_io_ps.value = self.p["t_io_ps"]

    def cyc(self):
        return ival(self.dut.cyc.value)

    async def acyc(self):
        return self.cyc()

    def check_bound(self, where):
        if self.cycle_limit is not None and self.cyc() > self.cycle_limit:
            raise Bound(f"cycle budget passed at cycle {self.cyc()} ({where}; limit {self.cycle_limit})")

    async def wait_until(self, t):
        dt = t - now_ps()
        if dt < 0:
            raise RuntimeError(f"host event at {t} ps is in the past (now {now_ps()} ps)")
        if dt > 0:
            await timer_ps(dt)

    def grid_after(self, t):
        """the first host grid point (phase + k T) at or after t (W7-A1c: a frame that follows another starts at the end
        of its t_CSW, G = 12 T, isa 10.7.1; was strictly after, G = 13 T + the step)"""
        return delays.next_start(t, self.p["phase_ps"])

    # ---- pins ----
    def _pins(self, cs=None, sck=None, mosi=None):
        if cs is not None:
            self.dut.h_cs_n.value = cs
        if sck is not None:
            self.dut.h_sck.value = sck
        if mosi is not None:
            self.dut.h_mosi.value = mosi

    async def reset(self, cycles):
        """rst_n low for `cycles` clock cycles with CS_n high, SCK low, MOSI low (A.13.1 step 2, ui_in[4:0] = 0);
        released at a falling clock edge."""
        self.dut.rst_n.value = 0
        self._pins(cs=1, sck=0, mosi=0)
        self.dut.h_lo.value = 0
        for _ in range(cycles):
            await FallingEdge(self.dut.clk)
        await FallingEdge(self.dut.clk)
        self.dut.rst_n.value = 1
        self.rst_release = self.cyc()
        self.frames = []

    async def idle(self, n):
        """n clock periods of host time (no pin activity)"""
        await timer_ps(n * self.T)
        self.check_bound("idle")

    # ---- one frame ----
    async def aframe(self, out, cut_bits=None):
        """one frame: CS_n low, the bits of `out` MSB first, CS_n high, t_CSW; returns the MISO bytes the host's
        sampler read (whole bytes; a cut frame returns its whole bytes only, the partial byte is kept in the log)."""
        out = bytes(out)
        nbits = 8 * len(out)
        bits = [(out[r // 8] >> (7 - r % 8)) & 1 for r in range(nbits)]
        ev = delays.frame_events(nbits, self.p["sample"], self.p["sample_offset_ps"], cut_bits,
                                 self.p.get("sample_offset0_ps", 0))
        t0 = self.grid_after(now_ps())
        c0 = None
        got = {}
        self.samples = []
        i = 0
        while i < len(ev):
            t = ev[i][0]
            group = []
            while i < len(ev) and ev[i][0] == t:
                group.append(ev[i])
                i += 1
            await self.wait_until(t0 + t)
            sample_bits = []
            for _, kind, v, b in group:
                if kind == "cs":
                    self._pins(cs=v)
                    if v == 0:
                        c0 = self.cyc()
                elif kind == "sck":
                    self._pins(sck=v)
                elif kind == "mosi":
                    self._pins(mosi=bits[b])
                elif kind == "sample":
                    sample_bits.append(b)
            if sample_bits:
                await ReadOnly()
                ch = str(self.dut.h_miso.value).lower()
                if ch not in ("0", "1"):
                    raise MisoX(f"MISO at the host sampler is {ch!r} (frame from cycle {c0}, bit {sample_bits})")
                for b in sample_bits:
                    got[b] = int(ch)
                    self.samples.append((now_ps(), b))
        k = len(got)
        mbits = [got[b] for b in range(k)]
        miso = bytes(int("".join(map(str, mbits[j:j + 8])), 2) for j in range(0, k - k % 8, 8))
        self.frames.append({"c0": c0, "mosi": out.hex(), "miso": miso.hex(), "nbits": nbits, "cut": cut_bits,
                            "miso_bits": "".join(map(str, mbits[len(miso) * 8:]))})
        self.check_bound("frame")
        return miso

    def xfer(self, out):
        """hostif.py's xfer callback (call only from a cocotb.bridge thread)"""
        return self._xfer(bytes(out))


def bridge(fn):
    return _bridge(fn)
