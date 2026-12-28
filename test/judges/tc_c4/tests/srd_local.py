#!/usr/bin/env python3
"""W11-JUDGE-C4 repair 3 (2026-12-23), test tool only: the two libsigrokdecode 0.5.3 decoders run from their own
source text without sigrok-cli. The source is the excerpt docs/plans/w11/judge-c4/raw/sigrok-jtag-swd-0.5.3.txt
(lines 'swd Lnnn: ...' / 'jtag Lnnn: ...': pd.py from line 20 on, the licence comment above it left out; the
bench checks the sha256 of the installed files against that excerpt on every run). Here the decoder class is
executed as it stands; only the library around it is replaced by the few calls the two decoders make (wait for a
clock edge, put an annotation). Never part of a verdict: the judges call sigrok-cli (c4util.sigrok_lines), and the
calibration on the build machine compares this tool with sigrok-cli on every wire it decodes (run_cal.py).

swd_texts(swclk, swdio) / jtag_lines(tdi, tdo, tck, tms): change lists [(t_ns, value)] with the first entry at
time 0 -> the annotation texts in the order the decoder puts them (what sigrok-cli prints after 'swd-1: ' /
'jtag-1: '). A sample is one ns; an edge is a change of the clock after time 0; the other lines are read at the
edge's time with their changes at that time included (sigrok's VCD input: one sample row per timestamp)."""
import bisect
import os
import re
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.abspath(os.path.join(HERE, "..", "..", "..", "..", "docs", "plans", "w11", "judge-c4", "raw",
                                   "sigrok-jtag-swd-0.5.3.txt"))
_CLS = {}


class _End(Exception):
    pass


class _Base:
    """what srd.Decoder gives the two decoders"""

    def register(self, kind):
        return kind

    def put(self, ss, es, out, data):
        if out == "ann":
            self.c4_out.append(data[1][0])

    def wait(self, cond):
        (ch, kind), = cond.items()
        clk = self.c4_ch[ch]
        while True:
            self.c4_i += 1
            if self.c4_i >= len(clk):
                raise _End
            t, v = clk[self.c4_i]
            if kind == "e" or (kind == "r" and v == 1):
                break
        self.samplenum = t
        return tuple(0xFF if c is None else c[bisect.bisect_right(ts, t) - 1][1]
                     for c, ts in zip(self.c4_ch, self.c4_t))


def _cls(name):
    if name not in _CLS:
        pat = re.compile(rf"{name} L\d+: ?(.*)")
        src = "\n".join(m.group(1) for m in (pat.fullmatch(x.rstrip("\n")) for x in open(SRC)) if m)
        mod = types.ModuleType("sigrokdecode")
        mod.Decoder, mod.OUTPUT_ANN, mod.OUTPUT_PYTHON = _Base, "ann", "python"
        old = sys.modules.get("sigrokdecode")
        sys.modules["sigrokdecode"] = mod
        try:
            ns = {}
            exec(compile(src, f"{name}/pd.py (excerpt)", "exec"), ns)  # noqa: S102 - the kept third-party source
        finally:
            if old is None:
                del sys.modules["sigrokdecode"]
            else:
                sys.modules["sigrokdecode"] = old
        _CLS[name] = ns["Decoder"]
    return _CLS[name]


def _run(name, chans, options):
    d = _cls(name)()
    d.c4_ch, d.c4_i, d.c4_out, d.options, d.samplenum = chans, 0, [], options, 0
    d.c4_t = [None if c is None else [t for t, _ in c] for c in chans]
    d.start()
    try:
        d.decode()
    except _End:
        pass
    return d.c4_out


def swd_texts(swclk, swdio):
    return _run("swd", [swclk, swdio], {"strict_start": "no"})


def jtag_lines(tdi, tdo, tck, tms):
    return _run("jtag", [tdi, tdo, tck, tms, None, None, None], {})


def sigrok_lines(vcd_path, pd, ann=None):
    """c4util.sigrok_lines with this tool in sigrok-cli's place (offline tests only): the judge VCD read back, the
    decoder named by pd run on it -> lines 'SS-ES DECODER-1: TEXT' (the sample numbers are not the decoder's)"""
    sys.path.insert(0, os.path.join(HERE, "..", ".."))
    import vcd1
    w = vcd1.parse_text(open(vcd_path).read())
    name = pd.split(":", 1)[0]
    if name == "swd":
        out = swd_texts(w.changes("swclk"), w.changes("swdio"))
    elif name == "jtag":
        out = jtag_lines(*(w.changes(n) for n in ("tdi", "tdo", "tck", "tms")))
    else:
        raise RuntimeError(f"no decoder {name!r} here")
    return [f"{i}-{i + 1} {name}-1: {t}" for i, t in enumerate(out)]
