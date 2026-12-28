"""Tests for test/judges/uart_dev.py (W3 plan WP5b-0 item 7: the UART judge's actual deviation, measured from the
waveform of the line it drives, must satisfy 2.00 % <= |delta| <= 2.25 %; isa.md §10.5, frozen at A1, with its
integer-ns stimulus table) and test/judges/annot.py (item 9: decoded payload equals the expected values one by
one and there are zero warning annotations; design v1 Appendix B "sigrok 通用"; contract C4 + clarification 1).
The §10.5 table values are specification-named stimuli; the rest are the author's minimum examples.
Run: PYTHONDONTWRITEBYTECODE=1 python3 test/judges/tests/test_uart_annot.py
"""
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import annot  # noqa: E402
import uart_dev  # noqa: E402


def frames(bit_ns, data, gap_bits=2.5, t0=1000, nbits=8, stop=1):
    """Line changes [(t, v)] of 8N1-style frames, LSB first, idle high, gap_bits of idle between frames."""
    out = [(0, 1)]
    t = float(t0)
    for byte in data:
        bits = [0] + [(byte >> i) & 1 for i in range(nbits)] + [1] * stop
        for b in bits:
            if b != out[-1][1]:
                out.append((round(t), b))
            t += bit_ns
        t += round(gap_bits * bit_ns)  # whole ns, as a real generator writes (a half-ns start skews one frame)
    return out


DATA = [0x55, 0xA3, 0x0F, 0x81, 0x3C, 0xE7, 0x00, 0xFF, 0x96, 0x5A] * 4

# isa.md §10.5: rate -> (+2 % stimulus ns, -2 % stimulus ns, the "not enough" -2 % value it names)
TABLE = {3_000_000: (326, 341, 340), 1_000_000: (980, 1021, 1020), 115200: (8510, 8858, 8857),
         9600: (102124, 106293, 106292)}


class UartDeviation(unittest.TestCase):
    def test_isa_table_values_pass(self):
        for baud, (fast, slow, _) in TABLE.items():
            for bit_ns in (fast, slow):
                with self.subTest(baud=baud, bit_ns=bit_ns):
                    ok, d = uart_dev.check(frames(bit_ns, DATA), baud)
                    self.assertTrue(ok, d)

    def test_isa_table_measured_values(self):
        _, d = uart_dev.check(frames(326, DATA), 3_000_000)
        self.assertAlmostEqual(d * 100, 2.2495, places=3)
        _, d = uart_dev.check(frames(341, DATA), 3_000_000)
        self.assertAlmostEqual(d * 100, -2.2483, places=3)

    def test_named_insufficient_values_fail(self):
        for baud, (_, _, weak) in TABLE.items():
            with self.subTest(baud=baud, bit_ns=weak):
                ok, d = uart_dev.check(frames(weak, DATA), baud)
                self.assertIs(ok, False)
                self.assertLess(abs(d) * 100, 2.0)
                self.assertGreater(abs(d) * 100, 1.9)

    def test_above_upper_bound_fails(self):
        ok, d = uart_dev.check(frames(325, DATA), 3_000_000)  # +2.56 %
        self.assertIs(ok, False)
        self.assertAlmostEqual(d * 100, 2.5641, places=3)

    def test_nominal_fails(self):
        ok, d = uart_dev.check(frames(1000, DATA), 1_000_000)
        self.assertIs(ok, False)
        self.assertAlmostEqual(d, 0.0, places=9)

    def test_back_to_back_frames(self):
        ok, d = uart_dev.check(frames(980, DATA, gap_bits=0), 1_000_000)
        self.assertTrue(ok, d)
        self.assertAlmostEqual(d * 100, 2.0408, places=3)

    def test_frame_format_9_data_2_stop(self):
        ch = frames(1021, [0x1FF, 0x155, 0x0AA] * 10, gap_bits=0, nbits=9, stop=2)
        ok, d = uart_dev.check(ch, 1_000_000, data_bits=9, parity="none", stop_bits=2)
        self.assertTrue(ok, d)
        self.assertAlmostEqual(d * 100, -2.0568, places=3)

    def test_line_starting_low(self):
        # added after mutant u7 survived: a rising edge (the line going idle) must not start a frame
        ch = [(0, 0)] + [(500, 1)] + frames(341, DATA, t0=2000)[1:]
        ok, d = uart_dev.check(ch, 3_000_000)
        self.assertTrue(ok, d)
        self.assertAlmostEqual(d * 100, -2.2483, places=3)

    def test_measured_rate_reported(self):
        r = uart_dev.measure(frames(341, DATA), 3_000_000)
        self.assertAlmostEqual(r.bit_ns, 341.0, places=6)
        self.assertGreater(r.intervals, 50)

    def test_no_edges_is_an_error(self):
        with self.assertRaises(ValueError):
            uart_dev.measure([(0, 1)], 1_000_000)


