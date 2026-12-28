#!/usr/bin/env python3
"""d3table.py (W11-DITTO B3): the judge and the table of demonstration D3, "record once, decode many".

usage: d3table.py OUT                      judge the outputs run-d3.sh left in OUT; print the table, one line per claim
                                           and 'D3 SUMMARY claims=N ok=K wrong=M verdict=PASS|FAIL'; write OUT/table.md
                                           and OUT/claims.txt; exit 0 iff every claim holds
       d3table.py flipcp IN.words OUT.words   a copy of a tape with bit 0 of the MISR of its first scheduled
                                           checkpoint flipped (red check R3)
       d3table.py passive DIR              is the recording in DIR one in which the chip drove nothing? Its Verilog run
                                           kept every pad the chip drives at 0 for the whole run (refpads.txt.gz: the
                                           23 pad bits uo_out[6:0], uio_out, uio_oe) and held the LISTEN pin at 0
                                           (provenance.json); last line 'PASSIVE ... verdict=passive|NOT-passive',
                                           exit 0 iff passive

What is compared with what (nothing the what-if tool says about itself is taken where a file can be compared):
  - decoded words: the pops files of the tool against result.json 'pops' of the archival recordings (the words the
    bench's host read from the chip in the Verilog simulation of the RTL);
  - predicted tapes: the words files of predict_tape.py against the archival tape.words, word for word and by the
    sha256 of the files;
  - the red checks R1 and R2 on the files as well: they hold when the comparison that is green for P1 / P2 is red;
  - from the tool's result line only: its checkpoint count, the count of changed operations, the horizon, and (R3)
    the refusal. The tool itself is tested in tools/ditto/dx/test/test_dx.py. A log has a result only if it holds
    exactly one result line and that line is its last line (checker fix 2, 2026-12-22): a log cut before it, two
    runs appended in one log, or a log that goes on after its result line makes the claims that read it wrong. A
    step that stands twice in rc.txt has no exit status.
The recordings: TA and TB are the two R3 recordings of G-C row W-04.r19.9O2.3M.p25 (UART receive, 9 data bits, odd
parity, 2 stop bits, 3 Mbaud, 40 MHz), TX is the transmit row W-01.r19.9O2.3M.p25 of set v4. Bit 0 of a delivered
word is the parity-error flag (isa.md 10.6.6; docs/plans/w7-a5b/README.md section 0).
Nothing is written beside this file or under test/rec (after B9, A1, 2026-12-23): the bytecode cache is switched
off before test/rec/tapedec.py is imported, whatever options Python was started with."""
import gzip
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", "..", "..", ".."))
sys.dont_write_bytecode = True     # nothing is written under the tree that is read (after B9, A1)
sys.path.insert(0, os.path.join(ROOT, "test", "rec"))
import tapedec            # noqa: E402

ROW = "W-04.r19.9O2.3M.p25"
TA = os.path.join(ROOT, "docs", "plans", "w7-a5", "r3", "set", ROW)
TB = os.path.join(ROOT, "docs", "plans", "w9", "q28r", "r3set", ROW)
TX = os.path.join(ROOT, "docs", "plans", "w7-a3", "set4", "W-01.r19.9O2.3M.p25")
EDIT_CYCLE, MOVE_FROM, MOVE_TO = 8737, 13497, 13496


def words_of(path):
    try:
        return [int(line.split("#")[0], 16) for line in open(path) if line.split("#")[0].strip()]
    except (OSError, ValueError):
        return None


def sha(path):
    try:
        return hashlib.sha256(open(path, "rb").read()).hexdigest()
    except OSError:
        return None


def text_of(path):
    try:
        return open(path).read()
    except OSError:
        return ""


