#!/usr/bin/env python3
"""W11-JUDGE-D3 SWIM device: the specification model (docs/plans/w11/judge-d3/PROFILE.md §2): the values of §2.3, the
row grammar of §2.9, the frames and their parity (§2.4 W5, W9), the FIFO word formats and the memory service of
§2.6, the device model the judge walks with (Dev), the drive-permission table of §2.5 and the points of the
coverage enumeration (§4.2). One state machine (Memory) serves the bench, the reference device's link and the
expected RX stream. Standard library only. Written from UM0470 rev 4 and the PROFILE, blind to any firmware."""
import re

CLK_NS = 25
T_CLK = 125                              # one period of the 8 MHz SWIM clock (UM L375)
T1_MIN, T1_MAX = 150, 250                # UM Table 3, Tb1 low speed
T0_MIN, T0_MAX = 1600, 2400              # UM Table 3, tb0 low speed (Q-D3-1: as written)
PER2_MIN, PER2_MAX = 5225, 5775          # twice 2,612.5 and 2,887.5 ns: 22 periods +-5 %
SYNC_MIN, SYNC_MAX = 15200, 16800        # 128 periods +-5 %
NOM = {"t1": 200, "t0": 2000, "sync": 16000, "per": 2750}
D1_ROW = (150, 925)                      # a low of the debug host the rows use for a 1
D0_ROW = (1200, 2500)                    # ... for a 0
RST_ROW = (8500, 30000)                  # ... for a communication reset
LEAD_MIN = 300
ARB_WIN = 250                            # "at the same time" (W11; Q-D3-5)
GAP2_DATA = 5225                         # W9: a data frame no earlier than 2,612.5 ns after the acknowledge fall
ONE_MAX = 1000                           # a low under this is read as a 1 by the peer and by the judge's walk
# the bench's waiting times (§2.7; bench checks, not UM0470)
P_SYNC, P_ACK, P_DATA, P_BIT, WATCH, REPEATS, P_HELD = 1_000_000, 200_000, 2_000_000, 20_000, 200_000, 8, 1_000_000
CANCEL_HOST, CANCEL_CHIP = 2600, 2900    # §2.7: the cancel instant after the acknowledge bit before it
PEER_T0_CYCLES = 2000                    # peer time 0 = START + 2,000 cycles
ENT_LOW = 16000
ENTRY = {"ok": [(500000, 500000)] * 4 + [(250000, 250000)] * 4,
         "43": [(500000, 500000)] * 4 + [(250000, 250000)] * 3,
         "same": [(500000, 500000)] * 8}
CODE = {"srst": 0, "r": 1, "w": 2}
REF_RX = {"cmd": {"mask": 0xFF00, "match": 0x0100}, "byte": {"mask": 0xFF00, "match": 0x0000},
          "need": {"mask": 0xFFFF, "match": 0x0200}}
REF_TX = {"byte": "low"}
SW_DEFAULT = {"per": 2750, "t1": 250, "t0": 2500, "lead": 1000, "gap": 0, "arb": 100}


class RowError(ValueError):
    pass


def mem_default(a):
    a &= 0xFFFFFF
    return (a ^ (a >> 8) ^ (a >> 16) ^ 0x5A) & 0xFF


def fill_byte(i):
    return (37 * i + 11) & 0xFF


def parity(bits):
    p = 0
    for b in bits:
        p ^= b
    return p


def frame_bits(kind, val, bad=False):
    """a frame of the debug host: header 0, the bits most significant first, pb (inverted when bad)"""
    n = 3 if kind == "cmd" else 8
    b = [(val >> (n - 1 - i)) & 1 for i in range(n)]
    return [0] + b + [parity(b) ^ (1 if bad else 0)]


def data_bits(byte):
    """a data frame of the device (W9): header 1, b7..b0, pb = XOR of b7..b0"""
    b = [(byte >> (7 - i)) & 1 for i in range(8)]
    return [1] + b + [parity(b)]


