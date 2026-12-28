#!/usr/bin/env python3
"""G-D autonomy check (design v1:279; rules: docs/plans/w9/gd/DRAFT.md §3; W9-GD item 3). Standard library only,
plus test/judges/vcd1.py for scalar VCD input.

Two runs A and B of the same firmware and the same scripted host; only the peer differs. With the declared peer
inputs and protocol outputs (DECL.json):
  E = first time a declared peer input differs between A and B
  R = first time a declared protocol output's drive differs (uio_k: Z when uio_oe_k = 0, else uio_out_k)
  H = first time a host pin (ui_in_5 MOSI, ui_in_6 CS_n, ui_in_7 SCK) differs
  J = first time an undeclared input differs (ui_in_0..4 / uio_in_0..7 not in peer_inputs, and rst_n if recorded;
      uio_in_k only while the chip drives the pad in neither run, uio_oe_k = 0 in A and B; oe X reads as X)
  PASS iff A1 E exists, A2 R exists, A3 E < R, A4 no H or H > R, and no J or J > R, A5 (R - E) / bit_time <= K_AUTO,
  A6 U_A, U_B <= X_LINK, A7 every counted host frame has a whole number of bytes and each run's protocol window
  has positive length. U = sum of (8 d_spi bytes + g_cycles) * clock_period over host frames [CS_n fall, CS_n rise)
  that overlap the protocol window, over the window's length with every idle gap capped at GAP_BITS bit times
  (isa §10.7.1 formula). The clock period is CLOCK_PERIOD_NS (40 MHz product clock, tt/info.yaml).
  r4 (DRAFT §3.1-§3.3, Q10): T_rel = the last time rst_n becomes 1 (0 if it is 1 throughout); the protocol window
  starts at the first declared-pin change after T_rel. Bench convention, checked per run as A7 (a harness failure,
  not a pass): the recording has rst_n and rst_n is 1 at its end; it has the bench start mark S (VCD wire
  bench_start rising once; pin-log line 'start N'), S >= T_rel, and no declared pin changes in (T_rel, S). A run
  without T_rel gets no U.

Usage: autonomy.py --decl DECL.json --a RUN_A --b RUN_B --format vcd|pinlog [--k K] [--x X] [--gap G] [--clock NS]
Exit 0 PASS, 1 FAIL ("FAIL A<n>: ..." lines, then "VERDICT: FAIL"), 2 input error ("ERROR: ...").
--k (bit times), --x (a fraction: 0.3 = 30 %), --gap (bit times), --clock (ns) are for calibration only; the
verdict is then marked "(calibration values, not the gate)".
"""
import argparse
import bisect
import json
import math
import pathlib
import sys
from fractions import Fraction

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "test" / "judges"))
import vcd1  # noqa: E402

# Proposed second-freeze values (DRAFT §3.4), to be approved at A5
K_AUTO = Fraction(8)
X_LINK = Fraction(3, 10)
GAP_BITS = Fraction(64)
CLOCK_PERIOD_NS = Fraction(25)  # 40 MHz (tt/info.yaml clock_hz)

HOST_PINS = ("ui_in_5", "ui_in_6", "ui_in_7")  # MOSI, CS_n, SCK (isa §9.3)
PEER_NAMES = tuple(f"ui_in_{k}" for k in range(5)) + tuple(f"uio_in_{j}" for j in range(8))
OUT_NAMES = tuple(f"uo_out_{k}" for k in range(7)) + tuple(f"uio_{j}" for j in range(8))
X = "X"
Z = "Z"
DRIVEN = "D"


class InputError(Exception):
    pass


# ---------------------------------------------------------------- signals: change lists [(t, v)], first at t = 0
class Sig:
    def __init__(self, changes):
        self.ch = changes
        self.times = [t for t, _ in changes]

    def at(self, t):
        return self.ch[bisect.bisect_right(self.times, t) - 1][1]

    def changes_after_zero(self):
        return [t for t, _ in self.ch[1:]]


def _compress(pairs):
    out = []
    for t, v in pairs:
        if out and out[-1][0] == t:
            out[-1] = (t, v)
            if len(out) > 1 and out[-2][1] == v:
                out.pop()
        elif not out or out[-1][1] != v:
            out.append((t, v))
    return out


def combine(sigs, fn):
    times = sorted({t for s in sigs for t in s.times})
    return Sig(_compress([(t, fn(*(s.at(t) for s in sigs))) for t in times]))