def result(path, prefix="WHATIF RESULT"):
    """(verdict, fields, line) of the result line of a log: its one line that starts with PREFIX, which must be its
    last line (checker fix 2: a log with no result line, with two, or with lines after it is a log without a result)"""
    body = [line for line in text_of(path).splitlines() if line.strip()]
    lines = [line for line in body if line.startswith(prefix)]
    if len(lines) != 1 or body[-1] != lines[0]:
        return None, {}, ""
    t = lines[-1].split()
    return t[2] if len(t) > 2 else None, dict(kv.split("=", 1) for kv in t[3:] if "=" in kv), lines[-1]


def read_pops(path):
    """[(cycle, word or None, status)] or None when the file is missing or cannot be read"""
    if not os.path.exists(path):
        return None
    out = []
    try:
        for line in open(path):
            if line.startswith("#") or not line.strip():
                continue
            _k, cyc, _core, _count, word, status = line.split()
            out.append((int(cyc), None if word == "-" else int(word, 16), status))
    except ValueError:
        return None
    return out


def rc_of(out):
    rc = {}
    for line in text_of(os.path.join(out, "rc.txt")).splitlines():
        f = line.split()
        if len(f) == 2 and f[1].lstrip("-").isdigit():
            rc[f[0]] = None if f[0] in rc else int(f[1])     # a step that stands twice (two runs in one file) has no status
    return rc


def flags(words):
    return [i for i, w in enumerate(words) if w is not None and w & 1]


def first_diff(a, b):
    n = min(len(a), len(b))
    i = next((k for k in range(n) if a[k] != b[k]), None)
    return i if i is not None else (None if len(a) == len(b) else n)


def qbit_name(k):
    return "uo_out[%d]" % k if k < 7 else "uio_out[%d]" % (k - 7) if k < 15 else "uio_oe[%d]" % (k - 15)


def tx_first_drive():
    """'C:signal' of the first cycle in which the transmit row's own Verilog run drives a pad to a non-zero value"""
    for line in gzip.open(os.path.join(TX, "refpads.txt.gz"), "rt"):
        f = line.split("#")[0].split()
        if len(f) == 2 and f[0].isdigit() and int(f[1], 16) != 0:
            v = int(f[1], 16)
            return "%d:%s" % (int(f[0]), qbit_name((v & -v).bit_length() - 1))
    return None


def passive(d):
    """(pad values seen in the recording's Verilog run, as sorted hex strings; LISTEN pin held 0 per provenance.json)"""
    vals = set()
    for line in gzip.open(os.path.join(d, "refpads.txt.gz"), "rt"):
        f = line.split("#")[0].split()
        if len(f) == 2 and f[0].isdigit():
            vals.add("%06X" % int(f[1], 16))
    return sorted(vals), '"listen_pin": "ui_in[4] held 0"' in text_of(os.path.join(d, "provenance.json"))


def passive_cmd(d):
    vals, listen0 = passive(d)
    ok = vals == ["000000"] and listen0
    print("PASSIVE dir=%s pad_values=%s listen_held_0=%s verdict=%s"
          % (os.path.basename(d.rstrip("/")), ",".join(vals) or "none", "yes" if listen0 else "no", "passive" if ok else "NOT-passive"))
    return 0 if ok else 1


def hx(w):
    return "none" if w is None else "0x%04X" % w


