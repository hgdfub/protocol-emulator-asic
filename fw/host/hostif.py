# protoemu host driver, frame layer (W3 plan WP8b-0; isa.md Appendix A: A.3 frames, A.4 status byte, A.5 command
# set, A.6.1-A.6.14). Runs under CPython and MicroPython: no imports. The caller passes xfer(out) -> in,
# one SPI mode-0 exchange with CS_n held low for the whole byte list (one frame = one command, A.3.1).
# Errors raise: LinkError (status byte or ACK impossible: MISO stuck, chip not clocked or not out of reset),
# Refused (ACK 0x00, A.7), Illegal (0xFF from byte k+1 = illegal byte at position k, A.3.2), HostIfError (any
# other unexpected response byte). Arguments that the chip would declare illegal are refused here before sending.
# W3 WP8b step B10 added XFER (A.6.8), RDBOOT (A.6.14), RECCFG (A.6.10), ARM (A.6.11), MARK (A.6.12) and RECCLOSE
# (A.6.13); the per-protocol words are in words.py and the TT board configuration in config.ini. None of this
# frame layer runs on the reference model (host_if is outside its boundary): it is tested against fake chips
# (tests/test_hostif.py, tests/test_hostif_b10.py, tests/test_hostif_a1.py) and, from W7, on the RTL through the
# cocotb host (test/host, docs/plans/w7-a1/README.md).
# W7-A1 (u06 = docs/plans/2026-11-19-w4-understand/06-appA-host-if.md §4): (1) 0xFF is a response code only in the
# MISO bytes 1..H of a command with an H-byte header (A.3.2, A.5); READ, RDBOOT and XFER data may hold 0xFF;
# (2) HIFCLR refuses M = 0 and M[6:5] != 0 locally and clocks the byte after M, where the chip shows an illegal M
# (A.6.9); (3) RECCFG checks A.10.3 legality locally and clocks the byte after R1L (A.6.10); (4) MARK reads HIF_ERR
# before and after, so a refusal at the action point (MARK_REF, A.6.12) raises Refused; (5) FIFO_DEPTH comes from
# PARAM (param(), A.9, A.13.1 step 4), never a literal (A.6.8). K3-17: every frame goes into a write log (A.13.1),
# log_crc() computes HIF_CRC from it (A.10.2) and load_session() runs A.13.1 steps 2-9; a reload is another
# load_session() (it starts with the chip reset).

START, STOP, STEP, RESET, MODE_DRIVE, MODE_SHADOW = 0x01, 0x02, 0x03, 0x04, 0x05, 0x06
CLEAR_LATCH = 0x01  # CTRL unit 3 (chip)
REG_X, REG_Y, REG_TR, REG_PC, REG_FLAG_CLR = 0, 1, 2, 3, 4  # WREG core units
ERR_CLR = 0  # WREG chip unit 3
FILLER = 0x5A
FIFO_DEPTH_MAX = 8      # A.6.8 count snapshot: "With FIFO_DEPTH <= 8 each nibble is <= 8" (until PARAM is read)
RA_CHIP_STAT, RA_PARAM, RA_HIF_ERR, RA_HIF_CRC = 0x31, 0x3A, 0x40, 0x41     # A.9
MARK_REF = 0x08         # HIF_ERR bit 3 (A.10.1)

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


class LoadError(HostIfError):
    """A.13.1 step 3, 4 or 7 failed: BUSY never cleared, wrong design ID, CRC or error bits after loading."""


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


def header_len(c):
    """A.5: the header bytes (command byte included) of command byte c; an illegal command byte has 1."""
    fixed = {0x01: 1, 0x02: 2, 0x03: 3, 0x04: 2, 0x05: 5, 0x06: 1, 0x07: 3, 0x08: 1, 0x40: 3}
    if c in fixed:
        return fixed[c]
    if 0x10 <= c <= 0x12 or 0x20 <= c <= 0x23 or 0x30 <= c <= 0x33:
        return 2
    if 0x50 <= c <= 0x53:
        return 4
    if c & 0xC3 == 0x80 and (c >> 2) & 0xF != 0xF:      # XFER = 10ttrr00 (A.5, A.6.8)
        return 2
    return 1


