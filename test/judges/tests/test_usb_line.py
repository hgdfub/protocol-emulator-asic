"""Tests for test/judges/usb_line.py, the low-speed USB line checks of W3 plan WP5b-0:
 item 2  device transmit bit rate within +/-1.5 % of 1.5 Mb/s (calibration point +1.6 % red, design v1 §6.2) and
         "EOP = 2-bit SE0 + J" (design v1 §7 G-C; isa.md §6.12.2 EOP slots SE0, SE0, J), author check;
 item 3  turnaround at the pins, host EOP SE0->J to the device's J->K, in [2, 7.44) bit times (isa.md §6.14.2);
 item 4  nothing transmitted by the device after a keep-alive EOP until the next host packet (spec-derived).
Judge view (contract C2b): usb_dp, usb_dm resolved; usb_dp__oe / usb_dm__oe the chip's own drive.
Low speed: J = (dp 0, dm 1), K = (dp 1, dm 0), SE0 = (0, 0); idle is J.
Author's minimum examples only; formal calibration inputs come from channel 2.
Run: PYTHONDONTWRITEBYTECODE=1 python3 test/judges/tests/test_usb_line.py
"""
import math
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import usb_line  # noqa: E402
import vcd1  # noqa: E402

BIT = 1e9 / 1.5e6  # 666.67 ns
LV = {"J": (0, 1), "K": (1, 0), "0": (0, 0)}
SYNC = "KJKJKJKK"


def build(parts, t0=2000.0):
    """parts: list of (symbols, bit_ns, driver) with driver 'h' (host), 'd' (device) or 'i' (idle J, nobody),
    symbols a string of J/K/0 (or, for idle, a float number of bits). Returns a judge-view Wave."""
    dp, dm, oe = [(0, 0)], [(0, 1)], [(0, 0)]
    t = t0

    def put(lst, tt, v):
        tt = round(tt)
        if lst[-1][1] != v:
            if lst[-1][0] == tt:
                lst[-1] = (tt, v)
            else:
                lst.append((tt, v))
    for syms, bit, drv in parts:
        if drv == "i":
            put(dp, t, 0); put(dm, t, 1); put(oe, t, 0)
            t += syms * bit
            continue
        for s in syms:
            p, m = LV[s]
            put(dp, t, p); put(dm, t, m); put(oe, t, 1 if drv == "d" else 0)
            t += bit
    put(dp, t, 0); put(dm, t, 1); put(oe, t, 0)
    end = round(t + 20 * BIT)
    ch = {"usb_dp": dp, "usb_dm": dm, "usb_dp__oe": oe, "usb_dm__oe": list(oe),
          "usb_dp__out": [(0, 0)], "usb_dm__out": [(0, 0)]}
    return vcd1.Wave(ch, end)


HOST_IN = SYNC + "JKKJKJJK" + "KJJKJKKJJKJ" + "00"          # a host token, then its EOP SE0 SE0
DEV_DATA = SYNC + "JJKKJKJJKJKKJ" + "00J"                  # a device packet ending SE0 SE0 J


def reply(gap_bits, dev=DEV_DATA, dev_bit=BIT):
    # host packet, host EOP's J (1 bit, host-driven), idle, then the device packet
    return build([(HOST_IN, BIT, "h"), ("J", BIT, "h"), (gap_bits - 1, BIT, "i"), (dev, dev_bit, "d")])


