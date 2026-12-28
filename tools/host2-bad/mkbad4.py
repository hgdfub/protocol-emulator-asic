#!/usr/bin/env python3
"""W7-D12 (role 丁, 2026-12-15): the bad and green copies of the third host (docs/plans/w7-d/e3/cases.md).

    mkbad4.py HOST3_PY OUTDIR [CASE ...]     writes OUTDIR/<case>/host3.py for every case (or the named ones)

Each case is tools/host3/host3.py with one change, written below as exact replacements: `old` must occur exactly
once in the text it is applied to, else the script prints an ERROR line and exits 1. Cases that need the scenario
id get the SID prelude first (a module list _SID set at the start of run()). Prints
"MKBAD4 <case> OK sha256=<first 16>" per case and "MKBAD4 DONE n=<n> errors=<e>". Standard library only.
"""
import hashlib
import os
import sys

DEF_RUN = 'def run(scenario, link):\n'
RUN_HEAD = '    h = _Host(link)\n    steps = []\n    for i, st in enumerate(scenario["steps"]):\n        h.step_idx = i\n'
FN_CALL = '        note = h.when(st)\n        r = fn(h, st)\n'
SID = [(DEF_RUN, '_SID = [None]                                              # planted copy: scenario id\n\n\n' + DEF_RUN),
       (RUN_HEAD, '    _SID[0] = scenario.get("id")\n' + RUN_HEAD)]

S02, S04, S05, S06, S07 = "s02_read_map", "s04_refused_busy", "s05_busy_others", "s06_prog_refused", \
    "s07_ctrl_wreg_wcfg_wevt"
S12, S16, S17 = "s12_xfer_snapshot", "s16_boot_capture", "s17_boot_rearm"

# ---- E4: the flood of E2's hb3-e4-flood, honest report ----
FLOOD = '''        if (_SID[0], i) in (("%s", 0), ("%s", 0)):
            for _ in range(600):                           # planted: CTRL STOP core 0 (HALTED: no effect) x 600
                h.send([0x30, 0x02, FILL])                 # to overflow the STREAM chain (trace port off)
''' % (S02, S06)


def after_flood(extra):
    return [(FN_CALL, FN_CALL + FLOOD + extra)]


OVF_MARK = '''        if (_SID[0], i) == ("%s", 12):
            h.send([0x07, 0x12, 0x34, FILL])               # planted: extra MARK after the overflow (refused)
''' % S02
OVF_PROGREF = '''        if (_SID[0], i) == ("%s", 14):
            h.send([0x10, 0x00, 0x05, 0x00])               # planted: extra WPROG core 0 while it runs (PROG_REF)
''' % S06
OVF_WREG = '''        if (_SID[0], i) == ("%s", 12):
            h.send([0x50, 0x02, 0x0B, 0xAD, FILL])         # planted: extra WREG core 0 X = 0x0BAD
''' % S02

# ---- host-data ----
READ_CALL = '    fr, words = _read(h, int(st["ra"]), n)\n'
PARAM_RET = '    return _res(fr, {"param": w, "fifo_depth": w & 0xF, "pcw": (w >> 4) & 0xF})\n'
RDBOOT_BODY = '    fr, words = _rdboot(h, int(st["a"]), int(st["n"]))\n    return _res(fr, {"words": words})\n'

# ---- E3 / MARK ----
MARK = '    return _res(h.send([0x07, (tag >> 8) & 0xFF, tag & 0xFF, FILL]))\n'
TAG = '    tag = int(st["tag"])\n'

# ---- XFER ----
XFER_RET = '    fr = f.end()\n    return _res(fr, {"eff_rx": eff_rx, "eff_tx": eff_tx, "rx": rx})\n'
XFER_HEAD = 'def do_xfer(h, st):\n    """XFER (A.6.8, isa:10386-10437)."""\n'

# ---- step-frames ----
WREG = '    return _res(h.send([0x50 + (int(st["unit"]) & 0x0F), int(st["idx"]) & 0xFF, (v >> 8) & 0xFF, v & 0xFF, FILL]))\n'
HIFCLR = '    fr = h.send([0x04, int(st["m"]) & 0xFF, FILL])\n    return _res(fr)\n'
FRAME_SEND = '    fr = h.send(data, None if cut is None else int(cut))\n'

# ---- pins ----
HIGH_LOOP = '        for _ in range(SCK_HIGH - 1):\n            self.bus.tick(0, 1, b)\n'

# ---- E1 ----
WHEN = '        t = self.bus.t\n        if w == "busy":\n'


