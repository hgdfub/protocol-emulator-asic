#!/usr/bin/env python3
"""W11-JUDGE-C2 PS/2 peer: the host (system side) the bench runs against the chip's PS/2 device (role 壬;
PROFILE.md §2.6). cocotb 2.0 coroutines on test/host/tb_host.v (unchanged), pad_mode 0.

spec_ref: IBM PS/2 Hardware Interface Technical Reference (May 1988) Type 1 pp. 12-14 Fig. 8 (device to host: the
host may inhibit after the 11th clock, T5), Fig. 9 (host to device: CLK low, DATA low, CLK released; the host changes
DATA while CLK is low; the line-control bit), keyboard pp. 38-40 (request-to-send: CLK held low more than 60 us).

Pads: PS2_CLK = uio[0], PS2_DATA = uio[1], open drain with pull-ups (od_mask 0x03); the host pulls through
peer_pull_r[0], [1] (PadShim, source 'host'); it reads the wired lines tb_host.spi_cs (= uio_in[0]) and spi_mosi
(= uio_in[1]), which are uio_in in pad_mode 0.

Behaviour (PROFILE §2.6): a receiver always on (DATA sampled at each CLK fall of a device frame; after the 11th clock:
CLK pulled 20 us after the last rise, for 100 us); the row's steps in order from peer time 0:
  rx:BB / rs   wait for the next device frame (patience --wait, default 25 ms); the byte is recorded, not checked
  tx:BB[:par|:frmN]  wait until the bus is free; CLK low, DATA low 90 us later, CLK released 10 us after that; each
               bit placed 10 us after a device CLK fall; :frmN pulls DATA low after the 10th fall (whatever the parity bit
               left; Q-FC2-1) and releases it after the (10+N)-th;
               then the line-control bit (DATA low at a CLK fall), both lines high, the post-frame inhibit; patience
               10 ms (or --wait) for the first device clock, 1 ms between clocks
  abort:K      the next device frame: CLK pulled 10 us after its K-th rise, held 200 us
  idle:US, inhibit:US
A patience that runs out ends the row (recorded as 'stopped'; the peer is done, rc stays green: the judge's seq
column shows what is missing). 'error' is only for exceptions of the peer itself."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ps2_spec as sp  # noqa: E402

US = 1000
CLK_J, DATA_J = 0, 1
OD_MASK = (1 << CLK_J) | (1 << DATA_J)


class PadShim:
    """peer_pull_r[j] = OR over the sources' pulls of pad j (1 = pull low); test/judges/gd_smbus/smbus_master pattern"""

    def __init__(self, dut):
        self.dut, self.pulls = dut, {}

    def set(self, src, j, pull):
        self.pulls[(src, j)] = 1 if pull else 0
        v = 0
        for (_, jj), p in self.pulls.items():
            v |= p << jj
        self.dut.peer_pull_r.value = v


class Stop(Exception):
    """a patience ran out: the row ends here (not a peer error)"""


def _v(sig):
    s = str(sig.value)
    return int(s) if s in ("0", "1") else None