class TxBitAndEop(unittest.TestCase):
    def test_nominal_packet_ok(self):
        self.assertEqual(usb_line.tx_findings(reply(3), BIT), [])

    def test_rate_plus_1_4_ok_and_minus_1_4_ok(self):
        for f in (1 / 1.014, 1 / 0.986):
            with self.subTest(f=f):
                self.assertEqual(usb_line.tx_findings(reply(3, dev_bit=BIT * f), BIT), [])

    def test_rate_plus_1_6_red(self):
        out = usb_line.tx_findings(reply(3, dev_bit=BIT / 1.016), BIT)
        self.assertEqual(len(out), 1)
        self.assertIn("rate +1.60 %", out[0])

    def test_rate_minus_1_6_red(self):
        out = usb_line.tx_findings(reply(3, dev_bit=BIT / 0.984), BIT)
        self.assertEqual(len(out), 1)
        self.assertIn("rate -1.60 %", out[0])

    def test_jitter_band_threshold(self):
        # minimum example added after calibration mutant c11 (band widened to 3 cycles) survived: channel 2 had only
        # a 10-cycle case. One edge moved 40 ns (2 cycles at 50 MHz) is red; moved 10 ns (half a cycle) is green.
        def shifted(ns):
            w = reply(3)
            ch = {n: w.changes(n) for n in w.names()}
            pk = [t for t, _ in ch["usb_dp"] if t > 20000][5]  # an edge inside the device packet
            for n in ("usb_dp", "usb_dm"):
                ch[n] = [(t + ns if t == pk else t, v) for t, v in ch[n]]
            return vcd1.Wave(ch, w.end_time)
        self.assertEqual(usb_line.tx_findings(shifted(10), BIT, clk_ns=20), [])
        out = usb_line.tx_findings(shifted(40), BIT, clk_ns=20)
        self.assertEqual(len(out), 1, out)
        self.assertIn("single-edge jitter band", out[0])

    def test_se0_three_bits_red(self):
        out = usb_line.tx_findings(reply(3, dev=SYNC + "JJKKJ" + "000J"), BIT)
        self.assertEqual(len(out), 1)
        self.assertIn("SE0 lasts 3.00 bit", out[0])

    def test_se0_one_bit_red(self):
        out = usb_line.tx_findings(reply(3, dev=SYNC + "JJKKJ" + "0J"), BIT)
        self.assertIn("SE0 lasts 1.00 bit", out[0])

    def test_no_j_after_se0_red(self):
        out = usb_line.tx_findings(reply(3, dev=SYNC + "JJKKJ" + "00"), BIT)
        self.assertIn("J after the SE0 lasts 0.00 bit", out[0])

    def test_se0_inside_packet_red(self):
        out = usb_line.tx_findings(reply(3, dev=SYNC + "JJ0KJ" + "00J"), BIT)
        self.assertTrue(any("SE0 before the end" in f for f in out), out)


class Turnaround(unittest.TestCase):
    def test_three_bits_ok(self):
        self.assertEqual(usb_line.turnaround_findings(reply(3), BIT), [])

    def test_bounds(self):
        for gap, ok in ((2.0, True), (1.95, False), (7.43, True), (7.44, False), (7.6, False)):
            with self.subTest(gap=gap):
                out = usb_line.turnaround_findings(reply(gap), BIT)
                self.assertEqual(out == [], ok, out)

    def test_lower_bound_inclusive_exact(self):
        # added after mutant s10 survived: with a 600 ns bit every time is a whole ns, so 2 bits is exactly 2.0
        b = 600.0
        w = build([(HOST_IN, b, "h"), ("J", b, "h"), (1, b, "i"), (DEV_DATA, b, "d")])
        self.assertEqual(usb_line.turnaround_findings(w, b), [])

    def test_second_device_packet_measured_from_host_eop(self):
        # added after mutant s12 survived: a device SE0 is not a host EOP; the second of two device packets
        # without a host packet in between is measured from the host EOP and is far outside the window
        w = build([(HOST_IN, BIT, "h"), ("J", BIT, "h"), (2, BIT, "i"), (DEV_DATA, BIT, "d"), (3, BIT, "i"),
                   (DEV_DATA, BIT, "d")])
        out = usb_line.turnaround_findings(w, BIT)
        self.assertEqual(len(out), 1, out)
        self.assertIn("turnaround", out[0])

    def test_reported_value(self):
        out = usb_line.turnaround_findings(reply(8), BIT)
        self.assertEqual(len(out), 1)
        self.assertIn("turnaround 8.00 bit", out[0])

    def test_device_packet_without_host_eop_red(self):
        w = build([(4, BIT, "i"), (DEV_DATA, BIT, "d")])
        self.assertTrue(any("no host EOP" in f for f in usb_line.turnaround_findings(w, BIT)))


class KeepAlive(unittest.TestCase):
    def test_silence_after_keepalive_ok(self):
        w = build([(10, BIT, "i"), ("00J", BIT, "h"), (30, BIT, "i")])
        self.assertEqual(usb_line.keepalive_findings(w), [])

    def test_device_k_after_keepalive_red(self):
        w = build([(10, BIT, "i"), ("00J", BIT, "h"), (4, BIT, "i"), ("K", BIT, "d")])
        out = usb_line.keepalive_findings(w)
        self.assertEqual(len(out), 1)
        self.assertIn("after a keep-alive", out[0])

    def test_reply_to_a_packet_is_not_after_keepalive(self):
        self.assertEqual(usb_line.keepalive_findings(reply(3)), [])

    def test_keepalive_then_host_packet_then_reply_ok(self):
        w = build([(10, BIT, "i"), ("00J", BIT, "h"), (5, BIT, "i"), (HOST_IN, BIT, "h"), ("J", BIT, "h"),
                   (2, BIT, "i"), (DEV_DATA, BIT, "d")])
        self.assertEqual(usb_line.keepalive_findings(w), [])

    def test_one_line_driven_after_keepalive_red(self):
        # added after mutant s18 survived: driving only D- (dm oe = 1, dp released) is driving the bus
        w = build([(10, BIT, "i"), ("00J", BIT, "h"), (30, BIT, "i")])
        t = 2000 + round(15 * BIT)
        ch = {n: w.changes(n) for n in w.names()}
        ch["usb_dm__oe"] = [(0, 0), (t, 1), (t + 700, 0)]
        out = usb_line.keepalive_findings(vcd1.Wave(ch, w.end_time))
        self.assertEqual(len(out), 1, out)
        self.assertIn("after a keep-alive", out[0])

    def test_drive_without_line_change_after_keepalive_red(self):
        # the device driving J (oe = 1, no visible change on the line) is still "sending"
        w = build([(10, BIT, "i"), ("00J", BIT, "h"), (4, BIT, "i"), ("JJ", BIT, "d")])
        out = usb_line.keepalive_findings(w)
        self.assertEqual(len(out), 1)
        self.assertIn("after a keep-alive", out[0])


