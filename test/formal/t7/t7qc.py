#!/usr/bin/env python3
"""W7-F4 T7 (role 壬, 2026-12-12; test/formal/props/t7.md): the QuickCheck part T7-QC and the decoder side of the bounded
part T7-B, against the OCaml decoder `ditto` (tools/ditto; a black box: its README and the usage comment of ditto_cli.ml
only). Written from docs/specs/tape.md §4.3-4.4, §5 (C1-C9 of §5.8, the outline §5.9), §6.1; nothing from tools/ditto.

  t7qc.py qc    --ditto EXE --out DIR [--n N] [--seed S]   generate legal STREAM tapes (T7-QC-ACC) and one-word mutants
                                                          that break exactly one rule (T7-QC-REJ); run `ditto decode`
  t7qc.py bench --ditto EXE --dir DIR                      decode the words of t7_bench.exe's runs; compare the decoder's
                                                          summary with the bench's reference; name the covers reached
Output: one line per case "T7QC OK|BAD ...", "T7B OK|BAD ...", covers "T7COVER <name> <count> <where>", and a summary
line "T7QC SUMMARY ok= bad=" / "T7B SUMMARY ok= bad=". Exit 0 iff bad = 0.
Each generated tape is also written as DIR/<case>.words (hex, one word per line) and DIR/<case>.exp (JSON: per tape
the expected summary, the M changes, the OPs and the checkpoint cycles), for `ditto check` once its trace format is
known (STATUS, T7 method)."""
import argparse
import json
import os
import random
import re
import subprocess
import sys

DESIGN_ID = 0x1234ABCD
SCRUB = 256  # isa SCRUB_CYCLES: no OP before it (L2), so the generator puts no HOST_OP there (encoder-producible)
PAIRS = [(a, b) for a in range(13) for b in range(13) if a != b]


def popcount(x):
    return bin(x).count("1")


def pair_payload(p):  # §5.7: [9] PEN, [7:4] a, [3:0] b; PEN = 0 => 0
    return 0 if p is None else 0x200 | (p[0] << 4) | p[1]