TSV_HEAD = "start_ns\tend_ns\tdecoder\tclass\ttext\n"


def rows(*r):
    return TSV_HEAD + "".join("\t".join(map(str, x)) + "\n" for x in r)


class Annotations(unittest.TestCase):
    CL = ["rx-data"]

    def run_check(self, tsv, expected, classes=None):
        return annot.compare_text(tsv, expected, classes or self.CL)

    def test_equal_payload_passes(self):
        t = rows((0, 9, "uart", "start", "S"), (10, 90, "uart", "rx-data", "55"), (100, 190, "uart", "rx-data", "0xA3"))
        self.assertEqual(self.run_check(t, [0x55, 0xA3]), [])

    def test_rows_sorted_by_start(self):
        t = rows((100, 190, "uart", "rx-data", "A3"), (10, 90, "uart", "rx-data", "55"))
        self.assertEqual(self.run_check(t, [0x55, 0xA3]), [])

    def test_one_value_differs(self):
        t = rows((10, 90, "uart", "rx-data", "55"), (100, 190, "uart", "rx-data", "A2"))
        self.assertEqual(self.run_check(t, [0x55, 0xA3]), ["payload 1: got 0xA2, expected 0xA3"])

    def test_missing_value(self):
        t = rows((10, 90, "uart", "rx-data", "55"))
        self.assertEqual(self.run_check(t, [0x55, 0xA3]), ["payload 1: missing, expected 0xA3"])

    def test_extra_value(self):
        t = rows((10, 90, "uart", "rx-data", "55"), (100, 190, "uart", "rx-data", "A3"), (200, 290, "uart", "rx-data", "00"))
        self.assertEqual(self.run_check(t, [0x55, 0xA3]), ["payload 2: extra 0x00"])

    def test_warning_row_fails(self):
        t = rows((10, 90, "uart", "rx-data", "55"), (95, 99, "uart", "rx-warnings", "Frame error"))
        self.assertEqual(self.run_check(t, [0x55]), ["warning row at 95 ns: uart rx-warnings Frame error"])

    def test_error_class_case_insensitive(self):
        t = rows((10, 90, "uart", "rx-data", "55"), (95, 99, "i2c", "Bus-ERROR", "x"))
        self.assertEqual(self.run_check(t, [0x55]), ["warning row at 95 ns: i2c Bus-ERROR x"])

    def test_parity_error_class_is_a_warning(self):
        # sigrok uart 0.5.3 names its parity-error classes rx-parity-err / tx-parity-err (source excerpt
        # docs/plans/2026-09-29-facts-i2c-smbus-sigrok/sigrok-uart-0.5.3-excerpt.txt L131-132): no "error" in them.
        # Found from channel-2 open point 9.1; the first rule ("warning" or "error" in the class) missed them.
        t = rows((10, 90, "uart", "rx-data", "55"), (80, 90, "uart", "rx-parity-err", "PE"))
        self.assertEqual(self.run_check(t, [0x55]), ["warning row at 80 ns: uart rx-parity-err PE"])
        t = rows((10, 90, "uart", "rx-data", "55"), (80, 90, "uart", "rx-parity-ok", "P"))
        self.assertEqual(self.run_check(t, [0x55]), [])

    def test_other_classes_ignored(self):
        t = rows((0, 9, "uart", "start", "Start bit"), (10, 90, "uart", "rx-data", "55"), (91, 99, "uart", "stop", "Stop bit"))
        self.assertEqual(self.run_check(t, [0x55]), [])

    def test_bad_hex_is_an_error(self):
        with self.assertRaises(ValueError):
            self.run_check(rows((10, 90, "uart", "rx-data", "5G")), [0x55])

    def test_malformed_row_is_an_error(self):
        with self.assertRaises(ValueError):
            self.run_check(TSV_HEAD + "10\t90\tuart\trx-data\n", [0x55])

    def test_wrong_header_is_an_error(self):
        # added after mutant a8 survived
        with self.assertRaises(ValueError):
            self.run_check("start\tend\tdecoder\tclass\ttext\n10\t90\tuart\trx-data\t55\n", [0x55])

    def test_empty_payload_classes_is_an_error(self):
        with self.assertRaises(ValueError):
            annot.compare_text(rows((10, 90, "uart", "rx-data", "55")), [0x55], [])

    def test_files(self):
        with tempfile.TemporaryDirectory() as d:
            a, e = pathlib.Path(d) / "a.tsv", pathlib.Path(d) / "e.txt"
            a.write_text(rows((10, 90, "uart", "rx-data", "55"), (100, 190, "uart", "rx-data", "a3")))
            e.write_text("55\n0xA3\n")
            self.assertEqual(annot.compare_files(a, e, self.CL), [])
            e.write_text("55\nA4\n")
            self.assertEqual(annot.compare_files(a, e, self.CL), ["payload 1: got 0xA3, expected 0xA4"])


if __name__ == "__main__":
    unittest.main()
