#!/usr/bin/env python3
"""W7-A1d item 1 (role 乙; docs/plans/w7-a1d/README.md §1): the burst-only set of the G-C UART rows, derived
mechanically from each row's own parameters. Spec lines: isa.md at w7 4ae87513 (the file last changed in da886fa2).

Rule (isa 10.7.3, frozen at A1, owner ruling 2026-10-04; isa:9562-9568 and decision rows 6 / 226, isa:11594,
isa:11327): a (rate, format, clock, direction) row is a sustained-rate test point iff its link load
    U = (baud / b) * (8 D (c + 2 n) + G) / (q n f_clk)            (isa:9539-9541; isa 10.7.1 link load, isa:9509)
with D = 8, c = 2 (A.12), n = FIFO_DEPTH = 8 (isa:551; PARAM 0x2988 of the RTL product build, isa:591), G = 12
(isa:9484-9489, :9507), b = 1 + data bits + parity bit + stop bits, q by the reference packing of §7.9
(isa:6900-6925 and isa:9535-9537): receive 1; transmit 2 for 5-8 data bits, 1 for 9 - is at most 0.9; every other
row is tested as a burst only, "and the reason is recorded in the receipt".

The row's parameters come from its key (the list's run name: format, rate tag, clock tag) and its matrix row
(direction: W-01, W-02, W-02c, W-03, W-03b transmit; W-04 ... W-08 receive; test/proto_model/uartcases.py). Every
row of the list is classified; none is picked by hand.

usage: burstset.py --list lists/uart.txt --write lists/burst.txt     derive and write the burst list
       burstset.py --list lists/uart.txt --check lists/burst.txt     exit 1 unless the file equals the derivation
       burstset.py --list lists/uart.txt [--table]                   print every row's U (README table)
Prints 'BURSTSET SUMMARY rows=N sustained=S burst=K ...'; exit 0 on success, 1 on a mismatch, 2 on a usage error."""
import argparse
from decimal import ROUND_HALF_UP, Decimal
import re
import sys

D_SPI, C_BYTES, G_GAP, FIFO_DEPTH = 8, 2, 12, 8
LIMIT = 0.9
DIRECTION = {"W-01": "tx", "W-02": "tx", "W-02c": "tx", "W-03": "tx", "W-03b": "tx",
             "W-04": "rx", "W-05": "rx", "W-06": "rx", "W-06b": "rx", "W-07": "rx", "W-08": "rx"}
RATE = {"9k6": 9600, "115k2": 115200, "1M": 1_000_000, "3M": 3_000_000}
PARITY = {"N": "none", "O": "odd", "E": "even"}
CLK_NS = {"p20": 20, "p25": 25}
KEY_RE = re.compile(r"^(W-\d\d[a-z]?)\.(?:r\d+\.)?([5-9])([NOE])([12])\.(9k6|115k2|1M|3M)\.(p20|p25)(?:\.[\w]+)?$")


def frame_bits(n, parity, stop):
    return 1 + n + (0 if parity == "none" else 1) + stop


def q_of(direction, n):
    """characters per 16-bit word, reference packing (§7.9): receive one per word; transmit two for n <= 8, one for 9"""
    if direction == "rx":
        return 1
    if direction == "tx":
        return 2 if n <= 8 else 1
    raise ValueError(f"direction {direction!r}")


def load(baud, b, q, clk_ns, depth=FIFO_DEPTH, c=C_BYTES, d=D_SPI, g=G_GAP):
    """U of one stream at the G-C operating point (isa 10.7.1 / 10.7.3)"""
    f_clk = 1e9 / clk_ns
    return (baud / b) * (8 * d * (c + 2 * depth) + g) / (q * depth * f_clk)


def g_bound(baud, b, q, clk_ns, depth=FIFO_DEPTH, c=C_BYTES, d=D_SPI):
    """the largest host gap G (cycles) with U <= 0.9 (isa:9543-9545): 0.9 f q n b / baud - 8 D (c + 2 n)"""
    f_clk = 1e9 / clk_ns
    return LIMIT * f_clk * q * depth * b / baud - 8 * d * (c + 2 * depth)


def cls_of(u):
    return "sustained" if u <= LIMIT else "burst"


def parse_key(key):
    m = KEY_RE.match(key)
    if not m or m.group(1) not in DIRECTION:
        raise ValueError(f"not a G-C UART row key: {key!r}")
    cid, n, par, stop, rate, clk = m.groups()
    return {"cid": cid, "direction": DIRECTION[cid], "n": int(n), "parity": PARITY[par], "stop": int(stop),
            "baud": RATE[rate], "clk": CLK_NS[clk]}