class Tape:
    """One STREAM tape built record by record with the encoder's rules (§4.4, §5.2-5.7, §6.1; CNT(R) = 0)."""

    def __init__(self, rng, feat):
        self.rng, self.feat = rng, feat
        self.w = []          # words
        self.recs = []       # (index of word 0, kind, cycle, extra)
        self.c_last = 0      # cycle of the previous timed record
        self.m = 0
        self.pair = None
        self.hosts = []      # cycles of host records
        self.pt = 12
        self.next_cp = 1 << 12
        self.cnt = dict(SHORT_PIN=0, LONG_PIN=0, HOST_OP=0, CHECKPOINT=0, MARK=0, PAIR=0, OVERFLOW=0)
        self.mch, self.ops, self.cps, self.marks, self.pairs = [], [], [], [], []
        self.end = None      # ("closed", e) | ("overflow", c_o) | ("truncated", last)
        self.cyc_pin = self.cyc_host = -1
        self.add("RESET", 0, [0xE001, DESIGN_ID >> 16, DESIGN_ID & 0xFFFF])
        self.add("LONG0", 0, [0x8000, 0])
        self.mch.append((0, 0))

    def add(self, kind, c, words, extra=None):
        self.recs.append((len(self.w), kind, c, extra))
        self.w += words

    def f(self, name):
        self.feat[name] = self.feat.get(name, 0) + 1

    def pin(self, c, delta):
        i = c - self.c_last
        assert delta and i >= 1 and c <= self.next_cp
        new = self.m ^ delta
        pm = None if self.pair is None else (1 << self.pair[0]) | (1 << self.pair[1])
        if popcount(delta) == 1 and i <= 2047:
            k = delta.bit_length() - 1
            self.add("SHORT_PIN", c, [(k << 11) | i])
            self.cnt["SHORT_PIN"] += 1
            self.f("C2 SHORT_PIN interval 1" if i == 1 else "C3 popcount 1 at I = 2047" if i == 2047 else "SHORT_PIN")
            if k == 12 and i == 2047:
                self.f("C2 last legal SHORT_PIN payload (code 12, interval 2047)")
            elif k == 12:
                self.f("C2 SHORT_PIN code 12")
        elif pm is not None and delta == pm and i <= 2047:
            self.add("SHORT_PIN", c, [(13 << 11) | i])
            self.cnt["SHORT_PIN"] += 1
            self.f("C-PIN13 SHORT_PIN code 13")
            if i == 2047:
                self.f("C3 popcount 2 (pair) at I = 2047")
        else:
            self.add("LONG_PIN", c, [0x8000 | new, i])
            self.cnt["LONG_PIN"] += 1
            if i >= 2048:
                self.f("C-LONG2048 LONG_PIN after an interval >= 2048")
                if popcount(delta) == 1 and i == 2048:
                    self.f("C3 popcount 1 at I = 2048")
                if pm is not None and delta == pm and i == 2048:
                    self.f("C3 popcount 2 (pair) at I = 2048")
            elif popcount(delta) == 2 and i == 2047:
                self.f("C3 popcount 2 (not the pair) at I = 2047")
            if new == 0x1FFF:
                self.f("C2 LONG_PIN M = 0x1FFF")
        self.m = new
        self.mch.append((c, new))
        self.c_last = c
        self.cyc_pin = c

    def host(self, c, kind, rng):
        i = c - self.c_last
        assert i >= 0 and (i > 0 or self.cyc_pin == c) and c <= self.next_cp
        assert not self.hosts or c - self.hosts[-1] >= 4
        assert len(self.hosts) < 2 or c - self.hosts[-2] >= 64
        if i == 0:
            self.f("C4 host record with interval 0 after the pin record of its cycle")
        if self.hosts and c - self.hosts[-1] == 4:
            self.f("C4 host records exactly 4 cycles apart")
        if kind == "HOST_OP":
            t, a, d = rng.randrange(8), rng.randrange(1024), rng.randrange(65536)
            if rng.random() < 0.05:
                t, a, d = 7, 0x3FF, 0xFFFF
            if (t, a, d) == (7, 0x3FF, 0xFFFF):
                self.f("C2 HOST_OP all fields at their maximum")
            self.add("HOST_OP", c, [0xA000 | (t << 10) | a, d, i])
            self.cnt["HOST_OP"] += 1
            self.ops.append((c, t, a, d))
        elif kind == "MARK":
            tag = rng.randrange(65536)
            self.add("MARK", c, [0xE800, tag, i])
            self.cnt["MARK"] += 1
            self.marks.append((c, tag))
            self.f("C-CTL-MARK")
        else:
            cur = self.pair
            new = cur
            while new == cur:
                new = None if rng.random() < 0.3 else rng.choice(PAIRS)
            self.add("PAIR", c, [0xF400 | pair_payload(new), i], extra=pair_payload(cur))
            self.cnt["PAIR"] += 1
            self.pairs.append((c, pair_payload(new)))
            self.f("C9 PAIR that changes the setting")
            self.f("C-CTL-PAIR")
            self.pair = new  # in effect from the next cycle; nothing later in this cycle is a pin record
        self.hosts.append(c)
        self.c_last = c
        self.cyc_host = c

    def checkpoint(self, rng):
        c = self.next_cp
        pn = self.pt if rng.random() < 0.7 else rng.randrange(8, 16)
        seq = (c >> self.pt) & 63
        self.add("CHECKPOINT", c, [0xC000 | ((self.pt - 8) << 9) | ((pn - 8) << 6) | seq, rng.randrange(65536),
                                   rng.randrange(65536)], extra=(self.pt, pn))
        self.cnt["CHECKPOINT"] += 1
        self.cps.append(c)
        if pn != self.pt:
            self.f("C-PCP CHECKPOINT with P_next != P_this")
        if self.cyc_pin == c:
            self.f("C5 pin record exactly at the scheduled cycle")
        if self.cyc_pin == c and self.cyc_host == c:
            self.f("C8 pin + host + CHECKPOINT in one cycle")
        if c == 4096 and len(self.cps) == 1:
            self.f("C-FIRSTCP first scheduled STREAM CHECKPOINT at cycle 4096 (CNT = 4096)")
        self.c_last = c
        self.pt = pn
        self.next_cp = ((c >> pn) + 1) << pn

    def close(self, e, rng):
        assert e > self.c_last and e <= self.next_cp
        if e == self.next_cp:
            self.f("C5 RECCLOSE in a scheduled cycle (its CHECKPOINT not in the tape)")
        self.add("FORCED", None, [0xD000, rng.randrange(65536), rng.randrange(65536)])
        self.add("TAPE_END", e, [0xF000, e - self.c_last])
        self.end = ("closed", e)
        self.f("C6 closing RECCLOSE (forced CHECKPOINT, TAPE_END 00)")
        self.f("C-CTL-TAPE_END")

    def overflow(self, co, rng):
        assert co > self.c_last and co <= self.next_cp
        self.add("OVERFLOW", co, [0xEC00, co - self.c_last])
        self.cnt["OVERFLOW"] += 1
        self.add("FORCED", None, [0xD000, rng.randrange(65536), rng.randrange(65536)])
        self.add("TAPE_END", co, [0xF001, 0])
        self.end = ("overflow", co)
        self.f("C6 closing after OVERFLOW (forced CHECKPOINT, TAPE_END 01 interval 0)")
        self.f("C-CTL-OVERFLOW")
        self.f("C-CTL-TAPE_END")

    def exp(self):
        return dict(words=len(self.w), counts=self.cnt, end=self.end, mch=self.mch, ops=self.ops, cps=self.cps,
                    marks=self.marks, pairs=self.pairs)


