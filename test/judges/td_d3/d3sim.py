#!/usr/bin/env python3
"""W11-JUDGE-D3 offline event simulator (test/judges/td_d2/d2sim.py copied; only this line differs): the peers and the
reference masters (sd_ref, iec_ref) are generators that speak one small protocol; this module runs them on resolved
lines without any chip, for the offline tests, the synthetic dumps of the calibration and the row durations. The
cocotb glue d2bench.py runs the same generators on the pads of tb_host. Standard library plus test/judges/vcd1.py.

Agent protocol (times in whole ns):
  yield ("delay", NS)                 NS >= 1; afterwards the agent may drive
  ok = yield ("edge", LINE, V, TMO)   the first change of LINE to V at a time >= the time of the yield if the agent
                                      may drive (it comes from a delay), > that time if it comes from an edge or a
                                      level wait; TMO ns or None; ok False on the time-out
  ok = yield ("level", PRED, TMO)     PRED() true on the settled levels, looked at once at the end of the current
                                      time step and then after every change; ok False on the time-out (a change in
                                      the time step of the time-out still counts)
  io.set(LINE, V)   drive: push-pull 0 / 1 / None (released); open drain True (pull) / False (released). Only after
                    a delay: an agent never drives in the time step of the edge it reacts to (the smallest reaction
                    is 1 ns, on the bench as here)
  io.get(LINE)      the settled level: after a delay the level before this time step, after an edge the new level
  io.was(LINE)      the level before the time step of the last change
  io.now()          ns

Lines: {NAME: ("pp", pull level, pad)} or {NAME: ("od", pad)}. Sources: "chip" (a reference master standing where
the chip is) and "peer". A push-pull line shows the chip's value while the chip drives, else the peer's, else the
pull level. pad_wave() gives the run as the pad view the judges read (uio_oe_J / uio_out_J = the chip source,
uio_in_J = the outer level = the peer source)."""
import heapq
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import vcd1  # noqa: E402


class SimError(Exception):
    pass


class Bus:
    def __init__(self, lines):
        self.lines = dict(lines)
        self.drv = {}                          # (src, line) -> value
        self.cur = {n: self._resolve(n) for n in self.lines}
        self.prev = dict(self.cur)
        self.log = []                          # [t, src, line, value] of every drive that changes a source's drive
        self.changes = {n: [(0, v)] for n, v in self.cur.items()}
        self.t = 0

    def _resolve(self, n):
        k = self.lines[n]
        if k[0] == "od":
            return 0 if any(v for (s, ln), v in self.drv.items() if ln == n) else 1
        for src in ("chip", "peer"):
            v = self.drv.get((src, n))
            if v is not None:
                return v
        return k[1]

    def drive(self, src, n, v, t):
        if n not in self.lines:
            raise SimError(f"no line {n!r}")
        if self.lines[n][0] == "od":
            v = bool(v)
            old = bool(self.drv.get((src, n), False))
        else:
            if v not in (0, 1, None):
                raise SimError(f"push-pull drive {v!r}")
            old = self.drv.get((src, n))
        if v != old:
            self.drv[(src, n)] = v
            self.log.append([t, src, n, v])

    def settle(self, t):
        new = {n: self._resolve(n) for n in self.lines}
        if new != self.cur:
            self.prev, self.cur = self.cur, new
            for n, v in new.items():
                if self.changes[n][-1][1] != v:
                    self.changes[n].append((t, v))
            return True
        return False


class Io:
    def __init__(self, sim, src):
        self.sim, self.src, self.may_drive = sim, src, True

    def set(self, line, v):
        if not self.may_drive:
            raise SimError(f"{self.src} drives {line} in the time step of the edge it reacts to")
        self.sim.bus.drive(self.src, line, v, self.sim.t)

    def get(self, line):
        return self.sim.bus.cur[line]

    def was(self, line):
        return self.sim.bus.prev[line]

    def now(self):
        return self.sim.t


