"""Trace-port deframer of the W6-C5 record bench (tape §10.2 L1277-1287 and §9.3 L1187-1188 at w6 9b856649; RD-38).

Input: uo_out per sim cycle (the pin log), W (1, 2, 4), k_trace (0-7), the pads of FRAME (one or more) and of each
TRACE[m] ({m: [pads]}), and the cycle window [start, end) in which that mapping is in effect.
A word starts in a cycle with FRAME = 1 while no word is on the pads; it lasts 16/W beats of 2^k cycles.
Checked in every cycle of the window, each failure an error with its cycle:
  - every FRAME pad shows the same value, every pad of one TRACE[m] shows the same value;
  - FRAME = 1 in exactly the cycles of beat 0;
  - inside a beat every TRACE line is constant;
  - outside words FRAME and every TRACE line are 0 (idle);
  - TRACE[m] with m >= W is 0 always (RD-38);
  - no word is cut by the end of the window; no pad is X.
Beat j gives word bits [15 - jW : 16 - (j+1)W], TRACE[W-1] the highest bit of the beat.
Output: words, the cycle of each word's first FRAME cycle, errors (the deframer keeps going after an error, at most
50 are listed)."""

MAX_ERR = 50


class Result:
    def __init__(self):
        self.words, self.cycles, self.errors = [], [], []

    def err(self, c, msg):
        if len(self.errors) < MAX_ERR:
            self.errors.append(f"cycle {c}: {msg}")


def deframe(uo, w, k, frame_pads, trace_pads, start=0, end=None):
    if w not in (1, 2, 4) or not 0 <= k <= 7:
        raise ValueError(f"W {w} k_trace {k}")
    end = len(uo) if end is None else end
    r = Result()
    beat = 1 << k
    length = (16 // w) * beat
    tp = sorted((int(m), list(p)) for m, p in trace_pads.items())
    in_word = False
    wstart = acc = bv = 0
    for c in range(start, end):
        u = uo[c]
        if u < 0:
            r.err(c, "uo_out is X/Z")
            continue
        fv = [(u >> p) & 1 for p in frame_pads]
        f = fv[0]
        if any(x != f for x in fv):
            r.err(c, f"FRAME pads differ: {fv}")
        tr = 0
        for m, pads in tp:
            vs = [(u >> p) & 1 for p in pads]
            if any(x != vs[0] for x in vs):
                r.err(c, f"the pads of TRACE[{m}] differ: {vs}")
            if vs[0]:
                if m >= w:
                    r.err(c, f"TRACE[{m}] = 1 at W = {w} (RD-38: lines m >= W are 0)")
                else:
                    tr |= 1 << m
        if not in_word:
            if f:
                in_word, wstart, acc = True, c, 0
            elif tr:
                r.err(c, f"TRACE 0x{tr:X} on the pads while no word is on them")
                continue
            else:
                continue
        off = c - wstart
        j = off >> k
        if f != (1 if j == 0 else 0):
            r.err(c, f"FRAME {f} in beat {j} of the word whose FRAME started in cycle {wstart}")
        if off & (beat - 1) == 0:
            bv = tr
            acc = (acc << w) | tr
        elif tr != bv:
            r.err(c, f"TRACE 0x{bv:X} changed to 0x{tr:X} inside beat {j} (word from cycle {wstart})")
        if off == length - 1:
            r.words.append(acc & 0xFFFF)
            r.cycles.append(wstart)
            in_word = False
    if in_word:
        r.err(end, f"the word whose FRAME started in cycle {wstart} is cut by the end of the window")
    return r
