#!/usr/bin/env python3
"""W7-D14 (role 丁, 2026-12-16): the bad and green copies of the third host (docs/plans/w7-d/e4/cases.md).

    mkbad5.py HOST3_PY OUTDIR [CASE ...]     writes OUTDIR/<case>/host3.py for every case (or the named ones)

Each case is tools/host3/host3.py with one change, written below as exact replacements: `old` must occur exactly
once in the text it is applied to, else the script prints an ERROR line and exits 1. Cases that need the scenario
id get the SID prelude first (a module list _SID set at the start of run()), as in mkbad4.py. Prints
"MKBAD5 <case> OK sha256=<first 16>" per case and "MKBAD5 DONE n=<n> errors=<e>". Standard library only.
"""
import hashlib
import os
import sys

DEF_RUN = 'def run(scenario, link):\n'
RUN_HEAD = '    h = _Host(link)\n    steps = []\n    for i, st in enumerate(scenario["steps"]):\n        h.step_idx = i\n'
FN_CALL = '        note = h.when(st)\n        r = fn(h, st)\n'
SID = [(DEF_RUN, '_SID = [None]                                              # planted copy: scenario id\n\n\n' + DEF_RUN),
       (RUN_HEAD, '    _SID[0] = scenario.get("id")\n' + RUN_HEAD)]

S01, S04, S05, S06, S07, S08 = "s01_status_busy", "s04_refused_busy", "s05_busy_others", "s06_prog_refused", \
    "s07_ctrl_wreg_wcfg_wevt", "s08_crc"
S10, S11, S12, S14, S16 = "s10_xfer_halted", "s11_xfer_echo", "s12_xfer_snapshot", "s14_reccfg", "s16_boot_capture"


def at(sid, k):
    return '(_SID[0], h.step_idx) == ("%s", %d)' % (sid, k)


# ---- E1 ----
WHEN = '        t = self.bus.t\n        if w == "busy":\n'


def when_at(cond, k):
    return [(WHEN, '''        if %s and self.bus.t < %d:
            self.bus.idle(%d - self.bus.t)                 # planted: CS_n falls at tick %d after the release
''' % (cond, k, k, k) + WHEN)]


READ_CALL = '    fr, words = _read(h, int(st["ra"]), n)\n'
XFER_RET = '    fr = f.end()\n    return _res(fr, {"eff_rx": eff_rx, "eff_tx": eff_tx, "rx": rx})\n'
WREG_V = '    v = int(st["value"])\n'
FRAME_SEND = '    fr = h.send(data, None if cut is None else int(cut))\n'
XFER_K = '    k = max(eff_rx, eff_tx)'
XFER_W = '        w = tx[j] if j < len(tx) else 0x0000'
XFER_RXIF = '        if j < eff_rx:\n'
XFER_N = '    nbyte = ((n_rx & 0xF) << 4) | (n_tx & 0xF)'
XFER_TX = '    tx = [int(w) & 0xFFFF for w in st.get("tx", [])]\n'
WCFG_SEND = '    fr = h.send(_wcfg_bytes(int(st["unit"]), int(st["a"]), [int(w) for w in st["words"]]))\n'
WPROG_SEND = '    fr = h.send(_wprog_bytes(int(st["core"]), int(st["pc"]), [int(w) for w in st["words"]]))\n'
HIFCLR_SEND = '    fr = h.send([0x04, int(st["m"]) & 0xFF, FILL])\n'
RECCFG_R = '    r0, r1 = int(st["r0"]), int(st["r1"])\n'

