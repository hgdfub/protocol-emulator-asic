"""Synthetic pad views for the calibration of the tier-B B2 judges (docs/plans/w11/judge-b2/PROFILE.md §1-§5), written
from the profile values (not from any chip run): the NEC LED line with knobs at every threshold of N1-N8, receiver
stimuli from b2rows with one bit or one edge changed, X reads and pulse widths. cases() -> [case dict]; b2cal.py runs
them. Standard library and vcd1."""
import json

import vcd1
import b2prof as P
import b2rows

S_NS = 100000                 # the synthetic start mark: 4000 cycles after edge 0
CP, CH = 26325, 8775          # 1053 / 351 cycles: 38.0 kHz, duty 1/3 ([V] V4)
PADS = ([f"ui_in_{k}" for k in range(5)] + [f"uio_in_{j}" for j in range(8)] + [f"uo_out_{k}" for k in range(7)]
        + [f"uio_out_{j}" for j in range(8)] + [f"uio_oe_{j}" for j in range(8)])


def norm(ch):
    out = []
    for t, v in sorted(ch):
        if out and out[-1][0] == t:
            out[-1] = (t, v)
        elif not out or out[-1][1] != v:
            out.append((t, v))
    if len(out) > 1 and out[-1][1] == out[-2][1]:
        out.pop()
    return out


def wave(ch, end):
    out = {n: [(0, 0)] for n in PADS}
    for n, lst in ch.items():
        out[n] = norm([(0, 0)] + list(lst)) if lst and lst[0][0] != 0 else norm(lst)
    return vcd1.Wave(out, end)