def gen_tape(rng, feat):
    t = Tape(rng, feat)
    t.f("C-CTL-RESET")
    r = rng.random()
    length = (rng.randrange(40, 4000) if r < 0.2 else 4096 if r < 0.3 else rng.randrange(4097, 20000) if r < 0.85
              else rng.randrange(20000, 90000))
    mode = rng.choices(["closed", "overflow", "truncated"], [0.75, 0.15, 0.10])[0]
    pin_rate = rng.choice([20, 60, 200, 800])
    host_rate = rng.choice([100, 400, 2000])
    while True:
        # the next pin change, host record and end, drawn after every record (memoryless)
        g = rng.random()
        gp = (1 if g < 0.08 else 2047 if g < 0.14 else 2048 if g < 0.20 else rng.randrange(2049, 9000) if g < 0.24
              else 1 + int(rng.expovariate(1 / pin_rate)))
        tp = t.c_last + gp
        hmin = max(t.c_last + (0 if t.cyc_pin == t.c_last and t.cyc_host != t.c_last else 1),
                   (t.hosts[-1] + 4) if t.hosts else 40, (t.hosts[-2] + 64) if len(t.hosts) > 1 else 0, 40)
        th = max(hmin, t.c_last + 1 + int(rng.expovariate(1 / host_rate)))
        if t.hosts and rng.random() < 0.1:
            th = max(hmin, t.hosts[-1] + 4)
        if rng.random() < 0.08:
            tp = max(tp, t.c_last + 1)
            th = tp if tp >= hmin else th
        if rng.random() < 0.08:
            tp = t.next_cp
            if rng.random() < 0.5 and t.next_cp >= hmin:
                th = t.next_cp
        if th == t.c_last and not (t.cyc_pin == t.c_last and t.cyc_host != t.c_last):
            th = t.c_last + 1
        nxt = min(tp, th, t.next_cp, max(length, t.c_last + 1))
        if nxt >= length and nxt <= t.next_cp and nxt > t.c_last:
            if mode == "closed":
                t.close(nxt, rng)
            elif mode == "overflow":
                t.overflow(nxt, rng)
            else:
                t.end = ("truncated", t.c_last)
                t.f("C6/C7 truncated tape (no closing)")
            return t
        c = nxt
        did_pin = False
        if tp == c and c > t.c_last:
            d = rng.random()
            if d < 0.55:
                delta = 1 << rng.randrange(13)
            elif d < 0.75 and t.pair is not None:
                delta = (1 << t.pair[0]) | (1 << t.pair[1])
            elif d < 0.85:
                a, b = rng.choice(PAIRS)
                delta = (1 << a) | (1 << b)
            else:
                delta = rng.randrange(1, 1 << 13)
            if rng.random() < 0.02:
                delta = t.m ^ 0x1FFF if t.m != 0x1FFF else 1
            t.pin(c, delta)
            did_pin = True
        if th == c and c >= hmin and (c > t.c_last or did_pin):
            k = rng.random()
            kind = "PAIR" if k < 0.15 else "MARK" if k < 0.3 else "HOST_OP"
            if kind == "HOST_OP" and c < SCRUB + 4:
                kind = "MARK"
            t.host(c, kind, rng)
        if c == t.next_cp:
            t.checkpoint(rng)