class Ps2Host:
    def __init__(self, dut, shim, row):
        self.dut, self.shim, self.row = dut, shim, row
        self.clk, self.dat = dut.spi_cs, dut.spi_mosi
        self.hold = False              # the host holds CLK low
        self.sending = False           # a host-to-device frame is in progress
        self.busy = False              # a device frame or its inhibit is in progress
        self.abort_k = None
        self.queue, self.received, self.sent, self.events = [], [], [], []
        self.done, self.err, self.stopped = False, None, None
        self.wait_ns = row.get("wait_us", 0) * US or None
        from cocotb.triggers import Event
        self.ev = Event()

    # ------------------------------------------------------------ pads
    def pull_clk(self, on):
        self.hold = bool(on)
        self.shim.set("host", CLK_J, on)

    def pull_dat(self, on):
        self.shim.set("host", DATA_J, on)

    def note(self, what):
        from hostdrv import now_ps
        self.events.append([now_ps() // 1000, what])

    # ------------------------------------------------------------ receiver (device -> host)
    async def receiver(self):
        from cocotb.triggers import FallingEdge, First, RisingEdge, Timer
        from hostdrv import now_ps
        while True:
            await FallingEdge(self.clk)
            if self.hold or self.sending:
                continue
            self.busy = True
            bits = [_v(self.dat)]
            t0 = now_ps() // 1000
            k_abort, self.abort_k = self.abort_k, None
            ok = True
            while len(bits) < 11:
                if k_abort is not None and len(bits) == k_abort:
                    r = await First(RisingEdge(self.clk), Timer(1000 * US, "ns"))
                    await Timer(10 * US, "ns")
                    self.pull_clk(True)
                    self.note(f"abort after clock {k_abort}")
                    await Timer(200 * US, "ns")
                    self.pull_clk(False)
                    self.received.append({"t_ns": t0, "aborted_after": k_abort, "bits": bits})
                    ok = False
                    break
                r = await First(FallingEdge(self.clk), Timer(1000 * US, "ns"))
                if isinstance(r, Timer) or self.hold:
                    self.received.append({"t_ns": t0, "incomplete": len(bits), "bits": bits})
                    self.note(f"device frame incomplete after {len(bits)} clocks")
                    ok = False
                    break
                bits.append(_v(self.dat))
            if ok:
                await First(RisingEdge(self.clk), Timer(1000 * US, "ns"))
                byte = sum((b or 0) << i for i, b in enumerate(bits[1:9]))
                rec = {"t_ns": t0, "byte": byte, "bits": bits, "par_ok": bits[9] == sp.parity(byte)}
                self.received.append(rec)
                await Timer(20 * US, "ns")
                self.pull_clk(True)
                await Timer(100 * US, "ns")
                self.pull_clk(False)
                self.queue.append(rec)
                self.ev.set()
            self.busy = False

    async def next_frame(self, patience_ns):
        from cocotb.triggers import First, Timer
        if not self.queue:
            self.ev.clear()
            await First(self.ev.wait(), Timer(patience_ns, "ns"))
        if not self.queue:
            raise Stop(f"no device frame within {patience_ns // US} us")
        return self.queue.pop(0)

    # ------------------------------------------------------------ host -> device
    async def bus_free(self, patience_ns):
        from cocotb.triggers import Timer
        waited = 0
        while self.busy or _v(self.clk) != 1 or _v(self.dat) != 1:
            if waited >= patience_ns:
                raise Stop(f"the bus was not free within {patience_ns // US} us")
            await Timer(5 * US, "ns")
            waited += 5 * US

    async def send(self, st, first_release_ns=None):
        from cocotb.triggers import Edge, FallingEdge, First, RisingEdge, Timer
        from hostdrv import now_ps
        p_first = self.wait_ns or 10_000 * US
        rec = {"byte": st["b"], "err": st["err"] or "ok", "frm": st["frm"], "clocks": 0, "lc_clock": None}
        self.sent.append(rec)
        if first_release_ns is None:
            await self.bus_free(p_first)
            self.sending = True
            self.pull_clk(True)
            await Timer(90 * US, "ns")
            self.pull_dat(True)
            await Timer(10 * US, "ns")
        else:                                   # --inh0 with a first tx: the hold ends as the request-to-send
            self.sending = True
            dt = first_release_ns - 10 * US - now_ps() // 1000
            if dt > 0:
                await Timer(dt, "ns")
            self.pull_dat(True)
            await Timer(10 * US, "ns")
        rec["t_rts_ns"] = now_ps() // 1000
        self.pull_clk(False)
        bits = sp.frame_bits(st["b"], par_ok=st["err"] != "par")[1:10]     # D0..D7, parity
        release_at = 10 + (st["frm"] if st["err"] == "frm" else 0)          # the fall after which DATA is released
        k, released = 0, False
        try:
            while True:
                r = await First(FallingEdge(self.clk), Timer(p_first if k == 0 else 1000 * US, "ns"))
                if isinstance(r, Timer):
                    raise Stop(f"tx {st['b']:02X}: no device clock {k + 1} within "
                               f"{(p_first if k == 0 else 1000 * US) // US} us")
                k += 1
                rec["clocks"] = k
                if released and _v(self.dat) == 0:
                    rec["lc_clock"] = k
                    break
                if k > release_at + 12:
                    raise Stop(f"tx {st['b']:02X}: no line-control bit by clock {k}")
                await Timer(10 * US, "ns")
                if k <= 9:
                    self.pull_dat(bits[k - 1] == 0)
                elif k == 10 and st["err"] != "frm":
                    self.pull_dat(False)
                    released = True
                elif k == 10:                   # :frmN: DATA low where the stop bit belongs, whatever the parity
                    self.pull_dat(True)         # bit left it at (Q-FC2-1, 2026-12-22)
                elif k == release_at:
                    self.pull_dat(False)
                    released = True
            await First(RisingEdge(self.clk), Timer(1000 * US, "ns"))
            t_end = now_ps() // 1000 + 1000 * US
            while _v(self.dat) != 1 or _v(self.clk) != 1:
                if now_ps() // 1000 >= t_end:
                    raise Stop(f"tx {st['b']:02X}: DATA not released within 1 ms of the line-control clock")
                await First(Edge(self.dat), Edge(self.clk), Timer(t_end - now_ps() // 1000, "ns"))
            rec["t_end_ns"] = now_ps() // 1000
        finally:
            self.pull_dat(False)
            self.sending = False
        await Timer(20 * US, "ns")
        self.pull_clk(True)
        await Timer(100 * US, "ns")
        self.pull_clk(False)

    # ------------------------------------------------------------ the row
    async def run(self, origin_ps, start_ps):
        import cocotb
        from cocotb.triggers import Timer
        from hostdrv import now_ps, timer_ps
        try:
            dt = origin_ps + start_ps - now_ps()
            if dt > 0:
                await timer_ps(dt)
            t_peer0 = now_ps() // 1000
            cocotb.start_soon(self.receiver())
            steps = list(self.row["steps"])
            inh0 = self.row["inh0_us"] * US
            first_release = None
            if inh0:
                if steps and steps[0]["k"] == "tx":
                    first_release = t_peer0 + inh0
                else:
                    await Timer(inh0, "ns")
                    self.pull_clk(False)
            try:
                for i, st in enumerate(steps):
                    k = st["k"]
                    if k == "tx":
                        await self.send(st, first_release if i == 0 else None)
                    elif k in ("rx", "rs"):
                        rec = await self.next_frame(self.wait_ns or 25_000 * US)
                        rec["step"] = i
                    elif k == "abort":
                        self.abort_k = st["K"]
                        n0 = len(self.received)
                        t_end = now_ps() // 1000 + (self.wait_ns or 25_000 * US)
                        while not any("aborted_after" in x for x in self.received[n0:]):
                            if now_ps() // 1000 >= t_end:
                                raise Stop("abort: no device frame to interrupt")
                            await Timer(10 * US, "ns")
                        while self.busy or self.hold:
                            await Timer(5 * US, "ns")
                    elif k == "idle":
                        await Timer(st["us"] * US, "ns")
                    elif k == "inhibit":
                        await self.bus_free(self.wait_ns or 25_000 * US)
                        self.pull_clk(True)
                        await Timer(st["us"] * US, "ns")
                        self.pull_clk(False)
            except Stop as e:
                self.stopped = str(e)
                self.note(f"stopped: {e}")
            while self.busy:
                await Timer(10 * US, "ns")
            if self.hold:
                self.pull_clk(False)
            self.done = True
        except Exception as e:  # noqa: BLE001 - recorded; rc of the judge reads it
            import traceback
            self.err = f"{type(e).__name__}: {e} | {traceback.format_exc()[-600:]}"
        return True

    def report(self):
        return {"done": self.done, "error": self.err, "stopped": self.stopped, "sent": self.sent,
                "received": self.received, "events": self.events}


# ---------------------------------------------------------------- bench calibration of the host (hostcal rows)
class RefDevice:
    """A bench-side PS/2 device for the host's own calibration (bench step hostcal; the chip runs the silent stub, so
    the judge is not run on these rows): at every request-to-send (CLK released with DATA low) it waits 50 us and
    clocks at a 40-us half period (PadShim source 'ref'), samples DATA 20 us after each rise (Fig. 9: the device
    samples while CLK is high), and after the first clock k >= 10 that took DATA high it pulls DATA 25 us after that
    rise, gives clock k + 1 (the line-control bit) and releases DATA 10 us after its rise. It sends nothing itself.
    Records per frame the sampled bits of clocks 1 .. lc - 1 and the line-control clock lc."""

    def __init__(self, dut, shim):
        self.dut, self.shim = dut, shim
        self.frames, self.err = [], None

    async def run(self):
        from cocotb.triggers import RisingEdge, Timer
        from hostdrv import now_ps
        clk, dat = self.dut.spi_cs, self.dut.spi_mosi
        try:
            while True:
                await RisingEdge(clk)
                if _v(dat) != 0:
                    continue
                rec = {"t_ns": now_ps() // 1000, "bits": [], "lc": None}
                self.frames.append(rec)
                await Timer(50 * US, "ns")
                for k in range(1, 21):
                    self.shim.set("ref", CLK_J, True)
                    await Timer(40 * US, "ns")
                    self.shim.set("ref", CLK_J, False)
                    if k == rec["lc"]:
                        await Timer(10 * US, "ns")
                        self.shim.set("ref", DATA_J, False)
                        break
                    await Timer(20 * US, "ns")
                    b = _v(dat)
                    rec["bits"].append(b)
                    if rec["lc"] is None and k >= 10 and b == 1:
                        rec["lc"] = k + 1
                        await Timer(5 * US, "ns")
                        self.shim.set("ref", DATA_J, True)
                        await Timer(15 * US, "ns")
                    else:
                        await Timer(20 * US, "ns")
        except Exception as e:  # noqa: BLE001 - recorded; hostcal_check reads it
            self.err = f"{type(e).__name__}: {e}"

    def report(self):
        return {"frames": self.frames, "error": self.err}


def hostcal_expect(st):
    """what RefDevice must sample for one tx step (PROFILE §2.6): clocks 1-8 D0..D7, 9 parity (inverted for :par),
    10 the stop bit (1; 0 for :frmN, whatever the parity bit), for :frmN clocks 11 .. 10+N-1 still 0 and clock 10+N
    1 (released after the (10+N)-th fall); the line-control clock is the next one"""
    bits = sp.frame_bits(st["b"], par_ok=st["err"] != "par")[1:10]
    if st["err"] == "frm":
        bits += [0] * st["frm"] + [1]
    else:
        bits += [1]
    return {"bits": bits, "lc": len(bits) + 1}


def hostcal_check(result, row):
    """findings of one hostcal run: every tx step of the row sampled by RefDevice as hostcal_expect says, and the
    host saw the line-control bit at that clock"""
    f = []
    ref = result.get("refdev") or {}
    if ref.get("error"):
        f.append(f"reference device: {ref['error']}")
    txs = [s for s in row["steps"] if s["k"] == "tx"]
    frames = ref.get("frames", [])
    sent = (result.get("peer") or {}).get("sent", [])
    for i, st in enumerate(txs):
        e = hostcal_expect(st)
        if i >= len(frames):
            f.append(f"tx {i} {st['b']:02X}: the reference device saw no request-to-send")
            continue
        got = frames[i]
        if got["bits"] != e["bits"] or got["lc"] != e["lc"]:
            f.append(f"tx {i} {st['b']:02X}:{st['err'] or 'ok'}{st['frm'] or ''}: sampled {got['bits']} lc {got['lc']}, "
                     f"expected {e['bits']} lc {e['lc']}")
        hl = sent[i].get("lc_clock") if i < len(sent) else None
        if hl != e["lc"]:
            f.append(f"tx {i} {st['b']:02X}: the host saw the line-control bit at clock {hl}, expected {e['lc']}")
    if len(frames) > len(txs):
        f.append(f"{len(frames)} requests-to-send, the row has {len(txs)} tx steps")
    return f