def uio_drive(oe, out):
    return combine([oe, out], lambda e, o: Z if e == 0 else (X if e == X else o))


def uio_outside(oe, pad):
    """What the outside drives on a uio pad: the pad level while the chip does not drive it, else DRIVEN."""
    return combine([oe, pad], lambda e, v: v if e == 0 else (X if e == X else DRIVEN))


class Recording:
    def __init__(self, sigs, end, start=None):
        self.sigs, self.end, self.start = sigs, end, start  # start: the bench start mark S (r4), None if absent

    def sig(self, name):
        if name not in self.sigs:
            raise InputError(f"the recording has no signal {name}")
        return self.sigs[name]

    def output(self, pad):
        if pad.startswith("uio_"):
            j = pad[4:]
            return uio_drive(self.sig(f"uio_oe_{j}"), self.sig(f"uio_out_{j}"))
        return self.sig(pad)


def load_vcd(path):
    try:
        w = vcd1.parse_file(path)
    except (vcd1.VcdError, OSError, UnicodeDecodeError) as e:
        raise InputError(f"{path}: {e}") from None
    sigs = {n: Sig([(Fraction(t), v) for t, v in w.changes(n)]) for n in w.names()}
    start = None
    if "bench_start" in sigs:
        ch = sigs["bench_start"].ch
        if ch[0][1] != 0 or len(ch) > 2:
            raise InputError(f"{path}: bench_start must be 0 at time 0 and change at most once, to 1 (DRAFT §3.1 r4)")
        if len(ch) == 2:
            start = ch[1][0]
    return Recording(sigs, Fraction(w.end_time), start)


PINLOG_FIELDS = (("ui_in", 0), ("uio_in", 1), ("uo_out", 2), ("uio_out", 3), ("uio_oe", 4))


def load_pinlog(path, period):
    rows, n_end, n_start = [], None, None
    try:
        with open(path) as fh:
            for lineno, line in enumerate(fh, 1):
                t = line.split()
                if not t or t[0].startswith("#"):
                    continue
                if n_end is not None:
                    raise InputError(f"{path}:{lineno}: text after the 'end' line")
                if t[0] == "end":
                    if len(t) != 2 or not t[1].isdigit():
                        raise InputError(f"{path}:{lineno}: bad end line")
                    n_end = int(t[1])
                    continue
                if t[0] == "start":
                    if len(t) != 2 or not t[1].isdigit():
                        raise InputError(f"{path}:{lineno}: bad start line")
                    if n_start is not None:
                        raise InputError(f"{path}:{lineno}: a second start line")
                    n_start = int(t[1])
                    continue
                if len(t) != 7 or not t[0].isdigit():
                    raise InputError(f"{path}:{lineno}: bad pin-log line {line.strip()!r}")
                c = int(t[0])
                if rows and c <= rows[-1][0]:
                    raise InputError(f"{path}:{lineno}: cycle {c} does not increase")
                if not rows and c != 0:
                    raise InputError(f"{path}:{lineno}: the first line is cycle {c}, not 0")
                vals = []
                for f in t[1:7]:
                    try:
                        v = int(f, 16)
                        if not 0 <= v <= 0xFF:
                            raise ValueError
                    except ValueError:
                        v = None  # X/Z anywhere in the field: the whole field is X (as test/rec/capture.py)
                    vals.append(v)
                rows.append((c, vals))
    except (OSError, UnicodeDecodeError) as e:
        raise InputError(f"{path}: {e}") from None
    if n_end is None:
        raise InputError(f"{path}: no 'end' line (the run did not finish its log)")
    if not rows or rows[-1][0] >= n_end:
        raise InputError(f"{path}: 'end {n_end}' does not follow the last logged cycle")
    sigs = {}
    for base, idx in PINLOG_FIELDS:
        for bit in range(8):
            pairs = [(c * period, X if vals[idx] is None else (vals[idx] >> bit) & 1) for c, vals in rows]
            sigs[f"{base}_{bit}"] = Sig(_compress(pairs))
    sigs["rst_n"] = Sig(_compress([(c * period, X if vals[5] is None else vals[5] & 1) for c, vals in rows]))
    return Recording(sigs, n_end * period, None if n_start is None else n_start * period)


