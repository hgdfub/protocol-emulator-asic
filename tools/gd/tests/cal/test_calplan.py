#!/usr/bin/env python3
"""Offline tests of tools/gd/tests/cal/calplan.py (W9-GD Q4 calibration fixtures; local through tools/hostguard).
Run: tools/hostguard/hostguard.sh python3 -I tools/gd/tests/cal/test_calplan.py
GD_CALPLAN_DIR=DIR tests the calplan.py in DIR instead."""
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.environ.get("GD_CALPLAN_DIR", HERE))
import calplan as cp  # noqa: E402


class Flips(unittest.TestCase):
    def test_flip_address_flips_only_the_write_address_lsb(self):
        steps = [{"op": "write", "addr": 0x2A, "data": [1, 2]}, {"op": "stop"}]
        out = cp.flip_address(steps)
        self.assertEqual(out, [{"op": "write", "addr": 0x2B, "data": [1, 2]}, {"op": "stop"}])
        self.assertEqual(steps[0]["addr"], 0x2A)          # the input is not changed

    def test_flip_address_needs_exactly_one_addressed_step(self):
        with self.assertRaises(ValueError):
            cp.flip_address([{"op": "stop"}])
        with self.assertRaises(ValueError):
            cp.flip_address([{"op": "write", "addr": 1, "data": []}, {"op": "read", "addr": 1, "n": 1}])

    def test_flip_last_bit(self):
        self.assertEqual(cp.flip_last_bit("1100"), "1101")
        self.assertEqual(cp.flip_last_bit("0001"), "0000")
        with self.assertRaises(ValueError):
            cp.flip_last_bit("")
        with self.assertRaises(ValueError):
            cp.flip_last_bit("10a")


class Levels(unittest.TestCase):
    def test_i2c_nibble(self):
        # vp0 SCL released (1), vp1 SDA, vp2 vp3 1: SDA pulled -> 0xD, released -> 0xF
        self.assertEqual(cp.i2c_nibble(0), 0xD)
        self.assertEqual(cp.i2c_nibble(1), 0xF)

    def test_pack_levels_lsb_first_four_ticks_per_word(self):
        # tick 0 in bits 3:0 (OUTB vp0..vp3 take OSR bits 0..3 when OSR is LSB first), tick 3 in bits 15:12
        self.assertEqual(cp.pack_levels([0x1, 0x2, 0x3, 0x4, 0x5]), [0x4321, 0xFFF5])

    def test_value_at(self):
        ch = [(0, 1), (10, 0), (25, 1)]
        self.assertEqual([cp.value_at(ch, t) for t in (0, 9, 10, 24, 25, 99)], [1, 1, 0, 0, 1, 1])
        with self.assertRaises(ValueError):
            cp.value_at(ch, -1)

    def test_levels_from_pull(self):
        pull = [(0, 0), (100, 1), (300, 0)]            # the reference slave pulls SDA in [100, 300)
        self.assertEqual(cp.levels_from_pull(pull, [50, 100, 299, 300]), [0xF, 0xD, 0xD, 0xF])

    def test_tick_times_regular(self):
        self.assertEqual(cp.tick_fit([1000, 1200, 1400, 1600]), (1000, 200))

    def test_tick_times_irregular_is_an_error(self):
        with self.assertRaises(ValueError):
            cp.tick_fit([1000, 1200, 1401, 1600])
        with self.assertRaises(ValueError):
            cp.tick_fit([1000])

    def test_choose_delay_puts_ticks_mid_low(self):
        # ticks at s_r + 37 + 200 k; the reference SCL falls at 500, 900, 1300 after the master start, low 212:
        # the master start delay d must give 37 + 200 k = d + 500 + 106 (mod 200) for some k, d >= 60
        d = cp.choose_delay(t0=37, period=200, fall0=500, low=212, min_delay=60)
        self.assertGreaterEqual(d, 60)
        self.assertEqual((37 - (d + 500 + 106)) % 200, 0)
        self.assertLess(d, 260)


class Relay(unittest.TestCase):
    def test_decode_bits_on_scl_rises(self):
        # samples (scl, sda) per tick: idle (1,1), START (1,0), then bits 1,0,1 with one low and one high tick each
        s = [(1, 1), (1, 0), (0, 1), (1, 1), (0, 0), (1, 0), (0, 1), (1, 1)]
        nib = [scl | (sda << 1) | 0xC for scl, sda in s]
        self.assertEqual(cp.relay_bits(nib), [1, 0, 1])

    def test_unpack_nibbles(self):
        self.assertEqual(cp.unpack_nibbles([0x4321, 0x8765]), [1, 2, 3, 4, 5, 6, 7, 8])

    def test_address_byte(self):
        self.assertEqual(cp.address_byte([0, 1, 0, 1, 0, 1, 0, 0]), 0x54)
        with self.assertRaises(ValueError):
            cp.address_byte([1] * 7)


