#!/usr/bin/env python3
"""W11-JUDGE-C4 fix 2 (2026-12-23): random held-out rows (docs/plans/w11/sv/MAIN-DECISIONS.md, addendum
2026-12-23 (6)). Draws legal rows in the row grammar of jtag_spec / swd_spec from a seed and prints them as a list
file the bench runs like any other (bench/run-c4.sh list:FILE); the expected outcome of a row is what the judge
computes from the specification model for any row (jtag_spec.expect, swd_spec.expect), the comment line above a
row shows it. The seed is fixed by others after the lists are frozen; this file does not run anything.

Deterministic in the seed (the random numbers are SHA-256 of the seed, the protocol and a counter: no library
generator). Legal by construction: a row is built step by step, every step is drawn from the moves that are legal
in the state the specification model is in, and the grown row is parsed by the list parser before it is kept.
Never outside what the sources define (PROFILE §2.4, §3.1, §3.8, §5):
  JTAG  the mandatory scope: instruction scans of exactly 4 bits, IDCODE scans of at most 32 bits, resets only from
        the data column, at most 8 IR records in a row; every row shifts at least one data bit.
  SWD   the first step is a line reset; the first request after every line reset is a DPIDR read; after a request
        without an answer only a line reset follows; line resets of 50 cycles or more with 2 idle cycles or more;
        idle counts 0 or at least 8; writes only inside the write masks, ABORT only with bits 4-2; at most 2
        accepted writes in a row (8 RX words).
Rates: 1 MHz or the limit rate 2 MHz, drawn per row.
Total (repair 3 of 2026-12-23, the third blind round's G1): every seed gives its N rows. A JTAG attempt that ends
without a legal row (no data bit shifted and no legal way to a data scan in the cycles left) is drawn again from
the same stream, where the first attempt stopped; a seed whose first attempts all succeed gives the rows of fix 2
byte for byte. After ATTEMPTS attempts the row is the fixed row FALLBACK.
--ext 1 (repair 3; default 0 = the rows of fix 2): a stream of its own (other keys: R...-jxNNN / -sxNNN) that also
draws what the third round found out of reach: JTAG scans chained with e=sel (Update left with TMS = 1); SWD
idle:N steps, and after a request without an answer 13 to 30 idle cycles and a 50-cycle line reset more often.
Rows as long as the lists' walks: --max-cycles (up to 625 / 980, the lists' longest rows).
Cannot reach, at any --ext: what is outside the mandatory scope and the row grammar by design (JTAG instruction
scans other than 4 bits, IDCODE scans over 32 bits, a reset out of the instruction column with a part-shifted
register, more than 8 IR records; SWD a first request after a line reset other than a DPIDR read, more than 2
accepted writes, line resets under 50 cycles); a w: step that ends in Select-DR-Scan; line-reset lengths other
than 50, 51, 52, 56, 60, 64, 100, 150; clock periods other than 500 and 1000 ns; --ab.
usage: randrows.py --proto jtag|swd --seed HEX --n N [--max-cycles M] [--ext 0|1] [--stub PLAN] [--out FILE]
  --stub PLAN: the same rows as rows of the silent stub (key st-..., plan PLAN, --want red:bits)."""
import hashlib
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(1, os.path.join(HERE, ".."))
import c4pts as pt  # noqa: E402
import jtag_spec as js  # noqa: E402
import swd_spec as ss  # noqa: E402

MAX_CYCLES = {"jtag": 300, "swd": 700}
MIN_CYCLES = {"jtag": 60, "swd": 150}
STOPS_NS = (7000, 10000, 20000, 30000, 50000)
ATTEMPTS = 16
FALLBACK = "tap rst rti:1 dr:8=A5"     # JTAG only: an SWD draw always ends with a legal row


class Rnd:
    """random numbers from SHA-256(seed, label, counter)"""

    def __init__(self, seed, label):
        self.base, self.n, self.buf = f"{seed.lower()}|{label}|".encode(), 0, b""

    def below(self, k):
        if len(self.buf) < 8:
            self.buf += hashlib.sha256(self.base + str(self.n).encode()).digest()
            self.n += 1
        v, self.buf = int.from_bytes(self.buf[:8], "big"), self.buf[8:]
        return v % k

    def pick(self, seq):
        return seq[self.below(len(seq))]

    def chance(self, num, den):
        return self.below(den) < num


