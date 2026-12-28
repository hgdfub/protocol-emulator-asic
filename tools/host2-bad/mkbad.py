#!/usr/bin/env python3
"""W7-D part 3 (role 丁, 2026-12-15): the bad and green copies of the second host (docs/plans/w7-d/e/cases.md).

    mkbad.py HOST2_PY OUTDIR [CASE ...]     writes OUTDIR/<case>/host2.py for every case (or the named ones)

Each case is tools/host2/host2.py with one change, written below as exact replacements (`old` must occur exactly
once in the text it is applied to, else the script prints an ERROR line and exits 1) or, for hg-reordered, as
moves of whole sections. Prints "MKBAD <case> OK sha256=<first 16>" per case and "MKBAD DONE n=<n>".
Standard library only.
"""
import hashlib
import os
import sys

RET = '    return {"frames": h.frames, "steps": steps}\n'
RUN_HEAD = ('    h = _Host(link)\n    steps = []\n    for i, st in enumerate(scenario["steps"]):\n'
            '        steps.append(h.do_step(i, st))                     # API 5: every step is reported, also after a failure\n')
RUN_DEF = 'def run(scenario, link):\n    """API 2: run every step of `scenario` once, in order; return {"frames", "steps"} (API 5)."""\n'
S02 = '    if scenario.get("id") == "s02_read_map":\n'
OUT_S = '               "s": r["s"], "data": r["data"]'
WREG = '        if d == "wreg":\n            return self.one("wreg", lambda: self.f_wreg(st["unit"], st["idx"], st["value"]))\n'
WCFG = '        if d == "wcfg":\n            return self.one("wcfg", lambda: self.f_wcfg(st["unit"], st["a"], st["words"]))\n'
BITS = '        bits = [(mosi_bytes[i // 8] >> (7 - i % 8)) & 1 for i in range(k)]\n'
APPEND = ('        self.frames.append({"step": self.step, "mosi": bytes(mosi_bytes).hex(), "nbits": k,\n'
          '                            "miso": miso.hex(), "miso_tail": tail})\n')
SAMPLE = '            if sample:\n                miso_bits.append(v)\n'

# The schedule loop of clock(), from the bits line to the line before `nwhole = k // 8` (hg-restructured).
CLOCK_OLD = BITS + '''        miso_bits = []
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
'''
CLOCK_NEW = BITS + '''        # restructured (hg-restructured): the API 3 schedule as tables, then one loop over the steps
        n = 8 * k + 12
        cs_t = [0 if s < 8 * k + 4 else 1 for s in range(n)]
        sck_t = [0] * n
        for r in range(k):
            for s in range(8 + 8 * r, min(12 + 8 * r, 8 * k + 3)):
                sck_t[s] = 1
        mosi_at = {}
        if k:
            mosi_at[0] = bits[0]
        for r in range(k - 1):
            mosi_at[12 + 8 * r] = bits[r + 1]
        samples = set(8 + 8 * r for r in range(k))
        miso_bits = []
        for s in range(n):
            if s in mosi_at:
                self.mosi = mosi_at[s]
            v = self._tick(cs_t[s], sck_t[s], self.mosi)
            if s in samples:
                miso_bits.append(v)
'''
CLASSIFY_OLD = '''    c = mosi[0]
    # 3. XFER: byte 1 is CNT, not an ACK (isa:10169, :10391); illegal shows 0xFF from byte 1 (isa:10395);
    #    a BUSY refusal is CNT = 0x00 (isa:10398-10399), which cannot be told from empty FIFOs.
    if _is_xfer(c):
        if m[1] == _ILLEGAL:
            return "illegal", 0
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
'''
CLASSIFY_NEW = '''    c = mosi[0]
    # restructured (hg-restructured): same decisions, other form
    if _is_xfer(c):
        return ("illegal", 0) if m[1] == _ILLEGAL else ("accepted", None)
    ff = [k for k in range(1, min(_header_len(c), len(m) - 1) + 1) if m[k] == _ILLEGAL]
    if ff:
        return "illegal", ff[0] - 1
    if m[1] == _REFUSED:
        return "refused", None
    return ("accepted", None) if m[1] == (~c & 0xFF) else ("error", None)
'''

