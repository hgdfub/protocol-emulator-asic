#!/usr/bin/env python3
"""Low-speed USB line checks on the judge view (W3 plan WP5b-0 items 2, 3, 4). Standard library only.

Judge view (contract C2b): usb_dp, usb_dm (bus level, resolved), usb_dp__oe, usb_dm__oe (the chip's own drive).
Low speed: J = (dp 0, dm 1), K = (dp 1, dm 0), SE0 = (0, 0), SE1 = (1, 1); idle is J. A segment is driven by the
device when either __oe is 1, otherwise by the host (or idle).

item 2, tx_findings (author check, design v1 §7 G-C; isa.md §6.12.2 EOP slots SE0, SE0, J): per device packet,
  - mean bit time T from the J/K transitions before the final SE0: each interval between transitions is a whole
    number k of bits (k <= 7 with bit stuffing, so k = round(interval / nominal) is unambiguous at <= 1.6 %);
    T = sum(intervals) / sum(k); rate deviation = nominal / T - 1 must be within +/-1.5 % (USB 2.0 low-speed
    TDRATE; calibration point +1.6 % red, design v1 §6.2);
  - with clk_ns given: every J/K transition and the SE0 start lies within 1 cycle (+1 ns for ns rounding) of the
    least-squares line fitted to them (isa.md §6.15 table "single-edge jitter <= 1 cycle", §7.3.2, §10.4.3, read
    literally as the UART judge n1 does, ruling N1-1: owner 2026-12-17, W9-Q8 (a); before that ruling the check
    took the spread max - min of the residuals, which a device meeting isa §2.6 exactly can exceed); added after
    channel-2 case 2/r08, one bit cell 10 cycles long, which the mean rate does not see;
  - the packet ends with one SE0 of 2 bit times (T) and a J of 1 bit time before the device releases the bus;
    tolerance 0.1 bit each; an SE0 anywhere else in the packet is a finding.
item 3, turnaround_findings (isa.md §6.14.2, window frozen at A1): from the host EOP's SE0->J (end of the last
  host-driven SE0 before the device packet) to the device's first J->K, in nominal bit times, rounded to 1e-6,
  must be in [2, 7.44).
item 4, keepalive_findings (spec-derived, design v1 §7 G-C): a host SE0 with no host K since the previous host SE0
  is a keep-alive EOP; from its end until the next host K the device must not drive the bus at all (any __oe = 1).
Each function returns a list of findings (empty = pass).
"""

STATES = {(0, 1): "J", (1, 0): "K", (0, 0): "0", (1, 1): "SE1"}
RATE_TOL = 0.015
SLOT_TOL = 0.1


def _segments(wave):
    names = ("usb_dp", "usb_dm", "usb_dp__oe", "usb_dm__oe")
    ch = {n: wave.changes(n) for n in names}
    times = sorted({t for n in names for t, _ in ch[n]})
    segs = []
    for i, t in enumerate(times):
        dp, dm = wave.value_at("usb_dp", t), wave.value_at("usb_dm", t)
        drv = "d" if (wave.value_at("usb_dp__oe", t) or wave.value_at("usb_dm__oe", t)) else "h"
        st = STATES[(dp, dm)]
        if segs and segs[-1][2] == st and segs[-1][3] == drv:
            continue
        if segs:
            segs[-1][1] = t
        segs.append([t, None, st, drv])
    if segs:
        segs[-1][1] = max(wave.end_time, segs[-1][0])
    return [tuple(s) for s in segs]


def _device_packets(segs):
    pkts, cur = [], []
    for s in segs:
        if s[3] == "d":
            cur.append(s)
        elif cur:
            pkts.append(cur)
            cur = []
    if cur:
        pkts.append(cur)
    return pkts


def tx_findings(wave, bit_ns, clk_ns=None):
    out = []
    for p in _device_packets(_segments(wave)):
        t0 = p[0][0]
        se0 = [i for i, s in enumerate(p) if s[2] == "0"]
        if not se0:
            out.append(f"device packet at {t0} ns: no EOP (no SE0)")
            continue
        last = se0[-1]
        if len(se0) > 1:
            out.append(f"device packet at {t0} ns: SE0 before the end of the packet at {p[se0[0]][0]} ns")
        marks = [s[0] for s in p[:last] if s[2] in ("J", "K")] + [p[last][0]]
        tot_t = tot_k = 0
        for a, b in zip(marks, marks[1:]):
            k = round((b - a) / bit_ns)
            if k >= 1:
                tot_t += b - a
                tot_k += k
        if tot_k == 0:
            out.append(f"device packet at {t0} ns: no bit transitions to measure")
            continue
        t_bit = tot_t / tot_k
        dev = bit_ns / t_bit - 1
        if abs(dev) > RATE_TOL:
            out.append(f"device packet at {t0} ns: rate {dev * 100:+.2f} % (allowed +/-1.50 %)")
        if clk_ns:
            idx, acc = [0], 0
            for a, b in zip(marks, marks[1:]):
                acc += round((b - a) / bit_ns)
                idx.append(acc)
            n = len(marks)
            mx, my = sum(idx) / n, sum(marks) / n
            sxx = sum((x - mx) ** 2 for x in idx)
            slope = sum((x - mx) * (y - my) for x, y in zip(idx, marks)) / sxx if sxx else t_bit
            res = [y - (my + slope * (x - mx)) for x, y in zip(idx, marks)]
            band = max(abs(r) for r in res)  # the farthest edge from the line (owner 2026-12-17, W9-Q8 (a))
            if band > clk_ns + 1:
                out.append(f"device packet at {t0} ns: single-edge jitter band: an edge {band:.0f} ns from the "
                           f"least-squares line (allowed 1 cycle = {clk_ns} ns)")
        se0_bits = (p[last][1] - p[last][0]) / t_bit
        if abs(se0_bits - 2) > SLOT_TOL:
            out.append(f"device packet at {t0} ns: SE0 lasts {se0_bits:.2f} bit (2 required)")
        j_bits = (p[last + 1][1] - p[last + 1][0]) / t_bit if last + 1 < len(p) and p[last + 1][2] == "J" else 0.0
        if abs(j_bits - 1) > SLOT_TOL:
            out.append(f"device packet at {t0} ns: J after the SE0 lasts {j_bits:.2f} bit (1 required)")
    return out


def turnaround_findings(wave, bit_ns, lo=2.0, hi=7.44):
    segs = _segments(wave)
    out = []
    for p in _device_packets(segs):
        t0 = p[0][0]
        tk = next((s[0] for s in p if s[2] == "K"), None)
        if tk is None:
            out.append(f"device packet at {t0} ns: no J->K")
            continue
        ends = [s[1] for s in segs if s[3] == "h" and s[2] == "0" and s[1] <= tk]
        if not ends:
            out.append(f"device packet at {t0} ns: no host EOP before it")
            continue
        ta = round((tk - ends[-1]) / bit_ns, 6)
        if not (lo <= ta < hi):
            out.append(f"device packet at {t0} ns: turnaround {ta:.2f} bit (window [{lo:g}, {hi:g}))")
    return out


def keepalive_findings(wave):
    out = []
    host_pkt = False
    ka_end = None
    for t0, t1, st, drv in _segments(wave):
        if drv == "h":
            if st == "K":
                host_pkt, ka_end = True, None
            elif st == "0":
                if host_pkt:
                    host_pkt = False
                else:
                    ka_end = t1
        elif ka_end is not None and t0 >= ka_end:
            out.append(f"device drives the bus at {t0} ns after a keep-alive EOP ending at {ka_end} ns")
            ka_end = None
    return out