SUM_RX = re.compile(r"(\d+) words.*?(closed|truncated|overflow\w*)?.*?e = (\d+)")


def decode(ditto, path):
    p = subprocess.run([ditto, "decode", path], capture_output=True, text=True, timeout=120)
    return p.returncode, (p.stdout + p.stderr).strip()


def parse_summary(line):
    d = {}
    for k in ("SHORT_PIN", "LONG_PIN", "HOST_OP", "MARK", "PAIR", "OVERFLOW"):
        m = re.search(r"\b%s (\d+)" % k, line)
        if m:
            d[k] = int(m.group(1))
    m = re.search(r"CHECKPOINT (\d+) \+ forced (\d+)", line)
    if m:
        d["CHECKPOINT"], d["forced"] = int(m.group(1)), int(m.group(2))
    for k, v in re.findall(r"\b(\w+) = (\d+)", line):  # e = N (closed), and whatever key an OVERFLOW tape prints
        d.setdefault(k, int(v))
    return d


def end_of(s):
    """the first cycle not covered: e of a closed tape; for an OVERFLOW tape the decoder's value under e or c_o"""
    for k in ("e", "c_o", "co"):
        if k in s:
            return s[k]
    return None


TRACE_HEAD = "# ditto trace 1: C V M OP Q per cycle (tools/ditto/trace.ml)\n# written by test/formal/t7/t7qc.py (W7-F4)\n"


def write_trace(path, n, m_of, op_of):
    """the trace format of `ditto record` (learned from its output, run w7f4-r2t7a): '#' lines, 'period P', 'cycles N',
    then per cycle 'C V M OP Q' (C decimal; V, M 4 hex; OP '-' or 'type.addr.data' = 1 digit, 3 hex, 4 hex; Q 12 hex).
    `ditto check` compares M and OP; V is written as M and Q as 0 (neither is compared by check, README usage)."""
    with open(path, "w") as f:
        f.write(TRACE_HEAD + "period 20\ncycles %d\n" % n)
        for c in range(n):
            m = m_of(c)
            f.write("%d %04X %04X %s 000000000000\n" % (c, m, m, op_of(c)))


def dcheck(ditto, words, trace):
    p = subprocess.run([ditto, "check", words, trace], capture_output=True, text=True, timeout=600)
    return p.returncode, (p.stdout + p.stderr).strip()


def qc_trace(t, path, mch=None):
    mch = sorted(mch if mch is not None else t.mch)
    ops = {c: "%d.%03X.%04X" % (ty, ad, da) for c, ty, ad, da in t.ops}
    j = [0]

    def m_of(c):
        while j[0] + 1 < len(mch) and mch[j[0] + 1][0] <= c:
            j[0] += 1
        return mch[j[0]][1]
    write_trace(path, t.end[1], m_of, lambda c: ops.get(c, "-"))


def write_words(path, words):
    with open(path, "w") as f:
        f.write("".join("%04X\n" % w for w in words))


def check_acc(ditto, out, name, tapes):
    path = os.path.join(out, name + ".words")
    words = [w for t in tapes for w in t.w]
    write_words(path, words)
    with open(os.path.join(out, name + ".exp"), "w") as f:
        json.dump([t.exp() for t in tapes], f)
    rc, txt = decode(ditto, path)
    lines = [ln for ln in txt.splitlines() if ln.startswith("decode: tape")]
    why = []
    if rc != 0 or "NON-CANONICAL" in txt:
        why.append("rejected rc=%d: %s" % (rc, txt[:300]))
    elif len(lines) != len(tapes):
        why.append("%d tape lines for %d tapes: %s" % (len(lines), len(tapes), txt[:300]))
    else:
        for t, ln in zip(tapes, lines):
            s = parse_summary(ln)
            for k, v in t.cnt.items():
                if s.get(k) != v:
                    why.append("%s decoded %s, encoded %d" % (k, s.get(k), v))
            if t.end[0] == "overflow" and not NOTED.get("ovf"):
                NOTED["ovf"] = 1
                print("T7QC NOTE the decoder's summary of an OVERFLOW tape: %s" % ln[:300], flush=True)
            if t.end[0] in ("closed", "overflow"):
                if end_of(s) != t.end[1]:
                    why.append("end decoded %s, encoded %d (%s)" % (end_of(s), t.end[1], ln[:200]))
                if s.get("forced") != 1:
                    why.append("forced decoded %s" % s.get("forced"))
    # the per-cycle comparison (T7-QC-ACC; tape:423-424): `ditto check` on the first tape against its encoded trace
    if not why and CHECK.get("on") and tapes[0].end[0] in ("closed", "overflow") and tapes[0].end[1] <= 40000:
        w1 = os.path.join(out, name + "_t1.words")
        tr = os.path.join(out, name + ".trace")
        write_words(w1, tapes[0].w)
        qc_trace(tapes[0], tr)
        rc, ctxt = dcheck(ditto, w1, tr)
        CHECK["n"] = CHECK.get("n", 0) + 1
        if rc != 0:
            why.append("ditto check rc=%d: %s" % (rc, ctxt[:300]))
        os.remove(tr)
    return not why, "; ".join(why) or (lines[0][:160] if lines else txt[:160])