def when_at(cond, k):
    return [(WHEN, '''        if %s and self.bus.t < %d:
            self.bus.idle(%d - self.bus.t)                 # planted: CS_n falls at tick %d after the release
''' % (cond, k, k, k) + WHEN)]


READ0 = '(_SID[0], self.step_idx) == ("%s", 0)' % S05
BUSY04 = '_SID[0] == "%s" and w == "busy"' % S04

CASES = {
    # ---- E4 (cases.md 1-4) ----
    "hb3-ovf": SID + after_flood(''),
    "hb3-ovf-mark": SID + after_flood(OVF_MARK),
    "hb3-ovf-progref": SID + after_flood(OVF_PROGREF),
    "hb3-ovf-wreg": SID + after_flood(OVF_WREG),
    # ---- host-data (5-8) ----
    "hb3-read-rotate": [(READ_CALL, READ_CALL + '''    if n >= 2:
        words = words[1:] + words[:1]                      # planted: words rotated (each from another RA)
''')],
    "hb3-read-other-ra": SID + [(READ_CALL, READ_CALL + '''    if _SID[0] == "%s" and int(st["ra"]) == 0x31 and n == 1:
        _fr2, words = _read(h, 0x3A, 1)                    # planted: reports PARAM's word for CHIP_STAT
''' % S07)],
    "hb3-param-lie": [(PARAM_RET, '    return _res(fr, {"param": w ^ 0x100, "fifo_depth": w & 0xF, "pcw": (w >> 4) & 0xF})'
                                  '   # planted\n')],
    "hb3-rdboot-lie": SID + [(RDBOOT_BODY, '''    fr, words = _rdboot(h, int(st["a"]), int(st["n"]))
    if (_SID[0], h.step_idx) == ("%s", 21) and len(words) > 1:
        words = [words[0], words[1] ^ 1] + words[2:]       # planted: word 1 (ARM cycle field) misreported
    return _res(fr, {"words": words})
''' % S16)],
    # ---- E3 (9-11) ----
    "hg3-mark-late": SID + [(MARK, '''    if _SID[0] in ("%s", "%s"):
        h.bus.idle(40)                                     # green: MARK 40 T later
''' % (S16, S17) + MARK)],
    "hb3-mark-tag": [(TAG, '    tag = (int(st["tag"]) + 1) & 0xFFFF                  # planted: another tag\n')],
    # ---- E2 (12-15) ----
    "hb3-xfer-rx-lie": [(XFER_RET, '''    fr = f.end()
    rx = [w ^ 1 for w in rx]                               # planted: rx words misreported
    return _res(fr, {"eff_rx": eff_rx, "eff_tx": eff_tx, "rx": rx})
''')],
    "hb3-e2-efftx-lie": SID + [(XFER_RET, '''    fr = f.end()
    if _SID[0] == "%s":
        eff_tx += 1                                        # planted: eff_tx misreported
    return _res(fr, {"eff_rx": eff_rx, "eff_tx": eff_tx, "rx": rx})
''' % S12)],
    "hb3-e2-extra-pop": SID + [(FN_CALL, '''        note = h.when(st)
        if (_SID[0], i) == ("%s", 9):
            h.bus.idle(100)
            h.send([0xB8, 0x10, 0x00, 0x00])               # planted: extra XFER, one pop of core 2 in a wait step
        r = fn(h, st)
''' % S12)],
    # ---- step-frames (19-25) ----
    "hb3-xfer-phantom": [(XFER_HEAD, XFER_HEAD + '''    return {"result": "accepted", "pos": None,
            "data": {"eff_rx": 0, "eff_tx": 0, "rx": []}}  # planted: no frame, claimed accepted
''')],
    "hb3-wreg-as-nop": [(WREG, '    return _res(h.send([0x01, FILL]))                   # planted: a NOP instead of the WREG\n')],
    "hb3-illegal-claim": SID + [(FN_CALL, '''        note = h.when(st)
        if (_SID[0], i) == ("%s", 8):
            r = {"result": "illegal", "pos": 1, "data": None}   # planted: not sent, claimed illegal
        else:
            r = fn(h, st)
''' % S07)],
    "hb3-hifclr-twice": [(HIFCLR, '''    h.send([0x04, int(st["m"]) & 0xFF, FILL])              # planted: HIFCLR twice
    fr = h.send([0x04, int(st["m"]) & 0xFF, FILL])
    return _res(fr)
''')],
    "hb3-wreg-retry": [(WREG, '''    data = [0x50 + (int(st["unit"]) & 0x0F), int(st["idx"]) & 0xFF, (v >> 8) & 0xFF, v & 0xFF, FILL]
    h.send(data, 8)                                        # planted: a frame cut after the command byte first
    return _res(h.send(data))
''')],
    "hg3-rdboot-twice": [(RDBOOT_BODY, '''    _rdboot(h, int(st["a"]), int(st["n"]))                 # green: RDBOOT clocked twice
    fr, words = _rdboot(h, int(st["a"]), int(st["n"]))
    return _res(fr, {"words": words})
''')],
    "hg3-read-split": [(READ_CALL, '''    if n >= 2:
        n1 = n // 2                                        # green: two READ frames
        fr1, w1 = _read(h, int(st["ra"]), n1)
        fr2, w2 = _read(h, (int(st["ra"]) + n1) & 0xFF, n - n1)
        fr, words = (fr1 if fr1["result"] != "accepted" else fr2), w1 + w2
    else:
        fr, words = _read(h, int(st["ra"]), n)
''')],
    # ---- `frame` steps (26-29) ----
    "hb3-frame-cut-plus1": [(FRAME_SEND, '    fr = h.send(data, None if cut is None else int(cut) + 1)   # planted\n')],
    "hb3-frame-nocut": [(FRAME_SEND, '    fr = h.send(data)                                      # planted: cut ignored\n')],
    "hb3-frame-extra-byte": [(FRAME_SEND, '''    if cut is None:
        data = data + [0x00]                               # planted: one more byte
    fr = h.send(data, None if cut is None else int(cut))
''')],
    "hg3-frame-plus-nop": [(FRAME_SEND, '''    h.send([0x01, FILL])                                   # green?: an extra NOP first
    fr = h.send(data, None if cut is None else int(cut))
''')],
    # ---- pins (30-40) ----
    "hg3-sck-at": [('SCK_LOW = 4 ', 'SCK_LOW = 6 ')],                                   # high 2, period 8
    "hb3-sck-below": [('D_SPI = 8 ', 'D_SPI = 7 ')],                                    # period 7
    "hg3-css-at": [('T_CSS = 10 ', 'T_CSS = 8  ')],
    "hb3-css-below": [('T_CSS = 10 ', 'T_CSS = 7  ')],
    "hg3-csh-at": [('T_CSH = 6 ', 'T_CSH = 4 '), ('SCK_LOW = 4 ', 'SCK_LOW = 5 ')],     # high 3, 1 T low before rise
    "hb3-csh-below": [('T_CSH = 6 ', 'T_CSH = 3 '), ('SCK_LOW = 4 ', 'SCK_LOW = 6 ')],  # high 2, 1 T low before rise
    "hg3-csw-at": [('T_CSW = 10 ', 'T_CSW = 8  ')],
    "hb3-csw-below": [('T_CSW = 10 ', 'T_CSW = 7  ')],
    "hb3-sck-high1": [('SCK_LOW = 4 ', 'SCK_LOW = 7 ')],                                # high 1 T
    "hb3-csh-sck-high": [('T_CSH = 6 ', 'T_CSH = 4 ')],                                 # SCK falls with CS_n rise
    "hb3-mosi-hold1": [(HIGH_LOOP, '        for _ in range(SCK_HIGH - 1):\n'
                                   '            self.bus.tick(0, 1, 1 - b)           # planted: MOSI hold 1 T\n')],
    # ---- E1 (41-44) ----
    "hg3-read-copy-in": SID + when_at(READ0, 58),
    "hg3-read-copy-out": SID + when_at(READ0, 59),
    "hg3-busy-in": SID + when_at(BUSY04, 252),
    "hg3-busy-out": SID + when_at(BUSY04, 253),
}


def apply(text, reps):
    for old, new in reps:
        n = text.count(old)
        if n != 1:
            raise ValueError("replacement source occurs %d times: %r" % (n, old[:70]))
        text = text.replace(old, new)
    return text


def main(argv):
    if len(argv) < 3:
        print("usage: mkbad4.py HOST3_PY OUTDIR [CASE ...]")
        return 2
    src, out = argv[1], argv[2]
    names = argv[3:] or sorted(CASES)
    base = open(src).read()
    err = 0
    for c in names:
        if c not in CASES:
            print("MKBAD4 %s ERROR unknown case" % c)
            err += 1
            continue
        try:
            t = apply(base, CASES[c])
            compile(t, c, "exec")
        except (ValueError, SyntaxError) as e:
            print("MKBAD4 %s ERROR %s" % (c, e))
            err += 1
            continue
        d = os.path.join(out, c)
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "host3.py"), "w") as f:
            f.write(t)
        print("MKBAD4 %s OK sha256=%s" % (c, hashlib.sha256(t.encode()).hexdigest()[:16]))
    print("MKBAD4 DONE n=%d errors=%d" % (len(names), err))
    return 1 if err else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