# Owner ruling 2026-12-17, W9-Q8 (a): the single-edge jitter check reads isa.md §10.4.3 / §6.15 literally, as the UART
# judge n1 does (ruling N1-1): every J/K transition and the SE0 start lies within 1 cycle (+1 ns for ns rounding) of
# the least-squares line fitted to the packet's edges. The width of the residual spread (max - min) is not the measure.

# The U-01 DATA1 reply as the RTL sent it (W9-U run w9u-full2-20261217T052451Z), one symbol per bit cell, 102 cells.
U01 = "KJKJKJKKKKJJKJJKJJKJJKJKKJKJKJKJJJJJJJKKKKKKKJJJJJKJKJKJKJKKKKKKKJKKJKJKJKKJKJJKJKJKKKKJJKJKJJKKKKJ00J"
T0 = 24000  # device packet start: 3.0 bits after the host EOP's J (which ends at 22000 ns); a whole number of cycles


def dev_reply(segs, release):
    """reply(3)'s host part (IN token, EOP, 1-bit host J), then a device packet given as absolute (time_ns, symbol)
    segment starts, ending when the device releases the bus at `release`."""
    w = build([(HOST_IN, BIT, "h"), ("J", BIT, "h")])
    ch = {n: w.changes(n) for n in w.names()}
    for t, s in list(segs) + [(release, None)]:
        (p, m), o = (LV[s], 1) if s else ((0, 1), 0)
        for n, v in (("usb_dp", p), ("usb_dm", m), ("usb_dp__oe", o), ("usb_dm__oe", o)):
            if ch[n][-1][1] != v:
                ch[n].append((t, v))
    return vcd1.Wave(ch, release + round(20 * BIT))


def cells(syms, edges):
    """bit cell k is syms[k] from edges[k]; returns (merged segment starts, release time edges[len(syms)])."""
    segs = []
    for t, s in zip(edges, syms):
        if not segs or segs[-1][1] != s:
            segs.append((t, s))
    return segs, edges[len(syms)]


def nco_edges(n, clk, per, phase, t0=T0):
    """isa.md §2.6 / §7.3.2: bit tick k at the first clock at or after the ideal line phase + k * NCO_PER / 256 cycles
    (every tick within [0, 1) cycle after it)."""
    return [t0 + math.ceil(phase + k * per / 256) * clk for k in range(n + 1)]


def ls_reading(segs):
    """the test's own reading of isa.md §10.4.3 on one device packet: marks = every J/K transition before the final
    SE0, and the SE0 start; bit index = running sum of round(interval / BIT); returns (max - min, max |.|) of the
    residuals from the least-squares line through (index, time)."""
    last = max(i for i, (_, s) in enumerate(segs) if s == "0")
    marks = [t for t, s in segs[:last] if s in "JK"] + [segs[last][0]]
    idx = [0]
    for a, b in zip(marks, marks[1:]):
        idx.append(idx[-1] + round((b - a) / BIT))
    n = len(idx)
    mx, my = sum(idx) / n, sum(marks) / n
    slope = sum((x - mx) * (y - my) for x, y in zip(idx, marks)) / sum((x - mx) ** 2 for x in idx)
    res = [y - (my + slope * (x - mx)) for x, y in zip(idx, marks)]
    return max(res) - min(res), max(abs(r) for r in res)


# The RTL's reply in calibration row rate-1.4.U-01_p25_r+0.0 (NCO_PER for -1.4 % at 40 MHz): device segment starts in
# ns from the packet start, from docs/plans/w9/u/raw/w9u-full2-20261217T052451Z/out/usb/runs/
# rate-1.4.U-01_p25_r+0.0/judge.vcd.gz (packet at 511350 ns there); the device releases the bus at +68950 ns.
RTL_M14_P25 = ("0:K 675:J 1350:K 2025:J 2700:K 3375:J 4050:K 6750:J 8100:K 8775:J 10125:K 10800:J 12150:K 12850:J "
               "14200:K 14875:J 15550:K 16900:J 17575:K 18250:J 18925:K 19600:J 20275:K 20950:J 25675:K 30425:J "
               "33800:K 34475:J 35150:K 35825:J 36500:K 37175:J 37850:K 38525:J 39200:K 43950:J 44625:K 45975:J "
               "46650:K 47325:J 48000:K 48675:J 49350:K 50700:J 51375:K 52050:J 53400:K 54075:J 54750:K 55425:J "
               "56125:K 58825:J 60175:K 60850:J 61525:K 62200:J 63550:K 66250:J 66925:0 68275:J")


