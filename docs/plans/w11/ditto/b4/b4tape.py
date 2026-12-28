#!/usr/bin/env python3
"""b4tape.py (W11-DITTO B4): the tape and the host's view of one RTL run, read from its pin log alone, and the
comparison of a run with the tape predicted for it. Standard library and the record bench's readers (test/rec:
capture.py, deframe.py, tapedec.py, hostframes.py; not changed).

  b4tape.py extract RUNDIR --spec SPEC.json --out DIR
      RUNDIR/pins.txt[.gz]: the chip's ports in every simulated cycle (tb_rec.v). The tape is deframed from the
      trace-port pads named by SPEC (W, k_trace, frame_pads, trace_pads) from the first cycle of the frame that
      maps the trace port (WCFG unit 3) on, and must decode as one closed STREAM tape; the host frames are read
      back from the SPI pins (MOSI, and MISO = uo_out[7] at every rising SCK).
      Writes DIR/tape.words and DIR/host.json {R_sim, cycles, frames [{first, last, name, mosi, miso}], acks,
      xfers [{first, cnt, words}], rx_words (every word the host received from an RX FIFO, in order)}.
      Prints 'B4TAPE words=N e=E pins=P ops=K pops=Q rx_words=W acks=ok|bad sha256=...'; refusal: 'B4TAPE REFUSED
      why="..."', exit 2.
  b4tape.py compare --name NAME --pred PRED.words --pred-pops PRED.pops --run DIR --ta TA.words --listen 0|1
                    [--r1 R1LOG] [--row ROW.json]
      DIR: an extract output. Checks, one line 'B4CMP ok|wrong <check>: ...' each:
        tape     the run's tape equals PRED.words word for word (the first differing word is named)
        pins     the run's pin records are TA's, the LISTEN pin (M index 4) at 1 from cycle 2 if --listen 1
        pops     the run's pop operations are in the cycles of PRED.pops
        words    the words the host received over SPI are the words of PRED.pops, in order
        acks     every frame but XFER was acknowledged
        r1       (with --r1) the R1 replay of the run's tape: PASS with padmismatch=0
      Last line 'B4CMP SUMMARY name=N checks=C ok=K wrong=M tape_equal=yes|no words_equal=yes|no
      verdict=PASS|FAIL'; exit 0 iff PASS. --row writes the row of the table as JSON.
  b4tape.py samepins RUNDIR TADIR
      the pin logs of a run and of the recording, cycle by cycle over the cycles both hold: the chip's outputs
      (uo_out, uio_out, uio_oe) from the first cycle after the reset release, its inputs (ui_in, uio_in, rst_n)
      wherever the recording's log is not X. Prints 'B4PINS equal=yes cycles=N ...' or 'B4PINS equal=no cycles=N
      first_diff=cycle:C column:NAME run=0x.. recording=0x..'; exit 0 iff equal.
  b4tape.py table --notes NOTES.json --out TABLE.md ROW.json...
      the table of the page from compare's rows; NOTES {name: what was changed}. Prints 'B4TABLE rows=N pass=P
      fail=F'; exit 0 iff every row is PASS.
      Nothing is written under the repository (after B9, A1, 2026-12-23): the bytecode cache is switched off
      before the modules of test/rec and of this directory are imported."""
import argparse
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", "..", "..", ".."))
sys.dont_write_bytecode = True     # nothing is written under the tree that is read (after B9, A1)
sys.path.insert(0, os.path.join(ROOT, "test", "rec"))
sys.path.insert(0, HERE)
import capture            # noqa: E402
import deframe            # noqa: E402
import hostframes as hf   # noqa: E402
import tapedec            # noqa: E402
import b4plan             # noqa: E402


class Refused(Exception):
    pass


def rd(path):
    with open(path) as f:
        return f.read()


def words_of(path):
    return [int(x, 16) for x in rd(path).split() if not x.startswith("#")]


def sha_words(words):
    return hashlib.sha256("".join("%04X\n" % w for w in words).encode("ascii")).hexdigest()


def decode1(words, what):
    try:
        ts = tapedec.decode(words)
    except tapedec.TapeError as e:
        raise Refused("%s does not decode: %s" % (what, e))
    if len(ts) != 1:
        raise Refused("%s holds %d tapes, not 1" % (what, len(ts)))
    return ts[0]


