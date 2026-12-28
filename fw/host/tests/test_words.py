"""Tests for fw/host/words.py, the per-protocol word functions of the host driver (W3 WP8b step B10; sub-plan row
B10: UART two-character packing and odd tail word, RX word decoding; SPI header words; I2C command words and resync;
slave marker words). Sources: isa.md 7.9 (UART RX word, TX packing, Y bits) and A.6.8 ("words are opaque"), the
firmware headers fw/uart/uart_tx.s (C5), uart_rx.s (C6), fw/spi/spi_master.s (C7), fw/i2c/i2c_master.s (C3),
i2c_slave.s (C4). The module must run under MicroPython: it imports nothing.
Run: PYTHONDONTWRITEBYTECODE=1 python3 fw/host/tests/test_words.py     (WORDS_IMPL=DIR: words.py from DIR)
"""
import os
import pathlib
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
if os.environ.get("WORDS_IMPL"):
    sys.path.insert(0, os.environ["WORDS_IMPL"])
import words  # noqa: E402


class UartTx(unittest.TestCase):
    def test_y_bits(self):
        self.assertEqual(words.uart_tx_y("none", 1, False), 0)
        self.assertEqual(words.uart_tx_y("odd", 1, False), 1)
        self.assertEqual(words.uart_tx_y("even", 2, False), 3)
        self.assertEqual(words.uart_tx_y("none", 2, True), 6)

    def test_q(self):
        self.assertEqual([words.uart_tx_q(n) for n in (5, 6, 7, 8, 9)], [2, 2, 2, 2, 1])

    def test_pack_pairs_low_byte_first(self):
        self.assertEqual(words.uart_tx_pack([0x55, 0xAA, 0x00, 0xFF], 8), ([0xAA55, 0xFF00], None))

    def test_pack_masks_to_n_bits(self):
        # n = 5: first character in [4:0], second in [12:8]; bits [7:5] and [15:13] 0
        self.assertEqual(words.uart_tx_pack([0x55, 0xAA], 5), ([0x0A15], None))

    def test_odd_count_tail(self):
        self.assertEqual(words.uart_tx_pack([0x41, 0x42, 0x43], 8), ([0x4241], 0x43))
        self.assertEqual(words.uart_tx_pack([0x7F], 7), ([], 0x7F))

    def test_nine_bits_one_per_word(self):
        self.assertEqual(words.uart_tx_pack([0x155, 0x0AA, 0x1FF], 9), ([0x155, 0x0AA, 0x1FF], None))

    def test_one_char_word(self):
        self.assertEqual(words.uart_tx_one(0x1F5, 8), 0xF5)
        self.assertEqual(words.uart_tx_one(0x3F5, 9), 0x1F5)

    def test_bad_n(self):
        for n in (4, 10):
            with self.subTest(n=n), self.assertRaises(ValueError):
                words.uart_tx_pack([1, 2], n)


class UartRx(unittest.TestCase):
    def test_decode_good(self):
        # 8E1 0x55: four 1s -> parity bit 0; word = data << 1
        self.assertEqual(words.uart_rx_decode(0x00AA, 8, "even"),
                         {"data": 0x55, "parity_bit": 0, "pe": 0, "fe": 0, "brk": 0})

    def test_decode_flags(self):
        w = 0x8000 | 0x4000 | 1                      # BRK, FE, PE with zero data
        self.assertEqual(words.uart_rx_decode(w, 7, "odd"), {"data": 0, "parity_bit": 0, "pe": 1, "fe": 1, "brk": 1})

    def test_decode_frame_error_without_break(self):
        self.assertEqual(words.uart_rx_decode(0x4000 | (0x55 << 1), 8, "none"),
                         {"data": 0x55, "parity_bit": 0, "pe": 0, "fe": 1, "brk": 0})

    def test_decode_parity_bit_position(self):
        # 5O1, data 0x15, received parity bit 1 at bit n+1 = 6
        self.assertEqual(words.uart_rx_decode((0x15 << 1) | (1 << 6), 5, "odd")["parity_bit"], 1)
        # parity none: bit n+1 is 0 in a valid word (isa 7.9 table), so a word with it set is refused
        with self.assertRaises(ValueError):
            words.uart_rx_decode((0x15 << 1) | (1 << 6), 5, "none")
        self.assertEqual(words.uart_rx_decode(0x15 << 1, 5, "none")["parity_bit"], 0)

    def test_decode_rejects_bits_13_to_n_plus_2(self):
        with self.assertRaises(ValueError):
            words.uart_rx_decode(1 << 12, 8, "none")

    def test_encode_round_trip(self):
        for n in (5, 9):
            for par in ("none", "odd"):
                w = words.uart_rx_word(0x0F, n, 1 if par != "none" else 0, 1, 0, 0)
                d = words.uart_rx_decode(w, n, par)
                self.assertEqual((d["data"], d["pe"]), (0x0F, 1))

    def test_encode_layout(self):
        self.assertEqual(words.uart_rx_word(0x55, 8, 1, 0, 1, 0), (0x55 << 1) | (1 << 9) | 0x4000)