def judge(out):
    claims = []

    def claim(name, ok, text):
        claims.append((name, bool(ok), text))
        return bool(ok)

    rc = rc_of(out)
    ta, tb = words_of(os.path.join(TA, "tape.words")), words_of(os.path.join(TB, "tape.words"))
    t_a, t_b = tapedec.decode(ta)[0], tapedec.decode(tb)[0]
    chip_a = json.load(open(os.path.join(TA, "result.json")))["pops"]
    chip_b = json.load(open(os.path.join(TB, "result.json")))["pops"]
    popc = [c for c, o in t_a.ops if o[0] == 4]
    n_cp = len(t_a.cps) + 1
    cp_want = "%d/%d" % (n_cp, n_cp)
    rows, reds = [], []

    def fl(words):
        return "words %s" % ", ".join(map(str, flags(words))) if words and flags(words) else "none" if words else "–"

    def tp(pw, d, want, s_pred, s_want, label):
        if pw is None:
            return "no prediction"
        if d is not None:
            return "NOT equal: first at word %d" % d
        return "%s %s: %d of %d words, SHA-256 %s" % ("equals" if s_pred == s_want else "NOT", label, len(want), len(want), "equal" if s_pred == s_want else "NOT equal")

    # the archival pair, as the page describes it
    ops_diff = [(c, a, b) for (c, a), (_c2, b) in zip(t_a.ops, t_b.ops) if a != b]
    n_word_diff = sum(1 for x, y in zip(ta, tb) if x != y)
    claim("pair.inputs", t_a.pins == t_b.pins and len(t_a.pins) - 1 == 121 and t_a.e == t_b.e,
          "TA and TB hold the same %d pin records and cover the same %d cycles" % (len(t_a.pins) - 1, t_a.e))
    claim("pair.ops", len(t_a.ops) == len(t_b.ops) and [c for c, _o in t_a.ops] == [c for c, _o in t_b.ops]
          and ops_diff == [(EDIT_CYCLE, (1, 0x004, 0x035A), (1, 0x004, 0x0404))],
          "their %d host operations are in the same cycles and differ in one data word: %s"
          % (len(t_a.ops), ["cycle %d: %s -> %s" % (c, hx(a[2]), hx(b[2])) for c, a, b in ops_diff]))
    claim("pair.words", len(ta) == len(tb) and n_word_diff > 0,
          "the two tape files have %d words each and differ in %d" % (len(ta), n_word_diff))
    pas = {"TA": passive(TA), "TB": passive(TB)}
    claim("pair.passive", all(v == (["000000"], True) for v in pas.values()),
          "in the chip runs of TA and TB every pad the chip drives stayed 0 and no bidirectional pad was enabled (pad values seen: TA %s, TB %s); "
          "LISTEN pin held 0 (off): TA %s, TB %s" % (",".join(pas["TA"][0]), ",".join(pas["TB"][0]), pas["TA"][1], pas["TB"][1]))
    claim("chip.flags", flags(chip_a) == [14, 15] and flags(chip_b) == [] and len(chip_a) == len(chip_b) == 18,
          "the chip delivered 18 words in each run; with the parity-error flag: TA %s, TB %s" % (flags(chip_a), flags(chip_b)))

    def run_ok(step, name, also=()):
        v, f, line = result(os.path.join(out, step + ".log"))
        good = rc.get(step) == 0 and v == "OK" and all(rc.get(s) == 0 for s in also)
        claim(name + ".run", good, "step %s: rc %s, %s" % (step, rc.get(step), line[:60] or "no result line"))
        return f

    def words_claim(name, pops, chip, what, cycles=None, no_later=None):
        got = None if pops is None else [w for _c, w, _s in pops]
        ok = got == chip and all(s == "ok" for _c, _w, s in pops)
        if ok and cycles is not None:
            ok = [c for c, _w, _s in pops] == cycles
        if ok and no_later is not None:
            ok = len(pops) == len(no_later) and all(c <= c0 for (c, _w, _s), c0 in zip(pops, no_later))
        same = 0 if got is None else sum(1 for x, y in zip(got, chip) if x == y)
        claim(name + ".words", ok, "%s: %s words decoded offline, %d of %d equal to the chip's"
              % (what, "no" if got is None else len(got), same, len(chip)))
        return got, same

    def tape_claim(name, step, want_words, want_path, label):
        pw = words_of(os.path.join(out, step + ".words"))
        s1, s2 = sha(os.path.join(out, step + ".words")), sha(want_path)
        d = None if pw is None else first_diff(pw, want_words)
        ok = pw is not None and d is None and s1 is not None and s1 == s2
        txt = ("%s: predicted tape %s; sha256 %s, %s's file %s"
               % (name, "missing" if pw is None else ("%d of %d words equal" % (len(want_words), len(want_words)) if d is None
                                                      else "differs first at word %d" % d), s1, label, s2))
        claim(name + ".tape", ok, txt)
        return pw, s1, s2, d

    # P1: as recorded
    f = run_ok("p1", "p1", also=("p1-tape",))
    claim("p1.checkpoints", f.get("baseline_checkpoints") == cp_want, "P1: checkpoints of TA matching in the replay: %s (wanted %s)" % (f.get("baseline_checkpoints"), cp_want))
    g1, same1 = words_claim("p1", read_pops(os.path.join(out, "p1.pops")), chip_a, "P1", cycles=popc)
    _pw, s1, s1w, _d = tape_claim("p1", "p1", ta, os.path.join(TA, "tape.words"), "TA")
    claim("p1.horizon", f.get("horizon") == "none" and f.get("first_q_diff") == "none", "P1: horizon %s, first difference of pads or program counters %s" % (f.get("horizon"), f.get("first_q_diff")))
    rows.append("| P1 | as recorded | %d of %d (TA) | %s | %s | %s |"
                % (same1, len(chip_a), fl(g1), tp(_pw, _d, ta, s1, s1w, "TA"), f.get("horizon")))

    # P2: one host operation changed
    f = run_ok("p2", "p2", also=("p2-tape",))
    edit_line = "edit: cycle %d: OP 1.004.035A -> 1.004.0404" % EDIT_CYCLE
    claim("p2.edit", f.get("changed_ops") == "1" and edit_line in text_of(os.path.join(out, "p2.log")),
          "P2: operations changed against the recording: %s (%s)" % (f.get("changed_ops"), edit_line))
    claim("p2.checkpoints", f.get("baseline_checkpoints") == cp_want, "P2: checkpoints of TA matching in the recorded-run replay: %s" % f.get("baseline_checkpoints"))
    g2, same2 = words_claim("p2", read_pops(os.path.join(out, "p2.pops")), chip_b, "P2", cycles=popc)
    pw2, s2, s2w, d2 = tape_claim("p2", "p2", tb, os.path.join(TB, "tape.words"), "TB")
    claim("p2.horizon", f.get("horizon") == "none", "P2: horizon %s" % f.get("horizon"))
    fq = f.get("first_q_diff", "none")
    cq = int(fq.split(":")[0]) if fq.split(":")[0].isdigit() else None
    cps_equal = [c for (c, *_r1), (_c, *_r2) in zip(t_a.cps, t_b.cps) if _r1[-1] == _r2[-1]]
    lo, hi = max([EDIT_CYCLE] + cps_equal), min([c for (c, *_r1), (_c, *_r2) in zip(t_a.cps, t_b.cps) if _r1[-1] != _r2[-1]] or [t_a.e])
    claim("p2.firstdiff", cq is not None and lo < cq <= hi,
          "P2: the two decoders' runs first differ in cycle %s; the chip's two tapes put it in (%d, %d]" % (fq, lo, hi))
    rows.append("| P2 | sample point 0x0404: %s of %d host operations changed | %d of %d (TB) | %s | %s | %s |"
                % (f.get("changed_ops"), len(t_a.ops), same2, len(chip_b), fl(g2), tp(pw2, d2, tb, s2, s2w, "TB"), f.get("horizon")))

    # P1f: pops by an infinitely fast host
    f = run_ok("p1f", "p1f")
    g3, same3 = words_claim("p1f", read_pops(os.path.join(out, "p1f.pops")), chip_a, "P1 with a fast host", no_later=popc)
    claim("p1f.mode", f.get("pop_mode") == "fast" and f.get("horizon") == "none", "P1f: pop mode %s, horizon %s" % (f.get("pop_mode"), f.get("horizon")))
    rows.append("| P1f | as recorded, pops by a fast host | %d of %d (TA) | %s | not predicted | %s |"
                % (same3, len(chip_a), fl(g3), f.get("horizon")))

    # A: a program that drives a pad
    f = run_ok("a", "a")
    want_h = tx_first_drive()
    claim("a.horizon", want_h is not None and f.get("horizon") == want_h,
          "A: horizon %s; that program's own Verilog run first drives a pad in %s" % (f.get("horizon"), want_h))
    h = f.get("horizon", "none")
    rows.append("| A | host operations of a transmit recording | – | – | – | cycle %s, `%s` |"
                % tuple((h.split(":") + ["?"])[:2]))

    # R1: a tape that is not the true record, decoder as recorded
    mv = words_of(os.path.join(out, "ta-moved.words"))
    try:
        t_m = tapedec.decode(mv)[0] if mv else None
    except tapedec.TapeError:
        t_m = None
    want_pins = [(MOVE_TO, m) if c == MOVE_FROM else (c, m) for c, m in t_a.pins]
    claim("r1.tape", t_m is not None and t_m.pins == want_pins and (t_m.ops, t_m.cps, t_m.e, t_m.forced) == (t_a.ops, t_a.cps, t_a.e, t_a.forced),
          "R1: the moved tape is TA with the pin record of cycle %d in cycle %d and nothing else changed" % (MOVE_FROM, MOVE_TO))
    f = run_ok("r1", "r1", also=("r-move",))
    claim("r1.checkpoints", f.get("baseline_checkpoints") == cp_want, "R1: checkpoints of the moved tape matching in its replay: %s" % f.get("baseline_checkpoints"))
    pr = read_pops(os.path.join(out, "r1.pops"))
    gr = None if pr is None else [w for _c, w, _s in pr]
    dif = [] if gr is None else [i for i, (x, y) in enumerate(zip(gr, chip_a)) if x != y]
    red1 = gr is not None and len(gr) == len(chip_a) and gr != chip_a
    claim("r1.red", red1, "R1: the words of the moved tape are NOT the chip's (required: red): %s"
          % ("no words" if gr is None else ["word %d: %s offline, %s chip" % (i, hx(gr[i]), hx(chip_a[i])) for i in dif]))
    claim("r1.word", gr is not None and dif == [14] and gr[14] == chip_b[14] == 0x554,
          "R1: only word 14 differs, and it is the word without the flag (0x0554), as the run without the fault delivers")
    reds.append("| R1 | TA with one input edge moved from cycle %d to %d | checkpoints %s match; words equal to the chip's: %s of %d%s | %s |"
                % (MOVE_FROM, MOVE_TO, f.get("baseline_checkpoints"), "–" if gr is None else len(chip_a) - len(dif), len(chip_a),
                   "".join(" (word %d: %s offline, %s chip)" % (i, hx(gr[i]), hx(chip_a[i])) for i in dif), "red, as required" if red1 else "NOT RED"))

    # R2: the same tape with P2's operation
    f = run_ok("r2", "r2")
    r2w = words_of(os.path.join(out, "r2.words"))
    wpin = [i for i, c, name in t_b.recs if c == MOVE_FROM and name == "SHORT_PIN"]
    d = None if r2w is None else first_diff(r2w, tb)
    red2 = r2w is not None and d is not None and rc.get("r2-tape") == 1
    claim("r2.red", red2, "R2: the tape predicted from the moved tape is NOT TB (required: red): %s"
          % ("no prediction" if r2w is None else "equal" if d is None else "first differing word %d" % d))
    claim("r2.where", red2 and wpin == [d], "R2: the first differing word is the pin record of cycle %d (word %s)" % (MOVE_FROM, wpin))
    reds.append("| R2 | the same tape, with P2's change | predicted tape against TB: %s | %s |"
                % ("no prediction" if r2w is None else "equal" if d is None else "differs, first at word %d (the input record of cycle %d)" % (d, MOVE_FROM),
                   "red, as required" if red2 else "NOT RED"))

    # R3: a tape that does not replay
    fl = words_of(os.path.join(out, "ta-cpflip.words"))
    dw = [] if fl is None or len(fl) != len(ta) else [i for i in range(len(ta)) if fl[i] != ta[i]]
    cpw = {i + k for i, _c, name in t_a.recs if name == "CHECKPOINT" for k in (1, 2)}
    claim("r3.tape", len(dw) == 1 and dw[0] in cpw and bin(fl[dw[0]] ^ ta[dw[0]]).count("1") == 1,
          "R3: the flipped tape is TA with one bit of one checkpoint MISR word changed (words differing: %s)" % dw)
    v, _f, line = result(os.path.join(out, "r3.log"))
    cyc = next((c for i, c, name in t_a.recs if name == "CHECKPOINT" and dw and i < dw[0] <= i + 2), None)
    refused = rc.get("r3") == 2 and v == "REFUSED" and cyc is not None and ("checkpoint of cycle %d" % cyc) in line \
        and not os.path.exists(os.path.join(out, "r3.pops"))
    claim("r3.refused", refused, "R3: the tool refuses the flipped tape and predicts nothing: rc %s, %s" % (rc.get("r3"), line[:150] or "no result line"))
    reds.append("| R3 | TA with one bit of the checkpoint of cycle %s flipped | %s | %s |"
                % (cyc, "that checkpoint does not match; nothing is predicted" if refused else (v or "no result"), "refused, as required" if refused else "NOT REFUSED"))

    table = ["| | Decoder, on TA's inputs | Words equal to the chip's | Parity-error flag | Predicted tape | Horizon |",
             "|---|---|---|---|---|---|"] + rows + [
             "",
             "| | Red check | Result | |",
             "|---|---|---|---|"] + reds + [
             "",
             "sha256 of P1's predicted tape: `%s`; of TA's tape file: `%s`" % (s1, s1w),
             "sha256 of P2's predicted tape: `%s`; of TB's tape file: `%s`" % (s2, s2w),
             "TA and TB: %d words each, %d differ; %d pin records, %d host operations, %d checkpoints, %d cycles."
             % (len(ta), n_word_diff, len(t_a.pins) - 1, len(t_a.ops), n_cp, t_a.e)]
    return claims, table


