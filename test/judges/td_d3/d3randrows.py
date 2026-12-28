#!/usr/bin/env python3
"""W11-JUDGE-D3: random rows inside the grammars of PROFILE §2.9 and §3.8 (docs/plans/w11/judge-d3/PROFILE.md
§4.2). A total function of the seed: the choices come from a SHA-256 counter stream (no library random generator),
so the same seed gives the same lines on every machine. Every line is checked by the grammar (d3swim_spec.parse_row,
d3am_spec.parse_row) before it is written; the expected outcome of a row is what the specification model derives
from the line, as for the mandatory rows. Usage:
  d3randrows.py --seed S --proto swim|am230x --n N [--prefix R] [--gen 2]   (lines on stdout, each --want pass)
Without --gen (or --gen 1) the lines for a seed are those of PROFILE r3, whatever the grammar has gained since: the
first generator draws none of the forms added in r4. --gen 2 is a second generator with a stream of its own that
also draws them (arb up to 250, /bF.J.NS with J from 0, idle lines of 4 and 7 ms, more short starts and shortest
starts)."""
import argparse
import hashlib
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import d3am_spec  # noqa: E402
import d3swim_spec  # noqa: E402


class Stream:
    def __init__(self, seed, proto, gen=1):
        self.key, self.n, self.buf = f"W11-JUDGE-D3:{proto}:{seed}" + ("" if gen == 1 else f":gen{gen}"), 0, b""
        self.gen = gen

    def u32(self):
        if len(self.buf) < 4:
            self.buf += hashlib.sha256(f"{self.key}:{self.n}".encode()).digest()
            self.n += 1
        v, self.buf = int.from_bytes(self.buf[:4], "big"), self.buf[4:]
        return v

    def below(self, n):
        lim = (1 << 32) - (1 << 32) % n
        while True:
            v = self.u32()
            if v < lim:
                return v % n

    def pick(self, seq):
        return seq[self.below(len(seq))]

    def chance(self, num, den):
        return self.below(den) < num


TIMING = [(2750, 250, 2500), (2750, 150, 2400), (2750, 925, 1600), (2200, 200, 2000), (2200, 925, 1200),
          (3000, 250, 2500), (2640, 250, 2400), (2750, 400, 1900)]      # per, t1, t0 of the debug host


def swim_row(st, key):
    s = ["ent"]
    if st.chance(1, 8):
        s = st.pick([["srst", "idle:300", "ent"], ["ent:43", "idle:2000", "ent"], ["rst", "idle:500", "ent"],
                     ["ent:same", "idle:1500", "ent"]])
    n = 2 + st.below(4)
    need_cmd = False
    for i in range(n):
        kind = st.pick(["r", "r", "r", "w", "w", "srst", "rst", "idle"])
        if need_cmd and kind == "idle":
            kind = "srst"
        if need_cmd == "a" and kind == "rst":
            kind = "r"
        need_cmd = False
        addr = st.pick([0, 0x7F80, 0xFFFFFF, 0xFFFFFE, 0x00FFFF, st.below(1 << 24), st.below(1 << 24)])
        g2 = st.gen == 2
        if kind == "srst":
            t = "srst" + ("/p0" if st.chance(1, 4) else "") if not st.chance(1, 10) else "srst/b0.%d" % (1 + st.below(4))
            if g2 and "/b" in t:
                t += st.pick(["", ".8500", ".9000", ".30000"])
        elif kind == "rst":
            t = st.pick(["rst", "rst:8500", "rst:12000", "rst:30000"])
        elif kind == "idle":
            t = "idle:%d" % st.pick([1, 50, 150, 400, 4000, 7000] if g2 else [1, 50, 150, 400])
        elif kind == "w":
            k = 1 + st.below(5)
            t = "w:%06X:%s" % (addr, ",".join("%02X" % st.pick([0, 0xFF, 0x80, 0x01, st.below(256)])
                                             for _ in range(k)))
            if st.chance(1, 3):
                t += "/p%d" % st.below(5 + k)
            elif g2 and st.chance(1, 4):
                f = st.below(5 + k)
                t += "/b%d.%d" % (f, 1 + st.below(4) if f == 0 else st.below(10)) + st.pick(["", ".8500", ".9000", ".30000"])
            elif not g2 and st.chance(1, 8):
                f = st.below(5 + k)
                t += "/b%d.%d" % (f, 1 + st.below(4 if f == 0 else 9))
        else:
            k = 1 + st.below(5)
            t = "r:%06X:%d" % (addr, k)
            if g2 and st.chance(1, 8):
                f = st.below(5)
                t += "/b%d.%d" % (f, 1 + st.below(4) if f == 0 else st.below(10)) + st.pick(["", ".8500", ".9000", ".30000"])
                s.append(t)
                continue
            if st.chance(1, 4):
                t += "/p%d" % st.below(5)
            c = st.below(6)
            if c == 0:
                kk = st.below(k)
                if kk and st.chance(1, 2):
                    t += "/n%d" % st.below(kk)
                t += "/c%d" % kk
                need_cmd = "c"
            elif c == 1:
                kk = st.below(k)
                if kk and st.chance(1, 2):
                    t += "/n%d" % st.below(kk)
                t += "/a%d" % kk
                need_cmd = "a"
            elif c == 2:
                t += "/n%d" % st.below(k)
        s.append(t)
    if need_cmd:
        s.append(st.pick(["srst", "r:000040:1"]))
    per, t1, t0 = st.pick(TIMING)
    sw = []
    if (per, t1, t0) != (2750, 250, 2500):
        sw += [f"per={per}", f"t1={t1}", f"t0={t0}"]
    if st.chance(1, 3):
        sw.append("lead=%d" % st.pick([300, 325, 5000]))
    if st.chance(1, 3):
        sw.append("gap=%d" % st.pick([1, 500, 5000, 20000]))
    if st.chance(1, 3):
        sw.append("arb=%d" % st.pick([1, 25, 100, 150, 200, 225, 249, 250] if st.gen == 2 else [1, 25, 50, 75]))
    if st.chance(1, 3):
        sw.append("mem=%06X:%s" % (st.pick([0, 0x7F80, 0xFFFFFE, st.below(1 << 24)]),
                                   ",".join("%02X" % st.below(256) for _ in range(1 + st.below(4)))))
    return " ".join([key, "dev"] + s + sw + ["--want", "pass"])