NOTED, CHECK = {}, {}


# T7-QC-REJ: one word of a legal tape changed so that exactly one rule breaks; expected: rejected at that word
def mutants(t, rng, two=None):
    out = []
    recs = t.recs
    w = t.w

    def mk(rule, idx, new, why, alt=()):
        m = list(w) + (list(two.w) if two else [])
        m[idx] = new
        out.append((rule, idx, m, why, alt))

    out_rules = []
    mk("C1", 0, 0x0801, "tape starts with a SHORT_PIN")
    mk("C1", 0, 0xE002, "TAPE_FORMAT 0x002 (the decoder's format is 0x001)")
    shorts = [r for r in recs if r[1] == "SHORT_PIN"]
    nopair_shorts = []
    pair_now = None
    for r in recs:
        if r[1] == "PAIR":
            pair_now = w[r[0]] & 0x3FF
        if r[1] == "SHORT_PIN" and not pair_now:
            nopair_shorts.append(r)
    if shorts:
        r = rng.choice(shorts)
        mk("C2", r[0], (14 << 11) | (w[r[0]] & 0x7FF), "SHORT_PIN code 14")
        mk("C2", r[0], (15 << 11) | (w[r[0]] & 0x7FF), "SHORT_PIN code 15")
        mk("C2", r[0], w[r[0]] & 0x7800, "SHORT_PIN interval 0")
        mk("C2", r[0], 0x0000, "word 0x0000")
        mk("C2", r[0], 0xFFFF, "word 0xFFFF")
    if nopair_shorts:
        r = rng.choice(nopair_shorts)
        mk("C2", r[0], (13 << 11) | (w[r[0]] & 0x7FF), "SHORT_PIN code 13 while no pair is configured")
    marks = [r for r in recs if r[1] == "MARK"]
    if marks:
        r = rng.choice(marks)
        mk("C2", r[0], 0xF800, "reserved CONTROL subtype 110")
        mk("C2", r[0], 0xE801, "MARK payload bit 0 set (must be zero)")
    pairs = [r for r in recs if r[1] == "PAIR"]
    if pairs:
        r = rng.choice(pairs)
        cur = r[3]
        bad = next(0x200 | (a << 4) | a for a in range(13) if (0x200 | (a << 4) | a) != cur)
        mk("C2", r[0], 0xF400 | bad, "PAIR payload with a = b")
        mk("C9", r[0], 0xF400 | cur, "PAIR payload equal to the setting in effect")
    longs = [r for r in recs if r[1] == "LONG_PIN"]
    if longs:
        r = rng.choice(longs)
        prev = max((x for x in t.mch if x[0] < r[2]), key=lambda x: x[0])[1]
        mk("C3", r[0], 0x8000 | prev, "LONG_PIN with M unchanged (delta 0)")
        if w[r[0] + 1] <= 2047:
            mk("C3", r[0], 0x8000 | (prev ^ 1), "LONG_PIN for a one-bit change at I <= 2047")
    hops = [r for k, r in enumerate(recs) if k > 0 and r[1] in ("HOST_OP", "MARK")
            and recs[k - 1][1] not in ("SHORT_PIN", "LONG_PIN")]
    if hops:
        r = rng.choice(hops)
        mk("C4", r[0] + 2, 0, "host record interval 0 not after a pin record of its cycle", alt=(r[0], "C8"))
    for k in range(1, len(recs)):
        a, b = recs[k - 1], recs[k]
        if a[1] in ("HOST_OP", "MARK", "PAIR") and b[1] in ("HOST_OP", "MARK"):
            mk("C4", b[0] + 2, 2, "host record 2 cycles after the previous host record", alt=(b[0],))
            break
    cps = [r for r in recs if r[1] == "CHECKPOINT"]
    if cps:
        r = rng.choice(cps)
        x = w[r[0]]
        mk("C5", r[0], (x & ~63) | (((x & 63) + 1) & 63), "CHECKPOINT sequence field + 1")
        pt = (x >> 9) & 7
        mk("C5", r[0], (x & ~(7 << 9)) | (((pt + 1) & 7) << 9), "CHECKPOINT P_this != the previous P_next")
    te = [r for r in recs if r[1] == "TAPE_END"]
    if te:
        mk("C6", te[0][0], 0xEC00, "OVERFLOW after a forced CHECKPOINT (TAPE_END expected)")
    if two is not None:
        mk("C7", len(w), 0x0801, "a SHORT_PIN after TAPE_END (a new tape must start with an origin record)",
           alt=(len(w), "C1"))
    return out


