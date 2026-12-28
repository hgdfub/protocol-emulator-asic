"""RS-1 library (W3-R): seeded stream, random-program generator, item 1-2 checker, DRIVE trace and item-3
truncation, the perturbation templates of the RS-1 table, the admissible-set oracle of isa 8.5.6, the judge and
the sampling of docs/plans/2026-11-14-rs1-counts.md. Standard library only. README.txt has the overview.

Specification: docs/specs/isa.md (tag s13-w3a) 8.4-8.6, 8.12, 8.16. Table: docs/plans/2026-11-14-rs1-table/draft/
(perturbation-table.tsv, table-notes.txt). Readings: docs/plans/2026-11-14-w3-early-batch-decisions.md "1m".
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(HERE, '..', '..'))
sys.path.insert(0, os.path.join(REPO, 'tools', 'drand'))
import drand_seed  # noqa: E402  (isa 8.16.2 item 6 stream, already implemented and tested)

LAM = 3                      # λ, isa 8.1.3
RUN_CYCLES = 20000           # rs1-counts 2: at most 20 000 cycles of core0 in DRIVE
MAX_WORDS = 200              # rs1-counts 2
MIN_CHECK_EVENTS = 12        # rs1-counts 2: fewer after truncation -> void
# The RS-1 table: delivery 3 (draft3: 386 rows, none TBD; approved at A2) is the default; delivery 2 (draft2) and
# delivery 1 (draft) stay readable for the receipts made with them (draft2: the G1 runs of 2026-11-15; draft:
# development runs dev1, dev1-rerun, dev2 of docs/plans/w3-rs1-tdd/).
TABLE_DRAFT1 = os.path.join(REPO, 'docs', 'plans', '2026-11-14-rs1-table', 'draft', 'perturbation-table.tsv')
TABLE_DRAFT2 = os.path.join(REPO, 'docs', 'plans', '2026-11-14-rs1-table', 'draft2', 'perturbation-table.tsv')
# the table of record approved at A2 (owner 2026-11-15; isa 8.16.3): delivery 3 of the independent author
TABLE = os.path.join(REPO, 'docs', 'plans', '2026-11-14-rs1-table', 'draft3', 'perturbation-table.tsv')
PAD_NAMES = ['ui_in_%d' % i for i in range(5)] + ['uio_in_%d' % j for j in range(8)]


# ------------------------------------------------------------------------------------------------ stream

class Stream:
    """The byte stream SHA-256(S || i), i a 4-byte big-endian counter, consumed in order (isa 8.16.2 item 6).
    The bytes come from drand_seed.stream; the buffer is regrown geometrically."""

    def __init__(self, s):
        self.s = bytes(s)
        self.buf = b''
        self.pos = 0

    def take(self, n):
        need = self.pos + n
        if need > len(self.buf):
            size = max(need, 2 * len(self.buf), 1024)
            self.buf = drand_seed.stream(self.s, size)
        out = self.buf[self.pos:need]
        self.pos = need
        return out

    def u32(self):
        return int.from_bytes(self.take(4), 'big')

    def below(self, n):
        """Uniform in 0..n-1 by rejection: a 4-byte draw r is used only if r < the largest multiple of n that
        is <= 2^32 (rs1-counts 4: 4 bytes per draw, unbiased rejection sampling, then modulo)."""
        if n <= 0:
            raise ValueError('below(%d)' % n)
        lim = (1 << 32) - ((1 << 32) % n)
        while True:
            r = self.u32()
            if r < lim:
                return r % n

    # generator helpers (the generator's own stream is seeded by the program's 32-byte sub-seed)
    def rng(self, lo, hi):
        return lo + self.below(hi - lo + 1)

    def chance(self, num, den):
        return self.below(den) < num

    def choice(self, seq):
        return seq[self.below(len(seq))]

    def perm(self, n):
        a = list(range(n))
        for i in range(n - 1, 0, -1):
            j = self.below(i + 1)
            a[i], a[j] = a[j], a[i]
        return a


def dev_seed(text):
    """A fixed local development seed: SHA-256 of a fixed text (not the RS-1 seed rule; WP7 Q59 reading A)."""
    import hashlib
    return hashlib.sha256(text.encode('utf-8')).digest()


# ------------------------------------------------------------------------------------------------ settings

class Setting:
    def __init__(self, sid, row, E, L, period):
        self.sid, self.row, self.E, self.L, self.period = sid, row, E, L, period
        self.W0 = LAM - E
        self.W1 = LAM + L
        self.WC = max(E - LAM, 0)
        self.S = E + L + 3              # R1 / item 3: consecutive CHECK-pin model events >= E + L + 3 apart

    def __repr__(self):
        return 'Setting(%s E=%d L=%d)' % (self.sid, self.E, self.L)


# rs1-counts 1: (0, 0), (1, 4), (5, 2), (6, 6) = U3M@50MHz (table questions B1), then every on-chip row of
# isa 8.12.4 at both clocks, then the I2C and SPI rows at both clocks in the order of isa 8.12.3 and of the table
# (draft3 table-notes 4: I2C master Standard and Fast mode, I2C slave per bus speed, SPI slave). E and L as approved
# at A2 (owner 2026-11-15, docs/plans/2026-11-15-a2-decisions.md): U1M50 22 / 22 (batch 3 option c), I2CmF
# (26, 1) / (20, 1) (reading B, the delivered master C3), I2CmS kept at 98 / 78 as window coverage (not an on-chip
# row, decisions section 6), I2Cs and SPIs no longer provisional.
SETTINGS = [
    Setting('G00', 'generic', 0, 0, 20),
    Setting('G14', 'generic', 1, 4, 20),
    Setting('G52', 'generic', 5, 2, 20),
    Setting('U3M50', 'U3M@50MHz', 6, 6, 20),
    Setting('U3M40', 'U3M@40MHz', 5, 5, 25),
    Setting('U1M50', 'U1M@50MHz', 22, 22, 20),
    Setting('U1M40', 'U1M@40MHz', 18, 18, 25),
    Setting('U115k50', 'U115k@50MHz', 211, 211, 20),
    Setting('U115k40', 'U115k@40MHz', 168, 168, 25),
    Setting('I2CmS50', 'I2CmS@50MHz', 98, 98, 20),
    Setting('I2CmS40', 'I2CmS@40MHz', 78, 78, 25),
    Setting('I2CmF50', 'I2CmF@50MHz', 26, 1, 20),
    Setting('I2CmF40', 'I2CmF@40MHz', 20, 1, 25),
    Setting('I2CsS50', 'I2Cs-Sm@50MHz', 98, 98, 20),
    Setting('I2CsS40', 'I2Cs-Sm@40MHz', 78, 78, 25),
    Setting('I2CsF50', 'I2Cs-Fm@50MHz', 13, 13, 20),
    Setting('I2CsF40', 'I2Cs-Fm@40MHz', 10, 10, 25),
    Setting('SPIs50', 'SPIs@50MHz', 2, 2, 20),
    Setting('SPIs40', 'SPIs@40MHz', 2, 2, 25),
]
SETTING = {s.sid: s for s in SETTINGS}


# ------------------------------------------------------------------------------------------------ the table

def load_table(path=TABLE):
    rows = []
    with open(path, encoding='utf-8') as f:
        head = f.readline().rstrip('\n').split('\t')
        for line in f:
            if line.strip():
                rows.append(dict(zip(head, line.rstrip('\n').split('\t'))))
    return rows


def provisional(st, rows=None):
    """True if the table marks the setting's E and L PROVISIONAL (the source column of its rows; none in draft3)."""
    rows = load_table() if rows is None else rows
    return any(r['row'] == st.row and r['E'] == str(st.E) and r['L'] == str(st.L) and 'PROVISIONAL' in r['source']
               for r in rows)


