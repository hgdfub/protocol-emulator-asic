"""Change lists of one-bit lines: [(t_ns, v), ...], first entry at t = 0, times strictly ascending, values 0/1
alternating (W11-JUDGE-B1). Standard library only."""
import bisect


def norm(ch):
    """drop repeated values; raise on unordered times or a missing time-0 entry"""
    out = []
    for t, v in ch:
        if v not in (0, 1):
            raise ValueError(f"value {v!r} at {t} ns is not 0/1")
        if out and t < out[-1][0]:
            raise ValueError(f"change at {t} ns before {out[-1][0]} ns")
        if out and t == out[-1][0]:
            out[-1] = (t, v)
            if len(out) > 1 and out[-2][1] == v:
                out.pop()
            continue
        if not out or out[-1][1] != v:
            out.append((t, v))
    if not out or out[0][0] != 0:
        raise ValueError("a change list starts at t = 0")
    return out


def value_at(ch, t, strict=False):
    """the level at time t (changes at t included unless strict: then the level just before t)"""
    times = [x[0] for x in ch]
    i = bisect.bisect_left(times, t) if strict else bisect.bisect_right(times, t)
    if i == 0:
        raise ValueError(f"no value before {t} ns")
    return ch[i - 1][1]


def changes_in(ch, a, b, lo_open=True, hi_open=False):
    """change times t (t > 0) with a < t <= b (lo_open, not hi_open); bounds switch to closed/open as given"""
    out = []
    for t, _ in ch[1:]:
        if (t > a if lo_open else t >= a) and (t < b if hi_open else t <= b):
            out.append(t)
    return out


def edges(ch, rising=True):
    return [t for (t, v) in ch[1:] if v == (1 if rising else 0)]


def high_intervals(ch, end):
    """[(a, b)] where the line is 1; b = end if it stays 1"""
    out, start = [], None
    for t, v in ch:
        if v == 1 and start is None:
            start = t
        elif v == 0 and start is not None:
            out.append((start, t))
            start = None
    if start is not None:
        out.append((start, end))
    return out


def low_intervals(ch, end):
    return [(a, b) for a, b in high_intervals([(t, 1 - v) for t, v in ch], end)]


def gate(out, oe, undriven):
    """pad view: out while oe = 1, else the constant undriven"""
    times = sorted({t for t, _ in out} | {t for t, _ in oe})
    res = []
    for t in times:
        o, e = value_at(out, t), value_at(oe, t)
        res.append((t, o if e else undriven))
    return norm(res)
