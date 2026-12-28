#!/usr/bin/env python3
"""W11-JUDGE-D2 random rows (PROFILE.md §4.1; fix 2): legal rows of the two row grammars (§2.8, §3.9), drawn from a
seed, written as a list file the bench runs like any other list.

  randrows.py --proto sd|iec --seed HEX --n N [--max-cycles M] [--gen 1|2] [--out FILE]

- Deterministic in the seed: the same arguments give the same bytes (the generator is SHA-256 in counter mode;
  nothing of the machine, the time or Python's own random module enters).
- Legal by construction: every row is parsed by the list parser and run through the specification model
  (sd_spec.expect / iec_spec.expect); the expected outcome of a row is the model's, as for every other row (no
  --want: a right chip passes).
- Never a behaviour the sources leave undefined or the profile makes optional (PROFILE §5): SD: no wrong index,
  transmission, start or end bit in a response, nothing wrong in an R2, no OCR bit changed but the busy bit, no
  gap outside 2 to 64, no CMD7 / CMD13; serial bus: no data byte to a device that does not listen, no missing
  acknowledge, no silent talker, no turnaround without TALK to the device, device times inside the ranges the
  mandatory rows use (the Guide's table), EOI on the last data byte and only there.
- A bound on a row's length: the reference master's duration D of the row (cycles after START) is at most M
  (default: sd 450,000, iec 700,000); a row over it is drawn again.
The draws are weighted so that every state and event the specification model has for these rows is reached within
a few dozen rows (d2enum.py prints which classes a list reaches).

Generations (list repair 2, 2026-12-23). --gen 1 is the generator of FINAL c4bc27d11, kept draw for draw: a seed
gives the rows it gave then, byte for byte (the head line too). --gen 2 is the default: the same seed gives OTHER
rows. What generation 2 draws that generation 1 did not, or hardly (the second blind round: voltage 1001 in 0 of
500 rows, two TALK turns of two or more bytes in 6 of 500, T_F never above 990 us):
- SD: the voltage echo 1001 in about one of 40 rows (the wrong voltage is drawn three times as often, and 1001,
  the value a 3-bit or 2-bit compare takes for 0001, four times in 18); 5, 8 and 12 busy rounds (up to 13 rounds
  of CMD55 + ACMD41), so that a fault can sit in any round up to the thirteenth;
- serial bus: one row in four is two TALK turns with the device, of two bytes (three now and then), where the
  length bound allows; a talker of up to 7 bytes; the device's T_F up to 999 us (IEC_T; at 1000 us the chip's own
  wait of C8 ends in the same instant and the sources do not say who wins).
Standard library plus the judge's own modules."""
import argparse
import hashlib
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import iec_spec  # noqa: E402
import iec_synth  # noqa: E402
import sd_spec  # noqa: E402
import sd_synth  # noqa: E402

MAX_CYCLES = {"sd": 450_000, "iec": 700_000}
# serial bus device times (us): (switch, low, high): the extremes of the mandatory rows C07 to C09 (PROFILE §3.6;
# PRG "Serial bus timing": T_AT max 1000, T_F max 1000, T_YE min 200, T_EI min 60, T_NE max 200, T_RY max 60,
# T_S min 20, T_V min 60 for an external talker, T_BB min 100, T_FR min 60)
IEC_T_GEN1 = (("tat", 0, 990), ("th", 0, 3000), ("tf", 0, 990), ("tye", 200, 600), ("tei", 60, 400),
              ("tdc", 0, 800), ("tda", 80, 800), ("tne", 0, 190), ("try", 0, 60), ("ts", 20, 200), ("tv", 60, 200),
              ("tbb", 100, 1500), ("tfr", 60, 600))
# generation 2: T_F up to 999 us (C8: up to 1000 us; the tester's row tf=999 is green on a right chip)
IEC_T = tuple((n, lo, 999 if n == "tf" else hi) for n, lo, hi in IEC_T_GEN1)
GENS = (1, 2)


class Rng:
    """SHA-256 in counter mode over 'proto:seed'"""

    def __init__(self, proto, seed):
        self.key, self.n = f"{proto}:{seed.lower()}".encode(), 0

    def below(self, n):
        lim = (1 << 64) - ((1 << 64) % n)
        while True:
            h = hashlib.sha256(self.key + b":" + str(self.n).encode()).digest()
            self.n += 1
            v = int.from_bytes(h[:8], "big")
            if v < lim:
                return v % n

    def rng(self, a, b):
        return a + self.below(b - a + 1)

    def pick(self, seq):
        return seq[self.below(len(seq))]

    def chance(self, num, den):
        return self.below(den) < num


