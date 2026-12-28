#!/usr/bin/env python3
"""predict_tape.py (W11-DITTO B1): the tape the chip would record for a what-if run.

usage: predict_tape.py TRACE --like TAPE.words --out PRED.words [--expect WANT.words]
  TRACE     per-cycle trace of the what-if replay (ditto_dx_cli.exe whatif --trace; format of tools/ditto/trace.ml:
            C V M OP Q per cycle, cycle 0 = the tape origin R)
  --like    the recorded STREAM tape whose record control the run keeps: design ID, closing cycle e, MARKs, pair
            settings and P_STREAM changes (none of them is a host operation, tape.md 2.5, so the trace does not
            hold them). For a what-if that keeps the recorded schedule this is the input tape itself.
  --out     the predicted tape words (written only when the prediction could be made)
  --expect  a recorded tape to compare with, word for word

The words come from the record encoder tools/ditto/encode.py (Python, shares no code with the OCaml decoder and
replay), the same encoder the R1 cross-check X1 applies to a Verilog run's own M, OP and Q (test/rec/xcheck.py).
The like-tape is read with the independent decoder test/rec/tapedec.py.

Last line:  PREDICT RESULT words=N sha256=H like=PATH [expect=PATH expect_words=M expect_sha256=H2 equal=yes]
       or:  PREDICT RESULT ... equal=no first_diff=word:W predicted=XXXX expected=YYYY record=NAME cycle=C
       or:  PREDICT REFUSED why="..."
Exit 0: written (and equal to --expect if given); 1: written, differs from --expect; 2: refused, nothing written."""
import argparse
import hashlib
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "test", "rec"))
import encode as enc      # noqa: E402
import tapedec            # noqa: E402


class Refused(Exception):
    pass


def read_words(path):
    out = []
    with open(path) as f:
        for n, line in enumerate(f, 1):
            line = line.split("#")[0].strip()
            if line:
                try:
                    w = int(line, 16)
                except ValueError:
                    raise Refused("%s line %d: not a hex word" % (path, n))
                if not 0 <= w <= 0xFFFF:
                    raise Refused("%s line %d: more than 16 bits" % (path, n))
                out.append(w)
    return out


def words_text(words):
    return "".join("%04X\n" % w for w in words)


def one_closed_stream_tape(words, path):
    try:
        tapes = tapedec.decode(words)
    except tapedec.TapeError as e:
        raise Refused("%s does not decode: %s" % (path, e))
    if len(tapes) != 1:
        raise Refused("%s holds %d tapes, not 1" % (path, len(tapes)))
    t = tapes[0]
    if t.kind != "STREAM":
        raise Refused("%s is a %s tape; only STREAM tapes are predicted" % (path, t.kind))
    if t.truncated or t.partial or t.e is None or t.overflow is not None or t.reason != 0:
        raise Refused("%s is not a tape closed by RECCLOSE without OVERFLOW" % path)
    return t


def host_events(t):
    """pair settings, MARKs and P_STREAM changes of a recorded tape, as encode.encode takes them (the reading of
    test/rec/xcheck.py host_events: a changed P_next was in effect during the checkpoint's cycle)"""
    pairs = [(c, ((p >> 4) & 15, p & 15) if (p >> 9) & 1 else None) for c, p in t.pairs]
    pst, cur = [], 12
    for c, _pt, pn, _seq, _misr in t.cps:
        if pn != cur:
            pst.append((c - 1, pn))
            cur = pn
    return pairs, list(t.marks), pst


def predict(rows, like):
    """the words of the tape for the per-cycle rows, with the record control of the decoded tape [like]"""
    if len(rows) < like.e:
        raise Refused("the trace has %d cycles, the tape closes in cycle %d" % (len(rows), like.e))
    pairs, marks, pst = host_events(like)
    try:
        return enc.encode(rows[:like.e], like.design_id, close=like.e, pairs=pairs, marks=marks, pstream=pst).words
    except enc.EncodeError as e:
        raise Refused("the encoder refused the trace: %s" % e)


def first_diff(pred, want):
    """None, or (word index, predicted word or None, expected word or None, record name, record cycle) of the
    first differing word; the record is looked up in the expected tape, else in the predicted one"""
    n = min(len(pred), len(want))
    i = next((k for k in range(n) if pred[k] != want[k]), None)
    if i is None:
        if len(pred) == len(want):
            return None
        i = n
    name, cyc = "?", None
    for words in (want, pred):
        try:
            t = tapedec.decode(words)[0]
        except (tapedec.TapeError, IndexError):
            continue
        last_c = 0
        for k, (wi, c, nm) in enumerate(t.recs):
            nxt = t.recs[k + 1][0] if k + 1 < len(t.recs) else len(words)
            if c is not None:
                last_c = c
            if wi <= i < nxt:
                name, cyc = nm, (c if c is not None else last_c)
                break
        if name != "?":
            break
    return (i, pred[i] if i < len(pred) else None, want[i] if i < len(want) else None, name, cyc)


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("trace")
    ap.add_argument("--like", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--expect")
    a = ap.parse_args(argv)
    try:
        like = one_closed_stream_tape(read_words(a.like), a.like)
        try:
            _period, rows = enc.read_trace(a.trace)
        except (enc.EncodeError, OSError, ValueError) as e:
            raise Refused("trace %s: %s" % (a.trace, e))
        words = predict(rows, like)
        want = read_words(a.expect) if a.expect else None
    except (Refused, OSError) as e:
        print('PREDICT REFUSED why="%s"' % str(e).replace('"', "'"))
        return 2
    text = words_text(words)
    with open(a.out, "w") as f:
        f.write(text)
    line = "PREDICT RESULT words=%d sha256=%s like=%s" % (len(words), hashlib.sha256(text.encode()).hexdigest(), a.like)
    if want is None:
        print(line)
        return 0
    wsha = hashlib.sha256(words_text(want).encode()).hexdigest()
    line += " expect=%s expect_words=%d expect_sha256=%s" % (a.expect, len(want), wsha)
    d = first_diff(words, want)
    if d is None:
        print(line + " equal=yes")
        return 0
    i, p, w, name, cyc = d
    hx = lambda x: "none" if x is None else "%04X" % x
    print(line + " equal=no first_diff=word:%d predicted=%s expected=%s record=%s cycle=%s"
          % (i, hx(p), hx(w), name, "?" if cyc is None else cyc))
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