def extract(rundir, spec_path, out):
    pp = os.path.join(rundir, "pins.txt")
    if not os.path.exists(pp):
        pp += ".gz"
    try:
        p = capture.read_pins(pp)
    except (ValueError, OSError) as e:
        raise Refused(str(e))
    spec = json.loads(rd(spec_path))
    rel = next((c for c in range(p.n) if p.rstn[c] == 1), None)
    if rel is None:
        raise Refused("rst_n is never released")
    fr = capture.spi_frames(p.ui, p.uo)
    if any(f.get("open") for f in fr):
        raise Refused("the pin log ends inside a host frame")
    mapf = [f for f in fr if f["mosi"] and f["mosi"][0] == 0x23 and f["mosi"][1] == 0x00]
    if not mapf:
        raise Refused("no frame maps the trace port (WCFG unit 3, address 0)")
    r = deframe.deframe(p.uo, spec["W"], spec["k_trace"], spec["frame_pads"],
                        {int(m): v for m, v in spec["trace_pads"].items()}, start=mapf[0]["first"], end=None)
    if r.errors:
        raise Refused("deframe: %d errors, first: %s" % (len(r.errors), r.errors[0]))
    t = decode1(r.words, "the trace-port stream")
    if t.kind != "STREAM" or t.e is None:
        raise Refused("the trace-port stream is not a closed STREAM tape")
    frames, xfers, rx, bad = [], [], [], []
    for f in fr:
        name = b4plan.frame_name(f["mosi"])
        ent = {"first": f["first"], "last": f["last"], "name": name, "mosi": f["mosi"], "miso": f["miso"]}
        frames.append(ent)
        if name == "XFER":
            cmd, n = f["mosi"][0], f["mosi"][1]
            cnt = f["miso"][1]
            eff = min(n >> 4, cnt >> 4) if (cmd >> 2) & 3 != 3 and cnt != 0xFF else 0
            ws = hf.words_from(f["miso"], 2, eff)
            xfers.append({"first": f["first"], "cnt": cnt, "words": ws})
            rx += ws
        elif len(f["miso"]) < 2 or f["miso"][1] != (~f["mosi"][0] & 0xFF):
            bad.append("%s in cycle %d: MISO byte 1 0x%02X" % (name, f["first"], f["miso"][1] if len(f["miso"]) > 1 else -1))
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "tape.words"), "w") as f:
        f.write("".join("%04X\n" % w for w in r.words))
    host = {"R_sim": rel + 2, "cycles": p.n, "frames": frames, "acks": "ok" if not bad else "bad", "bad_acks": bad,
            "xfers": xfers, "rx_words": rx, "tape_sha256": sha_words(r.words),
            "deframe_window": [mapf[0]["first"], None]}
    with open(os.path.join(out, "host.json"), "w") as f:
        json.dump(host, f)
        f.write("\n")
    print("B4TAPE words=%d e=%d pins=%d ops=%d pops=%d rx_words=%d acks=%s sha256=%s"
          % (len(r.words), t.e, len(t.pins), len(t.ops), sum(1 for c, o in t.ops if o[0] == 4), len(rx), host["acks"],
             host["tape_sha256"]))
    return 0


def read_pops(path):
    """ditto_dx pops file: K CYCLE CORE COUNT WORD STATUS -> [(cycle, word or None, status)]"""
    out = []
    for line in rd(path).splitlines():
        t = line.split()
        if not t or t[0].startswith("#"):
            continue
        out.append((int(t[1]), None if t[4] == "-" else int(t[4], 16), t[5]))
    return out


