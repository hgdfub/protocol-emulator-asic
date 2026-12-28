#!/usr/bin/env python3
"""b7obs.py (W11-DITTO B7 stage 2): what one shadow run showed, as the key=value file that b7cmp.py compares with
EXPECT.txt. One sub-command per way of running; no expectation is read here and nothing is judged.

  b7obs.py cyclesim --session S --whatif REPORT --tape TAPE.words [--trace TRACE] [--listing LST] --out OBS
      the offline replay on the Cyclesim of the RTL (tools/ditto/dx whatif): the line 'WHATIF LATCH run=whatif ...'
      of REPORT (the report must end in 'WHATIF RESULT OK'); core0's PC per cycle from the trace (Q bits [30:23])
  b7obs.py model --session S --export STATE --tape TAPE.words [--probe DIR] [--listing LST] --out OBS
      the reference model (tools/modelrun --export): LATCH.*, DIVCNT, OP_REJ of the final state. --probe DIR: files
      N.state, the export after 'run N' (b7session.py probe): core0's PC in cycle N (core0.PC), and as attn_first
      the first N whose state holds a latch entry (none if no probed state does)
  b7obs.py rtl --session S --record RECDIR [--listing LST] --out OBS
      the on-chip run in the RTL simulation: the latch as the host read it at the end (result.json saved.latch:
      READ 0x30, 7 words, decoded by b7session.latch_of_words), core0's PC per cycle from the bench's probe log
      (probe.txt.gz p0; tape cycle = bench cycle - R, R from the last chip_cycle line as test/rec/verdict.py takes
      it), the tape of that run (RECDIR/tape.words)
S is defect or control. Keys written:
  way, session
  latch.kind latch.cycle latch.core latch.pc latch.vpin latch.expected latch.observed latch.err latch.code divcnt
  attn_first (cyclesim), attn listen busy (rtl), op_rej (model, rtl)
  tape.start_cycle        the M cycle of the fall of SDA with SCL high (the peer's START)
  tape.scl_rise1_cycle    the M cycle of the first rise of SCL after it
  tape.ninth_clock_end    the M cycle of the tenth fall of SCL after START (fall 1 ends the START's hold)
  pc0.c<N>                core0's PC in tape cycle N, for N = scl_rise1 + 30 .. scl_rise1 + 50 (cyclesim, rtl)
  listing.0x<PC>          'WORD source text' of the SHADOW build's listing, comments and label padding removed
Prints 'B7OBS way=... session=... latch.kind=... latch.cycle=... divcnt=... keys=N'. Refusals: 'B7OBS REFUSED
why="..."', exit 2, nothing written."""
import argparse
import gzip
import json
import os
import re
import sys

sys.dont_write_bytecode = True     # no cache under the tree a tool is started from (after B9, ruling Q4)

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", "..", "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "test", "rec"))
sys.path.insert(0, HERE)
import tapedec      # noqa: E402
import b7session    # noqa: E402

M_SCL, M_SDA = 7, 8
LATCH = ("kind", "cycle", "core", "pc", "vpin", "expected", "observed", "err", "code")
PC_WINDOW = (30, 50)


class Refused(Exception):
    pass


def rd(path):
    try:
        if path.endswith(".gz"):
            with gzip.open(path, "rt") as f:
                return f.read()
        with open(path) as f:
            return f.read()
    except OSError as e:
        raise Refused(str(e))


def tape_cycles(path):
    try:
        tapes = tapedec.decode([int(x, 16) for x in rd(path).split()])
    except (tapedec.TapeError, ValueError) as e:
        raise Refused("%s: %s" % (path, e))
    if len(tapes) != 1:
        raise Refused("%s: %d tapes" % (path, len(tapes)))
    start = rise1 = ninth = None
    falls, prev = 0, None
    for c, m in tapes[0].pins:
        scl, sda = (m >> M_SCL) & 1, (m >> M_SDA) & 1
        if prev is not None:
            pscl, psda = prev
            if start is None:
                if psda == 1 and sda == 0 and scl == 1 and pscl == 1:
                    start = c
            else:
                if pscl == 0 and scl == 1 and rise1 is None:
                    rise1 = c
                if pscl == 1 and scl == 0:
                    falls += 1
                    if falls == 10 and ninth is None:
                        ninth = c
        prev = (scl, sda)
    if None in (start, rise1, ninth):
        raise Refused("%s: no START with nine clocks after it on M bits 7 (SCL) and 8 (SDA)" % path)
    return {"tape.start_cycle": start, "tape.scl_rise1_cycle": rise1, "tape.ninth_clock_end": ninth}