def frames(step):
    """the frames of a command step, in order: [(kind, value)]"""
    if step["op"] == "srst":
        return [("cmd", 0)]
    a = step["addr"]
    f = [("cmd", CODE[step["op"]]), ("byte", step["n"]), ("byte", a >> 16 & 0xFF), ("byte", a >> 8 & 0xFF),
         ("byte", a & 0xFF)]
    if step["op"] == "w":
        f += [("byte", b) for b in step["data"]]
    return f


# ---------------------------------------------------------------- FIFO word formats (§2.6)
def check_rx_format(fmt):
    f = []
    if not isinstance(fmt, dict) or set(fmt) != {"cmd", "byte", "need"}:
        return ["rx_format needs exactly the classes cmd, byte, need (PROFILE §2.6)"]
    for c in ("cmd", "byte", "need"):
        e = fmt[c]
        if not (isinstance(e, dict) and set(e) == {"mask", "match"}
                and all(isinstance(e[k], int) and not isinstance(e[k], bool) and 0 <= e[k] <= 0xFFFF
                        for k in ("mask", "match"))):
            return [f"rx_format {c}: needs mask and match, 0..0xFFFF"]
        if e["mask"] == 0 or e["match"] & ~e["mask"]:
            f.append(f"rx_format {c}: the mask is empty or the match has bits outside it")
    if f:
        return f
    if fmt["cmd"]["mask"] & 0x0007:
        f.append("rx_format cmd: the mask covers bits 2..0 (the command code)")
    if fmt["byte"]["mask"] & 0x00FF:
        f.append("rx_format byte: the mask covers bits 7..0 (the byte)")
    for a, b in (("cmd", "byte"), ("cmd", "need"), ("byte", "need")):
        both = fmt[a]["mask"] & fmt[b]["mask"]
        if not (fmt[a]["match"] ^ fmt[b]["match"]) & both:
            f.append(f"rx_format: a word can be both {a} and {b}")
    return f


def check_tx_format(fmt):
    if not isinstance(fmt, dict) or fmt.get("byte") not in ("low", "high") or set(fmt) != {"byte"}:
        return ['tx_format must be {"byte": "low"} or {"byte": "high"} (PROFILE §2.6)']
    return []


def classify(w, fmt):
    """-> (class, value) or None"""
    hit = [c for c in ("cmd", "byte", "need") if w & fmt[c]["mask"] == fmt[c]["match"]]
    if len(hit) != 1:
        return None
    c = hit[0]
    return (c, w & 7 if c == "cmd" else (w & 0xFF if c == "byte" else None))


def rx_word(cls, val, fmt):
    return fmt[cls]["match"] | (0 if val is None else val)


def tx_word(byte, fmt):
    return byte if fmt["byte"] == "low" else byte << 8


class Memory:
    """the memory service of §2.6: fed with the RX words in order; answers each `need`"""

    def __init__(self, init=None):
        self.m = dict(init or {})
        self.st, self.op, self.hdr, self.addr, self.n, self.k = "idle", None, [], 0, 0, 0
        self.errors, self.answers, self.fed = [], [], 0

    def get(self, a):
        a &= 0xFFFFFF
        return self.m.get(a, mem_default(a))

    def _err(self, why):
        if len(self.errors) < 8:
            self.errors.append(f"RX word {self.fed}: {why}")

    def feed(self, cls, val):
        """one classified RX word -> the byte that answers it (a `need` that is due), else None"""
        self.fed += 1
        if cls == "cmd":
            self.st, self.hdr = "idle", []
            if val in (1, 2):
                self.st, self.op = "hdr", val
            elif val != 0:
                self._err(f"command code {val} (0 SRST, 1 ROTF, 2 WOTF)")
            return None
        if cls == "byte":
            if self.st == "hdr":
                self.hdr.append(val)
                if len(self.hdr) == 4:
                    self.n, self.addr, self.k = self.hdr[0], self.hdr[1] << 16 | self.hdr[2] << 8 | self.hdr[3], 0
                    if self.n == 0:
                        self._err("N = 0")
                        self.st = "idle"
                    else:
                        self.st = "wdata" if self.op == 2 else "rdata"
            elif self.st == "wdata":
                self.m[(self.addr + self.k) & 0xFFFFFF] = val
                self.k += 1
                if self.k == self.n:
                    self.st = "idle"
            else:
                self._err("a byte word where none is due")
            return None
        if cls == "need":
            if self.st == "rdata" and self.k < self.n:
                b = self.get(self.addr + self.k)
                self.k += 1
                self.answers.append(b)
                return b
            self._err("a need without a pending read or beyond its N bytes")
            return None
        self._err("a word of no class")
        return None


