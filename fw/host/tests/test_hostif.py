"""Tests for fw/host/hostif.py, the host-driver frame layer (W3 plan WP8b-0, a preparatory tool: the formal use
cases, judges and calibration stay in WP8b; isa.md Appendix A: A.3 frames, A.4 status byte, A.5 command set,
A.6.1-A.6.7, A.6.9). The driver must run under MicroPython: it imports no module; the SPI exchange of one frame
(CS_n low for the whole byte list) is a function the caller passes in.
Run: PYTHONDONTWRITEBYTECODE=1 python3 fw/host/tests/test_hostif.py
"""
import pathlib
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import hostif  # noqa: E402

S_OK = 0x80  # ONE only


class FakeChip:
    """Answers one frame the way A.3.2 / A.6 say, for the commands of the frame layer."""

    def __init__(self, status=S_OK, regs=None, refuse=False, illegal_at=None):
        self.status, self.regs, self.refuse, self.illegal_at = status, regs or {}, refuse, illegal_at
        self.frames = []

    def __call__(self, out):
        out = bytes(out)
        self.frames.append(out)
        c = out[0]
        miso = [self.status]
        for k in range(1, len(out)):
            if self.illegal_at is not None and k > self.illegal_at:
                miso.append(0xFF)
            elif self.refuse:
                miso.append(0x00)
            elif k == 1:
                miso.append((~c) & 0xFF)
            elif c == 0x02 and k >= 3:
                j, hi = divmod(k - 3, 2)
                w = self.regs.get((out[1] + j) % 256, 0)
                miso.append((w >> 8) if hi == 0 else (w & 0xFF))
            else:
                miso.append(0x5A)
        return bytes(miso)


class Status(unittest.TestCase):
    def test_decode_bits(self):
        s = hostif.decode_status(0b11100101)
        self.assertEqual((s["BUSY"], s["ATTN"], s["ERR"], s["RECSTOP"]), (1, 1, 0, 0))
        self.assertEqual((s["RXNE0"], s["RXNE1"], s["RXNE2"]), (1, 0, 1))

    def test_stuck_or_unclocked_miso_rejected(self):
        for bad in (0x00, 0xFF, 0x7F, 0x05):
            with self.subTest(bad=bad), self.assertRaises(hostif.LinkError):
                hostif.decode_status(bad)


class Frames(unittest.TestCase):
    def test_nop(self):
        chip = FakeChip(status=0x81)
        h = hostif.HostIf(chip)
        self.assertEqual(h.nop()["RXNE0"], 1)
        self.assertEqual(chip.frames, [bytes([0x01, 0x00])])

    def test_nop_wrong_ack_is_link_error(self):
        h = hostif.HostIf(lambda out: bytes([S_OK, 0xFD]))
        with self.assertRaises(hostif.LinkError):
            h.nop()

    def test_read_burst_big_endian_and_wraps(self):
        chip = FakeChip(regs={0xFE: 0x1234, 0xFF: 0xABCD, 0x00: 0x0001})
        h = hostif.HostIf(chip)
        self.assertEqual(h.read(0xFE, 3), [0x1234, 0xABCD, 0x0001])
        self.assertEqual(chip.frames[0][:3], bytes([0x02, 0xFE, 0x00]))
        self.assertEqual(len(chip.frames[0]), 3 + 6)

    def test_wprog_frame(self):
        chip = FakeChip()
        hostif.HostIf(chip).wprog(2, 0x10, [0xC0DE, 0x0102])
        self.assertEqual(chip.frames, [bytes([0x12, 0x10, 0xC0, 0xDE, 0x01, 0x02])])

    def test_wprog_refused(self):
        with self.assertRaises(hostif.Refused):
            hostif.HostIf(FakeChip(refuse=True)).wprog(0, 0, [1])

    def test_wprog_pc_out_of_range_not_sent(self):
        chip = FakeChip()
        with self.assertRaises(ValueError):
            hostif.HostIf(chip, prog_depth=128).wprog(0, 0x80, [1])
        self.assertEqual(chip.frames, [])

    def test_wcfg_frame_and_address_limit(self):
        chip = FakeChip()
        h = hostif.HostIf(chip)
        h.wcfg(3, 0x3F, [0x0001])
        self.assertEqual(chip.frames, [bytes([0x23, 0x3F, 0x00, 0x01])])
        with self.assertRaises(ValueError):
            h.wcfg(0, 0x40, [0])

    def test_ctrl_frames(self):
        chip = FakeChip()
        h = hostif.HostIf(chip)
        h.ctrl(1, hostif.START)
        h.ctrl(3, hostif.CLEAR_LATCH)
        self.assertEqual(chip.frames, [bytes([0x31, 0x01, 0x00]), bytes([0x33, 0x01, 0x00])])

    def test_ctrl_unassigned_subcode_not_sent(self):
        chip = FakeChip()
        for unit, sub in ((3, hostif.START + 1), (0, 0x07), (0, 0x00)):
            with self.subTest(unit=unit, sub=sub), self.assertRaises(ValueError):
                hostif.HostIf(chip).ctrl(unit, sub)
        self.assertEqual(chip.frames, [])

    def test_ctrl_illegal_reported_by_chip(self):
        # the chip answers 0xFF in byte 2 (illegal at byte 1): the driver reports Illegal at position 1
        with self.assertRaises(hostif.Illegal) as cm:
            hostif.HostIf(FakeChip(illegal_at=1)).ctrl(0, hostif.STOP)
        self.assertEqual(cm.exception.position, 1)

    def test_wevt(self):
        chip = FakeChip()
        hostif.HostIf(chip).wevt(0x20, 0x01)
        self.assertEqual(chip.frames, [bytes([0x40, 0x20, 0x01, 0x00])])
        with self.assertRaises(ValueError):
            hostif.HostIf(chip).wevt(0, 0)

    def test_wreg(self):
        chip = FakeChip()
        hostif.HostIf(chip).wreg(3, hostif.ERR_CLR, 0x0001)
        self.assertEqual(chip.frames, [bytes([0x53, 0x00, 0x00, 0x01, 0x00])])

    def test_hifclr(self):
        chip = FakeChip()
        hostif.HostIf(chip).hifclr(0x0F)
        # W7-A1: 3 bytes; the response to M is in MISO byte 2 (A.3.2, A.6.9; measured: docs/plans/w7-a1/README.md §1)
        self.assertEqual(chip.frames, [bytes([0x04, 0x0F, 0x00])])

    def test_short_answer_is_link_error(self):
        with self.assertRaises(hostif.LinkError):
            hostif.HostIf(lambda out: bytes([S_OK])).wreg(0, 0, 1)

    def test_filler_must_be_5a(self):
        # a write whose data bytes come back 0x00 after an accepted ACK means a refusal mid-frame: not normal
        def chip(out):
            r = FakeChip()(out)
            return r[:2] + bytes(len(r) - 2)
        with self.assertRaises(hostif.HostIfError):
            hostif.HostIf(chip).wcfg(0, 0, [0x1234])


class MicroPythonSubset(unittest.TestCase):
    def test_no_imports(self):
        src = (HERE.parent / "hostif.py").read_text()
        lines = [l.strip() for l in src.splitlines()]
        self.assertEqual([l for l in lines if l.startswith(("import ", "from "))], [])


if __name__ == "__main__":
    unittest.main()