def flipcp(inp, outp):
    words = words_of(inp)
    t = tapedec.decode(words)[0]
    i, c = next((i, c) for i, c, name in t.recs if name == "CHECKPOINT")
    words[i + 2] ^= 1
    with open(outp, "w") as f:
        f.write("".join("%04X\n" % w for w in words))
    print("FLIPCP RESULT in=%s out=%s word=%d checkpoint_cycle=%d bit=MISR[0]" % (inp, outp, i + 2, c))
    return 0


def main(argv):
    if len(argv) == 3 and argv[0] == "flipcp":
        return flipcp(argv[1], argv[2])
    if len(argv) == 2 and argv[0] == "passive":
        return passive_cmd(argv[1])
    if len(argv) != 1:
        print(__doc__.split("\n\n")[1], file=sys.stderr)
        return 2
    out = argv[0]
    claims, table = judge(out)
    print("\n".join(table))
    print()
    lines = ["D3CLAIM %s %s: %s" % ("ok" if ok else "wrong", name, text) for name, ok, text in claims]
    print("\n".join(lines))
    wrong = sum(1 for _n, ok, _t in claims if not ok)
    summary = "D3 SUMMARY claims=%d ok=%d wrong=%d verdict=%s" % (len(claims), len(claims) - wrong, wrong, "PASS" if wrong == 0 else "FAIL")
    with open(os.path.join(out, "table.md"), "w") as f:
        f.write("\n".join(table) + "\n")
    with open(os.path.join(out, "claims.txt"), "w") as f:
        f.write("\n".join(lines) + "\n" + summary + "\n")
    print(summary)
    return 0 if wrong == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
