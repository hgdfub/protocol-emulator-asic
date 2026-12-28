"""host3: an SPI host for the chip's host interface, written from isa.md Appendix A only (W7-D7, role 3rd host).

Inputs used: docs/specs/isa.md Appendix A (lines 10019-11061), docs/plans/w7-d/min/HOST-API-min.md (the bench
contract) and docs/plans/w7-d/min/SCENARIOS-min.md (the step kinds). Comments "isa:N" cite line N of isa.md.
Every choice Appendix A leaves open is listed in tools/host3/NOTES.md with its alternatives.

Runtime rules (HOST-API-min section 1): standard library only, no file, network, environment, thread, randomness
or clock access; the same scenario gives the same pins every time. `link.Abort` is never caught.

Entry point: run(scenario, link) -> {"frames": [...], "steps": [...]}.
"""

# ---------------------------------------------------------------------------------------------------------------
# Pin schedule (A.2.2, isa:10065-10087). One link.tick() is one chip clock period T.
# Requirements at the chip pins: SCK period >= 8 T, high and low >= 2 T each (isa:10071-10072); MOSI setup >= 1 T,
# hold >= 2 T (isa:10073-10074); t_CSS >= 8 T, t_CSH >= 4 T with SCK low at the CS_n edge, t_CSW >= 8 T
# (isa:10075-10077). The bench adds 10-20 ns transport delay per host pin, <= 5 ns skew SCK/MOSI (isa:10126); the
# skew between CS_n and SCK is not bounded beyond the 10 ns spread, so every CS_n-related time gets 2 T of margin.
# ---------------------------------------------------------------------------------------------------------------
D_SPI = 8            # SCK period in T: the chosen limit of A.2.3 (isa:10107); host may lower SCK (isa:10117-10118)
SCK_LOW = 4          # 50 % duty (isa:10072, 10079): low 4 T, high 4 T
SCK_HIGH = D_SPI - SCK_LOW
T_CSS = 10           # CS_n fall -> first rising SCK edge, >= 8 T (isa:10075), +2 T margin
T_CSH = 6            # last rising SCK edge -> CS_n rise, >= 4 T (isa:10076); SCK falls 4 T after the rise, so SCK
                     # is low 2 T before CS_n changes (isa:10061, 10076)
T_CSW = 10           # CS_n high between frames, >= 8 T (isa:10077), +2 T margin; kept after every frame

SCRUB_CYCLES = 256   # BUSY length from the reset-release cycle (isa:10240-10241)
WHEN_MARGIN = 8      # cycles kept clear of the BUSY end when a step asks for a frame timed against it
BYTE0_DONE = T_CSS + 7 * D_SPI   # CS_n fall -> last rising SCK edge of byte 0 (66 T)
S_REC_MAX = 512      # record-SRAM depth S_rec frozen at A1 (isa:10488); PARAM2[3:0] = 9 (isa:10688)

FILL = 0x00          # MOSI value of don't-care bytes (optional confirm bytes, turnaround, READ word slots);
                     # A.14 #2 and #3 use 00 (isa:11028-11029)

# ---------------------------------------------------------------------------------------------------------------
# Command set (A.5, isa:10251-10272)
# ---------------------------------------------------------------------------------------------------------------
NOP, READ, RDBOOT, HIFCLR, RECCFG, ARM, MARK, RECCLOSE = "NOP", "READ", "RDBOOT", "HIFCLR", "RECCFG", "ARM", "MARK", \
    "RECCLOSE"
WPROG, WCFG, CTRL, WEVT, WREG, XFER = "WPROG", "WCFG", "CTRL", "WEVT", "WREG", "XFER"

# CTRL (u, SUB) table, A.6.5 (isa:10344-10354)
_CTRL_OK = {(u, s) for u in (0, 1, 2) for s in (1, 2, 3, 4, 5, 6)} | {(3, 1)}

RESULTS = ("accepted", "refused", "illegal", "rejected", "stuck", "partial", "done", "other")

# W9-QD-Q6 (b), 2026-12-18: classify() reads a frame against a MISO template derived from Appendix A. For every MISO
# byte position it knows the set of values a spec-following chip can send, given MOSI, S and what the host knows
# (PCW, and FIFO_DEPTH once PARAM is read). A byte outside its set reads `other`, with the rule and its isa line in
# `why`; the verdict comes from the template branch that matched. This replaces the rule-by-rule checks of W9-QD-Q4 (a)
# and Q5 (a). The `why` texts cite isa.md lines as of 8d46be978 ("isa:N@8d46be978"); the older "isa:N" comments in
# this file keep their own revision.
REV = "@8d46be978"
NEVER_REFUSED = (NOP, READ, HIFCLR, RECCFG)                 # A.5 "Refused when: never" (isa:10298-10302@8d46be978)
BUSY_ONLY = (WCFG, CTRL, WEVT, WREG, XFER)                  # A.5 "Refused when: BUSY" only (isa:10307-10311@8d46be978)
BUSY_REFUSED = (WPROG, WCFG, CTRL, WEVT, WREG, XFER, ARM)   # A.4 BUSY: OP-issuing commands and ARM (isa:10277@8d46be978)
NO_ILLEGAL_ARG = (NOP, READ, RDBOOT, ARM, MARK, RECCLOSE, WREG, XFER)   # no argument rule in A.7 (isa:10614@8d46be978)
A5_LINE = {NOP: 10298, READ: 10299, RDBOOT: 10300, HIFCLR: 10301, RECCFG: 10302, ARM: 10303, MARK: 10304,
           RECCLOSE: 10305, WPROG: 10306, WCFG: 10307, CTRL: 10308, WEVT: 10309, WREG: 10310, XFER: 10311}
ILL_LINE = {WPROG: "10353-10354", WCFG: 10373, CTRL: 10399, WEVT: 10410, HIFCLR: "10491-10492",
            RECCFG: "10503-10504"}                          # the A.6 line of each A.7 argument rule (@8d46be978)


def decode(c):
    """(name, header length in bytes) of command byte c, or None if c is illegal (A.5, isa:10251-10270)."""
    fixed = {0x01: (NOP, 1), 0x02: (READ, 2), 0x03: (RDBOOT, 3), 0x04: (HIFCLR, 2), 0x05: (RECCFG, 5),
             0x06: (ARM, 1), 0x07: (MARK, 3), 0x08: (RECCLOSE, 1), 0x40: (WEVT, 3)}   # isa:10253-10264
    if c in fixed:
        return fixed[c]
    if 0x10 <= c <= 0x12:                     # WPROG 0x10 + n, n = 0-2 (isa:10261); 0x13 illegal (isa:10269)
        return (WPROG, 2)
    if 0x20 <= c <= 0x23:                     # WCFG 0x20 + u (isa:10262)
        return (WCFG, 2)
    if 0x30 <= c <= 0x33:                     # CTRL 0x30 + u (isa:10263)
        return (CTRL, 2)
    if 0x50 <= c <= 0x53:                     # WREG 0x50 + u (isa:10265)
        return (WREG, 4)
    if (c & 0xC0) == 0x80:                    # XFER 0b10ttrr00 (isa:10266)
        tt, rr = (c >> 4) & 3, (c >> 2) & 3
        if (c & 3) == 0 and not (tt == 3 and rr == 3):   # isa:10269-10270, 10394-10395
            return (XFER, 2)
    return None                               # every other byte is illegal, incl. 0x00, 0xFF (isa:10269)


