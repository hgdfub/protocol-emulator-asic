#!/usr/bin/env python3
"""USB low-speed +/-1.5 % resampler and its rate check (W3 plan WP5b-0 item 10; design v1 Appendix B "USB 生成器":
ValentyUSB packet.py emits a nominal-rate symbol stream; the +/-1.5 % resampling is the author's, author check;
the actual rate measured from the waveform goes into the receipt). Standard library only.

resample(symbols, factor, t0): symbols J, K, 0 (SE0); symbol k starts at round(t0 + k * T), T = nominal / factor,
  nominal = 1e9 / 1.5e6 ns (each edge rounded once, so rounding never accumulates). The line is idle J before and
  after. Returns a judge-view Wave (usb_dp, usb_dm; __oe = 0: a host-side stimulus). The ValentyUSB alphabet is
  confirmed when it is vendored (WP5b-1).
measure(wave): rate factor nominal / T from the transitions (each interval a whole number of bits, k <= 7 with
  stuffing; T = sum of intervals / sum of k).
check(wave, requested, tol=0.0005): (|measured / requested - 1| <= tol, measured).
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import vcd1  # noqa: E402

NOMINAL_NS = 1e9 / 1.5e6
LEVELS = {"J": (0, 1), "K": (1, 0), "0": (0, 0)}


def resample(symbols, factor, t0):
    bad = set(symbols) - set(LEVELS)
    if bad:
        raise ValueError(f"unknown symbol(s) {sorted(bad)}; only J, K, 0")
    bit = NOMINAL_NS / factor
    dp, dm = [(0, 0)], [(0, 1)]
    for k, sym in enumerate(symbols + "J"):
        t = round(t0 + k * bit)
        p, m = LEVELS[sym]
        if dp[-1][1] != p:
            dp.append((t, p))
        if dm[-1][1] != m:
            dm.append((t, m))
    end = round(t0 + (len(symbols) + 8) * bit)
    zero = [(0, 0)]
    return vcd1.Wave({"usb_dp": dp, "usb_dm": dm, "usb_dp__oe": list(zero), "usb_dm__oe": list(zero),
                      "usb_dp__out": list(zero), "usb_dm__out": list(zero)}, end)


def measure(wave):
    times = sorted({t for n in ("usb_dp", "usb_dm") for t, _ in wave.changes(n)[1:]})
    tot_t = tot_k = 0
    for a, b in zip(times, times[1:]):
        k = round((b - a) / NOMINAL_NS)
        if k >= 1:
            tot_t += b - a
            tot_k += k
    if tot_k == 0:
        raise ValueError("no bit transitions to measure")
    return NOMINAL_NS / (tot_t / tot_k)


def check(wave, requested, tol=0.0005):
    got = measure(wave)
    return abs(got / requested - 1) <= tol, got