def classify_params(direction, n, parity, stop, baud, clk):
    b = frame_bits(n, parity, stop)
    q = q_of(direction, n)
    u = load(baud, b, q, clk)
    return {"direction": direction, "n": n, "parity": parity, "stop": stop, "baud": baud, "clk": clk, "b": b, "q": q,
            "U": u, "cls": cls_of(u)}


def classify(key):
    p = parse_key(key)
    r = classify_params(p["direction"], p["n"], p["parity"], p["stop"], p["baud"], p["clk"])
    r.update(key=key, cid=p["cid"])
    return r


def list_keys(path):
    keys = []
    with open(path) as f:
        for line in f:
            t = line.split("#", 1)[0].split()
            if t:
                keys.append(t[0])
    return keys


def derive(list_path):
    return [classify(k) for k in list_keys(list_path)]


def mhz(clk):
    return {20: 50, 25: 40}[clk]


def pct(u):
    """U in per cent with one decimal, rounded half up as the isa:9549-9554 table rounds (121.25 -> 121.3)"""
    return str(Decimal(repr(round(u * 100, 9))).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


def reason(r):
    return f"burst only: U = {pct(r['U'])} % at {mhz(r['clk'])} MHz, isa 10.7.3"


def fmt_name(r):
    return f"{r['n']}{ {'none': 'N', 'odd': 'O', 'even': 'E'}[r['parity']] }{r['stop']}".replace(" ", "")


def render(rows):
    out = ["# W7-A1d burst-only G-C UART rows (isa 10.7.3, frozen at A1): U > 0.9 at D = 8, c = 2, n = 8, G = 12 and",
           "# the reference packing of §7.9. Generated by burstset.py --write from lists/uart.txt; not edited by hand.",
           "# KEY | direction fmt b q clock | reason (the receipt text)"]
    for r in rows:
        if r["cls"] == "burst":
            out.append(f"{r['key']} | {r['direction']} {fmt_name(r)} b={r['b']} q={r['q']} {mhz(r['clk'])}MHz | "
                       f"{reason(r)}")
    return "\n".join(out) + "\n"


def read_burst_list(path):
    """{key: reason} in file order; a malformed line raises ValueError"""
    got = {}
    with open(path) as f:
        for i, line in enumerate(f, 1):
            if not line.strip() or line.startswith("#"):
                continue
            parts = [p.strip() for p in line.rstrip("\n").split("|")]
            if len(parts) != 3 or not parts[0] or not parts[2]:
                raise ValueError(f"{path}:{i}: not 'KEY | ... | reason'")
            if parts[0] in got:
                raise ValueError(f"{path}:{i}: {parts[0]} twice")
            got[parts[0]] = parts[2]
    return got


def summary(rows):
    k = sum(r["cls"] == "burst" for r in rows)
    return f"rows={len(rows)} sustained={len(rows) - k} burst={k}"


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", required=True)
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--write")
    g.add_argument("--check")
    ap.add_argument("--table", action="store_true")
    a = ap.parse_args(argv)
    try:
        rows = derive(a.list)
    except (OSError, ValueError) as e:
        print(f"BURSTSET SUMMARY rows=0 verdict=FAIL why={e}")
        return 1
    if a.table:
        for r in rows:
            print(f"{r['key']:28s} {r['direction']} {fmt_name(r)} b={r['b']:2d} q={r['q']} {mhz(r['clk'])} MHz "
                  f"U={pct(r['U']):>6s} % {r['cls']}")
    text = render(rows)
    if a.write:
        with open(a.write, "w") as f:
            f.write(text)
        print(f"BURSTSET SUMMARY {summary(rows)} wrote={a.write} verdict=OK")
        return 0
    if a.check:
        try:
            with open(a.check) as f:
                have = f.read()
        except OSError as e:
            print(f"BURSTSET SUMMARY {summary(rows)} verdict=FAIL why={e}")
            return 1
        if have != text:
            print(f"BURSTSET SUMMARY {summary(rows)} verdict=FAIL why={a.check} differs from the derivation")
            return 1
        print(f"BURSTSET SUMMARY {summary(rows)} checked={a.check} verdict=OK")
        return 0
    print(f"BURSTSET SUMMARY {summary(rows)} verdict=OK")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