class Service:
    """the bench's memory service on plan formats: word() takes one popped RX word and gives the TX words to push
    (none or one); the same object gives the judge its expectation of the pushes"""

    def __init__(self, rx_format, tx_format, init=None):
        self.mem, self.rx, self.tx, self.pushes = Memory(init), rx_format, tx_format, []
        self.errors = self.mem.errors

    def word(self, w):
        c = classify(w, self.rx)
        if c is None:
            self.mem.fed += 1
            self.mem._err(f"0x{w:04X} is of no class")
            return []
        b = self.mem.feed(*c)
        if b is None:
            return []
        self.pushes.append(tx_word(b, self.tx))
        return [self.pushes[-1]]


# ---------------------------------------------------------------- rows (§2.9)
_HEX6 = re.compile(r"[0-9A-Fa-f]{6}$")


def _int(s, what, lo, hi):
    if not re.fullmatch(r"\d+", s) or not lo <= int(s) <= hi:
        raise RowError(f"{what} {s!r} ({lo}..{hi})")
    return int(s)


def _mods(parts, op):
    m = {"p": set(), "n": set(), "c": None, "a": None, "b": None}
    for x in parts:
        if re.fullmatch(r"p\d+", x):
            m["p"].add(int(x[1:]))
        elif re.fullmatch(r"n\d+", x) and op == "r":
            m["n"].add(int(x[1:]))
        elif re.fullmatch(r"[ca]\d+", x) and op == "r":
            if m["c"] is not None or m["a"] is not None:
                raise RowError("one of /c and /a per step")
            m[x[0]] = int(x[1:])
        elif re.fullmatch(r"b\d+\.\d+(\.\d+)?", x):
            f, j, *ns = x[1:].split(".")
            m["b"] = (int(f), int(j), _int(ns[0], "the reset of /b", *RST_ROW) if ns else 16000)
        else:
            raise RowError(f"modifier /{x} on step {op}")
    return m


def parse_step(tok):
    head, *mods = tok.split("/")
    p = head.split(":")
    op = p[0]
    if op == "ent":
        if mods or len(p) > 2 or (len(p) == 2 and p[1] not in ("43", "same")):
            raise RowError(f"step {tok!r}")
        return {"op": "ent", "v": p[1] if len(p) == 2 else "ok"}
    if op == "idle" and len(p) == 2 and not mods:
        return {"op": "idle", "us": _int(p[1], "idle", 1, 100000)}
    if op == "rst" and len(p) <= 2 and not mods:
        return {"op": "rst", "ns": _int(p[1], "rst", *RST_ROW) if len(p) == 2 else 16000}
    if op == "srst" and len(p) == 1:
        st = {"op": "srst"}
    elif op == "r" and len(p) == 3 and _HEX6.match(p[1]):
        st = {"op": "r", "addr": int(p[1], 16), "n": _int(p[2], "N", 1, 255)}
    elif op == "w" and len(p) == 3 and _HEX6.match(p[1]):
        if p[2].startswith("*"):
            data = [fill_byte(i) for i in range(_int(p[2][1:], "N", 1, 255))]
        else:
            if not re.fullmatch(r"[0-9A-Fa-f]{2}(,[0-9A-Fa-f]{2})*", p[2]):
                raise RowError(f"write data {p[2]!r}")
            data = [int(x, 16) for x in p[2].split(",")]
            if len(data) > 255:
                raise RowError("more than 255 bytes")
        st = {"op": "w", "addr": int(p[1], 16), "n": len(data), "data": data}
    else:
        raise RowError(f"step {tok!r}")
    st["mods"] = m = _mods(mods, op)
    nf = len(frames(st))
    if op == "r":
        if any(k >= st["n"] for k in m["n"]) or any(m[x] is not None and m[x] >= st["n"] for x in "ca"):
            raise RowError(f"step {tok!r}: byte index beyond N")
        if m["n"] and (m["c"] is not None and min(m["n"]) >= m["c"]
                       or m["a"] is not None and min(m["n"]) >= m["a"]):
            raise RowError(f"step {tok!r}: /n on a byte that is not read")
    if any(f >= nf for f in m["p"]):
        raise RowError(f"step {tok!r}: /p frame beyond the step's {nf} frames")
    if m["b"] is not None:
        f, j, _ = m["b"]
        if f >= nf or not (1 if f == 0 else 0) <= j <= (4 if f == 0 else 9) or m["c"] is not None \
                or m["a"] is not None or m["n"] \
                or any(x >= f for x in m["p"]):
            raise RowError(f"step {tok!r}: /b")
    return st


