"""Tests for the frame-layer commands that fw/host/hostif.py's header left to WP8b (W3 WP8b step B10): XFER (isa.md
A.6.8), RDBOOT (A.6.14), RECCFG (A.6.10), ARM (A.6.11), MARK (A.6.12), RECCLOSE (A.6.13); frame rules A.3.2 (MISO
0xFF from byte k+1 = illegal byte k; ACK 0x00 = refused). The chip side is a fake that answers as Appendix A says:
the frame layer cannot run on the reference model (host_if is outside its boundary, tools/modelrun README).
Run: PYTHONDONTWRITEBYTECODE=1 python3 fw/host/tests/test_hostif_b10.py      (HOSTIF_IMPL=DIR: hostif.py from DIR)
"""
import os
import pathlib
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
if os.environ.get("HOSTIF_IMPL"):
    sys.path.insert(0, os.environ["HOSTIF_IMPL"])
import hostif  # noqa: E402

S_OK = 0x80


class FakeXfer:
    """XFER (A.6.8): MISO = S, CNT, then RX words big-endian: the first eff_rx from rx_fifo, then 0x0000."""

    def __init__(self, rx_avail, tx_free, rx_fifo, status=S_OK, busy=False, junk_after=None, illegal=False):
        self.rx_avail, self.tx_free, self.rx_fifo, self.status = rx_avail, tx_free, list(rx_fifo), status
        self.busy, self.junk_after, self.illegal = busy, junk_after, illegal
        self.frames, self.pushed = [], []

    def __call__(self, out):
        out = bytes(out)
        self.frames.append(out)
        if self.illegal:
            return bytes([self.status] + [0xFF] * (len(out) - 1))
        n_rx, n_tx = out[1] >> 4, out[1] & 0xF
        cnt = 0 if self.busy else (self.rx_avail << 4) | self.tx_free
        eff_rx = 0 if self.busy else min(n_rx, self.rx_avail)
        eff_tx = 0 if self.busy else min(n_tx, self.tx_free)
        miso = [self.status, cnt]
        nwords = (len(out) - 2) // 2
        for j in range(nwords):
            w = self.rx_fifo[j] if j < eff_rx else (self.junk_after if (self.junk_after is not None and j == eff_rx) else 0)
            miso += [w >> 8, w & 0xFF]
            if j < eff_tx:
                self.pushed.append((out[2 + 2 * j] << 8) | out[3 + 2 * j])
        return bytes(miso)


class Answer:
    """A fixed MISO byte list for one frame (length checked by the driver)."""

    def __init__(self, miso):
        self.miso, self.frames = bytes(miso), []

    def __call__(self, out):
        self.frames.append(bytes(out))
        return self.miso[:len(out)] + bytes(max(0, len(out) - len(self.miso)))


class ByCommand(Answer):
    """W7-A1: a fixed MISO byte list per command byte (frame byte 0)."""

    def __init__(self, table):
        self.table, self.frames = {k: bytes(v) for k, v in table.items()}, []

    def __call__(self, out):
        self.frames.append(bytes(out))
        m = self.table[out[0]]
        return m[:len(out)] + bytes(max(0, len(out) - len(m)))


class Xfer(unittest.TestCase):
    def test_worked_frame_9(self):
        # A.14 row 9: TX core 0, RX core 1, n_rx = 8, n_tx = 4; snapshot rx_avail = 5, tx_free = 3
        chip = FakeXfer(5, 3, [0x1111, 0x2222, 0x3333, 0x4444, 0x5555])
        r = hostif.HostIf(chip).xfer(0, 1, 8, [0xA001, 0xA002, 0xA003, 0xA004])
        self.assertEqual(chip.frames[0][:2], bytes([0x84, 0x84]))
        self.assertEqual(len(chip.frames[0]), 2 + 2 * 8)                  # max(n_rx, n_tx) words clocked
        self.assertEqual(chip.frames[0][2:10], bytes([0xA0, 0x01, 0xA0, 0x02, 0xA0, 0x03, 0xA0, 0x04]))
        self.assertEqual(chip.frames[0][10:], bytes(8))                  # MOSI beyond the TX words: 0x0000
        self.assertEqual(r["rx"], [0x1111, 0x2222, 0x3333, 0x4444, 0x5555])
        self.assertEqual((r["rx_avail"], r["tx_free"], r["eff_rx"], r["eff_tx"]), (5, 3, 5, 3))
        self.assertEqual(chip.pushed, [0xA001, 0xA002, 0xA003])

    def test_command_byte(self):
        for tt, rr, c in ((0, 3, 0x8C), (3, 2, 0xB8), (2, 2, 0xA8), (1, 0, 0x90)):
            with self.subTest(tt=tt, rr=rr):
                chip = FakeXfer(0, 8, [])
                hostif.HostIf(chip).xfer(tt, rr, 1 if rr != 3 else 0, [0x1234] if tt != 3 else [])
                self.assertEqual(chip.frames[0][0], c)

    def test_illegal_arguments_not_sent(self):
        chip = FakeXfer(0, 0, [])
        h = hostif.HostIf(chip)
        for args in ((3, 3, 0, []), (4, 0, 1, []), (0, 0, 16, []), (0, 0, 0, [0] * 16), (0, 3, 0, [0x10000])):
            with self.subTest(args=args), self.assertRaises(ValueError):
                h.xfer(*args)
        self.assertEqual(chip.frames, [])

    def test_fewer_words_requested_than_available(self):
        chip = FakeXfer(5, 0, [0x0A0A, 0x0B0B, 0x0C0C, 0x0D0D, 0x0E0E])
        r = hostif.HostIf(chip).xfer(3, 2, 2, [])
        self.assertEqual((r["eff_rx"], r["rx"]), (2, [0x0A0A, 0x0B0B]))
        self.assertEqual(chip.frames[0][1], 0x20)

    def test_busy_moves_nothing(self):
        # W7-D part 5 B.1 (docs/plans/w7-d/DISPATCH-5.md): the expectation changed from "accepted with eff_rx =
        # eff_tx = 0" to Refused (S.BUSY = 1: refused for the whole frame, isa:10232, :10398-10399); still checked:
        # one frame clocked, nothing popped or pushed, S.BUSY = 1
        chip = FakeXfer(4, 4, [1, 2, 3, 4], status=0xC0, busy=True)
        h = hostif.HostIf(chip)
        with self.assertRaises(hostif.Refused):
            h.xfer(0, 0, 4, [9, 9])
        self.assertEqual((len(chip.frames), chip.pushed, chip.rx_fifo), (1, [], [1, 2, 3, 4]))
        self.assertEqual(h.last_status["BUSY"], 1)

    def test_illegal_reported_by_chip(self):
        with self.assertRaises(hostif.Illegal):
            hostif.HostIf(FakeXfer(0, 0, [], illegal=True)).xfer(0, 1, 1, [1])

    def test_filler_after_eff_rx_must_be_zero(self):
        with self.assertRaises(hostif.HostIfError):
            hostif.HostIf(FakeXfer(1, 0, [0x0101], junk_after=0x5A5A)).xfer(3, 0, 3, [])

    def test_count_nibble_above_depth_is_link_error(self):
        with self.assertRaises(hostif.LinkError):
            hostif.HostIf(FakeXfer(9, 0, [0] * 9)).xfer(3, 0, 1, [])


