"""Tape decoder of the W6-C5 record bench, written from docs/specs/tape.md at w6 9b856649 (§4.3-§4.4 L491-535,
§5 L549-724 incl. the canonical rules C1-C9 L681-699 and the decoding outline §5.9 L701-723, §6.1 L750-790), STREAM
and BOOT. Independent of tools/ditto (tape.ml) and test/rtl/recorder. A non-canonical word sequence raises TapeError
with the index of the offending record's first word.

decode(words, p_boot=None) -> [Tape]; a BOOT tape needs p_boot (the P_BOOT of the REC_CFG0 in its container, C5).
Tape: kind 'STREAM' | 'BOOT', start (word index), design_id (STREAM), cnt0 (BOOT: CNT(b)), pair0 (ARM payload),
hist (M(b-2), M(b-1)), pins [(c, M)] (c relative to the origin, first entry (0, M(origin))), ops [(c, (t, a, d))],
marks [(c, tag)], pairs [(c, payload)], cps [(c, p_this, p_next, seq, misr)], forced (MISR of the forced
checkpoint), e, reason, overflow (c_o or None), truncated (no TAPE_END), partial (words of an incomplete last
record), recs [(word index, cycle or None, record name)]."""
import bisect

M32 = 0xFFFFFFFF


class TapeError(Exception):
    def __init__(self, index, msg):
        super().__init__(f"word {index}: {msg}")
        self.index = index


class Tape:
    def __init__(self, kind, start):
        self.kind, self.start = kind, start
        self.design_id = self.cnt0 = None
        self.pair0 = 0
        self.hist = None
        self.pins, self.ops, self.marks, self.pairs, self.cps, self.recs = [], [], [], [], [], []
        self.forced = self.e = self.reason = self.overflow = None
        self.truncated = False
        self.partial = 0
        self.end = None
        self._pc = []

    def cnt(self, c):
        return (c if self.kind == "STREAM" else self.cnt0 + c) & M32


def _pair_ok(p):
    pen, z, a, b = (p >> 9) & 1, (p >> 8) & 1, (p >> 4) & 15, p & 15
    if z:
        return False
    if pen == 0:
        return a == 0 and b == 0
    return a != b and a <= 12 and b <= 12


def _cp_due(t, j, c, next_cp, kind):
    """C5: once the next scheduled cycle is known, a timed record beyond it before its CHECKPOINT is illegal."""
    if c > next_cp:
        raise TapeError(j, f"{kind} in cycle {c} beyond the scheduled checkpoint of cycle {next_cp} (C5)")


def m_at(t, c):
    if c < 0:
        if t.hist is None or c < -2:
            raise ValueError(f"M({c}) is not on the tape")
        return t.hist[c + 2]
    if not t._pc:
        t._pc = [x for x, _ in t.pins]
    i = bisect.bisect_right(t._pc, c) - 1
    if i < 0:
        raise ValueError(f"M({c}) before the origin")
    return t.pins[i][1]


def decode(words, p_boot=None):
    tapes, i, n = [], 0, len(words)
    while i < n:
        t, i = _one(words, i, p_boot)
        tapes.append(t)
    return tapes


def _need(words, i, k, t):
    """True if words[i:i+k] exist; else the tape is truncated inside a record."""
    if i + k <= len(words):
        return True
    t.truncated = True
    t.partial = len(words) - i
    return False


