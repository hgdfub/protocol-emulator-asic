"""Synthetic SSI judge views for the calibration of the G-D SSI judge (docs/plans/w11/judge-ssi/PROFILE.md §6
"Calibration"): each check red just outside its threshold and green just inside, built from PROFILE §1 alone.
Standard library only.

names() -> the case names; build(name) -> {"name", "what", "want": "green"|"red", "clk", "data", "end",
"positions", "s_ns", "sig": "equal"|"differs"} with change lists in ns; vcd_text(case) -> the judge-view VCD
(lines ssi_clk, ssi_data; 1 ns timescale; a last time stamp at the end). "sig" is what sigrok must give: the
expected words ("equal", every green case), other words ("differs"), or None (recorded, not asserted). A good file encodes the profile's
timing: CLOCK idle high, 25 falls and 25 rises per frame at T = 2000 ns, DATA up 0 -> 1 500 ns after S, bit k
100 ns after R_k, low 100 ns after R25 (if the LSB is 1), high at F25 + 20 us."""
import ssiprofile as P

S_NS = 5000
FIRST = P.FIRST_MIN_NS
GOOD = 0x5A3C96          # MSB 0, LSB 0
LSB1 = 0xEDCBA9          # MSB 1, LSB 1 (the fall after the LSB is visible)


def _frames(positions, first=FIRST, pause=P.TP_MIN_NS):
    out, f1 = [], S_NS + first
    for _ in positions:
        F = [f1 + k * P.T_NS for k in range(P.EDGES)]
        R = [f + P.HALF_NS for f in F]
        out.append((F, R))
        f1 = R[-1] + pause
    return out


def _clock(frames, skip=None):
    ch = [(0, 1)]
    for j, (F, R) in enumerate(frames):
        for k in range(P.EDGES):
            if skip == (j, k):
                continue
            ch += [(F[k], 0), (R[k], 1)]
    return ch


def _put(ch, t, v):
    if ch[-1][1] == v:
        return
    if t <= ch[-1][0]:
        raise ValueError(f"synthetic DATA change at {t} ns is not after {ch[-1][0]} ns")
    ch.append((t, v))


def _data(frames, positions, tv=100, tm=20000, at=None, drop=None, shift=0, flip=None, low=True, up=500):
    """at: {(frame, bit): t}; drop: {frame: t}; shift = 1 moves every bit one rising edge later; flip: (frame, bit)"""
    ch = [(0, 0)]
    _put(ch, S_NS + up, 1)
    for j, ((F, R), p) in enumerate(zip(frames, positions)):
        if flip and flip[0] == j:
            p ^= 1 << (P.N_BITS - flip[1])
        for k in range(1, P.N_BITS + 1):
            src = k - shift
            if src < 1:
                continue
            _put(ch, (at or {}).get((j, k), R[k - 1] + tv), (p >> (P.N_BITS - src)) & 1)
        if low:
            _put(ch, (drop or {}).get(j, R[-1] + tv), 0)
            _put(ch, F[-1] + tm, 1)
    return ch


def _first_change_bit(p):
    """a bit k in 2..23 whose value differs from bit k - 1 (a DATA change at R_k)"""
    b = [(p >> (P.N_BITS - k)) & 1 for k in range(1, P.N_BITS + 1)]
    return next(k for k in range(2, P.N_BITS) if b[k - 1] != b[k - 2])


def _case(name, what, want, positions, frames=None, clk=None, data=None, sig="", end=None):
    frames = frames or _frames(positions)
    return {"name": name, "what": what, "want": want, "positions": positions, "s_ns": S_NS,
            "clk": clk or _clock(frames), "data": data or _data(frames, positions),
            "end": end or frames[-1][1][-1] + 60000, "sig": ("equal" if want == "green" else None) if sig == "" else sig}


