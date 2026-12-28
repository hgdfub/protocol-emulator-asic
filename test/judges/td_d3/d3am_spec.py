#!/usr/bin/env python3
"""W11-JUDGE-D3 AM2302 sensor: the specification model (docs/plans/w11/judge-d3/PROFILE.md §3): Table 6 of the
manual (§3.3), the row grammar of §3.8, the 40 bits and the checksum of A5/A6, the expected RX words (A8), the
phases of the drive permission and the points of the coverage enumeration. Standard library only. Written from the
Aosong AM2302 manual and the PROFILE, blind to any firmware."""
import re

CLK_NS = 25
US = 1000
# Table 6 (AM L244-L253), ns: (min, typ, max)
TBE = (800 * US, 1000 * US, 20000 * US)
TGO = (20 * US, 30 * US, 200 * US)
TREL = (75 * US, 80 * US, 85 * US)
TREH = (75 * US, 80 * US, 85 * US)
TLOW = (48 * US, 50 * US, 55 * US)
TH0 = (22 * US, 26 * US, 30 * US)
TH1 = (68 * US, 70 * US, 75 * US)
TEN = (45 * US, 50 * US, 55 * US)
TABLE = {"Tgo": TGO, "Trel": TREL, "Treh": TREH, "TLOW": TLOW, "TH0": TH0, "TH1": TH1, "Ten": TEN}
H_SPLIT = 49 * US                        # a high under this is read as a 0 (between TH0 max and TH1 min)
SHORT = (50, 400)                        # a start that is too short, the rows' values in us (A3)
# the bench's waiting times (§3.6; bench checks)
NO_RESP, END_HIGH, P_HELD = 300 * US, 300 * US, 1000 * US
PULLS = 42                               # the response, 40 bits, the end pull
PEER_T0_CYCLES = 2000
SW_DEFAULT = {"gap": 1000}


class RowError(ValueError):
    pass


def checksum(h, t):
    return ((h >> 8) + (h & 0xFF) + (t >> 8) + (t & 0xFF)) & 0xFF


def bits40(h, t):
    v = h << 24 | t << 8 | checksum(h, t)
    return [(v >> (39 - i)) & 1 for i in range(40)]