def listing(path):
    out = {}
    for line in rd(path).splitlines():
        m = re.match(r"^([0-9A-F]{2}) ([0-9A-F]{4}) \S+ .*?\| (.*)$", line)
        if m:
            text = " ".join(m.group(3).split(";")[0].split())
            out["listing.0x%s" % m.group(1)] = "%s %s" % (m.group(2), text)
    if not out:
        raise Refused("%s: no listing lines" % path)
    return out


def latch_keys(d):
    out = {}
    for k in LATCH:
        out["latch." + k] = ("0x%02X" % d[k]) if k in ("pc", "code") else str(d[k])
    out["divcnt"] = str(d["divcnt"])
    return out


def cyclesim(a):
    lines = rd(a.whatif).splitlines()
    res = [x for x in lines if x.startswith("WHATIF RESULT")]
    if not res or not res[-1].startswith("WHATIF RESULT OK "):
        raise Refused("%s: %s" % (a.whatif, res[-1][:120] if res else "no WHATIF RESULT line"))
    la = [x for x in lines if x.startswith("WHATIF LATCH run=whatif ")]
    if len(la) != 1:
        un = [x for x in lines if x.startswith("WHATIF LATCH-UNAVAILABLE")]
        raise Refused("%s: %d lines 'WHATIF LATCH run=whatif'%s" % (a.whatif, len(la), "; " + un[0][:160] if un else ""))
    f = dict(kv.split("=", 1) for kv in la[0].split()[2:])
    try:
        d = {k: int(f[k], 0) for k in LATCH + ("divcnt",)}
        attn = f["attn_first"]
    except (KeyError, ValueError) as e:
        raise Refused("%s: latch line not understood (%s)" % (a.whatif, e))
    out = latch_keys(d)
    out["attn_first"] = attn
    tc = tape_cycles(a.tape)
    out.update({k: str(v) for k, v in tc.items()})
    if a.trace:
        lo, hi = (tc["tape.scl_rise1_cycle"] + x for x in PC_WINDOW)
        for line in rd(a.trace).splitlines():
            t = line.split()
            if len(t) == 5 and t[0].isdigit() and lo <= int(t[0]) <= hi:
                out["pc0.c%s" % t[0]] = "0x%02X" % ((int(t[4], 16) >> 23) & 0xFF)
    return out


def model(a):
    ex = {}
    for line in rd(a.export).splitlines():
        t = line.split()
        if len(t) == 2 and not line.startswith("#"):
            ex[t[0]] = t[1]
    try:
        d = {k: int(ex["LATCH." + k.upper()], 0) for k in LATCH}
        d["divcnt"] = int(ex["DIVCNT"], 0)
    except (KeyError, ValueError) as e:
        raise Refused("%s: the export has no %s" % (a.export, e))
    d["err"] = d["err"] - 512 if d["err"] & 0x100 else d["err"]
    out = latch_keys(d)
    if "OP_REJ" in ex:
        out["op_rej"] = str(int(ex["OP_REJ"], 0))
    out.update({k: str(v) for k, v in tape_cycles(a.tape).items()})
    if a.probe:
        first = None
        names = sorted((int(f[:-6]), f) for f in os.listdir(a.probe) if re.fullmatch(r"\d+\.state", f))
        if not names:
            raise Refused("%s: no N.state file" % a.probe)
        for n, f in names:
            st = {}
            for line in rd(os.path.join(a.probe, f)).splitlines():
                t = line.split()
                if len(t) == 2 and not line.startswith("#"):
                    st[t[0]] = t[1]
            try:
                if int(st["CYCLE"], 0) != n:
                    raise Refused("%s/%s: the state's cycle counter is %s" % (a.probe, f, st["CYCLE"]))
                out["pc0.c%d" % n] = "0x%02X" % int(st["core0.PC"], 0)
                if first is None and int(st["LATCH.KIND"], 0) != 0:
                    first = n
            except (KeyError, ValueError) as e:
                raise Refused("%s/%s: no %s" % (a.probe, f, e))
        out["attn_first"] = "none" if first is None else str(first)
    return out


