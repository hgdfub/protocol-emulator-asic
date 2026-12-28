"""host2: the second, independent host of the two-host differential test (isa.md A.13.3, lines 10984-10996).

Written from docs/specs/isa.md Appendix A (lines 10019-11061), docs/plans/w7-d/HOST-API.md and
docs/plans/w7-d/SCENARIOS.md only. Comments cite Appendix A by isa.md line number ("isa:NNNNN") and HOST-API by
section ("API 4.2"). Standard library only; no file, network, environment, thread, random or clock access.

Entry point: run(scenario, link) -> {"frames": [...], "steps": [...]} (API 2, API 5).
link.Abort is never caught here (API 2): it propagates out of run.
"""

# ---------------------------------------------------------------------------------------------------------------
# Constants of Appendix A
# ---------------------------------------------------------------------------------------------------------------

# Header length in bytes, command byte included (isa:10251-10266 "Header" column; API 4.2 list).
_HEADER = {0x01: 1, 0x02: 2, 0x03: 3, 0x04: 2, 0x05: 5, 0x06: 1, 0x07: 3, 0x08: 1,
           0x10: 2, 0x11: 2, 0x12: 2,                      # WPROG n = 0-2 (isa:10261)
           0x20: 2, 0x21: 2, 0x22: 2, 0x23: 2,             # WCFG u = 0-3 (isa:10262)
           0x30: 2, 0x31: 2, 0x32: 2, 0x33: 2,             # CTRL u = 0-3 (isa:10263)
           0x40: 3,                                        # WEVT (isa:10264)
           0x50: 4, 0x51: 4, 0x52: 4, 0x53: 4}             # WREG u = 0-3 (isa:10265)

# Legal CTRL (unit, SUB) pairs (isa:10344-10354): cores 0-2 take 1-6, the chip unit takes only 1.
_CTRL_PAIRS = frozenset([(u, s) for u in (0, 1, 2) for s in range(1, 7)] + [(3, 1)])

_FILLER = 0x5A          # isa:10176: the command is proceeding normally
_REFUSED = 0x00         # isa:10177
_ILLEGAL = 0xFF         # isa:10178

# PARAM-derived defaults before any `param` or `load` step of the scenario (API 4.3 first paragraph;
# isa:10437 drivers read FIFO_DEPTH from PARAM; isa:10687 PARAM layout).
_DEFAULT_FIFO_DEPTH = 8
_DEFAULT_PROG_DEPTH = 256

# Read-map addresses used by the procedures (isa:10676-10699).
_RA_CHIP_STAT = 0x31
_RA_ID_H = 0x38
_RA_PARAM = 0x3A
_RA_HIF_ERR = 0x40
_RA_HIF_CRC = 0x41
_RA_REC_STAT = 0x42
_RA_REC_WCNT = 0x43


def _is_xfer(c):
    """isa:10266, :10386-10395: C = 0b10ttrr00, not tt = rr = 3."""
    return (c & 0xC0) == 0x80 and (c & 0x03) == 0 and ((c >> 2) & 0x0F) != 0x0F


def _header_len(c):
    """API 4.2: H of C; an illegal C counts as H = 1 (isa:10268-10270: every other byte is illegal)."""
    if _is_xfer(c):
        return 2                                           # isa:10266 header 2 (C, N)
    return _HEADER.get(c, 1)


# ---------------------------------------------------------------------------------------------------------------
# CRC-16/IBM-3740 (isa:10731-10732) and the write-log CRC (API 4.3 "write log and its CRC"; isa:10733-10736,
# :10961-10965)
# ---------------------------------------------------------------------------------------------------------------

def crc16(data, crc=0xFFFF):
    """isa:10731-10732: polynomial 0x1021, init 0xFFFF, no reflection, no final XOR; check("123456789") = 0x29B1."""
    for b in data:
        crc ^= (b & 0xFF) << 8
        for _ in range(8):
            if crc & 0x8000:
                crc = ((crc << 1) ^ 0x1021) & 0xFFFF
            else:
                crc = (crc << 1) & 0xFFFF
    return crc