# ---------------------------------------------------------------------------------------------------- JTAG
def _tap_after(line):
    """the right chip after the row so far -> (PTap, cycles, IR records, shifted data bits, in scope)"""
    row = js.parse_row(line)
    tap, recs, shifts, ok = pt.PTap({}), 0, 0, True
    for c in row["cyc"]:
        ok = ok and pt.tap_allowed(tap, c["tms"])
        if tap.state == "SHIFT-DR":
            shifts += 1
        if tap.rise(c["tms"], c["tdi"])["update_ir"] is not None:
            recs += 1
    return tap, len(row["cyc"]), recs, shifts, ok


def _walk(rnd, tap, recs, n):
    """a random walk of about n cycles inside the scope from the state of tap, ending outside Select-DR-Scan"""
    tap, tms, tdi = tap.clone(), "", ""

    def legal(x, t, r):
        return pt.tap_allowed(x, t) and not (js.NEXT[x.state][t] == "CAPTURE-IR" and r >= 8)

    def ahead(x, t, r):                              # the move is legal and leaves a legal move after it
        if not legal(x, t, r):
            return False
        y = x.clone()
        y.rise(t, 0)
        r2 = r + (1 if y.state == "CAPTURE-IR" else 0)
        return legal(y, 0, r2) or legal(y, 1, r2)

    while len(tms) < n or tap.state == "SELECT-DR-SCAN":
        stay = {"SHIFT": 4, "PAUSE": 2}.get(pt.head(tap.state), 1)       # weight of TMS = 0
        t = 0 if rnd.below(stay + 1) < stay else 1
        if not ahead(tap, t, recs):
            t = 1 - t
            if not ahead(tap, t, recs):
                break
        d = rnd.below(2)
        tap.rise(t, d)
        if tap.state == "CAPTURE-IR":
            recs += 1
        tms, tdi = tms + str(t), tdi + str(d)
    return f"w:{tms}/{tdi}" if tms else None


def _scan_tok(rnd, kind, ins):
    """one scan step; ins: the instruction current when its data are shifted"""
    if kind == "ir":
        n, mods = 4, []
        if rnd.chance(1, 3):
            mods.append(f"p={1 + rnd.below(3)},{1 + rnd.below(4)}")
    else:
        n, mods = 1 + rnd.below(32 if ins == js.INS_IDCODE else 40), []
        if n > 1 and rnd.chance(1, 3):
            mods.append(f"p={1 + rnd.below(n - 1)},{1 + rnd.below(4)}")
    if rnd.chance(1, 4):
        mods.append(f"pe={1 + rnd.below(3)}")
    v = sum(rnd.below(2) << i for i in range(n))
    return f"{kind}:{n}={v:0{(n + 3) // 4}X}" + "".join(":" + m for m in mods)


def _jtag_step(rnd, line, ext=0):
    tap, _, recs, _, _ = _tap_after(line)
    kind = rnd.pick(("w", "w", "w", "dr", "dr", "ir", "ir", "rst", "rti"))
    if kind == "w":
        tok = _walk(rnd, tap, recs, 4 + rnd.below(28))
    elif kind == "rst":
        tok = "rst" if rnd.chance(2, 3) else f"rst:{5 + rnd.below(4)}"
    elif kind == "rti":
        tok = f"rti:{1 + rnd.below(6)}"
    else:
        tok = _scan_tok(rnd, kind, tap.ins)
        k = 0
        while ext and k < 2 and rnd.chance(1, 2):        # --ext 1: the scan ends with e=sel and a scan follows
            k += 1
            try:
                ins = _tap_after(f"{line} {tok}")[0].ins
            except ValueError:
                break
            tok += ":e=sel " + _scan_tok(rnd, rnd.pick(("dr", "dr", "ir")), ins)
    if tok and rnd.chance(1, 8):
        tok += f":{rnd.pick(('sl', 'sh'))}={1 + rnd.below(4)},{rnd.pick(STOPS_NS)}"
    return tok


def _jtag_ok(line, maxc):
    try:
        _, cyc, recs, _, ok = _tap_after(line)
    except ValueError:
        return False
    return ok and recs <= 8 and cyc <= maxc