def reccfg_errors(r0, r1):
    """A.10.3: why (REC_CFG0, REC_CFG1) is illegal; [] if it is legal."""
    e = []
    if r0 >> 12:
        e.append("REC_CFG0[15:12] must be 0")
    if (r0 >> 1) & 3 == 3:
        e.append("TRACE_W = 3")
    if r1 >> 9:
        e.append("REC_CFG1[15:9] must be 0")
    if r1 & 1:
        a, b = (r1 >> 1) & 0xF, (r1 >> 5) & 0xF
        if a > 12 or b > 12:
            e.append("PAIR index above 12")
        if a == b:
            e.append("PAIR_A = PAIR_B")
    return e


def crc16(data, crc=0xFFFF):
    """CRC-16/IBM-3740 (A.10.2): polynomial 0x1021, no reflection, no final XOR; init 0xFFFF unless crc is given."""
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


def log_crc(log, prog_depth=256):
    """HIF_CRC from a write log [(mosi bytes, miso bytes 0-1)] (A.10.2): every accepted program word since the last
    accepted HIFCLR with M[7] = 1, in order, as {core, address, word high, word low}. A WPROG counts when its ACK is
    NOT C and its PC < prog_depth; a partial word at the end of a frame does not count."""
    crc = 0xFFFF
    for mosi, miso in log:
        if len(mosi) < 2 or len(miso) < 2:
            continue
        c = mosi[0]
        if c == 0x04 and miso[1] == 0xFB and mosi[1] & 0x80 and not mosi[1] & 0x60:
            crc = 0xFFFF
        elif 0x10 <= c <= 0x12 and miso[1] == (~c) & 0xFF and mosi[1] < prog_depth:
            for j in range((len(mosi) - 2) // 2):
                crc = crc16([c & 3, (mosi[1] + j) % prog_depth, mosi[2 + 2 * j], mosi[3 + 2 * j]], crc)
    return crc


class HostIf:
    def __init__(self, xfer, prog_depth=256, fifo_depth=None):
        self._spi = xfer          # the SPI exchange of one frame (named _spi: XFER is also a command, A.6.8)
        self.prog_depth = prog_depth
        self.fifo_depth = fifo_depth    # from PARAM (param()); None until read
        self.last_status = None
        self.log = []             # the write log of A.13.1: (MOSI bytes, MISO bytes 0 and 1) per frame

    def new_session(self):
        """after a chip reset: the write log starts again (A.13.1)"""
        self.log = []

    def exchange(self, out):
        """one frame through the caller's exchange, logged (A.13.1 write log); returns MISO"""
        out = bytes(out)
        miso = bytes(self._spi(out))
        self.log.append((out, miso[:2]))
        return miso

    def _frame(self, out, data_from=None):
        """Send one frame; check S, the response codes in bytes 1..H (H = header length, A.3.2, A.5), the ACK in
        byte 1 and, from data_from on, the 0x5A filler. Return MISO."""
        out = bytes(out)
        miso = self.exchange(out)
        if len(miso) != len(out):
            raise LinkError("frame of %d bytes answered with %d" % (len(out), len(miso)))
        self.last_status = decode_status(miso[0])
        if len(out) < 2:
            return miso
        for k in range(1, min(header_len(out[0]), len(miso) - 1) + 1):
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

    def param(self):
        """A.13.1 step 4: READ PARAM (A.9); FIFO_DEPTH (1-8) and PCW are taken from it (PROG_DEPTH = 2^PCW)."""
        p = self.read(RA_PARAM, 1)[0]
        depth, pcw, version = p & 0xF, (p >> 4) & 0xF, p >> 13
        if not 1 <= depth <= FIFO_DEPTH_MAX:
            raise LinkError("PARAM 0x%04X: FIFO_DEPTH %d outside 1-%d" % (p, depth, FIFO_DEPTH_MAX))
        if version != 1:
            raise LinkError("PARAM 0x%04X: host protocol version %d, this driver speaks 1" % (p, version))
        if not 1 <= pcw <= 8:
            raise LinkError("PARAM 0x%04X: PCW %d" % (p, pcw))
        self.fifo_depth, self.prog_depth = depth, 1 << pcw
        return {"param": p, "fifo_depth": depth, "pcw": pcw, "version": version}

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
        """HIFCLR (A.6.9): M[4:0] clears HIF_ERR bits, M[7] resets the CRC; M = 0 and M[6:5] != 0 are illegal and
        refused here. The byte after M is clocked: there the chip shows an illegal M (0xFF) or 0x5A."""
        if not 0 <= mask <= 0xFF:
            raise ValueError("mask is 8 bits")
        if mask == 0 or mask & 0x60:
            raise ValueError("HIFCLR mask 0x%02X is illegal (M = 0 or M[6:5] != 0, A.6.9)" % mask)
        self._frame([0x04, mask, 0x00], data_from=2)

    def xfer(self, tt, rr, n_rx, tx_words):
        """XFER (A.6.8): one full-duplex FIFO frame. tt = TX core (3 = none), rr = RX core (3 = none); n_rx words
        requested from core rr, tx_words offered to core tt. Clocks max(n_rx, len(tx_words)) words (at least
        max(eff_tx, eff_rx), A.6.8). Returns {"status", "rx_avail", "tx_free", "eff_rx", "eff_tx", "rx"}: rx holds
        the eff_rx popped words; tx_words[:eff_tx] were pushed. The count nibbles are checked against the
        FIFO_DEPTH that param() read from PARAM, or against the A.6.8 bound 8 before PARAM is read."""
        n_tx = len(tx_words)
        if not (0 <= tt <= 3 and 0 <= rr <= 3) or (tt == 3 and rr == 3):
            raise ValueError("XFER: tt and rr 0-3, not both 3")
        if not (0 <= n_rx <= 15 and n_tx <= 15):
            raise ValueError("XFER: at most 15 words each way")
        if (tt == 3 and n_tx) or (rr == 3 and n_rx):
            raise ValueError("XFER: words for core 3 (none)")
        n = max(n_rx, n_tx)
        out = [0x80 | (tt << 4) | (rr << 2), (n_rx << 4) | n_tx] + _words(list(tx_words) + [0] * (n - n_tx))
        miso = self.exchange(out)
        if len(miso) != len(out):
            raise LinkError("frame of %d bytes answered with %d" % (len(out), len(miso)))
        self.last_status = decode_status(miso[0])
        if miso[1] == 0xFF:                     # the only response-code byte of XFER (A.6.8 legality: byte 0 only)
            raise Illegal(0, "XFER: illegal byte at position 0")
        if self.last_status["BUSY"]:            # a frame that begins while BUSY is refused whole (isa:10232, :10398):
            raise Refused("XFER refused: frame began while BUSY (status %s)" % (self.last_status,))  # CNT 00
        depth = self.fifo_depth if self.fifo_depth is not None else FIFO_DEPTH_MAX
        rx_avail, tx_free = miso[1] >> 4, miso[1] & 0xF
        if rx_avail > depth or tx_free > depth:
            raise LinkError("XFER: count byte 0x%02X above the FIFO depth %d" % (miso[1], depth))
        eff_rx, eff_tx = min(n_rx, rx_avail), min(n_tx, tx_free)
        words = [(miso[2 + 2 * j] << 8) | miso[3 + 2 * j] for j in range(n)]
        for j in range(eff_rx, n):
            if words[j] != 0:
                raise HostIfError("XFER: MISO word %d is 0x%04X beyond eff_rx = %d, expected 0x0000" % (j, words[j], eff_rx))
        return {"status": self.last_status, "rx_avail": rx_avail, "tx_free": tx_free, "eff_rx": eff_rx,
                "eff_tx": eff_tx, "rx": words[:eff_rx]}

    def rdboot(self, a, n):
        """RDBOOT (A.6.14): n words of the closed BOOT tape from record-SRAM word address a."""
        if not (0 <= a <= 0xFFFF and n >= 0):
            raise ValueError("RDBOOT: 16-bit address and n >= 0")
        miso = self._frame([0x03, a >> 8, a & 0xFF, 0x00] + [0x00] * (2 * n))
        if miso[2] != FILLER or miso[3] != FILLER:
            raise HostIfError("RDBOOT: bytes 2-3 0x%02X 0x%02X, expected 0x5A" % (miso[2], miso[3]))
        return [(miso[4 + 2 * j] << 8) | miso[5 + 2 * j] for j in range(n)]

    def reccfg(self, r0, r1):
        """RECCFG (A.6.10): write both record-control registers (layout and legality A.10.3, checked here first);
        the byte after R1L is clocked, where the chip shows an illegal value (0xFF) or 0x5A."""
        ws = _words([r0, r1])
        e = reccfg_errors(r0, r1)
        if e:
            raise ValueError("RECCFG 0x%04X 0x%04X is illegal: %s (A.10.3)" % (r0, r1, "; ".join(e)))
        self._frame([0x05] + ws + [0x00], data_from=2)

    def arm(self):
        """ARM (A.6.11): start a BOOT tape; Refused unless the precondition of A.6.11 holds."""
        self._frame([0x06, 0x00])

    def mark(self, tag):
        """MARK (A.6.12): a MARK record with the 16-bit tag. A refusal at the action point (the recorder stopped
        during the header) does not show in the frame: HIF_ERR is read before and after, and a new MARK_REF raises
        Refused. If MARK_REF is already set, nothing is sent (the driver could not tell): clear it with HIFCLR 0x08."""
        _words([tag])
        if self.read(RA_HIF_ERR, 1)[0] & MARK_REF:
            raise HostIfError("MARK not sent: HIF_ERR.MARK_REF is already set (clear it with HIFCLR 0x08 first)")
        self._frame([0x07] + _words([tag]), data_from=2)
        e = self.read(RA_HIF_ERR, 1)[0]
        if e & MARK_REF:
            raise Refused("MARK 0x%04X refused at its action point (HIF_ERR 0x%04X, MARK_REF)" % (tag, e))

    def recclose(self):
        """RECCLOSE (A.6.13): close the tape being recorded; Refused if none is."""
        self._frame([0x08, 0x00])


def _bursts(cfg):
    for a, ws in cfg:
        yield a, list(ws)


def load_session(hif, reset, images, design_id=None, chip_cfg=(), shadow=(), start=(), release_listen=False,
                 polls=32, idle=None):
    """A.13.1 bring-up and load, steps 2-9 (step 1 is the board; reset() is step 2: rst_n held low, then released).
    images: [{"core", "pc", "words", "cfg": [(address, [words])], "regs": [(index, value)]}] (WPROG, WCFG bursts,
    WREG before START); chip_cfg: WCFG bursts of the chip unit; shadow: cores switched to SHADOW (step 8); start:
    cores started (step 9); release_listen: WCFG chip 0x05 = 0 after START. Step 3 polls NOP at most `polls` times
    (idle() between polls if given). Step 7 compares HIF_CRC with log_crc() of this session's write log and needs
    CHIP_STAT.OP_REJ = 0 and HIF_ERR = 0; any failure raises LoadError before any START. A reload is another call.
    Returns {"crc", "design_id", "fifo_depth", "pcw", "frames"}."""
    reset()
    hif.new_session()
    for k in range(polls):                                       # step 3
        if not hif.nop()["BUSY"]:
            break
        if k == polls - 1:
            raise LoadError("S.BUSY still 1 after %d NOP frames" % polls)
        if idle is not None:
            idle()
    hif.nop()                                                    # step 4: the 2-byte NOP is the link check
    p = hif.param()
    hi, lo = hif.read(0x38, 2)
    did = (hi << 16) | lo
    if design_id is not None and did != design_id:
        raise LoadError("design ID 0x%08X, expected 0x%08X" % (did, design_id))
    hif.hifclr(0x9F)                                             # step 5
    for img in images:                                           # step 6
        hif.wprog(img["core"], img.get("pc", 0), img["words"])
        for a, ws in _bursts(img.get("cfg", ())):
            hif.wcfg(img["core"], a, ws)
        for idx, v in img.get("regs", ()):
            hif.wreg(img["core"], idx, v)
    for a, ws in _bursts(chip_cfg):
        hif.wcfg(3, a, ws)
    crc = hif.read(RA_HIF_CRC, 1)[0]                             # step 7
    want = log_crc(hif.log, hif.prog_depth)
    if crc != want:
        raise LoadError("HIF_CRC 0x%04X, the write log gives 0x%04X" % (crc, want))
    if hif.read(RA_CHIP_STAT, 1)[0] & 1:
        raise LoadError("CHIP_STAT.OP_REJ = 1 after loading")
    e = hif.read(RA_HIF_ERR, 1)[0]
    if e:
        raise LoadError("HIF_ERR 0x%04X after loading" % e)
    for c in shadow:                                             # step 8
        hif.ctrl(c, MODE_SHADOW)
    for c in start:                                              # step 9
        hif.ctrl(c, START)
    if release_listen:
        hif.wcfg(3, 0x05, [0x0000])
    return {"crc": crc, "design_id": did, "fifo_depth": p["fifo_depth"], "pcw": p["pcw"], "frames": len(hif.log)}