def compare(a):
    lines, wrong = [], 0

    def chk(ok, name, msg):
        nonlocal wrong
        if not ok:
            wrong += 1
        lines.append("B4CMP %s %s: %s" % ("ok" if ok else "wrong", name, msg))

    pred = words_of(a.pred)
    got = words_of(os.path.join(a.run, "tape.words"))
    host = json.loads(rd(os.path.join(a.run, "host.json")))
    ta = decode1(words_of(a.ta), "the recording")
    tg = decode1(got, "the run's tape")
    tape_equal = pred == got
    if tape_equal:
        chk(True, "tape", "%d words, equal word for word; sha256 %s" % (len(got), sha_words(got)))
    else:
        k = next((i for i in range(min(len(pred), len(got))) if pred[i] != got[i]), min(len(pred), len(got)))
        chk(False, "tape", "predicted %d words, the run %d; first differing word %d: predicted %s, the run %s"
            % (len(pred), len(got), k, "0x%04X" % pred[k] if k < len(pred) else "none", "0x%04X" % got[k] if k < len(got) else "none"))
    want_pins = b4plan.expected_pins(ta.pins, a.listen == 1)
    if list(tg.pins) == want_pins:
        chk(True, "pins", "%d pin records, the recording's%s" % (len(tg.pins), " with the LISTEN pin at 1 from cycle 2" if a.listen else ""))
    else:
        k = next((i for i in range(min(len(want_pins), len(tg.pins))) if want_pins[i] != tg.pins[i]), min(len(want_pins), len(tg.pins)))
        chk(False, "pins", "%d pin records, %d expected; first difference at record %d: the run %s, expected %s"
            % (len(tg.pins), len(want_pins), k, tg.pins[k] if k < len(tg.pins) else None, want_pins[k] if k < len(want_pins) else None))
    pp = read_pops(a.pred_pops)
    ok_pops = [(c, w) for c, w, s in pp if s == "ok"]
    other = [(c, s) for c, w, s in pp if s != "ok"]
    run_pops = [c for c, o in tg.ops if o[0] == 4]
    chk(run_pops == [c for c, w in ok_pops] and not other, "pops",
        "%d pop operations in the run, %d predicted%s" % (len(run_pops), len(ok_pops), "" if not other else "; predicted pops not claimed: %s" % other[:3]))
    words_equal = host["rx_words"] == [w for c, w in ok_pops] and not other
    if words_equal:
        chk(True, "words", "%d words received by the host over SPI, equal to the predicted words in order" % len(host["rx_words"]))
    else:
        pw = [w for c, w in ok_pops]
        k = next((i for i in range(min(len(pw), len(host["rx_words"]))) if pw[i] != host["rx_words"][i]), min(len(pw), len(host["rx_words"])))
        chk(False, "words", "the host received %d words, %d predicted; first difference at word %d: received %s, predicted %s"
            % (len(host["rx_words"]), len(pw), k, "0x%04X" % host["rx_words"][k] if k < len(host["rx_words"]) else "none",
               "0x%04X" % pw[k] if k < len(pw) else "none"))
    chk(host["acks"] == "ok", "acks", "%d frames; %s" % (len(host["frames"]), "all acknowledged" if host["acks"] == "ok" else "; ".join(host["bad_acks"][:3])))
    r1 = None
    if a.r1:
        r1l = [x for x in rd(a.r1).splitlines() if x.startswith("R1REPLAY RESULT")]
        r1 = r1l[-1] if r1l else ""
        chk(r1.startswith("R1REPLAY RESULT PASS ") and " padmismatch=0 " in r1 + " ", "r1", r1[:260] or "no result line")
    for x in lines:
        print(x)
    verdict = "PASS" if wrong == 0 else "FAIL"
    print("B4CMP SUMMARY name=%s checks=%d ok=%d wrong=%d tape_equal=%s words_equal=%s verdict=%s"
          % (a.name, len(lines), len(lines) - wrong, wrong, "yes" if tape_equal else "no", "yes" if words_equal else "no", verdict))
    if a.row:
        row = {"name": a.name, "verdict": verdict, "tape_equal": tape_equal, "words_equal": words_equal,
               "tape_words": len(got), "pred_words": len(pred), "tape_sha256": sha_words(got), "pred_sha256": sha_words(pred),
               "pins": len(tg.pins), "pins_equal": list(tg.pins) == want_pins, "ops": len(tg.ops), "pops": len(run_pops),
               "pred_pops": len(ok_pops), "rx_words": len(host["rx_words"]), "rx": host["rx_words"], "listen": a.listen,
               "checkpoints": len(tg.cps), "e": tg.e, "r1": r1, "xfer_cnt": [x["cnt"] >> 4 for x in host["xfers"]],
               "checks": lines}
        with open(a.row, "w") as f:
            json.dump(row, f, indent=1, sort_keys=True)
            f.write("\n")
    return 0 if wrong == 0 else 1