def jtag_row(rnd, key, maxc, ext=0):
    """total: an attempt without a legal row is drawn again from the same stream; then the fixed row"""
    for _ in range(ATTEMPTS):
        line = _jtag_try(rnd, key, maxc, ext)
        if line:
            return line
    return f"{key} {FALLBACK}"


def _jtag_try(rnd, key, maxc, ext):
    rate = rnd.pick((1000, 500))
    target = MIN_CYCLES["jtag"] + rnd.below(max(1, maxc - 40 - MIN_CYCLES["jtag"]))
    line, n, tries = f"{key} tap", 0, 0
    while tries < 400:
        tries += 1
        tok = _jtag_step(rnd, line, ext) if n else rnd.pick(("rst", "rst", "rti:1", "w:0/0", "w:1/1", "w:0/1"))
        if not tok or not _jtag_ok(f"{line} {tok}", maxc - 40):
            continue
        line, n = f"{line} {tok}", n + 1
        if _tap_after(line)[1] >= target:
            break
    if _tap_after(line)[3] == 0:                     # no data bit shifted yet: a silent chip would not be seen
        for tok in ("dr:8=A5", "rti:1 dr:8=A5", "rst rti:1 dr:8=A5"):
            if _jtag_ok(f"{line} {tok}", maxc):
                line = f"{line} {tok}"
                break
    if not _jtag_ok(line, maxc) or _tap_after(line)[3] == 0:
        return None
    return line + (f" --tck {rate}" if rate != 1000 else "")


# ----------------------------------------------------------------------------------------------------- SWD
def _swd_step(rnd, st, ext=0):
    """one step for the state st = {"after": lr | err | ok}"""
    if ext and rnd.chance(1, 8):                         # --ext 1: an idle:N step, in any state
        return f"idle:{8 + rnd.below(23)}"
    if st["after"] == "err" or rnd.chance(1, 9):
        if ext and st["after"] == "err" and rnd.chance(1, 2):    # --ext 1: the shortest line reset after an error
            return f"lr:50:{rnd.pick((2, 2, 3))}"
        if rnd.chance(1, 2):
            return "lr"
        return f"lr:{rnd.pick((50, 50, 51, 52, 56, 60, 64, 100, 150))}:{rnd.pick((2, 2, 3, 4, 8, 12))}"
    idle = rnd.pick(("", "", "", ":i=0", ":i=0", f":i={8 + rnd.below(13)}"))
    if st["after"] == "lr":
        kind = "rd0"
    else:
        kind = rnd.pick(("rd0", "rd1", "rd1", "wr0", "wr1", "wr1", "wr2", "wr2"))
    if kind == "rd0":
        tok = "rd:DPIDR"
    elif kind == "rd1":
        tok = "rd:CTRLSTAT"
    elif kind == "wr0":
        tok = f"wr:ABORT={rnd.below(8) << 2:08X}"
    elif kind == "wr1":
        tok = f"wr:CTRLSTAT={rnd.pick(pt.QVALS):08X}"
    else:
        tok = f"wr:SELECT={sum(rnd.below(16) << (4 * i) for i in range(1, 8)):08X}"
    if kind.startswith("wr") and rnd.chance(1, 4):
        tok += ":dpar"
    if st["after"] != "lr" and rnd.chance(1, 8):
        tok += "".join(":" + f for f in ("par", "stop", "park") if rnd.chance(1, 2)) or ":par"
        if ext and rnd.chance(1, 2):                     # --ext 1: 13 to 30 idle cycles after the lost request
            idle = f":i={13 + rnd.below(18)}"
    return tok + idle


def _swd_state(line):
    row = ss.parse_row(line)
    e = ss.expect(row)
    last = [x for x in row["steps"] if x["k"] != "idle"][-1]         # idle:N steps (--ext 1) change no state
    if last["k"] == "lr":
        after = "lr"
    elif last["k"] in ("rd", "wr") and (last["par"] or last["stop"] or last["park"]):
        after = "err"
    else:
        after = "ok"
    return {"after": after, "cyc": len(e["cyc"]), "rx": len(e["rx"])}