def table_rows(st, rows=None):
    """The table rows of one setting, in table order: (template id, side, required result, row dict)."""
    rows = load_table() if rows is None else rows
    out = []
    for r in rows:
        if r['row'] == st.row and r['E'] == str(st.E) and r['L'] == str(st.L):
            out.append((r['id'].split('-', 1)[1], r['side'], r['required result'], r))
    return out


# ------------------------------------------------------------------------------------------------ generator

# Firmware configuration writes the generator emits (CFGW, isa 4.16). SHIFT_CTL is left to the host: an 11-bit LDI
# value always clears NOSTALL (bit 12), and the generator keeps NOSTALL = 1 so that FIFO operations never block
# forever. NCO_PER_H and NCO_H_H are left to the host too (a firmware value up to 0xFF would stretch the tick
# period, or the first tick after an anchor, to ~65 000 cycles and park the program in WAIT TICK or a tick-unit
# DELAY).
FW_CFG = {'T_CFG': 0x01, 'NCO_PER_L': 0x02, 'NCO_H_L': 0x04, 'NCO_CTL': 0x06, 'BE_CTL': 0x08,
          'CRC_POLY': 0x09, 'CRC_INIT': 0x0A, 'CRC_XOROUT': 0x0B, 'CRC_RESID': 0x0C, 'BE_FMT': 0x0D,
          'PKT_CTL': 0x0E}
JMP_CONDS = ['ALWAYS', 'XZ', 'YZ', 'XNEY', 'P0', 'P1', 'P2', 'P3', 'BITC', 'J', 'K', 'SE0', 'CRCOK', 'STUFFERR',
             'PKTEOP', 'BAREEOP', 'UNDERRUN', 'OVERRUN', 'TOUT', 'EV0', 'EV1', 'EV2', 'EV3', 'EV4', 'EV5', 'EV6',
             'EV7']
PIN_CONDS = ['P0', 'P1', 'P2', 'P3']


class Program:
    """A generated program: assembly source for pasm, the host operations before the start, the free external
    inputs (edge-aligned pad events of the DRIVE run), and the pin plan."""

    def __init__(self):
        self.asm = ''
        self.host = []       # ('wcfg', unit, addr, data) | ('wreg', unit, idx, data) | ('push', core, word) |
        #                      ('wevt', set, clr)
        self.ext = []        # (cycle, pad 0..12, level): the free input from edge cycle*P
        self.check = 0
        self.od = 0
        self.insel = [0] * 4
        self.uio = [0] * 4   # uio pad j of vpin v (OSEL_UIO[j] = 1 + v)

    def pad_of(self, v):
        """The script pad index (0-12) that CHECK vpin v observes."""
        return 5 + self.uio[v]


class _Gen:
    def __init__(self, sub, st):
        self.R = Stream(sub)
        self.st = st
        self.lines = []
        self.words = 0
        self.lab = 0

    def label(self, base):
        self.lab += 1
        return '%s%d' % (base, self.lab)

    def emit(self, text, words=1):
        self.lines.append('        ' + text)
        self.words += words

    def put_label(self, name):
        self.lines.append(name + ':')


def _ss(R, cur):
    """A side-set suffix on a random vpin: ', ss vpN.OUT=b' or ', ss vpN.OE=b'."""
    v = R.below(4)
    if R.chance(1, 2):
        b = 1 - cur['out'][v] if R.chance(4, 5) else cur['out'][v]
        cur['out'][v] = b
        return ', ss vp%d.OUT=%d' % (v, b)
    b = 1 - cur['oe'][v] if R.chance(4, 5) else cur['oe'][v]
    cur['oe'][v] = b
    return ', ss vp%d.OE=%d' % (v, b)