class Spi(unittest.TestCase):
    def test_h0(self):
        self.assertEqual(words.spi_h0(0, 0, False), 0)
        self.assertEqual(words.spi_h0(1, 0, False), 2)
        self.assertEqual(words.spi_h0(0, 1, True), 5)
        self.assertEqual(words.spi_h0(1, 1, True), 7)

    def test_h1(self):
        self.assertEqual(words.spi_h1(4), 4)
        self.assertEqual(words.spi_h1(65536), 0)
        for bad in (0, 65537):
            with self.subTest(n=bad), self.assertRaises(ValueError):
                words.spi_h1(bad)

    def test_transfer(self):
        self.assertEqual(words.spi_transfer(3, [0x55, 0xAA], True, 8), [7, 2, 0x55, 0xAA])
        self.assertEqual(words.spi_transfer(1, [0x55AA], False, 16), [1, 1, 0x55AA])

    def test_transfer_word_width(self):
        with self.assertRaises(ValueError):
            words.spi_transfer(0, [0x100], False, 8)

    def test_rx_decode(self):
        self.assertEqual(words.spi_rx_decode(0x00AA, 8), 0xAA)
        self.assertEqual(words.spi_rx_decode(0xAA55, 16), 0xAA55)
        with self.assertRaises(ValueError):
            words.spi_rx_decode(0x01AA, 8)


class I2cMaster(unittest.TestCase):
    def test_constants(self):
        self.assertEqual((words.I2C_RESYNC, words.I2C_ERR_NACK, words.I2C_ERR_TMO), (0x0000, 0x401, 0x402))

    def test_address_and_bytes(self):
        self.assertEqual(words.i2c_addr(0x2A, 0), 0x5481)
        self.assertEqual(words.i2c_addr(0x2A, 1), 0x5581)
        self.assertEqual(words.i2c_wr(0x55), 0x5580)
        self.assertEqual(words.i2c_wr(0xFF, stop=True), 0xFF82)
        self.assertEqual(words.i2c_rd(), 0xFF04)
        self.assertEqual(words.i2c_rd(last=True, stop=True), 0xFF86)

    def test_write_and_read_transfers(self):
        self.assertEqual(words.i2c_write(0x2A, [0x55, 0xAA]), [0x5481, 0x5580, 0xAA82])
        self.assertEqual(words.i2c_write(0x2A, [0x55], stop=False), [0x5481, 0x5580])
        self.assertEqual(words.i2c_read(0x2A, 3), [0x5581, 0xFF04, 0xFF04, 0xFF86])

    def test_address_range(self):
        for a in (-1, 0x80):
            with self.subTest(a=a), self.assertRaises(ValueError):
                words.i2c_addr(a, 0)

    def test_result_word(self):
        self.assertEqual(words.i2c_result(0x55, 0), 0x0AA)
        self.assertEqual(words.i2c_result(0x00, 1), 0x001)

    def test_rx_decode(self):
        self.assertEqual(words.i2c_rx_decode(0x0AA), ("byte", 0x55, 0))
        self.assertEqual(words.i2c_rx_decode(0x1FF), ("byte", 0xFF, 1))
        self.assertEqual(words.i2c_rx_decode(0x401), ("nack_error",))
        self.assertEqual(words.i2c_rx_decode(0x402), ("timeout",))
        with self.assertRaises(ValueError):
            words.i2c_rx_decode(0x200)


class I2cSlave(unittest.TestCase):
    def test_markers(self):
        self.assertEqual(words.i2c_s_marker(0x2A, 0), 0x154)
        self.assertEqual(words.i2c_s_marker(0x2A, 1), 0x155)
        self.assertEqual((words.I2C_S_END, words.I2C_S_ACK, words.I2C_S_NACK), (0x200, 0x300, 0x301))

    def test_decode(self):
        self.assertEqual(words.i2c_s_decode(0x055), ("data", 0x55))
        self.assertEqual(words.i2c_s_decode(0x155), ("addr", 0x2A, 1))
        self.assertEqual(words.i2c_s_decode(0x200), ("end",))
        self.assertEqual(words.i2c_s_decode(0x300), ("ack",))
        self.assertEqual(words.i2c_s_decode(0x301), ("nack",))
        with self.assertRaises(ValueError):
            words.i2c_s_decode(0x302)

    def test_reply(self):
        self.assertEqual(words.i2c_s_reply(0xAA), 0x00AA)
        with self.assertRaises(ValueError):
            words.i2c_s_reply(0x100)


class MicroPython(unittest.TestCase):
    def test_no_imports(self):
        src = (HERE.parent / "words.py").read_text()
        self.assertFalse([l for l in src.splitlines() if l.startswith(("import ", "from "))])


if __name__ == "__main__":
    unittest.main()
