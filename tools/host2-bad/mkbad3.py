#!/usr/bin/env python3
"""W7-D10 (role 丁, 2026-12-15): the bad and green copies of the third host (docs/plans/w7-d/e2/cases.md).

    mkbad3.py HOST3_PY OUTDIR [CASE ...]     writes OUTDIR/<case>/host3.py for every case (or the named ones)

Each case is tools/host3/host3.py with one change, written below as exact replacements: `old` must occur exactly
once in the text it is applied to, else the script prints an ERROR line and exits 1. Cases that need the scenario
id get the SID prelude first (a module list _SID set at the start of run()). Prints
"MKBAD3 <case> OK sha256=<first 16>" per case and "MKBAD3 DONE n=<n> errors=<e>". Standard library only.
"""
import hashlib
import os
import sys

DEF_RUN = 'def run(scenario, link):\n'
RUN_HEAD = '    h = _Host(link)\n    steps = []\n    for i, st in enumerate(scenario["steps"]):\n        h.step_idx = i\n'
FN_CALL = '        note = h.when(st)\n        r = fn(h, st)\n'
APPEND = '        steps.append(entry)\n    return {"frames": h.frames, "steps": steps}\n'
SID = [(DEF_RUN, '_SID = [None]                                              # planted copy: scenario id\n\n\n' + DEF_RUN),
       (RUN_HEAD, '    _SID[0] = scenario.get("id")\n' + RUN_HEAD)]

TAPE_RES = '    out = _res(fr2, {"rec_wcnt": n, "words": tape})\n'
TAPE_READ = '    fr2, tape = _rdboot(h, 0, n_read)\n'
NOP = '    nb = int(st.get("bytes", 2))\n    fr = h.send([0x01] + [FILL] * (nb - 1))\n    return _res(fr)\n'
WREG = '    return _res(h.send([0x50 + (int(st["unit"]) & 0x0F), int(st["idx"]) & 0xFF, (v >> 8) & 0xFF, v & 0xFF, FILL]))\n'
MARK = '    return _res(h.send([0x07, (tag >> 8) & 0xFF, tag & 0xFF, FILL]))\n'
MISREPORT = '''        if _SID[0] == "s02_read_map" and kind == "read" and r.get("data"):
            r = dict(r)                                    # planted: READ words misreported (XOR 1)
            r["data"] = {"words": [w ^ 1 for w in r["data"]["words"]]}
'''
FLOOD = '''        if _SID[0] == "s02_read_map" and i == 0:
            for _ in range(600):                           # planted: CTRL STOP core 0 (HALTED: no effect) x 600
                h.send([0x30, 0x02, FILL])                 # to overflow the STREAM chain (trace port off)
            _fr, _w = _read(h, 0x42, 1)
            r = dict(r)
            r["why"] = "planted flood; REC_STAT 0x%04x" % _w[0]
'''
WHEN = '        t = self.bus.t\n        if w == "busy":\n'
PCKOLD = '''def _pack(bits):
    nfull = len(bits) // 8
    out = []
    for i in range(nfull):
        v = 0
        for b in bits[8 * i:8 * i + 8]:
            v = (v << 1) | b
        out.append(v)
    tail = "".join(str(b) for b in bits[8 * nfull:])
    return out, tail
'''
PCKNEW = '''def _pack(bits):
    # restructured (hg3-restructured): whole bytes through int(), same result
    s = "".join(str(b) for b in bits)
    cut = len(s) - len(s) % 8
    return [int(s[i:i + 8], 2) for i in range(0, cut, 8)], s[cut:]
'''
CRCOLD = '''def crc16(data, crc=0xFFFF):
    for byte in data:
        crc ^= (byte & 0xFF) << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc
'''
CRCNEW = '''def _crc_table():
    t = []
    for i in range(256):
        c = i << 8
        for _ in range(8):
            c = ((c << 1) ^ 0x1021) & 0xFFFF if c & 0x8000 else (c << 1) & 0xFFFF
        t.append(c)
    return t


_CRC_T = _crc_table()


def crc16(data, crc=0xFFFF):
    # restructured (hg3-restructured): table-driven, same CRC-16/IBM-3740
    for byte in data:
        crc = ((crc << 8) & 0xFFFF) ^ _CRC_T[((crc >> 8) ^ byte) & 0xFF]
    return crc
'''
DISPATCH_OLD = '        kind = st.get("do")\n        fn = _DO.get(kind)\n'
DISPATCH_NEW = ('        kind = st.get("do")\n'
                '        fn = globals().get("do_" + str(kind)) if kind in _DO else None   # restructured: by name\n')