# ---------------------------------------------------------------- measurements
def first_difference(a, b, span_end):
    for t in sorted(set(a.times) | set(b.times)):
        if t >= span_end:
            return None
        if a.at(t) != b.at(t):
            return t
    return None


def first_over(named_pairs, span_end):
    best = None
    for name, a, b in named_pairs:
        t = first_difference(a, b, span_end)
        if t is not None and (best is None or t < best[0]):
            best = (t, name)
    return best


def declared_changes(rec, peers, outs):
    """[(t, name)] of every change (t > 0) of a declared peer input or output drive, sorted."""
    return sorted((t, n) for n, s in [(p, rec.sig(p)) for p in peers] + [(o, rec.output(o)) for o in outs]
                  for t in s.changes_after_zero())


def bench_convention(rec, peers, outs, tag):
    """r4: (T_rel or None, [A7 messages]) for one run."""
    rst = rec.sigs.get("rst_n")
    if rst is None:
        return None, [f"A7: run {tag}: harness: the recording has no rst_n (DRAFT §3.1 r4)"]
    if rst.ch[-1][1] != 1:
        return None, [f"A7: run {tag}: harness: rst_n is {rst.ch[-1][1]} at the end of the recording, not 1 "
                      "(no reset release)"]
    t_rel = rst.ch[-1][0]  # change lists hold no repeated values: the last entry is the last change to 1
    if rec.start is None:
        return t_rel, [f"A7: run {tag}: harness: no bench start mark (VCD wire bench_start, pin-log line 'start N')"]
    if rec.start < t_rel:
        return t_rel, [f"A7: run {tag}: harness: the start mark at {fmt_ns(rec.start)} precedes the reset release "
                       f"at {fmt_ns(t_rel)}"]
    late = [(t, n) for t, n in declared_changes(rec, peers, outs) if t_rel < t < rec.start]
    if late:
        return t_rel, [f"A7: run {tag}: harness: declared pin {late[0][1]} changes at {fmt_ns(late[0][0])}, after the "
                       f"reset release at {fmt_ns(t_rel)} and before the start mark at {fmt_ns(rec.start)} "
                       "(pull-ups and idle levels belong before the release)"]
    return t_rel, []


def protocol_window(rec, peers, outs, cap, after):
    times = sorted({t for t, _ in declared_changes(rec, peers, outs) if t > after})
    if len(times) < 2:
        return None
    length = sum(min(t1 - t0, cap) for t0, t1 in zip(times, times[1:]))
    return times[0], times[-1], length


def host_frames(rec):
    """[(start, end, rising SCK edges)]: a frame is [CS_n becoming 0 (or 0 at time 0), CS_n leaving 0 or the end)."""
    cs, sck = rec.sig("ui_in_6"), rec.sig("ui_in_7")
    frames, start = [], None
    bounds = []
    for t, v in cs.ch:
        if v == 0 and start is None:
            start = t
        elif v != 0 and start is not None:
            bounds.append((start, t))
            start = None
    if start is not None:
        bounds.append((start, rec.end))
    rises = [t for (t, v), (_, pv) in zip(sck.ch[1:], sck.ch) if v == 1 and pv == 0]
    for s, e in bounds:
        frames.append((s, e, bisect.bisect_left(rises, e) - bisect.bisect_left(rises, s)))
    return frames


def occupancy(rec, window, d_spi, g_cycles, period):
    w0, w1, length = window
    cost, bad = Fraction(0), []
    for s, e, n_rise in host_frames(rec):
        if s <= w1 and e > w0:
            if n_rise % 8:
                bad.append((s, n_rise))
            nbytes = math.ceil(Fraction(n_rise, 8))
            cost += (8 * d_spi * nbytes + g_cycles) * period
    return cost / length, bad


# ---------------------------------------------------------------- declaration
def _pos_number(d, key):
    v = d.get(key)
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v <= 0:
        raise InputError(f"declaration: {key} must be a positive number")
    return Fraction(str(v))