def _catalogue():
    g = [GOOD]
    fr = _frames(g)
    F, R = fr[0]
    kc = _first_change_bit(GOOD)
    l1 = [LSB1]
    fr1 = _frames(l1)
    F1_, R1_ = fr1[0]
    b2b = [0x123456, 0xEDCBA9, 0x555555]
    frb = _frames(b2b)
    up0 = frb[0][0][-1] + 20000
    c = [
        _case("good-single", "good frame (SSI-01 position)", "green", g),
        _case("good-b2b", "three frames at the minimum pause 26 us", "green", b2b),
        _case("good-msb1-lsb1", "good frame 0xEDCBA9 (DATA falls after the LSB)", "green", l1),
        _case("good-zero", "good frame 0x000000", "green", [0]),
        _case("good-one", "good frame 0xFFFFFF", "green", [0xFFFFFF]),
        _case("tv-975", "every bit 975 ns after its rising edge (tv < T/2, inside)", "green", g,
              data=_data(fr, g, tv=975)),
        _case("tv-late", f"bit {kc} changes half a period late (at its sample edge F{kc + 1})", "red", g,
              data=_data(fr, g, at={(0, kc): R[kc - 1] + P.HALF_NS}), sig=None),
        _case("tv-early", f"bit {kc} changes 25 ns before its rising edge", "red", g,
              data=_data(fr, g, at={(0, kc): R[kc - 1] - 25})),
        _case("msb-second", "every bit one rising edge late (MSB at the second rising edge)", "red", g,
              data=_data(fr, g, shift=1), sig="differs"),
        _case("tm-14", "tm 14 us", "red", g, data=_data(fr, g, tm=14000)),
        _case("tm-26", "tm 26 us", "red", g, data=_data(fr, g, tm=26000)),
        _case("tm-14975", "tm 14.975 us (just below 15 us)", "red", g, data=_data(fr, g, tm=14975)),
        _case("tm-25025", "tm 25.025 us (just above 25 us)", "red", g, data=_data(fr, g, tm=25025)),
        _case("tm-15", "tm 15 us", "green", g, data=_data(fr, g, tm=15000)),
        _case("tm-25", "tm 25 us", "green", g, data=_data(fr, g, tm=25000)),
        _case("bit-flip", "bit 12 flipped", "red", g, data=_data(fr, g, flip=(0, 12)), sig="differs"),
        _case("clock-missing", "one clock pulse (F13, R13) missing", "red", g, clk=_clock(fr, skip=(0, 12)),
              sig="differs"),
        _case("drop-f25", "DATA falls at the last falling edge F25 (the LSB's sample edge)", "red", l1,
              data=_data(fr1, l1, drop={0: F1_[-1]}), sig=None),
        _case("drop-f25+25", "DATA falls 25 ns after F25", "green", l1, data=_data(fr1, l1, drop={0: F1_[-1] + 25})),
        _case("drop-r25+975", "DATA falls 975 ns after R25", "green", l1,
              data=_data(fr1, l1, drop={0: R1_[-1] + 975})),
        _case("drop-r25+1000", "DATA falls T/2 after R25", "red", l1, data=_data(fr1, l1, drop={0: R1_[-1] + 1000})),
        _case("no-low", "DATA stays high after the LSB (silent stub on 0xFFFFFF)", "red", [0xFFFFFF],
              data=_data(_frames([0xFFFFFF]), [0xFFFFFF], low=False)),
        _case("latch-glitch", "DATA pulses low between F1 and R1", "red", g,
              data=sorted(_data(fr, g) + [(F[0] + 200, 0), (F[0] + 400, 1)])),
        _case("idle-glitch", "DATA pulses low between two frames", "red", b2b,
              data=sorted(_data(frb, b2b) + [(up0 + 2000, 0), (up0 + 2500, 1)])),
        _case("double-change", "two DATA changes in one bit window", "red", g,
              data=sorted(_data(fr, g) + [(R[_same_bit(GOOD) - 1] + 100, 1 - _lvl(GOOD, _same_bit(GOOD))),
                                           (R[_same_bit(GOOD) - 1] + 200, _lvl(GOOD, _same_bit(GOOD)))])),
        _case("low-at-f1", "DATA never rises after S: 0 at F1", "red", g, data=_no_powerup(fr, g), sig="differs"),
        _case("early-rise", "DATA rises 1 us before the start mark S (allowed, PROFILE r2 P15)", "green", g,
              data=_data(fr, g, up=-1000)),
        _case("power-up-twice", "DATA rises, falls and rises again before the first F1", "red", g,
              data=sorted(_data(fr, g) + [(S_NS + 1000, 0), (S_NS + 1200, 1)])),
    ]
    return {x["name"]: x for x in c}


def _lvl(p, k):
    return (p >> (P.N_BITS - k)) & 1


def _same_bit(p):
    return next(k for k in range(2, P.N_BITS) if _lvl(p, k) == _lvl(p, k - 1))


def _no_powerup(frames, positions):
    ch = [(0, 0)]
    for t, v in _data(frames, positions)[2:]:
        _put(ch, t, v)
    return ch


def names():
    return list(_catalogue())


def build(name):
    return _catalogue()[name]


def vcd_text(case):
    lines = ["$timescale 1ns $end", "$scope module judge $end", f"$var wire 1 ! {P.VIEW_CLK} $end",
             f"$var wire 1 \" {P.VIEW_DATA} $end", "$upscope $end", "$enddefinitions $end"]
    ev = {}
    for ident, ch in (("!", case["clk"]), ('"', case["data"])):
        for t, v in ch:
            ev.setdefault(t, []).append(f"{v}{ident}")
    for t in sorted(ev):
        lines.append(f"#{t}")
        if t == 0:
            lines += ["$dumpvars"] + ev[t] + ["$end"]
        else:
            lines += ev[t]
    if max(ev) < case["end"]:
        lines.append(f"#{case['end']}")
    return "\n".join(lines) + "\n"