def am_row(st, key):
    s, reads = [], 0
    n = 1 + st.below(5)
    for _ in range(n):
        kind = st.pick(["rd", "rd", "rd", "short", "idle"])
        if st.gen == 2 and kind != "rd" and st.chance(1, 3):
            s += [["short:400", "short:400"], ["short:300", "short:300", "short:300"], ["idle:4000"], ["idle:7000"],
                  ["short:400", "idle:7000"]][st.below(5)]
            continue
        if kind == "rd" and reads < 4:
            reads += 1
            h = st.pick([0, 0xFFFF, 0x03E7, 0x00FF, 0xFF00, st.below(1 << 16), st.below(1 << 16)])
            t = st.pick([0, 0xFFFF, 0x8190, 0x0320, 0x8000, st.below(1 << 16), st.below(1 << 16)])
            x = "rd:%04X:%04X" % (h, t)
            if st.gen == 2 and st.chance(1, 3):
                x += "/s800"
            elif st.chance(1, 3):
                x += "/s%d" % st.pick([800, 801, 1500, 5000, 20000] if st.chance(1, 4) else [800, 801, 1500, 5000])
            s.append(x)
        elif kind == "short":
            s.append("short:%d" % st.pick([50, 100, 250, 399, 400]))
        else:
            s.append("idle:%d" % st.pick([1, 100, 700]))
    if not reads:
        s.append("rd:%04X:%04X" % (st.below(1 << 16), st.below(1 << 16)))
    sw = ["gap=%d" % st.pick([100, 250, 2000, 5000])] if st.chance(1, 2) else []
    return " ".join([key, "sensor"] + s + sw + ["--want", "pass"])


def rows(seed, proto, n, prefix="R", gen=1):
    if proto not in ("swim", "am230x"):
        raise ValueError(f"proto {proto!r}")
    if gen not in (1, 2):
        raise ValueError(f"generator {gen!r}")
    st = Stream(seed, proto, gen)
    mod, gen = (d3swim_spec, swim_row) if proto == "swim" else (d3am_spec, am_row)
    out = []
    while len(out) < n:
        line = gen(st, f"{prefix}{len(out):03d}")
        try:
            mod.parse_row(line)
        except ValueError:
            continue                           # outside the grammar: the next draw of the same stream
        out.append(line)
    return out


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", required=True)
    ap.add_argument("--proto", required=True, choices=("swim", "am230x"))
    ap.add_argument("--n", type=int, required=True)
    ap.add_argument("--prefix", default="R")
    ap.add_argument("--gen", type=int, default=1, choices=(1, 2))
    a = ap.parse_args(argv)
    print("\n".join(rows(a.seed, a.proto, a.n, a.prefix, a.gen)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