def _one(words, i, p_boot):
    n = len(words)
    w0 = words[i]
    for x in words[i:i + 1]:
        if not 0 <= x <= 0xFFFF:
            raise TapeError(i, f"not a 16-bit word: {x}")
    if w0 == 0xE001:
        t = Tape("STREAM", i)
        if not _need(words, i, 5, t):
            return t, n
        t.design_id = (words[i + 1] << 16) | words[i + 2]
        if words[i + 3] >> 13 != 0b100 or words[i + 4] != 0:
            raise TapeError(i + 3, "RESET is not followed by LONG_PIN(M(R), interval 0) (C1, §5.7)")
        m = words[i + 3] & 0x1FFF
        if m != 0:
            raise TapeError(i + 3, f"M(R) = 0x{m:X}: the synchronizers are reset, M(R) is 0 (§5.7)")
        t.pins.append((0, m))
        t.recs.append((i, 0, "RESET"))
        pair = 0
        p_this = 12
        next_cp = 1 << 12
        j = i + 5
    elif w0 >> 10 == 0b111001:
        t = Tape("BOOT", i)
        if p_boot is None:
            raise TapeError(i, "a BOOT tape needs P_BOOT from its container (C5, §13.1)")
        if not 8 <= p_boot <= 15:
            raise TapeError(i, f"P_BOOT {p_boot} outside 8-15")
        pair = w0 & 0x3FF
        if not _pair_ok(pair):
            raise TapeError(i, f"ARM pair setting 0x{pair:03X} (C2, §5.7)")
        t.pair0 = pair
        if not _need(words, i, 9, t):
            return t, n
        t.cnt0 = (words[i + 1] << 16) | words[i + 2]
        hm = []
        for q in range(3):
            a = i + 3 + 2 * q
            if words[a] >> 13 != 0b100 or words[a + 1] != 0:
                raise TapeError(a, "ARM is not followed by 3 LONG_PIN with interval 0 (C1, §5.7)")
            hm.append(words[a] & 0x1FFF)
        t.hist = (hm[0], hm[1])
        t.pins.append((0, hm[2]))
        m = hm[2]
        t.recs.append((i, 0, "ARM"))
        p_this = p_boot
        P = 1 << p_boot
        next_cp = 5 + ((-(t.cnt0 + 5)) % P)
        j = i + 9
    else:
        raise TapeError(i, f"0x{w0:04X}: a tape starts with RESET (0xE001, TAPE_FORMAT 1) or ARM (C1)")

    last, last_kind = 0, "origin"          # cycle and kind of the previous timed record
    last_host = None
    cyc_has_cp = False
    pend_forced = None
    while j < n:
        w = words[j]
        pre = w >> 13
        if pend_forced is not None and not (pre == 0b111 and (w >> 10) & 7 == 0b100):
            raise TapeError(j, "a forced CHECKPOINT is not followed directly by TAPE_END (C6)")
        if w >> 15 == 0:                                                     # SHORT_PIN
            code, iv = (w >> 11) & 15, w & 0x7FF
            if code >= 14:
                raise TapeError(j, f"SHORT_PIN code {code} (C2)")
            if iv == 0:
                raise TapeError(j, "SHORT_PIN interval 0 (C2)")
            if code == 13:
                if not (pair >> 9) & 1:
                    raise TapeError(j, "SHORT_PIN code 13 while no pair is configured (C2)")
                delta = (1 << ((pair >> 4) & 15)) | (1 << (pair & 15))
            else:
                delta = 1 << code
            c = last + iv
            _cp_due(t, j, c, next_cp, "SHORT_PIN")
            m ^= delta
            t.pins.append((c, m))
            t.recs.append((j, c, "SHORT_PIN"))
            last, last_kind, cyc_has_cp = c, "pin", False
            j += 1
            continue
        if pre == 0b100:                                                     # LONG_PIN
            if not _need(words, j, 2, t):
                break
            v, iv = w & 0x1FFF, words[j + 1]
            if iv == 0:
                raise TapeError(j, "LONG_PIN interval 0 outside RESET/ARM (C4)")
            delta = v ^ m
            if delta == 0:
                raise TapeError(j, "LONG_PIN with no change (C3)")
            if iv <= 2047:
                if bin(delta).count("1") == 1:
                    raise TapeError(j, "LONG_PIN where SHORT_PIN applies (C3, §5.4 rule 1)")
                if (pair >> 9) & 1 and delta == (1 << ((pair >> 4) & 15)) | (1 << (pair & 15)):
                    raise TapeError(j, "LONG_PIN where SHORT_PIN 13 applies (C3, §5.4 rule 2)")
            c = last + iv
            _cp_due(t, j, c, next_cp, "LONG_PIN")
            m = v
            t.pins.append((c, m))
            t.recs.append((j, c, "LONG_PIN"))
            last, last_kind, cyc_has_cp = c, "pin", False
            j += 2
            continue
        if pre == 0b101 or (pre == 0b111 and (w >> 10) & 7 in (0b010, 0b101)):    # host records
            sub = (w >> 10) & 7
            k = 2 if (pre == 0b111 and sub == 0b101) else 3
            if not _need(words, j, k, t):
                break
            iv = words[j + k - 1]
            if iv == 0 and last_kind != "pin":
                raise TapeError(j, "host record with interval 0 not directly after a pin record (C4)")
            c = last + iv
            if last_host is not None and c - last_host < 4:
                raise TapeError(j, f"host record {c - last_host} cycles after the previous one (C4, L1)")
            _cp_due(t, j, c, next_cp, "host record")
            if pre == 0b101:
                t.ops.append((c, ((w >> 10) & 7, w & 0x3FF, words[j + 1])))
                name = "HOST_OP"
            elif sub == 0b010:
                if w & 0x3FF:
                    raise TapeError(j, "MARK payload not 0 (C2)")
                t.marks.append((c, words[j + 1]))
                name = "MARK"
            else:
                p = w & 0x3FF
                if not _pair_ok(p):
                    raise TapeError(j, f"PAIR setting 0x{p:03X} (C2, §5.7)")
                if p == pair:
                    raise TapeError(j, "PAIR does not change the pair setting (C9)")
                pair = p
                t.pairs.append((c, p))
                name = "PAIR"
            t.recs.append((j, c, name))
            last, last_kind, last_host, cyc_has_cp = c, "host", c, False
            j += k
            continue
        if pre == 0b110:                                                     # CHECKPOINT
            if not _need(words, j, 3, t):
                break
            misr = (words[j + 1] << 16) | words[j + 2]
            if (w >> 12) & 1:
                if w & 0xFFF:
                    raise TapeError(j, "forced CHECKPOINT payload not 0 (C2)")
                pend_forced = misr
                t.recs.append((j, None, "FORCED_CP"))
                j += 3
                continue
            pt, pn, seq = ((w >> 9) & 7) + 8, ((w >> 6) & 7) + 8, w & 63
            c = next_cp
            if c < last or (c == last and last_kind == "cp"):
                raise TapeError(j, f"scheduled CHECKPOINT of cycle {c} after a timed record of cycle {last} (C5)")
            if pt != p_this:
                raise TapeError(j, f"CHECKPOINT P_this {pt}, the schedule's exponent is {p_this} (C5)")
            want = (t.cnt(c) >> pt) & 63
            if seq != want:
                raise TapeError(j, f"CHECKPOINT sequence {seq}, CNT({c}) gives {want} (C5)")
            t.cps.append((c, pt, pn, seq, misr))
            t.recs.append((j, c, "CHECKPOINT"))
            P = 1 << pn
            next_cp = c + (P - (t.cnt(c) % P))
            p_this = pn
            last, last_kind, cyc_has_cp = c, "cp", True
            j += 3
            continue
        sub = (w >> 10) & 7                                                  # CONTROL (other)
        if sub in (0b110, 0b111):
            raise TapeError(j, f"reserved CONTROL subtype {sub:03b} (C2)")
        if sub in (0b000, 0b001):
            raise TapeError(j, "an origin record inside a tape (C7: only after TAPE_END)")
        if sub == 0b011:                                                     # OVERFLOW
            if not _need(words, j, 2, t):
                break
            if w & 0x3FF:
                raise TapeError(j, "OVERFLOW payload not 0 (C2)")
            iv = words[j + 1]
            if iv == 0:
                raise TapeError(j, "OVERFLOW interval 0")
            c = last + iv
            if c > next_cp:
                raise TapeError(j, f"OVERFLOW in cycle {c} beyond the scheduled checkpoint of cycle {next_cp} (C5)")
            t.overflow = c
            t.recs.append((j, c, "OVERFLOW"))
            last, last_kind = c, "overflow"
            j += 2
            if j < n and words[j] >> 12 != 0xD:
                raise TapeError(j, "OVERFLOW not followed directly by a forced CHECKPOINT (C6)")
            continue
        # TAPE_END
        if not _need(words, j, 2, t):
            break
        if w & 0x3FC:
            raise TapeError(j, "TAPE_END payload bits [9:2] not 0 (C2)")
        reason = w & 3
        if reason > 1:
            raise TapeError(j, f"TAPE_END reason {reason} (C2)")
        if pend_forced is None:
            raise TapeError(j, "TAPE_END not preceded directly by a forced CHECKPOINT (C6)")
        iv = words[j + 1]
        if t.overflow is not None:
            if reason != 1 or iv != 0:
                raise TapeError(j, "after OVERFLOW: TAPE_END needs reason 01 and interval 0 (C6)")
        elif reason != 0 or iv == 0:
            raise TapeError(j, f"TAPE_END reason {reason} interval {iv} without OVERFLOW")
        e = last + iv
        if e > next_cp:
            raise TapeError(j, f"TAPE_END in cycle {e}: the scheduled checkpoint of cycle {next_cp} is missing (C5)")
        t.e, t.reason, t.forced = e, reason, pend_forced
        t.recs.append((j, e, "TAPE_END"))
        t.end = j + 2
        j += 2
        if j < n and words[j] != 0xE001 and words[j] >> 10 != 0b111001:
            raise TapeError(j, "a record after TAPE_END that is not a new origin record (C7)")
        return t, j
    if t.e is None:
        t.truncated = True
    return t, n
