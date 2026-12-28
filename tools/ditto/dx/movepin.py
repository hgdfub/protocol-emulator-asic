#!/usr/bin/env python3
"""movepin.py (W11-DITTO B1): a copy of a STREAM tape in which one input edge is recorded in another cycle.

usage: movepin.py IN.words OUT.words --cycle C --by B
The pin record of tape cycle C moves to cycle C + B (B a non-zero integer): its interval changes by B and the
interval of the next timed record by -B, so that every other record keeps its cycle (a scheduled CHECKPOINT has no
interval and ends the compensation, tape.md 5.6). Nothing else changes; the checkpoints keep their MISR words.
Used for the red checks of the demonstrations: a tape that is not the true record of the session.
Refused (exit 2, nothing written): no pin record in cycle C, C is the origin, or C + B does not lie strictly between
the cycles of the records before and after. The result is decoded again and compared before it is written.
Last line: MOVEPIN RESULT in=PATH out=PATH cycle=C by=B word=W changed_words=N sha256=H   or   MOVEPIN REFUSED why="..."."""
import argparse
import hashlib
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "test", "rec"))
import tapedec            # noqa: E402

# word offset and width of the interval field of each timed record (tape.md 5.2-5.7)
INTERVAL = {"SHORT_PIN": (0, 11), "LONG_PIN": (1, 16), "HOST_OP": (2, 16), "MARK": (2, 16), "PAIR": (1, 16),
            "OVERFLOW": (1, 16), "TAPE_END": (1, 16)}


class Refused(Exception):
    pass


def read_words(path):
    return [int(line.split("#")[0], 16) for line in open(path) if line.split("#")[0].strip()]


def add_interval(words, wi, name, d):
    off, width = INTERVAL[name]
    mask = (1 << width) - 1
    iv = (words[wi + off] & mask) + d
    lo = 1 if name == "SHORT_PIN" else 0
    if not lo <= iv <= mask:
        raise Refused("the %s interval would become %d" % (name, iv))
    words[wi + off] = (words[wi + off] & ~mask & 0xFFFF) | iv


def move(words, cycle, by):
    try:
        tapes = tapedec.decode(words)
    except tapedec.TapeError as e:
        raise Refused("the tape does not decode: %s" % e)
    if len(tapes) != 1 or tapes[0].kind != "STREAM":
        raise Refused("not one STREAM tape")
    t = tapes[0]
    if by == 0:
        raise Refused("--by 0 moves nothing")
    k = next((j for j, (wi, c, nm) in enumerate(t.recs) if c == cycle and nm in ("SHORT_PIN", "LONG_PIN") and j > 0
              and not (nm == "LONG_PIN" and t.recs[j - 1][2] == "RESET")), None)
    if k is None:
        raise Refused("no pin record in cycle %d (the origin cannot move)" % cycle)
    prev_c = max(c for _wi, c, _nm in t.recs[:k] if c is not None)
    nxt = next(((wi, c, nm) for wi, c, nm in t.recs[k + 1:] if c is not None), None)
    new_c = cycle + by
    if new_c <= prev_c or (nxt is not None and new_c >= nxt[1]):
        raise Refused("cycle %d is not strictly between the neighbouring records (%d and %s)"
                      % (new_c, prev_c, "the end" if nxt is None else nxt[1]))
    out = list(words)
    wi, _c, nm = t.recs[k]
    add_interval(out, wi, nm, by)
    for wj, _cj, nj in t.recs[k + 1:]:
        if nj == "CHECKPOINT":
            break                                   # scheduled: its cycle is in the record; later intervals start from it
        if nj in INTERVAL:
            add_interval(out, wj, nj, -by)
            break
    # decode again: only that pin record's cycle may differ
    try:
        t2 = tapedec.decode(out)[0]
    except (tapedec.TapeError, IndexError) as e:
        raise Refused("the moved tape does not decode: %s" % e)
    want = [(new_c, m) if c == cycle else (c, m) for c, m in t.pins]
    if (t2.pins, t2.ops, t2.marks, t2.pairs, t2.cps, t2.e, t2.forced) != (want, t.ops, t.marks, t.pairs, t.cps, t.e, t.forced):
        raise Refused("internal: the moved tape differs from the original in more than that pin record")
    return out, wi


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("inp")
    ap.add_argument("out")
    ap.add_argument("--cycle", type=int, required=True)
    ap.add_argument("--by", type=int, required=True)
    a = ap.parse_args(argv)
    try:
        words = read_words(a.inp)
        out, wi = move(words, a.cycle, a.by)
    except (Refused, OSError, ValueError) as e:
        print('MOVEPIN REFUSED why="%s"' % str(e).replace('"', "'"))
        return 2
    text = "".join("%04X\n" % w for w in out)
    with open(a.out, "w") as f:
        f.write(text)
    n = sum(1 for x, y in zip(words, out) if x != y)
    print("MOVEPIN RESULT in=%s out=%s cycle=%d by=%d word=%d changed_words=%d sha256=%s"
          % (a.inp, a.out, a.cycle, a.by, wi, n, hashlib.sha256(text.encode()).hexdigest()))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