def parse_row(line):
    toks = line.split()
    if len(toks) < 3:
        raise RowError(f"row {line!r}: KEY PLAN step ...")
    row = {"key": toks[0], "plan": toks[1], "line": line, "steps": [], "sw": dict(SW_DEFAULT), "mem": {},
           "want": "pass", "budget": None}
    i = 2
    while i < len(toks):
        t = toks[i]
        if t in ("--want", "--budget"):
            if i + 1 >= len(toks):
                raise RowError(f"{t} without a value")
            if t == "--want":
                row["want"] = toks[i + 1]
            else:
                row["budget"] = _int(toks[i + 1], "--budget", 1, 10**8)
            i += 2
            continue
        if "=" in t:
            k, v = t.split("=", 1)
            if k == "mem":
                m = re.fullmatch(r"([0-9A-Fa-f]{6}):([0-9A-Fa-f]{2}(?:,[0-9A-Fa-f]{2})*)", v)
                if not m:
                    raise RowError(f"switch {t!r}")
                a = int(m.group(1), 16)
                for j, x in enumerate(m.group(2).split(",")):
                    row["mem"][(a + j) & 0xFFFFFF] = int(x, 16)
            elif k in SW_DEFAULT:
                row["sw"][k] = _int(v, k, 0, 10**6)
            else:
                raise RowError(f"switch {t!r}")
        else:
            row["steps"].append(parse_step(t))
        i += 1
    check_row(row)
    return row


def check_row(row):
    sw = row["sw"]
    if not D1_ROW[0] <= sw["t1"] <= D1_ROW[1]:
        raise RowError(f"t1={sw['t1']} ({D1_ROW[0]}..{D1_ROW[1]})")
    if not D0_ROW[0] <= sw["t0"] <= D0_ROW[1]:
        raise RowError(f"t0={sw['t0']} ({D0_ROW[0]}..{D0_ROW[1]})")
    if not 2000 <= sw["per"] <= 3000 or sw["per"] - sw["t0"] < 200:
        raise RowError(f"per={sw['per']} (2000..3000, and at least 200 ns high after a 0)")
    if not 2 * sw["t1"] < sw["per"] <= 2 * sw["t0"]:
        raise RowError("the third-party decoder needs t1 < per/2 <= t0 (PROFILE §2.9)")
    if sw["lead"] < LEAD_MIN or not 1 <= sw["arb"] <= ARB_WIN or sw["gap"] > 100000:
        raise RowError(f"lead >= 300, arb 1..{ARB_WIN} (W11), gap <= 100000")
    if not row["steps"]:
        raise RowError("no step")
    active = False
    for i, st in enumerate(row["steps"]):
        op = st["op"]
        prev = row["steps"][i - 1] if i else None
        pm = (prev or {}).get("mods") or {}
        if pm.get("a") is not None and op not in ("srst", "r", "w"):
            raise RowError("the step after /a must be a command")
        if pm.get("c") is not None and op not in ("srst", "r", "w", "rst"):
            raise RowError("the step after /c must be a command or rst")
        if op == "ent":
            if active:
                raise RowError("ent in ACTIVE is outside the contract")
            active = st["v"] == "ok"
        elif op in ("r", "w") and not active:
            raise RowError("a read or a write before the entry sequence is outside the rows")
        elif op == "srst" and not active and (st["mods"]["p"] or st["mods"]["b"]):
            raise RowError("modifiers in OFF")
    last = row["steps"][-1].get("mods") or {}
    if last.get("c") is not None or last.get("a") is not None:
        raise RowError("/c or /a on the last step")
    return row