def sd_bad(r, ver, busy, gen=1):
    """one response fault the sources define the host's answer to (PROFILE §2.4 H8, H9; §2.5), or none"""
    rounds = busy + 1
    kinds = ["", "", "", "", "none55", "none41", "none2", "none3", "crc55", "crc3", "bit55", "bit3", "busybit",
             "busybit"]
    if ver == 2:
        kinds += ["crc8", "pat", "vca", "bit8", "bit8echo"]
        if gen >= 2:
            kinds += ["vca", "vca"]
    kind = r.pick(kinds)
    if kind == "":
        return None
    if kind in ("none55", "none41", "crc55"):
        k = r.rng(1, rounds)
        return f"bad={kind[:-2]}:{kind[-2:]}" + (f":{k}" if k > 1 else "")
    if kind in ("none2", "none3", "crc3", "crc8"):
        return f"bad={kind[:-1]}:{kind[-1]}"
    if kind == "pat":
        return f"bad=pat:{r.rng(1, 255):02X}"
    if kind == "vca" and gen >= 2:                         # 9: 1001, which a compare of 3 or 2 bits takes for 0001
        return f"bad=vca:{r.pick([9, 9, 9, 9, 5, 13, 3, 0, 2, 4, 6, 7, 8, 10, 11, 12, 14, 15]):X}"
    if kind == "vca":
        return f"bad=vca:{r.pick([0, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15]):X}"
    if kind == "bit8":
        return f"bad=bit:8:{r.rng(1, 39)}"
    if kind == "bit8echo":                                 # a bit of the echo: the CRC7 and the echo both wrong
        return f"bad=bit:8:{r.rng(8, 19)}"
    if kind == "bit55":
        k = r.rng(1, rounds)
        return f"bad=bit:55:{r.rng(1, 39)}" + (f":{k}" if k > 1 else "")
    if kind == "bit3":
        return f"bad=bit:3:{r.rng(1, 39)}"
    k = r.rng(1, rounds)                                   # the busy bit of an R3 read wrong (no CRC7 protects it)
    return "bad=bit:41:39" + (f":{k}" if k > 1 else "")


def sd_row(r, key, gen=1):
    sw = [f"pat={r.below(256):02X}"]
    ver = 1 if r.chance(1, 4) else 2
    if ver == 1:
        sw.append("ver=1")
    if r.chance(1, 2):
        sw.append(f"ccs={r.below(2)}")
    busy = r.pick([0, 1, 1, 2, 2, 3, 4] if gen == 1 else [0, 1, 1, 2, 2, 3, 4, 4, 5, 8, 12])
    if busy != 1:
        sw.append(f"busy={busy}")
    if r.chance(2, 3):
        sw.append("ncr=" + ",".join(str(r.pick([2, 2, 3, 5, 8, 17, 33, 63, 64, r.rng(2, 64)]))
                                    for _ in range(r.rng(1, 4))))
    if r.chance(2, 3):
        sw.append(f"odly={r.pick([0, 50, r.rng(0, 50)])}")
    if r.chance(1, 2):
        sw.append(f"rca={r.rng(1, 0xFFFF):04X}")
    if r.chance(1, 2):
        sw.append("cid=" + "".join(f"{r.below(1 << 40):010X}" for _ in range(3)))
    bad = sd_bad(r, ver, busy, gen)
    if bad:
        sw.append(bad)
    plan = "init"
    if r.chance(1, 12):
        plan = "init100"
        sw.append("rate=100")
    return f"{key} {plan} " + " ".join(sw)