# ---------------------------------------------------------------- NEC LED (PROFILE §1)
def burst(t, length, cp=CP, ch=CH, exact=True, last_period=None, stretch=False):
    """carrier pulses from t; exact: the last pulse ends at t + length, else every pulse ch wide and one pulse per
    period that starts inside the window; last_period: the last rise-to-rise interval.
    exact (fix 1, N13): every pulse is ch wide and the burst holds the whole number of periods nearest to cp that
    ends it at t + length, the periods equal to 1 ns (560 us: 22 pulses 26249 ns apart; 9 ms: 343 pulses 26290 ns
    apart). stretch = the form used up to r4: periods of exactly cp and the LAST pulse's width adjusted to end at
    t + length (4.4 to 30.7 us wide; the 9 ms leader's is 23.2 us): N13 forbids such a pulse, so it is kept only as
    the calibration case of N13"""
    if exact and stretch:
        n = int((length - ch / 2) // cp) + 1
        rises = [t + i * cp for i in range(n)]
        if last_period is not None and n >= 2:
            rises[-1] = rises[-2] + last_period
        ev = []
        for k, r in enumerate(rises):
            f = t + length if k == n - 1 else r + ch
            ev += [(r, 1), (f, 0)]
        return ev
    if exact:
        n = int(round((length - ch) / cp)) + 1
        if n < 2:
            return [(t, 1), (t + length, 0)]
        span = length - ch                                  # first rise to last rise
        if last_period is not None and n >= 3:
            head = span - last_period                       # first rise to the last rise but one: n - 2 periods
            rises = [t + (head * i) // (n - 2) for i in range(n - 1)] + [t + span]
        else:
            rises = [t + (span * i) // (n - 1) for i in range(n)]
        ev = []
        for r in rises:
            ev += [(r, 1), (r + ch, 0)]
        return ev
    ev = []
    i = 0
    while i * cp < length:
        ev += [(t + i * cp, 1), (t + i * cp + ch, 0)]
        i += 1
    return ev


def solid(t, length):
    """an LED that is on for the burst time without carrier (fix 1: the blind round's F1)"""
    return [(t, 1), (t + length, 0)]


def nec_led(t0, kind, words=(0x00FF, 0x00FF), leader=P.NEC_LEADER_NS, dist=None, bitd=None, blen=None, drop=None,
            shape=None, **bk):
    """one transmission: leader, then a repeat burst or 33 data bursts; bitd {bit: distance}; blen {burst index:
    length}; drop: a burst index left out (one edge pair missing); shape {burst index: f(start, length) -> LED
    changes} replaces that burst's carrier (fix 1)"""
    bl = [(t0, leader)]
    if kind == "R":
        bl.append((t0 + (dist or P.NEC_REPEAT_DIST_NS), P.NEC_BURST_NS))
    else:
        bits = b2rows.nec_bits(list(words))
        b = t0 + (dist or P.NEC_LEADER_DIST_NS)
        for i, x in enumerate(bits):
            bl.append((b, P.NEC_BURST_NS))
            b += (bitd or {}).get(i, P.NEC_D1_NS if x else P.NEC_D0_NS)
        bl.append((b, P.NEC_BURST_NS))
    ev = []
    for k, (s, ln) in enumerate(bl):
        if k == drop:
            continue
        if shape and k in shape:
            ev += shape[k](s, (blen or {}).get(k, ln))
            continue
        ev += burst(s, (blen or {}).get(k, ln), **bk)
    return ev


def ntx_wave(frame_kw=None, rep_kw=None, rep_at=P.NEC_PERIOD_NS, extra=(), oe=None, end=125000000):
    t0 = S_NS + 900000
    led = nec_led(t0, "F", **(frame_kw or {})) + nec_led(t0 + rep_at, "R", **(rep_kw or {})) + list(extra)
    return wave({"uio_out_0": led, "uio_oe_0": oe or [(0, 0), (S_NS + 500000, 1)]}, end)


def ntx_queued_wave(space, words=(0xA55A, 0xC33C), end=126000000):
    """r4 N11, row NTX-03: a frame, then the queued repeat whose leader starts `space` ns after the frame's final burst
    ends; space 0: the repeat's leader continues the final burst (one long burst)"""
    t0 = S_NS + 900000
    f = nec_led(t0, "F", words=words)
    fend = max(t for t, _ in f)
    r = nec_led(fend + space, "R")
    led = f[:-1] + r[1:] if space == 0 else f + r
    return wave({"uio_out_0": led, "uio_oe_0": [(0, 0), (S_NS + 500000, 1)]}, end)


# ---------------------------------------------------------------- receivers (PROFILE §2-§5)
def stim_wave(row, s_ns=S_NS, mutate=None, end=None):
    """the row's stimulus at s_ns; mutate(changes) -> changes (one bit, one edge)"""
    init, ch = b2rows.stimulus(row)
    if mutate:
        ch = sorted(mutate(list(ch)))
    lst = {p: [(0, v)] for p, v in init.items()}
    for t, p, v in ch:
        lst[p].append((s_ns + t, v))
    return wave(lst, end or s_ns + row["end_ns"])


def nec_mut_row(row, j, **kw):
    """the row with event j changed (e.g. addr) - the stimulus is built from it, the expectation from the original"""
    r = json.loads(json.dumps(row))
    r["events"][j].update(kw)
    return r


def drop_burst(row, j, k):
    """the stimulus of row without burst k of event j (one falling and one rising edge missing)"""
    s, e = b2rows.nec_bursts(row["events"][j])[k]
    gone = {(b2rows.snap(s), 0), (b2rows.snap(e), 1)}
    return lambda ch: [c for c in ch if (c[0], c[2]) not in gone]


def x_reads(row, xs, s_ns=S_NS, t0=100, t1=8000):
    return [{"t0_ns": s_ns + r["t"] + t0, "t1_ns": s_ns + r["t"] + t1, "x": x}
            for r, x in zip(b2rows.quad_plan(row)["reads"], xs)]


def x_values(row, start=0x1234):
    return [(start + r["count"]) % 65536 for r in b2rows.quad_plan(row)["reads"]]