def static_illegal_pos(mosi, pcw):
    """MOSI byte position of the first illegal byte by the A.7 rules (isa:10569), or None.

    Only rules that need no chip state. pcw None = PCW not read yet: the PC rule is then not applied.
    """
    if not mosi:
        return None
    d = decode(mosi[0])
    if d is None:
        return 0                                                   # isa:10569, 10182
    name = d[0]
    n = len(mosi)
    if name == WPROG and n > 1 and pcw is not None and mosi[1] >= (1 << pcw):
        return 1                                                   # PC >= PROG_DEPTH (isa:10308-10309)
    if name == WCFG and n > 1 and mosi[1] > 0x3F:
        return 1                                                   # a > 0x3F (isa:10328)
    if name == CTRL and n > 1 and (mosi[0] & 0x0F, mosi[1]) not in _CTRL_OK:
        return 1                                                   # isa:10354, 10270
    if name == WEVT and n > 2 and mosi[1] == 0 and mosi[2] == 0:
        return 2                                                   # SET = CLR = 0 (isa:10365); known at CLR
    if name == HIFCLR and n > 1 and (mosi[1] == 0 or (mosi[1] & 0x60)):
        return 1                                                   # M = 0 or M[6:5] != 0 (isa:10447)
    if name == RECCFG:
        # A.10.3 layout (isa:10756-10776); position = the byte at which the value is first known illegal
        if n > 1 and (mosi[1] & 0xF0):
            return 1                                               # REC_CFG0[15:12] must be 0 (isa:10765)
        if n > 2 and ((mosi[2] >> 1) & 3) == 3:
            return 2                                               # TRACE_W = 3 (isa:10761)
        if n > 3 and (mosi[3] & 0xFE):
            return 3                                               # REC_CFG1[15:9] must be 0 (isa:10774)
        if n > 4:
            r1 = (mosi[3] << 8) | mosi[4]
            pa, pb = (r1 >> 1) & 0xF, (r1 >> 5) & 0xF
            if (r1 & 1) and (pa > 12 or pb > 12 or pa == pb):
                return 4                                           # with PAIR_EN = 1 only (isa:10776); NOTES C1
    return None


def _word_body_start(name, hdr):
    """First MOSI byte of the 16-bit word section, or None for commands without words."""
    if name in (WPROG, WCFG, XFER):
        return hdr                            # isa:10304, 10324, 10390
    if name == READ:
        return hdr + 1                        # after the turnaround byte (isa:10293)
    if name == RDBOOT:
        return hdr + 1                        # isa:10554
    return None


def _isa(*lines):
    """'isa:N@8d46be978, ...' for isa.md lines (or 'a-b' ranges) as of 8d46be978."""
    return ", ".join("isa:%s%s" % (n, REV) for n in lines)


def _illegal_positions(name, mosi, nfull, pcw):
    """(definite, ambiguous): the MOSI position A.7 makes the first illegal byte from the complete bytes, or None; and,
    when there is none, a position the chip may still treat as illegal because the rule cannot be decided here
    (NOTES E1): the WPROG PC while PCW is unknown (PC 0 is legal for every PCW), or RECCFG pair indices with
    PAIR_EN = 0 (NOTES C1)."""
    q = static_illegal_pos(mosi[:nfull], pcw)
    if q is not None:
        return q, None
    if name == WPROG and pcw is None and nfull > 1 and mosi[1] != 0:
        return None, 1
    if name == RECCFG and nfull > 4:
        r1 = (mosi[3] << 8) | mosi[4]
        pa, pb = (r1 >> 1) & 0xF, (r1 >> 5) & 0xF
        if not (r1 & 1) and (pa > 12 or pb > 12 or pa == pb):
            return None, 4
    return None, None


def _illegal_text(name, q, mosi, pcw):
    rule = {WPROG: "PC 0x%02x >= PROG_DEPTH = 2^PCW, PCW %s" % (mosi[1], pcw),
            WCFG: "a = 0x%02x > 0x3F" % mosi[1],
            CTRL: "(u, SUB) = (%d, 0x%02x) not in the A.6.5 table" % (mosi[0] & 0xF, mosi[1]),
            WEVT: "SET = CLR = 0x00",
            HIFCLR: "M = 0x%02x: M = 0x00 or M[6:5] != 0" % mosi[1],
            RECCFG: "a reserved bit or value of A.10.3"}[name]
    return "%s; %s" % (rule, _isa(ILL_LINE[name], 10614))


def _byte1_excluded(name, s):
    """Which byte-1 answers S rules out (A.5 with A.3.3: refusal decided when byte 0 completes, BUSY sampled at the CS_n
    fall, where S is captured). Returns (why no ACK, why no 0x00); None = that answer is possible."""
    busy, recstop = s & 0x40, s & 0x08
    acc_no = ref_no = None
    if name in NEVER_REFUSED:
        ref_no = "A.5 never refuses %s (%s)" % (name, _isa(A5_LINE[name]))
    elif name in BUSY_ONLY and not busy:
        ref_no = ("A.5 refuses %s only when BUSY, and S.BUSY = 0: refusal conditions are evaluated when byte 0 completes "
                  "with BUSY sampled at the CS_n fall, where S is captured (A.5, A.3.3, A.3.1; %s)"
                  % (name, _isa(A5_LINE[name], "10245-10246", "10188-10189")))
    if busy and name in BUSY_REFUSED:
        acc_no = ("S.BUSY = 1: OP-issuing commands and ARM are refused for the whole frame when BUSY is set (A.4, A.3.3; "
                  "%s)" % _isa(10277, "10245-10246"))
    elif busy and name == RDBOOT:
        acc_no = ("S.BUSY = 1: BUSY is the post-reset scrub, so every frame since the reset began while BUSY and every "
                  "ARM in them was refused; the recorder is in STATE 0 or 2, never 3, and RDBOOT is accepted only in "
                  "STATE 3 (A.6.14, A.4, A.6.11, A.10.3; %s)" % _isa(10600, 10277, 10285, 10515, "10823-10825"))
    elif recstop and name in (MARK, RECCLOSE):
        acc_no = ("S.RECSTOP = 1: the recorder was in STATE 2 or 3 at the CS_n fall and leaves it only by an accepted ARM "
                  "(another frame: one command per frame) or a chip reset (which ends the frame), so it was not "
                  "recording when byte 0 completed and %s is refused at byte 0 (%s)"
                  % (name, _isa("10574-10575" if name == MARK else "10586-10588", 10280, "10823-10826", 10187,
                                "10204-10205")))
    return acc_no, ref_no


def _ack00_why(name, k, ack):
    """Why a 0x00 at response-code byte k after the ACK is out of spec, by the command's own rule (W9-QD-Q7 (a))."""
    if name == MARK:
        return ("byte %d = 0x00 after ACK 0xf8: out of spec, a MARK refused only at its action point keeps 0xF8 and "
                "0x5A, the refusal shows only in HIF_ERR.MARK_REF (isa A.6.12, design v1 S86; %s)"
                % (k, _isa(10576, 10229, 10221)))
    return ("byte %d = 0x00 after ACK 0x%02x: %s was accepted at byte 0, so after the ACK it answers the 0x5A filler "
            "(A.5, A.3.2; %s); 0x00 after byte 1 is the answer of a command refused at byte 0 (%s)%s, and the byte-0 "
            "decision governs the whole frame, MARK being the only exception (A.3.3; %s)"
            % (k, ack, name, _isa(A5_LINE[name], 10221), _isa(10222, 10229),
               ", and A.5 never refuses %s" % name if name in NEVER_REFUSED else "", _isa("10245-10246")))