def load_decl(path):
    try:
        with open(path) as fh:
            d = json.load(fh)
    except (OSError, ValueError, UnicodeDecodeError) as e:
        raise InputError(f"declaration {path}: {e}") from None
    if not isinstance(d, dict):
        raise InputError("declaration: not a JSON object")
    for key in ("protocol", "reaction"):
        if not isinstance(d.get(key), str) or not d[key].strip():
            raise InputError(f"declaration: {key} must be a non-empty string")
    bit, period = _pos_number(d, "bit_time_ns"), _pos_number(d, "clock_period_ns")
    lists = {}
    for key, allowed in (("peer_inputs", PEER_NAMES), ("chip_outputs", OUT_NAMES)):
        v = d.get(key)
        if not isinstance(v, list) or not v or not all(isinstance(x, str) for x in v):
            raise InputError(f"declaration: {key} must be a non-empty list of names")
        bad = [x for x in v if x not in allowed]
        if bad:
            raise InputError(f"declaration: {key} has names outside {allowed[0]}..{allowed[-1]} "
                             f"(host pins and MISO uo_out_7 are never allowed): {bad}")
        if len(set(v)) != len(v):
            raise InputError(f"declaration: {key} names a pad twice")
        lists[key] = v
    d_spi = d.get("d_spi", 8)
    g = d.get("g_cycles", 12)
    if isinstance(d_spi, bool) or not isinstance(d_spi, int) or d_spi < 8:
        raise InputError("declaration: d_spi must be an integer >= 8 (isa §10.8.1)")
    if isinstance(g, bool) or not isinstance(g, int) or g < 0:
        raise InputError("declaration: g_cycles must be a non-negative integer")
    return d, bit, period, lists["peer_inputs"], lists["chip_outputs"], d_spi, g


# ---------------------------------------------------------------- the check
def fmt_ns(t):
    return f"{float(t):.3f}".rstrip("0").rstrip(".") + " ns"


def undeclared_inputs(rec, peers):
    """[(name, signal)] of the undeclared inputs present in rec, and the names missing from it."""
    out, missing = [], []
    for name in PEER_NAMES:
        if name in peers:
            continue
        if name not in rec.sigs:
            missing.append(name)
        elif name.startswith("uio_in_") and f"uio_oe_{name[7:]}" in rec.sigs:
            out.append((name, uio_outside(rec.sigs[f"uio_oe_{name[7:]}"], rec.sigs[name])))
        else:
            out.append((name, rec.sigs[name]))
    if "rst_n" in rec.sigs:
        out.append(("rst_n", rec.sigs["rst_n"]))
    return out, missing


def mask_driven(sa, sb):
    """The pair (A, B) with every stretch where either run drives the pad (DRIVEN) made equal in both."""
    same = "same"
    pick = lambda i: (lambda u, v: same if DRIVEN in (u, v) else (u, v)[i])
    return combine([sa, sb], pick(0)), combine([sa, sb], pick(1))