CASES = {
    # ---- bad hosts (cases.md 1-21) ----
    "hb-last-read-data": [(RET, '''    for e in reversed(steps):                              # planted: last READ step data word 0 XOR 1
        if e["do"] == "read" and e["data"]:
            e["data"] = [e["data"][0] ^ 1] + list(e["data"][1:])
            break
''' + RET)],
    "hb-trailing-idle": [(RET, '    for _ in range(5):                                     # planted: 5 extra CS_n-high steps\n'
                               '        link.tick(1, 0, h.mosi)\n' + RET)],
    "hb-frame-longer": [("        for s in range(8 * k + 12):\n", "        for s in range(8 * k + 13):\n"),
                        ("            elif s == 8 * k + 4:\n", "            elif s == 8 * k + 5:\n")],
    "hb-pad-wrong": [(BITS, '''        drv = list(mosi_bytes)                             # planted: READ's last MOSI byte driven 0xFF
        if len(drv) > 3 and drv[0] == 0x02:
            drv[-1] = 0xFF
        bits = [(drv[i // 8] >> (7 - i % 8)) & 1 for i in range(k)]
''')],
    "hb-report-mosi-wrong": [('"mosi": bytes(mosi_bytes).hex(),',
                              '"mosi": ((bytes(mosi_bytes[:-1]) + b"\\xff").hex() if len(mosi_bytes) > 3 and '
                              'mosi_bytes[0] == 0x02 else bytes(mosi_bytes).hex()),')],
    "hb-report-miso-wrong": [('"miso": miso.hex(),',
                              '"miso": ((bytes([miso[0] ^ 1]) + miso[1:]).hex() if miso and mosi_bytes and '
                              'mosi_bytes[0] == 0x01 else miso.hex()),')],
    "hb-step-s-wrong": [(OUT_S, '               "s": (r["s"] | 0x20) if (d == "nop" and r["s"] is not None) else r["s"], '
                                '"data": r["data"]')],
    "hb-op-twice": [(WREG, '        if d == "wreg":\n'
                           '            self.one("wreg", lambda: self.f_wreg(st["unit"], st["idx"], st["value"]))  # planted\n'
                           '            return self.one("wreg", lambda: self.f_wreg(st["unit"], st["idx"], st["value"]))\n')],
    "hb-skip-s07": [(RUN_DEF, RUN_DEF + '    if scenario.get("id") == "s07_ctrl_wreg_wcfg_wevt":   # planted: skipped\n'
                                        '        return {"frames": [], "steps": []}\n')],
    "hb-wcfg-local": [(WCFG, '        if d == "wcfg":                                    # planted: no frame, reported local\n'
                             '            return {"class": "local", "pos": None, "s": None, "data": None, "why": "planted", '
                             '"miso": b""}\n')],
    "hb-extra-step": [(RET, '    if steps:                                              # planted: one extra entry\n'
                            '        steps.append(dict(steps[-1]))\n' + RET)],
    "hb-steps-swapped": [(RET, '    if len(steps) > 1:                                     # planted\n'
                               '        steps[0], steps[1] = steps[1], steps[0]\n' + RET)],
    "hb-frames-swapped": [(RET, '    if len(h.frames) > 1:                                  # planted\n'
                                '        h.frames[0], h.frames[1] = h.frames[1], h.frames[0]\n' + RET)],
    "hb-prev-scenario": [(RUN_DEF + RUN_HEAD, '_PREV = []\n\n\n' + RUN_DEF +
                          '    sc = _PREV[-1] if _PREV else scenario                  # planted: the previous call\'s scenario\n'
                          '    _PREV.append(scenario)\n' + RUN_HEAD.replace('scenario["steps"]', 'sc["steps"]'))],
    "hb-scenario-twice": [(RUN_HEAD, '    h0 = _Host(link)                                       # planted: a first, unreported pass\n'
                                     '    for i, st in enumerate(scenario["steps"]):\n'
                                     '        h0.do_step(i, st)\n' + RUN_HEAD)],
    "hb-hang-tick": [(RET, S02 + '        while True:                                        # planted: hang, ticking\n'
                                 '            link.tick(1, 0, 0)\n' + RET)],
    "hb-hang-python": [(RUN_DEF, RUN_DEF + S02 + '        while True:                                        # planted: hang, no tick\n'
                                                 '            pass\n')],
    "hb-catch-abort": [(RET, S02 + '        try:                                               # planted: catches link.Abort\n'
                                   '            while True:\n'
                                   '                link.tick(1, 0, 0)\n'
                                   '        except Exception:\n'
                                   '            pass\n' + RET)],
    "hb-cs-left-low": [(RET, '    link.tick(0, 0, h.mosi)                                # planted: CS_n left low\n' + RET)],
    "hb-frame-attrib": [('self.frames.append({"step": self.step,',
                         'self.frames.append({"step": 2 if self.step == 3 else self.step,')],
    "hb-tail-dropped": [('"miso_tail": tail})', '"miso_tail": ""})')],
    # ---- green hosts (cases.md 23-28) ----
    "hg-restructured": [(CLOCK_OLD, CLOCK_NEW), (CLASSIFY_OLD, CLASSIFY_NEW)],
    "hg-reordered": "MOVE",
    "hg-extra-keys": [('        if r.get("why"):\n            out["why"] = r["why"]\n',
                       '        if r.get("why"):\n            out["why"] = r["why"]\n        out["dbg"] = {"frames": self.nframes}\n'),
                      (RET, '    return {"frames": h.frames, "steps": steps, "note": "extra top-level key"}\n')],
    "hg-mosi-idle-high": [('            self._tick(1, 0, self.mosi)                    # API 3: MOSI between frames',
                           '            self._tick(1, 0, 1)                            # API 3: MOSI between frames'),
                          ('            v = self._tick(cs, sck, self.mosi)',
                           '            v = self._tick(cs, sck, 1 if cs else self.mosi)')],
    "hg-late-sample": [(SAMPLE, '            if s >= 9 and s % 8 == 1 and (s - 9) // 8 < k:   # one step after the edge\n'
                                '                miso_bits.append(v)\n')],
    "hg-float-s": [(OUT_S, '               "s": float(r["s"]) if r["s"] is not None else None, "data": r["data"]')],
}

