# RED STUB of fw/host/hostif.py for tests/test_hostif_b10.py (W3 WP8b B10, main-session follow-up): the frame
# layer of hostif.py as committed (20fdd9a), with the six B10 commands present but wrong: each sends a
# one- or two-byte frame with the wrong content, checks nothing and returns an empty value, so that the
# tests fail by assertion, not by a missing method.
# protoemu host driver, frame layer (W3 plan WP8b-0; isa.md Appendix A: A.3 frames, A.4 status byte, A.5 command
# set, A.6.1-A.6.14). Runs under CPython and MicroPython: no imports. The caller passes xfer(out) -> in,
# one SPI mode-0 exchange with CS_n held low for the whole byte list (one frame = one command, A.3.1).
# Errors raise: LinkError (status byte or ACK impossible: MISO stuck, chip not clocked or not out of reset),
# Refused (ACK 0x00, A.7), Illegal (0xFF from byte k+1 = illegal byte at position k, A.3.2), HostIfError (any
# other unexpected response byte). Arguments that the chip would declare illegal are refused here before sending.
# W3 WP8b step B10 added XFER (A.6.8), RDBOOT (A.6.14), RECCFG (A.6.10), ARM (A.6.11), MARK (A.6.12) and RECCLOSE
# (A.6.13); the per-protocol words are in words.py and the TT board configuration in config.ini. None of this
# frame layer runs on the reference model (host_if is outside its boundary): it is tested against fake chips
# (tests/test_hostif.py, tests/test_hostif_b10.py).

START, STOP, STEP, RESET, MODE_DRIVE, MODE_SHADOW = 0x01, 0x02, 0x03, 0x04, 0x05, 0x06
CLEAR_LATCH = 0x01  # CTRL unit 3 (chip)
REG_X, REG_Y, REG_TR, REG_PC, REG_FLAG_CLR = 0, 1, 2, 3, 4  # WREG core units
ERR_CLR = 0  # WREG chip unit 3
FILLER = 0x5A

STATUS_BITS = (("BUSY", 6), ("ATTN", 5), ("ERR", 4), ("RECSTOP", 3), ("RXNE2", 2), ("RXNE1", 1), ("RXNE0", 0))


class HostIfError(Exception):
    pass


class LinkError(HostIfError):
    pass


class Refused(HostIfError):
    pass


class Illegal(HostIfError):
    def __init__(self, position, msg):
        HostIfError.__init__(self, msg)
        self.position = position


def decode_status(s):
    """A.4: bit 7 is always 1 and S is never 0x00 or 0xFF."""
    if s in (0x00, 0xFF) or not (s & 0x80):
        raise LinkError("status byte 0x%02X: MISO stuck, chip not clocked or not out of reset" % s)
    d = {}
    for name, bit in STATUS_BITS:
        d[name] = (s >> bit) & 1
    return d


def _words(words):
    out = []
    for w in words:
        if not 0 <= w <= 0xFFFF:
            raise ValueError("word 0x%X out of 16 bits" % w)
        out.append(w >> 8)
        out.append(w & 0xFF)
    return out