class Sim:
    def __init__(self, lines):
        self.bus, self.t, self.q, self.seq = Bus(lines), 0, [], 0
        self.waits, self.agents, self.errors = [], [], []

    def io(self, src):
        return Io(self, src)

    def add(self, name, gen, io, t0=0):
        a = {"name": name, "gen": gen, "io": io, "done": False}
        self.agents.append(a)
        self._timer(t0, a, None)
        return a

    def _timer(self, t, a, w):
        self.seq += 1
        heapq.heappush(self.q, (t, self.seq, a, w))

    def _step(self, a, val):
        """resume the agent; file its next wait"""
        try:
            cmd = a["gen"].send(val)
        except StopIteration:
            a["done"] = True
            return
        except Exception as e:  # noqa: BLE001 - an agent's error is the run's result
            a["done"] = True
            self.errors.append(f"{a['name']}: {type(e).__name__}: {e}")
            return
        io = a["io"]
        if cmd[0] == "delay":
            if not isinstance(cmd[1], int) or cmd[1] < 1:
                raise SimError(f"{a['name']}: delay {cmd[1]!r}")
            self._timer(self.t + cmd[1], a, None)
        elif cmd[0] in ("edge", "level"):
            tmo = cmd[3] if cmd[0] == "edge" else cmd[2]
            w = {"a": a, "cmd": cmd, "t_min": self.t if io.may_drive else self.t + 1,
                 "t_end": None if tmo is None else self.t + tmo, "live": True,
                 "first": cmd[0] == "level"}
            self.waits.append(w)
            if w["t_end"] is not None:
                self._timer(w["t_end"], a, w)
        else:
            raise SimError(f"{a['name']}: yield {cmd!r}")

    def run(self, t_max):
        """run until no agent can move or the next event is after t_max; -> the time reached"""
        bus, first = self.bus, True
        while True:
            if not first:
                while self.q and self.q[0][3] is not None and not self.q[0][3]["live"]:
                    heapq.heappop(self.q)
                if not self.q or self.q[0][0] > t_max:
                    return self.t
                t = self.q[0][0]
                if t < self.t:
                    raise SimError("time went back")
                self.t = bus.t = t
                bus.prev = dict(bus.cur)       # the levels before this time step
                due = []
                while self.q and self.q[0][0] == t:
                    _, _, a, w = heapq.heappop(self.q)
                    if w is None:
                        due.append(a)
                for a in due:                  # phase A: delays that end now; these agents see the old levels
                    a["io"].may_drive = True
                    self._step(a, None)
            first = False
            changed = bus.settle(self.t)       # phase B: the levels of this time step, then the waits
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

    def pad_wave(self, end):
        """the run as a pad view (vcd1.Wave; names of adapter.pad_wave)"""
        ch = {}
        for k in range(5):
            ch[f"ui_in_{k}"] = [(0, 0)]
        for k in range(7):
            ch[f"uo_out_{k}"] = [(0, 0)]
        pads = {}
        for n, k in self.bus.lines.items():
            pads[k[-1]] = (n, k)
        for j in range(8):
            oe, out, ext = [(0, 0)], [(0, 0)], [(0, 1)]
            if j in pads:
                n, k = pads[j]
                od = k[0] == "od"
                ext = [(0, 1 if od else k[1])]
                for t, src, ln, v in self.bus.log:
                    if ln != n:
                        continue
                    if src == "chip":
                        oe.append((t, 1 if (v if od else v is not None) else 0))
                        if not od and v is not None:
                            out.append((t, v))
                    else:
                        ext.append((t, (0 if v else 1) if od else (k[1] if v is None else v)))
            for nm, c in ((f"uio_oe_{j}", oe), (f"uio_out_{j}", out), (f"uio_in_{j}", ext)):
                o = []
                for t, v in sorted(c, key=lambda x: x[0]):
                    if o and o[-1][0] == t:
                        o[-1] = (t, v)
                    elif not o or o[-1][1] != v:
                        o.append((t, v))
                o2 = []
                for t, v in o:
                    if not o2 or o2[-1][1] != v:
                        o2.append((t, v))
                ch[nm] = o2
        return vcd1.Wave(ch, end)