def log_crc(log, prog_depth):
    """The CRC the chip must hold after the logged frames (API 4.3; isa:10733-10736).

    log: list of (mosi bytes, miso bytes 0-1). A frame with fewer than 2 MOSI or MISO bytes is skipped.
    """
    crc = 0xFFFF                                           # isa:10736 reset by chip reset (the load's reset)
    for mosi, miso in log:
        if len(mosi) < 2 or len(miso) < 2:
            continue
        c = mosi[0]
        ack_ok = miso[1] == (~c & 0xFF)                    # isa:10169 ACK = NOT C for an accepted command
        if c == 0x04 and ack_ok and (mosi[1] & 0x80) and not (mosi[1] & 0x60):
            crc = 0xFFFF                                   # isa:10446-10447, :10736 HIFCLR M[7] = 1 resets the CRC
        elif 0x10 <= c <= 0x12 and ack_ok and mosi[1] < prog_depth:
            n, pc = c - 0x10, mosi[1]
            for j in range((len(mosi) - 2) // 2):          # isa:10316 a partial word is discarded
                wh, wl = mosi[2 + 2 * j], mosi[3 + 2 * j]
                # isa:10733-10734 bytes {000000, core}, pc, word[15:8], word[7:0]; isa:10314 (PC + j) mod PROG_DEPTH
                crc = crc16(bytes([n, (pc + j) % prog_depth, wh, wl]), crc)
    return crc


# ---------------------------------------------------------------------------------------------------------------
# The response check of a frame (API 4.2)
# ---------------------------------------------------------------------------------------------------------------

def classify(mosi, miso):
    """Class of an uncut command frame from its MOSI and MISO bytes: (class, pos). API 4.2 steps 1-7."""
    m = miso
    # 1. S check: isa:10186-10187 S always has bit 7 = 1 and is never 0xFF; 0x00 or 0xFF means stuck MISO;
    #    isa:10231 bit 7 ONE, isa:10242-10244 S = 0xFF does not occur.
    if len(m) < 1 or m[0] in (0x00, 0xFF) or not (m[0] & 0x80):
        return "error", None
    # 2. fewer than 2 bytes: isa:10284 a 1-byte frame returns S only.
    if len(mosi) < 2 or len(m) < 2:
        return "short", None
    c = mosi[0]
    # 3. XFER: byte 1 is CNT, not an ACK (isa:10169, :10391); illegal shows 0xFF from byte 1 (isa:10395);
    #    a BUSY refusal is CNT = 0x00 (isa:10398-10399), which cannot be told from empty FIFOs, so the refusal is
    #    read from S: isa:10232 S bit 6 BUSY = 1 refuses OP-issuing commands for the whole frame (HOST-API 4.2
    #    rule 3, corrected 2026-12-15, W7-D9).
    if _is_xfer(c):
        if m[1] == _ILLEGAL:
            return "illegal", 0
        if m[0] & 0x40:                                    # isa:10232 BUSY
            return "refused", None
        return "accepted", None
    # 4. isa:10182-10183: an illegal command byte gives 0xFF from MISO byte 1, an illegal argument at position k
    #    gives 0xFF from MISO byte k+1; legality is complete when the header completes (isa:10197-10198).
    h = _header_len(c)
    for k in range(1, min(h, len(m) - 1) + 1):
        if m[k] == _ILLEGAL:
            return "illegal", k - 1
    # 5. isa:10169, :10184: refused gives ACK 0x00.
    if m[1] == _REFUSED:
        return "refused", None
    # 6. isa:10169, :10271-10272: accepted gives ACK = NOT C.
    if m[1] != (~c & 0xFF):
        return "error", None
    return "accepted", None


def _bad_filler(m, start):
    """API 4.3: every MISO byte from byte `start` on must be 0x5A (isa:10172-10176)."""
    for i in range(start, len(m)):
        if m[i] != _FILLER:
            return i
    return None


# ---------------------------------------------------------------------------------------------------------------
# Local argument checks (API 4.3 "Arguments a step may not send"): A forbids these values, so the host refuses
# them without a frame. The closed scenario list never asks for one.
# ---------------------------------------------------------------------------------------------------------------

def _reccfg_illegal(r0, r1):
    """isa:10457-10459, :10756-10776."""
    if r0 & 0xF000:                                        # isa:10765 REC_CFG0 [15:12] must be 0
        return "REC_CFG0[15:12] set"
    if ((r0 >> 1) & 3) == 3:                               # isa:10761 TRACE_W = 3 illegal
        return "TRACE_W = 3"
    if r1 & 0xFE00:                                        # isa:10774 REC_CFG1 [15:9] must be 0
        return "REC_CFG1[15:9] set"
    if r1 & 1:                                             # isa:10776 only with PAIR_EN = 1
        a, b = (r1 >> 1) & 0xF, (r1 >> 5) & 0xF
        if a > 12 or b > 12 or a == b:
            return "bad pair indices"
    return None


class _Local(Exception):
    """Raised by a frame builder for an argument A forbids (class `local`, no frame). Caught only by _Host."""


def _need(cond, why):
    if not cond:
        raise _Local(why)


def _u(v, bits, what):
    """A field value must be an int that fits its field, else the scenario is malformed (not a protocol case)."""
    if not isinstance(v, int) or isinstance(v, bool) or v < 0 or v >= (1 << bits):
        raise ValueError("%s = %r does not fit %d bits" % (what, v, bits))
    return v


def _words(ws):
    out = []
    for w in ws:
        w = _u(w, 16, "word")
        out += [w >> 8, w & 0xFF]                          # isa:10058 16-bit words high byte first
    return out


# ---------------------------------------------------------------------------------------------------------------
# The host
# ---------------------------------------------------------------------------------------------------------------

class _Host(object):
    def __init__(self, link):
        self.link = link
        self.mosi = 0                                      # API 2: pins CS_n = 1, SCK = 0, MOSI = 0 when run is called
        self.frames = []
        self.step = None
        self.fifo_depth = _DEFAULT_FIFO_DEPTH              # API 4.3
        self.prog_depth = _DEFAULT_PROG_DEPTH
        self.log = None                                    # write log of a running `load` (API 4.3), else None
        self.nframes = 0                                   # frames of the current step

    # -- pins ---------------------------------------------------------------------------------------------------

    def _tick(self, cs, sck, mosi):
        return self.link.tick(cs, sck, mosi)               # link.Abort propagates (API 2)

    def board_reset(self):
        self.link.reset()                                  # API 2: A.13.1 step 2 (isa:10912-10914)
        self.mosi = 0                                      # API 2: after reset MOSI = 0

    def idle(self, n):
        for _ in range(n):                                 # API 3 Idle: CS_n = 1, SCK = 0
            self._tick(1, 0, self.mosi)                    # API 3: MOSI between frames is not compared; keep it

    def clock(self, mosi_bytes, nbits=None):
        """Clock one frame with the exact schedule of API 3 and return the sampled MISO bits.

        isa:10054-10055 mode 0: MOSI changes while SCK is low, MISO is sampled on the rising SCK edge;
        isa:10058 MSB first; isa:10061 SCK low whenever CS_n changes; timing isa:10071-10077 at the minimum
        CS_n timing with D_spi = 8 and 50 % duty (API 3).
        """
        k = 8 * len(mosi_bytes) if nbits is None else nbits
        bits = [(mosi_bytes[i // 8] >> (7 - i % 8)) & 1 for i in range(k)]
        miso_bits = []
        cs, sck = 1, 0
        for s in range(8 * k + 12):
            sample = False
            if s == 0:                                     # CS_n falls with SCK low, MOSI = bit 0 (setup 8 T, t_CSS)
                cs, sck = 0, 0
                if k:
                    self.mosi = bits[0]
            elif s >= 8 and s % 8 == 0 and (s - 8) // 8 < k:
                sck = 1                                    # rising edge of bit r = (s - 8) / 8; sample MISO here
                sample = True
            elif s >= 12 and s % 8 == 4 and (s - 12) // 8 <= k - 2:
                sck = 0                                    # falling edge; next MOSI bit in the same step
                self.mosi = bits[(s - 12) // 8 + 1]
            elif s == 8 * k + 3:
                sck = 0                                    # last SCK high lasts 3 steps
            elif s == 8 * k + 4:
                cs = 1                                     # t_CSH = 4 T after the last rising edge (isa:10076)
            v = self._tick(cs, sck, self.mosi)             # steps 8k+5 ... 8k+11: CS_n high, t_CSW = 8 T (isa:10077)
            if sample:
                miso_bits.append(v)
        nwhole = k // 8
        miso = bytes(sum(miso_bits[8 * j + i] << (7 - i) for i in range(8)) for j in range(nwhole))
        tail = "".join(str(b) for b in miso_bits[8 * nwhole:])
        self.frames.append({"step": self.step, "mosi": bytes(mosi_bytes).hex(), "nbits": k,
                            "miso": miso.hex(), "miso_tail": tail})
        self.nframes += 1
        if self.log is not None:
            self.log.append((bytes(mosi_bytes[:(k + 7) // 8]), miso[:2]))   # isa:10961-10963 write log entry
        return miso, tail

    # -- one command frame ------------------------------------------------------------------------------------

    def command(self, kind, mosi):
        """Send one command frame and judge it as step kind `kind` (API 4.2 then API 4.3).

        Returns a result dict {class, pos, s, data, why, miso}.
        """
        miso, _ = self.clock(mosi)
        r = {"class": None, "pos": None, "s": miso[0] if miso else None, "data": None, "why": None, "miso": miso}
        cls, pos = classify(mosi, miso)
        r["class"], r["pos"] = cls, pos
        if cls != "accepted":
            r["why"] = "4.2: MISO %s" % miso.hex()
            return r
        m = miso
        if kind in ("hifclr", "reccfg", "wprog", "wcfg", "ctrl", "wevt", "wreg"):
            bad = _bad_filler(m, 2)                        # isa:10305, :10325, :10339, :10362, :10375, :10443, :10454
            if bad is not None:
                return self._err(r, "MISO byte %d = %02x, not 5A" % (bad, m[bad]))
        elif kind == "read":
            if m[2] != _FILLER:                            # isa:10290, :10293 turnaround byte, MISO 0x5A
                return self._err(r, "READ turnaround %02x" % m[2])
            n = (len(m) - 3) // 2
            r["data"] = [(m[3 + 2 * j] << 8) | m[4 + 2 * j] for j in range(n)]   # isa:10290 high byte first
        elif kind == "rdboot":
            if m[2] != _FILLER or m[3] != _FILLER:         # isa:10551, :10254 ACK, 0x5A, 0x5A
                return self._err(r, "RDBOOT bytes 2-3 %02x %02x" % (m[2], m[3]))
            n = (len(m) - 4) // 2
            r["data"] = [(m[4 + 2 * j] << 8) | m[5 + 2 * j] for j in range(n)]   # isa:10551, :10559
        elif kind == "xfer":
            # isa:10391 CNT = {rx_avail[7:4], tx_free[3:0]}; isa:10398 each nibble <= FIFO_DEPTH
            rx_avail, tx_free = m[1] >> 4, m[1] & 0x0F
            if rx_avail > self.fifo_depth or tx_free > self.fifo_depth:
                return self._err(r, "CNT %02x above FIFO depth %d" % (m[1], self.fifo_depth))
            n_rx, n_tx = mosi[1] >> 4, mosi[1] & 0x0F
            eff_rx, eff_tx = min(n_rx, rx_avail), min(n_tx, tx_free)       # isa:10400
            nw = (len(m) - 2) // 2
            rx = [(m[2 + 2 * j] << 8) | m[3 + 2 * j] for j in range(nw)]
            for j in range(eff_rx, nw):
                if rx[j] != 0:                             # isa:10406-10407 MISO words j >= eff_rx are 0x0000
                    return self._err(r, "XFER MISO word %d = %04x beyond eff_rx %d" % (j, rx[j], eff_rx))
            r["data"] = {"cnt": m[1], "eff_rx": eff_rx, "eff_tx": eff_tx, "rx": rx[:eff_rx]}
        # nop, arm, recclose, frame: nothing more (API 4.3)
        return r

    @staticmethod
    def _err(r, why):
        r["class"], r["pos"], r["data"], r["why"] = "error", None, None, why
        return r

    # -- frame builders (API 4.1); each may raise _Local --------------------------------------------------------

    def f_nop(self):
        return [0x01, 0x00]                                # isa:10280

    def f_read(self, ra, n):
        return [0x02, _u(ra, 8, "ra"), 0x00] + [0x00] * (2 * _u(n, 16, "n"))   # isa:10289

    def f_rdboot(self, a, n):
        a = _u(a, 16, "a")
        return [0x03, a >> 8, a & 0xFF, 0x00] + [0x00] * (2 * _u(n, 16, "n"))  # isa:10550

    def f_hifclr(self, m):
        m = _u(m, 8, "m")
        _need(m != 0 and not (m & 0x60), "HIFCLR mask 0 or M[6:5] != 0")       # isa:10447, :10569
        return [0x04, m, 0x00]                             # isa:10442

    def f_reccfg(self, r0, r1):
        r0, r1 = _u(r0, 16, "r0"), _u(r1, 16, "r1")
        why = _reccfg_illegal(r0, r1)
        _need(why is None, "RECCFG %s" % why)
        return [0x05, r0 >> 8, r0 & 0xFF, r1 >> 8, r1 & 0xFF, 0x00]            # isa:10453

    def f_arm(self):
        return [0x06, 0x00]                                # isa:10466

    def f_mark(self, tag):
        tag = _u(tag, 16, "tag")
        return [0x07, tag >> 8, tag & 0xFF]                # isa:10523; API 4.3 mark: 3 bytes

    def f_recclose(self):
        return [0x08, 0x00]                                # isa:10537

    def f_wprog(self, core, pc, words):
        core, pc = _u(core, 8, "core"), _u(pc, 8, "pc")
        _need(core <= 2, "WPROG core > 2")                 # isa:10261, :10268
        _need(pc < self.prog_depth, "WPROG PC >= PROG_DEPTH")                  # isa:10308-10309
        return [0x10 + core, pc] + _words(words)           # isa:10304

    def f_wcfg(self, unit, a, words):
        unit, a = _u(unit, 8, "unit"), _u(a, 8, "a")
        _need(unit <= 3, "WCFG unit > 3")                  # isa:10262
        _need(a <= 0x3F, "WCFG a > 0x3F")                  # isa:10328
        return [0x20 + unit, a] + _words(words)            # isa:10324

    def f_ctrl(self, unit, sub):
        unit, sub = _u(unit, 8, "unit"), _u(sub, 8, "sub")
        _need((unit, sub) in _CTRL_PAIRS, "CTRL pair not in the table")        # isa:10344-10354
        return [0x30 + unit, sub, 0x00]                    # isa:10338 with the optional byte 2

    def f_wevt(self, set_, clr):
        set_, clr = _u(set_, 8, "set"), _u(clr, 8, "clr")
        _need(set_ != 0 or clr != 0, "WEVT both masks 0")  # isa:10365
        return [0x40, set_, clr, 0x00]                     # isa:10361

    def f_wreg(self, unit, idx, value):
        unit, idx, value = _u(unit, 8, "unit"), _u(idx, 8, "idx"), _u(value, 16, "value")
        _need(unit <= 3, "WREG unit > 3")                  # isa:10265
        return [0x50 + unit, idx, value >> 8, value & 0xFF, 0x00]              # isa:10374

    def f_xfer(self, tt, rr, n_rx, tx):
        tt, rr, n_rx = _u(tt, 8, "tt"), _u(rr, 8, "rr"), _u(n_rx, 8, "n_rx")
        _need(tt <= 3 and rr <= 3, "XFER tt or rr > 3")    # isa:10389
        _need(not (tt == 3 and rr == 3), "XFER tt = rr = 3")                   # isa:10394-10395
        _need(n_rx <= 15 and len(tx) <= 15, "XFER more than 15 words")         # isa:10390 4-bit counts
        _need(not (tt == 3 and tx), "XFER words for core 3")                   # isa:10397 tx_free = 0 for tt = 3
        c = 0x80 | (tt << 4) | (rr << 2)                   # isa:10389 C = 1 0 t1 t0 r1 r0 0 0
        nw = max(n_rx, len(tx))                            # API 4.1; isa:10412-10414
        return [c, (n_rx << 4) | len(tx)] + _words(list(tx) + [0] * (nw - len(tx)))   # isa:10390

    # -- single-frame step kinds -------------------------------------------------------------------------------

    def one(self, kind, build):
        """Build (may be local), send and judge one frame as step kind `kind`."""
        try:
            mosi = build()
        except _Local as e:                                # API 4.3: class local, no frame
            return {"class": "local", "pos": None, "s": None, "data": None, "why": str(e), "miso": b""}
        return self.command(kind, mosi)

    def param(self):
        """API 4.3 `param`: READ 0x3A n = 1, then the PARAM checks (isa:10687; isa:10273 version 1)."""
        r = self.one("read", lambda: self.f_read(_RA_PARAM, 1))
        if r["class"] != "accepted":
            return r
        p = r["data"][0]
        depth, pcw, ver = p & 0x0F, (p >> 4) & 0x0F, (p >> 13) & 0x07
        if not (1 <= depth <= 8):                          # isa:10398 FIFO_DEPTH <= 8
            return self._err(r, "PARAM FIFO_DEPTH %d" % depth)
        if ver != 1:                                       # isa:10273, :10687 protocol version 1
            return self._err(r, "PARAM version %d" % ver)
        if not (1 <= pcw <= 8):                            # API 4.3; isa:10593 pc field is 8 bits
            return self._err(r, "PARAM PCW %d" % pcw)
        self.fifo_depth, self.prog_depth = depth, 1 << pcw
        r["data"] = p
        r["pcw"] = pcw
        return r

    def single(self, st):
        d = st["do"]
        if d == "nop":
            return self.one("nop", self.f_nop)
        if d == "read":
            return self.one("read", lambda: self.f_read(st["ra"], st["n"]))
        if d == "rdboot":
            return self.one("rdboot", lambda: self.f_rdboot(st["a"], st["n"]))
        if d == "hifclr":
            return self.one("hifclr", lambda: self.f_hifclr(st["m"]))
        if d == "reccfg":
            return self.one("reccfg", lambda: self.f_reccfg(st["r0"], st["r1"]))
        if d == "arm":
            return self.one("arm", self.f_arm)
        if d == "recclose":
            return self.one("recclose", self.f_recclose)
        if d == "wprog":
            return self.one("wprog", lambda: self.f_wprog(st["core"], st["pc"], st["words"]))
        if d == "wcfg":
            return self.one("wcfg", lambda: self.f_wcfg(st["unit"], st["a"], st["words"]))
        if d == "ctrl":
            return self.one("ctrl", lambda: self.f_ctrl(st["unit"], st["sub"]))
        if d == "wevt":
            return self.one("wevt", lambda: self.f_wevt(st["set"], st["clr"]))
        if d == "wreg":
            return self.one("wreg", lambda: self.f_wreg(st["unit"], st["idx"], st["value"]))
        if d == "xfer":
            return self.one("xfer", lambda: self.f_xfer(st["tt"], st["rr"], st["n_rx"], st["tx"]))
        if d == "param":
            return self.param()
        if d == "frame":
            return self.frame(st)
        raise ValueError("unknown single-frame step %r" % d)

    def frame(self, st):
        """API 4.1 `frame`: exactly the bytes of `mosi`; with `cut` = k only the first k bits (API 3 Cut frame)."""
        mosi = bytes.fromhex(st["mosi"])
        cut = st.get("cut")
        if cut is not None:
            cut = _u(cut, 32, "cut")
            if cut > 8 * len(mosi):
                raise ValueError("cut %d beyond %d bytes" % (cut, len(mosi)))
        if cut is not None and cut < 8 * len(mosi):
            miso, tail = self.clock(mosi, cut)
            # API 4.2 last line: a cut frame is not classified (isa:10145-10146 H1: a partial byte or word is
            # discarded); API 5: s when at least 8 bits were sampled.
            return {"class": "cut", "pos": None, "s": miso[0] if miso else None, "data": None, "why": None}
        r = self.command("frame", mosi)                    # API 4.3 frame: no filler check
        r["data"] = None
        return r

    # -- procedure steps (API 4.3 "Procedure steps") ----------------------------------------------------------

    def poll_busy(self, mx):
        """nop until S.BUSY (bit 6, isa:10232) = 0, at most mx frames (isa:10915 A.13.1 step 3)."""
        n = 0
        while n < mx:
            r = self.one("nop", self.f_nop)
            n += 1
            if r["class"] != "accepted":                   # API 4.3 general rule
                return self._proc(r["class"], r["pos"], {"frames": n}, r["why"])
            if not (r["s"] & 0x40):
                return self._proc("done", None, {"frames": n})
        return self._proc("error", None, {"frames": n}, "BUSY after %d NOP frames" % n)

    def poll_chain(self, mx):
        """READ REC_STAT (0x42) until CHAIN_EMPTY (bit 3, isa:10696) = 1 (isa:10479, :10948)."""
        n, value = 0, None
        while n < mx:
            r = self.one("read", lambda: self.f_read(_RA_REC_STAT, 1))
            n += 1
            if r["class"] != "accepted":                   # API 4.3 general rule; reading: value null (NOTES.md)
                return self._proc(r["class"], r["pos"], {"frames": n, "value": None}, r["why"])
            value = r["data"][0]
            if value & 0x08:
                return self._proc("done", None, {"frames": n, "value": value})
        return self._proc("error", None, {"frames": n, "value": value}, "CHAIN_EMPTY = 0 after %d frames" % n)

    def mark(self, tag):
        """API 4.3 `mark`; isa:10520-10532 (refused at the action point, MARK_REF = HIF_ERR bit 3, isa:10722)."""
        r = self.one("read", lambda: self.f_read(_RA_HIF_ERR, 1))
        if r["class"] != "accepted":
            return self._proc(r["class"], r["pos"], None, r["why"])
        if r["data"][0] & 0x08:
            return self._proc("error", None, None, "MARK_REF already set: a refusal could not be seen")
        r = self.one("mark", lambda: self.f_mark(tag))
        if r["class"] == "accepted":
            bad = _bad_filler(r["miso"], 2)                # isa:10524 MISO S F8 5A
            if bad is not None:
                return self._proc("error", None, None, "MARK MISO byte %d = %02x" % (bad, r["miso"][bad]))
        if r["class"] != "accepted":
            return self._proc(r["class"], r["pos"], None, r["why"])
        r = self.one("read", lambda: self.f_read(_RA_HIF_ERR, 1))
        if r["class"] != "accepted":
            return self._proc(r["class"], r["pos"], None, r["why"])
        if r["data"][0] & 0x08:                            # isa:10529-10531 refused at the action point
            return self._proc("refused", None, None, "MARK_REF set after the MARK frame")
        return self._proc("accepted", None, None)

    def rdboot_tape(self):
        """READ REC_WCNT (0x43, isa:10697), then RDBOOT from 0 for that many words (isa:10948-10949)."""
        r = self.one("read", lambda: self.f_read(_RA_REC_WCNT, 1))
        if r["class"] != "accepted":
            return self._proc(r["class"], r["pos"], None, r["why"])
        w = r["data"][0]
        r = self.one("rdboot", lambda: self.f_rdboot(0, w))
        if r["class"] != "accepted":
            return self._proc(r["class"], r["pos"], None, r["why"])
        return self._proc("accepted", None, {"wcnt": w, "words": r["data"]})

    def load(self, st):
        """API 4.3 `load`: A.13.1 steps 2-9 (isa:10912-10929) with the write-log CRC check (isa:10922, :10961-10965)."""
        def fail(r):
            return self._proc(r["class"], r["pos"], None, r["why"])

        self.board_reset()                                 # 1. A.13.1 step 2
        self.log = []                                      #    the write log restarts
        # 2. nop until S.BUSY = 0, at most 32 frames (isa:10915)
        n, busy = 0, True
        while n < 32:
            r = self.one("nop", self.f_nop)
            n += 1
            if r["class"] != "accepted":
                return fail(r)
            if not (r["s"] & 0x40):
                busy = False
                break
        if busy:
            return self._proc("error", None, None, "BUSY after 32 NOP frames")
        # 3. link check (isa:10916-10917): one more nop, PARAM, ID_H/ID_L
        r = self.one("nop", self.f_nop)
        if r["class"] != "accepted":
            return fail(r)
        r = self.param()
        if r["class"] != "accepted":
            return fail(r)
        pcw = r["pcw"]
        r = self.one("read", lambda: self.f_read(_RA_ID_H, 2))
        if r["class"] != "accepted":
            return fail(r)
        design_id = (r["data"][0] << 16) | r["data"][1]    # isa:10685-10686
        # 4. HIFCLR 0x9F (isa:10918)
        r = self.one("hifclr", lambda: self.f_hifclr(0x9F))
        if r["class"] != "accepted":
            return fail(r)
        # 5. per core WPROG, WCFG, WREG; then WCFG of the chip unit (isa:10919-10921)
        for im in st["images"]:
            core = im["core"]
            r = self.one("wprog", lambda: self.f_wprog(core, im.get("pc", 0), im["words"]))
            if r["class"] != "accepted":
                return fail(r)
            for a, words in im.get("cfg", []):
                r = self.one("wcfg", lambda: self.f_wcfg(core, a, words))
                if r["class"] != "accepted":
                    return fail(r)
            for idx, value in im.get("regs", []):
                r = self.one("wreg", lambda: self.f_wreg(core, idx, value))
                if r["class"] != "accepted":
                    return fail(r)
        for a, words in st.get("chip_cfg", []):
            r = self.one("wcfg", lambda: self.f_wcfg(3, a, words))
            if r["class"] != "accepted":
                return fail(r)
        # 6. READ HIF_CRC and compare with the CRC of the write log (isa:10922, :10737)
        expect = log_crc(self.log, self.prog_depth)
        r = self.one("read", lambda: self.f_read(_RA_HIF_CRC, 1))
        if r["class"] != "accepted":
            return fail(r)
        crc = r["data"][0]
        if crc != expect:
            return self._proc("error", None, None, "HIF_CRC %04x, write log gives %04x" % (crc, expect))
        # 7. CHIP_STAT.OP_REJ = 0 and HIF_ERR = 0 (isa:10922-10923; isa:10679, :10694)
        r = self.one("read", lambda: self.f_read(_RA_CHIP_STAT, 1))
        if r["class"] != "accepted":
            return fail(r)
        if r["data"][0] & 0x01:
            return self._proc("error", None, None, "CHIP_STAT.OP_REJ = 1")
        r = self.one("read", lambda: self.f_read(_RA_HIF_ERR, 1))
        if r["class"] != "accepted":
            return fail(r)
        if r["data"][0] != 0:
            return self._proc("error", None, None, "HIF_ERR = %04x" % r["data"][0])
        # 8. MODE <- SHADOW (isa:10924-10927), START (isa:10928), release LISTEN (isa:10928-10929, WCFG chip 0x05)
        for core in st.get("shadow", []):
            r = self.one("ctrl", lambda: self.f_ctrl(core, 6))
            if r["class"] != "accepted":
                return fail(r)
        for core in st.get("start", []):
            r = self.one("ctrl", lambda: self.f_ctrl(core, 1))
            if r["class"] != "accepted":
                return fail(r)
        if st.get("release_listen"):
            r = self.one("wcfg", lambda: self.f_wcfg(3, 0x05, [0x0000]))
            if r["class"] != "accepted":
                return fail(r)
        return self._proc("done", None, {"crc": crc, "design_id": design_id, "fifo_depth": self.fifo_depth,
                                         "pcw": pcw, "frames": self.nframes})

    @staticmethod
    def _proc(cls, pos, data, why=None):
        return {"class": cls, "pos": pos, "s": None, "data": data, "why": why}

    # -- a scenario step ---------------------------------------------------------------------------------------

    def do_step(self, i, st):
        self.step = i
        self.nframes = 0
        self.log = None
        d = st["do"]
        if d == "reset":
            self.board_reset()
            r = self._proc("done", None, None)
        elif d == "idle":
            self.idle(_u(st["n"], 32, "n"))
            r = self._proc("done", None, None)
        elif d == "poll_busy":
            r = self.poll_busy(_u(st["max"], 32, "max"))
        elif d == "poll_chain":
            r = self.poll_chain(_u(st["max"], 32, "max"))
        elif d == "mark":
            r = self.mark(st["tag"])
        elif d == "rdboot_tape":
            r = self.rdboot_tape()
        elif d == "load":
            r = self.load(st)
        else:
            r = self.single(st)
        self.log = None
        out = {"step": i, "do": d, "class": r["class"], "pos": r["pos"] if r["class"] == "illegal" else None,
               "s": r["s"], "data": r["data"] if r["class"] in ("accepted", "done") or d.startswith("poll_")
               else None}
        if r.get("why"):
            out["why"] = r["why"]
        return out


def run(scenario, link):
    """API 2: run every step of `scenario` once, in order; return {"frames", "steps"} (API 5)."""
    h = _Host(link)
    steps = []
    for i, st in enumerate(scenario["steps"]):
        steps.append(h.do_step(i, st))                     # API 5: every step is reported, also after a failure
    return {"frames": h.frames, "steps": steps}
