#!/usr/bin/env python3
"""tapedump.py (W11-DITTO B7): a STREAM tape as text, through the independent decoder test/rec/tapedec.py.

  tools/hostguard/hostguard.sh /usr/bin/python3 -I docs/plans/w11/ditto/b7/tapedump.py TAPE.words

One line per record, in tape cycles (cycle 0 = R, the first cycle after the reset release, tape 2.2):
  TAPE design_id=0x........ words=N e=E (cycles [0, E)) closed=RECCLOSE|...
  PIN <cycle> M=0x.... listen=<ui_in[4]> scl=<uio_in[2]> sda=<uio_in[3]> [what changed]
      M is the 13 inputs after the chip's two-flop synchronizers (M index 4 = ui_in[4], 5 + j = uio_in[j], tape 2.3);
      a pad change shows in M two cycles after the cycle in which the pad changed.
  OP <cycle> <type>.<addr>.<data>      host operation (tape 2.5: type 0 program, 1 config, 2 core control, 3 push, ...)
  CP <cycle> misr=0x........           scheduled checkpoint;  FORCED misr=0x........  the closing one
No expectation and no judgement is made here."""
import os
import sys

sys.dont_write_bytecode = True     # no cache under the tree a tool is started from (after B9, ruling Q4)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "..", "..", "..", "..", "test", "rec")))
import tapedec      # noqa: E402

NAMES = {4: "listen", 7: "scl", 8: "sda"}


def main(argv):
    if len(argv) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    words = [int(x, 16) for x in open(argv[0]).read().split()]
    tapes = tapedec.decode(words)
    for t in tapes:
        closed = "OVERFLOW" if t.overflow else "TRUNCATED" if t.truncated else "RECCLOSE" if t.e is not None else "open"
        print("TAPE design_id=0x%08X words=%d e=%s (cycles [0, %s)) closed=%s" % (t.design_id or 0, len(words), t.e, t.e, closed))
        ev = [(c, 0, "PIN", m) for c, m in t.pins] + [(c, 1, "OP", o) for c, o in t.ops] + [(cp[0], 2, "CP", cp[-1]) for cp in t.cps]
        prev = None
        for c, _k, kind, x in sorted(ev, key=lambda e: (e[0], e[1])):
            if kind == "PIN":
                ch = "" if prev is None else " ".join("%s %d->%d" % (NAMES.get(b, "M[%d]" % b), (prev >> b) & 1, (x >> b) & 1)
                                                      for b in range(13) if (prev ^ x) >> b & 1)
                print("PIN %d M=0x%04X listen=%d scl=%d sda=%d%s" % (c, x, (x >> 4) & 1, (x >> 7) & 1, (x >> 8) & 1, "  [" + ch + "]" if ch else ""))
                prev = x
            elif kind == "OP":
                print("OP %d %d.%03X.%04X" % ((c,) + tuple(x)))
            else:
                print("CP %d misr=0x%08X" % (c, x))
        if t.forced is not None:
            print("FORCED misr=0x%08X" % (t.forced if isinstance(t.forced, int) else t.forced[-1]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