def run_qc(a):
    rng = random.Random(a.seed)
    os.makedirs(a.out, exist_ok=True)
    feat = {}
    ok = bad = 0
    nrej = {}
    for k in range(a.n):
        t1 = gen_tape(rng, feat)
        tapes = [t1]
        if t1.end[0] != "truncated" and rng.random() < 0.1:
            tapes.append(gen_tape(rng, feat))
            feat["C7 a second tape after TAPE_END"] = feat.get("C7 a second tape after TAPE_END", 0) + 1
        name = "qc%05d" % k
        good, msg = check_acc(a.ditto, a.out, name, tapes)
        ok, bad = ok + good, bad + (not good)
        if not good or k < 3:
            print("T7QC %s %s ACC %s" % ("OK " if good else "BAD", name, msg), flush=True)
        if k % 10 == 0 and t1.end[0] != "truncated":
            two = tapes[1] if len(tapes) > 1 else None
            for j, (rule, idx, words, why, alt) in enumerate(mutants(t1, rng, two)):
                p = os.path.join(a.out, "%s_rej%02d.words" % (name, j))
                write_words(p, words)
                rc, txt = decode(a.ditto, p)
                m = re.search(r"NON-CANONICAL word (\d+) \(0x[0-9A-Fa-f]+\): (C\d)", txt)
                got_i, got_r = (int(m.group(1)), m.group(2)) if m else (None, None)
                okk = got_i is not None and (got_i == idx or got_i in [x for x in alt if isinstance(x, int)])
                lab = "" if got_r == rule or got_r in alt else " label %s (expected %s)" % (got_r, rule)
                nrej[rule] = nrej.get(rule, 0) + 1
                ok, bad = ok + okk, bad + (not okk)
                if not okk or k < 30 or lab:
                    print("T7QC %s %s REJ %s word %d (%s): ditto: %s%s" % ("OK " if okk else "BAD", name, rule, idx, why,
                                                                          txt.splitlines()[0][:200] if txt else "-", lab),
                          flush=True)
    if CHECK.get("on"):
        print("T7QC ditto check run on %d tapes (closed or OVERFLOW, first tape of the file, e <= 40000)" % CHECK.get("n", 0))
        # minimum example "pin 13 misread" (t7.md; v1:254) on the comparison: a tape with a SHORT_PIN 13, its trace
        # with only one of the two pair bits changed in that cycle; `ditto check` must report the mismatch (rc 1)
        nme = 0
        for k in range(200000):
            t = gen_tape(rng, {})
            r13 = [r for r in t.recs if r[1] == "SHORT_PIN" and t.w[r[0]] >> 11 == 13]
            if t.end[0] != "closed" or not r13 or t.end[1] > 40000:
                continue
            cx = r13[0][2]
            pr = [x for x in t.recs if x[1] == "PAIR" and x[2] < cx][-1]
            pb = t.w[pr[0]] & 15
            mch = [(c, v ^ (1 << pb)) if c == cx else (c, v) for c, v in t.mch]
            w1, tr = os.path.join(a.out, "me13.words"), os.path.join(a.out, "me13.trace")
            write_words(w1, t.w)
            qc_trace(t, tr, mch)
            rc, ctxt = dcheck(a.ditto, w1, tr)
            rc0, _ = (dcheck(a.ditto, w1, (qc_trace(t, tr + "0"), tr + "0")[1]))
            good = rc == 1 and rc0 == 0
            ok, bad = ok + good, bad + (not good)
            print("T7QC %s ME pin-13 misread: SHORT_PIN 13 at cycle %d, trace with pair bit %d only: ditto check rc=%d "
                  "(%s); the true trace rc=%d" % ("OK " if good else "BAD", cx, pb, rc, ctxt.splitlines()[0][:200] if
                                                   ctxt else "-", rc0), flush=True)
            nme += 1
            if nme >= 3:
                break
    for name in sorted(feat):
        print("T7COVER %-70s %6d generator" % (name, feat[name]))
    print("T7QC rejection cases per rule: %s" % " ".join("%s=%d" % kv for kv in sorted(nrej.items())))
    print("T7QC SUMMARY ok=%d bad=%d" % (ok, bad))
    return 0 if bad == 0 else 1