def rtl(a):
    try:
        words = json.loads(rd(os.path.join(a.record, "result.json")))["saved"]["latch"]
        d = b7session.latch_of_words(words)
    except (KeyError, ValueError, b7session.Refused) as e:
        raise Refused("%s: result.json has no latch read (%s)" % (a.record, e))
    out = latch_keys(d)
    out.update({k: str(d[k]) for k in ("attn", "listen", "busy", "op_rej")})
    tc = tape_cycles(os.path.join(a.record, "tape.words"))
    out.update({k: str(v) for k, v in tc.items()})
    pp = os.path.join(a.record, "probe.txt.gz")
    if not os.path.exists(pp):
        pp = os.path.join(a.record, "probe.txt")
    ks, ch = [], []
    for line in rd(pp).splitlines():
        t = line.split()
        if not t or t[0].startswith("#") or t[0] == "end":
            continue
        if t[0] == "K":
            if re.fullmatch(r"[0-9a-fA-F]+", t[2]):
                ks.append((int(t[1]), int(t[2], 16)))
            continue
        for kv in t[1:]:
            if kv.startswith("p0="):
                ch.append((int(t[0]), kv[3:]))
    if not ks or not ch:
        raise Refused("%s: no chip_cycle line or no p0 line" % pp)
    R = ks[-1][0] - ks[-1][1]
    lo, hi = (tc["tape.scl_rise1_cycle"] + x for x in PC_WINDOW)
    for c in range(lo, hi + 1):
        v = None
        for n, x in ch:
            if n <= c + R:
                v = x
            else:
                break
        if v is None or not re.fullmatch(r"[0-9a-fA-F]+", v):
            raise Refused("%s: core0's PC in tape cycle %d is not resolvable (%s)" % (pp, c, v))
        out["pc0.c%d" % c] = "0x%02X" % int(v, 16)
    out["probe.R"] = str(R)
    return out


def main(argv):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="way", required=True)
    for way in ("cyclesim", "model", "rtl"):
        p = sub.add_parser(way)
        p.add_argument("--session", required=True)
        p.add_argument("--out", required=True)
        p.add_argument("--listing")
        if way != "rtl":
            p.add_argument("--tape", required=True)
        if way == "cyclesim":
            p.add_argument("--whatif", required=True)
            p.add_argument("--trace")
        elif way == "model":
            p.add_argument("--export", required=True)
            p.add_argument("--probe")
        else:
            p.add_argument("--record", required=True)
    a = ap.parse_args(argv)
    try:
        if a.session not in ("defect", "control"):
            raise Refused("session %r" % a.session)
        out = {"way": a.way, "session": a.session}
        out.update({"cyclesim": cyclesim, "model": model, "rtl": rtl}[a.way](a))
        if a.listing:
            out.update(listing(a.listing))
    except Refused as e:
        print('B7OBS REFUSED why="%s"' % str(e).replace('"', "'"))
        return 2
    with open(a.out, "w") as f:
        f.write("# b7obs.py: what the run showed (W11-DITTO B7 stage 2); compared with EXPECT.txt by b7cmp.py\n")
        f.write("".join("%s=%s\n" % kv for kv in out.items()))
    print("B7OBS way=%s session=%s latch.kind=%s latch.cycle=%s latch.pc=%s divcnt=%s keys=%d"
          % (a.way, a.session, out["latch.kind"], out["latch.cycle"], out["latch.pc"], out["divcnt"], len(out)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