class Recorder(unittest.TestCase):
    def test_rdboot(self):
        chip = Answer([S_OK, 0xFC, 0x5A, 0x5A, 0x12, 0x34, 0xAB, 0xCD])
        self.assertEqual(hostif.HostIf(chip).rdboot(0x0102, 2), [0x1234, 0xABCD])
        self.assertEqual(chip.frames[0], bytes([0x03, 0x01, 0x02, 0x00, 0, 0, 0, 0]))

    def test_rdboot_refused(self):
        with self.assertRaises(hostif.Refused):
            hostif.HostIf(Answer([S_OK] + [0] * 7)).rdboot(0, 2)

    def test_rdboot_turnaround(self):
        with self.assertRaises(hostif.HostIfError):
            hostif.HostIf(Answer([S_OK, 0xFC, 0x5A, 0x00, 0, 0])).rdboot(0, 1)

    def test_reccfg(self):
        # W7-A1: 0x1234 / 0xABCD are illegal (A.10.3: REC_CFG0[15:12] and REC_CFG1[15:9] must be 0) and refused before
        # sending; a legal pair is sent in 6 bytes, the response to R1L being MISO byte 5 (A.3.2, A.6.10; measured:
        # docs/plans/w7-a1/README.md §1)
        chip = Answer([S_OK, 0xFA, 0x5A, 0x5A, 0x5A, 0x5A])
        hostif.HostIf(chip).reccfg(0x0F14, 0x00A5)
        self.assertEqual(chip.frames[0], bytes([0x05, 0x0F, 0x14, 0x00, 0xA5, 0x00]))
        chip = Answer([S_OK, 0xFA, 0x5A, 0x5A, 0x5A, 0x5A])
        with self.assertRaises(ValueError):
            hostif.HostIf(chip).reccfg(0x1234, 0xABCD)
        self.assertEqual(chip.frames, [])

    def test_arm(self):
        chip = Answer([S_OK, 0xF9])
        hostif.HostIf(chip).arm()
        self.assertEqual(chip.frames[0], bytes([0x06, 0x00]))
        with self.assertRaises(hostif.Refused):
            hostif.HostIf(Answer([S_OK, 0x00])).arm()

    def test_mark(self):
        # W7-A1: MARK is checked against MARK_REF in HIF_ERR (READ 0x40) before and after it (A.6.12 exception;
        # measured: docs/plans/w7-a1/README.md §1), so the fake chip answers READ frames too
        chip = ByCommand({0x07: [S_OK, 0xF8, 0x5A], 0x02: [S_OK, 0xFD, 0x5A, 0x00, 0x00]})
        hostif.HostIf(chip).mark(0xBEEF)
        self.assertEqual([f for f in chip.frames if f[0] == 0x07], [bytes([0x07, 0xBE, 0xEF])])
        with self.assertRaises(ValueError):
            hostif.HostIf(chip).mark(0x10000)

    def test_recclose(self):
        chip = Answer([S_OK, 0xF7])
        hostif.HostIf(chip).recclose()
        self.assertEqual(chip.frames[0], bytes([0x08, 0x00]))
        with self.assertRaises(hostif.Refused):
            hostif.HostIf(Answer([S_OK, 0x00])).recclose()

    def test_word_arguments_checked(self):
        h = hostif.HostIf(Answer([S_OK, 0xFA, 0x5A, 0x5A, 0x5A]))
        for bad in ((0x10000, 0), (0, -1)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                h.reccfg(*bad)
        with self.assertRaises(ValueError):
            hostif.HostIf(Answer([S_OK])).rdboot(0x10000, 1)


class Header(unittest.TestCase):
    def test_header_no_longer_defers_these_commands(self):
        src = (HERE.parent / "hostif.py").read_text()
        self.assertFalse("Not in this layer yet" in src, "the header still defers XFER .. RECCLOSE")

    def test_no_imports(self):
        src = (HERE.parent / "hostif.py").read_text()
        self.assertFalse([l for l in src.splitlines() if l.startswith(("import ", "from "))])


if __name__ == "__main__":
    unittest.main()