class HostIf:
    def __init__(self, xfer, prog_depth=256):
        self._spi = xfer          # the SPI exchange of one frame (named _spi: XFER is also a command, A.6.8)
        self.prog_depth = prog_depth
        self.last_status = None

    def _frame(self, out, data_from=None):
        """Send one frame; check S, the ACK in byte 1 and, from data_from on, the 0x5A filler. Return MISO."""
        out = bytes(out)
        miso = bytes(self._spi(out))
        if len(miso) != len(out):
            raise LinkError("frame of %d bytes answered with %d" % (len(out), len(miso)))
        self.last_status = decode_status(miso[0])
        if len(out) < 2:
            return miso
        for k in range(1, len(miso)):
            if miso[k] == 0xFF:
                raise Illegal(k - 1, "command 0x%02X: illegal byte at position %d" % (out[0], k - 1))
        if miso[1] == 0x00:
            raise Refused("command 0x%02X refused (status %s)" % (out[0], self.last_status))
        if miso[1] != (~out[0]) & 0xFF:
            raise LinkError("command 0x%02X: ACK 0x%02X, expected 0x%02X" % (out[0], miso[1], (~out[0]) & 0xFF))
        if data_from is not None:
            for k in range(data_from, len(miso)):
                if miso[k] != FILLER:
                    raise HostIfError("command 0x%02X: byte %d is 0x%02X, expected 0x5A" % (out[0], k, miso[k]))
        return miso

    def nop(self):
        self._frame([0x01, 0x00])
        return self.last_status

    def read(self, ra, n):
        if not 0 <= ra <= 0xFF or n < 0:
            raise ValueError("register address 0x00-0xFF and n >= 0")
        miso = self._frame([0x02, ra, 0x00] + [0x00] * (2 * n))
        if miso[2] != FILLER:
            raise HostIfError("READ: turnaround byte 0x%02X, expected 0x5A" % miso[2])
        return [(miso[3 + 2 * j] << 8) | miso[4 + 2 * j] for j in range(n)]

    def wprog(self, core, pc, words):
        if core not in (0, 1, 2):
            raise ValueError("core 0-2")
        if not 0 <= pc < self.prog_depth:
            raise ValueError("start PC must be below PROG_DEPTH = %d" % self.prog_depth)
        self._frame([0x10 + core, pc] + _words(words), data_from=2)

    def wcfg(self, unit, a, words):
        if unit not in (0, 1, 2, 3):
            raise ValueError("unit 0-3")
        if not 0 <= a <= 0x3F:
            raise ValueError("configuration address must be <= 0x3F")
        self._frame([0x20 + unit, a] + _words(words), data_from=2)

    def ctrl(self, unit, sub):
        legal = (START, STOP, STEP, RESET, MODE_DRIVE, MODE_SHADOW) if unit in (0, 1, 2) else (
            (CLEAR_LATCH,) if unit == 3 else ())
        if sub not in legal:
            raise ValueError("CTRL unit %d has no subcode 0x%02X" % (unit, sub))
        self._frame([0x30 + unit, sub, 0x00], data_from=2)

    def wevt(self, set_mask, clr_mask):
        if set_mask == 0 and clr_mask == 0:
            raise ValueError("WEVT with SET = CLR = 0 is illegal")
        if not (0 <= set_mask <= 0xFF and 0 <= clr_mask <= 0xFF):
            raise ValueError("masks are 8 bits")
        self._frame([0x40, set_mask, clr_mask, 0x00], data_from=2)

    def wreg(self, unit, idx, value):
        if unit not in (0, 1, 2, 3):
            raise ValueError("unit 0-3")
        if not (0 <= idx <= 0xFF and 0 <= value <= 0xFFFF):
            raise ValueError("index 8 bits, value 16 bits")
        self._frame([0x50 + unit, idx, value >> 8, value & 0xFF, 0x00], data_from=2)

    def hifclr(self, mask):
        if not 0 <= mask <= 0xFF:
            raise ValueError("mask is 8 bits")
        self._frame([0x04, mask])

    def xfer(self, tt, rr, n_rx, tx_words):
        self._spi(bytes([0x00, 0x00]))
        return {"status": {"BUSY": 0}, "rx_avail": 0, "tx_free": 0, "eff_rx": 0, "eff_tx": 0, "rx": []}

    def rdboot(self, a, n):
        self._spi(bytes([0x00]))
        return []

    def reccfg(self, r0, r1):
        self._spi(bytes([0x05]))

    def arm(self):
        self._spi(bytes([0x06]))

    def mark(self, tag):
        self._spi(bytes([0x07]))

    def recclose(self):
        self._spi(bytes([0x08]))