def samepins(run, ta):
    def load(d):
        pp = os.path.join(d, "pins.txt")
        return capture.read_pins(pp if os.path.exists(pp) else pp + ".gz")
    try:
        a, b = load(run), load(ta)
    except (ValueError, OSError) as e:
        raise Refused(str(e))
    n = min(a.n, b.n)
    rel = next((c for c in range(b.n) if b.rstn[c] == 1), 0)
    for c in range(n):
        for col in ("ui", "uio", "rstn", "uo", "uioo", "uioe"):
            x, y = getattr(a, col)[c], getattr(b, col)[c]
            if col in ("ui", "uio", "rstn"):
                if y < 0:
                    continue
            elif c < rel + 2:
                continue
            if x != y:
                print("B4PINS equal=no cycles=%d first_diff=cycle:%d column:%s run=0x%X recording=0x%X" % (n, c, col, x & 0xFFFF, y & 0xFFFF))
                return 1
    print("B4PINS equal=yes cycles=%d (run %d, recording %d): inputs where the recording is not X, outputs from cycle %d"
          % (n, a.n, b.n, rel + 2))
    return 0


def table(notes_path, out, rows):
    notes = json.loads(rd(notes_path))
    lines = ["| Run | Changed against the recording | Tape predicted before the run | Tape of the RTL run | Equal | Words the host read, equal to the predicted | Pin records |",
             "|---|---|---|---|---|---|---|"]
    npass = 0
    for rp in rows:
        r = json.loads(rd(rp))
        npass += r["verdict"] == "PASS"
        if r["tape_equal"]:
            eq = "yes"
        else:
            m = [x for x in r["checks"] if x.startswith("B4CMP wrong tape")]
            w = m[0].split("first differing word ")[1].split(":")[0] if m and "first differing word " in m[0] else "?"
            eq = "**no** (word %s)" % w
        nw = len(r["rx"])
        words = "%d of %d" % (nw, r["pred_pops"]) if r["words_equal"] else "**no**: %d read, %d predicted" % (nw, r["pred_pops"])
        pins = "%d, %s" % (r["pins"], ("the recording's" + (" and LISTEN" if r["listen"] else "")) if r["pins_equal"] else "**not the recording's**")
        lines.append("| %s | %s | %d words, `%s` | %d words, `%s` | %s | %s | %s |"
                     % (r["name"], notes.get(r["name"], ""), r["pred_words"], r["pred_sha256"][:12], r["tape_words"],
                        r["tape_sha256"][:12], eq, words, pins))
    with open(out, "w") as f:
        f.write("\n".join(lines) + "\n")
    print("B4TABLE rows=%d pass=%d fail=%d" % (len(rows), npass, len(rows) - npass))
    return 0 if npass == len(rows) else 1


def main(argv):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("extract")
    e.add_argument("rundir")
    e.add_argument("--spec", required=True)
    e.add_argument("--out", required=True)
    c = sub.add_parser("compare")
    c.add_argument("--name", required=True)
    c.add_argument("--pred", required=True)
    c.add_argument("--pred-pops", required=True)
    c.add_argument("--run", required=True)
    c.add_argument("--ta", required=True)
    c.add_argument("--listen", type=int, choices=(0, 1), required=True)
    c.add_argument("--r1")
    c.add_argument("--row")
    sp = sub.add_parser("samepins")
    sp.add_argument("rundir")
    sp.add_argument("tadir")
    tb = sub.add_parser("table")
    tb.add_argument("--notes", required=True)
    tb.add_argument("--out", required=True)
    tb.add_argument("rows", nargs="+")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "extract":
            return extract(a.rundir, a.spec, a.out)
        if a.cmd == "samepins":
            return samepins(a.rundir, a.tadir)
        if a.cmd == "table":
            return table(a.notes, a.out, a.rows)
        return compare(a)
    except Refused as ex:
        print('%s REFUSED why="%s"' % ({"extract": "B4TAPE", "samepins": "B4PINS", "table": "B4TABLE"}.get(a.cmd, "B4CMP"), ex))
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
