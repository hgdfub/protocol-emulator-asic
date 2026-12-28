"""W7-D part 5 (role 乙, 2026-12-15; brief docs/plans/w7-d/DISPATCH-5.md section B): tests of two host 1 fixes in
fw/host/hostif.py, in a file of their own so that the test counts of test_hostif.py / test_hostif_b10.py that
test/w3g/w3g.py pins (18 each) stay as they are.
  B.1 an XFER in a frame whose status byte has BUSY = 1 is refused: A.4 (isa:10232) "BUSY ... OP-issuing commands and
      ARM are refused for the whole frame", A.6.8 (isa:10398-10399) "When the frame is BUSY, CNT = 0x00, nothing is
      transferred and BUSY_REF is set"; an illegal XFER byte still reads as illegal (isa:10184-10185: a refused
      command that is also illegal shows 0xFF and sets no refusal bit);
  B.2 header_len tests an XFER command byte with the mask 0xC3 (C = 10ttrr00, isa:10388, :10392-10393), not 0x83.
Run: tools/hostguard/hostguard.sh python3 -I fw/host/tests/test_hostif_w7d5.py   (HOSTIF_IMPL=DIR: hostif.py from DIR)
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


class Fixed:
    """one fixed MISO byte list per frame (padded with 0x00 to the frame length)"""

    def __init__(self, miso):
        self.miso, self.frames = bytes(miso), []

    def __call__(self, out):
        self.frames.append(bytes(out))
        return self.miso[:len(out)] + bytes(max(0, len(out) - len(self.miso)))


class BusyXfer(unittest.TestCase):
    def test_busy_frame_is_refused(self):
        chip = Fixed([0xC0, 0x00, 0x00, 0x00, 0x00, 0x00])        # S BUSY = 1, CNT 00 (isa:10398)
        h = hostif.HostIf(chip)
        with self.assertRaises(hostif.Refused):
            h.xfer(0, 3, 0, [0x1111, 0x2222])
        self.assertEqual(len(chip.frames), 1, "the frame is still clocked (the refusal shows only in its S)")
        self.assertEqual(h.last_status["BUSY"], 1)
        self.assertEqual(len(h.log), 1, "the refused frame is in the write log (A.13.1)")

    def test_busy_frame_refused_also_with_counts_requested(self):
        with self.assertRaises(hostif.Refused):
            hostif.HostIf(Fixed([0xC1, 0x00, 0x00, 0x00])).xfer(3, 0, 1, [])

    def test_busy_and_illegal_is_illegal(self):
        with self.assertRaises(hostif.Illegal) as cm:
            hostif.HostIf(Fixed([0xC0, 0xFF, 0xFF, 0xFF])).xfer(0, 1, 1, [1])
        self.assertEqual(cm.exception.position, 0)

    def test_not_busy_still_accepted(self):
        r = hostif.HostIf(Fixed([0x80, 0x08, 0x00, 0x00])).xfer(0, 3, 0, [0x1111])
        self.assertEqual((r["eff_tx"], r["status"]["BUSY"]), (1, 0))


class XferMask(unittest.TestCase):
    def test_header_len_xfer_bytes(self):
        for c in range(256):
            want_xfer = c & 0xC3 == 0x80 and (c >> 2) & 0xF != 0xF
            if want_xfer:
                self.assertEqual(hostif.header_len(c), 2, f"0x{c:02X} is a legal XFER byte (header C, N)")
            elif c & 0xC0 == 0xC0 or (c & 0xC0 == 0x80):
                self.assertEqual(hostif.header_len(c), 1, f"0x{c:02X} is not a legal command byte: H = 1")

    def test_c0_answered_ff_at_byte_1_is_illegal_pos_0(self):
        with self.assertRaises(hostif.Illegal) as cm:
            hostif.HostIf(Fixed([0x80, 0xFF, 0xFF]))._frame([0xC0, 0x00, 0x00])
        self.assertEqual(cm.exception.position, 0)

    def test_c0_answered_fe_ff_scans_only_byte_1(self):
        """the consequence of B.2 on the plant rtl-ill-ack-fe (s03 step 14, MISO 80 FE FF): with H = 1 for 0xC0 the
        0xFF scan stops at byte 1; FE is neither 00 nor NOT C = 3F, so the frame is a LinkError (reported `error`).
        Before B.2 (mask 0x83: H = 2) the scan reached byte 2 and reported Illegal at position 1. Which reading is
        right is left to docs/plans/w7-d/ADJUDICATE.md; this test pins what the mask fix does."""
        with self.assertRaises(hostif.LinkError):
            hostif.HostIf(Fixed([0x80, 0xFE, 0xFF]))._frame([0xC0, 0x00, 0x00])


if __name__ == "__main__":
    unittest.main()