# ---------------------------------------------------------------- the device model of §2.4 (what the judge walks with)
class Dev:
    """fed by the walk with what happened on the wire; says what the chip must do next and collects the expected
    RX stream: [("cmd", v) | ("byte", v) | ("needs", lo, hi)]"""

    def __init__(self, mem):
        self.active = False
        self.mem = dict(mem)
        self.st, self.op, self.hdr, self.addr, self.left = "cmd", None, [], 0, 0
        self.read = None                       # {"addr", "n", "k" bytes acknowledged, "item" index in rx, "begun"}
        self.rx = []
        self.stale = 0                         # `need` words since the chip's last new data frame that got none

    def get(self, a):
        a &= 0xFFFFFF
        return self.mem.get(a, mem_default(a))

    def frame_kind(self):
        return "cmd" if self.st == "cmd" else "byte"

    def end_read(self, complete=False):
        if self.read is not None:
            it = self.read["item"]
            lo = self.read["begun"]
            self.rx[it] = ("needs", lo, lo if complete else lo + 1)
            self.read = None
            if not complete:
                self.stale += 1

    def take(self, kind, val):
        """a frame of the debug host that was acknowledged"""
        if kind == "cmd":
            self.rx.append(("cmd", val))
            self.hdr = []
            if val in (1, 2):
                self.st, self.op = "hdr", val
            return
        self.rx.append(("byte", val))
        if self.st == "hdr":
            self.hdr.append(val)
            if len(self.hdr) == 4:
                n, a = self.hdr[0], self.hdr[1] << 16 | self.hdr[2] << 8 | self.hdr[3]
                if self.op == 2:
                    self.st, self.addr, self.left = "wdata", a, n
                else:
                    self.st = "cmd"
                    self.rx.append(("needs", 0, 0))
                    self.read = {"addr": a, "n": n, "k": 0, "item": len(self.rx) - 1, "begun": 0}
        elif self.st == "wdata":
            self.mem[self.addr & 0xFFFFFF] = val
            self.addr += 1
            self.left -= 1
            if self.left == 0:
                self.st = "cmd"

    def data_begun(self):
        """the chip began the frame of the read's next byte (a repeat of the same byte does not count again)"""
        r = self.read
        if r["begun"] == r["k"]:
            self.stale = 0
            r["begun"] += 1
            self.rx[r["item"]] = ("needs", r["begun"], r["begun"])

    def data_byte(self):
        r = self.read
        return self.get(r["addr"] + r["k"])

    def data_acked(self):
        r = self.read
        r["k"] += 1
        if r["k"] == r["n"]:
            self.end_read(complete=True)

    def reset(self):
        self.end_read()
        self.st, self.hdr = "cmd", []


def rx_findings(pops, exp, fmt):
    """the popped RX words against the expected stream -> findings"""
    got = []
    for i, w in enumerate(pops):
        c = classify(w, fmt)
        if c is None:
            return [f"RX word {i} = 0x{w:04X} is of no class of the plan's rx_format, or of two (PROFILE §2.6)"]
        got.append(c)

    def show(x):
        return "nothing" if x is None else (x[0] if x[1] is None else f"{x[0]} 0x{x[1]:02X}")
    i = 0
    for k, e in enumerate(exp):
        if e[0] == "needs":
            n = 0
            while i < len(got) and got[i][0] == "need":
                n += 1
                i += 1
            if not e[1] <= n <= e[2]:
                rng = str(e[1]) if e[1] == e[2] else f"{e[1]} or {e[2]}"
                return [f"RX: {n} need words in the read at item {k}, {rng} expected (one per byte the chip went on "
                        f"to send, PROFILE §2.6)"]
            continue
        g = got[i] if i < len(got) else None
        if g != (e[0], e[1]):
            return [f"RX word {i}: expected {show((e[0], e[1]))}, got {show(g)} (item {k} of {len(exp)}; one word per "
                    f"acknowledged frame, in the order of the wire)"]
        i += 1
    if i < len(got):
        return [f"RX: {len(got) - i} more words than the wire implies, the first {show(got[i])} (word {i})"]
    return []