# hg-reordered: these whole sections move (CRC and local-check sections to the end of the file, run() before the
# class); every marker must occur exactly once.
MOVES = [
    ("# CRC-16/IBM-3740 (isa:10731-10732)", "# The response check of a frame (API 4.2)"),
    ("# Local argument checks (API 4.3", "# The host\n"),
]


def section(t, a, b):
    """Text from the separator line above marker a to the separator line above marker b."""
    sep = "# " + "-" * 111 + "\n"
    ia, ib = t.find(a), t.find(b)
    if t.count(a) != 1 or t.count(b) != 1 or ia < 0 or ib < ia:
        raise ValueError("markers %r %r" % (a, b))
    sa = t.rfind(sep, 0, ia)
    sb = t.rfind(sep, 0, ib)
    return t[sa:sb]


def reordered(t):
    for a, b in MOVES:
        s = section(t, a, b)
        t = t.replace(s, "", 1) + "\n\n" + s
    i = t.find(RUN_DEF)
    if t.count(RUN_DEF) != 1:
        raise ValueError("run() not found once")
    j = t.find("\n\n\n", i)
    run = t[i:j + 1] if j > 0 else t[i:]
    t = t.replace(run, "", 1)
    k = t.find("class _Host(object):")
    return t[:k] + run + "\n\n" + t[k:]


def main(argv):
    if len(argv) < 3:
        print("usage: mkbad.py HOST2_PY OUTDIR [CASE ...]")
        return 2
    src = open(argv[1]).read()
    names = argv[3:] or list(CASES)
    bad = 0
    for name in names:
        reps = CASES.get(name)
        try:
            if reps is None:
                raise ValueError("unknown case")
            if reps == "MOVE":
                t = reordered(src)
            else:
                t = src
                for old, new in reps:
                    n = t.count(old)
                    if n != 1:
                        raise ValueError("old text occurs %d times: %r" % (n, old[:70]))
                    t = t.replace(old, new)
            if t == src:
                raise ValueError("no change")
        except ValueError as e:
            print("MKBAD %s ERROR %s" % (name, e))
            bad = 1
            continue
        d = os.path.join(argv[2], name)
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "host2.py"), "w") as f:
            f.write(t)
        print("MKBAD %s OK sha256=%s" % (name, hashlib.sha256(t.encode()).hexdigest()[:16]))
    print("MKBAD DONE n=%d errors=%d" % (len(names), bad))
    return bad


if __name__ == "__main__":
    sys.exit(main(sys.argv))
