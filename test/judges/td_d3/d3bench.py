#!/usr/bin/env python3
"""W11-JUDGE-D3 bench glue (test/judges/td_d2/d2bench.py copied; d2sim is d3sim here) (cocotb 2.0 on test/host/tb_host.v, unchanged, pad_mode 0): runs the agents of d2sim
(the peers sd_card / iec_dev, and in the peer calibration the reference masters sd_ref / iec_ref) on the pads of
tb_host, with the rules of d2sim.Sim.run:
  - one pass per time step in which a line changes or a delay ends: first the agents whose delay ends now (they may
    drive; they see the levels before this time step), then, in the read-only phase, the settled levels and the
    waits (an agent woken by an edge or a level does not drive in that time step);
  - the line levels are dut.uio_in (the level at the chip's pad: uio_out where the chip drives a push-pull pad,
    the wired AND on an open-drain pad), read in the read-only phase only;
  - times are whole ns since edge 0 (gcrtl.Origin), the time base of the judge's pad view.
PadBus: the drives of the bench sources on the pad models. Push-pull pads (od_mask bit 0): ext_en / ext_val_r, the
source 'ref' before the source 'peer'; open-drain pads (od_mask bit 1): peer_pull_r, the OR of the sources. Every
change of a source's drive is logged [ns, source, line, value] (result.json "drives")."""
import heapq

import d3sim as d2sim


class PadBus:
    ORDER = ("ref", "peer")

    def __init__(self, dut, lines):
        self.dut, self.lines = dut, dict(lines)
        self.drv, self.log, self.errors = {}, [], []
        self.cur = {n: (1 if k[0] == "od" else k[1]) for n, k in self.lines.items()}
        self.prev = dict(self.cur)
        self.t = 0
        self.en = self.val = self.pull = 0

    def drive(self, src, n, v, t):
        if n not in self.lines:
            raise d2sim.SimError(f"no line {n!r}")
        if src not in self.ORDER:
            raise d2sim.SimError(f"bench source {src!r}")
        if self.lines[n][0] == "od":
            v = bool(v)
            old = bool(self.drv.get((src, n), False))
        else:
            if v not in (0, 1, None):
                raise d2sim.SimError(f"push-pull drive {v!r}")
            old = self.drv.get((src, n))
        if v == old:
            return
        self.drv[(src, n)] = v
        self.log.append([t, src, n, v])
        en = val = pull = 0
        for ln, k in self.lines.items():
            j = k[-1]
            if k[0] == "od":
                if any(self.drv.get((s, ln)) for s in self.ORDER):
                    pull |= 1 << j
            else:
                for s in self.ORDER:
                    x = self.drv.get((s, ln))
                    if x is not None:
                        en |= 1 << j
                        val |= x << j
                        break
        d = self.dut
        if pull != self.pull:
            d.peer_pull_r.value = pull
        if (en, val) != (self.en, self.val):
            # no intermediate level: a pad being enabled gets its value first, a pad being released loses its
            # enable first (the order of test/judges/tc_c4/c4bench.PadShim)
            if en & ~self.en:
                d.ext_val_r.value = val
                d.ext_en.value = en
            else:
                d.ext_en.value = en
                d.ext_val_r.value = val
        self.en, self.val, self.pull = en, val, pull

    def sample(self):
        s = str(self.dut.uio_in.value)
        out = {}
        for n, k in self.lines.items():
            c = s[7 - k[-1]] if len(s) == 8 else "?"
            if c in ("0", "1"):
                out[n] = int(c)
            else:
                out[n] = self.cur[n]
                if len(self.errors) < 8:
                    self.errors.append(f"uio_in[{k[-1]}] = {c!r} at {self.t} ns after edge 0")
        return out

    def settle(self, t):
        new = self.sample()
        if new != self.cur:
            self.prev, self.cur = self.cur, new
            return True
        return False


class BenchSim(d2sim.Sim):
    """d2sim.Sim on the pads of tb_host. add() before run() (t0 in ns after edge 0, at least 1); add_at() later,
    from the host thread through Host.s_run."""

    def __init__(self, dut, lines, origin):
        self.dut, self.o = dut, origin
        self.bus, self.t, self.q, self.seq = PadBus(dut, lines), 0, [], 0
        self.waits, self.agents, self.errors = [], [], []
        self.kick, self.passes = None, 0

    def _now(self):
        from hostdrv import now_ps
        return now_ps() - self.o.t_ps

    async def add_at(self, name, gen, io, t0):
        """add an agent that starts t0 ns after edge 0 (not before the next whole ns)"""
        t0 = max(int(t0), self._now() // 1000 + 1)
        self.add(name, gen, io, t0)
        if self.kick is not None:
            self.kick.set()
        return t0

    async def run(self):
        from cocotb.triggers import Event, First, ReadOnly, RisingEdge, Timer
        while self.o.t_ps is None:
            await RisingEdge(self.dut.clk)
        self.kick = Event()
        bus = self.bus
        while True:
            # a writable phase at the current time: the delays that end now
            d = self._now()
            self.t = bus.t = d // 1000
            self.passes += 1
            bus.prev = dict(bus.cur)
            due = []
            while self.q and self.q[0][0] <= self.t:
                _, _, a, w = heapq.heappop(self.q)
                if w is None:
                    due.append(a)
            if due and d % 1000 and len(self.errors) < 8:
                self.errors.append(f"bench: a delay ends {d} ps after edge 0, not a whole ns")
            for a in due:
                a["io"].may_drive = True
                self._step(a, None)
            await ReadOnly()
            changed = bus.settle(self.t)
            if changed and d % 1000 and len(self.errors) < 8:
                self.errors.append(f"bench: a line changes {d} ps after edge 0, not a whole ns")
            progress = True
            while progress:
                progress = False
                for w in list(self.waits):
                    if not w["live"]:
                        continue
                    c, hit = w["cmd"], False
                    if c[0] == "edge":
                        hit = (changed and self.t >= w["t_min"] and bus.cur[c[1]] == c[2]
                               and bus.prev[c[1]] != c[2])
                    elif changed or w["first"]:
                        hit = bool(c[1]())
                    w["first"] = False
                    if hit or (w["t_end"] is not None and self.t >= w["t_end"]):
                        w["live"] = False
                        self.waits.remove(w)
                        w["a"]["io"].may_drive = False
                        self._step(w["a"], bool(hit))
                        progress = True
            # the next time step: a line changes, a delay or a time-out ends, or an agent is added
            while self.q and self.q[0][3] is not None and not self.q[0][3]["live"]:
                heapq.heappop(self.q)
            trig = [self.dut.uio_in.value_change, self.kick.wait()]
            if self.q:
                dt = self.q[0][0] * 1000 - self._now()
                if dt <= 0:                    # cannot happen (delays and time-outs are at least 1 ns)
                    if len(self.errors) < 8:
                        self.errors.append(f"bench: a timer {-dt} ps in the past at {self.t} ns")
                    dt = 1000 - self._now() % 1000
                trig.append(Timer(dt, "ps"))
            await First(*trig)
            self.kick.clear()


def errors_of(sim):
    return list(sim.errors) + list(sim.bus.errors)