# ---- T7-B: the words of the RTL runs (t7_bench.exe) ----
LEN = {0: 1, 4: 2, 5: 3, 6: 3}


def tokenize(words):
    """record boundaries from the prefix code (§5.1) and the lengths of §5.2-5.7 (for naming covers only)."""
    i, out = 0, []
    while i < len(words):
        x = words[i]
        if x >> 15 == 0:
            n, kind = 1, "SHORT_PIN"
        else:
            p = x >> 13
            if p == 4:
                n, kind = 2, "LONG_PIN"
            elif p == 5:
                n, kind = 3, "HOST_OP"
            elif p == 6:
                n, kind = 3, "CHECKPOINT"
            else:
                st = (x >> 10) & 7
                kind = ["RESET", "ARM", "MARK", "OVERFLOW", "TAPE_END", "PAIR", "R6", "R7"][st]
                n = 3 if st <= 2 else 2
        out.append((i, kind, words[i:i + n]))
        i += n
    return out


def run_bench(a):
    ok = bad = 0
    cov = {}
    runs = sorted(f[:-6] for f in os.listdir(a.dir) if f.endswith(".words"))
    if not [r for r in runs if not r.startswith("me_")] or not [r for r in runs if r.startswith("me_")]:
        bad += 1  # no bench run, or no minimum-example run: never a green summary (r2t7b: the bench did not build)
        print("T7B BAD the bench directory holds %d runs (%s): a run or the minimum example is missing" % (len(runs),
                                                                                                     " ".join(runs)))
    for r in runs:
        words = [int(x, 16) for x in open(os.path.join(a.dir, r + ".words")).read().split()]
        ref = [ln.split() for ln in open(os.path.join(a.dir, r + ".ref"))]
        frames = [ln.rstrip("\n").split(None, 2) for ln in open(os.path.join(a.dir, r + ".frames"))]
        me = r.startswith("me_")
        rc, txt = decode(a.ditto, os.path.join(a.dir, r + ".words"))
        lines = [ln for ln in txt.splitlines() if ln.startswith("decode: tape")]
        why = []
        if rc != 0 or "NON-CANONICAL" in txt or len(lines) != 1:
            why.append("decoder: rc=%d %s" % (rc, txt[:300]))
            s = {}
        else:
            s = parse_summary(lines[0])
        e = end_of(s)
        if s:
            print("T7B NOTE %s decoder: %s" % (r, lines[0][:300]), flush=True)
        if e is not None:
            nop = sum(1 for x in ref if int(x[0]) < e and x[2] == "1")
            if s.get("HOST_OP") != nop:
                why.append("HOST_OP decoded %s, OP-bus cycles before e %d" % (s.get("HOST_OP"), nop))
            nmark = sum(1 for f in frames if f[2] == "MARK")
            if s.get("MARK") != nmark:
                why.append("MARK decoded %s, MARK frames %d" % (s.get("MARK"), nmark))
            npair = sum(1 for f in frames if f[2] in ("RECCFG pair", "RECCFG pair off", "RECCFG pair on"))
            if s.get("PAIR") != npair:
                why.append("PAIR decoded %s, pair-changing RECCFG frames %d" % (s.get("PAIR"), npair))
            rcl = [f for f in frames if f[2] == "RECCLOSE"]
            if rcl and not (int(rcl[0][0]) <= e <= int(rcl[0][1])):
                why.append("e = %d outside the RECCLOSE frame %s-%s" % (e, rcl[0][0], rcl[0][1]))
            if e < 4102 and r != "full":
                why.append("tape shorter than 4102 cycles (e = %d)" % e)
            if CHECK.get("on"):
                tr = os.path.join(a.dir, r + ".trace")
                refd = {int(x[0]): x for x in ref}
                write_trace(tr, e, lambda c: int(refd[c][1], 16), lambda c: "-" if refd[c][2] == "0" else
                            "%d.%s.%s" % (int(refd[c][3]), refd[c][4], refd[c][5]))
                rc2, ctxt = dcheck(a.ditto, os.path.join(a.dir, r + ".words"), tr)
                if rc2 != 0:
                    why.append("ditto check rc=%d: %s" % (rc2, ctxt[:300]))
                else:
                    print("T7B NOTE %s ditto check rc=0: %s" % (r, ctxt.splitlines()[0][:200] if ctxt else "-"), flush=True)
        else:
            why.append("no end cycle in the decoder's summary")
        if me:
            # red only by the decoder (a rejection) or by `ditto check` (a mismatch), not by this script's own counts
            good = any(x.startswith("decoder:") or x.startswith("ditto check") for x in why)
            ok, bad = ok + good, bad + (not good)
            print("T7B %s %s (minimum example, must be red) %s" % ("OK " if good else "BAD", r, "; ".join(why)[:400]
                                                                 or "no mismatch found"), flush=True)
            continue
        toks = tokenize(words)
        first_cp = True
        for k, (i, kind, ws) in enumerate(toks):
            if kind == "SHORT_PIN" and (ws[0] >> 11) == 13:
                cov.setdefault("C-PIN13", r)
            if kind == "LONG_PIN" and len(ws) > 1 and ws[1] >= 2048:
                cov.setdefault("C-LONG2048", r)
            if kind == "CHECKPOINT" and not (ws[0] >> 12) & 1:
                pt, pn = 8 + ((ws[0] >> 9) & 7), 8 + ((ws[0] >> 6) & 7)
                if pn != pt:
                    cov.setdefault("C-PCP", r)
                if first_cp and pt == 12 and (ws[0] & 63) == 1 and not why:
                    cov.setdefault("C-FIRSTCP (first scheduled CHECKPOINT at CNT 4096, accepted by the decoder: C5)", r)
                first_cp = False
            if kind in ("RESET", "MARK", "OVERFLOW", "TAPE_END", "PAIR", "ARM"):
                cov.setdefault("C-CTL-" + kind, r)
        good = not why
        ok, bad = ok + good, bad + (not good)
        print("T7B %s %s words=%d cycles=%d %s" % ("OK " if good else "BAD", r, len(words), len(ref),
                                                  "; ".join(why) or lines[0][:200]), flush=True)
    for name in ("C-PIN13", "C-LONG2048", "C-PCP", "C-CTL-RESET", "C-CTL-ARM", "C-CTL-MARK", "C-CTL-OVERFLOW",
                 "C-CTL-TAPE_END", "C-CTL-PAIR"):
        print("T7COVER %-70s %s" % (name, ("reached in run " + cov[name]) if name in cov else "NOT REACHED"))
    for name in cov:
        if name.startswith("C-FIRSTCP"):
            print("T7COVER %-70s reached in run %s" % (name, cov[name]))
    print("T7B SUMMARY ok=%d bad=%d" % (ok, bad))
    return 0 if bad == 0 else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["qc", "bench"])
    ap.add_argument("--ditto", required=True)
    ap.add_argument("--out")
    ap.add_argument("--dir")
    ap.add_argument("--n", type=int, default=2000)
    ap.add_argument("--seed", type=int, default=20261212)
    ap.add_argument("--check", action="store_true", help="also run `ditto check` against the per-cycle trace")
    a = ap.parse_args()
    CHECK["on"] = a.check
    return run_qc(a) if a.what == "qc" else run_bench(a)


if __name__ == "__main__":
    sys.exit(main())
