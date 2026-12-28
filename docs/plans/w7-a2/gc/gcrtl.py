"""W7-A2: the RTL side of a G-C run (role 乙; docs/plans/w7-a2/README.md §2). Runs inside the cocotb simulation of
test/host/tb_host.v (gc_tests.py): the host policies of the W3 cases carried onto host_if frames, the live peers, the
time origin. Spec lines: isa.md at w7 9cdd82ec.

Host actions are hostif.HostIf calls (fw/host/hostif.py, unchanged) through test/host/hostdrv.Host (the good A.2.4
host of seed gcplan.GC_SEED). The synchronous host runs in a cocotb.bridge thread; the peers and the stimulus run as
cocotb tasks started through Host.s_run. Every loop is bounded (frames, cycles); the simulation has +maxcyc.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get("HOST_REPO", os.path.abspath(os.path.join(HERE, "..", "..", "..", "..")))
for _d in ("fw/host", "test/host", "test/proto_model", "test/judges"):
    _p = os.path.join(REPO, _d)
    if _p not in sys.path:
        sys.path.insert(0, _p)
import hostif  # noqa: E402
import words as hw  # noqa: E402
import h0  # noqa: E402
import gcplan  # noqa: E402

RA_FLAGS0, RA_CHIP_STAT, RA_HIF_ERR, RA_HIF_CRC = 0x09, 0x31, 0x40, 0x41      # isa A.9, A.10.1
FLAG_OVERRUN, FLAG_ILL = 1 << 3, 1 << 4                                       # A.9 FLAGS [3], [4]


class GcError(Exception):
    """a bench condition the run could not meet (reported as the run's rc failure, never as a pass)"""


# ---------------------------------------------------------------- time origin (edge 0, test/host/adapter.py)
class Origin:
    """watches the reset synchronizer's output (tb_host.rs_sync_mon) at every rising clock edge and keeps the time
    (ps) and the tb cycle counter of its last rise: edge 0 of the judge view (adapter.origin)"""

    def __init__(self, dut):
        self.dut, self.t_ps, self.cyc = dut, None, None

    async def run(self):
        from cocotb.triggers import ReadOnly, RisingEdge
        from hostdrv import now_ps
        prev = None
        while True:
            await RisingEdge(self.dut.clk)
            await ReadOnly()
            s = str(self.dut.rs_sync_mon.value)
            if s == "1" and prev != "1":
                self.t_ps, self.cyc = now_ps(), int(self.dut.cyc.value)
            prev = s


async def _now_ps():
    from hostdrv import now_ps
    return now_ps()


async def start_task(coro):
    import cocotb
    return cocotb.start_soon(coro)


# ---------------------------------------------------------------- the host with an OP log
class LogIf(hostif.HostIf):
    """hostif.HostIf that keeps, per configuration frame, the index of its frame in Host.frames and what it wrote
    (for the check-6 events, gcplan.event_script)"""

    def __init__(self, h):
        super().__init__(h.xfer)
        self.h, self.oplog = h, []

    def _log(self, kind, args, words_at=None):
        self.oplog.append((len(self.h.frames) - 1, kind, args, words_at))

    def wcfg(self, unit, a, words):
        super().wcfg(unit, a, words)
        self._log("wcfg", [unit, a, list(words)], "wcfg")

    def wreg(self, unit, idx, value):
        super().wreg(unit, idx, value)
        self._log("wreg", [unit, idx, value])

    def ctrl(self, unit, sub):
        super().ctrl(unit, sub)
        self._log("ctrl", [unit, sub])


class Run:
    """one G-C run on the chip: host h (hostdrv.Host), plan (gc_prep.py's JSON), origin"""

    def __init__(self, h, plan, origin):
        self.h, self.plan, self.o = h, plan, origin
        self.clk = plan["clk"]
        self.clk_ps = self.clk * 1000
        if h.p["t_ps"] != self.clk_ps:              # W7-A1c (ruling W7-28): the host's T is the run's clock period
            raise GcError(f"host T = {h.p['t_ps']} ps on a run whose clock is {self.clk_ps} ps")
        self.hif = None
        self.pushes = []          # (cycle of the push action, word)
        self.pops = []            # words popped, in order
        self.poplog = []          # per pop frame: (cycle of its CS_n fall, rx_avail, eff_rx) - item 5 evidence
        self.notes = []
        self.frames_budget = int(plan.get("frames_budget", 20000))

    # time
    def rel(self, c_tb):
        return c_tb - self.o.cyc

    def now_ps(self):
        return self.h.s_run(_now_ps)

    def now_cycle(self):
        return (self.now_ps() - self.o.t_ps) // self.clk_ps

    def wait_cycle(self, c):
        """idle (host time) until cycle c after edge 0; no-op if past (Host.idle counts host periods of T = the clock
        period, W7-A1c; was 25 ns)"""
        n = c - self.now_cycle()
        if n > 0:
            self.h.s_idle(gcplan.host_steps(n, self.clk_ps, self.h.p["t_ps"]))
        return self.now_cycle()

    def frame_action(self, idx, nbits):
        f = self.h.frames[idx]
        return gcplan.start_cycle(self.rel(f["c0"]), nbits, self.h.p["d_sck_ps"], self.clk_ps,
                                  t_host_ps=self.h.p["t_ps"])

    def budget(self):
        if len(self.h.frames) > self.frames_budget:
            raise GcError(f"frame budget {self.frames_budget} passed")

    # load (A.13.1 steps 5-9 with the frame methods of hostif, as test/host/a1.load_fw)
    def load(self, prefill, core=0):
        p = self.plan
        h = self.h
        h0.bringup(h)                                # A.13.1 steps 2-3: reset, NOP until S.BUSY = 0
        hif = self.hif = LogIf(h)
        if self.o.t_ps is None:
            raise GcError("no reset-synchronizer release seen")
        ws = p["words"]
        hif.hifclr(0x9F)
        hif.wprog(core, 0, ws)
        for a, vs in p["cfg_bursts"]:
            hif.wcfg(core, a, vs)
        for a, vs in p["chip_cfg"]:
            hif.wcfg(3, a, vs)
        for idx, v in p["regs"]:
            hif.wreg(core, idx, v)
        crc = 0xFFFF
        for j, w in enumerate(ws):
            crc = hostif.crc16([core, j, w >> 8, w & 0xFF], crc)
        got = hif.read(RA_HIF_CRC, 1)[0]
        if got != crc:
            raise GcError(f"HIF_CRC 0x{got:04X} after loading, 0x{crc:04X} expected (A.10.2)")
        left = list(prefill)
        for _ in range(4):
            if not left:
                break
            left = left[self.push(left, core):]
        if left:
            raise GcError(f"prefill: {len(left)} words not accepted")
        hif.ctrl(core, hostif.START)
        self.s_r = self.frame_action(len(h.frames) - 1, 24)
        return self.s_r

    def push(self, words, core=0):
        """one XFER frame offering words[:8] to core's TX FIFO; returns eff_tx and logs each push's cycle"""
        n = min(8, len(words))
        r = self.hif.xfer(core, 3, 0, words[:n])
        idx = len(self.h.frames) - 1
        for j in range(r["eff_tx"]):
            self.pushes.append((self.frame_action(idx, 16 * j + 32), words[j]))
        self.budget()
        return r["eff_tx"]

    def counts(self, core=0):
        """an XFER frame without words: (rx_avail, tx_free) of core (A.6.8 count snapshot)"""
        r = self.hif.xfer(core, core, 0, [])
        self.budget()
        return r["rx_avail"], r["tx_free"]

    def pop(self, n=8, core=0):
        r = self.hif.xfer(3, core, n, [])
        self.pops += r["rx"]
        self.poplog.append((self.rel(self.h.frames[-1]["c0"]), r["rx_avail"], r["eff_rx"]))
        self.budget()
        return r

    def drain(self, core=0, frames=12):
        for _ in range(frames):
            r = self.pop(8, core)
            if r["rx_avail"] == 0:
                return True
        return False

    def finish(self, core=0):
        """after the run: drain the RX FIFO, read FLAGS (ILL, OVERRUN), CHIP_STAT (OP_REJ) and HIF_ERR"""
        hif = self.hif
        flags = hif.read(RA_FLAGS0 + 0x10 * core, 1)[0]
        drained = self.drain(core)
        cs = hif.read(RA_CHIP_STAT, 1)[0]
        he = hif.read(RA_HIF_ERR, 1)[0]
        return {"flags": flags, "ill": int(bool(flags & FLAG_ILL)), "overrun": int(bool(flags & FLAG_OVERRUN)),
                "chip_stat": cs, "op_rej": cs & 1, "hif_err": he, "drained": drained}

    def ops_for_events(self):
        """[(cycle, kind, args)] of the configuration OPs at their action cycles (gcplan.event_script)"""
        out = []
        for idx, kind, args, _ in self.hif.oplog:
            if kind == "wcfg":
                unit, a, vs = args
                for i, v in enumerate(vs):
                    out.append((self.frame_action(idx, 16 * i + 32), "wcfg", [str(unit), f"0x{a + i:02X}", f"0x{v:04X}"]))
            elif kind == "wreg":
                unit, idx2, v = args
                out.append((self.frame_action(idx, 32), "wreg", [str(unit), str(idx2), f"0x{v:04X}"]))
            elif kind == "ctrl":
                unit, sub = args
                name = {0x01: "start", 0x02: "stop", 0x04: "reset", 0x05: "mode_drive", 0x06: "mode_shadow"}.get(sub)
                if unit == 3:
                    name = "clear_latch"
                    out.append((self.frame_action(idx, 24), name, []))
                elif name:
                    out.append((self.frame_action(idx, 24), name, [str(unit)]))
        return out


# ---------------------------------------------------------------- UART
def uart_line_task(dut, origin, line):
    """the W3 receive stimulus (already shifted) on ui_in[3] at ns after edge 0"""
    async def run():
        from hostdrv import now_ps, timer_ps
        for t, v in line[1:]:
            dt = origin.t_ps + t * 1000 - now_ps()
            if dt < 0:
                raise GcError(f"stimulus change at {t} ns is in the past")
            if dt:
                await timer_ps(dt)
            dut.ui3_peer.value = v
        return True
    return run()


def uart_tx(r):
    """W3 uartcases.tx_plan's host on host_if frames (README §2.1)"""
    p, h = r.plan, r.h
    q, N, H, bN = p["q"], p["N"], p["H"], p["bN"]
    mode = p["tx_mode"]
    words = p["tx_words"]
    depth = 8
    if mode == "w01" and q == 2:
        pre, tail = words, p["tail"]
    elif mode == "w01":
        pre, tail = words[:8], None
    elif mode == "idle_gaps":
        pre = words[:2]
    else:
        pre = words[:depth]
    s_r = r.load(pre)
    end = s_r + p["end_rel"]
    y = p["y"]

    def wait_empty(guess, deadline, pred):
        r.wait_cycle(guess)
        for _ in range(4000):
            _, free = r.counts()
            if pred(depth - free):
                return r.now_cycle()
            if r.now_cycle() > deadline:
                return None
        return None
    if mode == "w01" and q == 2:
        deadline = s_r + int(H + 14 * bN) + 1
        c1 = wait_empty(s_r + int(H + 6.5 * bN) + 5, deadline, lambda k: k == 0)
        if c1 is None:
            r.notes.append(f"TX FIFO not empty by cycle {deadline}: Y[2] not set, tail not pushed")
        else:
            r.hif.wreg(0, 1, y | hw.UART_Y_ONE)
            if r.push([hw.uart_tx_one(tail, p["n"])]) != 1:
                raise GcError("tail word not accepted")
            c2 = wait_empty(r.now_cycle(), deadline, lambda k: k == 0)
            if c2 is None:
                r.notes.append(f"TX FIFO not empty again by cycle {deadline}: Y[2] not cleared")
            else:
                r.hif.wreg(0, 1, y)
    elif mode == "w01":
        deadline = s_r + int(H + 14 * bN) + 1
        c1 = wait_empty(s_r + int(H + 1.5 * bN) + 5, deadline, lambda k: k < depth)
        if c1 is None:
            r.notes.append(f"TX FIFO still full at cycle {deadline}: the ninth word not pushed")
        elif r.push(words[8:9]) != 1:
            raise GcError("ninth word not accepted")
    elif mode == "idle_gaps":
        bursts = [words[i:i + 2] for i in range(2, len(words), 2)]
        fb = p["frame_bits"]
        for k, (burst, g) in enumerate(zip(bursts, p["idle_gap_bits"])):
            deadline = r.now_cycle() + int(H + (2 * q * fb + 8) * N) + 401
            c1 = wait_empty(r.now_cycle(), deadline, lambda x: x == 0)
            if c1 is None:
                r.notes.append(f"burst {k + 2}: TX FIFO not empty by cycle {deadline}: not pushed")
                break
            r.wait_cycle(c1 + int((q * fb + g) * N) + 3)
            if r.push(burst) != len(burst):
                raise GcError(f"burst {k + 2} not accepted")
    elif len(words) > depth:                      # stream (W-02, W-02c frame clock; W-03 link): back-to-back XFER
        left = words[depth:]
        for _ in range(20000):
            if not left:
                break
            left = left[r.push(left):]
        if left:
            raise GcError(f"stream: {len(left)} words not pushed")
    if r.pushes:
        end = max(end, r.pushes[-1][0] + int((depth * q + 2) * bN) + 201)
    r.wait_cycle(end)
    return end


def uart_rx(r, dut):
    p = r.plan
    s_r = r.load([])
    shift = gcplan.shift_cycles(s_r, p["s_m"])
    dns = shift * r.clk
    st = gcplan.shift_stim(p["stim"], dns)
    if st["line"][1][0] * 1000 + r.o.t_ps <= r.now_ps():
        raise GcError("the shifted stimulus starts before now")
    r.h.s_run(start_task, uart_line_task(dut, r.o, st["line"]))
    pops = p["pops"]
    if pops["kind"] == "per_frame":
        for c in pops["cycles"]:
            r.wait_cycle(c + shift)
            r.pop(8)
    elif pops["kind"] == "w07":
        r.wait_cycle(pops["cycles"][0] + shift)
        r.pop(8)
    else:
        t0, until = pops["cycles"]
        r.wait_cycle(t0 + shift)
        for _ in range(20000):
            if r.now_cycle() > until + shift:
                break
            r.pop(8)
    end = p["end_m"] + shift
    r.wait_cycle(end)
    return {"shift_cycles": shift, "shift_ns": dns, "end": end}


# ---------------------------------------------------------------- SPI
class SpiMisoLive:
    """test/proto_model/peers.SpiMisoPeer's rule, live: at each launching edge (CPHA 0: the CS_n fall, then every
    trailing SCK edge; CPHA 1: every leading edge) MISO = the complement of the bit, (h - 2) cycles later the bit
    (isa:9356-9364 window); the bit index runs on across CS intervals (edges // 2 per interval). Reads the chip's
    drive of SCK (uio[sck_j]) and CS_n (uio[cs_j]) as the line levels (the bench pulls CS_n up, SCK to CPOL)."""

    def __init__(self, dut, sck_j, cs_j, cpol, cpha, w, order, h_cycles, clk_ns, words):
        self.dut, self.sck_j, self.cs_j = dut, sck_j, cs_j
        self.cpol, self.cpha, self.w, self.order = cpol, cpha, w, order
        self.dly_ps = (h_cycles - 2) * clk_ns * 1000
        self.words = list(words)
        self.launches = 0

    def bit(self, b):
        wi, i = divmod(b, self.w)
        word = self.words[wi] if wi < len(self.words) else 0
        k = (self.w - 1 - i) if self.order == "msb-first" else i
        return (word >> k) & 1

    def level(self, j, idle):
        oe = str(self.dut.uio_oe.value)[7 - j]
        out = str(self.dut.uio_out.value)[7 - j]
        return int(out) if oe == "1" and out in "01" else idle

    async def run(self):
        import cocotb
        from cocotb.triggers import Edge
        from hostdrv import timer_ps
        d = self.dut
        d.spi_miso.value = 1 - self.bit(0)
        b = 0
        cs = self.level(self.cs_j, 1)
        sck = self.level(self.sck_j, self.cpol)
        edges = 0
        gen = [0]

        async def settle(bit, g):
            await timer_ps(self.dly_ps)
            if gen[0] == g:
                d.spi_miso.value = bit

        def launch(idx):
            bit = self.bit(idx)
            gen[0] += 1
            d.spi_miso.value = 1 - bit
            self.launches += 1
            cocotb.start_soon(settle(bit, gen[0]))
        while True:
            await First2(Edge(d.uio_out), Edge(d.uio_oe))
            ncs, nsck = self.level(self.cs_j, 1), self.level(self.sck_j, self.cpol)
            if ncs != cs:
                if ncs == 0:
                    edges = 0
                    if self.cpha == 0:
                        launch(b)
                else:
                    b += edges // 2
                cs = ncs
            if nsck != sck:
                sck = nsck
                if cs == 0:
                    edges += 1
                    e = edges - 1                        # 0-based edge index in the interval
                    if self.cpha == 0 and e % 2 == 1:
                        launch(b + (e + 1) // 2)
                    elif self.cpha == 1 and e % 2 == 0:
                        launch(b + e // 2)


def First2(a, b):
    from cocotb.triggers import First
    return First(a, b)


def spi(r, dut):
    p = r.plan
    words = p["tx_words"]
    pre = words[:2] if p["gapped"] else words[:8]
    s_r = r.load(pre)
    shift = s_r - p["s_m"]
    if p["gapped"]:
        for t_m, wd in zip(p["gap_cycles"], words[2:]):
            r.wait_cycle(t_m + shift)
            if r.push([wd]) != 1:
                for _ in range(200):
                    if r.push([wd]) == 1:
                        break
                else:
                    raise GcError(f"gapped word 0x{wd:04X} not accepted")
    else:
        left = words[8:]
        for _ in range(20000):
            if not left:
                break
            left = left[r.push(left):]
        if left:
            raise GcError(f"{len(left)} words not pushed")
    wc = p["word_cycles"]
    end = (s_r + p["end_rel"]) if not r.pushes else max(s_r + p["end_rel"], r.pushes[-1][0] + 4 * wc + 400)
    r.wait_cycle(end)
    return {"shift_cycles": shift, "end": end}