class TxJitterLiteralW9Q8(unittest.TestCase):
    """owner 2026-12-17, W9-Q8 (a); cases written red-first against the band reading (max - min <= 1 cycle + 1 ns)."""

    def test_nco_ticks_from_the_sweep_green(self):
        # (clk ns, NCO_PER, phase in cycles), codes inside +/-1.5 % with a phase red under the band reading:
        # docs/plans/w9/u/raw/jitter-sweep-20261217.txt (U-01 bit pattern, ticks per isa §2.6)
        for clk, per, ph in ((20, 0x2103, 0), (20, 0x20E1, 8 / 64), (25, 0x1B03, 0), (25, 0x1A46, 26 / 64)):
            with self.subTest(clk=clk, per=hex(per), phase=ph):
                segs, rel = cells(U01, nco_edges(len(U01), clk, per, ph))
                band, far = ls_reading(segs)
                self.assertGreater(band, clk + 1)  # red under the band reading
                self.assertLessEqual(far, clk)  # every edge within 1 cycle of the line
                self.assertEqual(usb_line.tx_findings(dev_reply(segs, rel), BIT, clk_ns=clk), [])

    def test_rtl_minus_1_4_at_40_mhz_green(self):
        segs = [(T0 + int(t), sym) for t, sym in (e.split(":") for e in RTL_M14_P25.split())]
        band, far = ls_reading(segs)
        self.assertGreater(band, 26)
        self.assertLessEqual(far, 25)
        self.assertEqual(usb_line.tx_findings(dev_reply(segs, T0 + 68950), BIT, clk_ns=25), [])

    def test_ch2_r08_one_bit_cell_ten_cycles_red(self):
        # channel-2 case 2/r08 (docs/plans/w3-cal-ch2/batch1/cases/2/labels.tsv): at 50 MHz one data bit cell is 10
        # cycles (200 ns) longer; the mean rate stays inside 1.5 % but every later edge is 10 cycles off
        e = nco_edges(len(U01), 20, 0x2155, 0)
        segs, rel = cells(U01, e[:61] + [t + 200 for t in e[61:]])
        out = usb_line.tx_findings(dev_reply(segs, rel), BIT, clk_ns=20)
        self.assertEqual(len(out), 1, out)
        self.assertIn("single-edge jitter", out[0])

    @staticmethod
    def moved(d, b=53, bit=667):
        """U-01 on an exact line (a whole-ns bit of 667 ns, rate -0.05 %); the marks at cells b-1, b, b+1, b+2 get
        offsets -p, d, -q, -r (r = d mod 2, p = (d + r) / 2, q = (d - 3 r) / 2): zero sum and zero first moment, so the
        least-squares line does not move and the edge at cell b lies exactly d ns from it."""
        r = d % 2
        off = {b - 1: -(d + r) // 2, b: d, b + 1: -(d - 3 * r) // 2, b + 2: -r}
        assert sum(off.values()) == 0 and sum(k * v for k, v in off.items()) == b * sum(off.values())
        assert all(U01[k] != U01[k - 1] for k in off)  # each of them is a transition
        e = [T0 + k * bit + off.get(k, 0) for k in range(len(U01) + 1)]
        return cells(U01, e)

    def test_edge_exactly_one_cycle_from_the_line_green(self):
        for clk in (20, 25):
            for d in (clk, -clk):
                with self.subTest(clk=clk, d=d):
                    segs, rel = self.moved(d)
                    band, far = ls_reading(segs)
                    self.assertAlmostEqual(far, clk, places=6)
                    self.assertGreater(band, clk + 1)  # red under the band reading
                    self.assertEqual(usb_line.tx_findings(dev_reply(segs, rel), BIT, clk_ns=clk), [])

    def test_edge_one_cycle_plus_2_ns_from_the_line_red(self):
        for clk in (20, 25):
            for d in (clk + 2, -(clk + 2)):
                with self.subTest(clk=clk, d=d):
                    segs, rel = self.moved(d)
                    self.assertAlmostEqual(ls_reading(segs)[1], clk + 2, places=6)
                    out = usb_line.tx_findings(dev_reply(segs, rel), BIT, clk_ns=clk)
                    self.assertEqual(len(out), 1, out)
                    self.assertIn("single-edge jitter", out[0])


if __name__ == "__main__":
    unittest.main()