# ---------------------------------------------------------------- drive permission (§2.5) and the coverage points
PHASES = [
    ("off", "edge 0 to the last rise of a complete entry sequence", "N", "W1"),
    ("sync-due", "that rise, or the rise that ends a communication reset, to the chip's next pull", "N", "W2, W12"),
    ("sync", "the synchronisation frame", "P1: one pull of SYNC", "W2, W12 (tim)"),
    ("idle", "the end of a synchronisation frame, of an acknowledge bit or of a read's last byte, to the next fall",
     "N; with a read pending the chip's own header may end the phase", "W8, W9"),
    ("host-frame", "the fall of the debug host's header to the rise of its pb bit",
     "N, except an arbitration header: at most T1, begun no later than 250 ns after the header's fall and no "
     "earlier than W9 lets a data frame begin (tim)", "W5, W9, W11"),
    ("ack-due", "the rise of the pb bit to the chip's next pull", "N", "W6"),
    ("ack", "the acknowledge bit", "P1: one pull of T1 or T0", "W5, W6 (tim)"),
    ("dev-frame", "the fall of the chip's header to the end of its pb pull", "the ten bits of the frame only", "W9"),
    ("host-ack", "the end of the chip's pb pull to the rise of the debug host's acknowledge bit", "N", "W9"),
    ("reset", "the fall of a communication reset to its rise",
     "N, except a header begun no later than 250 ns after the fall (W11)", "W12"),
    ("end", "the end of the script to the end of the run", "N", "W13"),
]
PHASE_NAMES = {p[0] for p in PHASES}