def check(decl_path, path_a, path_b, form, k=None, x=None, gap=None, clock=None):
    calib = any(v is not None for v in (k, x, gap, clock))
    clock = CLOCK_PERIOD_NS if clock is None else clock
    d, bit, period, peers, outs, d_spi, g = load_decl(decl_path)
    if period != clock:
        raise InputError(f"declaration: clock_period_ns is {float(period):g}, the product clock period is "
                         f"{float(clock):g} ns (40 MHz)")
    k = K_AUTO if k is None else k
    x = X_LINK if x is None else x
    gap = GAP_BITS if gap is None else gap
    if form == "vcd":
        a, b = load_vcd(path_a), load_vcd(path_b)
    else:
        a, b = load_pinlog(path_a, period), load_pinlog(path_b, period)
    for rec in (a, b):
        for name in HOST_PINS:
            rec.sig(name)
        for p in peers:
            rec.sig(p)
        for o in outs:
            rec.output(o)
    lines = [f"protocol: {d['protocol']}", f"reaction: {d['reaction']}",
             f"bit_time = {fmt_ns(bit)}, clock_period = {fmt_ns(period)}, d_spi = {d_spi}, g_cycles = {g}; "
             f"k_auto = {float(k):g}, x_link = {float(x) * 100:g} %, idle cap = {float(gap):g} bit times"]
    fails = []
    span = min(a.end, b.end)
    lines.append(f"common span [0, {fmt_ns(span)})")
    e = first_over([(p, a.sig(p), b.sig(p)) for p in peers], span)
    r = first_over([(o, a.output(o), b.output(o)) for o in outs], span)
    lines.append(f"E = {fmt_ns(e[0])} ({e[1]})" if e else "E: no declared peer input differs")
    lines.append(f"R = {fmt_ns(r[0])} ({r[1]})" if r else "R: no declared output drive differs")
    if not e:
        fails.append("A1: the peer was not perturbed (no declared peer input differs between A and B)")
    if not r:
        fails.append("A2: no reaction: the chip's protocol output drive is identical in A and B")
    if e and r:
        h = first_over([(p, a.sig(p), b.sig(p)) for p in HOST_PINS], span)
        lines.append(f"H = {fmt_ns(h[0])} ({h[1]})" if h else "H: host pins identical over the span")
        ua, miss_a = undeclared_inputs(a, peers)
        ub, miss_b = undeclared_inputs(b, peers)
        both = sorted(set(n for n, _ in ua) & set(n for n, _ in ub))
        sa, sb = dict(ua), dict(ub)
        j = first_over([(n, *mask_driven(sa[n], sb[n])) for n in both], span)
        lines.append(f"J = {fmt_ns(j[0])} ({j[1]})" if j else "J: undeclared inputs identical over the span")
        missing = sorted(set(miss_a) | set(miss_b) | (set(sa) ^ set(sb)))
        if missing:
            lines.append(f"NOTE: inputs not compared (absent from a recording): {' '.join(missing)}")
        lat = (r[0] - e[0]) / bit
        lines.append(f"L = {float(lat):g} bit times")
        if not e[0] < r[0]:
            fails.append(f"A3: the output drive differs at {fmt_ns(r[0])}, not after the peer difference at "
                         f"{fmt_ns(e[0])}")
        if h and not h[0] > r[0]:
            fails.append(f"A4: host pin {h[1]} differs at {fmt_ns(h[0])}, not after the reaction at {fmt_ns(r[0])} "
                         "(host in the loop)")
        if j and not j[0] > r[0]:
            fails.append(f"A4: undeclared input {j[1]} differs at {fmt_ns(j[0])}, not after the reaction at "
                         f"{fmt_ns(r[0])} (a channel outside the declared peer lines)")
        if e[0] < r[0] and lat > k:
            fails.append(f"A5: latency {float(lat):g} bit times > k_auto = {float(k):g}")
    for tag, rec in (("A", a), ("B", b)):
        t_rel, harness = bench_convention(rec, peers, outs, tag)
        fails += harness
        lines.append(f"run {tag}: T_rel = {fmt_ns(t_rel) if t_rel is not None else 'none'}, start mark = "
                     f"{fmt_ns(rec.start) if rec.start is not None else 'none'}")
        if t_rel is None:
            continue
        w = protocol_window(rec, peers, outs, gap * bit, t_rel)
        if w is None:
            fails.append(f"A7: run {tag}: the protocol window has no length (fewer than two change times)")
            continue
        u, bad = occupancy(rec, w, d_spi, g, period)
        lines.append(f"U_{tag} = {float(u) * 100:.3f} % over window [{fmt_ns(w[0])}, {fmt_ns(w[1])}], "
                     f"capped length {fmt_ns(w[2])}")
        for s, n in bad:
            fails.append(f"A7: run {tag}: host frame at {fmt_ns(s)} has {n} SCK rising edges, not whole bytes")
        if u > x:
            fails.append(f"A6: run {tag}: host-link occupancy {float(u) * 100:.3f} % > x_link = {float(x) * 100:g} %")
    lines += [f"FAIL {f}" for f in fails]
    suffix = " (calibration values, not the gate)" if calib else ""
    lines.append(("VERDICT: FAIL" if fails else "VERDICT: PASS") + suffix)
    return (1 if fails else 0), lines


def _fraction(text):
    try:
        v = Fraction(text)
    except (ValueError, ZeroDivisionError):
        raise argparse.ArgumentTypeError(f"not a number: {text!r}") from None
    if v <= 0:
        raise argparse.ArgumentTypeError("must be positive")
    return v


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--decl", required=True)
    ap.add_argument("--a", required=True)
    ap.add_argument("--b", required=True)
    ap.add_argument("--format", required=True, choices=("vcd", "pinlog"))
    ap.add_argument("--k", type=_fraction)
    ap.add_argument("--x", type=_fraction)
    ap.add_argument("--gap", type=_fraction)
    ap.add_argument("--clock", type=_fraction)
    args = ap.parse_args(argv)
    try:
        rc, lines = check(args.decl, args.a, args.b, args.format, args.k, args.x, args.gap, args.clock)
    except InputError as e:
        print(f"ERROR: {e}")
        return 2
    print("\n".join(lines))
    return rc


if __name__ == "__main__":
    sys.exit(main())