def bit_name(i):
    return ("humidity", "temperature", "checksum")[min(i // 16, 2)] + f" bit {15 - i % 16 if i < 32 else 39 - i}"


def _int(s, what, lo, hi):
    if not re.fullmatch(r"\d+", s) or not lo <= int(s) <= hi:
        raise RowError(f"{what} {s!r} ({lo}..{hi})")
    return int(s)


def parse_row(line):
    toks = line.split()
    if len(toks) < 3:
        raise RowError(f"row {line!r}: KEY PLAN step ...")
    row = {"key": toks[0], "plan": toks[1], "line": line, "steps": [], "sw": dict(SW_DEFAULT), "want": "pass",
           "budget": None}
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
        m = re.fullmatch(r"rd:([0-9A-Fa-f]{4}):([0-9A-Fa-f]{4})(?:/s(\d+))?", t)
        if m:
            row["steps"].append({"op": "rd", "h": int(m.group(1), 16), "t": int(m.group(2), 16),
                                 "us": _int(m.group(3) or "1000", "start", TBE[0] // US, TBE[2] // US)})
        elif t.startswith("short:"):
            row["steps"].append({"op": "short", "us": _int(t[6:], "short", *SHORT)})
        elif t.startswith("idle:"):
            row["steps"].append({"op": "idle", "us": _int(t[5:], "idle", 1, 100000)})
        elif t.startswith("gap="):
            row["sw"]["gap"] = _int(t[4:], "gap", 100, 5000)
        else:
            raise RowError(f"step or switch {t!r}")
        i += 1
    n = sum(1 for s in row["steps"] if s["op"] == "rd")
    if not row["steps"] or n > 4:
        raise RowError("a row has at least one step and at most four reads (the TX FIFO, PROFILE §3.5)")
    return row


def tx_words(row):
    """the words the host computer pushes before START (§3.5)"""
    return [w for s in row["steps"] if s["op"] == "rd" for w in (s["h"], s["t"])]


def rx_words(row):
    """A8: one word per answered start, the checksum"""
    return [checksum(s["h"], s["t"]) for s in row["steps"] if s["op"] == "rd"]


def rx_findings(pops, row, left):
    want, got = rx_words(row), list(pops)
    f = []
    if got != want:
        k = next((i for i, (a, b) in enumerate(zip(got, want)) if a != b), min(len(got), len(want)))
        f.append(f"RX word {k}: expected {('0x%04X' % want[k]) if k < len(want) else 'nothing'}, got "
                 f"{('0x%04X' % got[k]) if k < len(got) else 'nothing'} ({len(got)} words, {len(want)} expected: one "
                 f"per answered start, the checksum; A8)")
    if not isinstance(left, int):
        f.append("the result has no record of the TX FIFO level at the end (finish.tx_left)")
    elif left:
        f.append(f"{left} TX words are left at the end of the run (A8: each answered start uses two)")
    return f


PHASES = [
    ("idle", "edge 0, or the end of an answer or of an unanswered start's waiting time, to the next fall of the host",
     "N", "A1"),
    ("start", "the host's start signal, fall to rise", "N", "A1"),
    ("go", "the rise of a valid start to the chip's response", "N; the pull that ends the phase is the response", "A4"),
    ("answer", "the fall of the response to the end of the end pull", "the 42 pulls of A4, A5, A7", "A4-A7"),
    ("short", "the rise of a start that is too short to the next fall of the host", "N", "A3"),
]
PHASE_NAMES = {p[0] for p in PHASES}

POINTS = [
    ("idle", "A1", "nothing is pulled while idle and during a start signal"),
    ("start", "A2", "a start of 800 us or more is answered"),
    ("short", "A3", "a start that is too short is not answered and uses nothing up"),
    ("go", "A4", "Tgo: from the rise to the response"),
    ("response", "A4", "the response: Trel low, Treh high"),
    ("bits", "A5", "40 bits, TLOW and TH0 / TH1, most significant first, humidity then temperature"),
    ("checksum", "A6", "the checksum byte, computed by the chip"),
    ("end", "A7", "the end pull Ten, then nothing"),
    ("words", "A8", "each answered start uses the next two TX words"),
    ("rx", "A8", "one RX word per answered start: the checksum"),
    ("ready", "A9", "ready for the next start 100 us after the end"),
    # added after the first blind round: the same rules in every context and for every idle length
    ("start-ctx", "A2/A3", "the start threshold (not at 400 us, at 800 us) in every context: the first start, the "
                           "start after an answer, the start after a start that was too short"),
    ("start-max", "A2", "the longest start signal (20 ms) in every context"),
    ("short-sum", "A3", "each start signal is measured alone"),
    ("ready-ctx", "A9/A3", "looking at the line again 100 us after an answer and after a start that was too short"),
    ("idle-long", "A1", "nothing happens by itself, however long the line is idle, in every context"),
]
CONTEXTS = ("first", "answer", "short")


def contexts(row):
    """for every start signal of the row: (context, step, us of idle line before it, counted from the end of
    what came before: the gap and the idle steps)"""
    out, ctx, idle = [], "first", 0
    for s in row["steps"]:
        if s["op"] == "idle":
            idle += s["us"]
            continue
        # after an answer the next step begins gap after its end; after a start without a response the reading
        # host has listened for NO_RESP first (§3.6)
        base = {"first": 0, "answer": row["sw"]["gap"], "short": max(row["sw"]["gap"], NO_RESP // US)}[ctx]
        out.append((ctx, s, idle + base))
        ctx, idle = ("answer" if s["op"] == "rd" else "short"), 0
    return out
