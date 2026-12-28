"""Host frames of host_if (isa Appendix A, w6 9b856649): command bytes (A.5 L10255-10275, A.6), the expected
MISO byte 1 (ACK = NOT C), the A.2.2 pin schedule of a frame and the OPs a frame must issue (A.8 L10590-10598 and
"Issue cycles"). W6-C5 record bench (role 乙); no code shared with fw/host or test/rtl.

Schedule (A.2.2, D_spi = 8 cycles, SCK high 4, t_CSS 8, t_CSH 4, t_CSW 8): frame cycle 0 is the first cycle with
CS_n = 0; rising SCK in frame cycles 8 + 8r; SCK high 4 cycles; MOSI set 4 cycles before each rise; CS_n = 1 from
the last rise + 5; the next frame may start 8 cycles later. The host samples MISO in the cycle of each rise.
OP issue: the detection cycle of a bit is its pad rise + DET (2-flop synchronizer of A.2.2); WPROG, WCFG and push
at the detection cycle of a word's last bit; CTRL, WEVT and WREG at the detection cycle of the header's last bit;
pop 4 cycles after the launch of an RX word's first bit (launch of word j+1 = detection of word j's last bit;
word 0 at the detection of N's last bit) (A.6.8 L10398-10403)."""

D_SPI, SCK_HI, T_CSS, T_CSH, T_CSW = 8, 4, 8, 4, 8
DET = 2

NAMES = {0x01: "NOP", 0x02: "READ", 0x03: "RDBOOT", 0x04: "HIFCLR", 0x05: "RECCFG", 0x06: "ARM", 0x07: "MARK",
         0x08: "RECCLOSE", 0x40: "WEVT"}


class Frame:
    def __init__(self, name, mosi, ack=None):
        self.name = name
        self.mosi = [b & 0xFF for b in mosi]
        self.cmd = self.mosi[0]
        self.ack = (~self.cmd & 0xFF) if ack is None else ack

    def __repr__(self):
        return f"Frame({self.name} {' '.join(f'{b:02X}' for b in self.mosi)})"


def _w(words):
    out = []
    for x in words:
        out += [(x >> 8) & 0xFF, x & 0xFF]
    return out


def nop():
    return Frame("NOP", [0x01, 0x00])


def read(ra, n):
    return Frame(f"READ {ra:02X}", [0x02, ra, 0x00] + [0] * (2 * n))


def rdboot(addr, n):
    return Frame("RDBOOT", [0x03, (addr >> 8) & 0xFF, addr & 0xFF, 0x00] + [0] * (2 * n))


def hifclr(m):
    return Frame("HIFCLR", [0x04, m])


def reccfg(cfg0, cfg1):
    return Frame("RECCFG", [0x05] + _w([cfg0, cfg1]))


def arm():
    return Frame("ARM", [0x06, 0x00])


def mark(tag):
    return Frame("MARK", [0x07] + _w([tag]))


def recclose():
    return Frame("RECCLOSE", [0x08, 0x00])


def wprog(core, pc, words):
    return Frame(f"WPROG{core}", [0x10 + core, pc] + _w(words))


def wcfg(unit, a, words):
    return Frame(f"WCFG{unit}", [0x20 + unit, a] + _w(words))


def ctrl(unit, sub):
    return Frame(f"CTRL{unit}", [0x30 + unit, sub])


def wevt(setm, clrm):
    return Frame("WEVT", [0x40, setm, clrm])


def wreg(unit, idx, v):
    return Frame(f"WREG{unit}", [0x50 + unit, idx] + _w([v]))


def xfer(tt, rr, n_rx, n_tx, words):
    """tt: TX (push) core, 3 = none; rr: RX (pop) core, 3 = none; the frame clocks max(n_rx, n_tx) words."""
    nw = max(n_rx, n_tx)
    tx = list(words) + [0] * (nw - len(words))
    return Frame("XFER", [0x80 | (tt << 4) | (rr << 2), (n_rx << 4) | n_tx] + _w(tx[:nw]))


def schedule(nbits):
    """(rise cycles, the first cycle with CS_n = 1, frame length incl. t_CSW) in frame cycles."""
    rises = [T_CSS + D_SPI * r for r in range(nbits)]
    cs_up = (rises[-1] + max(T_CSH, SCK_HI + 1)) if nbits else T_CSS
    return rises, cs_up, cs_up + T_CSW


def accepted(f, miso):
    return len(miso) > 1 and miso[1] == f.ack


def expected_ops(f, miso, rises=None):
    """[(frame cycle, (type, addr, data))] in cycle order; [] if MISO byte 1 is not the ACK (refused/illegal).
    rises: the frame's SCK rise cycles (one per bit, in the cycles the result is given in); default the A.2.2
    schedule's (frame cycles). W7-A3: the merged bench's A.2.4 host gives the rises the pin log shows (README §2 of
    docs/plans/w7-a3)."""
    is_xfer = f.cmd & 0xC3 == 0x80
    if not (xfer_accepted(f, miso) if is_xfer else accepted(f, miso)):
        return []
    if rises is None:
        rises, _, _ = schedule(8 * len(f.mosi))
    elif len(rises) != 8 * len(f.mosi):
        raise ValueError(f"{len(rises)} rises for a frame of {8 * len(f.mosi)} bits")
    c = f.cmd
    det = lambda bit: rises[bit] + DET  # noqa: E731
    ops = []
    if 0x10 <= c <= 0x12 or 0x20 <= c <= 0x23:
        typ = 0 if c < 0x20 else 1
        u, base = c & 3, f.mosi[1]
        for j in range((len(f.mosi) - 2) // 2):
            d = (f.mosi[2 + 2 * j] << 8) | f.mosi[3 + 2 * j]
            if typ == 0:
                addr = (u << 8) | ((base + j) & 0xFF)
            else:
                addr = (u << 8) | ((base + j) & 0x3F)
            ops.append((det(16 + 16 * j + 15), (typ, addr, d)))
    elif 0x30 <= c <= 0x33:
        ops.append((det(15), (2, ((c & 3) << 8) | f.mosi[1], 0)))
    elif c == 0x40:
        ops.append((det(23), (5, 0, (f.mosi[2] << 8) | f.mosi[1])))
    elif 0x50 <= c <= 0x53:
        ops.append((det(31), (6, ((c & 3) << 8) | f.mosi[1], (f.mosi[2] << 8) | f.mosi[3])))
    elif is_xfer:
        tt, rr = (c >> 4) & 3, (c >> 2) & 3
        n_rx, n_tx = f.mosi[1] >> 4, f.mosi[1] & 15
        cnt = miso[1]
        eff_rx = min(n_rx, cnt >> 4) if rr != 3 else 0
        eff_tx = min(n_tx, cnt & 15) if tt != 3 else 0
        for j in range(eff_rx):
            ops.append((det(15 + 16 * j) + 4, (4, rr << 8, 0)))
        for j in range(eff_tx):
            d = (f.mosi[2 + 2 * j] << 8) | f.mosi[3 + 2 * j]
            ops.append((det(16 + 16 * j + 15), (3, tt << 8, d)))
        ops.sort(key=lambda x: x[0])
    return ops


def xfer_accepted(f, miso):
    """XFER has no ACK: byte 1 is the CNT byte (0x00 when BUSY, 0xFF illegal)."""
    return len(miso) > 1 and miso[1] != 0xFF


def words_from(miso, first_byte, n):
    return [(miso[first_byte + 2 * j] << 8) | miso[first_byte + 2 * j + 1] for j in range(n)]