def iec_row(r, key, gen=1):
    dev = r.pick([8, 8, 8, 9, 4, 30, r.rng(4, 30)])
    other = r.pick([a for a in range(4, 31) if a != dev])
    steps, say = [], None
    times = IEC_T_GEN1 if gen == 1 else IEC_T
    two = gen >= 2 and r.chance(1, 4)                      # generation 2: two TALK turns with the device
    if two:
        sa = r.pick([a for a in range(16)])
        steps = [f"a:{0x40 | dev:02X}", f"a:{0x60 | sa:02X}/t", "a:5F/i",
                 f"a:{0x40 | dev:02X}", f"a:{0x60 | ((sa + r.rng(1, 15)) & 15):02X}/t", "a:5F/i"]
        say = [r.pick([0x00, 0xFF, r.below(256), r.below(256)]) for _ in range(r.pick([2, 2, 2, 3]))]
    for _ in range(0 if two else r.rng(1, 3)):
        kind = r.pick(["L", "L", "L", "T", "T", "T", "O", "X"])
        if kind == "L":
            sa = r.pick([0x60, 0xF0, 0xE0]) | r.below(16)
            n = 0 if sa >= 0xE0 and sa < 0xF0 else r.rng(0, 3)
            head = [f"a:{0x20 | dev:02X}/r"] if r.chance(1, 4) else [f"a:{0x20 | dev:02X}", f"a:{sa:02X}/r"]
            data = [f"d:{r.pick([0x00, 0xFF, 0x55, 0xAA, r.below(256), r.below(256)]):02X}" for _ in range(n)]
            if data:
                data[-1] += "/e"
            blk = head + data + ["a:3F/i"]
        elif kind == "T":
            blk = [f"a:{0x40 | dev:02X}", f"a:{0x60 | r.below(16):02X}/t", "a:5F/i"]
        elif kind == "O":
            blk = [f"a:{0x20 | other:02X}", f"a:{0x60 | r.below(16):02X}/r", "a:3F/i"]
        else:
            blk = [r.pick(["a:3F/i", "a:5F/i"])]
        if len(steps) + len(blk) > 8:
            continue
        if kind == "T" and say is None:
            say = [r.pick([0x00, 0xFF, r.below(256), r.below(256)])
                   for _ in range(r.pick([1, 1, 2, 3, 4] if gen == 1 else [1, 1, 2, 3, 4, 7, 7]))]
        steps += blk
    if not steps:
        steps = [f"a:{0x20 | dev:02X}", "a:6F/r", "a:3F/i"]
    sw = []
    nodev = r.chance(1, 8)
    if nodev:
        sw.append("dev=none")
    elif dev != 8:
        sw.append(f"dev={dev}")
    if say is not None:
        sw.append("say=" + ",".join(f"{b:02X}" for b in say))
    if not nodev:
        for name, lo, hi in times:
            if r.chance(1, 4):
                v = r.pick([lo, hi, r.rng(lo, hi), r.rng(lo, min(hi, lo + 300))])
                sw.append(f"{name}={v}")
    plan = "bus"
    if r.chance(1, 6):
        plan = "bus-fast"
        sw.append("rate=fast")
    return f"{key} {plan} " + " ".join(steps + sw)


def legal(proto, line):
    """-> (row, D in cycles), or raises ValueError: the list parser and the specification model accept the row"""
    if proto == "sd":
        row = sd_spec.parse_row(line)
        exp = sd_spec.expect(row)
        if exp["end"] not in ("done", "abort"):
            raise ValueError("no end")
        return row, sd_synth.duration_cycles(row)
    row = iec_spec.parse_row(line)
    exp = iec_spec.expect(row)
    if exp["stuck"]:
        raise ValueError("the row has a frame error")
    return row, iec_synth.duration_cycles(row)


def rows(proto, seed, n, max_cycles=None, gen=2):
    """-> [(line, D)]"""
    if proto not in MAX_CYCLES:
        raise ValueError("proto sd or iec")
    if gen not in GENS:
        raise ValueError("gen 1 or 2")
    int(seed, 16)
    m = max_cycles or MAX_CYCLES[proto]
    r, out, tries = Rng(proto, seed), [], 0
    while len(out) < n:
        tries += 1
        if tries > 200 * n + 1000:
            raise ValueError(f"no legal row of at most {m} cycles found in {tries} draws")
        key = f"R{proto[0]}{seed.lower()[:8]}-{len(out) + 1:03d}"
        line = (sd_row if proto == "sd" else iec_row)(r, key, gen)
        try:
            _, d = legal(proto, line)
        except ValueError:
            continue
        if d <= m:
            out.append((line, d))
    return out


def text(proto, seed, n, max_cycles=None, gen=2):
    rs = rows(proto, seed, n, max_cycles, gen)
    m = max_cycles or MAX_CYCLES[proto]
    head = (f"# W11-JUDGE-D2 random rows: randrows.py --proto {proto} --seed {seed.lower()} --n {n} --max-cycles {m}"
            + ("" if gen == 1 else f" --gen {gen}") + "\n"
            f"# {len(rs)} rows, reference duration D: sum {sum(d for _, d in rs)} cycles, longest "
            f"{max(d for _, d in rs)}; a right chip passes every row (PROFILE.md §4.1)\n")
    return head + "".join(line + "\n" for line, _ in rs)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--proto", required=True, choices=("sd", "iec"))
    ap.add_argument("--seed", required=True)
    ap.add_argument("--n", type=int, required=True)
    ap.add_argument("--max-cycles", type=int)
    ap.add_argument("--gen", type=int, default=2, choices=GENS)
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    t = text(a.proto, a.seed, a.n, a.max_cycles, a.gen)
    if a.out:
        with open(a.out, "w") as f:
            f.write(t)
    else:
        sys.stdout.write(t)


if __name__ == "__main__":
    main()
