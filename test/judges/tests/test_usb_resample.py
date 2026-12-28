"""Tests for test/judges/usb_resample.py (W3 plan WP5b-0 item 10; design v1 Appendix B "USB 生成器": the generator
emits only a nominal-rate symbol stream; the +/-1.5 % resampling is the author's, author check, and the actual rate
measured from the waveform goes into the receipt). The resampler places edge k at round(t0 + k * T) with
T = nominal / factor (no accumulated rounding); measure() recovers the rate from the transitions; check() passes
when the measured rate is within 0.05 % of the requested one.
Symbols: J, K, 0 (SE0); low speed J = (dp 0, dm 1). The ValentyUSB symbol alphabet is confirmed in WP5b-1.
Run: PYTHONDONTWRITEBYTECODE=1 python3 test/judges/tests/test_usb_resample.py
"""
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import usb_resample  # noqa: E402

NOM = 1e9 / 1.5e6
PKT = "KJKJKJKK" + "JKKJKJJKKJJKJKKJ" * 6 + "00J"


class Resample(unittest.TestCase):
    def test_lines_and_levels(self):
        w = usb_resample.resample(PKT, 1.0, t0=1000)
        self.assertEqual(w.value_at("usb_dp", 999), 0)
        self.assertEqual(w.value_at("usb_dm", 999), 1)        # idle J before the packet
        self.assertEqual(w.value_at("usb_dp", 1000), 1)       # first symbol K
        self.assertEqual(w.value_at("usb_dm", 1000), 0)
        self.assertEqual(w.changes("usb_dp__oe"), [(0, 0)])   # host-driven stimulus

    def test_edge_times_do_not_accumulate_rounding(self):
        w = usb_resample.resample("KJ" * 200, 1.015, t0=1000)
        t = [c[0] for c in w.changes("usb_dp")[1:]]
        bit = NOM / 1.015
        self.assertEqual(len(t), 400)
        self.assertTrue(all(abs(tt - (1000 + k * bit)) <= 0.5 for k, tt in enumerate(t)), t[:5])

    def test_requested_rates_measured(self):
        for f in (1.015, 0.985, 1.0):
            with self.subTest(f=f):
                r = usb_resample.measure(usb_resample.resample(PKT, f, t0=1000))
                self.assertAlmostEqual(r, f, delta=0.0002)

    def test_check_pass(self):
        for f in (1.015, 0.985):
            with self.subTest(f=f):
                ok, got = usb_resample.check(usb_resample.resample(PKT, f, t0=1000), f)
                self.assertIs(ok, True, got)

    def test_check_red_when_rate_differs(self):
        ok, got = usb_resample.check(usb_resample.resample(PKT, 1.014, t0=1000), 1.015)
        self.assertIs(ok, False)
        self.assertAlmostEqual(got, 1.014, delta=0.0002)

    def test_check_red_per_bit_rounding(self):
        # a resampler that rounds the bit time to whole ns drifts: requested bit 656.5 ns, made with 656 ns
        # (0.076 % off, more than the 0.05 % tolerance)
        bad = usb_resample.resample(PKT, NOM / 656, t0=1000)
        ok, got = usb_resample.check(bad, NOM / 656.5)
        self.assertIs(ok, False)
        self.assertAlmostEqual(got, NOM / 656, delta=0.0002)

    def test_bad_symbol_rejected(self):
        with self.assertRaises(ValueError):
            usb_resample.resample("KJX", 1.0, t0=0)

    def test_empty_stream_rejected(self):
        with self.assertRaises(ValueError):
            usb_resample.measure(usb_resample.resample("", 1.0, t0=0))


if __name__ == "__main__":
    unittest.main()