class PinLog(unittest.TestCase):
    def test_pin_line(self):
        self.assertEqual(cp.pin_line(3, 0xC8, 0x0C, None, 0x00, 0x08, 1), "3 c8 0c x 00 08 1")

    def test_read_pinlog_and_bit_changes(self):
        text = "# cal: off=-2\n0 c8 0c 00 00 00 1\n5 c8 04 00 00 08 1\n9 c8 x 00 00 00 1\nend 12\n"
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "pins.txt")
            with open(p, "w") as f:
                f.write(text)
            log = cp.read_pinlog(p)
        self.assertEqual(log["end"], 12)
        self.assertEqual(log["meta"], {"off": -2})
        self.assertEqual(cp.bit_changes(log, "uio", 3), [(0, 1), (5, 0), (9, None)])
        self.assertEqual(cp.bit_changes(log, "uioe", 3), [(0, 0), (5, 1), (9, 0)])

    def test_pull_changes(self):
        # open-drain pad: pulled while uio_oe_k = 1 (the pad's uio_out_k is 0)
        text = "0 00 00 00 00 00 1\n4 00 00 00 00 08 1\n7 00 00 00 00 00 1\nend 9\n"
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "pins.txt")
            with open(p, "w") as f:
                f.write(text)
            log = cp.read_pinlog(p)
        self.assertEqual(cp.pull_changes(log, 3), [(0, 0), (4, 1), (7, 0)])


class R4Bench(unittest.TestCase):
    """r4 (DRAFT §3.1, Q10): the pin log carries the bench start mark; relay probe runs like player probe runs."""

    def test_read_pinlog_reads_the_start_line(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "pins.txt")
            with open(p, "w") as f:
                f.write("0 40 00 00 00 00 0\n4 40 0c 00 00 00 0\n14 40 0c 00 00 00 1\nstart 20\nend 30\n")
            log = cp.read_pinlog(p)
            self.assertEqual((log["start"], log["end"], len(log["rows"])), (20, 30, 3))
            with open(p, "w") as f:
                f.write("0 40 00 00 00 00 0\nend 30\n")
            self.assertIsNone(cp.read_pinlog(p)["start"])

    def test_pinlog_text_puts_the_start_mark_before_end(self):
        lines = ["0 40 00 00 00 00 0", "4 40 0c 00 00 00 0", "14 40 0c 00 00 00 1", "31 40 0c 00 00 00 1"]
        txt = cp.pinlog_text(lines, 30, -16, 4)      # start sample = s_r - off = 4 + 16 = 20; sample 31 >= n dropped
        body = txt.splitlines()
        self.assertTrue(body[0].startswith("# n ui uio uo uioo uioe rstn"))
        self.assertEqual(body[1:], ["# cal: off=-16 s_r=4", "0 40 00 00 00 00 0", "4 40 0c 00 00 00 0",
                                    "14 40 0c 00 00 00 1", "start 20", "end 30"])

    def test_pinlog_text_without_s_r_has_no_start_line(self):
        body = cp.pinlog_text(["0 40 00 00 00 00 0"], 5, None, None).splitlines()
        self.assertEqual(body[1:], ["# cal: off=0 s_r=-1", "0 40 00 00 00 00 0", "end 5"])

    def test_pinlog_text_rejects_a_start_before_sample_0(self):
        with self.assertRaises(ValueError):
            cp.pinlog_text(["0 40 00 00 00 00 0"], 50, 10, 4)

    def test_host_mode(self):
        self.assertEqual(cp.host_mode({"kind": "relay", "mode": "prefill-only"}), "prefill")
        self.assertEqual(cp.host_mode({"kind": "player", "mode": "prefill-only"}), "prefill")
        self.assertEqual(cp.host_mode({"kind": "player", "mode": "scheduled"}), "scheduled")
        self.assertEqual(cp.host_mode({"kind": "player", "mode": "stream"}), "stream")
        self.assertEqual(cp.host_mode({"kind": "relay", "mode": "relay", "step_at": [5]}), "relay")
        with self.assertRaises(ValueError):
            cp.host_mode({"kind": "relay", "mode": "relay"})
        with self.assertRaises(ValueError):
            cp.host_mode({"kind": "player", "mode": "relay"})
        with self.assertRaises(ValueError):
            cp.host_mode({"kind": "relay", "mode": "stream"})


if __name__ == "__main__":
    unittest.main(verbosity=1)