# coverage: the places where a rule acts (name, rule, what) crossed in d3enum with the dictionary of wrong behaviours
POINTS = [
    ("off", "W1", "OFF: nothing is pulled"),
    ("entry", "W2", "the entry sequence is recognised: eight pulses, the ratio"),
    ("sync-entry", "W2", "the synchronisation frame after the entry"),
    ("lead", "W3", "ready 300 ns after the synchronisation frame"),
    ("decode", "W4", "a low is read as 1 or 0 by its length"),
    ("rst-detect", "W4/W12", "a low over 64 periods is a communication reset"),
    ("ack-cmd", "W5", "acknowledge of a command frame"),
    ("ack-byte", "W5", "acknowledge of a byte frame"),
    ("nack-cmd", "W5", "negative acknowledge on a parity error, command frame"),
    ("nack-byte", "W5", "negative acknowledge on a parity error, byte frame"),
    ("ack-time", "W6", "the acknowledge bit begins after the pb bit's rise"),
    ("not-taken", "W7", "a refused frame is not taken"),
    ("cmd-decode", "W8", "the command code"),
    ("count", "W8", "N: the number of bytes"),
    ("address", "W8", "the 24-bit address and its increment"),
    ("write", "W8", "write bytes reach the memory"),
    ("data-header", "W9", "the header of a data frame"),
    ("data-bits", "W9", "the eight data bits"),
    ("data-parity", "W9", "the parity bit of a data frame"),
    ("data-timing", "W9/W13", "T1, T0, PER of the chip's bits"),
    ("data-start", "W9", "a data frame no earlier than one bit after the acknowledge before it"),
    ("resend", "W9", "the same byte again after a negative acknowledge"),
    ("cancel", "W10", "a command cancels a pending read"),
    ("arbitration", "W11", "the chip gives way when both start"),
    ("sync-reset", "W12", "the synchronisation frame after a communication reset"),
    ("reset-state", "W12", "the reset ends what was in progress"),
    ("quiet", "W13", "nothing else is pulled"),
    ("rx", "§2.6", "the RX words"),
    ("need", "§2.6", "one need per byte; a cancelled need's answer is dropped"),
    # added after the first blind round: the same rules at every place where they act
    ("arb-window", "W11", "the debug host's header anywhere in the 250 ns after the chip's own header fall"),
    ("decode-pos", "W4", "1 or 0 by the length, at every bit position of a command and of a byte frame"),
    ("hostack-decode", "W4/W9", "the debug host's acknowledge of a data frame, read by its length"),
    ("rst-pos", "W12", "a communication reset at every bit position of a command and of a byte frame"),
    ("rst-length", "W12", "a communication reset of every length the rows have: 8,500, 16,000, 30,000 ns"),
    ("resend-start", "W9", "a repeated byte no earlier than one bit after the fall of the negative acknowledge"),
    ("idle-long", "W1/W13", "nothing happens by itself, however long the line is idle (OFF and ACTIVE)"),
    ("ready-own", "W3/§2.7", "looking at the line again after each of its own pulls, as soon as the debug host of "
                             "§2.7 may pull: a synchronisation frame, an acknowledge, a negative acknowledge, a "
                             "data frame"),
] + [("after-" + e, r, "the next step after " + w) for e, r, w in (
    ("entry", "W2/W8", "the entry's synchronisation frame"),
    ("srst", "W8", "an SRST"),
    ("w", "W8", "a complete write"),
    ("r", "W9", "a complete read"),
    ("cancel0", "W10", "a read cancelled before its first byte"),
    ("cancelK", "W10", "a read cancelled after a byte"),
    ("arb0", "W11", "an arbitration at the first data frame"),
    ("arbK", "W11", "an arbitration at a later data frame"),
    ("rst", "W12", "a communication reset on an idle line"),
    ("rst-read", "W12", "a communication reset with a read pending"),
    ("brk-cmd", "W12", "a communication reset inside a command frame"),
    ("brk-hdr", "W12", "a communication reset inside N or an address byte, or in the place of its header"),
    ("brk-wdata", "W12", "a communication reset inside a write byte, or in the place of its header"),
)]
ENDS = [p[0][6:] for p in POINTS if p[0].startswith("after-")]
NEXT = ("srst", "r", "w", "rst")
# the kind of the last complete command frame before the ending, where the ending fixes it (else: any)
END_KIND = {"entry": (), "srst": ("srst",), "w": ("w",), "r": ("r",), "cancel0": ("r",), "cancelK": ("r",),
            "arb0": ("r",), "arbK": ("r",), "rst-read": ("r",), "brk-wdata": ("w",), "brk-hdr": ("r", "w"),
            "rst": ("srst", "r", "w"), "brk-cmd": ("srst", "r", "w")}


def step_end(st, prev_end=None):
    """how a step leaves the exchange: one of ENDS, or None (idle, a failed entry)"""
    op = st["op"]
    if op == "ent":
        return "entry" if st["v"] == "ok" else None
    if op == "idle":
        return None
    if op == "rst":
        return "rst-read" if prev_end in ("cancel0", "cancelK") else "rst"
    m = st["mods"]
    if m["b"] is not None:
        return "brk-cmd" if m["b"][0] == 0 else "brk-hdr" if m["b"][0] <= 4 else "brk-wdata"
    if op in ("srst", "w"):
        return op
    for x in "ca":
        if m[x] is not None:
            return ("cancel" if x == "c" else "arb") + ("0" if m[x] == 0 else "K")
    return "r"


def pairs(row):
    """the consecutive steps of a row in ACTIVE: [(ending of the step before, kind of the next step)]; an idle
    step between them does not break the pair. What the row sends before a complete entry sequence (OFF, W1) is
    no step of an exchange and gives no pair"""
    out, end = [], None
    for st in row["steps"]:
        if st["op"] == "idle":
            continue
        if st["op"] == "ent":
            end = "entry" if st["v"] == "ok" else end
            continue
        if end is None:
            continue                           # OFF
        if st["op"] in NEXT:
            out.append((end, st["op"]))
        end = step_end(st, end)
    return out


def pair_legal(end, nxt):
    """the grammar's own limits (§2.9): after /a the next step is a command; before the entry nothing"""
    return not (end in ("arb0", "arbK") and nxt == "rst")
