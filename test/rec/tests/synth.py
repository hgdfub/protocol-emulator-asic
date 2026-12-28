"""Synthetic inputs for the offline tests of test/rec (W6-C5, role 乙). Written from the spec text, separately from the
modules under test: the trace serializer of tape §9.3 L1187-1188 and §10.2 L1279-1283 (beat j of a word taken in t
occupies t+1+j*2^k .. t+(j+1)*2^k, FRAME = 1 in beat 0 only, beat j carries word bits [15-jW : 16-(j+1)W] with
TRACE[W-1] the higher bit, idle TRACE = FRAME = 0), a BOOT tape builder (tape §5.5-§5.7, §6.1, §8.5) and the isa A.2.2
pin schedule of an SPI frame (D_spi 8, SCK high 4, t_CSS 8, CS_n up 5 cycles after the last rise, t_CSW 8)."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, os.path.join(REPO, "tools", "ditto"))
import encode as enc  # noqa: E402  (tools/ditto/encode.py: record layouts and MISR, used to BUILD test inputs)


def serialize(takes, w, k, frame_pads, trace_pads, n_cycles):
    """takes: list of (t, word); returns uo_out per cycle (bits 0-6). trace_pads: {m: [pads]}."""
    L = 1 << k
    nb = 16 // w
    uo = [0] * n_cycles
    for t, word in takes:
        for j in range(nb):
            for c in range(t + 1 + j * L, t + (j + 1) * L + 1):
                if c >= n_cycles:
                    continue
                v = uo[c]
                if j == 0:
                    for p in frame_pads:
                        v |= 1 << p
                for m, pads in trace_pads.items():
                    if m < w and (word >> (16 - (j + 1) * w + m)) & 1:
                        for p in pads:
                            v |= 1 << p
                uo[c] = v
    return uo


def back_to_back(words, w, k, first_take=10, gap_after=None):
    """take cycles for words sent back to back (a take in the last cycle of the previous word's last beat);
    gap_after: {index: extra idle cycles after that word}."""
    L = (16 // w) << k
    out, t = [], first_take
    for i, x in enumerate(words):
        out.append((t, x))
        t += L + (gap_after or {}).get(i, 0)
    return out


def boot_tape(cnt0, hist, recs, p_boot, close, pair=None, n_cycles=None, q=None):
    """A BOOT tape by tape §5.7 (ARM + 3 LONG_PIN), §6.1 (no scheduled checkpoint in b..b+4; then every cycle with
    CNT = 0 mod 2^P_BOOT), §6.3 (MISR from 0 in b), §8.3 (RECCLOSE in e = close). hist = (M(b-2), M(b-1), M(b));
    recs: {cycle: [('pin', M), ('op', (t, a, d))]} relative to b (pin first); q: Q per cycle (default 0)."""
    w = [enc.control(1, enc.pair_payload(pair)), (cnt0 >> 16) & 0xFFFF, cnt0 & 0xFFFF]
    for m in hist:
        w += enc.long_pin(m, 0)
    misr, last, m_prev = 0, 0, hist[2]
    for c in range(close):
        qc = q[c] if q else 0
        m_next = enc.misr_step(misr, qc)
        if c > 0:
            pin_here = False
            for kind, x in recs.get(c, []):
                if kind == "pin":
                    w += enc.pin_record(x ^ m_prev, x, c - last, None)
                    m_prev = x
                    pin_here = True
                else:
                    t, a, d = x
                    w += enc.host_op(t, a, d, 0 if pin_here else c - last)
                last = c
            cnt = (cnt0 + c) & 0xFFFFFFFF
            if c > 4 and cnt % (1 << p_boot) == 0:
                w += enc.checkpoint(p_boot, p_boot, (cnt >> p_boot) & 63, m_next)
                last = c
        misr = m_next
    w += enc.forced_checkpoint(misr) + enc.tape_end_record(0, close - last)
    return w


def spi_schedule(nbits):
    d, hi, css, csh, csw = 8, 4, 8, 4, 8
    rises = [css + r * d for r in range(nbits)]
    cs_up = rises[-1] + max(csh, hi + 1) if nbits else css
    return rises, cs_up, cs_up + csw


def spi_pins(byte_list, miso_bytes=None):
    """ui_in[7:5] per cycle of one frame (SCK bit 7, CS_n bit 6, MOSI bit 5) and the uo_out[7] (MISO) per cycle that
    makes the driver read miso_bytes (the MISO bit is held from 4 cycles before each rise)."""
    nbits = 8 * len(byte_list)
    rises, cs_up, n = spi_schedule(nbits)
    bits = [(byte_list[r // 8] >> (7 - r % 8)) & 1 for r in range(nbits)]
    mbits = [((miso_bytes[r // 8] >> (7 - r % 8)) & 1) if miso_bytes else 0 for r in range(nbits)]
    ui, miso = [], []
    for x in range(n):
        cs = 0 if x < cs_up else 1
        sck = 1 if any(r <= x < r + 4 for r in rises) else 0
        idx = 0
        for q, r in enumerate(rises):
            if r - 4 <= x:
                idx = q
        mo = bits[idx] if (nbits and x < cs_up) else 0
        mi = 0
        for q, r in enumerate(rises):
            if r - 4 <= x <= r:
                mi = mbits[q]
        ui.append((sck << 7) | (cs << 6) | (mo << 5))
        miso.append(mi)
    return ui, miso