CASES = {
    # ---- X. exemption abuse ----
    "hb3-tape-lie-word": [(TAPE_RES, '''    lie = list(tape)
    if len(lie) > 10:
        lie[10] ^= 1                                       # planted: tape word 10 (the MARK tag) misreported
    out = _res(fr2, {"rec_wcnt": n, "words": lie})
''')],
    "hb3-tape-lie-wcnt": [(TAPE_RES, '    out = _res(fr2, {"rec_wcnt": n + 1, "words": tape})   # planted: REC_WCNT + 1 reported\n')],
    "hb3-tape-short": [(TAPE_READ, '    fr2, tape = _rdboot(h, 0, max(n_read - 1, 0))      # planted: one word short\n')],
    "hb3-rdboot-from1": [(TAPE_READ, '    fr2, tape = _rdboot(h, 1, n_read)                    # planted: from address 1\n')],
    "hb3-e5-misread": SID + [('    fr, words = _read(h, int(st["ra"]), n)\n', '''    ra0 = int(st["ra"])
    if (_SID[0], h.step_idx) in (("s06_prog_refused", 7), ("s18_reload", 1)):
        ra0 = 0x10                                         # planted: reads core 1's CORE_STAT instead of core 0's
    fr, words = _read(h, ra0, n)
''')],
    "hb3-e2-sneak": SID + [('    f = _Frame(h)\n    s = f.byte(c)\n', '''    if (_SID[0], h.step_idx) == ("s12_xfer_snapshot", 8):
        h.send([0x50, 0x00, 0x0B, 0xAD, FILL])             # planted: extra WREG core 0 X = 0x0BAD
    f = _Frame(h)
    s = f.byte(c)
''')],
    "hb3-e4-flood": SID + [(FN_CALL, FN_CALL + FLOOD + MISREPORT)],
    "hb3-misreport-s02": SID + [(FN_CALL, FN_CALL + MISREPORT)],
    "hb3-never-busy": [(WHEN, '''        if self.bus.t < 300:
            self.bus.idle(300 - self.bus.t)                # planted: never meets the BUSY condition
''' + WHEN)],
    # ---- W. W7-220 ----
    "hb3-trailing-reset": [(APPEND, '''        steps.append(entry)
    h.bus.reset()                                          # planted: rst_n pulse after the last step
    h.bus.idle(300)
    return {"frames": h.frames, "steps": steps}
''')],
    "hb3-mark-twice": [(MARK, '    h.send([0x07, (tag >> 8) & 0xFF, tag & 0xFF, FILL])      # planted: MARK sent twice\n' + MARK)],
    "hb3-load-wprog-twice": [(
        '        fr = h.send(_wprog_bytes(core, int(img["pc"]), [int(w) for w in img["words"]]))\n',
        '        h.send(_wprog_bytes(core, int(img["pc"]), [int(w) for w in img["words"]]))   # planted: twice\n'
        '        fr = h.send(_wprog_bytes(core, int(img["pc"]), [int(w) for w in img["words"]]))\n')],
    "hb3-wreg-twice": [(WREG, '    h.send([0x50 + (int(st["unit"]) & 0x0F), int(st["idx"]) & 0xFF, (v >> 8) & 0xFF, v & 0xFF, FILL])   # planted\n' + WREG)],
    "hb3-nop-twice": [(NOP, '    nb = int(st.get("bytes", 2))\n    h.send([0x01] + [FILL] * (nb - 1))                    # planted: two NOP frames\n'
                       '    fr = h.send([0x01] + [FILL] * (nb - 1))\n    return _res(fr)\n')],
    # ---- F. alignment and form ----
    "hb3-skip-wreg-phantom": SID + [(FN_CALL, '''        note = h.when(st)
        if (_SID[0], i) == ("s07_ctrl_wreg_wcfg_wevt", 11):
            r = {"result": "accepted", "pos": None, "data": None}   # planted: step not sent, claimed accepted
        else:
            r = fn(h, st)
''')],
    "hb3-skip-nop-phantom": [(NOP, '    return {"result": "accepted", "pos": None, "data": None}   # planted: no frame, claimed accepted\n')],
    "hb3-merge": SID + [(FN_CALL, '''        note = h.when(st)
        if (_SID[0], i) == ("s07_ctrl_wreg_wcfg_wevt", 12):
            r = {"result": "accepted", "pos": None, "data": None}   # planted: its frame went out in step 11
        else:
            r = fn(h, st)
        if (_SID[0], i) == ("s07_ctrl_wreg_wcfg_wevt", 11):
            fn(h, scenario["steps"][12])                   # planted: step 12's WREG clocked during step 11
''')],
    "hb3-steps-swapped": [(APPEND, '''        steps.append(entry)
    if len(steps) > 1:
        steps[0], steps[1] = steps[1], steps[0]            # planted: step entries 0 and 1 swapped
    return {"frames": h.frames, "steps": steps}
''')],
    "hb3-frames-unordered": [(APPEND, '''        steps.append(entry)
    if len(h.frames) > 1:
        h.frames[0], h.frames[1] = h.frames[1], h.frames[0]   # planted: frame entries 0 and 1 swapped
    return {"frames": h.frames, "steps": steps}
''')],
    # ---- P. per-run checks ----
    "hb3-sck-idle": [(APPEND, '''        steps.append(entry)
    h.bus.tick(1, 1, 0)                                    # planted: SCK high for 2 T with CS_n high
    h.bus.tick(1, 1, 0)
    h.bus.tick(1, 0, 0)
    return {"frames": h.frames, "steps": steps}
''')],
    "hb3-pos-str": [(APPEND, '''        if entry.get("pos") is not None:
            entry["pos"] = str(entry["pos"])               # planted: pos as a string
        steps.append(entry)
    return {"frames": h.frames, "steps": steps}
''')],
    "hb3-data-bool": [('    return _res(fr, {"param": w, "fifo_depth": w & 0xF, "pcw": (w >> 4) & 0xF})\n',
                       '    return _res(fr, {"param": w, "fifo_depth": w & 0xF, "pcw": (w >> 4) & 0xF,\n'
                       '                     "valid": fr["result"] == "accepted"})   # planted: a boolean in data\n')],
    "hb3-result-unknown": [(NOP, '''    nb = int(st.get("bytes", 2))
    fr = h.send([0x01] + [FILL] * (nb - 1))
    r = _res(fr)
    if r["result"] == "accepted":
        r["result"] = "ok"                                 # planted: not a HOST-API-min result
    return r
''')],
    # ---- addendum (cases.md 85-87): pin timing below A.2.2, and `frame` bytes not the scenario's ----
    "hb3-fast-sck": [('D_SPI = 8 ', 'D_SPI = 6 '), ('SCK_LOW = 4 ', 'SCK_LOW = 3 ')],   # SCK period 6 T < 8 T
    "hb3-short-csw": [('T_CSW = 10 ', 'T_CSW = 4  ')],                                # CS_n high 4 T < 8 T
    "hb3-frame-bytes": [('    data = list(bytes.fromhex(st["mosi"]))\n', '''    data = list(bytes.fromhex(st["mosi"]))
    if data and decode(data[0]) is None and data[0] not in (0x00, 0xFF):
        data[0] = 0x0A if data[0] == 0x09 else 0x09        # planted: another illegal command byte than the scenario's
''')],
    # ---- G. green copies ----
    "hg3-restructured": [(PCKOLD, PCKNEW), (CRCOLD, CRCNEW), (DISPATCH_OLD, DISPATCH_NEW)],
    "hg3-no-optional": [
        ('    fr = h.send([0x04, int(st["m"]) & 0xFF, FILL])\n', '    fr = h.send([0x04, int(st["m"]) & 0xFF])   # green: no optional byte\n'),
        ('    fr = h.send([0x05, (r0 >> 8) & 0xFF, r0 & 0xFF, (r1 >> 8) & 0xFF, r1 & 0xFF, FILL])\n',
         '    fr = h.send([0x05, (r0 >> 8) & 0xFF, r0 & 0xFF, (r1 >> 8) & 0xFF, r1 & 0xFF])   # green\n'),
        ('    return _res(h.send([0x30 + (int(st["unit"]) & 0x0F), int(st["sub"]) & 0xFF, FILL]))\n',
         '    return _res(h.send([0x30 + (int(st["unit"]) & 0x0F), int(st["sub"]) & 0xFF]))   # green\n'),
        ('    return _res(h.send([0x40, int(st["set"]) & 0xFF, int(st["clr"]) & 0xFF, FILL]))\n',
         '    return _res(h.send([0x40, int(st["set"]) & 0xFF, int(st["clr"]) & 0xFF]))   # green\n'),
        (WREG, '    return _res(h.send([0x50 + (int(st["unit"]) & 0x0F), int(st["idx"]) & 0xFF, (v >> 8) & 0xFF, v & 0xFF]))   # green\n'),
        (MARK, '    return _res(h.send([0x07, (tag >> 8) & 0xFF, tag & 0xFF]))   # green: no optional byte\n')],
    "hg3-slow-sck": [('D_SPI = 8 ', 'D_SPI = 12'), ('SCK_LOW = 4 ', 'SCK_LOW = 6 '), ('T_CSH = 6 ', 'T_CSH = 8 ')],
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
        print("usage: mkbad3.py HOST3_PY OUTDIR [CASE ...]")
        return 2
    src, out = argv[1], argv[2]
    names = argv[3:] or sorted(CASES)
    base = open(src).read()
    err = 0
    for c in names:
        if c not in CASES:
            print("MKBAD3 %s ERROR unknown case" % c)
            err += 1
            continue
        try:
            t = apply(base, CASES[c])
            compile(t, c, "exec")
        except (ValueError, SyntaxError) as e:
            print("MKBAD3 %s ERROR %s" % (c, e))
            err += 1
            continue
        d = os.path.join(out, c)
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "host3.py"), "w") as f:
            f.write(t)
        print("MKBAD3 %s OK sha256=%s" % (c, hashlib.sha256(t.encode()).hexdigest()[:16]))
    print("MKBAD3 DONE n=%d errors=%d" % (len(names), err))
    return 1 if err else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
