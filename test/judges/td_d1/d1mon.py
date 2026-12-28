#!/usr/bin/env python3
"""W11-JUDGE-D1 field monitor: what the gated carrier on COIL says, measured as PROFILE 1.3 defines it
(docs/plans/w11/judge-d1/PROFILE.md). Used on the dump by the judges (em_bus, t55_bus) and, through Live, by the bench
on the pad during the simulation. Standard library and d1util.

  a low longer than T is a field stop; its length is S = low - T/2
  the highs and lows between two stops are a burst; its field-on time is D = (first rise to last fall) + T/2
  C1 every high and every low that is not a stop is T/2 +- 25 ns; C2 every rise-to-rise time inside a burst is
  6,666.7 to 10,000 ns (PROFILE 1.4)"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import d1util as du  # noqa: E402

COIL = "uo_out_4"
C1_NS = 25
RR_MIN, RR_MAX = 6666.67, 10000        # ns: 150 kHz and 100 kHz (EM L85; ATA L2085)
MAX_FINDINGS = 6


def D(b, T):
    """field-on time of a burst (first rise, last fall), ns"""
    return b[1] - b[0] + T // 2


def S(s, T):
    """length of a stop (fall, rise), ns"""
    return s[1] - s[0] - T // 2


def measure(ch, end, T):
    """ch: the change list [(t_ns, v)] of COIL from edge 0, end: the end of the dump, T: the row's RF period (ns).
    -> on_at (the first time COIL is 1, None if never), bursts [(first rise, last fall)], stops [(fall, rise)]
    (stop i lies between burst i and burst i + 1), open_low ((fall, end) if the dump ends in a low longer than T),
    car (C1 and C2 findings), half_ns and rr_ns (smallest and largest half period and rise-to-rise time), level0"""
    half = T // 2
    m = {"on_at": None, "bursts": [], "stops": [], "open_low": None, "car": [], "half_ns": None, "rr_ns": None,
         "level0": ch[0][1], "edges": len(ch) - 1}
    car, halves, rrs = [], [], []
    b0 = lf = lr = None                    # the burst's first rise, the last fall, the last rise

    def c1(what, t, dur):
        halves.append(dur)
        if not du.within(dur, half - C1_NS, half + C1_NS):
            car.append(f"{what} of {dur} ns at {t} ns (C1: {half} +- {C1_NS} ns)")

    for t, v in ch:
        if v == 1:
            if b0 is None:
                m["on_at"] = b0 = t
            else:
                low = t - lf
                if low > T:
                    m["bursts"].append((b0, lf))
                    m["stops"].append((lf, t))
                    b0 = t
                else:
                    c1("a low", lf, low)
                    rrs.append(t - lr)
                    if not (RR_MIN - du.TOL <= t - lr <= RR_MAX + du.TOL):
                        car.append(f"carrier period of {t - lr} ns at {lr} ns (C2: {RR_MIN:.1f} to {RR_MAX} ns)")
            lr = t
        elif b0 is not None:
            c1("a high", lr, t - lr)
            lf = t
    if b0 is not None:
        m["bursts"].append((b0, lf if lf is not None and lf > b0 else b0))
        if ch[-1][1] == 0 and end - lf > T:
            m["open_low"] = (lf, end)
        elif ch[-1][1] == 1 and end - lr > half + C1_NS + du.TOL:
            car.append(f"COIL stays high from {lr} ns to the end of the run ({end} ns)")
    if len(car) > MAX_FINDINGS:
        car = car[:MAX_FINDINGS] + [f"... {len(car) - MAX_FINDINGS} more carrier findings"]
    m["car"] = car
    if halves:
        m["half_ns"] = (min(halves), max(halves))
    if rrs:
        m["rr_ns"] = (min(rrs), max(rrs))
    return m


class Live:
    """the bench-side monitor: fed one sample of the pad per clock cycle (the bench's pin log loop), it keeps the
    number of edges, the first rise and every low longer than T; times in clock cycles of the sample. The judge
    compares this record with the dump's (column rc)."""

    def __init__(self, per):
        self.per, self.prev, self.edges, self.first_rise, self.fall, self.stops = per, None, 0, None, None, []

    def sample(self, n, v):
        if v is None or v == self.prev:
            if self.prev is None and v is not None:
                self.prev = v
            return
        if self.prev is not None:
            self.edges += 1
            if v == 1:
                if self.first_rise is None:
                    self.first_rise = n
                if self.fall is not None and n - self.fall > self.per:
                    self.stops.append([self.fall, n])
            else:
                self.fall = n
        self.prev = v

    def report(self, off, pad):
        """off: the cycle (from edge 0) of sample 0; times in ns from edge 0: a change seen at sample n happened at
        the clock edge of cycle off + n"""
        c = (lambda n: None if n is None else (off + n) * du.CLK_NS) if off is not None else (lambda n: None)
        return {"pad": pad, "edges": self.edges, "first_rise": c(self.first_rise),
                "stops": [[c(a), c(b)] for a, b in self.stops]}


def live_findings(rec, m, ch):
    """the bench monitor's record against the dump (harness, column rc): the same number of edges, the first rise
    and every stop within one clock cycle"""
    if not isinstance(rec, dict):
        return ["no record of the bench monitor"]
    f = []
    if rec.get("edges") != len(ch) - 1:
        f.append(f"the bench monitor saw {rec.get('edges')} edges of COIL, the dump has {len(ch) - 1}")
    fr = next((t for t, v in ch[1:] if v == 1), None)
    a = rec.get("first_rise")
    if (a is None) != (fr is None) or (a is not None and abs(a - fr) > du.CLK_NS):
        f.append(f"the bench monitor saw the first rise at {a} ns, the dump has it at {fr} ns")
    st = rec.get("stops") or []
    if len(st) != len(m["stops"]):
        f.append(f"the bench monitor saw {len(st)} stops, the dump has {len(m['stops'])}")
    else:
        for (a0, a1), (b0, b1) in zip(st, m["stops"]):
            if abs(a0 - b0) > du.CLK_NS or abs(a1 - b1) > du.CLK_NS:
                f.append(f"the bench monitor saw a stop at {a0}..{a1} ns, the dump has {b0}..{b1} ns")
                break
    return f