def gen_program(sub, st):
    """isa 8.16.2 items 1-4: legal words only (built by pasm from hw/isa), LEARN = 0, no INIT, FOLLOW_EN never
    set, observation path R0 (every CHECK pin's INSEL selects the uio pad that vpin drives; LISTEN_EN = 0 and
    ui_in[4] held low; no host write after the start), may read its own pins. Item 3 is enforced afterwards on
    the DRIVE trace (truncate). Delays between pin writes are drawn around E + L + 3 so that most programs keep
    item 3 for a useful length."""
    g = _Gen(sub, st)
    R = g.R
    S = st.S
    p = Program()
    p.uio = R.perm(8)[:4]
    p.check = 0
    while p.check == 0:
        p.check = R.below(16)
    p.od = sum(1 << v for v in range(4) if R.chance(3, 10))
    for v in range(4):
        if (p.check >> v) & 1:
            p.insel[v] = 5 + p.uio[v]
        else:
            p.insel[v] = R.choice([5 + p.uio[v], 5 + p.uio[v], 5 + R.below(8), R.below(4)])
    vp_a, vp_b = R.below(4), R.below(4)
    nostall = 1          # FIFO stalls with NOSTALL = 0 and no host traffic would park the program forever
    shift = (R.below(16) | (R.below(16) << 4) | (R.below(2) << 8) | (R.below(2) << 9) | (R.below(2) << 10)
             | (R.below(2) << 11) | (nostall << 12) | (R.below(2) << 13))
    k_t = R.below(4)
    t_src = 1 if R.chance(1, 5) else 0
    pc = R.rng(S, 2 * S + 8) if R.chance(9, 10) else R.rng(1, S)    # NCO period in cycles
    nco = pc * 256 + R.below(256)
    host = []
    osel_a = sum((1 + v) << (4 * j) for v, j in enumerate(p.uio) if j < 4)
    osel_b = sum((1 + v) << (4 * (j - 4)) for v, j in enumerate(p.uio) if j >= 4)
    host += [('wcfg', 3, 0x03, osel_a), ('wcfg', 3, 0x04, osel_b), ('wcfg', 3, 0x05, 0)]
    host += [('wcfg', 0, 0x11, sum(p.insel[v] << (4 * v) for v in range(4))), ('wcfg', 0, 0x12, p.od),
             ('wcfg', 0, 0x13, vp_a | (vp_b << 2)), ('wcfg', 0, 0x14, R.below(64)), ('wcfg', 0, 0x15, 0),
             ('wcfg', 0, 0x18, p.check), ('wcfg', 0, 0x19, st.E | (st.L << 8))]
    host += [('wcfg', 0, 0x00, shift), ('wcfg', 0, 0x01, k_t | (t_src << 4)),
             ('wcfg', 0, 0x02, nco & 0xFFFF), ('wcfg', 0, 0x03, nco >> 16),
             ('wcfg', 0, 0x04, R.below(1 << 12)), ('wcfg', 0, 0x05, 0),
             ('wcfg', 0, 0x06, (1 if R.chance(1, 5) else 0) | (R.below(16) << 4)),
             ('wcfg', 0, 0x08, sum(1 << b for b, (n, d) in enumerate([(3, 10), (3, 10), (1, 4), (1, 5), (1, 5)])
                                   if R.chance(n, d))),
             ('wcfg', 0, 0x09, R.below(1 << 16)), ('wcfg', 0, 0x0A, R.below(1 << 16)),
             ('wcfg', 0, 0x0B, R.below(1 << 16)), ('wcfg', 0, 0x0C, R.below(1 << 16)),
             ('wcfg', 0, 0x0D, R.below(1 << 10)), ('wcfg', 0, 0x0E, R.below(2))]
    host += [('wreg', 0, 0, R.below(1 << 16)), ('wreg', 0, 1, R.below(1 << 16)), ('wreg', 0, 2, R.rng(1, 64))]
    host += [('push', 0, R.below(1 << 16)) for _ in range(R.below(9))]
    host.append(('wevt', R.below(256), 0))
    p.host = host
    cur = {'out': [0] * 4, 'oe': [0] * 4}
    tick_cyc = max(1, pc)
    tunit = (1 << k_t) if t_src == 0 else tick_cyc

    def spacer(allow_x=True):
        """A guaranteed delay after a pin write, about E + L + 3 cycles (rarely shorter)."""
        target = R.rng(S, S + S // 4 + 2) if not R.chance(1, 40) else R.rng(1, S)
        if allow_x and R.chance(1, 2):
            n = max(1, min(2047, target - 1))
            lab = g.label('d')
            g.emit('LDI X, #%d' % n)
            g.put_label(lab)
            g.emit('DJNZ X, %s' % lab)
        else:
            n = max(1, min(2047, -(-target // tunit)))
            g.emit('LDI TR, #%d' % n)
            g.emit('DELAY')
            g.emit('NOP')

    def filler():
        k = R.below(14)
        if k == 0:
            g.emit('LDI %s, #%d' % (R.choice(['X', 'Y', 'OSR']), R.below(2048)))
        elif k == 1:
            g.emit('%s %s, #%d' % (R.choice(['ADD', 'SUB', 'AND', 'XOR']), R.choice(['X', 'Y']), R.rng(-512, 511)))
        elif k == 2:
            g.emit('MOV %s, %s' % (R.choice(['X', 'Y', 'ISR', 'OSR', 'TR']),
                                   R.choice(['X', 'Y', 'ISR', 'OSR', 'TR', 'PIDREG'])))
        elif k == 3:
            g.emit('EXT %s, %d' % (R.choice(['X', 'Y']), R.rng(1, 16)))
        elif k == 4:
            g.emit('INB vp%d' % R.below(4))
        elif k == 5:
            g.emit('INBC %s%s' % (R.choice(['', '!']), R.choice(JMP_CONDS)))
        elif k == 6:
            if R.chance(1, 2):
                g.emit('PULL %s' % R.choice(['OSR', 'X', 'Y', 'TR']))
            else:
                g.emit('PUSH %s' % R.choice(['ISR', 'X', 'Y', 'PIDREG']))
        elif k == 7:
            if R.chance(1, 2):
                g.emit('CTL %s' % R.choice(['CLR_UNDERRUN', 'CLR_OVERRUN', 'CLR_ISR', 'CLR_OSR', 'CLR_PKT',
                                            'CLR_UNDERRUN|CLR_OVERRUN']))
            else:
                g.emit('CTL %s' % R.choice(['CRC_INIT', 'BE_RESET', 'CRC_INIT|BE_RESET']))
        elif k == 8:
            g.emit('OUTCRC %d' % R.rng(1, 16))
        elif k == 9:
            g.emit('%s #%d' % (R.choice(['EVTS', 'EVTC']), R.rng(1, 255)))
        elif k == 10:
            g.emit('NOP')
        elif k == 11:
            g.emit('WAIT TICK')
        else:
            g.emit('LDI Y, #%d' % R.below(2048))

    def action():
        """Exactly one pin-writing instruction (SET, direct OUTB, or a side-set)."""
        k = R.below(20)
        pins = [v for v in range(4) if (p.check >> v) & 1 and R.chance(3, 4)]
        if not pins or R.chance(1, 5):
            pins = [R.below(4)]
        mask = sum(1 << v for v in pins)
        if k < 5:
            vals = 0
            for v in pins:
                cur['out'][v] = 1 - cur['out'][v] if R.chance(4, 5) else cur['out'][v]
                vals |= cur['out'][v] << v
            g.emit('SETV #%d, #%d' % (mask, vals))
        elif k < 9:
            vals = 0
            for v in pins:
                cur['oe'][v] = 1 - cur['oe'][v] if R.chance(4, 5) else cur['oe'][v]
                vals |= cur['oe'][v] << v
            g.emit('SETD #%d, #%d' % (mask, vals))
        elif k < 14:
            vals = 0
            for v in pins:
                cur['out'][v] = R.below(2)
                cur['oe'][v] = 1
                vals |= cur['out'][v] << v
            g.emit('SETX #%d, #%d' % (mask, vals))
        elif k < 17:
            v = pins[0] if R.chance(3, 4) else vp_a
            g.emit('OUTB vp%d%s' % (v, _ss(R, cur) if R.chance(1, 4) else ''))
        else:
            host_i = R.below(4)
            if host_i == 0:
                g.emit('INB vp%d%s' % (R.below(4), _ss(R, cur)))
            elif host_i == 1:
                g.emit('INBC %s%s%s' % (R.choice(['', '!']), R.choice(JMP_CONDS), _ss(R, cur)))
            elif host_i == 2:
                g.emit('PULL %s%s' % (R.choice(['OSR', 'Y']), _ss(R, cur)))   # never X: loop counter
            else:
                g.emit('PUSH %s%s' % (R.choice(['ISR', 'X', 'Y', 'PIDREG']), _ss(R, cur)))

    def wait_block():
        """A WAIT on a condition (often the program's own pins) with a TR or POLL timeout and its slot."""
        n = max(1, min(2047, R.rng(1, S // 2 + 2) // max(1, tunit) + 1))
        g.emit('LDI TR, #%d' % n)
        k = R.below(5)
        anc = ', ANC' if R.chance(1, 6) else ''
        mode = 'TR' if R.chance(3, 4) else 'POLL'
        inv = R.choice(['', '!'])
        if k == 0:
            g.emit('WAIT %sEDGE vp%d, %s, %s%s' % ('', R.below(4), R.choice(['RISE', 'FALL']), mode, anc))
        elif k == 1:
            g.emit('WAIT CHG #%d, %s%s' % (R.rng(1, 15), mode, anc))
        elif k == 2:
            g.emit('WAIT %s%s, %s%s' % (inv, R.choice(PIN_CONDS), mode, anc))
        elif k == 3:
            g.emit('WAIT %s%s, %s%s' % (inv, R.choice(JMP_CONDS + ['TXNE', 'RXNF']), mode, anc))
        else:
            g.emit('WAIT TICK, %s%s' % (mode, anc))
        filler()  # the timeout slot: never a pin write

    block_labels = []
    pending = []           # (index in lines, kind) of jumps to patch with a label
    g.put_label('start')
    nblk = 0
    while g.words < MAX_WORDS - 24:
        lab = g.label('B')
        block_labels.append(lab)
        g.put_label(lab)
        kind = R.below(10)
        for _ in range(R.below(3)):
            filler()
        if kind < 5 or (kind == 9 and R.chance(1, 2)):
            action()
            spacer()
        elif kind < 6:
            lp = g.label('L')
            g.emit('LDI X, #%d' % R.rng(1, 4))
            g.put_label(lp)
            action()                     # no filler in the loop body: fillers may rewrite X
            spacer(allow_x=False)
            g.emit('DJNZ X, %s' % lp)
        elif kind < 7:
            wait_block()
        elif kind < 8:
            pending.append((len(g.lines), len(block_labels)))    # forward only: every loop passes all blocks
            g.emit('JMP %s%s, @' % (R.choice(['', '!']), R.choice(JMP_CONDS[1:])))
        elif kind < 9:
            reg = R.choice(['X', 'Y'])
            name = R.choice(sorted(FW_CFG))
            val = _cfgw_value(R, name, S, k_t | (t_src << 4))
            g.emit('LDI %s, #%d' % (reg, val))
            g.emit('CFGW %s, %s' % (name, reg))
        else:
            m = R.rng(1, 255)
            g.emit('EVTS #%d' % m)
            g.emit('EVTW #%d' % (m & -m if R.chance(1, 2) else m))
            g.emit('EVTC #%d' % R.rng(1, 255))
        nblk += 1
    g.put_label('fin')
    g.emit('JMP start')
    for i, nb in pending:
        g.lines[i] = g.lines[i].replace('@', R.choice(block_labels[nb:] + ['fin']))
    head = ['; RS-1 random program (tools/rs1 generator), setting %s E=%d L=%d' % (st.sid, st.E, st.L),
            '; CHECK=0x%X OD=0x%X uio=%s INSEL=%s' % (p.check, p.od, p.uio, p.insel)]
    p.asm = '\n'.join(head + g.lines) + '\n'
    p.ext = gen_ext(R, S, RUN_CYCLES + 1200)
    return p


def _cfgw_value(R, name, S, t_cfg):
    """An 11-bit LDI value for a firmware configuration write: NCO_CTL never sets FOLLOW_EN (bit 1); T_CFG
    rewrites the host value (the spacers' DELAY lengths are computed in its units)."""
    if name == 'NCO_CTL':
        return (R.below(2)) | (R.below(16) << 4)
    if name == 'T_CFG':
        return t_cfg
    return R.below(2048)


def gen_ext(R, S, horizon):
    """The free external inputs: every pad but ui_in[4] (held low: LISTEN not active) toggles with holds of
    2 .. 4(E+L+3)+16 cycles; events are edge-aligned (cycle numbers)."""
    ev = []
    for pad in range(13):
        if pad == 4:
            ev.append((0, 4, 0))
            continue
        lvl = R.below(2)
        ev.append((0, pad, lvl))
        t = 0
        while True:
            t += R.rng(2, 4 * S + 16)
            if t >= horizon:
                break
            lvl ^= 1
            ev.append((t, pad, lvl))
    ev.sort()
    return ev


# ------------------------------------------------------------------------------------------------ tools

class Tools:
    """Paths of pasm and rs1sim (built by dune) and a scratch directory."""

    def __init__(self, build=None, work=None):
        build = os.path.abspath(build or os.path.join(REPO, '_build', 'default'))
        self.pasm = os.path.join(build, 'tools', 'asm', 'pasm.exe')
        self.rs1sim = os.path.join(build, 'tools', 'rs1', 'rs1sim.exe')
        self.work = work or os.path.join(REPO, '_rs1work')
        os.makedirs(self.work, exist_ok=True)

    def assemble(self, path_s):
        r = subprocess.run([self.pasm, path_s], capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError('pasm %s: %s' % (path_s, r.stdout + r.stderr))
        return path_s[:-2] + '.hex'

    def classify(self, path_hex):
        r = subprocess.run([self.rs1sim, 'classify', path_hex], capture_output=True, text=True, check=True)
        out = []
        for line in r.stdout.splitlines():
            a, w, cls, kind = line.split()[:4]
            out.append((int(a), int(w, 16), cls, kind))
        return out

    def run_jobs(self, jobs_path, out_path):
        subprocess.run([self.rs1sim, 'run', jobs_path, out_path], check=True)
        with open(out_path) as f:
            return parse_results(f.read())


def word_fields(w):
    """Fields of the words the static checker needs (CFGW, LDI, WAIT, JMP, DJNZ), read from the word; the class
    itself comes from hw/isa (rs1sim classify)."""
    return {'cfgw_a': w & 0x3F, 'cfgw_g': (w >> 6) & 1, 'ldi_r': (w >> 11) & 3, 'ldi_n': w & 0x7FF,
            'wait_m': (w >> 5) & 3, 'tgt': w & 0xFF}


# ------------------------------------------------------------------------------------------------ checker

def check_items_1_2(classes, host, after_start, ext):
    """isa 8.16.2 items 1 and 2 on the words (classes from hw/isa), the host operations before the start, the
    host operations after the start (must not touch the observation path, LEARN, FOLLOW_EN) and the free inputs.
    Returns a list of violations (empty: accepted)."""
    bad = []
    for a, w, cls, kind in classes:
        if cls == 'ILLEGAL':
            bad.append('item 1: word %d 0x%04X is illegal' % (a, w))
        elif kind != 'used':
            bad.append('item 1: word %d 0x%04X is in the reserved row %s' % (a, w, cls))
        elif cls == 'INIT':
            bad.append('item 2: word %d 0x%04X is INIT' % (a, w))
    words = {a: (w, cls) for a, w, cls, _ in classes}
    targets = set(word_fields(w)['tgt'] for a, (w, cls) in words.items() if cls in ('JMP', 'DJNZ'))
    for a, (w, cls) in words.items():
        if cls == 'CFGW' and word_fields(w)['cfgw_a'] == 0x06:
            prev = words.get(a - 1)
            ok = (prev is not None and prev[1] == 'LDI' and word_fields(prev[0])['ldi_r'] == word_fields(w)['cfgw_g']
                  and (word_fields(prev[0])['ldi_n'] >> 1) & 1 == 0 and a not in targets)
            pp = words.get(a - 2)
            if pp is not None and pp[1] == 'WAIT' and word_fields(pp[0])['wait_m'] in (1, 2):
                ok = False
            if not ok:
                bad.append('item 2: CFGW NCO_CTL at %d may set FOLLOW_EN (no guarding LDI with bit 1 = 0)' % a)
    cfg = {}
    for op in host:
        if op[0] == 'wcfg':
            cfg[(op[1], op[2])] = op[3]
            if (op[1], op[2]) == (0, 0x06) and (op[3] >> 1) & 1:
                bad.append('item 2: host write sets FOLLOW_EN')
            if op[1] == 0 and op[2] == 0x10:
                bad.append('item 2: WRAP written (not used by RS-1 programs)')
    if (cfg.get((0, 0x18), 0) >> 4) & 1:
        bad.append('item 2: LEARN = 1')
    listen_en = cfg.get((3, 0x05), 1)
    ui4_high = any(pad == 4 and lvl == 1 for _, pad, lvl in ext)
    if listen_en and ui4_high:
        bad.append('item 2 (R0): LISTEN can be active (LISTEN_EN = 1 and ui_in[4] high)')
    osel = [0] * 8
    for j in range(4):
        osel[j] = (cfg.get((3, 0x03), 0) >> (4 * j)) & 0xF
        osel[4 + j] = (cfg.get((3, 0x04), 0) >> (4 * j)) & 0xF
    check = cfg.get((0, 0x18), 0) & 0xF
    vin = cfg.get((0, 0x11), 0)
    for v in range(4):
        if (check >> v) & 1:
            ins = (vin >> (4 * v)) & 0xF
            if not (5 <= ins <= 12 and osel[ins - 5] == 1 + v):
                bad.append('item 2 (R0): CHECK vp%d INSEL %d does not select the uio pad it drives' % (v, ins))
    for op in after_start:
        if op[0] == 'wcfg' and ((op[1] == 3 and op[2] <= 0x05) or (op[1] == 0 and op[2] in (0x06, 0x11, 0x12, 0x18,
                                                                                          0x19))):
            bad.append('item 2 (R0): host write %s while core0 runs' % (op,))
        if op[0] == 'mode':
            bad.append('item 2: MODE switch while core0 runs')
    return bad


# ------------------------------------------------------------------------------------------------ scripts

def op_text(op):
    k = op[0]
    if k == 'wcfg':
        return 'wcfg %d 0x%02X 0x%04X' % op[1:]
    if k == 'wreg':
        return 'wreg %d %d 0x%04X' % op[1:]
    if k == 'push':
        return 'push %d 0x%04X' % op[1:]
    if k == 'wevt':
        return 'wevt %d %d' % op[1:]
    if k == 'mode':
        return 'mode_%s %d' % (op[2], op[1])
    if k in ('start', 'stop'):
        return '%s %d' % (k, op[1])
    raise ValueError(op)


def script_text(hex_name, nwords, host, mode, period, ncycles, pads):
    """A tools/modelrun script: program load from cycle 256, the host operations, the MODE switch (DRIVE runs get
    mode_drive in the same cycle, so both copies see the same OP schedule), the start, then 'run'. pads: list
    of (cycle, pad, level), edge-aligned. Returns (text, start cycle h); core0 runs from h + 1."""
    lines = ['period %d' % period, 'run %d' % ncycles, 'load 256 0 %s' % hex_name]
    c = 256 + nwords
    for op in host:
        lines.append('op %d %s' % (c, op_text(op)))
        c += 1
    lines.append('op %d %s' % (c, op_text(('mode', 0, mode))))
    c += 1
    lines.append('op %d start 0' % c)
    h = c
    for cyc, pad, lvl in pads:
        if cyc < ncycles:
            lines.append('pad %d %s %d' % (cyc * period, PAD_NAMES[pad], lvl))
    return '\n'.join(lines) + '\n', h


def run_length(nwords, nhost):
    """Cycles of a full run: the start OP in cycle h, then RUN_CYCLES cycles of core0."""
    h = 256 + nwords + nhost + 1
    return h + 1 + RUN_CYCLES


# ------------------------------------------------------------------------------------------------ results

class JobResult:
    def __init__(self, jid):
        self.id = jid
        self.runs = []
        self.lat = []        # (cycle, out, oe, od)
        self.divs = []       # (cycle, kind, vpin, err, code, exp, obs)
        self.pads = []       # (cycle, bits)
        self.v = []          # (cycle, level)
        self.pcs = []        # (cycle, pc), with pctrace
        self.cfgviol = []
        self.passive = []
        self.warns = 0
        self.export = {}
        self.xcheck = None
        self.error = None


def parse_results(text):
    res = {}
    cur = None
    for line in text.splitlines():
        if line.startswith('@job '):
            cur = JobResult(line.split()[1])
        elif line.startswith('@end '):
            res[cur.id] = cur
            cur = None
        elif line.startswith('@error '):
            parts = line.split(' ', 2)
            r = JobResult(parts[1])
            r.error = parts[2] if len(parts) > 2 else ''
            res[r.id] = r
        else:
            f = line.split()
            if not f:
                continue
            k = f[0]
            if k == 'runs':
                xs = list(map(int, f[1:]))
                cur.runs = list(zip(xs[0::2], xs[1::2]))
            elif k == 'lat':
                cur.lat.append(tuple(map(int, f[1:5])))
            elif k == 'div':
                cur.divs.append(tuple(map(int, f[1:8])))
            elif k == 'pad':
                cur.pads.append((int(f[1]), int(f[2])))
            elif k == 'v':
                cur.v.append((int(f[1]), int(f[2])))
            elif k == 'pc':
                cur.pcs.append((int(f[1]), int(f[2])))
            elif k == 'cfgviol':
                cur.cfgviol.append((int(f[1]), f[2]))
            elif k == 'passive':
                cur.passive.append((int(f[1]), int(f[2])))
            elif k == 'warns':
                cur.warns = int(f[1])
            elif k == 'x':
                cur.export[f[1]] = f[2]
            elif k == 'xcheck':
                cur.xcheck = ' '.join(f)
    return res


# ------------------------------------------------------------------------------------------------ events

Z = None


def md(out, oe, od, v):
    """isa 8.4.1: push-pull oe ? out : Z; open-drain (oe and not out) ? 0 : Z."""
    o, e = (out >> v) & 1, (oe >> v) & 1
    if (od >> v) & 1:
        return 0 if (e and not o) else Z
    return o if e else Z


class Ev:
    __slots__ = ('t', 'v', 'kind', 'y', 'before', 'after')

    def __init__(self, t, v, kind, y, before, after):
        self.t, self.v, self.kind, self.y, self.before, self.after = t, v, kind, y, before, after

    def key(self):
        return (self.t, self.v, self.kind, self.y)

    def __repr__(self):
        return '%s(%s)@%d vp%d' % (self.kind, self.y, self.t, self.v)


def model_events(lat, runs, vpins=range(4)):
    """isa 8.4.2: an event in cycle t when MD(t+1) != MD(t), both evaluated with VPIN_OD as held in cycle t;
    only in processed cycles (core0 running). lat: (cycle, out, oe, od) at cycle 0 and at every change."""
    out = []
    running = set()
    for a, b in runs:
        running.update(range(a, b + 1))
    for i in range(1, len(lat)):
        c, o1, e1, _ = lat[i]
        _, o0, e0, d0 = lat[i - 1]
        t = c - 1
        if t not in running:
            continue
        for v in vpins:
            m0, m1 = md(o0, e0, d0, v), md(o1, e1, d0, v)
            if m0 == m1:
                continue
            if m0 is Z:
                out.append(Ev(t, v, 'LEVEL', m1, m0, m1))
            elif m1 is Z:
                out.append(Ev(t, v, 'REL', m0, m0, m1))
            else:
                out.append(Ev(t, v, 'EDGE', m1, m0, m1))
    return out


def first_violation(events, check, S):
    """isa 8.16.2 item 3: the earliest reference cycle t of a CHECK-pin event less than S = E + L + 3 cycles
    after the previous event on the same pin, or None."""
    last = {}
    worst = None
    for e in sorted(events, key=lambda e: (e.t, e.v)):
        if not (check >> e.v) & 1:
            continue
        if e.v in last and e.t - last[e.v] < S:
            if worst is None or e.t < worst:
                worst = e.t
        last[e.v] = e.t
    return worst


def pad_levels(pads, n):
    """padS(k) for k in 0..n-1 from the change list."""
    arr = [0] * n
    cur = 0
    j = 0
    for k in range(n):
        while j < len(pads) and pads[j][0] <= k:
            cur = pads[j][1]
            j += 1
        arr[k] = cur
    return arr


def v_of_pad(padS, pad):
    """V(c) of one pad: V(c) = padS(c - 2) (c >= 2); V(0) = V(1) = padS(0) (the free input at time 0)."""
    n = len(padS)
    bit = [(x >> pad) & 1 for x in padS]
    return bytearray([bit[0], bit[0]] + bit[:n - 2]) if n >= 2 else bytearray(bit)


V_TO_PAD = 2    # V is the pad 2 cycles later (isa 1.5 P3; tools/modelrun time convention)


def pad_events_from(padS_changes):
    """D's sampled-pad trace (cycle, 13 bits) -> edge-aligned pad events (cycle, pad, level) for the SHADOW copy."""
    ev = []
    prev = None
    for c, bits in padS_changes:
        for pad in range(13):
            b = (bits >> pad) & 1
            if prev is None or ((prev >> pad) & 1) != b:
                ev.append((c, pad, b))
        prev = bits
    return ev


def v_to_pad(pad, a, b, op):
    """A V-domain change on cycles a..b of pad -> the rs1sim perturbation on the pad cycles a-2..b-2."""
    return '%d:%d:%d:%s' % (pad, a - V_TO_PAD, b - V_TO_PAD, op)


def apply_v(V, a, b, op):
    W = bytearray(V)
    for c in range(a, b + 1):
        W[c] = 0 if op == 'set0' else 1 if op == 'set1' else 1 - V[c]
    return W


def v_from_changes(changes, n):
    W = bytearray(n)
    cur = 0
    j = 0
    for c in range(n):
        while j < len(changes) and changes[j][0] <= c:
            cur = changes[j][1]
            j += 1
        W[c] = cur
    return W


# ------------------------------------------------------------------------------------------------ templates

def _const(V, a, b, lvl):
    return all(V[c] == lvl for c in range(a, b + 1))


def template_span(tid, st, e, nx, n=None):
    """The perturbation of template tid (table-notes 5; perturbation-table.tsv) at event e, given the next event
    nx on the pin (or None) and, for DL3, n = the first cycle after t+λ at which the trace shows x again.
    Returns (a, b, op): set V to a level ('set0'/'set1') or invert it ('inv') on cycles a..b; None if the template
    does not apply to this event kind or (E, L). t is the reference cycle; x the level before, y the level after
    (REL(x): x the held level)."""
    E, L = st.E, st.L
    t, kind = e.t, e.kind
    setl = lambda lvl: 'set%d' % lvl  # noqa: E731
    if tid == 'SH1' and kind == 'EDGE':
        return (t + LAM - E - 1, t + LAM - 1, setl(e.y))
    if tid == 'SH2' and kind == 'EDGE':
        return (t + LAM, t + LAM + L, setl(e.before))
    if tid == 'SH3' and kind == 'LEVEL':
        return (t + LAM, t + LAM + L, setl(1 - e.y))
    if tid == 'SH4' and kind == 'LEVEL':
        return (t + LAM - E - 1, t + LAM - 1, setl(e.y))
    if tid == 'SH5' and kind == 'REL':
        return (t + LAM - E - 1, t + LAM - 1, setl(1 - e.y))
    if tid == 'SH6' and kind == 'REL':
        return (t + LAM, t + LAM + L, setl(e.y))
    if tid == 'MV1' and kind == 'EDGE' and E >= 1:
        return (t + LAM - E, t + LAM - 1, setl(e.y))
    if tid == 'MV2' and kind == 'EDGE' and L >= 1:
        return (t + LAM, t + LAM + L - 1, setl(e.before))
    if tid == 'MV3' and kind == 'LEVEL' and L >= 1:
        return (t + LAM, t + LAM + L - 1, setl(1 - e.y))
    if tid == 'MV4' and kind == 'REL' and E >= 1:
        return (t + LAM - E, t + LAM - 1, setl(1 - e.y))
    if tid == 'FL1' and kind == 'EDGE' and nx is not None and nx.kind == 'EDGE' and nx.y == e.before:
        return (t + LAM + L, nx.t + LAM - E - 1, setl(e.before))
    if tid == 'FL2' and kind == 'LEVEL' and nx is not None and nx.kind == 'REL' and nx.y == e.y:
        return (t + LAM + L, nx.t + LAM - E - 1, setl(1 - e.y))
    if tid == 'FL3' and kind == 'REL' and nx is not None and nx.kind == 'LEVEL':
        return (t + LAM - E, nx.t + LAM + L - 1, 'inv')
    if tid == 'GL1' and kind == 'EDGE':
        if L >= 3:
            return (t + LAM + 1, t + LAM + 2, setl(e.before))
        if E >= 3:
            return (t + LAM - 3, t + LAM - 2, setl(e.y))
        return None
    if tid == 'GL2' and kind == 'LEVEL' and nx is not None and nx.t >= t + gl2_min(st):
        return (t + LAM + L + 1, t + LAM + L + 2, setl(1 - e.y))
    if tid == 'GL3' and kind == 'LEVEL':
        return (t + LAM + L - 2, t + LAM + L - 1, setl(1 - e.y))
    if tid == 'GL4' and kind == 'REL':
        a = gl4_a(st, t)
        return (a, a + 1, setl(1 - e.y))
    if tid == 'GL5' and kind == 'REL' and E >= LAM + 2:
        return (t - 2, t - 1, setl(1 - e.y))
    if tid == 'DL1' and kind == 'EDGE' and nx is not None and nx.kind == 'EDGE' and nx.y == e.before:
        return (t + LAM, nx.t + LAM - 1, setl(e.before))
    if tid == 'DL2' and kind == 'LEVEL' and nx is not None and \
            ((nx.kind == 'REL' and nx.y == e.y) or (nx.kind == 'EDGE' and nx.y != e.y)):
        return (t + LAM, nx.t + LAM - 1, setl(1 - e.y))
    if tid == 'DL3' and kind == 'REL' and nx is not None and nx.kind == 'LEVEL' and n is not None:
        return (t + LAM, n - 1, setl(e.y))
    return None


def gl2_min(st):
    """GL2: the next event at least max(E+L+4, L+6) cycles after t (table-notes 5)."""
    return max(st.E + st.L + 4, st.L + 6)


def gl4_a(st, t):
    """GL4: the pulse starts at t+λ-E for E <= λ, at t-1 for E >= λ+1."""
    return t + LAM - st.E if st.E <= LAM else t - 1


def template_cond(tid, st, e, V):
    """The level condition on the self-fed V that a site of template tid needs (table variant column), as
    (a, b, level) meaning V = level on cycles a..b, or None; 'visible' onsets and releases are single cycles."""
    E, L = st.E, st.L
    t = e.t
    if tid in ('SH3', 'MV3', 'DL2') and e.kind == 'LEVEL':
        return (t + LAM - 1, t + LAM - 1, 1 - e.y)                 # visible onset
    if tid == 'SH4' and e.kind == 'LEVEL':
        return (t + LAM - E - 2, t + LAM - 1, 1 - e.y)
    if tid in ('SH5', 'MV4', 'DL3') and e.kind == 'REL':
        return (t + LAM, t + LAM, 1 - e.y)                         # visible release
    if tid == 'SH6' and e.kind == 'REL':
        return (t + LAM, t + LAM + L + 1, 1 - e.y)
    if tid == 'GL3' and e.kind == 'LEVEL':
        return (t + LAM + L - 3, t + LAM + L, e.y)
    if tid == 'GL4' and e.kind == 'REL':
        a = gl4_a(st, t)
        return (a - 1, a + 2, e.y)
    if tid == 'GL5' and e.kind == 'REL':
        return (t - 3, t + 2, e.y)
    return None


def template_site(tid, st, evs, k, V):
    """Template tid at event k of one CHECK pin (evs: the pin's events in order, V: the self-fed V of its pad):
    the span (a, b, op) if event k is a site, else None."""
    e = evs[k]
    nx = evs[k + 1] if k + 1 < len(evs) else None
    cond = template_cond(tid, st, e, V)
    if cond is not None and not _const(V, cond[0], cond[1], cond[2]):
        return None
    if tid == 'DL2' and nx is not None and nx.kind == 'REL' and V[nx.t + LAM] == e.y:
        return None                                                  # the next release must be visible
    n = None
    if tid == 'DL3' and nx is not None:
        for c in range(e.t + LAM + 1, min(len(V), nx.t + LAM + st.L + 1)):
            if V[c] == e.y:
                n = c
                break
    return template_span(tid, st, e, nx, n)


def site_ok(st, evs, k, span, u0, u1):
    """Common site conditions: the next event exists and its window (plus claim expiry) closes inside the
    processed run, and every perturbed or examined cycle lies at least 2 cycles after the start."""
    if k + 1 >= len(evs):
        return False
    tn = evs[k + 1].t
    if tn + LAM + st.L + st.WC + 2 > u1:
        return False
    a, b = span[0], span[1]
    lo = min(a, evs[k].t + LAM - st.E - 2)
    return lo >= u0 + 2 and b <= u1


# ------------------------------------------------------------------------------------------------ oracle

def oracle_pin(evs, V, u0, u1, st):
    """The admissible set of isa 8.5.6, row by row (valid while consecutive events are >= E + L + 3 apart, so
    that no change lies in two windows; isa 8.5.6 attribution paragraph). evs: the pin's model events in the
    run judged; V: the observed level. Returns (True, []) if every change is admissible, (False, reasons)
    otherwise, (None, [...]) if the events break R1 (the row-by-row reading does not apply)."""
    E, L = st.E, st.L
    for a, b in zip(evs, evs[1:]):
        if b.t - a.t < st.S:
            return None, ['R1 broken: %r %r' % (a, b)]
    wins = [(e.t + LAM - E, e.t + LAM + L) for e in evs]
    att = [[] for _ in evs]
    why = []
    tail = []
    j = 0
    for c in range(u0 + 1, u1 + 1):
        if V[c] == V[c - 1]:
            continue
        while j < len(evs) and wins[j][1] < c:
            j += 1
        if j < len(evs) and wins[j][0] <= c <= wins[j][1]:
            att[j].append(c)
            continue
        state = evs[j - 1].after if j > 0 else Z
        if state is Z:
            continue
        if j < len(evs):
            why.append('unexplained change at %d on a driven pin' % c)
        else:
            tail.append(c)
    # After the last event of the run no later event is known. An unexplained change there is held as a claim
    # (isa 8.5.4) and is a violation within the run only if the claim expires by the last processed cycle
    # (e + WC <= u1) or a second unexplained change comes while it is pending.
    if tail and (tail[0] + st.WC <= u1 or len(tail) > 1):
        why.append('unexplained change at %d on a driven pin after the last event' % tail[0])
    for i, e in enumerate(evs):
        ws, we = wins[i]
        cs = att[i]
        if e.kind == 'EDGE':
            if we <= u1 and not (len(cs) == 1 and V[cs[0]] == e.y):
                why.append('%r: changes %s in the window' % (e, cs))
            elif we > u1 and not (len(cs) <= 1 and all(V[c] == e.y for c in cs)):
                why.append('%r: changes %s in the open window' % (e, cs))
        elif e.kind == 'LEVEL':
            if we <= u1 and V[we] != e.y:
                why.append('%r: level %d at the last window cycle' % (e, V[we]))
        else:
            zone = [c for c in cs if c <= e.t]
            if len(zone) > 1:
                why.append('%r: %d changes in [t+λ-E, t]' % (e, len(zone)))
    return (not why), why


# ------------------------------------------------------------------------------------------------ judge

KINDS = {1: 'LATE', 2: 'EXTRA'}


def report_kinds(divs):
    """(LATE/EXTRA per vpin, FW 0x41 count) of a run's divergence events."""
    per = {}
    n41 = 0
    for d in divs:
        c, kind, vpin, err, code = d[:5]
        if kind in KINDS:
            per.setdefault(vpin, set()).add(KINDS[kind])
        elif kind == 3 and code == 0x41:
            n41 += 1
    return per, n41


def judge_required(required, pin, divs):
    """The table's required result (table-notes P5): 'no report' = no LATE, no EXTRA, no FW 0x41; 'EXTRA' / 'LATE'
    = at least one of that kind and none of the other; 'EXTRA+LATE' = at least one of each; reports on another
    pin or an FW 0x41 never belong to a required result. Returns (verdict, detail): verdict 'pass', 'miss'
    (required a report, none came), 'false' (required none, one came) or 'kinds' (a report came but the set
    differs)."""
    per, n41 = report_kinds(divs)
    got = per.get(pin, set())
    other = {v: k for v, k in per.items() if v != pin}
    detail = 'pin %s other %s fw41 %d' % (sorted(got), {v: sorted(k) for v, k in other.items()}, n41)
    anything = bool(per) or n41 > 0
    if required == 'no report':
        return ('pass' if not anything else 'false'), detail
    want = set(required.split('+'))
    if not anything:
        return 'miss', detail
    if got == want and not other and n41 == 0:
        return 'pass', detail
    return 'kinds', detail


def latch_consistent(res):
    """The state export's latch and counter against the run's event list (isa 8.9.3, 8.9.4)."""
    kind = res.export.get('LATCH.KIND')
    cnt = res.export.get('DIVCNT')
    if kind is None or cnt is None:
        return False
    want_kind = res.divs[0][1] if res.divs else 0
    return int(kind) == want_kind and int(cnt) == min(255, len(res.divs))


# ------------------------------------------------------------------------------------------------ sampling

def quotas(n_total, k):
    """n_total split equally over k templates in table order (the first n_total mod k get one more)."""
    return [n_total // k + (1 if i < n_total % k else 0) for i in range(k)]


def draw(stream, cands, q):
    """q candidates uniformly without replacement, by rejection sampling (rs1-counts 3, 4); all if fewer."""
    if len(cands) <= q:
        return list(cands)
    pool = list(cands)
    out = []
    for _ in range(q):
        i = stream.below(len(pool))
        out.append(pool.pop(i))
    return out