def _read_word_rules(ra, pcw, fifo_depth):
    """Bits of read-map word R[ra] that the spec fixes whatever the chip state (A.6.2, A.9): unused addresses and bits
    read 0 (isa:10339, 10700@8d46be978), and the fixed fields named here. [(ok(hi, lo), text)]; lo = None when only
    the high byte was clocked, then only the high byte is checked."""
    rules = []

    def zero(mask, what, *lines):
        rules.append((lambda hi, lo: not (hi & (mask >> 8)) and (lo is None or not (lo & mask & 0xFF)),
                      "%s, so bits 0x%04x read 0 (%s)" % (what, mask, _isa(*lines))))

    def nibbles(limit, what, *lines):
        rules.append((lambda hi, lo: lo is None or ((lo >> 4) <= limit and (lo & 0xF) <= limit),
                      "%s (%s)" % (what, _isa(*lines))))

    if ra < 0x30 and (ra & 0xF) <= 10:
        n, off = ra >> 4, ra & 0xF
        if off == 0:
            zero(0xFFE0, "CORE_STAT of core %d has bits [4:0] only" % n, 10700, 10706)
        elif off == 1 and pcw is not None:
            zero((0xFFFF << pcw) & 0xFFFF, "PC of core %d has bits [PCW-1:0] only, PCW %d" % (n, pcw), 10707, 10700)
        elif off == 7:
            zero(0xE0E0, "SR_CNT of core %d has bits [4:0] and [12:8] only" % n, 10700, 10713)
        elif off == 8:
            zero(0xFF00, "FIFO_CNT of core %d has bits [7:0] only" % n, 10700, 10714)
            nibbles(8, "FIFO_CNT counts are <= FIFO_DEPTH <= 8", 10443, 10714, 551)
            if fifo_depth is not None:
                nibbles(fifo_depth, "FIFO_CNT counts are <= FIFO_DEPTH %d (read from PARAM)" % fifo_depth, 551, 10714)
        elif off == 9:
            zero(0xFE00, "FLAGS of core %d has bits [8:0] only" % n, 10700, 10715)
        elif off == 10:
            zero(0xFF00, "PIDREG of core %d has bits [7:0] only" % n, 10700, 10716)
    elif ra < 0x30:
        zero(0xFFFF, "RA 0x%02x is B+%d, reserved" % (ra, ra & 0xF), 10717, 10700)
    elif ra == 0x30:
        zero(0xFF00, "EVT has bits [7:0] only", 10700, 10723)
    elif ra == 0x31:
        zero(0xFFF0, "CHIP_STAT has bits [3:0] only", 10700, 10724)
    elif ra == 0x35:
        rules.append((lambda hi, lo: hi in (0x00, 0xFF),
                      "DIV_B is a 9-bit two's complement value sign-extended to 16 bits, so bits [15:8] are all equal "
                      "(%s)" % _isa(10728)))
    elif ra == 0x3A:
        # PARAM holds build constants (A.9 "constants", isa:10719; the build-constant table, isa:587-603)
        rules.append((lambda hi, lo: (hi >> 5) == 1,
                      "PARAM[15:13] is the protocol version, 1 (%s)" % _isa(10318, 10732)))
        rules.append((lambda hi, lo: (hi & 7) in (0b000, 0b001, 0b111),
                      "PARAM[10:8] is SHD_PRESENT: 0b001, or 0b000 under area-ladder step 5, or 0b111 under the "
                      "expansion rule (%s)" % _isa(600, 10732)))
        rules.append((lambda hi, lo: lo is None or (lo & 0xF) <= 8,
                      "PARAM[3:0] is FIFO_DEPTH <= 8 (%s)" % _isa(10443, 10732, 551)))
        rules.append((lambda hi, lo: lo is None or (lo & 0xF) in (6, 8),
                      "PARAM[3:0] is FIFO_DEPTH: 8, or 6 under area-ladder step 4 (%s)" % _isa(603, 551, 10732)))
        rules.append((lambda hi, lo: lo is None or (lo >> 4) == 8,
                      "PARAM[7:4] is PCW = log2(PROG_DEPTH) = 8: the approved program storage is one 256x16 macro "
                      "per core and the PROG_DEPTH 128 / PCW 7 candidate is excluded; the document being written in "
                      "terms of PCW makes the PCW rules general formulas, not a second build (%s)"
                      % _isa(543, 560, "580-581", 585, 10732)))
        if pcw is not None:
            rules.append((lambda hi, lo: lo is None or (lo >> 4) == pcw,
                          "PARAM is a build constant and the host read PCW %d from it earlier (%s)"
                          % (pcw, _isa(589, 10719, 10732))))
        if fifo_depth is not None:
            rules.append((lambda hi, lo: lo is None or (lo & 0xF) == fifo_depth,
                          "PARAM is a build constant and the host read FIFO_DEPTH %d from it earlier (%s)"
                          % (fifo_depth, _isa(589, 10719, 10732))))
    elif ra == 0x3B:
        zero(0xFFC0, "PARAM2 has bits [5:0] only", 10700, 10733)
        rules.append((lambda hi, lo: lo is None or (lo & 0xF) in (8, 9),
                      "PARAM2[3:0] is log2 of the record-SRAM depth: 9 for 512x16, or 8 for 256x16 under area-ladder "
                      "step 3 (%s)" % _isa(10733, "582-584")))
        rules.append((lambda hi, lo: lo is None or ((lo >> 4) & 3) == 2,
                      "PARAM2[5:4] is N_CORES - 1 = 2 (%s)" % _isa(10733)))
    elif ra == 0x40:
        zero(0xFFE0, "HIF_ERR has bits [4:0], [7:5] reserved (0)", 10769, 10739, 10700)
    elif ra == 0x42:
        zero(0xFFF0, "REC_STAT has bits [3:0] only", 10700, 10741)
    elif ra == 0x44:
        zero(0xF000, "REC_CFG0[15:12] must be 0 and only legal values are written", 10810, 10743, "10503-10504")
    elif ra == 0x45:
        zero(0xFE00, "REC_CFG1[15:9] must be 0 and only legal values are written", 10819, 10744, "10503-10504")
    elif ra not in (0x32, 0x33, 0x34, 0x36, 0x38, 0x39, 0x41, 0x43):
        zero(0xFFFF, "RA 0x%02x is not in the read map: unused addresses read 0x0000" % ra, 10339, 10700)
    return rules