def swd_row(rnd, key, maxc, ext=0):
    rate = rnd.pick((1000, 500))
    target = MIN_CYCLES["swd"] + rnd.below(max(1, maxc - MIN_CYCLES["swd"]))
    first = "lr" if rnd.chance(2, 3) else f"lr:{rnd.pick((50, 51, 56, 64))}:{rnd.pick((2, 3, 8))}"
    line, tries = f"{key} dp {first} rd:DPIDR" + rnd.pick(("", ":i=0", ":i=8")), 0
    st = _swd_state(line)
    while st["cyc"] < target and tries < 400:
        tries += 1
        cand = f"{line} {_swd_step(rnd, st, ext)}"
        try:
            s2 = _swd_state(cand)
        except ValueError:
            continue
        if s2["cyc"] > maxc or 3 * s2["rx"] > 8:
            continue
        line, st = cand, s2
    return line + (f" --swclk {rate}" if rate != 1000 else "")


# ---------------------------------------------------------------------------------------------------- both
def outcome(proto, line):
    """the expected outcome of a row from the specification model, in one line"""
    if proto == "jtag":
        row = js.parse_row(line)
        drv = pt.feed("jtag", row)[0]
        return ("IR records " + (" ".join(f"{v:X}" for v in js.expect(row)["rx"]) or "(none)") +
                f"; TDO driven in {sum(1 for v in drv if v is not None)} of {len(drv)} cycles")
    e = ss.expect(ss.parse_row(line))
    ans = " ".join("-" if a[0] is None else "F" if a[0] == "FAULT" else "OK" if a[1] is None else f"{a[1]:08X}"
                   for a in e["answers"] if a is not None)
    return (f"answers {ans}; write records " +
            (" ".join(f"W{a} {d:08X}" for a, d in e["rx"]) or "(none)") + f"; {len(e['cyc'])} cycles")


def rows(proto, seed, n, maxc=None, ext=0):
    if proto not in MAX_CYCLES or not seed or set(seed.lower()) - set("0123456789abcdef"):
        raise ValueError("--proto jtag|swd, --seed HEX")
    if ext not in (0, 1):
        raise ValueError("--ext 0|1")
    maxc = maxc or MAX_CYCLES[proto]
    if maxc < MIN_CYCLES[proto] + 60:
        raise ValueError(f"--max-cycles: at least {MIN_CYCLES[proto] + 60}")
    out = []
    for i in range(n):
        key = f"R{seed.lower()[:8]}-{proto[0]}{'x' if ext else ''}{i + 1:03d}"
        rnd = Rnd(seed, f"{proto}|{i}" + (f"|ext{ext}" if ext else ""))
        out.append((jtag_row if proto == "jtag" else swd_row)(rnd, key, maxc, ext))
    return out


def text(proto, seed, n, maxc=None, stub=None, ext=0):
    o = [f"# W11-JUDGE-C4 random held-out rows: randrows.py --proto {proto} --seed {seed.lower()} --n {n}" +
         (f" --max-cycles {maxc}" if maxc else "") + (f" --ext {ext}" if ext else "") +
         (f" --stub {stub}" if stub else ""),
         "# expected outcomes: the judge's specification model (the comment above each row shows it)"]
    for line in rows(proto, seed, n, maxc, ext):
        o.append("# " + outcome(proto, line))
        if stub:
            t = line.split()
            line = " ".join(["st-" + t[0], stub] + t[2:]) + " --want red:bits"
        o.append(line)
    return "\n".join(o) + "\n"


def main(argv):
    a = {"--proto": None, "--seed": None, "--n": None, "--max-cycles": None, "--ext": None, "--stub": None,
         "--out": None}
    i = 1
    while i < len(argv):
        if argv[i] not in a or i + 1 >= len(argv):
            sys.exit(__doc__.split("usage: ")[1])
        a[argv[i]] = argv[i + 1]
        i += 2
    try:
        t = text(a["--proto"], a["--seed"] or "", int(a["--n"] or "0"),
                 int(a["--max-cycles"]) if a["--max-cycles"] else None, a["--stub"], int(a["--ext"] or "0"))
    except ValueError as e:
        sys.exit(f"randrows.py: {e}")
    if a["--out"]:
        with open(a["--out"], "w") as f:
            f.write(t)
    else:
        sys.stdout.write(t)


if __name__ == "__main__":
    main(sys.argv)
