"""W7-A1 tests of fw/host/hostif.py (role 乙; docs/plans/w7-a1/README.md §1, §2): the five defects of the W3 driver
(u06 = docs/plans/2026-11-19-w4-understand/06-appA-host-if.md:752-776; W7-P1 README §7 table) and the load / reload
routine of K3-17 (isa A.13.1 steps 2-9 with the write-log CRC check, A.10.2). The chip side is a fake that answers as
isa Appendix A says (A.3.2 response codes, A.5 header lengths, A.6.9 HIFCLR, A.6.10 RECCFG with A.10.3 legality,
A.6.12 MARK with its action-point refusal, A.9 PARAM, A.10.1 HIF_ERR, A.10.2 HIF_CRC); the same tests on the chip are
test/host/a1.py. Written before the fix and run red on hostif.py of ca63232e (docs/plans/w7-a1/local-runs.txt).
Run: PYTHONDONTWRITEBYTECODE=1 python3 fw/host/tests/test_hostif_a1.py     (HOSTIF_IMPL=DIR: hostif.py from DIR)
Every loop of the fakes is bounded by the frame length; the load routine's polls are bounded by its own limit.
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
HDR = {0x01: 1, 0x02: 2, 0x03: 3, 0x04: 2, 0x05: 5, 0x06: 1, 0x07: 3, 0x08: 1, 0x40: 3}   # isa A.5 header bytes


def crc_ref(data):
    """CRC-16/IBM-3740 written out here (isa A.10.2): poly 0x1021, init 0xFFFF, no reflection, no final XOR."""
    c = 0xFFFF
    for b in data:
        c ^= b << 8
        for _ in range(8):
            c = ((c << 1) ^ 0x1021) & 0xFFFF if c & 0x8000 else (c << 1) & 0xFFFF
    return c


class Chip:
    """A fake chip behind one SPI exchange per frame (isa Appendix A). Registers: read map values in regs; HIF_ERR,
    HIF_CRC kept here; PARAM from fifo_depth; BUSY for the first busy_frames frames."""

    def __init__(self, fifo_depth=8, regs=None, busy_frames=0, mark_ref_at_action=False, recording=True,
                 rx=None, design_id=0x25F40EC8, crc_bug=False, op_rej=False):
        self.regs = dict(regs or {})
        self.fifo_depth, self.busy, self.mark_ref_at_action = fifo_depth, busy_frames, mark_ref_at_action
        self.recording, self.rx, self.design_id, self.crc_bug, self.op_rej = recording, list(rx or []), design_id, crc_bug, op_rej
        self.hif_err, self.crc, self.frames, self.resets, self.halted = 0, 0xFFFF, [], 0, [True] * 3
        self.prog = {}

    def reset(self):
        self.resets += 1
        self.hif_err, self.crc = 0, 0xFFFF
        self.halted = [True] * 3

    def reg(self, ra):
        fixed = {0x38: self.design_id >> 16, 0x39: self.design_id & 0xFFFF,
                 0x3A: (1 << 13) | (0 << 8) | (8 << 4) | self.fifo_depth, 0x3B: 0x0029, 0x40: self.hif_err,
                 0x41: self.crc, 0x31: int(self.op_rej)}
        return fixed.get(ra, self.regs.get(ra, 0))

    def __call__(self, out):
        out = bytes(out)
        self.frames.append(out)
        busy = self.busy > 0
        self.busy -= 1 if busy else 0
        s = 0xC0 if busy else 0x80
        c = out[0]
        miso = [s]
        n = len(out)
        if c in (0x01,):
            return bytes(miso + [0xFE] * (n > 1))
        if c == 0x02:
            body = [0xFD, 0x5A]
            for j in range((n - 3) // 2 + 1):
                w = self.reg((out[1] + j) % 256)
                body += [w >> 8, w & 0xFF]
            return bytes(miso + body[:n - 1])
        if c == 0x04:
            m = out[1] if n > 1 else None
            if m is not None and (m == 0 or m & 0x60):
                return bytes(miso + [0xFB] + [0xFF] * (n - 2))
            if m is not None:
                self.hif_err &= ~(m & 0x1F)
                if m & 0x80:
                    self.crc = 0xFFFF
            return bytes(miso + [0xFB] + [0x5A] * (n - 2))
        if c == 0x05:
            ill = n >= 5 and bool(hostif_reccfg_illegal((out[1] << 8) | out[2], (out[3] << 8) | out[4]))
            return bytes(miso + [0xFA, 0x5A, 0x5A, 0x5A] [:n - 1] + ([0xFF] if ill else [0x5A]) * max(0, n - 5))
        if c == 0x07:
            if not self.recording:
                self.hif_err |= 0x08
                return bytes(miso + [0x00] * (n - 1))
            if n >= 3 and self.mark_ref_at_action:
                self.hif_err |= 0x08
            return bytes(miso + [0xF8] + [0x5A] * (n - 2))
        if 0x10 <= c <= 0x12:
            if busy:
                self.hif_err |= 0x02
                return bytes(miso + [0x00] * (n - 1))
            pc = out[1]
            if pc >= 256:
                return bytes(miso + [0xEF] + [0xFF] * (n - 2))
            for j in range((n - 2) // 2):
                hi, lo = out[2 + 2 * j], out[3 + 2 * j]
                a = (pc + j) % 256
                self.prog[(c & 3, a)] = (hi << 8) | lo
                self.crc = crc_ref_step(self.crc, [c & 3, a, hi, lo]) ^ (1 if self.crc_bug else 0)
            return bytes(miso + [(~c) & 0xFF] + [0x5A] * (n - 2))
        if 0x20 <= c <= 0x23 or 0x50 <= c <= 0x53 or c == 0x40:
            return bytes(miso + [(~c) & 0xFF] + [0x5A] * (n - 2))
        if 0x30 <= c <= 0x33:
            if c != 0x33 and out[1] == 0x01:
                self.halted[c & 3] = False
            return bytes(miso + [(~c) & 0xFF] + [0x5A] * (n - 2))
        if c & 0x83 == 0x80 and (c >> 2) & 0xF != 0xF:
            rr = (c >> 2) & 3
            n_rx = out[1] >> 4
            avail = min(len(self.rx), self.fifo_depth) if rr != 3 else 0
            eff = min(n_rx, avail)
            body = [(avail << 4) | (self.fifo_depth if (c >> 4) & 3 != 3 else 0)]
            for j in range((n - 2) // 2):
                w = self.rx.pop(0) if j < eff else 0
                body += [w >> 8, w & 0xFF]
            return bytes(miso + body)
        return bytes(miso + [0xFF] * (n - 1))


def crc_ref_step(c, data):
    for b in data:
        c ^= b << 8
        for _ in range(8):
            c = ((c << 1) ^ 0x1021) & 0xFFFF if c & 0x8000 else (c << 1) & 0xFFFF
    return c


def hostif_reccfg_illegal(r0, r1):
    """A.10.3 legality written out here (not taken from hostif.py)."""
    bad = []
    if r0 >> 12:
        bad.append("REC_CFG0[15:12]")
    if (r0 >> 1) & 3 == 3:
        bad.append("TRACE_W = 3")
    if r1 >> 9:
        bad.append("REC_CFG1[15:9]")
    if r1 & 1:
        a, b = (r1 >> 1) & 0xF, (r1 >> 5) & 0xF
        if a > 12 or b > 12 or a == b:
            bad.append("pair")
    return bad


class Fixed:
    """answers every frame with the same MISO bytes (cut or zero-padded to the frame length)"""

    def __init__(self, miso):
        self.miso, self.frames = bytes(miso), []

    def __call__(self, out):
        self.frames.append(bytes(out))
        return self.miso[:len(out)] + bytes(max(0, len(out) - len(self.miso)))


# ---------------------------------------------------------------- defect 1: 0xFF in data is data (A.3.2, A.6.2)
class D1FFPayload(unittest.TestCase):
    def test_read_hif_crc_ffff_after_hifclr(self):
        chip = Chip()
        h = hostif.HostIf(chip)
        self.assertEqual(h.read(0x41, 1), [0xFFFF])

    def test_read_data_bytes_ff(self):
        chip = Chip(regs={0x10: 0xFFFF, 0x11: 0xFF00, 0x12: 0x00FF})
        self.assertEqual(hostif.HostIf(chip).read(0x10, 3), [0xFFFF, 0xFF00, 0x00FF])

    def test_rdboot_data_ff(self):
        chip = Fixed([S_OK, 0xFC, 0x5A, 0x5A, 0xFF, 0xFF, 0x00, 0xFF])
        self.assertEqual(hostif.HostIf(chip).rdboot(0, 2), [0xFFFF, 0x00FF])

    def test_xfer_rx_words_with_ff(self):
        chip = Chip(rx=[0x00FF, 0xFFFF, 0xFF00])
        r = hostif.HostIf(chip).xfer(3, 0, 3, [])
        self.assertEqual(r["rx"], [0x00FF, 0xFFFF, 0xFF00])

    def test_illegal_command_still_reported_at_position_0(self):
        with self.assertRaises(hostif.Illegal) as cm:
            hostif.HostIf(Fixed([S_OK, 0xFF, 0xFF]))._frame([0x09, 0x00, 0x00])
        self.assertEqual(cm.exception.position, 0)

    def test_illegal_argument_reported_at_its_position(self):
        # WPROG with an illegal PC: 0xFF from MISO byte 2 = illegal byte at position 1 (A.6.3, A.3.2)
        with self.assertRaises(hostif.Illegal) as cm:
            hostif.HostIf(Fixed([S_OK, 0xEF, 0xFF, 0xFF]), prog_depth=256).wprog(0, 0x10, [0x1234])
        self.assertEqual(cm.exception.position, 1)
        # WEVT: an illegal mask pair would show 0xFF from byte 3 (position 2)
        with self.assertRaises(hostif.Illegal) as cm:
            hostif.HostIf(Fixed([S_OK, 0xBF, 0x5A, 0xFF]))._frame([0x40, 0x01, 0x00, 0x00])
        self.assertEqual(cm.exception.position, 2)

    def test_xfer_illegal_command_still_reported(self):
        with self.assertRaises(hostif.Illegal) as cm:
            hostif.HostIf(Fixed([S_OK, 0xFF, 0xFF, 0xFF])).xfer(0, 1, 1, [1])
        self.assertEqual(cm.exception.position, 0)

    def test_ff_after_the_header_of_a_write_is_not_illegal(self):
        # a 0xFF in the filler of a write after its header is no response code: a protocol error, not Illegal
        with self.assertRaises(hostif.HostIfError) as cm:
            hostif.HostIf(Fixed([S_OK, 0xDF, 0x5A, 0xFF])).wcfg(0, 0, [0x1234])
        self.assertNotIsInstance(cm.exception, hostif.Illegal)


# ---------------------------------------------------------------- defect 2: HIFCLR (A.6.9)
class D2Hifclr(unittest.TestCase):
    def test_illegal_masks_refused_before_sending(self):
        chip = Chip()
        for m in (0x00, 0x20, 0x40, 0x60, 0xBF, 0x3F):
            with self.subTest(m=m), self.assertRaises(ValueError):
                hostif.HostIf(chip).hifclr(m)
        self.assertEqual(chip.frames, [])

    def test_hifclr_clocks_the_byte_after_m(self):
        chip = Chip()
        hostif.HostIf(chip).hifclr(0x9F)
        self.assertEqual(chip.frames, [bytes([0x04, 0x9F, 0x00])])

    def test_chip_illegal_mask_seen_in_byte_2(self):
        chip = Chip()
        with self.assertRaises(hostif.Illegal) as cm:
            hostif.HostIf(chip)._frame([0x04, 0x00, 0x00])
        self.assertEqual(cm.exception.position, 1)


# ---------------------------------------------------------------- defect 3: RECCFG (A.6.10, A.10.3)
class D3Reccfg(unittest.TestCase):
    ILLEGAL = [(0x1F14, 0), (0x8000, 0), (0x0F16, 0), (0x0006, 0), (0x0F14, 0x0200), (0x0F14, 0x8000),
               (0x0F14, 1 | (3 << 1) | (3 << 5)), (0x0F14, 1 | (13 << 1) | (2 << 5)), (0x0F14, 1 | (2 << 1) | (15 << 5))]

    def test_illegal_values_refused_before_sending(self):
        chip = Chip()
        for r0, r1 in self.ILLEGAL:
            self.assertTrue(hostif_reccfg_illegal(r0, r1), (hex(r0), hex(r1)))
            with self.subTest(r0=hex(r0), r1=hex(r1)), self.assertRaises(ValueError):
                hostif.HostIf(chip).reccfg(r0, r1)
        self.assertEqual(chip.frames, [])

    def test_legal_values_clock_six_bytes(self):
        chip = Chip()
        h = hostif.HostIf(chip)
        h.reccfg(0x0F14, 0)
        h.reccfg(0x010D, 1 | (2 << 1) | (5 << 5))
        h.reccfg(0x0F14, (7 << 1) | (7 << 5))          # PAIR_EN = 0: the indices are not judged
        self.assertEqual(chip.frames[0], bytes([0x05, 0x0F, 0x14, 0x00, 0x00, 0x00]))
        self.assertEqual(len(chip.frames), 3)
        self.assertTrue(all(len(f) == 6 for f in chip.frames))

    def test_chip_illegal_seen_in_byte_5(self):
        with self.assertRaises(hostif.Illegal) as cm:
            hostif.HostIf(Chip())._frame([0x05, 0x0F, 0x14, 0x00, 0x67, 0x00])   # PAIR_EN, PAIR_A = PAIR_B = 3
        self.assertEqual(cm.exception.position, 4)


# ---------------------------------------------------------------- defect 4: MARK refused at the action point (A.6.12)
class D4Mark(unittest.TestCase):
    def test_refused_at_action_point_raises(self):
        chip = Chip(mark_ref_at_action=True)
        with self.assertRaises(hostif.Refused):
            hostif.HostIf(chip).mark(0x1234)
        self.assertIn(bytes([0x07, 0x12, 0x34]), chip.frames)

    def test_refused_at_byte_0_raises(self):
        with self.assertRaises(hostif.Refused):
            hostif.HostIf(Chip(recording=False)).mark(0x1234)

    def test_accepted_mark_returns_and_leaves_hif_err_0(self):
        chip = Chip()
        h = hostif.HostIf(chip)
        h.mark(0xBEEF)
        self.assertIn(bytes([0x07, 0xBE, 0xEF]), chip.frames)
        self.assertEqual(chip.hif_err, 0)

    def test_mark_ref_already_set_is_not_sent(self):
        chip = Chip()
        chip.hif_err = 0x08
        with self.assertRaises(hostif.HostIfError):
            hostif.HostIf(chip).mark(0x0001)
        self.assertFalse([f for f in chip.frames if f[0] == 0x07])


# ---------------------------------------------------------------- defect 5: FIFO_DEPTH from PARAM (A.6.8, A.9)
class D5Depth(unittest.TestCase):
    def test_param_sets_depth(self):
        h = hostif.HostIf(Chip(fifo_depth=6))
        p = h.param()
        self.assertEqual((h.fifo_depth, p["fifo_depth"]), (6, 6))

    def test_count_above_param_depth_is_link_error(self):
        for cnt in (0x07, 0x70):
            chip = Chip(fifo_depth=6)
            h = hostif.HostIf(chip)
            h.param()
            fixed = Fixed([S_OK, cnt, 0, 0])
            h._spi = fixed
            with self.subTest(cnt=hex(cnt)), self.assertRaises(hostif.LinkError):
                h.xfer(3, 0, 1, [])

    def test_count_at_param_depth_accepted(self):
        for cnt in (0x06, 0x60):
            chip = Chip(fifo_depth=6)
            h = hostif.HostIf(chip)
            h.param()
            h._spi = Fixed([S_OK, cnt] + ([0x12, 0x34] if cnt >> 4 else [0, 0]))   # data only when rx_avail > 0
            with self.subTest(cnt=hex(cnt)):
                r = h.xfer(3, 0, 1, [])
                self.assertEqual((r["rx_avail"], r["tx_free"]), (cnt >> 4, cnt & 0xF))

    def test_depth_outside_1_8_is_link_error(self):
        for d in (0, 9, 15):
            with self.subTest(d=d), self.assertRaises(hostif.LinkError):
                hostif.HostIf(Chip(fifo_depth=d)).param()

    def test_no_literal_depth_8_check(self):
        src = (pathlib.Path(hostif.__file__)).read_text()
        self.assertNotIn("rx_avail > 8", src)
        self.assertNotIn("tx_free > 8", src)


# ---------------------------------------------------------------- K3-17: load and reload (A.13.1 steps 2-9, A.10.2)
LOOP10 = [0xC600, 0x4510, 0xC810, 0x8008, 0x4000, 0xC400, 0xC004, 0x4000, 0xC811, 0x4000]


class Crc(unittest.TestCase):
    def test_check_value(self):
        self.assertEqual(hostif.crc16(b"123456789"), 0x29B1)
        self.assertEqual(crc_ref(b"123456789"), 0x29B1)

    def test_a102_vectors_from_a_write_log(self):
        def log_of(frames):
            h = hostif.HostIf(Chip())
            for core, pc, ws in frames:
                h.wprog(core, pc, ws)
            return h.log
        self.assertEqual(hostif.log_crc(log_of([])), 0xFFFF)
        self.assertEqual(hostif.log_crc(log_of([(0, 0, [0x2500])])), 0x7DD3)
        self.assertEqual(hostif.log_crc(log_of([(1, 0x10, [0xC600]), (1, 0x11, [0x4510])])), 0x90A8)
        self.assertEqual(hostif.log_crc(log_of([(0, 0, LOOP10)])), 0x2FC5)

    def test_refused_illegal_and_partial_words_do_not_count(self):
        log = [(bytes([0x10, 0x00, 0x25, 0x00]), bytes([0x80, 0x00])),          # refused
               (bytes([0x10, 0x00, 0x25, 0x00]), bytes([0x80, 0xFF])),          # illegal command answer
               (bytes([0x10, 0x00, 0x25, 0x00, 0x12]), bytes([0x80, 0xEF])),    # accepted, a partial second word
               (bytes([0x10, 0xFF, 0x26, 0x00]), bytes([0x80, 0xEF]))]          # PC 0xFF >= PROG_DEPTH 128: illegal
        self.assertEqual(hostif.log_crc(log, prog_depth=128), 0x7DD3)

    def test_crc_restarts_at_hifclr_bit7(self):
        h = hostif.HostIf(Chip())
        h.wprog(0, 0, [0x1111])
        h.hifclr(0x80)
        h.wprog(0, 0, [0x2500])
        self.assertEqual(hostif.log_crc(h.log), 0x7DD3)

    def test_every_frame_is_logged_with_miso_0_and_1(self):
        chip = Chip()
        h = hostif.HostIf(chip)
        h.nop()
        h.read(0x41, 1)
        self.assertEqual([m for m, _ in h.log], chip.frames)
        self.assertTrue(all(len(s) == 2 for _, s in h.log))


IMG = {"core": 0, "pc": 0, "words": LOOP10, "cfg": [(0x00, [0x1000]), (0x02, [0x2800, 0x0000])], "regs": [(1, 0x1000)]}


class Load(unittest.TestCase):
    def test_load_runs_steps_2_to_9(self):
        chip = Chip(busy_frames=3)
        h = hostif.HostIf(chip)
        rep = hostif.load_session(h, chip.reset, [IMG], design_id=0x25F40EC8, chip_cfg=[(0x05, [0x0000])], start=[0])
        self.assertEqual(chip.resets, 1)
        self.assertEqual(rep["crc"], 0x2FC5)
        self.assertEqual(rep["fifo_depth"], 8)
        cmds = [f[0] for f in chip.frames]
        self.assertIn(0x04, cmds)                                    # step 5 HIFCLR 0x9F
        self.assertEqual(chip.frames[cmds.index(0x04)][:2], bytes([0x04, 0x9F]))
        self.assertEqual(chip.frames[-1][:2], bytes([0x30, 0x01]))    # step 9: START core 0 is the last frame
        self.assertFalse(chip.halted[0])
        # step 7: HIF_CRC, CHIP_STAT, HIF_ERR read after the last WPROG/WCFG and before START
        reads = [i for i, f in enumerate(chip.frames) if f[0] == 0x02]
        self.assertTrue(any(chip.frames[i][1] == 0x41 for i in reads))

    def test_reload_resets_and_repeats(self):
        chip = Chip()
        h = hostif.HostIf(chip)
        hostif.load_session(h, chip.reset, [IMG], start=[0])
        n1 = len(chip.frames)
        img2 = dict(IMG, words=[0x2500])
        rep = hostif.load_session(h, chip.reset, [img2], start=[0])
        self.assertEqual(chip.resets, 2)
        self.assertEqual(rep["crc"], 0x7DD3)
        self.assertEqual([m for m, _ in h.log], chip.frames[n1:])     # the write log restarts at the reset

    def test_crc_mismatch_raises(self):
        chip = Chip(crc_bug=True)
        h = hostif.HostIf(chip)
        with self.assertRaises(hostif.LoadError):
            hostif.load_session(h, chip.reset, [IMG], start=[0])
        self.assertTrue(chip.halted[0])                               # never started

    def test_design_id_mismatch_raises(self):
        chip = Chip(design_id=0x12345678)
        with self.assertRaises(hostif.LoadError):
            hostif.load_session(hostif.HostIf(chip), chip.reset, [IMG], design_id=0x25F40EC8, start=[0])

    def test_op_rej_raises(self):
        chip = Chip(op_rej=True)
        with self.assertRaises(hostif.LoadError):
            hostif.load_session(hostif.HostIf(chip), chip.reset, [IMG], start=[0])

    def test_busy_forever_raises_within_the_poll_limit(self):
        chip = Chip(busy_frames=10 ** 6)
        with self.assertRaises(hostif.LoadError):
            hostif.load_session(hostif.HostIf(chip), chip.reset, [IMG], start=[0], polls=5)
        self.assertLessEqual(len(chip.frames), 5)


class MicroPython(unittest.TestCase):
    def test_no_imports(self):
        src = pathlib.Path(hostif.__file__).read_text()
        self.assertEqual([l for l in src.splitlines() if l.strip().startswith(("import ", "from "))], [])


if __name__ == "__main__":
    r = unittest.main(exit=False, verbosity=1).result
    bad = {getattr(t, "test_case", t).id() for t, _ in r.failures + r.errors}
    n, f = r.testsRun, len(bad)
    print(f"HOSTIF-A1 SUMMARY pass={n - f} fail={f}")
    sys.exit(1 if f else 0)