CASES = {
    # ---- E1 by kind and the chip's own sample (cases.md 5-10) ----
    "hb4-late-s01": SID + when_at('_SID[0] == "%s" and w == "busy"' % S01, 300),
    "hb4-late-s05": SID + when_at('_SID[0] == "%s" and w == "busy"' % S05, 300),
    "hb4-late-s05-lie": SID + when_at('_SID[0] == "%s" and w == "busy"' % S05, 300) + [(READ_CALL, READ_CALL + '''\
    if %s and words:
        words = [words[0] | 0x0002] + words[1:]            # planted: claims CHIP_STAT.BUSY was seen
''' % at(S05, 0))],
    "hb4-fall-late": SID + when_at('_SID[0] == "%s" and w == "busy_at_fall"' % S05, 270),
    "hb4-xfer-busy-claim": SID + [(XFER_RET, '''    fr = f.end()
    if %s:
        eff_tx = n_tx                                      # planted: claims the TX words were taken
    return _res(fr, {"eff_rx": eff_rx, "eff_tx": eff_tx, "rx": rx})
''' % at(S04, 42))],
    "hb4-wreg-busy-value": SID + [(WREG_V, WREG_V + '''    if %s:
        v ^= 1                                             # planted: another value in the refused (BUSY) WREG
''' % at(S04, 28))],
    # ---- E2: own pops only (11-13) ----
    "hb4-pop-step14": SID + [(FN_CALL, '''        note = h.when(st)
        if (_SID[0], i) == ("%s", 14):
            h.send([0xB8, 0x10, 0x00, 0x00])               # planted: an extra XFER pops one word of core 2
        r = fn(h, st)
''' % S12)],
    "hb4-cut-retry": [(FRAME_SEND, FRAME_SEND + '''    if cut is not None:
        h.send(data)                                       # planted: the cut frame retried in full (unreported)
''')],
    # ---- host-data for xfer (14-16) ----
    "hb4-xfer-rx-long": [(XFER_RXIF, '        if True:                                           # planted: every clocked word\n')],
    "hg4-xfer-long": [(XFER_K, '    k = max(n_rx, n_tx)                                 # green: every word the step names')],
    "hg4-xfer-junk": [(XFER_K, '    k = max(n_rx, n_tx)                                 # green: every word the step names'),
                      (XFER_W, '        w = tx[j] if j < eff_tx else 0xDEAD               # green: junk past eff_tx')],
    # ---- fixed bytes (17-23) ----
    "hb4-wcfg-word": SID + [(WCFG_SEND, '''    ws = [int(w) for w in st["words"]]
    if %s:
        ws[1] ^= 1                                         # planted: WCFG word 1 not the scenario's
    fr = h.send(_wcfg_bytes(int(st["unit"]), int(st["a"]), ws))
''' % at(S16, 6))],
    "hb4-hifclr-mask": SID + [(HIFCLR_SEND, '''    m = int(st["m"]) & 0xFF
    if %s:
        m = 3                                              # planted: HIFCLR M 3 for the scenario's 1
    fr = h.send([0x04, m, FILL])
''' % at(S06, 11))],
    "hb4-reccfg-r1": SID + [(RECCFG_R, RECCFG_R + '''    if %s:
        r1 = 100                                           # planted: R1 100 for the scenario's 101
''' % at(S14, 5))],
    "hb4-xfer-n": SID + [(XFER_N, '''    if %s:
        n_rx += 1                                          # planted: N with n_rx + 1 (reported honestly)
''' % at(S11, 9) + XFER_N)],
    "hb4-xfer-tx-in": SID + [(XFER_TX, XFER_TX + '''    if %s:
        tx[1] ^= 1                                         # planted: TX word 1 not the scenario's
''' % at(S10, 5))],
    "hg4-refused-words": SID + [(WPROG_SEND, '''    ws = [int(w) for w in st["words"]]
    if %s:
        ws = [w ^ 0xFFFF for w in ws]                      # green: words of a WPROG refused while BUSY
    if %s or %s:
        ws = [w ^ 1 for w in ws]                           # green: words of a WPROG refused (core running)
    fr = h.send(_wprog_bytes(int(st["core"]), int(st["pc"]), ws))
''' % (at(S04, 0), at(S06, 8), at(S06, 12)))],
    "hb4-wprog-short": SID + [(WPROG_SEND, '''    ws = [int(w) for w in st["words"]]
    if %s:
        ws = ws[:-1]                                       # planted: the burst without its last word
    fr = h.send(_wprog_bytes(int(st["core"]), int(st["pc"]), ws))
''' % at(S08, 13))],
    # ---- a real host too slow (24) ----
    "hb4-slow-budget": SID + [(FN_CALL, '''        note = h.when(st)
        if (_SID[0], i) == ("%s", 7):
            h.bus.idle(400000)                             # planted: a host that idles past the cycle budget
        r = fn(h, st)
''' % S07)],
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
        print("usage: mkbad5.py HOST3_PY OUTDIR [CASE ...]")
        return 2
    src, out = argv[1], argv[2]
    names = argv[3:] or sorted(CASES)
    base = open(src).read()
    err = 0
    for c in names:
        if c not in CASES:
            print("MKBAD5 %s ERROR unknown case" % c)
            err += 1
            continue
        try:
            t = apply(base, CASES[c])
            compile(t, c, "exec")
        except (ValueError, SyntaxError) as e:
            print("MKBAD5 %s ERROR %s" % (c, e))
            err += 1
            continue
        d = os.path.join(out, c)
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "host3.py"), "w") as f:
            f.write(t)
        print("MKBAD5 %s OK sha256=%s" % (c, hashlib.sha256(t.encode()).hexdigest()[:16]))
    print("MKBAD5 DONE n=%d errors=%d" % (len(names), err))
    return 1 if err else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