def classify(mosi, nbits, miso, pcw, fifo_depth=None):
    """The host's reading of one frame (A.3, A.4, A.5, A.6, A.7): every MISO byte is checked against the set of values
    a spec-following chip can send there (the MISO template, W9-QD-Q6 (b)); a byte outside its set reads `other`.

    mosi, miso: the complete bytes clocked; nbits: rising SCK edges in the frame; pcw, fifo_depth: as read from PARAM,
    None before. Returns (result, pos, why).
    """
    nfull = nbits // 8
    if nfull == 0:
        return ("partial", None, "frame ended inside byte 0")    # isa:10145-10146
    s = miso[0]
    if s in (0x00, 0xFF):
        return ("stuck", None, "S = 0x%02x" % s)                  # isa:10186-10187; NOTES E3
    if not (s & 0x80):
        return ("other", None, "S = 0x%02x has bit 7 = 0 (A.4 ONE, %s)" % (s, _isa(10276)))
    c = mosi[0]
    d = decode(c)
    if d is None:
        for k in range(1, nfull):                                  # 0xFF from MISO byte 1 on (A.3.2)
            if miso[k] != 0xFF:
                return ("other", None, "command byte 0x%02x is illegal by A.5, so MISO is 0xFF from byte 1 on, but byte "
                                       "%d = 0x%02x (A.3.2; %s)" % (c, k, miso[k], _isa("10227-10228", 10314)))
        return ("illegal", 0, None if nfull > 1 else "command byte not in A.5; MISO byte 1 not clocked")
    name, hdr = d
    if nfull < 2:
        # only byte 0 complete: no ACK clocked
        if hdr > 1 or nbits % 8:
            return ("partial", None, "frame ended inside the header or byte 1")   # isa:10157-10158
        if name == NOP:
            return ("accepted", None, "1-byte NOP: S only (isa:10284)")
        return ("other", None, "%s without byte 1: ACK not clocked" % name)
    busy = s & 0x40
    b1 = miso[1]
    ack = ~c & 0xFF
    # ---- byte 1: which branch (accepted or refused at byte 0) S allows ----
    if name == XFER:
        head = "ref" if busy else "acc"          # refused only when BUSY; the refusal is CNT = 0x00 (A.5, A.6.8)
        if busy and b1 != 0x00:
            return ("other", None, "BUSY frame but CNT = 0x%02x: when the frame is BUSY, CNT = 0x00 (A.6.8; %s)"
                    % (b1, _isa("10443-10444", 10229)))
    else:
        acc_no, ref_no = _byte1_excluded(name, s)
        if b1 == 0xFF:
            return ("other", None, "MISO byte 1 = 0xFF says byte 0 is illegal, but 0x%02x is a legal command byte "
                                   "(A.5; %s)" % (c, _isa(10227)))
        if b1 == 0x00:
            if ref_no:
                return ("other", None, "byte 1 = 0x00 (refused), but " + ref_no)
            head = "ref"
        elif b1 == ack:
            if acc_no:
                return ("other", None, "byte 1 = 0x%02x (ACK of %s), but %s" % (b1, name, acc_no))
            head = "acc"
        else:
            return ("other", None, "byte 1 = 0x%02x, ACK would be 0x%02x, or 0x00 if refused (A.3.2; %s)"
                    % (b1, ack, _isa(10214)))
    qdef, qamb = _illegal_positions(name, mosi, nfull, pcw)

    def ff_why(k):
        p = k - 1
        if p >= hdr:
            r = ("byte %d is past the %d-byte header and every legality check is complete when the header completes "
                 "(A.3.3; %s)" % (p, hdr, _isa("10242-10243")))
        elif name in NO_ILLEGAL_ARG:
            r = "%s has no illegal argument values (A.7; %s)" % (name, _isa(10614))
        elif qdef is not None:
            r = ("A.7 makes MOSI byte %d the first illegal byte (%s), so 0xFF starts at MISO byte %d (A.3.2; %s)"
                 % (qdef, _illegal_text(name, qdef, mosi, pcw), qdef + 1, _isa("10227-10228")))
        else:
            r = "no A.7 rule makes any of MOSI bytes 1-%d illegal (A.7; %s, %s)" % (p, _isa(10614), _isa(ILL_LINE[name]))
        return "MISO byte %d = 0xFF says MOSI byte %d is illegal, but %s" % (k, p, r)

    def word_why(k, v):
        if name == READ:
            j, half = divmod(k - 3, 2)
            ra = (mosi[1] + j) & 0xFF
            hi, lo = miso[3 + 2 * j], (v if half else None)
            for ok, text in _read_word_rules(ra, pcw, fifo_depth):
                if not ok(hi, lo):
                    return ("MISO word %d = R[0x%02x] (bytes %d-%d) = 0x%02x%s: %s" % (
                        j, ra, 3 + 2 * j, 4 + 2 * j, hi, "%02x" % lo if half else "..", text))
            return None
        if name == RDBOOT:
            j = (k - 4) // 2
            a = ((mosi[1] << 8) | mosi[2]) + j
            if a >= S_REC_MAX and v != 0x00:
                return ("byte %d = 0x%02x is in RDBOOT word %d at record-SRAM address A + %d = %d, at or past the largest "
                        "record-SRAM depth %d and so at or past REC_WCNT: the word is 0x0000 (A.6.14; %s)"
                        % (k, v, j, j, a, S_REC_MAX, _isa("10604-10606", 10540, 10533, "10823-10825")))
            return None
        # XFER (accepted): CNT at byte 1, then words
        rr, tt = (c >> 2) & 3, (c >> 4) & 3
        rx, tx = b1 >> 4, b1 & 0xF
        if k == 1:
            if v == 0xFF:
                return ("MISO byte 1 = 0xFF says byte 0 is illegal, but 0x%02x is a legal command byte (A.5; %s)"
                        % (c, _isa(10227)))
            if rx > 8 or tx > 8:
                return ("CNT = 0x%02x has a nibble above 8: with FIFO_DEPTH <= 8 each nibble is <= 8 (A.6.8; %s)"
                        % (v, _isa(10443)))
            if fifo_depth is not None and (rx > fifo_depth or tx > fifo_depth):
                return ("CNT = 0x%02x has a nibble above FIFO_DEPTH %d (read from PARAM): rx_avail is an RX FIFO count "
                        "and tx_free = FIFO_DEPTH - a TX FIFO count (A.6.8; %s)"
                        % (v, fifo_depth, _isa(10442, 10441, 551)))
            if rr == 3 and rx:
                return "rr = 3 (no RX core) but rx_avail = %d: rx_avail is 0 if rr = 3 (A.6.8; %s)" % (rx, _isa(10442))
            if tt == 3 and tx:
                return "tt = 3 (no TX core) but tx_free = %d: tx_free is 0 if tt = 3 (A.6.8; %s)" % (tx, _isa(10442))
            if rr != 3 and (s >> rr) & 1 and rx == 0:
                return ("S.RXNE%d = 1 but rx_avail = 0: core %d's RX FIFO held a word at the CS_n fall, only host_if "
                        "pops it and its committed pops come before this frame, so the count at byte 0 is >= 1 (A.4, "
                        "A.6.8; %s)" % (rr, rr, _isa("10446-10447", "10451-10452", "10281-10283", 10441)))
            return None
        j = (k - 2) // 2
        eff_rx = min(mosi[1] >> 4, rx)
        if j >= eff_rx and v != 0x00:
            return ("byte %d = 0x%02x is in MISO word %d, but eff_rx = min(n_rx %d, rx_avail %d) = %d and MISO words "
                    "j >= eff_rx are 0x0000 (A.6.8; %s)" % (k, v, j, mosi[1] >> 4, rx, eff_rx, _isa(10452, 10445)))
        return None

    def problem(k, q):
        """None if MISO byte k is in its allowed set on branch (head, q), else the why."""
        v = miso[k]
        if q is not None and k > q:
            if v == 0xFF:
                return None
            if k == q + 1:
                return ("MOSI byte %d = 0x%02x is illegal (%s), so MISO is 0xFF from byte %d on%s, but byte %d = 0x%02x "
                        "(A.3.2; %s)" % (q, mosi[q], _illegal_text(name, q, mosi, pcw), q + 1,
                                         ", also after a refusal" if head == "ref" else "", k, v,
                                         _isa("10227-10228", 10230) if head == "ref" else _isa("10227-10228")))
            return ("byte %d = 0x%02x after the 0xFF of illegal MOSI byte %d: 0xFF from MISO byte %d to the end "
                    "(A.3.2; %s)" % (k, v, q, q + 1, _isa("10227-10228", 10223)))
        if head == "ref":
            if v == 0x00:
                return None
            if v == 0xFF and k >= 2:
                return ff_why(k)
            return ("byte 1 = 0x00 (refused at byte 0) but byte %d = 0x%02x: a command refused at byte 0 gives 0x00 "
                    "from MISO byte 1 on (A.3.2; %s)" % (k, v, _isa(10229)))
        if name == XFER or (name == READ and k >= 3) or (name == RDBOOT and k >= 4):
            return word_why(k, v)
        if v == 0x5A:                                              # response code after an ACK (A.3.2)
            return None
        if v == 0xFF:
            return ff_why(k)
        if v == 0x00:
            return _ack00_why(name, k, ack)
        return "byte %d = 0x%02x, 0x5A expected (A.3.2; %s)" % (k, v, _isa(10221))

    def verdict(q):
        if q is not None:
            if q + 1 >= nfull:                                     # R2-Q4: the illegal byte is complete
                return ("illegal", q, "by A.7 (%s); MISO byte %d not clocked" % (_isa(10614), q + 1))
            if q == qamb:
                return ("illegal", q, "MISO shows illegal at byte %d; the A.7 rule cannot be decided here: %s (NOTES E1)"
                        % (q, "the WPROG PC rule needs PCW, not read yet" if name == WPROG
                           else "RECCFG pair indices with PAIR_EN = 0 (NOTES C1)"))
            return ("illegal", q, None)
        if nbits < 8 * hdr:
            return ("partial", None, "frame ended inside the header")  # isa:10157-10158; NOTES E2
        if head == "ref":
            return ("refused", None, None)
        if nbits % 8:
            return ("partial", None, "frame ended inside a byte")      # isa:10145-10146
        ws = _word_body_start(name, hdr)
        if ws is not None and nfull > ws and (nfull - ws) % 2:
            return ("partial", None, "frame ended inside a 16-bit word")  # isa:10145-10146, 10316
        why = None
        if name == XFER:
            need = max(min(mosi[1] >> 4, b1 >> 4), min(mosi[1] & 0xF, b1 & 0xF))
            if (nfull - 2) // 2 < need:
                why = ("only %d of max(eff_tx, eff_rx) = %d words clocked: the host must clock at least that many "
                       "(A.6.8; %s); the frame ended at a word boundary, so it is not partial (A.3.1; %s)"
                       % ((nfull - 2) // 2, need, _isa("10457-10458"), _isa("10190-10191")))
        return ("accepted", None, why)

    branches = [qdef] if qdef is not None else [None] + ([qamb] if qamb is not None else [])
    best = None
    for q in branches:
        for k in range(1 if name == XFER else 2, nfull):
            why = problem(k, q)
            if why:
                if best is None or k > best[0]:
                    best = (k, why)
                break
        else:
            return verdict(q)
    return ("other", None, best[1])


# ---------------------------------------------------------------------------------------------------------------
# HIF_CRC, A.10.2 (isa:10729-10747): CRC-16/IBM-3740, poly 0x1021, init 0xFFFF, no reflection, no final XOR
# ---------------------------------------------------------------------------------------------------------------
def crc16(data, crc=0xFFFF):
    for byte in data:
        crc ^= (byte & 0xFF) << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


def crc_from_log(log, pcw):
    """The firmware CRC the host expects, computed from its write log alone (isa:10737, 10961-10965).

    A log entry keeps what A.13.1 says: every MOSI bit clocked and MISO bytes 0 and 1 (isa:10961-10963).
    Legality beyond byte 1 (WPROG PC, HIFCLR M) is therefore judged by the A.7 rules, not by MISO byte 2.
    """
    crc = 0xFFFF                                                   # chip reset (isa:10736); log starts at reset
    depth = 1 << (pcw if pcw is not None else 8)
    for e in log:
        mosi, nbits, m1 = e["mosi"], e["nbits"], e["miso1"]
        nfull = nbits // 8
        if nfull < 2 or m1 is None:
            continue                                               # no action point reached
        c = mosi[0]
        d = decode(c)
        if d is None or m1 != (~c & 0xFF):
            continue                                               # illegal or refused: no CRC change
        if d[0] == HIFCLR:
            m = mosi[1]
            if m != 0 and not (m & 0x60) and (m & 0x80):           # M[7] resets to 0xFFFF (isa:10446-10447, 10736)
                crc = 0xFFFF
        elif d[0] == WPROG:
            core, pc = c & 0x0F, mosi[1]
            if pc >= depth:
                continue                                           # PC illegal (isa:10308-10309)
            for j in range((nfull - 2) // 2):                      # whole words only (isa:10316, 10735)
                wh, wl = mosi[2 + 2 * j], mosi[3 + 2 * j]
                a = (pc + j) % depth                               # isa:10314
                crc = crc16(bytes([core & 3, a & 0xFF, wh, wl]), crc)   # isa:10733-10734
    return crc


# ---------------------------------------------------------------------------------------------------------------
# Pins
# ---------------------------------------------------------------------------------------------------------------
class _Bus:
    def __init__(self, link):
        self.link = link
        self.t = 0          # ticks since the reset release (run() is entered right after it, HOST-API section 2)

    def tick(self, cs_n, sck, mosi):
        v = self.link.tick(cs_n, sck, mosi)      # link.Abort propagates (HOST-API section 2)
        self.t += 1
        return v

    def idle(self, n):
        for _ in range(n):
            self.tick(1, 0, 0)                   # CS_n high, SCK low (isa:10054, 10061)

    def reset(self):
        self.link.reset()                        # A.13.1 step 2 (isa:10912-10913)
        self.t = 0


class _Frame:
    """One frame: CS_n fall ... CS_n rise (A.3.1, isa:10141-10146)."""

    def __init__(self, host):
        self.host = host
        self.bus = host.bus
        self.mosi_bits = []
        self.miso_bits = []
        if self.bus.t < T_CSW:
            # reset release counts as a CS_n rise: keep CS_n high t_CSW after it (isa:10077), so the fall comes
            # after the 2-cycle reset synchronizer (isa:10827) and the CS_n synchronizer leave reset (isa:10159-10161)
            self.bus.idle(T_CSW - self.bus.t)
        self.fall_t = self.bus.t
        # CS_n falls with SCK low (isa:10061); SCK stays low until the first bit's low phase ends: t_CSS = 10 T
        for _ in range(T_CSS - SCK_LOW):
            self.bus.tick(0, 0, 0)

    def bit(self, b):
        # mode 0: MOSI changes while SCK is low, held through the high phase: setup 4 T, hold 4 T (isa:10054, 10079)
        for _ in range(SCK_LOW):
            self.bus.tick(0, 0, b)
        s = self.bus.tick(0, 1, b)               # MISO at this rising edge (isa:10054; HOST-API section 2)
        for _ in range(SCK_HIGH - 1):
            self.bus.tick(0, 1, b)
        self.mosi_bits.append(b)
        self.miso_bits.append(s)
        return s

    def byte(self, v):
        r = 0
        for i in range(7, -1, -1):               # MSB first (isa:10058)
            r = (r << 1) | self.bit((v >> i) & 1)
        return r

    def word(self, w):
        hi = self.byte((w >> 8) & 0xFF)          # high byte first (isa:10058)
        lo = self.byte(w & 0xFF)
        return (hi << 8) | lo

    def end(self):
        # SCK low for T_CSH - SCK_HIGH ticks before CS_n rises (isa:10061, 10076), then t_CSW (isa:10077)
        for _ in range(T_CSH - SCK_HIGH):
            self.bus.tick(0, 0, 0)
        for _ in range(T_CSW):
            self.bus.tick(1, 0, 0)
        return self.host._close_frame(self)


def _pack(bits):
    nfull = len(bits) // 8
    out = []
    for i in range(nfull):
        v = 0
        for b in bits[8 * i:8 * i + 8]:
            v = (v << 1) | b
        out.append(v)
    tail = "".join(str(b) for b in bits[8 * nfull:])
    return out, tail


class _Host:
    def __init__(self, link):
        self.link = link
        self.bus = _Bus(link)
        self.frames = []
        self.step_idx = None
        self._reset_state()

    def _reset_state(self):
        # host-side copies of chip state cleared by chip reset (isa:10713, 10736, 10756, 10961)
        self.log = []                 # write log since the last chip reset (isa:10961-10965)
        self.pcw = None               # learnt from PARAM (isa:10437, 10687, 10917)
        self.fifo_depth = None
        self.rec_cfg0 = 0x0F14        # REC_CFG0 reset value (isa:10756), updated by accepted RECCFG frames

    # ---- frames ----
    def _close_frame(self, f):
        mosi, mosi_tail = _pack(f.mosi_bits)
        miso, miso_tail = _pack(f.miso_bits)
        nbits = len(f.mosi_bits)
        self.frames.append({"step": self.step_idx, "mosi": bytes(mosi).hex(), "mosi_tail": mosi_tail,
                            "miso": bytes(miso).hex(), "miso_tail": miso_tail})
        # write log entry: every MOSI bit clocked, MISO bytes 0 and 1 (isa:10961-10963)
        self.log.append({"mosi": mosi, "nbits": nbits,
                         "miso0": miso[0] if len(miso) > 0 else None,
                         "miso1": miso[1] if len(miso) > 1 else None})
        res, pos, why = classify(mosi, nbits, miso, self.pcw, self.fifo_depth)
        if res == "accepted" and mosi and mosi[0] == 0x05:
            self.rec_cfg0 = (mosi[1] << 8) | mosi[2]               # RECCFG commits both words (isa:10457)
        return {"mosi": mosi, "miso": miso, "nbits": nbits, "result": res, "pos": pos, "why": why}

    def send(self, data, cut=None):
        """One frame carrying the MOSI bytes `data`; with cut = k only the first k bits (A.3.1)."""
        f = _Frame(self)
        bits = []
        for v in data:
            for i in range(7, -1, -1):
                bits.append((v >> i) & 1)
        if cut is not None:
            bits = bits[:cut]
        for b in bits:
            f.bit(b)
        return f.end()

    def crc_log(self):
        return crc_from_log(self.log, self.pcw)

    # ---- timing conditions (SCENARIOS-min section 4) ----
    def when(self, step):
        w = step.get("when")
        if w is None:
            return None
        t = self.bus.t
        if w == "busy":
            # CS_n must fall before BUSY ends: SCRUB_CYCLES after the reset release (isa:10200, 10240)
            if t > SCRUB_CYCLES - WHEN_MARGIN:
                return "when=busy: CS_n falls %d T after reset release, BUSY ends at %d" % (t, SCRUB_CYCLES)
            return None
        if w == "busy_at_fall":
            lo = SCRUB_CYCLES + WHEN_MARGIN - BYTE0_DONE
            hi = SCRUB_CYCLES - WHEN_MARGIN
            if t < lo:
                self.bus.idle(lo - t)          # host's own timing: byte 0 must complete after BUSY ends
                return None
            if t > hi:
                return "when=busy_at_fall: CS_n falls %d T after reset release, later than %d" % (t, hi)
            return None
        return "unknown when %r" % w


# ---------------------------------------------------------------------------------------------------------------
# Step kinds (SCENARIOS-min section 3)
# ---------------------------------------------------------------------------------------------------------------
def _res(fr, data=None, extra=None):
    r = {"result": fr["result"], "pos": fr["pos"], "data": data}
    if fr.get("why"):
        r["why"] = fr["why"]
    if extra:
        r.update(extra)
    return r


def _read(h, ra, n):
    """READ n words from RA (A.6.2, isa:10286-10299): C, RA, turnaround, 2 bytes per word."""
    fr = h.send([0x02, ra & 0xFF, FILL] + [FILL] * (2 * n))
    words = [(fr["miso"][3 + 2 * j] << 8) | fr["miso"][4 + 2 * j] for j in range(n)]
    return fr, words


def _nop_poll_until_not_busy(h, max_polls=16):
    """A.13.1 step 3 (isa:10915): 1-byte NOP polls (isa:10284) until S.BUSY = 0 (isa:10232)."""
    fr = None
    for _ in range(max_polls):
        fr = h.send([0x01])
        if fr["result"] == "stuck":
            # isa:10915 asks for the O7 self-test here; it is not in Appendix A (NOTES D1)
            return fr, False
        if fr["result"] == "accepted" and not (fr["miso"][0] & 0x40):
            return fr, True
    return fr, False


def do_reset(h, st):
    h.bus.reset()
    h._reset_state()
    return {"result": "done", "pos": None, "data": None}


def do_wait(h, st):
    h.bus.idle(int(st["cycles"]))
    return {"result": "done", "pos": None, "data": None}


def do_wait_not_busy(h, st):
    fr, ok = _nop_poll_until_not_busy(h)
    if ok:
        return {"result": "done", "pos": None, "data": None}
    if fr["result"] == "stuck":
        return _res(fr)
    return {"result": "other", "pos": None, "data": None, "why": "S.BUSY still 1 after 16 NOP polls"}


def _drain_bound(rec_cfg0):
    """Cycles a full STREAM chain needs to drain at this REC_CFG0 (A.6.11, isa:10486-10494)."""
    w = 1 << ((rec_cfg0 >> 1) & 3)                       # TRACE_W 0/1/2 -> width 1/2/4 (isa:10761)
    if w > 4:
        w = 4
    k = (rec_cfg0 >> 3) & 7                              # k_trace (isa:10762)
    word_time = (16 * (1 << k)) // w
    return 525 * word_time + word_time                   # 525 words plus one word in flight (isa:10488-10491)


def do_wait_chain_empty(h, st):
    """READ REC_STAT (0x42) until CHAIN_EMPTY = 1 (isa:10479, 10696, 10944-10948)."""
    limit = h.bus.t + 2 * _drain_bound(h.rec_cfg0) + 1024
    fr = None
    while True:
        fr, words = _read(h, 0x42, 1)
        if fr["result"] == "accepted" and (words[0] & 0x08):
            return {"result": "done", "pos": None, "data": None, "rec_stat": words[0]}
        if fr["result"] != "accepted" or h.bus.t >= limit:
            break
    if fr["result"] != "accepted":
        return _res(fr)
    return {"result": "other", "pos": None, "data": None,
            "why": "CHAIN_EMPTY still 0 after twice the A.6.11 drain time at REC_CFG0 0x%04x" % h.rec_cfg0}


def do_read_param(h, st):
    """READ PARAM (0x3A); FIFO_DEPTH = [3:0], PCW = [7:4] (isa:10687, 10916-10917)."""
    fr, words = _read(h, 0x3A, 1)
    w = words[0]
    if fr["result"] == "accepted":
        h.fifo_depth, h.pcw = w & 0xF, (w >> 4) & 0xF
    return _res(fr, {"param": w, "fifo_depth": w & 0xF, "pcw": (w >> 4) & 0xF})


def do_read_boot_tape(h, st):
    """READ REC_WCNT (0x43), then RDBOOT from 0 for REC_WCNT words (isa:10948-10949)."""
    fr, words = _read(h, 0x43, 1)
    if fr["result"] != "accepted":
        return _res(fr, {"rec_wcnt": None, "words": []})
    n = words[0]
    # REC_WCNT cannot exceed the record-SRAM depth, S_rec = 512 (isa:10488, 10688, 10697); a larger value is a
    # misread and would make one RDBOOT frame of up to 65535 words (NOTES A13)
    n_read = min(n, S_REC_MAX)
    fr2, tape = _rdboot(h, 0, n_read)
    out = _res(fr2, {"rec_wcnt": n, "words": tape})
    if fr2["result"] == "accepted":
        out["result"] = "done"
    if n_read != n:
        out["result"] = "other"
        out["why"] = "REC_WCNT %d above the record-SRAM depth %d; read %d words" % (n, S_REC_MAX, n_read)
    return out


def _rdboot(h, a, n):
    """RDBOOT (A.6.14, isa:10547-10563): C, AH, AL, turnaround, 2 bytes per word."""
    fr = h.send([0x03, (a >> 8) & 0xFF, a & 0xFF, FILL] + [FILL] * (2 * n))
    words = [(fr["miso"][4 + 2 * j] << 8) | fr["miso"][5 + 2 * j] for j in range(n)]
    return fr, words


def do_nop(h, st):
    # A.6.1 (isa:10277-10284): bytes 1 = status poll, 2 = with the link-confirm byte. Default: 2 bytes (NOTES A4)
    nb = int(st.get("bytes", 2))
    fr = h.send([0x01] + [FILL] * (nb - 1))
    return _res(fr)


def do_read(h, st):
    n = int(st["n"])
    fr, words = _read(h, int(st["ra"]), n)
    extra = None
    ra = int(st["ra"])
    if n > 0 and any(((ra + j) % 256) == 0x41 for j in range(n)):
        extra = {"crc_log": h.crc_log()}                     # host's expected HIF_CRC (isa:10737)
    return _res(fr, {"words": words}, extra)


def do_rdboot(h, st):
    fr, words = _rdboot(h, int(st["a"]), int(st["n"]))
    return _res(fr, {"words": words})


def do_hifclr(h, st):
    # 04 M [xx] (isa:10441-10443); the optional byte shows 0xFF for an illegal M (isa:10183) - always clocked
    fr = h.send([0x04, int(st["m"]) & 0xFF, FILL])
    return _res(fr)


def do_reccfg(h, st):
    # 05 R0H R0L R1H R1L [xx] (isa:10452-10457); optional byte clocked so an illegal R1L shows (isa:10183)
    r0, r1 = int(st["r0"]), int(st["r1"])
    fr = h.send([0x05, (r0 >> 8) & 0xFF, r0 & 0xFF, (r1 >> 8) & 0xFF, r1 & 0xFF, FILL])
    return _res(fr)


def do_arm(h, st):
    # 06 [xx] (isa:10465-10467); byte 1 clocked to read F9 or 00
    return _res(h.send([0x06, FILL]))


def do_mark(h, st):
    # 07 TH TL [xx] (isa:10522-10524); optional byte clocked
    tag = int(st["tag"])
    return _res(h.send([0x07, (tag >> 8) & 0xFF, tag & 0xFF, FILL]))


def do_recclose(h, st):
    # 08 [xx] (isa:10536-10538)
    return _res(h.send([0x08, FILL]))


def _wprog_bytes(core, pc, words):
    out = [0x10 + (core & 0x0F), pc & 0xFF]            # 1n PC, then WH WL per word (isa:10304)
    for w in words:
        out += [(w >> 8) & 0xFF, w & 0xFF]
    return out


def do_wprog(h, st):
    fr = h.send(_wprog_bytes(int(st["core"]), int(st["pc"]), [int(w) for w in st["words"]]))
    return _res(fr)


def _wcfg_bytes(unit, a, words):
    out = [0x20 + (unit & 0x0F), a & 0xFF]             # 2u a, then WH WL per word (isa:10324)
    for w in words:
        out += [(w >> 8) & 0xFF, w & 0xFF]
    return out


def do_wcfg(h, st):
    fr = h.send(_wcfg_bytes(int(st["unit"]), int(st["a"]), [int(w) for w in st["words"]]))
    return _res(fr)


def do_ctrl(h, st):
    # 3u SUB [xx] (isa:10337-10339); optional byte clocked: 0x5A confirms, 0xFF = illegal (u, SUB) (isa:10354-10355)
    return _res(h.send([0x30 + (int(st["unit"]) & 0x0F), int(st["sub"]) & 0xFF, FILL]))


def do_wevt(h, st):
    # 40 SET CLR [xx] (isa:10360-10362)
    return _res(h.send([0x40, int(st["set"]) & 0xFF, int(st["clr"]) & 0xFF, FILL]))


def do_wreg(h, st):
    # 5u IDX DH DL [xx] (isa:10373-10375)
    v = int(st["value"])
    return _res(h.send([0x50 + (int(st["unit"]) & 0x0F), int(st["idx"]) & 0xFF, (v >> 8) & 0xFF, v & 0xFF, FILL]))


def do_xfer(h, st):
    """XFER (A.6.8, isa:10386-10437)."""
    tt, rr = int(st["tt"]), int(st["rr"])
    n_rx, n_tx = int(st["n_rx"]), int(st["n_tx"])
    tx = [int(w) & 0xFFFF for w in st.get("tx", [])]
    c = 0x80 | ((tt & 3) << 4) | ((rr & 3) << 2)        # 0b10ttrr00 (isa:10389)
    nbyte = ((n_rx & 0xF) << 4) | (n_tx & 0xF)          # N = {n_rx, n_tx} (isa:10390)
    f = _Frame(h)
    s = f.byte(c)
    cnt = f.byte(nbyte)                                 # CNT = {rx_avail, tx_free} (isa:10391, 10396-10397)
    if s in (0x00, 0xFF) or cnt == 0xFF:
        eff_rx = eff_tx = 0                             # stuck link or illegal command: nothing to clock
    else:
        eff_rx = min(n_rx, cnt >> 4)                    # isa:10400
        eff_tx = min(n_tx, cnt & 0xF)
    k = max(eff_rx, eff_tx)                             # the host must clock at least this many (isa:10412)
    rx = []
    for j in range(k):
        w = tx[j] if j < len(tx) else 0x0000            # words beyond n_tx are filler (isa:11035)
        r = f.word(w)
        if j < eff_rx:
            rx.append(r)                                # MISO words j >= eff_rx are 0x0000 (isa:10407)
    fr = f.end()
    return _res(fr, {"eff_rx": eff_rx, "eff_tx": eff_tx, "rx": rx})


def do_frame(h, st):
    data = list(bytes.fromhex(st["mosi"]))
    cut = st.get("cut")
    fr = h.send(data, None if cut is None else int(cut))
    return _res(fr)


def do_load(h, st):
    """Bring-up and load, A.13.1 steps 2-9 (isa:10903-10929)."""
    def stop(fr, why):
        out = _res(fr, data)
        out["why"] = why + ("; " + fr["why"] if fr.get("why") else "")
        return out

    data = {"crc_log": None, "hif_crc": None, "design_id": None, "fifo_depth": None, "pcw": None}
    # step 2: board reset (isa:10912-10913)
    h.bus.reset()
    h._reset_state()
    # step 3: poll NOP until S.BUSY = 0 (isa:10915)
    fr, ok = _nop_poll_until_not_busy(h)
    if not ok:
        if fr["result"] == "stuck":
            return stop(fr, "step 3: S stuck")
        out = {"result": "other", "pos": None, "data": data, "why": "step 3: S.BUSY still 1 after 16 NOP polls"}
        return out
    # step 4: NOP with 2 bytes returns ACK 0xFE; READ 0x38-0x3A (ID_H, ID_L, PARAM) (isa:10916-10917)
    fr = h.send([0x01, FILL])
    if fr["result"] != "accepted":
        return stop(fr, "step 4: link check NOP")
    fr, words = _read(h, 0x38, 3)
    if fr["result"] != "accepted":
        return stop(fr, "step 4: READ ID, PARAM")
    data["design_id"] = (words[0] << 16) | words[1]     # no expected ID given (SCENARIOS-min `load`)
    h.fifo_depth, h.pcw = words[2] & 0xF, (words[2] >> 4) & 0xF
    data["fifo_depth"], data["pcw"] = h.fifo_depth, h.pcw
    # step 5: HIFCLR 0x9F (isa:10918)
    fr = h.send([0x04, 0x9F, FILL])
    if fr["result"] != "accepted":
        return stop(fr, "step 5: HIFCLR 0x9F")
    # step 6: per core WPROG, WCFG records, then WREG values; then the chip unit's WCFG records (isa:10919-10921)
    for img in st.get("images", []):
        core = int(img["core"])
        fr = h.send(_wprog_bytes(core, int(img["pc"]), [int(w) for w in img["words"]]))
        if fr["result"] != "accepted":
            return stop(fr, "step 6: WPROG core %d" % core)
        for a, ws in img.get("cfg", []):
            fr = h.send(_wcfg_bytes(core, int(a), [int(w) for w in ws]))
            if fr["result"] != "accepted":
                return stop(fr, "step 6: WCFG core %d a %d" % (core, int(a)))
        for idx, val in img.get("regs", []):
            v = int(val)
            fr = h.send([0x50 + core, int(idx) & 0xFF, (v >> 8) & 0xFF, v & 0xFF, FILL])
            if fr["result"] != "accepted":
                return stop(fr, "step 6: WREG core %d idx %d" % (core, int(idx)))
    for a, ws in st.get("chip_cfg", []):
        fr = h.send(_wcfg_bytes(3, int(a), [int(w) for w in ws]))
        if fr["result"] != "accepted":
            return stop(fr, "step 6: WCFG chip a %d" % int(a))
    # step 7: verify HIF_CRC against the write log, CHIP_STAT.OP_REJ = 0, HIF_ERR = 0 (isa:10922-10923)
    data["crc_log"] = h.crc_log()
    fr, words = _read(h, 0x40, 2)                       # HIF_ERR, HIF_CRC
    if fr["result"] != "accepted":
        return stop(fr, "step 7: READ HIF_ERR, HIF_CRC")
    hif_err, data["hif_crc"] = words[0], words[1]
    fr, words = _read(h, 0x31, 1)                       # CHIP_STAT
    if fr["result"] != "accepted":
        return stop(fr, "step 7: READ CHIP_STAT")
    chip_stat = words[0]
    bad = []
    if data["hif_crc"] != data["crc_log"]:
        bad.append("HIF_CRC 0x%04x != write-log CRC 0x%04x" % (data["hif_crc"], data["crc_log"]))
    if chip_stat & 1:
        bad.append("CHIP_STAT.OP_REJ = 1")
    if hif_err:
        bad.append("HIF_ERR = 0x%04x" % hif_err)
    if bad:
        return {"result": "other", "pos": None, "data": data,
                "why": "step 7 verify failed, cores not started: " + "; ".join(bad)}
    release = bool(st.get("release_listen"))
    shadow = [int(c) for c in st.get("shadow", [])]
    # step 8: MODE <- SHADOW while HALTED (isa:10924); LISTEN released before START if requested (isa:10925-10927)
    for core in shadow:
        fr = h.send([0x30 + core, 0x06, FILL])
        if fr["result"] != "accepted":
            return stop(fr, "step 8: CTRL SHADOW core %d" % core)
    released = False
    if release and shadow:
        fr = h.send(_wcfg_bytes(3, 0x05, [0x0000]))     # WCFG chip 0x05 = 0x0000 (isa:10928-10929)
        if fr["result"] != "accepted":
            return stop(fr, "step 8: release LISTEN")
        released = True
    # step 9: CTRL START, then release LISTEN (isa:10928-10929)
    for core in [int(c) for c in st.get("start", [])]:
        fr = h.send([0x30 + core, 0x01, FILL])
        if fr["result"] != "accepted":
            return stop(fr, "step 9: CTRL START core %d" % core)
    if release and not released:
        fr = h.send(_wcfg_bytes(3, 0x05, [0x0000]))
        if fr["result"] != "accepted":
            return stop(fr, "step 9: release LISTEN")
    return {"result": "done", "pos": None, "data": data}


_DO = {
    "reset": do_reset, "wait": do_wait, "wait_not_busy": do_wait_not_busy, "wait_chain_empty": do_wait_chain_empty,
    "read_param": do_read_param, "read_boot_tape": do_read_boot_tape, "load": do_load, "nop": do_nop,
    "read": do_read, "rdboot": do_rdboot, "hifclr": do_hifclr, "reccfg": do_reccfg, "arm": do_arm,
    "mark": do_mark, "recclose": do_recclose, "wprog": do_wprog, "wcfg": do_wcfg, "ctrl": do_ctrl,
    "wevt": do_wevt, "wreg": do_wreg, "xfer": do_xfer, "frame": do_frame,
}


def run(scenario, link):
    """Run every step of one scenario once, in order (HOST-API-min section 2), and return the report."""
    h = _Host(link)
    steps = []
    for i, st in enumerate(scenario["steps"]):
        h.step_idx = i
        kind = st.get("do")
        fn = _DO.get(kind)
        if fn is None:
            steps.append({"step": i, "do": kind, "result": "other", "pos": None, "data": None,
                          "why": "unknown step kind"})
            continue
        note = h.when(st)
        r = fn(h, st)
        entry = {"step": i, "do": kind}
        entry.update(r)
        if note:
            entry["why"] = note + ("; " + entry["why"] if entry.get("why") else "")
        steps.append(entry)
    return {"frames": h.frames, "steps": steps}
